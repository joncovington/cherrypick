"""Greek P&L attribution: one position's mark-to-mark P&L split into theta, vega, delta, gamma,
vanna + charm and a residual, step by step along its recorded quote path. Pure: legs, marks and a
spot path in, factor series and totals out. No I/O, no clock, no network.

**Method: full revaluation, then differences.** For each leg and each step between two recorded
marks, the model (`core.bs`, or `core.american` for a leg flagged American) reprices the leg in this
order, each difference being that factor's P&L:

1. time: the new time to expiry, the old spot, the old implied vol  -> theta
2. vol: the new implied vol, at the new time and the old spot       -> vega
3. spot: the new spot, at the new time and the new vol, which splits three ways:
   - delta: the model's analytic delta at the step's start (a central difference only for an
     American leg, which has no closed form) times the spot move
   - gamma: the rest of the spot move priced at the step's START state (convexity, and anything
     higher-order)
   - vanna + charm: what the time and vol changes did to the spot move's value (the cross terms)

Implied vol per leg per mark comes from the quote mid, not from the feed's greeks, which our history
does not hold completely (and which carry nothing, `core.chaindelta`). The factors above telescope
to the model's own repricing; the residual is the actual mid change minus that sum, so it holds model
error only: a mid the model cannot reach (at or under intrinsic, where the vol solves to its floor),
and any change booked with no step to attribute it to. Factors plus residual equal the step's
mark-to-mark P&L exactly, on every step; `cents` rounds each to the cent and lets the residual take
the rounding, so a printed row adds up.

**The clock is the point.** A calendar clock (T = days / 365) charges a whole night or weekend of
decay as theta in one step, and the next morning's vol re-mark books most of it back as vega, so on
anything held overnight the theta/vega split reflects the clock, not the trade. `trading` runs on
session minutes (`core.calendar`, a half day counted as its own length); each closed stretch between
sessions carries `OVERNIGHT_FRACTION` of a full session, plus `NON_TRADING_DAY_FRACTION` for each
whole non-trading day in it (so a weekend is 0.45 of a session). Both are named, stated in every
output, and the only knobs: they are a declared convention, not a measurement. Whatever the clock,
every step reports `theta_vega` (theta + vega as one figure) and whether it crosses a close, and the
totals carry the crossing steps' `theta_vega`, the part that does not depend on the clock.

A leg with no usable quote at a mark (no mid, no implied vol, no spot, or no time left) holds its
last mark and is counted in `unpriced_leg_steps`; when its quote returns, the whole change since its
last mark is booked to the residual, never dropped. A model, never a tradable price.
"""

from __future__ import annotations

from datetime import date, datetime
from functools import lru_cache
from typing import NamedTuple

from cherrypick.core import american, bs
from cherrypick.core import calendar as _calendar
from cherrypick.core import clock as _clock

#: A weekday close to the next open carries this fraction of a full session's decay.
OVERNIGHT_FRACTION = 0.25
#: Each whole non-trading day inside a closed stretch (a weekend, a holiday) adds this much more.
NON_TRADING_DAY_FRACTION = 0.10
OPEN_MIN = 9 * 60 + 30
FULL_SESSION_MIN = 390
TRADING_DAYS_PER_YEAR = 252
CALENDAR_DAYS_PER_YEAR = 365

TRADING, CALENDAR = "trading", "calendar"
CLOCKS = (TRADING, CALENDAR)

#: A trade's residual may not exceed this share of the money its factors moved (the sum of their
#: absolute values), nor this many dollars, whichever is larger. A trade over it is listed.
RESIDUAL_BOUND_FRACTION = 0.10
RESIDUAL_BOUND_FLOOR = 25.0

FACTORS = ("theta", "vega", "delta", "gamma", "vanna_charm")

