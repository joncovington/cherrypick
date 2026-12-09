"""The rules engine: `decide` turns an arm and a snapshot into an entry or the reason there is none;
`manage` says whether an open position should be closed now; `exit_step` says whether that exit closes
it, rolls its near legs (`roll_position`, an arm with `exit.roll`) or waits; `close_position` prices the
close and returns the trade. Pure and deterministic: the same arm and snapshot give the same answer from the
backtest driver and the paper loop, which differ only in how they BUILD the snapshot.
"""

from __future__ import annotations

import copy
import dataclasses
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from cherrypick.core import calendar as cal
from cherrypick.core import entrychecks, signals

from . import gates as gates_mod
from . import indicators as ind
from . import pricing, sizing, strikes, weekly
from .model import Chain, Decision, Entry, Leg, OpenPosition, Snapshot, as_of, far_legs, hhmm

ET = ZoneInfo("America/New_York")
OHLC = ("open", "high", "low", "close")


# --------------------------------------------------------------------------- expiry and trigger
def resolve_expiry(arm: dict, snap: Snapshot) -> str | None:
    """The listed expiry the arm's rule names today, or None when none is listed. `at_least` and
    `between` count calendar days from the session; the others aim at a date and take the listed expiry
    nearest it within `tolerance`. `monthly` keeps only the standard monthlies."""
    return _resolve(arm["expiry"], snap)


def on_cycle(arm: dict, day: date) -> bool:
    """Whether `day` is one the arm's expiry rule can enter: always, but for a `weekly` rule only a
    cycle's entry session (`weekly.cycle_entering`)."""
    rule = arm.get("expiry") or {}
    return rule.get("kind") != "weekly" or weekly.cycle_entering(day, rule["days"]) is not None


def has_far_legs(arm: dict) -> bool:
    """Whether any of `arm`'s legs sits on its far expiry (`"expiry": "far"`)."""
    return any(isinstance(g, dict) and g.get("expiry") == "far" for g in arm.get("legs", []))


def resolve_far_expiry(arm: dict, snap: Snapshot, near: str) -> str | None:
    """The listed expiry `arm`'s `far_expiry` names today, strictly after `near`, or None. Its rule is
    any `expiry` rule (counted from the session), or `{"kind": "after_near", "days": N}`: the first
    listed expiry at least N calendar days after `near` (`monthly` keeps only the monthlies)."""
    rule = arm.get("far_expiry")
    if not rule:
        return None
    if rule["kind"] == "after_near":
        listed = sorted(e for e in snap.chains if e > near)
        if rule.get("monthly"):
            listed = [e for e in listed if cal.is_monthly_expiry(date.fromisoformat(e))]
        start = date.fromisoformat(near)
        inside = [e for e in listed if (date.fromisoformat(e) - start).days >= rule["days"]]
        return inside[0] if inside else None
    far = _resolve(rule, snap, after=near)
    return far


def _resolve(rule: dict, snap: Snapshot, *, after: str | None = None) -> str | None:
    listed = sorted(e for e in snap.chains if e >= snap.session and (after is None or e > after))
    if rule.get("monthly"):
        listed = [e for e in listed if cal.is_monthly_expiry(date.fromisoformat(e))]
    today = snap.session_date
    if rule["kind"] == "weekly":
        cycle = weekly.cycle_entering(today, rule["days"])
        return cycle.isoformat() if cycle is not None and cycle.isoformat() in listed else None
    if rule["kind"] in ("at_least", "between"):
        lo = rule["days"] if rule["kind"] == "at_least" else rule["min"]
        hi = None if rule["kind"] == "at_least" else rule["max"]
        inside = [
            e
            for e in listed
            if lo <= (date.fromisoformat(e) - today).days
            and (hi is None or (date.fromisoformat(e) - today).days <= hi)
        ]
        if not inside:
            return None
        return inside[-1] if rule.get("prefer") == "last" else inside[0]
    if rule["kind"] == "dte":
        target = today + timedelta(days=rule["days"])
    elif rule["kind"] == "market_days":
        target = cal.nth_trading_day(today, rule["days"])
    else:
        target = today + timedelta(days=rule["days"])
    tol = rule.get("tolerance", 0)
    best = None
    for e in listed:
        gap = abs((date.fromisoformat(e) - target).days)
        if gap <= tol and (best is None or gap < best[0]):
            best = (gap, e)
    return None if best is None else best[1]


def breakout_minute(trail, minutes: int, latest: int) -> int | None:
    """The first minute at or after the opening range's end whose spot exceeds the range's high."""
    rng = ind.opening_range(trail, minutes)
    if rng is None:
        return None
    for m, s in trail:
        if rng["done_at"] <= m <= latest and s > rng["high"]:
            return m
    return None


def event_labels(spec) -> set[str]:
    """Every event label a `core.signals` spec names, nested filters included."""
    out: set[str] = set()
    if isinstance(spec, dict):
        if spec.get("kind") == "event" and isinstance(spec.get("event"), str):
            out.add(spec["event"])
        for v in spec.values():
            out |= event_labels(v)
    elif isinstance(spec, list | tuple):
        for v in spec:
            out |= event_labels(v)
    return out


def _event_reach(spec) -> int:
    """Calendar days either side of the session an event signal's dates must cover: its largest offset
    in sessions, as calendar days with room for weekends and holidays."""
    days = [0]

    def walk(x):
        if isinstance(x, dict):
            if x.get("kind") == "event":
                days.append(int(x.get("days") or 0))
            for v in x.values():
                walk(v)
        elif isinstance(x, list | tuple):
            for v in x:
                walk(v)

    walk(spec)
    return 2 * max(days) + 10


