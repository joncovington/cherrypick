"""Tests for cherrypick.core.calendar.

The 2026 cases are golden-master checks against MEICAgent's current hardcoded config lists — the
computed calendar must reproduce them exactly *where the config is correct*. The one deliberate
exception is triple-witching June 2026: the config has 2026-06-18 (a Thursday), which is a bug; the
real 3rd Friday is 2026-06-19, and this suite pins the correct value.
"""

from datetime import date

import pytest

from cherrypick.core import calendar as cal

# --- MEICAgent config lists, 2026 (the golden master) -------------------------------------------
CFG_HOLIDAYS_2026 = {
    date(2026, 1, 1),
    date(2026, 1, 19),
    date(2026, 2, 16),
    date(2026, 4, 3),
    date(2026, 5, 25),
    date(2026, 6, 19),
    date(2026, 7, 3),
    date(2026, 9, 7),
    date(2026, 11, 26),
    date(2026, 12, 25),
}
CFG_QUARTERLY_2026 = [date(2026, 3, 31), date(2026, 6, 30), date(2026, 9, 30), date(2026, 12, 31)]
# From the Fed's own calendar (federalreserve.gov/monetarypolicy/fomccalendars.htm, 2026-10-02), not
# copied from a config: the config this once matched had June and December wrong.
CFG_FOMC_2026 = [
    date(2026, 1, 28),
    date(2026, 3, 18),
    date(2026, 4, 29),
    date(2026, 6, 17),
    date(2026, 7, 29),
    date(2026, 9, 16),
    date(2026, 10, 28),
    date(2026, 12, 9),
]


def test_nyse_holidays_2026_matches_config_exactly():
    assert cal.nyse_holidays(2026) == CFG_HOLIDAYS_2026


def test_quarterly_expiry_2026_matches_config():
    assert cal.quarterly_expiry_dates(2026) == CFG_QUARTERLY_2026


def test_fomc_2026_matches_config():
    assert cal.fomc_dates(2026) == CFG_FOMC_2026


def test_triple_witching_2026_is_the_correct_third_fridays():
    # Correct 3rd Fridays — note June is the 19th, NOT the config's erroneous 18th.
    assert cal.triple_witching_dates(2026) == [
        date(2026, 3, 20),
        date(2026, 6, 19),
        date(2026, 9, 18),
        date(2026, 12, 18),
    ]


def test_config_triple_witching_june_bug_is_a_thursday():
    """Documents the config drift the shared calendar fixes: 2026-06-18 is a Thursday."""
    assert date(2026, 6, 18).weekday() == cal.THU
    assert cal.triple_witching_dates(2026)[1] == date(2026, 6, 19)  # the real one


# --- computation helpers -----------------------------------------------------------------------
@pytest.mark.parametrize(
    "year,expected",
    [
        (2024, date(2024, 3, 31)),
        (2025, date(2025, 4, 20)),
        (2026, date(2026, 4, 5)),
    ],
)
def test_easter(year, expected):
    assert cal.easter(year) == expected


def test_good_friday_is_a_holiday():
    assert date(2026, 4, 3) in cal.nyse_holidays(2026)  # Good Friday 2026


def test_weekend_observance_independence_day_2026():
    # July 4 2026 is a Saturday -> observed Friday July 3.
    assert date(2026, 7, 3) in cal.nyse_holidays(2026)
    assert date(2026, 7, 4) not in cal.nyse_holidays(2026)


def test_unscheduled_closures_are_not_sessions():
    assert not cal.is_trading_day(date(2025, 1, 9))  # Carter day of mourning
    assert cal.next_trading_day(date(2025, 1, 8)) == date(2025, 1, 10)
    assert not cal.is_trading_day(date(2018, 12, 5))
    assert not cal.is_trading_day(date(2012, 10, 29)) and not cal.is_trading_day(date(2012, 10, 30))
    assert cal.is_trading_day(date(2012, 10, 31))


