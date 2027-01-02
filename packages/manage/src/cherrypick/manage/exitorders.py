"""What was done with each closing order on a trade placed by hand: when it was placed, every price it was
moved to, and how it ended. Kept so the exits can be audited, wherever the order was entered.

**One record per broker order**, from the broker's own order history (snapshot v23 `order_history`), so an
order placed, moved or cancelled in the broker's web or phone app is recorded like any other. Events are
added to a record and never written over. A loop's orders are not the hand's and are left out.

**How it ended is stated, never guessed.** The broker does not say who cancelled an order. So a cancel reads
`cancelled outside` (not by this suite) only once the things that look like one are ruled out: the order was
replaced by another, the linked order on the other side filled, or a day order's day was over.

**The trade's state beside an event is the first snapshot after it, and says how long after.** It is given
only for an event of the same session on a trade still held. It is never the quote at that moment.

Advice only: this module knows no broker, and `record` touches the one store file.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from cherrypick.core.calendar import session_close_hhmm
from cherrypick.core.jsonio import write_json_atomic

from cherrypick.manage import entryplan as _entryplan
from cherrypick.manage import traderecord as _traderecord
from cherrypick.manage.entrydelta import _when
from cherrypick.manage.premium import ET, _et_day

FIELDS = ("price", "stop_trigger", "size")
# The suite's order ids that are still a person's order: the exit ticket's and the broker tool's.
HAND_PREFIXES = ("exit.", "meic-")
# A linked order is cancelled by the broker the moment the other side fills; the two stamps sit this close.
PAIR_SECONDS = 120
# When an evening-session day order's day is over, in Eastern time; an ordinary one ends at the close.
EVENING_END = "20:00"
CANCELS = {"Cancelled", "Removed", "Partially Removed"}
ENDS = {"Filled": "filled", "Expired": "expired", "Rejected": "rejected"}


def _symbol(text: Any) -> str:
    return " ".join(str(text or "").split())


def _is_closing(order: dict[str, Any]) -> bool:
    """An option order that only closes."""
    legs = order.get("legs") or []
    return bool(legs) and all(
        str(leg.get("action") or "").endswith("to Close") and len(_symbol(leg.get("symbol"))) > 12
        for leg in legs
    )


def _is_loops(order: dict[str, Any], ledger: dict[str, Any]) -> bool:
    own = str(order.get("external_identifier") or "")
    return str(order["id"]) in ledger or bool(own and not own.startswith(HAND_PREFIXES))


def _closes(order: dict[str, Any]) -> dict[str, float]:
    """What the order would take away from the position, signed as the position is: + for a long sold."""
    out: dict[str, float] = {}
    for leg in order["legs"]:
        quantity = abs(float(leg.get("quantity") or 0))
        sign = 1 if str(leg["action"]).startswith("Sell") else -1
        out[_symbol(leg["symbol"])] = out.get(_symbol(leg["symbol"]), 0.0) + sign * quantity
    return out


def _filled(order: dict[str, Any]) -> float:
    """Contracts filled so far, over every leg."""
    return sum(
        abs(float(leg.get("quantity") or 0)) - abs(float(leg.get("remaining_quantity") or 0))
        for leg in order["legs"]
    )


def _day_over(order: dict[str, Any]) -> bool:
    """Whether a day order was still working when its day ended."""
    words = str(order.get("time_in_force") or "").split()
    ended = _when(order.get("cancelled_at") or order.get("terminal_at"))
    received = _when(order.get("received_at"))
    if "GTC" in words or "GTD" in words or ended is None or received is None:
        return False
    local = ended.astimezone(ET)
    close = EVENING_END if "Ext" in words else session_close_hhmm(local.date())
    return local.date() > received.astimezone(ET).date() or f"{local:%H:%M}" >= close


def _ended(order: dict[str, Any], linked: list[dict[str, Any]]) -> str | None:
    """How a finished order ended; None while it is working. `linked` is the other orders of its pair."""
    status = order.get("status")
    if status in ENDS:
        return ENDS[status]
    if status not in CANCELS:
        return None if order.get("terminal_at") is None else "unknown"
    if order.get("replacing_order_id"):
        return "replaced"
    at = _when(order.get("cancelled_at") or order.get("terminal_at"))
    for other in linked:
        filled = _when(other.get("terminal_at")) if other.get("status") == "Filled" else None
        if at and filled and abs((at - filled).total_seconds()) <= PAIR_SECONDS:
            return "other side filled"
    return "day over" if _day_over(order) else "cancelled outside"


def _trade_state(
    at: Any, quantities: dict[str, float], trade: dict[str, Any] | None, snapshot: dict[str, Any]
) -> dict[str, Any]:
    """The closed part of the trade priced at this snapshot's mids: the nearest reading after the event."""
    happened, taken = _when(at), _when(snapshot.get("generated_at"))
    if happened is None or taken is None or str(_et_day(at)) != str(snapshot.get("session")):
        return {"why_none": "no reading that session"}
    mids = {_symbol(leg["symbol"]): leg["mid"] for leg in (trade or {}).get("legs") or []}
    if any(mids.get(symbol) is None for symbol in quantities):
        return {"why_none": "the trade was no longer held, or had no price, at the next reading"}
    return {
        # Signed cash of closing it at mid: + is received.
        "close_value": round(sum(q * mids[s] * 100 for s, q in quantities.items()), 2),
        "pnl_gross": trade["pnl_gross"]
        if {_symbol(x["symbol"]): x["quantity"] for x in trade["legs"]} == quantities
        else None,
        "read_at": snapshot["generated_at"],
        "gap_seconds": round((taken - happened).total_seconds(), 1),
    }


