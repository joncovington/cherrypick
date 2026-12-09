"""A study that judges itself is recorded by the queue (#1766): from item `AUTO_FROM` on, a result in
`core.studyresult`'s shape whose echoed rule is the one its script declares on main, and the smoke is
held to that shape so a study that could not be recorded fails in minutes. Synthetic only."""

from __future__ import annotations

import json
from datetime import datetime

import pytest

from cherrypick.orchestrator import hypotheses
from cherrypick.orchestrator import researchqueue as rq
from cherrypick.orchestrator import studyautoqueue as aq
from cherrypick.orchestrator import verdictstore as vs

N = aq.AUTO_FROM
REL = "scripts/study.py"
RULE = {"alpha": 0.05, "blocks": (5, 10), "splits": ["2024-01-01"]}
SCRIPT = f'"""A study."""\nRULE = {RULE!r}\n'


def _doc(**over):
    doc = {
        "rule": RULE,
        "arms": {
            "a": {"n": 40, "verdict": "fail", "why": "the design part's mean was 1.25, under the bar"},
            "b": {"n": 12, "verdict": "no verdict", "why": "12 trades, under 30"},
        },
        "verdict": {"a": "fail", "b": "no verdict"},
    }
    doc.update(over)
    return json.loads(json.dumps(doc))


@pytest.fixture(autouse=True)
def no_backtest_read(monkeypatch):
    monkeypatch.setattr(rq, "backtest_stores", lambda: None)
    monkeypatch.setattr(rq, "_vendor_licence", lambda: None)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    (root / "packages").mkdir()
    (root / REL).write_text(SCRIPT, encoding="utf-8")
    monkeypatch.setattr(rq, "repo_root", lambda: root)
    # On main and committed, unless a test says otherwise.
    monkeypatch.setattr(aq, "on_branch", lambda r: None)
    monkeypatch.setattr(aq, "on_main", lambda r, rel: None)
    return root


@pytest.fixture
def home(tmp_path, monkeypatch, register_rows):
    from cherrypick.core import home as core_home

    monkeypatch.setattr(core_home, "home", lambda: tmp_path)
    rows = [
        {"id": n, "study": f"item{n}", "status": "declared", "outcome": None, "results": [], "scripts": [REL]}
        for n in (N - 1, N)
    ]
    register_rows(rows)
    return tmp_path


def _row(study):
    return next(r for r in hypotheses.load()["hypotheses"] if r["study"] == study)


def _out(home, n=N):
    p = home / "data" / f"item{n}" / "results.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def test_a_result_in_the_shape_is_recorded_with_each_arms_why(repo, home):
    rec = vs.record_finished(f"item{N}", _out(home), _doc(), item=N, by="queue task 3", script=REL, root=repo)
    row = _row(f"item{N}")
    assert row["status"] == "failed" and row["recorded_by"] == "queue task 3"
    # The register's outcome is words only, though a reason carries figures; the Result paragraph,
    # written only on this machine, says each arm's why.
    assert row["outcome"] == "fail: a fail; b no verdict, by the declared rule" and rec["result_md"]
    md = hypotheses.results_path(f"item{N}").read_text(encoding="utf-8")
    assert md.startswith("- **Result (") and "fail.**" in md.splitlines()[0]
    assert "`a` fail: the design part's mean was 1.25, under the bar" in md
    assert "`b` no verdict: 12 trades, under 30" in md
    assert hypotheses.result_state(md) == "recorded"


def test_a_study_before_the_threshold_keeps_the_hand_record(repo, home):
    with pytest.raises(vs.Refused, match="no study-kit rule: record it by hand"):
        vs.record_finished(
            f"item{N - 1}", _out(home, N - 1), _doc(), item=N - 1, by="q", script=REL, root=repo
        )
    assert _row(f"item{N - 1}")["status"] == "declared"


def test_a_result_whose_rule_is_not_the_scripts_is_refused(repo, home):
    with pytest.raises(vs.Refused, match="not the declared rule"):
        vs.record_finished(
            f"item{N}", _out(home), _doc(rule={**RULE, "alpha": 0.1}), item=N, by="q", script=REL, root=repo
        )
    (repo / REL).write_text(SCRIPT.replace("0.05", "0.1"), encoding="utf-8")
    with pytest.raises(vs.Refused, match="not the declared rule"):
        vs.record_finished(f"item{N}", _out(home), _doc(), item=N, by="q", script=REL, root=repo)
    assert _row(f"item{N}")["status"] == "declared"


def test_a_result_out_of_the_shape_is_refused_with_why(repo, home):
    doc = _doc(verdict={"a": "FAIL", "b": "no verdict"})
    doc["arms"]["a"]["verdict"] = "FAIL"
    with pytest.raises(vs.Refused, match="arm a: its verdict is not one of pass, fail, no verdict"):
        vs.record_finished(f"item{N}", _out(home), doc, item=N, by="q", script=REL, root=repo)


