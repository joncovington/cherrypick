"""Unit tests for orchestrator.timeutil trading-calendar logic (clock injected)."""

from datetime import datetime

import pytest

from cherrypick.orchestrator import timeutil

pytestmark = pytest.mark.unit

# A known 2026 holiday set (subset) to prove holiday gating without reading MEIC config.
HOLIDAYS = {"2026-07-03", "2026-12-25"}


def _et(y, m, d, hh, mm):
    return datetime(y, m, d, hh, mm, tzinfo=timeutil._tz("America/New_York"))


def test_weekend_is_not_a_trading_day():
    assert timeutil.is_trading_day(_et(2026, 7, 11, 10, 0)) is False  # Saturday
    assert timeutil.is_trading_day(_et(2026, 7, 12, 10, 0)) is False  # Sunday


def test_weekday_is_a_trading_day():
    assert timeutil.is_trading_day(_et(2026, 7, 10, 10, 0)) is True  # Friday


def test_holiday_is_not_a_trading_day():
    assert timeutil.is_trading_day(_et(2026, 7, 3, 10, 0), HOLIDAYS) is False


def test_market_hours_boundaries():
    assert timeutil.is_market_hours(_et(2026, 7, 10, 9, 29)) is False  # before open
    assert timeutil.is_market_hours(_et(2026, 7, 10, 9, 30)) is True  # open
    assert timeutil.is_market_hours(_et(2026, 7, 10, 16, 0)) is True  # close edge
    assert timeutil.is_market_hours(_et(2026, 7, 10, 16, 1)) is False  # after close


def test_session_window_starts_before_open():
    # Session window opens at 09:15 (services warm up before the bell), market hours at 09:30.
    dt = _et(2026, 7, 10, 9, 20)
    assert timeutil.is_session_window(dt) is True
    assert timeutil.is_market_hours(dt) is False


def test_off_hours_not_in_session():
    assert timeutil.is_session_window(_et(2026, 7, 10, 3, 30)) is False


def test_one_caller_can_start_its_window_earlier():
    """The streamer's `session_start` (2026-10-15): 08:45 opens its window, and only its window."""
    early = timeutil.parse_hhmm("08:45", timeutil.NEAR_OPEN)
    dt = _et(2026, 7, 10, 8, 50)
    assert timeutil.is_session_window(dt, start=early) is True
    assert timeutil.is_session_window(dt) is False  # every other check still opens at 09:15
    assert timeutil.is_session_window(_et(2026, 7, 11, 8, 50), start=early) is False  # a Saturday


def test_an_unreadable_start_keeps_the_default():
    assert timeutil.parse_hhmm(None, timeutil.NEAR_OPEN) == timeutil.NEAR_OPEN
    assert timeutil.parse_hhmm("8.45", timeutil.NEAR_OPEN) == timeutil.NEAR_OPEN
    assert timeutil.parse_hhmm("25:00", timeutil.NEAR_OPEN) == timeutil.NEAR_OPEN


# --------------------------------------------------------------------------- the day's own close
@pytest.mark.parametrize(
    ("when", "close"),
    [
        ((2026, 11, 20, 10, 0), (16, 0)),  # an ordinary Friday
        ((2026, 11, 27, 10, 0), (13, 0)),  # the day after Thanksgiving
        ((2026, 12, 24, 10, 0), (13, 0)),  # Christmas Eve
    ],
)
def test_the_close_is_the_days_own(when, close):
    assert timeutil.session_close(_et(*when)) == timeutil.dtime(*close)


@pytest.mark.parametrize(
    ("when", "in_window", "in_hours"),
    [
        ((2026, 11, 27, 12, 59), True, True),  # an early close, a minute before it
        ((2026, 11, 27, 13, 0), True, True),  # the close edge
        ((2026, 11, 27, 13, 1), False, False),  # after a 13:00 close
        ((2026, 11, 27, 15, 0), False, False),  # where a fixed 16:00 still said "in session"
        ((2026, 11, 20, 15, 0), True, True),  # an ordinary day, the same hour: still in session
        ((2026, 11, 20, 16, 1), False, False),
    ],
)
def test_the_session_ends_at_the_days_own_close(when, in_window, in_hours):
    dt = _et(*when)
    assert timeutil.is_session_window(dt) is in_window
    assert timeutil.is_market_hours(dt) is in_hours


def test_an_unreadable_calendar_keeps_the_regular_close(monkeypatch):
    """A hiccup must leave the gates where they were (16:00), not fail a watchdog tick."""
    import cherrypick.core.calendar as cal

    monkeypatch.setattr(cal, "session_close_hhmm", lambda d: (_ for _ in ()).throw(RuntimeError("boom")))
    assert timeutil.session_close(_et(2026, 11, 27, 10, 0)) == timeutil.MARKET_CLOSE
    assert timeutil.is_session_window(_et(2026, 11, 27, 15, 0)) is True