def _find_trade(
    order: dict[str, Any], trades: list[dict[str, Any]], opened: list[dict[str, Any]]
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """The evaluated trade the order would close (None once it is gone), and what ties the two together:
    the trade's id, the hand order that opened it, and the prices its exit ticket planned."""
    closing = _closes(order)
    found: dict[str, Any] = {"trade_id": None, "entry": None, "planned": None, "candidates": 0}
    # A hand order that opened these contracts, before this order came in and not closed before it.
    day = str(_et_day(order.get("received_at")))
    entries = [
        r
        for r in opened
        if r["opened"] <= day
        and (r["closed"] is None or r["closed"] >= day)
        and all(r["legs"].get(s, 0.0) * q > 0 for s, q in closing.items())
    ]
    exact = [r for r in entries if set(r["legs"]) == set(closing)]
    entries = exact or entries
    found["candidates"] = len(entries)
    if len(entries) == 1:
        found["entry"] = entries[0]["id"]
    for trade in trades:
        held = {_symbol(x["symbol"]): x["quantity"] for x in trade["legs"]}
        if not all(held.get(s, 0.0) * q > 0 for s, q in closing.items()):
            continue
        found["trade_id"] = trade["trade_id"]
        for ticket in trade.get("exit_tickets") or []:
            if ticket["eligible"] and set(_closes(ticket)) == set(closing):
                found["planned"] = {k: ticket[k] for k in ("source", "take_profit", "stop")}
                if len(ticket["orders"]) == 1:
                    found["entry"] = f"hand:{order['account']}:{ticket['orders'][0]}"
                break
        return trade, found
    return None, found


def _opened(snapshot: dict[str, Any], key: str, built: dict[str, Any]) -> list[dict[str, Any]]:
    """Every hand trade of the account: its id, its days and what its opening order held."""
    rows = _entryplan._order_rows(_entryplan._history(snapshot, key).get("account_transactions") or [])
    out = []
    for rec in built["records"]:
        if rec["origin"] != "hand":
            continue
        legs: dict[str, float] = {}
        for r in rows.get(rec["id"].rsplit(":", 1)[-1]) or []:
            if str(r.get("action") or "").endswith("to Open"):
                sign = -1 if r["action"].startswith("Sell") else 1
                symbol = _symbol(r["symbol"])
                legs[symbol] = legs.get(symbol, 0.0) + sign * abs(float(r["quantity"]))
        if legs:
            out.append({"id": rec["id"], "opened": rec["opened"], "closed": rec["closed"], "legs": legs})
    return out


def _new(order: dict[str, Any], found: dict[str, Any], session: str) -> dict[str, Any]:
    own = str(order.get("external_identifier") or "")
    return {
        "id": str(order["id"]),
        "account": order["account"],
        "underlying": order.get("underlying_symbol"),
        **{k: found[k] for k in ("trade_id", "entry", "candidates", "planned")},
        "first_seen": session,
        "placed_by": "ticket" if own.startswith("exit.") else "broker tool" if own else "outside",
        "source": order.get("source"),
        "order_type": order.get("order_type"),
        "time_in_force": order.get("time_in_force"),
        "pair": order.get("complex_order_id"),
        "legs": [
            {"symbol": _symbol(x["symbol"]), "action": x["action"], "quantity": x["quantity"]}
            for x in order["legs"]
        ],
        "now": {k: order.get(k) for k in FIELDS},
        "filled": 0.0,
        "ended": None,
        "events": [],
    }


def record(snapshot: dict[str, Any], result: dict[str, Any], path: Path) -> dict[str, Any] | None:
    """Add what this snapshot's order history shows to the store; return what was added, or None when the
    snapshot carries no history. An account whose history or ledger could not be read adds nothing."""
    if "order_history" not in snapshot:
        return None
    session = str(snapshot["session"])
    out: dict[str, Any] = {"orders": 0, "events": 0, "loops": 0, "errors": {}}
    store: dict[str, Any] = {"since": session, "read_through": None, "orders": {}}
    if path.exists():
        try:
            read = json.loads(path.read_text(encoding="utf-8"))
            store = {**read, "orders": dict(read["orders"])}
        except (OSError, ValueError, KeyError, TypeError):
            return {**out, "errors": {"store": f"{path.name} cannot be read; nothing was recorded"}}
    built = _traderecord.from_snapshot(snapshot)
    ledger = _traderecord._ledger_index(snapshot.get("live_ledger_positions"))
    judged = {a["account_key"]: a for a in result["accounts"]}

    for key, block in built["accounts"].items():
        view = _entryplan._history(snapshot, key)
        error = view.get("order_history_error") or block.get("error")
        error = error or "; ".join(block.get("ledger_errors") or [])
        if not built["ledger_copy"]:
            error = "the snapshot has no copy of the loops' ledgers"
        if error or view.get("order_history") is None:
            out["errors"][f"****{str(key)[-4:]}"] = error or "no order history"
            continue
        opened = _opened(snapshot, key, block)
        orders = [{**o, "account": key} for o in view["order_history"] if _is_closing(o)]
        orders.sort(key=lambda o: (str(o.get("received_at")), int(o["id"])))
        for order in orders:
            if _is_loops(order, ledger):
                out["loops"] += 1
                continue
            rid = f"{key}:{order['id']}"
            trade, found = _find_trade(order, (judged.get(key) or {}).get("trades") or [], opened)
            have = store["orders"].get(rid)
            events: list[dict[str, Any]] = []
            quantities = _closes(order)

            def state(
                at: Any, trade: dict[str, Any] | None = trade, quantities: dict[str, float] = quantities
            ) -> dict[str, Any]:
                return _trade_state(at, quantities, trade, snapshot)

            if have is None:
                have = _new(order, found, session)
                out["orders"] += 1
                before = store["orders"].get(f"{key}:{order.get('replaces_order_id')}")
                events.append(
                    {
                        "event": "placed",
                        "at": order.get("received_at"),
                        **have["now"],
                        "replaces": str(order["replaces_order_id"])
                        if order.get("replaces_order_id")
                        else None,
                        # What it was moved from; None when that order is not on record.
                        "moved_from": before["now"] if before else None,
                        "trade": state(order.get("received_at")),
                    }
                )
            else:
                have = {**have, "events": list(have["events"])}
                now = {k: order.get(k) for k in FIELDS}
                if now != have["now"]:
                    at = order.get("updated_at")
                    events.append(
                        {"event": "changed", "at": at, **now, "moved_from": have["now"], "trade": state(at)}
                    )
                    have["now"] = now
            filled = _filled(order)
            how = _ended(
                order,
                [
                    o
                    for o in orders
                    if order.get("complex_order_id")
                    and o.get("complex_order_id") == order["complex_order_id"]
                    and o["id"] != order["id"]
                ],
            )
            if filled > have["filled"] and how != "filled":
                events.append({"event": "part filled", "at": order.get("updated_at"), "contracts": filled})
            have["filled"] = filled
            if how and have["ended"] is None:
                at = order.get("cancelled_at") or order.get("terminal_at")
                events.append({"event": how, "at": at, "trade": state(at)})
                have["ended"] = how
            if events:
                have["events"] += [{**e, "seen_at": snapshot.get("generated_at")} for e in events]
                out["events"] += len(events)
                store["orders"][rid] = have
    if not out["errors"]:
        store["read_through"] = session
    write_json_atomic(path, store)
    return out
