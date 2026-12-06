"""The kit's reported cut (`study.reported`): invented blocks and rows only."""

from __future__ import annotations

from cherrypick.backtest.study import reported
from cherrypick.backtest.study import rule as kit_rule

SPLITS = ["2025-01-01"]
#: The kit's block as `rule.evaluate` writes it: a failed design leaves the holdout not read.
BLOCK = {
    "arms": {
        "loses": {"parts": [{"verdict": "fail"}, {"verdict": kit_rule.NOT_READ}]},
        "earns": {"parts": [{"verdict": "pass"}, {"verdict": "fail"}]},
    }
}
ROWS = [{"date": d, "net": 1.0} for d in ("2024-06-03", "2024-12-31", "2025-01-01", "2025-06-30")]


def test_a_failed_design_leaves_its_holdout_out_and_a_passed_one_reports_both_parts():
    parts = reported.read_parts(BLOCK)
    assert parts == {"loses": {0}, "earns": {0, 1}}
    assert [r["date"] for r in reported.only_read(ROWS, parts["loses"], SPLITS)] == [
        "2024-06-03",
        "2024-12-31",
    ]
    assert reported.only_read(ROWS, parts["earns"], SPLITS) == ROWS


def test_a_run_with_no_split_is_one_part_and_reported_whole():
    parts = reported.read_parts({"arms": {"a": {"parts": [{"verdict": "fail"}]}}})
    assert reported.only_read(ROWS, parts["a"], []) == ROWS


def test_a_day_falls_in_the_part_its_date_reaches():
    assert [reported.part_of(r["date"], SPLITS) for r in ROWS] == [0, 0, 1, 1]
