"""A monthly time spread is closed whole when its short is due; only a marked PMCC rolls (item 177)."""

from datetime import date

import pytest
from test_evaluate import fired, leg, run
from test_rolls_weekly_short import SHORT, chains, opened
from test_rolls_weekly_short import run as run_weekly

from cherrypick.manage import deltaideas
from cherrypick.manage import evaluate as ev
from cherrypick.manage import rules as _rules

FRONT, BACK = "2026-10-16", "2027-03-19"  # the short 3 DTE on Oct 13: its close-by day


def rules(**over):
    return _rules.effective(over)[0]


def call_diagonal(short_mid=3.0, long_mid=24.0):
    return [leg(1, "C", 90, BACK, 20.0, long_mid), leg(-1, "C", 115, FRONT, 6.0, short_mid)]


def put_diagonal():
    return [leg(1, "P", 110, BACK, 20.0, 24.0), leg(-1, "P", 85, FRONT, 6.0, 3.0)]


def calendar(right="C"):
    return [leg(1, right, 100, BACK, 9.0, 10.0), leg(-1, right, 100, FRONT, 4.0, 2.5)]


SHAPES = [call_diagonal(), put_diagonal(), calendar("C"), calendar("P")]
IDS = ["call diagonal", "put diagonal", "call calendar", "put calendar"]
ROLLS = rules(roll={"diagonal_short": {"marked_pmcc_only": False}})


@pytest.mark.parametrize("legs", SHAPES, ids=IDS)
def test_a_winning_time_spread_is_closed_whole_before_its_short_expires(legs):
    # With the limit off the same trade is rolled, so what changes the verdict is the limit.
    assert run(legs, rules=ROLLS)["recommendation"]["action"] == ev.ROLL_FOR_CREDIT
    t = run(legs)
    assert t["pnl_gross"] > 0 and t["closes_not_rolls"] is True
    rec = t["recommendation"]
    assert rec["action"] == ev.CLOSE and rec["rule"] == "expiry"
    assert "closed whole here, not rolled" in rec["reason"]
    assert len(t["order"]["legs"]) == len(legs)  # the long goes with the short
    assert t["roll"] is None and "roll.diagonal_short" not in fired(t)
    text = t["explanation"]
    assert "Close the whole trade before it does" in text and "no edge in it over closing" in text
    assert "This trade is losing" not in text and "roll it out" not in text


@pytest.mark.parametrize(
    ("legs", "asked"), list(zip(SHAPES, [True, False, True, False], strict=True)), ids=IDS
)
def test_only_a_call_trade_is_told_it_could_be_marked(legs, asked):
    assert ("mark it as one" in run(legs)["explanation"]) is asked


def test_a_losing_time_spread_is_closed_not_rolled():
    legs = call_diagonal(long_mid=15.0)
    t = run(legs)
    assert t["pnl_gross"] < 0 and t["recommendation"]["action"] == ev.CLOSE
    assert run(legs, rules=ROLLS)["recommendation"]["action"] == ev.ROLL_FOR_CREDIT


def test_a_captured_short_closes_the_trade_rather_than_leaving_the_long_alone():
    # 38 DTE: no time exit, only the capture.
    legs = [leg(1, "C", 90, BACK, 20.0, 19.0), leg(-1, "C", 115, "2026-11-20", 6.0, 0.9)]
    t = run(legs)
    assert fired(t) == {"legs.short_take_profit": ev.CLOSE}
    assert len(t["order"]["legs"]) == 2
    assert "leave the long as a bet on direction" in t["explanation"]


def test_one_captured_side_of_a_double_calendar_still_only_buys_back_that_side():
    front = "2026-11-20"
    legs = [
        leg(1, "C", 110, BACK, 9.0, 9.0),
        leg(-1, "C", 110, front, 4.0, 3.5),
        leg(1, "P", 90, BACK, 9.0, 9.0),
        leg(-1, "P", 90, front, 4.0, 0.5),
    ]
    assert fired(run(legs))["legs.short_take_profit"] == ev.CLOSE_LEGS


