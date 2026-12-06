"""A history pass under the yearly rule is recorded `provisional` (#1771): its own register status,
never a pass until the sessions after its declaration confirm it, never counted by the false-pass
check, and kept apart from the older `is_provisional`, which reads the word in an outcome's text."""

from __future__ import annotations

from datetime import date

import pytest

from cherrypick.orchestrator import hypotheses as hy
from cherrypick.orchestrator import studycard as sc
from cherrypick.orchestrator import studytimes as st
from cherrypick.orchestrator import verdictdraft as vd
from cherrypick.orchestrator import verdictstore as vs

YEARLY = {
    "t_bar": 2.0, "min_n": 80, "tail": {}, "delta": False, "splits": "yearly",
    "years": {"declared": "2026-12-07", "min_trades": 20, "baseline": "control",
              "forward": {"sessions": 40, "min_trades": 10, "kill_z": -2.0, "drift_z": -1.0}},
}  # fmt: skip
LISTED = {
    "t_bar": 2.0,
    "min_n": 80,
    "holdout_min_n": 30,
    "tail": {},
    "delta": False,
    "splits": ["2025-07-01"],
}
RESULT = "{home}/data/backtest/results/research/item90/results.json"


def _years(beat=4, counted=6, hard=0, hard_beat=0, base=False):
    return {
        "counted": counted, "above_zero": beat, "beat_bills": beat, "hard": hard, "hard_beat": hard_beat,
        "majority": 2 * beat > counted, "hard_half": None if base or not hard else 2 * hard_beat >= hard,
    }  # fmt: skip


def _arm(word, history="pass", failed=None, **years):
    hist = {"verdict": history, "failed": failed or [], "bars": {}}
    arm = {"n": 300, "history": hist, "years": _years(**years), "parts": [], "verdict": word}
    if word == "fail" and history == "pass":
        arm["failed"] = ["years"]
    return arm


def yearly_doc(**arms):
    return {
        "rule": YEARLY,
        "splits": ["2021-01-01", "2026-12-07"],
        "arms": arms,
        "verdict": {a: b["verdict"] for a, b in arms.items()},
    }


# --- the register -----------------------------------------------------------------------------------


def test_provisional_is_a_status_and_a_recorded_one_names_its_results():
    assert "provisional" in hy.STATUSES and "provisional" not in hy.VERDICTS
    row = {"id": 90, "study": "item90", "status": "provisional", "legacy": True, "results": [RESULT]}
    assert not any("status" in p for p in hy.check({"hypotheses": [row]}))
    new = {"id": 90, "study": "item90", "status": "provisional", "results": []}
    assert any("names its result files" in p for p in hy.check({"hypotheses": [new]}))


def test_a_provisional_row_whose_result_still_says_not_yet_run_disagrees():
    row = {"status": "provisional"}
    assert hy._result_problems(row, "row 90", "pending") != []
    assert hy._result_problems(row, "row 90", "recorded") == []


def test_a_provisional_row_is_finished_on_the_board_and_not_read_as_the_older_provisional():
    row = {
        "id": 90,
        "study": "item90",
        "title": "x",
        "status": "provisional",
        "outcome": "history pass: a pass",
    }
    out = hy.board({"hypotheses": [row]}, [], lambda p: (None, None))
    got = out["rows"][0]
    assert got["group"] == "finished" and got["status"] == "provisional" and got["provisional"] is False


def test_the_false_pass_count_leaves_provisional_rows_out_of_both_counts():
    rows = [{"id": i, "study": f"item{i}", "status": s, "structure": "x"}
            for i, s in enumerate(["passed", "failed", "provisional", "provisional"], start=1)]  # fmt: skip
    out = hy.false_passes({"hypotheses": rows}, alpha=0.05)
    assert out["overall"]["judged"] == 2 and out["overall"]["passed"] == 1
    assert out["families"]["x"]["passed_ids"] == [1]


def test_a_provisional_row_is_neither_retested_yearly_nor_retested_forward_as_a_pass():
    row = {"id": 90, "study": "item90", "status": "provisional",
           "retest": {"kind": "script", "args": []},
           "retest_forward": {"script": "s.py", "steps": []}}  # fmt: skip
    plan = hy.retest_plan({"hypotheses": [row]}, 2027)
    assert plan["queue"] == [] and "item90" not in plan["needs_recipe"]
    fwd = hy.forward_plan({"hypotheses": [row]}, date(2027, 1, 4), results_for=lambda s: None)
    assert fwd["chains"] == {} and "item90" not in fwd["needs_recipe"]