def test_the_rule_is_read_only_from_main(repo, home, monkeypatch):
    monkeypatch.setattr(aq, "on_branch", lambda r: "the checkout is on branch x, not main")
    with pytest.raises(vs.Refused, match="not main, so its declared rule cannot be read from main"):
        vs.record_finished(f"item{N}", _out(home), _doc(), item=N, by="q", script=REL, root=repo)
    monkeypatch.setattr(aq, "on_branch", lambda r: None)
    monkeypatch.setattr(aq, "on_main", lambda r, rel: f"{rel} is changed in this checkout")
    with pytest.raises(vs.Refused, match="is changed in this checkout"):
        vs.record_finished(f"item{N}", _out(home), _doc(), item=N, by="q", script=REL, root=repo)
    assert _row(f"item{N}")["status"] == "declared"


def test_a_row_that_names_no_script_is_refused(repo, home):
    with pytest.raises(vs.Refused, match="no study-kit rule"):
        vs.record_finished(f"item{N}", _out(home), _doc(), item=N, by="q", script=None, root=repo)


def _queue_row(home, doc, n=N, step="study"):
    out = _out(home, n)
    out.write_text(json.dumps(doc), encoding="utf-8")
    return {"id": 5, "study": f"item{n}", "step": step, "output": str(out), "args": json.dumps({"path": REL})}


def test_the_queue_records_a_finished_study_in_the_shape(repo, home):
    row = _queue_row(home, _doc())
    assert rq.record_verdict(row, rq.output_doc(row)) == "recorded on this machine as failed"
    assert _row(f"item{N}")["recorded_by"] == "queue task 5"


@pytest.mark.parametrize(
    "doc",
    [
        {"rule": RULE, "arms": ["a"], "verdict": {}},
        {"rule": RULE, "arms": {"a": {"n": 1, "verdict": "pass", "why": "w"}}, "verdict": "pass"},
        {"rule": None, "arms": {"a": None}, "verdict": None},
    ],
)
def test_the_queue_never_raises_on_a_result_it_cannot_record(repo, home, doc):
    said = rq.record_verdict(_queue_row(home, doc), doc)
    assert said.startswith("not recorded")
    assert _row(f"item{N}")["status"] == "declared"


def test_the_queue_says_why_when_the_script_is_gone(repo, home):
    (repo / REL).unlink()
    said = rq.record_verdict(_queue_row(home, _doc()), _doc())
    assert said.startswith("not recorded") and "study.py" in said


# --- the smoke is held to the shape -------------------------------------------------------------


class _Proc:
    pid = 4242
    returncode = 0

    def communicate(self, timeout=None):
        return "{}", None


@pytest.fixture
def queue(tmp_path, monkeypatch):
    monkeypatch.setattr(rq, "session_held", lambda state_dir=None: False)
    monkeypatch.setattr(rq, "log_dir", lambda: tmp_path / "logs")
    monkeypatch.setattr(rq, "git_tracked", lambda root, p: True)  # the run's own check that it is committed
    return tmp_path / "q.db"


def _smoke(queue, repo, home, doc, n=N):
    out = _out(home, n).with_name("smoke.json")
    out.write_text(json.dumps(doc), encoding="utf-8")
    rq.add(f"item{n}", "script", {"path": REL}, step="smoke", output=str(out), path=queue, root=repo,
           tracked=lambda root, p: True)  # fmt: skip
    rq.run_next(
        path=queue,
        now=lambda: datetime(2026, 10, 24, 20, 0, tzinfo=rq.ET),
        is_trading_day=lambda d: d.weekday() < 5,
        spawn=lambda argv, **kw: _Proc(),
        notify=lambda *a: None,
    )
    return rq.rows(queue)[0]


def test_a_smoke_in_the_shape_passes(queue, repo, home):
    assert _smoke(queue, repo, home, _doc(smoke=True, verdict="smoke"))["status"] == "done"


def test_a_smoke_the_queue_could_not_record_fails_in_minutes(queue, repo, home):
    doc = _doc(smoke=True, verdict="smoke")
    del doc["arms"]["a"]["why"]
    row = _smoke(queue, repo, home, doc)
    assert row["status"] == "failed"
    assert (
        row["note"]
        == "its result could not be recorded when the study finishes: arm a: its why is not one line"
    )


def test_a_smoke_whose_script_declares_no_rule_fails(queue, repo, home):
    (repo / REL).write_text('"""A study."""\n', encoding="utf-8")
    row = _smoke(queue, repo, home, _doc(smoke=True, verdict="smoke"))
    assert row["status"] == "failed" and "declares neither RULE nor FORECAST_RULE" in row["note"]


