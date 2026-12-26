"""Income trades from our own universe, sized to the account (portfolio-guidance-plan (archived), 4).

A pure function of the evening `income` reading the snapshot carries (`fetch_screener_greeks.py
income`: every tradable name's cycle-monthly chain, quoted in regular hours, with its earnings dates,
beta and stress move) and the portfolio reading manage has already made of the book. For each name it
builds the structures the suite's screener rules describe, keeps the ones whose every leg is quoted,
liquid by the leg bars (`cherrypick.core.legbars`: one option as a leg, a spread as one order) and
clear of an earnings report, and gives each a QUANTITY: the largest that clears every cap, with the
cap that stops it named.

The structures, the Screeners lists' rules from 2026-10-19 (before, the vendor's as `packages/technicals`
`screeners.py` reproduced them: a 0.40-delta put and a 0.165-delta call, which the delta studies
measured as worse), on the user's cycle monthly:

- a **short put** at the strike nearest `short_put_delta` (0.16);
- a **put credit spread**: short the out-of-the-money strike nearest `spread_short_delta` (0.20), long
  the strike nearest `spread_long_delta` (0.10) beyond it, held to expiry; a **call credit spread**
  the same way only with `call_spreads` on (off by default). From 2026-10-22: the credit-spread
  studies (edge-hypotheses items 14-16) found no short delta, direction signal or exit with an edge
  after costs, and this was the least-bad cell; the first strike out of the money manage used before
  tested worst, and closing at half the credit tested worse than holding. So each spread carries its
  odds (`odds`) and says it has no tested edge. `spread_min_credit` (0 by default) is a floor on the
  working credit as a share of the width; a third, before, admitted only near-the-money shorts;
- a **covered call** at the strike nearest `covered_call_delta` (0.16), on its OWN expiry: the
  reading's `cc` block (the monthly 30-45 days out, else the cycle monthly), only on a name the account
  holds at least 100 shares of, never more contracts than the shares cover. Shares already written
  against are spoken for: the calls still sellable are (shares - 100 x the short calls already open
  on the name) // 100, counting every expiry and every short call leg, including the short in a
  call spread or a diagonal whose long would cover it. That last part is deliberately cautious: a
  long call covers a short only at a strike and expiry the broker accepts, and in an IRA a spread
  needs its own approval, so the shares are never assumed free on the strength of a long. A name
  whose shares are all written against gets no covered call (counted in `excluded`). A call being
  sold to open and not yet filled (snapshot v10's `working_orders`, `pending_short_calls`) counts as
  written too; before v10 the snapshot has no orders and only filled calls are seen.

Deltas are Black-Scholes on each strike's own IV, solved from its mid, as the screener rules found.

The caps, each scaled by net liq, so the same rules size a larger account larger:

- **per-trade risk** -- what one unit can lose: a spread's max loss; a short put's STRESS loss, the
  name's own 1st-percentile move over the holding period at expiry, less the credit. The share is the
  structure's own in `per_trade_risk_pct_by_shape`, else the shared `per_trade_risk_pct`;
- **notional per name** -- a short put's strike x 100 against a share of net liq that depends on the
  account (a cash account or IRA secures it in full; margin does not, which is why leverage is held
  by notional, not buying power);
- **buying power** -- used after the trade under the cap the portfolio reading states (VIX-scaled on
  margin, the cash total on a cash account or IRA); on a cash account a short put's strike also stays
  under the stock-exposure cap and a spread's max loss under the spread-risk cap;
- **stress limit** -- while the book is past its stress limit (`portfolio.stress`, a cash account's)
  nothing new is sized: every trade waits, stating where the stress would stand with it on;
- **delta** -- the book's beta-weighted delta stays inside its band, or moves toward it;
- **theta** -- the book's theta stays under the band's ceiling;
- **concentration** -- the name stays under its share of the book's gross theta.

Buying power per unit follows the account kind the snapshot read: cash or an IRA secures a put at
its strike; Reg T margin takes the greater of 20% of the underlying less the out-of-the-money amount
plus the premium, and 10% of the strike plus the premium; portfolio margin is not modelled, and says
so. An unknown kind is sized as cash-secured, the cautious reading.

Every figure is modelled at mid, beside the working and natural prices; the credit floor alone is
tested at the working price. Nothing here places an order, and the evening reading is a day old
by the morning: re-quote before sending.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from cherrypick.core import fees as _fees
from cherrypick.core import jadelizard, legbars

from cherrypick.manage import portfolio as _portfolio
from cherrypick.manage import pricing
from cherrypick.manage import rules as _rules

MULTIPLIER = pricing.MULTIPLIER


def liquid(legs: list[tuple[dict, int]], bars: dict) -> bool:
    """One option by the reading's own verdict; a spread as one order (`cherrypick.core.legbars`):
    its cost to trade against its credit, and each leg's open interest -- never leg by leg, where the
    cheap long's wide-in-percent spread failed a third of spreads that cost under 10% to trade."""
    if len(legs) == 1:
        return bool(legs[0][0].get("passes"))
    return legbars.structure_passes(legs, bars)


def _f(value: Any) -> float | None:
    return _portfolio._f(value)


