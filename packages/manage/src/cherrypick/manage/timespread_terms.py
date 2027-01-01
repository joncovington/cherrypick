"""One calendar or diagonal as money: what a unit makes or loses on its short's expiry, after fees.

`timespreads.build_all` rows are per share and before fees, and stay so: the account's sizing, Live's
portfolio page and study 54 read them. This adds a `trade` beside those columns for the Screeners tab, from
the row alone, so a stored day can be given one as well as a new scan. Modelled like the row: Black-Scholes
at each leg's own IV, the long still open and valued on the short's expiry.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from cherrypick.core import fees

from cherrypick.manage import pricing

# The fall in the long's volatility the second line shows: decimal points of annual IV.
VOL_DROP = 0.05
STEPS = 40  # evenly spaced prices on the curve, the two strikes and the spot added


def _model(row: dict[str, Any], session: date, back_iv: float) -> tuple[list[dict], float]:
    """(the two legs `pricing` reads, the years to the short's expiry)."""
    front, back = (date.fromisoformat(row[k]) for k in ("front", "back"))
    legs = [
        {**row["long"], "quantity": 1, "iv": back_iv, "years": (back - session).days / 365.0},
        {**row["short"], "quantity": -1, "iv": row["front_iv"], "years": (front - session).days / 365.0},
    ]
    return legs, legs[1]["years"]


def trade_terms(row: dict[str, Any], session: date, rate: float) -> dict[str, Any]:
    """One unit held to the short's expiry and closed that day, whole dollars after the fees to open and to
    close. `max_loss` is a size, so +: the debit and the opening fee, since a spread worth nothing is not
    closed. `curve` is [share price, P&L, P&L with the long's volatility `vol_drop` lower]. `breakeven` is
    None when the trade never clears its fees, and a side of it is None where it does not lose that way."""
    sym, debit = row["underlying"], float(row["max_loss"])
    fee_open = fees.ic_open_fee(sym, 1, legs=2, sell_legs=1)
    fee_close = fees.ic_close_fee(sym, 1, legs=2, sell_legs=1)
    cost, max_loss = debit + fee_open + fee_close, debit + fee_open
    spot, strikes = float(row["spot"]), (float(row["long"]["strike"]), float(row["short"]["strike"]))
    legs, horizon = _model(row, session, float(row["back_iv"]))
    lower, _ = _model(row, session, max(float(row["back_iv"]) - VOL_DROP, 0.01))

    def pnl(model: list[dict], s: float) -> float:
        value = sum(pricing.leg_value_at(leg, s, leg["years"] - horizon, rate) for leg in model)
        # The model prices European options, so a put deep in the money reads under its exercise value and
        # the pair under zero. The long outlives the short at a strike no worse: it is worth at least nothing.
        # One worth less than its closing fee is left to expire, so the curve ends at `max_loss`.
        return max(value - fee_close, 0.0) - max_loss

    band = pricing.price_band(legs, spot, horizon, rate, cost)
    # Wide enough for both strikes, both breakevens and about two front-expiry standard deviations.
    reach = 2 * spot * float(row["front_iv"]) * max(horizon, 1 / 365) ** 0.5
    for p in (*strikes, *(x for x in band or () if x is not None)):
        reach = max(reach, 1.4 * abs(p - spot))
    reach = min(reach, 0.5 * spot)
    grid = {spot - reach + 2 * reach * i / STEPS for i in range(STEPS + 1)} | {spot, *strikes}
    curve = [[round(s, 2), round(pnl(legs, s), 2), round(pnl(lower, s), 2)] for s in sorted(grid)]
    best = max(curve, key=lambda c: c[1])
    return {
        "fee_open": fee_open,
        "fee_close": fee_close,
        "max_loss": round(max_loss, 2),
        # From the row's own flat case, so the two pages differ by the fees and nothing else.
        "flat": round(max(float(row["pnl_flat"]) - fee_open - fee_close, -max_loss), 2),
        "flat_vol_down": round(pnl(lower, spot), 2),
        "vol_drop": VOL_DROP,
        "best": best[1],
        "best_at": best[0],
        "breakeven": list(band) if band else None,
        "curve": curve,
    }


def add_terms(
    rows: list[dict[str, Any]], session: date, rate: float, leveraged: dict[str, str]
) -> list[dict[str, Any]]:
    """The day's rows, each with its `trade` and, on a declared daily-reset fund, its kind (else None)."""
    return [
        {**r, "leveraged": leveraged.get(r["underlying"]), "trade": trade_terms(r, session, rate)}
        for r in rows
    ]
