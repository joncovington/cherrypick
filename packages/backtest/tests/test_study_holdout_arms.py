"""The kit's per-arm holdout gate (`study.holdout_arms`): invented design results only."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from cherrypick.backtest.study import holdout_arms

ARMS = ("a", "b", "c")


@pytest.mark.parametrize(
    "doc",
    [
        {"arms": {"a": {"verdict": "fail"}, "b": {"verdict": "PASS"}, "c": {"verdict": "no verdict"}}},
        {"verdict": {"a": "fail", "b": "pass"}},
        {"verdicts": {"a": "fail", "b": "pass", "c": "fail"}},
        {"windows": {"design": {"arms": {"b": {"verdict": "pass"}}}}},
    ],
)
def test_only_the_arms_whose_design_passed_are_handed_on(doc):
    assert holdout_arms.passed(doc, ARMS) == ["b"]


def test_no_result_or_no_pass_hands_on_none():
    assert holdout_arms.passed(None, ARMS) == []
    assert holdout_arms.passed({}, ARMS) == []
    assert holdout_arms.passed({"verdict": "pass"}, ARMS) == [], "a single word names no arm"


def test_a_pass_in_one_table_and_a_fail_in_another_passes_nothing_for_that_arm():
    doc = {"arms": {"a": {"verdict": "pass"}, "b": {"verdict": "pass"}}, "verdicts": {"a": "fail"}}
    assert holdout_arms.passed(doc, ARMS) == ["b"]


def test_words_are_read_lower_cased_and_stripped():
    # Item 40's own copy compares exactly; the studies write lower case, so the two agree on their files.
    assert holdout_arms.passed({"verdicts": {"a": " Pass ", "b": "PASS"}}, ARMS) == ["a", "b"]


def test_the_order_is_the_studys_own():
    doc = {"verdicts": {"c": "pass", "a": "pass"}}
    assert holdout_arms.passed(doc, ARMS) == ["a", "c"]


def test_it_agrees_with_item_40s_own_copy():
    spec = importlib.util.spec_from_file_location(
        "flies_item40", Path(__file__).resolve().parents[1] / "scripts" / "flies_item40.py"
    )
    i40 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(i40)
    arms = list(i40.ARMS)
    doc = {"windows": {"design": {"arms": {arms[0]: {"verdict": "fail"}, arms[-1]: {"verdict": "pass"}}}}}
    assert holdout_arms.passed(doc, arms) == i40.holdout_arms(doc)
