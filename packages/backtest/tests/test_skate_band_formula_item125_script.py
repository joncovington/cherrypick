"""Item 125's script (skate_band_formula_item125.py): invented trades only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest
from cherrypick.core import progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "skate_band_formula_item125", Path(__file__).resolve().parents[1] / "scripts" / "skate_band_formula_item125.py"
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


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


@pytest.mark.skip(reason="item 125: write the replay's tests on invented trades")
def test_the_replay():
    raise AssertionError


def _small_store(tmp_path):
    """Many rows under few sessions, so a scan of the store costs far more than a seek: write them to a
    SQLite file under `tmp_path` and return `(inputs, path_to_the_file)`. Do not open the file here: the
    test opens it under the guard, and a connection opened before the guard counts nothing."""
    raise NotImplementedError("item 125: build the small invented store the stall test runs `trades` on")


def test_the_study_does_not_go_quiet(tmp_path):
    # Fails until `_small_store` is written: a study that cannot show it reports as it goes is not done.
    inputs, db = _small_store(tmp_path)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item125-stall") as rep:
                m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()
