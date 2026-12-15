"""The `weekly` expiry rule (#1896): item 57's cycle, the non-monthly weekly sold seven days out. It
names the cycle's expiry on its entry session and nothing on any other, and an automation with it is
not due off its cycle. Invented quotes only; nothing from weeklyput is imported."""

from __future__ import annotations

import copy
from datetime import date

import pytest
from market import spx_snapshot

from cherrypick.automations import arms, engine, entries, feed, stream_request, weekly

WEEK = 7 / 365.0
LISTED = ("2026-11-13", "2026-11-17", "2026-11-20", "2026-11-27", "2026-04-02", "2026-04-10", "2026-12-24")

PUT = {
    "name": "weekly-put-spy",
    "symbol": "SPY",
    "enabled": True,
    "expiry": {"kind": "weekly", "days": 7},
    "entry": {"kind": "time", "at": "15:45", "window": 11},
    "weekdays": [0, 1, 2, 3, 4],
    "legs": [
        {
            "name": "short_put",
            "action": "STO",
            "qty": 1,
            "side": "put",
            "strike": {"rule": "delta", "target": 0.10, "match": "nearest"},
        }
    ],
    "exit": {},
    "size": {"contracts": 1},
    "limits": {"max_open": 2, "per_day": 1},
}


def _named(session: str, listed: list[str]) -> str | None:
    snap = spx_snapshot(
        session=session, minute=945, symbol="SPY", spot=600.0, expiries=dict.fromkeys(listed, WEEK)
    )
    return engine.resolve_expiry(PUT, snap)


@pytest.mark.parametrize(
    ("session", "expected"),
    [
        ("2026-11-06", "2026-11-13"),
        ("2026-11-13", None),  # 2026-11-20 is a monthly: never sold
        ("2026-11-20", "2026-11-27"),
        ("2026-03-26", "2026-04-02"),  # Good Friday 2026-04-03: that week expires Thursday
        ("2026-04-06", "2026-04-10"),  # 04-10 less seven days is the holiday: entered the Monday after
        ("2026-11-10", None),  # not an entry session
        ("2026-12-17", None),  # 12-24's trade would be open with December's monthly trade
    ],
)
def test_the_rule_names_the_cycle_entered_that_session(session, expected):
    listed = [e for e in LISTED if e > session]
    assert _named(session, listed) == expected
    assert weekly.cycle_entering(date.fromisoformat(session), 7) == (
        None if expected is None else date.fromisoformat(expected)
    )


def test_a_cycle_whose_expiry_is_not_listed_names_nothing():
    assert _named("2026-11-06", ["2026-11-12", "2026-11-14", "2026-11-20"]) is None


def test_validation_takes_whole_days_and_no_other_key():
    assert arms._expiry_problems("x.expiry", {"kind": "weekly", "days": 7}) == []
    assert arms._expiry_problems("x.expiry", {"kind": "weekly", "days": 7, "monthly": True}) == [
        "x.expiry: unknown key 'monthly'"
    ]
    assert "x.expiry.days: a whole number of days, 0 or more" in arms._expiry_problems(
        "x.expiry", {"kind": "weekly", "days": 7.5}
    )
    assert "x.expiry: missing 'days'" in arms._expiry_problems("x.expiry", {"kind": "weekly"})
    assert arms.validate(copy.deepcopy(PUT)) == []


def test_off_its_cycle_the_automation_is_not_due():
    off, on = date(2026, 11, 10), date(2026, 11, 6)
    automations = {PUT["name"]: copy.deepcopy(PUT)}
    assert stream_request.active_arms(automations, off) == {}
    assert list(stream_request.active_arms(automations, on)) == [PUT["name"]]
    snap = spx_snapshot(session=off.isoformat(), minute=945, symbol="SPY", spot=600.0,
                        expiries={"2026-11-13": WEEK})  # fmt: skip
    d = engine.decide(PUT, snap)
    assert d.reason == "off_cycle" and not d.enter
    assert entries.by_rule("off_cycle") and entries.step("off_cycle") == "trigger"


def test_the_stream_request_asks_for_the_cycles_expiry_and_nothing_off_cycle():
    assert feed.expiries_for(PUT, date(2026, 11, 6), []) == ["2026-11-13"]
    assert feed.expiries_for(PUT, date(2026, 11, 6), ["2026-11-12", "2026-11-13"]) == ["2026-11-13"]
    assert feed.expiries_for(PUT, date(2026, 11, 10), []) == []
