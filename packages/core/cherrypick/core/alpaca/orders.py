"""Between the suite's order specs and row shapes and Alpaca's. Pure: nothing here sends anything."""

from __future__ import annotations

import math
import re
from decimal import Decimal, InvalidOperation
from typing import Any

MAX_LEGS = 4
MAX_CLIENT_ID = 128  # POST /v2/orders: client_order_id "<= 128 characters"

#: The suite's time in force -> Alpaca's, and whether the order also works 04:00-09:30 and 16:00-20:00 ET.
_TIME_IN_FORCE = {
    "day": ("day", False),
    "gtc": ("gtc", False),
    "ext": ("day", True),
    "gtc ext": ("gtc", True),
}
_OPTION_INTENT = {
    "buy to open": ("buy", "buy_to_open"),
    "sell to open": ("sell", "sell_to_open"),
    "buy to close": ("buy", "buy_to_close"),
    "sell to close": ("sell", "sell_to_close"),
}
_SHARE_SIDE = {"buy to open": "buy", "sell to close": "sell"}  # no share is ever sold short
_OCC = re.compile(r"([A-Z][A-Z0-9.]{0,5}) *(\d{6}[CP]\d{8})")
#: Index roots whose underlying has another name.
_UNDERLYING = {"SPXW": "SPX", "SPXO": "SPX", "VIXW": "VIX", "NDXP": "NDX", "RUTW": "RUT"}


class SpecRefused(ValueError):
    """The spec cannot be sent to Alpaca as it stands."""


# --------------------------------------------------------------------------- spec -> order
def _whole(value: Any) -> int:
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise SpecRefused(f"quantity {value!r} is not a number") from None
    if not number.is_finite() or number <= 0 or number != number.to_integral_value():
        raise SpecRefused(f"quantity {value!r} is not a whole number above zero")
    return int(number)


def _price(value: Any) -> Decimal:
    try:
        price = abs(Decimal(str(value)))
    except InvalidOperation:
        raise SpecRefused(f"price {value!r} is not a number") from None
    if not price.is_finite() or price == 0:
        raise SpecRefused(f"price {value!r} is not a price")
    return price


def occ(symbol: str) -> str:
    """An option symbol as Alpaca writes it: the root unpadded."""
    match = _OCC.fullmatch(str(symbol).strip())
    if not match:
        raise SpecRefused(f"{symbol!r} is not an option symbol")
    return "".join(match.groups())


