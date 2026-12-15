"""core.analysis: streaks, drawdown episodes, profit durability, the reshuffle stress test, and the
per-arm reading and CLI built from them (packages/core/docs/module-map.md)."""

import argparse
import sqlite3

import pytest

from cherrypick.core import analysis, ledgers
from cherrypick.core.analysis import __main__ as cli


# --------------------------------------------------------------------------- streaks
def test_streaks_longest_runs_and_current():
    s = analysis.streaks([10, 5, -3, -4, -1, 7, 2])
    assert s["longest_win"] == 2
    assert s["longest_loss"] == 3
    assert s["current"] == {"kind": "win", "length": 2}


def test_a_flat_trade_ends_a_run_and_is_neither():
    s = analysis.streaks([5, 5, 0, 5])
    assert s["longest_win"] == 2
    assert s["current"] == {"kind": "win", "length": 1}
    assert analysis.streaks([5, 0])["current"] is None


def test_streaks_empty():
    assert analysis.streaks([]) == {"longest_win": 0, "longest_loss": 0, "current": None}


# --------------------------------------------------------------------------- drawdown episodes
def test_episode_from_a_high_through_a_low_to_a_new_high():
    dated = [("2026-10-01", 100), ("2026-10-02", -40), ("2026-10-05", -20), ("2026-10-06", 30),
             ("2026-10-07", 50)]  # fmt: skip
    [e] = analysis.drawdown_episodes(dated)
    assert e["peak_session"] == "2026-10-01" and e["peak_equity"] == 100
    assert e["low_session"] == "2026-10-05" and e["low_equity"] == 40
    assert e["depth"] == 60
    assert e["recovered_session"] == "2026-10-07"
    assert (e["sessions_falling"], e["sessions_recovering"]) == (2, 2)
    # Calendar days, across the weekend between the 2nd and the 5th.
    assert (e["days_falling"], e["days_recovering"]) == (4, 2)
    assert e["open"] is False


def test_losing_from_the_first_trade_is_a_drawdown_from_the_start():
    [e] = analysis.drawdown_episodes([("2026-10-01", -10), ("2026-10-02", -5)])
    assert e["peak_session"] is None and e["peak_equity"] == 0
    assert e["depth"] == 15 and e["sessions_falling"] == 2
    assert e["open"] is True
    # A recovery that has not happened has no length, not the length so far.
    assert e["recovered_session"] is None and e["sessions_recovering"] is None


def test_regaining_the_high_exactly_ends_the_episode():
    episodes = analysis.drawdown_episodes([("2026-10-01", 10), ("2026-10-02", -10), ("2026-10-03", 10)])
    assert len(episodes) == 1 and episodes[0]["open"] is False


def test_separate_episodes_are_listed_in_order():
    dated = [("2026-10-01", 10), ("2026-10-02", -5), ("2026-10-03", 10), ("2026-10-06", -20)]
    first, second = analysis.drawdown_episodes(dated)
    assert first["depth"] == 5 and not first["open"]
    assert second["peak_session"] == "2026-10-03" and second["depth"] == 20 and second["open"]


def test_no_episodes_on_a_rising_path():
    assert analysis.drawdown_episodes([("2026-10-01", 5), ("2026-10-02", 5)]) == []


# --------------------------------------------------------------------------- underwater
def test_underwater_is_the_fall_from_the_running_high_each_session():
    dated = [("2026-10-01", 10), ("2026-10-02", -5), ("2026-10-05", 10), ("2026-10-06", -20)]
    u = analysis.underwater(dated)
    assert u["series"] == [
        ["2026-10-01", 0.0],
        ["2026-10-02", -5.0],
        ["2026-10-05", 0.0],
        ["2026-10-06", -20.0],
    ]
    assert u["current"] == -20.0 and u["max"] == -20.0
    assert u["episodes"] == 2 and u["closed"] == 1


def test_underwater_typical_is_the_median_episode_depth_open_one_included():
    # Depths 5 (closed), 20 (closed), 8 (open): median 8.
    dated = [
        ("2026-10-01", 10),
        ("2026-10-02", -5),
        ("2026-10-03", 5),
        ("2026-10-06", -20),
        ("2026-10-07", 30),
        ("2026-10-08", -8),
    ]
    assert analysis.underwater(dated)["typical"] == -8.0


