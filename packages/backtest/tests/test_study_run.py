"""The study kit's run helpers: what a study's `study` step does the same way (study/run.py)."""

from __future__ import annotations

import json

import pytest
from cherrypick.core import progress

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
