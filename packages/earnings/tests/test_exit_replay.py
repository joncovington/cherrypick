"""The exit replay: why a control trade that crossed its profit target did not close there.

`trades.max_unrealized_pnl` moves on any usable mark, including entry-session and pre-09:40 marks that
no rule may act on, so a high peak alone says nothing about a missed exit. These tests pin the
classification of the first crossing, the executable peak beside the raw one, and that no count spans
a measurement break.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from cherrypick.earnings import exit_replay as xr

ET = ZoneInfo("America/New_York")
CONFIG = {
    "strategies": {
        "iron_condor": {"profit_target_pct": 0.5, "stop_loss_credit_multiple": 1.5},
        "iron_fly": {"profit_target_pct": 0.5, "stop_loss_credit_multiple": 1.5},
    },
    "management": {"hold_winners_max_days": 3, "exec_window_start": "09:40"},
}


def _ts(day: str, hhmm: str) -> float:
    return datetime.strptime(f"{day} {hhmm}", "%Y-%m-%d %H:%M").replace(tzinfo=ET).timestamp()


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE trades (order_id TEXT, symbol TEXT, strategy TEXT, arm TEXT, status TEXT,"
        " opened_at REAL, closed_at REAL, entry_credit REAL, quantity INTEGER, hold_days INTEGER,"
        " exit_reason TEXT, max_unrealized_pnl REAL, pnl REAL, entry_cost REAL, exit_cost REAL);"
        "CREATE TABLE position_marks (id INTEGER PRIMARY KEY, order_id TEXT, marked_at REAL,"
        " session_date TEXT, exit_debit REAL, unrealized_pnl REAL, usable INTEGER);"
        "CREATE TABLE management_events (id INTEGER PRIMARY KEY, order_id TEXT, occurred_at REAL,"
        " session_date TEXT, action TEXT, reason TEXT, executed INTEGER, gate TEXT, mark_id INTEGER);"
        "CREATE TABLE measurement_breaks (break_date TEXT, key TEXT);"
    )
    return c


def _trade(
    conn,
    oid,
    *,
    day="2026-11-02",
    reason="stop_loss",
    credit=4.0,
    hold=1,
    strategy="iron_condor",
    arm=None,
    peak=None,
    closed=None,
    pnl=-100.0,
):
    conn.execute(
        "INSERT INTO trades VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            oid,
            "ZZZ",
            strategy,
            arm or f"strat_test:{strategy}",
            "closed",
            _ts(day, "15:45"),
            _ts(*(closed or (day, "15:50"))),
            credit,
            1,
            hold,
            reason,
            peak,
            pnl,
            5.0,
            1.0,
        ),
    )


def _mark(conn, oid, day, hhmm, debit, *, usable=1, credit=4.0):
    cur = conn.execute(
        "INSERT INTO position_marks (order_id, marked_at, session_date, exit_debit, unrealized_pnl, usable)"
        " VALUES (?,?,?,?,?,?)",
        (oid, _ts(day, hhmm), day, debit, (credit - debit) * 100, usable),
    )
    return cur.lastrowid


def _event(conn, oid, day, mark_id, reason, *, gate=None, executed=0):
    conn.execute(
        "INSERT INTO management_events (order_id, occurred_at, session_date, action, reason, executed, gate,"
        " mark_id) VALUES (?,?,?,?,?,?,?,?)",
        (oid, _ts(day, "10:00"), day, "close_all", reason, executed, gate, mark_id),
    )


def _rows(out):
    return {r["order_id"]: r for r in out["trades"]}


def test_a_crossed_target_that_closed_otherwise_is_listed(conn):
    _trade(conn, "MISS")
    m = _mark(conn, "MISS", "2026-11-03", "10:00", 1.5)  # profit 2.5 >= 0.5 * 4
    _event(conn, "MISS", "2026-11-03", m, "profit_target", gate="spread_too_wide")
    _trade(conn, "TOOK", reason="profit_target")
    _mark(conn, "TOOK", "2026-11-03", "10:00", 1.5)
    _trade(conn, "NEVER")
    _mark(conn, "NEVER", "2026-11-03", "10:00", 3.0)  # profit 1.0 < 2.0
    out = xr.missed_targets(conn, "iron_condor", CONFIG)
    assert set(_rows(out)) == {"MISS"}


@pytest.mark.parametrize(
    "case, expected",
    [
        ("entry", "entry_session"),
        ("early", "before_exec_window"),
        ("gated", "spread_too_wide"),
        ("outranked", "outranked"),
        ("silent", "no_event"),
    ],
)
def test_each_crossing_gets_one_class(conn, case, expected):
    _trade(conn, "T")
    if case == "entry":
        _mark(conn, "T", "2026-11-02", "15:55", 1.0)
    elif case == "early":
        _mark(conn, "T", "2026-11-03", "09:35", 1.0)
    else:
        m = _mark(conn, "T", "2026-11-03", "10:00", 1.0)
        if case == "gated":
            _event(conn, "T", "2026-11-03", m, "profit_target", gate="spread_too_wide")
        elif case == "outranked":
            _event(conn, "T", "2026-11-03", m, "assignment_risk", executed=1)
    row = _rows(xr.missed_targets(conn, "iron_condor", CONFIG))["T"]
    assert row["first_crossing"]["class"] == expected


def test_peak_is_reported_executable_and_raw(conn):
    _trade(conn, "T", peak=350.0)
    _mark(conn, "T", "2026-11-03", "09:35", 0.5)  # 87.5% of credit, before the window
    _mark(conn, "T", "2026-11-03", "10:00", 2.5)  # 37.5%: between arming (25%) and target (50%)
    row = _rows(xr.missed_targets(conn, "iron_condor", CONFIG))["T"]
    assert row["max_unrealized_pnl"] == 350.0
    assert row["executable_peak"]["share_of_credit"] == pytest.approx(0.375)
    assert row["executable_peak"]["band"] == "arming_to_target"


def test_overheld_rows_carry_their_max_hold_gates(conn):
    _trade(conn, "OVER", reason="stop_loss", hold=4)
    _event(conn, "OVER", "2026-11-05", None, "max_hold", gate="spread_too_wide")
    _event(conn, "OVER", "2026-11-05", None, "max_hold", gate="spread_too_wide")
    _trade(conn, "CAP", reason="max_hold", hold=3)
    out = xr.missed_targets(conn, "iron_condor", CONFIG)
    over = {r["order_id"]: r for r in out["overheld"]}
    assert set(over) == {"OVER"}
    assert over["OVER"]["max_hold_gates"] == {"spread_too_wide": 2}


def test_counts_never_pool_across_a_break(conn):
    conn.execute("INSERT INTO measurement_breaks VALUES ('2026-10-30', 'entry_and_exit_patience')")
    for oid, day in (("OLD", "2026-10-27"), ("NEW", "2026-11-02")):
        _trade(conn, oid, day=day)
        nxt = "2026-10-28" if oid == "OLD" else "2026-11-03"
        _mark(conn, oid, nxt, "10:00", 1.0)
    out = xr.missed_targets(conn, "iron_condor", CONFIG)
    assert set(out["by_interval"]) == {"before 2026-10-30", "from 2026-10-30"}
    assert all(sum(v["classes"].values()) == 1 for v in out["by_interval"].values())


def test_every_loser_is_banded_by_its_executable_peak(conn):
    _trade(conn, "GAVE")  # never crossed the 50% target; peaked at 37.5% on an executable mark
    _mark(conn, "GAVE", "2026-11-03", "10:00", 2.5)
    _trade(conn, "EARLY")  # its only high mark is before the window
    _mark(conn, "EARLY", "2026-11-03", "09:35", 2.5)
    _mark(conn, "EARLY", "2026-11-03", "10:00", 3.8)
    out = xr.missed_targets(conn, "iron_condor", CONFIG)
    assert out["trades"] == []
    assert out["loser_peaks_by_interval"]["all"] == {"arming_to_target": 1, "below_arming": 1}


def test_a_history_book_is_never_read(conn):
    _trade(conn, "TWIN", arm="advised:x:iron_condor")
    _mark(conn, "TWIN", "2026-11-03", "10:00", 1.0)
    assert xr.missed_targets(conn, "iron_condor", CONFIG)["trades"] == []


def test_the_verb_creates_no_ledger(tmp_path):
    missing = tmp_path / "paper_trades.db"
    with pytest.raises(sqlite3.OperationalError):
        xr.main(["missed-targets", "--strategy", "iron_condor", "--db", str(missing)])
    assert not missing.exists()


def test_the_verbs_take_the_directional_credit_spread(tmp_path):
    """A credit trade the replay's arithmetic already fits: the command line accepts it."""
    missing = tmp_path / "paper_trades.db"
    for argv in (["missed-targets"], ["derive", "--policy", "control"]):
        with pytest.raises(sqlite3.OperationalError):
            xr.main([*argv, "--strategy", "directional_credit_spread", "--db", str(missing)])


