"""The random-entry placebo (placebo.py), held to item 90's own control on its own arms."""

from __future__ import annotations

import importlib.util
import random
from datetime import date, timedelta
from pathlib import Path

import pytest

from cherrypick.backtest import placebo

_spec = importlib.util.spec_from_file_location(
    "signal_entries_item90", Path(__file__).resolve().parents[1] / "scripts" / "signal_entries_item90.py"
)
item90 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(item90)


def _sessions(n: int, start: str = "2024-06-03") -> list[str]:
    d0 = date.fromisoformat(start)
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def _trades(sessions: list[str], seed: int) -> list[dict]:
    rng = random.Random(seed)
    return [{"session": s, "entry_minute": rng.randrange(600, 780)} for s in sessions if rng.random() < 0.4]


def test_only_an_entry_that_waits_for_something_takes_a_placebo():
    assert all(placebo.is_signal(a) for a in item90.ARMS.values())
    assert not placebo.is_signal({"entry": {"kind": "time", "at": "10:00", "window": 5}})
    assert not placebo.is_signal({"entry": {"kind": "trigger", "trigger": {"at": "10:00", "within": 5}}})
    assert placebo.is_signal({"entry": {"kind": "trigger", "trigger": {"signal": {"kind": "cross"}}}})
    assert not placebo.is_signal({})


def test_the_pieces_are_item_90s_own():
    arm = item90.ARMS["adx-condor"]
    assert placebo.placebo_arm(arm, 3, 754) == item90.placebo_arm(arm, 3, 754)
    assert placebo.base_arm("adx-condor~p03") == item90.base_arm("adx-condor~p03")
    assert placebo.base_arm("a~puts~p03") == "a~puts"
    a, b = [1.0, -2.0, 3.5, 4.0], [0.5, 0.25, -1.0]
    assert placebo.welch(a, b) == item90.welch(a, b)
    rows = [
        {"date": "2024-01-02", "net": 1.0},
        {"date": "2024-01-02", "net": 3.0},
        {"date": "2024-01-03", "net": -2.0},
    ]
    assert placebo.per_session_means(rows) == item90.per_session_means(rows)


def test_the_draws_match_item_90_on_its_own_arms():
    # Item 90's pass 2, as its study runs it: one generator, arm by arm, then session by session.
    sessions = _sessions(400, "2025-03-03")
    split, draws = item90.CONTROL_RULE["split"], item90.CONTROL_RULE["draws"]
    trades = {n: _trades(sessions, i) for i, n in enumerate(item90.ARMS)}
    rng = random.Random(item90.CONTROL_RULE["seed"])
    theirs = {}
    for n in item90.ARMS:
        pool: dict[str, list[int]] = {}
        for t in trades[n]:
            pool.setdefault(item90.part_of(t["session"], split), []).append(t["entry_minute"])
        theirs[n] = item90.draw_minutes(sessions, {k: sorted(v) for k, v in pool.items()}, split, draws, rng)
    ours = placebo.plan(trades, sessions, draws=draws, seed=item90.CONTROL_RULE["seed"], split=split)
    assert ours == theirs
    todays = placebo.arms_for(sessions[0], item90.ARMS, ours)
    assert len(todays) == draws * len(item90.ARMS)
    assert {placebo.base_arm(n) for n in todays} == set(item90.ARMS)
    assert todays == placebo.arms_for(sessions[0], item90.ARMS, ours) and "adx-condor~p20" in todays


def test_each_draw_is_a_stream_of_its_own_pooled_per_session():
    rows = [
        {"date": "2025-01-02", "net": 10.0, "stream": "a~p01"},
        {"date": "2025-01-02", "net": 20.0, "stream": "a~p01"},
        {"date": "2025-01-02", "net": -6.0, "stream": "a~p02"},
    ]
    assert placebo.per_session_means(rows) == [{"date": "2025-01-02", "net": 12.0}]
    assert placebo.per_session(rows) == [{"date": "2025-01-02", "net": 24.0}]


def test_without_a_split_every_session_draws_from_every_entry():
    sessions = _sessions(10)
    trades = {
        "a": [{"session": sessions[0], "entry_minute": 600}, {"session": sessions[9], "entry_minute": 700}]
    }
    drawn = placebo.plan(trades, sessions, draws=3, seed=1)["a"]
    assert all(len(v) == 3 and set(v) <= {600, 700} for v in drawn.values())
    assert placebo.plan({"a": []}, sessions, draws=3)["a"] == {s: [] for s in sessions}


def _rows(sessions, net):
    return [{"date": s, "net": net(i)} for i, s in enumerate(sessions)]


def test_the_whole_run_reads_as_item_90s_design_part():
    sessions = _sessions(80)
    arm = _rows(sessions, lambda i: 50.0 + (i % 7) * 10)
    pl = _rows(sessions, lambda i: (i % 5) * 4 - 8.0)
    ours = placebo.answer(arm, pl)
    theirs = item90.judge_control(
        arm, placebo.per_session_means(pl), {**item90.CONTROL_RULE, "split": "9999"}
    )
    assert ours["whole"] == theirs["design"]


def test_an_arm_clearly_above_its_placebo_in_both_halves_beats_it():
    sessions = _sessions(80)
    out = placebo.answer(
        _rows(sessions, lambda i: 50.0 + (i % 7) * 10), _rows(sessions, lambda i: (i % 5) * 4 - 8.0)
    )
    assert out["answer"] == placebo.YES and out["question"] == placebo.QUESTION


