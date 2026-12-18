"""The daily fact set -- deterministic, versioned, and the only thing any surface reads.

Every EOD surface in this suite used to derive its own numbers from each module's ledger, which is
how the orchestrator's report and the console's TypeScript port came to disagree about flies (one
reads `fly_positions`, the other `fly_books`). So nothing here is re-derived downstream: this module
writes one JSON artifact per session and the markdown render, the console page and the narrative all
read *that*. If they disagree, one of them has a bug, rather than one of them having a different
opinion.

Three rules the shape enforces, each of which this suite has already been bitten by:

**`None` is not zero.** A module with no row for a field reports null. A cost of zero and a cost
that was never recorded are different facts, and the paper book already contains 46 trades whose
slippage predates the column -- averaging those as zero flatters the cost model by ~90%.

**Effective sample sits beside raw N.** Earnings' 64 trades are ~14 independent earnings events;
trades sharing a symbol and session share one event and are not independent observations. Reporting
64 invites a conclusion the data cannot carry -- a mistake made against this very book.

**Measurement breaks travel with the numbers.** Results either side of a break must never be
pooled. Earnings and MEIC record breaks; flies has no such table, and the fact set says so rather
than implying a continuity it cannot verify.

Status: a session is `provisional` at the close and `final` once the overnight module has settled.
MEIC and flies are 0DTE and complete at the close; earnings opens before the close and settles the
next morning, so its realised P&L for session D only exists on session D+1. The narrative runs on
`final` sets only, which is what lets it be written once and frozen.
"""

from __future__ import annotations

import json
import sqlite3
import statistics
from datetime import UTC, date, datetime

from cherrypick.core import calendar as _calendar
from cherrypick.core import ledgers as _ledgers
from cherrypick.core.jsonio import write_json_atomic
from cherrypick.core.profiles import group_by_tag as _group_by_tag

from cherrypick.review import paths as _paths

# 6 (2026-08-26): each module's facts gained `concentration` — how much of the net rests on one arm.
# Additive; nothing gates on this number, it is displayed so a reader can tell which shape they have.
# 7 (2026-09-01): + health.entries per module, flies health.completions.
# 8 (2026-09-23): `by_profile` -> `by_arm`, and `concentration`'s rows and `largest` with it. One word for a
# variant across the suite (docs/conventions/working-rules.md). A RENAME, not an addition, which is the whole
# reason it takes a version: the 22 sets already on disk say `by_profile` and are never rewritten, so every
# reader takes both spellings and will keep doing so.
# 9 (2026-10-06): pmcc's `expected` reads the held-long shorts (`basis`
# `held_long_short_extrinsic_sold_vs_captured`, counted in `shorts_closed`) once control retired.
# Additive: a session with no held-long short closed still carries control's basis.
# 10 (2026-10-12): `results` (and every `by_arm` row) splits `cost` into `fees`, `settlement` (None
# when unrecorded, with `settlement_unrecorded` counting the rows) and `slippage` (with
# `slippage_unrecorded`, and `slippage_basis`: `in_gross` for meic/flies, `cost` for the rest); each
# module carries its `slippage_basis` too. ADDITIVE: `cost` stays as the total, so a v9 reader (the
# console's review page, `reconcile`) reads a v10 set unchanged, and a v10 reader of a v9 set finds
# the parts absent and falls back to `cost`.
# 11 (2026-12-05): MEIC's `return` is the arms' own (#1762): `meic_set_apart_group` leaves out the
# sampling arm `control` and the past advisor arms, as the console's MEIC figures have since #1738. The
# module carries `pooled` (the arms' closed, net, return and sample, which `return` repeats) and
# `set_apart` (each group left out, on its own line). `results`, `by_arm` and `concentration` stay the
# whole ledger. A v10 set's MEIC `return` pools every arm; a reader tells them apart by `pooled`.
FACT_VERSION = 11

RESULT_FIELDS = (
    "closed",
    "gross",
    "cost",
    "fees",
    "settlement",
    "settlement_unrecorded",
    "slippage",
    "slippage_unrecorded",
    "slippage_basis",
    "net",
    "wins",
    "losses",
)

STATUS_PROVISIONAL = "provisional"
STATUS_FINAL = "final"

MEIC_CONTROL_ARM = "control"
MEIC_ADVISED_PREFIX = "advised:"


def meic_set_apart_group(arm: str) -> str | None:
    """The group a MEIC arm is set apart in, or None for one of the arms a pooled figure adds up (#1738).

    The sampling arm `control` and the past advisor arms (`advised:<experiment>`) each trade hundreds of
    condors a session against the arms' handful, so adding them in made MEIC's return theirs: on
    2026-12-04 control was 319 of 388 settled condors. Case-sensitive. An arm never recorded
    (`unassigned`) is none of them and stays in. The console's `meicSetApartGroup` is the same rule,
    and its set-apart test runs this one over the same names."""
    if arm == MEIC_CONTROL_ARM:
        return "control"
    if arm.startswith(MEIC_ADVISED_PREFIX):
        return "advised"
    return None


EARNINGS_SET_APART_PREFIXES = {"advised:": "advised", "filtered:": "filtered", "exit:": "exit"}


def earnings_set_apart_group(arm: str) -> str | None:
    """The group an earnings arm is set apart in, or None for a strategy arm a pooled figure adds up.

    The past advisor twins (`advised:<strategy>`), the filtered arm (`filtered:<strategy>`, #2110) and
    the exit arm (`exit:<exit>:<strategy>`) trade the same events as the strategy arms, so pooling
    them would count those events twice. The console's `earningsSetApartGroup` is the same rule."""
    for prefix, group in EARNINGS_SET_APART_PREFIXES.items():
        if (arm or "").startswith(prefix):
            return group
    return None