# --- derive: replaying an exit policy over the control's recorded marks ---------------------------
# Credit 4.00, target 50% (debit <= 2.00), stop 1.5x (debit >= 6.00), trailing arms at 25% (<= 3.00).


def _stopped(conn, oid="S", **kw):
    """Opened 11-02, peaked at 30% on 11-03 10:00, back to breakeven at 11:00, stopped 11-04 10:00."""
    _trade(conn, oid, reason="stop_loss", closed=("2026-11-04", "10:00"), pnl=-200.0, **kw)
    _mark(conn, oid, "2026-11-03", "10:00", 2.8)
    _mark(conn, oid, "2026-11-03", "11:00", 4.0)
    _mark(conn, oid, "2026-11-04", "10:00", 6.0)


def _derived(out, oid):
    return {r["order_id"]: r for r in out["trades"]}[oid]


def test_a_trailing_policy_closes_at_the_first_trigger_mark(conn):
    _stopped(conn)
    out = xr.derive(conn, "iron_condor", "protect-breakeven", CONFIG)
    row = _derived(out, "S")
    assert row["derived_exit"]["session"] == "2026-11-03"
    assert row["derived_exit"]["reason"] == "protect-breakeven"
    assert row["derived_net"] == pytest.approx(0.0 - 5.0 - 1.0)
    assert row["recorded_net"] == pytest.approx(-200.0 - 5.0 - 1.0)


