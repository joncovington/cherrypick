"""Item 111's script (meic_otm_floor_item111.py): invented sessions only, the store never read."""

from __future__ import annotations

import importlib.util
import random
from datetime import date, timedelta
from pathlib import Path

import pytest

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "meic_otm_floor_item111", Path(__file__).resolve().parents[1] / "scripts" / "meic_otm_floor_item111.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

#: A small bootstrap for the tests: the declared counts are for the run.
FAST = {**m.EFFICIENCY, "resamples": 300, "paired_draws": 200}


def _registry(**pm200) -> dict:
    base = {
        "_note": "a comment the arms drop",
        "enabled": False,
        "stop_trigger_ratio": 2.0,
        "per_side_stop_management": True,
        "min_call_otm_pct": 0.0001,
        "min_put_otm_pct": 0.0001,
        "wing_width_points": 10,
    }
    return {"profiles": {"pm-200": {**base, **pm200}, "control": {"enabled": True}}}


def _days(n: int) -> list[str]:
    d0 = date(2023, 1, 2)
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def _sessions(nets: list[float], fee: float = 5.0) -> dict[str, dict]:
    return {
        d: {"net": x, "fees": fee if x else 0.0, "trades": 1 if x else 0}
        for d, x in zip(_days(len(nets)), nets, strict=True)
    }


def _condors(arm: str, nets: list[float], width: float = 10.0, credit: float = 2.0) -> dict[str, list[dict]]:
    return {
        d: [{"arm": arm, "trade_date": d, "entry_time": f"{d} 14:00", "put_strike": 100.0,
             "call_strike": 110.0,
             "wing_width": width, "net_credit": credit, "quantity": 1}]
        for d, x in zip(_days(len(nets)), nets, strict=True)
        if x
    }  # fmt: skip


class _Rep:
    def split(self, *a, **k):
        pass

    def advance(self, *a, **k):
        pass


def test_the_rules_are_complete():
    kit_rule.check_rule(m.RULE)
    assert set(m.EFFICIENCY) == {
        "min_sessions", "horizon", "resamples", "seed", "paired_draws", "paired_share", "pass_stress"
    }  # fmt: skip


def test_the_chain_smokes_then_runs_the_design_alone():
    from cherrypick.orchestrator import studychain

    assert [s["step"] for s in m.CHAIN] == ["smoke", "study-design"]
    assert m.CHAIN[0]["args"] == ["study", "--smoke"]
    assert m.CHAIN[1]["args"] == ["study", "--window", "design"]
    studychain.check(list(m.CHAIN), "CHAIN")


def test_the_smoke_span_sits_inside_the_design_window():
    from cherrypick.backtest import settings

    lo, hi = settings.DEFAULTS["windows"]["design"]
    assert lo <= m.SMOKE_SPAN[0] < m.SMOKE_SPAN[1] <= hi


def test_floor_binds_needs_a_refusal_and_a_changed_entry():
    on = {"floor_refusals": {"put_otm_below_floor": 3}, "entries_vs_n1": {"skipped": 1, "moved": 0}}
    assert m.floor_binds({"arms": {"floor": on}})
    assert not m.floor_binds({"arms": {"floor": {**on, "floor_refusals": {}}}})
    assert not m.floor_binds({"arms": {"floor": {**on, "entries_vs_n1": {"same": 10}}}})
    assert not m.floor_binds({"arms": {}})


def test_floor_is_n1_with_the_two_floors_and_nothing_else():
    p = m.study_registry(_registry())["profiles"]
    n1, floor = p["n1"], p["floor"]
    assert {k for k in set(n1) | set(floor) if n1.get(k) != floor.get(k)} == set(m.FLOORS)
    assert floor["min_call_otm_pct"] == 0.0035 and floor["min_put_otm_pct"] == 0.003
    assert n1["min_call_otm_pct"] == 0.0001 and n1["min_put_otm_pct"] == 0.0001
    assert n1["daily_ic_trade_target"] == 1 and n1["stop_resting"] is True
    assert (n1["paper_entry_window_start"], n1["entry_window_end"]) == ("14:00", "14:30")
    assert not any(k.startswith("_") for k in n1)
    assert p["floor-half"]["min_call_otm_pct"] == pytest.approx(0.00175)
    assert p["floor-1.5x"]["min_put_otm_pct"] == pytest.approx(0.0045)


