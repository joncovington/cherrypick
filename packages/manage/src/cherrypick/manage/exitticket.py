"""The closing order that would take each held trade off at its take profit or its stop, as a person would
enter it: the contracts, how many, and both net prices.

**It works out no level.** A trade that is the whole of one hand order with a saved plan (`entryplan.py`)
takes that plan's lines; any other takes the evaluation's own `exit_levels`. `source` says which. A line the
position can never close at is dropped: on a rolled trade the levels count money already taken or paid, and
can name a credit for buying back a short.

**A ticket closes what was opened together.** Two orders the evaluation judges as one trade because they
share a contract (two diagonals on one short strike) get a ticket each, closing their own share of it. That
holds only while every order of the trade opened legs on both sides and has closed nothing: split a trade
legged in one side at a time and closing the long would leave a naked short. An order with no saved plan is
evaluated on its own, today, by the same evaluation.

**What it must not close is refused, with why.** Shares, a leg with no price, and anything a loop's ledger
holds are not eligible, nor is a ticket that would sell a long a short outside it relies on (a spread entered
one side at a time is two trades here), whether that leaves the short uncovered or only covered further away.
The ladder's shares cover nothing: it sells them on its own. An account whose history could not be read has
no eligible trade, and an unreadable loop ledger leaves none anywhere: a loop's position may never read as
the hand's.

Advice only: this module reads the snapshot and the evaluation and knows no broker.
"""

from __future__ import annotations

import math
from functools import reduce
from typing import Any

from cherrypick.manage import entryplan as _entryplan
from cherrypick.manage import evaluate as _evaluate
from cherrypick.manage import ladderlots as _ladder
from cherrypick.manage import traderecord as _traderecord

MULTIPLIER = 100
LINES = ("take_profit", "stop")
UNREACHABLE = (
    "the position can never close at this level: it counts money already taken or paid on the trade, or more "
    "than the position can be worth"
)


def _priced(close_value: float, units: int) -> dict[str, Any]:
    """A whole position's close value as the net price of one unit: cr is received, db is paid."""
    return {
        "net_price": abs(close_value) / MULTIPLIER / units,
        "net_side": "cr" if close_value >= 0 else "db",
    }


def _reachable(close_value: float, legs: dict[str, float], facts: dict[str, dict[str, Any]]) -> bool:
    """Whether the position could be worth this. Its payoff with every leg at one expiry bounds it from below
    when the longs outlast the shorts, and from above when the shorts outlast the longs."""
    sides = [(facts[symbol], quantity) for symbol, quantity in legs.items()]
    long = [str(leg["expiration"]) for leg, q in sides if q > 0]
    short = [str(leg["expiration"]) for leg, q in sides if q < 0]

    def worth(price: float) -> float:
        return sum(
            q * max((price - leg["strike"]) if leg["right"] == "C" else (leg["strike"] - price), 0.0)
            for leg, q in sides
        )

    strikes = [leg["strike"] for leg, _ in sides]
    values = [worth(price) for price in (0.0, *strikes)]
    calls = sum(q for leg, q in sides if leg["right"] == "C")
    low = -math.inf if calls < 0 or (long and short and min(long) < max(short)) else min(values)
    high = math.inf if calls > 0 or (long and short and min(short) < max(long)) else max(values)
    return low - 1e-6 <= close_value / MULTIPLIER <= high + 1e-6


def _time_exit(level: dict[str, Any] | None, kind: str | None) -> dict[str, Any] | None:
    """The day it comes off and the rule that says so: words beside the order, never part of it."""
    clock = kind if kind in ("credit", "debit") else "directional"
    return {"date": level["date"], "rule": level.get("rule") or f"{clock}.time_exit"} if level else None


