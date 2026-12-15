"""An observation's writers (`study.observation`): invented rows only."""

from __future__ import annotations

import json

import pytest
from cherrypick.core import observationresult

from cherrypick.backtest.study import observation as kit_obs
from cherrypick.backtest.study import rows as kit_rows

RULE = {
    "t_bar": 2.0,
    "min_n": 3,
    "tail": {"per_year": "sample", "resamples": 50, "seed": 9},
    "delta": True,
    "splits": [],
}
OBS = {"replays": {"r_hold": {"study": "item9001", "arm": "hold"}}, "already_read": ""}
WINDOWS = [
    {"key": "early", "from": "2020-01-02", "through": "2020-01-31"},
    {"key": "late", "from": "2020-02-03", "through": "2020-02-28"},
]


def row(day: str, net: float = 1.0) -> dict:
    return {
        "date": day,
        "net": net,
        "cost": 0.1,
        "bp": 100.0,
        "days": 1,
        "rate": 0.0,
        "financed": 0.0,
        "credit": 1.0,
        "how": "held",
        "extra": "not written",
    }


ARMS = {"r_hold": [row("2020-01-06"), row("2020-02-04")], "own": [row("2020-01-07", -2.0)]}


def test_the_result_is_in_the_observation_shape():
    doc = json.loads(
        json.dumps(
            kit_obs.result_doc(
                rule=RULE, observation=OBS, arms=ARMS, inputs="fp", beside={"licence": "local"}
            )
        )
    )
    assert observationresult.problems(doc, RULE, OBS) == []
    assert doc["arms"] == {"r_hold": {"n": 2}, "own": {"n": 1}}
    assert doc["inputs"] == "fp" and doc["licence"] == "local"


def test_nothing_beside_the_result_may_carry_a_verdict():
    with pytest.raises(ValueError, match="verdict"):
        kit_obs.result_doc(rule=RULE, observation=OBS, arms=ARMS, inputs="fp", beside={"verdict": "pass"})


def test_the_rows_file_judges_no_window():
    out = kit_obs.lines(study="item9002", inputs="fp", by_fill={"model": ARMS, "mid": ARMS}, windows=WINDOWS)
    head, body = out[0], out[1:]
    assert "verdict_fill" not in head
    assert head["fills"] == ["model", "mid"]
    assert [w["judged"] for w in head["windows"]] == [False, False]
    assert len(body) == 6
    assert {(r["window"], r["arm"]) for r in body if r["fill"] == "model"} == {
        ("early", "r_hold"),
        ("late", "r_hold"),
        ("early", "own"),
    }
    assert set(body[0]) == {"window", "fill", "arm", *kit_rows.FIELDS}


def test_overlapping_windows_are_refused():
    over = [WINDOWS[0], {"key": "x", "from": "2020-01-30", "through": "2020-02-10"}]
    with pytest.raises(ValueError, match="overlap"):
        kit_obs.lines(study="item9002", inputs="fp", by_fill={"model": ARMS}, windows=over)


def test_a_row_outside_every_window_is_refused():
    with pytest.raises(ValueError, match="outside every window"):
        kit_obs.lines(
            study="item9002", inputs="fp", by_fill={"model": {"own": [row("2021-05-03")]}}, windows=WINDOWS
        )


def test_write_result_writes_a_smoke_apart_and_prints_no_verdict(tmp_path, capsys):
    doc = kit_obs.result_doc(rule=RULE, observation=OBS, arms=ARMS, inputs="fp")
    assert kit_obs.write_result(doc, smoke=True, results=tmp_path) == 0
    smoke = json.loads((tmp_path / "smoke.json").read_text(encoding="utf-8"))
    assert smoke["smoke"] is True and "verdict" not in smoke
    assert observationresult.problems(smoke, RULE, OBS) == []
    line = json.loads(capsys.readouterr().out)
    assert line == {"written": str(tmp_path / "smoke.json"), "observation": True}
    kit_obs.write_result(doc, smoke=False, results=tmp_path)
    assert "smoke" not in json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