# --------------------------------------------------------------------------- one name's chain
def priced_options(entry: dict[str, Any], session: date, rate: float) -> list[dict[str, Any]]:
    """The name's quoted options with mid, IV solved from it, and model greeks. An option without a
    two-sided quote, or whose mid no vol can price, is left out."""
    spot, dte = _f(entry.get("spot")), entry.get("dte")
    if not spot or not dte or dte <= 0:
        return []
    years = dte / 365.0
    out = []
    for o in entry.get("options") or []:
        bid, ask, k = _f(o.get("bid")), _f(o.get("ask")), _f(o.get("strike"))
        if (
            bid is None
            or ask is None
            or ask < bid
            or ask <= 0
            or k is None
            or o.get("right") not in ("C", "P")
        ):
            continue
        mid = (bid + ask) / 2.0
        if mid <= 0:
            continue
        iv = pricing.implied_vol(spot, k, years, mid, o["right"], rate)
        g = pricing.greeks(spot, k, years, iv, o["right"], rate) if iv else None
        if g is None:
            continue
        out.append({**o, "strike": k, "bid": bid, "ask": ask, "mid": mid, "iv": iv, **g})
    return out


def _nearest(options: list[dict], right: str, target: float, where=lambda o: True) -> dict | None:
    pool = [o for o in options if o["right"] == right and where(o)]
    return min(pool, key=lambda o: abs(abs(o["delta"]) - target)) if pool else None


# An order still able to fill. The broker's day list also holds the day's filled, cancelled, expired
# and rejected orders, which are either in the positions already or never will be.
WORKING = {"Received", "Routed", "In Flight", "Live", "Contingent", "Cancel Requested", "Replace Requested"}
_OCC_RIGHT = re.compile(r"\d{6}([CP])\d{8}\s*$")


def pending_short_calls(orders: list[dict[str, Any]] | None) -> dict[str, float]:
    """{underlying: call contracts being sold to open on a working order, not yet filled}."""
    out: dict[str, float] = {}
    for o in orders or []:
        if o.get("status") not in WORKING:
            continue
        und = str(o.get("underlying_symbol") or "").upper()
        for leg in o.get("legs") or []:
            m = _OCC_RIGHT.search(str(leg.get("symbol") or ""))
            if not m or m.group(1) != "C" or leg.get("action") != "Sell to Open":
                continue
            left = _f(leg.get("remaining_quantity"))
            qty = left if left is not None else _f(leg.get("quantity")) or 0.0
            if und and qty:
                out[und] = out.get(und, 0.0) + qty
    return out


def uncovered_shares(shares: float, short_calls: float) -> float:
    """Shares not already written against: each short call open on the name ties up 100."""
    return shares - 100 * short_calls


ALL_KINDS = frozenset({"short_put", "put_spread", "call_spread", "covered_call"})