@pytest.mark.parametrize("where", ["name", "long"])
def test_a_marked_pmcc_still_rolls(where):
    legs = call_diagonal()
    key = "".join(legs[0]["symbol"].split())
    marked = (
        rules(positions={"XYZ": {"intent": "pmcc"}})
        if where == "name"
        else rules(trades={key: {"intent": "pmcc"}})
    )
    t = run(legs, rules=marked)
    assert t["closes_not_rolls"] is False
    assert t["recommendation"]["action"] == ev.ROLL_FOR_CREDIT


def test_a_long_marked_a_diagonal_closes_whatever_its_name_is_marked():
    legs = call_diagonal()
    key = "".join(legs[0]["symbol"].split())
    t = run(legs, rules=rules(positions={"XYZ": {"intent": "pmcc"}}, trades={key: {"intent": "diagonal"}}))
    assert t["recommendation"]["action"] == ev.CLOSE


def test_a_short_sold_week_by_week_still_rolls():
    t = run_weekly(date(2026, 12, 1), chain=opened(), roll_out=chains())
    assert t["short_term_short"]["expiration"] == SHORT and t["closes_not_rolls"] is False
    assert t["recommendation"]["rule"] == "roll.diagonal_short"


def test_a_spread_in_one_expiry_keeps_its_roll_at_the_time_exit():
    t = run([leg(-1, "P", 90, "2026-10-30", 1.00, 0.70), leg(1, "P", 85, "2026-10-30", 0.40, 0.30)])
    assert t["closes_not_rolls"] is False
    assert fired(t)["credit.time_exit"] == ev.ROLL_OR_CLOSE


def test_a_time_spread_opened_for_a_credit_closes_whole_too():
    legs = [leg(1, "P", 80, "2026-12-18", 1.0, 0.8), leg(-1, "P", 95, FRONT, 3.0, 1.5)]
    t = run(legs)
    assert t["kind"] == "credit" and t["pnl_gross"] > 0
    assert fired(t)["expiry"] == ev.CLOSE and "credit.time_exit" not in fired(t)
    assert fired(run(legs, rules=ROLLS))["credit.time_exit"] == ev.ROLL_OR_CLOSE


def test_the_wait_says_close_it_not_close_or_roll_it():
    legs = [leg(1, "P", 100, "2027-01-15", 7.0, 7.4), leg(-1, "P", 100, "2026-11-20", 4.3, 4.1)]
    assert "; close it on Nov 17 whatever happens" in run(legs)["explanation"]
    assert "; close or roll it on Oct 30 whatever happens" in run(legs, rules=ROLLS)["explanation"]


def test_the_direction_card_offers_no_roll_for_a_trade_that_closes():
    import test_delta_ideas as di

    def ideas(trade, quotes):
        return deltaideas.suggest(di._book(), [trade], quotes, {}, di.SESSION, di._rules_with())

    assert [i["kind"] for i in ideas(di._calendar(), di._roll_out())["add"]] == ["front_roll"]
    closes = {**di._calendar(), "closes_not_rolls": True}
    assert ideas(closes, di._roll_out())["add"] == []
    # Nor is it named as a roll that only wants for quotes.
    assert ideas(di._calendar(), {})["unquoted"] and ideas(closes, {})["unquoted"] == []


def test_the_direction_card_offers_no_roll_for_an_unmarked_pmcc():
    import test_delta_ideas as di

    def card(trade, quotes):
        return deltaideas.suggest(
            di._book(), [trade], quotes, {}, di.SESSION, di._rules_with(), pmcc=di._pmcc_view(19.0)
        )

    closes = {**di._pmcc_trade(), "closes_not_rolls": True}
    assert [i["kind"] for i in card(di._pmcc_trade(), di._pmcc_snapshot())["cut"]] == ["pmcc_roll"]
    assert card(closes, di._pmcc_snapshot())["cut"] == []
    assert card(di._pmcc_trade(), {})["unquoted"] and card(closes, {})["unquoted"] == []


def test_the_21_day_exit_can_be_given_back_to_time_spreads():
    legs = [leg(1, "C", 100, BACK, 9.0, 9.2), leg(-1, "C", 100, "2026-10-30", 4.0, 3.9)]  # 17 DTE
    assert fired(run(legs)) == {}
    back = rules(debit={"time_exit": {"skip_time_spreads": False}})
    assert fired(run(legs, rules=back)) == {"debit.time_exit": ev.CLOSE}