def test_underwater_recovery_days_average_closed_episodes_only():
    # Closed: 10-01 high to 10-03 new high (2 days), 10-03 to 10-10 (7 days). The open one is left out.
    dated = [
        ("2026-10-01", 10),
        ("2026-10-02", -5),
        ("2026-10-03", 10),
        ("2026-10-06", -20),
        ("2026-10-10", 30),
        ("2026-10-13", -1),
    ]
    u = analysis.underwater(dated)
    assert u["recovery_days"] == 4.5 and u["closed"] == 2 and u["episodes"] == 3


def test_underwater_from_the_start_counts_from_the_first_session():
    u = analysis.underwater([("2026-10-01", -10), ("2026-10-05", 20)])
    assert u["recovery_days"] == 4.0


def test_underwater_with_no_closed_episode_has_no_recovery_days():
    u = analysis.underwater([("2026-10-01", 5), ("2026-10-02", -10)])
    assert u["recovery_days"] is None and u["current"] == -10.0


def test_underwater_on_nothing_is_flat():
    assert analysis.underwater([]) == {
        "series": [],
        "current": 0.0,
        "max": 0.0,
        "typical": 0.0,
        "recovery_days": None,
        "episodes": 0,
        "closed": 0,
    }


# --------------------------------------------------------------------------- durability
def test_durability_removes_the_largest_winners_only():
    nets = [100, 50, 10, -20] + [-1] * 16  # 20 trades, net 124
    d = analysis.durability(nets, fractions=(0.05, 0.10))
    assert d["net"] == 124 and d["trades"] == 20
    five, ten = d["without_top"]
    assert (five["asked"], five["removed"], five["net"]) == (1, 1, 24)
    assert (ten["asked"], ten["removed"], ten["net"]) == (2, 2, -26)
    assert five["sign_flips"] is False and ten["sign_flips"] is True


def test_durability_says_when_there_were_fewer_winners_than_asked():
    d = analysis.durability([30, -1, -1, -1], fractions=(0.5,))
    [row] = d["without_top"]
    assert row["asked"] == 2 and row["removed"] == 1 and row["net"] == -3


def test_durability_empty():
    d = analysis.durability([])
    assert d["net"] == 0 and all(r["removed"] == 0 for r in d["without_top"])


# --------------------------------------------------------------------------- stress
def test_stress_is_withheld_on_a_short_sample():
    s = analysis.stress([1.0, -2.0, 3.0])
    assert s["reordered"] is None and s["grouped"] is None
    assert "fewer than" in s["withheld"]
    assert s["historical"] == 2.0


def test_stress_is_deterministic_and_reads_the_quantile():
    values = [10.0, -30.0, 5.0, 20.0, -15.0] * 6
    a = analysis.stress(values, resamples=300)
    b = analysis.stress(values, resamples=300)
    assert a == b
    assert a["withheld"] is None
    # Ordering the losses together is always possible, so some shuffle must go deeper than the
    # recorded path, and the 95th percentile of hundreds of shuffles is past the recorded figure.
    assert a["reordered"] > a["historical"]
    assert a["grouped"] > 0


def test_stress_only_reorders_never_resamples():
    # One -50 among +10s: every ORDER of these sessions has a max drawdown of exactly 50 (the loss
    # always falls from the high before it). A with-replacement draw could hold the -50 twice and
    # read 100, which is a different sample, not a different order -- the bug this guards.
    values = [10.0] * 24 + [-50.0]
    s = analysis.stress(values, resamples=500)
    assert s["reordered"] == 50.0 and s["grouped"] == 50.0


# --------------------------------------------------------------------------- one arm
def _rec(net, session, **kw):
    return {"arm": "control", "net_pnl": net, "session": session, "slippage": None, "capital": None,
            "max_profit": None, **kw}  # fmt: skip


