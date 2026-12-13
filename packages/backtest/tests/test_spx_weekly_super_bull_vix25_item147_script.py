"""Item 147's script (spx_weekly_super_bull_vix25_item147.py): invented quotes only, the stores never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from pathlib import Path

from cherrypick.core import progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule

_HERE = Path(__file__).resolve().parent


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


m = _load(
    "spx_weekly_super_bull_vix25_item147", _HERE.parent / "scripts" / "spx_weekly_super_bull_vix25_item147.py"
)
t146 = _load("item146_fixtures", _HERE / "test_spx_weekly_super_bull_item146_script.py")


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_one_judged_arm_on_weeks_item146_never_read():
    assert m.RULE["splits"] == [] and m.ARMS == ("hold",)
    assert (m.VIX_ABOVE, m.JUDGED_BEFORE) == (25.0, "2020-01-03")


def test_the_rule_is_item146s_hold_arm_called_not_copied():
    assert m.base.__file__.endswith("spx_weekly_super_bull_item146.py")
    assert (m.base.ENTRY_BAR, m.base.PUT_WIDTH, m.base.CALL_WIDTH) == ("15:45", 10, 10)


def test_the_chain_smokes_then_studies():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


def test_the_filter_keeps_only_weeks_after_a_vix_close_above_25():
    weeks = [{"week": f"w{i}", "entry": f"2019-01-0{i}"} for i in range(1, 5)]
    vix = {"2019-01-01": 30.0, "2019-01-02": 25.0, "2019-01-03": None, "2019-01-04": 25.01}
    keep, aside = m.filtered(weeks, vix)
    assert [w["week"] for w in keep] == ["w1", "w4"]
    assert aside == {"w2": "prior VIX close at or below 25", "w3": "no prior VIX close"}


def test_only_weeks_before_item146s_first_are_judged():
    rows = [{"date": "2019-12-27"}, {"date": "2020-01-03"}, {"date": "2024-06-07"}]
    mine, seen = m.split_rows(rows)
    assert [r["date"] for r in mine] == ["2019-12-27"]
    assert [r["date"] for r in seen] == ["2020-01-03", "2024-06-07"]


def _row(day: str) -> dict:
    return {"date": day, "net": 1.0, "bp": 900.0, "days": 7, "rate": 0.0, "financed": 0.0,
            "credit": 0.5, "stopped": False, "exit": "settled"}  # fmt: skip


def test_the_result_is_one_the_queue_can_record():
    rows = [_row(f"2019-01-{d:02d}") for d in range(2, 9)]
    doc = json.loads(
        json.dumps(m.result_doc({"hold": rows}, m.unpriced([r["date"] for r in rows], {})), default=str)
    )
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def _trades(tmp_path):
    weeks, near_p, zero_p = t146._small_store(tmp_path)
    near, zero = sqlite3.connect(near_p), sqlite3.connect(zero_p)
    try:
        with progress.Reporter("item147-replay") as rep:
            return weeks, m.trades(weeks, m.base.Stores(near, zero), rep, rate=lambda _d: 0.05)
    finally:
        near.close()
        zero.close()


def test_a_run_of_only_seen_weeks_judges_nothing_and_reports_them_beside(tmp_path):
    weeks, got = _trades(tmp_path)
    assert list(got["by_fill"]["model"][0]) == ["hold"]
    doc = json.loads(json.dumps(m.document(got, weeks, {weeks[0]["entry"]: 30.0}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["verdict"]["hold"] == "no verdict"
    assert doc["beside"]["seen_by_item146"]["n"] == 1


def test_the_study_does_not_go_quiet(tmp_path):
    weeks, near_p, zero_p = t146._small_store(tmp_path)
    with StallGuard(limit=5 * STEP) as guard:
        near, zero = sqlite3.connect(near_p), sqlite3.connect(zero_p)
        try:
            with progress.Reporter("item147-stall") as rep:
                m.trades(weeks, m.base.Stores(near, zero), rep, rate=lambda _d: 0.05)
        finally:
            near.close()
            zero.close()
    guard.assert_quiet()
