"""Item 169's script (meic_bp_ivpct_skip_item169.py): invented trades only, the store never read."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
from cherrypick.core import progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "meic_bp_ivpct_skip_item169",
    Path(__file__).resolve().parents[1] / "scripts" / "meic_bp_ivpct_skip_item169.py",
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


BP = {
    "per_side_stop_management": False,
    "symbols": ["SPX"],
    "paper_entry_window_start": "10:00",
    "entry_window_end": "14:30",
}


def _registry(**change):
    profiles = {a: {**BP, "max_open_bp_dollars": cap} for a, cap in m.SPEC["caps"].items()}
    for arm, over in change.items():
        profiles[arm.replace("_", "-")].update(over)
    return {"profiles": profiles}


def test_the_bp_arms_are_replayed_as_they_stand():
    reg = _registry()
    assert m.study_registry(reg) is reg


@pytest.mark.parametrize(
    "change",
    [{"per_side_stop_management": True}, {"max_open_bp_dollars": 7500}, {"symbols": ["SPX", "XSP"]},
     {"entry_window_end": "15:00"}],
)  # fmt: skip
def test_a_changed_bp_arm_is_refused(change):
    with pytest.raises(SystemExit):
        m.study_registry(_registry(bp_10k=change))


def test_iv_percentile_is_the_share_of_prior_closes_strictly_below_the_open():
    closes = {f"2024-01-{d:02d}": float(d) for d in range(1, 11)}  # 1..10
    opens = {"2024-01-11": 5.0}
    # the last four closes before 01-11 are 7, 8, 9, 10: none below 5
    assert m.iv_pct("2024-01-11", opens, closes, 4) == 0.0
    assert m.iv_pct("2024-01-11", {"2024-01-11": 9.0}, closes, 4) == 0.5  # 7 and 8 below, 9 not
    assert m.iv_pct("2024-01-11", opens, closes, 20) is None  # too little history
    assert m.iv_pct("2024-01-12", opens, closes, 4) is None  # no open


def test_a_session_without_a_percentile_is_kept():
    assert m.skipped_days({"a": 0.75, "b": 0.74, "c": None}, 0.75) == {"a"}


def test_vix_opens_fall_back_to_the_close(tmp_path):
    (tmp_path / "VIX.csv").write_text(
        "DATE,OPEN,HIGH,LOW,CLOSE\n01/02/2024,13.5,14,13,13.9\n01/03/2024,0,15,14,14.4\n", encoding="utf-8"
    )
    assert m.vix_opens(tmp_path) == {"2024-01-02": 13.5, "2024-01-03": 14.4}


def _days(n):
    return [f"{2021 + i // 120}-{1 + i % 120 // 10:02d}-{1 + i % 10:02d}" for i in range(n)]


def _run(days, *, refused=(), net_of=lambda arm, i: 10.0):
    sessions = {a: {d: {"net": net_of(a, i), "fees": 1.0, "trades": 1}
                    for i, d in enumerate(days)} for a in m.REPLAYED}  # fmt: skip
    ledger = [
        {"arm": a, "trade_date": d, "entry_time": "10:00:00", "wing_width": 10, "net_credit": 1.5,
         "quantity": 1}
        for d in days for a in m.REPLAYED
    ]  # fmt: skip
    return {
        "run_id": "r1", "store": "SPX-60s-full.db", "data_fingerprint": "f", "sessions": sessions,
        "ledger": ledger, "stored": sorted([*days, *refused]),
        "refused": {d: "no_settle_price" for d in refused}, "vix_fallback_sessions": 0,
    }  # fmt: skip


def _vix(days, high_every=4):
    """Closes at 15 for a long lookback; every `high_every`th session opens at 30, above them all."""
    first = days[0]
    closes = {f"2020-{1 + i // 28:02d}-{1 + i % 28:02d}": 15.0 for i in range(300)}
    assert max(closes) < first
    closes.update({d: 15.0 for d in days})
    opens = {d: (30.0 if i % high_every == 0 else 10.0) for i, d in enumerate(days)}
    return closes, opens


@pytest.fixture
def flat_rate(monkeypatch):
    monkeypatch.setattr(m.common, "rate_reader", lambda stale: lambda day: 0.0)


def _doc(run, closes, opens):
    got = m.trades(m.RunInputs(False, run), None, progress.Reporter("item169-test"), vix=closes, opens=opens)
    return got, m.result_doc(got.model, extra=got.extra)


def test_the_gate_leaves_out_the_high_sessions(flat_rate):
    days = _days(40)
    closes, opens = _vix(days)
    got, doc = _doc(_run(days), closes, opens)
    assert set(got.model) == {m.JUDGED}
    assert len(got.model[m.JUDGED]) == 30  # 10 of 40 open high
    assert doc["beside"]["sessions_skipped"] == 10
    assert set(doc["beside"]["gated"]) == {"skip-bp-5k", "skip-bp-25k"}  # reported, not judged
    assert list(doc["verdict"]) == [m.JUDGED]


def test_losing_high_sessions_pass_and_winning_ones_fail(flat_rate):
    days = _days(600)
    closes, opens = _vix(days)

    def loses_high(arm, i):
        return (-40.0 - i % 7) if i % 4 == 0 else (20.0 + i % 5)

    _, doc = _doc(_run(days, net_of=loses_high), closes, opens)
    assert doc["gate"][m.JUDGED]["verdict"] == "pass"
    assert doc["verdict"][m.JUDGED] == "pass"

    def wins_high(arm, i):
        return (40.0 + i % 7) if i % 4 == 0 else (20.0 + i % 5)

    _, doc = _doc(_run(days, net_of=wins_high), closes, opens)
    assert doc["gate"][m.JUDGED]["verdict"] == "fail" and doc["verdict"][m.JUDGED] == "fail"


def test_a_loss_in_one_half_only_fails(flat_rate):
    days = _days(600)
    closes, opens = _vix(days)

    def loses_late(arm, i):
        if i % 4:
            return 20.0 + i % 5
        return (-40.0 - i % 7) if days[i] >= m.GATE["halves"] else (5.0 + i % 3)

    _, doc = _doc(_run(days, net_of=loses_late), closes, opens)
    assert doc["gate"][m.JUDGED]["verdict"] == "fail"


def test_too_few_skipped_sessions_in_a_half_is_no_verdict(flat_rate):
    days = _days(600)
    closes, opens = _vix(days)
    late = [i for i, d in enumerate(days) if d >= m.GATE["halves"]]
    keep_high = set(late[::4][: m.GATE["min_skipped_per_half"] - 1])  # a thin second half
    early_high = {i for i, d in enumerate(days) if d < m.GATE["halves"] and i % 2 == 0}
    high = early_high | keep_high
    opens = {d: (30.0 if i in high else 10.0) for i, d in enumerate(days)}

    def loses_high(arm, i):
        return (-40.0 - i % 7) if i in high else (20.0 + i % 5)

    _, doc = _doc(_run(days, net_of=loses_high), closes, opens)
    assert doc["gate"][m.JUDGED]["window"]["n"] >= m.GATE["min_skipped"]
    assert doc["gate"][m.JUDGED]["verdict"] == "no verdict"


def test_the_mde_and_the_read_before_paper_are_reported(flat_rate):
    days = _days(600)
    closes, opens = _vix(days)

    def loses_high(arm, i):
        return (-40.0 - i % 7) if i % 4 == 0 else (20.0 + i % 5)

    _, doc = _doc(_run(days, net_of=loses_high), closes, opens)
    mde = doc["beside"]["planned_mde"]
    assert mde["planned_n"] == doc["gate"][m.JUDGED]["window"]["n"] and mde["mde"] > 0
    before = doc["beside"]["skipped_before_paper"]
    assert before["n"] == doc["gate"][m.JUDGED]["window"]["n"]  # every invented day is before 2026-09-29


def test_too_few_skipped_sessions_is_no_verdict(flat_rate):
    days = _days(600)
    closes, opens = _vix(days, high_every=10)  # 60 skipped, under 100

    def loses_high(arm, i):
        return -40.0 - i % 7 if i % 10 == 0 else 20.0 + i % 5

    _, doc = _doc(_run(days, net_of=loses_high), closes, opens)
    assert doc["gate"][m.JUDGED]["verdict"] == "no verdict"
    assert doc["verdict"][m.JUDGED] == "no verdict"


def test_too_many_refused_sessions_is_no_verdict(flat_rate):
    days = _days(640)
    closes, opens = _vix(days)

    def loses_high(arm, i):
        return (-40.0 - i % 7) if i % 4 == 0 else (20.0 + i % 5)

    _, doc = _doc(_run(days[:600], refused=days[600:], net_of=loses_high), closes, opens)
    assert doc["verdict"][m.JUDGED] == "no verdict"


def test_the_study_does_not_go_quiet(tmp_path, flat_rate):
    days = _days(300)
    closes, opens = _vix(days)
    with StallGuard(limit=5 * STEP) as guard:
        inputs, conn = m.RunSource().open(tmp_path, False)
        inputs.run = _run(days)
        try:
            with progress.Reporter("item169-stall") as rep:
                m.trades(inputs, conn, rep, vix=closes, opens=opens)
        finally:
            conn.close()
    guard.assert_quiet()
