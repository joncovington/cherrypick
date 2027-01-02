"""The closing order that would take each held trade off at its take profit or its stop, as a person would
enter it: the contracts, how many, and both net prices.

**It works out no level.** A trade that is the whole of one hand order with a saved plan (`entryplan.py`)
takes that plan's lines; any other takes the evaluation's own `exit_levels`. `source` says which.

**A ticket closes what was opened together.** Two orders the evaluation judges as one trade because they
share a contract (two diagonals on one short strike) get a ticket each, closing their own share of it. That
holds only while every order of the trade opened legs on both sides and has closed nothing: split a trade
legged in one side at a time and closing the long would leave a naked short.

**What it must not close is refused, with why.** Shares, a leg with no price, and anything a loop's ledger
holds are not eligible, nor is a ticket that would sell a long covering a short outside it (a spread entered
one side at a time is two trades here). An account whose history could not be read has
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
from cherrypick.manage import traderecord as _traderecord

MULTIPLIER = 100
LINES = ("take_profit", "stop")


def _priced(close_value: float, units: int) -> dict[str, Any]:
    """A whole position's close value as the net price of one unit: cr is received, db is paid."""
    return {
        "net_price": abs(close_value) / MULTIPLIER / units,
        "net_side": "cr" if close_value >= 0 else "db",
    }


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
) -> dict[str, Any]:
    """`legs` is what is held, signed; `levels` the lines, each with the value the position closes at."""
    units = reduce(math.gcd, [int(abs(q)) for q in legs.values()]) or 1
    out: dict[str, Any] = {
        "id": ticket_id,
        "orders": orders,
        "source": source,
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
        out[name] = None if value is None or refused else _priced(float(value), units)
        if out[name] is None and not refused:
            out["missing"][name] = missing.get(name) or "no rule sets a price for this line"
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
    orders = [str(o) for o in (trade.get("trade_ident") or {}).get("orders") or []]
    if not orders:
        # No order chain to ask, so any order that ever traded one of its contracts is asked instead.
        held = {_evaluate._leg_symbol(leg) for leg in trade["legs"]}
        orders = [
            oid for oid, fills in rows.items() if held & {" ".join(str(r["symbol"]).split()) for r in fills}
        ]
    loops = sorted({ledger[o][0] for o in orders if o in ledger})
    if loops:
        out.append(f"held by a trading loop ({', '.join(loops)})")
    return out


def _uncovered(legs: list[dict[str, Any]]) -> float:
    """Short options on one name that no long of the same right, expiring then or later, and no shares
    cover. Strikes are left out: any such long bounds the short's loss."""
    spare = {"P": 0.0, "C": sum(x["quantity"] for x in legs if not x["right"]) // MULTIPLIER}
    bare = 0.0
    # Latest expiry first, so a long is counted before any short it can outlast; longs before shorts.
    options = [x for x in legs if x["right"]]
    for x in sorted(options, key=lambda x: (x["expiration"], x["quantity"] > 0), reverse=True):
        if x["quantity"] > 0:
            spare[x["right"]] += x["quantity"]
        else:
            covered = min(max(spare[x["right"]], 0.0), -x["quantity"])
            spare[x["right"]] -= covered
            bare += -x["quantity"] - covered
    return bare


def _bares_a_short(on_name: list[dict[str, Any]], closing: dict[str, float]) -> bool:
    """Whether closing these legs would leave more shorts uncovered on the name than there are now."""
    left = []
    for leg in on_name:
        quantity = leg["quantity"] - closing.get(_evaluate._leg_symbol(leg), 0.0)
        left.append({**leg, "quantity": quantity})
    return _uncovered(left) > _uncovered(on_name)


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
    records: dict[str, dict[str, Any]] | None = None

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
            on_name = [
                leg
                for u in (held_in.get(key) or {}).get("underlyings") or []
                if u["underlying"] == trade["underlying"]
                for leg in u["legs"]
            ]
            if not refused and _bares_a_short(on_name, held):
                refused.append("closing it would leave a short in another trade uncovered")
            own = None if refused else _split(trade, held, rows)
            tickets = []
            for oid, legs in (own or {}).items():
                saved = plans.get(f"hand:{key}:{oid}")
                if saved is None:
                    if records is None:
                        built = _traderecord.from_snapshot(snapshot)
                        records = {r["id"]: r for b in built["accounts"].values() for r in b["records"]}
                    plan = _entryplan._build(
                        records[f"hand:{key}:{oid}"],
                        rows[oid],
                        snapshot,
                        held_in.get(key),
                        account,
                        rules,
                        "",
                    )["plan"]
                tickets.append(
                    _ticket(
                        f"{trade['trade_id']}/{oid}",
                        [oid],
                        legs,
                        "entry_plan" if saved else "evaluation",
                        saved or plan,
                        (saved or plan)["missing"],
                        [],
                        trade["kind"],
                    )
                )
            if not tickets:
                orders = [str(o) for o in (trade.get("trade_ident") or {}).get("orders") or []]
                saved = plans.get(f"hand:{key}:{orders[0]}") if len(orders) == 1 else None
                if saved and (trade["basis"] != "order_chain" or saved["legs"] != held):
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
                    )
                ]
            trade["exit_tickets"] = tickets
