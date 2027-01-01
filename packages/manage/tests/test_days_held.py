"""A trade is closed once it has been open 30 days, counted from its first order (user, 2027-01-01)."""

from datetime import date

import pytest
from test_evaluate import fired, leg
from test_time_exit_entered_inside import chain

from cherrypick.manage import deltaideas
from cherrypick.manage import evaluate as ev
from cherrypick.manage import rules as _rules

EXP = "2027-06-18"  # far enough out that no expiry clock is near
OPENED = "2027-02-02"  # a Tuesday; 30 days on is Thursday, March 4


def spread(mid=0.9, exp=EXP):
    return [leg(-1, "P", 90, exp, 1.0, mid), leg(1, "P", 85, exp, 0.4, 0.4)]


def run(session, legs=None, opened=OPENED, c=None, rules=None, spot=100.0, **kw):
    legs = legs or spread()
    return ev.evaluate_trade(
        "XYZ",
        legs,
        {"last": spot},
        session,
        100_000.0,
        rules or _rules.DEFAULT_RULES,
        c if c is not None else chain(opened, legs),
        **kw,
    )


def test_it_closes_on_day_30_and_not_on_day_29():
    assert "days_held" not in fired(run(date(2027, 3, 3)))
    t = run(date(2027, 3, 4))
    assert t["days_held"] == {"opened_on": OPENED, "days": 30, "limit": 30, "due": True}
    assert t["recommendation"]["rule"] == "days_held"
    assert "opened 30 days ago, and your rule closes a trade after 30 days" in t["explanation"]


def test_a_winner_takes_its_gain_and_a_loser_closes():
    assert fired(run(date(2027, 3, 4)))["days_held"] == ev.TAKE_PROFIT
    assert fired(run(date(2027, 3, 4), spread(mid=1.2)))["days_held"] == ev.CLOSE


def test_the_date_is_shown_before_it_comes():
    t = run(date(2027, 2, 10))
    assert t["exit_levels"]["time_exit"] == {"date": "2027-03-04", "rule": "days_held"}
    assert "close it on Mar 4 whatever happens" in t["explanation"]


@pytest.mark.parametrize(
    ("opened", "shown"),
    [
        ("2027-02-04", "2027-03-08"),  # day 30 is a Saturday
        ("2027-02-24", "2027-03-29"),  # day 30 is Good Friday
    ],
)
def test_a_weekend_or_holiday_moves_it_to_the_next_trading_day(opened, shown):
    day = date.fromisoformat(shown)
    assert run(date(2027, 3, 1), opened=opened)["exit_levels"]["time_exit"]["date"] == shown
    assert "days_held" in fired(run(day, opened=opened))


def test_a_roll_does_not_restart_the_count():
    legs = spread()
    rolled = chain("2027-03-01", legs, role="roll")["orders"]
    t = run(date(2027, 3, 4), legs, c=chain(OPENED, spread(exp="2027-04-16"), extra=rolled))
    assert t["days_held"]["days"] == 30 and "days_held" in fired(t)


def test_without_an_order_chain_it_is_not_judged():
    t = run(date(2027, 5, 3), c={})
    assert t["days_held"] is None and "days_held" not in fired(t)


def test_a_naked_put_past_the_limit_is_not_rolled_out():
    legs = [leg(-1, "P", 95, "2027-03-19", 1.0, 1.6)]
    t = run(date(2027, 3, 4), legs)
    assert t["recommendation"]["action"] == ev.CLOSE and t["roll"] is None
    assert t["roll_blocked"] == {"rule": "roll.naked_put", "reason": "days_held"}
    assert "a roll does not restart the count" in t["explanation"]
    free = _rules.effective({"days_held": {"enabled": False}})[0]
    assert run(date(2027, 3, 4), legs, rules=free)["roll"] is not None


def test_a_weekly_short_is_not_rolled_past_the_limit():
    long_, short = leg(1, "C", 95, EXP, 12.0, 14.0), leg(-1, "C", 110, "2027-03-05", 2.0, 1.5)
    c = chain(OPENED, [long_, leg(-1, "C", 110, "2027-02-12", 2.0, 0.1)])
    c["orders"] += chain("2027-02-22", [short], role="roll")["orders"]
    t = run(date(2027, 3, 4), [long_, short], c=c, spot=105.0)
    assert t["short_term_short"] is not None and t["closes_not_rolls"] is False
    assert t["roll"] is None and t["roll_blocked"]["reason"] == "days_held"
    free = _rules.effective({"days_held": {"enabled": False}})[0]
    assert run(date(2027, 3, 4), [long_, short], c=c, spot=105.0, rules=free)["roll"] is not None


def test_a_pmcc_is_held_for_its_long():
    legs = [leg(1, "C", 70, "2028-01-21", 32.0, 33.0), leg(-1, "C", 115, "2027-04-16", 1.5, 1.2)]
    assert "days_held" in fired(run(date(2027, 3, 4), legs))
    marked = _rules.effective({"positions": {"XYZ": {"intent": "pmcc"}}})[0]
    t = run(date(2027, 3, 4), legs, rules=marked)
    assert "days_held" not in fired(t) and t["days_held"] is None


