"""A group's limits on what its members hold together (#1732): the most entries in a session, the most
positions open at once, and an exclusion of a second position on the same symbol leaning the same way.
Each is shown refusing and passing, read from the session its dated row starts, and the paper ledger and
the driver's book give the engine the same reading of a held position."""

from __future__ import annotations

import copy
import sqlite3
from datetime import date

import pytest
from market import spx_snapshot

from cherrypick.automations import arms, db, driver, engine, feed, groupread, paper, pricing
from cherrypick.automations import config as config_mod
from cherrypick.automations.model import Leg, OpenPosition

A = arms.load_arms()
MON = "2026-11-16"
FLY = "iron-fly-1000"
COPY = "iron-fly-copy"


def group(**limits) -> dict:
    """Two copies of the iron fly in one group with `limits`, loaded as the loop loads them."""
    copy_arm = {**copy.deepcopy(A[FLY]), "name": COPY}
    loaded = config_mod.load_arms(
        {
            "automations": {FLY: {}, COPY: copy_arm},
            "groups": {"default": {"enabled": True, **limits}},
        }
    )
    return {n: loaded[n] for n in (FLY, COPY)}


def held(arm: str, *, symbol="SPX", lean="neutral", expiry=MON) -> OpenPosition:
    return OpenPosition(arm, "2026-11-13", expiry, 100.0, symbol, lean)


# --- which way a structure leans ---------------------------------------------------------------------
@pytest.mark.parametrize(
    "legs, lean",
    [
        ([("C", -1, 6050), ("C", 1, 6060)], "bearish"),  # a short call spread
        ([("P", -1, 5950), ("P", 1, 5940)], "bullish"),  # a short put spread
        ([("C", 1, 6000)], "bullish"),
        ([("P", 1, 6000)], "bearish"),
        ([("P", 1, 5940), ("P", -1, 5950), ("C", -1, 6050), ("C", 1, 6060)], "neutral"),  # even wings
        ([("C", 1, 5500), ("C", -1, 6100)], "bullish"),  # a poor man's covered call
        ([("C", -1, 6000), ("C", 1, 6000)], "neutral"),  # a calendar, its far leg at intrinsic
        ([], "neutral"),
    ],
)
def test_a_structure_leans_by_its_payoff_below_its_strikes_against_above_them(legs, lean):
    assert pricing.direction([Leg("x", r, s, k) for r, s, k in legs]) == lean


# --- the counts --------------------------------------------------------------------------------------
def test_a_groups_entries_in_a_session_stop_at_its_per_day():
    out = {d.arm: d for d in paper.decide_all(group(per_day=1), spx_snapshot())}
    assert out[FLY].enter and out[COPY].reason == "group_per_day"
    # Without the limit both enter: the copy's entry is what bound the other.
    assert all(d.enter for d in paper.decide_all(group(), spx_snapshot()))
    # An entry by an automation outside the group is not the group's.
    snap = spx_snapshot(entries={"someone-else": [MON]})
    assert all(d.enter for d in paper.decide_all({FLY: group(per_day=1)[FLY]}, snap))


def test_a_groups_open_positions_stop_at_its_max_open():
    arm = group(max_open=2)[FLY]
    two = [held(COPY, expiry="2026-11-20"), held(FLY, expiry="2026-11-20", lean="bullish")]
    arm = {**arm, "limits": {**arm["limits"], "max_open": 5}}  # its own limit leaves room
    d = engine.decide(arm, spx_snapshot(open_positions=two))
    assert not d.enter and d.reason == "group_max_open" and d.checks[-1][2] == 2
    theirs = [held("someone-else", expiry="2026-11-20"), held(COPY, expiry="2026-11-20")]
    assert engine.decide(arm, spx_snapshot(open_positions=theirs)).enter


# --- the exclusion -----------------------------------------------------------------------------------
def test_a_member_skips_an_entry_leaning_the_way_one_the_group_holds_on_its_symbol():
    arm = group(exclude="same_side")[FLY]  # the iron fly is neutral
    d = engine.decide(arm, spx_snapshot(open_positions=[held(COPY, expiry="2026-11-20")]))
    assert not d.enter and d.reason == "group_same_side" and d.checks[-1][2] == "neutral"
    for other in (
        held(COPY, lean="bullish"),  # the other way
        held(COPY, symbol="XSP"),  # another symbol
        held("someone-else"),  # outside the group
        held(COPY, symbol="", lean=""),  # recorded before either was kept
    ):
        assert engine.decide(arm, spx_snapshot(open_positions=[other])).enter, other


def test_the_expiry_form_skips_only_on_the_same_expiry():
    arm = group(exclude="same_side_expiry")[FLY]
    assert engine.decide(arm, spx_snapshot(open_positions=[held(COPY, expiry="2026-11-20")])).enter
    d = engine.decide(arm, spx_snapshot(open_positions=[held(COPY, expiry=MON)]))
    assert d.reason == "group_same_side"


