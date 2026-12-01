"""The kit's holdout gate (`study.holdout`): invented design results only."""

from __future__ import annotations

import json

import pytest

from cherrypick.backtest.study import holdout

DESIGN = ("2016-01-01", "2021-12-31")


def _write(tmp_path, **doc):
    p = tmp_path / "study-2016-01-01-2021-12-31.json"
    p.write_text(json.dumps({"window": list(DESIGN), **doc}), encoding="utf-8")
    return p


@pytest.mark.parametrize(
    "doc",
    [
        {"verdict": "pass"},
        {"verdict": {"a": "pass", "b": "PASS"}},
        {"verdict": {"a": {"verdict": "pass"}}},
        {"verdicts": {"a": "pass", "b": "pass"}},
    ],
)
def test_every_arm_passing_in_any_shape_opens_the_holdout(tmp_path, doc):
    assert holdout.refusal(_write(tmp_path, **doc), DESIGN) is None


@pytest.mark.parametrize(
    "doc, why",
    [
        # One arm's pass would show the failed arms' holdout, since the run writes every arm.
        ({"verdicts": {"a": "fail", "b": "pass"}}, "only some arms passed"),
        ({"verdict": {"a": {"verdict": "pass"}, "b": {"verdict": "no verdict"}}}, "only some arms passed"),
        ({"verdict": "fail"}, "did not pass"),
        ({"verdict": "no verdict"}, "did not pass"),
        ({"verdicts": {"a": "fail", "b": "no verdict"}}, "did not pass"),
        ({"verdicts": {}}, "its verdict: none"),
    ],
)
def test_a_design_without_a_pass_refuses_the_holdout(tmp_path, doc, why):
    assert why in holdout.refusal(_write(tmp_path, **doc), DESIGN)


def test_a_missing_unreadable_or_other_window_result_refuses(tmp_path):
    assert "run the design window first" in holdout.refusal(tmp_path / "absent.json", DESIGN)
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    assert "cannot be read" in holdout.refusal(bad, DESIGN)
    other = tmp_path / "other.json"
    other.write_text(
        json.dumps({"window": ["2016-01-01", "2019-12-31"], "verdict": "pass"}), encoding="utf-8"
    )
    assert "not the declared design window" in holdout.refusal(other, DESIGN)