def test_juneteenth_only_from_2022():
    assert date(2021, 6, 19) not in cal.nyse_holidays(2021)
    assert cal._observed(date(2023, 6, 19)) in cal.nyse_holidays(2023)


def test_is_trading_day_weekend_and_holiday():
    assert cal.is_trading_day(date(2026, 7, 6)) is True  # a normal Monday
    assert cal.is_trading_day(date(2026, 7, 4)) is False  # Saturday
    assert cal.is_trading_day(date(2026, 12, 25)) is False  # Christmas


def test_next_and_previous_trading_day_skip_holidays_and_weekends():
    # Thu 2026-12-24 -> next skips Christmas (Fri 25) and the weekend -> Mon 2026-12-28.
    assert cal.next_trading_day(date(2026, 12, 24)) == date(2026, 12, 28)
    # Back from Sat 2026-07-04 -> Fri is the Independence holiday -> Thu 2026-07-02.
    assert cal.previous_trading_day(date(2026, 7, 4)) == date(2026, 7, 2)


def test_fomc_2027_is_bundled_from_the_feds_calendar():
    assert cal.fomc_dates(2027) == [
        date(2027, 1, 27),
        date(2027, 3, 17),
        date(2027, 4, 28),
        date(2027, 6, 9),
        date(2027, 7, 28),
        date(2027, 9, 15),
        date(2027, 10, 27),
        date(2027, 12, 8),
    ]
    assert cal.is_fomc_day(date(2026, 12, 9)) and not cal.is_fomc_day(date(2026, 12, 16))


def test_fomc_year_known_and_unknown():
    assert cal.fomc_year_known(2026) is True
    assert cal.fomc_year_known(2099) is False
    assert cal.fomc_dates(2099) == []  # fail-safe empty for unbundled years


def test_nth_trading_day_zero_returns_start_unchanged():
    # n=0 returns start as-is, even when start itself isn't a trading day.
    assert cal.nth_trading_day(date(2026, 9, 4), 0) == date(2026, 9, 4)
    assert cal.nth_trading_day(date(2026, 9, 5), 0) == date(2026, 9, 5)  # a Saturday


def test_nth_trading_day_one_matches_next_trading_day():
    assert cal.nth_trading_day(date(2026, 12, 24), 1) == cal.next_trading_day(date(2026, 12, 24))


def test_nth_trading_day_spans_weekend_and_labor_day_holiday():
    # Fri 2026-09-04 -> weekend (5th/6th) -> Labor Day Mon 2026-09-07 (holiday) -> Tue 09-08 is
    # the 1st trading day after; each subsequent n steps one further trading day.
    start = date(2026, 9, 4)
    assert cal.nth_trading_day(start, 1) == date(2026, 9, 8)
    assert cal.nth_trading_day(start, 2) == date(2026, 9, 9)
    assert cal.nth_trading_day(start, 3) == date(2026, 9, 10)


def test_trading_days_between_counts_the_window_nth_trading_day_ends():
    start = date(2026, 10, 16)
    for n in (0, 1, 5, 25, 44):
        assert cal.trading_days_between(start, cal.nth_trading_day(start, n)) == n
    # 16 Oct to 20 Nov 2026: 10 sessions in October, 15 in November.
    assert cal.trading_days_between(start, date(2026, 11, 20)) == 25
    # Thanksgiving (26 Nov) is skipped; the half day after it counts.
    assert cal.trading_days_between(date(2026, 11, 20), date(2026, 11, 27)) == 4


def test_trading_days_between_is_zero_when_end_is_not_after_start():
    assert cal.trading_days_between(date(2026, 10, 16), date(2026, 10, 16)) == 0
    assert cal.trading_days_between(date(2026, 10, 16), date(2026, 10, 1)) == 0


def test_nth_trading_day_negative_n_treated_as_zero():
    assert cal.nth_trading_day(date(2026, 9, 4), -5) == date(2026, 9, 4)


