"""Item 114's script (meic_center_offset_item114.py): invented trades only, the store never read."""

from __future__ import annotations

import importlib.util
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "meic_center_offset_item114",
    Path(__file__).resolve().parents[1] / "scripts" / "meic_center_offset_item114.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

WINDOWS = {"design": ["2022-05-16", "2025-06-30"], "holdout": ["2025-07-01", "2026-10-12"]}
SPOT = 5000.0
BELOW = -0.0015  # 7.5 points below at 5000: past the threshold (5) but within one step (7.5 < 5 + 2.5)
DEEP = -0.003  # 15 points below: beyond the step
AT = 0.0


def _t(day: str, hour: str, offset: float, net: float, cost: float = 4.0) -> dict:
    return {"date": day, "hour": hour, "offset": offset, "spot": SPOT, "net": net, "cost": cost, "bp": 800.0}


def _days(n: int, start: date = date(2022, 6, 1), step: int = 7) -> list[str]:
    """n days a week apart, so a fixture spans both halves of its window."""
    return [(start + timedelta(days=step * i)).isoformat() for i in range(n)]


def _window(n: int, gap: float, *, deep: bool = True, start: date = date(2022, 6, 1)) -> list[dict]:
    """n sessions, each one 10:00 cell: a below entry earning `gap` more than its at entry (plus a
    little noise so t is finite), and a deep below entry doing the same when `deep`."""
    out = []
    for i, d in enumerate(_days(n, start)):
        wiggle = (i % 3 - 1) * 0.5 * abs(gap)
        out += [_t(d, "10", AT, 50.0), _t(d, "10", BELOW, 50.0 + gap + wiggle)]
        if deep:
            out.append(_t(d, "10", DEEP, 50.0 + gap + wiggle))
    return out


def _moves(trades: list[dict]) -> dict[str, int]:
    days = sorted({t["date"] for t in trades})
    return {d: (1 if i % 2 else -1) for i, d in enumerate(days)}


def _judge(trades, window="design", moves=None, **kw):
    meas = m.measures(trades, _moves(trades) if moves is None else moves, tuple(WINDOWS[window]))
    return m.judge(meas, window, entered=kw.pop("entered", True), cover=kw.pop("cover", None))


def test_the_reported_kit_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_chain_smokes_then_runs_the_design_only():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study-design"]
    assert m.CHAIN[1]["output"].endswith("study-design.json")


def test_side_reads_the_threshold_either_way():
    assert m.side(-0.0011) == "below"
    assert m.side(-0.001) == "at"
    assert m.side(0.001) == "at"
    assert m.side(0.0011) == "above"
    assert m.side(None) is None


def test_beyond_step_is_in_points_on_the_midpoint():
    # At 5000 the threshold is 5 points and the step 2.5 more, so beyond means more than 7.5 below.
    assert not m.beyond_step(_t("d", "10", -0.0015, 0))
    assert m.beyond_step(_t("d", "10", -0.0016, 0))
    assert not m.beyond_step({**_t("d", "10", -0.01, 0), "spot": None})


def test_a_cell_pairs_only_within_one_session_hour():
    trades = [_t("2023-01-03", "10", BELOW, 100.0), _t("2023-01-03", "11", AT, 0.0)]
    assert m.session_values(trades) == {}
    trades.append(_t("2023-01-03", "11", BELOW, 30.0))
    assert m.session_values(trades) == {"2023-01-03": 30.0}


def test_a_sessions_cells_average_into_one_value():
    d = "2023-01-03"
    trades = [
        _t(d, "10", BELOW, 100.0), _t(d, "10", AT, 0.0),
        _t(d, "12", BELOW, 10.0), _t(d, "12", BELOW, 30.0), _t(d, "12", AT, 0.0),
    ]  # fmt: skip
    assert m.session_values(trades) == {d: (100.0 + 20.0) / 2}


def test_stress_scales_each_trades_cost():
    d = "2023-01-03"
    trades = [_t(d, "10", BELOW, 10.0, cost=20.0), _t(d, "10", AT, 0.0, cost=0.0)]
    assert m.session_values(trades, stress=1.5) == {d: 0.0}


def test_direction_puts_an_unchanged_session_in_neither_subset():
    assert (m.direction(100, 101), m.direction(100, 99), m.direction(100, 100)) == (1, -1, 0)


def test_a_steady_gap_passes_the_design():
    got = _judge(_window(120, 20.0))
    assert got["verdict"] == "pass", got
    assert set(got["checks"]) == {
        "t_at_bar", "up_sessions_positive", "down_sessions_positive", "beyond_step_positive",
        "survives_cost_stress", "each_half_positive",
    }  # fmt: skip


def test_a_gap_only_on_up_days_fails():
    trades = _window(120, 20.0)
    moves = _moves(trades)
    flipped = [{**t, "net": 30.0} if moves[t["date"]] == -1 and t["offset"] != AT else t for t in trades]
    got = _judge(flipped, moves=moves)
    assert got["verdict"] == "fail"
    assert got["checks"]["down_sessions_positive"] is False


def test_a_gap_that_lives_within_one_step_fails_the_step_check():
    trades = [{**t, "net": 30.0} if t["offset"] == DEEP else t for t in _window(120, 20.0)]
    got = _judge(trades)
    assert got["checks"]["beyond_step_positive"] is False


def test_a_thin_subset_is_no_verdict_not_a_fail():
    got = _judge(_window(120, 20.0, deep=False))  # no entry beyond the step at all
    assert got["verdict"] == "no verdict"
    assert "beyond_step" in got["why"]