#: Why a step's residual is what it is, by the evidence on the step: a leg with no quote (or whose
#: quote came back after a gap), else a leg whose mid sits at or under intrinsic (the vol solves to
#: its floor, so the model cannot reach it), else the model missing a mid it could reach.
QUOTE_GAP, AT_INTRINSIC, MODEL_MISS = "quote_gap", "at_intrinsic", "model_miss"
RESIDUAL_REASONS = {
    QUOTE_GAP: "a leg had no quote on the step, or its quote came back after a gap",
    AT_INTRINSIC: "a leg's mid was at or under its intrinsic value, where no vol prices it",
    MODEL_MISS: "the model missed a mid it could price",
}
_ET = _clock.ET


class Leg(NamedTuple):
    """One option leg. `qty` is signed contracts (short negative); `multiplier` is dollars per point
    per contract. `since`/`until` bound the marks the leg is held over (None: the whole path)."""

    id: str
    strike: float
    right: str  # "C" or "P"
    qty: float
    multiplier: float
    expiry: date
    american: bool = False
    since: datetime | None = None
    until: datetime | None = None


class Mark(NamedTuple):
    """One recorded instant: the time (ET), the underlying and each leg's mid (None: no quote)."""

    t: datetime
    spot: float | None
    mids: dict


# --------------------------------------------------------------------------------------- the clocks