def _ticket(
    ticket_id: str,
    orders: list[str],
    legs: dict[str, float],
    source: str,
    levels: dict[str, Any],
    missing: dict[str, str],
    refused: list[str],
    kind: str | None,
    facts: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """`legs` is what is held, signed; `levels` the lines, each with the value the position closes at;
    `facts` the evaluated leg behind each contract."""
    units = reduce(math.gcd, [int(abs(q)) for q in legs.values()]) or 1
    out: dict[str, Any] = {
        "id": ticket_id,
        "orders": orders,
        "source": source,
        "plan_timing": levels.get("timing") if source == "entry_plan" else None,
        "legs": [
            {
                "symbol": symbol,
                "action": "Buy to Close" if quantity < 0 else "Sell to Close",
                "quantity": int(abs(quantity)),
            }
            for symbol, quantity in (legs.items() if not refused else ())
        ],
        "units": units,
        "missing": {},
        "time_exit": _time_exit(levels.get("time_exit"), kind),
    }
    for name in LINES:
        value = (levels.get(name) or {}).get("close_value")
        out[name] = None
        if refused:
            continue
        if value is None:
            out["missing"][name] = missing.get(name) or "no rule sets a price for this line"
        elif not _reachable(float(value), legs, facts):
            out["missing"][name] = UNREACHABLE
        else:
            out[name] = _priced(float(value), units)
    reasons = refused or ([] if out["take_profit"] or out["stop"] else ["no exit line has a price"])
    return {**out, "eligible": not reasons, "reasons": reasons}


def _refused(
    trade: dict[str, Any],
    account: dict[str, Any],
    view: dict[str, Any],
    rows: dict[str, list[dict[str, Any]]],
    ledger: dict[str, Any],
    ledger_errors: list[str],
) -> list[str]:
    """Why no order may be drawn up for this trade; empty when one may."""
    out = []
    if any(not leg["right"] for leg in trade["legs"]):
        out.append("it holds shares")
    if any(not leg["priced"] for leg in trade["legs"]):
        out.append("a leg has no price")
    if ledger_errors:
        out.append(f"cannot tell a loop's position from yours: {'; '.join(ledger_errors)}")
    if account.get("error") or view.get("account_transactions_error") or "account_transactions" not in view:
        out.append("this account's trade history could not be read")
    # Every order that ever traded one of its contracts is asked, not the trade's own alone: after a loop and
    # a person both bought one, first in first out cannot say whose is left.
    held = {_evaluate._leg_symbol(leg) for leg in trade["legs"]}
    orders = [str(o) for o in (trade.get("trade_ident") or {}).get("orders") or []]
    orders += [
        oid for oid, fills in rows.items() if held & {" ".join(str(r["symbol"]).split()) for r in fills}
    ]
    loops = sorted({ledger[o][0] for o in orders if o in ledger})
    if loops:
        out.append(f"held by a trading loop ({', '.join(loops)})")
    return out


def _gap(short: dict[str, Any], long: dict[str, Any]) -> float:
    """How far past the short's strike the long starts to cover it; infinite when it never does."""
    if long["right"] != short["right"] or long["expiration"] < short["expiration"]:
        return math.inf
    away = short["strike"] - long["strike"]
    return max(away if short["right"] == "P" else -away, 0.0)


def _contracts(legs: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(shorts, longs), one entry a contract. A hundred shares cover a call as one held at any strike."""
    shorts, longs = [], []
    for leg in legs:
        if leg["right"]:
            one = {"right": leg["right"], "strike": leg["strike"], "expiration": str(leg["expiration"])}
            (longs if leg["quantity"] > 0 else shorts).extend([one] * int(abs(leg["quantity"])))
        else:
            one = {"right": "C", "strike": -math.inf, "expiration": "9999-12-31"}
            longs.extend([one] * max(int(leg["quantity"] // MULTIPLIER), 0))
    return shorts, longs


def _cover(
    shorts: list[dict[str, Any]], longs: list[dict[str, Any]]
) -> tuple[list[tuple[dict[str, Any], float]], list[dict[str, Any]]]:
    """([each short, its gap to the long that covers it], the longs left over). The latest short picks
    first, since the fewest longs outlast it, and takes the nearest."""
    spare, out = list(longs), []
    for short in sorted(shorts, key=lambda x: x["expiration"], reverse=True):
        best = min(spare, key=lambda x: (_gap(short, x), x["expiration"]), default=None)
        gap = _gap(short, best) if best else math.inf
        if gap < math.inf:
            spare.remove(best)
        out.append((short, gap))
    return out, spare


def _relied_on(closing: list[dict[str, Any]], others: list[list[dict[str, Any]]]) -> str | None:
    """Why closing these legs would hurt a short in `others` (the legs of each other trade), or None. A
    trade's own longs cover its own shorts first; only what is left over reaches another trade's."""
    spare = _cover(*_contracts(closing))[1]
    needy, pool = [], []
    for legs in others:
        covered, left = _cover(*_contracts(legs))
        needy += [short for short, gap in covered if gap == math.inf]
        pool += left
    worse = [
        gap
        for short, gap in _cover(needy, pool)[0]
        if min((_gap(short, long) for long in spare), default=math.inf) < gap
    ]
    if math.inf in worse:
        return "closing it would leave a short in another trade uncovered"
    return "closing it would let a short in another trade lose more" if worse else None


def _own_legs(rows: list[dict[str, Any]]) -> dict[str, float] | None:
    """What one order opened, signed by contract; None when it closed anything or opened one side only."""
    legs: dict[str, float] = {}
    for r in rows:
        if not str(r.get("action") or "").endswith("to Open"):
            return None
        symbol = " ".join(str(r["symbol"]).split())
        quantity = abs(float(r["quantity"]))
        legs[symbol] = legs.get(symbol, 0.0) + (
            -quantity if str(r["action"]).startswith("Sell") else quantity
        )
    return legs if any(q < 0 for q in legs.values()) and any(q > 0 for q in legs.values()) else None


def _split(
    trade: dict[str, Any], held: dict[str, float], rows: dict[str, list[dict[str, Any]]]
) -> dict[str, dict[str, float]] | None:
    """{order: its own legs} when the trade is several whole orders, nothing closed; else None."""
    orders = [str(o) for o in (trade.get("trade_ident") or {}).get("orders") or []]
    if trade["basis"] != "order_chain" or len(orders) < 2 or any(o not in rows for o in orders):
        return None
    own = {o: _own_legs(rows[o]) for o in orders}
    if any(legs is None for legs in own.values()):
        return None
    total: dict[str, float] = {}
    for legs in own.values():
        for symbol, quantity in legs.items():
            total[symbol] = total.get(symbol, 0.0) + quantity
    return own if total == held else None


def _levels_alone(
    snapshot: dict[str, Any],
    view: dict[str, Any],
    account: dict[str, Any],
    name: str,
    order: str,
    legs: dict[str, float],
    rules: dict[str, Any],
) -> dict[str, Any]:
    """The exit levels today's evaluation gives one order's legs when they are all the account holds."""
    held = {_evaluate._leg_symbol(x): x for u in account["underlyings"] for x in u["legs"]}
    own = [_ladder._part(held[symbol], quantity) for symbol, quantity in legs.items()]
    fills = [r for r in (view.get("transactions") or {}).get(name) or [] if str(r.get("order_id")) == order]
    only = {**account, "underlyings": [{"underlying": name, "legs": own}]}
    alone = {
        **snapshot,
        "positions": {**snapshot["positions"], "accounts": [only]},
        "transactions": {name: fills},
        "transactions_error": view.get("transactions_error"),
        "account_transactions": fills,
        "history_account": account["account_key"],
        "ladder_lots": None,
    }
    trades = _evaluate.evaluate(alone, rules, [])["accounts"][0]["trades"]
    return (trades[0]["exit_levels"] or {}) if len(trades) == 1 else {}


def attach(snapshot: dict[str, Any], result: dict[str, Any], rules: dict[str, Any]) -> None:
    """Put `exit_tickets` on every trade of the evaluation. The saved plans are the ones the snapshot
    carries (`entry_plan_lines`), so the same snapshot read again gives the same tickets."""
    plans = snapshot.get("entry_plan_lines") or {}
    copy = snapshot.get("live_ledger_positions")
    ledger = _traderecord._ledger_index(copy)
    errors = [b["error"] for b in (copy or {}).values() if b.get("error")]
    if snapshot.get("live_ledger_positions_error"):
        errors.append(snapshot["live_ledger_positions_error"])
    elif copy is None:
        errors.append("the snapshot has no copy of the loops' ledgers")
    held_in = {a.get("account_key"): a for a in (snapshot.get("positions") or {}).get("accounts") or []}

    for account in result["accounts"]:
        key = account["account_key"]
        view = _entryplan._history(snapshot, key)
        rows = _entryplan._order_rows(view.get("account_transactions") or [])
        for trade in account["trades"]:
            refused = (
                ["it is the ladder's"]
                if trade.get("ladder")
                else _refused(trade, account, view, rows, ledger, errors)
            )
            held = {_evaluate._leg_symbol(leg): leg["quantity"] for leg in trade["legs"]}
            facts = {_evaluate._leg_symbol(leg): leg for leg in trade["legs"]}
            others = [
                [x for x in t["legs"] if x["right"] or not snapshot.get("ladder_lots_error")]
                for t in account["trades"]
                if t is not trade and t["underlying"] == trade["underlying"] and not t.get("ladder")
            ]
            # Legs the ruleset leaves out of the review are still held, and may still need their cover: one
            # group, since a same-day spread's own wing is what covers it.
            seen = {_evaluate._leg_symbol(x) for t in account["trades"] for x in t["legs"]}
            left_out = [
                x
                for u in (held_in.get(key) or {}).get("underlyings") or []
                if u["underlying"] == trade["underlying"]
                for x in u["legs"]
                if x.get("right") and _evaluate._leg_symbol(x) not in seen
            ]
            others.append(left_out)
            if not refused and (why := _relied_on(trade["legs"], others)):
                refused.append(why)
            own = None if refused else _split(trade, held, rows)
            if own:
                apart = {
                    oid: [{**facts[symbol], "quantity": q} for symbol, q in legs.items()]
                    for oid, legs in own.items()
                }
                if any(
                    _relied_on(legs, [*others, *(x for o, x in apart.items() if o != oid)])
                    for oid, legs in apart.items()
                ):
                    own = None
            tickets = []
            for oid, legs in (own or {}).items():
                saved = plans.get(f"hand:{key}:{oid}")
                if saved and saved["legs"] != legs:
                    saved = None
                levels = saved or _levels_alone(
                    snapshot, view, held_in[key], trade["underlying"], oid, legs, rules
                )
                tickets.append(
                    _ticket(
                        f"{trade['trade_id']}/{oid}",
                        [oid],
                        legs,
                        "entry_plan" if saved else "evaluation",
                        levels,
                        saved["missing"] if saved else {},
                        [],
                        trade["kind"],
                        facts,
                    )
                )
            if not tickets:
                orders = [str(o) for o in (trade.get("trade_ident") or {}).get("orders") or []]
                saved = plans.get(f"hand:{key}:{orders[0]}") if len(orders) == 1 else None
                # A put since marked for the wheel (or no longer) has other lines than it was sold with.
                if saved and (
                    trade["basis"] != "order_chain"
                    or saved["legs"] != held
                    or saved["wheel_put"] != trade["wheel_put"]
                ):
                    saved = None
                tickets = [
                    _ticket(
                        str(trade["trade_id"]),
                        orders,
                        held,
                        "entry_plan" if saved else "evaluation",
                        saved or trade["exit_levels"] or {},
                        saved["missing"] if saved else {},
                        refused,
                        trade["kind"],
                        facts,
                    )
                ]
            trade["exit_tickets"] = tickets
