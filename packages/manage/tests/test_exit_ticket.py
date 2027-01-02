"""The closing order each held trade would get (exitticket.py). Invented names, prices and ids."""

import ast
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_entryplan import (
    DAY,
    FAR,
    FILLED,
    KEY,
    NEAR,
    calendar,
    call_spread,
    fill,
    held,
    occ,
    put_spread,
    snap,
)

from cherrypick.manage import __main__ as cli
from cherrypick.manage import entryplan, exitticket
from cherrypick.manage import evaluate as ev
from cherrypick.manage import rules as _rules

RULES = _rules.effective(None)[0]


def judged(snapshot, rules=RULES):
    result = ev.evaluate(snapshot, rules, [])
    exitticket.attach(snapshot, result, rules)
    return result["accounts"][0]["trades"]


def tickets(snapshot, rules=RULES):
    return [t for trade in judged(snapshot, rules) for t in trade["exit_tickets"]]


def diagonals():
    """Two call diagonals opened in separate orders, both short the same near 103 call."""
    short = occ(NEAR, "C", 103)
    rows, longs = [], []
    for oid, strike, price in ((21, 98, 6.0), (22, 100, 5.0)):
        symbol = occ(FAR, "C", strike)
        rows += [fill(oid, "Buy to Open", symbol, 1, price), fill(oid, "Sell to Open", short, 1, 2.0)]
        longs.append(held(symbol, 1, price, price))
    return rows, [*longs, held(short, -2, 2.0, 2.0)]


@pytest.mark.parametrize("make", [put_spread, call_spread, calendar])
def test_the_ticket_closes_what_is_held_at_the_evaluations_own_prices(make):
    rows, legs = make()
    (trade,) = judged(snap(rows, legs))
    (ticket,) = trade["exit_tickets"]
    assert ticket["eligible"] and ticket["source"] == "evaluation" and ticket["reasons"] == []
    assert {(x["symbol"], x["action"], x["quantity"]) for x in ticket["legs"]} == {
        (" ".join(x["symbol"].split()), "Buy to Close" if x["quantity"] < 0 else "Sell to Close", 1)
        for x in legs
    }
    for line in exitticket.LINES:
        level = trade["exit_levels"][line]
        assert ticket[line] == {k: level[k] for k in ("net_price", "net_side")}
    assert ticket["time_exit"]["date"] == trade["exit_levels"]["time_exit"]["date"]


def test_the_price_is_one_units():
    rows, legs = put_spread()
    rows = [{**r, "quantity": "3", "value": str(3 * float(r["value"]))} for r in rows]
    legs = [
        {**x, "quantity": 3 * x["quantity"], "value": 3 * x["value"], "open_pl": 3 * x["open_pl"]}
        for x in legs
    ]
    (ticket,) = tickets(snap(rows, legs))
    assert ticket["units"] == 3 and {x["quantity"] for x in ticket["legs"]} == {3}
    assert ticket["stop"] == {"net_price": pytest.approx(3.0), "net_side": "db"}


def test_two_trades_sharing_a_contract_each_close_their_own():
    (trade,) = judged(snap(*diagonals()))  # the evaluation judges them as one
    assert len(trade["exit_tickets"]) == 2
    short = " ".join(occ(NEAR, "C", 103).split())
    for ticket in trade["exit_tickets"]:
        assert ticket["eligible"] and len(ticket["legs"]) == 2
        assert [x for x in ticket["legs"] if x["symbol"] == short] == [
            {"symbol": short, "action": "Buy to Close", "quantity": 1}
        ]
    # Half of each one's own debit, 4.00 and 3.00, never of the two together.
    assert [t["stop"]["net_price"] for t in trade["exit_tickets"]] == [pytest.approx(2.0), pytest.approx(1.5)]


def test_a_long_that_covers_another_trades_short_cannot_be_sold_alone():
    """A spread entered one side at a time is two trades: selling the long would leave the short naked."""
    rows, legs = put_spread()
    rows[1] = {**rows[1], "order_id": 12, "id": "12-long"}
    found = {t["legs"][0]["quantity"]: t["exit_tickets"] for t in judged(snap(rows, legs))}
    (long,), (short,) = found[1.0], found[-1.0]
    assert not long["eligible"] and "leave a short in another trade uncovered" in long["reasons"][0]
    assert short["eligible"] and short["legs"][0]["action"] == "Buy to Close"


