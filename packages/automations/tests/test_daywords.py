"""`daywords`: what an automation trades, what kept it out and what it checks, in words. Invented rules."""

from __future__ import annotations

import pytest

from cherrypick.automations import ahead, day, entries, words
from cherrypick.automations import daywords as dw


def leg(name, right, side, strike, far=False):
    return {"name": name, "right": right, "side": side, "strike": strike} | ({"expiry": "far"} if far else {})


SPOT = {"rule": "spot", "points": 0}


def off(of, points):
    return {"rule": "from_leg", "leg": of, "points": points}


def delta(x):
    return {"rule": "delta", "target": x}


SAME = {"rule": "same_as", "leg": "a"}


@pytest.mark.parametrize(
    "legs, name",
    [
        ([leg("a", "P", 1, SPOT)], "Long put"),
        ([leg("a", "C", -1, SPOT)], "Short call"),
        ([leg("a", "P", -1, SPOT), leg("b", "P", 1, off("a", -10))], "Put credit spread"),
        ([leg("a", "C", -1, delta(0.3)), leg("b", "C", 1, delta(0.1))], "Call credit spread"),
        ([leg("a", "C", 1, SPOT), leg("b", "C", -1, off("a", 10))], "Call debit spread"),
        ([leg("a", "P", 1, SPOT), leg("b", "P", -1, {"rule": "pct", "pct": -1})], "Put spread"),
        ([leg("a", "P", -1, delta(0.2)), leg("b", "C", -1, delta(0.2))], "Short strangle"),
        ([leg("a", "C", -1, SPOT), leg("b", "C", 1, SAME, far=True)], "Call calendar"),
        ([leg("a", "C", -1, delta(0.3)), leg("b", "C", 1, delta(0.3), far=True)], "Call calendar"),
        ([leg("a", "C", -1, delta(0.3)), leg("b", "C", 1, delta(0.7), far=True)], "Call diagonal"),
        ([leg("a", "C", -1, delta(0.3)), leg("b", "C", 1, off("a", 0), far=True)], "Call calendar"),
        ([leg("a", "C", -1, delta(0.3)), leg("b", "C", 1, off("a", 5), far=True)], "Call diagonal"),
        (
            [
                leg("a", "P", -1, SPOT),
                leg("b", "P", 1, SAME, far=True),
                leg("c", "C", -1, SPOT),
                leg("d", "C", 1, SAME, far=True),
            ],
            "Double calendar",
        ),
        (
            [
                leg("a", "P", -1, SPOT),
                leg("b", "P", 1, off("a", -5)),
                leg("c", "C", -1, off("a", 10)),
                leg("d", "C", 1, off("c", 5)),
            ],
            "Iron condor",
        ),
        (
            [
                leg("a", "P", -1, SPOT),
                leg("b", "C", -1, SAME),
                leg("c", "P", 1, off("a", -10)),
                leg("d", "C", 1, off("b", 10)),
            ],
            "Iron fly",
        ),
        ([leg("a", "P", 2, SPOT)], "1 leg"),
        ([leg("a", "P", 1, SPOT), leg("b", "P", -2, off("a", -5))], "2 legs"),
    ],
)
def test_a_structure_is_named_from_its_legs(legs, name):
    assert dw.structure(legs) == name


def test_no_legs_has_no_name():
    assert dw.structure([]) is None


@pytest.mark.parametrize(
    "reason, kind",
    [
        ("max_open", "full"),
        ("group_max_open", "full"),
        ("group_risk", "full"),
        ("gate:vix_level", "rule"),
        ("event:CPI", "rule"),
        ("half_day_no_entries", "rule"),
        ("entered_today", "rule"),
        ("no_expiry", "unplaced"),
        ("strike:L2", "unplaced"),
        ("size", "unplaced"),
        ("unpriced", "unplaced"),
    ],
)
def test_a_refusal_is_no_room_a_rule_or_no_trade_to_place(reason, kind):
    assert dw.verdict("passed", reason) == kind


def test_a_full_automation_is_never_counted_as_its_rule_saying_no():
    # `entries.by_rule` counts a full one as its rule; the page keeps the two apart.
    assert entries.by_rule("max_open") and dw.verdict("passed", "max_open") != "rule"


@pytest.mark.parametrize("state", ["entered", "pending", "no_data"])
def test_a_state_that_is_not_a_refusal_stands(state):
    assert dw.verdict(state, "max_open") == state


@pytest.mark.parametrize(
    "gate, said",
    [
        ({"gate": "stoch", "min": 50}, "50 or more"),
        ({"gate": "change_pct", "min": 0, "max": 0.7}, "0 to 0.7%"),
        ({"gate": "vix_change_pct", "max": 0}, "flat or down"),
        ({"gate": "mid_price", "min": 0.01}, "$0.01 or more"),
        ({"gate": "bid_ask", "max": 2.0}, "$2 wide or less"),
        ({"gate": "gex_ratio", "min": 1e-9, "strikes": 50, "mode": "nearest"}, "above 0"),
        ({"gate": "reward_risk", "min": 95}, "95% of the risk or more"),
        ({"gate": "above_ma", "kind": "ema", "n": 10}, "above its 10-day exponential average"),
    ],
)
def test_what_a_gate_needs(gate, said):
    assert dw.needs(gate) == said