@pytest.mark.parametrize("broken", [{"min_call_otm_pct": 0.0035}, {"min_put_otm_pct": 0.003}])
def test_the_guard_refuses_when_pm200_no_longer_holds_live_floors(broken):
    # The guard, shown to fire: put a floor back on pm-200 and n1 is no longer live's rule.
    with pytest.raises(SystemExit, match="would not be live's rule"):
        m.study_registry(_registry(**broken))


def test_the_guard_refuses_another_stop():
    with pytest.raises(SystemExit, match="no longer stops at 2.0x"):
        m.study_registry(_registry(stop_trigger_ratio=1.5))


def test_the_holdout_replays_the_floor_only_after_its_design_passed():
    assert m.arms_for("design", None) == ["n1", "floor", "floor-half", "floor-1.5x"]
    assert m.arms_for("holdout", None) == []
    failed = {"arms": {"floor": {"verdict": "fail"}}, "verdict": {"floor": "fail"}}
    assert m.arms_for("holdout", failed) == []
    passed = {"arms": {"floor": {"verdict": "pass"}}, "verdict": {"floor": "pass"}}
    assert m.arms_for("holdout", passed) == ["floor", "n1"]
    # A result that says pass in one table and fail in another passes nothing.
    mixed = {"arms": {"floor": {"verdict": "pass"}}, "verdict": {"floor": "fail"}}
    assert m.arms_for("holdout", mixed) == []


def test_series_counts_a_session_without_an_entry_at_zero():
    days = _days(3)
    rows = m.series({days[0]: {"net": 50.0, "fees": 4.0, "trades": 1}}, _condors("n1", [50.0]), days)
    assert [r["net"] for r in rows] == [50.0, 0.0, 0.0]
    assert [r["bp"] for r in rows] == [800.0, 0.0, 0.0]
    assert [r["trades"] for r in rows] == [1, 0, 0]


def test_path_efficiency_and_net_over_bp():
    assert m.path_efficiency([]) is None
    assert m.path_efficiency([10.0, 10.0]) == (10.0, float("inf"))  # earns and never falls
    assert m.path_efficiency([0.0, 0.0]) == (0.0, None)
    assert m.path_efficiency([10.0, -20.0, 10.0]) == (0.0, pytest.approx(0.0))
    assert m.path_efficiency([30.0, -10.0, 10.0]) == (10.0, pytest.approx(10.0 / 10.0))
    rows = [{"net": 20.0, "bp": 800.0}, {"net": 0.0, "bp": 0.0}, {"net": -10.0, "bp": 800.0}]
    assert m.net_over_bp(rows) == pytest.approx(10.0 / 1600.0)
    assert m.net_over_bp([{"net": 0.0, "bp": 0.0}]) is None


def test_a_path_that_does_not_earn_never_wins():
    # Mean over drawdown reads a deeper loss as less negative: -51 over 1000 beats -1 over 10 as a
    # ratio, which would credit the worse path. `better` refuses it.
    assert not m.better((-51.0, -0.051), (-1.0, -0.1), tie=True)
    assert not m.better((-1.0, -0.1), (-51.0, -0.051), tie=True)
    assert m.better((5.0, 0.01), (-1.0, -0.1), tie=False)
    assert not m.better((5.0, 0.01), (5.0, 0.01), tie=False)
    assert m.better((5.0, 0.01), (5.0, 0.01), tie=True)
    assert m.better((5.0, float("inf")), (5.0, 0.5), tie=False)
    assert not m.better((None, None), (5.0, 0.5), tie=True)


def test_paired_share_is_seeded_and_strict():

    rng = random.Random(3)
    a = [rng.gauss(60, 100) for _ in range(150)]
    assert m.paired_share(a, a, FAST)["share"] == 0.0  # a tie never counts as a win
    one, two = m.paired_share(a, [x - 50 for x in a], FAST), m.paired_share(a, [x - 50 for x in a], FAST)
    assert one == two and one["share"] == 1.0
    with pytest.raises(ValueError):
        m.paired_share(a, a[:-1], FAST)


