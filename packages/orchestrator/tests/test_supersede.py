"""A closed study names the item that replaced it (`superseded_by`), and the board says which studies
are judged on their forward block (`judged_on`)."""

from __future__ import annotations

from datetime import datetime

import pytest

from cherrypick.orchestrator import hypotheses
from cherrypick.orchestrator import studycard as sc
from cherrypick.orchestrator import verdictstore as vs

ROWS = [
    {"id": 69, "study": "item69", "status": "declared", "outcome": None},
    {"id": 89, "study": "item89", "status": "failed", "outcome": "fail: kept", "results": ["{home}/a.json"]},
    {"id": 112, "study": "item112", "status": "declared", "outcome": None},
    {"id": 121, "study": "item121", "status": "declared", "outcome": None},
]
WHY = "the weekly-put automations carry the trade"
WHEN = datetime(2026, 12, 13, 10, 0, tzinfo=vs.ET)


def _row(study):
    return next(r for r in hypotheses.load()["hypotheses"] if r["study"] == study)


def _problems(rows):
    return [p for p in hypotheses.check({"hypotheses": rows}, plan=False) if "superseded_by" in p]


def test_a_declared_row_is_retired_and_replaced_in_one_write(isolated_register, register_rows):
    register_rows(ROWS)
    out = vs.supersede("item69", 121, WHY, retire=True, now=WHEN)
    row = _row("item69")
    assert row["status"] == "retired"
    assert row["superseded_by"] == {"by": 121, "on": "2026-12-13", "why": WHY}
    assert out["superseded_by"] == row["superseded_by"]
    assert row["outcome"] is None, "the outcome is the decision of record, never rewritten"
    backups = list(hypotheses.register_path().parent.glob("hypotheses.*-pre-supersede.json"))
    assert len(backups) == 1, "the register is backed up before the write"


def test_a_finished_row_takes_a_successor_without_retiring(isolated_register, register_rows):
    register_rows(ROWS)
    vs.supersede("item89", 121, "re-declared as a new item", now=WHEN)
    assert _row("item89")["status"] == "failed"
    assert _row("item89")["superseded_by"]["by"] == 121


def test_the_supersede_refusals(isolated_register, register_rows):
    register_rows(ROWS)
    with pytest.raises(vs.Refused, match="still open"):
        vs.supersede("item69", 121, "words")
    with pytest.raises(vs.Refused, match="only a declared row"):
        vs.supersede("item89", 121, "words", retire=True)
    with pytest.raises(vs.Refused, match="itself"):
        vs.supersede("item89", 89, "words")
    with pytest.raises(vs.Refused, match="no register row for item 140"):
        vs.supersede("item89", 140, "words")
    with pytest.raises(vs.Refused, match="no register row for item99"):
        vs.supersede("item99", 121, "words")
    for figure in ("replaced by item 121", "cost $5", " "):
        with pytest.raises(vs.Refused, match="words only"):
            vs.supersede("item89", 121, figure)
    vs.supersede("item89", 121, "re-declared")
    with pytest.raises(vs.Refused, match="replaced already"):
        vs.supersede("item89", 69, "again")


def test_a_cycle_is_refused(isolated_register, register_rows):
    register_rows(
        [
            {**ROWS[1], "superseded_by": {"by": 112, "on": "2026-12-13", "why": "x"}},
            {**ROWS[2], "status": "failed"},
        ]
    )
    with pytest.raises(vs.Refused, match="cycle"):
        vs.supersede("item112", 89, "words")


def test_undo_removes_the_mark_and_keeps_the_status(isolated_register, register_rows):
    register_rows(ROWS)
    vs.supersede("item69", 121, "words", retire=True)
    out = vs.unsupersede("item69")
    assert "superseded_by" not in _row("item69") and _row("item69")["status"] == "retired"
    assert out["superseded_by"] is None
    with pytest.raises(vs.Refused, match="not replaced"):
        vs.unsupersede("item69")


@pytest.mark.parametrize(
    "mark, why",
    [
        (121, "superseded_by must be"),
        ({"by": "121", "on": "2026-12-13", "why": "x"}, "superseded_by must be"),
        ({"by": 121, "on": "13 Dec", "why": "x"}, "superseded_by must be"),
        ({"by": 121, "on": "2026-12-13", "why": " "}, "superseded_by must be"),
        ({"by": 89, "on": "2026-12-13", "why": "x"}, "names the row itself"),
        ({"by": 121, "on": "2026-12-13", "why": "it lost $4 a week"}, "superseded_by must be"),
        ({"by": 140, "on": "2026-12-13", "why": "x"}, "names no register row"),
    ],
)
def test_the_check_refuses_a_bad_mark(mark, why):
    rows = [{**ROWS[1], "superseded_by": mark}, ROWS[3]]
    assert any(why in p for p in _problems(rows)), _problems(rows)


def test_the_check_refuses_a_mark_on_an_open_row_and_a_cycle():
    mark = {"on": "2026-12-13", "why": "x"}
    open_row = [{**ROWS[0], "superseded_by": {**mark, "by": 121}}, ROWS[3]]
    assert any("still open" in p for p in _problems(open_row))
    cycle = [
        {**ROWS[1], "superseded_by": {**mark, "by": 112}},
        {**ROWS[2], "status": "failed", "superseded_by": {**mark, "by": 89}},
    ]
    assert any("cycle" in p for p in _problems(cycle))
    good = [{**ROWS[1], "superseded_by": {**mark, "by": 121}}, ROWS[3]]
    assert _problems(good) == []


@pytest.mark.parametrize(
    "extra, judged",
    [
        ({"forward": {"x": 1}, "scripts": []}, "forward"),
        ({"forward": {"x": 1}, "scripts": ["s.py"]}, "replay+forward"),
        ({"scripts": ["s.py"]}, "replay"),
        ({"retest_forward": {"x": 1}, "scripts": ["s.py"]}, "replay"),
    ],
)
def test_the_board_says_what_a_study_is_judged_on(extra, judged):
    row = {**ROWS[3], **extra}
    out = hypotheses.board({"hypotheses": [row]}, [], lambda p: (None, None))["rows"]
    assert out[0]["judged_on"] == judged


def test_the_board_carries_the_successor_both_ways():
    mark = {"by": 121, "on": "2026-12-13", "why": "x"}
    rows = [
        {**ROWS[0], "status": "retired", "superseded_by": mark},
        {**ROWS[2], "status": "retired", "superseded_by": mark},
        ROWS[3],
    ]
    out = {r["id"]: r for r in hypotheses.board({"hypotheses": rows}, [], lambda p: (None, None))["rows"]}
    assert out[69]["superseded_by"] == mark
    assert out[121]["superseded_by"] is None
    assert out[121]["supersedes"] == [69, 112]
    assert out[69]["supersedes"] == []


def test_a_replaced_row_waits_on_nothing_and_names_its_successor():
    row = {**ROWS[0], "status": "retired", "superseded_by": {"by": 121, "on": "2026-12-13", "why": "x"}}
    assert sc.waiting_on(row, []) == {"on": "nothing", "line": "Replaced by item 121."}
    failed = {**ROWS[1], "superseded_by": {"by": 121, "on": "2026-12-13", "why": "x"}}
    assert sc.waiting_on(failed, [])["line"] == "Replaced by item 121."
    plain = {**ROWS[0], "status": "retired"}
    assert sc.waiting_on(plain, [])["line"] == "Retired without a run."