def test_arm_reading_orders_by_session_then_entry_time_and_skips_unscored():
    records = [
        _rec(-5.0, "2026-10-02", entry_time="2026-10-02T10:00"),
        _rec(20.0, "2026-10-01", entry_time="2026-10-01T11:00"),
        _rec(-3.0, "2026-10-02", entry_time="2026-10-02T09:30"),
        _rec(None, "2026-10-03"),
    ]
    r = analysis.arm_reading(records)
    assert r["version"] == analysis.VERSION
    assert r["reading"]["sample"] == 3 and r["reading"]["unscored"] == 1
    assert r["best_trade"] == {"net": 20.0, "session": "2026-10-01", "entry_time": "2026-10-01T11:00"}
    assert r["worst_trade"]["net"] == -5.0
    assert r["streaks"]["current"] == {"kind": "loss", "length": 2}
    # Per session the two losses on the 2nd are one losing day.
    assert r["session_streaks"]["current"] == {"kind": "loss", "length": 1}
    assert r["session_streaks"]["longest_win"] == 1
    assert r["drawdowns"]["count"] == 1 and r["drawdowns"]["open"]["depth"] == 8.0
    assert r["coverage"] == {"trades": 3, "entry_time": 3, "exit_time": 0, "entry_spot": 0, "exit_spot": 0}


def test_arm_reading_of_nothing():
    r = analysis.arm_reading([])
    assert r["best_trade"] is None and r["drawdowns"]["count"] == 0
    assert r["stress"]["withheld"]


# --------------------------------------------------------------------------- the flies trade fields
def _flies_db(path, *, with_trade_columns=True):
    conn = sqlite3.connect(path)
    extra = ", entry_time TEXT, exit_time TEXT, underlying_at_entry REAL, settlement_price REAL"
    conn.execute(
        "CREATE TABLE fly_positions (symbol TEXT, arm TEXT, entry_mode TEXT, gross_pnl REAL, "
        f"fees REAL, trade_date TEXT, status TEXT{extra if with_trade_columns else ''})"
    )
    if with_trade_columns:
        conn.executemany(
            "INSERT INTO fly_positions VALUES (?,?,?,?,?,?,'settled',?,?,?,?)",
            [
                ("SPX", "control", "outright", 120.0, 4.0, "2026-10-14", "2026-10-14T10:05:00",
                 "2026-10-14T16:15:00", 6650.5, 6671.25),
                ("SPX", "control", "outright", -80.0, 4.0, "2026-10-15", "2026-10-15T10:05:00",
                 "2026-10-15T16:15:00", None, 6702.0),
            ],
        )  # fmt: skip
    else:
        conn.execute(
            "INSERT INTO fly_positions VALUES ('SPX','control','outright',10.0,1.0,'2026-10-14','settled')"
        )
    conn.commit()
    return conn


def test_flies_reader_supplies_the_trade_fields(tmp_path):
    conn = _flies_db(tmp_path / "f.db")
    conn.row_factory = sqlite3.Row
    first, second = sorted(ledgers.READERS["fly_book"](conn), key=lambda r: r["session"])
    assert first["entry_time"] == "2026-10-14T10:05:00" and first["exit_time"] == "2026-10-14T16:15:00"
    assert (first["entry_spot"], first["exit_spot"]) == (6650.5, 6671.25)
    # An unrecorded spot stays None, never zero.
    assert second["entry_spot"] is None and second["exit_spot"] == 6702.0


def test_flies_reader_on_a_ledger_older_than_the_columns(tmp_path):
    conn = _flies_db(tmp_path / "f.db", with_trade_columns=False)
    conn.row_factory = sqlite3.Row
    [r] = ledgers.READERS["fly_book"](conn)
    assert all(r[f] is None for f in analysis.TRADE_FIELDS)


# --------------------------------------------------------------------------- CLI
def test_cli_reads_a_flies_ledger(tmp_path):
    _flies_db(tmp_path / "f.db").close()
    out = cli.cmd_read(argparse.Namespace(db=str(tmp_path / "f.db"), schema="fly_book", start=None, end=None))
    assert out["ok"] and out["version"] == analysis.VERSION and out["n_records"] == 2
    control = out["groups"]["control"]
    assert control["reading"]["net_pnl"] == 32.0  # (120 - 4) + (-80 - 4)
    assert control["coverage"]["entry_spot"] == 1


