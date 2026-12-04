"""Derived regime measures: pure functions over data the recorder already stores.

Three groups, none of them recorded (the store-the-measure rule keeps the raw series, and a
derivation stays re-cuttable):

- **Spot-trail measures** (``gex_spot_history``): realised volatility, directional efficiency (a
  chop-versus-trend ratio) and trend-from-open, computed from the trail's samples at or before
  ``asof``.
- **Daily-close measures** (``daily_closes``, ``daily_sessions``): distance from a moving average
  and opening-gap statistics.
- **Calendar context**: a function of the date alone.

Every function is deterministic and does no I/O. The same two rules as ``regime_at`` hold: a sample
after ``asof`` is look-ahead and never read, and a measure that cannot be made honestly is ``None``
with a reason in the dict forms, never a value from a neighbour. A daily series with a missing
trading day inside the window is refused rather than averaged over the hole, and a trail whose last
sample is older than the staleness bound is unmeasured.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from datetime import date, datetime

from cherrypick.core import calendar as _cal
from cherrypick.core import clock as _clock

DEFAULT_BAR_SECONDS = 300
DEFAULT_MAX_STALENESS_SECONDS = 900.0
# Fewer one-bar returns than this is a number, not a measure.
MIN_RETURNS = 6
_SESSION_SECONDS = 6.5 * 3600
_SESSIONS_PER_YEAR = 252

Trail = Sequence[tuple[float, float]]  # (unix ts, spot), ascending
Closes = Sequence[tuple[str, float]]  # (ISO trade date, close), ascending


def _unmeasured(reason: str) -> dict:
    return {"status": "unmeasured", "reason": reason}


def bars(trail: Trail, asof: float, bar_seconds: int = DEFAULT_BAR_SECONDS) -> list[tuple[float, float]]:
    """The trail resampled to fixed bars: each bar's value is the last spot at or before the bar's
    end, anchored on the trail's first sample and stopping at the last bar that ends by ``asof``.
    A bar with no new sample repeats the last one (a flat bar, honestly), and samples after
    ``asof`` are never read."""
    usable = [(float(t), float(s)) for t, s in trail if t <= asof and s > 0]
    if not usable:
        return []
    start = usable[0][0]
    out: list[tuple[float, float]] = []
    i = 0
    edge = start
    last = usable[0][1]
    while edge <= asof:
        while i < len(usable) and usable[i][0] <= edge:
            last = usable[i][1]
            i += 1
        out.append((edge, last))
        edge += bar_seconds
    return out


def realized_vol(values: Sequence[float], bar_seconds: int = DEFAULT_BAR_SECONDS) -> float | None:
    """Annualised standard deviation of the bars' log returns (as a fraction, 0.15 = 15%), scaled by
    the bars in a 6.5-hour session and 252 sessions. ``None`` under ``MIN_RETURNS`` returns."""
    rets = [math.log(b / a) for a, b in zip(values, values[1:], strict=False) if a > 0 and b > 0]
    if len(rets) < MIN_RETURNS:
        return None
    per_year = _SESSIONS_PER_YEAR * _SESSION_SECONDS / bar_seconds
    return statistics.pstdev(rets) * math.sqrt(per_year)


def directional_efficiency(values: Sequence[float]) -> float | None:
    """Net move over path length, ``|last - first| / sum(|step|)``: 1 is a straight line, near 0
    is chop. ``None`` under ``MIN_RETURNS`` steps or when the path never moved."""
    if len(values) < MIN_RETURNS + 1:
        return None
    path = sum(abs(b - a) for a, b in zip(values, values[1:], strict=False))
    if path == 0:
        return None
    return abs(values[-1] - values[0]) / path


def trend_from_open(values: Sequence[float]) -> float | None:
    """Last over first, minus one (a fraction): where the session stands against its open."""
    if len(values) < 2 or values[0] <= 0:
        return None
    return values[-1] / values[0] - 1.0


def spot_measures(
    trail: Trail,
    asof: float,
    *,
    bar_seconds: int = DEFAULT_BAR_SECONDS,
    max_staleness_seconds: float = DEFAULT_MAX_STALENESS_SECONDS,
) -> dict:
    """The three trail measures as of ``asof``, from one session's trail (the caller passes one
    session: a trail spanning days would read the overnight jump as a move). Unmeasured when no
    sample is at or before ``asof``, or the last one is older than the staleness bound."""
    seen = [t for t, s in trail if t <= asof and s > 0]
    if not seen:
        return _unmeasured("no_sample_at_or_before")
    if asof - max(seen) > max_staleness_seconds:
        return _unmeasured("stale_sample")
    series = [v for _, v in bars(trail, asof, bar_seconds)]
    return {
        "status": "measured",
        "bars": len(series),
        "realized_vol": realized_vol(series, bar_seconds),
        "directional_efficiency": directional_efficiency(series),
        "trend_from_open": trend_from_open(series),
    }


def _contiguous(closes: Closes) -> bool:
    """True when no trading day is missing between consecutive entries."""
    days = [date.fromisoformat(d) for d, _ in closes]
    return all(_cal.trading_days_between(a, b) == 1 for a, b in zip(days, days[1:], strict=False))


def distance_from_ma(closes: Closes, window: int, last: float | None = None) -> float | None:
    """How far ``last`` sits from the simple average of the final ``window`` closes, as a fraction of
    that average. ``closes`` must end at the session before the one being read (the caller bounds
    it, so today's own close is never in it); ``last`` defaults to the final close. ``None`` under
    ``window`` closes, or when a trading day is missing inside the window."""
    if window < 1 or len(closes) < window:
        return None
    tail = closes[-window:]
    if not _contiguous(tail):
        return None
    avg = statistics.fmean(c for _, c in tail)
    if avg <= 0:
        return None
    ref = tail[-1][1] if last is None else last
    return ref / avg - 1.0


def gaps(closes: Closes, opens: Closes) -> list[tuple[str, float]]:
    """Opening gaps as fractions, ``open / prior close - 1``, per session in ``opens``. A session whose
    prior trading day has no close in ``closes`` has no gap: a close from earlier is not the gap."""
    by_day = dict(closes)
    out: list[tuple[str, float]] = []
    for day, opened in opens:
        prior = by_day.get(_cal.previous_trading_day(date.fromisoformat(day)).isoformat())
        if prior and prior > 0 and opened > 0:
            out.append((day, opened / prior - 1.0))
    return out


def gap_stats(closes: Closes, opens: Closes) -> dict:
    """Summary of ``gaps``: the count, the mean absolute gap and the largest in each direction, with
    the sessions skipped for a missing prior close counted (``skipped``)."""
    found = gaps(closes, opens)
    values = [g for _, g in found]
    return {
        "count": len(values),
        "skipped": len(opens) - len(values),
        "mean_abs": statistics.fmean(abs(g) for g in values) if values else None,
        "max_up": max(values) if values else None,
        "max_down": min(values) if values else None,
    }


def calendar_context(day: date) -> dict:
    """What the date alone says: whether it trades, its expiry character and its distance from FOMC.

    ``tradeable`` is false on a holiday, a weekend and an early-close (half) day: the suite does not
    trade half days. ``days_to_monthly_expiry`` and ``days_to_quarterly_expiry`` are trading days to
    the next such expiry on or after ``day`` (0 on the day). ``days_to_fomc`` and ``days_since_fomc``
    are calendar days to the next and since the previous announcement, ``None`` when the bundled
    schedule does not reach that far (an unknown year is unmeasured, not far away)."""
    return {
        "date": day.isoformat(),
        "trading_day": _cal.is_trading_day(day),
        "early_close": _cal.is_early_close(day),
        "tradeable": _cal.is_trading_day(day) and not _cal.is_early_close(day),
        "monthly_expiry": _cal.is_monthly_expiry(day),
        "quarterly_expiry": _cal.is_quarterly_expiry(day),
        "triple_witching": _cal.is_triple_witching(day),
        "fomc_day": _cal.is_fomc_day(day),
        "days_to_monthly_expiry": _days_to_monthly(day),
        "days_to_quarterly_expiry": _days_to_quarterly(day),
        "days_to_fomc": _fomc_distance(day, ahead=True),
        "days_since_fomc": _fomc_distance(day, ahead=False),
    }


def _days_to_monthly(day: date) -> int:
    exp = _cal.monthly_expiry(day.year, day.month)
    if exp < day:
        y, m = (day.year + 1, 1) if day.month == 12 else (day.year, day.month + 1)
        exp = _cal.monthly_expiry(y, m)
    return _cal.trading_days_between(day, exp) if exp > day else 0


def _days_to_quarterly(day: date) -> int:
    exp = next((d for d in _cal.quarterly_expiry_dates(day.year) if d >= day), None)
    if exp is None:
        exp = _cal.quarterly_expiry_dates(day.year + 1)[0]
    return _cal.trading_days_between(day, exp) if exp > day else 0


def _fomc_distance(day: date, *, ahead: bool) -> int | None:
    years = (day.year, day.year + 1) if ahead else (day.year, day.year - 1)
    for y in years:
        if not _cal.fomc_year_known(y):
            return None
        hits = [d for d in _cal.fomc_dates(y) if (d >= day if ahead else d <= day)]
        if hits:
            return ((min(hits) if ahead else max(hits)) - day).days * (1 if ahead else -1)
    return None


def session_date(ts: float) -> date:
    """The Eastern calendar date of a unix timestamp."""
    return datetime.fromtimestamp(float(ts), _clock.ET).date()
