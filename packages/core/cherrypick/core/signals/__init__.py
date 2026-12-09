"""Entry signals: everything that turns bars into "it fired at 10:35", as pure functions.

A backtest, a paper or live loop, a console alert and a screener all ask this module whether a signal
fired, so the same bars always give the same firings. Choosing an ENTRY from the firings (a module's
entry window, its cadence) is not here: that belongs to the entry trigger (#1178).

**A signal is a dict** (`spec`) with a `kind` and that kind's parameters, plus the firing rules every
kind shares. `validate` refuses an unknown key, a missing parameter or a bad value, naming the path:
a misspelt key that defaulted silently would change what a study measured without a word.

**Two forms from one definition.** `state(spec, bars)` is true or false at each bar ("RSI(14) is above
70"); `firings(spec, bars)` is the bars where it fired ("RSI(14) crosses above 70"). An event is a
bar where the state turns true while the signal is armed, so the two forms cannot disagree about
what 70 means. `None` in a state is "not yet defined" (the indicator's window is not full, the
opening range is not done): it never fires and never arms.

**Bars** are `Bar`s, oldest first, any one width: `from_trail` cuts a session's spot trail into
N-minute bars (a bar is returned only once it has completed), `daily` takes one row per session. A
signal is evaluated at each bar's close, and a firing's `minute` is the bar's `end`.

**Firing rules** (every kind):

- `confirm` (default 1): the state must hold for this many bars in a row; the signal fires on the
  last of them. A run broken before then fires nothing.
- `reset` (default 0): after firing, the signal re-arms only once its value has gone back past the
  threshold by at least this much, in the kind's own units (RSI points, percent, index points). A
  kind with no value takes no reset.
- `first_of_day` (default false): at most one firing per session.
- `latest` (default none): no firing on a bar that ends after this time ("HH:MM", Eastern).
- `only_when` (default none): other signals whose STATE must be true on the firing bar. A firing
  they stop is not a firing: it does not count toward `first_of_day`, but the signal is spent as if
  it had fired, since the cross happened. A filter may name its own `bar_minutes` (a five-minute
  trigger filtered by fifteen-minute ADXR): it is read on the trigger's bars put together into bars of
  that width (`widen`, cut from 09:30 as `from_trail` cuts them), and at each trigger bar only the last
  of them completed by that bar's end counts, never the one still forming. Before the first has
  completed the filter is undefined and stops the firing. Across the close the session's first trigger
  bars read the previous session's last wide bar, as a series of intraday bars reads across it. A
  trigger bar that does not fit inside one wide bar (wider than it, or a daily bar) is refused.
  `bar_minutes` is a filter's key only.

**Arming.** A *session* kind (gap, change, opening range, prior session, a session extreme or
distance, a market event) starts every session armed: a gap is news at the open. A *continuous* kind
(crosses, ranges, consecutive closes, an N-bar extreme or distance) is armed only after it has been
seen false, so a series that is already above 70 when its window fills has not crossed anything.
With `seed: false` its indicator is computed within each session and arming starts over each
session; with `seed: true` earlier sessions' bars warm the indicator and arming carries across the
close. An N-bar window spans the close by definition, so its arming always carries. A *candle*
pattern is a fact about one bar (and the one or two bars before it), so it is armed on every bar:
two inside bars in a row are two firings. A candle takes no `confirm` and no `reset`.

**The gap** is the session's first bar against the previous session's close, in percent. It reads the
first bar's open by default; with `at: "first_bar_close"` it reads that bar's close instead (9:35 on
five-minute bars), and is defined only from that bar on, as every bar is. `at` is the one optional
parameter a kind takes (`OPTIONAL`, which the Builder's schema lists beside the required ones); a
spec without it reads, and versions, as before.

**Trend and a fixed price.** `trend` is a source rising (or falling) on each of its last `n` bars,
each value above (below) the one before; its value is the change over those `n` bars, in the
source's units. `change_from` is the close against a fixed `price`, in percent past `pct` (up or
down). Both are continuous.

**Market events** come from the caller: `firings(spec, bars, events={"fomc": [...ISO dates]})`. A
label the spec names and the caller does not supply is refused, never read as "no events". The
event kind fires once on each target session, on the first bar that ends at or after its `at`
time; its target is the event date itself, or `days` sessions (trading days, `core.calendar`) or
calendar days before or after it. A calendar-day target that is not a trading day never fires.

**Candlestick patterns**, on one bar's body (|close - open|), range (high - low) and shadows:

- `doji`: a body no more than `body_pct` percent of a non-zero range.
- `hammer`: a body no more than `body_pct` percent of the range, a lower shadow at least
  `shadow_ratio` times the body, and an upper shadow no longer than the body.
  `shooting_star` is its mirror (the long shadow above).
- `bullish_engulfing`: the bar before closed down, this one closes up, and this body covers that
  one (opens at or under its close, closes at or over its open) and is larger. `bearish_engulfing`
  is its mirror.
- `inside_bar`: a high under the bar before's high and a low over its low. `outside_bar`: a high over
  it and a low under it.
- `morning_star`, on three bars: the first closes down; the second's body sits wholly under the
  first's (its top under the first close) and is smaller than each of the other two; the third closes
  up, more than `penetration` (a fraction from 0 to 1, as TA-Lib's) of the first body above the first
  close. `morning_doji_star` wants the middle bar a doji at `body_pct` instead of merely smaller.
  `evening_star` and `evening_doji_star` are their mirrors. This is TA-Lib's shape with its
  average-body thresholds (a long first body, a short star) read instead against the three bars' own
  bodies, so the two can disagree. The gap between bodies is TA-Lib's rule and is rare on intraday
  bars, where a bar opens where the one before closed: on those a star seldom fires at all.

A pattern says nothing about the trend it appears in; that is what `only_when` is for. The bars
before are the previous bars in the series, across the close for intraday bars.

**Swing breaks** read swing points: a swing high is a bar whose high is above each of the `k` bars
before it and not passed by any of the `k` after (`core.indicators.swing_points`, the rule the
divergence already uses; lows mirrored). A swing point is known only `k` bars after it, so at each bar
only the swing points confirmed by then are read.

- `level_break`: the close beyond the latest confirmed swing high (`side: resistance`, above it) or
  swing low (`side: support`, below it).
- `trendline_break`: the close beyond the straight line through the latest two confirmed swing highs
  (resistance) or lows (support), extended to this bar. Distance along the line is counted in bars,
  so an overnight gap is one step; the line's slope is not restricted.
- `consolidation_break`: the `n` bars before this one span no more than `max_pct` percent of their
  low, and this bar closes above their high (`side: above`) or below their low (`side: below`).

All three are continuous: armed on a false state, carried across the close.

**Volume and VWAP sources** (an `a` or `b` of a cross or range):

- `{"name": "vwap", "anchor": A, "price": P, "weight": W}`: the running weighted mean of each bar's
  price `P` (`close`, `hlc3` or `ohlc4`) from the anchor. `A` is `"session"` (each session's first
  bar), a time `"HH:MM"` (each session's first bar starting at or after it; undefined before), or
  `{"event": label}` (the first bar of each session the label falls on, carried across sessions
  until the next; undefined before the first). `W` is `volume` (a true VWAP) or `equal` (every bar
  weighs the same: the declared stand-in for an index with no volume of its own).
- `{"name": "vwap_band", ...the vwap keys..., "k": x, "side": "upper" | "lower"}`: the VWAP plus or
  minus x weighted standard deviations of the price about it, over the same bars.
- `{"name": "relative_volume", "n": N}`: the bar's volume over the mean volume of the bar starting
  at the same minute in each of the N sessions before (undefined until there are N).
- `{"name": "volume_ratio", "n": N}`: the bar's volume over the mean of the N bars before it, across
  the close (a volume surge is a cross of it above a number).

**Reference levels** (also an `a` or `b`, most often the `b` a close crosses):

- `{"name": "prior_period", "period": "session" | "week" | "month", "side": "high" | "low"}`: the
  high (or low) of the previous session, ISO week or calendar month. A period is read only when the
  bars hold every one of its trading days (`core.calendar`); otherwise the level is undefined, never
  the extreme of the part that is there. An intraday signal carries a few earlier sessions, so its
  week and month levels are mostly undefined; a daily signal's bars hold them.
- `{"name": "opening_range", "minutes": N, "level": "high" | "low" | "mid"}`: the session's first N
  minutes' high, low or midpoint, defined from the first bar that starts once the range is done,
  and only when the bars cover the range without a gap.

These span sessions by their own definition (an anchor, the sessions before), so a signal's `seed`
does not split them. A source that reads volume (`needs_volume`) refuses bars without it
(`MissingVolume`): a missing volume is never a zero. `from_trail` takes `(minute, price, volume)`
ticks (a bar's volume is the sum of its ticks', missing if any tick's is) and `daily` a `volume`
column.

**A source some bars back.** Any source takes `ago: n` (`SOURCE_RULES`): each bar reads the
source's value n bars earlier, over the run of bars it is computed on (all of them with `seed` or for a
source that spans sessions, else the session's own), and is undefined on that run's first n bars.
The count starts at the bar a signal is read on: on completed daily bars that is the last completed
session, so `ago: 1` is the session before it; on a developing daily bar (today's, as it stands) it is
today, so `ago: 1` is the last completed session and never the price now.

**Other price sources.** `{"name": "ibs"}` is the internal bar strength, (close - low) / (high - low),
0 at the low and 1 at the high; a bar with no range is undefined. `consecutive` compares each bar's
close by default; with `price` (`open`, `high`, `low`) it compares that price instead, so three lower
lows is `{"kind": "consecutive", "direction": "down", "n": 3, "price": "low"}`.

The defaults above are the identity of each rule (confirm once, no reset, no limit), not choices a
study inherits: a kind's own parameters have no defaults at all.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from cherrypick.core import calendar as cal
from cherrypick.core import indicators as ind

OPEN_MINUTE = 570  # 09:30 ET
CLOSE_MINUTE = 960  # 16:00 ET


@dataclass(frozen=True)
class Bar:
    """One bar: its session (ISO date), its start and end in minutes since midnight Eastern, and its
    prices. A daily bar runs 09:30 to 16:00."""

    session: str
    start: int
    end: int
    open: float
    high: float
    low: float
    close: float
    volume: float | None = None


class MissingVolume(ValueError):
    """A volume or volume-weighted source was given bars without volume."""


@dataclass(frozen=True)
class Firing:
    """A bar where a signal fired: its index in the bars given, its session, the minute it closed,
    and the kind's value there (None for a kind without one)."""

    index: int
    session: str
    minute: int
    value: float | None


