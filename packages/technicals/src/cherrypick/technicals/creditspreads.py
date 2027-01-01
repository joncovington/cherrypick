"""Our own credit-spread list: the chart setups' fresh entries as spreads, priced on the afternoon chain.

The vendor's credit-spread tab froze with its subscription (2026-10-23 lists). This is its replacement,
built to the user's stated trade (2026-10-24) and judged by item 17 of `research/edge-hypotheses-plan.md`
(run 2026-10-25): nothing passed, and the file says so (`TESTED`). Each row carries every `SELECTIONS`
pick, the rules the tab offers (the 30-40% credit rule and the two least-bad mean-reversion put cells).

- **Names:** the short-put list's universe, every name the afternoon income chains read.
- **Signal:** a position one of the four chart setups holds (`setups.py`), entered on one of the last
  `RECENT` closes and still open, walked over the history store (`study.load`), the item-17 study's
  source. A long setup is a put spread, its short mirror a call spread. One row per name and side,
  every setup behind it named; a name signalling both sides carries `conflict`.
- **Expiry:** the 30-45 day monthly (the income chains' `cs` block). No such monthly, no row.
- **Short:** the out-of-the-money option nearest `SHORT_DELTA`, within the lists' delta tolerance.
- **The pick (the user's rule):** the widest long beyond the short whose working credit is
  `CREDIT_SHARE` of the width. None lands there often (item 14: ~15% of entries); the row stays, with
  `pick` null, and the width table shows how near each width comes.
- **The width table, per row:** `STEP_WIDTHS` listed strikes beyond the short and `MOVE_WIDTHS` of the
  1-SD move to expiry, each with its working credit, credit / width, credit / max loss and the leg
  bars' verdict on the spread as one order -- the per-symbol width item 17 scored.

Prices are per share, at the WORKING price (`legbars.structure_prices`: halfway between the mid and
the natural fill), signed so a credit is +. Each priced spread also carries `trade`, one contract in
whole dollars after the fee to open it (`trade_terms`); every rule here reads the credit before that
fee. No row is a recommendation: rows are by symbol, never by credit.
"""

from __future__ import annotations

import math
from typing import Any

from cherrypick.core import bs, fees, incomerules, jadelizard, legbars

from . import setups

# The four setups, each side's spread. Every other id in `setups.RULES` is study-only.
SPREAD_SIDE = {
    "trend": "P",
    "pullback": "P",
    "reversion": "P",
    "breakout": "P",
    "trend-short": "C",
    "pullback-short": "C",
    "reversion-short": "C",
    "breakout-short": "C",
}
RECENT = 5
SHORT_DELTA = 0.40
CREDIT_SHARE = (0.30, 0.40)  # 35-40% until 2026-11-07, when the user widened it; item 17 tested 35-40%
STEP_WIDTHS = (1, 2, 3, 5)
MOVE_WIDTHS = (0.25, 0.5, 0.75)
TESTED = "item 17 (2026-10-25): no setup, side, short or width passed; every selection is untested edge"

#: The selections the tab offers (user, 2026-10-25), each a rule the rows can be read by. None passed
#: item 17: `credit-share` is the user's original rule, and the two mean-reversion cells are the
#: study's least-bad, picked in each half (H2 0.20 delta, H1 0.40 delta), 5 listed strikes wide. The
#: mean-reversion put at 0.20 delta with an expected-move long is item 18's declared test, not this.
SELECTIONS: dict[str, dict[str, Any]] = {
    "credit-share": {
        "label": "30-40% credit rule",
        "setups": None,  # every setup, both sides
        "short_delta": SHORT_DELTA,
        "rule": "the widest long giving 30-40% of the width",
    },
    "reversion-d20-s5": {
        "label": "mean-reversion puts, 0.20 delta, 5 strikes",
        "setups": ("reversion",),
        "side": "P",
        "short_delta": 0.20,
        "steps": 5,
        "rule": "short nearest 0.20 delta, long 5 listed strikes beyond",
    },
    "reversion-d40-s5": {
        "label": "mean-reversion puts, 0.40 delta, 5 strikes",
        "setups": ("reversion",),
        "side": "P",
        "short_delta": 0.40,
        "steps": 5,
        "rule": "short nearest 0.40 delta, long 5 listed strikes beyond",
    },
}


def fresh_entries(runs: dict[str, list[setups.Trade]], dates: list[str], recent: int = RECENT) -> list[dict]:
    """The open positions entered on one of the last `recent` bars, by setup: {setup, side, signal
    date, sessions ago (0 = the last close)}. `runs` is each setup id's walk (`setups.run`)."""
    n = len(dates)
    out = []
    for sid, trades in runs.items():
        side = SPREAD_SIDE.get(sid)
        if side is None:
            continue
        for t in trades:
            if t.exit is None and n - recent <= t.entry < n:
                out.append({"setup": sid, "side": side, "date": dates[t.entry], "ago": n - 1 - t.entry})
    return sorted(out, key=lambda e: (e["side"], e["ago"], e["setup"]))