def test_legs_bought_together_and_sold_together_later_are_one_ticket():
    """One contract's long and short sides in two orders: neither order is a trade that stands alone."""
    rows, legs = diagonals()
    both = [{**r, "order_id": 31 if r["action"] == "Buy to Open" else 32} for r in rows]
    trade = {
        "trade_ident": {"orders": ["31", "32"]},
        "basis": "order_chain",
    }
    held_now = {" ".join(x["symbol"].split()): x["quantity"] for x in legs}
    assert exitticket._split(trade, held_now, entryplan._order_rows(both)) is None
    assert exitticket._split(
        {**trade, "trade_ident": {"orders": ["21", "22"]}}, held_now, entryplan._order_rows(rows)
    )


@pytest.mark.parametrize(
    ("legs", "bare"),
    [
        ([("P", NEAR, -1)], 1),
        ([("P", NEAR, -1), ("P", NEAR, 1)], 0),
        ([("P", NEAR, -1), ("C", NEAR, 1)], 1),
        ([("C", FAR, -1), ("C", NEAR, 1)], 1),  # the long is gone before the short is
        ([("C", NEAR, -2), ("C", FAR, 1)], 1),
        ([("C", NEAR, -1), (None, None, 100)], 0),
        ([("C", NEAR, -1), (None, None, 99)], 1),
        ([("P", NEAR, -1), (None, None, 100)], 1),
    ],
)
def test_what_covers_a_short(legs, bare):
    made = [{"right": r, "strike": 100.0, "expiration": e, "quantity": float(q)} for r, e, q in legs]
    for order in (made, made[::-1]):
        found, _ = exitticket._cover(*exitticket._contracts(order))
        assert [gap for _, gap in found].count(float("inf")) == bare


@pytest.mark.parametrize(
    ("legs", "value", "possible"),
    [
        ([("P", NEAR, 95, -1)], -3.0, True),
        ([("P", NEAR, 95, -1)], 3.0, False),
        ([("P", NEAR, 95, -1)], -96.0, False),  # a put is never worth more than its strike
        ([("C", NEAR, 95, -1)], -400.0, True),
        ([("C", NEAR, 95, 1)], -1.0, False),
        ([("P", NEAR, 95, -1), ("P", NEAR, 90, 1)], -5.0, True),
        ([("P", NEAR, 95, -1), ("P", NEAR, 90, 1)], -5.5, False),
        ([("P", NEAR, 95, -1), ("P", NEAR, 90, 1)], 1.0, False),
        ([("C", NEAR, 103, -1), ("C", FAR, 98, 1)], 9.0, True),  # the long's time value tops the width
        ([("C", NEAR, 103, -1), ("C", FAR, 98, 1)], -1.0, False),
        ([("C", NEAR, 98, -1), ("C", FAR, 103, 1)], -1.0, True),
        ([("C", NEAR, 98, -1), ("C", FAR, 103, 1)], -5.5, False),
        ([("C", FAR, 98, -1), ("C", NEAR, 103, 1)], -50.0, True),  # the short outlasts the long
        ([("C", NEAR, 98, 1), ("C", FAR, 98, -1)], 1.0, False),
    ],
)
def test_which_closing_prices_a_position_can_reach(legs, value, possible):
    facts = {str(i): {"right": r, "expiration": e, "strike": float(k)} for i, (r, e, k, _) in enumerate(legs)}
    held_now = {str(i): float(q) for i, (*_, q) in enumerate(legs)}
    assert exitticket._reachable(value * 100, held_now, facts) is possible


def test_shares_cover_nothing_when_the_ladders_lots_are_unread():
    """Any of them may be the ladder's, which sells them on its own."""
    short, long = occ(NEAR, "C", 105), occ(NEAR, "C", 110)
    rows = [fill(11, "Sell to Open", short, 1, 2.0), fill(12, "Buy to Open", long, 1, 1.0)]
    legs = [held(short, -1, 2.0, 2.0), held(long, 1, 1.0, 1.0), held("XYZ", 100, 100.0, 100.0)]
    snapshot = snap(rows, legs)

    def sold(s):
        (trade,) = [t for t in judged(s) if t["legs"][0]["symbol"] == long]
        return trade["exit_tickets"][0]["eligible"]

    assert sold(snapshot) and not sold({**snapshot, "ladder_lots_error": "locked"})


