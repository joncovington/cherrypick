"""The random-entry placebo (placebo.py), held to item 90's own control on its own arms."""

from __future__ import annotations

import importlib.util
import random
from datetime import date, timedelta
from pathlib import Path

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
    todays, weights = placebo.arms_for(sessions[0], item90.ARMS, ours)
    assert sum(weights.values()) == draws * len(item90.ARMS) and set(weights) == set(todays)
    assert len(todays) == sum(len(set(ours[n][sessions[0]])) for n in item90.ARMS)
    assert {placebo.base_arm(n) for n in todays} == set(item90.ARMS)


def test_a_minute_drawn_twice_is_replayed_once_and_counted_twice():
    arm = {"name": "a", "entry": {"kind": "orb"}}
    todays, weights = placebo.arms_for("2025-01-02", {"a": arm}, {"a": {"2025-01-02": [600, 610, 600]}})
    one, two = "a~p01@2025-01-02", "a~p02@2025-01-02"
    assert sorted(todays) == [one, two] and weights == {one: 2, two: 1}
    assert todays[one]["entry"]["at"] == "10:00"
    trades = [{"arm": one, "session": "2025-01-02", "net": {"verdict": 30.0}},
              {"arm": two, "session": "2025-01-02", "net": {"verdict": 0.0}}]  # fmt: skip
    rows = placebo.rows(trades, {("2025-01-02", n): w for n, w in weights.items()})
    assert placebo.per_session_means(rows) == [{"date": "2025-01-02", "net": 20.0}]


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
    assert placebo.rows([t]) == [{"date": "2025-01-02", "net": -12.5, "weight": 1}]


def test_a_card_reads_nothing_for_a_fixed_time_not_run_before_the_file_and_the_answer_after():
    timed = {"entry": {"kind": "time", "at": "10:00"}}
    signal = {"entry": {"kind": "orb", "minutes": 30}}
    assert placebo.of(timed, None, "a") is None
    assert placebo.of(signal, None, "a") == {"question": placebo.QUESTION, "answer": placebo.NOT_RUN}
    doc = {"kind": placebo.KIND, "arms": {"a": {"answer": placebo.NO}}}
    assert placebo.of(signal, doc, "a") == {"answer": placebo.NO}
    assert placebo.of(signal, {"arms": {"a": {"answer": placebo.NO}}}, "a")["answer"] == placebo.NOT_RUN


def test_a_structure_held_overnight_keeps_its_arm_and_enters_nothing_new():
    made = {"a~p01@2025-01-02": {"name": "a~p01@2025-01-02", "weekdays": [0, 1, 2, 3, 4]}}
    todays = {"a~p01@2025-01-03": {"name": "a~p01@2025-01-03", "weekdays": [0, 1, 2, 3, 4]}}
    out = placebo.held(todays, {**made, **todays}, ["a~p01@2025-01-02", "a~p01@2025-01-03"])
    assert out["a~p01@2025-01-02"]["weekdays"] == [] and out["a~p01@2025-01-03"] == todays["a~p01@2025-01-03"]
    assert placebo.held({}, {}, ["gone"]) == {}


def test_a_thin_placebo_is_too_few_not_a_no():
    sessions = _sessions(60)
    arm = _rows(sessions, lambda i: 100.0 + i % 4)
    out = placebo.answer(arm, _rows(sessions[:5], lambda i: -500.0 + i))
    assert out["answer"] == placebo.TOO_FEW and "placebo filled on 5 sessions" in out["why"]
    late = placebo.answer(arm, _rows(sessions[30:], lambda i: float(i % 3)))
    assert late["answer"] == placebo.TOO_FEW and "half" in late["why"]
