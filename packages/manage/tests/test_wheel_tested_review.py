"""A put on a name the operator wheels is held or reviewed, never told to roll or close.

Being at or through its strike is no reason on its own. It is a REVIEW when the stock is under the wheel
breakeven (tested or not), when a tested put has less than `review_min_extrinsic` (0.10) a share of
extrinsic value, or when its time exit (21 days) or the expiry window (3 days) comes. A put not marked a
wheel keeps its stop, its breached close and its exits. Synthetic histories, as in test_wheel_rules.py.
"""

import pytest
from test_wheel import occ, opt_leg, tx
from test_wheel_put import WHEEL
from test_wheel_rules import INCOME, evaluate, fired, trade_of

from cherrypick.manage import evaluate as ev

# The 50 put sold for 1.00 with a 0.01-a-share fee: the wheel breakeven is 49.01.
SPOT = 48.0  # under the breakeven
ABOVE = 49.5  # through the strike, over the breakeven
FAR, DAYS_22, DAYS_21, DAYS_3 = "2027-02-19", "2026-11-04", "2026-11-03", "2026-10-16"
NEVER = {ev.CLOSE, ev.ROLL_OR_CLOSE, ev.ROLL_FOR_CREDIT, ev.CLOSE_LEGS}


def put_at(expiry, mid, overrides=WHEEL, spot=SPOT, opened="2026-10-01T15:00:00Z", history=None, **kw):
    sym = occ(expiry, "P", 50)
    history = history or [tx(1, opened, "Sell to Open", sym, 1, 1.00)]
    return trade_of(
        evaluate(history, [opt_leg(sym, -1, mid, 1.00)], spot, income=INCOME, overrides=overrides, **kw), sym
    )


def actions(t):
    return {f["action"] for f in t["fired"]}


def test_a_tested_put_over_the_breakeven_with_time_left_is_held_and_says_why():
    t = put_at(FAR, 2.60, spot=ABOVE)
    rec = t["recommendation"]
    assert t["wheel_put"] is True and rec["action"] == ev.HOLD and t["order"] is None
    assert "wheel breakeven of 49.01" in rec["reason"] and "129 days" in rec["reason"]
    (w,) = t["wheel"][0]["watching"]
    assert w["leg"] == "2027-02-19 50P" and w["dte"] == 129
    assert "you would take the shares, so it is held" in t["explanation"]
    # It has no stop, and its time exit is a review: neither is described as an exit.
    assert "stop" not in t["exit_levels"] and "cut it" not in t["explanation"]
    assert "whatever happens" not in t["explanation"] and "review it on" in t["explanation"]


def test_days_alone_do_not_matter_until_the_time_exit():
    assert put_at(DAYS_22, 2.60, spot=ABOVE)["recommendation"]["action"] == ev.HOLD
    t = put_at(DAYS_21, 2.60, spot=ABOVE, opened="2026-09-15T15:00:00Z")  # 49 days out: the exit applies
    assert t["recommendation"]["action"] == ev.REVIEW and t["order"] is None
    assert "21 days are left" in fired(t)["wheel.tested"]["reason"]


def test_under_the_wheel_breakeven_is_a_review_with_its_figures():
    t = put_at(FAR, 2.60)
    rec = t["recommendation"]
    assert rec["rule"] == "wheel.tested" and rec["action"] == ev.REVIEW and t["order"] is None
    reason = rec["reason"]
    assert "48 is under the wheel breakeven of 49.01" in reason
    assert "is tested (48 at or through the strike, 2.00 a share or 4.0% of it)" in reason
    assert "129 days left, 0.60 a share of extrinsic value ($60)" in reason
    assert (
        "make -$100 on this trade's order credits of $100 (before fees), "
        "after the $200 its puts would then owe" in reason
    )
    assert "-$101 against the wheel breakeven of 49.01 (put strike less the cycle's net cash) at 48" in reason
    assert t["wheel"][0]["rolls"] and "watching" not in t["wheel"][0]


def test_at_the_breakeven_exactly_it_is_held():
    be = put_at(FAR, 2.60)["wheel"][0]
    assert be["rolls"]
    row = {"tested": True, "spot": 49.0, "extrinsic": 0.6, "dte": 129}
    cfg = {"review_min_extrinsic": 0.10}
    assert ev._put_due(row, 49.0, cfg, None) == []
    assert ev._put_due({**row, "spot": 48.99}, 49.0, cfg, None)