def test_a_short_the_review_leaves_out_still_needs_its_cover():
    short, long = occ(NEAR, "P", 95), occ(NEAR, "P", 90)
    rows = [fill(11, "Sell to Open", short, 1, 2.0), fill(12, "Buy to Open", long, 1, 1.0)]
    snapshot = snap(rows, [held(short, -1, 2.0, 2.0), held(long, 1, 1.0, 1.0)])
    result = ev.evaluate(snapshot, RULES, [])
    account = result["accounts"][0]
    account["trades"] = [t for t in account["trades"] if t["legs"][0]["symbol"] == long]
    exitticket.attach(snapshot, result, RULES)
    assert "uncovered" in account["trades"][0]["exit_tickets"][0]["reasons"][0]


def test_a_contract_a_loop_traded_earlier_is_refused_though_the_trades_orders_are_yours():
    rows, legs = put_spread()
    short = rows[0]["symbol"]
    loops = [
        fill(77, "Buy to Open", short, 1, 2.0, "2027-02-10T17:00:00Z"),
        fill(78, "Sell to Close", short, 1, 2.1, "2027-02-11T17:00:00Z"),
    ]
    orders = [{"order_id": "77", "role": "entry"}]
    ledger = {"meic": {"error": None, "positions": [{"key": "7", "orders": orders}]}}
    (trade,) = judged(snap(loops + rows, legs, ledger=ledger))
    assert trade["trade_ident"]["orders"] == ["11"]
    assert "held by a trading loop (meic)" in trade["exit_tickets"][0]["reasons"]


def test_orders_with_something_closed_since_are_closed_whole():
    rows, legs = diagonals()
    short = occ(NEAR, "C", 103)
    rows += [
        fill(23, "Buy to Close", short, 1, 1.0, f"{DAY}T18:00:00Z"),
        fill(23, "Sell to Open", occ(NEAR, "C", 104), 1, 1.5, f"{DAY}T18:00:00Z"),
    ]
    legs = [*legs[:2], held(short, -1, 2.0, 2.0), held(occ(NEAR, "C", 104), -1, 1.5, 1.5)]
    for trade in judged(snap(rows, legs)):
        (ticket,) = trade["exit_tickets"]
        assert len(ticket["legs"]) == len(trade["legs"])


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MANAGE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cli._stream_request, "register", lambda result: None)
    return tmp_path


def evaluated(home, snapshot, rules=None):
    source = home / "incoming.json"
    source.write_text(json.dumps(snapshot), encoding="utf-8")
    path = home / "rules.json"
    path.write_text(json.dumps(rules or {}), encoding="utf-8")
    cli.cmd_evaluate(SimpleNamespace(snapshot=str(source), rules=str(path)))
    return json.loads((home / f"eval-{DAY}.json").read_text(encoding="utf-8"))["accounts"][0]["trades"]


TIGHT = {"credit": {"stop": {"loss_multiple_of_credit": 0.5}}, "debit": {"stop": {"loss_fraction": 0.25}}}


def test_a_saved_plan_outlives_a_changed_rule(home):
    snapshot = snap(*put_spread())
    (first,) = evaluated(home, snapshot)
    assert first["exit_tickets"][0]["source"] == "evaluation"  # its plan is saved by this very run
    (later,) = evaluated(home, snapshot, TIGHT)
    (ticket,) = later["exit_tickets"]
    assert ticket["source"] == "entry_plan"
    assert ticket["stop"] == first["exit_tickets"][0]["stop"]
    assert later["exit_levels"]["stop"]["net_price"] != ticket["stop"]["net_price"]


def test_each_of_two_joined_orders_uses_its_own_saved_plan(home):
    snapshot = snap(*diagonals())
    (first,) = evaluated(home, snapshot)
    (later,) = evaluated(home, snapshot, TIGHT)
    assert [t["source"] for t in later["exit_tickets"]] == ["entry_plan", "entry_plan"]
    assert [t["stop"] for t in later["exit_tickets"]] == [t["stop"] for t in first["exit_tickets"]]