def payload(spec: dict) -> dict:
    """The body of `POST /v2/orders` for one of the suite's order specs (`core.broker.build_order`'s
    keys). Limit orders only: Alpaca has no stop on an order with more than one leg, and nothing here
    needs one on a single leg.

    A multi-leg limit is signed as Alpaca signs it, a credit negative and a debit positive -- the
    opposite of tastytrade."""
    order_type = str(spec.get("order_type", "Limit")).strip().lower()
    if order_type != "limit":
        raise SpecRefused(f"order type {spec.get('order_type')!r} is not sent to Alpaca")
    tif, extended = _TIME_IN_FORCE.get(str(spec.get("time_in_force", "Day")).strip().lower(), (None, False))
    if tif is None:
        raise SpecRefused(f"time in force {spec.get('time_in_force')!r} is not sent to Alpaca")
    client_id = str(spec.get("external_identifier") or "")
    if len(client_id) > MAX_CLIENT_ID:
        raise SpecRefused(f"the order's identifier is longer than {MAX_CLIENT_ID} characters")
    legs = spec.get("legs") or []
    if not 1 <= len(legs) <= MAX_LEGS:
        raise SpecRefused(f"{len(legs)} legs: an order has 1 to {MAX_LEGS}")
    if extended and (len(legs) > 1 or str(legs[0].get("instrument_type")) != "Equity"):
        raise SpecRefused("only an order for shares trades extended hours")
    price = _price(spec.get("price"))

    out: dict = {"type": "limit", "time_in_force": tif}
    if extended:
        out["extended_hours"] = True
    if client_id:
        out["client_order_id"] = client_id
    if len(legs) == 1:
        return {**out, "limit_price": f"{price:f}", **_single(legs[0])}

    effect = str(spec.get("price_effect") or "").strip().lower()
    if effect not in ("credit", "debit"):
        raise SpecRefused("an order with more than one leg must say credit or debit")
    quantities = [_whole(leg.get("quantity")) for leg in legs]
    units = math.gcd(*quantities)
    rows = []
    for leg, quantity in zip(legs, quantities, strict=True):
        side, intent = _option_side(leg)
        rows.append(
            {
                "symbol": occ(leg["symbol"]),
                "ratio_qty": str(quantity // units),
                "side": side,
                "position_intent": intent,
            }
        )
    if len({row["symbol"] for row in rows}) != len(rows):
        raise SpecRefused("the same contract is on two legs")
    return {
        **out,
        "order_class": "mleg",
        "qty": str(units),
        "limit_price": f"{-price if effect == 'credit' else price:f}",
        "legs": rows,
    }


def _option_side(leg: dict) -> tuple[str, str]:
    if str(leg.get("instrument_type")) != "Equity Option":
        raise SpecRefused(f"a {leg.get('instrument_type')!r} leg cannot be part of a multi-leg order")
    pair = _OPTION_INTENT.get(str(leg.get("action")).strip().lower())
    if pair is None:
        raise SpecRefused(f"unknown action {leg.get('action')!r}")
    return pair


def _single(leg: dict) -> dict:
    quantity = str(_whole(leg.get("quantity")))
    if str(leg.get("instrument_type")) == "Equity":
        side = _SHARE_SIDE.get(str(leg.get("action")).strip().lower())
        if side is None:
            raise SpecRefused(f"action {leg.get('action')!r} is not sent for shares")
        return {"symbol": str(leg["symbol"]).strip(), "qty": quantity, "side": side}
    side, intent = _option_side(leg)
    return {"symbol": occ(leg["symbol"]), "qty": quantity, "side": side, "position_intent": intent}


# --------------------------------------------------------------------------- order -> row
#: Alpaca's status -> the word `execution.fill_state` reads. Anything unlisted reads as working: an
#: order whose state is not understood keeps its slot rather than be taken for dead. A `replaced` order
#: is over: its replacement, which this adapter never sends, is an order of its own.
FINAL = {
    "filled": "filled",
    "canceled": "cancelled",
    "expired": "expired",
    "rejected": "rejected",
    "replaced": "cancelled",
}
WORKING = "live"
#: Neither a fill nor a miss: `fill_state` reads it as still working, and `partial` says why.
PARTIAL = "partial"


def _number(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def suite_symbol(symbol: Any) -> str:
    """An Alpaca symbol as the suite writes it: an option's root padded to six."""
    match = _OCC.fullmatch(str(symbol or ""))
    return f"{match[1]:<6}{match[2]}" if match else str(symbol or "")


def underlying(symbol: Any) -> str:
    match = _OCC.fullmatch(str(symbol or ""))
    return _UNDERLYING.get(match[1], match[1]) if match else str(symbol or "")


def _parts(order: dict) -> list[dict]:
    """The rows that carry fills: the legs, or the order itself when it has none."""
    return order.get("legs") or [order]


def _fills(order: dict) -> list[dict]:
    out = []
    for part in _parts(order):
        if _number(part.get("filled_qty")) <= 0:
            continue
        action = part.get("position_intent") or part.get("side") or ""
        out.append(
            {
                "symbol": suite_symbol(part.get("symbol")),
                "action": str(action).replace("_", " ").title().replace(" To ", " to "),
                "quantity": str(part["filled_qty"]),
                "fill_price": str(part.get("filled_avg_price")),
                "filled_at": part.get("filled_at") or order.get("filled_at"),
            }
        )
    return out


def _filled_whole(order: dict) -> bool:
    if order.get("order_class") == "mleg" and not order.get("legs"):
        return False  # a fill whose legs are not shown cannot be called whole
    return all(
        _number(part.get("qty")) > 0 and _number(part.get("filled_qty")) >= _number(part.get("qty"))
        for part in [order, *(order.get("legs") or [])]
    )


def row(order: dict) -> dict:
    """One Alpaca order (`nested=true`) in `core.broker.order_status`'s shape, with two keys more:
    `partial`, true for a final order of which only some filled, and Alpaca's own `broker_status`.

    A partial order is never `filled` and never a cancelled one: some of its legs are in the account, so
    a caller that wrote either would have the wrong position."""
    theirs = str(order.get("status") or "").strip().lower()
    state = FINAL.get(theirs)
    legs = [order, *(order.get("legs") or [])]
    any_filled = any(_number(part.get("filled_qty")) > 0 for part in legs)
    partial = state is not None and (not _filled_whole(order) if state == "filled" else any_filled)
    status = PARTIAL if partial else (state or WORKING)
    price = order.get("filled_avg_price") if status == "filled" else None
    return {
        "order_id": order.get("id"),
        "status": status,
        "broker_status": theirs or None,
        "cancellable": state is None and theirs != "pending_cancel",
        "price": str(price if price is not None else order.get("limit_price")),
        "filled": status == "filled",
        "partial": partial,
        "terminal": state is not None,
        "external_identifier": order.get("client_order_id"),
        "underlying_symbol": underlying(_parts(order)[0].get("symbol")),
        "fills": _fills(order),
    }


def position(row_: dict) -> dict:
    """One position in `core.broker.positions`' shape. A side that is neither long nor short raises."""
    side = str(row_.get("side") or "").strip().lower()
    if side not in ("long", "short"):
        raise ValueError(f"position {row_.get('symbol')!r} has an unreadable side")
    quantity = abs(float(row_["qty"]))
    option = _OCC.fullmatch(str(row_.get("symbol") or "")) is not None
    return {
        "symbol": suite_symbol(row_.get("symbol")),
        "instrument_type": "Equity Option" if option else "Equity",
        "underlying_symbol": underlying(row_.get("symbol")),
        "quantity": -quantity if side == "short" else quantity,
    }