def _open_dt(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, OPEN_MIN // 60, OPEN_MIN % 60, tzinfo=_ET)


def _close_dt(day: date) -> datetime:
    m = _clock.close_min(day)
    return datetime(day.year, day.month, day.day, m // 60, m % 60, tzinfo=_ET)


def _overlap_min(a0: datetime, a1: datetime, b0: datetime, b1: datetime) -> float:
    return max(0.0, (min(a1, b1) - max(a0, b0)).total_seconds() / 60.0)


@lru_cache(maxsize=65536)
def trading_minutes(start: datetime, end: datetime) -> float:
    """Trading-clock minutes from `start` to `end`: a session's own minutes (a half day is its own
    length), and each closed stretch between sessions as its declared fraction of a full session,
    spread evenly over the stretch's wall time so a mark inside one takes its share."""
    if end <= start:
        return 0.0
    day = start.date()
    if not _calendar.is_trading_day(day) or start < _open_dt(day):
        day = _calendar.previous_trading_day(day)
    total = 0.0
    while True:
        opens, closes = _open_dt(day), _close_dt(day)
        if opens >= end:
            break
        total += _overlap_min(opens, closes, start, end)
        if closes >= end:
            break
        nxt = _calendar.next_trading_day(day)
        reopens = _open_dt(nxt)
        idle_days = (nxt - day).days - 1
        gap = (OVERNIGHT_FRACTION + NON_TRADING_DAY_FRACTION * idle_days) * FULL_SESSION_MIN
        total += gap * _overlap_min(closes, reopens, start, end) / ((reopens - closes).total_seconds() / 60.0)
        day = nxt
    return total


def years_to_expiry(clock: str, when: datetime, expiry: date) -> float:
    """Time from `when` to the expiry day's close, in years of the named clock."""
    end = _close_dt(expiry)
    if clock == TRADING:
        return trading_minutes(when, end) / (TRADING_DAYS_PER_YEAR * FULL_SESSION_MIN)
    if clock == CALENDAR:
        return max(0.0, (end - when).total_seconds()) / (CALENDAR_DAYS_PER_YEAR * 86400.0)
    raise ValueError(f"unknown clock {clock!r}; one of {CLOCKS}")


def crosses_close(t0: datetime, t1: datetime) -> bool:
    """Does the step from `t0` to `t1` span a session's close (or run across days)?"""
    if t0.date() != t1.date():
        return True
    return t0 <= _close_dt(t0.date()) < t1


# ------------------------------------------------------------------------------------ the pricing


def _model(leg: Leg, spot: float, years: float, vol: float, rate: float, div: float) -> float:
    pricer = american.price if leg.american else bs.price
    return pricer(spot, leg.strike, years, vol, leg.right, rate, div)


@lru_cache(maxsize=1 << 18)
def _implied(
    is_american: bool,
    strike: float,
    right: str,
    spot: float,
    years: float,
    mid: float,
    rate: float,
    div: float,
) -> float | None:
    """The vol that prices `mid`. Keyed by the contract and the mark's values, not the leg: condors in
    one session share strikes and samples, so most solves are asked for more than once."""
    solver = american.implied_vol if is_american else bs.implied_vol
    return solver(spot, strike, years, mid, right, rate, div)


def _state(leg: Leg, mark: Mark, clock: str, rate: float, div: float):
    """(mid, spot, years, vol) for a leg at a mark, or None when it cannot be priced there."""
    mid = mark.mids.get(leg.id)
    if mid is None or mark.spot is None or mark.spot <= 0:
        return None
    years = years_to_expiry(clock, mark.t, leg.expiry)
    if years <= 0:
        return None
    vol = _implied(leg.american, leg.strike, leg.right, float(mark.spot), years, float(mid), rate, div)
    if vol is None:
        return None
    return float(mid), float(mark.spot), years, vol


def _leg_step(leg: Leg, a, b, rate: float, div: float) -> dict:
    """One leg's per-contract factors between states `a` and `b` (the revaluation order above)."""
    (mid0, s0, t0, v0), (mid1, s1, t1, v1) = a, b
    p = lambda s, t, v: _model(leg, s, t, v, rate, div)  # noqa: E731
    start = p(s0, t0, v0)
    theta = p(s0, t1, v0) - start
    vega = p(s0, t1, v1) - p(s0, t1, v0)
    spot_move = p(s1, t1, v1) - p(s0, t1, v1)
    start_spot_move = p(s1, t0, v0) - start
    if leg.american:  # no closed form: a central difference
        bump = 1e-4 * s0
        delta0 = (p(s0 + bump, t0, v0) - p(s0 - bump, t0, v0)) / (2.0 * bump)
    else:
        delta0 = bs.delta(s0, leg.strike, t0, v0, leg.right, rate, div)
    delta = delta0 * (s1 - s0)
    gamma = start_spot_move - delta
    vanna_charm = spot_move - start_spot_move
    actual = mid1 - mid0
    modelled = theta + vega + delta + gamma + vanna_charm
    return {
        "theta": theta,
        "vega": vega,
        "delta": delta,
        "gamma": gamma,
        "vanna_charm": vanna_charm,
        "residual": actual - modelled,
        "net": actual,
        "at_intrinsic": mid0 <= bs.intrinsic(s0, leg.strike, leg.right) + 1e-9
        or mid1 <= bs.intrinsic(s1, leg.strike, leg.right) + 1e-9,
    }


def attribute(
    legs: list[Leg], marks: list[Mark], *, clock: str = TRADING, rate: float = 0.0, div: float = 0.0
) -> dict:
    """The factor series along `marks` (oldest first) for `legs`, in whole-position dollars.

    {"clock", "overnight_fraction", "non_trading_day_fraction", "steps": [{t0, t1, net, theta, vega,
    delta, gamma, vanna_charm, residual, theta_vega, crosses_close, unpriced_legs, at_intrinsic_legs}],
    "totals": {...the
    same, summed, plus steps, unpriced_leg_steps, crossing_theta_vega}}. Every step's factors and
    residual sum to its `net`, and the totals to the sum of the steps. `rate` and `div` are the
    model's carry, zero as the suite's chain reads are."""
    if clock not in CLOCKS:
        raise ValueError(f"unknown clock {clock!r}; one of {CLOCKS}")
    last: dict[str, tuple[int, tuple]] = {}  # leg id -> (index of its last priced mark, its state)
    steps: list[dict] = []
    keys = (*FACTORS, "residual", "net")
    for i, mark in enumerate(marks):
        step = {k: 0.0 for k in keys}
        unpriced = intrinsic = 0
        for leg in legs:
            if (leg.since is not None and mark.t < leg.since) or (
                leg.until is not None and mark.t > leg.until
            ):
                continue
            state = _state(leg, mark, clock, rate, div)
            if state is None:
                unpriced += 1
                continue
            held = last.get(leg.id)
            last[leg.id] = (i, state)
            if held is None or i == 0:
                continue
            size = leg.qty * leg.multiplier
            if held[0] == i - 1:
                parts = _leg_step(leg, held[1], state, rate, div)
                intrinsic += parts["at_intrinsic"]
            else:  # the quote came back after a gap: no step to attribute it to
                change = state[0] - held[1][0]
                parts = {k: 0.0 for k in keys} | {"residual": change, "net": change}
                unpriced += 1
            for k in keys:
                step[k] += parts[k] * size
        if i == 0:
            continue
        prev = marks[i - 1]
        steps.append(
            {
                "t0": prev.t.isoformat(),
                "t1": mark.t.isoformat(),
                **step,
                "theta_vega": step["theta"] + step["vega"],
                "crosses_close": crosses_close(prev.t, mark.t),
                "unpriced_legs": unpriced,
                "at_intrinsic_legs": intrinsic,
            }
        )
    totals = {k: sum(s[k] for s in steps) for k in (*keys, "theta_vega")}
    totals["steps"] = len(steps)
    totals["unpriced_leg_steps"] = sum(s["unpriced_legs"] for s in steps)
    totals["crossing_theta_vega"] = sum(s["theta_vega"] for s in steps if s["crosses_close"])
    return {
        "clock": clock,
        "overnight_fraction": OVERNIGHT_FRACTION,
        "non_trading_day_fraction": NON_TRADING_DAY_FRACTION,
        "steps": steps,
        "totals": totals,
    }


def clock_note(clock: str = TRADING) -> dict:
    """The clock a figure ran on and, for the trading clock, its two declared fractions."""
    note = {"clock": clock}
    if clock == TRADING:
        note |= {
            "overnight_fraction": OVERNIGHT_FRACTION,
            "non_trading_day_fraction": NON_TRADING_DAY_FRACTION,
        }
    return note


def over_bound(totals: dict) -> bool:
    """Is a trade's residual past the stated bound (`RESIDUAL_BOUND_FRACTION` of the money its factors
    moved, or `RESIDUAL_BOUND_FLOOR` dollars, whichever is larger)? Such a trade is listed, not hidden."""
    moved = sum(abs(totals[k]) for k in FACTORS)
    return abs(totals["residual"]) > max(RESIDUAL_BOUND_FLOOR, RESIDUAL_BOUND_FRACTION * moved)


def worst_residual(result: dict) -> dict | None:
    """The step with the largest residual, and why: {t0, t1, residual, reason} with `reason` one of
    `RESIDUAL_REASONS`' codes, read off the step's own evidence. None for a path with no step."""
    if not result["steps"]:
        return None
    step = max(result["steps"], key=lambda s: abs(s["residual"]))
    if step["unpriced_legs"]:
        reason = QUOTE_GAP
    elif step["at_intrinsic_legs"]:
        reason = AT_INTRINSIC
    else:
        reason = MODEL_MISS
    return {"t0": step["t0"], "t1": step["t1"], "residual": step["residual"], "reason": reason}


def cents(result: dict) -> dict:
    """`result` with every figure rounded to the cent so each row adds up: the residual is the rounded
    net less the rounded factors (it takes the rounding), `theta_vega` the sum of the rounded two, and
    the totals the sums of the rounded steps."""
    keys = (*FACTORS, "residual", "net", "theta_vega")
    steps = []
    for s in result["steps"]:
        r = {**s, **{k: round(s[k], 2) for k in (*FACTORS, "net")}}
        r["residual"] = round(r["net"] - sum(r[k] for k in FACTORS), 2)
        r["theta_vega"] = round(r["theta"] + r["vega"], 2)
        steps.append(r)
    totals = {**result["totals"], **{k: round(sum((s[k] for s in steps), 0.0), 2) for k in keys}}
    totals["crossing_theta_vega"] = round(sum((s["theta_vega"] for s in steps if s["crosses_close"]), 0.0), 2)
    return {**result, "steps": steps, "totals": totals}