# Module -> (ledger schema, does it settle within the session?, optionally the rule that sets arms apart
# from its pooled figures). The 0DTE modules are complete at the close; earnings carries overnight,
# which is the whole reason a session has two passes.
MODULES = {
    "meic": {"schema": "meic_ic", "settles_intraday": True, "set_apart": meic_set_apart_group},
    "flies": {"schema": "fly_book", "settles_intraday": True},
    "earnings": {"schema": "earnings", "settles_intraday": False, "set_apart": earnings_set_apart_group},
    # calendars carries a position Monday-to-Monday: a Friday short settlement leaves the long
    # riding the weekend, so a session's book is only fully attributable after the next pass.
    "calendars": {"schema": "dc_week", "settles_intraday": False},
    # pmcc holds ~1-2 weeks, and a Friday short assignment leaves delivered shares riding to the
    # next session's disposal — same two-pass shape as calendars.
    "pmcc": {"schema": "pmcc", "settles_intraday": False},
    # bwb and curve added 2026-08-26. Both had ledgers, `cherrypick.core.ledgers` readers and
    # console pages from the day they landed, and were simply never added to this dict — so the
    # suite's cross-module EOD did not know they existed while bwb was carrying twelve open
    # positions. Neither settles intraday: bwb ladders ~7 DTE and holds to expiry, curve holds its
    # credit spread to `close_dte`. `tests/test_module_coverage.py` now fails when a ledger schema
    # has a reader and no entry here, so the next module cannot land the same way.
    "bwb": {"schema": "bwb_132", "settles_intraday": False},
    "curve": {"schema": "curve_vx", "settles_intraday": False},
    # contango (2026-10-06) always holds one fund per arm overnight; a stint closes only on a switch.
    "contango": {"schema": "contango_etf", "settles_intraday": False},
    # weeklyput (2026-11-08) sells seven days before an expiry and holds to its posted close, which
    # arrives the next morning when the expiry is a Friday; the ledger books it to the expiry.
    "weeklyput": {"schema": "weeklyput_put", "settles_intraday": False},
    # the automations close most arms the day they open (a touch, a time exit, the posted close the
    # next morning), and hold the day-before-expiry and 20-day arms overnight; the ledger books a trade to
    # the day it ended.
    "automations": {"schema": "automations_trade", "settles_intraday": False},
    # ladder (2026-11-13) holds a share lot until its target is reached, for days or weeks, and sells it
    # inside the session; the ledger books a lot to the day it was sold.
    "ladder": {"schema": "ladder_lot", "settles_intraday": False},
}


