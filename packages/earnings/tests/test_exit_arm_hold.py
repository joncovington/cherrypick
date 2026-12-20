"""The exit arm's second exit: the expected move butterfly's entries again, closed at the third session.

`exit:hold-3:expected_move_butterfly` twins every butterfly control entry from the arm's start and adds
one exit, last in `management.evaluate`: at the first executable tick once three sessions have passed
since entry, whatever its P&L. The rule is `exit_arm.hold_closes`, the function `exit_replay`'s hold
policies call too. The condor's protect-breakeven arm is unchanged beside it."""

import datetime as dt
from datetime import datetime

import pytest
from _exit_series import build
from cherrypick.core import registry
from test_exit_replay import CONFIG as REPLAY_CONFIG
from test_exit_replay import conn as conn  # noqa: F401  (the replay's in-memory ledger fixture)
from test_filtered_arm import CTX_KEEP, _drive

from cherrypick.earnings import exit_arm, exit_replay, management, paper_loop
from cherrypick.earnings import strat_test_harness as r

ET = exit_arm.ET
ARM = "exit:hold-3:expected_move_butterfly"
CONDOR_ARM = "exit:protect-breakeven:iron_condor"


# --------------------------------------------------------------------------- the tag
def test_the_tag_names_the_butterfly_exit():
    assert exit_arm.tag("expected_move_butterfly") == ARM
    assert exit_arm.tag("iron_condor") == CONDOR_ARM
    assert exit_arm.is_arm(ARM) and exit_arm.exit_of(ARM) == "hold-3"
    assert exit_arm.exit_of(CONDOR_ARM) == "protect-breakeven"
    assert not exit_arm.is_arm("exit:hold-3:iron_condor")
    assert not exit_arm.is_arm("exit:protect-breakeven:expected_move_butterfly")
    assert exit_arm.exit_of("strat_test:expected_move_butterfly") is None


def test_the_registry_holds_the_arm_and_the_arm_runs_from_its_start():
    assert registry.EARNINGS_EXIT_ARMS["hold-3"] == ("expected_move_butterfly",)
    arms = registry.arms_in("earnings", {"strategies": {"expected_move_butterfly": {}, "iron_condor": {}}})
    assert ARM in arms and CONDOR_ARM in arms
    assert registry.earnings_set_apart_group(ARM) == "exit"
    assert exit_arm.START == "2026-12-21"
    assert exit_arm.applies("expected_move_butterfly", exit_arm.START)
    assert not exit_arm.applies("expected_move_butterfly", "2026-12-18")
    assert not exit_arm.applies("iron_fly", exit_arm.START)


def test_no_strategy_runs_two_exits():
    seen = [s for ss in registry.EARNINGS_EXIT_ARMS.values() for s in ss]
    assert len(seen) == len(set(seen))


# --------------------------------------------------------------------------- the rule
def test_the_hold_closes_at_the_third_session():
    assert not exit_arm.hold_closes(2, 3)
    assert exit_arm.hold_closes(3, 3)
    assert exit_arm.hold_closes(4, 3)
    assert exit_arm.HOLD_SESSIONS["hold-3"] == 3


def test_the_replay_calls_the_shared_hold_rule(conn, monkeypatch):  # noqa: F811
    build(conn)
    seen = []
    real = exit_arm.hold_closes
    monkeypatch.setattr(exit_arm, "hold_closes", lambda *a: seen.append(a) or real(*a))
    exit_replay.derive(conn, "iron_condor", "hold-2", REPLAY_CONFIG)
    assert seen


# --------------------------------------------------------------------------- management
LEGS_JSON = (
    '[{"symbol": "ZZZ   261113C00100000", "action": "Buy to Open", "quantity": 1},'
    ' {"symbol": "ZZZ   261113C00105000", "action": "Sell to Open", "quantity": 2},'
    ' {"symbol": "ZZZ   261113C00110000", "action": "Buy to Open", "quantity": 1}]'
)
CONFIG = {
    "strategies": {"expected_move_butterfly": {"take_profit_width_frac": 0.5}},
    "management": {"hold_winners_max_days": 3, "exec_window_start": "09:40"},
}


def _position(arm=ARM):
    return {
        "order_id": "F",
        "symbol": "ZZZ",
        "strategy": "expected_move_butterfly",
        "arm": arm,
        "entry_credit": -1.0,
        "legs_json": LEGS_JSON,
        "quantity": 1,
        "opened_at": datetime.fromisoformat("2026-11-02T15:45").replace(tzinfo=ET).timestamp(),
        "expiration": "2026-11-13",
    }


