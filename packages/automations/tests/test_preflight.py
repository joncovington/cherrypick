"""The pre-flight (#1703): before a replay, sampled sessions read for whether the store can price the
automation, and a check that fails on most of them refuses. Synthetic end-of-day chains, weekly
expiries on Fridays."""

from __future__ import annotations

import copy
from datetime import date, timedelta

from cherrypick.core import calendar as cal
from market import CALENDAR
from market import rows as market_rows

from cherrypick.automations import arms, entries, history, preflight

START = date(2026, 3, 2)  # a Monday


def sessions(n=30):
    out, d = [], START
    while len(out) < n:
        if cal.is_trading_day(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def fridays(after: date, days: int = 70) -> list[str]:
    """The trading Fridays from `after` (its own included) through `days` on."""
    out = (after + timedelta(days=k) for k in range(days))
    return [d.isoformat() for d in out if d.weekday() == 4 and cal.is_trading_day(d)]


def eod(days, *, spot=300.0, moves=None, unlisted=(), width=40.0):
    """End-of-day chains on every session, each listing the Fridays of the next ten weeks (less
    `unlisted`), strikes `width` either side of the day's spot."""
    prior = [
        {"session": d.isoformat(), "open": spot, "high": spot, "low": spot, "close": spot}
        for d in (START - timedelta(days=k) for k in range(10, 0, -1))
        if cal.is_trading_day(d)
    ]
    bars, chains = [], {}
    for s in days:
        px = (moves or {}).get(s, spot)
        bars.append({"session": s, "open": px, "high": px, "low": px, "close": px})
        day = date.fromisoformat(s)
        chains[s] = {
            e: market_rows(
                px, max((date.fromisoformat(e) - day).days, 0.25) / 365, 0.18, step=1.0, width=width
            )
            for e in fridays(day)
            if e not in unlisted
        }
    return history.DailyChainHistory("GLD", prior + bars, lambda s: chains.get(s, {}))


def arm(**over):
    """The GLD call spread at the close, its expiry wide enough that every sampled session resolves one
    (Good Friday leaves a week without a Friday expiry)."""
    a = copy.deepcopy(arms.load_arms()["gld-call-spread-20d"])
    a.update({"gates": [], "entry": {"kind": "time", "at": "15:59", "window": 1}})
    a["expiry"] = {"kind": "calendar", "days": 20, "tolerance": 5}
    a.update(over)
    return a


def run(a, h, days):
    return preflight.check(a, h, days, events=CALENDAR, vix_daily={})


def test_the_sample_takes_each_traded_weekday_spread_through_the_window_and_no_half_day():
    days = sessions(60)
    got = preflight.sample(days, [0, 4], per=3)
    assert {date.fromisoformat(d).weekday() for d in got} == {0, 4}
    assert len(got) == 6 and got == sorted(got)
    mondays = [d for d in days if date.fromisoformat(d).weekday() == 0]
    assert mondays[0] in got and mondays[-1] in got  # spread to both ends
    half = "2026-11-27"  # the day after Thanksgiving closes at 13:00
    assert preflight.sample([half], [4]) == []


def test_an_automation_the_store_can_price_passes_every_check():
    days = sessions()
    r = run(arm(), eod(days), days)
    assert r["refuse"] == []
    for c in ("data", "expiry", "strikes", "price", "size"):
        assert r["checks"][c]["failed"] == 0 and r["checks"][c]["passed"] == len(r["sessions"]), c
    # The close before expiry is read where the expiry falls inside the window, and passes there.
    assert r["checks"]["close"]["passed"] > 0 and r["checks"]["close"]["failed"] == 0
    assert preflight.words(r) == []


def test_a_calendar_day_expiry_with_no_tolerance_refuses_on_the_weekdays_it_never_resolves():
    days = sessions()
    # 20 calendar days on with no tolerance lands on a Friday only from a Monday.
    r = run(arm(expiry={"kind": "calendar", "days": 18, "tolerance": 0}), eod(days), days)
    exp = r["checks"]["expiry"]
    assert exp["failed"] > exp["passed"] > 0
    assert exp["reasons"] == {"no_expiry": exp["failed"]}
    assert "expiry" in r["refuse"]
    assert any("expiry failed" in line for line in preflight.words(r))


def test_strikes_not_listed_and_a_size_of_none_each_refuse():
    days = sessions()
    a = arm()
    a["legs"][1]["strike"]["round"] = "exact"  # the short call 15 points up, only where it is listed
    narrow = run(a, eod(days, width=5.0), days)
    assert narrow["refuse"] == ["strikes"]
    assert set(narrow["checks"]["strikes"]["reasons"]) == {"strike:short_call"}
    tiny = run(arm(size={"max_risk": 1, "minimum": 0}), eod(days), days)
    assert tiny["refuse"] == ["size"]
    assert tiny["checks"]["close"]["read"] == 0, "nothing after a failed check is read"


def test_a_percent_of_the_group_allocation_is_sized_from_the_whole_allocation():
    days = sessions()
    budget = {"group": "g", "members": ["x"], "allocation": 1.0, "group_allocation": 1e6}
    sized = run(arm(size={"group_allocation_pct": 50}, budget=budget), eod(days), days)
    assert "size" not in sized["refuse"]


def test_a_close_before_expiry_the_store_cannot_price_refuses():
    days = sessions()
    # Every Friday's chain is centred far from the strikes the legs took: none is held at the close.
    # Only an entry on a Friday itself places its legs in that day's band.
    moved = {d: 600.0 for d in days if date.fromisoformat(d).weekday() == 4}
    r = run(arm(), eod(days, moves=moved), days)
    assert r["checks"]["close"]["failed"] > r["checks"]["close"]["passed"]
    assert r["checks"]["close"]["reasons"] == {"not_in_band": r["checks"]["close"]["failed"]}
    assert "close" in r["refuse"]


def test_a_failure_on_a_minority_of_sessions_is_reported_but_does_not_refuse():
    days = sessions()
    # One Friday unlisted: the few sessions whose expiry it was fail, the rest resolve.
    third = fridays(START)[3]
    r = run(arm(), eod(days, unlisted=(third,)), days)
    exp = r["checks"]["expiry"]
    assert 0 < exp["failed"] and exp["fail_share"] <= 1 - entries.ENTRY_FLOOR
    assert "expiry" not in r["refuse"]


def test_the_refusal_bar_is_the_entry_floor(monkeypatch):
    days = sessions()
    third = fridays(START)[3]
    h = eod(days, unlisted=(third,))
    a = arm()
    share = run(a, h, days)["checks"]["expiry"]["fail_share"]
    # Raise the floor until the rest left over is under the failing share: the same reading refuses.
    monkeypatch.setattr(entries, "ENTRY_FLOOR", 1 - share / 2)
    assert "expiry" in run(a, h, days)["refuse"]
