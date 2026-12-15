"""The driver over end-of-day chains: one tick a session at 15:59, positions held across sessions and
settled at their expiry's close, and an arm the source cannot price (its entry is not at the close)
counted, never moved."""

from __future__ import annotations

import copy
from datetime import date, timedelta

from cherrypick.core import calendar as cal
from market import CALENDAR
from market import rows as market_rows

from cherrypick.automations import arms, driver, history

START = date(2026, 3, 2)  # a Monday
EXPIRY = "2026-03-20"  # a Friday 18 days out


def sessions(n=20):
    out, d = [], START
    while len(out) < n:
        if cal.is_trading_day(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def gld(entry_at="12:30", window=5, exit_rules=None):
    arm = copy.deepcopy(arms.load_arms()["gld-call-spread-20d"])
    arm["gates"] = []
    arm["entry"] = {"kind": "time", "at": entry_at, "window": window}
    if exit_rules is not None:
        arm["exit"] = exit_rules
    return arm


def eod_history(days, *, spot=300.0, skip=(), moves=None):
    bars, chains = [], {}
    earlier = [START - timedelta(days=k) for k in range(10, 0, -1)]
    prior = [
        {"session": d.isoformat(), "open": spot, "high": spot, "low": spot, "close": spot}
        for d in earlier
        if cal.is_trading_day(d)
    ]
    for s in days:
        px = (moves or {}).get(s, spot)
        bars.append({"session": s, "open": px, "high": px, "low": px, "close": px})
        if s in skip:
            continue
        years = max((date.fromisoformat(EXPIRY) - date.fromisoformat(s)).days, 0.25) / 365
        chains[s] = {EXPIRY: market_rows(px, years, 0.18, step=1.0, width=40.0)}
    return history.DailyChainHistory("GLD", prior + bars, lambda s: chains.get(s, {}))


def test_the_tick_is_the_last_minute_before_the_close():
    assert history.DailyChainHistory.tick("2026-03-02") == 959
    assert history.DailyChainHistory.tick("2026-11-27") == 779  # the day after Thanksgiving closes at 13:00
    h = eod_history(sessions(3), skip=(sessions(3)[1],))
    assert h.minutes(sessions(3)[0]) == [959] and h.minutes(sessions(3)[1]) == []


def test_an_entry_the_source_cannot_price_is_counted_not_moved():
    days = sessions()
    # One session the source holds nothing for: no data, which is not the same as an unpriceable entry.
    book = driver.run({"gld": gld()}, eod_history(days, skip=(days[3],)), days, events=CALENDAR, vix_daily={})
    assert book.trades == []
    assert book.why["gld-call-spread-20d"] == {"needs_intraday": len(days) - 1, "no_data": 1}


def test_a_close_entry_is_held_across_sessions_and_exits_on_its_expiry_day():
    days = sessions()
    # In the money by its expiry day, so the close prices (an unpriced close settles instead: an
    # end-of-day source has no later minute to retry in).
    h = eod_history(days, moves={EXPIRY: 320.0})
    book = driver.run({"gld": gld("15:59", 1)}, h, days, events=CALENDAR, vix_daily={})
    assert book.why["gld-call-spread-20d"]["entered"] == 1 and not book.open
    (trade,) = book.trades
    assert trade["session"] == days[0] and trade["expiry"] == EXPIRY
    assert (trade["exit_kind"], trade["exit_session"], trade["exit_minute"]) == ("time", EXPIRY, 959)


def test_a_holding_period_closes_at_its_nth_sessions_tick_unless_the_expiry_comes_first():
    days = sessions()
    h = eod_history(days, moves={d: 320.0 for d in days[1:]})
    book = driver.run(
        {"gld": gld("15:59", 1, exit_rules={"hold_sessions": 3})}, h, days, events=CALENDAR, vix_daily={}
    )
    first = book.trades[0]
    assert first["session"] == days[0]
    assert (first["exit_kind"], first["exit_session"], first["exit_minute"]) == ("hold", days[3], 959)
    # Thirty sessions never come before an expiry 14 sessions out: it settles as it always has.
    far = driver.run(
        {"gld": gld("15:59", 1, exit_rules={"hold_sessions": 30})}, eod_history(days), days, events=CALENDAR,
        vix_daily={},
    )  # fmt: skip
    assert (far.trades[0]["exit_kind"], far.trades[0]["exit_session"]) == ("settlement", EXPIRY)


def test_an_expiry_the_source_skipped_settles_at_that_days_close():
    days = sessions()
    # The run's sessions skip the expiry day itself (its bar is held, its chain is not): the position
    # settles at that day's close on the next session the run reads.
    run_days = [d for d in days if d != EXPIRY]
    book = driver.run(
        {"gld": gld("15:59", 1, exit_rules={})}, eod_history(days, skip=(EXPIRY,)), run_days, events=CALENDAR,
        vix_daily={},
    )  # fmt: skip
    (trade,) = book.trades
    assert (trade["exit_kind"], trade["exit_session"]) == ("settlement", EXPIRY)


def test_a_developing_daily_trigger_reads_the_sessions_own_high_and_low():
    """On end-of-day chains today's forming bar is the session's daily bar: its high and low, not only its
    open and close. IBS 0.33 here; a bar built from the open and close alone would read 1.0."""
    days = sessions(6)
    rows = [
        {"session": s, "open": 300.0, "high": 301.0, "low": 297.0, "close": 300.0}  # IBS 0.75
        for s in days[:-1]
    ]
    rows.append({"session": days[-1], "open": 299.0, "high": 304.0, "low": 298.0, "close": 300.0})
    earlier = [START - timedelta(days=k) for k in range(10, 0, -1)]
    prior = [
        {"session": d.isoformat(), "open": 300.0, "high": 301.0, "low": 297.0, "close": 300.0}
        for d in earlier
        if cal.is_trading_day(d)
    ]
    expiry = "2026-03-27"  # a Friday 18 days after the last session, where the arm's ~20-day rule lands
    years = lambda s: max((date.fromisoformat(expiry) - date.fromisoformat(s)).days, 0.25) / 365  # noqa: E731
    chains = {
        r["session"]: {expiry: market_rows(r["close"], years(r["session"]), 0.18, step=1.0, width=40.0)}
        for r in rows
    }
    h = history.DailyChainHistory("GLD", prior + rows, lambda s: chains.get(s, {}))
    arm = gld("15:59", 1)
    arm["entry"] = {
        "kind": "trigger",
        "trigger": {
            "signal": {"kind": "cross", "a": {"name": "ibs"}, "b": 0.5, "direction": "below", "seed": True},
            "window": {"open": "15:50", "close": "16:00"},
            "within": None,
            "daily": True,
            "developing": True,
        },
    }
    assert not arms.validate(arm), arms.validate(arm)
    book = driver.run({"gld": arm}, h, days, events=CALENDAR, vix_daily={})
    assert [t["session"] for t in book.trades] + [p.entry.session for p in book.open] == [days[-1]]


def test_only_a_source_standing_at_the_close_hands_on_the_sessions_range():
    """A source read through the day must never give a mid-session tick the day's whole high and low:
    that would read bars not yet made."""
    days = sessions(3)
    h = eod_history(days)
    book = driver.Book()
    arm = gld("15:59", 1)
    snap = driver.snapshot_at([arm], h, days[-1], 959, book)
    assert snap.day_range == (300.0, 300.0)
    h.close_only = False  # the same bars, read as a source that stands mid-session
    assert driver.snapshot_at([arm], h, days[-1], 959, book).day_range is None