# --- a running group's limits start at a session -----------------------------------------------------
def test_a_dated_limit_leaves_the_sessions_before_it_as_they_were():
    loaded = config_mod.load_arms(
        {
            "automations": {FLY: {}},
            "groups": {
                "default": {"enabled": True, "budget_changes": [{"from": "2026-11-23", "per_day": 1}]}
            },
        }
    )
    arm = loaded[FLY]
    arm = {**arm, "limits": {**arm["limits"], "per_day": 5}}
    before = spx_snapshot(entries={FLY: [MON]})
    plain = {**arm}
    plain.pop("group_limits")
    assert engine.decide(arm, before).checks == engine.decide(plain, before).checks
    assert engine.decide(arm, before).enter
    after = spx_snapshot(session="2026-11-23", expiries={"2026-11-23": 6.0 / (24 * 365)})
    after.entries = {FLY: ["2026-11-23"]}
    assert engine.decide(arm, after).reason == "group_per_day"


@pytest.mark.parametrize(
    "spec, match",
    [
        ({"per_day": 0}, r"per_day: a whole number"),
        ({"max_open": 1.5}, r"max_open: a whole number"),
        ({"max_open": True}, r"max_open: a whole number"),
        ({"exclude": "same_symbol"}, r"exclude: one of same_side, same_side_expiry"),
        ({"budget_changes": [{"from": "2026-12-01", "per_day": -1}]}, r"budget_changes\[0\].per_day"),
    ],
)
def test_a_malformed_group_limit_is_refused(spec, match):
    with pytest.raises(ValueError, match=match):
        config_mod.load_arms({"automations": {FLY: {}}, "groups": {"default": {"enabled": True, **spec}}})


def test_a_group_without_limits_carries_none():
    assert "group_limits" not in group(max_risk=5000)[FLY]


# --- the paper ledger and the driver read a held position alike --------------------------------------
def test_the_ledger_and_the_book_give_a_held_position_the_same_symbol_and_lean():
    arm = A[FLY]
    entry = engine.decide(arm, spx_snapshot()).entry
    book = driver.Book()
    book.open.append(engine.Position(entry, arm))
    (from_book,) = book.open_positions()
    assert (from_book.symbol, from_book.direction) == ("SPX", "neutral")

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(db._SCHEMA)
    conn.execute(
        "INSERT INTO automations_positions (position_id, arm, symbol, entry_session, expiration, entry_value,"
        " entry_json, status, capital) VALUES ('p1', ?, 'SPX', ?, '2026-11-20', 0, '{}', 'open', 0)",
        (FLY, MON),
    )
    for leg in entry.legs:
        conn.execute(
            "INSERT INTO automations_legs (position_id, leg_role, right, side, strike, status)"
            " VALUES ('p1', ?, ?, ?, ?, 'open')",
            (leg.name, leg.right, leg.side * entry.quantity, leg.strike),
        )
    (from_ledger,) = feed.open_positions(conn, date(2026, 11, 16))
    assert (from_ledger.symbol, from_ledger.direction) == (from_book.symbol, from_book.direction)


def test_a_paper_tick_records_its_own_entry_for_the_arms_after_it():
    out = {d.arm: d for d in paper.decide_all(group(exclude="same_side"), spx_snapshot())}
    assert out[FLY].enter and out[COPY].reason == "group_same_side"


# --- the group's read --------------------------------------------------------------------------------
def test_the_groups_read_counts_each_rule_that_refused():
    loaded = group(per_day=1, max_open=2, exclude="same_side")
    switches = config_mod.groups({"groups": {"default": {"enabled": True, "per_day": 1}}})
    register = [
        {"arm": FLY, "entry_session": s, "outcome": "missed", "refusal": why, "detail": None}
        for s, why in (
            ("2026-11-16", "group_per_day"),
            ("2026-11-17", "group_max_open"),
            ("2026-11-18", "group_same_side"),
            ("2026-11-19", "group_same_side"),
        )
    ]
    (g,) = [g for g in groupread.read(loaded, switches, [], register)["groups"] if g["name"] == "default"]
    assert {k: g["refused"][k] for k in ("per_day", "max_open", "same_side")} == {
        "per_day": 1,
        "max_open": 1,
        "same_side": 2,
    }


# --- the Groups page's check -------------------------------------------------------------------------
def test_a_limit_set_on_a_group_that_has_run_starts_at_the_next_session():
    from cherrypick.automations import groupedit

    sat, monday = date(2026, 11, 21), "2026-11-23"
    ran = {"enabled": True, "start": "2026-11-16", "allocation": 10000}
    r = groupedit.check({"groups": {"default": ran}}, {"groups": {"default": {**ran, "max_open": 3}}}, sat)
    assert r["problems"] == []
    assert "max_open" not in r["block"]["default"]
    assert r["block"]["default"]["budget_changes"] == [{"from": monday, "allocation": 10000.0, "max_open": 3}]
    # A group that has not run takes it as given.
    new = {"enabled": False}
    r = groupedit.check({"groups": {"default": new}}, {"groups": {"default": {**new, "max_open": 3}}}, sat)
    assert r["block"]["default"]["max_open"] == 3 and "budget_changes" not in r["block"]["default"]