def test_a_rerun_draws_up_the_same_tickets(home):
    snapshot = snap(*put_spread())
    evaluated(home, snapshot)
    (before,) = evaluated(home, snapshot)
    (home / "entry-plans.json").unlink()  # a re-run reads what its snapshot carried, not today's store
    cli.cmd_reevaluate(SimpleNamespace(session=DAY, rules=str(home / "rules.json")))
    (after,) = json.loads((home / f"eval-{DAY}.json").read_text(encoding="utf-8"))["accounts"][0]["trades"]
    assert after["exit_tickets"] == before["exit_tickets"]


def test_a_plan_a_loop_later_claimed_is_not_carried(tmp_path):
    path = tmp_path / "entry-plans.json"
    snapshot = snap(*put_spread())
    entryplan.record(snapshot, ev.evaluate(snapshot, RULES, []), RULES, path)
    assert list(entryplan.carried(path)) == [f"hand:{KEY}:11"]
    store = json.loads(path.read_text(encoding="utf-8"))
    store["records"][f"hand:{KEY}:11"]["claimed"] = {"loop": "meic", "session": DAY}
    path.write_text(json.dumps(store), encoding="utf-8")
    assert entryplan.carried(path) == {}
    path.write_text("{", encoding="utf-8")
    assert entryplan.carried(path) == {}


def refused(snapshot):
    (ticket,) = tickets(snapshot)
    assert not ticket["eligible"] and ticket["legs"] == []
    assert ticket["take_profit"] is None and ticket["stop"] is None
    return "; ".join(ticket["reasons"])


LOOP = {"meic": {"error": None, "positions": [{"key": "7", "orders": [{"order_id": "11", "role": "entry"}]}]}}


def test_a_loops_trade_is_never_eligible():
    assert "held by a trading loop (meic)" in refused(snap(*put_spread(), ledger=LOOP))


def test_a_loops_trade_with_no_chain_is_still_found_by_its_contracts():
    """A history that does not replay to what is held leaves no order list to ask."""
    rows, legs = put_spread()
    legs = [{**x, "quantity": 2 * x["quantity"], "value": 2 * x["value"]} for x in legs]
    snapshot = snap(rows, legs, ledger=LOOP)
    (trade,) = judged(snapshot)
    assert trade["basis"] == "open_legs"
    assert "held by a trading loop" in refused(snapshot)


def test_an_unreadable_ledger_makes_nothing_eligible():
    broken = {"meic": {"error": "locked", "positions": []}}
    assert "cannot tell a loop's position" in refused(snap(*put_spread(), ledger=broken))
    snapshot = snap(*put_spread())
    del snapshot["live_ledger_positions"]
    assert "no copy of the loops' ledgers" in refused(snapshot)
    snapshot = {**snap(*put_spread()), "live_ledger_positions_error": "cannot be listed"}
    assert "cannot be listed" in refused(snapshot)


def test_an_unread_history_makes_nothing_eligible():
    snapshot = {**snap(*put_spread()), "account_transactions_error": "timed out"}
    assert "history could not be read" in refused(snapshot)


def test_shares_and_an_unpriced_leg_are_not_eligible():
    rows = [fill(41, "Buy to Open", "XYZ", 100, 100.0)]
    assert "it holds shares" in refused(snap(rows, [held("XYZ", 100, 100.0, 100.0)]))
    rows, legs = put_spread()
    legs[0] = {**legs[0], "priced": False, "mid": None, "value": None, "open_pl": None}
    assert "a leg has no price" in refused(snap(rows, legs))


def test_a_line_no_rule_prices_is_null_and_the_other_stands():
    (trade,) = judged(snap(*put_spread()))
    stop = trade["exit_levels"].pop("stop")
    snapshot = snap(*put_spread())
    result = ev.evaluate(snapshot, RULES, [])
    result["accounts"][0]["trades"][0]["exit_levels"].pop("stop")
    exitticket.attach(snapshot, result, RULES)
    (ticket,) = result["accounts"][0]["trades"][0]["exit_tickets"]
    assert stop and ticket["stop"] is None and ticket["missing"]["stop"]
    assert ticket["take_profit"] and ticket["eligible"]


def test_a_failure_leaves_the_evaluation_whole(home, monkeypatch):
    def broken(*a):
        raise RuntimeError("no")

    monkeypatch.setattr(exitticket, "_refused", broken)
    (trade,) = evaluated(home, snap(*put_spread()))
    assert trade["exit_tickets"] == [] and trade["recommendation"]["action"]
    doc = json.loads((home / f"eval-{DAY}.json").read_text(encoding="utf-8"))
    assert doc["exit_tickets_error"] == "RuntimeError: no"


