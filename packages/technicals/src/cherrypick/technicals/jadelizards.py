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

from cherrypick.core import incomerules, jadelizard

PUT_DELTA = jadelizard.PUT_DELTA
MAX_LOSS = jadelizard.MAX_LOSS
TESTED = "item 140 (SLV jade lizard) failed; no tested edge"
HALF_DAY = "half-day session"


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