# --------------------------------------------------------------------------- early closes


def test_early_closes_are_the_three_half_days_when_they_trade():
    # 2025: July 3 is a Thursday, Thanksgiving is Nov 27, Christmas Eve a Wednesday -- all trade.
    assert cal.nyse_early_closes(2025) == {date(2025, 7, 3), date(2025, 11, 28), date(2025, 12, 24)}


def test_early_close_drops_out_when_the_day_is_the_observed_holiday():
    # 2026: July 4 is a Saturday, so July 3 IS the holiday and cannot also be a half day.
    assert date(2026, 7, 3) not in cal.nyse_early_closes(2026)
    assert cal.is_holiday(date(2026, 7, 3))
    # 2027: Christmas is a Saturday, so Dec 24 is the observed holiday, not a half day.
    assert date(2027, 12, 24) not in cal.nyse_early_closes(2027)
    assert date(2027, 11, 26) in cal.nyse_early_closes(2027)


def test_session_close_hhmm_is_thirteen_on_a_half_day_and_sixteen_otherwise():
    assert cal.session_close_hhmm(date(2025, 11, 28)) == "13:00"
    assert cal.session_close_hhmm(date(2026, 9, 15)) == "16:00"
    # A weekend answers the regular close rather than raising: the caller gates trading days.
    assert cal.session_close_hhmm(date(2026, 9, 13)) == "16:00"


def test_the_standard_monthly_is_the_third_friday_or_the_session_before_a_holiday():
    from datetime import date

    from cherrypick.core import calendar as c

    assert c.monthly_expiry(2026, 11) == date(2026, 11, 20)
    assert c.monthly_expiry(2025, 4) == date(2025, 4, 17)  # Good Friday
    assert c.is_monthly_expiry(date(2026, 12, 18)) and not c.is_monthly_expiry(date(2026, 11, 27))


def test_the_next_monthly_expiry_is_never_more_than_its_reach_away():
    """From every day of ten years, the next standard monthly (third Friday, or the Thursday before a
    Friday holiday) lands within `MONTHLY_REACH` calendar days, and some day needs all of it."""
    from datetime import date, timedelta

    from cherrypick.core import calendar as cal

    worst, d = 0, date(2020, 1, 1)
    while d < date(2030, 1, 1):
        gap = next(k for k in range(0, 60) if cal.is_monthly_expiry(d + timedelta(days=k)))
        worst = max(worst, gap)
        d += timedelta(days=1)
    assert worst <= cal.MONTHLY_REACH
    assert worst >= cal.MONTHLY_REACH - 1  # the bound is tight, not a guess left loose


def test_fomc_is_bundled_from_2000_from_the_feds_own_pages():
    """Shown to fail: FOMC was unknown before 2025, so a gate on it passed every earlier session."""
    assert all(cal.fomc_year_known(y) for y in range(2000, 2028))
    assert not cal.fomc_year_known(1999)
    for y in range(2000, 2025):
        days = cal.fomc_dates(y)
        assert len(days) == (7 if y == 2020 else 8), y
        assert all(d.year == y and d.weekday() in (cal.TUE, cal.WED, cal.THU) for d in days), y
        assert all(cal.is_trading_day(d) for d in days), y
    # A few the Fed's pages give, checked by hand: the last day of each scheduled meeting.
    assert date(2008, 12, 16) in cal.fomc_dates(2008) and date(2008, 1, 22) not in cal.fomc_dates(2008)
    assert date(2003, 9, 16) in cal.fomc_dates(2003) and date(2003, 9, 15) not in cal.fomc_dates(2003)
    assert date(2018, 11, 8) in cal.fomc_dates(2018)
    assert date(2024, 11, 7) in cal.fomc_dates(2024)
    assert date(2020, 3, 15) not in cal.fomc_dates(2020) and date(2020, 3, 3) not in cal.fomc_dates(2020)
