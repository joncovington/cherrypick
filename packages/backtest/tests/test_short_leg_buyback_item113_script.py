"""Item 113's script (short_leg_buyback_item113.py): invented chains only, the store never read."""

from __future__ import annotations

import importlib.util
import math
from datetime import date
from pathlib import Path

import pytest

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "short_leg_buyback_item113",
    Path(__file__).resolve().parents[1] / "scripts" / "short_leg_buyback_item113.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

EXPIRY = date(2017, 3, 17)
START = date(2017, 1, 30)  # 46 days out
LEGS = [(-1, "P", 95.0), (-1, "C", 105.0), (1, "P", 94.0), (1, "C", 106.0)]


def q(m_, delta=None):
    """A quote up to a dime wide centred on `m_` (narrower near zero, so the mid stays `m_`)."""
    h = min(0.05, m_)
    return (round(m_ - h, 4), round(m_ + h, 4), delta)


def chain(p95, p94, c105, c106):
    return {(95.0, "P"): q(p95, -0.16), (94.0, "P"): q(p94, -0.12),
            (105.0, "C"): q(c105, 0.16), (106.0, "C"): q(c106, 0.12)}  # fmt: skip


def sessions(*marks):
    """{session: (spot, chain)}: the entry, then each (day, p95, p94, c105, c106)."""
    out = {START: (100.0, chain(1.00, 0.70, 1.00, 0.70))}
    for d, *px in marks:
        out[d] = (100.0, chain(*px))
    return out


# The call side decays to 85% captured while the put side comes under pressure, then the time exit.
TESTED = sessions(
    (date(2017, 2, 6), 1.60, 1.10, 0.15, 0.05),
    (date(2017, 2, 13), 1.70, 1.15, 0.10, 0.03),
    (date(2017, 2, 24), 1.40, 0.95, 0.05, 0.02),
)


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_chain_smokes_then_studies_with_nothing_to_fetch():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


def test_the_condor_takes_the_16_delta_shorts_and_the_wings_one_percent_beyond():
    ch = {
        (95.0, "P"): q(1.0, -0.16), (96.0, "P"): q(1.2, -0.20), (94.0, "P"): q(0.7, -0.12),
        (93.0, "P"): q(0.5, -0.09), (105.0, "C"): q(1.0, 0.16), (104.0, "C"): q(1.3, 0.21),
        (106.0, "C"): q(0.7, 0.12), (107.0, "C"): q(0.5, 0.09),
    }  # fmt: skip
    assert m.build(ch, 100.0) == LEGS


def test_the_entry_is_the_session_nearest_45_days_out_within_three_more():
    days = [date(2017, 1, 27), date(2017, 1, 30), date(2017, 1, 31), date(2017, 2, 1)]
    assert m.entry_session(EXPIRY, days) == date(2017, 1, 31)  # 45 days
    assert m.entry_session(EXPIRY, [date(2017, 1, 20)]) is None  # 56 days: outside


def test_leave_holds_the_tested_condor_to_the_time_exit():
    got = m.simulate(TESTED, EXPIRY, None, LEGS, START)
    t = got["trade"]
    assert t["reason"] == "time_exit" and t["exit"] == "2017-02-24" and t["fired"] == []


def test_buyback_closes_the_captured_short_with_its_wing_only():
    got = m.simulate(TESTED, EXPIRY, 0.80, LEGS, START)
    t = got["trade"]
    assert [f["legs"] for f in t["fired"]] == [["C105", "C106"]]
    assert t["fired"][0]["day"] == "2017-02-06"
    assert t["fired"][0]["paid"] == pytest.approx(0.10)  # 0.15 back, 0.05 sold
    assert t["reason"] == "time_exit"


def test_an_arm_s_session_rows_add_up_to_its_trade_net():
    for capture in (None, 0.80, 0.70, 0.90):
        got = m.simulate(TESTED, EXPIRY, capture, LEGS, START)
        assert sum(r["net"] for r in got["rows"]) == pytest.approx(got["trade"]["net"])


