"""core.analysis.buckets: one engine and one column set for P&L by something known at entry."""

import pytest

from cherrypick.core import analysis
from cherrypick.core.analysis import buckets


def _r(net, session, entry_time=None):
    return {"arm": "control", "net_pnl": net, "session": session, "entry_time": entry_time,
            "slippage": None, "capital": None, "max_profit": None}  # fmt: skip


def test_a_table_has_one_column_set_and_marks_thin_rows():
    records = [_r(10.0, f"2026-10-{d:02d}") for d in (5, 12, 19, 26)] + [_r(-30.0, "2026-10-05")]
    t = buckets.table(records, buckets.weekday, "weekday")
    [mon] = t["rows"]
    assert mon == {
        "bucket": "Mon", "trades": 5, "sessions": 4, "net": 10.0, "win_rate": 0.8,
        "avg_net": 2.0, "best": 10.0, "worst": -30.0, "thin": True,
    }  # fmt: skip


def test_thin_is_counted_in_sessions_not_trades():
    # Twenty trades on one session are one session: thin, however many trades.
    t = buckets.table([_r(1.0, "2026-10-05") for _ in range(20)], buckets.weekday, "weekday")
    assert t["rows"][0]["trades"] == 20 and t["rows"][0]["thin"] is True
    many = [_r(1.0, f"2026-{m:02d}-{d:02d}") for m, d in ((9, 7), (9, 14), (9, 21), (9, 28), (10, 5))]
    assert buckets.table(many, buckets.weekday, "weekday")["rows"][0]["thin"] is False


def test_weekdays_come_in_calendar_order():
    records = [_r(1.0, "2026-10-09"), _r(1.0, "2026-10-05"), _r(1.0, "2026-10-07")]
    rows = buckets.table(records, buckets.weekday, "weekday")["rows"]
    assert [r["bucket"] for r in rows] == ["Mon", "Wed", "Fri"]


def test_hour_reads_the_entry_time_and_counts_what_it_cannot_bucket():
    records = [_r(5.0, "2026-10-05", "2026-10-05T10:30:47-04:00"), _r(5.0, "2026-10-05")]
    t = buckets.table(records, buckets.hour, "hour")
    assert [r["bucket"] for r in t["rows"]] == ["10:00"] and t["skipped"] == 1


def test_unscored_records_join_no_row_and_no_skip_count():
    t = buckets.table([_r(None, "2026-10-05")], buckets.weekday, "weekday")
    assert t == {"rows": [], "skipped": 0}


@pytest.fixture
def calendar(monkeypatch):
    days = {
        "2026-10-14": {
            "known": True,
            "events": [{"label": "CPI", "major": True}, {"label": "Claims", "major": False}],
        },
        "2026-10-15": {"known": True, "events": [{"label": "Claims", "major": False}]},
        "2026-10-16": {"known": False, "events": []},
    }
    monkeypatch.setattr(buckets._events, "day_events", lambda day: days[day.isoformat()])
    buckets._event_bucket.cache_clear()
    yield
    buckets._event_bucket.cache_clear()


def test_event_buckets_name_major_releases_and_never_count_an_unknown_day_as_quiet(calendar):
    records = [_r(1.0, "2026-10-14"), _r(2.0, "2026-10-15"), _r(3.0, "2026-10-16")]
    rows = buckets.table(records, buckets.event, "event")["rows"]
    assert [(r["bucket"], r["net"]) for r in rows] == [("none", 2.0), ("CPI", 1.0), ("unknown", 3.0)]


def test_arm_reading_carries_every_breakdown(calendar):
    out = analysis.arm_reading([_r(1.0, "2026-10-14", "2026-10-14T10:00:00-04:00")])["buckets"]
    assert out["min_sessions"] == buckets.MIN_SESSIONS
    assert set(out) == {"min_sessions", "weekday", "hour", "month", "event"}


def _held(net, entry, exit_):
    return {**_r(net, exit_[:10], entry), "exit_time": exit_}


