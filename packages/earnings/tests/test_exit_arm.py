"""The exit arm: every condor entry again, with the protect-breakeven exit added.

The rule is one pure function the loop and the replay share; the arm opens a twin of each control
entry from its start, is managed as the control is with that one exit more (applied last), and leaves
the control exactly as it would be without the arm."""

import datetime as dt
import sqlite3
from datetime import datetime, time

import pytest
from _exit_series import build
from test_exit_replay import CONFIG as REPLAY_CONFIG
from test_exit_replay import _mark, _trade
from test_exit_replay import conn as conn  # noqa: F401  (the replay's in-memory ledger fixture)
from test_filtered_arm import CTX_KEEP, CTX_SKIP, _drive

from cherrypick.earnings import exit_arm, exit_replay, filtered_arm, management, paper_loop
from cherrypick.earnings import strat_test_harness as r
from cherrypick.earnings import strategy_metrics as metrics

ET = exit_arm.ET
ARM = "exit:protect-breakeven:iron_condor"


# --------------------------------------------------------------------------- the tag
def test_the_tag_and_its_test():
    assert exit_arm.tag("iron_condor") == ARM
    assert exit_arm.is_arm(ARM)
    assert not exit_arm.is_arm("exit:protect-breakeven:iron_fly")
    assert not exit_arm.is_arm("strat_test:iron_condor") and not exit_arm.is_arm(None)


def test_the_arm_runs_from_its_start_and_for_the_condor_only():
    assert exit_arm.START == "2026-12-21"
    assert not exit_arm.applies("iron_condor", "2026-12-18")
    assert exit_arm.applies("iron_condor", exit_arm.START)
    assert not exit_arm.applies("iron_fly", exit_arm.START)


# --------------------------------------------------------------------------- the rule
def test_breakeven_arms_at_half_the_target_and_closes_at_or_below_zero():
    assert not exit_arm.trail_closes([0.3], 0.5, 0.0)  # the arming share cannot itself close
    assert not exit_arm.trail_closes([0.2, -0.1], 0.5, 0.0)  # never armed
    assert exit_arm.trail_closes([0.3, 0.1, 0.0], 0.5, 0.0)
    assert not exit_arm.trail_closes([0.3, 0.01], 0.5, 0.0)
    assert exit_arm.trail_closes([0.25, -0.4], 0.5, 0.0)  # exactly half the target arms


def test_the_arming_level_is_half_the_configured_target():
    shares = [0.2, 0.0]
    assert not exit_arm.trail_closes(shares, 0.5, 0.0)  # arms at 0.25
    assert exit_arm.trail_closes(shares, 0.3, 0.0)  # arms at 0.15
    for pct, armed in ((0.5, None), (0.3, 0)):
        config = {"strategies": {"iron_condor": {"profit_target_pct": pct}}}
        target = exit_arm.target_pct("iron_condor", config)
        assert exit_arm.trail_state(shares, target, 0.0)["armed_at"] == armed


def test_only_executable_marks_count():
    window = time(9, 40)
    t = lambda day, hhmm: datetime.fromisoformat(f"{day}T{hhmm}").replace(tzinfo=ET).timestamp()  # noqa: E731
    assert not exit_arm.executable("2026-11-02", t("2026-11-02", "15:55"), "2026-11-02", window)
    assert not exit_arm.executable("2026-11-03", t("2026-11-03", "09:35"), "2026-11-02", window)
    assert exit_arm.executable("2026-11-03", t("2026-11-03", "09:40"), "2026-11-02", window)


# --------------------------------------------------------------------------- the replay shares it
# Captured from `exit_replay.derive` before it called `exit_arm`: the shared rule changes no replay.
BEFORE = {
    "protect-breakeven": {
        "ARMS": [{"session": "2026-11-03", "reason": "protect-breakeven", "share_of_credit": 0.0}, -6.0],
        "NEVER": [None, -106.0],
        "HALF": [None, -106.0],
    },
    "protect-half": {
        "ARMS": [{"session": "2026-11-03", "reason": "protect-half", "share_of_credit": 0.0}, -6.0],
        "NEVER": [None, -106.0],
        "HALF": [{"session": "2026-11-03", "reason": "protect-half", "share_of_credit": 0.25}, 94.0],
    },
}