def events_for(trigger: dict, snap: Snapshot) -> dict[str, list[str]] | None:
    """The event dates a trigger's signal reads, from the snapshot's calendar over the stretch it can
    reach: `{label: [ISO dates]}`, or None when it names no event. A label whose stretch is not wholly
    known is left out, so core refuses the signal rather than read the unknown days as quiet."""
    if "signal" not in trigger and not trigger.get("only_when"):
        return None
    reads = trigger.get("signal") or {"only_when": trigger["only_when"]}  # a fixed time's filters
    labels = event_labels(reads)
    if not labels:
        return None
    if snap.events is None:
        return {}
    day, reach = date.fromisoformat(snap.session), timedelta(days=_event_reach(reads))
    out = {}
    for label in sorted(labels):
        found = snap.events.dates(label, day - reach, day + reach, snap.symbol)
        if found is not None:
            out[label] = found
    return out


def trigger_due(entry: dict, snap: Snapshot) -> tuple[bool, object]:
    """A `trigger` entry (or a `signal` exit, the same shape): `core.entrychecks.entry_due` on the trail
    cut into `bar_minutes` bars completed by the snapshot's minute, with the calendar's dates for any
    event the signal names. The value is the minute it fired when due, else the reason it is not:
    `event_dates_unknown` when the calendar cannot say whether an event falls in reach."""
    minute = snap.minute
    if entry["trigger"].get("daily"):
        # Completed sessions only, and only whole bars: a day the feed holds no open (or high, low, close)
        # for is absent, never filled in, so a missing yesterday reads `stale_bars`.
        bars = signals.daily(
            [r for r in snap.daily if r["session"] < snap.session and all(r.get(k) is not None for k in OHLC)]
        )
        if entry["trigger"].get("developing"):
            # Today's bar as it stands: the session's open, the trail's high and low so far (or the
            # session's own range, on a source with no trail), the spot now.
            so_far = [(m, s) for m, s in snap.trail if m <= minute]
            bars.append(
                entrychecks.developing_bar(snap.session, snap.day_open, so_far, snap.spot, snap.day_range)
            )
    else:
        # Earlier sessions first (the snapshot carries them for an arm that reads an intraday signal),
        # then today's bars completed by now: what a signal study over the whole history sees.
        width = entry.get("bar_minutes", 1)
        bars = [b for day, tr in sorted(snap.prior.items()) for b in signals.from_trail(day, tr, width)]
        bars += signals.from_trail(
            snap.session, [(m, s) for m, s in snap.trail if m <= minute], width, until=minute
        )
        if entry.get("volume"):
            bars = signals.with_volume(bars, snap.volumes.get(str(entry["volume"]).upper(), {}))
    now = datetime.fromisoformat(snap.session).replace(hour=minute // 60, minute=minute % 60, tzinfo=ET)
    try:
        due = entrychecks.entry_due(
            entry["trigger"], now=now, bars=bars, events=events_for(entry["trigger"], snap)
        )
    except signals.MissingVolume:
        return False, "no_volume"
    except ValueError as exc:
        if "no dates given for event" in str(exc):
            return False, "event_dates_unknown"
        raise
    return due.due, due.fired if due.due else due.reason


def entry_due(arm: dict, snap: Snapshot) -> tuple[bool, object]:
    e = arm["entry"]
    if e["kind"] == "trigger":
        return trigger_due(e, snap)
    if e["kind"] == "time":
        at = hhmm(e["at"])
        return at <= snap.minute < at + e.get("window", 5), snap.minute
    latest = hhmm(e["latest"])
    b = breakout_minute([(m, s) for m, s in snap.trail if m <= snap.minute], e["minutes"], latest)
    if b is None or snap.minute > latest:
        return False, b
    if e.get("single_shot", True):
        return snap.minute == b, b
    return True, b


# --------------------------------------------------------------------------- the decision
def decide(arm: dict, snap: Snapshot, *, costs: dict | None = None) -> Decision:
    """Whether `arm` enters on `snap`. The first failing check is the reason; `checks` lists what was
    read up to it."""
    checks: list = []

    def fail(name, value=None):
        checks.append((name, False, value))
        return Decision(arm["name"], False, name, None, checks)

    def ok(name, value=None):
        checks.append((name, True, value))

    if snap.symbol != arm["symbol"]:
        return fail("symbol", snap.symbol)
    if snap.session_date.weekday() not in arm["weekdays"]:
        return fail("weekday", snap.session_date.weekday())
    ok("weekday", snap.session_date.weekday())
    if not on_cycle(arm, snap.session_date):
        return fail("off_cycle", snap.session)
    due, v = entry_due(arm, snap)
    if not due:
        return fail("entry_not_due", v)
    ok("entry_due", v)
    # Half days (an NYSE early close) are not tradeable, by rule: no entry, in paper or in a backtest.
    # After the trigger, where the funnel files it (a limit), so the trigger's counts are unchanged.
    if cal.is_early_close(snap.session_date):
        return fail("half_day_no_entries", snap.session)

    lim = arm["limits"]  # validated: max_open and per_day stated, no default here
    mine = snap.entries.get(arm["name"], [])
    if mine.count(snap.session) >= lim["per_day"]:
        return fail("entered_today")
    opened = [p for p in snap.open_positions if p.arm == arm["name"]]
    if len(opened) >= lim["max_open"]:
        return fail("max_open", len(opened))
    if lim.get("every_days") and mine:
        gap = (snap.session_date - date.fromisoformat(max(mine))).days
        if gap < lim["every_days"]:
            return fail("every_days", gap)
    together = arm.get("group_limits")
    group = as_of(together["dated"], snap.session) if together else {}
    members = set(together["members"]) if together else set()
    if "per_day" in group:
        today = sum(snap.entries.get(m, []).count(snap.session) for m in members)
        if today >= group["per_day"]:
            return fail("group_per_day", today)
    if "max_open" in group:
        holding = sum(1 for p in snap.open_positions if p.arm in members)
        if holding >= group["max_open"]:
            return fail("group_max_open", holding)
    ok("limits")

    expiry = resolve_expiry(arm, snap)
    if expiry is None:
        return fail("no_expiry")
    if lim.get("one_per_expiry") and any(p.expiry == expiry for p in opened):
        return fail("one_per_expiry", expiry)
    ok("expiry", expiry)
    far = None
    if has_far_legs(arm):
        far = resolve_far_expiry(arm, snap, expiry)
        if far is None:
            return fail("no_far_expiry")
        ok("far_expiry", far)

    skip = arm.get("skip_events") or {}
    last = date.fromisoformat(expiry) if skip.get("through_expiry") else snap.session_date
    for label in skip.get("labels", []):
        hit = snap.events.occurs(label, snap.session_date, last, snap.symbol) if snap.events else None
        if hit:
            return fail(f"event:{label}", True)
        checks.append((f"event:{label}", True, "unknown" if hit is None else False))

    chain = _with_far(snap.chains[expiry], snap, far)
    ctx = gates_mod.Ctx(snap, arm, chain, expiry)
    for g in arm.get("gates", []):
        if gates_mod.stage_of(g) != "market":
            continue
        passed, v = gates_mod.run(g, ctx)
        if not passed:
            return fail(f"gate:{g['gate']}", v)
        ok(f"gate:{g['gate']}", v)

    legs, why = place_legs(arm, snap, chain, fired=v, far=far)
    if legs is None:
        return fail(why)
    ok("strikes", {leg.name: leg.strike for leg in legs})
    if "exclude" in group:
        lean = pricing.direction(legs)
        alike = any(
            p.arm in members
            for p in snap.open_positions
            if p.symbol == snap.symbol.upper()
            and p.direction == lean
            and (group["exclude"] != "same_side_expiry" or p.expiry == expiry)
        )
        if alike:
            return fail("group_same_side", lean)
        ok("group_same_side", lean)

    quotes = pricing.quotes_for(legs, chain)
    prices = pricing.structure_prices(quotes) if quotes else None
    if prices is None:
        return fail("unpriced")
    if not pricing.within_bounds(legs, -prices["mid"]):
        return fail("unrealistic_price", prices["mid"])
    profit_mid, loss_mid = pricing.payoff_extremes(legs, prices["mid"])
    if loss_mid is None:
        return fail("undefined_risk")
    ctx.legs, ctx.quotes, ctx.prices = legs, quotes, prices
    ctx.profit_mid, ctx.loss_mid = profit_mid, loss_mid
    for g in arm.get("gates", []):
        if gates_mod.stage_of(g) != "structure":
            continue
        passed, v = gates_mod.run(g, ctx)
        if not passed:
            return fail(f"gate:{g['gate']}", v)
        ok(f"gate:{g['gate']}", v)

    qty, how = sizing.count(arm, loss_mid, results_by_arm=snap.results, open_positions=snap.open_positions)
    if qty < 1:
        return fail(how["why"], how)
    ok("size", qty if set(how) == {"base"} else {**how, "count": qty})
    sym = arm["symbol"]
    slip = {k: pricing.slippage(k, quotes, qty, sym, costs) for k in pricing.KINDS}
    profit, loss = pricing.payoff_extremes(legs, prices["mid"])
    entry = Entry(
        arm=arm["name"],
        session=snap.session,
        minute=snap.minute,
        expiry=expiry,
        legs=legs,
        quantity=qty,
        prices=prices,
        max_loss=loss,
        max_profit=profit,
        spot=snap.spot,
        slippage=slip,
        fees_open=pricing.open_fee(sym, qty, legs),
    )
    return Decision(arm["name"], True, "enter", entry, checks)


def _with_far(chain: Chain, snap: Snapshot, far: str | None) -> Chain:
    """The near `chain`, able to read a far leg's quotes off `far`'s chain."""
    return chain if far is None else chain.with_others({far: snap.chains[far]})


def place_legs(
    arm: dict, snap: Snapshot, chain: Chain, *, fired=None, far: str | None = None
) -> tuple[list[Leg] | None, str | None]:
    """The legs `arm`'s strike rules place on `chain`, in its leg order, each against the legs before
    it: (legs, None), or (None, the failing check `strike:<leg>`). A leg on the far expiry is placed on
    `far`'s chain (`chain.others`); a rule that refers to an earlier leg reads its strike whichever
    expiry it sits on, so a calendar's far leg is `same_as` its near one."""
    chosen: dict[str, float] = {}
    legs: list[Leg] = []
    for spec in arm["legs"]:
        on_far = spec.get("expiry") == "far"
        own = chain.others.get(far) if on_far and far else (None if on_far else chain)
        if own is None:
            return None, f"strike:{spec['name']}"
        k = strikes.pick(spec["strike"], spec["right"], snap, own, chosen, fired=fired)
        if k is None or own.get(k, spec["right"]) is None:
            return None, f"strike:{spec['name']}"
        chosen[spec["name"]] = k
        legs.append(Leg(spec["name"], spec["right"], spec["side"], k, far if on_far else None))
    return legs, None


def structure(arm: dict, snap: Snapshot) -> dict:
    """The structure `arm` would take on `snap`, read as `decide` reads it but without its timing,
    limits, event skips, gates or size: the expiry its rule names, the legs its strike rules place, the
    prices at the legs' quotes, and the payoff at expiry. {"expiry", "legs", "prices", "max_profit",
    "max_loss"} per share and the `chain` it was placed on, or {"why": the check that stopped it}. For
    the Builder's payoff chart. With far legs, `far_expiry` names the second expiry."""
    expiry = resolve_expiry(arm, snap)
    if expiry is None or expiry not in snap.chains:
        return {"why": "no_expiry"}
    far = None
    if has_far_legs(arm):
        far = resolve_far_expiry(arm, snap, expiry)
        if far is None:
            return {"why": "no_far_expiry", "expiry": expiry}
    chain = _with_far(snap.chains[expiry], snap, far)
    due, fired = entry_due(arm, snap)
    legs, why = place_legs(arm, snap, chain, fired=fired if due else None, far=far)
    if legs is None:
        return {"why": why, "expiry": expiry}
    quotes = pricing.quotes_for(legs, chain)
    prices = pricing.structure_prices(quotes) if quotes else None
    if prices is None:
        return {"why": "unpriced", "expiry": expiry, "legs": legs}
    if not pricing.within_bounds(legs, -prices["mid"]):
        return {"why": "unrealistic_price", "expiry": expiry, "legs": legs}
    profit, loss = pricing.payoff_extremes(legs, prices["mid"])
    out = {"expiry": expiry, "legs": legs, "prices": prices, "max_profit": profit, "max_loss": loss,
           "chain": chain}  # fmt: skip
    if far is not None:
        out["far_expiry"] = far
    return out


def size(rule: dict, loss_per_share: float) -> int:
    """The rule's own count (`sizing.base`): a fixed count, or the largest whole number whose maximum
    loss stays within the budget, never fewer than the rule's `minimum`."""
    return sizing.base(rule, loss_per_share)


def risk(entry: Entry) -> float:
    """An entry's risk, whole-position dollars: what `OpenPosition.risk` holds."""
    return round(entry.max_loss * pricing.MULTIPLIER * entry.quantity, 2)


def held(entry: Entry, symbol: str) -> OpenPosition:
    """What the engine reads of `entry` once it is held: the one form the driver's book and the paper
    tick give it (the paper ledger's is `feed.open_positions`, from the same fields)."""
    lean = pricing.direction(entry.legs)
    return OpenPosition(entry.arm, entry.session, entry.expiry, risk(entry), symbol.upper(), lean)


# --------------------------------------------------------------------------- holding
def held_rules(arm: dict) -> dict:
    """The exit rules a position is held under: the arm's `exit`, and with a roll (`exit.roll`) the
    expiry rule and the legs the roll places its new near legs by, taken at entry so a position rolls by
    the rules it was entered under. Rules already carrying them (a held position's) are returned whole."""
    rules = arm.get("exit") or {}
    roll = rules.get("roll")
    if not roll or "legs" in roll:
        return rules
    taken = copy.deepcopy({"expiry": arm["expiry"], "legs": arm["legs"]})
    return {**rules, "roll": {**roll, **taken}}


class Position:
    """An open position: the entry, plus what the exit rules read."""

    def __init__(self, entry: Entry, arm: dict, *, peak_pnl: float | None = None):
        self.entry = entry
        self.arm = arm["name"]
        self.symbol = arm["symbol"]
        self.exit_rules = held_rules(arm)
        #: The best open P&L at the mid `manage` has read (whole-position dollars), for a trailing stop.
        #: The paper ledger keeps it between ticks; the driver keeps the object.
        self.peak_pnl = peak_pnl

    @property
    def expiry(self) -> str:
        return self.entry.expiry


def held_chain(entry: Entry, snap: Snapshot, *, closing: bool = False) -> Chain | None:
    """The chain an open position's legs are read from: its expiry's, able to read a far leg off that
    leg's own expiry (absent there, the leg has no quote). None when the snapshot holds no chain for
    its expiry.

    A position with far legs is never read past the band of strikes held (`_beyond_band`): a missing
    leg is no reading, and the close waits. Only the close before expiry (`closing`) reads a near leg
    outside the band at its intrinsic value on its expiry's own session (`_with_deep_itm_near`), never
    another exit.
    Held to its near expiry unclosed, it settles there with each far leg at its intrinsic value
    (`settle_position`), the least a bought far leg is worth."""
    chain = snap.chains.get(entry.expiry)
    if chain is None or not far_legs(entry.legs):
        return chain
    if closing:
        chain = _with_deep_itm_near(chain, entry, snap)
    return chain.with_others(snap.chains)


#: The most time value (index points) the quoted strike at the edge of the band may carry for a near leg
#: beyond it to be read at its intrinsic value.
EDGE_TIME_VALUE = 1.0


def _intrinsic(row: dict, spot: float) -> float:
    k = float(row["strike"])
    return max(spot - k, 0.0) if row["right"] == "C" else max(k - spot, 0.0)


def _with_deep_itm_near(chain: Chain, entry: Entry, snap: Snapshot) -> Chain:
    """`chain`, with each near leg that has no quote because its strike lies outside the strikes the
    chain holds read at its intrinsic value, on the near expiry's own session only. A store holds a band
    of strikes around the spot, and on a day the market runs a short leg can end far outside it, deep in
    the money or far out; with no reading the close before expiry never fires and the position settles
    with its far legs at their floor. Hours from expiry an option that far from the money has next to no
    time value, so intrinsic is the reading, provided the band's own edge strike shows next to none
    (`EDGE_TIME_VALUE`); earlier, or past a thin band, the leg stays unread. Only the close
    before expiry reads it, so no other exit fires or closes on a made-up mark. The row is `bounded`
    (never a real quote, so it does not count toward the structure's own prices) and `synthetic` (the
    close notes it). It has no spread, so the leg's exit slippage is nil."""
    if snap.session != entry.expiry:
        return chain
    rows = []
    for leg in entry.legs:
        if leg.expiry is not None or chain.get(leg.strike, leg.right) is not None:
            continue
        k = float(leg.strike)
        held = [
            r for r in chain.rows if r["right"] == leg.right and r.get("bid") is not None and r.get("ask")
        ]
        if not held:
            continue
        edge = min(held, key=lambda r: r["strike"]) if k < min(r["strike"] for r in held) else None
        edge = edge or (max(held, key=lambda r: r["strike"]) if k > max(r["strike"] for r in held) else None)
        # The edge strike is quoted, so its time value bounds what the made-up intrinsic leaves out: a
        # thin band whose edge still carries time value is no band to read past.
        if (
            edge is not None
            and (edge["bid"] + edge["ask"]) / 2 - _intrinsic(edge, snap.spot) <= EDGE_TIME_VALUE
        ):
            v = _intrinsic({"strike": k, "right": leg.right}, snap.spot)
            rows.append(
                {"strike": k, "right": leg.right, "bid": v, "ask": v, "bounded": True, "synthetic": True}
            )
    return Chain(chain.expiry, chain.rows + rows) if rows else chain


def _beyond_band(legs, chain: Chain) -> dict[tuple[float, str], float] | None:
    """The legs with no quote that lie beyond the strikes the chain holds on their side, each with the
    most it can be worth: the ask of the farthest strike held on that side, since an option further out
    is worth no more (`{}` when every leg is quoted). None when a leg is missing inside the band, or no
    strike on its side carries an ask: that leg has no reading at all.

    A store records a band of strikes around the spot, so on a day the market runs a far wing can
    leave it while the position is open; read as missing, no exit could fire for the rest of the day."""
    out: dict[tuple[float, str], float] = {}
    for leg in legs:
        q = chain.get(leg.strike, leg.right)
        if q is not None and q.get("ask"):
            continue
        held = [r for r in chain.rows if r["right"] == leg.right and r.get("ask") is not None]
        if not held:
            return None
        far = (
            max(held, key=lambda r: float(r["strike"]))
            if leg.right == "C"
            else min(held, key=lambda r: float(r["strike"]))
        )
        k = float(far["strike"])
        if not (leg.strike > k if leg.right == "C" else leg.strike < k):
            return None
        out[(float(leg.strike), leg.right)] = float(far["ask"])
    return out


class _Bounded:
    """A chain with each leg beyond its band priced at one end of what it can be worth: `low` puts the
    structure at the least it can be worth (a sold far leg at its cap, a bought one at 0), `high` at the
    most. The far legs' quotes are one price, bid and ask alike, and carry no delta."""

    def __init__(self, chain: Chain, legs, far: dict, *, low: bool):
        self.expiry, self.rows, self.strikes = chain.expiry, chain.rows, chain.strikes
        self._chain = chain
        self._far = {}
        sides = {(float(leg.strike), leg.right): leg.side for leg in legs}
        for key, cap in far.items():
            v = cap if (sides[key] < 0) == low else 0.0
            self._far[key] = {"strike": key[0], "right": key[1], "bid": v, "ask": v, "bounded": True}

    def get(self, strike: float, right: str) -> dict | None:
        return self._far.get((float(strike), right)) or self._chain.get(strike, right)


def _quoted(x: dict) -> bool:
    return bool(x["ask"]) or bool(x.get("bounded"))


def _credit_now(pos: Position, chain: Chain) -> float | None:
    """What the position's close would bring at mid (per share), None when a leg has no quote or the
    mid is one the structure cannot be worth (`pricing.within_bounds`): no reading, so no exit fires on
    it and the trailing stop's best does not move."""
    q = pricing.quotes_for(pos.entry.legs, chain)
    if q is None or not all(_quoted(x) for x, _ in q):
        return None
    now = sum(n * (x["bid"] + x["ask"]) / 2 for x, n in q)
    return now if pricing.within_bounds(pos.entry.legs, now) else None


def structure_width(pos: Position, chain: Chain) -> float | None:
    """The structure's bid/ask width per share (each leg's width times its size), None when a leg has
    no two-sided quote."""
    q = pricing.quotes_for(pos.entry.legs, chain)
    if q is None or not all(_quoted(x) for x, _ in q):
        return None
    return sum(abs(n) * (x["ask"] - x["bid"]) for x, n in q)


def _event_ahead(rule: dict, pos: Position, snap: Snapshot) -> tuple[str, bool] | None:
    """The first listed event the position must be out before, as (label, now): the next session's,
    closed at the rule's time, or today's when the position was carried into it from an earlier one (a
    close the session before was missed: a gap in the data, a late enrollment), closed at once. Unknown
    calendar days hold, as an entry's event check passes them."""
    if not snap.events:
        return None
    today = snap.session_date
    nxt = cal.next_trading_day(today)
    for label in rule.get("labels", []):
        if snap.session > pos.entry.session and snap.events.occurs(label, today, today, pos.symbol):
            return label, True
        if snap.events.occurs(label, nxt, nxt, pos.symbol):
            return label, False
    return None


def position_delta(pos: Position, chain: Chain) -> float | None:
    """The structure's delta per unit (each leg's quoted delta times its side), None when a leg is not
    listed or carries no delta: a missing delta is no reading, never zero."""
    total = 0.0
    for leg in pos.entry.legs:
        own = chain.for_leg(leg)
        q = None if own is None else own.get(leg.strike, leg.right)
        if q is None or q.get("delta") is None:
            return None
        total += leg.side * float(q["delta"])
    return total


def _trail_dollars(trail: dict | None, e) -> tuple[float, float] | None:
    """A trailing stop as (trail, activate) in whole-position dollars: as stated, or its percent of the
    entry's max profit. None when there is none, or a percent with no max profit to measure."""
    if not trail:
        return None
    if "dollars" in trail:
        return trail["dollars"], trail.get("activate_dollars", 0)
    if not e.max_profit:
        return None
    full = e.max_profit * pricing.MULTIPLIER * e.quantity
    return trail["pct"] / 100.0 * full, trail.get("activate_pct", 0) / 100.0 * full


#: `hold_sessions` closes in the last this-many minutes of its session: the at-the-close window the
#: scout writes and the Builder's default entry use, which holds the end-of-day histories' one tick.
HOLD_CLOSE_MIN = 5


def manage(pos: Position, snap: Snapshot) -> tuple[str, object] | None:
    """The exit due now, as (kind, detail), or None, checked in this order: a touch, avoid events, the
    stops (credit multiple, % of debit, dollars), a trailing stop, the profit targets (% of max profit,
    % of debit, dollars), a delta limit, a signal, a DTE, minutes before expiry, then sessions held;
    held to settlement when the arm has none. Dollar rules read the open P&L at the mid, whole-position
    dollars.

    - `max_spread: x`: while the structure's bid/ask is wider than $x a share, no exit is due and the
      trailing stop's peak is not moved: the close waits for a quote it can fill at, and settles at
      expiry if none comes.
    - `avoid_events: {"labels": [...], "before_close_min": n}`: closes n minutes (default 60) before
      the close on the session before a listed event (`_event_ahead`).
    - `stop_credit_multiple: m`: a credit entry closes when its loss reaches m times the credit
      received (a debit entry has no credit to measure, and this rule never fires on one).
    - `stop_debit_pct: p`: a debit entry closes when its loss reaches p% of the debit paid (never fires
      on a credit).
    - `profit_debit_pct: p`: a debit entry closes when its gain reaches p% of the debit paid (never fires
      on a credit), the profit target of a structure with no maximum profit, a calendar's.
    - `stop_dollars: x` / `profit_dollars: x`: the open P&L reaches -x / +x.
    - `trailing_stop: {"dollars": d, "activate_dollars": a}`: once the open P&L has reached a (default
      0), closes when it falls d below its best. In percent, `{"pct": p, "activate_pct": a}`: the same
      rule with d and a as p% and a% of the trade's max profit (whole-position dollars); a structure
      with no max profit has nothing to measure, and the rule never fires on one.
    - `delta_limit: x`: closes when the structure's delta per unit reaches x either way.
    - `close_at_dte: n`: closes at the first tick of a session n or fewer calendar days before expiry.
    - `hold_sessions: n`: closes in the last `HOLD_CLOSE_MIN` minutes of the nth trading session
      after the entry session (`core.calendar`'s trading days, a half day one of them, closing in its
      own last minutes), and at any tick of a later session, when that close was missed. An expiry
      before the nth session settles first; `max_spread` holds it as it holds every exit.

    A `signal` exit is a trigger of the entry's shape (`{"trigger": ..., "bar_minutes": N}`) read on the
    position's underlying: due when it fires inside its window. On the entry day only a firing after the
    entry minute counts, and core's trigger takes the day's first firing in the window, so a signal that
    first fired before the entry does not exit that day.

    A leg beyond the band of strikes the chain holds (`_beyond_band`) is read at both ends of what it
    can be worth, and an exit is due only when it is due on both readings; the trailing stop's best
    moves on the lower one."""
    chain = held_chain(pos.entry, snap)
    far = _beyond_band(pos.entry.legs, chain) if chain is not None and not far_legs(pos.entry.legs) else None
    if not far:
        return _manage(pos, snap, chain, peak=True)
    low = _manage(pos, snap, _Bounded(chain, pos.entry.legs, far, low=True), peak=True)
    high = _manage(pos, snap, _Bounded(chain, pos.entry.legs, far, low=False), peak=False)
    return low if (low is not None and high is not None) else None


def _manage(pos: Position, snap: Snapshot, chain, *, peak: bool) -> tuple[str, object] | None:
    """`manage` on one reading of the chain; `peak` says whether it may move the trailing stop's best."""
    r, e = pos.exit_rules, pos.entry
    touch = r.get("touch")
    if touch:
        limit = e.spot * (1 + touch["pct"] / 100.0) if "pct" in touch else e.spot + touch["points"]
        crossed = snap.spot <= limit if (touch.get("pct", touch.get("points")) < 0) else snap.spot >= limit
        if crossed:
            return "touch", limit
    if r.get("max_spread") is not None and chain is not None:
        width = structure_width(pos, chain)
        if width is not None and width > r["max_spread"] + 1e-9:
            return None
    now = _credit_now(pos, chain) if chain is not None else None
    credit = e.prices["mid"]
    pnl = None if now is None else round((credit + now) * pricing.MULTIPLIER * e.quantity, 2)
    if peak and pnl is not None and (pos.peak_pnl is None or pnl > pos.peak_pnl):
        pos.peak_pnl = pnl
    avoid = r.get("avoid_events")
    if avoid:
        ahead = _event_ahead(avoid, pos, snap)
        if ahead and (ahead[1] or snap.minute >= snap.close_minute - avoid.get("before_close_min", 60)):
            return "event", ahead[0]
    if r.get("stop_credit_multiple") and now is not None and credit > 0:
        loss = -(credit + now)
        if loss >= r["stop_credit_multiple"] * credit - 1e-9:
            return "stop", loss
    if r.get("stop_debit_pct") and now is not None and credit < 0:
        loss = -(credit + now)
        if loss >= r["stop_debit_pct"] / 100.0 * -credit - 1e-9:
            return "stop", loss
    if r.get("stop_dollars") and pnl is not None and pnl <= -r["stop_dollars"] + 1e-9:
        return "stop", pnl
    trail = _trail_dollars(r.get("trailing_stop"), e)
    if trail and pnl is not None and pos.peak_pnl is not None and pos.peak_pnl >= trail[1] - 1e-9:
        if pnl <= pos.peak_pnl - trail[0] + 1e-9:
            return "trailing_stop", pnl
    if r.get("profit_target_pct") and now is not None and e.max_profit:
        gained = credit + now
        if gained >= r["profit_target_pct"] / 100.0 * e.max_profit - 1e-9:
            return "profit_target", gained
    if r.get("profit_debit_pct") and now is not None and credit < 0:
        gained = credit + now
        if gained >= r["profit_debit_pct"] / 100.0 * -credit - 1e-9:
            return "profit_target", gained
    if r.get("profit_dollars") and pnl is not None and pnl >= r["profit_dollars"] - 1e-9:
        return "profit_target", pnl
    if r.get("delta_limit") is not None and chain is not None:
        delta = position_delta(pos, chain)
        if delta is not None and abs(delta) >= r["delta_limit"] - 1e-12:
            return "delta", round(delta, 4)
    if r.get("signal"):
        due, fired = trigger_due(r["signal"], snap)
        if due and (snap.session > e.session or fired > e.minute):
            return "signal", fired
    if r.get("close_at_dte") is not None:
        dte = (date.fromisoformat(e.expiry) - date.fromisoformat(snap.session)).days
        if dte <= r["close_at_dte"] and snap.session > e.session:
            return "dte", dte
    if r.get("close_before_expiry_min") is not None and snap.session == e.expiry:
        if snap.minute >= snap.close_minute - r["close_before_expiry_min"]:
            return "time", snap.minute
    if r.get("hold_sessions") and snap.session > e.session:
        held = cal.trading_days_between(date.fromisoformat(e.session), snap.session_date)
        if held > r["hold_sessions"] or (
            held == r["hold_sessions"] and snap.minute >= snap.close_minute - HOLD_CLOSE_MIN
        ):
            return "hold", held
    return None


def close_position(pos: Position, kind: str, snap: Snapshot, *, costs: dict | None = None) -> dict | None:
    """Close at `snap`'s quotes and return the trade, or None when the legs do not price yet or their
    mid is one the structure cannot be worth (`pricing.within_bounds`); either way the close is tried
    again on the next tick, and settles at expiry if none comes. Gross is mid to mid; each fill kind
    carries its own slippage and net. A leg beyond the chain's band (`_beyond_band`) closes at the end
    of its range that costs most: a sold far leg bought back at its cap, a bought one sold for 0."""
    e = pos.entry
    chain = held_chain(e, snap, closing=kind == "time")
    far = _beyond_band(e.legs, chain) if chain is not None and not far_legs(e.legs) else None
    if far:
        chain = _Bounded(chain, e.legs, far, low=True)
    q = pricing.quotes_for(e.legs, chain) if chain is not None else None
    # The closing order's legs (a held short is bought back), bounded rows out: one price, no spread.
    real = None if q is None else [(x, -n) for x, n in q if not x.get("bounded")]
    if real is None or (real and pricing.structure_prices(real) is None):
        return None
    exit_credit = sum(n * (x["bid"] + x["ask"]) / 2 for x, n in q)
    if not pricing.within_bounds(e.legs, exit_credit):
        return None
    slip = {k: pricing.slippage(k, real, e.quantity, pos.symbol, costs) for k in pricing.KINDS}
    fee = pricing.close_fee(pos.symbol, e.quantity, e.legs)
    trade = _trade(pos, kind, snap.session, snap.minute, exit_credit, slip, fee, 0.0)
    if any(x.get("synthetic") for x, _ in q):
        trade["estimated"] = True  # a near leg read at its intrinsic value (`_with_deep_itm_near`)
    if far:
        trade["bounded"] = True  # a leg beyond the band, closed at the costly end of its range
    return trade


# --------------------------------------------------------------------------- the roll
def exit_step(pos: Position, sig: tuple[str, object], snap: Snapshot, *, costs: dict | None = None) -> tuple:
    """What a due exit `sig` (`manage`'s) does to `pos` now: `("close", kind)` closes the whole position
    (`close_position`), `("roll", trade, entry)` closes the cycle as `trade` and holds `entry`, the
    successor, and `("wait", reason)` does nothing this tick.

    An exit rolls when the position's rules carry `roll` and name the exit in `roll.on`; any other exit
    closes the whole position. A roll whose far leg is `far_min_dte` or fewer calendar days from expiry
    closes the whole position, with the exit's own kind. A roll that cannot be made (`roll_position`'s
    reason) waits for the next tick; on the near expiry's own session, in its last `HOLD_CLOSE_MIN`
    minutes, it closes the whole position as `time` instead."""
    roll = pos.exit_rules.get("roll")
    kind = sig[0]
    if not roll or kind not in roll["on"]:
        return ("close", kind)
    e = pos.entry
    far = min(g.expiry for g in e.legs if g.expiry)
    if (date.fromisoformat(far) - snap.session_date).days <= roll["far_min_dte"]:
        return ("close", kind)
    made = roll_position(pos, snap, costs=costs)
    if not isinstance(made, str):
        return ("roll", *made)
    if snap.session == e.expiry and snap.minute >= snap.close_minute - HOLD_CLOSE_MIN:
        return ("close", "time")
    return ("wait", made)


def roll_expiry(roll: dict, snap: Snapshot, near: str, far: str) -> str | None:
    """The near expiry a roll moves to: the held rule's (`roll.expiry`) resolved on `snap`, strictly
    after the old `near` and before `far`, and not already due under the position's exits (more than
    `close_at_dte` days out where the arm sets it, whether or not that exit rolls; after the session).
    None when there is none."""
    rule = roll["expiry"]
    exits = roll.get("exits") or {}
    listed = sorted(e for e in snap.chains if near < e < far)
    dte = exits.get("close_at_dte")
    if dte is not None:
        listed = [e for e in listed if (date.fromisoformat(e) - snap.session_date).days > dte]
    if not listed:
        return None
    return _resolve(rule, dataclasses.replace(snap, chains={e: snap.chains[e] for e in listed}), after=near)


def roll_position(pos: Position, snap: Snapshot, *, costs: dict | None = None):
    """Roll `pos` on `snap`: every near leg bought back at the mid and re-placed by its own strike rule on
    the roll's expiry (`roll_expiry`), every far leg kept at its strike and expiry. Returns (trade, entry):
    the cycle closed as `roll`, the far legs valued at their mid with no fee or slippage, and the
    successor's entry, its far legs taken at that same mid and its fees and slippage the new near legs'
    alone. The long's spread is charged at its real open and close only, and the cycles' gross adds up to
    the chain's cash flows. Or the reason it cannot be made: `half_day`, `entry_session`, `no_expiry`,
    `strike:<leg>`, `unpriced`, `unrealistic_price` or `undefined_risk`."""
    e = pos.entry
    roll = pos.exit_rules["roll"]
    if cal.is_early_close(snap.session_date):
        return "half_day"
    if snap.session == e.session:
        return "entry_session"
    far_held = [g for g in e.legs if g.expiry]
    far = min(g.expiry for g in far_held)
    exits = {k: v for k, v in pos.exit_rules.items() if k != "roll"}
    expiry = roll_expiry({**roll, "exits": exits}, snap, e.expiry, far)
    if expiry is None:
        return "no_expiry"
    # On the near expiry's own session the old near legs are read as the close before expiry reads them
    # (`held_chain`'s `closing`): one outside the band at its intrinsic value.
    old = held_chain(e, snap, closing=snap.session == e.expiry)
    if old is None or far not in snap.chains:
        return "unpriced"
    chain = snap.chains[expiry].with_others({far: snap.chains[far]})
    chosen: dict[str, float] = {}
    legs: list[Leg] = []
    by_name = {g.name: g for g in e.legs}
    for spec in roll["legs"]:
        if spec.get("expiry") == "far":
            kept = by_name[spec["name"]]
            chosen[kept.name] = kept.strike
            legs.append(kept)
            continue
        k = strikes.pick(spec["strike"], spec["right"], snap, chain, chosen)
        if k is None or chain.get(k, spec["right"]) is None:
            return f"strike:{spec['name']}"
        chosen[spec["name"]] = k
        legs.append(Leg(spec["name"], spec["right"], spec["side"], k, None))
    near_old = [g for g in e.legs if not g.expiry]
    near_new = [g for g in legs if not g.expiry]
    out_q = pricing.quotes_for(near_old, old)
    far_q = pricing.quotes_for(far_held, chain)
    new_q = pricing.quotes_for(legs, chain)
    if out_q is None or far_q is None or new_q is None or not all(_quoted(x) for x, _ in out_q + far_q):
        return "unpriced"
    # The buyback order's legs, a leg read at its intrinsic value out: one price, no spread (as a close).
    buyback = [(x, -n) for x, n in out_q if not x.get("bounded")]
    sale = pricing.quotes_for(near_new, chain)
    prices = pricing.structure_prices(new_q)
    if (buyback and pricing.structure_prices(buyback) is None) or pricing.structure_prices(sale) is None:
        return "unpriced"
    if prices is None:
        return "unpriced"
    exit_credit = sum(n * (x["bid"] + x["ask"]) / 2 for x, n in out_q + far_q)
    if not pricing.within_bounds(e.legs, exit_credit) or not pricing.within_bounds(legs, -prices["mid"]):
        return "unrealistic_price"
    profit, loss = pricing.payoff_extremes(legs, prices["mid"])
    if loss is None:
        return "undefined_risk"
    qty, sym = e.quantity, pos.symbol
    slip_out = {k: pricing.slippage(k, buyback, qty, sym, costs) for k in pricing.KINDS}
    fee_out = pricing.close_fee(sym, qty, near_old)
    trade = _trade(pos, "roll", snap.session, snap.minute, exit_credit, slip_out, fee_out, 0.0)
    if any(x.get("synthetic") for x, _ in out_q):
        trade["estimated"] = True  # a near leg read at its intrinsic value (`_with_deep_itm_near`)
    successor = Entry(
        arm=e.arm,
        session=snap.session,
        minute=snap.minute,
        expiry=expiry,
        legs=legs,
        quantity=qty,
        prices=prices,
        max_loss=loss,
        max_profit=profit,
        spot=snap.spot,
        slippage={k: pricing.slippage(k, sale, qty, sym, costs) for k in pricing.KINDS},
        fees_open=pricing.open_fee(sym, qty, near_new),
    )
    return trade, successor


def settle_position(pos: Position, settle: float, session: str | None = None) -> dict:
    """Held to the expiry's settlement print `settle`: intrinsic value, no exit slippage. A far leg (one
    on a later expiry) is valued at its intrinsic too, the least a bought one is worth: such a position
    is meant to close before its near expiry (`arms` requires `close_before_expiry_min`). Such a trade
    carries `floor_settled`: its net is that floor, not a measured close."""
    e = pos.entry
    value = pricing.intrinsic_value(e.legs, settle)
    zero = dict.fromkeys(pricing.KINDS, 0.0)
    trade = _trade(
        pos,
        "settlement",
        session or e.expiry,
        None,
        value,
        zero,
        0.0,
        pricing.settlement_fee([g for g in e.legs if g.expiry is None], settle),
    )
    if far_legs(e.legs):
        trade["floor_settled"] = True
    return trade


def _trade(pos, kind, session, minute, exit_credit, exit_slip, close_fee, settlement) -> dict:
    e = pos.entry
    mult = pricing.MULTIPLIER * e.quantity
    gross = round((e.prices["mid"] + exit_credit) * mult, 2)
    fees = round(e.fees_open + close_fee, 2)
    slippage = {k: round(e.slippage[k] + exit_slip[k], 2) for k in pricing.KINDS}
    return {
        "arm": e.arm,
        "symbol": pos.symbol,
        "session": e.session,
        "entry_minute": e.minute,
        "expiry": e.expiry,
        "legs": [g.to_dict() for g in e.legs],
        "quantity": e.quantity,
        "risk": risk(e),
        "max_profit": None if e.max_profit is None else round(e.max_profit * mult, 2),
        "entry_mid": e.prices["mid"],
        "exit_kind": kind,
        "exit_session": session,
        "exit_minute": minute,
        "exit_mid": round(exit_credit, 4),
        "gross": gross,
        "fees": fees,
        "settlement": round(settlement, 2),
        "slippage": slippage,
        "net": {k: round(gross - fees - settlement - slippage[k], 2) for k in pricing.KINDS},
    }