def test_a_losing_cycle_is_reviewed_under_its_breakeven_though_the_put_is_not_tested():
    # An earlier put in the cycle lost 3.00 a share: the breakeven sits over the strike.
    old, sym = occ("2026-11-20", "P", 55), occ(FAR, "P", 50)
    history = [
        tx(1, "2026-09-01T15:00:00Z", "Sell to Open", old, 1, 1.00),
        tx(2, "2026-09-15T15:00:00Z", "Buy to Close", old, 1, 4.00),
        tx(3, "2026-10-01T15:00:00Z", "Sell to Open", sym, 1, 1.00),
    ]
    t = put_at(FAR, 1.20, spot=51.0, history=history)
    f = fired(t)["wheel.tested"]
    assert f["action"] == ev.REVIEW and "is under the wheel breakeven of 52" in f["reason"]
    assert "is not tested (51 against the 50 strike)" in f["reason"]
    assert put_at(FAR, 1.20, spot=53.0, history=history)["recommendation"]["action"] == ev.HOLD


def test_under_the_extrinsic_floor_it_is_a_review_however_far_out():
    # Intrinsic 0.50 at 49.50: 0.55 leaves 0.05 of time value, 0.60 leaves the floor exactly.
    t = put_at(FAR, 0.55, spot=ABOVE)
    assert "early exercise is likely" in fired(t)["wheel.tested"]["reason"]
    assert t["recommendation"]["action"] == ev.REVIEW
    assert put_at(FAR, 0.60, spot=ABOVE)["recommendation"]["action"] == ev.HOLD
    firmer = {**WHEEL, "wheel": {"tested": {"review_min_extrinsic": 0.80}}}
    assert put_at(FAR, 1.20, firmer, spot=ABOVE)["recommendation"]["action"] == ev.REVIEW


@pytest.mark.parametrize("mid,spot", [(0.80, 52.0), (1.40, 52.0), (2.60, ABOVE), (2.60, SPOT)])
@pytest.mark.parametrize("expiry", [DAYS_21, DAYS_3])
def test_at_its_clocks_a_wheel_put_is_a_review_winning_or_losing_never_a_close(expiry, mid, spot):
    t = put_at(expiry, mid, spot=spot, opened="2026-09-01T15:00:00Z")
    assert t["recommendation"]["action"] == ev.REVIEW and not NEVER & actions(t)
    assert t["order"] is None and "Close it." not in t["explanation"]
    assert ("expiry" in fired(t)) is (expiry == DAYS_3)


def test_the_same_put_unmarked_still_closes_at_its_clocks():
    for expiry in (DAYS_21, DAYS_3):
        t = put_at(expiry, 1.40, None, spot=52.0, opened="2026-09-01T15:00:00Z")
        assert t["wheel_put"] is False and NEVER & actions(t)
        assert "stop" in t["exit_levels"]


def test_a_put_sold_inside_the_time_exit_is_not_a_review_on_its_first_day():
    t = put_at(DAYS_21, 1.40, spot=ABOVE, opened="2026-10-13T14:00:00Z")
    assert t["time_exit_skipped"] and t["recommendation"]["action"] == ev.HOLD
    assert "stop" not in t["explanation"]


def test_a_put_whose_rolls_cost_more_than_it_took_in_is_not_stopped_or_closed_either():
    # The chain's net cash is a debit, so the trade is judged as one: still never a close.
    old, sym = occ("2026-10-23", "P", 50), occ(DAYS_21, "P", 50)
    history = [
        tx(1, "2026-08-20T15:00:00Z", "Sell to Open", old, 1, 1.00),
        tx(2, "2026-09-01T15:00:00Z", "Buy to Close", old, 1, 3.00),
        tx(2, "2026-09-01T15:00:00Z", "Sell to Open", sym, 1, 1.50),
    ]
    t = put_at(DAYS_21, 2.60, history=history)
    assert t["kind"] == "debit" and t["wheel_put"] is True
    assert not NEVER & actions(t) and "debit.time_exit" in fired(t)


def test_the_roll_out_in_time_is_named_as_a_review_at_the_time_exit():
    t = put_at(DAYS_21, 1.40, spot=52.0, opened="2026-09-01T15:00:00Z")
    assert t["roll"] and fired(t)["roll.naked_put"]["action"] == ev.REVIEW


def test_a_breakeven_or_time_value_that_is_not_known_is_a_review_never_a_hold():
    cfg = {"review_min_extrinsic": 0.10}
    row = {"tested": True, "spot": 49.5, "extrinsic": 0.6, "dte": 129}
    assert ev._put_due(row, 49.0, cfg, None) == []
    assert "not known" in ev._put_due(row, None, cfg, None)[0]
    assert "not known" in ev._put_due({**row, "extrinsic": None}, 49.0, cfg, None)[0]
    assert ev._put_due({**row, "tested": False}, None, cfg, None) == []


