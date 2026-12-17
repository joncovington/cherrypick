"""Item 163's script (meic_xsp_nostop_w3_item163.py): invented trades only, the store never read."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
from cherrypick.core import progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "meic_xsp_nostop_w3_item163",
    Path(__file__).resolve().parents[1] / "scripts" / "meic_xsp_nostop_w3_item163.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    # The queue records the verdict only from this shape, and holds the smoke to it.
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
    "wing_width_points": 10,
    "min_credit_pct_of_width": 0.15,
    "symbols": ["SPX"],
    "daily_ic_trade_target": 999,
}


def test_the_arms_are_live_on_xsp_with_only_width_and_stop_changed():
    p = m.study_registry({"profiles": {"pm-200": PM200, "control": {"symbols": ["SPX"]}}})["profiles"]
    judged = p["none-w3"]
    assert judged["symbols"] == ["XSP"] and judged["wing_width_points"] == 3
    assert judged["per_side_stop_management"] is False and "stop_resting" not in judged
    assert judged["daily_ic_trade_target"] == 1 and judged["min_credit_pct_of_width"] == 0.15
    assert p["none-w4"]["wing_width_points"] == 4 and p["none-w4"]["per_side_stop_management"] is False
    ref = p["s20-w1"]
    assert ref["wing_width_points"] == 1 and ref["stop_trigger_ratio"] == 2.0 and ref["stop_resting"] is True
    assert p["control"]["symbols"] == ["XSP"]


@pytest.mark.parametrize("change", [{"stop_trigger_ratio": 1.5}, {"min_credit_pct_of_width": 0.0}])
def test_a_changed_pm200_is_refused(change):
    with pytest.raises(SystemExit):
        m.study_registry({"profiles": {"pm-200": {**PM200, **change}}})


def test_a_judged_width_over_the_owners_cap_is_refused():
    m.check_cap()  # 3 points: $300, inside the cap
    with pytest.raises(SystemExit):
        m.check_cap({**m.ARMS, m.JUDGED: (4, None)})


def test_the_smoke_starts_at_the_first_stored_session_not_2020():
    assert m.smoke_end("2022-11-14") == "2022-12-26"
    assert m.smoke_end(None) is None


def _days(n):
    return [f"{2022 + i // 120}-{1 + i % 120 // 10:02d}-{1 + i % 10:02d}" for i in range(n)]


def _run(days, *, refused=(), net=12.0):
    sessions = {
        a: {d: {"net": net + i % 5, "fees": 2.0, "trades": 1} for i, d in enumerate(days)} for a in m.ARMS
    }
    ledger = [
        {"arm": a, "trade_date": d, "entry_time": "14:00:00", "wing_width": m.ARMS[a][0],
         "net_credit": 0.5 + (i % 9) / 20, "quantity": 1}
        for i, d in enumerate(days) for a in m.ARMS
    ]  # fmt: skip
    return {
        "run_id": "r1", "store": "XSP-60s-full.db", "data_fingerprint": "f", "sessions": sessions,
        "ledger": ledger, "stored": sorted([*days, *refused]),
        "refused": {d: "no_settle_price" for d in refused}, "vix_fallback_sessions": 0,
    }  # fmt: skip


@pytest.fixture
def flat_rate(monkeypatch):
    monkeypatch.setattr(m.common, "rate_reader", lambda stale: lambda day: 0.0)


def test_only_the_judged_arm_is_judged_and_the_others_reported(flat_rate):
    got = m.trades(m.RunInputs(False, _run(_days(300))), None, progress.Reporter("item163-test"))
    assert set(got.model) == {"none-w3"}
    doc = m.result_doc(got.model, extra=got.extra)
    assert doc["verdict"]["none-w3"] == "pass"
    assert set(doc["beside"]) >= {"none-w4", "s20-w1"} and doc["beside"]["s20-w1"]["n"] == 300
    assert doc["beside"]["none-w4"]["worst_session"] == 12.0


def test_a_losing_arm_fails(flat_rate):
    got = m.trades(m.RunInputs(False, _run(_days(300), net=-12.0)), None, progress.Reporter("t"))
    assert m.result_doc(got.model, extra=got.extra)["verdict"]["none-w3"] == "fail"


def test_too_many_refused_sessions_is_no_verdict(flat_rate):
    days = _days(320)
    got = m.trades(m.RunInputs(False, _run(days[:300], refused=days[300:])), None, progress.Reporter("t"))
    assert m.result_doc(got.model, extra=got.extra)["verdict"]["none-w3"] == "no verdict"


def test_the_study_does_not_go_quiet(tmp_path, flat_rate):
    with StallGuard(limit=5 * STEP) as guard:
        inputs, conn = m.RunSource().open(tmp_path, False)
        inputs.run = _run(_days(300))
        try:
            with progress.Reporter("item163-stall") as rep:
                m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()
