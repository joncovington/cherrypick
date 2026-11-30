"""Item 110's script (weekend_put_spread_item110.py): invented chains only, the store never read."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from cherrypick.core import fees

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "weekend_put_spread_item110",
    Path(__file__).resolve().parents[1] / "scripts" / "weekend_put_spread_item110.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def q(bid, ask, delta, und=5000.0):
    return {"bid": bid, "ask": ask, "delta": delta, "underlying": und}


def chain(und=5000.0):
    """Puts at 4950..4990 by 5: the 4985 put is the 0.40 one, the 4960 put 25 under it."""
    deltas = {
        4950: -0.20,
        4955: -0.22,
        4960: -0.25,
        4965: -0.28,
        4970: -0.31,
        4975: -0.34,
        4980: -0.37,
        4985: -0.40,
        4990: -0.43,
    }
    out = {}
    for k, d in deltas.items():
        mid = 10.0 + (k - 4950) * 0.3
        out[(float(k), "P")] = q(mid - 0.5, mid + 0.5, d, und)
    out[(5010.0, "P")] = q(20.0, 21.0, -0.60, und)  # above spot: never the short
    return out


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_nothing_is_fetched_the_smoke_runs_first():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


def test_costs_are_cores_defaults_not_the_home_config():
    assert m.COSTS == {}


@pytest.mark.parametrize(
    ("day", "exp", "kind"),
    [
        ("2024-10-18", "2024-10-21", "weekend"),  # Friday to Monday
        ("2024-03-28", "2024-04-01", "weekend"),  # Thursday before Good Friday
        ("2024-08-30", "2024-09-03", "weekend"),  # Labor Day weekend
        ("2024-10-16", "2024-10-17", "weeknight"),
        ("2024-11-27", "2024-11-29", "weeknight"),  # Thanksgiving: no Saturday inside
        ("2024-11-29", "2024-12-02", None),  # the day after Thanksgiving closes early
        ("2024-10-18", "2024-10-22", None),  # not the next session's expiry
    ],
)
def test_entry_kind(day, exp, kind):
    assert m.entry_kind(day, exp) == kind


def test_pick_short_takes_the_put_nearest_minus_040_below_spot():
    assert m.pick_short(chain(), 5000.0, 0.40) == 4985.0


def test_pick_short_skips_a_one_sided_quote():
    c = chain()
    c[(4985.0, "P")] = q(None, 15.0, -0.40)
    assert m.pick_short(c, 5000.0, 0.40) in (4980.0, 4990.0)


def test_the_spread_is_long_the_index():
    # The control's sign: a short put spread gains when the index rises, so its delta is positive.
    legs = m.spread_legs(4985.0, 25)
    qs = m.quotes_for(chain(), legs)
    assert m.position_delta(qs, legs) == pytest.approx(100 * (0.40 - 0.25))


def test_settled_above_the_short_keeps_the_credit_less_the_open_cost():
    c = chain()
    t = m.trade({"15:50": c}, {}, 5100.0, at="15:50", delta=0.40, width=25, fill="mid")
    credit = (c[(4985.0, "P")]["bid"] + c[(4985.0, "P")]["ask"]) / 2 - (
        c[(4960.0, "P")]["bid"] + c[(4960.0, "P")]["ask"]
    ) / 2
    fee = fees.ic_open_fee("SPX", 1, legs=2, sell_legs=1, ndigits=4)
    assert t["arms"]["settle"]["net"] == pytest.approx(round(credit * 100 - fee, 2))
    assert t["bp"] == pytest.approx((25 - credit) * 100)
    assert t["arms"]["buyback_0935"] is None


def test_settled_under_the_long_loses_the_width_and_pays_two_settlements():
    t = m.trade({"15:50": chain()}, {}, 4900.0, at="15:50", delta=0.40, width=25, fill="mid")
    s = t["arms"]["settle"]
    fee = fees.ic_open_fee("SPX", 1, legs=2, sell_legs=1, ndigits=4)
    assert s["net"] == pytest.approx(round(-t["bp"] - fee - 2 * fees.ASSIGNMENT_FEE_PER_SETTLEMENT, 2))


def test_the_model_fill_charges_cores_slippage():
    mid = m.trade({"15:50": chain()}, {}, 5100.0, at="15:50", delta=0.40, width=25, fill="mid")
    model = m.trade({"15:50": chain()}, {}, 5100.0, at="15:50", delta=0.40, width=25, fill="model")
    slip = fees.slippage_dollars([chain()[(4985.0, "P")], chain()[(4960.0, "P")]], 1, {}, symbol="SPX")
    assert slip > 0
    assert model["arms"]["settle"]["net"] == pytest.approx(mid["arms"]["settle"]["net"] - slip)


def test_the_buyback_takes_the_first_mark_quoting_both_legs():
    later = chain(und=5050.0)
    path = {"09:35": {(4985.0, "P"): later[(4985.0, "P")]}, "09:40": later}
    t = m.trade({"15:50": chain()}, path, 5100.0, at="15:50", delta=0.40, width=25, fill="mid")
    b = t["arms"]["buyback_0935"]
    assert b["how"] == "bought 09:40"
    assert b["s1"] == 5050.0


def test_kit_row_finances_the_entry_delta_to_the_arms_exit():
    t = m.trade({"15:50": chain()}, {}, 5100.0, at="15:50", delta=0.40, width=25, fill="mid")
    row = m.kit_row("2024-10-18", "2024-10-21", t, "settle", 0.05)
    assert row["days"] == 3
    assert row["financed"] == pytest.approx(round(t["delta"] * 100.0 + t["bp"] * 0.05 * 3 / 365, 2))
    assert row["financed"] > 0


def _block(p_settle, p_buyback):
    def part(p):
        bars = {
            "capital": {"p": p, "verdict": "pass"},
            "delta": {"p": p, "verdict": "pass"},
            "tail": {"verdict": "pass"},
        }
        return {"from": None, "before": "2025-01-01", "n": 130, "verdict": "pass", "failed": [], "bars": bars}

    def hold():
        return {"from": "2025-01-01", "before": None, "n": 90, "verdict": "pass", "bars": {}}

    return {
        "arms": {
            "settle": {"n": 220, "parts": [part(p_settle), hold()], "verdict": "pass"},
            "buyback_0935": {"n": 220, "parts": [part(p_buyback), hold()], "verdict": "pass"},
        },
        "verdict": {"settle": "pass", "buyback_0935": "pass"},
    }


def test_holm_fails_both_arms_when_the_smaller_p_misses_half_alpha():
    b = m.holm_gate(_block(0.03, 0.04))
    assert b["verdict"] == {"settle": "fail", "buyback_0935": "fail"}
    assert b["arms"]["settle"]["parts"][1]["verdict"] == "not read"
    assert "holm" in b["arms"]["settle"]["parts"][0]["failed"]


def test_holm_passes_both_when_each_clears_its_step():
    b = m.holm_gate(_block(0.01, 0.04))
    assert b["verdict"] == {"settle": "pass", "buyback_0935": "pass"}


def test_coverage_makes_a_thin_part_no_verdict():
    b = m.coverage_gate(_block(0.01, 0.01), {0: 100, 1: 90}, {"settle": {0: 11}, "buyback_0935": {}})
    assert b["verdict"]["settle"] == "no verdict"
    assert b["arms"]["settle"]["parts"][1]["verdict"] == "not read"
    b = m.coverage_gate(_block(0.01, 0.01), {0: 100, 1: 90}, {"settle": {0: 10}, "buyback_0935": {}})
    assert b["verdict"]["settle"] == "pass"


def test_coverage_is_judged_per_arm():
    # Buy-back quotes missing on a fifth of the mornings thin that arm alone.
    b = m.coverage_gate(_block(0.01, 0.01), {0: 100, 1: 90}, {"settle": {}, "buyback_0935": {0: 20}})
    assert b["verdict"] == {"settle": "pass", "buyback_0935": "no verdict"}


def test_coverage_never_lifts_a_fail():
    blk = _block(0.01, 0.01)
    blk["arms"]["settle"]["parts"][0]["verdict"] = "fail"
    blk["arms"]["settle"]["verdict"] = "fail"
    b = m.coverage_gate(blk, {0: 100}, {"settle": {0: 50}, "buyback_0935": {}})
    assert b["verdict"]["settle"] == "fail"


def test_a_holdout_the_verdict_did_not_read_is_left_out_of_what_is_reported():
    # Holm refuses settle (p 0.06), so its holdout is not read; buy-back passes and reads both parts.
    b = m.holm_gate(_block(0.06, 0.01))
    parts = m.read_parts(b)
    assert parts == {"settle": {0}, "buyback_0935": {0, 1}}
    rows = [{"date": "2024-12-27", "net": 1.0}, {"date": "2025-01-03", "net": 2.0}]
    splits = m.RULE["splits"]
    assert [r["date"] for r in m.only_read(rows, parts["settle"], splits)] == ["2024-12-27"]
    assert len(m.only_read(rows, parts["buyback_0935"], splits)) == 2


def test_a_long_leg_without_a_delta_is_skipped_not_a_crash():
    c = chain()
    c[(4960.0, "P")] = {**c[(4960.0, "P")], "delta": None}
    t = m.trade({"15:50": c}, {}, 5100.0, at="15:50", delta=0.40, width=25, fill="mid")
    assert t == {"skip": "long put not two-sided or without a delta"}


def test_an_entry_without_a_spot_is_skipped():
    t = m.trade({"15:50": chain(und=None)}, {}, 5100.0, at="15:50", delta=0.40, width=25, fill="mid")
    assert t == {"skip": "no spot at entry"}


def test_the_fingerprint_moves_with_a_settlement_close():
    sessions = {"2024-10-18": ({"15:50": chain()}, {})}
    entries = [("2024-10-18", "2024-10-21")]
    a = m.fingerprint(sessions, {"2024-10-21": 5100.0}, entries)
    b = m.fingerprint(sessions, {"2024-10-21": 5101.0}, entries)
    assert a["sha256"] != b["sha256"]
