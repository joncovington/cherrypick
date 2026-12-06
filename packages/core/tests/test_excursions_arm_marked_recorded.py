"""core.excursions.arm_marked for the modules that record each position's own mark (automations): an
arm's closed net plus each position it holds at its latest usable mark, on every mark, and the
deepest the two fell below their high.

The guards, each broken on purpose while this was written: a position counts its mark only while
held, not before its entry or after its close, and its recorded net after its close; a closed
position leaves the open sum; an unusable mark keeps the last usable one; a position with no usable
mark adds nothing until it closes and is counted; a position held now with no usable mark leaves
open and marked unknown, never partial; another arm's position, a closed one outside the read
window and a closed one with no close time are left out; and marked net is closed plus open to the
cent.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from cherrypick.core import excursions as paths
from cherrypick.core.clock import ET
from cherrypick.core.excursions import armmarked as excursions


def _iso(day: int, hour: int, minute: int = 0) -> str:
    return datetime(2026, 11, day, hour, minute, tzinfo=ET).isoformat()


def _automations(tmp_path) -> sqlite3.Connection:
    """Arm a: P1 entered the 20th 15:00 at a 300 credit, closed the 24th 10:00 for a net of 280; P2
    entered the 23rd 15:00 at 200, still open. Arm b holds one; arm a closed one before the window."""
    conn = sqlite3.connect(tmp_path / "automations.db")
    conn.execute(
        "CREATE TABLE automations_positions (position_id TEXT, arm TEXT, entry_time TEXT, entry_value REAL, "
        "status TEXT, exit_time TEXT, gross_pnl REAL)"
    )
    conn.execute(
        "CREATE TABLE automations_marks (id INTEGER PRIMARY KEY, position_id TEXT, ts TEXT, usable INTEGER, "
        "mark_value REAL)"
    )
    conn.executemany(
        "INSERT INTO automations_positions (position_id, arm, entry_time, entry_value, status, exit_time) "
        "VALUES (?,?,?,?,?,?)",
        [
            ("P1", "a", _iso(20, 15), 300.0, "closed", _iso(24, 10)),
            ("P2", "a", _iso(23, 15), 200.0, "open", None),
            ("B", "b", _iso(20, 15), 900.0, "open", None),
            ("OLD", "a", _iso(10, 15), 500.0, "closed", _iso(14, 10)),
        ],
    )
    # mark_value is what closing would bring: gross at the mark = entry_value + mark_value.
    marks = [
        ("P1", _iso(20, 15, 30), 1, -250.0),  # P1 +50: the high
        ("B", _iso(20, 15, 30), 1, -100.0),  # another arm's
        ("P1", _iso(21, 10), 1, -400.0),  # P1 -100
        ("P1", _iso(21, 11), 0, -9999.0),  # unusable: keeps -100
        ("P2", _iso(22, 10), 1, -1000.0),  # before P2's entry: not held yet
        ("P2", _iso(23, 15, 30), 1, -260.0),  # P1 -100, P2 -60: -160
        ("P1", _iso(24, 11), 1, -9999.0),  # after P1's close: its net counts, not this
        ("P2", _iso(24, 11), 1, -120.0),  # closed 280 + P2 +80 = 360
        ("OLD", _iso(12, 10), 1, -5000.0),  # outside the window
    ]
    conn.executemany(
        "INSERT INTO automations_marks (position_id, ts, usable, mark_value) VALUES (?,?,?,?)", marks
    )
    conn.commit()
    return conn


CLOSED = [{"position_id": "P1", "arm": "a", "net_pnl": 280.0}]


def test_an_arm_is_marked_whole_at_its_recorded_marks(tmp_path):
    m = excursions.arm_marked(_automations(tmp_path), "automations_trade", "a", CLOSED)
    assert (m["basis"], m["at"]) == ("gross_at_mid", "mid")
    assert (m["closed"], m["open"], m["open_n"], m["marked"]) == (280.0, 80.0, 1, 360.0)
    assert round(m["closed"] + m["open"], 2) == m["marked"]
    assert m["deepest"] == {
        "depth": -210.0,
        "at": _iso(23, 15, 30),
        "high": 50.0,
        "high_at": _iso(20, 15, 30),
    }
    assert m["unmarked"] == 0
    assert m["as_of"] == _iso(24, 11)


def test_a_position_with_no_usable_mark_adds_nothing_and_is_counted(tmp_path):
    """P1 never marked: it adds nothing while held, then its net; the fall leaves it out, and says so."""
    conn = _automations(tmp_path)
    conn.execute("UPDATE automations_marks SET usable = 0 WHERE position_id = 'P1'")
    m = excursions.arm_marked(conn, "automations_trade", "a", CLOSED)
    assert m["unmarked"] == 1
    assert (m["closed"], m["open"], m["marked"]) == (280.0, 80.0, 360.0)
    assert m["deepest"]["depth"] == -60.0 and m["deepest"]["high"] == 0.0


def test_a_position_held_now_with_no_mark_leaves_open_unknown(tmp_path):
    conn = _automations(tmp_path)
    conn.execute("DELETE FROM automations_marks WHERE position_id = 'P2'")
    m = excursions.arm_marked(conn, "automations_trade", "a", CLOSED)
    assert (m["closed"], m["open"], m["open_n"], m["marked"]) == (280.0, None, 1, None)
    assert m["unmarked"] == 1


def test_an_arm_with_no_marks_table_has_none(tmp_path):
    conn = sqlite3.connect(tmp_path / "empty.db")
    conn.execute("CREATE TABLE automations_positions (position_id TEXT)")
    assert excursions.arm_marked(conn, "automations_trade", "a", CLOSED) is None


def test_a_closed_position_leaves_the_open_sum_and_cents_are_kept(tmp_path):
    """After P1's close only P2 is open: a fall from the high after it reads P2 alone, to the cent."""
    conn = _automations(tmp_path)
    conn.execute(
        "INSERT INTO automations_marks (position_id, ts, usable, mark_value) VALUES ('P2', ?, 1, -500.004)",
        (_iso(24, 12),),
    )
    m = excursions.arm_marked(conn, "automations_trade", "a", CLOSED)
    assert (m["open"], m["marked"]) == (-300.0, -20.0)
    assert m["deepest"] == {"depth": -380.0, "at": _iso(24, 12), "high": 360.0, "high_at": _iso(24, 11)}


