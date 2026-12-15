"""Time / market-calendar helpers (Eastern Time aware).

Freshness and deadline checks only make sense against the trading session, so these helpers
answer: what's the ET time now, is today a trading day, is the market open right now. Holidays
come from `cherrypick.core.calendar`, the suite's one calendar — never a second hardcoded list here;
if that lookup fails we degrade to a weekday-only check rather than failing the caller.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta
from datetime import time as dtime
from typing import Any

try:  # stdlib first (no third-party dep)
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
except Exception:  # pragma: no cover
    ZoneInfo = None
    ZoneInfoNotFoundError = Exception


def _tz(name: str):
    """Resolve an IANA tz. Prefer stdlib ``zoneinfo`` — which needs a tz database; the ``tzdata``
    dependency supplies one on Windows (which ships none). ``ZoneInfo`` imports fine but raises
    ``ZoneInfoNotFoundError`` at call time when no database is present, so the ``pytz`` fallback must be
    at call time, not import time (the earlier import-time guard was dead code on a db-less Windows)."""
    if ZoneInfo is not None:
        try:
            return ZoneInfo(name)
        except ZoneInfoNotFoundError:
            pass
    import pytz

    return pytz.timezone(name)


_DEFAULT_TZ = "America/New_York"
MARKET_OPEN = dtime(9, 30)
MARKET_CLOSE = dtime(16, 0)
NEAR_OPEN = dtime(9, 15)  # start data services a bit before the bell
EXTENDED_CLOSE = dtime(20, 0)  # an ETF's post-market ends, and the next day's overnight begins


def now_et(tz_name: str = _DEFAULT_TZ) -> datetime:
    return datetime.now(_tz(tz_name))


def et_from_epoch(epoch: float, tz_name: str = _DEFAULT_TZ) -> datetime:
    """A specific instant (unix epoch seconds) rendered in market time — for callers that already
    hold a `now` timestamp (e.g. for testability) and need its ET wall-clock, without a second live
    `now_et()` call that a test can't control."""
    return datetime.fromtimestamp(epoch, _tz(tz_name))


def load_holidays(years: Iterable[int] | None = None) -> set[str]:
    """NYSE holiday ISO dates from the shared calendar (`cherrypick.core.calendar`).

    This used to scan MEIC's config for `nyse_holidays_<year>` list keys. Those lists were retired
    when the calendar moved into `cherrypick.core`, so the scan matched nothing and **every caller
    has been running with an empty holiday set ever since**. `doctor` reported it plainly as
    `holidays_loaded=0` and it read as a known gap rather than a live fault.

    It is not cosmetic. `is_trading_day()` is what consumes this, so an empty set makes a market
    holiday look like an ordinary session: the watchdog then expects fresh module data on a day the
    market never opened, and raises staleness findings against every module for it.

    Defaults to this year and next, so a check on 31 December still knows about 1 January. Kept
    best-effort — this sits on the watchdog's path, and a calendar hiccup should degrade to the
    old empty-set behaviour rather than fail a tick.
    """
    try:
        from cherrypick.core import calendar as _cal

        wanted = list(years) if years is not None else [now_et().year, now_et().year + 1]
        holidays: set[str] = set()
        for year in wanted:
            holidays.update(str(d) for d in _cal.nyse_holidays(int(year)))
        return holidays
    except Exception:
        return set()


def is_trading_day(dt: datetime | None = None, holidays: set[str] | None = None) -> bool:
    dt = dt or now_et()
    if dt.weekday() >= 5:  # Sat/Sun
        return False
    if holidays and dt.strftime("%Y-%m-%d") in holidays:
        return False
    return True


def session_close(dt: datetime | None = None) -> dtime:
    """The regular-hours close of `dt`'s day by the suite's calendar (`core.calendar`): 13:00 on an NYSE
    early close, 16:00 otherwise. A calendar that cannot be read gives `MARKET_CLOSE`, the old fixed
    answer, so a hiccup keeps the watchdog's gates where they were instead of failing a tick. `dt` is a
    market-time (ET) datetime, as `now_et` gives and every caller passes, like the rest of this module."""
    dt = dt or now_et()
    try:
        from cherrypick.core import calendar as _cal

        hh, mm = (int(x) for x in _cal.session_close_hhmm(dt.date()).split(":"))
        return dtime(hh, mm)
    except Exception:
        return MARKET_CLOSE


def is_market_hours(dt: datetime | None = None, holidays: set[str] | None = None) -> bool:
    dt = dt or now_et()
    if not is_trading_day(dt, holidays):
        return False
    return MARKET_OPEN <= dt.time() <= session_close(dt)


def is_session_window(
    dt: datetime | None = None, holidays: set[str] | None = None, start: dtime | None = None
) -> bool:
    """True from just before the open through the day's own close (13:00 on an early close) on a
    trading day (for service liveness). `start` moves the beginning for one caller (the streamer's own
    `session_start`) without moving every other session-gated check with it.

    The close is the session's: a fixed 16:00 kept every `in_session` check live for three hours after
    a 13:00 close, and on 2026-11-27 the earnings loop's stopped writes read as a stale loop."""
    dt = dt or now_et()
    if not is_trading_day(dt, holidays):
        return False
    return (start or NEAR_OPEN) <= dt.time() <= session_close(dt)


def in_extended_hours(dt: datetime | None = None, holidays: set[str] | None = None) -> bool:
    """True outside the session window while an ETF's extended-hours venues trade: from the close to
    20:00 ET after a trading day, and from 20:00 ET the evening before a trading day through its
    pre-market. So Sunday 20:00 opens the week, Friday 20:00 ends it, and a holiday's night is dark.
    A time belongs to the trading day it leads into: before 20:00 that is its own date, from 20:00
    the next. Post-market runs four hours past the day's own close, so after a 13:00 early close it
    ends at 17:00 and 17:00-20:00 is dark. Observed from SOXL's 5-minute extended-hours candles
    (2026-12-08), which run without a gap from Sunday 20:00 through the week."""
    dt = dt or now_et()
    if is_session_window(dt, holidays):
        return False
    if dt.time() >= EXTENDED_CLOSE:
        return is_trading_day(dt + timedelta(days=1), holidays)
    if not is_trading_day(dt, holidays):
        return False
    close = session_close(dt)
    post_end = dtime(min(close.hour + 4, 20), close.minute)
    return dt.time() < post_end  # pre-market, or post-market before it ends


def parse_hhmm(value: Any, default: dtime) -> dtime:
    """`"HH:MM"` as a time, or `default` when absent or unreadable -- a bad value must not move a
    session gate somewhere nobody chose."""
    try:
        h, m = str(value).strip().split(":")
        return dtime(int(h), int(m))
    except (AttributeError, TypeError, ValueError):
        return default
