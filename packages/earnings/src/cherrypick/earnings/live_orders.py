"""Pure order builders for a live earnings iron condor: the entry, the close and their price walks.

No I/O, no clock, no broker: every function works on legs and quotes the caller already holds, and
returns a plain dict for `cherrypick.core.broker.build_order`. Nothing here sends an order.

- **One contract, always.** The suite reads a cancelled order as unfilled, which is safe only when an
  order cannot fill in part. So quantity is an invariant here, not a setting.
- **The entry** is a Day limit for a credit: the fresh mid floored to the tick, then one tick a step
  down to a floor, never under it. The floor is a share of the paper twin's recorded credit.
- **The close** is a Day limit for a debit: the mid raised to the tick, then one tick a step up to the
  natural price. A forced close (the expiry close, an urgent one) starts at the natural price and may
  walk on to the most the structure can be worth, never past it.
- **Client ids** start with `ern.` and carry the session, the symbol, the step and the price, so an
  order found at the broker says whose it is and what it asked.
"""

from __future__ import annotations

import json
import math
import re

from cherrypick.core.structures import TICK, tick_ceil, tick_floor

from cherrypick.earnings import scanner

PREFIX = "ern"
INSTRUMENT_TYPE = "Equity Option"
_CLOSING = {"Sell to Open": "Buy to Close", "Buy to Open": "Sell to Close"}


# --------------------------------------------------------------------------- legs
def check_quantity(quantity) -> None:
    """Refuse anything but one contract (module docstring)."""
    if isinstance(quantity, bool) or quantity != 1:
        raise ValueError(f"a live condor is one contract, not {quantity!r}")


def condor(legs_json) -> dict:
    """The four legs of a stored iron condor, checked: `legs` as stored, `expiration`, and the strikes
    by the names `sizing.per_contract_max_loss` reads. ValueError when they are not one condor."""
    try:
        legs = json.loads(legs_json) if isinstance(legs_json, str) else legs_json
    except ValueError as exc:
        raise ValueError(f"legs do not read: {exc}") from exc
    if not isinstance(legs, list) or len(legs) != 4 or not all(isinstance(g, dict) for g in legs):
        raise ValueError("a condor has four legs")
    names = {
        ("Sell to Open", "C"): "short_call_strike",
        ("Sell to Open", "P"): "short_put_strike",
        ("Buy to Open", "C"): "long_call_strike",
        ("Buy to Open", "P"): "long_put_strike",
    }
    strikes: dict[str, float] = {}
    expirations = set()
    for leg in legs:
        check_quantity(leg.get("quantity"))
        parsed = scanner.parse_occ(leg.get("symbol") or "")
        name = names.get((leg.get("action"), parsed[2])) if parsed else None
        if name is None or name in strikes:
            raise ValueError(f"not a condor leg: {leg.get('action')} {leg.get('symbol')}")
        strikes[name] = float(parsed[3])
        expirations.add(parsed[1])
    if len(expirations) != 1:
        raise ValueError("the legs span expirations")
    problem = shape_problem(strikes)
    if problem:
        raise ValueError(problem)
    return {"legs": legs, "expiration": str(expirations.pop()), **strikes}


def shape_problem(strikes: dict[str, float]) -> str | None:
    """Why four strikes are not a condor's, or None: each wing outside its short, puts below calls."""
    if strikes["long_put_strike"] >= strikes["short_put_strike"]:
        return "the put wing is not below its short"
    if strikes["long_call_strike"] <= strikes["short_call_strike"]:
        return "the call wing is not above its short"
    if strikes["short_put_strike"] > strikes["short_call_strike"]:
        return "the short put is above the short call"
    return None


def quote_refusal(symbol: str, quote: dict) -> str | None:
    """Why a leg's quote cannot price it, or None. A zero bid is a price: a worthless leg has one."""
    bid, ask = quote.get("bid"), quote.get("ask")
    if not finite(bid) or not finite(ask) or bid < 0 or ask <= 0:
        return f"leg_unquoted: {symbol}"
    if bid > ask:
        return f"leg_crossed: {symbol}"
    return None


def market(legs: list[dict], quotes: dict) -> dict:
    """The structure's price to open or close, from each leg's bid and ask: `mid`, and `natural`, what
    closing now would cost (shorts bought at the ask, longs sold at the bid). ValueError, its
    text the reason, when a leg has no usable quote (`quote_refusal`)."""
    mid = natural = 0.0
    for leg in legs:
        quote = quotes.get(leg["symbol"]) or {}
        refusal = quote_refusal(leg["symbol"], quote)
        if refusal:
            raise ValueError(refusal)
        bid, ask = quote["bid"], quote["ask"]
        short = leg["action"] == "Sell to Open"
        mid += (1 if short else -1) * (bid + ask) / 2
        natural += ask if short else -bid
    return {"mid": round(mid, 4), "natural": round(natural, 4)}


