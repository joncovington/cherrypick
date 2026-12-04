"""cherrypick.core.regime.measures — derived measures, pure and no look-ahead.

Guards shown to fail by breaking them on purpose: a trail sample after ``asof`` is never read; a
stale trail is unmeasured; a moving average and a gap statistic refuse a window with a missing
trading day instead of averaging over the hole; a half day is not tradeable; an unknown FOMC year
is unmeasured, not far away."""

from __future__ import annotations

import math
import sqlite3
from datetime import date, datetime

import pytest

from cherrypick.core import regime
from cherrypick.core.clock import ET
from cherrypick.core.regime import measures as m

T0 = datetime(2026, 8, 18, 9, 30, tzinfo=ET).timestamp()


def trail_of(spots, step=300):
    return [(T0 + i * step, s) for i, s in enumerate(spots)]


def test_trend_from_open_and_efficiency_on_a_straight_line():
    series = [100.0 + i for i in range(10)]
    assert m.trend_from_open(series) == pytest.approx(0.09)
    assert m.directional_efficiency(series) == pytest.approx(1.0)


def test_efficiency_reads_chop_low():
    series = [100.0, 101.0] * 6 + [100.0]
    assert m.directional_efficiency(series) == pytest.approx(0.0)
    assert m.directional_efficiency([100.0] * 10) is None  # no path, no ratio


def test_realized_vol_matches_hand_calculation():
    series = [100.0, 101.0, 100.0, 101.0, 100.0, 101.0, 100.0]
    rets = [math.log(b / a) for a, b in zip(series, series[1:], strict=False)]
    mean = sum(rets) / len(rets)
    sd = math.sqrt(sum((r - mean) ** 2 for r in rets) / len(rets))
    assert m.realized_vol(series, 300) == pytest.approx(sd * math.sqrt(252 * 23400 / 300))
    assert m.realized_vol([100.0, 101.0], 300) is None  # too few returns


def test_spot_measures_never_read_after_asof():
    spots = [100.0 + i for i in range(12)]
    asof = T0 + 8 * 300
    full = m.spot_measures(trail_of(spots), asof)
    cut = m.spot_measures(trail_of(spots[:9]), asof)
    assert full == cut
    # a wild later sample changes nothing
    wild = m.spot_measures(trail_of(spots[:9]) + [(asof + 60, 1.0)], asof)
    assert wild == cut
    assert full["trend_from_open"] == pytest.approx(8 / 100)


def test_spot_measures_refuses_stale_and_empty():
    assert m.spot_measures([], T0)["reason"] == "no_sample_at_or_before"
    # a sample from after the moment is look-ahead, however close
    assert m.spot_measures([(T0 + 60, 100.0)], T0)["reason"] == "no_sample_at_or_before"
    stale = m.spot_measures(trail_of([100.0, 101.0]), T0 + 3600)
    assert stale == {"status": "unmeasured", "reason": "stale_sample"}


def closes_of(days_closes):
    return [(d, c) for d, c in days_closes]


CLOSES = [
    ("2026-08-10", 100.0),
    ("2026-08-11", 102.0),
    ("2026-08-12", 104.0),
    ("2026-08-13", 106.0),
    ("2026-08-14", 108.0),
]


def test_distance_from_ma():
    assert m.distance_from_ma(CLOSES, 5) == pytest.approx(108 / 104 - 1)
    assert m.distance_from_ma(CLOSES, 5, last=104.0) == pytest.approx(0.0)
    assert m.distance_from_ma(CLOSES, 6) is None


def test_distance_from_ma_refuses_a_hole():
    holed = [c for c in CLOSES if c[0] != "2026-08-12"]
    assert m.distance_from_ma(holed, 4) is None
    assert m.distance_from_ma(holed, 2) is not None  # a window clear of the hole still reads


def test_weekend_is_not_a_hole():
    closes = [("2026-08-13", 100.0), ("2026-08-14", 101.0), ("2026-08-17", 102.0)]
    assert m.distance_from_ma(closes, 3) is not None


def test_gaps_skip_a_missing_prior_close():
    opens = [("2026-08-11", 101.0), ("2026-08-13", 106.0)]
    closes = [c for c in CLOSES if c[0] != "2026-08-12"]
    found = m.gaps(closes, opens)
    assert [d for d, _ in found] == ["2026-08-11"]  # 08-13's prior close (08-12) is missing
    assert found[0][1] == pytest.approx(0.01)
    stats = m.gap_stats(closes, opens)
    assert stats["count"] == 1 and stats["skipped"] == 1
    assert stats["mean_abs"] == pytest.approx(0.01)


def test_gap_stats_empty():
    stats = m.gap_stats([], [("2026-08-11", 100.0)])
    assert stats == {"count": 0, "skipped": 1, "mean_abs": None, "max_up": None, "max_down": None}


def test_gap_uses_the_previous_trading_day_across_a_weekend():
    closes = [("2026-08-14", 100.0)]
    assert m.gaps(closes, [("2026-08-17", 101.0)])[0][1] == pytest.approx(0.01)