def expected_move(spot: float, vol: float | None, dte: int) -> float | None:
    """One standard deviation to expiry, in dollars: the close x vol x the root of the year's share."""
    if not spot or not vol or vol <= 0 or not dte or dte <= 0:
        return None
    return spot * vol * math.sqrt(dte / 365.0)


def beyond(pool: list[dict], short: dict) -> list[dict]:
    """The options of the short's right further out of the money than it, nearest first."""
    if short["right"] == "P":
        return sorted(
            (o for o in pool if o["right"] == "P" and o["strike"] < short["strike"]),
            key=lambda o: -o["strike"],
        )
    return sorted(
        (o for o in pool if o["right"] == "C" and o["strike"] > short["strike"]), key=lambda o: o["strike"]
    )


def trade_terms(symbol: str, right: str, strike: float, width: float, credit: float) -> dict:
    """One contract held to expiry, whole dollars after the opening fee; closing early or being assigned
    costs more and is not in it. `max_loss` is a size, so +. `margin` is the width less the credit, what a
    broker holds for it. `risk_per_credit` is dollars at risk for each dollar kept, None with none kept."""
    fee = fees.ic_open_fee(symbol, 1, legs=2, sell_legs=1)
    net = round(credit * 100 - fee, 2)
    loss = round(width * 100 - net, 2)
    return {
        "fee_open": fee,
        "net_credit": net,
        "max_loss": loss,
        "margin": round((width - credit) * 100, 2),
        "breakeven": round(strike - net / 100 if right == "P" else strike + net / 100, 4),
        "risk_per_credit": round(loss / net, 2) if net > 0 else None,
    }


def spread(symbol: str, short: dict, long: dict, bars: dict | None) -> dict | None:
    """One spread's figures, per share: width, working and mid credit, credit / width, max loss and
    credit / max loss, and the leg bars' verdict as one order; and `trade`, the contract after its
    opening fee. None when it does not price."""
    legs = [(short, -1), (long, 1)]
    p = legbars.structure_prices(legs)
    if p is None:
        return None
    width = abs(short["strike"] - long["strike"])
    credit = p["working"]
    loss = width - credit
    return {
        "long": long["strike"],
        "long_option": long.get("option"),
        "long_delta": round(long["delta"], 4),
        "width": round(width, 4),
        "credit": credit,
        "credit_mid": p["mid"],
        "credit_width": round(credit / width, 4) if width else None,
        "max_loss": round(loss, 4),
        "credit_max_loss": round(credit / loss, 4) if loss > 0 else None,
        "passes": legbars.structure_passes(legs, bars) if bars else None,
        "trade": trade_terms(symbol, short["right"], short["strike"], width, credit),
    }


def width_table(
    symbol: str, short: dict, pool: list[dict], move: float | None, bars: dict | None
) -> list[dict]:
    """The spread at each declared width: `STEP_WIDTHS` listed strikes beyond the short, and the
    listed strike nearest `MOVE_WIDTHS` of the move beyond it (the nearer on a tie). A width the chain
    does not reach, or that lands on the short itself, is a row with no figures."""
    out = []
    far = beyond(pool, short)
    for n in STEP_WIDTHS:
        s = spread(symbol, short, far[n - 1], bars) if len(far) >= n else None
        out.append({"unit": "strikes", "size": n, **(s or {})})
    sign = -1 if short["right"] == "P" else 1
    for f in MOVE_WIDTHS:
        s = None
        if move and far:
            target = short["strike"] + sign * f * move
            pick = min(far, key=lambda o: (abs(o["strike"] - target), abs(o["strike"] - short["strike"])))
            s = spread(symbol, short, pick, bars)
        out.append({"unit": "move", "size": f, **(s or {})})
    return out


def pick_width(symbol: str, short: dict, pool: list[dict], bars: dict | None) -> dict | None:
    """The user's rule: the widest long beyond the short whose working credit is inside
    `CREDIT_SHARE` of the width; None when no listed width lands there."""
    lo, hi = CREDIT_SHARE
    best = None
    for o in beyond(pool, short):
        s = spread(symbol, short, o, bars)
        if s and s["credit_width"] is not None and lo <= s["credit_width"] <= hi:
            best = s
    return best


def _short_info(short: dict, spot: float, dte: int) -> dict:
    """The sold option. `prob_past` is the model's chance of ending past its strike (`bs.prob_itm` on its
    own IV), not its delta."""
    p = bs.prob_itm(spot, short["strike"], dte / 365.0, short["iv"], short["right"], incomerules.RATE)
    return {
        "strike": short["strike"],
        "option": short.get("option"),
        "delta": round(short["delta"], 4),
        "iv": round(short["iv"], 4),
        "bid": short.get("bid"),
        "ask": short.get("ask"),
        "prob_past": None if p is None else round(p, 4),
    }


