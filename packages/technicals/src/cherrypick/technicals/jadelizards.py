"""The jade lizard list: a short put and a short call spread whose whole credit covers the call width,
so the trade carries no upside risk. Untested edge: item 140 (an SLV jade lizard) failed.

Each row holds two forms on the income chains' 30-45 day monthly (`cs`, the 45-60 fallback marked):

- **classic**: the short put plus the call spread. Its put is cash-secured in an IRA.
- **defined**: the same with a long put below, a short put spread; max loss at most `MAX_LOSS`.

The rule (item 140's, user 2026-12-13):

- **Short put:** the out-of-the-money put nearest `PUT_DELTA`, within the lists' delta tolerance.
- **Call spread:** one listed strike wide, the farthest out of the money whose total credit is still
  at least its width (the no-upside-risk gate). None clears it: no row.
- **Put wing (defined):** the widest listed long put whose form still clears the gate with max loss,
  (put width - credit) x 100, within `MAX_LOSS`. None: the row has no defined form.

Prices are per share at the WORKING price (`legbars.structure_prices`), mid and natural beside it,
signed so a credit is +, before fees. Max loss and capital are whole-position dollars for one
contract. Which form an account takes is manage's call (`candidates.screen_fit`), not this file's.
No row is a recommendation: rows are by symbol.
"""

from __future__ import annotations

from typing import Any

from cherrypick.core import incomerules, legbars

PUT_DELTA = 0.25
MAX_LOSS = 350.0  # dollars, the put-spread form's cap (user's credit-spread sizing, 2026-11-20)
TESTED = "item 140 (SLV jade lizard) failed; no tested edge"
HALF_DAY = "half-day session"


def _calls_above(pool: list[dict], spot: float) -> list[dict]:
    return sorted((o for o in pool if o["right"] == "C" and o["strike"] > spot), key=lambda o: o["strike"])


def _form(put: dict, wing: dict | None, cs: dict, cl: dict, bars: dict | None) -> dict | None:
    """One form's figures, or None when it does not price or fails the gate."""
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
        "breakeven_low": round(put["strike"] - credit, 4),
        "breakeven_high": None,
        "passes": legbars.structure_passes(legs, bars) if bars else None,
        "legs": [{"option": q.get("option"), "strike": q["strike"], "right": q["right"], "qty": n,
                  "bid": q.get("bid"), "ask": q.get("ask")} for q, n in legs],
    }  # fmt: skip


def _best_call(put: dict, wing: dict | None, calls: list[dict], bars: dict | None) -> dict | None:
    """The farthest one-strike call spread whose form clears the gate."""
    best = None
    for cs, cl in zip(calls, calls[1:], strict=False):
        f = _form(put, wing, cs, cl, bars)
        if f is not None:
            best = f
    return best


def build_row(
    sym: str,
    entry: dict,
    priced: list[dict],
    session: str,
    kind: str | None,
    bars: dict | None,
    leveraged: str | None = None,
    fair: dict | None = None,
) -> tuple[dict | None, str | None]:
    """(row, None) or (None, drop reason) for one name. `priced` is the `cs` block's options, priced
    (`incomelists.priced`)."""
    from . import incomelists

    cs = entry.get("cs") or {}
    spot = float(entry["spot"])
    put = incomelists.within(incomelists.nearest(priced, "P", PUT_DELTA, spot), PUT_DELTA)
    if put is False:
        return None, "no put within the delta tolerance"
    if put is None:
        return None, "no priced put out of the money"
    calls = _calls_above(priced, spot)
    classic = _best_call(put, None, calls, bars)
    if classic is None:
        return None, "no call spread clears its width"
    defined = None
    wings = sorted(
        (o for o in priced if o["right"] == "P" and o["strike"] < put["strike"]), key=lambda o: o["strike"]
    )
    for w in wings:  # widest first
        f = _best_call(put, w, calls, bars)
        if f is not None and f["max_loss"] <= MAX_LOSS + 1e-9:
            defined = f
            break
    return {
        "symbol": sym,
        "type": kind,
        "spot": round(spot, 4),
        "expiry": cs.get("expiry"),
        "dte": cs.get("dte"),
        "window": cs.get("window") or "30-45",
        "short_put": {"strike": put["strike"], "option": put.get("option"), "delta": round(put["delta"], 4),
                      "bid": put.get("bid"), "ask": put.get("ask")},
        "classic": classic,
        "defined": defined,
        "earnings": incomelists.earnings_state(entry, session, cs.get("expiry"), kind),
        "earnings_date": entry.get("earnings_date"),
        "leveraged": leveraged,
        **incomelists.fair_fields(fair),
    }, None  # fmt: skip


def rule() -> dict[str, Any]:
    """What the list's rows were built by, for the file."""
    return {
        "put_delta": PUT_DELTA,
        "delta_tolerance": incomerules.DELTA_TOLERANCE,
        "call_spread": "one listed strike wide, the farthest whose total credit covers the width",
        "put_wing": "the widest listed long put keeping max loss within the cap",
        "max_loss": MAX_LOSS,
        "price": "working (halfway between the mid and the natural fill), before fees",
        "half_days": "no rows on an early-close session",
        "tested": TESTED,
    }
