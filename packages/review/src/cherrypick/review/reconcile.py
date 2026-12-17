"""Proof that the fact set can be trusted: check it against the ledgers it claims to summarise.

This is the load-bearing step of the whole package. A cross-module report is only worth reading if
its numbers reproduce the ones the modules themselves would give, and the way that guarantee is
usually lost is not a wrong formula but a silent scope difference -- a filter that drops rows, a
session boundary that shifts a trade into the wrong day, a status value nobody knew existed.

So this deliberately does NOT re-derive using the same readers the fact set used, which would only
prove the code equals itself. It counts and sums straight off each module's table with its own
independent SQL, then checks the totals match. Where they don't, it reports the delta rather than
failing, because a real discrepancy is a finding about the ledger and not merely a broken test.
"""

from __future__ import annotations

import sqlite3

from cherrypick.core import ledgers as _ledgers

from cherrypick.review import facts as _facts
from cherrypick.review import paths as _paths

# Independent SQL per schema: same question, different route than READERS took. Where the reader
# states each trade's cost to the cent (contango, weeklyput, automations, ladder), so does this.
_INDEPENDENT = {
    "meic": (
        "SELECT COUNT(*) n, COALESCE(SUM(pnl), 0) gross, COALESCE(SUM(fees), 0) cost "
        "FROM ic_trades WHERE exit_time IS NOT NULL AND substr(exit_time, 1, 10) = ?"
    ),
    "flies": (
        "SELECT COUNT(*) n, COALESCE(SUM(gross_pnl), 0) gross, COALESCE(SUM(fees), 0) cost "
        "FROM fly_positions WHERE status = 'settled' AND trade_date = ?{void}"
    ),
    "earnings": (
        "SELECT COUNT(*) n, COALESCE(SUM(pnl), 0) gross, "
        "COALESCE(SUM(COALESCE(entry_cost,0) + COALESCE(exit_cost,0)), 0) cost "
        "FROM trades WHERE closed_at IS NOT NULL "
        "AND date(closed_at, 'unixepoch', 'localtime') = ?"
    ),
    "calendars": (
        "SELECT COUNT(*) n, COALESCE(SUM(gross_pnl), 0) gross, COALESCE(SUM(fees), 0) cost "
        "FROM dc_positions WHERE status = 'closed' AND closed_session = ?"
    ),
    "pmcc": (
        "SELECT COUNT(*) n, COALESCE(SUM(gross_pnl), 0) gross, COALESCE(SUM(fees), 0) cost "
        "FROM pmcc_positions WHERE status = 'closed' AND closed_session = ?"
    ),
    "bwb": (
        "SELECT COUNT(*) n, COALESCE(SUM(gross_pnl), 0) gross, COALESCE(SUM(fees), 0) cost "
        "FROM bwb_positions WHERE status = 'closed' AND closed_session = ?"
    ),
    "curve": (
        "SELECT COUNT(*) n, COALESCE(SUM(gross_pnl), 0) gross, COALESCE(SUM(fees), 0) cost "
        "FROM curve_positions WHERE status = 'closed' AND closed_session = ?"
    ),
    "contango": (
        "SELECT COUNT(*) n, COALESCE(SUM(gross_pnl), 0) gross, "
        "COALESCE(SUM(ROUND(COALESCE(fees, 0) + COALESCE(slippage, 0), 2)), 0) cost "
        "FROM contango_positions WHERE status = 'closed' AND exit_session = ?"
    ),
    "weeklyput": (
        "SELECT COUNT(*) n, COALESCE(SUM(gross_pnl), 0) gross, "
        "COALESCE(SUM(ROUND(COALESCE(fees, 0) + COALESCE(settlement, 0) + COALESCE(slippage, 0), 2)), 0) "
        "cost "
        "FROM weeklyput_positions WHERE status = 'closed' AND settle_session = ?"
    ),
    "automations": (
        "SELECT COUNT(*) n, COALESCE(SUM(gross_pnl), 0) gross, "
        "COALESCE(SUM(ROUND(COALESCE(fees, 0) + COALESCE(settlement, 0) + COALESCE(slippage, 0), 2)), 0) "
        "cost "
        "FROM automations_positions WHERE status = 'closed' AND exit_session = ?"
    ),
    "ladder": (
        "SELECT COUNT(*) n, COALESCE(SUM(gross_pnl), 0) gross, "
        "COALESCE(SUM(ROUND(COALESCE(fees, 0) + COALESCE(settlement, 0) + COALESCE(slippage, 0), 2)), 0) "
        "cost "
        "FROM ladder_positions WHERE status = 'closed' AND sell_session = ?"
    ),
}

