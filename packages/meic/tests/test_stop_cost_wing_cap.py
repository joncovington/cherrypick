"""A side's cost to close is held to its wing, the most a defined-risk vertical can be worth.

A minute whose quotes put a 10-wide side above 10.00 (a stale long bid, a wide short ask) is a feed
artifact. Charged as quoted, a stop booked a loss larger than the side's max loss, and one replayed
session lost more than the whole condor could.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_paper_engine import MODERATE, _params  # noqa: E402

from cherrypick.meic import paper  # noqa: E402

TRADE = {
    "put_symbol": "SP",
    "call_symbol": "SC",
    "long_put_symbol": "LP",
    "long_call_symbol": "LC",
    "net_credit": 1.95,
    "status": "open",
    "put_credit": 1.025,
    "call_credit": 0.925,
    "stop_trigger_current": 2.0,
    "wing_width": 10.0,
    "put_stop_cost": None,
    "call_stop_cost": None,
}
PUTS = {"SP": {"bid": 0.05, "ask": 0.10, "mid": 0.075}, "LP": {"bid": 0.0, "ask": 0.05, "mid": 0.025}}
# The call spread quoted at 17.30 - 0.20 = 17.10 at mid: more than a 10-wide spread can be worth.
PAST_THE_WING = {
    **PUTS,
    "SC": {"bid": 17.00, "ask": 17.60, "mid": 17.30},
    "LC": {"bid": 0.10, "ask": 0.30, "mid": 0.20},
}


def test_the_loops_stop_pays_at_most_the_wing():
    d = paper.evaluate_open_trade(TRADE, PAST_THE_WING, _params(MODERATE), force_close=False)
    assert d["action"] == "stop_call"
    assert d["call_exit_price"] == pytest.approx(10.0)
    assert d["call_cost_now"] == pytest.approx(10.0), "the running mark is held to the wing too"


def test_a_resting_stop_the_market_ran_through_pays_at_most_the_wing():
    arm = {**_params(MODERATE), "stop_resting": True}
    d = paper.evaluate_open_trade(TRADE, PAST_THE_WING, arm, force_close=False)
    assert d["action"] == "stop_call" and d["call_exit_price"] == pytest.approx(10.0)


def test_a_force_close_pays_at_most_the_wing():
    d = paper.evaluate_open_trade(
        TRADE, PAST_THE_WING, _params(MODERATE), force_close=True, underlying_price=7500.0
    )
    assert d["action"] == "force_close" and d["call_exit_price"] == pytest.approx(10.0)


def test_each_side_is_held_to_its_own_wing():
    trade = {**TRADE, "call_wing": 15.0}
    d = paper.evaluate_open_trade(trade, PAST_THE_WING, _params(MODERATE), force_close=False)
    assert d["call_exit_price"] == pytest.approx(15.0)


def test_a_side_inside_its_wing_is_priced_as_quoted():
    quotes = {**PAST_THE_WING, "SC": {"bid": 5.90, "ask": 6.10, "mid": 6.00}}
    d = paper.evaluate_open_trade(TRADE, quotes, _params(MODERATE), force_close=False)
    assert d["action"] == "stop_call"
    assert d["call_exit_price"] == pytest.approx(5.80 + 0.125 * (0.20 + 0.20))


def test_the_put_side_and_both_sides_at_once_are_held_to_their_wings():
    quotes = {
        "SP": {"bid": 12.00, "ask": 12.60, "mid": 12.30},
        "LP": {"bid": 0.10, "ask": 0.30, "mid": 0.20},
        "SC": PAST_THE_WING["SC"],
        "LC": PAST_THE_WING["LC"],
    }
    d = paper.evaluate_open_trade({**TRADE, "put_wing": 5.0}, quotes, _params(MODERATE), force_close=False)
    assert d["action"] == "stop_both"
    assert d["put_exit_price"] == pytest.approx(5.0), "a side's own wing outranks the row's"
    assert d["call_exit_price"] == pytest.approx(10.0)


def test_the_trigger_still_reads_the_cost_as_quoted():
    """A stop level above the wing (2x a 6.00 credit on a 10-wide side) fires only when the quote
    reaches it, as before; the cap moves what it is charged, never when it fires."""
    trade = {**TRADE, "net_credit": 6.0, "put_credit": 3.0, "call_credit": 3.0}
    d = paper.evaluate_open_trade(trade, PAST_THE_WING, _params(MODERATE), force_close=False)
    assert d["action"] == "stop_call" and d["call_exit_price"] == pytest.approx(10.0)
    quotes = {**PAST_THE_WING, "SC": {"bid": 10.90, "ask": 11.10, "mid": 11.00}}
    assert paper.evaluate_open_trade(trade, quotes, _params(MODERATE), force_close=False)["action"] == "hold"


def test_a_trade_with_no_wing_on_record_is_priced_as_quoted():
    trade = {k: v for k, v in TRADE.items() if k != "wing_width"}
    d = paper.evaluate_open_trade(trade, PAST_THE_WING, _params(MODERATE), force_close=False)
    assert d["call_exit_price"] > 10.0