# --- bars -------------------------------------------------------------------------------------------


def _bucket_start(minute: int, size: int) -> int:
    """The start of the `size`-minute bar from 09:30 that `minute` falls in."""
    return OPEN_MINUTE + ((minute - OPEN_MINUTE) // size) * size


def from_trail(
    session: str, trail: Iterable[tuple[int, float]], size: int, *, until: int | None = None
) -> list[Bar]:
    """A session's spot trail, `(minute, price)` or `(minute, price, volume)` ticks, as `size`-minute
    bars from 09:30, oldest first. Ticks before the open or at or after the close are ignored, and a
    bucket with no tick is absent, never filled in. A bar's volume is the sum of its ticks' volumes,
    None if any tick has none. With `until`, only bars that have completed by then are returned (a bar
    from `start` completes at `start + size`), so a live reading never uses a half-formed bar."""
    if size <= 0:
        raise ValueError("size must be a positive number of minutes")
    buckets: dict[int, list[float]] = {}
    volumes: dict[int, float | None] = {}
    for tick in sorted(trail, key=lambda p: p[0]):
        minute, price = tick[0], tick[1]
        if not OPEN_MINUTE <= minute < CLOSE_MINUTE:
            continue
        start = _bucket_start(minute, size)
        buckets.setdefault(start, []).append(float(price))
        v = tick[2] if len(tick) > 2 else None
        if start not in volumes:
            volumes[start] = None if v is None else float(v)
        elif volumes[start] is not None:
            volumes[start] = None if v is None else volumes[start] + float(v)
    out = []
    for start in sorted(buckets):
        end = min(start + size, CLOSE_MINUTE)
        if until is not None and end > until:
            continue
        p = buckets[start]
        out.append(Bar(session, start, end, p[0], max(p), min(p), p[-1], volumes[start]))
    return out


def widen(bars: Sequence[Bar], size: int) -> list[Bar]:
    """`bars` put together into `size`-minute bars from 09:30, as `from_trail` cuts a trail: the first
    open, the highest high, the lowest low, the last close, the summed volume (None if any part has
    none), and the end the width gives, capped at the close. A bar that does not fit inside one of them
    is refused."""
    out: list[Bar] = []
    for b in bars:
        start = _bucket_start(b.start, size)
        end = min(start + size, CLOSE_MINUTE)
        if b.start < OPEN_MINUTE or b.end > end:
            raise ValueError(f"the {b.start}-{b.end} bar on {b.session} does not fit in {size}-minute bars")
        last = out[-1] if out else None
        if last is not None and (last.session, last.start) == (b.session, start):
            volume = None if last.volume is None or b.volume is None else last.volume + b.volume
            high, low = max(last.high, b.high), min(last.low, b.low)
            out[-1] = Bar(b.session, start, end, last.open, high, low, b.close, volume)
        else:
            out.append(Bar(b.session, start, end, b.open, b.high, b.low, b.close, b.volume))
    return out


def daily(rows: Iterable[Mapping]) -> list[Bar]:
    """One bar per session from rows with `session`, `open`, `high`, `low`, `close` (and `volume`,
    when the rows carry it), oldest first."""
    out = [
        Bar(
            str(r["session"]),
            OPEN_MINUTE,
            CLOSE_MINUTE,
            float(r["open"]),
            float(r["high"]),
            float(r["low"]),
            float(r["close"]),
            None if r.get("volume") is None else float(r["volume"]),
        )
        for r in rows
    ]
    return sorted(out, key=lambda b: b.session)


def with_volume(bars: Sequence[Bar], volumes: Mapping[str, Mapping[int, float]]) -> list[Bar]:
    """The bars with volume from another series: `volumes` maps a session to {minute: the volume of the
    one-minute bar starting then}. A bar's volume is the sum over its minutes, None when any minute is
    missing (a gap is never a zero). How a module comes by the minutes (a recorded store, differences
    of a day-volume counter) is the module's; reading them onto bars is here, so every path agrees."""
    out = []
    for b in bars:
        day = volumes.get(b.session) or {}
        mins = [day.get(m) for m in range(b.start, b.end)]
        v = None if any(x is None for x in mins) else float(sum(mins))  # type: ignore[arg-type]
        out.append(Bar(b.session, b.start, b.end, b.open, b.high, b.low, b.close, v))
    return out


def _sessions(bars: Sequence[Bar]) -> list[tuple[int, int]]:
    """(first, last + 1) index of each session's run of bars."""
    out, start = [], 0
    for i in range(1, len(bars) + 1):
        if i == len(bars) or bars[i].session != bars[start].session:
            out.append((start, i))
            start = i
    return out


# --- indicators as series over bars -------------------------------------------------------------------

_SOURCES: dict[str, tuple[str, ...]] = {
    "close": (),
    "sma": ("n",),
    "ema": ("n",),
    "rsi": ("n",),
    "cci": ("n",),
    "adx": ("n",),
    "adxr": ("n",),
    "dmi": ("n", "output"),
    "atr": ("n",),
    "stochastic": ("k_period", "k_smooth", "d_smooth", "output"),
    "macd": ("fast", "slow", "signal", "output"),
    "vwap": ("anchor", "price", "weight"),
    "vwap_band": ("anchor", "price", "weight", "k", "side"),
    "relative_volume": ("n",),
    "volume_ratio": ("n",),
    "prior_period": ("period", "side"),
    "opening_range": ("minutes", "level"),
    "ibs": (),
}
_OUTPUTS = {"stochastic": ("k", "d"), "macd": ("line", "signal", "histogram"), "dmi": ("plus", "minus")}
#: Sources computed over all the bars whatever the signal's `seed`: they span sessions by definition.
_SPANNING = frozenset(
    {"vwap", "vwap_band", "relative_volume", "volume_ratio", "prior_period", "opening_range"}
)
_PERIODS = ("session", "week", "month")
_LEVELS = ("high", "low", "mid")
_PRICES = ("close", "hlc3", "ohlc4")


def _reads_volume(src: Mapping) -> bool:
    return src["name"] in ("relative_volume", "volume_ratio") or (
        src["name"] in ("vwap", "vwap_band") and src["weight"] == "volume"
    )


def needs_volume(spec: Mapping) -> bool:
    """Whether a (valid) signal reads bar volume: one of its sources, or an `only_when` signal's."""
    srcs = [spec.get(k) for k in ("a", "b")]
    if any(isinstance(s, Mapping) and _reads_volume(s) for s in srcs):
        return True
    return any(needs_volume(o) for o in spec.get("only_when", ()))


def _volumes(bars: Sequence[Bar], name: str) -> list[float]:
    vols = [b.volume for b in bars]
    if any(v is None for v in vols):
        raise MissingVolume(f"{name} reads bar volume, and these bars carry none")
    return [float(v) for v in vols]  # type: ignore[arg-type]


def _price(b: Bar, how: str) -> float:
    if how == "close":
        return b.close
    if how == "hlc3":
        return (b.high + b.low + b.close) / 3.0
    return (b.open + b.high + b.low + b.close) / 4.0


def _anchor_starts(anchor: object, bars: Sequence[Bar], events: Events) -> list[bool | None]:
    """Per bar: True where a new anchor begins, False where the running sum carries on, None where
    no anchor has begun yet (the value is undefined)."""
    out: list[bool | None] = [None] * len(bars)
    if anchor == "session":
        for a, b in _sessions(bars):
            out[a] = True
            for i in range(a + 1, b):
                out[i] = False
        return out
    if isinstance(anchor, str):
        at = _minute(anchor)
        for a, b in _sessions(bars):
            began = False
            for i in range(a, b):
                if bars[i].start >= at:
                    out[i] = not began
                    began = True
        return out
    label = anchor["event"]  # type: ignore[index]
    if events is None or label not in events:
        raise ValueError(f"vwap anchor: no dates supplied for event {label!r}")
    days = {str(d) for d in events[label]}
    began = False
    for a, b in _sessions(bars):
        if bars[a].session in days:
            out[a], began = True, True
        elif began:
            out[a] = False
        for i in range(a + 1, b):
            out[i] = out[a] if out[a] is None else False
    return out


def _vwap(src: Mapping, bars: Sequence[Bar], events: Events) -> list[float | None]:
    weights = _volumes(bars, src["name"]) if src["weight"] == "volume" else [1.0] * len(bars)
    starts = _anchor_starts(src["anchor"], bars, events)
    out: list[float | None] = [None] * len(bars)
    w = wp = wpp = 0.0
    for i, b in enumerate(bars):
        if starts[i] is None:
            continue
        if starts[i]:
            w = wp = wpp = 0.0
        p = _price(b, src["price"])
        w += weights[i]
        wp += weights[i] * p
        wpp += weights[i] * p * p
        if w <= 0:
            continue
        mean = wp / w
        if src["name"] == "vwap":
            out[i] = mean
        else:
            sd = max(wpp / w - mean * mean, 0.0) ** 0.5
            out[i] = mean + (1.0 if src["side"] == "upper" else -1.0) * float(src["k"]) * sd
    return out


def _relative_volume(src: Mapping, bars: Sequence[Bar]) -> list[float | None]:
    vols = _volumes(bars, src["name"])
    n = src["n"]
    out: list[float | None] = [None] * len(bars)
    seen: dict[int, list[float]] = {}  # bar start -> volumes of the sessions before, oldest first
    for a, b in _sessions(bars):
        today = {}
        for i in range(a, b):
            before = seen.get(bars[i].start, [])
            if len(before) >= n:
                mean = sum(before[-n:]) / n
                out[i] = None if mean <= 0 else vols[i] / mean
            today[bars[i].start] = vols[i]
        for start, v in today.items():
            seen.setdefault(start, []).append(v)
    return out


def _volume_ratio(src: Mapping, bars: Sequence[Bar]) -> list[float | None]:
    vols = _volumes(bars, src["name"])
    n = src["n"]
    out: list[float | None] = [None] * len(bars)
    for i in range(n, len(bars)):
        mean = sum(vols[i - n : i]) / n
        out[i] = None if mean <= 0 else vols[i] / mean
    return out


def _period_key(session: str, period: str) -> tuple:
    d = date.fromisoformat(session)
    if period == "week":
        y, w, _ = d.isocalendar()
        return (y, w)
    if period == "month":
        return (d.year, d.month)
    return (session,)


def _period_days(key: tuple, period: str) -> set[str]:
    """Every trading day of the period `key` names."""
    if period == "session":
        return {key[0]}
    if period == "week":
        first = date.fromisocalendar(key[0], key[1], 1)
        days = [first + timedelta(days=i) for i in range(5)]
    else:
        first = date(key[0], key[1], 1)
        nxt = date(key[0] + (key[1] == 12), key[1] % 12 + 1, 1)
        days = [first + timedelta(days=i) for i in range((nxt - first).days)]
    return {d.isoformat() for d in days if cal.is_trading_day(d)}


def _prior_period(src: Mapping, bars: Sequence[Bar]) -> list[float | None]:
    """The previous period's high (or low) at each bar, None while that period is not wholly held."""
    period, high = src["period"], src["side"] == "high"
    extremes: dict[tuple, float] = {}
    held: dict[tuple, set[str]] = {}
    order: list[tuple] = []
    for b in bars:
        k = _period_key(b.session, period)
        if k not in extremes:
            order.append(k)
            extremes[k] = b.high if high else b.low
        else:
            extremes[k] = max(extremes[k], b.high) if high else min(extremes[k], b.low)
        held.setdefault(k, set()).add(b.session)
    level: dict[tuple, float | None] = {}
    for prev, k in zip(order, order[1:], strict=False):
        whole = held[prev] >= _period_days(prev, period)
        # The period before must be the one just before: a gap of a whole period reads nothing.
        adjacent = _next_period(prev, period) == k
        level[k] = extremes[prev] if whole and adjacent else None
    return [level.get(_period_key(b.session, period)) for b in bars]


def _next_period(key: tuple, period: str) -> tuple:
    if period == "session":
        return (cal.next_trading_day(date.fromisoformat(key[0])).isoformat(),)
    if period == "week":
        d = date.fromisocalendar(key[0], key[1], 1) + timedelta(days=7)
        y, w, _ = d.isocalendar()
        return (y, w)
    return (key[0] + (key[1] == 12), key[1] % 12 + 1)


def _opening_range_bounds(bars: Sequence[Bar], a: int, b: int, done: int) -> tuple[float, float] | None:
    """The session's opening range (high, low) over the bars a..b, when they cover 09:30 to `done`
    without a gap; None otherwise."""
    inside = [bars[i] for i in range(a, b) if bars[i].end <= done]
    covered = (
        inside
        and inside[0].start == OPEN_MINUTE
        and inside[-1].end == done
        and all(x.end == y.start for x, y in zip(inside, inside[1:], strict=False))
    )
    if not covered:
        return None
    return max(x.high for x in inside), min(x.low for x in inside)


def _opening_range_level(src: Mapping, bars: Sequence[Bar]) -> list[float | None]:
    done = OPEN_MINUTE + int(src["minutes"])
    out: list[float | None] = [None] * len(bars)
    for a, b in _sessions(bars):
        got = _opening_range_bounds(bars, a, b, done)
        if got is None:
            continue
        hi, lo = got
        v = {"high": hi, "low": lo, "mid": (hi + lo) / 2.0}[src["level"]]
        for i in range(a, b):
            if bars[i].start >= done:
                out[i] = v
    return out


def _source_series(src: Mapping, bars: Sequence[Bar]) -> list[float | None]:
    highs = [b.high for b in bars]
    lows = [b.low for b in bars]
    closes = [b.close for b in bars]
    name = src["name"]
    if name == "close":
        return list(closes)
    if name == "ibs":
        return ind.ibs(highs, lows, closes)
    if name == "sma":
        return ind.sma(closes, src["n"])
    if name == "ema":
        return ind.ema(closes, src["n"])
    if name == "rsi":
        return ind.rsi(closes, src["n"])
    if name == "cci":
        return ind.cci(highs, lows, closes, src["n"])
    if name == "adx":
        return ind.adx(highs, lows, closes, src["n"])
    if name == "adxr":
        return ind.adxr(highs, lows, closes, src["n"])
    if name == "dmi":
        plus, minus = ind.directional(highs, lows, closes, src["n"])
        return plus if src["output"] == "plus" else minus
    if name == "atr":
        return ind.atr(highs, lows, closes, src["n"])
    if name == "stochastic":
        k, d = ind.stochastic(highs, lows, closes, src["k_period"], src["k_smooth"], src["d_smooth"])
        return k if src["output"] == "k" else d
    line, sig, hist = ind.macd(closes, src["fast"], src["slow"], src["signal"])
    return {"line": line, "signal": sig, "histogram": hist}[src["output"]]


def source(src: Mapping, bars: Sequence[Bar], *, seed: bool, events: Events = None) -> list[float | None]:
    """An indicator over the bars. With `seed`, computed over all of them, so earlier sessions warm it;
    without, computed within each session, so every session starts cold. A VWAP or volume source spans
    sessions by its own definition and ignores `seed`; an event anchor reads `events`. With `ago: n`,
    each bar reads the source's own value n bars earlier, over the same run of bars it is computed on
    (all of them, or the session's), and nothing before that run's nth bar."""
    now = _source_now(src, bars, seed=seed, events=events)
    lag = src.get("ago")
    if not lag:
        return now
    runs = [(0, len(bars))] if seed or src["name"] in _SPANNING else _sessions(bars)
    out: list[float | None] = [None] * len(bars)
    for a, b in runs:
        for i in range(a + lag, b):
            out[i] = now[i - lag]
    return out


def _source_now(
    src: Mapping, bars: Sequence[Bar], *, seed: bool, events: Events = None
) -> list[float | None]:
    name = src["name"]
    if name in ("vwap", "vwap_band"):
        return _vwap(src, bars, events)
    if name == "relative_volume":
        return _relative_volume(src, bars)
    if name == "volume_ratio":
        return _volume_ratio(src, bars)
    if name == "prior_period":
        return _prior_period(src, bars)
    if name == "opening_range":
        return _opening_range_level(src, bars)
    if seed:
        return _source_series(src, bars)
    out: list[float | None] = []
    for a, b in _sessions(bars):
        out.extend(_source_series(src, bars[a:b]))
    return out


# --- kinds ------------------------------------------------------------------------------------------
#
# Each kind returns (state, value) per bar. `value` is the signed distance INTO the state in the kind's
# own units, so the state is true where the value clears zero, and `reset` reads it. A kind with no
# meaningful distance returns value None.

Series = tuple[list[bool | None], list[float | None] | None]


def _sign(direction: str) -> float:
    return 1.0 if direction in ("above", "up", "high", "enters", "rising") else -1.0


def _cross(spec: Mapping, bars: Sequence[Bar], events: Events = None) -> Series:
    a = source(spec["a"], bars, seed=spec["seed"], events=events)
    b_spec = spec["b"]
    b = (
        [float(b_spec)] * len(bars)
        if isinstance(b_spec, (int, float))
        else source(b_spec, bars, seed=spec["seed"], events=events)
    )
    sense = _sign(spec["direction"])
    value = [None if x is None or y is None else sense * (x - y) for x, y in zip(a, b, strict=True)]
    return [None if v is None else v > 0 for v in value], value


def _range(spec: Mapping, bars: Sequence[Bar], events: Events = None) -> Series:
    lo, hi = float(spec["low"]), float(spec["high"])
    a = source(spec["a"], bars, seed=spec["seed"], events=events)
    sense = _sign(spec["direction"])
    value = [None if x is None else sense * min(x - lo, hi - x) for x in a]
    if spec["direction"] == "enters":
        state = [None if x is None else lo <= x <= hi for x in a]
    else:
        state = [None if x is None else not lo <= x <= hi for x in a]
    return state, value


def _prior_close(bars: Sequence[Bar], first: int) -> float | None:
    return bars[first - 1].close if first > 0 else None


def _gap(spec: Mapping, bars: Sequence[Bar]) -> Series:
    sense, pct = _sign(spec["direction"]), float(spec["pct"])
    state: list[bool | None] = [None] * len(bars)
    value: list[float | None] = [None] * len(bars)
    for a, b in _sessions(bars):
        prior = _prior_close(bars, a)
        if prior is None:
            continue
        ref = bars[a].close if spec.get("at", "open") == "first_bar_close" else bars[a].open
        v = sense * (ref / prior - 1.0) * 100.0 - pct
        for i in range(a, b):
            state[i], value[i] = v >= 0, v
    return state, value


def _gap_fill(spec: Mapping, bars: Sequence[Bar]) -> Series:
    pct = float(spec["min_pct"])
    state: list[bool | None] = [None] * len(bars)
    for a, b in _sessions(bars):
        prior = _prior_close(bars, a)
        if prior is None:
            continue
        gap = (bars[a].open / prior - 1.0) * 100.0
        filled = False
        for i in range(a, b):
            if abs(gap) >= pct and not filled:
                filled = bars[i].low <= prior if gap > 0 else bars[i].high >= prior
            state[i] = filled
    return state, None


def _change(spec: Mapping, bars: Sequence[Bar]) -> Series:
    sense, pct = _sign(spec["direction"]), float(spec["pct"])
    state: list[bool | None] = [None] * len(bars)
    value: list[float | None] = [None] * len(bars)
    for a, b in _sessions(bars):
        ref = bars[a].open if spec["from"] == "open" else _prior_close(bars, a)
        if ref is None:
            continue
        for i in range(a, b):
            v = sense * (bars[i].close / ref - 1.0) * 100.0 - pct
            state[i], value[i] = v >= 0, v
    return state, value


def _opening_range(spec: Mapping, bars: Sequence[Bar]) -> Series:
    done = OPEN_MINUTE + int(spec["minutes"])
    sense = _sign(spec["side"])
    state: list[bool | None] = [None] * len(bars)
    value: list[float | None] = [None] * len(bars)
    for a, b in _sessions(bars):
        got = _opening_range_bounds(bars, a, b, done)
        if got is None:
            continue
        hi, lo = got
        for i in range(a, b):
            if bars[i].start < done:
                continue
            v = bars[i].close - hi if sense > 0 else lo - bars[i].close
            state[i], value[i] = v > 0, v
    return state, value


def _prior_session(spec: Mapping, bars: Sequence[Bar]) -> Series:
    sense = _sign(spec["side"])
    state: list[bool | None] = [None] * len(bars)
    value: list[float | None] = [None] * len(bars)
    runs = _sessions(bars)
    for (pa, pb), (a, b) in zip(runs, runs[1:], strict=False):
        hi = max(bars[i].high for i in range(pa, pb))
        lo = min(bars[i].low for i in range(pa, pb))
        for i in range(a, b):
            v = bars[i].close - hi if sense > 0 else lo - bars[i].close
            state[i], value[i] = v > 0, v
    return state, value


def _new_extreme(spec: Mapping, bars: Sequence[Bar]) -> Series:
    sense = _sign(spec["side"])
    look = spec["lookback"]
    state: list[bool | None] = [None] * len(bars)
    value: list[float | None] = [None] * len(bars)
    windows: list[tuple[int, int]] = []
    if look == "session":
        for a, b in _sessions(bars):
            windows.extend((a, i) for i in range(a, b))
    else:
        n = int(look)
        windows = [(i - n, i) for i in range(len(bars))]
    for i, (a, _) in enumerate(windows):
        if a < 0 or a >= i:
            continue
        if sense > 0:
            v = bars[i].high - max(bars[j].high for j in range(a, i))
        else:
            v = min(bars[j].low for j in range(a, i)) - bars[i].low
        state[i], value[i] = v > 0, v
    return state, value


def _consecutive(spec: Mapping, bars: Sequence[Bar]) -> Series:
    n, sense = int(spec["n"]), _sign(spec["direction"])
    price = spec.get("price", "close")
    at = [getattr(b, price) for b in bars]
    state: list[bool | None] = [None] * len(bars)
    runs = [(0, len(bars))] if spec["seed"] else _sessions(bars)
    for a, b in runs:
        for i in range(a + n, b):
            state[i] = all(sense * (at[j] - at[j - 1]) > 0 for j in range(i - n + 1, i + 1))
    return state, None


def _trend(spec: Mapping, bars: Sequence[Bar], events: Events = None) -> Series:
    """The source higher (lower) than the bar before on each of the last `n` bars; within each session
    unless `seed`, as `consecutive`."""
    n, sense = int(spec["n"]), _sign(spec["direction"])
    a = source(spec["a"], bars, seed=spec["seed"], events=events)
    state: list[bool | None] = [None] * len(bars)
    value: list[float | None] = [None] * len(bars)
    runs = [(0, len(bars))] if spec["seed"] else _sessions(bars)
    for lo, hi in runs:
        for i in range(lo + n, hi):
            window = a[i - n : i + 1]
            if any(x is None for x in window):
                continue
            state[i] = all(sense * (window[j] - window[j - 1]) > 0 for j in range(1, n + 1))
            value[i] = sense * (window[-1] - window[0])
    return state, value


def _change_from(spec: Mapping, bars: Sequence[Bar]) -> Series:
    ref, sense, pct = float(spec["price"]), _sign(spec["direction"]), float(spec["pct"])
    value = [sense * (b.close / ref - 1.0) * 100.0 - pct for b in bars]
    return [v >= 0 for v in value], value


def _distance(spec: Mapping, bars: Sequence[Bar]) -> Series:
    """How far the close sits from the window's high (or low), in percent of it. The window includes
    the bar itself: the session so far, or the last N bars."""
    side, look, pct = spec["side"], spec["lookback"], float(spec["pct"])
    within = spec["direction"] == "within"
    state: list[bool | None] = [None] * len(bars)
    value: list[float | None] = [None] * len(bars)
    first = [a for a, b in _sessions(bars) for _ in range(a, b)]
    for i in range(len(bars)):
        a = first[i] if look == "session" else i - int(look) + 1
        if a < 0:
            continue
        if side == "high":
            ext = max(bars[j].high for j in range(a, i + 1))
            d = (ext - bars[i].close) / ext * 100.0
        else:
            ext = min(bars[j].low for j in range(a, i + 1))
            d = (bars[i].close - ext) / ext * 100.0
        v = pct - d if within else d - pct
        state[i], value[i] = v >= 0, v
    return state, value


def _event_targets(spec: Mapping, dates: Iterable[str]) -> set[str]:
    n, timing, unit = int(spec["days"]), spec["timing"], spec["unit"]
    out = set()
    for text in dates:
        d = date.fromisoformat(str(text))
        if timing == "on":
            t = d
        elif unit == "calendar":
            t = d + timedelta(days=n if timing == "after" else -n)
        elif timing == "after":
            t = cal.nth_trading_day(d, n)
        else:
            t = d
            for _ in range(n):
                t = cal.previous_trading_day(t)
        out.add(t.isoformat())
    return out


def _event(spec: Mapping, bars: Sequence[Bar], events: Mapping[str, Iterable[str]] | None) -> Series:
    label = spec["event"]
    if events is None or label not in events:
        raise ValueError(f"signal: no dates given for event {label!r}")
    targets = _event_targets(spec, events[label])
    at = _minute(spec["at"])
    return [b.session in targets and b.end >= at for b in bars], None


def _candle_parts(b: Bar) -> tuple[float, float, float, float]:
    """(body, range, upper shadow, lower shadow)."""
    return abs(b.close - b.open), b.high - b.low, b.high - max(b.open, b.close), min(b.open, b.close) - b.low


def _is_doji(b: Bar, body_pct: float) -> bool:
    body, rng, _, _ = _candle_parts(b)
    return rng > 0 and body <= body_pct / 100.0 * rng


#: Each three-bar star: (+1 for a morning star, -1 for an evening one; whether its middle bar is a doji).
_STARS: dict[str, tuple[float, bool]] = {
    "morning_star": (1.0, False),
    "evening_star": (-1.0, False),
    "morning_doji_star": (1.0, True),
    "evening_doji_star": (-1.0, True),
}


def _is_star(spec: Mapping, first: Bar, star: Bar, b: Bar) -> bool:
    """A morning star (an evening star mirrored): a falling bar, a small bar whose body sits wholly
    under the first's, and a rising bar closing more than `penetration` of the first body above its
    close. The doji forms want the middle bar a doji (`body_pct`)."""
    sense, doji = _STARS[spec["pattern"]]
    body1, body2, body3 = (_candle_parts(x)[0] for x in (first, star, b))
    small = _is_doji(star, spec["body_pct"]) if doji else body2 < min(body1, body3)
    edge = max(star.open, star.close) if sense > 0 else min(star.open, star.close)
    return (
        sense * (first.close - first.open) < 0
        and sense * (b.close - b.open) > 0
        and small
        and sense * (first.close - edge) > 0
        and sense * (b.close - first.close) > spec["penetration"] * body1
    )


def _is_pattern(spec: Mapping, prev2: Bar | None, prev: Bar | None, b: Bar) -> bool | None:
    p = spec["pattern"]
    body, rng, upper, lower = _candle_parts(b)
    if p == "doji":
        return _is_doji(b, spec["body_pct"])
    if p in ("hammer", "shooting_star"):
        long, short = (lower, upper) if p == "hammer" else (upper, lower)
        return _is_doji(b, spec["body_pct"]) and long >= spec["shadow_ratio"] * body and short <= body
    if prev is None:
        return None
    if p in _STARS:
        return None if prev2 is None else _is_star(spec, prev2, prev, b)
    if p == "inside_bar":
        return b.high < prev.high and b.low > prev.low
    if p == "outside_bar":
        return b.high > prev.high and b.low < prev.low
    prev_body = abs(prev.close - prev.open)
    if p == "bullish_engulfing":
        return (
            prev.close < prev.open
            and b.close > b.open
            and b.open <= prev.close
            and b.close >= prev.open
            and body > prev_body
        )
    return (
        prev.close > prev.open
        and b.close < b.open
        and b.open >= prev.close
        and b.close <= prev.open
        and body > prev_body
    )


def _candle(spec: Mapping, bars: Sequence[Bar]) -> Series:
    return [
        _is_pattern(spec, bars[i - 2] if i > 1 else None, bars[i - 1] if i else None, bars[i])
        for i in range(len(bars))
    ], None


def _confirmed_swings(bars: Sequence[Bar], k: int, high: bool) -> list[list[int]]:
    """At each bar, the swing points (indices, oldest first) confirmed by then: point p is known at
    bar p + k."""
    points = ind.swing_points([b.high if high else b.low for b in bars], k, high)
    out, j = [], 0
    for i in range(len(bars)):
        while j < len(points) and points[j] + k <= i:
            j += 1
        out.append(points[:j])
    return out


def _level_break(spec: Mapping, bars: Sequence[Bar]) -> Series:
    high = spec["side"] == "resistance"
    swings = _confirmed_swings(bars, int(spec["k"]), high)
    state: list[bool | None] = [None] * len(bars)
    value: list[float | None] = [None] * len(bars)
    for i, pts in enumerate(swings):
        if not pts:
            continue
        p = pts[-1]
        v = bars[i].close - bars[p].high if high else bars[p].low - bars[i].close
        state[i], value[i] = v > 0, v
    return state, value


def _trendline_break(spec: Mapping, bars: Sequence[Bar]) -> Series:
    high = spec["side"] == "resistance"
    swings = _confirmed_swings(bars, int(spec["k"]), high)
    state: list[bool | None] = [None] * len(bars)
    value: list[float | None] = [None] * len(bars)
    for i, pts in enumerate(swings):
        if len(pts) < 2:
            continue
        p1, p2 = pts[-2], pts[-1]
        y1, y2 = (bars[p1].high, bars[p2].high) if high else (bars[p1].low, bars[p2].low)
        line = y2 + (y2 - y1) / (p2 - p1) * (i - p2)
        v = bars[i].close - line if high else line - bars[i].close
        state[i], value[i] = v > 0, v
    return state, value


def _consolidation_break(spec: Mapping, bars: Sequence[Bar]) -> Series:
    n, width = int(spec["n"]), float(spec["max_pct"])
    above = spec["side"] == "above"
    state: list[bool | None] = [None] * len(bars)
    value: list[float | None] = [None] * len(bars)
    for i in range(n, len(bars)):
        window = bars[i - n : i]
        hi, lo = max(b.high for b in window), min(b.low for b in window)
        if (hi - lo) / lo * 100.0 > width:
            state[i] = False
            continue
        v = bars[i].close - hi if above else lo - bars[i].close
        state[i], value[i] = v > 0, v
    return state, value


def _non_negative(v: object) -> bool:
    return _num(v) and v >= 0  # type: ignore[operator]


def _fraction(v: object) -> bool:
    return _num(v) and 0 <= v <= 1  # type: ignore[operator]


#: Each candle pattern's own parameters, beyond `pattern`, with their checks.
CANDLES: dict[str, dict[str, Callable[[object], bool]]] = {
    "doji": {"body_pct": _non_negative},
    "hammer": {"body_pct": _non_negative, "shadow_ratio": _non_negative},
    "shooting_star": {"body_pct": _non_negative, "shadow_ratio": _non_negative},
    "bullish_engulfing": {},
    "bearish_engulfing": {},
    "inside_bar": {},
    "outside_bar": {},
    "morning_star": {"penetration": _fraction},
    "evening_star": {"penetration": _fraction},
    "morning_doji_star": {"penetration": _fraction, "body_pct": _non_negative},
    "evening_doji_star": {"penetration": _fraction, "body_pct": _non_negative},
}


@dataclass(frozen=True)
class _Kind:
    fn: Callable[..., Series]
    params: dict[str, Callable[[object], bool]]
    arm: str  # "session": armed at every open; "continuous": armed on a false state; "each": every bar


def _is_dir(*allowed: str) -> Callable[[object], bool]:
    return lambda v: v in allowed


def _num(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _pos_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


def _flag(v: object) -> bool:
    return isinstance(v, bool)


def _src_or_num(v: object) -> bool:
    return _num(v) or isinstance(v, Mapping)


def _lookback(v: object) -> bool:
    return v == "session" or _pos_int(v)


KINDS: dict[str, _Kind] = {
    "cross": _Kind(
        _cross,
        {
            "a": lambda v: isinstance(v, Mapping),
            "b": _src_or_num,
            "direction": _is_dir("above", "below"),
            "seed": _flag,
        },
        "continuous",
    ),
    "range": _Kind(
        _range,
        {
            "a": lambda v: isinstance(v, Mapping),
            "low": _num,
            "high": _num,
            "direction": _is_dir("enters", "exits"),
            "seed": _flag,
        },
        "continuous",
    ),
    "gap": _Kind(_gap, {"direction": _is_dir("up", "down"), "pct": _num}, "session"),
    "gap_fill": _Kind(_gap_fill, {"min_pct": _num}, "session"),
    "change": _Kind(
        _change,
        {"from": _is_dir("open", "prior_close"), "direction": _is_dir("up", "down"), "pct": _num},
        "session",
    ),
    "opening_range": _Kind(
        _opening_range, {"minutes": _pos_int, "side": _is_dir("above", "below")}, "session"
    ),
    "prior_session": _Kind(_prior_session, {"side": _is_dir("high", "low")}, "session"),
    "new_extreme": _Kind(
        _new_extreme,
        {"side": _is_dir("high", "low"), "lookback": _lookback},
        "session",  # a session lookback; an N-bar lookback is continuous (see _arm_mode)
    ),
    "distance": _Kind(
        _distance,
        {
            "side": _is_dir("high", "low"),
            "lookback": _lookback,
            "direction": _is_dir("within", "beyond"),
            "pct": lambda v: _num(v) and v >= 0,
        },
        "session",  # as new_extreme
    ),
    "consecutive": _Kind(
        _consecutive, {"n": _pos_int, "direction": _is_dir("up", "down"), "seed": _flag}, "continuous"
    ),
    "trend": _Kind(
        _trend,
        {
            "a": lambda v: isinstance(v, Mapping),
            "direction": _is_dir("rising", "falling"),
            "n": _pos_int,
            "seed": _flag,
        },
        "continuous",
    ),
    "change_from": _Kind(
        _change_from,
        {
            "price": lambda v: _num(v) and v > 0,
            "direction": _is_dir("up", "down"),
            "pct": lambda v: _num(v) and v >= 0,
        },
        "continuous",
    ),
    "event": _Kind(
        _event,
        {
            "event": lambda v: isinstance(v, str) and bool(v),
            "timing": _is_dir("before", "on", "after"),
            "days": lambda v: isinstance(v, int) and not isinstance(v, bool) and v >= 0,
            "unit": _is_dir("sessions", "calendar"),
            "at": lambda v: isinstance(v, str) and _hhmm_ok(v),
        },
        "session",
    ),
    "candle": _Kind(_candle, {"pattern": lambda v: v in CANDLES}, "each"),
    "level_break": _Kind(
        _level_break, {"side": _is_dir("resistance", "support"), "k": _pos_int}, "continuous"
    ),
    "trendline_break": _Kind(
        _trendline_break, {"side": _is_dir("resistance", "support"), "k": _pos_int}, "continuous"
    ),
    "consolidation_break": _Kind(
        _consolidation_break,
        {"n": _pos_int, "max_pct": lambda v: _num(v) and v >= 0, "side": _is_dir("above", "below")},
        "continuous",
    ),
}

#: Kinds whose state has no distance to measure, so `reset` means nothing for them.
_NO_VALUE = frozenset({"gap_fill", "consecutive", "event", "candle"})

_RULES: dict[str, Callable[[object], bool]] = {
    "confirm": _pos_int,
    "reset": lambda v: _num(v) and v >= 0,
    "first_of_day": _flag,
    "latest": lambda v: isinstance(v, str) and _hhmm_ok(v),
    "only_when": lambda v: isinstance(v, (list, tuple)),
}


#: The keys an `only_when` filter takes beyond its signal's own: the width of the bars it reads.
FILTER_RULES: dict[str, Callable[[object], bool]] = {"bar_minutes": _pos_int}

#: The keys any source takes beyond its own: how many bars back it is read. Absent, a source reads its
#: own bar, so a spec without it keeps its meaning and its library version.
SOURCE_RULES: dict[str, Callable[[object], bool]] = {"ago": _pos_int}


def _hhmm_ok(text: str) -> bool:
    parts = text.split(":")
    return len(parts) == 2 and all(p.isdigit() for p in parts) and int(parts[0]) < 24 and int(parts[1]) < 60


def _minute(text: str) -> int:
    h, m = text.split(":")
    return int(h) * 60 + int(m)


def _validate_source(src: object, path: str) -> None:
    if not isinstance(src, Mapping):
        raise ValueError(f"{path}: an indicator is a mapping with a name")
    name = src.get("name")
    if name not in _SOURCES:
        raise ValueError(f"{path}.name: unknown indicator {name!r}")
    for key, ok in SOURCE_RULES.items():
        if key in src and not ok(src[key]):
            raise ValueError(f"{path}.{key}: must be a positive whole number of bars")
    need = set(_SOURCES[name])
    have = set(src) - {"name"} - set(SOURCE_RULES)
    if have - need:
        raise ValueError(f"{path}: unknown key {sorted(have - need)[0]!r} for {name}")
    if need - have:
        raise ValueError(f"{path}: {name} needs {sorted(need - have)[0]!r}")
    if name in ("vwap", "vwap_band"):
        a = src["anchor"]
        ok = (
            a == "session"
            or (isinstance(a, str) and _hhmm_ok(a))
            or (isinstance(a, Mapping) and set(a) == {"event"} and isinstance(a["event"], str) and a["event"])
        )
        if not ok:
            raise ValueError(f'{path}.anchor: "session", a time "HH:MM" or {{"event": label}}')
        if src["price"] not in _PRICES:
            raise ValueError(f"{path}.price: one of {list(_PRICES)}")
        if src["weight"] not in ("volume", "equal"):
            raise ValueError(f"{path}.weight: one of ['volume', 'equal']")
        if name == "vwap_band":
            if not (_num(src["k"]) and src["k"] > 0):
                raise ValueError(f"{path}.k: a positive number of standard deviations")
            if src["side"] not in ("upper", "lower"):
                raise ValueError(f"{path}.side: one of ['upper', 'lower']")
        return
    if name == "prior_period":
        if src["period"] not in _PERIODS:
            raise ValueError(f"{path}.period: one of {list(_PERIODS)}")
        if src["side"] not in ("high", "low"):
            raise ValueError(f"{path}.side: one of ['high', 'low']")
        return
    if name == "opening_range":
        if not _pos_int(src["minutes"]):
            raise ValueError(f"{path}.minutes: must be a positive whole number")
        if src["level"] not in _LEVELS:
            raise ValueError(f"{path}.level: one of {list(_LEVELS)}")
        return
    for key in need - {"output"}:
        if not _pos_int(src[key]):
            raise ValueError(f"{path}.{key}: must be a positive whole number")
    if "output" in need and src["output"] not in _OUTPUTS[name]:
        raise ValueError(f"{path}.output: one of {list(_OUTPUTS[name])}")


#: Parameters a kind may take but does not need, each with its check. Absent, the kind reads as it
#: always has, so a spec written before one existed keeps its meaning and its library version.
OPTIONAL: dict[str, dict[str, Callable[[object], bool]]] = {
    "gap": {"at": _is_dir("open", "first_bar_close")},
    "consecutive": {"price": _is_dir("close", "open", "high", "low")},
}


def validate(spec: object, path: str = "signal") -> None:
    """Refuse a spec that is not exactly a known kind with all its parameters and valid rules."""
    if not isinstance(spec, Mapping):
        raise ValueError(f"{path}: a signal is a mapping with a kind")
    kind = KINDS.get(spec.get("kind"))  # type: ignore[arg-type]
    if kind is None:
        raise ValueError(f"{path}.kind: unknown kind {spec.get('kind')!r}")
    keys = set(spec) - {"kind"}
    params = dict(kind.params)
    if spec["kind"] == "candle" and spec.get("pattern") in CANDLES:
        params.update(CANDLES[spec["pattern"]])
    optional = OPTIONAL.get(spec["kind"], {})
    unknown = keys - set(params) - set(optional) - set(_RULES)
    if unknown:
        raise ValueError(f"{path}: unknown key {sorted(unknown)[0]!r}")
    for key, ok in optional.items():
        if key in spec and not ok(spec[key]):
            raise ValueError(f"{path}.{key}: bad value {spec[key]!r}")
    for key, ok in params.items():
        if key not in spec:
            raise ValueError(f"{path}: {spec['kind']} needs {key!r}")
        if not ok(spec[key]):
            raise ValueError(f"{path}.{key}: bad value {spec[key]!r}")
    if spec["kind"] == "event" and (spec["days"] == 0) != (spec["timing"] == "on"):
        raise ValueError(f"{path}.days: 0 with timing 'on', at least 1 before or after")
    if spec["kind"] == "candle" and spec.get("confirm", 1) != 1:
        raise ValueError(f"{path}.confirm: a candle pattern is one bar and takes no confirmation")
    for key in ("a", "b"):
        if isinstance(spec.get(key), Mapping):
            _validate_source(spec[key], f"{path}.{key}")
    if spec["kind"] == "range" and spec["low"] > spec["high"]:
        raise ValueError(f"{path}: low is above high")
    for key in keys & set(_RULES):
        if not _RULES[key](spec[key]):
            raise ValueError(f"{path}.{key}: bad value {spec[key]!r}")
    if spec.get("reset", 0) and spec["kind"] in _NO_VALUE:
        raise ValueError(f"{path}.reset: {spec['kind']} has no value to reset by")
    validate_filters(spec.get("only_when", ()), f"{path}.only_when")


def validate_filters(filters: Sequence, path: str = "only_when") -> None:
    """A list of `only_when` filters: each a signal, with a filter's own keys (`FILTER_RULES`) beside it."""
    for i, other in enumerate(filters):
        where = f"{path}[{i}]"
        if isinstance(other, Mapping):
            for key, ok in FILTER_RULES.items():
                if key in other and not ok(other[key]):
                    raise ValueError(f"{where}.{key}: must be a positive whole number")
        validate(_own(other) if isinstance(other, Mapping) else other, where)


def filters_hold(filters: Sequence[Mapping], bars: Sequence[Bar], events: Events = None) -> list[bool]:
    """Whether every `only_when` filter's state is true at each bar (each on its own bars where it names
    `bar_minutes`): where a signal's firing is kept, or a fixed time's entry made."""
    states = [_filter_state(other, bars, events) for other in filters]
    return [all(s[i] is True for s in states) for i in range(len(bars))]


def _own(spec: Mapping) -> dict:
    """A filter without its `bar_minutes`: the signal it reads on its own bars."""
    return {k: v for k, v in spec.items() if k not in FILTER_RULES}


def _arm_mode(spec: Mapping) -> str:
    if spec["kind"] in ("new_extreme", "distance") and spec["lookback"] != "session":
        return "continuous"
    return KINDS[spec["kind"]].arm


Events = Mapping[str, Iterable[str]] | None


def _kind_series(spec: Mapping, bars: Sequence[Bar], events: Events = None) -> Series:
    """The kind's (state, value) per bar: the one place a definition is evaluated."""
    if spec["kind"] == "event":
        return _event(spec, bars, events)
    if spec["kind"] in ("cross", "range", "trend"):
        return KINDS[spec["kind"]].fn(spec, bars, events)
    return KINDS[spec["kind"]].fn(spec, bars)


# --- the two forms ----------------------------------------------------------------------------------


def state(spec: Mapping, bars: Sequence[Bar], events: Events = None) -> list[bool | None]:
    """The state form: whether the signal's condition holds at each bar (None: not yet defined).
    `events` maps an event label to its ISO dates, for the event kind."""
    validate(spec)
    return _kind_series(spec, bars, events)[0]


def _candidates(
    states: Sequence[bool | None],
    values: Sequence[float | None] | None,
    bars: Sequence[Bar],
    *,
    confirm: int,
    reset: float,
    session_armed: bool,
    carry: bool,
    every_bar: bool = False,
) -> list[int]:
    """The bars where the signal fires before the filters: a run of `confirm` true states that began
    while armed. Arming: at each session start for a session kind; otherwise on a false state (past the
    reset distance, if any), carried across sessions only when `carry`; on every bar with `every_bar`."""
    out: list[int] = []
    armed, run = False, 0
    for i, s in enumerate(states):
        new_session = i == 0 or bars[i].session != bars[i - 1].session
        if new_session:
            run = 0
            if session_armed:
                armed = True
            elif not carry:
                armed = False
        if every_bar:
            armed = True
        if s is None:
            run = 0
            continue
        if s:
            if armed:
                run += 1
                if run == confirm:
                    out.append(i)
                    armed, run = False, 0
            continue
        run = 0
        if reset and values is not None:
            v = values[i]
            if v is not None and v <= -reset:
                armed = True
        else:
            armed = True
    return out


def _last_completed(wide: Sequence[Bar], bars: Sequence[Bar]) -> list[int | None]:
    """For each bar, the index of the last wide bar completed by its end (None before the first)."""
    out: list[int | None] = []
    j = -1
    for b in bars:
        while j + 1 < len(wide) and (wide[j + 1].session, wide[j + 1].end) <= (b.session, b.end):
            j += 1
        out.append(j if j >= 0 else None)
    return out


def _filter_state(other: Mapping, bars: Sequence[Bar], events: Events) -> list[bool | None]:
    """An `only_when` filter's state at each bar: on the bars themselves, or, with `bar_minutes`, on the
    last of the wider bars completed by each bar's end."""
    if "bar_minutes" not in other:
        return state(other, bars, events)
    wide = widen(bars, other["bar_minutes"])
    st = state(_own(other), wide, events)
    return [None if j is None else st[j] for j in _last_completed(wide, bars)]


def firings(spec: Mapping, bars: Sequence[Bar], events: Events = None) -> list[Firing]:
    """The event form: every bar where the signal fired, with the firing rules applied. `events` maps an
    event label to its ISO dates, for the event kind (here or in `only_when`)."""
    validate(spec)
    states, values = _kind_series(spec, bars, events)
    mode = _arm_mode(spec)
    picks = _candidates(
        states,
        values,
        bars,
        confirm=spec.get("confirm", 1),
        reset=float(spec.get("reset", 0)),
        session_armed=mode == "session",
        # An N-bar window has no `seed`: it spans the close by definition, so arming does too.
        carry=mode == "continuous" and bool(spec.get("seed", True)),
        every_bar=mode == "each",
    )
    if filters := spec.get("only_when"):
        holds = filters_hold(filters, bars, events)
        picks = [i for i in picks if holds[i]]
    latest = spec.get("latest")
    if latest is not None:
        cut = _minute(latest)
        picks = [i for i in picks if bars[i].end <= cut]
    if spec.get("first_of_day", False):
        seen: set[str] = set()
        kept = []
        for i in picks:
            if bars[i].session not in seen:
                seen.add(bars[i].session)
                kept.append(i)
        picks = kept
    return [Firing(i, bars[i].session, bars[i].end, None if values is None else values[i]) for i in picks]