def test_a_closed_position_with_no_close_time_is_left_out(tmp_path):
    conn = _automations(tmp_path)
    conn.execute(
        "INSERT INTO automations_positions (position_id, arm, entry_time, entry_value, status, exit_time) "
        "VALUES ('P3', 'a', ?, 100.0, 'closed', NULL)",
        (_iso(21, 9),),
    )
    conn.execute(
        "INSERT INTO automations_marks (position_id, ts, usable, mark_value) VALUES ('P3', ?, 1, -900.0)",
        (_iso(21, 10),),
    )
    m = excursions.arm_marked(
        conn, "automations_trade", "a", [*CLOSED, {"position_id": "P3", "net_pnl": 5.0}]
    )
    assert (m["closed"], m["open"], m["open_n"], m["unmarked"]) == (280.0, 80.0, 1, 0)
    assert m["deepest"]["depth"] == -210.0


def test_a_close_at_a_loss_is_valued_when_it_lands(tmp_path):
    """P1 closes for -500 after its last mark (-100): the fall reaches its net at the close, not the
    next mark."""
    m = excursions.arm_marked(
        _automations(tmp_path), "automations_trade", "a", [{"position_id": "P1", "net_pnl": -500.0}]
    )
    assert m["deepest"] == {"depth": -610.0, "at": _iso(24, 10), "high": 50.0, "high_at": _iso(20, 15, 30)}


def test_the_open_figure_is_the_excursion_paths_last_gross(tmp_path):
    """The strip and the position's own MAE/MFE path read one mark: a held position's open value is
    the path's last point, so the two cannot drift."""
    conn = _automations(tmp_path)
    conn.row_factory = sqlite3.Row
    path = paths._automations_path(conn, "P2")
    m = excursions.arm_marked(conn, "automations_trade", "a", CLOSED)
    assert m["open_n"] == 1 and m["open"] == path["path"][-1][1]


def test_held_arms_are_those_holding_a_position_now(tmp_path):
    conn = _automations(tmp_path)
    conn.execute(
        "INSERT INTO automations_positions (position_id, arm, entry_time, entry_value, status, exit_time) "
        "VALUES ('C1', 'c', ?, 100.0, 'closed', ?)",
        (_iso(20, 15), _iso(21, 15)),
    )
    assert excursions.held_arms(conn, "automations_trade") == ["a", "b"]  # c holds nothing now
    assert excursions.held_arms(conn, "no_such_schema") == []


def test_an_arm_with_nothing_closed_is_marked_at_its_holdings(tmp_path):
    """Arm b closed nothing in the window: closed is zero and its put is open at its mark."""
    m = excursions.arm_marked(_automations(tmp_path), "automations_trade", "b", [])
    assert (m["closed"], m["open"], m["open_n"], m["marked"], m["unmarked"]) == (0.0, 800.0, 1, 800.0, 0)
