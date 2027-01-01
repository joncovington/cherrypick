"""The debit-spread list: the chart setups' fresh entries as bought verticals, on names whose own IV
rank is low. No tested edge: no setup passed item 17, and item 172 failed these entries bought on a
low IV rank.

- **Names and signal:** the credit-spread list's (`creditspreads.py`), read the other way round. A
  long setup buys a call spread, its short mirror a put spread. One row per name and side; a name
  signalling both sides carries `conflict`.
- **IV rank:** the name's own (`store.iv_rank`, as of the session) under `IV_RANK_MAX`. The row states
  the rank's source and its own date, which is usually the prior close.
- **Expiry:** the 30-45 day monthly (the income chains' `cs` block, the 28-63 fallback marked).
- **Long:** the out-of-the-money option nearest `LONG_DELTA`, within the lists' delta tolerance. The
  chains quote no in-the-money strike.
- **The width ladder** (`widths`, narrowest first): every listed strike beyond the long, out to the one
  nearest `SHORT_DELTA`, whose max profit is at least `MIN_REWARD` times the debit. A short further out
  pays for almost none of the long, so its spread is a plain option in all but name. This
  file cannot see an account, so no width is dropped for its dollar size: a reader picks the widest that
  fits manage's `debit_spread_budget`.

Prices are per share at the WORKING price (`legbars.structure_prices`), mid and natural beside it,
before fees, and every rule here reads them so. `debit` is what is paid, stored positive. `max_loss` and
`max_profit_dollars` are whole-position dollars for one contract. Each width also carries `trade`, that
contract after the fee to open it (`trade_terms`). `iv_index` and `hv_30` are fractions, shown and never
a gate. Earnings in the trade are flagged, never dropped. No row is a recommendation: rows are by symbol.
"""

from __future__ import annotations

from typing import Any

from cherrypick.core import bs, fees, incomerules, legbars

from . import creditspreads

IV_RANK_MAX = 20.0
LONG_DELTA = 0.45
SHORT_DELTA = 0.25  # the furthest short: item 172's, 0.20 under the long
MIN_REWARD = 1.0
TESTED = (
    "no tested edge: no setup passed item 17 (2026-10-25), and item 172 (2026-12-24) failed these "
    "entries bought on a low IV rank"
)
HALF_DAY = "half-day session"
# The credit side a setup sells (`creditspreads.SPREAD_SIDE`) -> the right its debit spread buys.
BUYS = {"P": "C", "C": "P"}


def trade_terms(symbol: str, long: dict, short: dict, debit: float, spot: float, dte: int) -> dict:
    """One contract held to expiry, whole dollars after the opening fee; closing early costs more and is
    not in it. `cost` is the debit and the fee, the most it can lose, as a size. `move` is how far the
    share must go to break even, a fraction of `spot` the spread's way. `prob_past` is the model's chance
    of ending past the strike sold (`bs.prob_itm` on its own IV), where it makes the most."""
    fee = fees.ic_open_fee(symbol, 1, legs=2, sell_legs=1)
    cost = round(debit * 100 + fee, 2)
    profit = round(abs(short["strike"] - long["strike"]) * 100 - cost, 2)
    sign = 1 if long["right"] == "C" else -1
    breakeven = long["strike"] + sign * cost / 100
    p = bs.prob_itm(spot, short["strike"], dte / 365.0, short["iv"], short["right"], incomerules.RATE)
    return {
        "fee_open": fee,
        "cost": cost,
        "max_profit": profit,
        "profit_per_dollar": round(profit / cost, 2),
        "breakeven": round(breakeven, 4),
        "move": round(sign * (breakeven - spot) / spot, 4),
        "prob_past": None if p is None else round(p, 4),
    }


def rung(symbol: str, long: dict, short: dict, bars: dict | None, spot: float, dte: int) -> dict | None:
    """One width's figures, or None when it does not price as a debit."""
    legs = [(long, 1), (short, -1)]
    p = legbars.structure_prices(legs)
    if p is None or p["working"] >= 0:
        return None
    debit = -p["working"]
    width = abs(short["strike"] - long["strike"])
    profit = width - debit
    sign = 1 if long["right"] == "C" else -1
    return {
        "short": _leg(short),
        "width": round(width, 4),
        "debit": round(debit, 4),
        "debit_mid": -p["mid"],
        "debit_natural": -p["natural"],
        "max_profit": round(profit, 4),
        "reward_risk": round(profit / debit, 4),
        "breakeven": round(long["strike"] + sign * debit, 4),
        "max_loss": round(debit * 100, 2),
        "max_profit_dollars": round(profit * 100, 2),
        "passes": legbars.structure_passes(legs, bars) if bars else None,
        "trade": trade_terms(symbol, long, short, debit, spot, dte),
    }


def shorts(long: dict, pool: list[dict]) -> list[dict]:
    """The strikes the long may be sold against, nearest first: out to the one nearest `SHORT_DELTA`,
    and none under it when that one is outside the delta tolerance."""
    from . import incomelists

    out = creditspreads.beyond(pool, long)
    last = min(out, key=lambda o: abs(abs(o["delta"]) - SHORT_DELTA), default=None)
    end = incomelists.within(last, SHORT_DELTA)
    floor = min(SHORT_DELTA, abs(end["delta"])) if end else SHORT_DELTA
    return [o for o in out if abs(o["delta"]) >= floor]