@pytest.mark.parametrize("policy", sorted(BEFORE))
def test_the_replay_is_unchanged_by_the_shared_rule(conn, policy):  # noqa: F811
    build(conn)
    out = exit_replay.derive(conn, "iron_condor", policy, REPLAY_CONFIG)
    got = {t["order_id"]: [t["derived_exit"], round(t["derived_net"], 2)] for t in out["trades"]}
    assert got == BEFORE[policy]


def test_the_replay_calls_the_shared_rule(conn, monkeypatch):  # noqa: F811
    build(conn)
    seen = []
    real = exit_arm.trail_closes
    monkeypatch.setattr(exit_arm, "trail_closes", lambda *a: seen.append(a) or real(*a))
    exit_replay.derive(conn, "iron_condor", "protect-breakeven", REPLAY_CONFIG)
    assert seen


# --------------------------------------------------------------------------- live and replay agree
LEGS_JSON = (
    '[{"symbol": "ZZZ   261106C00110000", "action": "Sell to Open", "quantity": 1},'
    ' {"symbol": "ZZZ   261106P00090000", "action": "Sell to Open", "quantity": 1}]'
)
LIVE_CONFIG = {
    "strategies": {"iron_condor": {"profit_target_pct": 0.5, "stop_loss_credit_multiple": 1.5}},
    "management": {"hold_winners_max_days": 3, "exec_window_start": "09:40"},
}


def _position(arm=ARM, credit=4.0, opened="2026-11-02T15:45"):
    return {
        "order_id": "P",
        "symbol": "ZZZ",
        "strategy": "iron_condor",
        "arm": arm,
        "entry_credit": credit,
        "legs_json": LEGS_JSON,
        "quantity": 1,
        "opened_at": datetime.fromisoformat(opened).replace(tzinfo=ET).timestamp(),
        "expiration": "2026-11-06",
    }


def _snapshot(debit):
    half = debit / 2
    q = {"bid": half, "ask": half, "mid": half}
    return {"ok": True, "spot": 100.0, "quotes": {"ZZZ   261106C00110000": q, "ZZZ   261106P00090000": q}}


def _walk(arm, series, credit=4.0):
    """Tick by tick, no gate: the first (day, hhmm) management.evaluate closes the position, and why."""
    trade = _position(arm, credit)
    marks = []
    for day, hhmm, debit, usable in series:
        now = datetime.fromisoformat(f"{day}T{hhmm}").replace(tzinfo=ET)
        marks.append(
            {"marked_at": now.timestamp(), "session_date": day, "exit_debit": debit, "usable": usable}
        )
        if not usable:
            continue
        held = paper_loop.db_paper.session_span(trade["opened_at"], now.timestamp())
        d = management.evaluate(
            trade, _snapshot(debit), LIVE_CONFIG, now=now, sessions_held=held, marks=list(marks)
        )
        if d.closes:
            return (day, hhmm), d
    return None, None


# A series the control holds through: no target (share < 0.5), no stop (debit < 6.0), past the PEAD
# morning on a carried winner, inside the session cap.
SERIES = [
    ("2026-11-02", "15:55", 2.4, 1),  # share 0.4, entry session: never arms
    ("2026-11-03", "09:35", 2.4, 1),  # before the window: never arms
    ("2026-11-03", "09:45", 2.9, 1),  # share 0.275: arms
    ("2026-11-03", "10:30", 2.4, 1),
    ("2026-11-04", "10:00", 3.5, 1),
    ("2026-11-04", "11:00", 4.0, 1),  # breakeven
    ("2026-11-04", "12:00", 4.6, 1),
]


