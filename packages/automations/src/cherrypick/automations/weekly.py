"""The `weekly` expiry rule's calendar: item 57's cycle, the weekly expiry sold `days` calendar days out
(research/edge-hypotheses-plan.md, item 57; weeklyput's `clock` holds the same rule).

- a week's expiry is its Friday, or the session before it when the Friday is a holiday;
- a standard monthly (`core.calendar.monthly_expiry`) is never a cycle;
- a weekly whose trade shares a session with a monthly's trade of the same length is not a cycle;
- a cycle's entry session is the first session on or after its expiry less `days` calendar days.

So a session enters at most one cycle, and most sessions enter none. Pure: dates in, dates out.
"""

from __future__ import annotations

from datetime import date, timedelta

from cherrypick.core import calendar as cal


def expiry_for(friday: date) -> date:
    """A week's expiry: the Friday, or the session before it when the Friday is a holiday."""
    return friday if cal.is_trading_day(friday) else cal.previous_trading_day(friday)


def entry_session(expiry: date, days: int) -> date:
    """The first session on or after `expiry` less `days` calendar days."""
    d = expiry - timedelta(days=days)
    return d if cal.is_trading_day(d) else cal.next_trading_day(d)


def _monthlies_around(d: date) -> list[date]:
    out = []
    for shift in (-1, 0, 1):
        y, m = d.year, d.month + shift
        if m == 0:
            y, m = y - 1, 12
        elif m == 13:
            y, m = y + 1, 1
        out.append(cal.monthly_expiry(y, m))
    return out


def is_cycle(expiry: date, days: int) -> bool:
    """A weekly the rule sells into: not a standard monthly, and its trade shares no session with a
    monthly's. A trade entered at the close of the session another expires is not open with it."""
    if expiry == cal.monthly_expiry(expiry.year, expiry.month):
        return False
    start = entry_session(expiry, days)
    for m in _monthlies_around(expiry):
        if start < m and entry_session(m, days) < expiry:
            return False
    return True


def cycle_entering(day: date, days: int) -> date | None:
    """The cycle's expiry whose entry session is `day`, or None. At most one: the expiries are a week
    apart."""
    friday = day + timedelta(days=(4 - day.weekday()) % 7)
    for k in range(-1, days // 7 + 3):
        e = expiry_for(friday + timedelta(days=7 * k))
        if e > day and entry_session(e, days) == day and is_cycle(e, days):
            return e
    return None
