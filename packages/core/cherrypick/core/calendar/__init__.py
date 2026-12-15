"""cherrypick.core.calendar — one shared market calendar for the whole suite.

Replaces MEICAgent's hand-maintained ``*_2026`` config lists (which drift and can be wrong — the
2026 triple-witching list had 2026-06-18, a *Thursday*, instead of the real 3rd Friday 2026-06-19)
and unifies with EarningsAgent's live calendar. Everything that can be computed from rules is computed
(NYSE holidays, quarterly expiries, triple-witching); the only curated data is the FOMC schedule, which
the Fed announces rather than derives, so it is bundled per year and extended as new years are set.

All functions take/return ``datetime.date``. Weekday convention is Python's: Monday=0 … Sunday=6.
"""

from __future__ import annotations

from datetime import date, timedelta

# Weekday constants (Python convention)
MON, TUE, WED, THU, FRI, SAT, SUN = range(7)

# Curated FOMC announcement days (the second, decision day of each meeting). The Fed *announces*
# these, so they cannot be computed — bundle known years and extend as the Fed publishes new schedules.
# Source: federalreserve.gov/monetarypolicy/fomccalendars.htm, checked 2026-10-02. That check found
# two 2026 dates wrong since they were bundled: June was 06-10 (the meeting was 16-17) and December
# 12-16 (the meeting is 8-9). MEIC's FOMC blackout and 13:30 force-close fire on these days, so a
# wrong date both misses the real announcement and closes positions on an ordinary afternoon.
# Re-check against the Fed's page whenever a year is added.
#
# 2000-2024 are the scheduled meetings' last days as the Fed's own pages list them
# (federalreserve.gov/monetarypolicy/fomchistorical<year>.htm through 2020, fomccalendars.htm from 2021),
# read 2026-12-15. Scheduled meetings only, as for the years ahead: an unscheduled meeting or conference
# call (2001-01-03, 2008-01-22, 2020-03-03 and the like) is not a decision day here. 2020 holds seven: its
# March meeting was replaced by the unscheduled Sunday meeting of 2020-03-15. Before 2013 the statement
# came at 14:15, not 14:00; the day is what the calendar holds.
_FOMC_DATES: dict[int, tuple[str, ...]] = {
    2000: (
        "2000-02-02",
        "2000-03-21",
        "2000-05-16",
        "2000-06-28",
        "2000-08-22",
        "2000-10-03",
        "2000-11-15",
        "2000-12-19",
    ),
    2001: (
        "2001-01-31",
        "2001-03-20",
        "2001-05-15",
        "2001-06-27",
        "2001-08-21",
        "2001-10-02",
        "2001-11-06",
        "2001-12-11",
    ),
    2002: (
        "2002-01-30",
        "2002-03-19",
        "2002-05-07",
        "2002-06-26",
        "2002-08-13",
        "2002-09-24",
        "2002-11-06",
        "2002-12-10",
    ),
    2003: (
        "2003-01-29",
        "2003-03-18",
        "2003-05-06",
        "2003-06-25",
        "2003-08-12",
        "2003-09-16",
        "2003-10-28",
        "2003-12-09",
    ),
    2004: (
        "2004-01-28",
        "2004-03-16",
        "2004-05-04",
        "2004-06-30",
        "2004-08-10",
        "2004-09-21",
        "2004-11-10",
        "2004-12-14",
    ),
    2005: (
        "2005-02-02",
        "2005-03-22",
        "2005-05-03",
        "2005-06-30",
        "2005-08-09",
        "2005-09-20",
        "2005-11-01",
        "2005-12-13",
    ),
    2006: (
        "2006-01-31",
        "2006-03-28",
        "2006-05-10",
        "2006-06-29",
        "2006-08-08",
        "2006-09-20",
        "2006-10-25",
        "2006-12-12",
    ),
    2007: (
        "2007-01-31",
        "2007-03-21",
        "2007-05-09",
        "2007-06-28",
        "2007-08-07",
        "2007-09-18",
        "2007-10-31",
        "2007-12-11",
    ),
    2008: (
        "2008-01-30",
        "2008-03-18",
        "2008-04-30",
        "2008-06-25",
        "2008-08-05",
        "2008-09-16",
        "2008-10-29",
        "2008-12-16",
    ),
    2009: (
        "2009-01-28",
        "2009-03-18",
        "2009-04-29",
        "2009-06-24",
        "2009-08-12",
        "2009-09-23",
        "2009-11-04",
        "2009-12-16",
    ),
    2010: (
        "2010-01-27",
        "2010-03-16",
        "2010-04-28",
        "2010-06-23",
        "2010-08-10",
        "2010-09-21",
        "2010-11-03",
        "2010-12-14",
    ),
    2011: (
        "2011-01-26",
        "2011-03-15",
        "2011-04-27",
        "2011-06-22",
        "2011-08-09",
        "2011-09-21",
        "2011-11-02",
        "2011-12-13",
    ),
    2012: (
        "2012-01-25",
        "2012-03-13",
        "2012-04-25",
        "2012-06-20",
        "2012-08-01",
        "2012-09-13",
        "2012-10-24",
        "2012-12-12",
    ),
    2013: (
        "2013-01-30",
        "2013-03-20",
        "2013-05-01",
        "2013-06-19",
        "2013-07-31",
        "2013-09-18",
        "2013-10-30",
        "2013-12-18",
    ),
    2014: (
        "2014-01-29",
        "2014-03-19",
        "2014-04-30",
        "2014-06-18",
        "2014-07-30",
        "2014-09-17",
        "2014-10-29",
        "2014-12-17",
    ),
    2015: (
        "2015-01-28",
        "2015-03-18",
        "2015-04-29",
        "2015-06-17",
        "2015-07-29",
        "2015-09-17",
        "2015-10-28",
        "2015-12-16",
    ),
    2016: (
        "2016-01-27",
        "2016-03-16",
        "2016-04-27",
        "2016-06-15",
        "2016-07-27",
        "2016-09-21",
        "2016-11-02",
        "2016-12-14",
    ),
    2017: (
        "2017-02-01",
        "2017-03-15",
        "2017-05-03",
        "2017-06-14",
        "2017-07-26",
        "2017-09-20",
        "2017-11-01",
        "2017-12-13",
    ),
    2018: (
        "2018-01-31",
        "2018-03-21",
        "2018-05-02",
        "2018-06-13",
        "2018-08-01",
        "2018-09-26",
        "2018-11-08",
        "2018-12-19",
    ),
    2019: (
        "2019-01-30",
        "2019-03-20",
        "2019-05-01",
        "2019-06-19",
        "2019-07-31",
        "2019-09-18",
        "2019-10-30",
        "2019-12-11",
    ),
    2020: (
        "2020-01-29",
        "2020-04-29",
        "2020-06-10",
        "2020-07-29",
        "2020-09-16",
        "2020-11-05",
        "2020-12-16",
    ),
    2021: (
        "2021-01-27",
        "2021-03-17",
        "2021-04-28",
        "2021-06-16",
        "2021-07-28",
        "2021-09-22",
        "2021-11-03",
        "2021-12-15",
    ),
    2022: (
        "2022-01-26",
        "2022-03-16",
        "2022-05-04",
        "2022-06-15",
        "2022-07-27",
        "2022-09-21",
        "2022-11-02",
        "2022-12-14",
    ),
    2023: (
        "2023-02-01",
        "2023-03-22",
        "2023-05-03",
        "2023-06-14",
        "2023-07-26",
        "2023-09-20",
        "2023-11-01",
        "2023-12-13",
    ),
    2024: (
        "2024-01-31",
        "2024-03-20",
        "2024-05-01",
        "2024-06-12",
        "2024-07-31",
        "2024-09-18",
        "2024-11-07",
        "2024-12-18",
    ),
    2025: (
        "2025-01-29",
        "2025-03-19",
        "2025-05-07",
        "2025-06-18",
        "2025-07-30",
        "2025-09-17",
        "2025-10-29",
        "2025-12-10",
    ),
    2026: (
        "2026-01-28",
        "2026-03-18",
        "2026-04-29",
        "2026-06-17",
        "2026-07-29",
        "2026-09-16",
        "2026-10-28",
        "2026-12-09",
    ),
    2027: (
        "2027-01-27",
        "2027-03-17",
        "2027-04-28",
        "2027-06-09",
        "2027-07-28",
        "2027-09-15",
        "2027-10-27",
        "2027-12-08",
    ),
}