# Rows a module has voided: still `settled` with their P&L, but not evidence, so the fact set leaves
# them out (flies stamps `void_reason`). Applied only where the ledger has the column -- an older
# ledger has nothing voided -- and phrased here rather than borrowed from the reader, so it stays an
# independent route to the same scope.
_VOID = {"flies": ("fly_positions", "void_reason", " AND void_reason IS NULL")}

# Independent SQL for `carried_overnight.positions`: what the session put on and still held at its
# close. Each takes (session, session). Entered on the session, a status the ledger puts on its book,
# and either exited on a later session or not exited and not marked closed. The status rule is each
# schema's own: the four that write only open and closed count those two, the rest anything not
# cancelled. Spelled per table here, not through `core.ledgers`' as-of readers, for the reason above.
# meic and flies settle intraday and carry nothing.
_ANY_BUT_CANCELLED = "COALESCE(status, '') != 'cancelled'"
_OPEN_OR_CLOSED = "status IN ('open', 'closed')"
_CARRIED_TABLES = {
    "calendars": ("dc_positions", "entry_session", "closed_session", _ANY_BUT_CANCELLED),
    "pmcc": ("pmcc_positions", "entry_session", "closed_session", _ANY_BUT_CANCELLED),
    "bwb": ("bwb_positions", "entry_session", "closed_session", _ANY_BUT_CANCELLED),
    "curve": ("curve_positions", "entry_session", "closed_session", _ANY_BUT_CANCELLED),
    "contango": ("contango_positions", "entry_session", "exit_session", _OPEN_OR_CLOSED),
    "weeklyput": ("weeklyput_positions", "entry_session", "settle_session", _OPEN_OR_CLOSED),
    "automations": ("automations_positions", "entry_session", "exit_session", _OPEN_OR_CLOSED),
    "ladder": ("ladder_positions", "buy_session", "sell_session", _OPEN_OR_CLOSED),
}
_CARRIED = {
    module: (
        f"SELECT COUNT(*) n FROM {table} WHERE {entry} = ? AND {on_book} "
        f"AND ({exit_} > ? OR ({exit_} IS NULL AND COALESCE(status, '') != 'closed'))"
    )
    for module, (table, entry, exit_, on_book) in _CARRIED_TABLES.items()
}
# Earnings stores epochs; the session is the local calendar day, as its closed query above reads it.
_CARRIED["earnings"] = (
    "SELECT COUNT(*) n FROM trades WHERE date(opened_at, 'unixepoch', 'localtime') = ? "
    "AND (closed_at IS NULL OR date(closed_at, 'unixepoch', 'localtime') > ?)"
)

# Money is compared to the cent. Anything looser hides exactly the rounding drift worth catching.
TOLERANCE = 0.01


def _independent_totals(module: str, session: str) -> dict | None:
    if module not in _INDEPENDENT:
        # A module the fact set covers but this check has no independent route for yet: unchecked,
        # never a crash that hides every other module's reconciliation.
        return None
    db_path = _paths.module_db(module)
    if not db_path.exists():
        return None
    conn = _ledgers.connect_ro(db_path)
    try:
        void = ""
        if module in _VOID:
            table, column, clause = _VOID[module]
            if column in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
                void = clause
        row = conn.execute(_INDEPENDENT[module].replace("{void}", void), (session,)).fetchone()
        carried = None
        if module in _CARRIED:
            try:
                carried = conn.execute(_CARRIED[module], (session, session)).fetchone()["n"]
            except sqlite3.Error:
                carried = None  # an older ledger without the columns: carried unchecked, totals still
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    if row is None:
        return None
    out = {"closed": row["n"], "gross": round(row["gross"], 2), "cost": round(row["cost"], 2)}
    if carried is not None:
        out["carried"] = carried
    return out


def check_session(session: str, facts: dict | None = None) -> dict:
    """Compare one session's fact set against independently-computed totals."""
    facts = facts or _facts.read(session)
    if facts is None:
        return {"session": session, "ok": False, "reason": "no fact set written"}

    mismatches = []
    for module, spec in facts.get("modules", {}).items():
        if not spec.get("ok"):
            continue
        truth = _independent_totals(module, session)
        if truth is None:
            continue
        # `carried` is the carried block's position count; a set written before the block has none,
        # and is left unchecked on it.
        claimed = {**spec["results"], "carried": (spec.get("carried_overnight") or {}).get("positions")}
        for field in ("closed", "gross", "cost", "carried"):
            a, b = claimed.get(field), truth.get(field)
            if a is None or b is None:
                continue
            if abs(float(a) - float(b)) > TOLERANCE:
                mismatches.append(
                    {
                        "module": module,
                        "field": field,
                        "fact_set": a,
                        "ledger": b,
                        "delta": round(float(a) - float(b), 2),
                    }
                )
    return {"session": session, "ok": not mismatches, "mismatches": mismatches}


