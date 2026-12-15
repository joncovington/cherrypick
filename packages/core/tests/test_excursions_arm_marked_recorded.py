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
    assert (m["closed"], m["open"], m["open_n"], m["unmarked"]) == (285.0, 80.0, 1, 0)
    assert m["marked"] == 365.0  # its recorded net is booked: closed + open reconciles with the read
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


def _add(conn, pid: str, arm: str, entered: str, value: float, status: str, exited: str | None) -> None:
    conn.execute(
        "INSERT INTO automations_positions (position_id, arm, entry_time, entry_value, status, exit_time) "
        "VALUES (?,?,?,?,?,?)",
        (pid, arm, entered, value, status, exited),
    )


def _mark(conn, pid: str, ts: str, mark_value: float, usable: int = 1) -> None:
    conn.execute(
        "INSERT INTO automations_marks (position_id, ts, usable, mark_value) VALUES (?,?,?,?)",
        (pid, ts, usable, mark_value),
    )


def test_every_mark_pass_and_close_is_one_tick(tmp_path):
    """Passes at 20th 15:30, 21st 10:00, 21st 11:00 (unusable, still a pass), 23rd 15:30, P1's close
    on the 24th 10:00 and the 24th 11:00: six. The pre-entry and after-close marks are not passes."""
    assert excursions.arm_marked(_automations(tmp_path), "automations_trade", "a", CLOSED)["ticks"] == 6


def test_two_closes_at_one_instant_are_valued_once(tmp_path):
    """P4 (+900 at its mark, closing for -1000) closes with P1 on the 24th 10:00. Valued after both,
    the arm falls from 740 to -780; valued between them it would touch 1,120 first."""
    conn = _automations(tmp_path)
    _add(conn, "P4", "a", _iso(20, 15), 0.0, "closed", _iso(24, 10))
    _mark(conn, "P4", _iso(23, 15, 30), 900.0)
    closed = [*CLOSED, {"position_id": "P4", "net_pnl": -1000.0}]
    m = excursions.arm_marked(conn, "automations_trade", "a", closed)
    assert m["deepest"] == {"depth": -1520.0, "at": _iso(24, 10), "high": 740.0, "high_at": _iso(23, 15, 30)}
    assert m["ticks"] == 6


def test_closes_are_booked_in_time_order_whatever_the_ledger_order(tmp_path):
    """P5, written after P1, closes before it (the 22nd, for -200): it is booked at its own time, so
    from its high of 200 (P1 -100, P5 +300) the arm reads -300 at P5's close and -360 the next day."""
    conn = _automations(tmp_path)
    _add(conn, "P5", "a", _iso(20, 15), 0.0, "closed", _iso(22, 10))
    _mark(conn, "P5", _iso(21, 10), 300.0)
    closed = [*CLOSED, {"position_id": "P5", "net_pnl": -200.0}]
    m = excursions.arm_marked(conn, "automations_trade", "a", closed)
    assert (m["closed"], m["open"], m["marked"]) == (80.0, 80.0, 160.0)
    assert m["deepest"] == {"depth": -560.0, "at": _iso(23, 15, 30), "high": 200.0, "high_at": _iso(21, 10)}


def test_a_close_at_a_marks_instant_is_one_tick_with_that_pass(tmp_path):
    """P2 is marked at the very minute P1 closes. That pass is one tick of the settled book, P1 at its
    net, 280, beside P2 at -1,060: -780. The close is not valued on its own first, which would read 280
    beside P2's stale -60 and put a high of 220 into the series that never was."""
    conn = _automations(tmp_path)
    _mark(conn, "P2", _iso(24, 10), -1260.0)  # P2 -1,060
    m = excursions.arm_marked(conn, "automations_trade", "a", CLOSED)
    assert m["deepest"] == {"depth": -830.0, "at": _iso(24, 10), "high": 50.0, "high_at": _iso(20, 15, 30)}


def test_two_marks_of_one_position_at_one_time_keep_the_later_row(tmp_path):
    conn = _automations(tmp_path)
    _mark(conn, "P2", _iso(24, 12), -500.0)
    _mark(conn, "P2", _iso(24, 12), -300.0)  # written second: the one that stands
    assert excursions.arm_marked(conn, "automations_trade", "a", CLOSED)["open"] == -100.0