def test_a_time_spread_comes_off_at_the_earlier_of_the_limit_and_its_shorts_close_by_day():
    near = [leg(1, "C", 100, EXP, 6.0, 6.2), leg(-1, "C", 100, "2027-03-05", 2.0, 2.0)]
    far = [leg(1, "C", 100, EXP, 6.0, 6.2), leg(-1, "C", 100, "2027-04-16", 2.0, 2.0)]
    assert run(date(2027, 2, 10), near)["exit_levels"]["time_exit"] == {
        "date": "2027-03-02",
        "rule": "expiry",
    }
    assert run(date(2027, 2, 10), far)["exit_levels"]["time_exit"] == {
        "date": "2027-03-04",
        "rule": "days_held",
    }
    # 21 days before the short's expiry asks nothing of it.
    assert fired(run(date(2027, 2, 16), near)) == {}


def test_a_cash_settled_calendar_closes_whole_too():
    legs = [
        leg(1, "P", 100, "2027-04-16", 6.0, 6.2, root="SPXW", underlying="SPX"),
        leg(-1, "P", 100, "2027-03-19", 4.0, 4.0, root="SPXW", underlying="SPX"),
    ]
    t = ev.evaluate_trade("SPX", legs, {"last": 100.0}, date(2027, 3, 16), 100_000.0, _rules.DEFAULT_RULES)
    assert fired(t)["expiry"] == ev.CLOSE and len(t["order"]["legs"]) == 2


@pytest.mark.parametrize(
    "exp,rule,day",
    [
        ("2027-02-26", "expiry", "2027-02-23"),
        ("2027-03-05", "expiry", "2027-03-02"),
        ("2027-03-12", "days_held", None),
    ],
)
def test_a_trade_opened_near_its_expiry_shows_the_day_it_comes_off_before_it(exp, rule, day):
    # Too short-dated for the 21-day exit; the limit counts only when it is the earlier day.
    shown = run(date(2027, 2, 10), spread(exp=exp))["exit_levels"]["time_exit"]
    assert shown["rule"] == rule and day in (None, shown["date"])


def test_a_marked_pmccs_long_on_its_own_between_shorts_is_not_closed():
    alone = [leg(1, "C", 70, "2028-01-21", 32.0, 33.0)]
    assert "days_held" in fired(run(date(2027, 3, 4), alone))
    marked = _rules.effective({"positions": {"XYZ": {"intent": "pmcc"}}})[0]
    assert "days_held" not in fired(run(date(2027, 3, 4), alone, rules=marked))
    # The name's mark is about its PMCC, not a call spread beside it.
    vertical = [leg(1, "C", 95, EXP, 8.0, 8.5), leg(-1, "C", 110, EXP, 2.0, 2.1)]
    assert "days_held" in fired(run(date(2027, 3, 4), vertical, rules=marked))


def test_past_the_limit_no_roll_is_named_beside_the_close():
    # A winner opened 45 days out, at 15 DTE: the 21-day exit alone would say roll or close.
    legs = spread(mid=0.9, exp="2027-03-19")
    t = run(date(2027, 3, 4), legs)
    assert fired(t) == {"days_held": ev.TAKE_PROFIT} and t["recommendation"]["conflicts"] == []
    free = _rules.effective({"days_held": {"enabled": False}})[0]
    assert fired(run(date(2027, 3, 4), legs, rules=free))["credit.time_exit"] == ev.ROLL_OR_CLOSE


def test_the_direction_card_offers_no_roll_past_the_limit():
    import test_delta_ideas as di

    def ideas(trade, quotes):
        return deltaideas.suggest(di._book(), [trade], quotes, {}, di.SESSION, di._rules_with())

    due = {"days_held": {"due": True}}
    assert ideas(di._calendar(), di._roll_out())["add"] and ideas(di._condor(), di._condor_snapshot())["add"]
    assert ideas({**di._calendar(), **due}, di._roll_out())["add"] == []
    assert ideas({**di._condor(), **due}, di._condor_snapshot())["add"] == []
    assert ideas({**di._calendar(), **due}, {})["unquoted"] == []


def test_a_super_bull_with_a_later_call_keeps_its_own_exits():
    from test_shapes import SUPER_BULL_DIAGONAL

    front = min(x["expiration"] for x in SUPER_BULL_DIAGONAL)
    day = date.fromisoformat(front)
    t = ev.evaluate_trade(
        "XYZ",
        SUPER_BULL_DIAGONAL,
        {"last": 100.0},
        day.replace(day=day.day - 3),
        100_000.0,
        _rules.DEFAULT_RULES,
    )
    assert t["shape"] == "super bull (diagonal)" and fired(t)["expiry"] == ev.CLOSE_LEGS


def test_past_the_limit_the_untested_side_is_not_rolled_in_place_of_the_close():
    import test_untested_roll as ur

    legs, quotes = ur.strangle(107.0), ur.chain(107.0, range(85, 112))

    def action(c):
        return ev.evaluate_trade(
            "XYZ", legs, {"last": 107.0}, ur.SESSION, 100_000.0, ur.rules_on(), c, None, quotes
        )["recommendation"]["action"]

    assert action(chain("2026-10-01", legs)) == ev.ROLL_FOR_CREDIT
    assert action(chain("2026-09-01", legs)) in (ev.CLOSE, ev.TAKE_PROFIT)


def test_past_the_limit_a_directional_trades_own_clock_says_nothing_more():
    from test_shapes import _super_bull_at

    legs = _super_bull_at("2026-10-30")
    on = _rules.effective({"directional": {"time_exit": {"enabled": True}}})[0]
    t = run(date(2026, 10, 13), legs, opened="2026-09-01", rules=on)
    assert t["kind"] == "directional" and "days_held" in fired(t)
    assert "directional.time_exit" not in fired(t)
