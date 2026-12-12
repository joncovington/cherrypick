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