def test_the_loop_closes_where_the_replay_does(conn):  # noqa: F811
    at, decision = _walk(ARM, SERIES)
    assert decision.reason == "protect_breakeven"
    _trade(conn, "S", reason="max_hold", closed=("2026-11-05", "10:00"))
    for day, hhmm, debit, usable in SERIES:
        _mark(conn, "S", day, hhmm, debit, usable=usable)
    window = management.exec_window_start(management.policy_for("iron_condor", LIVE_CONFIG))
    marks = [
        m
        for m in conn.execute("SELECT * FROM position_marks WHERE order_id = 'S' ORDER BY marked_at")
        if exit_arm.executable(m["session_date"], m["marked_at"], "2026-11-02", window)
    ]
    hit, _ = exit_replay._trigger("protect-breakeven", marks, 4.0, 0.5, "2026-11-02", [])
    assert (hit["session_date"], datetime.fromtimestamp(hit["marked_at"], ET).strftime("%H:%M")) == at
    assert decision.detail["arming"] == 0.25 and decision.detail["share"] == 0.0


def test_arming_reads_executable_marks_only():
    series = [
        ("2026-11-02", "15:55", 2.4, 1),  # share 0.4: would arm anywhere executable
        ("2026-11-03", "09:35", 2.4, 1),
        ("2026-11-03", "09:45", 2.4, 0),  # unusable
        ("2026-11-03", "10:30", 4.2, 1),
        ("2026-11-04", "10:00", 4.5, 1),
    ]
    assert _walk(ARM, series) == (None, None)


@pytest.mark.parametrize("arm", ["strat_test:iron_condor", "strat_test:iron_fly", "filtered:iron_condor"])
def test_no_other_arm_sees_the_exit(arm):
    assert _walk(arm, SERIES) == (None, None)


def test_a_control_rule_on_the_same_tick_wins():
    series = [("2026-11-03", "09:45", 2.9, 1), ("2026-11-03", "10:00", 6.5, 1)]  # armed, then a stop
    _, decision = _walk(ARM, series)
    assert decision.reason == "stop_loss"


# --------------------------------------------------------------------------- opening
def _exit_rows(rows):
    return [kw for a, kw in rows if isinstance(a, tuple) and len(a) > 3 and a[3] == ARM]


@pytest.mark.parametrize("ctx", [CTX_KEEP, CTX_SKIP])
def test_every_condor_entry_opens_one_twin_whatever_the_filter_says(monkeypatch, ctx):
    saves, rows = [], []
    out = _drive(monkeypatch, dt.date(2026, 12, 21), "iron_condor", ctx, saves, rows)
    control = saves[0]
    twin = next(s for s in saves if s["arm"] == ARM)
    assert twin == {**control, "order_id": f"exit-protect-breakeven-{control['order_id']}", "arm": ARM}
    assert ("legs", twin["order_id"]) in rows
    assert _exit_rows(rows) == [{"stage": "execution", "outcome": "opened", "reason": None}]
    assert out["exit_arm"] == [
        {"symbol": "AAA", "strategy": "iron_condor", "opened": True, "order_id": twin["order_id"]}
    ]


def test_the_control_is_identical_with_the_arm_on_or_off(monkeypatch):
    on_saves, on_rows = [], []
    on = _drive(monkeypatch, dt.date(2026, 12, 21), "iron_condor", CTX_KEEP, on_saves, on_rows)
    monkeypatch.setattr(exit_arm, "START", "2099-01-01")
    off_saves, off_rows = [], []
    off = _drive(monkeypatch, dt.date(2026, 12, 21), "iron_condor", CTX_KEEP, off_saves, off_rows)
    assert [s for s in on_saves if s["arm"] != ARM] == off_saves

    def exit_row(x):
        return (x[0] == "legs" and x[1].startswith("exit-")) or (
            isinstance(x[0], tuple) and len(x[0]) > 3 and x[0][3] == ARM
        )

    assert [x for x in on_rows if not exit_row(x)] == off_rows
    assert {k: v for k, v in on.items() if k != "exit_arm"} == {
        k: v for k, v in off.items() if k != "exit_arm"
    }
    assert off["exit_arm"] == []


