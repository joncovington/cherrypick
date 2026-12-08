"""`ledgers.held_by_session`: the positions each arm held at each weekday's close (#1744), by the
as-of rule -- entered on or before the session, not closed on or before it -- from one read of the ledger."""

import sqlite3
from datetime import datetime

from cherrypick.core import ledgers


def _local(y, m, d, hh=10):
    return datetime(y, m, d, hh).timestamp()  # naive: the machine's local time, as the module stamps


def _ledger(path):
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE trades (symbol TEXT, arm TEXT, strategy TEXT, capital_at_risk REAL, "
        "opened_at REAL, closed_at REAL)"
    )
    conn.executemany(
        "INSERT INTO trades VALUES (?, ?, 'iron_fly', 500, ?, ?)",
        [
            # Entered Mon, closed Wed: held at the close of Mon and Tue.
            ("ZZA", "strat_test:iron_fly", _local(2026, 11, 30, 15), _local(2026, 12, 2)),
            # Entered Tue, still open: held from Tue on.
            ("ZZB", "strat_test:iron_fly", _local(2026, 12, 1, 15), None),
            ("ZZC", "advised:x:iron_fly", _local(2026, 12, 1, 15), _local(2026, 12, 2)),
        ],
    )
    conn.commit()
    conn.close()


def test_counts_each_arms_positions_at_each_close(tmp_path):
    db = tmp_path / "paper_trades.db"
    _ledger(db)
    held = ledgers.held_by_session(str(db), "earnings", "2026-12-03")
    assert held == {
        "strat_test:iron_fly": {"2026-11-30": 1, "2026-12-01": 2, "2026-12-02": 1, "2026-12-03": 1},
        "advised:x:iron_fly": {"2026-12-01": 1},
    }


def test_a_schema_that_holds_nothing_overnight_or_no_dates_reads_empty(tmp_path):
    db = tmp_path / "paper_trades.db"
    _ledger(db)
    assert ledgers.held_by_session(str(db), "meic_ic", "2026-12-03") == {}
    assert ledgers.held_by_session(str(tmp_path / "missing.db"), "earnings", "2026-12-03") == {}


def test_reads_the_ledger_once_however_many_sessions_it_spans(tmp_path, monkeypatch):
    db = tmp_path / "paper_trades.db"
    _ledger(db)
    reads = []
    spans = ledgers.HELD_SPAN_READERS["earnings"]
    monkeypatch.setitem(ledgers.HELD_SPAN_READERS, "earnings", lambda conn: reads.append(1) or spans(conn))
    ledgers.held_by_session(str(db), "earnings", "2027-06-30")
    assert reads == [1]


def test_a_position_closed_on_its_entry_session_is_never_held_at_a_close(tmp_path):
    db = tmp_path / "paper_trades.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE trades (symbol TEXT, arm TEXT, strategy TEXT, capital_at_risk REAL, "
        "opened_at REAL, closed_at REAL)"
    )
    conn.execute(
        "INSERT INTO trades VALUES ('ZZD', 'strat_test:iron_fly', 'iron_fly', 500, ?, ?)",
        (_local(2026, 12, 1), _local(2026, 12, 1, 15)),
    )
    conn.commit()
    conn.close()
    assert ledgers.held_by_session(str(db), "earnings", "2026-12-03") == {}


def _earnings_db(path, rows):
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE trades (symbol TEXT, arm TEXT, strategy TEXT, pnl REAL, entry_cost REAL, "
        "exit_cost REAL, capital_at_risk REAL, opened_at REAL, closed_at REAL)"
    )
    conn.executemany("INSERT INTO trades VALUES (?, ?, 'iron_fly', ?, 1, 1, 500, ?, ?)", rows)
    conn.commit()
    conn.close()
    return str(path)


def test_the_weekend_inside_a_span_is_never_a_held_close(tmp_path):
    # Entered Fri 11-27, closed Tue 12-01: held Fri and Mon; Sat, Sun and the exit day itself are not.
    db = _earnings_db(
        tmp_path / "e.db", [("ZZA", "strat_test:iron_fly", 10, _local(2026, 11, 27, 15), _local(2026, 12, 1))]
    )
    held = ledgers.held_by_session(db, "earnings", "2026-12-04")
    assert held == {"strat_test:iron_fly": {"2026-11-27": 1, "2026-11-30": 1}}


def test_an_exit_that_reads_as_no_session_cannot_be_placed_and_is_left_out(tmp_path):
    db = _earnings_db(
        tmp_path / "e.db", [("ZZA", "strat_test:iron_fly", 10, _local(2026, 11, 30, 15), "not a time")]
    )
    assert ledgers.held_by_session(db, "earnings", "2026-12-04") == {}


def test_identical_spans_are_two_positions_not_one(tmp_path):
    rows = [
        ("ZZA", "strat_test:iron_fly", 10, _local(2026, 11, 30, 15), None),
        ("ZZB", "strat_test:iron_fly", 10, _local(2026, 11, 30, 15), None),
    ]
    db = _earnings_db(tmp_path / "e.db", rows)
    assert ledgers.held_by_session(db, "earnings", "2026-12-01") == {
        "strat_test:iron_fly": {"2026-11-30": 2, "2026-12-01": 2}
    }


def test_a_position_with_no_arm_is_held_under_the_untagged_name(tmp_path):
    db = _earnings_db(tmp_path / "e.db", [("ZZA", None, 10, _local(2026, 11, 30, 15), None)])
    assert ledgers.held_by_session(db, "earnings", "2026-11-30") == {
        ledgers.EARNINGS_UNTAGGED: {"2026-11-30": 1}
    }


def test_an_entry_after_the_last_session_is_not_yet_held(tmp_path):
    db = _earnings_db(tmp_path / "e.db", [("ZZA", "strat_test:iron_fly", 10, _local(2026, 12, 2, 15), None)])
    assert ledgers.held_by_session(db, "earnings", "2026-12-01") == {}


def test_an_arms_calendar_in_cmd_read_carries_the_held_counts(tmp_path):
    import argparse

    from cherrypick.core.metrics import __main__ as cli

    rows = [
        # Closed Wed 12-02: held at the close of Mon and Tue, gone by Wed's close.
        ("ZZA", "strat_test:iron_fly", 40, _local(2026, 11, 30, 15), _local(2026, 12, 2, 10)),
        # Still open: held at every close from Mon on.
        ("ZZB", "strat_test:iron_fly", None, _local(2026, 11, 30, 15), None),
    ]
    db = _earnings_db(tmp_path / "e.db", rows)
    out = cli.cmd_read(argparse.Namespace(db=db, schema="earnings", start=None, end=None))
    calendar = out["groups"]["strat_test:iron_fly"]["calendar"]
    assert {d["date"]: d.get("held") for d in calendar} == {"2026-11-30": 2, "2026-12-01": 2, "2026-12-02": 1}