def test_cli_refuses_an_era_on_a_schema_without_one(tmp_path):
    _flies_db(tmp_path / "f.db").close()
    args = argparse.Namespace(db=str(tmp_path / "f.db"), schema="fly_book", start=None, end=None, era="v2")
    out = cli.cmd_read(args)
    assert out["ok"] is False and "carry no era" in out["error"]
    args.era = "ALL"
    assert cli.cmd_read(args)["ok"] is True


def test_cli_refuses_an_unknown_schema(tmp_path):
    out = cli.cmd_read(argparse.Namespace(db=str(tmp_path / "x.db"), schema="nope", start=None, end=None))
    assert out == {"ok": False, "error": "unknown schema 'nope'"}


@pytest.mark.parametrize("argv", [["read", "--db", "x.db", "--schema", "nope"]])
def test_cli_main_rejects_a_schema_it_does_not_know(argv):
    with pytest.raises(SystemExit):
        cli.main(argv)


# --------------------------------------------------------------------------- execution sensitivity
def _s(net, slip, basis="cost", session="2026-10-01"):
    return {"arm": "control", "net_pnl": net, "slippage": slip, "slippage_basis": basis, "session": session,
            "capital": None, "max_profit": None}  # fmt: skip


def test_the_ladder_takes_k_minus_one_slippages_off_the_net():
    e = analysis.execution_sensitivity([_s(100.0, 20.0), _s(50.0, 10.0)])
    assert (e["scope"], e["basis"], e["net"], e["slippage"]) == ("all", "cost", 150.0, 30.0)
    assert [(r["multiple"], r["net"]) for r in e["rows"]] == [
        (1.0, 150.0),
        (1.5, 135.0),
        (2.0, 120.0),
        (3.0, 90.0),
    ]
    assert e["rows"][2]["change"] == -0.2
    assert e["breakeven_multiple"] == 6.0  # 150 of net is five more slippages of 30


def test_the_two_x_row_agrees_with_core_metrics():
    from cherrypick.core.metrics import calibration_reading

    records = [_s(100.0, 20.0, session="2026-10-01"), _s(-40.0, 12.0, session="2026-10-02")]
    e = analysis.execution_sensitivity(records)
    two = next(r for r in e["rows"] if r["multiple"] == 2.0)
    assert two["net"] == calibration_reading(records)["net_pnl_2x_slippage"]


def test_partial_coverage_reads_the_covered_trades_and_their_own_net():
    e = analysis.execution_sensitivity([_s(100.0, 20.0), _s(500.0, None)])
    assert (e["scope"], e["covered"], e["trades"]) == ("covered", 1, 2)
    assert e["net"] == 100.0, "the covered trades' own net, never the arm's 600"


def test_a_losing_net_has_no_breakeven():
    e = analysis.execution_sensitivity([_s(-100.0, 20.0)])
    assert e["breakeven_multiple"] is None
    assert e["rows"][-1]["net"] == -140.0


@pytest.mark.parametrize(
    "records, why",
    [([_s(10.0, None)], "records its slippage"), ([_s(10.0, 0.0), _s(5.0, 0.0)], "never wired up")],
)
def test_the_ladder_is_withheld_with_its_reason(records, why):
    e = analysis.execution_sensitivity(records)
    assert e["rows"] == [] and why in e["withheld"]


def test_arm_reading_carries_the_ladder():
    assert analysis.arm_reading([_s(100.0, 20.0)])["execution"]["slippage"] == 20.0


def test_session_calendar_marks_every_weekday_from_the_first_entry():
    """Thanksgiving week 2026: a close, a quiet run, the holiday, the early close, an unknown day."""
    from cherrypick.core.analysis import session_calendar

    dated = [("2026-11-23", 10.0), ("2026-11-27", 5.0)]
    ran = {d: _every_minute(d, "09:30", "16:00") for d in ("2026-11-23", "2026-11-24", "2026-11-27")}
    cells = session_calendar(dated, "2026-11-23", ran)
    assert cells == [
        {"date": "2026-11-23", "net": 10.0},
        {"date": "2026-11-24", "net": 0.0, "quiet": True},
        {"date": "2026-11-25"},
        {"date": "2026-11-26", "holiday": True},
        {"date": "2026-11-27", "net": 5.0, "early_close": True},
    ]


