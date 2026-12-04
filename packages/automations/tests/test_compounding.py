"""A percent-of-allocation size that compounds: the allocation plus the net of the trades closed so far,
for one automation (its own `compound`) or for a whole group (the group's), through sizing, the engine,
the group's budget and the driver's book."""

from __future__ import annotations

import copy

import pytest
from market import spx_snapshot

from cherrypick.automations import arms, db, driver, engine, sizing
from cherrypick.automations import config as config_mod

A = arms.load_arms()
PCT = {"allocation_pct": 10, "allocation": 50000}  # $5,000 a trade; $4 a share at risk is $400 a contract


def fly(size, **changes):
    a = copy.deepcopy(A["iron-fly-1000"])
    a["size"] = size
    a.update(changes)
    return a


def ten_contracts() -> tuple[float, float]:
    """A contract's risk, and an allocation whose 10% holds ten contracts' risk and a dollar over."""
    per = engine.decide(A["iron-fly-1000"], spx_snapshot()).entry.max_loss * 100
    return per, per * 10 / 0.10 + 1


def groups(spec):
    return config_mod.load_arms({"groups": {"default": {"enabled": True, **spec}}})


# --- the rule ---------------------------------------------------------------------------------------
def test_the_allocation_grows_and_shrinks_by_what_has_closed():
    assert sizing.base(PCT, 4.0) == 12
    assert sizing.base(PCT, 4.0, gained=2000.0) == 13  # $5,200
    assert sizing.base(PCT, 4.0, gained=-10000.0) == 10  # $4,000
    # It never goes below nothing, and a minimum does not lift a ruined allocation back to a trade.
    assert sizing.base({**PCT, "minimum": 1}, 4.0, gained=-60000.0) == 0
    # The dollar cap still caps the compounded budget.
    assert sizing.base({**PCT, "max_dollars": 5000}, 4.0, gained=20000.0) == 12


@pytest.mark.parametrize(
    ("rule", "budget", "kind"),
    [
        ({"allocation_pct": 5}, {}, None),
        ({"allocation_pct": 5}, {"compound": True}, "group"),
        ({"allocation_pct": 5, "allocation": 9000}, {"compound": True}, None),  # its own allocation
        ({"allocation_pct": 5, "compound": True}, {}, "arm"),
        ({"allocation_pct": 5, "compound": True}, {"compound": True}, "arm"),  # its own results
        ({"allocation_pct": 5, "compound": False}, {"compound": True}, None),  # opted out of the group
        ({"contracts": 1}, {"compound": True}, None),  # only a percent size compounds
        ({"max_risk": 500}, {"compound": True}, None),
    ],
)
def test_the_rules_own_compound_wins_and_absent_follows_the_group(rule, budget, kind):
    assert sizing.compounding(rule, budget) == kind


def test_a_group_reads_every_members_closed_net_by_its_share():
    budget = {"members": ["a", "b", "c"], "share": 0.25, "compound": True}
    by_arm = {"a": [100.0, -40.0], "b": [500.0], "outsider": [9999.0]}
    group, own = {"allocation_pct": 5}, {"allocation_pct": 5, "compound": True}
    fixed = {"allocation_pct": 5, "compound": False}
    assert sizing.reads("a", group, budget) == ["a", "b", "c"]
    assert sizing.gain("a", group, budget, by_arm) == pytest.approx(0.25 * 560.0)
    assert sizing.reads("a", own, budget) == ["a"] and sizing.gain("a", own, budget, by_arm) == 60.0
    assert sizing.reads("a", fixed, budget) == [] and sizing.gain("a", fixed, budget, by_arm) == 0.0


@pytest.mark.parametrize("compound", ["yes", 1, None])
def test_a_size_compound_is_true_or_false(compound):
    assert any("compound: true or false" in p for p in sizing.problems("s", {**PCT, "compound": compound}))


def test_only_a_percent_size_takes_compound():
    assert sizing.problems("s", {"contracts": 1, "compound": True}) == [
        "s: unknown key 'compound' for contracts"
    ]
    assert sizing.problems("s", {**PCT, "compound": True}) == []
    assert arms.validate(fly({**PCT, "compound": True})) == []