def test_attaching_changes_nothing_else():
    snapshot = snap(*diagonals())
    result = ev.evaluate(snapshot, RULES, [])
    before = copy.deepcopy(result)
    exitticket.attach(snapshot, result, RULES)
    for trade in (t for a in result["accounts"] for t in a["trades"]):
        del trade["exit_tickets"]
    assert result == before and FILLED


def test_the_ticket_reaches_no_broker_network_or_order():
    tree = ast.parse(Path(exitticket.__file__).read_text(encoding="utf-8"))
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert names == {"__future__", "math", "functools", "typing", "cherrypick.manage"}


def test_orders_are_split_only_when_they_add_up_to_what_is_held():
    rows, legs = diagonals()
    by_order = entryplan._order_rows(rows)
    trade = {"trade_ident": {"orders": ["21", "22"]}, "basis": "order_chain"}
    now = {" ".join(x["symbol"].split()): x["quantity"] for x in legs}
    assert exitticket._split(trade, now, by_order)
    fewer = {symbol: quantity + 1 if quantity < 0 else quantity for symbol, quantity in now.items()}
    assert exitticket._split(trade, fewer, by_order) is None


def test_an_order_that_closed_anything_opened_no_trade_of_its_own():
    roll = [
        fill(23, "Buy to Close", occ(NEAR, "C", 103), 1, 1.0),
        fill(23, "Sell to Open", occ(NEAR, "C", 104), 1, 1.5),
    ]
    assert exitticket._own_legs(roll) is None
    assert exitticket._own_legs(put_spread()[0])


def test_a_snapshot_that_carries_its_plans_keeps_them(home):
    snapshot = snap(*put_spread())
    evaluated(home, snapshot)
    (trade,) = evaluated(home, {**snapshot, "entry_plan_lines": {}})
    assert trade["exit_tickets"][0]["source"] == "evaluation"


def test_a_rolled_trades_line_never_has_the_side_closing_it_cannot_have():
    """Rolling at a cost can turn a short put into a debit trade, whose levels are prices it is sold at. A
    short put is only ever bought back."""
    first, second = occ(NEAR, "P", 95), occ(NEAR, "P", 92)
    rows = [
        fill(11, "Sell to Open", first, 1, 2.0, "2027-02-26T17:00:00Z"),
        fill(12, "Buy to Close", first, 1, 5.0),
        fill(12, "Sell to Open", second, 1, 2.5),
    ]
    (trade,) = judged(snap(rows, [held(second, -1, 2.5, 2.4)]))
    assert trade["kind"] == "debit" and trade["exit_levels"]["stop"]["net_side"] == "cr"
    (ticket,) = trade["exit_tickets"]
    assert ticket["take_profit"] is None and ticket["stop"] is None and not ticket["eligible"]
    assert "money already taken or paid" in ticket["missing"]["stop"]


def test_orders_are_not_split_when_one_ticket_would_bare_the_others_short():
    near, a, b = occ(NEAR, "C", 103), occ(FAR, "C", 98), occ(FAR, "C", 100)
    rows = [
        fill(21, "Buy to Open", a, 1, 6.0),
        fill(21, "Sell to Open", near, 2, 2.0),
        fill(22, "Buy to Open", b, 2, 5.0),
        fill(22, "Sell to Open", near, 1, 2.0),
    ]
    (trade,) = judged(snap(rows, [held(a, 1, 6.0, 6.0), held(b, 2, 5.0, 5.0), held(near, -3, 2.0, 2.0)]))
    (ticket,) = trade["exit_tickets"]
    assert {x["quantity"] for x in ticket["legs"]} == {1, 2, 3}