def test_held_bands_count_sessions_from_entry_to_exit():
    records = [
        _held(5.0, "2026-10-05T10:00:00-04:00", "2026-10-05T15:00:00-04:00"),  # same session
        # 03:30 UTC on the 6th is 23:30 ET on the 5th: read in ET, the session it opened.
        _held(4.0, "2026-10-05T10:00:00-04:00", "2026-10-06T03:30:00+00:00"),
        _held(1.0, "2026-10-05T10:00:00", "2026-10-06T15:00:00"),  # 1 session, naive = ET
        _held(1.0, "2026-10-05T10:00:00", "2026-10-07T15:00:00"),
        _held(1.0, "2026-10-05T10:00:00", "2026-10-08T15:00:00"),
        _held(1.0, "2026-10-05T10:00:00", "2026-10-09T15:00:00"),
        _held(1.0, "2026-10-05T10:00:00", "2026-10-12T15:00:00"),  # Monday: 5 sessions, 7 days
        _held(3.0, "2026-10-05T10:00:00", "2026-10-13T15:00:00"),  # 6 sessions
        _held(-2.0, "2026-10-05T10:00:00", "2026-11-02T15:00:00"),  # 20 sessions
        _held(-1.0, "2026-10-05T10:00:00", "2026-11-03T15:00:00"),  # 21 sessions
    ]
    assert [buckets.held(r) for r in records] == [
        "same session",
        "same session",
        "1 session",
        "2 sessions",
        "3 sessions",
        "4 sessions",
        "5 sessions",
        "6-20 sessions",
        "6-20 sessions",
        "21+ sessions",
    ]
    assert buckets.held(_r(1.0, "2026-10-05", "2026-10-05T10:00:00")) is None  # no exit time


def test_held_skips_weekends_and_holidays_and_counts_a_half_day():
    # Friday to Monday is one session, not three days.
    assert buckets.held(_held(1.0, "2026-10-09T15:00:00", "2026-10-12T10:00:00")) == "1 session"
    # Wednesday 11-25 to Friday 11-27 crosses Thanksgiving; the half day on the 27th counts.
    assert buckets.held(_held(1.0, "2026-11-25T15:00:00", "2026-11-27T10:00:00")) == "1 session"
    # An entry stamped on a weekend counts from the next session: Saturday to Monday is one.
    assert buckets.held(_held(1.0, "2026-10-10T12:00:00", "2026-10-12T10:00:00")) == "1 session"


def test_held_table_comes_in_band_order_and_counts_untimed_trades():
    records = [
        _held(-2.0, "2026-10-01T10:00:00", "2026-10-30T15:00:00"),  # 21 sessions
        _held(5.0, "2026-10-05T10:00:00", "2026-10-05T15:00:00"),
        _held(3.0, "2026-10-01T10:00:00", "2026-10-05T15:00:00"),
        _r(1.0, "2026-10-05"),
    ]
    t = buckets.held_table(records)
    rows = [(r["bucket"], r["net"]) for r in t["rows"]]
    assert rows == [("same session", 5.0), ("2 sessions", 3.0), ("21+ sessions", -2.0)]
    assert t["skipped"] == 1 and t["min_sessions"] == buckets.MIN_SESSIONS


def test_held_table_is_absent_for_a_book_that_never_holds_overnight():
    same_day = [_held(1.0, "2026-10-05T10:00:00", "2026-10-05T15:00:00"), _r(1.0, "2026-10-06")]
    assert buckets.held_table(same_day) is None
    assert buckets.held_table([]) is None


def test_arm_reading_keeps_sessions_held_apart_from_the_entry_breakdowns(calendar):
    out = analysis.arm_reading([_held(1.0, "2026-10-01T10:00:00", "2026-10-14T10:00:00")])
    assert "held" not in out["buckets"]
    assert [r["bucket"] for r in out["held"]["rows"]] == ["6-20 sessions"]
