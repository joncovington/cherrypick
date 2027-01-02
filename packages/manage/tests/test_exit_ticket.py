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
    made = [{"right": r, "expiration": e, "quantity": float(q)} for r, e, q in legs]
    assert exitticket._uncovered(made) == exitticket._uncovered(made[::-1]) == bare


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
