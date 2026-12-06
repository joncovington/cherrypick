"""#1792: the random-entry control that keeps the trigger's own filters. A signal with `only_when`
filters is also measured against its structure entered at the plain control's drawn minutes, but only
where every filter holds, so an edge that lives in the filters alone beats the plain control and not this
one. Its answer stands beside the plain one, and Declare needs both."""

from __future__ import annotations

import copy
import importlib.util
import sys
from pathlib import Path

from cherrypick.automations import arms as arms_mod
from cherrypick.automations import engine

from cherrypick.backtest import library, placebo

PACKAGES = Path(__file__).resolve().parents[2]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


market = _load("market", PACKAGES / "automations" / "tests" / "market.py")

ABOVE = {
    "kind": "range",
    "a": {"name": "close"},
    "low": 5990,
    "high": 100000,
    "direction": "enters",
    "seed": True,
}
CROSS = {"kind": "cross", "a": {"name": "close"}, "b": 6100, "direction": "above", "seed": True}


def signal_arm(**trigger) -> dict:
    """The shipped iron fly entered on a signal with a filter: above 5,990 on its 5-minute bars."""
    arm = copy.deepcopy(arms_mod.load_arms()["iron-fly-1000"])
    arm["entry"] = {
        "kind": "trigger",
        "trigger": {
            "signal": {**CROSS, "only_when": [ABOVE]},
            "window": {"open": "09:45", "close": "15:00"},
            "within": 5,
            **trigger,
        },
        "bar_minutes": 5,
    }
    return arm


# --- which arms take one -----------------------------------------------------------------------------
def test_only_an_intraday_signal_with_filters_takes_a_filtered_control():
    assert placebo.filters_of(signal_arm()) == [ABOVE]
    plain = signal_arm()
    del plain["entry"]["trigger"]["signal"]["only_when"]
    assert placebo.filters_of(plain) is None
    assert placebo.filters_of(signal_arm(daily=True)) is None
    assert placebo.filters_of(arms_mod.load_arms()["iron-fly-1000"]) is None  # a fixed time


def test_the_filtered_control_is_the_arm_at_the_drawn_minute_inside_its_filters():
    arm = signal_arm()
    f = placebo.filtered_arm(arm, 3, 600)
    assert f["name"] == "iron-fly-1000~f03" and placebo.base_arm(f["name"]) == "iron-fly-1000"
    assert f["entry"] == {
        "kind": "trigger",
        "trigger": {"at": "10:00", "within": 1, "only_when": [ABOVE]},
        "bar_minutes": 5,
    }
    assert f["legs"] == arm["legs"] and f["exit"] == arm["exit"] and f["limits"] == arm["limits"]
    assert not arms_mod.validate({**f, "name": "x"})  # an arm the loader takes as written
    voiced = signal_arm()
    voiced["entry"]["volume"] = "SPY"
    assert placebo.filtered_arm(voiced, 1, 600)["entry"]["volume"] == "SPY"  # filters read on the same bars


def test_both_controls_ride_the_same_draws():
    arm = signal_arm()
    drawn = {arm["name"]: {"2024-06-03": [600, 615]}}
    plain = placebo.arms_for("2024-06-03", {arm["name"]: arm}, drawn)
    inside = placebo.arms_for("2024-06-03", {arm["name"]: arm}, drawn, filtered=True)
    assert [a["entry"]["at"] for a in plain.values()] == ["10:00", "10:15"]
    assert [a["entry"]["trigger"]["at"] for a in inside.values()] == ["10:00", "10:15"]
    assert sorted(inside) == ["iron-fly-1000~f01", "iron-fly-1000~f02"]
    # An arm without filters has no filtered stream.
    bare = copy.deepcopy(arm)
    del bare["entry"]["trigger"]["signal"]["only_when"]
    assert placebo.arms_for("2024-06-03", {"x": bare}, {"x": {"2024-06-03": [600]}}, filtered=True) == {}