def structures(
    entry: dict[str, Any],
    options: list[dict],
    cfg: dict[str, Any],
    shares: float,
    short_calls: float = 0.0,
    kinds: frozenset[str] = ALL_KINDS,
) -> list[dict]:
    """Every structure the rules build on this name, legs as (option, signed quantity per unit), of
    the `kinds` asked for. `short_calls` is the count of short call contracts already open on the
    name, every one of which takes 100 shares out of what a covered call may be written against."""
    spot = _f(entry.get("spot")) or 0.0
    out = []
    tol = float(cfg.get("delta_tolerance", 1.0))

    def near_enough(o: dict | None, target: float) -> dict | None:
        return o if o is not None and abs(abs(o["delta"]) - target) <= tol + 1e-9 else None

    sp = (
        near_enough(_nearest(options, "P", float(cfg["short_put_delta"])), float(cfg["short_put_delta"]))
        if "short_put" in kinds
        else None
    )
    if sp:
        out.append({"kind": "short_put", "legs": [(sp, -1)]})
    for right in ("P", "C"):
        if ("put_spread" if right == "P" else "call_spread") not in kinds:
            continue
        if right == "C" and not cfg.get("call_spreads", True):
            continue
        out_of_money = (lambda o: o["strike"] < spot) if right == "P" else (lambda o: o["strike"] > spot)
        target = cfg.get("spread_short_delta")
        if target is None:  # a ruleset from before 2026-10-22: the first strike out of the money
            # (the at-the-money strike counted, as it always did)
            at_or_out = (lambda o: o["strike"] <= spot) if right == "P" else (lambda o: o["strike"] >= spot)
            otm = [o for o in options if o["right"] == right and at_or_out(o)]
            if not otm:
                continue
            short = (
                max(otm, key=lambda o: o["strike"]) if right == "P" else min(otm, key=lambda o: o["strike"])
            )
        else:
            short = near_enough(_nearest(options, right, float(target), out_of_money), float(target))
            if short is None:
                continue
        k_short = short["strike"]
        beyond = (
            (lambda o, k=k_short: o["strike"] < k) if right == "P" else (lambda o, k=k_short: o["strike"] > k)
        )
        long_ = _nearest(options, right, float(cfg["spread_long_delta"]), beyond)
        if long_:
            out.append(
                {"kind": "put_spread" if right == "P" else "call_spread", "legs": [(short, -1), (long_, 1)]}
            )
    free = uncovered_shares(shares, short_calls)
    if free >= 100 and "covered_call" in kinds:
        cc = near_enough(
            _nearest(options, "C", float(cfg["covered_call_delta"]), lambda o: o["strike"] > spot),
            float(cfg["covered_call_delta"]),
        )
        if cc:
            out.append({"kind": "covered_call", "legs": [(cc, -1)], "max_units": int(free // 100)})
    return out


def fitted_spread(
    options: list[dict],
    short: dict,
    max_loss_cap: float,
    min_credit_share: float,
    was: str,
    narrower_than: float | None = None,
) -> dict | None:
    """The nearest version that fits: a credit spread on `short`'s strike whose long is the WIDEST
    listed strike beyond it that keeps one unit's max loss under `max_loss_cap` and the credit at
    least `min_credit_share` of the width. A short put or a spread the rule built too wide for the
    account becomes this; None when no listed long fits.

    For a spread, `narrower_than` is its own width and the version offered is strictly narrower: a
    spread already under the per-trade cap (stopped by how full the book is) would otherwise be
    "fitted" to a WIDER one that risks more, which is not a smaller version of anything."""
    right = short["right"]
    beyond = [
        o
        for o in options
        if o["right"] == right
        and (o["strike"] < short["strike"] if right == "P" else o["strike"] > short["strike"])
    ]
    best = None
    for o in sorted(beyond, key=lambda o: abs(o["strike"] - short["strike"])):
        width = abs(o["strike"] - short["strike"])
        if narrower_than is not None and width >= narrower_than - 1e-9:
            break
        credit = short["mid"] - o["mid"]
        working = credit - ((short["ask"] - short["bid"]) + (o["ask"] - o["bid"])) / 4.0
        if working < min_credit_share * width or (width - credit) * MULTIPLIER > max_loss_cap:
            continue
        best = o
    if best is None:
        return None
    return {
        "kind": "put_spread" if right == "P" else "call_spread",
        "legs": [(short, -1), (best, 1)],
        "alternative_to": was,
    }


# --------------------------------------------------------------------------- one unit
def unit(
    s: dict[str, Any], entry: dict[str, Any], account_kind: str, scale: float | None
) -> dict[str, Any] | None:
    """Per-unit economics of a structure, or None when it fails its own rule (a spread under the
    minimum credit). Signed cash: a credit received is +."""
    legs = s["legs"]
    spot = _f(entry.get("spot")) or 0.0
    credit = -sum(q * o["mid"] for o, q in legs)  # per share
    natural = -sum(q * (o["ask"] if q > 0 else o["bid"]) for o, q in legs)
    # The price a patient order is modelled to get (`cherrypick.core.legbars`): halfway from the mid
    # to the natural fill. The credit floor is tested there, never at the mid alone.
    working = (credit + natural) / 2.0
    stress = entry.get("stress") or {}
    kind = s["kind"]
    if kind in ("put_spread", "call_spread"):
        width = abs(legs[0][0]["strike"] - legs[1][0]["strike"])
        max_loss = (width - credit) * MULTIPLIER
        bp = max_loss
        stress_loss = max_loss  # defined: the worst case is the stress case
        notional = max_loss
    elif kind == "short_put":
        k = legs[0][0]["strike"]
        width = None
        max_loss = (k - credit) * MULTIPLIER
        notional = k * MULTIPLIER
        if account_kind == "margin":
            otm = max(spot - k, 0.0)
            bp = max(0.20 * spot - otm + credit, 0.10 * k + credit) * MULTIPLIER
        elif account_kind == "portfolio_margin":
            bp = None
        else:
            bp = (k - credit) * MULTIPLIER
        p01 = _f(stress.get("p01"))
        stress_loss = (
            None if p01 is None else max(k - spot * (1.0 + p01), 0.0) * MULTIPLIER - credit * MULTIPLIER
        )
    else:  # covered call on held shares: the shares secure it; their risk is already in the book
        width = None
        max_loss = None
        notional = 0.0
        bp = 0.0
        stress_loss = 0.0
    if kind in ("put_spread", "call_spread") and width and working < s.get("min_credit_share", 0.0) * width:
        return None
    theta = sum(q * MULTIPLIER * o["theta"] for o, q in legs)
    delta = sum(q * MULTIPLIER * o["delta"] for o, q in legs)
    gamma = sum(q * MULTIPLIER * o["gamma"] for o, q in legs)
    return {
        "kind": kind,
        "shape": SHAPES[kind],
        "credit": credit,
        "natural": natural,
        "working": working,
        "width": width,
        "max_loss": max_loss,
        "bp": bp,
        "stress_loss": stress_loss,
        "notional": notional,
        "theta": theta,
        "bwd": delta * scale if scale is not None else None,
        "gamma_bench": gamma * scale * scale if scale is not None else None,
    }


# --------------------------------------------------------------------------- sizing
def account_basis(account_type: dict[str, Any] | None) -> str:
    """'cash' (a cash account or IRA, and an unknown one), 'margin' or 'portfolio_margin'."""
    kind = str((account_type or {}).get("margin_or_cash") or "").lower()
    name = str((account_type or {}).get("type_name") or "").lower()
    if "ira" in name or kind in ("cash", ""):
        return "cash"
    if "portfolio" in kind or "portfolio" in name:
        return "portfolio_margin"
    return "margin"


# The caps that measure how full the book already is, not the trade: a candidate stopped by one of
# these is WAITING -- it fits once positions close and free the room.
SPREADS = frozenset({"put_spread", "call_spread"})
#: Each structure's name in `shapes.NAMES`, which the per-shape risk caps are keyed by.
SHAPES = {
    "short_put": "naked put",
    "put_spread": "credit spread",
    "call_spread": "credit spread",
    "covered_call": "covered call",
}
#: The book past its stress limit (`portfolio.stress`): nothing new is sized until it is back inside.
STRESS_LIMIT = "stress limit"
ROOM_CAPS = frozenset(
    {STRESS_LIMIT, "buying power", "stock exposure", "spread risk", "theta ceiling", "expiry concentration"}
)


def over_stress(book: dict[str, Any]) -> bool:
    """Whether the book is past its stress limit. A margin account has no stress band, so never."""
    return ((book.get("bands") or {}).get("stress") or {}).get("inside") is False


def stress_after(
    legs: list[tuple[dict, int]], entry: dict[str, Any], units: int, book: dict[str, Any], rate: float
) -> float | None:
    """The book's stress as a share of net liq with `units` of this trade added: its legs repriced under
    the book's own shock (the benchmark's move x the name's beta, IVs up, term-weighted). None with no
    stress band, or for a name with no beta."""
    band = (book.get("bands") or {}).get("stress") or {}
    net_liq, pnl = book.get("net_liq"), band.get("pnl")
    spot, beta, dte = _f(entry.get("spot")), _f(entry.get("beta")), entry.get("dte")
    if not net_liq or pnl is None or not spot or beta is None or not dte:
        return None
    row = {
        "spot": spot,
        "legs": [
            {
                "right": o["right"],
                "strike": o["strike"],
                "quantity": q * units,
                "dte": dte,
                "years": dte / 365.0,
                "iv": o["iv"],
            }
            for o, q in legs
        ],
    }
    moved = spot * (1.0 + beta * band["move"])
    adds = _portfolio.name_pnl(row, moved, rate, band["iv_shift"], 0.0, True)
    return round((pnl + adds) / net_liq, 4)


def _bp_cap(book: dict[str, Any], cfg: dict[str, Any]) -> float:
    """The buying-power ceiling as a share of net liq: the portfolio reading's band (VIX-scaled on
    margin, the cash total on a cash account), else the configured fallback."""
    cap = ((book.get("bands") or {}).get("buying_power") or {}).get("high")
    return float(cfg["max_buying_power_pct"]) if cap is None else float(cap)


def _band_theta(reading: dict[str, Any]) -> float:
    """The theta the band reads -- without the legs about to expire -- for the book or one name's
    row; the whole figure on a reading written before the two were split."""
    held = reading.get("theta_ex_front")
    return float(held if held is not None else reading.get("theta") or 0.0)


def if_room(
    u: dict[str, Any],
    book: dict[str, Any],
    underlying: str,
    cfg: dict[str, Any],
    basis: str,
    max_units: int,
) -> dict[str, Any] | None:
    """A waiting candidate's size once the book has room (ROOM_CAPS set aside), with where taking it
    TODAY would leave the account: buying power used after it against the VIX-scaled cap, graded
    `ok` (under the cap), `over` (within `bp_warn_over` of it) or `far_over`, and the book's theta
    after it against the theta ceiling. None when even room would not size a unit."""
    units, binding = size(u, book, underlying, cfg, basis, max_units, room=True)
    net_liq = book.get("net_liq")
    if units < 1 or not net_liq:
        return None
    cap = _bp_cap(book, cfg)
    used = book.get("buying_power_used")
    bp_after = (used + units * u["bp"]) / net_liq if used is not None and u["bp"] is not None else None
    if bp_after is None:
        level = None
    elif bp_after <= cap:
        level = "ok"
    elif bp_after <= cap + float(cfg.get("bp_warn_over", 0.10)):
        level = "over"
    else:
        level = "far_over"
    theta_hi = ((book.get("bands") or {}).get("theta") or {}).get("high")
    theta_after = (_band_theta(book) + units * u["theta"]) / net_liq
    return {
        "units": units,
        "binding": binding,
        "bp_after_pct": None if bp_after is None else round(bp_after, 4),
        "bp_cap_pct": round(cap, 4),
        "bp_level": level,
        "theta_after_pct": round(theta_after, 5),
        "theta_ceiling_pct": theta_hi,
        "theta_over": theta_hi is not None and theta_after > theta_hi,
    }


def size(
    u: dict[str, Any],
    book: dict[str, Any],
    underlying: str,
    cfg: dict[str, Any],
    basis: str,
    max_units: int,
    room: bool = False,
    expiry_full: bool = False,
) -> tuple[int, str | None]:
    """(units, binding cap): the largest count that clears every cap, and the cap the next unit
    breaks (None when `max_units` itself is what stops it). With `room`, the caps that measure how
    full the book already is (ROOM_CAPS: buying power, the theta ceiling, an expiry already over its
    share) are set aside: the size the trade would take once the book has room for it.
    `expiry_full`: the trade's expiry already holds more downside than `portfolio.expiry_concentration`
    allows (`portfolio.expiry_over`)."""
    net_liq = book.get("net_liq")
    if not net_liq:
        return 0, "no net liq"
    used = book.get("buying_power_used")
    bp_cap = _bp_cap(book, cfg)
    band = (book.get("bands") or {}).get("delta") or {}
    theta_hi = ((book.get("bands") or {}).get("theta") or {}).get("high")
    theta = _band_theta(book)
    bwd = book.get("bwd")
    row = next((x for x in book.get("underlyings") or [] if x["underlying"] == underlying), None)
    name_theta = _band_theta(row or {})
    # One name's share of the theta the account may CARRY (the band's ceiling in dollars), not of
    # what it carries now: against the book as it is, the first trade in an empty book is 100% of it.
    name_theta_cap = (
        float(cfg["max_name_theta_share"]) * (theta_hi if theta_hi is not None else 0.003) * net_liq
    )
    notional_pct = float(cfg["notional_per_name_pct"]["margin" if basis != "cash" else "cash"])
    risk_pct = _rules.per_trade_risk_pct(cfg, u["shape"])
    # A cash account's two parts of buying power (`portfolio.cash_bands`, absent on margin): a short
    # put adds its strike to the stock the account can be made to own, a spread its max loss to what
    # spreads hold.
    stock = (book.get("bands") or {}).get("stock_exposure") or {}
    spread = (book.get("bands") or {}).get("spread_risk") or {}

    stressed = over_stress(book)

    def over(b: dict[str, Any], adds: float) -> bool:
        if b.get("high") is None or b.get("value") is None:
            return False
        return b["value"] * net_liq + adds > b["high"] * net_liq

    def breaks(n: int) -> str | None:
        if u["stress_loss"] is None:
            return "no stress reading"
        if n * u["stress_loss"] > risk_pct * net_liq:
            return "per-trade risk"
        if n * u["notional"] > notional_pct * net_liq:
            return "notional per name"
        if not room and stressed:
            return STRESS_LIMIT
        if not room and u["bp"] is not None and used is not None and used + n * u["bp"] > bp_cap * net_liq:
            return "buying power"
        if not room and u.get("kind") == "short_put" and over(stock, n * u["notional"]):
            return "stock exposure"
        if not room and u.get("kind") in SPREADS and u["bp"] is not None and over(spread, n * u["bp"]):
            return "spread risk"
        if not room and expiry_full:
            return "expiry concentration"
        if (
            bwd is not None
            and u["bwd"] is not None
            and band.get("low") is not None
            and band.get("high") is not None
        ):
            after = bwd + n * u["bwd"]
            lo, hi = band["low"], band["high"]
            inside_after = lo <= after <= hi
            closer = abs(after - min(max(after, lo), hi)) < abs(bwd - min(max(bwd, lo), hi))
            if not inside_after and not closer:
                return "delta band"
        if not room and theta_hi is not None and (theta + n * u["theta"]) / net_liq > theta_hi:
            return "theta ceiling"
        if n * u["theta"] > 0 and name_theta + n * u["theta"] > name_theta_cap:
            return "concentration"
        return None

    n = 0
    while n < max_units:
        reason = breaks(n + 1)
        if reason:
            return n, reason
        n += 1
    return n, None


def spread_odds(s: dict[str, Any], u: dict[str, Any], underlying: str) -> dict[str, Any] | None:
    """A credit spread's odds at entry, to judge the reward against the risk -- none of it an edge:
    - `p_loss`: the chance it finishes past its break-even, read from the legs' deltas (a delta is
      about the chance an option finishes in the money), the break-even's interpolated between the
      short's and the long's;
    - `p_max_loss`: about the long's delta, the chance both legs finish in the money;
    - `break_even`: the short strike less (a put) or plus (a call) the working credit;
    - `entry_cost`: what getting in costs over the mid, whole-position dollars -- the working price's
      concession plus the opening fees -- and `entry_cost_share` of the credit at the mid. Held to
      expiry there is nothing more to pay unless a leg settles in the money ($5 a leg).
    None for anything but a two-leg credit spread."""
    if s["kind"] not in ("put_spread", "call_spread") or len(s["legs"]) != 2:
        return None
    (short, _), (long_, _) = s["legs"]
    ks, kl = float(short["strike"]), float(long_["strike"])
    ds, dl = abs(float(short["delta"])), abs(float(long_["delta"]))
    working = u["working"]
    be = ks - working if s["kind"] == "put_spread" else ks + working
    width = abs(ks - kl)
    frac = min(max((abs(ks - be)) / width, 0.0), 1.0) if width else 0.0
    p_loss = ds + (dl - ds) * frac
    cost = (u["credit"] - working) * MULTIPLIER + _fees.ic_open_fee(underlying, 1, legs=2, sell_legs=1)
    credit_cash = u["credit"] * MULTIPLIER
    return {
        "p_loss": round(p_loss, 3),
        "p_max_loss": round(dl, 3),
        "break_even": round(be, 2),
        "entry_cost": round(cost, 2),
        "entry_cost_share": round(cost / credit_cash, 3) if credit_cash > 0 else None,
    }


def _describe(
    s: dict[str, Any],
    u: dict[str, Any],
    entry: dict[str, Any],
    underlying: str,
    units: int,
    binding: str | None,
    risk_cap_pct: float,
) -> dict[str, Any]:
    return {
        "odds": spread_odds(s, u, underlying),
        "underlying": underlying,
        "kind": s["kind"],
        "alternative_to": s.get("alternative_to"),
        "expiry": entry.get("expiry"),
        "dte": entry.get("dte"),
        "spot": entry.get("spot"),
        "legs": [
            {
                "option": o.get("option"),
                "strike": o["strike"],
                "right": o["right"],
                "quantity": q,
                "bid": o["bid"],
                "ask": o["ask"],
                "mid": round(o["mid"], 4),
                "delta": round(o["delta"], 3),
                "iv": round(o["iv"], 4),
            }
            for o, q in s["legs"]
        ],
        "units": units,
        "binding": binding,
        "risk_cap_pct": risk_cap_pct,
        "per_unit": {
            "credit": round(u["credit"], 2),
            "natural": round(u["natural"], 2),
            "working": round(u["working"], 2),
            "cash": round(u["credit"] * MULTIPLIER, 2),
            "max_loss": None if u["max_loss"] is None else round(u["max_loss"], 2),
            "buying_power": None if u["bp"] is None else round(u["bp"], 2),
            "stress_loss": None if u["stress_loss"] is None else round(u["stress_loss"], 2),
            "theta": round(u["theta"], 2),
            "bwd": None if u["bwd"] is None else round(u["bwd"], 2),
        },
        "theta_per_bp": round(u["theta"] / u["bp"], 5) if u["bp"] else None,
        "earnings_date": entry.get("earnings_date"),
        # A fund reports no earnings, so its missing date is none, not unknown. A reading from before
        # the income file carried `fund` leaves it unknown.
        "earnings_unknown": entry.get("earnings_date") is None and entry.get("fund") is not True,
        "fund": entry.get("fund"),
        "beta": entry.get("beta"),
    }


# --------------------------------------------------------------------------- the whole list
def views(entry: dict[str, Any]) -> list[tuple[dict[str, Any], frozenset[str]]]:
    """(the chain a structure is built on, the kinds built there). The covered call has its own
    expiry where the reading carries one (`cc`, from 2026-10-19), with its own options and stress
    move; a reading without it writes the call on the cycle monthly, as before."""
    cc = entry.get("cc")
    if not cc:
        return [(entry, ALL_KINDS)]
    cc_entry = {
        **entry,
        "expiry": cc.get("expiry"),
        "dte": cc.get("dte"),
        "stress": cc.get("stress"),
        "options": cc.get("options") or [],
    }
    return [(entry, ALL_KINDS - {"covered_call"}), (cc_entry, frozenset({"covered_call"}))]


def screen_fit(
    entry: dict[str, Any],
    options: list[dict],
    cfg: dict[str, Any],
    basis: str,
    available: float | None,
    held: float,
    written: float,
) -> dict[str, Any]:
    """Whether the Screeners lists' trades on this name fit the account (packages/manage/README.md),
    for the console to badge them: account-blind lists, judged here where the account's rules live.

    - `short_put`: {strike: {bp, fits}} for every out-of-the-money put within the lists' delta
      tolerance of `short_put_delta` -- the list picks one of them from the same chain, and a strike
      map keeps the two from disagreeing over which. `bp` is one contract's buying power on this
      account (cash-secured, or Reg T), `fits` whether it is within the buying power available now.
      Neither earnings nor liquidity is judged here: the lists show those themselves.
    - `covered_call`: the calls the held shares still cover (shares not already written against).
    - `jade_lizard` is added by the caller from the `cs` chain (`lizard_fit`)."""
    target, tol = float(cfg["short_put_delta"]), float(cfg.get("delta_tolerance", 1.0))
    spot = _f(entry.get("spot")) or 0.0
    puts: dict[str, dict[str, Any]] = {}
    for o in options:
        if o["right"] != "P" or o["strike"] >= spot or abs(abs(o["delta"]) - target) > tol + 1e-9:
            continue
        u = unit({"kind": "short_put", "legs": [(o, -1)]}, entry, basis, None)
        bp = None if u is None or u["bp"] is None else round(u["bp"], 2)
        puts[f"{o['strike']:g}"] = {
            "bp": bp,
            "fits": None if bp is None or available is None else bp <= available,
        }
    return {"short_put": puts, "covered_call": int(uncovered_shares(held, written) // 100)}


def lizard_fit(
    entry: dict[str, Any], options: list[dict], tol: float, basis: str, available: float | None
) -> dict[str, dict[str, Any]]:
    """The jade lizard list's form for this account, by put strike on the `cs` chain (the list's
    30-45 day monthly): {strike: {cash_required, bp, form}} for every out-of-the-money put within
    `tol` of the lizard's put delta (`cherrypick.core.jadelizard`).

    - A margin or portfolio-margin account always takes `defined`, the put-spread form (user
      2026-12-13): the broker's margin hold on the naked put is stricter than Reg T, so no estimate.
    - A cash account or an IRA takes `classic` when the cash-secured hold, (strike - credit + call
      width) x 100 on the call spread the list picks (`jadelizard.best_call`), is within the buying
      power available, else `defined`. No call spread clears the width: no entry. Unknown buying
      power: `form` None. `bp` is that hold."""
    spot = _f(entry.get("spot")) or 0.0
    calls = jadelizard.calls_above(options, spot)
    out: dict[str, dict[str, Any]] = {}
    for o in options:
        if (
            o["right"] != "P"
            or o["strike"] >= spot
            or abs(abs(o["delta"]) - jadelizard.PUT_DELTA) > tol + 1e-9
        ):
            continue
        classic = jadelizard.best_call(o, None, calls, None)
        if classic is None:
            continue
        need = classic["cash_required"]
        if basis in ("margin", "portfolio_margin"):
            form = "defined"
        elif available is None:
            form = None
        else:
            form = "classic" if need <= available else "defined"
        out[f"{o['strike']:g}"] = {"cash_required": need, "bp": need, "form": form}
    return out


def debit_spread_budget(
    net_liq: float | None, available: float | None, cfg: dict[str, Any]
) -> dict[str, Any]:
    """What one debit spread may cost on this account, for the Screeners debit-spread list: the
    `debit spread` per-trade cap of net liq, and never more than the buying power available. `dollars`
    is None when either is unknown. A debit is the whole of the trade's risk and of its buying power,
    so the two caps are read against one figure. One trade's size only: how full the book is, the delta
    and theta bands and a name already held are not judged."""
    pct = _rules.per_trade_risk_pct(cfg, "debit spread")
    cap = None if net_liq is None else round(pct * net_liq, 2)
    dollars = None if cap is None or available is None else round(max(min(cap, available), 0.0), 2)
    return {"cap_pct": pct, "cap": cap, "available_bp": available, "dollars": dollars}


def earnings_bp(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """The buying power the account's earnings trades (`earnings_trade`: held for a report and closed
    after the call, so a few days at most) tie up, for sizing as if it were already free.

    The broker states buying power for the account only, so a trade's is its defined-risk max loss
    from open (`profile.max_loss_from_open`): a credit spread's width less its credit, a debit trade's
    debit -- what a cash account, an IRA or Reg T holds against a defined-risk position. Modelled at
    the nearest expiry where the trade is a diagonal. A trade with no bounded max loss is `unpriced`,
    and the total is then None, never a partial sum."""
    ids, unpriced, total = [], [], 0.0
    for t in trades:
        if not t.get("earnings_trade"):
            continue
        ids.append(t.get("trade_id"))
        p = t.get("profile") or {}
        loss = p.get("max_loss_from_open")
        if loss is None or p.get("unbounded_low") or p.get("unbounded_high"):
            unpriced.append(t.get("trade_id"))
        else:
            total += max(-float(loss), 0.0)
    return {"trades": ids, "unpriced": unpriced, "dollars": None if unpriced else round(total, 2)}


def suggest(
    income: dict[str, Any] | None,
    book: dict[str, Any],
    trades: list[dict[str, Any]],
    session: date,
    rules: dict[str, Any],
    account_type: dict[str, Any] | None,
    benchmark_spot: float | None,
    orders: list[dict[str, Any]] | None = None,
    available_bp: float | None = None,
    ex_earnings: bool = True,
) -> dict[str, Any] | None:
    cfg = rules["portfolio"]["candidates"]
    if cfg.get("enabled") is False:
        return None
    budget = debit_spread_budget(book.get("net_liq"), available_bp, cfg)
    if not income or not income.get("symbols"):
        return {
            "error": (income or {}).get("error") or "the snapshot carries no income reading",
            "fits": [],
            "too_big": [],
            "debit_spread_budget": budget,
        }
    rate = float(rules["pricing"]["rate"])
    bars = {**legbars.LEG_BARS, **(income.get("bars") or {})}
    basis = account_basis(account_type)
    shares: dict[str, float] = {}
    short_calls: dict[str, float] = {}
    for t in trades:
        for leg in t.get("legs") or []:
            qty = float(leg.get("quantity") or 0.0)
            if leg.get("right") not in ("C", "P"):
                shares[t["underlying"]] = shares.get(t["underlying"], 0.0) + qty
            elif leg.get("right") == "C" and qty < 0:
                # Every short call, whatever its expiry or structure, ties up 100 shares.
                short_calls[t["underlying"]] = short_calls.get(t["underlying"], 0.0) - qty
    for und, qty in pending_short_calls(orders).items():
        short_calls[und] = short_calls.get(und, 0.0) + qty
    excluded: dict[str, int] = {}

    def drop(reason: str) -> None:
        excluded[reason] = excluded.get(reason, 0) + 1

    fits, too_big, waiting = [], [], []

    def _wait(row, u, sym, max_units) -> None:
        """A row sized to nothing by a cap on how full the book is: kept, with its size once there
        is room, for the waiting list."""
        if row["units"] >= 1 or row["binding"] not in ROOM_CAPS:
            return
        room = if_room(u, book, sym, cfg, basis, max_units)
        if room:
            row["if_room"] = room
            waiting.append(row)

    def _after(row, s, entry) -> None:
        """Where the book's stress would stand with the trade on, at its size or its size once there is
        room. A trade with neither would not be offered, so it states none."""
        units = row["units"] or (row.get("if_room") or {}).get("units") or 0
        row["stress_after_pct"] = stress_after(s["legs"], entry, units, book, rate) if units else None

    def _build(entry, options, kinds, sym, held, written, scale, full=False) -> None:
        for s in structures(entry, options, cfg, held, written, kinds):
            if not liquid(s["legs"], bars):
                drop("a leg is illiquid or unquoted")
                continue
            s["min_credit_share"] = float(cfg["spread_min_credit"])
            u = unit(s, entry, basis, scale)
            if u is None:
                drop("credit under the floor")
                continue
            max_units = int(s.get("max_units", cfg["max_units"]))
            units, binding = size(u, book, sym, cfg, basis, max_units, expiry_full=full)
            row = _describe(s, u, entry, sym, units, binding, _rules.per_trade_risk_pct(cfg, u["shape"]))
            if units >= 1:
                _after(row, s, entry)
                fits.append(row)
                continue
            _wait(row, u, sym, max_units)
            _after(row, s, entry)
            if s["kind"] in ("short_put", "put_spread", "call_spread"):
                # The nearest version that fits: the same short strike, the widest long under the
                # per-trade cap. Offered in the fits list itself when it sizes to a unit or more.
                # It is a credit spread whatever it was narrowed from, so it takes that shape's cap.
                spread_pct = _rules.per_trade_risk_pct(cfg, "credit spread")
                cap = spread_pct * (book.get("net_liq") or 0.0)
                min_share = float(cfg["spread_min_credit"])
                legs_ = s["legs"]
                own_width = (
                    abs(legs_[0][0]["strike"] - legs_[1][0]["strike"]) if s["kind"] != "short_put" else None
                )
                alt = fitted_spread(options, legs_[0][0], cap, min_share, s["kind"], own_width)
                same = alt and s["kind"] != "short_put" and alt["legs"][1][0] is s["legs"][1][0]
                if alt and not same and liquid(alt["legs"], bars):
                    alt["min_credit_share"] = min_share
                    au = unit(alt, entry, basis, scale)
                    if au is not None:
                        a_units, a_binding = size(
                            au, book, sym, cfg, basis, int(cfg["max_units"]), expiry_full=full
                        )
                        alt_row = _describe(alt, au, entry, sym, a_units, a_binding, spread_pct)
                        row["alternative"] = alt_row
                        if a_units >= 1:
                            fits.append(alt_row)
                        elif "if_room" not in row:
                            # Only when the trade itself does not wait: one trade, listed once.
                            _wait(alt_row, au, sym, int(cfg["max_units"]))
                        _after(alt_row, alt, entry)
            too_big.append(row)

    fit: dict[str, dict[str, Any]] = {}
    for sym, entry in sorted(income["symbols"].items()):
        # The verdict the reading was measured under (2026-10-27): only a name the user would trade,
        # its monthly options confirmed liquid, is a candidate. A reading from before carries none.
        if entry.get("liquidity", "tradable") != "tradable":
            drop("not tradable by the liquidity verdict")
            continue
        if entry.get("error"):
            drop("no chain")
            continue
        spot, beta = _f(entry.get("spot")), _f(entry.get("beta"))
        scale = beta * spot / benchmark_spot if beta is not None and spot and benchmark_spot else None
        held, written = shares.get(sym, 0.0), short_calls.get(sym, 0.0)
        if held >= 100 and uncovered_shares(held, written) < 100:
            drop("shares already written against")
        for view, kinds in views(entry):
            options = priced_options(view, session, rate)
            if view is entry:  # the cycle monthly, where the Screeners short put is picked
                fit[sym] = screen_fit(entry, options, cfg, basis, available_bp, held, written)
                cs = entry.get("cs")
                if cs:
                    cs_view = {
                        **entry,
                        "expiry": cs.get("expiry"),
                        "dte": cs.get("dte"),
                        "options": cs.get("options") or [],
                    }
                    fit[sym]["jade_lizard"] = lizard_fit(
                        cs_view,
                        priced_options(cs_view, session, rate),
                        float(cfg.get("delta_tolerance", 1.0)),
                        basis,
                        available_bp,
                    )
            exp, er = view.get("expiry"), view.get("earnings_date")
            if er and exp and session.isoformat() <= er <= exp:
                drop("earnings inside the trade")
                continue
            full = _portfolio.expiry_over(book, rules, view.get("expiry"))
            _build(view, options, kinds, sym, held, written, scale, full)

    # A name already holding an option on the candidate's own expiry (income review plan, item 10):
    # the two settle together, and with an opposite side they can make one structure no rule judged
    # (a put spread under a held call spread is a short strangle). Badged; each candidate still stands
    # alone in its sizing.
    held_expiries: dict[str, set[str]] = {}
    for t in trades:
        for leg in t.get("legs") or []:
            if leg.get("right") in ("C", "P") and leg.get("expiration"):
                held_expiries.setdefault(t["underlying"], set()).add(str(leg["expiration"]))
    for r in (*fits, *too_big, *waiting):
        for row in (r, r.get("alternative")):
            if row:
                row["held_same_expiry"] = row.get("expiry") in held_expiries.get(row["underlying"], ())

    # By symbol, then structure (2026-10-22). No structure here has a tested edge, so any ranking
    # would read as one; theta per dollar of buying power, the order before, favoured the
    # near-the-money spreads most likely to lose.
    def order(r: dict) -> tuple[str, str, str]:
        return (r["underlying"], r["kind"], str(r.get("alternative_to") or ""))

    fits.sort(key=order)
    too_big.sort(key=order)
    waiting.sort(key=order)
    net_liq = book.get("net_liq")
    used = book.get("buying_power_used")
    out = {
        "source_session": income.get("session"),
        "taken_at": income.get("taken_at"),
        "complete": income.get("complete"),
        "account_basis": basis,
        "names": len(income["symbols"]),
        "excluded": excluded,
        "fits": fits[: int(cfg["show"])],
        "fits_total": len(fits),
        "too_big": too_big[: int(cfg["show_too_big"])],
        "too_big_total": len(too_big),
        # Stopped only by how full the book is (ROOM_CAPS), each with its size once there is room.
        "waiting": waiting[: int(cfg["show"])],
        "waiting_total": len(waiting),
        # Over the stress limit: nothing fits, and what its own size does not stop waits on the limit.
        "stress_hold": over_stress(book),
        "bp_used_pct": round(used / net_liq, 4) if used is not None and net_liq else None,
        "bp_cap_pct": round(_bp_cap(book, cfg), 4),
        "bp_warn_over": float(cfg.get("bp_warn_over", 0.10)),
        # Whether each Screeners trade fits the account (`screen_fit`), against this much buying power.
        "available_bp": available_bp,
        "screen_fit": fit,
        "debit_spread_budget": budget,
        "error": None,
        "ex_earnings": None,
    }
    if ex_earnings:
        # The same list sized as if the earnings trades' buying power were already free (they close
        # after the call). Only buying power is freed: their theta and delta still count.
        eb = earnings_bp(trades)
        if eb["trades"]:
            if eb["dollars"] is None or used is None:
                why = (
                    "an earnings trade has no bounded max loss" if eb["unpriced"] else "no buying power used"
                )
                out["ex_earnings"] = {**eb, "error": f"cannot free the earnings trades' buying power: {why}"}
            else:
                freed = {**book, "buying_power_used": max(used - eb["dollars"], 0.0)}
                sub = suggest(
                    income,
                    freed,
                    trades,
                    session,
                    rules,
                    account_type,
                    benchmark_spot,
                    orders,
                    ex_earnings=False,
                )
                for k in ("screen_fit", "available_bp", "debit_spread_budget", "ex_earnings"):
                    sub.pop(k, None)
                out["ex_earnings"] = {**eb, **sub}
    return out
