"""The study kit's run helpers: what a study's `study` step does the same way (study/run.py)."""

from __future__ import annotations

import json

import pytest
from cherrypick.core import progress, studyresult

from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run


@pytest.mark.parametrize("smoke, job", [(True, "item78-smoke"), (False, "item78-study")])
def test_the_reporter_is_named_for_the_item_and_for_a_smoke_or_the_whole_study(smoke, job):
    # One Reporter a test: it writes its file's path into the environment.
    with study_run.reporter(78, smoke=smoke) as rep:
        rep.split("sessions", ["SPY"], unit="days")
    assert [v["job"] for v in progress.read_all()] == [job]


def _arms():
    return {"a": [{"date": "2023-05-01", "net": 1.0}, {"date": "2025-05-01", "net": 2.0}]}


def test_what_is_reported_covers_only_the_parts_the_verdict_read():
    block = {
        "arms": {
            "a": {"parts": [{"verdict": "pass"}, {"verdict": kit_rule.NOT_READ}]},
        }
    }
    seen = []
    out = study_run.reported_beside(
        block, _arms(), ["2024-01-01"], lambda rows: seen.append(rows) or len(rows)
    )
    assert out == {"a": 1}
    assert [r["date"] for r in seen[0]] == ["2023-05-01"]  # the holdout the verdict left unread is absent


def test_a_part_the_verdict_read_is_reported_with_the_rest():
    block = {"arms": {"a": {"parts": [{"verdict": "pass"}, {"verdict": "pass"}]}}}
    assert study_run.reported_beside(block, _arms(), ["2024-01-01"], len) == {"a": 2}


def test_a_result_is_written_beside_the_others_and_its_path_and_verdict_are_printed(tmp_path, capsys):
    assert study_run.write_result({"verdict": "fail", "item": 78}, smoke=False, results=tmp_path) == 0
    doc = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert doc == {"verdict": "fail", "item": 78}
    assert json.loads(capsys.readouterr().out) == {
        "written": str(tmp_path / "results.json"),
        "verdict": "fail",
    }


def test_a_smoke_is_marked_for_the_queue_and_goes_to_its_own_file(tmp_path, capsys):
    study_run.write_result({"verdict": "pass", "arms": {}}, smoke=True, results=tmp_path)
    doc = json.loads((tmp_path / "smoke.json").read_text(encoding="utf-8"))
    assert doc["smoke"] is True and doc["verdict"] == "smoke"  # the queue's and the register's reading
    assert not (tmp_path / "results.json").exists()
    assert json.loads(capsys.readouterr().out)["verdict"] == "smoke"


def test_an_explicit_path_wins(tmp_path):
    target = tmp_path / "elsewhere.json"
    study_run.write_result({"verdict": "fail"}, smoke=False, results=tmp_path / "unused", out=str(target))
    assert target.exists()


def test_a_missing_folder_is_made_rather_than_the_verdict_lost(tmp_path):
    target = tmp_path / "new" / "dir" / "x.json"
    study_run.write_result({"verdict": "fail"}, smoke=False, results=tmp_path, out=str(target))
    assert target.exists()


def _part(verdict, **more):
    return {"from": more.pop("frm", None), "before": None, "n": 3, "verdict": verdict, **more}


@pytest.mark.parametrize(
    "parts, word, why",
    [
        ([_part("pass")], "pass", "the design part passed the declared bars"),
        (
            [_part("pass"), _part("pass", frm="2022-01-01")],
            "pass",
            "every part read passed the declared bars",
        ),
        ([_part("fail", failed=["capital", "holm"])], "fail", "the design part failed on capital, holm"),
        (
            [_part("pass"), _part("fail", frm="2022-01-01", failed=["tail"]), _part(kit_rule.NOT_READ)],
            "fail",
            "the holdout from 2022-01-01 failed on tail",
        ),
        ([_part("no verdict", why=kit_rule.UNPRICED)], "no verdict", f"the design part: {kit_rule.UNPRICED}"),
        (
            [_part("no verdict", bars={"capital": {"verdict": "no verdict", "why": "3 trades, under 80"}})],
            "no verdict",
            "the design part: 3 trades, under 80",
        ),
        ([_part("no verdict")], "no verdict", "the design part: too little to judge"),
    ],
)
def test_each_arm_says_in_one_line_why_it_got_its_word(parts, word, why):
    block = {"arms": {"a": {"n": 3, "parts": parts, "verdict": word}}, "verdict": {"a": word}}
    out = study_run.with_reasons(block)
    assert out["arms"]["a"]["why"] == why
    assert "why" not in block["arms"]["a"]  # the block handed in is left as it was


def test_the_kits_block_with_its_reasons_is_a_result_the_queue_can_record():
    rule = {
        "t_bar": 2.0,
        "min_n": 5,
        "tail": {"per_year": 12, "resamples": 50, "seed": 1},
        "delta": False,
        "splits": [],
    }
    rows = [
        {"date": f"2024-0{m}-02", "net": 1.0 + m, "bp": 100.0, "days": 30, "rate": 0.0} for m in range(1, 4)
    ]
    block = study_run.with_reasons(kit_rule.evaluate(rule, {"a": rows}))
    assert studyresult.problems(block, rule) == []
    assert studyresult.problems(kit_rule.evaluate(rule, {"a": rows}), rule) == [
        "arm a: its why is not one line"
    ]
