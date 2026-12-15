"""The study kit's three verdict bars and the verdict block, on invented trades."""

from __future__ import annotations

import importlib.util
import random
from pathlib import Path

import pytest

from cherrypick.backtest.study import checks as ck

_spec = importlib.util.spec_from_file_location(
    "super_bull_item74", Path(__file__).resolve().parents[1] / "scripts" / "super_bull_item74.py"
)
i74 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(i74)

BOOT = {"resamples": 2000, "seed": 7}


def steady(n, mean, sd, seed=1):
    rng = random.Random(seed)
    return [rng.gauss(mean, sd) for _ in range(n)]


def test_financed_delta_is_item_74s():
    for args in ((0.42, 100.0, 103.5, 900.0, 0.05, 35), (-0.3, 50.0, 48.0, 400.0, 0.0, 7)):
        assert ck.financed_delta(*args) == i74.financed(*args)


def test_the_capital_bar_charges_the_bill_on_the_buying_power_held():
    # Each trade nets $10 on $2,000 held 73 days: at a 5% bill that is $20 forgone, so it fails.
    nets = steady(200, 10.0, 1.0)
    bp, days = [2000.0] * 200, [73.0] * 200
    assert ck.capital_check(nets, bp, days, [0.0] * 200, t_bar=2.0, min_n=100)["verdict"] == ck.PASS
    out = ck.capital_check(nets, bp, days, [0.05] * 200, t_bar=2.0, min_n=100)
    assert out["verdict"] == ck.FAIL and out["mean"] < 0


def test_the_capital_bar_needs_its_floor_and_its_t():
    assert ck.capital_check([5.0] * 50, [1.0] * 50, [1.0] * 50, [0.0] * 50, t_bar=2.0, min_n=100)[
        "verdict"
    ] == (ck.NO_VERDICT)
    noisy = steady(150, 0.5, 40.0, seed=3)
    assert ck.capital_check(noisy, [1.0] * 150, [1.0] * 150, [0.0] * 150, t_bar=2.0, min_n=100)[
        "verdict"
    ] == (ck.FAIL)
    with pytest.raises(ValueError):
        ck.capital_check([1.0], [1.0, 2.0], [1.0], [0.0], t_bar=2.0, min_n=1)


def test_the_tail_bar_passes_a_steady_earner_and_fails_one_with_rare_large_losses():
    # 250 trades a year at +$10 with small noise: a year earns $2,500, its worst likely drawdown is small.
    calm = steady(500, 10.0, 15.0)
    assert ck.tail_check(calm, per_year=250, min_n=200, **BOOT)["verdict"] == ck.PASS
    # Same mean, but the premium-seller's shape: +$30 most days, -$2,000 about one day in a hundred.
    rng = random.Random(5)
    tail = [(-2000.0 if rng.random() < 0.01 else 30.0) for _ in range(500)]
    out = ck.tail_check(tail, per_year=250, min_n=200, **BOOT)
    assert sum(tail) > 0 and out["verdict"] == ck.FAIL and out["drawdown_p99_year"] > out["year_net"]


def test_the_tail_bar_fails_a_loser_and_needs_its_floor():
    assert ck.tail_check(steady(300, -1.0, 5.0), per_year=250, min_n=200, **BOOT)["verdict"] == ck.FAIL
    assert ck.tail_check(steady(150, 10.0, 5.0), per_year=250, min_n=200, **BOOT)["verdict"] == ck.NO_VERDICT


def test_the_delta_bar_takes_out_what_the_delta_alone_made():
    # A long-delta trade nets $40 in a sample where its delta alone made $45: no edge beyond direction.
    nets = steady(200, 40.0, 5.0)
    assert ck.delta_check(nets, [45.0] * 200, t_bar=2.0, min_n=100)["verdict"] == ck.FAIL
    assert ck.delta_check(nets, [30.0] * 200, t_bar=2.0, min_n=100)["verdict"] == ck.PASS


def test_the_verdict_needs_every_applicable_bar():
    p, f, nv = {"verdict": ck.PASS}, {"verdict": ck.FAIL}, {"verdict": ck.NO_VERDICT}
    assert ck.verdict(p, p, None) == {"verdict": ck.PASS, "failed": [], "bars": {
        "capital": p, "tail": p, "delta": {"verdict": ck.NOT_APPLICABLE}}}  # fmt: skip
    assert ck.verdict(p, f, p)["verdict"] == ck.FAIL and ck.verdict(p, f, p)["failed"] == ["tail"]
    assert ck.verdict(p, nv, p)["verdict"] == ck.NO_VERDICT
    assert ck.verdict(f, nv, None)["verdict"] == ck.FAIL


def between_the_bars():
    """A steady earner whose 99th-percentile year drawdown is between one and two years of its net."""
    return steady(500, 10.0, 300.0, seed=4)


def test_the_tail_bar_passes_at_the_declared_multiple_of_a_years_net():
    nets = between_the_bars()
    old = ck.tail_check(nets, per_year=250, min_n=200, **BOOT)
    assert old["year_net"] < old["drawdown_p99_year"] < 2 * old["year_net"] and old["verdict"] == ck.FAIL
    new = ck.tail_check(nets, per_year=250, min_n=200, max_ratio=2.0, **BOOT)
    assert new["verdict"] == ck.PASS
    assert {k: v for k, v in new.items() if k != "verdict"} == {
        k: v for k, v in old.items() if k != "verdict"
    }
    assert set(old) == {"n", "per_year", "mean", "year_net", "drawdown_p99_year", "mean_block", "verdict"}


def test_a_loser_fails_the_tail_bar_at_any_multiple():
    assert (
        ck.tail_check(steady(300, -1.0, 5.0), per_year=250, min_n=200, max_ratio=2.0, **BOOT)["verdict"]
        == ck.FAIL
    )


def test_no_bar_has_a_default_a_declaration_must_fix():
    import inspect

    for fn, required in (
        (ck.capital_check, {"t_bar", "min_n"}),
        (ck.tail_check, {"per_year", "min_n", "resamples", "seed"}),
        (ck.delta_check, {"t_bar", "min_n"}),
    ):
        params = inspect.signature(fn).parameters
        assert {k for k in required if params[k].default is inspect.Parameter.empty} == required
    # The tail bar's multiple is the one default: a rule written before it was declarable reads at one year.
    assert inspect.signature(ck.tail_check).parameters["max_ratio"].default == 1.0


def test_the_tail_bar_keeps_its_precision_on_returns_as_well_as_dollars():
    # killcriteria rounds a drawdown to the cent: on returns (fractions of buying power) that would read
    # a 0.4% drawdown as 0. The same series in dollars and in returns must give the same drawdown.
    dollars = steady(400, 3.0, 40.0, seed=8)
    returns = [x / 10_000 for x in dollars]
    a = ck.tail_check(dollars, per_year=50, min_n=200, **BOOT)
    b = ck.tail_check(returns, per_year=50, min_n=200, **BOOT)
    assert a["drawdown_p99_year"] > 0
    assert abs(b["drawdown_p99_year"] * 10_000 - a["drawdown_p99_year"]) < 0.02
    assert a["verdict"] == b["verdict"]