# --------------------------------------------------------------------------- date helpers
def nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """The ``n``-th ``weekday`` of ``month`` (n starts at 1). E.g. 3rd Friday = nth_weekday(y,m,FRI,3)."""
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + 7 * (n - 1))


def last_weekday(year: int, month: int, weekday: int) -> date:
    """The last ``weekday`` of ``month`` (e.g. last Monday of May)."""
    if month == 12:
        last = date(year, 12, 31)
    else:
        last = date(year, month + 1, 1) - timedelta(days=1)
    offset = (last.weekday() - weekday) % 7
    return last - timedelta(days=offset)


def easter(year: int) -> date:
    """Gregorian Easter Sunday (Anonymous / Meeus–Jones–Butcher algorithm)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    lval = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * lval) // 451
    month = (h + lval - 7 * m + 114) // 31
    day = ((h + lval - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def _observed(d: date) -> date:
    """NYSE weekend observance: Saturday -> preceding Friday, Sunday -> following Monday."""
    if d.weekday() == SAT:
        return d - timedelta(days=1)
    if d.weekday() == SUN:
        return d + timedelta(days=1)
    return d


# --------------------------------------------------------------------------- NYSE holidays
# Closures no rule produces: national days of mourning and the storm. Without them a history reader
# takes the day for a session (2025-01-08's next-day open interest was asked of the 9th, which has
# none). Only past ones belong here; a new one is added when the exchange announces it.
UNSCHEDULED_CLOSURES = frozenset(
    {
        date(2012, 10, 29),  # Hurricane Sandy
        date(2012, 10, 30),  # Hurricane Sandy
        date(2018, 12, 5),  # President George H. W. Bush, day of mourning
        date(2025, 1, 9),  # President Jimmy Carter, day of mourning
    }
)


def nyse_holidays(year: int) -> set[date]:
    """The set of NYSE holidays observed within ``year`` (computed from the standard rules, plus
    the unscheduled closures)."""
    hols: set[date] = set()

    # New Year's Day. Sunday -> Monday; a Saturday New Year is observed on the *prior* Dec 31, which
    # belongs to the previous year, so it is not added here.
    new_year = _observed(date(year, 1, 1))
    if new_year.year == year:
        hols.add(new_year)

    hols.add(nth_weekday(year, 1, MON, 3))  # MLK Jr. Day — 3rd Monday of January
    hols.add(nth_weekday(year, 2, MON, 3))  # Washington's Birthday — 3rd Monday of February
    hols.add(easter(year) - timedelta(days=2))  # Good Friday — Friday before Easter
    hols.add(last_weekday(year, 5, MON))  # Memorial Day — last Monday of May
    if year >= 2022:  # Juneteenth — NYSE holiday since 2022
        hols.add(_observed(date(year, 6, 19)))
    hols.add(_observed(date(year, 7, 4)))  # Independence Day
    hols.add(nth_weekday(year, 9, MON, 1))  # Labor Day — 1st Monday of September
    hols.add(nth_weekday(year, 11, THU, 4))  # Thanksgiving — 4th Thursday of November
    hols.add(_observed(date(year, 12, 25)))  # Christmas Day
    hols.update(d for d in UNSCHEDULED_CLOSURES if d.year == year)
    return hols


def is_holiday(d: date) -> bool:
    return d in nyse_holidays(d.year)


def is_trading_day(d: date) -> bool:
    """A weekday that is not an NYSE holiday. (Half-days are still trading days.)"""
    return d.weekday() < SAT and not is_holiday(d)


# --------------------------------------------------------------------------- early closes
REGULAR_CLOSE_HHMM = "16:00"
EARLY_CLOSE_HHMM = "13:00"


def nyse_early_closes(year: int) -> set[date]:
    """The 1:00 PM ET closes within ``year``: July 3, the day after Thanksgiving, and Christmas Eve,
    each only when it is itself a trading day. July 3 is the observed Independence Day holiday
    when July 4 falls on a Saturday, and Christmas Eve the observed Christmas when the 25th does,
    so both drop out of the set in those years by the same rule that put them in the holiday one."""
    candidates = (
        date(year, 7, 3),
        nth_weekday(year, 11, THU, 4) + timedelta(days=1),
        date(year, 12, 24),
    )
    return {d for d in candidates if is_trading_day(d)}


def is_early_close(d: date) -> bool:
    return d in nyse_early_closes(d.year)


def session_close_hhmm(d: date) -> str:
    """The regular-hours close for ``d`` as ``HH:MM`` ET: 13:00 on an early-close day, 16:00
    otherwise. A non-trading day answers 16:00 rather than raising, so a caller clamping a read
    to "the close" gets a time, not an exception, and can apply its own trading-day gate."""
    return EARLY_CLOSE_HHMM if is_early_close(d) else REGULAR_CLOSE_HHMM


def next_trading_day(d: date) -> date:
    nxt = d + timedelta(days=1)
    while not is_trading_day(nxt):
        nxt += timedelta(days=1)
    return nxt


def previous_trading_day(d: date) -> date:
    prev = d - timedelta(days=1)
    while not is_trading_day(prev):
        prev -= timedelta(days=1)
    return prev


def nth_trading_day(start: date, n: int) -> date:
    """The n-th trading day strictly after `start` (n=1 is the next trading day; n=0 returns
    `start` unchanged, whether or not it is itself a trading day). Gives "the next N trading
    days" an unambiguous endpoint: the window (start, nth_trading_day(start, N)] contains
    exactly N trading days regardless of weekends/holidays inside it."""
    d = start
    for _ in range(max(0, n)):
        d = next_trading_day(d)
    return d


def trading_days_between(start: date, end: date) -> int:
    """Trading days strictly after `start` up to and including `end` -- the inverse of
    `nth_trading_day`: trading_days_between(s, nth_trading_day(s, n)) == n. Zero when `end` is not
    after `start`."""
    n, d = 0, start
    while True:
        d = next_trading_day(d)
        if d > end:
            return n
        n += 1


# --------------------------------------------------------------------------- expiries
def triple_witching_dates(year: int) -> list[date]:
    """3rd Friday of March, June, September, December (simultaneous expiry of stock options, index
    futures, and index options)."""
    return [nth_weekday(year, m, FRI, 3) for m in (3, 6, 9, 12)]


def is_triple_witching(d: date) -> bool:
    return d in triple_witching_dates(d.year)


def quarterly_expiry_dates(year: int) -> list[date]:
    """Last *trading* day of each calendar quarter (adjusted back over weekends/holidays)."""
    out: list[date] = []
    for end_month in (3, 6, 9, 12):
        if end_month == 12:
            d = date(year, 12, 31)
        else:
            d = date(year, end_month + 1, 1) - timedelta(days=1)
        while not is_trading_day(d):
            d -= timedelta(days=1)
        out.append(d)
    return out


def is_quarterly_expiry(d: date) -> bool:
    return d in quarterly_expiry_dates(d.year)


#: The most calendar days past any date the next standard monthly expiry can land: third Fridays are
#: four or five weeks apart (pinned in `tests/test_calendar.py`).
MONTHLY_REACH = 35


def monthly_expiry(year: int, month: int) -> date:
    """The standard monthly option expiry: the third Friday, or the trading day before it when that
    Friday is a holiday."""
    d = nth_weekday(year, month, FRI, 3)
    while not is_trading_day(d):
        d -= timedelta(days=1)
    return d


def is_monthly_expiry(d: date) -> bool:
    return d == monthly_expiry(d.year, d.month)


# --------------------------------------------------------------------------- FOMC (curated)
def fomc_year_known(year: int) -> bool:
    return year in _FOMC_DATES


def fomc_dates(year: int) -> list[date]:
    """FOMC announcement days for ``year``. Empty list for years not yet bundled — callers that gate
    on FOMC should check :func:`fomc_year_known` and fail safe (treat unknown years conservatively)."""
    return [date.fromisoformat(s) for s in _FOMC_DATES.get(year, ())]


def is_fomc_day(d: date) -> bool:
    return d in set(fomc_dates(d.year))