def select(
    symbol: str,
    dte: int,
    name: str,
    side: str,
    row_setups: list[str],
    priced: list[dict],
    spot: float,
    bars: dict | None,
    credit_share_pick: dict | None,
    short40: dict,
) -> dict | None:
    """One selection's pick for a row: {short, spread} or None when the row is not its kind or the chain
    does not reach. `credit-share` reuses the row's own pick (its short is the row's)."""
    from . import incomelists

    sel = SELECTIONS[name]
    if sel["setups"] is None:
        return (
            None
            if credit_share_pick is None
            else {"short": _short_info(short40, spot, dte), **credit_share_pick}
        )
    if side != sel["side"] or not any(x in sel["setups"] for x in row_setups):
        return None
    short = incomelists.within(
        incomelists.nearest(priced, side, sel["short_delta"], spot), sel["short_delta"]
    )
    if not short:
        return None
    far = beyond(priced, short)
    if len(far) < sel["steps"]:
        return None
    sp = spread(symbol, short, far[sel["steps"] - 1], bars)
    return None if sp is None else {"short": _short_info(short, spot, dte), **sp}


def build_rows(
    sym: str,
    entry: dict,
    signals: list[dict],
    priced: list[dict],
    session: str,
    kind: str | None,
    bars: dict | None,
    leveraged: str | None = None,
    fair: dict | None = None,
) -> tuple[list[dict], list[str]]:
    """(rows, drop reasons) for one name: a row per side its fresh entries call for. `priced` is the
    `cs` block's options, priced (`incomelists.priced`)."""
    from . import incomelists

    cs = entry.get("cs") or {}
    spot = float(entry["spot"])
    sides = sorted({s["side"] for s in signals})
    rows, drops = [], []
    for side in sides:
        short = incomelists.within(incomelists.nearest(priced, side, SHORT_DELTA, spot), SHORT_DELTA)
        if short is False:
            drops.append("no short within the delta tolerance")
            continue
        if short is None:
            drops.append("no priced option out of the money")
            continue
        vol = entry.get("iv_index") or (entry.get("hv_30") or 0) / 100.0 or None
        move = expected_move(spot, vol, int(cs["dte"]))
        widths = width_table(sym, short, priced, move, bars)
        # A row no width of which can be traded as one order is a name the user would never trade
        # (2026-10-27): no row. A reading from before the bars carries no verdict and keeps its rows.
        if bars and not any(w.get("passes") for w in widths):
            drops.append("no width passes the leg bars")
            continue
        ex = entry.get("ex_dividend_date")
        rows.append(
            {
                "symbol": sym,
                "type": kind,
                "spread": "put" if side == "P" else "call",
                "setups": [s["setup"] for s in signals if s["side"] == side],
                "signals": [s for s in signals if s["side"] == side],
                "conflict": len(sides) > 1,
                "spot": round(spot, 4),
                "expiry": cs["expiry"],
                "dte": cs["dte"],
                # "28-63" when no monthly fell 30-45 days out: outside the window item 17 studied.
                "window": cs.get("window") or "30-45",
                "move": None if move is None else round(move, 4),
                "short": _short_info(short, spot, int(cs["dte"])),
                "pick": (pick := pick_width(sym, short, priced, bars)),
                "selections": {
                    name: select(
                        sym,
                        int(cs["dte"]),
                        name,
                        side,
                        [x["setup"] for x in signals if x["side"] == side],
                        priced,
                        spot,
                        bars,
                        pick,
                        short,
                    )
                    for name in SELECTIONS
                },  # fmt: skip
                "widths": widths,
                "earnings": incomelists.earnings_state(entry, session, cs["expiry"], kind),
                "earnings_date": entry.get("earnings_date"),
                "earnings_estimated": entry.get("earnings_estimated"),
                # A short call across an ex-date can be assigned early for the dividend: flagged.
                "ex_dividend": incomelists.ex_dividend_state(ex, session, cs["expiry"])
                if side == "C"
                else None,
                "ex_dividend_date": ex if side == "C" else None,
                "iv_index": entry.get("iv_index"),
                "leveraged": leveraged,
                **incomelists.fair_fields(fair),
            }
        )
    return rows, drops


def rule() -> dict[str, Any]:
    """What the list's rows were built by, for the file."""
    return {
        "setups": SPREAD_SIDE,
        "recent_sessions": RECENT,
        "short_delta": SHORT_DELTA,
        "delta_tolerance": incomerules.DELTA_TOLERANCE,
        "credit_share": CREDIT_SHARE,
        "step_widths": STEP_WIDTHS,
        "move_widths": MOVE_WIDTHS,
        # The most one spread may lose before the console hides it, until its reader moves the limit. It
        # filters the page and never this list: every row is built.
        "max_loss": jadelizard.MAX_LOSS,
        "price": "working (halfway between the mid and the natural fill)",
        "tested": TESTED,
        "selections": {k: {"label": v["label"], "rule": v["rule"]} for k, v in SELECTIONS.items()},
    }