# --- through the engine -----------------------------------------------------------------------------
def test_the_engine_sizes_an_arm_on_its_own_results_when_it_compounds():
    per, alloc = ten_contracts()
    arm = fly({"allocation_pct": 10, "allocation": alloc, "compound": True})
    snap = spx_snapshot()
    assert engine.decide(arm, snap).entry.quantity == 10
    snap.results = {"iron-fly-1000": [per * 10]}  # one trade's worth of allocation made: now 11 fit
    d = engine.decide(arm, snap)
    assert d.entry.quantity == 11, d.checks
    assert ("size", True, {"base": 11, "compounded": round(per * 10, 2), "count": 11}) in d.checks
    snap.results = {"iron-condor-1345": [per * 10]}  # another arm's wins are not this one's
    assert engine.decide(arm, snap).entry.quantity == 10
    fixed = fly({"allocation_pct": 10, "allocation": alloc})
    snap.results = {"iron-fly-1000": [per * 10]}
    assert engine.decide(fixed, snap).entry.quantity == 10  # without compound it never moves


def test_a_group_that_compounds_sizes_every_member_on_the_groups_results():
    per, alloc = ten_contracts()
    loaded = groups({"allocation": alloc, "shares": {"iron-fly-1000": 50}, "compound": True})
    arm = {**loaded["iron-fly-1000"], "size": {"allocation_pct": 10}}
    snap = spx_snapshot()
    assert engine.decide(arm, snap).entry.quantity == 5  # half the allocation
    # Every member's win is the group's: 20 contracts' risk made, this arm reads half of the sum, so
    # 10% of half of (the allocation, 100 contracts' risk, plus 20) is six contracts.
    snap.results = {"iron-condor-1345": [per * 10], "iron-fly-1000": [per * 10]}
    assert engine.decide(arm, snap).entry.quantity == 6
    snap.results = {"iron-condor-1345": [per * 40]}  # only another member's win still counts: 50 + 20
    assert engine.decide(arm, snap).entry.quantity == 7
    optout = {**arm, "size": {"allocation_pct": 10, "compound": False}}
    assert engine.decide(optout, snap).entry.quantity == 5


# --- the group's budget -----------------------------------------------------------------------------
def test_a_compounding_group_hands_its_members_the_share_and_the_switch():
    loaded = groups({"allocation": 100000, "shares": {"iron-fly-1000": 25}, "compound": True})
    assert loaded["iron-fly-1000"]["budget"]["share"] == 0.25
    assert loaded["iron-fly-1000"]["budget"]["compound"] is True
    assert loaded["iron-condor-1345"]["budget"]["share"] == 1.0  # no share: the whole group's figure
    # A group that does not compound hands over what it always did.
    plain = groups({"allocation": 100000, "compound": False})
    assert (
        "compound" not in plain["iron-fly-1000"]["budget"] and "share" not in plain["iron-fly-1000"]["budget"]
    )


@pytest.mark.parametrize(
    ("spec", "match"),
    [
        ({"allocation": 1000, "compound": "yes"}, "compound: true or false"),
        ({"max_risk": 1000, "compound": True}, "without an allocation"),
        ({"compound": True}, "without an allocation"),
    ],
)
def test_a_malformed_group_compound_is_refused(spec, match):
    with pytest.raises(ValueError, match=match):
        groups(spec)


def test_a_compound_switch_is_dated_with_the_budget_it_belongs_to():
    row = config_mod.groups(
        {
            "groups": {
                "default": {
                    "enabled": True,
                    "allocation": 1000,
                    "budget_changes": [{"from": "2026-12-01", "allocation": 1000, "compound": True}],
                }
            }
        },
    )["default"]
    assert config_mod.budget_at(row, "2026-11-30") == {"allocation": 1000.0}
    assert config_mod.budget_at(row, "2026-12-01") == {"allocation": 1000.0, "compound": True}


