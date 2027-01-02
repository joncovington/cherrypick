"""The recorded plan of a same-day SPX or XSP hand order: the credit or debit stop and nothing else."""

import copy
from datetime import date

import pytest
from test_entryplan import DAY, closed, fill, held, judge, occ, path, records, run, snap  # noqa: F401

from cherrypick.manage import chains, entryplan, exitplan
from cherrypick.manage import evaluate as ev
from cherrypick.manage import rules as _rules

RULES = _rules.effective(None)[0]
EVE = date(2027, 2, 28)
NEXT = "2027-03-02"


def legs_of(oid, *legs, root="XSP"):
    """(action, right, strike, price, mid[, expiry[, quantity]]) as the order's fills and its held legs."""
    rows, positions = [], []
    for action, right, strike, price, mid, *exp in legs:
        symbol = occ(exp[0] if exp else DAY, right, strike, root)
        qty = exp[1] if len(exp) > 1 else 1
        rows.append(fill(oid, f"{action} to Open", symbol, qty, price, root=root))
        positions.append(held(symbol, -qty if action == "Sell" else qty, price, mid, root))
    return rows, positions


def credit(oid=51, root="XSP"):
    """A 595/585 put spread sold at 1.50."""
    return legs_of(oid, ("Sell", "P", 595, 2.5, 2.4), ("Buy", "P", 585, 1.0, 0.95), root=root)


def narrow(oid=52):
    """A one-wide put spread sold at 0.60: the most it can lose, 0.40, is less than its credit."""
    return legs_of(oid, ("Sell", "P", 595, 2.5, 2.4), ("Buy", "P", 594, 1.9, 1.85))


def debit(oid=53):
    """A 600/610 call spread bought at 2.00."""
    return legs_of(oid, ("Buy", "C", 600, 4.0, 4.1), ("Sell", "C", 610, 2.0, 2.05))


def condor(oid=54):
    return legs_of(
        oid,
        ("Sell", "P", 595, 2.5, 2.4),
        ("Buy", "P", 585, 1.0, 0.95),
        ("Sell", "C", 605, 2.5, 2.4),
        ("Buy", "C", 615, 1.0, 0.95),
    )


def broken_wing(oid=59):
    """A 600/595/585 put butterfly sold at 0.30: near even money, which the review judges on its risk."""
    return legs_of(
        oid, ("Buy", "P", 600, 4.0, 4.0), ("Sell", "P", 595, 2.6, 2.6, DAY, 2), ("Buy", "P", 585, 0.9, 0.9)
    )


def broken_wing_debit(oid=60):
    """The same butterfly bought at 0.30."""
    return legs_of(
        oid, ("Buy", "P", 600, 4.4, 4.4), ("Sell", "P", 595, 2.5, 2.5, DAY, 2), ("Buy", "P", 585, 0.9, 0.9)
    )


def calendar(oid=55):
    """Today's 600 call sold against tomorrow's, bought at 1.00."""
    return legs_of(oid, ("Sell", "C", 600, 2.0, 1.9), ("Buy", "C", 600, 3.0, 3.0, NEXT))


def book(made, **kw):
    return snap(*made, root=kw.pop("root", "XSP"), spot=600.0, **kw)


@pytest.mark.parametrize(
    ("make", "rule", "basis", "close_value", "pnl"),
    [
        (credit, "credit.stop", "credit", -300.0, -150.0),
        (narrow, "credit.stop", "max_loss", -80.0, -20.0),
        (condor, "credit.stop", "credit", -600.0, -300.0),
        (debit, "debit.stop", "debit", 100.0, -100.0),
        (calendar, "debit.stop", "debit", 50.0, -50.0),
        (broken_wing, "credit.stop", "credit", -60.0, -30.0),
        (broken_wing_debit, "debit.stop", "debit", 15.0, -15.0),
    ],
)
def test_a_same_day_credit_and_debit_get_the_stop(path, make, rule, basis, close_value, pnl):  # noqa: F811
    out = run(book(make()), path)
    assert out["errors"] == {} and len(out["added"]) == 1
    (rec,) = records(path).values()
    stop = rec["plan"]["stop"]
    assert (stop["rule"], stop["basis"]) == (rule, basis)
    assert stop["close_value"] == pytest.approx(close_value)
    assert stop["pnl_gross"] == pytest.approx(pnl)
    assert rec["timing"] == "at_entry" and rec["plan"]["priced_from"] == "quotes"