def test_no_cell_is_no_verdict():
    got = _judge([_t(d, "10", AT, 50.0) for d in _days(150)], moves={})
    assert got["verdict"] == "no verdict"
    assert "0 sessions hold a cell" in got["why"]


def test_the_holdout_has_its_own_floors_and_no_halves():
    trades = _window(60, 20.0, start=date(2025, 7, 1))
    assert _judge(trades, "design")["verdict"] == "no verdict"
    got = _judge(trades, "holdout")
    assert got["verdict"] == "pass"
    assert "each_half_positive" not in got["checks"]


def test_a_thin_window_an_unreadable_ledger_or_no_entry_is_no_verdict():
    trades = _window(120, 20.0)
    assert _judge(trades, cover={"missing_share": 0.06, "unreadable": []})["verdict"] == "no verdict"
    assert _judge(trades, cover={"missing_share": 0.0, "unreadable": ["x.db"]})["verdict"] == "no verdict"
    assert _judge(trades, entered=False)["verdict"] == "no verdict"


def test_the_registry_adds_the_sampler_on_pm200():
    reg = {"profiles": {"pm-200": {"_note": "x", "enabled": False, **m.DECLARED_BASE, "credit": 0.15}}}
    arm = m.study_registry(reg)["profiles"]["sampler"]
    assert arm["enabled"] is True and arm["credit"] == 0.15 and "_note" not in arm
    assert all(arm[k] == v for k, v in m.SET_ON_ARM.items())


@pytest.mark.parametrize(
    "change", [{"stop_trigger_ratio": 1.5}, {"wing_width_points": 15}, {"max_open_bp_dollars": 10_000}]
)
def test_the_registry_refuses_a_pm200_the_arm_is_not_declared_on(change):
    reg = {"profiles": {"pm-200": {**m.DECLARED_BASE, **change}}}
    with pytest.raises(SystemExit):
        m.study_registry(reg)


def test_a_stored_run_must_hold_the_declared_sampler():
    ok = {"arms": {"sampler": {"spec": {"params": dict(m.DECLARED)}}}}
    assert m.arm_problems(ok) == []
    moved = {"arms": {"sampler": {"spec": {"params": {**m.DECLARED, "min_minutes_between_entries": 30}}}}}
    assert m.arm_problems(moved)
    assert m.arm_problems({"arms": {}})


def test_the_smoke_counts_and_never_differences():
    trades = _window(5, 20.0)
    shows = m.smoke_shows(trades, sorted({t["date"] for t in trades}))
    assert shows["ok"] and shows["sessions_with_a_cell"] == 5
    assert not any("mean" in k or "net" in k for k in shows)
    one_each = [_t(d, "10", AT, 0.0) for d in _days(5)]
    assert m.smoke_shows(one_each, _days(5))["ok"] is False


def _args(**kw):
    base = {"smoke": False, "window": "holdout", "from_run": None, "workers": 1, "out": None}
    return SimpleNamespace(**{**base, **kw})


def test_the_holdout_is_refused_without_a_design_pass(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(m._settings, "load", lambda _p: {"windows": WINDOWS})
    monkeypatch.setattr(m, "out_dir", lambda: tmp_path)

    def never(*a, **k):
        raise AssertionError("the runner must not be called")

    monkeypatch.setattr(m.runner, "run", never)
    assert m.cmd_study(_args()) == 1
    assert "refused" in capsys.readouterr().out
    # A design on record that failed spends nothing either.
    (tmp_path / "study-design.json").write_text(
        '{"span": ["2022-05-16", "2025-06-30"], "run_id": "r", "verdict": {"sampler": "fail"},'
        ' "arms": {"sampler": {"verdict": "fail"}}}',
        encoding="utf-8",
    )
    assert m.cmd_study(_args()) == 1


def test_reported_figures_read_the_same_trades():
    trades = _window(30, 20.0)
    days = sorted({t["date"] for t in trades})
    vix = {d: 10.0 + i for i, d in enumerate(days)}
    got = m.reported(trades, vix, days, {d: {"trades": 3} for d in days})
    assert got["classes"] == {"below": 60, "at": 30, "above": 0}
    assert got["within_one_step"]["within_one_step"] == 30
    assert set(got["by_vix_tercile"]) == {"cuts", "low", "middle", "high"}
    assert got["sessions"] == {"window": 30, "entered": 30}


def test_a_ledger_row_reads_as_the_measures_expect():
    # The shape MEIC's replay ledgers hold: an ISO entry time and a per-share credit.
    row = {"trade_date": "2022-10-07", "entry_time": "2022-10-07 09:45:00-04:00", "offset": -0.002,
           "spot": 3700.0, "wing_width": 10.0, "net_credit": 2.1875, "quantity": 1, "pnl": 120.0,
           "fees": 6.0, "slippage": 3.0}  # fmt: skip
    got = m.trade(row)
    assert got["hour"] == "09" and got["net"] == 114.0 and got["cost"] == 9.0
    assert got["bp"] == round((10.0 - 2.1875) * 100, 2)


@pytest.mark.parametrize("bad", ["09:45:00", None, ""])
def test_an_entry_time_that_is_not_iso_stops_the_study(bad):
    with pytest.raises(SystemExit):
        m.entry_hour(bad)


def test_a_session_whose_ledger_never_finished_counts_missing():
    days = ["2023-01-03", "2023-01-04", "2023-01-05"]
    assert m.judged_days(days, ["2023-01-04.db"]) == ["2023-01-03", "2023-01-05"]
    cover = m.coverage(("2023-01-03", "2023-01-05"), m.judged_days(days, ["2023-01-04.db"]), [])
    assert cover["judged"] == 2 and cover["missing_share"] > 0