def _snapshot(low=3.0):
    def q(mid):
        return {"bid": mid, "ask": mid, "mid": mid}

    return {
        "ok": True,
        "spot": 103.0,
        "quotes": {
            "ZZZ   261113C00100000": q(low),
            "ZZZ   261113C00105000": q(1.5),
            "ZZZ   261113C00110000": q(0.5),
        },
    }


def _at(stamp):
    return datetime.fromisoformat(stamp).replace(tzinfo=ET)


@pytest.mark.parametrize(
    ("held", "stamp", "reason"),
    [
        (2, "2026-11-04T10:00", "working"),  # two sessions in: holds
        (3, "2026-11-05T09:35", "working"),  # the third, before the window: holds
        (3, "2026-11-05T09:45", "hold_3"),  # the third, executable: closes
        (4, "2026-11-06T10:00", "hold_3"),  # a missed third session closes at the next tick
    ],
)
def test_the_arm_closes_at_the_first_executable_tick_of_the_third_session(held, stamp, reason):
    d = management.evaluate(_position(), _snapshot(), CONFIG, now=_at(stamp), sessions_held=held)
    assert d.reason == reason


@pytest.mark.parametrize(
    "arm", ["strat_test:expected_move_butterfly", CONDOR_ARM.replace("iron_condor", "x")]
)
def test_no_other_arm_sees_the_hold(arm):
    d = management.evaluate(_position(arm), _snapshot(), CONFIG, now=_at("2026-11-05T10:00"), sessions_held=3)
    assert d.reason == "working"


def test_the_take_profit_on_the_same_tick_wins():
    d = management.evaluate(
        _position(), _snapshot(low=6.0), CONFIG, now=_at("2026-11-05T10:00"), sessions_held=3
    )
    assert d.reason == "profit_target"


def test_the_expiry_close_wins():
    trade = _position()
    d = management.evaluate(trade, _snapshot(), CONFIG, now=_at("2026-11-13T15:25"), sessions_held=9)
    assert d.reason == "expiry_close"


# --------------------------------------------------------------------------- opening
def test_every_butterfly_entry_opens_one_hold_twin(monkeypatch):
    saves, rows = [], []
    out = _drive(monkeypatch, dt.date(2026, 12, 21), "expected_move_butterfly", CTX_KEEP, saves, rows)
    control = saves[0]
    twins = [s for s in saves if s["arm"] != control["arm"]]
    assert twins == [{**control, "order_id": f"exit-hold-3-{control['order_id']}", "arm": ARM}]
    assert out["exit_arm"] == [
        {
            "symbol": "AAA",
            "strategy": "expected_move_butterfly",
            "opened": True,
            "order_id": twins[0]["order_id"],
        }
    ]


def test_the_loop_manages_the_arm():
    assert paper_loop.managed_book(ARM) is True
    assert paper_loop.managed_book("exit:hold-3:iron_condor") is False
    assert r._is_managed_book(ARM)
    # Each exit arm closes under its own per-tick cap: a condor close never takes a fly's slot.
    assert paper_loop._family({"arm": ARM}) == "exit:hold-3"
    assert paper_loop._family({"arm": CONDOR_ARM}) == "exit:protect-breakeven"


# --------------------------------------------------------------------------- the paired read
def test_the_read_pairs_the_butterfly_twin_by_its_own_exit(tmp_path):
    import sqlite3

    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute(
        "CREATE TABLE trades (order_id TEXT, arm TEXT, strategy TEXT, symbol TEXT, status TEXT, opened_at REAL,"
        " closed_at REAL, pnl REAL, entry_cost REAL, exit_cost REAL, exit_reason TEXT, capital_at_risk REAL)"
    )
    t0 = _at("2026-12-21T15:45").timestamp()
    rows = [
        ("a", "strat_test:expected_move_butterfly", "expiry_close", -100.0),
        ("exit-hold-3-a", ARM, "hold_3", -40.0),
        ("b", "strat_test:expected_move_butterfly", "profit_target", 150.0),
        ("exit-hold-3-b", ARM, "profit_target", 150.0),
    ]
    for oid, arm, why, pnl in rows:
        c.execute(
            "INSERT INTO trades VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                oid,
                arm,
                "expected_move_butterfly",
                oid[-1].upper(),
                "closed",
                t0,
                t0 + 86400 * 3,
                pnl,
                0,
                0,
                why,
                100.0,
            ),
        )
    out = exit_arm.read(c, "expected_move_butterfly")
    assert out["arm"] == ARM
    assert out["classes"] == {"paired": 2, "undetermined": 0}
    assert out["changed"] == {"pairs": 1, "net_difference": 60.0}
    assert out["same_exit"] == {"pairs": 1, "net_difference": 0.0}
    assert out["unpaired"] == []
