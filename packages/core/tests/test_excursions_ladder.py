"""core.excursions for ladder lots: the shares at the fund's bid on each snapshot tick from the buy to
the sale, ending at the lot's gross.

The guards, each broken on purpose while this was written: a tick with no fresh quote is refused,
never priced from an earlier bid; a tick before the buy or after the sale is not part of the lot's
path, though the fund's snapshots run all day; and another fund's ticks are never read.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from cherrypick.core import excursions
from cherrypick.core.clock import ET


def _iso(day: int, hour: int, minute: int = 0) -> str:
    return datetime(2026, 11, day, hour, minute, tzinfo=ET).isoformat()


def _ladder(tmp_path) -> sqlite3.Connection:
    """10 shares bought at 50.00 on the 24th at 10:00, sold at 52.00 on the 25th at 11:00 (gross 20)."""
    conn = sqlite3.connect(tmp_path / "ladder.db")
    conn.execute(
        "CREATE TABLE ladder_positions (position_id TEXT, symbol TEXT, quantity INTEGER, buy_price REAL, "
        "buy_session TEXT, buy_time TEXT, sell_session TEXT, sell_time TEXT, gross_pnl REAL)"
    )
    conn.execute(
        "CREATE TABLE ladder_snapshots (id INTEGER PRIMARY KEY, ts TEXT, trade_date TEXT, symbol TEXT, "
        "status TEXT, bid REAL)"
    )
    conn.execute(
        "INSERT INTO ladder_positions VALUES ('L','SOXL',10,50.0,'2026-11-24',?,'2026-11-25',?,20.0)",
        (_iso(24, 10), _iso(25, 11)),
    )
    conn.execute(
        "INSERT INTO ladder_positions VALUES ('open','SOXL',10,50.0,'2026-11-25',?,NULL,NULL,NULL)",
        (_iso(25, 9),),
    )
    ticks = [
        (_iso(24, 9, 59), "2026-11-24", "SOXL", "ok", 40.0),  # before the buy
        (_iso(24, 10, 30), "2026-11-24", "SOXL", "ok", 49.0),
        (_iso(24, 10, 31), "2026-11-24", "TQQQ", "ok", 10.0),  # another fund
        (_iso(25, 9, 30), "2026-11-25", "SOXL", "no_fresh_quote", 45.0),  # a stale bid
        (_iso(25, 9, 45), "2026-11-25", "SOXL", "ok", 47.5),
        (_iso(25, 10, 30), "2026-11-25", "SOXL", "ok", 52.5),
        (_iso(25, 11, 1), "2026-11-25", "SOXL", "ok", 30.0),  # after the sale
    ]
    conn.executemany(
        "INSERT INTO ladder_snapshots (ts, trade_date, symbol, status, bid) VALUES (?,?,?,?,?)", ticks
    )
    conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


def test_a_lot_reads_its_shares_at_the_bid_from_buy_to_sale(tmp_path):
    x = excursions.excursion(_ladder(tmp_path), "ladder_lot", "L")
    assert x["basis"] == "gross_at_bid"
    assert [v for _, v in x["path"]] == [0.0, -10.0, -25.0, 25.0, 20.0]
    assert x["worst"]["pnl"] == -25.0 and x["best"]["pnl"] == 25.0 and x["endpoint"] == 20.0
    assert (x["ticks"], x["refused_ticks"]) == (4, 1)


def test_a_lot_prices_to_its_mae_and_mfe(tmp_path):
    row = excursions.price_one(_ladder(tmp_path), "ladder_lot", "L", load=None)
    assert row == {"mae": -25.0, "mfe": 25.0, "n": 3, "basis": "gross_at_bid"}


def test_a_lot_not_sold_or_not_on_file_says_so(tmp_path):
    conn = _ladder(tmp_path)
    assert excursions.excursion(conn, "ladder_lot", "open") == {
        "recorded": False,
        "reason": "the lot is not sold",
    }
    assert excursions.excursion(conn, "ladder_lot", "nope")["recorded"] is False


def test_a_ledger_without_snapshots_says_so(tmp_path):
    conn = _ladder(tmp_path)
    conn.execute("DROP TABLE ladder_snapshots")
    x = excursions.excursion(conn, "ladder_lot", "L")
    assert x == {"recorded": False, "reason": "this ledger keeps no snapshots"}


def test_a_lot_whose_every_tick_was_refused_is_not_priced(tmp_path):
    # Held through a quote outage: its path is the entry and the sale alone, never a 0 MAE.
    conn = _ladder(tmp_path)
    conn.execute("UPDATE ladder_snapshots SET status = 'no_fresh_quote'")
    assert excursions.price_one(conn, "ladder_lot", "L", load=None) == excursions.NO_USABLE_MARK