def test_compare_entries():
    days = _days(4)
    base = {days[0]: [{"entry_time": "14:00", "put_strike": 1, "call_strike": 2}],
            days[1]: [{"entry_time": "14:00", "put_strike": 1, "call_strike": 2}],
            days[2]: [{"entry_time": "14:00", "put_strike": 1, "call_strike": 2}]}  # fmt: skip
    floor = {days[0]: base[days[0]], days[2]: [{"entry_time": "14:07", "put_strike": 0, "call_strike": 3}],
             days[3]: [{"entry_time": "14:20", "put_strike": 0, "call_strike": 3}]}  # fmt: skip
    assert m.compare_entries(floor, base, days) == {
        "same": 1, "skipped": 1, "moved": 1, "only_floor": 1, "neither": 0
    }  # fmt: skip


def _analyse(base_nets, floor_nets, rule=FAST, window="design"):
    days = _days(len(base_nets))
    per_arm = {"n1": _sessions(base_nets), "floor": _sessions(floor_nets)}
    condors = {"n1": _condors("n1", base_nets), "floor": _condors("floor", floor_nets)}
    return m.analyse(window, (days[0], days[-1]), per_arm, condors, {"floor": {"call_otm_below_floor": 7}},
                     lambda d: 0.04, None, _Rep(), rule)  # fmt: skip


def _book(n: int, seed: int) -> list[float]:

    rng = random.Random(seed)
    return [200.0 if rng.random() < 0.7 else -300.0 for _ in range(n)]


def test_a_floor_that_skips_only_losing_days_passes():
    base = _book(240, 11)
    # The floor skips every fourth losing session and keeps every other trade as it was.
    floor, losses = [], 0
    for x in base:
        losses += x < 0
        floor.append(0.0 if x < 0 and losses % 4 == 0 else x)
    out = _analyse(base, floor)
    v = out["arms"]["floor"]
    assert v["verdict"] == "pass", v["checks"]
    assert out["verdict"] == {"floor": "pass"}
    assert v["floor_refusals"] == {"call_otm_below_floor": 7}
    assert v["entries_vs_n1"]["skipped"] == sum(1 for b, f in zip(base, floor, strict=True) if b and not f)
    assert set(out["kit_bars_reported"]["verdict"]) == {"n1", "floor"}


def test_a_floor_that_skips_winning_days_fails():
    base = _book(240, 12)
    floor = [0.0 if x > 0 and i % 3 == 0 else x for i, x in enumerate(base)]
    v = _analyse(base, floor)["arms"]["floor"]
    assert v["verdict"] == "fail"
    assert not v["checks"]["efficiency_at_least_n1"]


def test_too_few_sessions_is_no_verdict():
    base = _book(60, 13)
    v = _analyse(base, base)["arms"]["floor"]
    assert v["verdict"] == "no verdict"


def test_the_holdout_is_judged_without_halves():
    base = _book(240, 14)
    floor = [0.0 if x < 0 and i % 2 == 0 else x for i, x in enumerate(base)]
    v = _analyse(base, floor, window="holdout")["arms"]["floor"]
    assert "efficiency_at_least_n1_each_half" not in v["checks"]
    assert "halves" not in v


def test_sizing_needs_a_capital():
    block = {"own": {"efficiency": {"drawdown_p99": 2000.0}}}
    assert m.sizing(block, None) is None
    assert m.sizing(block, 10_000.0) == {"dd_share": 0.3, "condors": 1}
    assert m.sizing({"own": {"efficiency": {"insufficient": True}}}, 10_000.0)["condors"] == 0


def test_the_floor_reasons_are_meics_own_words():
    # The study may not import MEIC, so it spells the refusal words; MEIC's source must still say them.
    paper = Path(__file__).resolve().parents[2] / "meic" / "src" / "cherrypick" / "meic" / "paper.py"
    source = paper.read_text(encoding="utf-8")
    for reason in m.FLOOR_REASONS:
        assert f'last_reason = "{reason}"' in source, reason


def test_the_chain_writes_where_the_script_reads():
    assert m.CHAIN[0]["output"].endswith("/" + m.result_path("smoke").name)
    assert m.CHAIN[1]["output"].endswith("/" + m.result_path("design").name)