def test_a_tie_keeps_the_first_high_and_the_first_trough():
    fall = excursions._Fall()
    for value, day in ((100.0, 20), (100.0, 21), (50.0, 22), (50.0, 23)):
        fall.add(value, datetime(2026, 11, day, 10, tzinfo=ET))
    assert fall.deepest == {
        "depth": -50.0,
        "at": datetime(2026, 11, 22, 10, tzinfo=ET).isoformat(),
        "high": 100.0,
        "high_at": datetime(2026, 11, 20, 10, tzinfo=ET).isoformat(),
    }


def test_a_cancelled_row_is_neither_held_nor_unmarked(tmp_path):
    """A row that never held a position (cancelled, rejected) is no part of the arm's holdings."""
    conn = _automations(tmp_path)
    _add(conn, "X1", "a", _iso(21, 9), 100.0, "cancelled", None)
    _add(conn, "X2", "a", _iso(21, 9), 100.0, "rejected", None)
    m = excursions.arm_marked(conn, "automations_trade", "a", CLOSED)
    assert (m["open"], m["open_n"], m["unmarked"], m["marked"]) == (80.0, 1, 0, 360.0)


def test_an_arm_holding_only_a_position_with_an_unreadable_entry_is_held_and_unknown(tmp_path):
    """Its only open row has an entry time nobody can read: one held and unmarked, open and marked
    unknown, never "nothing held, $0.00" and never left without a strip."""
    conn = _automations(tmp_path)
    _add(conn, "BAD", "c", "not a time", 100.0, "open", None)
    m = excursions.arm_marked(conn, "automations_trade", "c", [])
    assert (m["closed"], m["open"], m["open_n"], m["marked"], m["unmarked"]) == (0.0, None, 1, None, 1)


def test_an_arm_with_no_position_at_all_has_none(tmp_path):
    assert excursions.arm_marked(_automations(tmp_path), "automations_trade", "c", []) is None


def test_a_float_residue_is_not_a_fall(tmp_path):
    """P1 closes for the 0.1 it was marked at, so the arm is unchanged at the close; the running sum
    of 0.2, 0.1 and 0.35 leaves a residue far under a cent that must not read as a fall."""
    conn = sqlite3.connect(tmp_path / "residue.db")
    conn.execute(
        "CREATE TABLE automations_positions (position_id TEXT, arm TEXT, entry_time TEXT, entry_value REAL, "
        "status TEXT, exit_time TEXT)"
    )
    conn.execute(
        "CREATE TABLE automations_marks (id INTEGER PRIMARY KEY, position_id TEXT, ts TEXT, usable INTEGER, "
        "mark_value REAL)"
    )
    _add(conn, "P1", "a", _iso(24, 9), 0.0, "closed", _iso(24, 13))
    _add(conn, "P2", "a", _iso(24, 9), 0.0, "open", None)
    for pid, marks in (("P1", (0.2, 0.1)), ("P2", (0.2, 0.35))):
        for minute, value in enumerate(marks):
            _mark(conn, pid, _iso(24, 10, minute), value)
    m = excursions.arm_marked(conn, "automations_trade", "a", [{"position_id": "P1", "net_pnl": 0.1}])
    assert m["deepest"] is None
    assert (m["closed"], m["open"], m["marked"]) == (0.1, 0.35, 0.45)


def test_marks_replay_in_real_time_whatever_their_offsets_sort_to(tmp_path):
    """The marks' `ts` are text and sort as text: 09:31-05:00 (14:31 UTC) sorts before 14:30+00:00
    (14:30 UTC) though it is a minute later. The later one is the position's latest mark."""
    conn = _automations(tmp_path)
    _add(conn, "Z1", "z", "2026-10-01T09:00:00-04:00", 300.0, "open", None)
    _mark(conn, "Z1", "2026-10-01T09:31:00-05:00", -200.0)  # 14:31 UTC: the later, so it stands
    _mark(conn, "Z1", "2026-10-01T14:30:00+00:00", -400.0)  # 14:30 UTC: the earlier
    m = excursions.arm_marked(conn, "automations_trade", "z", [])
    assert m["open"] == 100.0
    assert m["deepest"]["depth"] == -100.0  # -100 then +100; text order would fall from +100 to -100