def test_calendar_half_day_is_not_tradeable():
    ctx = m.calendar_context(date(2026, 11, 27))  # day after Thanksgiving
    assert ctx["trading_day"] and ctx["early_close"] and not ctx["tradeable"]
    assert m.calendar_context(date(2026, 8, 18))["tradeable"]
    assert not m.calendar_context(date(2026, 8, 22))["tradeable"]  # a Saturday


def test_calendar_expiry_distances():
    ctx = m.calendar_context(date(2026, 12, 18))  # third Friday, triple witching
    assert ctx["monthly_expiry"] and ctx["triple_witching"]
    assert ctx["days_to_monthly_expiry"] == 0
    ctx = m.calendar_context(date(2026, 12, 21))  # past the month's expiry: next is January's
    assert ctx["days_to_monthly_expiry"] == _cal_days(date(2026, 12, 21), date(2027, 1, 15))
    assert m.calendar_context(date(2026, 12, 31))["days_to_quarterly_expiry"] == 0


def _cal_days(a, b):
    from cherrypick.core.calendar import trading_days_between

    return trading_days_between(a, b)


def test_calendar_fomc_distance_and_unknown_year():
    from cherrypick.core.calendar import fomc_dates

    d = fomc_dates(2026)[0]
    ctx = m.calendar_context(d)
    assert ctx["fomc_day"] and ctx["days_to_fomc"] == 0 and ctx["days_since_fomc"] == 0
    ctx = m.calendar_context(date.fromordinal(d.toordinal() + 3))
    assert ctx["days_since_fomc"] == 3 and ctx["days_to_fomc"] > 0
    assert m.calendar_context(date(1999, 6, 1))["days_to_fomc"] is None


@pytest.fixture()
def history_db(tmp_path):
    path = tmp_path / "gex_history.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE gex_spot_history (symbol TEXT, trade_date TEXT, ts REAL, spot REAL)")
    conn.execute(
        "CREATE TABLE daily_closes (symbol TEXT, trade_date TEXT, close REAL, recorded_at REAL, source TEXT)"
    )
    conn.execute(
        "CREATE TABLE daily_sessions (symbol TEXT, trade_date TEXT, day_open REAL, day_high REAL, "
        "day_low REAL, day_close REAL, recorded_at REAL, source TEXT)"
    )
    for d, c in CLOSES + [("2026-08-18", 999.0)]:
        conn.execute("INSERT INTO daily_closes VALUES ('SPY',?,?,0,'t')", (d, c))
    conn.execute("INSERT INTO daily_sessions VALUES ('SPY','2026-08-14',108.0,0,0,0,0,'t')")
    for i in range(12):
        conn.execute(
            "INSERT INTO gex_spot_history VALUES ('SPY','2026-08-18',?,?)", (T0 + i * 300, 109.0 + i)
        )
    conn.commit()
    conn.close()
    return path


def test_measures_at_joins_without_look_ahead(history_db):
    asof = T0 + 8 * 300
    out = regime.measures_at(asof, "spy", history_db=history_db, ma_windows=(5,))
    assert out["spot"]["status"] == "measured"
    # the 08-18 close of 999 is on disk but is the session being read: never in the average
    assert out["daily"]["distance_from_ma"]["5"] == pytest.approx(117.0 / 104 - 1)
    assert out["daily"]["gaps"]["count"] == 1
    assert out["calendar"]["date"] == "2026-08-18"


def test_measures_at_refuses_stale_trail_and_missing_db(history_db, tmp_path):
    out = regime.measures_at(T0 + 12 * 300 + 3600, "SPY", history_db=history_db)
    assert out["spot"] == {"status": "unmeasured", "reason": "stale_sample"}
    missing = regime.measures_at(T0, "SPY", history_db=tmp_path / "nope.db")
    assert missing["spot"]["reason"] == "no_history_db" and missing["calendar"]["tradeable"]


def test_fomc_never_borrows_a_neighbouring_year():
    from cherrypick.core.calendar import _FOMC_DATES

    last = max(_FOMC_DATES)
    unknown = date(last + 1, 3, 1)  # its own year not bundled, the previous one is
    ctx = m.calendar_context(unknown)
    assert ctx["days_since_fomc"] is None and ctx["days_to_fomc"] is None


def test_measures_at_without_a_measured_spot_has_no_distance(history_db):
    out = regime.measures_at(T0 - 3600, "SPY", history_db=history_db, ma_windows=(5,))
    assert out["spot"]["status"] == "unmeasured"
    assert out["daily"]["distance_from_ma"] == {"5": None}  # never the prior close against its own average


def test_measures_at_daily_unmeasured_when_nothing_reads(history_db):
    out = regime.measures_at(T0 + 8 * 300, "SPY", history_db=history_db, ma_windows=(50,))
    assert out["daily"]["distance_from_ma"] == {"50": None}
    assert out["daily"]["gaps"]["count"] == 1  # the gap still reads; status follows any measure
    assert out["daily"]["status"] == "measured"
    other = regime.measures_at(T0 + 8 * 300, "QQQ", history_db=history_db)
    assert other["daily"] == {"status": "unmeasured", "reason": "no_close_before_session"}
