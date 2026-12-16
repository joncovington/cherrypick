"""Item 160's script (meic_wing_width_bands_item160.py): invented trades only, the store never read."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
from cherrypick.core import progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "meic_wing_width_bands_item160",
    Path(__file__).resolve().parents[1] / "scripts" / "meic_wing_width_bands_item160.py",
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


def test_forty_cells_five_widths_by_eight_cuts():
    assert len(m.JUDGED) == 40
    assert m.CUTS == ("all", "vix-low", "vix-elevated", "vix-high", "vix-crisis", *m.PREMIUM_BANDS)


PM200 = {
    "stop_trigger_ratio": 2.0,
    "per_side_stop_management": True,
    "wing_width_points": 10,
    "min_credit_pct_of_width": 0.15,
    "max_call_delta_entry": 0.2,
    "daily_ic_trade_target": 999,
}


def test_the_arms_drop_only_the_floor_and_change_only_the_width():
    p = m.study_registry({"profiles": {"pm-200": PM200}})["profiles"]
    live = p["live"]
    assert live["daily_ic_trade_target"] == 1 and live["stop_resting"] is True
    assert live["min_credit_pct_of_width"] == 0.15 and live["max_call_delta_entry"] == 0.2
    for arm, width in m.WIDTHS.items():
        changed = {k: v for k, v in p[arm].items() if live.get(k) != v}
        want = {"min_credit_pct_of_width": 0.0, "low_iv_min_credit_pct_of_width": 0.0}
        if width != 10:
            want["wing_width_points"] = width
        assert changed == want, arm


@pytest.mark.parametrize(
    "change",
    [{"stop_trigger_ratio": 1.5}, {"wing_width_points": 15}, {"min_credit_pct_of_width": 0.0},
     {"max_call_delta_entry": 1.0}],
)  # fmt: skip
def test_a_changed_pm200_is_refused(change):
    with pytest.raises(SystemExit):
        m.study_registry({"profiles": {"pm-200": {**PM200, **change}}})


def test_a_session_is_banded_by_the_close_before_it():
    vix = {"2024-01-02": 12.0, "2024-01-03": 30.0}
    got = m.vix_bands({"2024-01-02", "2024-01-03", "2024-01-04"}, vix)
    assert got == {"2024-01-03": "vix-low", "2024-01-04": "vix-high"}  # 01-02 has no close before it


def test_premium_terciles_come_from_the_key_arms_entries():
    share = {f"d{i}": i / 10 for i in range(1, 10)}
    bands, cuts = m.premium_bands(share)
    assert [bands[f"d{i}"] for i in (1, 5, 9)] == list(m.PREMIUM_BANDS)
    assert sum(b == "prem-low" for b in bands.values()) == 3 and cuts[0] < cuts[1]


def test_a_session_one_arm_skipped_pairs_at_zero():
    arm = [{"date": "a", "net": 5.0}, {"date": "b", "net": 5.0}]
    live = [{"date": "a", "net": 1.0}, {"date": "c", "net": 4.0}]
    got = m.paired(arm, live, {"a", "b", "c"})
    assert got["n"] == 3 and got["mean"] == pytest.approx((4.0 + 5.0 - 4.0) / 3)
    assert m.paired(arm, live, {"a"})["n"] == 1  # outside the cell's sessions is not a pair


def _days(n):
    return [
        f"{2022 + i // 120}-{1 + i % 120 // 10:02d}-{1 + i % 10:02d}" for i in range(n)
    ]  # across 2023-07-01


def _run(days, *, refused=(), wide_net=12.0):
    def net(a, i):
        return (10.0 + i % 3) if a == "live" else (wide_net + i % 5)

    sessions = {a: {d: {"net": net(a, i), "fees": 1.0, "trades": 1}
                    for i, d in enumerate(days)} for a in m.REPLAYED}  # fmt: skip
    ledger = [
        {"arm": a, "trade_date": d, "entry_time": "14:00:00", "wing_width": m.WIDTHS.get(a, 10),
         "net_credit": 1.0 + (i % 9) / 10, "quantity": 1}
        for i, d in enumerate(days) for a in m.REPLAYED
    ]  # fmt: skip
    return {
        "run_id": "r1", "store": "SPX-60s-full.db", "data_fingerprint": "f", "sessions": sessions,
        "ledger": ledger, "stored": sorted([*days, *refused]),
        "refused": {d: "no_settle_price" for d in refused}, "vix_fallback_sessions": 0,
    }  # fmt: skip


@pytest.fixture
def flat_rate(monkeypatch):
    monkeypatch.setattr(m.common, "rate_reader", lambda stale: lambda day: 0.0)


def test_cells_split_each_width_by_band(flat_rate):
    days = _days(9)
    vix = {"2021-12-31": 12.0, **{d: 12.0 for d in days}}
    got = m.trades(m.RunInputs(False, _run(days)), None, progress.Reporter("item160-test"), vix=vix)
    assert set(got.model) == set(m.JUDGED)
    assert len(got.model["nf15.all"]) == 9 and len(got.model["nf15.vix-low"]) == 9
    assert len(got.model["nf15.vix-high"]) == 0
    assert sum(len(got.model[f"nf20.{b}"]) for b in m.PREMIUM_BANDS) == 9


def test_a_wider_arm_that_beats_live_passes_and_one_that_trails_fails(flat_rate):
    days = _days(300)
    vix = {"2021-12-31": 12.0, **{d: 12.0 for d in days}}
    rep = progress.Reporter("item160-test")
    win = m.trades(m.RunInputs(False, _run(days)), None, rep, vix=vix)
    doc = m.result_doc(win.model, extra=win.extra)
    assert doc["verdict"]["nf15.all"] == "pass" and doc["verdict"]["nf15.vix-high"] == "no verdict"
    lose = m.trades(m.RunInputs(False, _run(days, wide_net=8.0)), None, rep, vix=vix)
    assert m.result_doc(lose.model, extra=lose.extra)["verdict"]["nf15.all"] == "fail"


def test_too_many_refused_sessions_is_no_verdict(flat_rate):
    days = _days(320)
    vix = {"2021-12-31": 12.0, **{d: 12.0 for d in days}}
    got = m.trades(
        m.RunInputs(False, _run(days[:300], refused=days[300:])), None, progress.Reporter("t"), vix=vix
    )
    assert m.result_doc(got.model, extra=got.extra)["verdict"]["nf15.all"] == "no verdict"


def test_the_study_does_not_go_quiet(tmp_path, flat_rate):
    days = _days(300)
    vix = {d: 12.0 for d in days}
    with StallGuard(limit=5 * STEP) as guard:
        inputs, conn = m.RunSource().open(tmp_path, False)
        inputs.run = _run(days)
        try:
            with progress.Reporter("item160-stall") as rep:
                m.trades(inputs, conn, rep, vix=vix)
        finally:
            conn.close()
    guard.assert_quiet()