def ladder(symbol: str, long: dict, pool: list[dict], bars: dict | None, spot: float, dte: int) -> list[dict]:
    """Every width to one of `pool`'s shorts that pays the reward floor, narrowest first."""
    rungs = (rung(symbol, long, o, bars, spot, dte) for o in pool)
    return [r for r in rungs if r is not None and r["max_profit"] >= MIN_REWARD * r["debit"]]


def _leg(o: dict) -> dict:
    return {
        "strike": o["strike"],
        "option": o.get("option"),
        "delta": round(o["delta"], 4),
        "iv": round(o["iv"], 4),
        "bid": o.get("bid"),
        "ask": o.get("ask"),
    }


def rank_drop(rank: dict | None) -> str | None:
    """Why a name's IV rank keeps it off the list, or None when it is low enough."""
    if rank is None or rank.get("iv_rank") is None:
        return "no IV rank"
    return None if rank["iv_rank"] < IV_RANK_MAX else f"IV rank {IV_RANK_MAX:g} or over"


def build_rows(
    sym: str,
    entry: dict,
    signals: list[dict],
    rank: dict,
    priced: list[dict],
    session: str,
    kind: str | None,
    bars: dict | None,
    leveraged: str | None = None,
    fair: dict | None = None,
) -> tuple[list[dict], list[str]]:
    """(rows, drop reasons) for one name whose IV rank passed: a row per side its fresh entries call
    for. `priced` is the `cs` block's options, priced (`incomelists.priced`)."""
    from . import incomelists

    cs = entry.get("cs") or {}
    spot = float(entry["spot"])
    # Calls first, whatever order the signals came in.
    rights = sorted({BUYS[s["side"]] for s in signals})
    hv = entry.get("hv_30")
    ex = entry.get("ex_dividend_date")
    rows, drops = [], []
    for right in rights:
        long = incomelists.within(incomelists.nearest(priced, right, LONG_DELTA, spot), LONG_DELTA)
        if long is False:
            drops.append("no long within the delta tolerance")
            continue
        if long is None:
            drops.append("no priced option out of the money")
            continue
        pool = shorts(long, priced)
        if not pool:
            drops.append(f"no short near {SHORT_DELTA:g} delta or over")
            continue
        widths = ladder(sym, long, pool, bars, spot, cs["dte"])
        if not widths:
            drops.append("no width pays the reward floor")
            continue
        # A reading from before the bars carries no verdict and keeps its rows, as the other lists do.
        if bars and not any(w["passes"] for w in widths):
            drops.append("no width passes the leg bars")
            continue
        # `side` is the right the credit-spread list sells, the opposite of this row's: left out.
        mine = [{k: v for k, v in s.items() if k != "side"} for s in signals if BUYS[s["side"]] == right]
        call = right == "C"
        rows.append(
            {
                "symbol": sym,
                "type": kind,
                "spread": "call" if call else "put",
                "setups": [s["setup"] for s in mine],
                "signals": mine,
                "conflict": len(rights) > 1,
                "spot": round(spot, 4),
                "expiry": cs["expiry"],
                "dte": cs["dte"],
                "window": cs.get("window") or "30-45",
                "iv_rank": rank["iv_rank"],
                "iv_rank_source": rank.get("source"),
                "iv_rank_date": rank.get("date"),
                "iv_index": entry.get("iv_index"),
                "hv_30": None if hv is None else round(hv / 100.0, 4),  # the reading states it in percent
                "long": _leg(long),
                "widths": widths,
                "earnings": incomelists.earnings_state(entry, session, cs["expiry"], kind),
                "earnings_date": entry.get("earnings_date"),
                "earnings_estimated": entry.get("earnings_estimated"),
                # A short call across an ex-date can be assigned early for the dividend: flagged.
                "ex_dividend": incomelists.ex_dividend_state(ex, session, cs["expiry"]) if call else None,
                "ex_dividend_date": ex if call else None,
                "leveraged": leveraged,
                **incomelists.fair_fields(fair),
            }
        )
    return rows, drops


def rule() -> dict[str, Any]:
    """What the list's rows were built by, for the file."""
    return {
        "setups": {sid: BUYS[side] for sid, side in creditspreads.SPREAD_SIDE.items()},
        "recent_sessions": creditspreads.RECENT,
        "iv_rank_max": IV_RANK_MAX,
        "long_delta": LONG_DELTA,
        "short_delta": SHORT_DELTA,
        "delta_tolerance": incomerules.DELTA_TOLERANCE,
        "min_reward": MIN_REWARD,
        "widths": "every listed strike beyond the long, out to the one nearest the short delta, whose "
        "max profit is at least the reward floor",
        "price": "working (halfway between the mid and the natural fill), before fees",
        "half_days": "no rows on an early-close session",
        "tested": TESTED,
    }