def test_every_gate_the_engine_has_says_what_it_needs():
    for name in words.GATES:
        gate = {"gate": name, "min": 1, "max": 2, "strikes": 5, "mode": "nearest", "side": "call"}
        assert dw.needs(gate | {"minutes": 5, "kind": "sma", "n": 5, "arm": "other"}), name


def test_a_reading_that_rounds_onto_its_bound_keeps_the_decimals_that_show_it():
    arm = {"gates": [{"gate": "sd_change", "min": -0.5, "max": 2}]}
    assert dw.gate_reading(arm, "sd_change", -0.50012)["read"] == "-0.5001"
    assert dw.gate_reading(arm, "sd_change", -0.72)["read"] == "-0.72"


def test_only_a_reading_with_a_fixed_range_has_a_scale():
    arm = {"gates": [{"gate": "stoch", "min": 50}, {"gate": "vix_level", "max": 20}, {"gate": "above_ma"}]}
    g = dw.gate_reading(arm, "stoch", 31.0)
    assert (g["scale"], g["min"], g["max"], g["read"]) == ([0, 100], 50, None, "31")
    assert dw.gate_reading(arm, "vix_level", 22.4)["scale"] is None
    yes_no = dw.gate_reading(arm, "above_ma", False)
    assert yes_no["scale"] is None and yes_no["read"] is None


def stopped_at(arm, reason, value):
    return [r["stopped"] for r in dw.rules(arm, reason, value)]


def test_of_two_gates_of_one_name_the_one_the_reading_is_outside_said_no():
    arm = {"gates": [{"gate": "stoch", "min": 50}, {"gate": "stoch", "max": 80}]}
    g = dw.gate_reading(arm, "stoch", 85.0)
    assert (g["needs"], g["min"], g["max"]) == ("80 or less", None, 80)
    assert stopped_at(arm, "gate:stoch", 85.0) == [False, True]
    assert stopped_at(arm, "gate:stoch", 31.0) == [True, False]


def test_two_gates_that_could_each_have_said_no_are_neither_named():
    near = {"gate": "gex_ratio", "mode": "nearest", "min": -1.5}
    arm = {"gates": [near | {"strikes": 16}, near | {"strikes": 2}]}
    assert stopped_at(arm, "gate:gex_ratio", -2.0) == [False, False]
    g = dw.gate_reading(arm, "gex_ratio", -2.0)
    assert g["rule"] is None and g["needs"] is not None


def brief(arm, reason, value=None):
    return dw.brief(reason, day.why_not(arm, reason, {"value": value}, "SPX"))


def test_why_it_stayed_out_in_one_line():
    arm = {
        "gates": [
            {"gate": "stoch", "min": 50},
            {"gate": "above_ma", "kind": "ema", "n": 10},
            {"gate": "vix_change_pct", "max": 0},
        ]
    }
    assert brief(arm, "gate:stoch", 31.0) == "stochastic 31, needs 50 or more"
    assert brief(arm, "gate:vix_change_pct", 6.2) == "VIX today 6.2%, needs flat or down"
    assert brief(arm, "gate:above_ma", False) == "price not above its 10-day exponential average"
    assert brief(arm, "event:QuarterEnd") == "skips Quarter end"
    assert brief(arm, "size") == "could not size a position within its budget"
    assert brief(arm, "no_chain") == "no option chain was recorded for its expiry"


def test_a_yes_or_no_gate_never_reads_false():
    d = day.why_not(
        {"gates": [{"gate": "above_ma", "kind": "ema", "n": 10}]}, "gate:above_ma", {"value": False}, ""
    )
    assert "False" not in d["words"] and d["words"].startswith("The price was not above its 10-day")


def test_every_rule_is_listed_and_only_the_one_that_stopped_it_is_marked():
    arm = {
        "skip_events": {"labels": ["CPI"], "through_expiry": False},
        "gates": [{"gate": "vix_level", "max": 20}, {"gate": "stoch", "min": 50}],
    }
    got = dw.rules(arm, "gate:stoch")
    assert [r["name"] for r in got] == ["Skips", "VIX level", "Stochastic"]
    assert [r["stopped"] for r in got] == [False, False, True]
    assert [r["stopped"] for r in dw.rules(arm, "event:CPI")] == [True, False, False]
    assert dw.rules(None) == [] and dw.rules({}) == []


def test_the_builders_sentence_writes_money_and_small_bounds_as_a_person_would():
    fill = lambda g: ahead.value_gates({"gates": [g]})[0]["effect"]  # noqa: E731
    assert fill({"gate": "mid_price", "min": 0.01}) == "Enters only when the trade's mid is at least $0.01."
    assert fill({"gate": "bid_ask", "max": 2.0}) == "Enters only when the bid-ask is at most $2 wide."
    gex = fill({"gate": "gex_ratio", "strikes": 50, "mode": "nearest", "min": 1e-9})
    assert gex == "Enters only when the gamma ratio over the 50 strikes nearest the price is above 0."
