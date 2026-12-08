"""core.excursions.arm_marked for ladder: an arm's closed net plus each lot it holds at the fund's
bid, on every snapshot tick, and the deepest the two fell below their high.

The guards, each broken on purpose while this was written: the high starts at zero, as
`analysis.underwater`'s does; a lot sold in the window is priced at the bid until its sale and books
its recorded net after; a stale tick is never priced; another arm's lot and a sold lot outside the
read window are left out; a sold lot with no sale time is never held open; and marked net is closed
plus open to the cent.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

import pytest

from cherrypick.core.clock import ET
from cherrypick.core.excursions import armmarked as excursions


def _iso(day: int, hour: int, minute: int = 0) -> str:
    return datetime(2026, 11, day, hour, minute, tzinfo=ET).isoformat()


def _ladder(tmp_path) -> sqlite3.Connection:
    """Arm a: 10 SOXL at 50 bought the 24th 10:00, sold the 25th 11:00 for a net of 19.50; 10 more at
    50 bought the 25th 09:00, still held. Arm b holds a lot; arm a sold one before the window."""
    conn = sqlite3.connect(tmp_path / "ladder.db")
    conn.execute(
        "CREATE TABLE ladder_positions (position_id TEXT, arm TEXT, symbol TEXT, quantity INTEGER, "
        "buy_price REAL, buy_time TEXT, status TEXT, sell_time TEXT)"
    )
    conn.execute(
        "CREATE TABLE ladder_snapshots (id INTEGER PRIMARY KEY, ts TEXT, trade_date TEXT, symbol TEXT, "
        "status TEXT, bid REAL)"
    )
    conn.executemany(
        "INSERT INTO ladder_positions VALUES (?,?,?,?,?,?,?,?)",
        [
            ("L1", "a", "SOXL", 10, 50.0, _iso(24, 10), "closed", _iso(25, 11)),
            ("L2", "a", "SOXL", 10, 50.0, _iso(25, 9), "open", None),
            ("B", "b", "SOXL", 10, 1.0, _iso(24, 10), "open", None),
            ("OLD", "a", "SOXL", 10, 1.0, _iso(20, 10), "closed", _iso(20, 11)),
        ],
    )
    ticks = [
        (_iso(24, 9, 59), "2026-11-24", "SOXL", "ok", 40.0),  # before any buy
        (_iso(24, 10, 30), "2026-11-24", "SOXL", "ok", 49.0),  # L1: -10
        (_iso(25, 9, 30), "2026-11-25", "SOXL", "no_fresh_quote", 1.0),  # stale
        (_iso(25, 9, 45), "2026-11-25", "SOXL", "ok", 47.5),  # L1 + L2: -50
        (_iso(25, 10, 30), "2026-11-25", "SOXL", "ok", 52.5),  # +50, the high
        (_iso(25, 11, 1), "2026-11-25", "SOXL", "ok", 30.0),  # L1 sold (19.50) + L2 at 30 (-200)
    ]
    conn.executemany(
        "INSERT INTO ladder_snapshots (ts, trade_date, symbol, status, bid) VALUES (?,?,?,?,?)", ticks
    )
    conn.commit()
    return conn


CLOSED = [{"position_id": "L1", "arm": "a", "net_pnl": 19.5}]


def test_an_arm_is_marked_whole_and_falls_from_its_high(tmp_path):
    m = excursions.arm_marked(_ladder(tmp_path), "ladder_lot", "a", CLOSED)
    assert m["basis"] == "gross_at_bid"
    assert (m["closed"], m["open"], m["open_n"], m["marked"]) == (19.5, -200.0, 1, -180.5)
    assert round(m["closed"] + m["open"], 2) == m["marked"]
    assert m["deepest"] == {"depth": -230.5, "at": _iso(25, 11, 1), "high": 50.0, "high_at": _iso(25, 10, 30)}
    assert m["ticks"] == 4


def test_the_high_starts_at_zero(tmp_path):
    """An arm under water from its first tick falls from zero, not from its first mark."""
    conn = _ladder(tmp_path)
    conn.execute("DELETE FROM ladder_snapshots WHERE bid > 50")
    m = excursions.arm_marked(conn, "ladder_lot", "a", CLOSED)
    assert m["deepest"]["high"] == 0.0 and m["deepest"]["depth"] == -180.5


@pytest.mark.parametrize("schema", ["weeklyput_put", "no_such_schema"])
def test_a_schema_that_does_not_mark_its_arms_has_none(tmp_path, schema):
    """A real ledger that marks no arm of its own (weeklyput) and a schema that is not one."""
    assert excursions.arm_marked(_ladder(tmp_path), schema, "a", CLOSED) is None


def test_a_sold_lot_with_no_sale_time_is_never_held_open(tmp_path):
    """A closed lot whose sale time the ledger lost is left out, not priced at the bid for good."""
    conn = _ladder(tmp_path)
    conn.execute(
        "INSERT INTO ladder_positions VALUES ('L3','a','SOXL',10,50.0,?, 'closed', NULL)", (_iso(24, 10),)
    )
    m = excursions.arm_marked(
        conn, "ladder_lot", "a", [*CLOSED, {"position_id": "L3", "arm": "a", "net_pnl": 5.0}]
    )
    assert (m["open"], m["open_n"]) == (-200.0, 1)


def test_a_ladder_with_no_snapshots_table_has_none(tmp_path):
    conn = _ladder(tmp_path)
    conn.execute("DROP TABLE ladder_snapshots")
    assert excursions.arm_marked(conn, "ladder_lot", "a", CLOSED) is None


def test_each_session_is_marked_at_its_last_usable_tick(tmp_path):
    """The arm's marked value at each session's last usable tick, keyed by the session; a stale
    tick is not one, and a session before the arm's first buy has no value."""
    conn = _ladder(tmp_path)
    conn.execute(
        "INSERT INTO ladder_snapshots (ts, trade_date, symbol, status, bid) VALUES (?,?,?,?,?)",
        (_iso(23, 15), "2026-11-23", "SOXL", "ok", 45.0),
    )
    assert "by_session" not in excursions.arm_marked(conn, "ladder_lot", "a", CLOSED)
    m = excursions.arm_marked(conn, "ladder_lot", "a", CLOSED, by_session=True)
    assert m["by_session"] == {"2026-11-24": -10.0, "2026-11-25": -180.5}
    assert m["by_session"]["2026-11-25"] == m["marked"]