def test_a_policy_that_never_triggers_keeps_the_recorded_exit(conn):
    _trade(conn, "Q", reason="stop_loss", closed=("2026-11-03", "11:00"), pnl=-200.0)
    _mark(conn, "Q", "2026-11-03", "10:00", 3.6)  # 10%: never arms
    _mark(conn, "Q", "2026-11-03", "11:00", 6.0)
    row = _derived(xr.derive(conn, "iron_condor", "protect-breakeven", CONFIG), "Q")
    assert row["derived_exit"] is None
    assert row["derived_net"] == row["recorded_net"]


def test_a_mark_before_the_window_does_not_arm_a_policy(conn):
    _trade(conn, "E", reason="stop_loss", closed=("2026-11-03", "11:00"), pnl=-200.0)
    _mark(conn, "E", "2026-11-03", "09:35", 2.8)
    _mark(conn, "E", "2026-11-03", "10:00", 4.0)
    _mark(conn, "E", "2026-11-03", "11:00", 6.0)
    assert _derived(xr.derive(conn, "iron_condor", "protect-breakeven", CONFIG), "E")["derived_exit"] is None


def test_a_hold_cap_closes_on_its_session(conn):
    _stopped(conn)
    row = _derived(xr.derive(conn, "iron_condor", "hold-1", CONFIG), "S")
    assert row["derived_exit"] == {"session": "2026-11-03", "reason": "hold-1", "share_of_credit": 0.3}


def test_a_hole_in_the_path_is_not_derivable(conn):
    _trade(conn, "H", reason="stop_loss", closed=("2026-11-05", "10:00"))
    _mark(conn, "H", "2026-11-03", "10:00", 3.6)
    _mark(conn, "H", "2026-11-05", "10:00", 6.0)
    _trade(conn, "OTHER", reason="stop_loss", closed=("2026-11-04", "10:00"))
    _mark(conn, "OTHER", "2026-11-03", "10:00", 3.6)
    _mark(conn, "OTHER", "2026-11-04", "10:00", 6.0)  # 11-04 was a session; H has no mark in it
    out = xr.derive(conn, "iron_condor", "protect-breakeven", CONFIG)
    assert "H" not in {r["order_id"] for r in out["trades"]}
    assert out["not_derivable"]["hole_in_path"] == 1


def test_a_natural_basis_trade_is_not_derivable(conn):
    _stopped(conn, day="2026-10-20")
    out = xr.derive(conn, "iron_condor", "protect-breakeven", CONFIG)
    assert out["trades"] == []
    assert out["not_derivable"]["natural_exit_basis"] == 1


def test_every_derivation_carries_its_validation(conn):
    _stopped(conn)
    v = xr.derive(conn, "iron_condor", "protect-half", CONFIG)["validation"]
    assert v == {"checked": 1, "agree": 1, "disagree": []}


def test_validation_names_a_trade_it_cannot_reproduce(conn):
    _stopped(conn)
    conn.execute("UPDATE trades SET exit_reason = 'profit_target' WHERE order_id = 'S'")
    v = xr.derive(conn, "iron_condor", "protect-half", CONFIG)["validation"]
    assert [d["order_id"] for d in v["disagree"]] == ["S"]


def test_recorded_and_derived_cover_the_same_trades(conn):
    _stopped(conn)
    _stopped(conn, oid="OLD", day="2026-10-20")
    out = xr.derive(conn, "iron_condor", "protect-breakeven", CONFIG)
    total = out["by_interval"]["all"]
    assert total["trades"] == 1
    assert total["recorded_net"] == pytest.approx(-206.0)
    assert total["derived_net"] == pytest.approx(-6.0)