def test_a_missing_index_price_does_not_move_the_stop(path, tmp_path):  # noqa: F811
    """A narrow spread's fallback needs its payoff, which its strikes settle with no price at all."""
    run(book(narrow()), path)
    other = tmp_path / "blind.json"
    snapshot = book(narrow())
    snapshot["metrics"] = {}
    run(snapshot, other)
    (seen,), (blind,) = records(path).values(), records(other).values()
    assert blind["plan"]["stop"] == seen["plan"]["stop"] and blind["quotes"]["spot"] is None


@pytest.mark.parametrize("make", [credit, debit, calendar])
def test_it_has_no_other_line_and_comes_off_the_day_it_expires(path, make):  # noqa: F811
    run(book(make()), path)
    (rec,) = records(path).values()
    plan = rec["plan"]
    assert plan["take_profit"] is None and plan["price_stop"] is None
    assert set(plan["missing"]) == {"take_profit", "price_stop"}
    assert plan["time_exit"] == {
        "date": DAY,
        "days": 0,
        "rule": "expiry",
        "count": 0,
        "falls_on": None,
        "evidence": RULES["expiry"]["evidence"],
    }


@pytest.mark.parametrize("make", [credit, narrow, condor, debit, calendar])
@pytest.mark.parametrize("changed", [{}, {"credit": {"stop": {"loss_multiple_of_credit": 0.5}}}])
def test_the_stop_is_the_reviews_own(path, make, changed):  # noqa: F811
    """What the daily review gives the same legs at the same cash a day before they expire."""
    rules = _rules.effective(changed)[0]
    rows, positions = make()
    run(book((rows, positions)), path, rules)
    chain = chains.from_orders([rows[0]["order_id"]], rows, [])
    trade = ev.evaluate_trade("XSP", copy.deepcopy(positions), {"last": 600.0}, EVE, None, rules, chain)
    want = exitplan.lines(trade, EVE, rules)["stop"]
    (rec,) = records(path).values()
    assert {k: v for k, v in rec["plan"]["stop"].items() if k != "pnl_gross"} == want


@pytest.mark.parametrize("make", [credit, narrow, condor, debit, calendar])
def test_one_closed_before_it_was_seen_keeps_its_stop(path, tmp_path, make):  # noqa: F811
    """The stop is arithmetic on the cash and the strikes, so the fills alone settle it."""
    rows, positions = make()
    run(book((rows, positions)), path)
    other = tmp_path / "closed.json"
    run(book((rows + closed(rows), [])), other)
    (seen,), (gone,) = records(path).values(), records(other).values()
    assert gone["plan"]["priced_from"] == "fills"
    assert gone["plan"]["stop"] == seen["plan"]["stop"] and gone["plan"]["stop"]


def test_only_a_leg_expiring_that_day_makes_it_a_same_day_trade(path):  # noqa: F811
    """Tomorrow's SPX legs, and today's on a name the ruleset does not list, keep the ordinary plan."""
    legs = (("Sell", "P", 595, 2.5, 2.4, NEXT), ("Buy", "P", 585, 1.0, 0.95, NEXT))
    run(book(legs_of(56, *legs)), path)
    rows, positions = credit(57, root="XYZ")
    run(book((rows, positions), root="XYZ"), path)
    rows, _ = credit(58, root="XYZ")
    run(book((rows + closed(rows), []), root="XYZ"), path)
    assert all(rec["plan"]["take_profit"] for rec in records(path).values())
    assert len(records(path)) == 3


def test_the_review_still_judges_none_of_it(path):  # noqa: F811
    """Recording a plan leaves the evaluation as it was: no trade, and the legs in its 0DTE block."""
    snapshot = book(credit())
    result = judge(snapshot)
    before = copy.deepcopy(result)
    assert entryplan.record(snapshot, result, RULES, path)["added"]
    assert result == before
    (account,) = result["accounts"]
    assert account["trades"] == [] and account["zero_dte"]


def test_a_loops_same_day_order_is_not_recorded(path):  # noqa: F811
    entry = {"key": "7", "orders": [{"order_id": "51", "role": "entry"}]}
    out = run(book(credit(), ledger={"meic": {"error": None, "positions": [entry]}}), path)
    assert out["errors"] == {} and records(path) == {}