def _rows(conn, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
    """Query, or [] if the table doesn't exist in this module's ledger. A module that has never
    written a table is not an error -- it is a module that has not done that thing yet.

    ONLY a missing table. This swallowed every `sqlite3.Error` until 2026-10-04, when four expected
    readers (calendars, pmcc, bwb, curve) were found still filtering on `book` eleven days after the
    2026-09-23 rename to `arm`: each raised "no such column", each was read as "no such table", and
    each reported nothing every session without a word. A column that moved is a bug, and
    `_guarded` puts it in the fact set where it can be seen."""
    try:
        return conn.execute(sql, params).fetchall()
    except sqlite3.OperationalError as exc:
        if str(exc).startswith("no such table"):
            return []
        raise


def _guarded(reader, conn, session: str) -> dict:
    """A per-module reader's result, or `{"error": ...}` when it raised. One module's schema drift
    must not take the whole session's fact set down with it, and must not read as an empty result
    either -- the error is the fact."""
    try:
        return reader(conn, session)
    except sqlite3.Error as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def _scalar(conn, sql: str, params: tuple = ()):
    rows = _rows(conn, sql, params)
    return rows[0][0] if rows else None


# --------------------------------------------------------------------------- health
# "Did it run" is a different question from "what did it earn", and today proved they can look
# identical: the earnings entry scan reported a quiet book for three sessions while a decayed
# calendar column was silently starving it of candidates. A health line is what separates a module
# that chose not to trade from one that could not.


def _meic_health(conn, session: str) -> dict:
    attempts = _rows(
        conn,
        "SELECT outcome, COUNT(*) n FROM entry_attempts WHERE trade_date = ? GROUP BY outcome",
        (session,),
    )
    return {
        "loop_ticked": bool(_scalar(conn, "SELECT COUNT(*) FROM loop_log WHERE loop_date = ?", (session,))),
        "iterations": _scalar(conn, "SELECT COUNT(*) FROM loop_log WHERE loop_date = ?", (session,)),
        "entry_attempts": {r["outcome"] or "unknown": r["n"] for r in attempts} or None,
        # Positions OPENED this session, not closed in it — `results.closed` answers the settled
        # half, and for a multi-day module the two are different populations. A measured 0 stays 0;
        # None means the table itself is absent (the null-is-not-zero rule, via _scalar).
        "entries": _scalar(conn, "SELECT COUNT(*) FROM ic_trades WHERE trade_date = ?", (session,)),
    }


def _flies_health(conn, session: str) -> dict:
    attempts = _rows(
        conn,
        "SELECT outcome, COUNT(*) n FROM fly_entry_attempts WHERE trade_date = ? GROUP BY outcome",
        (session,),
    )
    iterations = _scalar(conn, "SELECT COUNT(*) FROM fly_iterations WHERE trade_date = ?", (session,))
    return {
        "loop_ticked": bool(iterations),
        "iterations": iterations,
        "entry_attempts": {r["outcome"] or "unknown": r["n"] for r in attempts} or None,
        # Entered vs completed is this module's own lifecycle split: an entry is one leg of a
        # two-stage structure until it completes into a fly (`kind = 'fly'`, the same rule the
        # trade notifier's completion cards key on), at which point the floor becomes a guarantee.
        # Voided rows are neither. A measured 0 stays 0; None means the table is absent.
        "entries": _scalar(
            conn,
            "SELECT COUNT(*) FROM fly_positions WHERE trade_date = ? AND void_reason IS NULL",
            (session,),
        ),
        "completions": _scalar(
            conn,
            "SELECT COUNT(*) FROM fly_positions WHERE trade_date = ? AND kind = 'fly'"
            " AND void_reason IS NULL",
            (session,),
        ),
    }


def _earnings_health(conn, session: str) -> dict:
    phases = _rows(
        conn,
        "SELECT phase, status, COUNT(*) n FROM loop_iterations WHERE session_date = ? GROUP BY phase, status",
        (session,),
    )
    iterations = sum(r["n"] for r in phases)
    return {
        "loop_ticked": bool(iterations),
        "iterations": iterations or None,
        # Phase coverage is the tell for this module: an entry phase that never ran means no
        # candidate could have been taken regardless of what the screen thought.
        "phases": {f"{r['phase']}:{r['status']}": r["n"] for r in phases} or None,
        "errors": sum(r["n"] for r in phases if r["status"] != "ok") or None,
        # opened_at is epoch seconds; 'localtime' matches _earnings_expected's own session read
        # (a bare 'unixepoch' is UTC and shifts evening entries into the wrong session).
        "entries": _scalar(
            conn,
            "SELECT COUNT(*) FROM trades WHERE date(opened_at, 'unixepoch', 'localtime') = ?",
            (session,),
        ),
    }


def _calendars_health(conn, session: str) -> dict:
    """calendars enters once a week, so most sessions legitimately show zero entry attempts — the
    tell for this module is the loop ticking and the mark substrate accumulating (a barren mark
    day starves the whole exit derivation, whatever the entry calendar said)."""
    attempts = _rows(
        conn,
        "SELECT outcome, COUNT(*) n FROM dc_entry_attempts WHERE trade_date = ? GROUP BY outcome",
        (session,),
    )
    iterations = _scalar(conn, "SELECT COUNT(*) FROM dc_loop_iterations WHERE session_date = ?", (session,))
    marks = _scalar(conn, "SELECT COUNT(*) FROM dc_marks WHERE session_date = ?", (session,))
    refused = _scalar(conn, "SELECT COUNT(*) FROM dc_marks WHERE session_date = ? AND usable = 0", (session,))
    return {
        "loop_ticked": bool(iterations),
        "iterations": iterations,
        "entry_attempts": {r["outcome"] or "unknown": r["n"] for r in attempts} or None,
        "entries": _scalar(conn, "SELECT COUNT(*) FROM dc_positions WHERE entry_session = ?", (session,)),
        "marks": marks or None,
        "marks_refused": refused or None,
    }


def _pmcc_health(conn, session: str) -> dict:
    """pmcc evaluates entry most sessions (any free (symbol, book) slot retries daily), so entry
    attempts ARE expected here, unlike calendars — plus the mark substrate, whose refusal share is
    the module's data-quality tell for its unusually deep strikes."""
    attempts = _rows(
        conn,
        "SELECT outcome, COUNT(*) n FROM pmcc_entry_attempts WHERE trade_date = ? GROUP BY outcome",
        (session,),
    )
    iterations = _scalar(conn, "SELECT COUNT(*) FROM pmcc_loop_iterations WHERE session_date = ?", (session,))
    marks = _scalar(conn, "SELECT COUNT(*) FROM pmcc_marks WHERE session_date = ?", (session,))
    refused = _scalar(
        conn, "SELECT COUNT(*) FROM pmcc_marks WHERE session_date = ? AND usable = 0", (session,)
    )
    exposed = _scalar(
        conn,
        "SELECT COUNT(*) FROM pmcc_marks WHERE session_date = ? AND assignment_exposed = 1",
        (session,),
    )
    return {
        "loop_ticked": bool(iterations),
        "iterations": iterations,
        "entry_attempts": {r["outcome"] or "unknown": r["n"] for r in attempts} or None,
        "entries": _scalar(conn, "SELECT COUNT(*) FROM pmcc_positions WHERE entry_session = ?", (session,)),
        "marks": marks or None,
        "marks_refused": refused or None,
        "assignment_exposed_ticks": exposed or None,
    }


def _bwb_health(conn, session: str) -> dict:
    """bwb enters one BWB every session by design, so an absent entry attempt is itself the finding.

    `no_fresh_quotes` is the outcome to watch: 92 of its first 104 recorded attempts carried it, and
    a module whose entries are gated on quote freshness looks identical to a quiet one when the
    stream is stale. Trigger ticks ride along because the add-on books (delta/bounce/flip) are
    scored on them — a session with positions and no trigger ticks means the cohort path recorded
    nothing to replay later.
    """
    attempts = _rows(
        conn,
        "SELECT outcome, COUNT(*) n FROM bwb_entry_attempts WHERE trade_date = ? GROUP BY outcome",
        (session,),
    )
    iterations = _scalar(conn, "SELECT COUNT(*) FROM bwb_loop_iterations WHERE session_date = ?", (session,))
    marks = _scalar(conn, "SELECT COUNT(*) FROM bwb_marks WHERE session_date = ?", (session,))
    refused = _scalar(
        conn, "SELECT COUNT(*) FROM bwb_marks WHERE session_date = ? AND usable = 0", (session,)
    )
    triggers = _scalar(conn, "SELECT COUNT(*) FROM bwb_trigger_ticks WHERE session_date = ?", (session,))
    return {
        "loop_ticked": bool(iterations),
        "iterations": iterations,
        "entry_attempts": {r["outcome"] or "unknown": r["n"] for r in attempts} or None,
        "entries": _scalar(conn, "SELECT COUNT(*) FROM bwb_positions WHERE entry_session = ?", (session,)),
        "marks": marks or None,
        "marks_refused": refused or None,
        "trigger_ticks": triggers or None,
    }


def _curve_health(conn, session: str) -> dict:
    """curve's second product is the daily regime classification, recorded whether or not it trades.

    So `regime_readings` is the health signal that matters most here: a session with no reading
    means the VIX/VIX3M classification did not run, which is a gap in the module's own record rather
    than a quiet market. Entries are gated on that classification, so zero attempts beside zero
    readings is one fault, not two.
    """
    attempts = _rows(
        conn,
        "SELECT outcome, COUNT(*) n FROM curve_entry_attempts WHERE trade_date = ? GROUP BY outcome",
        (session,),
    )
    iterations = _scalar(
        conn, "SELECT COUNT(*) FROM curve_loop_iterations WHERE session_date = ?", (session,)
    )
    marks = _scalar(conn, "SELECT COUNT(*) FROM curve_marks WHERE session_date = ?", (session,))
    refused = _scalar(
        conn, "SELECT COUNT(*) FROM curve_marks WHERE session_date = ? AND usable = 0", (session,)
    )
    regime = _scalar(conn, "SELECT COUNT(*) FROM curve_regime WHERE trade_date = ?", (session,))
    return {
        "loop_ticked": bool(iterations),
        "iterations": iterations,
        "entry_attempts": {r["outcome"] or "unknown": r["n"] for r in attempts} or None,
        "entries": _scalar(conn, "SELECT COUNT(*) FROM curve_positions WHERE entry_session = ?", (session,)),
        "marks": marks or None,
        "marks_refused": refused or None,
        "regime_readings": regime or None,
    }


def _contango_health(conn, session: str) -> dict:
    """contango decides once per arm per session inside a short window before the close, so the
    finding is how each arm's decision ended: `hold` and `switch` are the rule working, `missed` is
    the window closing unacted (with its refusal) and an arm with no row at all means the loop never
    reached the window. A regime reading that never became usable is the usual cause of a miss."""
    rows = _rows(
        conn, "SELECT arm, action, refusal, nav FROM contango_sessions WHERE trade_date = ?", (session,)
    )
    regime = _rows(
        conn, "SELECT usable, refusal, ratio FROM contango_regime WHERE trade_date = ?", (session,)
    )
    iterations = _scalar(
        conn, "SELECT COUNT(*) FROM contango_loop_iterations WHERE session_date = ?", (session,)
    )
    return {
        "loop_ticked": bool(iterations),
        "iterations": iterations,
        "regime_ratio": regime[0]["ratio"] if regime and regime[0]["usable"] else None,
        "regime_refusal": regime[0]["refusal"] if regime and not regime[0]["usable"] else None,
        "decisions": {r["arm"]: r["action"] for r in rows} or None,
        "missed": {r["arm"]: r["refusal"] for r in rows if r["action"] == "missed"} or None,
        "entries": _scalar(
            conn, "SELECT COUNT(*) FROM contango_positions WHERE entry_session = ?", (session,)
        ),
    }


def _weeklyput_health(conn, session: str) -> dict:
    """weeklyput acts on an entry session only: each (arm, name) the calendar asked it to sell is a
    `weeklyput_entries` row, so the finding is names entered against names due. A name that
    `missed` (with the refusal that last stopped it) is the failure signal; `pending` on a closed
    session means the loop never reached the end of the window. No row at all is simply a session
    that is not an entry session, and is not a finding."""
    rows = _rows(
        conn,
        "SELECT arm, symbol, outcome, refusal FROM weeklyput_entries WHERE entry_session = ?",
        (session,),
    )
    iterations = _scalar(
        conn, "SELECT COUNT(*) FROM weeklyput_loop_iterations WHERE session_date = ?", (session,)
    )
    return {
        "loop_ticked": bool(iterations),
        "iterations": iterations,
        "due": len(rows) or None,
        "entered": sum(1 for r in rows if r["outcome"] == "entered") if rows else None,
        "missed": {f"{r['arm']}:{r['symbol']}": r["refusal"] for r in rows if r["outcome"] == "missed"}
        or None,
        "pending": sum(1 for r in rows if r["outcome"] == "pending") or None,
        "settled": _scalar(
            conn,
            "SELECT COUNT(*) FROM weeklyput_positions WHERE status = 'closed' AND settle_session = ?",
            (session,),
        ),
    }


#: Why an automation's arm-day ends `missed` for a reason that is the loop's or the feed's and not the arm's
#: rules: no spot, no previous close, a spot record that began late, no cached chain for the expiry, no tick
#: inside the window. Every other refusal (a gate, an event day, a strike the rule found nowhere) is the
#: arm doing its job, and is a decision.
AUTOMATIONS_INPUT_REFUSALS = frozenset(
    {"no_spot", "no_prev_close", "trail_incomplete", "no_expiry", "no_tick_in_window", "stream_cache_missing"}
)


def _automations_day(conn, session: str) -> list:
    return _rows(
        conn, "SELECT arm, outcome, refusal FROM automations_entries WHERE entry_session = ?", (session,)
    )


def _automations_health(conn, session: str) -> dict:
    """The automations' arms each decide inside their own entry window, so the finding is arm-days entered
    against arm-days due. An arm that declined on its rules is a decision, not a failure; one that
    `missed` for an input reason (`AUTOMATIONS_INPUT_REFUSALS`) is the failure signal, named with that
    reason. `pending` on a closed session means the loop never reached the end of the window. No row at
    all is a session on which no arm trades its weekday."""
    rows = _automations_day(conn, session)
    iterations = _scalar(
        conn, "SELECT COUNT(*) FROM automations_loop_iterations WHERE session_date = ?", (session,)
    )
    return {
        "loop_ticked": bool(iterations),
        "iterations": iterations,
        "due": len(rows) or None,
        "entered": sum(1 for r in rows if r["outcome"] == "entered") if rows else None,
        "declined": sum(
            1 for r in rows if r["outcome"] == "missed" and r["refusal"] not in AUTOMATIONS_INPUT_REFUSALS
        )
        or None,
        "missed": {
            r["arm"]: r["refusal"]
            for r in rows
            if r["outcome"] == "missed" and r["refusal"] in AUTOMATIONS_INPUT_REFUSALS
        }
        or None,
        "pending": sum(1 for r in rows if r["outcome"] == "pending") or None,
        "settled": _scalar(
            conn,
            "SELECT COUNT(*) FROM automations_positions WHERE status = 'closed' AND exit_session = ?",
            (session,),
        ),
    }


def _ladder_health(conn, session: str) -> dict:
    """ladder acts only when a fund's price reaches a level, so a session with no lot bought or sold is
    the rule working and there is nothing due to count against. The finding is whether the loop looked:
    ticks in the session, and the ticks on which a fund had no fresh quote (the feed, never the rule).
    Lots bought and sold that session, and the lots still unsold, are read from the ledger."""
    iterations = _scalar(
        conn, "SELECT COUNT(*) FROM ladder_loop_iterations WHERE session_date = ?", (session,)
    )
    return {
        "loop_ticked": bool(iterations),
        "iterations": iterations,
        "no_quote_ticks": _scalar(
            conn,
            "SELECT COUNT(*) FROM ladder_snapshots WHERE trade_date = ? AND status != 'ok'",
            (session,),
        )
        or None,
        "bought": _scalar(conn, "SELECT COUNT(*) FROM ladder_positions WHERE buy_session = ?", (session,)),
        "settled": _scalar(
            conn,
            "SELECT COUNT(*) FROM ladder_positions WHERE status = 'closed' AND sell_session = ?",
            (session,),
        ),
        "open_lots": _scalar(conn, "SELECT COUNT(*) FROM ladder_positions WHERE status = 'open'"),
    }


HEALTH_READERS = {
    "meic": _meic_health,
    "flies": _flies_health,
    "earnings": _earnings_health,
    "calendars": _calendars_health,
    "pmcc": _pmcc_health,
    "bwb": _bwb_health,
    "curve": _curve_health,
    "contango": _contango_health,
    "weeklyput": _weeklyput_health,
    "automations": _automations_health,
    "ladder": _ladder_health,
}


# --------------------------------------------------------------------------- expected vs observed
# Deliberately module-native. Each module already records an expectation, in its own terms: flies
# models a book's P&L before the day resolves, MEIC proposes entries it may or may not fill,
# earnings prices an implied move. Forcing one common definition would mean inventing a model where
# a module has none, which produces a number that looks rigorous and is not.


def _meic_expected(conn, session: str) -> dict:
    row = _rows(
        conn,
        "SELECT SUM(total_entries) proposed, SUM(entries_filled) filled, SUM(gross_credit) credit,"
        " SUM(net_pnl) net FROM daily_summary WHERE summary_date = ?",
        (session,),
    )
    r = row[0] if row else None
    if not r or r["proposed"] is None:
        return {"basis": "entries_proposed_vs_filled", "expected": None, "observed": None}
    return {
        "basis": "entries_proposed_vs_filled",
        "expected": r["proposed"],
        "observed": r["filled"],
        "credit_collected": r["credit"],
        "net": r["net"],
    }


def _flies_expected(conn, session: str) -> dict:
    """flies is the one module with a true modelled counterfactual: every book carries the P&L its
    own model expected alongside what it made, plus whether its floor held and over what band."""
    rows = _rows(
        conn,
        "SELECT SUM(modeled_pnl) modeled, SUM(pnl) actual, SUM(floor_holds) held, COUNT(*) books,"
        " AVG(completion_rate) completion FROM fly_books WHERE trade_date = ?",
        (session,),
    )
    r = rows[0] if rows else None
    if not r or r["books"] in (None, 0):
        return {"basis": "modeled_pnl", "expected": None, "observed": None}
    return {
        "basis": "modeled_pnl",
        "expected": r["modeled"],
        "observed": r["actual"],
        "books": r["books"],
        "floor_held": r["held"],
        "completion_rate": r["completion"],
    }


def _earnings_expected(conn, session: str) -> dict:
    """Earnings' expectation is the implied move priced at entry. It only became recoverable once
    entry_context started carrying it (2026-08-12); older positions report null rather than a
    reconstructed guess."""
    rows = _rows(
        conn,
        "SELECT entry_context FROM trades WHERE entry_context IS NOT NULL"
        " AND date(opened_at, 'unixepoch', 'localtime') = ?",
        (session,),
    )
    moves = []
    for r in rows:
        try:
            ctx = json.loads(r["entry_context"])
        except (TypeError, ValueError):
            continue
        if ctx.get("expected_move_pct") is not None:
            moves.append(ctx["expected_move_pct"])
    return {
        "basis": "implied_move_at_entry",
        "expected": (sum(moves) / len(moves)) if moves else None,
        "observed": None,  # realised move lands with the close, in the next session's fact set
        "positions_with_expectation": len(moves) or None,
    }


def _calendars_expected(conn, session: str) -> dict:
    """calendars' expectation is the expected move measured at entry; the observation is the move
    actually realized to the front expiration, which lands on the session the shorts settle. Read
    off the path arm only — every arm shares the same entry, so counting three arms would
    triple-weight one measurement."""
    rows = _rows(
        conn,
        "SELECT entry_em, entry_spot, settlement_spot FROM dc_positions WHERE arm = 'path' "
        "AND front_expiration = ? AND settlement_spot IS NOT NULL AND side = 'put'",
        (session,),
    )
    pairs = [
        (r["entry_em"], abs(r["settlement_spot"] - r["entry_spot"]))
        for r in rows
        if r["entry_em"] is not None and r["entry_spot"] is not None
    ]
    return {
        "basis": "expected_move_vs_realized",
        "expected": (sum(p[0] for p in pairs) / len(pairs)) if pairs else None,
        "observed": (sum(p[1] for p in pairs) / len(pairs)) if pairs else None,
        "weeks_settled": len(pairs) or None,
    }


def _closed_records(conn, schema: str, session: str, arm: str | None = None) -> list[dict]:
    """A schema's closed records for one session through `core.ledgers` (optionally one arm), or []
    when the ledger has no such table yet -- the same "not yet, not an error" `_rows` grants."""
    try:
        records = _ledgers.READERS[schema](conn, start=session, end=session)
    except sqlite3.OperationalError as exc:
        if str(exc).startswith("no such table"):
            return []
        raise
    return [r for r in records if r.get("session") == session and (arm is None or r.get("arm") == arm)]


def _pmcc_held_long_expected(conn, session: str) -> dict:
    """Each held-long short closed this session: the extrinsic it sold (premium less intrinsic at
    the sale spot) against what it kept (sold less the extrinsic still in it at the close), both as
    a fraction of the sale spot. A held-long position closes ~10 months after entry, so its weekly
    short is the only weekly realisation it has. Held-long is the ledger's own long DTE at entry
    (the 240-540-day band), never an arm name."""
    try:
        rows = _ledgers.pmcc_closed_short_legs(conn, session, min_long_dte=240)
    except sqlite3.OperationalError as exc:
        if not str(exc).startswith("no such table"):
            raise
        rows = []
    sold, kept = [], []
    for r in rows:
        if None in (r["strike"], r["entry_mid"], r["entry_spot"], r["close_value"], r["close_spot"]):
            continue
        if not r["entry_spot"]:
            continue
        extrinsic = r["entry_mid"] - max(r["entry_spot"] - r["strike"], 0.0)
        left = r["close_value"] - max(r["close_spot"] - r["strike"], 0.0)
        sold.append(extrinsic / r["entry_spot"])
        kept.append((extrinsic - left) / r["entry_spot"])
    return {
        "basis": "held_long_short_extrinsic_sold_vs_captured",
        "expected": (sum(sold) / len(sold)) if sold else None,
        "observed": (sum(kept) / len(kept)) if kept else None,
        "shorts_closed": len(sold) or None,
    }


def _pmcc_expected(conn, session: str) -> dict:
    """The held-long shorts' expectation when any closed this session (control retired 2026-10-06);
    otherwise control's, which its run-off still produces. `basis` says which.

    Control's: the weekly time-value yield priced at entry against the realised net return on
    capital per week held, which lands when positions close. Read off the control arm only: it is
    the one arm whose cycle is a week, so a weekly yield measured at entry has a weekly realisation
    to be compared with."""
    held = _pmcc_held_long_expected(conn, session)
    if held["shorts_closed"]:
        return held
    expected, observed = [], []
    for r in _closed_records(conn, "pmcc", session, arm="control"):
        capital = r.get("capital")
        if r.get("entry_weekly_yield_pct") is None or not capital or capital <= 0:
            continue
        try:
            days = max((date.fromisoformat(session) - date.fromisoformat(r["entry_session"])).days, 1)
        except (TypeError, ValueError):
            continue
        expected.append(r["entry_weekly_yield_pct"])
        observed.append((r["net_pnl"] / capital) * (7.0 / days))
    return {
        "basis": "entry_weekly_yield_vs_realized",
        "expected": (sum(expected) / len(expected)) if expected else None,
        "observed": (sum(observed) / len(observed)) if observed else None,
        "positions_closed": len(expected) or None,
    }


def _bwb_expected(conn, session: str) -> dict:
    """bwb's expectation is the credit it took at entry against what the structure returned.

    The fly is entered for a NET CREDIT with a zero floor by design and held to expiry, so the
    credit is the whole thesis: if the structure works, the realised net should land at or near it.

    Read off the `control` arm only: all four arms trade the IDENTICAL base structure and differ only
    in whether an add-on fires, so counting them would weight one entry four times. The add-on arms'
    divergence is the experiment, and it is measured by comparing arms, not by pooling them into one
    expectation.
    """
    return _credit_vs_net(conn, "bwb_132", session)


def _credit_vs_net(conn, schema: str, session: str) -> dict:
    """The control arm's credit taken at entry against its realised net, both from `core.ledgers`
    (`entry_credit`, `net_pnl`) -- bwb's and curve's shared expectation."""
    expected, observed = [], []
    for r in _closed_records(conn, schema, session, arm="control"):
        if r.get("entry_credit") is None:
            continue
        expected.append(r["entry_credit"])
        observed.append(r["net_pnl"])
    return {
        "basis": "entry_credit_vs_realized_net",
        "expected": (sum(expected) / len(expected)) if expected else None,
        "observed": (sum(observed) / len(observed)) if observed else None,
        "positions_closed": len(expected) or None,
    }


def _curve_expected(conn, session: str) -> dict:
    """curve's expectation is the credit taken on the short call against the realised net.

    `control` only, matching the rule above: control and noflip are byte-identical by construction
    until a regime flip fires, so pooling them would double-weight every session on which none did —
    which is most of them.
    """
    return _credit_vs_net(conn, "curve_vx", session)


def _contango_expected(conn, session: str) -> dict:
    """contango's expectation is that every arm takes its decision: the rule is deterministic given
    the reading, so what can go wrong is the decision not happening (a stale feed, a wide quote, a
    loop that never reached the window). Expected = arms with a session row, observed = arms whose
    row is a hold or a switch rather than a miss. The money is the NAV series, read from the ledger,
    not an expectation priced at entry -- a fund holding has none."""
    rows = _rows(conn, "SELECT action FROM contango_sessions WHERE trade_date = ?", (session,))
    return {
        "basis": "decisions_due_vs_taken",
        "expected": len(rows) or None,
        "observed": sum(1 for r in rows if r["action"] in ("hold", "switch")) if rows else None,
    }


def _weeklyput_expected(conn, session: str) -> dict:
    """weeklyput's expectation is that every name the calendar asked it to sell on an entry session
    is sold: the rule is deterministic given the chain, so what can go wrong is a name that could
    not be entered in the window (a stale feed, an unbracketed 10-delta). Expected = names due,
    observed = names entered. The money is the closed puts', read from the ledger."""
    rows = _rows(conn, "SELECT outcome FROM weeklyput_entries WHERE entry_session = ?", (session,))
    return {
        "basis": "names_due_vs_entered",
        "expected": len(rows) or None,
        "observed": sum(1 for r in rows if r["outcome"] == "entered") if rows else None,
    }


def _automations_expected(conn, session: str) -> dict:
    """The automations' expectation is that every arm due on a session reaches a decision: the rules are
    deterministic given the chain, so what can go wrong is an arm that never got to decide (a stale feed,
    a spot record that began late, a loop that did not tick). Expected = arm-days due, observed = arm-days
    decided (entered, or declined on the arm's own rules). The money is the closed trades', read from the
    ledger."""
    rows = _automations_day(conn, session)
    decided = sum(
        1
        for r in rows
        if r["outcome"] == "entered"
        or (r["outcome"] == "missed" and r["refusal"] not in AUTOMATIONS_INPUT_REFUSALS)
    )
    return {
        "basis": "arm_days_due_vs_decided",
        "expected": len(rows) or None,
        "observed": decided if rows else None,
    }


def _ladder_expected(conn, session: str) -> dict:
    """ladder has no expectation to hold it to: a buy or a sale happens when a price reaches a level, and
    on most sessions it rightly does not. Nothing is due, so nothing is expected or observed; the loop's
    ticks and the feed's misses are its health, and the money is the sold lots', read from the ledger."""
    return {"basis": "levels_reached_only", "expected": None, "observed": None}


EXPECTED_READERS = {
    "meic": _meic_expected,
    "flies": _flies_expected,
    "earnings": _earnings_expected,
    "calendars": _calendars_expected,
    "pmcc": _pmcc_expected,
    "bwb": _bwb_expected,
    "curve": _curve_expected,
    "contango": _contango_expected,
    "weeklyput": _weeklyput_expected,
    "automations": _automations_expected,
    "ladder": _ladder_expected,
}


# --------------------------------------------------------------------------- sample and breaks


def _measurement_breaks(conn) -> list[str] | None:
    """Dates results must never be pooled across, or None where the module has no such table.

    None and [] mean different things: [] is a module that tracks breaks and has none, None is a
    module that does not track them at all -- and a trend line through the second is only as
    trustworthy as the assumption that nothing changed.
    """
    rows = _rows(conn, "SELECT break_date FROM measurement_breaks ORDER BY break_date")
    if not rows:
        # Distinguish "table missing" from "table empty".
        exists = _rows(
            conn, "SELECT name FROM sqlite_master WHERE type='table' AND name='measurement_breaks'"
        )
        return [] if exists else None
    # Deduped: a break is a date results must not be pooled across, and one date recorded under
    # three keys is still one break.
    return sorted({r["break_date"] for r in rows})


def _suspected_break(
    all_records: list[dict],
    session: str,
    lookback: int = 10,
    factor: float = 3.0,
    min_trades: int = 10,
) -> dict | None:
    """A session whose scale departs sharply from the recent past, where no break is journaled.

    MEIC's trade count and capital both stepped up roughly tenfold on 2026-08-07 when the
    four-stream forward test launched, and its `measurement_breaks` records 2026-08-11 — so the
    largest regime change in the book is not journaled, and a trend drawn through it pools a
    20-trade-a-day book with a 700-trade-a-day one.

    This detects that shape and reports it with the numbers behind the suspicion. It never writes a
    break: journaling one is a judgement about what the module did and belongs to the module. The
    trigger is deliberately crude — `factor`x the trailing median — because a detector nobody can
    reason about produces flags nobody trusts.
    """
    by_session: dict[str, list[dict]] = {}
    for r in all_records:
        if r.get("session"):
            by_session.setdefault(r["session"], []).append(r)
    if session not in by_session:
        return None

    earlier = sorted(s for s in by_session if s < session)
    prior = earlier[-lookback:]
    if len(prior) < 3:  # too little history to call anything a departure from it
        return None

    def _scale(rows: list[dict]) -> float:
        return float(len(rows))

    today_scale = _scale(by_session[session])
    baseline = statistics.median(_scale(by_session[s]) for s in prior)
    if baseline <= 0 or today_scale <= 0:
        return None

    # An absolute floor before any ratio is believed. Earnings going from 6 trades to 2 is a 0.33x
    # "departure" and means nothing; at these counts the ratio is arithmetic, not evidence.
    if max(today_scale, baseline) < min_trades:
        return None

    ratio = today_scale / baseline
    if (1 / factor) < ratio < factor:
        return None

    # Flag the step, not the plateau after it. The trailing median takes many sessions to catch up
    # to a tenfold change, so comparing only against it re-reports one regime change every session
    # until it does -- MEIC's launch flagged on 08-07, 08-10 and 08-12 for a single event. A shift
    # that already happened yesterday is not news today.
    previous = _scale(by_session[earlier[-1]])
    if previous > 0:
        step = today_scale / previous
        if (1 / factor) < step < factor:
            return None

    return {
        "session": session,
        "trades": int(today_scale),
        "trailing_median_trades": baseline,
        "ratio": round(ratio, 2),
        "basis": f"trade count vs median of prior {len(prior)} sessions, and vs the session before",
        "note": "suspected regime change with no journaled measurement break",
    }


def _sample(records: list[dict]) -> dict:
    """Raw count beside the count of independent events.

    Trades sharing a symbol and a session share one market event; treating them as independent is
    how 64 earnings trades get read as 64 observations when they represent ~14.
    """
    events = {(r.get("session") or "", r.get("symbol") or "") for r in records}
    # `effective_n` counts EVENTS -- not the regime cuts' `effective_n` (sessions, or rows for an
    # intraday dimension), which shares the name and nothing else. The key stays for the sets on disk;
    # the console calls it `events`. `single_event` is stamped here (2026-09-24) so the console stops
    # applying its own `<= 1` to decide when a day's trades were really one market event.
    return {"n": len(records), "effective_n": len(events), "single_event": len(events) == 1}


# --------------------------------------------------------------------------- assembly


def _returns(records: list[dict]) -> dict:
    """Return on risk, both ways.

    `on_max_risk` divides by the worst case defined at entry. `on_deployed` is left null for now
    and deliberately not aliased to the same number: for a defined-risk spread the broker's margin
    IS the max loss, so the two only diverge under portfolio margin or an undefined-risk position,
    and publishing one figure under two headings would manufacture a distinction that isn't there.
    """
    net = sum(r.get("net_pnl") or 0.0 for r in records)
    capitals = [r["capital"] for r in records if r.get("capital") is not None]
    total_capital = sum(capitals) if capitals else None
    return {
        "net": round(net, 2),
        "capital_at_risk": round(total_capital, 2) if total_capital else None,
        "on_max_risk": round(net / total_capital, 6) if total_capital else None,
        "on_deployed": None,
        "capital_coverage": f"{len(capitals)}/{len(records)}" if records else None,
    }


def _known_sum(records: list[dict], key: str) -> tuple[float | None, int]:
    """(sum of the recorded values or None when none was recorded, how many were not recorded)."""
    known = [r[key] for r in records if r.get(key) is not None]
    return (round(sum(known), 2) if known else None), len(records) - len(known)


def _cost_parts(records: list[dict]) -> dict:
    """`cost` split the way the suite's money layout states it (docs/conventions/money-layout.md), from the
    parts each `core.ledgers` record carries: trading `fees`; `settlement` (exercise / assignment / delivery),
    None when no record in the group recorded it -- the charge, if any, then sits inside `fees`, never as a
    zero -- with the unrecorded count beside it; and `slippage` with the basis it is on. `in_gross` slippage
    (meic, flies) is already inside gross and is a measure, never subtracted; `cost` slippage (fills at mid)
    is a charge, so gross - fees - settlement - slippage = net."""
    settlement, settlement_unrecorded = _known_sum(records, "settlement")
    slippage, slippage_unrecorded = _known_sum(records, "slippage")
    bases = {r.get("slippage_basis") for r in records if r.get("slippage_basis")}
    return {
        "fees": round(sum(r.get("fees") or 0.0 for r in records), 2) if records else 0.0,
        "settlement": settlement,
        "settlement_unrecorded": settlement_unrecorded,
        "slippage": slippage,
        "slippage_unrecorded": slippage_unrecorded,
        "slippage_basis": bases.pop() if len(bases) == 1 else None,
    }


def _summarize(records: list[dict]) -> dict:
    """The per-group figures. Shared by the module total and each of its arms so the parts always
    add up to the whole."""
    gross = sum(r.get("gross_pnl") or 0.0 for r in records)
    cost = sum(r.get("cost") or 0.0 for r in records)
    return {
        "closed": len(records),
        "gross": round(gross, 2),
        # The total, kept beside its parts from v10 because the console and `reconcile` read it.
        "cost": round(cost, 2),
        **_cost_parts(records),
        "net": round(gross - cost, 2),
        "wins": sum(1 for r in records if (r.get("net_pnl") or 0) > 0),
        # Losses counted separately rather than inferred as closed - wins: a trade that netted
        # exactly zero is neither, and folding it into losses overstates them.
        "losses": sum(1 for r in records if (r.get("net_pnl") or 0) < 0),
        "return": _returns(records),
        "sample": _sample(records),
        # Present only when every entry used one centring rule -- the tell for an arm that
        # degraded into another arm for the session. See _degraded_to.
        "centred_by": _degraded_to(records),
    }


def _degraded_to(records: list[dict]) -> str | None:
    """The centring rule an arm actually used, when every one of its entries fell back to the same
    one — otherwise None.

    A GEX-centred flies arm degrades to ATM whenever the streamer has no open interest cached, and
    at that point it is the control arm under a different name. The module records `center_reason`
    exactly so those samples can be excluded; nothing was excluding them, so on 2026-08-12
    `gex-intrinsic` centred `atm` on all four entries and reported results identical to `control`
    to the cent. Read as an arm comparison that is two arms agreeing; read correctly it is one arm
    run twice, carrying no information about the variable it exists to test.
    """
    reasons = {r.get("center_reason") for r in records if r.get("center_reason")}
    return reasons.pop() if len(reasons) == 1 else None


def _by_arm(records: list[dict]) -> dict:
    """Split a module's session by its attribution tag — MEIC's `risk_profile`, flies' `arm`,
    earnings' `profile`. `cherrypick.core.ledgers` normalises all of them onto `arm`.

    Collapsing these away loses the experiment. MEIC currently runs `open`, `width-5` and `width-10`
    against the same underlying on the same sessions, which is a paired comparison and the entire
    reason three arms exist; a single module row reports their average and hides that `open`
    takes no stops at all while the other two stop 70-90% of trades on a moving day. Flies runs its
    arms for exactly the same reason.

    Grouped through `cherrypick.core.profiles.group_by_tag`, the helper the orchestrator's own
    per-arm reporting already uses, rather than a fourth hand-rolled grouping.
    """
    if not records:
        return {}
    return _group_by_tag(records, tag_key="arm", summarize=_summarize)


# A group's line: the results' money, its cost split included (money-layout.md), with its return and sample.
GROUP_FIELDS = (*RESULT_FIELDS, "return", "sample")


def _line(records: list[dict]) -> dict:
    return {k: v for k, v in _summarize(records).items() if k in GROUP_FIELDS}


def _set_apart(records: list[dict], rule) -> dict:
    """`pooled`, the line of the records a pooled figure adds up, and `set_apart`, each group's line
    with the arms in it, for a module with a set-apart rule. A group that traded nothing has no line.
    Grouped through `group_by_tag` on the group each record's arm falls in (none: the pooled arms)."""
    pooled_key = "pooled"
    grouped = _group_by_tag(
        [{**r, "set_apart_group": rule(r["arm"])} for r in records],
        tag_key="set_apart_group",
        untagged=pooled_key,
        summarize=lambda rows: {"arms": sorted({r["arm"] for r in rows}), **_line(rows)},
    )
    pooled = grouped.pop(pooled_key, None)
    return {
        "pooled": {k: v for k, v in pooled.items() if k != "arms"} if pooled else _line([]),
        "set_apart": dict(sorted(grouped.items())),
    }


def build_module_facts(module: str, session: str, db_path=None) -> dict:
    """One module's slice of a session, or a structured reason it could not be read."""
    spec = MODULES[module]
    db_path = db_path or _paths.module_db(module)
    if not db_path.exists():
        return {"ok": False, "reason": "ledger not found", "db": str(db_path)}

    conn = _ledgers.connect_ro(db_path)
    try:
        # The bounds are a pushdown hint, NOT a guarantee: the earnings reader deliberately does no
        # SQL date filtering, because closed_at is epoch seconds while the session is a local
        # calendar day and SQLite's date(...,'unixepoch') is UTC -- a SQL bound there would shift
        # evening closes into the wrong session. The orchestrator filters in Python afterwards and
        # so must we. Filtering on the returned `session` field is schema-agnostic and cannot drift
        # from whatever each reader decided a session was. (Caught by reconcile on its first run,
        # which is the entire reason that step exists.)
        closed = [
            r
            for r in _ledgers.READERS[spec["schema"]](conn, start=session, end=session)
            if r.get("session") == session
        ]
        # What was held at the close of THIS session, read from the ledger's own entry and exit
        # dates (`OPEN_AS_OF_READERS`), so a rebuild of a past session answers what it did on the
        # day, not from the book as it stands now. `carried` is what the session put on and held
        # past its close, as it always was.
        as_of_reader = _ledgers.OPEN_AS_OF_READERS[spec["schema"]]
        try:
            carried = [r for r in as_of_reader(conn, session) if r.get("session") == session]
        except sqlite3.Error:
            carried = []
        health = _guarded(HEALTH_READERS[module], conn, session)
        expected = _guarded(EXPECTED_READERS[module], conn, session)
        breaks = _measurement_breaks(conn)
        # Unbounded read: the suspicion is about how this session compares with the recent past,
        # so it needs the past. Cheap at these table sizes (MEIC's is the largest at ~2.6k rows).
        history = _ledgers.READERS[spec["schema"]](conn)
    finally:
        conn.close()

    suspected = _suspected_break(history, session)
    if suspected and breaks and session in breaks:
        suspected = None  # already journaled; nothing to flag

    totals = _summarize(closed)
    # A module with a set-apart rule (MEIC) states its return over the arms alone, the rest each on a
    # line of its own; its `results` stay the whole ledger, which the money table and reconcile read.
    grouping = _set_apart(closed, spec["set_apart"]) if "set_apart" in spec else {}
    return {
        "ok": True,
        "book": "paper",
        "settles_intraday": spec["settles_intraday"],
        "health": health,
        "results": {k: totals[k] for k in RESULT_FIELDS},
        # Where this module's slippage sits, stated even on a session with nothing closed, so a
        # reader never subtracts an in-gross measure or misses a charged cost.
        "slippage_basis": _ledgers.SLIPPAGE_BASIS[spec["schema"]],
        # The arms, kept because for MEIC and flies the comparison between them IS the experiment.
        "by_arm": _by_arm(closed),
        # ...and how much of the net above is ONE of them. A module total averages its arms, which
        # is exactly what hides the finding when the arms are the experiment. flies published
        # +6,748.01 for 2026-08-19 on a session where one seven-fill arm returned +7,828.42 and the
        # other twelve came to -1,080.41: the sign of the day was that arm's sign, and nothing said
        # so. `sign_flips_without_largest` is the field to read first — a total that changes sign
        # without its biggest contributor is a measurement of that arm, not of the module.
        # Keyed `arm` from v8; the sets written at v7 and below say `profile` here and in
        # `largest`, and `status_digest` takes both.
        "concentration": _ledgers.concentration(closed),
        "carried_overnight": {
            "positions": len(carried),
            # Known capital summed, unknown counted: None when nothing carried has a known capital.
            "capital_at_risk": (
                round(sum(r["capital"] for r in carried if r.get("capital") is not None), 2)
                if any(r.get("capital") is not None for r in carried)
                else None
            ),
            "capital_unknown": sum(1 for r in carried if r.get("capital") is None),
        },
        "return": grouping["pooled"]["return"] if grouping else _returns(closed),
        **grouping,
        "expected_vs_observed": expected,
        "sample": {**_sample(closed), "breaks": breaks, "suspected_break": suspected},
    }


def build(session: str, status: str = STATUS_PROVISIONAL, modules=None) -> dict:
    """The whole fact set for one session."""
    names = modules or list(MODULES)
    per_module = {name: build_module_facts(name, session) for name in names}
    readable = [m for m in per_module.values() if m.get("ok")]
    return {
        "session": session,
        "status": status,
        "fact_version": FACT_VERSION,
        "generated_at": datetime.now(UTC).isoformat(),
        # Deliberately no suite net. Three modules at these scales do not sum into anything
        # meaningful: on 2026-08-12 the combined figure was $82,629 of which MEIC was $80,102, so
        # the total tracked one module with noise attached and read as though it described three.
        "suite": {
            "closed": sum(m["results"]["closed"] for m in readable),
            "net_by_module": {n: m["results"]["net"] for n, m in per_module.items() if m.get("ok")},
            "modules_read": len(readable),
            "modules_unreadable": [n for n, m in per_module.items() if not m.get("ok")],
        },
        "modules": per_module,
    }


def write(facts: dict) -> object:
    """Write the fact set atomically. A reader must never see a half-written artifact."""
    return write_json_atomic(_paths.facts_path(facts["session"]), facts)


def read(session: str) -> dict | None:
    try:
        return json.loads(_paths.facts_path(session).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def sessions_with_activity(module: str, db_path=None) -> list[str]:
    """Every session this module has a closed trade for -- the backfill's work list."""
    spec = MODULES[module]
    db_path = db_path or _paths.module_db(module)
    if not db_path.exists():
        return []
    conn = _ledgers.connect_ro(db_path)
    try:
        records = _ledgers.READERS[spec["schema"]](conn)
    finally:
        conn.close()
    return sorted({r["session"] for r in records if r.get("session")})


def today() -> str:
    return date.today().isoformat()


def session_to_finalise(now: str | None = None) -> str:
    """The session a `--final` pass closes out: the trading day BEFORE `now`, never `now` itself.

    This package's contract is that session D is finalised on session D+1 — earnings opens before
    the close and settles the next morning, so D's numbers are not final until D+1. The final pass
    is scheduled at 10:15 ET, i.e. 45 minutes INTO session D+1, which makes "today" the one date it
    can never mean.

    It defaulted to today anyway until 2026-08-15, and the cost was not a late report but a wrong
    one. On 08-14 the 10:15 pass built that morning's 45-minute stub and stamped it `final`; the
    narrative's "final sessions only" guard reads the stamp, so it was defeated by a false one and
    wrote a note describing a session with nothing in it. The 16:30 provisional pass then replaced
    the JSON with the real day, and because a note is written once and frozen, it never caught up —
    leaving "nothing closed today" sitting under a page showing 645 closed trades. The same
    self-pointing pass is why 08-13 has no note at all: the morning that should have finalised it
    finalised 08-14 instead.
    """
    cursor = date.fromisoformat(now) if now else date.today()
    return _calendar.previous_trading_day(cursor).isoformat()