def test_a_close_is_booked_after_the_whole_pass_at_its_instant(tmp_path):
    """X and Y are marked in one pass at 10:00 as A closes (net 100, marked 200 before). The tick for
    that instant is one reading of the settled book: 100 + 150 + 150. Booking the close between X's
    mark and Y's would read a mixed book (100 + 50 + 50) and record a fall that never was."""
    conn = _automations(tmp_path)
    for pid, value in (("QA", 300.0), ("QX", 100.0), ("QY", 100.0)):
        _add(
            conn,
            pid,
            "q",
            _iso(20, 9),
            value,
            "closed" if pid == "QA" else "open",
            _iso(20, 10) if pid == "QA" else None,
        )
    for pid in ("QA", "QX", "QY"):
        _mark(conn, pid, _iso(20, 9, 30), {"QA": -100.0, "QX": -50.0, "QY": -50.0}[pid])
    _mark(conn, "QX", _iso(20, 10), 50.0)
    _mark(conn, "QY", _iso(20, 10), 50.0)
    m = excursions.arm_marked(conn, "automations_trade", "q", [{"position_id": "QA", "net_pnl": 100.0}])
    assert m["ticks"] == 2
    assert m["marked"] == 400.0
    assert m["deepest"] is None


def test_a_sold_position_whose_entry_time_does_not_parse_is_still_booked_at_its_exit(tmp_path):
    """The read's closed net counts it, so the strip's does too, at the close it has."""
    conn = _automations(tmp_path)
    _add(conn, "P6", "a", "not a time", 100.0, "closed", _iso(24, 10, 30))
    closed = [*CLOSED, {"position_id": "P6", "net_pnl": 40.0}]
    m = excursions.arm_marked(conn, "automations_trade", "a", closed)
    assert (m["closed"], m["open"], m["marked"]) == (320.0, 80.0, 400.0)
    assert m["unmarked"] == 0


def test_a_sold_position_with_no_time_at_all_is_booked_into_closed(tmp_path):
    conn = _automations(tmp_path)
    _add(conn, "P6", "a", "not a time", 100.0, "closed", "also not")
    closed = [*CLOSED, {"position_id": "P6", "net_pnl": 40.0}]
    m = excursions.arm_marked(conn, "automations_trade", "a", closed)
    assert (m["closed"], m["open"], m["marked"]) == (320.0, 80.0, 400.0)


def test_as_of_is_the_last_mark_pass_not_a_later_close(tmp_path):
    """The strip prints "mid HH:MM" beside open: a close after the last pass does not move it."""
    conn = _automations(tmp_path)
    _add(conn, "P7", "a", _iso(24, 9), 100.0, "closed", _iso(24, 14))
    closed = [*CLOSED, {"position_id": "P7", "net_pnl": 10.0}]
    m = excursions.arm_marked(conn, "automations_trade", "a", closed)
    assert m["as_of"] == _iso(24, 11)
    assert m["ticks"] == 7  # the 14:00 close is still a tick of the fall


def test_the_marks_read_are_only_those_of_the_positions_held(tmp_path):
    """Work follows the window: a position outside the read has its marks left in the ledger."""
    conn = _automations(tmp_path)
    seen: list[str] = []
    conn.set_trace_callback(seen.append)
    excursions.arm_marked(conn, "automations_trade", "a", CLOSED)
    marks = [q for q in seen if "FROM automations_marks" in q]
    assert len(marks) == 1 and "P1" in marks[0] and "OLD" not in marks[0]


def test_an_open_position_with_an_unreadable_entry_time_is_held_and_unmarked(tmp_path):
    """It is held now and no mark can be placed in its hold: open and marked are unknown, never a
    partial sum, and it counts as held and unmarked like a position with no usable mark."""
    conn = _automations(tmp_path)
    _add(conn, "P8", "a", "not a time", 100.0, "open", None)
    m = excursions.arm_marked(conn, "automations_trade", "a", CLOSED)
    assert (m["closed"], m["open"], m["open_n"], m["marked"], m["unmarked"]) == (280.0, None, 2, None, 1)


def test_an_arm_whose_sold_positions_all_have_unreadable_exits_keeps_its_closed(tmp_path):
    conn = sqlite3.connect(tmp_path / "x.db")
    conn.execute(
        "CREATE TABLE automations_positions (position_id TEXT, arm TEXT, entry_time TEXT, entry_value REAL, "
        "status TEXT, exit_time TEXT)"
    )
    conn.execute(
        "CREATE TABLE automations_marks (id INTEGER PRIMARY KEY, position_id TEXT, ts TEXT, usable INTEGER, "
        "mark_value REAL)"
    )
    _add(conn, "S1", "a", _iso(20, 15), 100.0, "closed", "nope")
    m = excursions.arm_marked(conn, "automations_trade", "a", [{"position_id": "S1", "net_pnl": 40.0}])
    assert (m["closed"], m["open"], m["open_n"], m["marked"]) == (40.0, 0.0, 0, 40.0)
