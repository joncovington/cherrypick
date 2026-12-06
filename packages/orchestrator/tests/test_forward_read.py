"""A yearly study's forward read (#1771): each history-pass arm's window read against its history,
once, and the row's status set from it. Invented figures."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pytest
from cherrypick.core import home as core_home
from cherrypick.core.clock import ET

from cherrypick.orchestrator import forwardread as fr
from cherrypick.orchestrator import hypotheses as hy
from cherrypick.orchestrator import researchqueue as rq
from cherrypick.orchestrator import studycard as sc
from cherrypick.orchestrator import verdictstore as vs

YEARLY = {
    "t_bar": 2.0, "min_n": 80, "tail": {}, "delta": False, "splits": "yearly",
    "years": {"declared": "2026-12-07", "min_trades": 20, "baseline": "control",
              "forward": {"sessions": 40, "min_trades": 10, "kill_z": -2.0, "drift_z": -1.0}},
}  # fmt: skip
REF = {"mean": 0.002, "sd": 0.004, "n": 300}
#: Window means: about the history's (confirm), a little under it (drift), far under it (kill).
MEANS = {"confirm": 0.002, "drift": 0.0012, "kill": -0.002}
NOW = datetime(2027, 3, 1, 9, 0, tzinfo=ET)


def window(mean, n=40):
    # z = (mean - 0.002) / (0.004 / sqrt(40)): 0, about -1.3 and about -6.3.
    return {"through": "2027-02-05", "sessions": 40, "n": n, "values": [mean] * n}


def arm(verdict="pass", read=None):
    forward = {"from": "2026-12-07", "before": None, "n": 40, "verdict": "not read", "stored": 41}
    if read is not None:
        forward["window"] = window(MEANS[read])
    return {"n": 300, "verdict": verdict, "reference": REF, "parts": [{"n": 300}, forward]}


def doc(**arms):
    return {"rule": YEARLY, "arms": arms, "verdict": {a: b["verdict"] for a, b in arms.items()}}


# --- each arm ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("read", ["confirm", "drift", "kill"])
def test_a_closed_window_is_read_against_its_history_with_the_declared_zs(read):
    got = fr.arm_reads(doc(a=arm(read=read)))["a"]
    assert got == {"state": read, "through": "2027-02-05", "sessions": 40, "n": 40}


def test_a_window_above_its_history_with_a_mean_at_zero_or_under_drifts():
    low = {**REF, "mean": -0.001}
    a = {**arm(), "reference": low, "parts": [{}, {"window": window(0.0)}]}
    assert fr.arm_reads(doc(a=a))["a"]["state"] == "drift"


def test_the_declared_zs_are_the_ones_read():
    loose = {**YEARLY, "years": {**YEARLY["years"], "forward": {**YEARLY["years"]["forward"], "drift_z": -2.0,
                                                                  "kill_z": -9.0}}}  # fmt: skip
    got = fr.arm_reads({**doc(a=arm(read="drift")), "rule": loose})["a"]
    assert got["state"] == "confirm"


def test_an_open_window_collects_and_an_arm_whose_history_did_not_pass_is_not_read():
    got = fr.arm_reads(doc(a=arm(), b=arm("fail", read="kill"), c=arm("no verdict", read="kill")))
    assert got == {"a": {"state": "collecting"}}


# --- the row ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "states, row",
    [
        (["confirm"], "confirm"),
        (["kill"], "kill"),
        (["kill", "kill"], "kill"),
        (["confirm", "kill"], "confirm"),
        (["confirm", "collecting"], "collecting"),
        (["drift", "collecting"], "collecting"),
        (["collecting", "drift", "kill"], "collecting"),
        (["kill", "collecting"], "collecting"),
        (["confirm", "drift"], "drift"),
        (["drift", "kill"], "drift"),
        ([], "collecting"),
    ],
)
def test_the_row_waits_for_every_window_then_a_drift_is_the_users_and_one_confirm_passes(states, row):
    assert fr.row_state({f"a{i}": {"state": s} for i, s in enumerate(states)}) == row


def test_the_words_name_the_arms_and_carry_no_figure_and_not_the_older_word():
    reads = {"a": {"state": "confirm"}, "b": {"state": "kill"}, "c": {"state": "drift"}}
    said = {s: fr.outcome(reads, s) for s in ("confirm", "kill", "drift")}
    assert said["confirm"] == "confirmed forward: `a`; `b` ran clearly below its history"
    assert said["kill"] == "failed forward: `b` ran clearly below its history"
    assert "`c`" in said["drift"] and "decide" in said["drift"]
    assert fr.outcome({"a": {"state": "confirm"}}, "confirm") == "confirmed forward: `a`"
    assert not any(hy.FIGURE.search(w) or "provisional" in w for w in said.values())


# --- recording ---------------------------------------------------------------------------------------


def _out():
    return core_home.home() / "data/backtest/results/research/item90/forward-2027-03.json"


def _row(**kw):
    return {"id": 90, "study": "item90", "status": "provisional", "outcome": "history pass, `a`", **kw}


@pytest.mark.parametrize("read, status", [("confirm", "passed"), ("kill", "failed")])
def test_a_closed_read_sets_the_status_once_and_adds_its_words(register_rows, read, status):
    register_rows([_row()], results={"item90": "- **Result (2026-12-08):** history pass.\n"})
    rec = vs.read_forward("item90", _out(), doc(a=arm(read=read)), by="queue task 7", now=NOW)
    assert rec == {"study": "item90", "state": read, "recorded": True, "status": status}
    row = hy.load()["hypotheses"][0]
    assert row["status"] == status and row["outcome"].startswith("history pass, `a`; ")
    assert row["forward_read"]["state"] == read and row["forward_read"]["arms"]["a"]["state"] == read
    assert (
        row["forward_read"]["result"] == "{home}/data/backtest/results/research/item90/forward-2027-03.json"
    )
    assert (
        row["forward_read"]["at"] == "2027-03-01T09:00:00-05:00"
        and row["forward_read"]["by"] == "queue task 7"
    )
    text = hy.results_path("item90").read_text(encoding="utf-8")
    assert text.startswith("- **Result (2026-12-08):**") and "- **Forward read (2027-03-01):** " in text
    with pytest.raises(vs.Refused, match="not provisional"):
        vs.read_forward("item90", _out(), doc(a=arm(read=read)), by="again")


def test_a_drift_is_recorded_and_leaves_the_row_provisional_for_the_user(register_rows):
    register_rows([_row()], results={"item90": "- **Result (2026-12-08):** history pass.\n"})
    rec = vs.read_forward("item90", _out(), doc(a=arm(read="drift")), by="t", now=NOW)
    assert rec["recorded"] and rec["status"] == "provisional"
    row = hy.load()["hypotheses"][0]
    assert row["outcome"] == "history pass, `a`" and row["forward_read"]["state"] == "drift"
    assert "Forward read" not in hy.results_path("item90").read_text(encoding="utf-8")
    with pytest.raises(vs.Refused, match="recorded already"):
        vs.read_forward("item90", _out(), doc(a=arm(read="confirm")), by="again")


def test_an_open_window_writes_nothing(register_rows):
    register_rows([_row()])
    rec = vs.read_forward("item90", _out(), doc(a=arm(read="confirm"), b=arm()), by="t")
    assert rec == {"study": "item90", "state": "collecting", "recorded": False, "status": "provisional"}
    assert "forward_read" not in hy.load()["hypotheses"][0]


@pytest.mark.parametrize(
    "result, said",
    [
        (None, "not a yearly"),
        ({**doc(a=arm(read="confirm")), "smoke": True}, "not a yearly"),
        ({**doc(a=arm(read="confirm")), "rule": {**YEARLY, "splits": ["2025-01-01"]}}, "not a yearly"),
        ({"rule": YEARLY, "arms": {"a": {"verdict": "pass"}}}, "cannot be read"),
        ({"rule": YEARLY, "arms": [1]}, "cannot be read"),
        ({"rule": YEARLY, "arms": {"a": 5}}, "cannot be read"),
        ({"rule": YEARLY, "arms": {"a": {**arm(), "parts": []}}}, "cannot be read"),
        ({"rule": YEARLY, "arms": {"a": {**arm(), "parts": [{"window": 3}]}}}, "cannot be read"),
    ],
)
def test_a_result_that_is_not_a_yearly_block_is_refused(register_rows, result, said):
    register_rows([_row()])
    with pytest.raises(vs.Refused, match=said):
        vs.read_forward("item90", _out(), result, by="t")


def test_a_row_that_is_not_provisional_is_refused(register_rows):
    register_rows([_row(status="passed")])
    with pytest.raises(vs.Refused, match="not provisional"):
        vs.read_forward("item90", _out(), doc(a=arm(read="confirm")), by="t")


# --- the queue ----------------------------------------------------------------------------------------


def _task(step="forward-2027-03-study", study="item90"):
    return {"id": 7, "study": study, "step": step, "output": str(_out())}


def test_a_forward_retests_study_step_reads_a_provisional_row(register_rows):
    register_rows([_row()])
    said = rq.record_verdict(_task(), doc(a=arm(read="confirm")))
    assert said == "forward read recorded on this machine: confirm, now passed"
    assert hy.load()["hypotheses"][0]["forward_read"]["by"] == "queue task 7"


def test_a_forward_retest_says_when_its_window_is_still_open(register_rows):
    register_rows([_row()])
    assert rq.record_verdict(_task(), doc(a=arm())) == "forward read collecting: its window has not closed"


def test_a_forward_retest_of_a_passed_row_reads_nothing_and_its_other_steps_record_nothing(register_rows):
    register_rows([_row(status="passed")])
    said = rq.record_verdict(_task(), doc(a=arm(read="kill")))
    assert said == "a forward retest of a study that is not provisional: nothing read"
    assert hy.load()["hypotheses"][0]["status"] == "passed"
    register_rows([_row()])
    said = rq.record_verdict(_task("forward-2027-03-plan"), {"paths": []})
    assert said == "not a register study's result: not recorded"
    assert "forward_read" not in hy.load()["hypotheses"][0]


def test_a_forward_retest_reads_its_result_whatever_the_recipe_names_the_step(register_rows):
    register_rows([_row()])
    said = rq.record_verdict(_task("forward-2027-03-run"), doc(a=arm(read="kill")))
    assert said == "forward read recorded on this machine: kill, now failed"


def test_a_refused_forward_read_is_said_never_raised(register_rows):
    register_rows([_row(forward_read={"state": "drift"})])
    assert "recorded already" in rq.record_verdict(_task(), doc(a=arm(read="confirm")))


# --- the plan and the card ----------------------------------------------------------------------------

RECIPE = {
    "script": "packages/backtest/scripts/x_item90.py",
    "steps": [
        {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/forward-{stamp}.json"}
    ],
}


def plan(row):
    return hy.forward_plan({"hypotheses": [row]}, date(2027, 3, 1), results_for=lambda s: Path("/res") / s)


def test_a_provisional_row_is_retested_forward_until_its_read_is_recorded():
    assert "item90" in plan(_row(retest_forward=RECIPE))["chains"]
    assert plan(_row(retest_forward=RECIPE, forward_read={"state": "drift"}))["chains"] == {}
    assert "item90" in plan(_row())["needs_recipe"]


def test_a_drifted_read_waits_on_the_user_and_is_listed_for_a_decision():
    row = _row(title="x", scripts=["s.py"], forward_read={"state": "drift"})
    on, line = sc.waiting_on(row, [], today=date(2027, 3, 2)).values()
    assert on == "you" and "drifted" in line
    assert [r["study"] for r in sc.awaiting_decision({"hypotheses": [row]})] == ["item90"]
    acted = {**row, "acted": {"state": "declined", "note": "n", "at": "2027-03-02T10:00:00"}}
    assert sc.awaiting_decision({"hypotheses": [acted, _row()]}) == []


def test_forward_read_is_recorded_on_the_machine_never_declared():
    assert "forward_read" in hy.LOCAL_KEYS


def test_a_malformed_result_is_said_by_the_queue_never_raised(register_rows):
    register_rows([_row()])
    said = rq.record_verdict(_task(), {"rule": YEARLY, "arms": [1]})
    assert said.startswith("forward read not recorded: the result's forward windows cannot be read")


def test_every_value_in_the_window_is_read():
    # Mean of all forty just above the drift line; drop either end and it falls under it.
    values = [0.004] + [0.048 / 38] * 38 + [0.004]
    a = {**arm(), "parts": [{}, {"window": {**window(0.0), "values": values}}]}
    assert fr.arm_reads(doc(a=a))["a"]["state"] == "confirm"


def test_the_plan_names_its_steps_and_skips_a_month_already_queued():
    rows = plan(_row(retest_forward=RECIPE))["chains"]["item90"]["rows"]
    assert [r["step"] for r in rows] == ["forward-2027-03-study"] == [hy.forward_step("2027-03", "study")]
    reg = {"hypotheses": [_row(retest_forward=RECIPE)]}
    day, res = date(2027, 3, 1), lambda s: Path("/res") / s
    queued = hy.forward_plan(reg, day, results_for=res, queued={"item90/forward-2027-03-study"})
    assert queued["already_queued"] == ["item90"] and queued["chains"] == {}
    earlier = hy.forward_plan(reg, day, results_for=res, queued={"item90/forward-2027-02-study"})
    assert "item90" in earlier["chains"]


@pytest.mark.parametrize(
    "step, is_one",
    [("forward-2027-03-study", True), ("forward-2027-03-run", True), ("study", False),
     ("xforward-2027-03-a", False), ("forward-2027-3-a", False), ("forward-20271-03-a", False), ("", False)],
)  # fmt: skip
def test_a_forward_step_is_told_by_its_month(step, is_one):
    assert hy.is_forward_step(step) is is_one


@pytest.mark.parametrize("status", ["failed", "declared", "no_verdict"])
def test_only_a_passed_or_provisional_row_is_retested_forward(status):
    assert plan(_row(status=status, retest_forward=RECIPE))["chains"] == {}


def test_an_arm_named_like_a_figure_is_still_read(register_rows):
    register_rows([_row()])
    rec = vs.read_forward("item90", _out(), doc(**{"a1.5": arm(read="confirm")}), by="t")
    assert rec["status"] == "passed" and hy.load()["hypotheses"][0]["outcome"].endswith("`a1.5`")


def test_a_closed_window_with_no_reference_is_refused(register_rows):
    register_rows([_row()])
    with pytest.raises(vs.Refused, match="cannot be read"):
        vs.read_forward("item90", _out(), doc(a={**arm(read="confirm"), "reference": None}), by="t")


def test_a_result_line_that_cannot_be_written_is_said(register_rows, monkeypatch):
    register_rows([_row()], results={"item90": "- **Result (2026-12-08):** history pass."})

    def locked(*a, **k):
        raise PermissionError("locked")

    monkeypatch.setattr(type(hy.results_path("item90")), "write_text", locked)
    said = rq.record_verdict(_task(), doc(a=arm(read="confirm")))
    assert said.endswith("now passed; its Result line could not be written")
    assert hy.load()["hypotheses"][0]["status"] == "passed"


def test_a_forward_row_with_no_output_is_said(register_rows):
    register_rows([_row()])
    said = rq.record_verdict({**_task(), "output": None}, doc(a=arm(read="confirm")))
    assert said == "forward read not recorded: the row names no result file"
    assert "forward_read" not in hy.load()["hypotheses"][0]


@pytest.mark.parametrize("outcome", [None, ""])
def test_a_row_with_no_outcome_takes_the_words_alone(register_rows, outcome):
    register_rows([_row(outcome=outcome)])
    vs.read_forward("item90", _out(), doc(a=arm(read="confirm")), by="t", now=NOW)
    assert hy.load()["hypotheses"][0]["outcome"] == "confirmed forward: `a`"


def test_the_result_paragraph_gains_one_line(register_rows):
    register_rows([_row()], results={"item90": "- **Result (2026-12-08):** history pass.\n\n"})
    vs.read_forward("item90", _out(), doc(a=arm(read="confirm")), by="t", now=NOW)
    assert hy.results_path("item90").read_text(encoding="utf-8") == (
        "- **Result (2026-12-08):** history pass.\n- **Forward read (2027-03-01):** confirmed forward: `a`.\n"
    )


def test_a_read_recorded_already_is_refused_even_while_another_window_is_open(register_rows):
    register_rows([_row(forward_read={"state": "drift"})])
    with pytest.raises(vs.Refused, match="recorded already"):
        vs.read_forward("item90", _out(), doc(a=arm()), by="t")


def test_a_study_with_no_row_or_no_item_slug_is_refused(register_rows):
    register_rows([_row()])
    with pytest.raises(vs.Refused, match="no register row") as no_row:
        vs.read_forward("item91", _out(), doc(a=arm(read="confirm")), by="t")
    assert not isinstance(no_row.value, vs.NotProvisional)
    with pytest.raises(vs.Refused, match="slug"):
        vs.read_forward("smoke", _out(), doc(a=arm(read="confirm")), by="t")


def test_the_queue_reads_only_an_item_studys_yearly_result(register_rows):
    register_rows([_row()])
    said = rq.record_verdict(_task(study="plan-x"), doc(a=arm(read="kill")))
    assert said == "not a register study's result: not recorded"
    assert rq.record_verdict(_task(), None) == "not a register study's result: not recorded"
    assert "forward_read" not in hy.load()["hypotheses"][0]


def test_a_register_that_cannot_be_read_is_said(isolated_register):
    isolated_register.mkdir(parents=True, exist_ok=True)
    (isolated_register / "hypotheses.json").write_text("{not json", encoding="utf-8")
    said = rq.record_verdict(_task(), doc(a=arm(read="confirm")))
    assert said.startswith("forward read not recorded (JSONDecodeError")