def test_a_provisional_row_can_be_acted_on(isolated_register, register_rows):
    register_rows([{"id": 90, "study": "item90", "status": "provisional", "results": [RESULT]}])
    hy.act("item90", "declined", note="waits on its forward read")
    row = hy.load()["hypotheses"][0]
    assert row["acted"]["state"] == "declined"


# --- recording --------------------------------------------------------------------------------------


def test_a_yearly_pass_is_provisional_and_a_listed_pass_is_passed():
    assert vs.status_of({"a": "pass", "b": "fail"}, YEARLY) == "provisional"
    assert vs.status_of({"a": "fail"}, YEARLY) == "failed"
    assert vs.status_of({"a": "no verdict"}, YEARLY) == "no_verdict"
    assert vs.status_of({"a": "pass"}, LISTED) == "passed" and vs.status_of({"a": "pass"}) == "passed"


def test_a_provisional_outcome_says_history_pass_and_never_the_word_provisional():
    out = vs.outcome_of({"a": "pass", "b": "fail"}, YEARLY)
    assert out.startswith("history pass: a pass; b fail") and "provisional" not in out.lower()
    assert hy.is_provisional({"status": "provisional", "outcome": out}) is False


def test_a_finished_yearly_study_is_recorded_provisional_with_its_drafted_paragraph(
    isolated_register, register_rows, tmp_path, monkeypatch
):
    from cherrypick.core import home as core_home

    monkeypatch.setattr(core_home, "home", lambda: tmp_path)
    register_rows([{"id": 90, "study": "item90", "status": "declared", "outcome": None, "results": []}])
    doc = yearly_doc(control=_arm("pass", base=True), a=_arm("pass"))
    vs.record_finished(
        "item90", tmp_path / "data" / "item90" / "results.json", doc, item=90, by="queue task 7"
    )
    row = hy.load()["hypotheses"][0]
    assert row["status"] == "provisional" and row["outcome"].startswith("history pass:")
    md = hy.results_path("item90").read_text(encoding="utf-8")
    assert md.startswith("- **Result (") and "history pass" in md


def test_a_provisional_status_can_be_recorded_by_hand_and_only_from_declared(
    isolated_register, register_rows
):
    register_rows([
        {"id": 90, "study": "item90", "status": "declared", "outcome": None, "results": []},
        {"id": 91, "study": "item91", "status": "provisional", "outcome": "history pass: a pass",
         "results": [RESULT]},
    ])  # fmt: skip
    vs.record("item90", "provisional", "history pass: a pass, by the declared rule", RESULT, by="by hand")
    assert hy.load()["hypotheses"][0]["status"] == "provisional"
    with pytest.raises(vs.Refused, match="recorded already"):
        vs.record("item91", "passed", "pass: a pass, by the declared rule", RESULT, by="by hand")


# --- the draft --------------------------------------------------------------------------------------


def _draft(doc):
    return vd.draft(90, doc, day="2026-12-07", provisional=False, results_dir="~/.cherrypick/x/")


def test_a_yearly_draft_is_provisional_and_worded_in_years():
    d = _draft(yearly_doc(control=_arm("pass", base=True), a=_arm("pass"), b=_arm("fail", hard=2, beat=4)))
    assert d["status"] == "provisional" and d["figures"] == []
    p = d["paragraph"]
    assert p.startswith("- **Result (2026-12-07): history pass, `a`, `control`.**")
    assert "`a` passes the history's bars and beats bills in most of its years" in p
    assert "`b` passes the history's bars but does not beat bills in half its hard years" in p
    assert "the sessions after its declaration are read forward" in p
    assert "holdout" not in p and "design part" not in p


def test_a_yearly_arm_that_fails_its_history_or_its_majority_says_so():
    d = _draft(yearly_doc(
        control=_arm("pass", base=True),
        a=_arm("fail", history="fail", failed=["capital", "tail"]),
        b=_arm("fail", beat=3),
        c=_arm("no verdict", history="no verdict"),
    ))  # fmt: skip
    p = d["paragraph"]
    assert "`a` fails the capital bar" in p and "over the history" in p
    assert "`b` passes the history's bars but does not beat bills in most of its years" in p
    assert "`c` is no verdict" in p
    every_fail = _draft(yearly_doc(control=_arm("fail", beat=2, base=True), a=_arm("fail", beat=2)))
    assert every_fail["status"] == "failed"