def test_the_ladders_shares_cover_no_short_of_yours():
    short, long = occ(NEAR, "C", 105), occ(NEAR, "C", 110)
    rows = [fill(11, "Sell to Open", short, 1, 2.0), fill(12, "Buy to Open", long, 1, 1.0)]
    legs = [held(short, -1, 2.0, 2.0), held(long, 1, 1.0, 1.0), held("XYZ", 100, 100.0, 100.0)]
    snapshot = snap(rows, legs)
    result = ev.evaluate(snapshot, RULES, [])
    account = result["accounts"][0]
    for trade in account["trades"]:
        if not trade["legs"][0]["right"]:
            trade["ladder"] = {"shares": 100}
    exitticket.attach(snapshot, result, RULES)
    (sold,) = [t for t in account["trades"] if t["legs"][0]["symbol"] == long]
    assert "uncovered" in sold["exit_tickets"][0]["reasons"][0]


def test_a_far_hedge_does_not_stand_in_for_a_spreads_long():
    """Short the 100 put, long the 95 in another order and the 50 in a third: selling the 95 would take
    the most it can lose from 5 points to 50, selling the 50 would not."""
    strikes = {100: -1, 95: 1, 50: 1}
    rows, legs = [], []
    for oid, (strike, quantity) in enumerate(strikes.items(), 11):
        symbol = occ(NEAR, "P", strike)
        rows.append(fill(oid, "Buy to Open" if quantity > 0 else "Sell to Open", symbol, 1, 2.0))
        legs.append(held(symbol, quantity, 2.0, 2.0))
    found = {t["legs"][0]["strike"]: t["exit_tickets"][0] for t in judged(snap(rows, legs))}
    assert not found[95]["eligible"] and "lose more" in found[95]["reasons"][0]
    assert found[50]["eligible"] and found[100]["eligible"]


def test_a_put_marked_for_the_wheel_since_has_no_stop(home):
    symbol = occ(NEAR, "P", 95)
    snapshot = snap([fill(11, "Sell to Open", symbol, 1, 2.0)], [held(symbol, -1, 2.0, 1.9)])
    evaluated(home, snapshot)
    (before,) = evaluated(home, snapshot)
    assert before["exit_tickets"][0]["source"] == "entry_plan" and before["exit_tickets"][0]["stop"]
    (after,) = evaluated(home, snapshot, {"positions": {"XYZ": {"intent": "wheel"}}})
    assert after["wheel_put"]
    (ticket,) = after["exit_tickets"]
    assert ticket["stop"] is None and ticket["take_profit"] and ticket["missing"]["stop"]


def test_a_split_ticket_with_no_saved_plan_is_judged_today():
    """Its lines are the review's own for that order alone, on the session's date."""
    rows, legs = diagonals()
    rows = [{**r, "executed_at": "2027-02-10T17:00:00Z"} for r in rows]
    (trade,) = judged(snap(rows, legs))
    alone = snap(rows[:2], [legs[0], held(occ(NEAR, "C", 103), -1, 2.0, 2.0)])
    (single,) = judged(alone)
    first = next(t for t in trade["exit_tickets"] if t["orders"] == ["21"])
    assert first["source"] == "evaluation"
    for line in exitticket.LINES:
        assert first[line] == {k: single["exit_levels"][line][k] for k in ("net_price", "net_side")}


def test_a_saved_plan_for_other_quantities_is_not_used(home):
    snapshot = snap(*diagonals())
    evaluated(home, snapshot)
    path = home / "entry-plans.json"
    store = json.loads(path.read_text(encoding="utf-8"))
    for leg in store["records"][f"hand:{KEY}:21"]["order"]["legs"]:
        leg["quantity"] = 2
    path.write_text(json.dumps(store), encoding="utf-8")
    (trade,) = evaluated(home, snapshot)
    assert [t["source"] for t in trade["exit_tickets"]] == ["evaluation", "entry_plan"]


def test_the_ticket_says_when_its_plan_was_made(home):
    snapshot = snap(*put_spread(), taken=f"{DAY}T15:00:00-0500")  # hours after the fill
    assert evaluated(home, snapshot)[0]["exit_tickets"][0]["plan_timing"] is None
    assert evaluated(home, snapshot)[0]["exit_tickets"][0]["plan_timing"] == "late"


def test_a_contract_a_loop_also_traded_is_not_yours_alone():
    """First in, first out cannot say whose contract is left, so the trade is refused."""
    rows, legs = put_spread()
    loops = [{**r, "order_id": 77, "id": f"77-{r['id']}"} for r in rows]
    legs = [
        {**x, "quantity": 2 * x["quantity"], "value": 2 * x["value"], "open_pl": 2 * x["open_pl"]}
        for x in legs
    ]
    ledger = {
        "meic": {"error": None, "positions": [{"key": "7", "orders": [{"order_id": "77", "role": "entry"}]}]}
    }
    for trade in judged(snap(rows + loops, legs, ledger=ledger)):
        assert not any(t["eligible"] for t in trade["exit_tickets"])