def test_an_older_studys_smoke_is_not_held_to_it(queue, repo, home):
    row = _smoke(
        queue, repo, home, {"rule": {}, "arms": {"a": {"n": 3}}, "smoke": True, "verdict": "smoke"}, n=N - 1
    )
    assert row["status"] == "done"


def test_only_a_smoke_is_held_to_it_by_the_queue(repo):
    # The study step is recorded or said not to be (`record_verdict`); a plan step writes no verdict.
    row = {"kind": "script", "study": f"item{N}", "step": "plan", "args": json.dumps({"path": REL})}
    assert rq.unrecordable(row, {"requests": []}) is None
    assert rq.unrecordable({**row, "step": "study"}, {}) is None
    assert rq.unrecordable({**row, "step": "smoke"}, {}) is not None
    assert rq.unrecordable({**row, "step": "smoke", "study": "ideas"}, {}) is None


@pytest.mark.parametrize(
    "study, itself",
    [(f"item{N}", True), (f"item{N + 40}", True), (f"item{N - 1}", False), ("item", False), ("ideas", False)],
)
def test_the_queue_records_by_itself_only_an_item_from_the_threshold_on(study, itself):
    assert aq.records_itself(study) is itself


def test_a_smoke_is_never_recorded_as_a_verdict(repo, home):
    with pytest.raises(vs.Refused, match="a smoke is never a verdict"):
        vs.record_finished(
            f"item{N}", _out(home), _doc(smoke=True, verdict="smoke"), item=N, by="q", script=REL, root=repo
        )
    assert _row(f"item{N}")["status"] == "declared"


def test_a_refusal_names_the_kits_problem_too(repo, home):
    doc = _doc(rule={**RULE, "alpha": 0.1})
    with pytest.raises(vs.Refused, match="not the declared rule; nor is it the study kit's block"):
        vs.record_finished(f"item{N}", _out(home), doc, item=N, by="q", script=REL, root=repo)


@pytest.mark.parametrize("study", ["item²", "item١٢٣", "item 117", "item117x"])
def test_an_odd_study_name_is_not_one_the_queue_records_by_itself(study):
    assert aq.records_itself(study) is False


def _no_verdict(**over):
    doc = _doc(**over)
    for arm in doc["arms"].values():
        arm["verdict"] = "no verdict"
    doc["verdict"] = {a: "no verdict" for a in doc["verdict"]}
    return doc


def test_a_no_verdict_from_a_study_read_again_is_not_recorded(repo, home):
    # Its sample is still coming in: recording `no verdict` would close the study and stop its re-reads.
    (repo / REL).write_text(SCRIPT + "REREAD_DAYS = 7\n", encoding="utf-8")
    said = rq.record_verdict(_queue_row(home, _no_verdict()), _no_verdict())
    assert said == "short of its sample: its no verdict is not recorded; it is read again in 7 days"
    assert _row(f"item{N}")["status"] == "declared"


def test_a_study_read_again_still_records_a_pass_or_a_fail(repo, home):
    (repo / REL).write_text(SCRIPT + "REREAD_DAYS = 7\n", encoding="utf-8")
    row = _queue_row(home, _doc())  # arm a failed: a verdict, even beside a no verdict
    assert rq.record_verdict(row, rq.output_doc(row)) == "recorded on this machine as failed"


def test_a_study_read_once_records_its_no_verdict_as_before(repo, home):
    row = _queue_row(home, _no_verdict())
    assert rq.record_verdict(row, rq.output_doc(row)) == "recorded on this machine as no verdict"
    assert _row(f"item{N}")["status"] == "no_verdict"


# --- an observation: declared and run, never judged (Compare › studies slice 4) -----------------------
OBS_RULE = {
    "t_bar": 2.0,
    "min_n": 5,
    "tail": {"per_year": "sample", "resamples": 50, "seed": 3},
    "delta": True,
    "splits": [],
}
OBS = {
    "replays": {"r_hold": {"study": "item9001", "arm": "hold"}},
    "already_read": "item 9001 read these sessions",
}
OBS_SCRIPT = f'"""An observation."""\nRULE = {OBS_RULE!r}\nOBSERVATION = {OBS!r}\n'


def _obs_doc(**over):
    doc = {
        "rule": OBS_RULE,
        "observation": OBS,
        "inputs": "fp",
        "arms": {"r_hold": {"n": 40}, "own": {"n": 9}},
    }
    doc.update(over)
    return json.loads(json.dumps(doc))


@pytest.fixture
def obs_repo(repo):
    (repo / REL).write_text(OBS_SCRIPT, encoding="utf-8")
    return repo