def test_an_arm_above_its_placebo_in_one_half_only_does_not():
    sessions = _sessions(80)
    arm = _rows(sessions, lambda i: (200.0 if i < 40 else -20.0) + (i % 3))
    out = placebo.answer(arm, _rows(sessions, lambda i: (i % 5) - 2.0))
    assert out["whole"]["diff"] > 0 and out["halves"]["second"]["diff"] < 0
    assert out["answer"] == placebo.NO


def test_a_thin_run_is_too_few_not_a_no():
    sessions = _sessions(25)
    out = placebo.answer(_rows(sessions, lambda i: 100.0 + i), _rows(sessions, lambda i: float(i % 3)))
    assert out["answer"] == placebo.TOO_FEW and "25 trades over 25 sessions" in out["why"]


def test_rows_take_the_net_after_fees_and_slippage():
    t = {"session": "2025-01-02T10:00", "net": {"verdict": -12.5, "mid": 3.0}}
    assert placebo.rows([t]) == [{"date": "2025-01-02", "net": -12.5, "stream": None}]


def test_a_card_reads_nothing_for_a_fixed_time_not_run_before_the_file_and_the_answer_after():
    timed = {"entry": {"kind": "time", "at": "10:00"}}
    signal = {"entry": {"kind": "orb", "minutes": 30}}
    assert placebo.of(timed, None, "a") is None
    assert placebo.of(signal, None, "a") == {"question": placebo.QUESTION, "answer": placebo.NOT_RUN}
    doc = {"kind": placebo.KIND, "arms": {"a": {"answer": placebo.NO}}}
    assert placebo.of(signal, doc, "a") == {"answer": placebo.NO}
    assert placebo.of(signal, {"arms": {"a": {"answer": placebo.NO}}}, "a")["answer"] == placebo.NOT_RUN


def test_a_thin_placebo_is_too_few_not_a_no():
    sessions = _sessions(60)
    arm = _rows(sessions, lambda i: 100.0 + i % 4)
    out = placebo.answer(arm, _rows(sessions[:5], lambda i: -500.0 + i))
    assert out["answer"] == placebo.TOO_FEW and "placebo filled on 5 sessions" in out["why"]
    late = placebo.answer(arm, _rows(sessions[30:], lambda i: float(i % 3)))
    assert late["answer"] == placebo.TOO_FEW and "half" in late["why"]


def test_welch_reads_nothing_under_two_on_a_side():
    assert placebo.welch([1.0], [1.0, 2.0])["diff"] is None
    assert placebo.welch([1.0, 3.0], [1.0, 2.0])["diff"] == 0.5


def test_the_floor_is_thirty_trades_over_twenty_sessions():
    sessions = _sessions(30)
    pl = _rows(sessions, lambda i: float(i % 3))
    assert placebo.answer(_rows(sessions, lambda i: 100.0 + i % 4), pl)["answer"] != placebo.TOO_FEW
    assert placebo.answer(_rows(sessions[:29], lambda i: 100.0 + i % 4), pl)["answer"] == placebo.TOO_FEW
    crowded = [{"date": s, "net": 100.0 + j} for s in sessions[:10] for j in range(3)]
    out = placebo.answer(crowded, pl)
    assert out["answer"] == placebo.TOO_FEW and "30 trades over 10 sessions" in out["why"]


def test_above_the_placebo_in_both_halves_but_under_the_t_bar_is_a_no():
    sessions = _sessions(60)
    arm = _rows(sessions, lambda i: 1.0 + (i % 2) * 40.0 - 20.0)
    pl = _rows(sessions, lambda i: (i % 2) * 40.0 - 20.0)
    out = placebo.answer(arm, pl)
    assert all(h["diff"] > 0 for h in out["halves"].values()) and 0 < out["whole"]["t"] < 2.0
    assert out["answer"] == placebo.NO


def test_the_document_reads_each_arm_against_its_own_streams():
    sessions = _sessions(40)
    trades = {
        "a": [{"arm": "a", "session": s, "net": {"verdict": 90.0 + i % 5}} for i, s in enumerate(sessions)],
        "b": [{"arm": "b", "session": s, "net": {"verdict": -5.0 + i % 3}} for i, s in enumerate(sessions)],
    }
    placebos = [
        {"arm": f"{n}~p{k:02d}", "session": s, "net": {"verdict": float(k) if n == "a" else 2.0 * k}}
        for n in ("a", "b")
        for s in sessions
        for k in (1, 3)
    ]
    placebos.append({"arm": "a~p01", "session": sessions[0], "net": {"verdict": 4.0}})
    doc = placebo.document("run", sessions, trades, placebos, now="t")
    a, b = doc["arms"]["a"], doc["arms"]["b"]
    assert a["placebo_trades"] == 81 and b["placebo_trades"] == 80
    assert doc["sessions"] == [sessions[0], sessions[-1]] and doc["kind"] == placebo.KIND
    # Stream a~p01 traded twice on the first session (1 + 4), stream a~p03 once (3): their mean is 4.
    assert a["whole"]["control_mean"] == pytest.approx((4.0 + 2.0 * 39) / 40)
    assert b["whole"]["control_mean"] == pytest.approx(4.0)
    assert a["answer"] == placebo.YES and b["answer"] == placebo.NO