def test_a_trades_own_long_is_no_cover_for_another_trades_short():
    """A 95/90 spread beside a naked 92 put: the 90 covers the 95, and was never cover for the 92."""
    rows, legs = put_spread()
    naked = occ(NEAR, "P", 92)
    rows.append(fill(12, "Sell to Open", naked, 1, 2.0))
    found = judged(snap(rows, [*legs, held(naked, -1, 2.0, 2.0)]))
    assert len(found) == 2 and all(t["exit_tickets"][0]["eligible"] for t in found)


def test_a_short_its_own_trade_covers_needs_no_other_long():
    """A 95/90 spread beside a 92 put bought on its own: selling the 92 leaves the spread as it was sold."""
    rows, legs = put_spread()
    alone = occ(NEAR, "P", 92)
    rows.append(fill(12, "Buy to Open", alone, 1, 2.0))
    found = judged(snap(rows, [*legs, held(alone, 1, 2.0, 2.0)]))
    assert len(found) == 2 and all(t["exit_tickets"][0]["eligible"] for t in found)


def test_the_brokers_share_rows_carry_no_option_fields():
    rows, legs = put_spread()
    shares = {
        k: v for k, v in held("XYZ", 100, 100.0, 100.0).items() if k not in ("right", "strike", "expiration")
    }
    found = [t for t in judged(snap(rows, [*legs, shares])) if t["legs"][0]["right"]]
    assert found and found[0]["exit_tickets"][0]["eligible"]


def test_a_same_day_spread_left_out_of_the_review_covers_itself():
    short, wing, yours = occ(NEAR, "C", 110), occ(NEAR, "C", 115), occ(FAR, "C", 108)
    rows = [
        fill(11, "Sell to Open", short, 1, 2.0),
        fill(11, "Buy to Open", wing, 1, 1.0),
        fill(12, "Buy to Open", yours, 1, 3.0),
    ]
    snapshot = snap(rows, [held(short, -1, 2.0, 2.0), held(wing, 1, 1.0, 1.0), held(yours, 1, 3.0, 3.0)])
    result = ev.evaluate(snapshot, RULES, [])
    account = result["accounts"][0]
    account["trades"] = [t for t in account["trades"] if t["legs"][0]["symbol"] == yours]
    exitticket.attach(snapshot, result, RULES)
    assert account["trades"][0]["exit_tickets"][0]["eligible"]


def test_another_accounts_failed_history_does_not_price_this_ones_order():
    """The top-level history fields are the default account's, its error among them."""
    short, a, b = occ(NEAR, "C", 103), occ(FAR, "C", 98), occ(FAR, "C", 100)
    rows = [
        fill(21, "Buy to Open", a, 1, 6.0),
        fill(21, "Sell to Open", short, 1, 3.0),
        fill(22, "Buy to Open", b, 1, 5.0),
        fill(22, "Sell to Open", short, 1, 1.0),
    ]
    snapshot = snap(rows, [held(a, 1, 6.0, 6.0), held(b, 1, 5.0, 5.0), held(short, -2, 2.0, 2.0)])
    (own,) = snapshot["positions"]["accounts"]
    own["role"] = "managed"
    other = {**own, "account": "****0002", "account_key": "other", "underlyings": []}
    own["designated"] = False
    snapshot["positions"]["accounts"] = [other, own]
    fields = ("transactions", "account_transactions", "working_orders")
    snapshot["accounts_history"] = {KEY: {**{k: snapshot[k] for k in fields}, "transactions_error": None}}
    snapshot |= {"history_account": "other", "transactions": {}, "transactions_error": "HTTP 502"}
    result = ev.evaluate(snapshot, RULES, [])
    exitticket.attach(snapshot, result, RULES)
    (trade,) = result["accounts"][1]["trades"]
    stops = {t["orders"][0]: t["stop"]["net_price"] for t in trade["exit_tickets"]}
    assert stops == {"21": pytest.approx(1.5), "22": pytest.approx(2.0)}