# --------------------------------------------------------------------------- the holiday source
def test_load_holidays_returns_real_dates():
    """The regression this exists for: `load_holidays` used to scan MEIC's config for
    `nyse_holidays_<year>` keys, which were retired when the calendar moved into cherrypick.core.
    The scan matched nothing, so every caller ran with an EMPTY set and `doctor` printed
    `holidays_loaded=0` — read as a known gap rather than the live fault it was."""
    holidays = timeutil.load_holidays([2026])
    assert holidays, "an empty set is the bug this replaced"
    assert "2026-09-07" in holidays  # Labor Day
    assert "2026-12-25" in holidays  # Christmas
    assert "2026-07-04" not in holidays  # observed on the 3rd in 2026, not the Saturday itself


def test_load_holidays_spans_the_year_boundary():
    """Defaults to this year AND next, so a check on 31 December still knows about 1 January."""
    both = timeutil.load_holidays([2026, 2027])
    assert "2026-01-01" in both and "2027-01-01" in both


def test_a_market_holiday_is_not_a_trading_day_end_to_end():
    """The consequence that matters. is_trading_day() consumes this set, and the watchdog consumes
    is_trading_day() — so an empty set made a closed market look like an ordinary session and had
    the watchdog expect fresh module data on a day nothing traded."""
    holidays = timeutil.load_holidays([2026])
    labor_day = _et(2026, 9, 7, 10, 0)
    assert timeutil.is_trading_day(labor_day, holidays) is False
    assert timeutil.is_market_hours(labor_day, holidays) is False
    assert timeutil.is_session_window(labor_day, holidays) is False
    # ...and the next day is open again, so this isn't blanket-blocking September.
    assert timeutil.is_trading_day(_et(2026, 9, 8, 10, 0), holidays) is True


def test_a_calendar_failure_degrades_to_weekday_only(monkeypatch):
    """This sits on the watchdog's path: a calendar hiccup must return the old empty set, never
    raise. Degrading to weekday-only gating is the pre-existing behaviour, not a new failure."""
    import cherrypick.core.calendar as cal

    monkeypatch.setattr(cal, "nyse_holidays", lambda year: (_ for _ in ()).throw(RuntimeError("boom")))
    assert timeutil.load_holidays([2026]) == set()


# --------------------------------------------------------------------------- extended hours
# The venues behind an ETF's overnight quote trade from 20:00 ET the evening before a trading day
# through that day's pre-market, then post-market to 20:00 after its close. Sunday 20:00 opens the
# week; Friday 20:00 closes it; a holiday's night is dark. Probed 2026-12-08 (SOXL 5m candles).
@pytest.mark.parametrize(
    "when, expected",
    [
        ((2026, 12, 7, 17, 0), True),  # Monday post-market
        ((2026, 12, 7, 21, 0), True),  # Monday night, before Tuesday
        ((2026, 12, 8, 2, 0), True),  # Tuesday overnight
        ((2026, 12, 8, 8, 0), True),  # Tuesday pre-market
        ((2026, 12, 8, 10, 0), False),  # in session: the session checks own it
        ((2026, 12, 11, 19, 59), True),  # Friday post-market
        ((2026, 12, 11, 20, 0), False),  # Friday night: the week is over
        ((2026, 12, 12, 12, 0), False),  # Saturday
        ((2026, 12, 13, 19, 59), False),  # Sunday before the open
        ((2026, 12, 13, 20, 0), True),  # Sunday 20:00 opens Monday's overnight
        ((2026, 12, 24, 21, 0), False),  # the night before a holiday
        ((2026, 12, 25, 2, 0), False),  # the holiday itself
    ],
)
def test_extended_hours_follow_the_overnight_week(when, expected):
    assert timeutil.in_extended_hours(_et(*when), HOLIDAYS) is expected


def test_extended_hours_after_an_early_close_end_four_hours_later():
    """Post-market runs four hours past the close: 20:00 after a 16:00 close, 17:00 after a 13:00 early
    close. Judging a silent quote from 17:00 to 20:00 on 2026-11-27 would restart it every tick."""
    assert timeutil.in_extended_hours(_et(2026, 11, 27, 16, 59), HOLIDAYS) is True
    assert timeutil.in_extended_hours(_et(2026, 11, 27, 17, 0), HOLIDAYS) is False
    assert timeutil.in_extended_hours(_et(2026, 11, 27, 19, 0), HOLIDAYS) is False