def test_session_calendar_without_a_record_of_runs_knows_only_the_closes():
    from cherrypick.core.analysis import session_calendar

    cells = session_calendar([("2026-11-30", 1.0), ("2026-12-02", 2.0)], "2026-11-30", None)
    assert cells == [
        {"date": "2026-11-30", "net": 1.0},
        {"date": "2026-12-01"},
        {"date": "2026-12-02", "net": 2.0},
    ]
    assert session_calendar([], None, None) == []


def _et(day: str, hhmm: str) -> float:
    from datetime import datetime

    from cherrypick.core.clock import ET

    return datetime.fromisoformat(f"{day}T{hhmm}").replace(tzinfo=ET).timestamp()


def _every_minute(day: str, start: str, end: str) -> list[float]:
    t, stop = _et(day, start), _et(day, end)
    return [t + 60 * i for i in range(int((stop - t) // 60) + 1)]


def test_sessions_run_reads_the_schemas_own_loop_log(tmp_path):
    """2026-12-01 ran all day; 12-02 stopped at 09:54 (the host went down), so it is partial."""
    db = tmp_path / "ladder.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE ladder_loop_iterations (id INTEGER PRIMARY KEY, ran_at REAL, session_date TEXT)"
    )
    rows = [(t, "2026-12-01") for t in _every_minute("2026-12-01", "08:15", "19:59")]
    rows += [(t, "2026-12-02") for t in _every_minute("2026-12-02", "08:15", "09:54")]
    conn.executemany(
        "INSERT INTO ladder_loop_iterations (ran_at, session_date) VALUES (?, ?)", [*rows, (1.0, None)]
    )
    conn.commit()
    conn.close()
    from cherrypick.core.analysis import loop_gap

    ran = ledgers.sessions_run(str(db), "ladder_lot")
    assert list(ran) == ["2026-12-01", "2026-12-02"]
    assert loop_gap("2026-12-01", ran["2026-12-01"]) is None
    assert loop_gap("2026-12-02", ran["2026-12-02"]) == {"from": "09:54", "to": "16:00"}
    assert ledgers.sessions_run(str(db), "meic_ic") is None  # MEIC keeps no loop log
    assert ledgers.sessions_run(str(db), "weeklyput_put") is None  # its table is not in this file


def test_a_gap_in_the_regular_session_makes_it_partial():
    from cherrypick.core.analysis import loop_gap

    day = "2026-12-03"
    assert loop_gap(day, _every_minute(day, "09:30", "16:00")) is None
    assert loop_gap(day, _every_minute(day, "09:45", "16:00")) is None  # a late start under the limit
    assert loop_gap(day, _every_minute(day, "10:05", "16:00")) == {"from": "09:30", "to": "10:05"}
    midday = _every_minute(day, "09:30", "11:00") + _every_minute(day, "12:00", "16:00")
    assert loop_gap(day, midday) == {"from": "11:00", "to": "12:00"}
    # A session still running is measured to now, not to its close; before the open it has no gap.
    running = _every_minute(day, "09:30", "11:00")
    assert loop_gap(day, running, now=_et(day, "11:00")) is None
    assert loop_gap(day, running) == {"from": "11:00", "to": "16:00"}
    assert loop_gap(day, [], now=_et(day, "09:00")) is None
    # A half day closes at 13:00: a loop that ran to then ran the whole session.
    assert loop_gap("2026-11-27", _every_minute("2026-11-27", "09:30", "12:59")) is None


def test_a_partial_session_is_never_quiet():
    """A session cut short closed nothing because nothing ran: partial, not $0 quiet. One that closed
    something keeps its net and is marked partial too."""
    from cherrypick.core.analysis import session_calendar

    gap = {"from": "09:54", "to": "16:00"}
    ran = {
        "2026-11-30": _every_minute("2026-11-30", "08:15", "19:59"),
        "2026-12-01": _every_minute("2026-12-01", "08:15", "09:54"),
        "2026-12-02": _every_minute("2026-12-02", "08:15", "09:54"),
    }
    cells = session_calendar([("2026-12-02", -4533.14)], "2026-11-30", ran)
    assert cells == [
        {"date": "2026-11-30", "net": 0.0, "quiet": True},
        {"date": "2026-12-01", "partial": gap},
        {"date": "2026-12-02", "net": -4533.14, "partial": gap},
    ]


def test_holds_overnight_follows_the_open_readers():
    assert not ledgers.holds_overnight("meic_ic") and not ledgers.holds_overnight("fly_book")
    assert ledgers.holds_overnight("ladder_lot") and ledgers.holds_overnight("weeklyput_put")


def test_a_live_meic_close_is_analysed_under_the_arm_that_took_it(tmp_path):
    """The analysis bridge groups as the metrics bridge does: a live close under its `live_arm`."""
    path = tmp_path / "meic_trades.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE ic_trades (symbol TEXT, arm TEXT, live_arm TEXT, pnl REAL, fees REAL, exit_time TEXT)"
    )
    conn.executemany(
        "INSERT INTO ic_trades (symbol, arm, live_arm, pnl, fees, exit_time) VALUES (?,?,?,?,?,?)",
        [
            ("SPX", "live", "pm-200", 200.0, 5.0, "2026-10-27T15:45:00"),
            ("SPX", "live", None, 40.0, 2.0, "2026-10-15T15:45:00"),
        ],
    )
    conn.commit()
    conn.close()
    out = cli.cmd_read(argparse.Namespace(db=str(path), schema="meic_ic", start=None, end=None))
    assert out["ok"] is True
    assert set(out["groups"]) == {"pm-200", "live"}


def test_session_calendar_marks_the_days_holding_a_position_at_the_close():
    """#1744: a day that closed nothing but carried a position says so (`held`); a holiday never does."""
    from cherrypick.core.analysis import session_calendar

    dated = [("2026-11-23", 10.0)]
    ran = {d: _every_minute(d, "09:30", "16:00") for d in ("2026-11-23", "2026-11-24")}
    held = {"2026-11-24": 2, "2026-11-26": 1, "2026-11-27": 0}
    cells = session_calendar(dated, "2026-11-23", ran, last="2026-11-27", held=held)
    assert cells == [
        {"date": "2026-11-23", "net": 10.0},
        {"date": "2026-11-24", "net": 0.0, "quiet": True, "held": 2},
        {"date": "2026-11-25"},
        {"date": "2026-11-26", "holiday": True},
        {"date": "2026-11-27", "early_close": True},
    ]


def test_arm_reading_counts_floor_settled_and_leaves_every_figure_alone():
    """`modeled` counts the modeled closes by kind; with the marker taken off the same rows, every
    other figure is the same, and no `modeled` key is there at all."""
    rows = [
        _rec(120.0, "2026-10-01", entry_time="2026-10-01T10:00"),
        _rec(-410.0, "2026-10-02", entry_time="2026-10-02T10:00", floor_settled=True),
        _rec(60.0, "2026-10-03", entry_time="2026-10-03T10:00", floor_settled=False),
    ]
    marked = analysis.arm_reading(rows)
    plain = analysis.arm_reading([{**r, "floor_settled": False} for r in rows])
    assert marked["modeled"] == {"floor_settled": 1}
    assert "modeled" not in plain
    assert {k: v for k, v in marked.items() if k != "modeled"} == plain


def test_modeled_is_every_kind_floortotals_names_and_counts_each():
    """`MODELED` is core's one list of kinds, so a close priced on a stand-in or beyond the band is
    counted beside a floor settlement, and every other figure stays as the unmarked rows read."""
    from cherrypick.core import floortotals

    assert analysis.MODELED is floortotals.KINDS
    rows = [
        _rec(120.0, "2026-10-01", entry_time="2026-10-01T10:00", estimated=True),
        _rec(-410.0, "2026-10-02", entry_time="2026-10-02T10:00", floor_settled=True),
        _rec(60.0, "2026-10-03", entry_time="2026-10-03T10:00", bounded=True, estimated=True),
        _rec(30.0, "2026-10-06", entry_time="2026-10-06T10:00", no_official_close=True),
    ]
    marked = analysis.arm_reading(rows)
    plain = analysis.arm_reading([{**r, **dict.fromkeys(floortotals.KINDS, False)} for r in rows])
    assert marked["modeled"] == {"floor_settled": 1, "estimated": 2, "bounded": 1, "no_official_close": 1}
    assert {k: v for k, v in marked.items() if k != "modeled"} == plain