def test_the_trade_net_is_cash_at_mid_less_fees_and_slippage():
    for capture in (None, 0.80):
        got = m.simulate(TESTED, EXPIRY, capture, LEGS, START)
        t = got["trade"]
        credit = 1.00 - 0.70 + 1.00 - 0.70
        if capture is None:
            back = 1.40 - 0.95 + 0.05 - 0.02
        else:
            back = (0.15 - 0.05) + (1.40 - 0.95)
        assert t["net"] == pytest.approx(100 * (credit - back) - t["fees"] - t["slippage"])


def test_the_buyback_differs_from_leave_by_what_the_closed_side_did_after_and_its_costs():
    leave = m.simulate(TESTED, EXPIRY, None, LEGS, START)["trade"]
    buy = m.simulate(TESTED, EXPIRY, 0.80, LEGS, START)["trade"]
    # leave closed the call side at 0.03 (0.05 - 0.02); the buy-back paid 0.10 for it two weeks earlier.
    gross_gap = 100 * (0.03 - 0.10)
    costs_gap = (buy["fees"] + buy["slippage"]) - (leave["fees"] + leave["slippage"])
    assert buy["net"] - leave["net"] == pytest.approx(gross_gap - costs_gap)


def test_a_whole_trade_close_outranks_the_leg_rule():
    # The call side reaches 85% captured on the day the whole trade reaches its 50% take profit.
    s = sessions((date(2017, 2, 6), 0.70, 0.55, 0.15, 0.05))
    t = m.simulate(s, EXPIRY, 0.80, LEGS, START)["trade"]
    assert t["reason"] == "take_profit" and t["fired"] == []


def test_after_a_buyback_the_stop_reads_the_reduced_credit_and_the_remaining_side():
    # leave: credit 0.60, max loss 1 - 0.60 = 0.40 is under the credit, so the stop is half of it, 0.20.
    # The condor at 0.76 + 0.07 = 0.83 is a loss of 0.23: stopped.
    # buyback: the buy-back paid 0.10, so 0.50 is left and the put spread's max loss is 1 - 0.50 = 0.50,
    # not under the credit: the stop is 1x 0.50. The put spread at 0.76 is a loss of 0.26: held.
    s = sessions(
        (date(2017, 2, 6), 1.60, 1.10, 0.15, 0.05),
        (date(2017, 2, 13), 1.86, 1.10, 0.10, 0.03),
        (date(2017, 2, 24), 1.40, 0.95, 0.05, 0.02),
    )
    leave = m.simulate(s, EXPIRY, None, LEGS, START)["trade"]
    assert leave["reason"] == "stop" and leave["exit"] == "2017-02-13"
    assert m.simulate(s, EXPIRY, 0.80, LEGS, START)["trade"]["reason"] == "time_exit"
    # A put spread at its mids' 1.01 (a loss past 0.50) stops the buy-back's remainder too.
    s[date(2017, 2, 13)] = (100.0, chain(2.10, 1.09, 0.10, 0.03))
    buy = m.simulate(s, EXPIRY, 0.80, LEGS, START)["trade"]
    assert buy["reason"] == "stop" and buy["exit"] == "2017-02-13"


def test_a_leg_without_a_two_sided_quote_holds_every_trigger_but_the_time_exit():
    s = sessions(
        (date(2017, 2, 6), 1.60, 1.10, 0.15, 0.05),
        (date(2017, 2, 24), 1.40, 0.95, 0.05, 0.02),
    )
    s[date(2017, 2, 6)][1][(94.0, "P")] = (None, None, None)
    t = m.simulate(s, EXPIRY, 0.80, LEGS, START)["trade"]
    assert t["fired"] == [] and t["reason"] == "time_exit"


def test_a_path_that_ends_before_the_time_exit_is_dropped():
    s = sessions((date(2017, 2, 6), 1.60, 1.10, 0.15, 0.05))
    assert m.simulate(s, EXPIRY, None, LEGS, START) is None


