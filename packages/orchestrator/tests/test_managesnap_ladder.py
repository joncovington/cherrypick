"""The snapshot's copy of the ladder's open live lots (`managesnap.ladder_lots`)."""

import sqlite3

from cherrypick.orchestrator import managesnap


def _ledger(path):
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE ladder_positions (position_id TEXT, arm TEXT, symbol TEXT, quantity INTEGER,
            buy_price REAL, buy_time TEXT, target_price REAL, status TEXT, account TEXT);
        CREATE TABLE ladder_orders (side TEXT, lot_id TEXT, limit_price REAL, state TEXT, final INTEGER);
        INSERT INTO ladder_positions VALUES
            ('session:SOXL:2026-12-07:1', 'session', 'SOXL', 7, 34.18, '2026-12-07T08:15:13-05:00', 35.55,
             'open', '****2375'),
            ('session:SOXL:2026-12-07:2', 'session', 'SOXL', 7, 33.03, '2026-12-07T10:46:59-05:00', 34.36,
             'open', '****2375'),
            ('session:SOXL:2026-12-05:1', 'session', 'SOXL', 8, 31.00, '2026-12-05T10:00:00-05:00', 32.24,
             'closed', '****2375');
        INSERT INTO ladder_orders VALUES
            ('sell', 'session:SOXL:2026-12-07:1', 35.55, 'received', 0),
            ('sell', 'session:SOXL:2026-12-05:1', 32.24, 'filled', 1);
        """
    )
    conn.commit()
    conn.close()


def test_open_lots_are_copied_with_their_working_sell(tmp_path):
    db = tmp_path / "live_trades.db"
    _ledger(db)
    lots, error = managesnap.ladder_lots(db)
    assert error is None
    assert [lot["position_id"] for lot in lots] == ["session:SOXL:2026-12-07:1", "session:SOXL:2026-12-07:2"]
    first, second = lots
    assert first["sell"] == {"limit_price": 35.55, "state": "received"}
    assert second["sell"] is None
    assert first["account"] == "****2375" and first["quantity"] == 7 and first["target_price"] == 35.55


def test_no_live_ledger_is_no_lots_and_no_error(tmp_path):
    assert managesnap.ladder_lots(tmp_path / "missing.db") == ([], None)


def test_an_unreadable_ledger_is_said(tmp_path):
    db = tmp_path / "live_trades.db"
    db.write_text("not a database")
    lots, error = managesnap.ladder_lots(db)
    assert lots == [] and "unreadable" in error


def _ticks(path, rows):
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE ladder_snapshots (id INTEGER PRIMARY KEY, ts TEXT, trade_date TEXT, symbol TEXT,"
        " kind TEXT, status TEXT, bid REAL, ask REAL, ref_close REAL)"
    )
    conn.executemany(
        "INSERT INTO ladder_snapshots (ts, trade_date, symbol, kind, status, bid, ask)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    conn.close()


def test_the_closing_bid_is_the_last_good_tick_at_or_before_the_close(tmp_path):
    db = tmp_path / "paper_trades.db"
    _ticks(
        db,
        [
            ("2026-12-11T15:59:21-05:00", "2026-12-11", "SOXL", "tick", "ok", 34.10, 34.12),
            ("2026-12-11T16:00:00-05:00", "2026-12-11", "SOXL", "tick", "no_fresh_quote", None, None),
            ("2026-12-11T19:59:22-05:00", "2026-12-11", "SOXL", "tick", "ok", 34.34, 34.36),
            ("2026-12-10T15:59:50-05:00", "2026-12-10", "SOXL", "tick", "ok", 33.00, 33.02),
        ],
    )
    bids, error = managesnap.ladder_closing_bids(["SOXL", "TQQQ"], db)
    assert error is None
    assert bids == {"SOXL": {"bid": 34.10, "at": "2026-12-11T15:59:21-05:00"}}


def test_no_paper_ledger_is_no_closing_bids(tmp_path):
    assert managesnap.ladder_closing_bids(["SOXL"], tmp_path / "missing.db") == ({}, None)