def test_nothing_opens_before_the_start_or_for_another_strategy(monkeypatch):
    monkeypatch.setattr(filtered_arm, "START", "2099-01-01")
    saves = []
    _drive(monkeypatch, dt.date(2026, 12, 18), "iron_condor", CTX_KEEP, saves, [])
    assert len(saves) == 1
    saves = []
    _drive(monkeypatch, dt.date(2026, 12, 21), "iron_fly", CTX_KEEP, saves, [])
    assert len(saves) == 1


def test_a_dropped_control_opens_no_twin(monkeypatch):
    saves, rows = [], []
    out = _drive(
        monkeypatch, dt.date(2026, 12, 21), "iron_condor", CTX_KEEP, saves, rows, save_ok=lambda s: False
    )
    assert len(saves) == 1 and out["exit_arm"] == []


def test_a_failed_twin_save_is_a_drop_and_never_fails_the_control(monkeypatch):
    saves, rows = [], []
    out = _drive(
        monkeypatch,
        dt.date(2026, 12, 21),
        "iron_condor",
        CTX_KEEP,
        saves,
        rows,
        save_ok=lambda s: not s["order_id"].startswith("exit-"),
    )
    assert len(out["opened"]) == 1 and out["skipped"] == []
    assert out["exit_arm"][0]["reason"] == "save_trade_failed: boom"
    assert _exit_rows(rows) == [
        {"stage": "execution", "outcome": "dropped", "reason": "save_trade_failed: boom"}
    ]


# --------------------------------------------------------------------------- managing and reading
def test_the_loop_manages_the_arm_and_still_refuses_others():
    assert paper_loop.managed_book(ARM) is True
    assert paper_loop.managed_book("exit:protect-half:iron_condor") is False
    assert paper_loop.managed_book("advised:iron_condor") is False
    assert r._is_managed_book(ARM)
    assert paper_loop._family({"arm": ARM}) == "exit:protect-breakeven"


def test_no_reader_pools_the_arm(tmp_path, monkeypatch):
    import argparse
    import json

    path = tmp_path / "paper_trades.db"
    monkeypatch.setattr(paper_loop.db_paper, "DB_PATH", path)
    monkeypatch.setattr(metrics, "DB_PATH", path)
    monkeypatch.setattr(metrics, "PAPER_DB_PATH", path)
    paper_loop.db_paper.cmd_init_db(argparse.Namespace())
    for arm, oid in (("strat_test:iron_condor", "c"), (ARM, "x")):
        spec = {
            "order_id": oid,
            "strategy": "iron_condor",
            "symbol": "AAA",
            "expiration": "2026-12-24",
            "legs_json": "[]",
            "entry_credit": 1.0,
            "arm": arm,
            "quantity": 1,
            "capital_at_risk": 800.0,
        }
        paper_loop.db_paper.cmd_save_trade(argparse.Namespace(data=json.dumps(spec)))
    c = sqlite3.connect(path)
    frag, params = metrics.book_family_filter("strat_test")
    assert [x for (x,) in c.execute(f"SELECT order_id FROM trades WHERE {frag}", params)] == ["c"]
    c.row_factory = sqlite3.Row
    assert exit_replay.derive(c, "iron_condor", "control", {})["trades"] == []
    c.close()


@pytest.mark.parametrize("armed", [True, False])
def test_the_expiry_close_reaches_the_twin_armed_or_not(armed):
    trade = _position()
    trade["legs_json"] = LEGS_JSON.replace("261106", "261104")  # its legs expire on the 4th
    debit = 2.9 if armed else 4.2
    marks = [
        {
            "marked_at": datetime.fromisoformat("2026-11-03T10:00").replace(tzinfo=ET).timestamp(),
            "session_date": "2026-11-03",
            "exit_debit": debit,
            "usable": 1,
        }
    ]
    now = datetime.fromisoformat("2026-11-04T15:25").replace(tzinfo=ET)
    snap = _snapshot(4.6)
    snap["quotes"] = {k.replace("261106", "261104"): v for k, v in snap["quotes"].items()}
    d = management.evaluate(trade, snap, LIVE_CONFIG, now=now, sessions_held=2, marks=marks)
    assert d.reason == "expiry_close"
