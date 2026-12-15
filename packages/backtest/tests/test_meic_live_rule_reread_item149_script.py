"""Item 149's script (meic_live_rule_reread_item149.py): invented trades only, the store never read."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
from cherrypick.core import progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "meic_live_rule_reread_item149",
    Path(__file__).resolve().parents[1] / "scripts" / "meic_live_rule_reread_item149.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def test_the_declared_rule_is_complete():
    # Fails until the declaration fills every value of RULE.
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    # Fails until the declaration fills RULE. The queue records the verdict only from this shape, and
    # holds the smoke to it: a result outside it is a study recorded by hand.
    rows = [
        {"date": f"2024-01-{d:02d}", "net": 1.0, "bp": 100.0, "days": 1, "rate": 0.0, "financed": 0.0}
        for d in range(2, 9)
    ]
    doc = json.loads(json.dumps(m.result_doc({"arm": rows}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_smokes_then_studies():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


PM200 = {
    "stop_trigger_ratio": 2.0,
    "per_side_stop_management": True,
    "overlap_scope": "none",
    "min_call_otm_pct": 0.0001,
    "min_put_otm_pct": 0.0001,
    "wing_width_points": 10,
    "short_delta_target": 0.16,
    "daily_ic_trade_target": 999,
}


def _entry(arm, day, at, width=10, credit=1.0):
    return {
        "arm": arm,
        "trade_date": day,
        "entry_time": at,
        "wing_width": width,
        "net_credit": credit,
        "quantity": 1,
    }


def _run(days, *, refused=(), late_wide=()):
    """An invented run: every replayed arm enters each session at 14:00 (n3 three times), except that
    the wide arms enter after live on `late_wide` days."""
    sessions = {
        a: {d: {"net": 10.0 + i % 3, "fees": 1.0, "trades": 1} for i, d in enumerate(days)}
        for a in m.REPLAYED
    }
    ledger = []
    for d in days:
        for a in m.REPLAYED:
            at = "14:20:00" if a in ("g15", "g20") and d in late_wide else "14:00:00"
            width = {"g15": 15, "g20": 20}.get(a, 10)
            for k in range(3 if a == "n3" else 1):
                ledger.append(_entry(a, d, f"{at[:4]}{k}:00" if a == "n3" else at, width))
    return {
        "run_id": "r1", "store": "SPX-60s-full.db", "data_fingerprint": "f", "sessions": sessions,
        "ledger": ledger, "stored": sorted([*days, *refused]),
        "refused": {d: "no_settle_price" for d in refused},
        "vix_fallback_sessions": 0,
    }  # fmt: skip


@pytest.fixture
def flat_rate(monkeypatch):
    monkeypatch.setattr(m.common, "rate_reader", lambda stale: lambda day: 0.0)


def _days(n):
    return [f"2024-{1 + i // 28:02d}-{1 + i % 28:02d}" for i in range(n)]


def test_the_arms_are_built_on_pm200_and_differ_only_as_declared():
    p = m.study_registry({"profiles": {"pm-200": PM200}})["profiles"]
    live = p["live"]
    assert live["daily_ic_trade_target"] == 1 and live["stop_resting"] is True
    assert (live["paper_entry_window_start"], live["entry_window_end"]) == ("14:00", "14:30")

    def changed(arm):
        return {k: v for k, v in p[arm].items() if live.get(k) != v}

    assert changed("n3") == {"daily_ic_trade_target": 3}
    assert changed("floor") == {"min_call_otm_pct": 0.0035, "min_put_otm_pct": 0.003}
    assert changed("g15") == {"wing_width_points": 15} and changed("g20") == {"wing_width_points": 20}
    assert changed("d12") == {"short_delta_target": 0.12} and changed("d20") == {"short_delta_target": 0.20}


@pytest.mark.parametrize(
    "change",
    [{"stop_trigger_ratio": 1.5}, {"per_side_stop_management": False}, {"overlap_scope": "strike"},
     {"min_call_otm_pct": 0.002}],
)  # fmt: skip
def test_a_changed_pm200_is_refused(change):
    with pytest.raises(SystemExit):
        m.study_registry({"profiles": {"pm-200": {**PM200, **change}}})


def test_the_fallback_takes_the_width_that_qualified_first_wide_on_a_tie(flat_rate):
    days = _days(4)
    run = _run(days, late_wide={days[1]})
    held = m.by_arm_day(run["ledger"])
    rows, split = m.fallback_rows(run, held, "g15", lambda d: 0.0)
    assert split == {"took_wide": 3, "took_base": 1, "no_entry": 0}
    bp = {r["date"]: r["bp"] for r in rows}
    assert bp[days[0]] == 1400.0 and bp[days[1]] == 900.0  # 15 wide on the tie, 10 where live came first


def test_the_fallback_refuses_a_session_entered_twice():
    wide = {"2024-01-02": [_entry("g15", "2024-01-02", "14:00:00"), _entry("g15", "2024-01-02", "14:10:00")]}
    with pytest.raises(SystemExit):
        m.took(wide, {})


def test_a_session_with_no_entry_is_not_an_observation(flat_rate):
    days = _days(3)
    run = _run(days)
    run["ledger"] = [r for r in run["ledger"] if not (r["arm"] == "live" and r["trade_date"] == days[2])]
    got = m.trades(m.RunInputs(False, run), None, progress.Reporter("item149-test"))
    assert [r["date"] for r in got.model["live"]] == days[:2]
    assert got.model["n3"][0]["bp"] == 2700.0  # three condors' buying power, one observation
    assert set(got.model) == set(m.JUDGED) and set(got.extra["neighbors"]) == set(m.NEIGHBORS)


def test_too_many_refused_sessions_is_no_verdict(flat_rate):
    days = _days(120)
    got = m.trades(
        m.RunInputs(False, _run(days[:100], refused=days[100:])), None, progress.Reporter("item149-test")
    )
    doc = m.result_doc(got.model, extra=got.extra)
    assert set(doc["verdict"].values()) == {"no verdict"}
    assert doc["coverage"]["live"][0] == {"eligible": 120, "skipped": 20}
    clean = m.trades(m.RunInputs(False, _run(days)), None, progress.Reporter("item149-test"))
    assert set(m.result_doc(clean.model, extra=clean.extra)["verdict"].values()) == {"pass"}


def test_the_unread_part_is_what_no_earlier_study_read():
    assert m.unread("2020-06-01") and m.unread("2026-10-13")
    assert not m.unread("2022-05-16") and not m.unread("2026-10-12")


def test_the_worst_sessions_are_counted_on_decision_days():
    year = 2025
    fed = m.cal.fomc_dates(year)[0].isoformat()
    rows = [
        {"date": fed, "net": -500.0},
        {"date": f"{year}-01-02", "net": 5.0},
        {"date": "1999-01-04", "net": -900.0},
    ]
    line = m.fomc_line(rows)
    assert line["on_decision_days"] == 1 and line["worst_on_decision_days"] == 1
    assert line["sessions"] == 2  # a year whose decision days are not bundled is left out


def test_the_study_does_not_go_quiet(tmp_path, flat_rate):
    # The runner reads the store, so the study's own loop is over a finished run: many sessions here.
    run = _run(_days(300))
    with StallGuard(limit=5 * STEP) as guard:
        inputs, conn = m.RunSource().open(tmp_path, False)
        inputs.run = run
        try:
            with progress.Reporter("item149-stall") as rep:
                m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()