def test_the_book_puts_a_flat_day_at_zero():
    got = m.simulate(TESTED, EXPIRY, None, LEGS, START)
    c = {"arms": {"leave": got}}
    days = ["2017-01-27", "2017-01-30", "2017-02-06"]
    rows = m.series([c], "leave", days)
    assert rows[0]["net"] == 0 and rows[0]["open"] == 0 and rows[1]["open"] == 1


def test_only_an_arm_that_earns_can_be_more_efficient():
    assert m.better((1.0, 0.1), (1.0, 0.1), tie=True) and not m.better((1.0, 0.1), (1.0, 0.1), tie=False)
    assert not m.better((-1.0, -0.01), (-1.0, -0.5), tie=True)  # a loser never wins
    assert m.better((0.1, 0.001), (-1.0, -0.5), tie=True)  # an earner beats a loser


def _block(mean, dd, share=None, *, stress=True, bp=0.01):
    eff = {"n": 300, "mean_net": mean, "drawdown_p99": dd, "mean_over_dd": m.ratio(mean, dd)}
    b = {"own": {"mean_net": mean, "survives_stress": stress, "net_over_bp": bp, "efficiency": eff},
         "halves": {"first": eff, "second": eff}}  # fmt: skip
    if share is not None:
        b["paired"] = {"share": share}
    return b


COUNTS = {"trades": 60, "fires": 20, "missing_share": 0.0}


def test_the_judge_passes_only_when_every_check_holds():
    base = _block(2.0, 400.0)
    assert (
        m.judge(_block(2.0, 300.0, 0.97), base, COUNTS, m.EFFICIENCY, split_halves=True)["verdict"] == "pass"
    )
    worse = m.judge(_block(2.0, 300.0, 0.90), base, COUNTS, m.EFFICIENCY, split_halves=True)
    assert worse["verdict"] == "fail" and not worse["checks"]["paired_share_at_bar"]
    deeper = m.judge(_block(2.0, 500.0, 0.97), base, COUNTS, m.EFFICIENCY, split_halves=True)
    assert deeper["verdict"] == "fail"


@pytest.mark.parametrize(
    ("counts", "why"),
    [
        ({**COUNTS, "trades": 39}, "condors"),
        ({**COUNTS, "fires": 9}, "buy-backs"),
        ({**COUNTS, "missing_share": 0.06}, "not stored"),
    ],
)
def test_the_judge_gives_no_verdict_on_too_little(counts, why):
    got = m.judge(_block(2.0, 300.0, 0.97), _block(2.0, 400.0), counts, m.EFFICIENCY, split_halves=True)
    assert got["verdict"] == "no verdict" and why in got["why"]


def test_two_losing_arms_are_no_verdict_not_a_fail():
    got = m.judge(_block(-1.0, 300.0, 0.0), _block(-2.0, 400.0), COUNTS, m.EFFICIENCY, split_halves=True)
    assert got["verdict"] == "no verdict" and "neither arm earns" in got["why"]


def test_a_nan_is_no_verdict():
    got = m.judge(_block(math.nan, 300.0, 0.97), _block(2.0, 400.0), COUNTS, m.EFFICIENCY, split_halves=True)
    assert got["verdict"] == "no verdict"


def test_the_drawdown_bootstrap_is_seeded_and_needs_a_year():
    nets = [((i * 37) % 11) - 5.0 for i in range(400)]
    small = {**m.EFFICIENCY, "resamples": 200}
    assert m.drawdown_p99(nets, small) == m.drawdown_p99(nets, small)
    assert m.drawdown_p99(nets[:100], small) is None


def test_the_paired_share_needs_the_same_sessions():
    with pytest.raises(ValueError):
        m.paired_share([1.0, 2.0], [1.0], {**m.EFFICIENCY, "paired_draws": 10})


def test_the_window_is_the_condor_s_entry():
    assert m.window_of("2021-12-20") == "design" and m.window_of("2022-01-03") == "holdout"
