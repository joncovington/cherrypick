"""The fact set's guarantees. Each of these encodes a mistake this suite has actually made."""

import json
import sqlite3

import pytest
from cherrypick.core import ledgers as _ledgers

from cherrypick.review import facts, reconcile, render


@pytest.fixture
def store(tmp_path, monkeypatch):
    """Point review's own home at a tmp path."""
    monkeypatch.setattr(facts._paths, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(reconcile._paths, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(facts._paths, "facts_path", lambda s: tmp_path / f"eod-{s}.json")
    monkeypatch.setattr(reconcile._facts, "read", facts.read)
    return tmp_path


def _earnings_db(path, rows):
    """An earnings ledger. closed_at is epoch seconds, which is the whole point of the
    session-filter regression below."""
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE trades (symbol TEXT, profile TEXT, strategy TEXT, pnl REAL, entry_cost REAL,"
        " exit_cost REAL, closed_at REAL, opened_at REAL, capital_at_risk REAL,"
        " entry_slippage REAL, exit_slippage REAL, entry_context TEXT)"
    )
    conn.executemany("INSERT INTO trades VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()


def _epoch(iso: str) -> float:
    from datetime import datetime

    return datetime.fromisoformat(iso).timestamp()


# --------------------------------------------------------------------------- session scoping


def test_a_session_only_counts_trades_that_closed_in_it(tmp_path, monkeypatch):
    """The regression the reconciliation caught on its first run. The earnings reader deliberately
    does no SQL date pushdown -- closed_at is epoch seconds and the session is a LOCAL day, so a
    SQL bound would shift evening closes into the wrong session. Trusting the reader's bounds
    silently reported every trade the book had ever closed as though it settled today."""
    db = tmp_path / "paper_trades.db"
    _earnings_db(
        db,
        [
            (
                "CSCO",
                "p",
                "iron_fly",
                100.0,
                5.0,
                5.0,
                _epoch("2026-08-12 15:00"),
                0,
                1000.0,
                None,
                None,
                None,
            ),
            (
                "AMAT",
                "p",
                "iron_fly",
                999.0,
                5.0,
                5.0,
                _epoch("2026-08-05 15:00"),
                0,
                1000.0,
                None,
                None,
                None,
            ),
        ],
    )
    got = facts.build_module_facts("earnings", "2026-08-12", db_path=db)
    assert got["results"]["closed"] == 1
    assert got["results"]["gross"] == 100.0


# --------------------------------------------------------------------------- none is not zero


def test_unrecorded_capital_is_null_not_zero(tmp_path):
    """46 of the paper book's 64 trades predate the slippage columns. Averaging 'not recorded' as
    zero is what made the cost model look 90% cheaper than it is."""
    db = tmp_path / "paper_trades.db"
    _earnings_db(
        db, [("X", "p", "iron_fly", 10.0, 1.0, 1.0, _epoch("2026-08-12 15:00"), 0, None, None, None, None)]
    )
    got = facts.build_module_facts("earnings", "2026-08-12", db_path=db)
    assert got["return"]["capital_at_risk"] is None
    assert got["return"]["on_max_risk"] is None


def test_return_on_deployed_is_not_an_alias_for_return_on_risk(tmp_path):
    """For a defined-risk spread the broker's margin IS the max loss, so publishing one number
    under two headings would manufacture a distinction that does not exist."""
    db = tmp_path / "paper_trades.db"
    _earnings_db(
        db, [("X", "p", "iron_fly", 100.0, 0.0, 0.0, _epoch("2026-08-12 15:00"), 0, 1000.0, None, None, None)]
    )
    got = facts.build_module_facts("earnings", "2026-08-12", db_path=db)
    assert got["return"]["on_max_risk"] == pytest.approx(0.1)
    assert got["return"]["on_deployed"] is None


# --------------------------------------------------------------------------- sample honesty


def test_effective_sample_counts_events_not_rows():
    """673 MEIC trades on one session and one symbol are one market day, not 673 observations.
    Reading the raw count as the sample is how 64 earnings trades got read as 64 independent
    events when they are ~14."""
    records = [{"session": "2026-08-12", "symbol": "SPX"} for _ in range(673)]
    assert facts._sample(records) == {"n": 673, "effective_n": 1, "single_event": True}


def test_effective_sample_separates_distinct_symbols_and_days():
    records = [
        {"session": "2026-08-12", "symbol": "CSCO"},
        {"session": "2026-08-12", "symbol": "CSCO"},
        {"session": "2026-08-12", "symbol": "AMAT"},
        {"session": "2026-08-11", "symbol": "CSCO"},
    ]
    assert facts._sample(records) == {"n": 4, "effective_n": 3, "single_event": False}


# --------------------------------------------------------------------------- health.entries
def test_health_entries_count_positions_opened_this_session_not_closed_in_it(tmp_path):
    """`results.closed` answers the settled half; for a multi-day module the two populations are
    different, and the digest asked for the opened half. opened_at is epoch seconds, read with the
    same 'localtime' modifier _earnings_expected already uses."""
    db = tmp_path / "paper_trades.db"
    _earnings_db(
        db,
        [
            # opened today, still open
            (
                "NVDA",
                "p",
                "iron_fly",
                None,
                5.0,
                None,
                None,
                _epoch("2026-08-12 15:50"),
                1000.0,
                None,
                None,
                None,
            ),
            # opened a week ago, closed today — an entry for THAT session, not this one
            (
                "AMAT",
                "p",
                "iron_fly",
                50.0,
                5.0,
                5.0,
                _epoch("2026-08-12 09:45"),
                _epoch("2026-08-05 15:50"),
                1000.0,
                None,
                None,
                None,
            ),
        ],
    )
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    health = facts._earnings_health(conn, "2026-08-12")
    conn.close()
    assert health["entries"] == 1


def test_health_entries_are_null_when_the_table_is_absent_and_zero_when_it_is_empty(tmp_path):
    """The null-is-not-zero rule applied to entries: None claims the ledger cannot answer, 0 claims
    it answered 'none yet' — and a broken input must not render as a quiet day."""
    db = tmp_path / "empty.db"
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    assert facts._meic_health(conn, "2026-08-12")["entries"] is None
    conn.execute("CREATE TABLE ic_trades (trade_date TEXT)")
    assert facts._meic_health(conn, "2026-08-12")["entries"] == 0
    conn.close()


def test_flies_health_splits_entries_from_completions_and_skips_voids(tmp_path):
    """Entered vs completed is flies' own lifecycle split: a position is one leg of a two-stage
    structure until it completes into a fly (kind='fly', the trade notifier's completion rule).
    Voided rows are neither."""
    db = tmp_path / "flies.db"
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE fly_positions (trade_date TEXT, kind TEXT, void_reason TEXT)")
    conn.executemany(
        "INSERT INTO fly_positions VALUES (?,?,?)",
        [
            ("2026-08-12", "spread", None),  # entered, awaiting completion
            ("2026-08-12", "fly", None),  # entered and completed
            ("2026-08-12", "fly", None),
            ("2026-08-12", "fly", "stale quotes"),  # voided — neither
            ("2026-08-11", "fly", None),  # yesterday's
        ],
    )
    health = facts._flies_health(conn, "2026-08-12")
    conn.close()
    assert health["entries"] == 3
    assert health["completions"] == 2


# --------------------------------------------------------------------------- measurement breaks


def test_a_module_without_break_tracking_reports_none_not_empty(tmp_path):
    """None and [] are different claims: [] is a module that tracks breaks and has none, None is a
    module that does not track them -- and a trend line through the second is only as good as the
    assumption that nothing changed underneath it. flies has no such table."""
    db = tmp_path / "paper_trades.db"
    _earnings_db(db, [])
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    assert facts._measurement_breaks(conn) is None
    conn.execute("CREATE TABLE measurement_breaks (break_date TEXT)")
    conn.commit()
    assert facts._measurement_breaks(conn) == []
    conn.close()


def test_breaks_are_deduped(tmp_path):
    """One date recorded under three keys is still one break."""
    db = tmp_path / "paper_trades.db"
    _earnings_db(db, [])
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE measurement_breaks (break_date TEXT)")
    conn.executemany("INSERT INTO measurement_breaks VALUES (?)", [("2026-08-12",)] * 3)
    conn.commit()
    assert facts._measurement_breaks(conn) == ["2026-08-12"]
    conn.close()


def test_a_first_list_of_the_same_funds_is_no_break(tmp_path):
    conn = sqlite3.connect(tmp_path / "x.db")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE measurement_breaks (break_date TEXT, key TEXT, old_value TEXT, new_value TEXT)"
    )
    conn.executemany(
        "INSERT INTO measurement_breaks VALUES (?, ?, ?, ?)",
        [("2026-11-16", "symbols:once", "TQQQ", "TQQQ"), ("2026-11-17", "symbols:once", "TQQQ", "SOXL")],
    )
    assert facts._measurement_breaks(conn) == ["2026-11-17"]
    conn.close()


# --------------------------------------------------------------------------- artifact


def test_a_missing_ledger_is_a_reason_not_a_crash(tmp_path):
    got = facts.build_module_facts("earnings", "2026-08-12", db_path=tmp_path / "nope.db")
    assert got["ok"] is False and got["reason"] == "ledger not found"


def test_the_fact_set_is_versioned_and_status_tagged(store, monkeypatch):
    monkeypatch.setattr(facts, "build_module_facts", lambda m, s, db_path=None: {"ok": False, "reason": "x"})
    built = facts.build("2026-08-12", status=facts.STATUS_FINAL)
    assert built["fact_version"] == facts.FACT_VERSION
    assert built["status"] == "final"
    # Driven off MODULES, not a literal: the literal version of this list went stale the day bwb
    # and curve landed, which is the same failure the fact set itself had.
    assert built["suite"]["modules_unreadable"] == list(facts.MODULES)


def test_writing_is_atomic_and_round_trips(store, monkeypatch):
    monkeypatch.setattr(facts, "build_module_facts", lambda m, s, db_path=None: {"ok": False, "reason": "x"})
    built = facts.build("2026-08-12")
    target = facts.write(built)
    assert json.loads(target.read_text(encoding="utf-8"))["session"] == "2026-08-12"
    assert not list(store.glob("*.tmp"))


# --------------------------------------------------------------------------- reconciliation


def test_reconcile_reports_a_mismatch_rather_than_just_failing(store, monkeypatch):
    """A discrepancy is a finding about the ledger, not merely a broken assertion -- so it carries
    both numbers and the delta."""
    facts.write(
        {
            "session": "2026-08-12",
            "modules": {"earnings": {"ok": True, "results": {"closed": 5, "gross": 100.0, "cost": 10.0}}},
        }
    )
    monkeypatch.setattr(
        reconcile, "_independent_totals", lambda m, s: {"closed": 5, "gross": 100.0, "cost": 4.0}
    )
    got = reconcile.check_session("2026-08-12")
    assert got["ok"] is False
    assert got["mismatches"] == [
        {"module": "earnings", "field": "cost", "fact_set": 10.0, "ledger": 4.0, "delta": 6.0}
    ]


def test_reconcile_passes_when_the_ledger_agrees(store, monkeypatch):
    facts.write(
        {
            "session": "2026-08-12",
            "modules": {"earnings": {"ok": True, "results": {"closed": 5, "gross": 100.0, "cost": 10.0}}},
        }
    )
    monkeypatch.setattr(
        reconcile, "_independent_totals", lambda m, s: {"closed": 5, "gross": 100.0, "cost": 10.0}
    )
    assert reconcile.check_session("2026-08-12")["ok"] is True


@pytest.mark.parametrize("with_column", [True, False])
def test_a_voided_flies_row_is_out_of_the_fact_set_and_the_reconcile_alike(
    store, tmp_path, monkeypatch, with_column
):
    """flies voids a row by stamping `void_reason` and leaving it settled with its P&L (the 10-08
    outage: 22 paper rows). The fact set leaves it out, so the independent count must too, or every
    voided session reconciles as a mismatch; a ledger older than the column reads whole."""
    db = tmp_path / "flies.db"
    conn = sqlite3.connect(db)
    void = ", void_reason TEXT" if with_column else ""
    conn.execute(
        "CREATE TABLE fly_positions (symbol TEXT, arm TEXT, entry_mode TEXT, kind TEXT, gross_pnl REAL, "
        f"fees REAL, trade_date TEXT, status TEXT{void})"
    )
    rows = [("SPX", "control", "legged", "fly", 50.0, 5.0, "2026-10-08", "settled")]
    if with_column:
        rows = [r + (None,) for r in rows] + [
            ("SPX", "control", "legged", "fly", -80.0, 7.0, "2026-10-08", "settled", "outage")
        ]
    conn.executemany(f"INSERT INTO fly_positions VALUES ({', '.join('?' * len(rows[0]))})", rows)
    conn.commit()
    conn.close()
    monkeypatch.setattr(facts._paths, "module_db", lambda module, filename="paper_trades.db": db)

    facts.write(facts.build("2026-10-08", modules=["flies"]))
    assert facts.read("2026-10-08")["modules"]["flies"]["results"]["closed"] == 1
    assert reconcile.check_session("2026-10-08") == {"session": "2026-10-08", "ok": True, "mismatches": []}


# --------------------------------------------------------------------------- reconcile --rebuild (#1343)


def _earnings_closed_trade(tmp_path, monkeypatch, exit_cost=5.0):
    """An earnings ledger with one trade closed in 2026-10-23, and the store pointed at it."""
    db = tmp_path / "paper_trades.db"
    closed = _epoch("2026-10-23T12:00:00")
    row = ("CSCO", "p", "iron_fly", 100.0, 5.0, exit_cost, closed, closed - 3600, 351.0, None, None, None)
    _earnings_db(db, [row])
    absent = tmp_path / "no-such-ledger.db"  # every other module reads as "ledger not found"
    monkeypatch.setattr(
        facts._paths,
        "module_db",
        lambda module, filename="paper_trades.db": db if module == "earnings" else absent,
    )
    monkeypatch.setattr(render, "write", lambda session: None)  # the markdown is not under test here
    return db


def _write_final_earnings_set(session="2026-10-23"):
    facts.write(facts.build(session, status=facts.STATUS_FINAL, modules=["earnings"]))


def _correct_the_ledger(db, exit_cost):
    conn = sqlite3.connect(db)
    conn.execute("UPDATE trades SET exit_cost = ?", (exit_cost,))
    conn.commit()
    conn.close()


def test_a_ledger_correction_to_a_final_set_is_rebuilt_and_no_longer_a_failure(store, tmp_path, monkeypatch):
    """2026-11-20: a fee rewrite after the sets were final made every morning's reconcile warn until
    someone rebuilt each session by hand. With `rebuild` the disagreeing final set is rebuilt, checked
    again, and only what still disagrees is a failure."""
    db = _earnings_closed_trade(tmp_path, monkeypatch)
    _write_final_earnings_set()
    assert reconcile.run(today="2026-10-30")["ok"] is True

    _correct_the_ledger(db, exit_cost=9.0)
    stale = reconcile.run(today="2026-10-30")
    assert stale["ok"] is False and [f["session"] for f in stale["failures"]] == ["2026-10-23"]
    assert "rebuilt" not in stale  # without the flag nothing is rewritten

    got = reconcile.run(today="2026-10-30", rebuild=True)
    assert got["ok"] is True and got["failures"] == []
    assert got["rebuilt"] == [{"session": "2026-10-23", "ok": True}]
    assert facts.read("2026-10-23")["modules"]["earnings"]["results"]["cost"] == pytest.approx(14.0)


def test_a_rebuild_rewrites_a_wrong_carried_block_from_the_ledger(store, tmp_path, monkeypatch):
    """A carried block already wrong stays wrong under a keep-what-was-stored rebuild (#1042); read as
    of the session's close, the rebuild corrects it. This session's one trade opened and closed the
    same day, so nothing was held past the close."""
    db = _earnings_closed_trade(tmp_path, monkeypatch)
    _write_final_earnings_set()
    stored = facts.read("2026-10-23")
    stored["modules"]["earnings"]["carried_overnight"] = {"positions": 3, "capital_at_risk": 900.0}
    facts.write(stored)

    _correct_the_ledger(db, exit_cost=9.0)
    reconcile.run(today="2026-10-30", rebuild=True)
    module = facts.read("2026-10-23")["modules"]["earnings"]
    assert module["carried_overnight"] == {"positions": 0, "capital_at_risk": None, "capital_unknown": 0}


def test_a_rebuild_that_would_lose_a_module_is_refused_and_the_stored_set_stays(store, tmp_path, monkeypatch):
    """A ledger locked or mid-migration at 10:15 reads as an unreadable module; writing that over a
    good final set would drop the module's figures, and the comparison with them."""
    db = _earnings_closed_trade(tmp_path, monkeypatch)
    _write_final_earnings_set()
    before = facts.read("2026-10-23")
    _correct_the_ledger(db, exit_cost=9.0)
    # The check still reads the corrected ledger; the build, a moment later, cannot open it.
    monkeypatch.setattr(
        reconcile, "_independent_totals", lambda m, s: {"closed": 1, "gross": 100.0, "cost": 14.0}
    )
    monkeypatch.setattr(
        facts._paths, "module_db", lambda module, filename="paper_trades.db": tmp_path / "locked-or-gone.db"
    )
    got = reconcile.run(today="2026-10-30", rebuild=True)
    assert got["rebuilt"][0]["ok"] is False and "earnings unreadable now" in got["rebuilt"][0]["error"]
    assert facts.read("2026-10-23") == before


def test_a_rebuild_whose_render_raises_is_checked_again_against_what_was_written(
    store, tmp_path, monkeypatch
):
    """The facts are written before the render. If the render then raises, the set on disk already
    matches the ledger, so the old mismatch must not be reported for it."""
    db = _earnings_closed_trade(tmp_path, monkeypatch)
    _write_final_earnings_set()
    _correct_the_ledger(db, exit_cost=9.0)

    def broken(session):
        raise RuntimeError("template")

    monkeypatch.setattr(render, "write", broken)
    got = reconcile.run(today="2026-10-30", rebuild=True)
    assert got["rebuilt"][0]["ok"] is False
    assert got["ok"] is True and got["failures"] == []


def test_a_provisional_set_is_never_rebuilt_by_reconcile(store, tmp_path, monkeypatch):
    db = _earnings_closed_trade(tmp_path, monkeypatch)
    facts.write(facts.build("2026-10-23", status=facts.STATUS_PROVISIONAL, modules=["earnings"]))
    _correct_the_ledger(db, exit_cost=9.0)
    got = reconcile.run(today="2026-10-30", rebuild=True)
    assert got["ok"] is False and got["rebuilt"] == []
    assert facts.read("2026-10-23")["status"] == facts.STATUS_PROVISIONAL


def test_a_rebuild_that_raises_is_listed_and_the_rest_go_on(store, tmp_path, monkeypatch):
    db = _earnings_closed_trade(tmp_path, monkeypatch)
    for session in ("2026-10-22", "2026-10-23"):
        facts.write(
            {
                "session": session,
                "status": "final",
                "modules": {"earnings": {"ok": True, "results": {"closed": 9}}},
            }
        )
    _correct_the_ledger(db, exit_cost=9.0)

    real = reconcile.rebuild_session

    def flaky(session):
        if session == "2026-10-22":
            raise RuntimeError("boom")
        real(session)

    monkeypatch.setattr(reconcile, "rebuild_session", flaky)
    got = reconcile.run(today="2026-10-30", rebuild=True)
    by_session = {r["session"]: r for r in got["rebuilt"]}
    assert by_session["2026-10-22"] == {"session": "2026-10-22", "ok": False, "error": "RuntimeError: boom"}
    assert by_session["2026-10-23"]["ok"] is True
    assert [f["session"] for f in got["failures"]] == ["2026-10-22"]


def test_a_pass_rebuilds_no_more_than_the_limit(store, tmp_path, monkeypatch):
    _earnings_closed_trade(tmp_path, monkeypatch)
    for session in ("2026-10-21", "2026-10-22", "2026-10-23"):
        facts.write(
            {
                "session": session,
                "status": "final",
                "modules": {"earnings": {"ok": True, "results": {"closed": 9}}},
            }
        )
    monkeypatch.setattr(reconcile, "REBUILD_LIMIT", 1)
    monkeypatch.setattr(reconcile, "rebuild_session", lambda session: None)
    got = reconcile.run(today="2026-10-30", rebuild=True)
    assert [r["session"] for r in got["rebuilt"]] == ["2026-10-23"]  # the most recent, not the oldest


# --------------------------------------------------------------------------- carried as of the close (#1042)


def _earnings_book(tmp_path, monkeypatch):
    """An earnings ledger with four trades around session 2026-10-23: one opened that afternoon and
    settled the next morning (held at the close), one opened and closed within it, one still open that
    was opened the day after, and one opened and closed the days after. Every one of the last three
    reads wrong from the book as it stands today, or says nothing about what the 23rd held."""
    db = tmp_path / "paper_trades.db"

    def row(symbol, pnl, entry_cost, exit_cost, closed, opened, capital):
        stamp = lambda iso: None if iso is None else _epoch(iso)  # noqa: E731
        return (symbol, "p", "iron_fly", pnl, entry_cost, exit_cost, stamp(closed), stamp(opened), capital,
                None, None, None)  # fmt: skip

    _earnings_db(
        db,
        [
            row("HELD", 40.0, 5.0, 5.0, "2026-10-24T10:00:00", "2026-10-23T15:30:00", 351.0),
            row("SAME", 10.0, 5.0, 5.0, "2026-10-23T15:50:00", "2026-10-23T12:00:00", 200.0),
            row("LATER", None, 5.0, None, None, "2026-10-26T15:30:00", 500.0),
            row("GONE", 30.0, 5.0, 5.0, "2026-10-27T10:00:00", "2026-10-26T15:30:00", 700.0),
        ],
    )
    monkeypatch.setattr(facts._paths, "module_db", lambda module, filename="paper_trades.db": db)
    return db


def test_a_past_session_carries_what_it_held_at_its_close_not_the_book_as_it_stands(
    store, tmp_path, monkeypatch
):
    """2026-11-13: a rebuild of pmcc's final sets turned 2 positions and $17,215 at risk into 0 and null,
    because the carried positions were read from today's book and these had closed since. Read as of
    the close: the trade opened that afternoon and settled the next morning is carried, the one closed
    within the session is not, and neither is anything opened after it."""
    _earnings_book(tmp_path, monkeypatch)
    built = facts.build("2026-10-23", status=facts.STATUS_FINAL, modules=["earnings"])
    assert built["modules"]["earnings"]["carried_overnight"] == {
        "positions": 1,
        "capital_at_risk": 351.0,
        "capital_unknown": 0,
    }
    # The same answer from a rebuild, with a set already stored (the stopgap this replaced kept it).
    facts.write(built)
    rebuilt = facts.build("2026-10-23", status=facts.STATUS_FINAL, modules=["earnings"])
    assert (
        rebuilt["modules"]["earnings"]["carried_overnight"]
        == built["modules"]["earnings"]["carried_overnight"]
    )
    assert "carried_overnight_kept_from" not in rebuilt["modules"]["earnings"]


def test_the_carried_block_follows_the_ledger_when_it_is_corrected(store, tmp_path, monkeypatch):
    """The two gaps the stored-block stopgap left (#1042): a correction that changes what was carried,
    and a block that was already wrong."""
    db = _earnings_book(tmp_path, monkeypatch)
    facts.write(facts.build("2026-10-23", status=facts.STATUS_FINAL, modules=["earnings"]))
    stored = facts.read("2026-10-23")
    stored["modules"]["earnings"]["carried_overnight"] = {"positions": 7, "capital_at_risk": 1.0}
    facts.write(stored)

    conn = sqlite3.connect(db)  # a backfill: SAME was in fact still open at the close
    conn.execute("UPDATE trades SET closed_at = ? WHERE symbol = 'SAME'", (_epoch("2026-10-26T10:00:00"),))
    conn.commit()
    conn.close()

    carried = facts.build("2026-10-23", status=facts.STATUS_FINAL, modules=["earnings"])["modules"][
        "earnings"
    ]["carried_overnight"]
    assert carried == {"positions": 2, "capital_at_risk": 551.0, "capital_unknown": 0}


def test_reconcile_finds_a_carried_count_the_ledger_does_not_hold_and_a_rebuild_repairs_it(
    store, tmp_path, monkeypatch
):
    """#1042: the reconcile never looked at `carried_overnight`, so the 11-13 rebuilds that turned carried
    positions into 0 passed it, and so did 53 older sets an earlier rebuild had zeroed. The totals here
    agree; only the carried count is wrong, and the check names it."""
    db = _earnings_book(tmp_path, monkeypatch)
    absent = tmp_path / "no-such-ledger.db"  # the rebuild reads every module; the rest are not found
    monkeypatch.setattr(
        facts._paths,
        "module_db",
        lambda module, filename="paper_trades.db": db if module == "earnings" else absent,
    )
    monkeypatch.setattr(render, "write", lambda session: None)
    facts.write(facts.build("2026-10-23", status=facts.STATUS_FINAL, modules=["earnings"]))
    assert reconcile.check_session("2026-10-23")["ok"] is True

    stored = facts.read("2026-10-23")
    stored["modules"]["earnings"]["carried_overnight"] = {"positions": 0, "capital_at_risk": None}
    facts.write(stored)
    got = reconcile.check_session("2026-10-23")
    assert got["mismatches"] == [
        {"module": "earnings", "field": "carried", "fact_set": 0, "ledger": 1, "delta": -1.0}
    ]

    fixed = reconcile.run(today="2026-10-30", rebuild=True)
    assert fixed["ok"] is True and fixed["rebuilt"] == [{"session": "2026-10-23", "ok": True}]
    assert facts.read("2026-10-23")["modules"]["earnings"]["carried_overnight"]["positions"] == 1


def test_a_set_written_before_the_carried_block_is_unchecked_on_it(store, tmp_path, monkeypatch):
    _earnings_book(tmp_path, monkeypatch)
    built = facts.build("2026-10-23", status=facts.STATUS_FINAL, modules=["earnings"])
    del built["modules"]["earnings"]["carried_overnight"]
    facts.write(built)
    assert reconcile.check_session("2026-10-23")["ok"] is True


#: Every column a table schema's as-of reader or reconcile query reads, beside the entry and exit ones.
_CARRIED_FIXTURE_COLUMNS = (
    "arm TEXT, symbol TEXT, quantity INTEGER, strike REAL, shares REAL, entry_mid REAL, entry_max_loss REAL,"
    " capital REAL, entry_value REAL, structure TEXT, entry_debit REAL, net_debit REAL,"
    " gross_pnl REAL, fees REAL, settlement REAL, slippage REAL"
)


@pytest.mark.parametrize("module", sorted(reconcile._CARRIED_TABLES))
def test_the_carried_sql_agrees_with_the_as_of_reader_on_every_table_schema(module, tmp_path, monkeypatch):
    """Each table schema's route: entered on the session, on its book, and exited later or not yet. A row
    settled on the session, one entered the day before, a cancelled entry and a closed row that never
    recorded its exit session are not carried. A status the schema does not write (`short_settled` on a
    schema that writes only open and closed) is carried only where the reader says so. The count must
    equal the as-of reader's, which also catches a table or column misspelled in `_CARRIED_TABLES`."""
    table, entry, exit_, on_book = reconcile._CARRIED_TABLES[module]
    db = tmp_path / "paper_trades.db"
    conn = sqlite3.connect(db)
    conn.execute(
        f"CREATE TABLE {table} (status TEXT, {entry} TEXT, {exit_} TEXT, {_CARRIED_FIXTURE_COLUMNS})"
    )
    conn.executemany(
        f"INSERT INTO {table} (status, {entry}, {exit_}, arm, symbol, quantity, strike, shares, entry_mid,"
        " entry_max_loss, capital, entry_value, structure, entry_debit, net_debit, gross_pnl, fees,"
        " settlement, slippage)"
        " VALUES (?, ?, ?, 'a', 'SPY', 1, 600, 10, 1, 100, 100, 100, 's', 1, 1, 0, 0, 0, 0)",
        [
            ("closed", "2026-10-23", "2026-10-30"),  # held past the close, settled since
            ("open", "2026-10-23", None),  # held and still open
            ("short_settled", "2026-10-23", None),  # on the book where the schema writes it
            ("closed", "2026-10-23", "2026-10-23"),  # gone by the close
            ("open", "2026-10-22", None),  # carried by the 22nd, not the 23rd
            ("cancelled", "2026-10-23", None),  # never a position
            ("closed", "2026-10-23", None),  # closed with no exit session: cannot be placed
        ],
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(reconcile._paths, "module_db", lambda module, filename="paper_trades.db": db)

    ro = _ledgers.connect_ro(db)
    try:
        held = _ledgers.OPEN_AS_OF_READERS[facts.MODULES[module]["schema"]](ro, "2026-10-23")
    finally:
        ro.close()
    expected = 3 if on_book == reconcile._ANY_BUT_CANCELLED else 2
    assert len([r for r in held if r["session"] == "2026-10-23"]) == expected
    assert reconcile._independent_totals(module, "2026-10-23")["carried"] == expected


def test_reconcile_says_so_when_there_is_no_fact_set(store):
    assert reconcile.check_session("1999-01-01")["ok"] is False


def test_reconcile_leaves_out_the_session_still_trading(store, monkeypatch):
    """2026-10-14: the status digest wrote today's provisional set at 10:00, two earnings trades
    closed, and the 10:15 final pass reported today as disagreeing with its ledger. A closed
    session is still checked; the open one is named, not judged."""
    for session in ("2026-10-13", "2026-10-14"):
        facts.write(
            {
                "session": session,
                "modules": {"earnings": {"ok": True, "results": {"closed": 0, "gross": 0, "cost": 0}}},
            }
        )
    monkeypatch.setattr(
        reconcile, "_independent_totals", lambda m, s: {"closed": 2, "gross": -836.0, "cost": 48.54}
    )
    got = reconcile.run(today="2026-10-14")
    assert got["skipped"] == ["2026-10-14"]
    assert [f["session"] for f in got["failures"]] == ["2026-10-13"]


# --------------------------------------------------------------------------- which session --final closes
def test_a_final_pass_closes_out_the_prior_trading_day_never_today():
    """The bug that put "nothing closed today" under a page showing 645 closed trades.

    `--final` runs at 10:15 ET, 45 minutes INTO the next session, and its job is to close out the
    PREVIOUS one — earnings settles overnight, so session D is not final until D+1. It defaulted to
    today instead, stamped a 45-minute stub `final`, and that false stamp defeated the narrative's
    own "final sessions only" guard.
    """
    # Wednesday 2026-08-12 -> Tuesday. A plain weekday step, no weekend involved.
    assert facts.session_to_finalise("2026-08-12") == "2026-08-11"
    # Monday 2026-08-17 -> Friday: the weekend is skipped, so Friday is not left unfinalised.
    assert facts.session_to_finalise("2026-08-17") == "2026-08-14"
    # Never the day it was asked about, which is the one answer it can never be.
    for day in ("2026-08-11", "2026-08-12", "2026-08-13", "2026-08-14", "2026-08-17"):
        assert facts.session_to_finalise(day) != day


def test_the_final_default_is_a_trading_day_even_when_run_on_a_weekend():
    """A manual `build --final` on a Saturday must still name a real session."""
    assert facts.session_to_finalise("2026-08-15") == "2026-08-14"  # Saturday -> Friday
    assert facts.session_to_finalise("2026-08-16") == "2026-08-14"  # Sunday   -> Friday


def test_module_facts_report_how_much_of_the_net_rests_on_one_arm():
    """A module total averages its arms, which is what hides the finding when the arms ARE the
    experiment. flies published +6,748.01 for 2026-08-19 on a session where one seven-fill arm
    returned +7,828.42 and the other twelve came to -1,080.41 — the sign of the day was that arm's
    sign, and nothing in the published facts said so.

    Called the way facts.py calls it: records arrive keyed `arm`, and the block is emitted keyed
    `profile`, which is the spelling the persisted fact set has always used."""
    records = [
        {"arm": "width-10", "net_pnl": 7828.42, "session": "2026-08-19"},
        *({"arm": f"other-{i}", "net_pnl": -1080.41 / 12, "session": "2026-08-19"} for i in range(12)),
    ]
    out = _ledgers.concentration(records, out="profile")

    assert out["sign_flips_without_largest"] is True
    assert out["largest"]["profile"] == "width-10"
    assert out["net_excluding_largest"] == pytest.approx(-1080.41, abs=0.01)


def test_the_fact_set_carries_the_concentration_block():
    """Guards the wiring, not the arithmetic: the helper is tested in core, and a fact set that
    computes it and forgets to publish it is the failure mode this catches."""
    import inspect

    from cherrypick.review import facts as facts_mod

    source = inspect.getsource(facts_mod.build_module_facts)
    assert '"concentration"' in source
    assert "_ledgers.concentration(" in source


# --------------------------------------------------------------------------- expected readers vs the schema


def _ledger(create: str, insert: str, row: tuple) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(create)
    conn.execute(insert, row)
    return conn


def test_pmcc_held_long_expectation_is_each_short_s_extrinsic_sold_against_captured():
    """Control retired 2026-10-06, so pmcc's only weekly realisation is now the held-long short: it
    sells extrinsic (premium less intrinsic at the sale spot) and keeps what is not left at the close.
    Held-long is read off the ledger's own long DTE at entry, not off arm names."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE pmcc_positions (position_id TEXT, arm TEXT, status TEXT, closed_session TEXT,"
        " entry_session TEXT, entry_weekly_yield_pct REAL, gross_pnl REAL, fees REAL, net_debit REAL,"
        " quantity INTEGER, entry_long_dte INTEGER);"
        "CREATE TABLE pmcc_legs (position_id TEXT, leg_role TEXT, status TEXT, strike REAL, entry_mid REAL,"
        " entry_spot REAL, close_value REAL, close_spot REAL, closed_at TEXT);"
    )
    conn.execute(
        "INSERT INTO pmcc_positions VALUES ('S', 'shield', 'open', NULL, '2026-10-05', NULL, NULL,"
        " NULL, 230.0, 1, 347)"
    )
    conn.execute(
        "INSERT INTO pmcc_positions VALUES ('W', 'control', 'closed', '2026-10-16', '2026-10-05',"
        " 0.02, 50.0, 5.0, 40.0, 1, 18)"
    )
    # Sold the 765 at 12.20 with spot 773 (intrinsic 8.00, extrinsic 4.20); bought back at 4.00 with
    # spot 768.50 (intrinsic 3.50, extrinsic 0.50 left): 3.70 captured.
    conn.execute(
        "INSERT INTO pmcc_legs VALUES ('S', 'short_call_1', 'closed', 765, 12.20, 773.0, 4.00,"
        " 768.5, '2026-10-16T15:00:02-04:00')"
    )
    conn.execute(
        "INSERT INTO pmcc_legs VALUES ('W', 'short_call_1', 'closed', 750, 5.0, 750.0, 0.0,"
        " 740.0, '2026-10-16T16:20:00-04:00')"
    )
    got = facts._pmcc_expected(conn, "2026-10-16")
    assert got["basis"] == "held_long_short_extrinsic_sold_vs_captured"
    assert got["shorts_closed"] == 1  # the control leg is not a held-long short
    assert got["expected"] == pytest.approx(4.20 / 773.0)
    assert got["observed"] == pytest.approx((4.20 - 0.50) / 773.0)  # 4.00 - 3.50 left at the close


def test_expected_readers_filter_on_arm_the_column_the_ledgers_actually_have():
    """All four filtered on `book` for eleven days after the 2026-09-23 rename to `arm`. The
    ledgers have no `book` column, `_rows` swallowed the error as "no such table", and every
    session's expectation for these modules read as "nothing closed"."""
    # Ledger-shaped since 2026-10-12, when these readers moved onto core.ledgers' records.
    pmcc = _ledger(
        "CREATE TABLE pmcc_positions (symbol TEXT, arm TEXT, status TEXT, closed_session TEXT,"
        " entry_session TEXT, entry_weekly_yield_pct REAL, gross_pnl REAL, fees REAL, net_debit REAL,"
        " quantity INTEGER, entry_slippage REAL, exit_slippage REAL)",
        "INSERT INTO pmcc_positions VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        ("QQQ", "control", "closed", "2026-10-02", "2026-09-25", 0.02, 120.0, 20.0, 10.0, 1, None, None),
    )
    got = facts._pmcc_expected(pmcc, "2026-10-02")
    assert got["positions_closed"] == 1
    assert got["observed"] == pytest.approx((100.0 / 1000.0) * (7.0 / 7))

    for table, reader in (("bwb_positions", facts._bwb_expected), ("curve_positions", facts._curve_expected)):
        conn = _ledger(
            f"CREATE TABLE {table} (symbol TEXT, arm TEXT, status TEXT, closed_session TEXT,"
            " entry_credit REAL, quantity INTEGER, gross_pnl REAL, fees REAL, entry_max_loss REAL,"
            " entry_slippage REAL, exit_slippage REAL)",
            f"INSERT INTO {table} VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("SPX", "control", "closed", "2026-10-02", 1.10, 1, 90.0, 5.0, 2.0, None, None),
        )
        got = reader(conn, "2026-10-02")
        assert got["positions_closed"] == 1, table
        assert got["expected"] == pytest.approx(110.0) and got["observed"] == pytest.approx(85.0), table

    cal = _ledger(
        "CREATE TABLE dc_positions (arm TEXT, front_expiration TEXT, settlement_spot REAL, side TEXT,"
        " entry_em REAL, entry_spot REAL)",
        "INSERT INTO dc_positions VALUES (?,?,?,?,?,?)",
        ("path", "2026-10-02", 671.0, "put", 9.5, 665.0),
    )
    assert facts._calendars_expected(cal, "2026-10-02")["weeks_settled"] == 1


def test_rows_treats_a_missing_table_as_empty_but_a_missing_column_as_a_bug():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE t (arm TEXT)")
    assert facts._rows(conn, "SELECT * FROM never_written") == []
    with pytest.raises(sqlite3.OperationalError, match="no such column"):
        facts._rows(conn, "SELECT book FROM t")


def test_a_reader_that_raises_is_reported_in_the_facts_not_as_empty_and_not_as_a_crash():
    conn = sqlite3.connect(":memory:")

    def broken(conn, session):
        return facts._rows(conn, "SELECT book FROM sqlite_master")

    out = facts._guarded(broken, conn, "2026-10-02")
    assert "no such column" in out["error"]
