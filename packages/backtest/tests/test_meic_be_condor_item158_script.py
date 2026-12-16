"""Item 158's script (meic_be_condor_item158.py): invented trades only, the store never read."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
from cherrypick.core import progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "meic_be_condor_item158", Path(__file__).resolve().parents[1] / "scripts" / "meic_be_condor_item158.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    rows = [
        {"date": f"2024-01-{d:02d}", "net": 1.0, "bp": 100.0, "days": 1, "rate": 0.0, "financed": 0.0}
        for d in range(2, 9)
    ]
    doc = json.loads(json.dumps(m.result_doc({"be": rows}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_smokes_then_studies():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


# --------------------------------------------------------------------------- the arm
BE10 = {"symbols": ["SPX"], "wing_widths_by_symbol": {"SPX": [10]}, "short_delta": 0.12}


def test_be_is_be10_at_the_documented_wings_with_credit_equalized():
    reg = m.study_registry({"profiles": {"pm-200": {"x": 1}}}, BE10)
    be = reg["profiles"]["be"]
    assert be["wing_widths_by_symbol"] == {"SPX": [25, 30, 35, 40]}
    assert be["equalize_credit"] is True
    assert {k: v for k, v in be.items() if k not in ("wing_widths_by_symbol", "equalize_credit")} == {
        k: v for k, v in BE10.items() if k != "wing_widths_by_symbol"
    }
    assert reg["profiles"]["pm-200"] == {"x": 1}


def test_a_gated_be10_is_refused():
    with pytest.raises(SystemExit, match="stabilization gate"):
        m.study_registry({"profiles": {}}, {**BE10, "stabilization_entry": True})


def test_be10_in_item41_is_ungated_and_ten_points():
    be10 = m._load("meic_stabilization_item41").BE10
    assert not be10.get("stabilization_entry")
    assert m.be_arm(be10)["wing_widths_by_symbol"] == {"SPX": [25, 30, 35, 40]}


# --------------------------------------------------------------------------- the rows
def _days(n):
    return [f"2024-{1 + i // 28:02d}-{1 + i % 28:02d}" for i in range(n)]


def _entry(day, hour, width=30.0, credit=2.0):
    return {"arm": "be", "trade_date": day, "entry_time": f"{day}T{hour:02d}:00", "wing_width": width,
            "net_credit": credit, "quantity": 1}  # fmt: skip


def _run(days, *, refused=(), hours=(10, 11)):
    ledger = [_entry(d, h) for d in days for h in hours]
    ledger.append({**_entry(days[0], 12), "arm": "other"})
    nets = {d: {"net": 25.0 + i % 5, "fees": 4.0, "trades": len(hours)} for i, d in enumerate(days)}
    sessions = {"be": nets}
    return {
        "run_id": "r1", "store": "SPX-60s-full.db", "data_fingerprint": "f", "sessions": sessions,
        "ledger": ledger, "stored": sorted([*days, *refused]),
        "refused": {d: "no_settle_price" for d in refused}, "vix_fallback_sessions": 0,
    }  # fmt: skip


@pytest.fixture
def flat_rate(monkeypatch):
    monkeypatch.setattr(m.common, "rate_reader", lambda stale: lambda day: 0.0)


def _fills(run, tmp_path):
    inputs, conn = m.RunSource().open(tmp_path, False)
    inputs.run = run
    try:
        with progress.Reporter("item158-test") as rep:
            return m.trades(inputs, conn, rep)
    finally:
        conn.close()


def test_a_session_is_one_row_with_its_condors_capital_summed(tmp_path, flat_rate):
    fills = _fills(_run(_days(3)), tmp_path)
    rows = fills.model["be"]
    assert [r["date"] for r in rows] == _days(3)
    # two condors a session, each (30 - 2) x 100 held; the other arm's entry is not counted
    assert [r["bp"] for r in rows] == [5600.0] * 3
    assert [r["condors"] for r in rows] == [2] * 3
    assert rows[0]["net"] == 25.0 and rows[0]["cost"] == 4.0
    assert rows[0]["credit"] == 400.0


def test_a_session_with_no_entry_is_not_an_observation(tmp_path, flat_rate):
    run = _run(_days(3))
    run["ledger"] = [r for r in run["ledger"] if r["trade_date"] != _days(3)[1]]
    assert [r["date"] for r in _fills(run, tmp_path).model["be"]] == [_days(3)[0], _days(3)[2]]


def test_refused_sessions_count_against_coverage(tmp_path, flat_rate):
    days = _days(120)
    refused = [f"2025-01-{d:02d}" for d in range(2, 12)]
    fills = _fills(_run(days, refused=refused), tmp_path)
    cov = fills.extra["coverage"]["be"]
    assert cov["skipped"] == refused and len(cov["eligible"]) == 130
    # every invented session earns, so only the floor stands between it and a pass
    assert m.result_doc(fills.model, extra=fills.extra)["verdict"]["be"] == "no verdict"
    ok = _fills(_run(days, refused=refused[:3]), tmp_path)
    assert m.result_doc(ok.model, extra=ok.extra)["verdict"]["be"] == "pass"


def test_the_part_item_42_never_read_is_reported_apart():
    rows = [{"date": d, "net": n, "bp": 100.0, "days": 1, "rate": 0.0}
            for d, n in (("2021-03-01", 5.0), ("2022-05-13", 7.0), ("2022-05-16", -2.0))]  # fmt: skip
    beside = m.result_doc({"be": rows})["beside"]
    assert (beside["item42_unread"]["n"], beside["item42_unread"]["net"]) == (2, 12.0)
    assert (beside["item42_read"]["n"], beside["item42_read"]["net"]) == (1, -2.0)


def test_the_study_does_not_go_quiet(tmp_path, flat_rate):
    # The runner reads the store, so the study's own loop is over a finished run: many sessions here.
    run = _run(_days(150), hours=(10, 11, 12, 13, 14, 15))
    with StallGuard(limit=5 * STEP) as guard:
        _fills(run, tmp_path)
    guard.assert_quiet()
