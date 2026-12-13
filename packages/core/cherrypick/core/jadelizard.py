"""The jade lizard's pick and figures, shared by the technicals list (`jadelizards.py`) and manage's
account judgement (`candidates.lizard_fit`), so the two can never disagree over which call spread a
put takes or what the trade holds.

A jade lizard is a short put and a short call spread whose total credit covers the call width, so
nothing is lost above. Two forms:

- **classic**: the put cash-secured. Its hold (`cash_required`) is the put's cash net of the credit
  plus the call width, (strike - credit + call width) x 100, as the broker holds it in an IRA
  (dry run 2026-12-13). Max loss is (strike - credit) x 100, the stock at zero.
- **defined**: a long put below makes it a put spread; the hold is the max loss,
  (put width - credit) x 100.

Prices per share at the working price (`legbars.structure_prices`), signed so a credit is +, before
fees; dollars are whole-position for one contract.
"""

from __future__ import annotations

from cherrypick.core import legbars

#: The short put's target delta (item 140's).
PUT_DELTA = 0.25
#: The put-spread form's cap on max loss, dollars (the user's credit-spread sizing, 2026-11-20).
MAX_LOSS = 350.0


def calls_above(pool: list[dict], spot: float) -> list[dict]:
    """The calls above the price, lowest strike first."""
    return sorted((o for o in pool if o["right"] == "C" and o["strike"] > spot), key=lambda o: o["strike"])


def form(put: dict, wing: dict | None, cs: dict, cl: dict, bars: dict | None) -> dict | None:
    """One form's figures, or None when it does not price or its credit falls short of the call
    width (the no-upside-risk gate)."""
    legs = [(put, -1), (cs, -1), (cl, 1)] + ([(wing, 1)] if wing else [])
    p = legbars.structure_prices(legs)
    if p is None:
        return None
    credit = p["working"]
    call_width = cl["strike"] - cs["strike"]
    if credit < call_width - 1e-9:
        return None
    put_width = put["strike"] - wing["strike"] if wing else None
    loss = (put_width if wing else put["strike"]) - credit
    return {
        "put_long": wing["strike"] if wing else None,
        "put_width": put_width,
        "call_short": cs["strike"],
        "call_long": cl["strike"],
        "call_width": round(call_width, 4),
        "credit": credit,
        "credit_mid": p["mid"],
        "credit_natural": p["natural"],
        "max_loss": round(loss * 100, 2),
        "cash_secured": None if wing else round(put["strike"] * 100, 2),
        "cash_required": None if wing else round((put["strike"] - credit + call_width) * 100, 2),
        "breakeven_low": round(put["strike"] - credit, 4),
        "breakeven_high": None,
        "passes": legbars.structure_passes(legs, bars) if bars else None,
        "legs": [{"option": q.get("option"), "strike": q["strike"], "right": q["right"], "qty": n,
                  "bid": q.get("bid"), "ask": q.get("ask")} for q, n in legs],
    }  # fmt: skip


def best_call(put: dict, wing: dict | None, calls: list[dict], bars: dict | None) -> dict | None:
    """The farthest one-strike call spread (`calls` lowest first) whose form clears the gate."""
    best = None
    for cs, cl in zip(calls, calls[1:], strict=False):
        f = form(put, wing, cs, cl, bars)
        if f is not None:
            best = f
    return best