#: The most sets one pass rebuilds. A real correction touches a few sessions; a count past this is a
#: scope bug in the check or the fact set, which a rewrite of every file cannot fix.
REBUILD_LIMIT = 30


def rebuild_session(session: str) -> None:
    """Rebuild one session's final set and its render, as `build --session <day> --final` does. The
    carried block is read as of that session's close, so a rebuild gives the same answer on any day.

    A rebuild that would leave a module unreadable which the stored set had read is refused and the
    stored set stays: a ledger locked or mid-migration at 10:15 must not replace a good set with one
    that has lost that module's figures."""
    from cherrypick.review import render as _render

    built = _facts.build(session, status=_facts.STATUS_FINAL)
    stored = (_facts.read(session) or {}).get("modules") or {}
    lost = sorted(
        name
        for name, module in (built.get("modules") or {}).items()
        if not module.get("ok") and isinstance(stored.get(name), dict) and stored[name].get("ok")
    )
    if lost:
        raise RuntimeError(f"{', '.join(lost)} unreadable now; the stored set was kept")
    _facts.write(built)
    _render.write(session)


def run(since: str | None = None, today: str | None = None, rebuild: bool = False) -> dict:
    """Reconcile every written fact set. Returns the mismatches, not just a verdict.

    A session still trading is left out and named in `skipped`. Its provisional fact set is a
    snapshot (the status digest refreshes it hourly from 10:00 ET) and the ledger keeps moving, so
    the two disagree whenever a trade closes between the snapshot and the 10:15 final pass -- on
    2026-10-14 two earnings closes did, and the suite was told its review was wrong.

    With `rebuild`, a FINAL set that disagrees is rebuilt and checked again, so a ledger correction to
    a past session (the 11-19 ladder backfill, the 11-20 fee rewrite) is absorbed instead of warning
    every morning until someone rebuilds it by hand. Only what still disagrees afterwards is a
    failure; each rebuild is listed in `rebuilt`, with its error when it raised. The carried count is
    checked too, and a rebuild reads it as of the session's close (see `rebuild_session`), so a
    correction that changed what was carried is absorbed the same way. A provisional set is never
    rebuilt here (it is a snapshot, and stamping it final would be a claim about its session), nor are
    more than the `REBUILD_LIMIT` most recent in one pass. The notes (`eod-<day>.note.md`) are written
    once and stay as they were: a rebuilt set can move under a note that was written from the old one.
    """
    store = _paths.data_dir()
    if not store.exists():
        return {"ok": False, "reason": "no fact sets written yet"}
    sessions = sorted(p.stem.removeprefix("eod-") for p in store.glob("eod-*.json"))
    if since:
        sessions = [s for s in sessions if s >= since]
    today = today or _facts.today()
    skipped = [s for s in sessions if s >= today]
    sessions = [s for s in sessions if s < today]

    results = [check_session(s) for s in sessions]
    rebuilt: list[dict] = []
    if rebuild:
        todo = [
            r["session"]
            for r in results
            if not r["ok"] and (_facts.read(r["session"]) or {}).get("status") == _facts.STATUS_FINAL
        ]
        # The most recent first: a correction most plausibly touched a recent session, and a
        # standing mismatch in old ones must not fill every pass's slots.
        for session in todo[-REBUILD_LIMIT:]:
            try:
                rebuild_session(session)
                rebuilt.append({"session": session, "ok": True})
            except Exception as exc:  # noqa: BLE001 -- one bad session must not stop the rest
                rebuilt.append({"session": session, "ok": False, "error": f"{type(exc).__name__}: {exc}"})
        # Every attempt is checked again, a failed one too: the facts may have been written before a
        # later step (the render) raised, and the old mismatch would then be reported for a file that
        # no longer has it.
        again = {r["session"]: check_session(r["session"]) for r in rebuilt}
        results = [again.get(r["session"], r) for r in results]
    failures = [r for r in results if not r["ok"]]
    out = {
        "ok": not failures,
        "sessions_checked": len(results),
        "sessions_matching": len(results) - len(failures),
        "skipped": skipped,
        "failures": failures,
    }
    if rebuild:
        out["rebuilt"] = rebuilt
    return out