# --- the driver's book ------------------------------------------------------------------------------
def test_the_driver_builds_results_for_a_compounding_arm_and_a_compounding_groups_members():
    book = driver.Book(
        trades=[
            {"arm": "a", "net": {"verdict": 10.0}},
            {"arm": "b", "net": {"verdict": 20.0}},
            {"arm": "c", "net": {"verdict": 30.0}},
        ]
    )
    own = {"name": "a", "size": {"allocation_pct": 5, "compound": True}}
    member = {"name": "b", "size": {"allocation_pct": 5}, "budget": {"compound": True, "members": ["b", "c"]}}
    plain = {"name": "c", "size": {"allocation_pct": 5}}
    assert driver.results_for([own], book) == {"a": [10.0]}
    assert driver.results_for([member], book) == {"b": [20.0], "c": [30.0]}  # the whole group's
    assert driver.results_for([plain], book) == {}


# --- paper and the backtest size alike --------------------------------------------------------------
MON = "2026-11-16"
COMPOUNDING = {"size": {"allocation_pct": 10, "allocation": 5000, "compound": True}}


def a_closed_trade(conn, net, arm="iron-fly-1000"):
    conn.execute(
        "INSERT INTO automations_positions (position_id, arm, symbol, entry_session, expiration, entry_value,"
        " entry_json, status, exit_session, exit_minute, net_pnl, capital)"
        " VALUES ('old', ?, 'SPX', '2026-11-13', '2026-11-13', 0, '{}', 'closed',"
        " '2026-11-13', NULL, ?, 300)",
        (arm, net),
    )
    conn.commit()


def test_the_paper_loop_compounds_on_the_ledgers_closed_trades(tmp_path):
    from test_paper_loop import at, tick, world

    (tmp_path / "flat").mkdir()
    (tmp_path / "won").mkdir()
    w = world(tmp_path / "flat", overrides={"iron-fly-1000": COMPOUNDING})
    assert tick(w, at(10, 0))["entries"] == {"iron-fly-1000": "entered"}
    flat = db.position(w.conn, f"iron-fly-1000:{MON}")["quantity"]
    w = world(tmp_path / "won", overrides={"iron-fly-1000": COMPOUNDING})
    a_closed_trade(w.conn, 5000.0)
    assert tick(w, at(10, 0))["entries"] == {"iron-fly-1000": "entered"}
    assert db.position(w.conn, f"iron-fly-1000:{MON}")["quantity"] > flat


def test_the_driver_compounds_on_its_books_closed_trades_as_paper_does(tmp_path):
    from market import CALENDAR
    from test_driver import VIX_DAILY, store
    from test_paper_loop import world

    w = world(tmp_path, overrides={"iron-fly-1000": COMPOUNDING})
    one = {"iron-fly-1000": w.arms["iron-fly-1000"]}

    history = store(tmp_path)

    def run(trades):
        book = driver.Book(trades=trades)
        book = driver.run(
            one, history, [MON], events=CALENDAR, vix_daily=VIX_DAILY, costs=w.config, book=book
        )  # fmt: skip
        return book.trades[-1]["quantity"]

    won = {"arm": "iron-fly-1000", "net": {"verdict": 5000.0, "stress": 4900.0, "mid": 5100.0}}
    assert run([won]) > run([])


# --- the Groups page ----------------------------------------------------------------------------------
def test_saving_the_groups_page_keeps_a_groups_compound():
    from datetime import date

    from cherrypick.automations import groupedit

    today = date(2026, 11, 21)
    page = {"groups": {"default": {"enabled": True, "start": "2026-11-16", "allocation": 10000}}}
    for ran in (True, False):  # a group that has run changes by a dated row; one that has not, by rewrite
        start = "2026-11-16" if ran else "2099-01-05"
        cfg = {
            "groups": {"default": {"enabled": True, "start": start, "allocation": 10000, "compound": True}}
        }
        r = groupedit.check(
            cfg, {"groups": {"default": {**page["groups"]["default"], "start": start}}}, today
        )
        assert r["problems"] == []
        assert r["block"]["default"]["compound"] is True
        assert "budget_changes" not in r["block"]["default"], r["notes"]