# --- the card and the times -------------------------------------------------------------------------


def test_a_provisional_row_waits_on_its_forward_read_and_asks_no_decision_yet():
    row = {"id": 90, "study": "item90", "title": "x", "status": "provisional", "scripts": ["s.py"]}
    out = sc.waiting_on(row, [], today=date(2027, 1, 4))
    assert out == {
        "on": "forward",
        "line": "Its history passed: the sessions after its declaration confirm it.",
    }
    assert sc.needs_decision(row) is False and sc.awaiting_decision({"hypotheses": [row]}) == []


def test_a_provisional_row_has_a_recorded_date():
    history = [
        ("2026-12-01T10:00:00", {"hypotheses": [{"id": 90, "status": "declared"}]}),
        ("2026-12-07T10:00:00", {"hypotheses": [{"id": 90, "status": "provisional"}]}),
    ]
    dates = st.register_dates(history)
    assert dates[90]["recorded"].date() == date(2026, 12, 7)


def test_a_yearly_arm_with_no_counted_year_or_that_beats_bills_in_its_hard_years_says_so():
    d = _draft(yearly_doc(
        control=_arm("pass", base=True),
        a=_arm("pass", hard=2, hard_beat=2),
        b=_arm("no verdict", counted=0, beat=0),
    ))  # fmt: skip
    p = d["paragraph"]
    assert "`a` passes the history's bars and beats bills in most of its years, the hard ones included" in p
    assert "`b` is no verdict: no year held enough trades to count" in p


def test_a_yearly_study_that_judged_itself_is_recorded_provisional(
    isolated_register, register_rows, tmp_path, monkeypatch
):
    from cherrypick.core import home as core_home

    from cherrypick.orchestrator import studyautoqueue

    monkeypatch.setattr(core_home, "home", lambda: tmp_path)
    monkeypatch.setattr(studyautoqueue, "records_itself", lambda study: True)
    monkeypatch.setattr(vs, "declared_verdicts", lambda doc, script, root: {"a": "pass"})
    register_rows([{"id": 90, "study": "item90", "status": "declared", "outcome": None, "results": []}])
    doc = {
        "rule": YEARLY,
        "arms": {"a": {"n": 300, "verdict": "pass", "why": "it held"}},
        "verdict": {"a": "pass"},
    }
    vs.record_finished(
        "item90", tmp_path / "item90" / "results.json", doc, item=90, by="queue", script="s.py"
    )
    row = hy.load()["hypotheses"][0]
    assert row["status"] == "provisional" and row["outcome"].startswith("history pass:")
    assert hy.results_path("item90").read_text(encoding="utf-8").startswith("- **Result (")
    assert "history pass" in hy.results_path("item90").read_text(encoding="utf-8")


def test_a_yearly_arm_floored_by_unpriced_entries_says_so_and_the_older_word_stays_off():
    unpriced = _arm("no verdict", history="no verdict")
    unpriced["history"]["why"] = "too many entries unpriced"
    d = vd.draft(
        90, yearly_doc(control=_arm("pass", base=True), a=unpriced), day="2026-12-07", provisional=True,
        results_dir="~/.cherrypick/x/",
    )  # fmt: skip
    assert "`a` is no verdict: too many of its entries could not be priced" in d["paragraph"]
    assert not d["outcome"].startswith("provisional") and "2026-12-07, provisional" not in d["paragraph"]
    assert hy.is_provisional({"outcome": d["outcome"]}) is False


def test_a_provisional_row_acted_on_says_what_was_done():
    acted = {"state": "declined", "note": "waits on its forward read", "at": "2026-12-07T10:00:00"}
    row = {
        "id": 90,
        "study": "item90",
        "title": "x",
        "status": "provisional",
        "scripts": ["s.py"],
        "acted": acted,
    }
    on, line = sc.waiting_on(row, [], today=date(2027, 1, 4)).values()
    assert on == "nothing" and "Declined" in line