# --- it enters only where the filters hold ------------------------------------------------------------
def test_the_filtered_control_enters_only_where_its_filters_hold_on_the_bars_the_arm_reads():
    arm = signal_arm()
    f = placebo.filtered_arm(arm, 1, 600)
    p = placebo.placebo_arm(arm, 1, 600)
    above = market.spx_snapshot(minute=600, tr=market.trail(end=600, base=6000.0))
    below = market.spx_snapshot(minute=600, tr=market.trail(end=600, base=5900.0))
    assert engine.decide(f, above).enter and engine.decide(p, above).enter
    d = engine.decide(f, below)
    assert not d.enter and d.reason == "entry_not_due"
    assert engine.decide(p, below).enter  # the plain control knows nothing of the filters
    # The filter read is the arm's own: the arm's trigger reads the same state on the same bars.
    for snap, holds in ((above, True), (below, False)):
        bars = engine.signals.from_trail(snap.session, snap.trail, 5, until=600)
        assert engine.signals.filters_hold([ABOVE], bars)[-1] is holds


# --- the answer ----------------------------------------------------------------------------------------
def _sessions(n: int) -> list[str]:
    from datetime import date, timedelta

    return [(date(2024, 6, 3) + timedelta(days=i)).isoformat() for i in range(n)]


def test_an_edge_that_lives_in_the_filter_beats_the_plain_control_and_not_the_filtered_one():
    """A signal that fires on every bar its filter allows: its trades are the filter's sessions alone."""
    days = _sessions(60)
    up = set(days[::3] + days[1::3])  # the filter holds on two sessions in three, which go well
    noise = lambda i: (i % 5) - 2.0  # noqa: E731
    arm = [{"date": d, "net": 10.0 + noise(i), "stream": "arm"} for i, d in enumerate(days) if d in up]
    plain = [
        {"date": d, "net": (10.0 if d in up else -10.0) + noise(i + k), "stream": f"p{k}"}
        for i, d in enumerate(days)
        for k in range(4)
    ]
    inside = [
        {"date": d, "net": 10.0 + noise(i + k + 1), "stream": f"f{k}"}
        for i, d in enumerate(days)
        if d in up
        for k in range(4)
    ]
    assert placebo.answer(arm, plain)["answer"] == placebo.YES
    got = placebo.answer(arm, inside, question=placebo.QUESTION_FILTERED)
    assert got["answer"] == placebo.NO and got["question"] == placebo.QUESTION_FILTERED


def test_the_filtered_document_and_card_read_as_their_own():
    trades = {"a": [{"session": "2024-06-03", "arm": "a", "net": {"verdict": 1.0}}]}
    doc = placebo.document("run", ["2024-06-03"], trades, [], now="t", filtered=True)
    assert doc["kind"] == placebo.KIND_FILTERED
    assert doc["arms"]["a"]["question"] == placebo.QUESTION_FILTERED
    arm = signal_arm()
    assert placebo.of(arm, None, "a", filtered=True) == {
        "question": placebo.QUESTION_FILTERED,
        "answer": placebo.NOT_RUN,
    }
    assert placebo.of(arm, {**doc, "kind": placebo.KIND}, "a", filtered=True)["answer"] == placebo.NOT_RUN
    assert placebo.of(arm, doc, "a", filtered=True)["answer"] == doc["arms"]["a"]["answer"]
    bare = copy.deepcopy(arm)
    del bare["entry"]["trigger"]["signal"]["only_when"]
    assert placebo.of(bare, doc, "a", filtered=True) is None
    assert placebo.file_for(Path("r.json"), filtered=True).name == "r.filtered-placebo.json"


# --- Declare needs both --------------------------------------------------------------------------------
def test_a_filtered_signal_is_declared_only_once_it_beats_both_controls():
    doc, row = {"declared": []}, {"id": "base", "passes": True}
    yes, no = {"base": {"answer": placebo.YES}}, {"base": {"answer": placebo.NO}}
    assert library.why_not_declared(doc, row, yes, True, None) is None  # no filters: the plain one alone
    assert library.why_not_declared(doc, row, yes, True, None, yes) is None
    for inside, reads in ((no, "no"), ({}, "not run"), ({"base": {"answer": placebo.TOO_FEW}}, "too few")):
        why = library.why_not_declared(doc, row, yes, True, None, inside)
        assert why is not None and "inside them" in why and f"reads {reads}" in why
    # The plain control is read first.
    assert "beats a random entry time (it reads no)" in library.why_not_declared(
        doc, row, no, True, None, yes
    )
