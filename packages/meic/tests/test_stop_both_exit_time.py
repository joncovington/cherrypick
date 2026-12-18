"""A condor whose two sides stop in the same tick is closed with its exit time, so every reader that
counts closed trades (core's ledger readers, the backtest runner's session nets) books its loss.

The row is built through the ledger's own writers (`db init_db`, `paper._save_trade`,
`paper._apply_exit_decision`), the ones the paper and live loops call.
"""

from __future__ import annotations

import sqlite3
import subprocess
import sys

from cherrypick.core import ledgers

from cherrypick.meic import paper

DAY = "2026-07-08"
OID = "PAPER-SPX-1"


def _db(tmp_path) -> str:
    db_path = str(tmp_path / "paper.db")
    subprocess.run(
        [sys.executable, "-m", "cherrypick.meic.db", "--db", db_path, "init_db"],
        check=True,
        capture_output=True,
    )
    paper._save_trade(
        {
            "ic_order_id": OID, "trade_date": DAY, "entry_time": f"{DAY} 14:10:00", "expiration": DAY,
            "symbol": "SPX", "put_strike": 5000, "call_strike": 5050, "wing_width": 10,
            "put_symbol": ".SPXW260708P5000", "call_symbol": ".SPXW260708C5050",
            "long_put_symbol": ".SPXW260708P4990", "long_call_symbol": ".SPXW260708C5060",
            "put_credit": 0.6, "call_credit": 0.4, "net_credit": 1.0, "quantity": 1, "status": "open",
            "arm": "live", "fees": paper.open_fees("SPX", 1),
        },
        db_path,
    )  # fmt: skip
    return db_path


def _row(db_path) -> dict:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        return dict(conn.execute("SELECT * FROM ic_trades WHERE ic_order_id = ?", (OID,)).fetchone())
    finally:
        conn.close()


def _stop_both(db_path) -> None:
    decision = {"action": "stop_both", "put_exit_price": 4.25, "call_exit_price": 5.75}
    paper._apply_exit_decision(_row(db_path), decision, "SPX", db_path)


def test_a_same_tick_double_stop_is_closed_with_its_exit_time(tmp_path):
    db_path = _db(tmp_path)
    _stop_both(db_path)
    row = _row(db_path)
    assert row["status"] == "stopped"
    assert row["exit_time"] is not None and row["exit_reason"] == "per_side_stop"
    assert row["pnl"] == round((0.6 - 4.25) * 100 + (0.4 - 5.75) * 100, 2)


def test_the_closed_reader_books_a_same_tick_double_stop(tmp_path):
    db_path = _db(tmp_path)
    _stop_both(db_path)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        closed = ledgers.READERS["meic_ic"](conn)
    finally:
        conn.close()
    assert len(closed) == 1 and closed[0]["net_pnl"] < -800
