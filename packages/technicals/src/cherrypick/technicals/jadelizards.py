"""The jade lizard list: a short put and a short call spread whose whole credit covers the call width,
so the trade carries no upside risk. Untested edge: item 140 (an SLV jade lizard) failed.

Each row holds two forms on the income chains' 30-45 day monthly (`cs`, the 28-63 fallback marked):

- **classic**: the short put plus the call spread. Its put is cash-secured in an IRA.
- **defined**: the same with a long put below, a short put spread; max loss at most `MAX_LOSS`.

The rule (item 140's, user 2026-12-13):

- **Short put:** the out-of-the-money put nearest `PUT_DELTA`, within the lists' delta tolerance.
- **Call spread:** one listed strike wide, the farthest out of the money whose total credit is still
  at least its width (the no-upside-risk gate). None clears it: no row.
- **Put wing (defined):** the widest listed long put whose form still clears the gate with max loss,
  (put width - credit) x 100, within `MAX_LOSS`. None: the row has no defined form.

Prices are per share at the WORKING price (`legbars.structure_prices`), mid and natural beside it,
signed so a credit is +, before fees, and the gate and the cap read them so. Max loss and capital are
whole-position dollars for one contract. Each form's `trade` is that contract after its opening fee
(`trade_terms`): a credit that only just covers the call width loses the fee above the calls, so
`kept_above` can be under zero on a row the gate let through. Which form an account takes is
manage's call (`candidates.screen_fit`), not this file's.
No row is a recommendation: rows are by symbol.
"""

from __future__ import annotations

from typing import Any

from cherrypick.core import bs, fees, incomerules, jadelizard

PUT_DELTA = jadelizard.PUT_DELTA
MAX_LOSS = jadelizard.MAX_LOSS
TESTED = "item 140 (SLV jade lizard) failed; no tested edge"
HALF_DAY = "half-day session"


def trade_terms(symbol: str, strike: float, form: dict) -> dict[str, Any]:
    """One contract of `form` held to expiry, whole dollars after the opening fee; closing early or being
    assigned costs more and is not in it. `max_loss` is a size, so +. `kept_above` is the P&L with the share
    over both calls, signed. `breakeven_high` is None unless that is a loss. `hold` is the buying power it
    uses, before the fee, as a broker holds it. `points` is the P&L at each price the line turns at, lowest
    first; the cash-secured form has no floor, so its line starts `incomelists.DOWN` under the strike."""
    from . import incomelists

    fee = fees.ic_open_fee(symbol, 1, legs=3 if form["put_long"] is None else 4, sell_legs=2)
    net = round(form["credit"] * 100 - fee, 2)
    above = round(net - form["call_width"] * 100, 2)
    loss = round(form["max_loss"] + fee, 2)
    low = [form["put_long"], -loss]
    if form["put_long"] is None:
        down = round(strike * (1 - incomelists.DOWN), 2)
        low = [down, round((down - strike) * 100 + net, 2)]
    return {
        "fee_open": fee,
        "net_credit": net,
        "max_loss": loss,
        "hold": form["max_loss"] if form["put_long"] is not None else form["cash_required"],
        "kept_above": above,
        "breakeven": round(strike - net / 100, 4),
        "breakeven_high": round(form["call_short"] + net / 100, 4) if above < 0 else None,
        "points": [low, [strike, net], [form["call_short"], net], [form["call_long"], above]],
    }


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
    calls = jadelizard.calls_above(priced, spot)
    classic = jadelizard.best_call(put, None, calls, bars)
    if classic is None:
        return None, "no call spread clears its width"
    defined = None
    wings = sorted(
        (o for o in priced if o["right"] == "P" and o["strike"] < put["strike"]), key=lambda o: o["strike"]
    )
    for w in wings:  # widest first
        f = jadelizard.best_call(put, w, calls, bars)
        if f is not None and f["max_loss"] <= MAX_LOSS + 1e-9:
            defined = f
            break
    for f in (classic, defined):
        if f is not None:
            f["trade"] = trade_terms(sym, put["strike"], f)
    iv, dte = put.get("iv"), cs.get("dte")
    past = bs.prob_itm(spot, put["strike"], dte / 365.0, iv, "P", incomerules.RATE) if iv and dte else None
    return {
        "symbol": sym,
        "type": kind,
        "spot": round(spot, 4),
        "expiry": cs.get("expiry"),
        "dte": cs.get("dte"),
        "window": cs.get("window") or "30-45",
        "short_put": {"strike": put["strike"], "option": put.get("option"), "delta": round(put["delta"], 4),
                      "bid": put.get("bid"), "ask": put.get("ask"),
                      # The model's chance of ending under the strike, on the put's own IV: not its delta.
                      "iv": None if iv is None else round(iv, 4),
                      "prob_past": None if past is None else round(past, 4)},
        "classic": classic,
        "defined": defined,
        "earnings": incomelists.earnings_state(entry, session, cs.get("expiry"), kind),
        "earnings_date": entry.get("earnings_date"),
        "earnings_estimated": entry.get("earnings_estimated"),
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
        "price": "working (halfway between the mid and the natural fill), before fees; `trade` is after them",
        "half_days": "no rows on an early-close session",
        "tested": TESTED,
    }
