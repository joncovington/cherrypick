"""The one result shape a study judges itself in (`core.studyresult`): invented results only."""

from __future__ import annotations

import json

import pytest

from cherrypick.core import studyresult as sr

RULE = {"t_bar": 2.0, "bands": (1, 2), "tail": {"seed": 7}, "splits": ["2020-01-01"]}


def _doc(**over) -> dict:
    doc = {
        "rule": RULE,
        "arms": {
            "a": {"n": 40, "verdict": "pass", "why": "both halves cleared the bar"},
            "b": {"n": 0, "verdict": "no verdict", "why": "no trades"},
        },
        "verdict": {"a": "pass", "b": "no verdict"},
    }
    doc.update(over)
    return json.loads(json.dumps(doc))  # as the queue reads it back: tuples are lists


def test_a_result_in_the_shape_gives_each_arms_word():
    assert sr.verdicts(_doc(), RULE) == {"a": "pass", "b": "no verdict"}


def test_the_rule_is_compared_as_written_to_json():
    # A tuple in the literal is a list once written; that is the same rule, not another.
    assert sr.problems(_doc(), RULE) == []
    assert sr.problems(_doc(rule={**RULE, "t_bar": 2.5}), RULE) == [
        "the result's rule is not the declared rule"
    ]


def test_a_result_without_the_rule_is_refused():
    doc = _doc()
    del doc["rule"]
    assert sr.problems(doc, RULE) == ["the result does not echo the declared rule"]


@pytest.mark.parametrize(
    "word", ["FAIL", "NO VERDICT", "no_verdict", "consistency: fail", {"verdict": "fail"}]
)
def test_only_the_three_words_are_verdicts(word):
    doc = _doc()
    doc["arms"]["a"]["verdict"] = word
    doc["verdict"]["a"] = word
    assert "arm a: its verdict is not one of pass, fail, no verdict" in sr.problems(doc, RULE)


@pytest.mark.parametrize("why", [None, "", "  ", "two\nlines", 3])
def test_each_arm_says_why_in_one_line(why):
    doc = _doc()
    doc["arms"]["b"]["why"] = why
    assert sr.problems(doc, RULE) == ["arm b: its why is not one line"]


@pytest.mark.parametrize("n", [None, -1, 2.0, True])
def test_each_arm_counts_its_trades(n):
    doc = _doc()
    doc["arms"]["a"]["n"] = n
    assert sr.problems(doc, RULE) == ["arm a: its n is not a count of trades"]


def test_the_verdict_names_each_arms_word():
    assert sr.problems(_doc(verdict={"a": "pass"}), RULE) == [
        "the result's verdict does not name each arm's word"
    ]
    assert sr.problems(_doc(verdict={"a": "fail", "b": "no verdict"}), RULE) == [
        "the result's verdict does not name each arm's word"
    ]


def test_a_smoke_is_judged_on_its_arms():
    # `write_result` makes a smoke's verdict "smoke"; its arms still carry the shape.
    assert sr.problems(_doc(smoke=True, verdict="smoke"), RULE) == []
    doc = _doc(smoke=True, verdict="smoke")
    doc["arms"]["a"]["why"] = ""
    assert sr.problems(doc, RULE) == ["arm a: its why is not one line"]


@pytest.mark.parametrize(
    "doc", [None, [], {"rule": RULE}, {"rule": RULE, "arms": {}}, {"rule": RULE, "arms": []}]
)
def test_a_result_without_arms_is_refused(doc):
    assert sr.problems(doc, RULE)


def test_an_arm_that_is_not_an_object_is_refused():
    doc = _doc()
    doc["arms"]["b"] = "fail"
    assert "arm b is not an object" in sr.problems(doc, RULE)


def test_verdicts_refuses_with_every_problem():
    doc = _doc(rule=None)
    doc["arms"]["a"]["why"] = ""
    with pytest.raises(sr.Unrecordable, match="not the declared rule; arm a: its why"):
        sr.verdicts(doc, RULE)


SCRIPT = '''"""A study."""
import json

RULE = {"t_bar": 2.0, "bands": (1, 2), "tail": {"seed": 7}, "splits": ["2020-01-01"]}
CHAIN = ()
'''


def test_the_declared_rule_is_read_from_the_source_never_run():
    assert sr.declared_rule(SCRIPT) == sr.as_written(RULE)
    assert sr.declared_rule(SCRIPT.replace("RULE =", "FORECAST_RULE =")) == sr.as_written(RULE)
    assert sr.declared_rule("RULE: dict = {'t_bar': 1}\n") == {"t_bar": 1}


@pytest.mark.parametrize(
    "source, said",
    [
        ("CHAIN = ()\n", "the script declares neither RULE nor FORECAST_RULE"),
        (SCRIPT + "FORECAST_RULE = {}\n", "the script declares both RULE and FORECAST_RULE"),
        ("RULE = dict(t_bar=2)\n", "RULE is not a literal"),
        ("RULE = {\n", "the script does not parse"),
        ("def f():\n    RULE = {}\n", "the script declares neither RULE nor FORECAST_RULE"),
    ],
)
def test_a_script_without_one_literal_rule_is_refused(source, said):
    with pytest.raises(sr.Unrecordable, match=said):
        sr.declared_rule(source)


def test_only_a_result_marked_smoke_throughout_is_judged_as_a_smoke():
    # `smoke: true` beside a verdict that is not "smoke" is no smoke: its verdict must name each arm.
    assert sr.problems(_doc(smoke=True, verdict={"a": "fail", "b": "no verdict"}), RULE) == [
        "the result's verdict does not name each arm's word"
    ]
