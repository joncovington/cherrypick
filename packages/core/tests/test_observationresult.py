"""An observation's result shape (`core.observationresult`): invented rules and results only."""

from __future__ import annotations

import pytest

from cherrypick.core import observationresult as obs

RULE = {
    "t_bar": 2.0,
    "min_n": 30,
    "tail": {"per_year": "sample", "resamples": 500, "seed": 7},
    "delta": True,
    "splits": [],
}
OBS = {
    "replays": {"a_hold": {"study": "item9001", "arm": "hold"}},
    "already_read": "item 9001 judged these sessions",
}


def doc(**over):
    base = {"rule": RULE, "observation": OBS, "inputs": "fp", "arms": {"a_hold": {"n": 12}, "own": {"n": 3}}}
    return {**base, **over}


def test_a_result_in_the_shape_has_no_problems():
    assert obs.problems(doc(), RULE, OBS) == []


def test_a_smoke_in_the_shape_has_no_problems():
    assert obs.problems(doc(smoke=True), RULE, OBS) == []


def test_the_echoes_must_be_the_declared_literals():
    assert "the result's rule is not the declared rule" in obs.problems(
        doc(rule={**RULE, "t_bar": 3.0}), RULE, OBS
    )
    assert "the result does not echo the declared observation" in obs.problems(
        {k: v for k, v in doc().items() if k != "observation"}, RULE, OBS
    )
    other = {**OBS, "already_read": ""}
    assert "the result's observation is not the declared observation" in obs.problems(
        doc(observation=other), RULE, OBS
    )


def test_every_arm_carries_a_whole_count():
    got = obs.problems(doc(arms={"a_hold": {"n": 1.5}, "own": {}}), RULE, OBS)
    assert "arm a_hold: its n is not a count of trades" in got
    assert "arm own: its n is not a count of trades" in got


@pytest.mark.parametrize(
    "bad",
    [
        {"verdict": {"a_hold": "fail"}},
        {"arms": {"a_hold": {"n": 12, "verdict": "pass"}, "own": {"n": 3}}},
        {"arms": {"a_hold": {"n": 12, "parts": []}, "own": {"n": 3}}},
        {"arms": {"a_hold": {"n": 12}, "own": {"n": 3, "why": "x"}}},
        {"reported": {"own": {"deep": {"verdict": "pass"}}}},
    ],
)
def test_no_verdict_parts_or_why_anywhere(bad):
    assert any("verdict, parts or why" in p for p in obs.problems(doc(**bad), RULE, OBS))


def test_every_replaying_arm_is_an_arm_of_the_result():
    o = {**OBS, "replays": {"gone": {"study": "item9001", "arm": "hold"}}}
    assert "replays names gone, not an arm of the result" in obs.problems(doc(observation=o), RULE, o)


@pytest.mark.parametrize("line", ["two\nlines", "mean 12.5 a trade", "lost $40", 7])
def test_already_read_is_one_line_of_words(line):
    o = {**OBS, "already_read": line}
    assert any("already_read" in p for p in obs.problems(doc(observation=o), RULE, o))


def test_a_date_in_already_read_is_words():
    o = {**OBS, "already_read": "read by item 9001 from 2020-01-02 to 2022-05-13"}
    assert obs.problems(doc(observation=o), RULE, o) == []


@pytest.mark.parametrize(
    "rule", [{**RULE, "splits": ["2024-01-02"]}, {**RULE, "coverage": 0.9}, {**RULE, "splits": "yearly"}]
)
def test_the_reading_rule_has_no_split_coverage_or_years(rule):
    assert any("reading rule" in p for p in obs.problems(doc(rule=rule), rule, OBS))


@pytest.mark.parametrize(
    "replays",
    [
        {"a_hold": {"study": "122", "arm": "hold"}},
        {"a_hold": {"study": "item9001"}},
        {"a_hold": "item9001/hold"},
    ],
)
def test_a_replay_names_a_study_slug_and_an_arm(replays):
    o = {**OBS, "replays": replays}
    assert any("replays" in p for p in obs.problems(doc(observation=o), RULE, o))


SOURCE = """
RULE = {"t_bar": 2.0, "min_n": 30, "tail": {"per_year": "sample", "resamples": 500, "seed": 7}, "delta": True,
        "splits": []}
OBSERVATION = {"replays": {"a_hold": {"study": "item9001", "arm": "hold"}},
               "already_read": "item 9001 judged these sessions"}
"""


def test_declared_reads_both_literals_without_running_the_script():
    rule, o = obs.declared(SOURCE + "\nraise SystemExit('never run')\n")
    assert rule == RULE and o == OBS
    assert obs.declares_observation(SOURCE) and not obs.declares_observation("RULE = {}\n")


@pytest.mark.parametrize(
    "source,words",
    [
        ("RULE = {}\n", "declares no OBSERVATION"),
        ("OBSERVATION = {}\n", "declares no RULE"),
        ("RULE = {}\nOBSERVATION = dict()\n", "OBSERVATION is not a literal"),
        ("RULE = (\n", "does not parse"),
    ],
)
def test_declared_refuses_with_words(source, words):
    with pytest.raises(obs.Unrecordable, match=words):
        obs.declared(source)
