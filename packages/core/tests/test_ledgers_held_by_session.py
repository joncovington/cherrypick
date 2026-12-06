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