def finite(value) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _leg(leg: dict, action: str) -> dict:
    return {
        "instrument_type": INSTRUMENT_TYPE,
        "symbol": leg["symbol"],
        "action": action,
        "quantity": 1,
    }


def _client_id(side: str, symbol: str, session: str, step: int, price: float) -> str:
    name = re.sub(r"[^A-Za-z0-9-]", "-", symbol)
    return f"{PREFIX}.{side}.{name}.{session.replace('-', '')}.{int(step)}.{round(price * 100)}"


def _spec(legs: list[dict], price: float, effect: str, client_id: str) -> dict:
    return {
        "time_in_force": "Day",
        "order_type": "Limit",
        "legs": legs,
        "price": price,
        "price_effect": effect,
        "external_identifier": client_id,
    }


# --------------------------------------------------------------------------- the entry
def entry_floor(twin_credit: float, floor_share: float) -> float:
    """The lowest credit an entry may ask: a share of the paper twin's credit, raised to the tick."""
    if not (finite(twin_credit) and twin_credit > 0):
        raise ValueError(f"no credit to take a floor from: {twin_credit!r}")
    if not (finite(floor_share) and 0 < floor_share <= 1):
        raise ValueError(f"the floor share must be above 0 and at most 1: {floor_share!r}")
    return tick_ceil(twin_credit * floor_share)


def below_floor(price: float, floor: float) -> bool:
    """Whether a credit is under the floor, to the cent."""
    return round(price * 100) < round(floor * 100)


def entry_spec(
    legs: list[dict],
    *,
    mid: float,
    floor: float,
    symbol: str,
    session: str,
    step: int = 0,
    price: float | None = None,
    quantity: int = 1,
) -> dict:
    """The opening order: the twin's four legs for a credit, at the fresh mid floored to the tick, or
    at `price` on a later step. ValueError `credit_below_floor` when the market or the price is under
    the floor."""
    check_quantity(quantity)
    limit = tick_floor(mid if price is None else price)
    if below_floor(mid, floor) or below_floor(limit, floor):
        raise ValueError(f"credit_below_floor: mid {mid:.2f}, limit {limit:.2f}, floor {floor:.2f}")
    return _spec(
        [_leg(leg, leg["action"]) for leg in legs],
        limit,
        "credit",
        _client_id("e", symbol, session, step, limit),
    )


def next_entry_price(working: float, floor: float) -> float | None:
    """One tick under the working limit, held at the floor; None when it already rests there."""
    target = round(working - TICK, 2)
    if below_floor(target, floor):
        target = floor
    return None if round(target * 100) >= round(working * 100) else target


# --------------------------------------------------------------------------- the close
def payoff_bound(legs: list[dict]) -> float:
    """The most the structure can cost to close: its widest side, from its payoff at expiry."""
    bounds = scanner.exit_debit_bounds(legs)
    if bounds is None:
        raise ValueError("the structure has no payoff bound")
    return bounds[1]


def close_price(
    legs: list[dict], *, mid: float, natural: float, forced: bool, working: float | None = None
) -> float:
    """The debit a close should ask now.

    A first order asks the mid, or the natural price when `forced`. A working one moves up one tick,
    as far as the natural price, or as far as the payoff bound when `forced`; a forced close jumps
    straight to a natural price above that step. It never moves down and never passes the bound."""
    bound = tick_floor(payoff_bound(legs))
    ceiling = min(tick_ceil(natural), bound)
    if working is None:
        target = ceiling if forced else min(tick_ceil(mid), ceiling)
    elif forced:
        target = min(max(ceiling, working + TICK), bound)
    else:
        target = max(working, min(working + TICK, ceiling))
    return round(min(max(target, TICK), bound), 2)


def close_spec(
    legs: list[dict], *, price: float, symbol: str, session: str, step: int = 0, quantity: int = 1
) -> dict:
    """The closing order: every held leg reversed, for a debit."""
    check_quantity(quantity)
    if not (finite(price) and price > 0) or round(price * 100) > round(payoff_bound(legs) * 100):
        raise ValueError(f"a close at {price!r} is not between zero and the structure's width")
    if tick_floor(price) != round(price, 2):
        raise ValueError(f"a close at {price!r} is off the tick")
    return _spec(
        [_leg(leg, _CLOSING[leg["action"]]) for leg in legs],
        price,
        "debit",
        _client_id("x", symbol, session, step, price),
    )