def test_a_put_not_marked_a_wheel_keeps_its_stop_and_breached_close():
    t = put_at(FAR, 2.60, overrides=None)
    assert t["wheel_put"] is False and fired(t)["wheel.tested"]["action"] == ev.ROLL_OR_CLOSE
    assert {"credit.stop", "credit.breached"} & set(fired(t))


def test_the_rule_can_be_switched_off():
    off = {**WHEEL, "positions": {"XYZ": {"intent": "wheel", "disable": ["wheel.tested"]}}}
    assert "wheel.tested" not in fired(put_at(FAR, 2.60, off))


def test_the_oversize_review_still_fires_beside_it():
    # Delta and size are the exposure whatever the days left: the budget rule stays.
    names = fired(put_at(FAR, 2.60, {**WHEEL, "risk": {"oversize_multiple": 0.5}}))
    assert {"risk.oversize", "wheel.tested"} <= set(names)
    assert names["wheel.tested"]["action"] == ev.REVIEW


def test_two_puts_due_are_one_review_with_the_trades_own_figure():
    a, b = occ("2027-01-15", "P", 50), occ(FAR, "P", 50)
    history = [
        tx(1, "2026-10-01T15:00:00Z", "Sell to Open", a, 1, 1.00),
        tx(1, "2026-10-01T15:00:00Z", "Sell to Open", b, 1, 1.00),
    ]
    legs = [opt_leg(a, -1, 2.60, 1.00), opt_leg(b, -1, 2.60, 1.00)]
    t = trade_of(evaluate(history, legs, SPOT, income=INCOME, overrides=WHEEL), a)
    rec = fired(t)["wheel.tested"]
    assert rec["action"] == ev.REVIEW and not t["order"]
    assert "2027-01-15 50P" in rec["reason"] and "2027-02-19 50P" in rec["reason"]
    assert rec["reason"].count("Held to expiry") == 1
    assert "make -$200 on this trade's order credits of $200 (before fees), after the $400" in rec["reason"]


def text_of(basis, cost=-100.0):
    leg = {"quantity": -1, "strike": 50.0, "right": "P", "label": "x"}
    row = {"leg": "2027-02-19 50P", "spot": 48.0, "dte": 129, "extrinsic": 0.60, "tested": True}
    cycle = {"breakeven": {"price": 49.0, "basis": basis}}
    return ev._wheel_put_text({"cost": cost, "legs": [leg]}, cycle, [(leg, row, ["why"], None)])


def test_the_assignment_is_said_only_against_a_breakeven_of_the_puts_own_shares():
    assert "Assigned on the 50" in text_of("put strike less net cash")
    # With shares already held the breakeven is their basis: the put's new shares are not measured against it.
    assert "Assigned" not in text_of("wheel basis")


def test_a_loss_or_gain_that_rounds_to_nothing_is_not_signed():
    # The put owes $200 at expiry: credits of $200.40 or $199.60 leave +-$0.40, which reads as $0 either way.
    for cost in (-200.40, -199.60):
        text = text_of("wheel basis", cost=cost)
        assert "would make $0 on this trade's order credits" in text and "-$0" not in text


def test_a_later_put_is_not_due_by_the_nearer_ones_clock():
    row = {"tested": True, "spot": 49.5, "extrinsic": 0.6}
    cfg = {"review_min_extrinsic": 0.10}
    assert ev._put_due({**row, "dte": 21}, 49.0, cfg, 21)
    assert ev._put_due({**row, "dte": 129}, 49.0, cfg, 21) == []


def test_a_put_past_its_expiry_is_told_to_be_checked_not_that_days_are_left():
    t = put_at("2026-10-12", 2.60, spot=ABOVE, opened="2026-09-01T15:00:00Z")
    assert "check for assignment" in fired(t)["expiry"]["reason"]
    assert "days are left" not in fired(t).get("wheel.tested", {}).get("reason", "")
    assert "expires within days" not in t["explanation"]


def test_a_roll_blocked_by_earnings_is_said_without_calling_a_roll_impossible():
    t = put_at(
        DAYS_21, 1.40, spot=52.0, opened="2026-09-01T15:00:00Z", metrics={"earnings_date": "2026-11-25"}
    )
    assert t["roll_blocked"] and t["roll"] is None
    assert "No roll is proposed" in t["explanation"] and "not an option" not in t["explanation"]