def test_the_page_saving_the_view_as_it_stands_keeps_a_groups_limits():
    from cherrypick.automations import groupedit

    sat = date(2026, 11, 21)
    ran = {"enabled": True, "start": "2026-11-16", "max_open": 3, "exclude": "same_side"}
    (g,) = groupedit.view({"groups": {"default": ran}}, sat)["groups"]
    assert (g["max_open"], g["exclude"]) == (3, "same_side")
    keys = ("enabled", "start", "allocation", "max_risk", "shares", "per_day", "max_open", "exclude")
    sent = {k: g[k] for k in keys if k in g}
    r = groupedit.check({"groups": {"default": ran}}, {"groups": {"default": sent}}, sat)
    assert r["problems"] == [] and r["block"]["default"] == ran


# --- a structure that leans ------------------------------------------------------------------------
def put_half(name: str) -> dict:
    """The iron fly's put side alone: a short put spread, bullish."""
    a = copy.deepcopy(A[FLY])
    a["name"], a["legs"] = name, [g for g in a["legs"] if g["right"] == "P"]
    return a


def test_a_bullish_entry_leans_alike_on_the_tick_in_the_book_and_in_the_ledger():
    entry = engine.decide(put_half("puts"), spx_snapshot()).entry
    assert engine.held(entry, "SPX").direction == "bullish"
    book = driver.Book()
    book.open.append(engine.Position(entry, put_half("puts")))
    assert book.open_positions()[0].direction == "bullish"
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(db._SCHEMA)
    conn.execute(
        "INSERT INTO automations_positions (position_id, arm, symbol, entry_session, expiration, entry_value,"
        " entry_json, status, capital) VALUES ('p1', 'puts', 'SPX', ?, '2026-11-20', 0, '{}', 'open', 0)",
        (MON,),
    )
    for leg in entry.legs:
        conn.execute(
            "INSERT INTO automations_legs (position_id, leg_role, right, side, strike, status)"
            " VALUES ('p1', ?, ?, ?, ?, 'open')",
            (leg.name, leg.right, leg.side * entry.quantity, leg.strike),
        )
    (row,) = feed.open_positions(conn, date(2026, 11, 16))
    assert (row.symbol, row.direction) == ("SPX", "bullish")


def test_on_one_tick_the_exclusion_parts_the_ways_a_group_leans():
    loaded = config_mod.load_arms(
        {
            "automations": {FLY: {}, "puts": put_half("puts"), "puts-again": put_half("puts-again")},
            "groups": {"default": {"enabled": True, "exclude": "same_side"}},
        }
    )
    mine = {n: loaded[n] for n in (FLY, "puts", "puts-again")}
    out = {d.arm: d for d in paper.decide_all(mine, spx_snapshot())}
    # The fly is neutral, the first put spread bullish: both enter; the second put spread leans the
    # first's way and is skipped.
    assert out[FLY].enter and out["puts"].enter
    assert out["puts-again"].reason == "group_same_side" and out["puts-again"].checks[-1][2] == "bullish"
    assert ("group_same_side", True, "bullish") in out["puts"].checks


def test_a_groups_per_day_counts_only_this_sessions_entries():
    arm = group(per_day=1)[FLY]
    assert engine.decide(arm, spx_snapshot(entries={COPY: ["2026-11-13"]})).enter


def test_each_group_refusal_is_worded_and_counted_as_a_limit():
    from cherrypick.automations import day, entries

    for reason in groupread.REFUSALS:
        assert reason in day.REASON_WORDS and reason in (entries.LIMITS | entries.SIZE), reason


def test_a_ledger_position_without_legs_matches_nothing_and_symbols_compare_in_one_case():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(db._SCHEMA)
    conn.execute(
        "INSERT INTO automations_positions (position_id, arm, symbol, entry_session, expiration, entry_value,"
        " entry_json, status, capital) VALUES ('p1', ?, 'spx', ?, '2026-11-20', 0, '{}', 'open', 0)",
        (COPY, MON),
    )
    (row,) = feed.open_positions(conn, date(2026, 11, 16))
    assert (row.symbol, row.direction) == ("SPX", "")
    assert engine.decide(group(exclude="same_side")[FLY], spx_snapshot(open_positions=[row])).enter
    entry = engine.decide(A[FLY], spx_snapshot()).entry
    assert engine.held(entry, "spx").symbol == "SPX"