def test_an_observation_is_recorded_as_one(obs_repo, home):
    rec = vs.record_finished(
        f"item{N}", _out(home), _obs_doc(), item=N, by="queue task 3", script=REL, root=obs_repo
    )
    row = _row(f"item{N}")
    assert rec["status"] == row["status"] == "observation"
    assert row["outcome"] == vs.OBSERVATION_OUTCOME == "observation: declared and run, never judged"
    assert row["recorded_by"] == "queue task 3" and row["recorded_at"] and row["results"]
    md = hypotheses.results_path(f"item{N}").read_text(encoding="utf-8")
    assert md.splitlines()[0].endswith("observation.**") and "never judged" in md
    assert hypotheses.result_state(md) == "recorded"


def test_guard_an_observation_is_never_recorded_as_a_verdict(obs_repo, home):
    # Guard 8. The script declares OBSERVATION and the result carries a verdict in the shape the queue
    # records one from, echoing the script's RULE. Mutant: skip the dispatch; it is recorded `failed`.
    kit = {
        "rule": OBS_RULE,
        "arms": {"a": {"n": 40, "verdict": "fail", "why": "under the bar"}},
        "verdict": {"a": "fail"},
    }
    with pytest.raises(vs.Refused, match="must both be an observation's"):
        vs.record_finished(f"item{N}", _out(home), kit, item=N, by="queue task 3", script=REL, root=obs_repo)
    assert _row(f"item{N}")["status"] == "declared"


def test_a_result_that_says_observation_needs_a_script_that_declares_one(repo, home):
    with pytest.raises(vs.Refused, match="must both be an observation's"):
        vs.record_finished(
            f"item{N}", _out(home), _obs_doc(), item=N, by="queue task 3", script=REL, root=repo
        )
    with pytest.raises(vs.Refused, match="must both be an observation's"):
        vs.record_finished(
            f"item{N}", _out(home), _obs_doc(), item=N, by="queue task 3", script=None, root=repo
        )
    assert _row(f"item{N}")["status"] == "declared"


@pytest.mark.parametrize(
    "doc,words",
    [
        (_obs_doc(observation={**OBS, "already_read": ""}), "not the declared observation"),
        (
            _obs_doc(arms={"r_hold": {"n": 40, "verdict": "pass"}, "own": {"n": 9}}),
            "no verdict, parts or why",
        ),
        (_obs_doc(smoke=True), "a smoke"),
    ],
)
def test_an_observation_out_of_its_shape_is_refused_with_why(obs_repo, home, doc, words):
    with pytest.raises(vs.Refused, match=words):
        vs.record_finished(f"item{N}", _out(home), doc, item=N, by="queue task 3", script=REL, root=obs_repo)
    assert _row(f"item{N}")["status"] == "declared"


def test_an_observations_literals_are_read_only_from_main(obs_repo, home, monkeypatch):
    monkeypatch.setattr(aq, "on_branch", lambda r: "the checkout is on branch work")
    with pytest.raises(vs.Refused, match="on branch work"):
        vs.record_finished(
            f"item{N}", _out(home), _obs_doc(), item=N, by="queue task 3", script=REL, root=obs_repo
        )


def test_the_queue_records_a_finished_observation(obs_repo, home):
    row = _queue_row(home, _obs_doc())
    assert rq.record_verdict(row, rq.output_doc(row)) == "recorded on this machine as observation"


def test_an_observations_smoke_is_held_to_its_shape(queue, obs_repo, home):
    assert _smoke(queue, obs_repo, home, _obs_doc(smoke=True))["status"] == "done"


def test_an_observations_smoke_out_of_its_shape_fails_in_minutes(queue, obs_repo, home):
    got = _smoke(queue, obs_repo, home, _obs_doc(smoke=True, verdict="smoke"))
    assert got["status"] == "failed" and "no verdict, parts or why" in (
        got.get("error") or got.get("note") or ""
    )


def test_a_recorded_observation_passes_the_register_check(obs_repo, home):
    vs.record_finished(
        f"item{N}", _out(home), _obs_doc(), item=N, by="queue task 3", script=REL, root=obs_repo
    )
    row = _row(f"item{N}")
    md = hypotheses.results_path(f"item{N}").read_text(encoding="utf-8")
    assert hypotheses._result_problems(row, f"item{N}", hypotheses.result_state(md)) == []
    assert hypotheses.false_passes(hypotheses.load(), alpha=0.05)["overall"]["judged"] == 0


def test_the_board_and_the_report_read_a_recorded_observation(obs_repo, home):
    from cherrypick.orchestrator import studyreport

    vs.record_finished(
        f"item{N}", _out(home), _obs_doc(), item=N, by="queue task 3", script=REL, root=obs_repo
    )
    board = hypotheses.board(hypotheses.load(), [], lambda p: (_obs_doc(), "2026-12-09T10:00:00"))
    row = next(r for r in board["rows"] if r["study"] == f"item{N}")
    assert row["group"] == "observation" and row["status"] == "observation"
    report = studyreport.report(row, [{"name": "results.json", "data": _obs_doc()}])
    assert isinstance(report, dict)
