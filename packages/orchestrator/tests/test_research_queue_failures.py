"""What becomes of a failed row: fixed by a later run, run again, or set aside with a reason."""

from __future__ import annotations

import json

import pytest

from cherrypick.orchestrator import hypotheses, studyreport
from cherrypick.orchestrator import researchqueue as rq


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(rq, "build_argv", lambda *a, **k: ["x"])
    return tmp_path / "q.db"


def _insert(db, step, status, study="item17", **cols):
    """A row put straight into the table in the state a finished run leaves it."""
    cols = {"kind": "script", "args": "{}", "created_at": "2026-10-25T10:00:00", **cols}
    names = ", ".join(cols)
    marks = ", ".join("?" * len(cols))
    with rq.connect(db) as conn:
        cur = conn.execute(
            f"INSERT INTO tasks (study, step, status, {names}) VALUES (?, ?, ?, {marks})",
            (study, step, status, *cols.values()),
        )
        return cur.lastrowid


def _states(db):
    table = rq.rows(db)
    return {r["id"]: rq.failure_state(r, table) for r in table}


def _row(db, task_id):
    return next(r for r in rq.rows(db) if r["id"] == task_id)


# --------------------------------------------------------------------------- the derived state
def test_a_failure_nothing_followed_is_open(db):
    a = _insert(db, "study", "failed")
    assert _states(db)[a] == {"state": "open", "by": None}


def test_only_a_failed_or_stopped_row_has_a_state(db):
    ids = [_insert(db, f"s{i}", s) for i, s in enumerate(("queued", "running", "done", "cancelled"))]
    assert [_states(db)[i] for i in ids] == [None] * 4


@pytest.mark.parametrize("status", ["failed", "stopped"])
def test_a_later_done_run_of_the_same_name_resolves_it(db, status):
    a = _insert(db, "study", status)
    b = _insert(db, "study", "done")
    assert _states(db)[a] == {"state": "resolved", "by": b}


def test_an_earlier_done_run_resolves_nothing(db):
    _insert(db, "study", "done")
    a = _insert(db, "study", "failed")
    assert _states(db)[a]["state"] == "open"


def test_another_step_or_study_resolves_nothing(db):
    a = _insert(db, "study", "failed")
    _insert(db, "study-2", "done")
    _insert(db, "study", "done", study="item18")
    assert _states(db)[a]["state"] == "open"


def test_the_done_run_counts_even_when_a_newer_one_failed_again(db):
    a = _insert(db, "study", "failed")
    b = _insert(db, "study", "done")
    c = _insert(db, "study", "failed")
    states = _states(db)
    assert states[a] == {"state": "resolved", "by": b}
    assert states[c]["state"] == "open"


@pytest.mark.parametrize("status", ["queued", "running"])
def test_a_live_rerun_is_retrying(db, status):
    a = _insert(db, "study", "failed")
    b = _insert(db, "study", status)
    assert _states(db)[a] == {"state": "retrying", "by": b}


def test_a_rerun_that_failed_too_leaves_the_first_open_and_names_it(db):
    a = _insert(db, "study", "failed")
    b = _insert(db, "study", "failed")
    assert _states(db)[a] == {"state": "open", "by": b}


def test_the_newest_done_run_is_the_one_named(db):
    a = _insert(db, "study", "failed")
    _insert(db, "study", "done")
    c = _insert(db, "study", "done")
    assert _states(db)[a] == {"state": "resolved", "by": c}


def test_the_newest_later_row_decides_between_retrying_and_open(db):
    a = _insert(db, "study", "failed")
    _insert(db, "study", "failed")
    c = _insert(db, "study", "queued")
    assert _states(db)[a] == {"state": "retrying", "by": c}


# --------------------------------------------------------------------------- dismiss
def test_dismiss_sets_a_failure_aside_with_its_reason(db):
    a = _insert(db, "study", "failed")
    out = rq.dismiss(a, "  superseded by item 31  ", db)
    assert out["ok"] and out["status"] == "failed"
    row = _row(db, a)
    assert row["status"] == "failed"  # what happened is kept; only who must act changes
    assert row["dismissed_why"] == "superseded by item 31" and row["dismissed_at"]
    assert _states(db)[a] == {"state": "dismissed", "by": None}


@pytest.mark.parametrize("why", [None, "", "   "])
def test_dismiss_needs_a_reason(db, why):
    a = _insert(db, "study", "failed")
    out = rq.dismiss(a, why, db)
    assert not out["ok"] and "why" in out["error"]
    assert _row(db, a)["dismissed_at"] is None


@pytest.mark.parametrize("status", ["queued", "running", "done", "cancelled"])
def test_dismiss_is_for_failed_and_stopped_rows_only(db, status):
    a = _insert(db, "study", status)
    out = rq.dismiss(a, "no longer wanted", db)
    assert not out["ok"] and status in out["error"]


def test_dismiss_refuses_a_row_that_does_not_exist(db):
    rq.rows(db)
    assert rq.dismiss(99, "x", db) == {"ok": False, "error": "no task 99"}


def test_dismiss_refuses_a_failure_a_later_run_already_fixed(db):
    a = _insert(db, "study", "failed")
    b = _insert(db, "study", "done")
    out = rq.dismiss(a, "no longer wanted", db)
    assert not out["ok"] and f"task {b}" in out["error"]


def test_a_later_done_run_outranks_a_dismissal(db):
    a = _insert(db, "study", "failed")
    rq.dismiss(a, "no longer wanted", db)
    b = _insert(db, "study", "done")
    assert _states(db)[a] == {"state": "resolved", "by": b}


def test_a_dismissed_failure_that_failed_again_since_is_open(db):
    a = _insert(db, "study", "failed")
    rq.dismiss(a, "no longer wanted", db)
    b = _insert(db, "study", "failed")
    assert _states(db)[a] == {"state": "open", "by": b}


def test_dismiss_refuses_while_a_rerun_is_live(db):
    a = _insert(db, "study", "failed")
    b = _insert(db, "study", "queued")
    out = rq.dismiss(a, "no longer wanted", db)
    assert not out["ok"] and f"live again as task {b}" in out["error"]
    assert _row(db, a)["dismissed_at"] is None


def test_only_queued_rows_are_named_as_waiting_oldest_first(db):
    a = _insert(db, "fetch", "failed")
    _insert(db, "plan", "done", after="item17/fetch")
    _insert(db, "smoke", "cancelled", after="item17/fetch")
    _insert(db, "study", "queued", after="item17/fetch")
    _insert(db, "report", "queued", after="item17/fetch")
    assert rq.dismiss(a, "the data is not coming", db)["holds"] == ["item17/study", "item17/report"]
    assert rq.retry(a, db)["releases"] == ["item17/study", "item17/report"]


def test_a_cancelled_rerun_changes_nothing(db):
    a = _insert(db, "study", "failed")
    _insert(db, "study", "cancelled")
    assert _states(db)[a] == {"state": "open", "by": None}
    rq.dismiss(a, "no longer wanted", db)
    assert _states(db)[a] == {"state": "dismissed", "by": None}


def test_a_dismissal_keeps_its_first_reason(db):
    a = _insert(db, "study", "failed")
    rq.dismiss(a, "the data is not coming", db)
    out = rq.dismiss(a, "x", db)
    assert not out["ok"] and "the data is not coming" in out["error"]
    assert _row(db, a)["dismissed_why"] == "the data is not coming"


def test_dismiss_says_which_rows_it_leaves_held(db):
    a = _insert(db, "fetch", "failed")
    _insert(db, "study", "queued", after="item17/fetch")
    _insert(db, "other", "queued", after="item17/plan")
    out = rq.dismiss(a, "the data is not coming", db)
    assert out["holds"] == ["item17/study"]


# --------------------------------------------------------------------------- retry
def test_retry_queues_the_same_job_again(db):
    a = _insert(
        db, "study", "failed", kind="script", args=json.dumps({"script": "scripts/x.py"}),
        output="out/x.json", priority=5, after=None,
    )  # fmt: skip
    out = rq.retry(a, db)
    assert out["ok"] and out["retry_of"] == a and out["name"] == "item17/study"
    new = _row(db, out["id"])
    assert new["status"] == "queued"
    assert (new["kind"], json.loads(new["args"]), new["output"], new["priority"]) == (
        "script", {"script": "scripts/x.py"}, "out/x.json", 5,
    )  # fmt: skip
    assert _states(db)[a] == {"state": "retrying", "by": out["id"]}


def test_retry_keeps_the_prerequisite_and_drops_the_times(db):
    _insert(db, "fetch", "done")
    a = _insert(
        db, "study", "stopped", after="item17/fetch",
        not_before="2026-10-20T09:00", stop_by="2026-10-21T09:00",
    )  # fmt: skip
    out = rq.retry(a, db)
    new = _row(db, out["id"])
    assert new["after"] == "item17/fetch"
    # A stop-by that has passed would leave the new row waiting for good.
    assert new["not_before"] is None and new["stop_by"] is None
    # ... and the answer says what was left behind, so a window that still matters is set again.
    assert out["dropped"] == {"not_before": "2026-10-20T09:00", "stop_by": "2026-10-21T09:00"}


def test_retry_of_a_row_without_times_drops_nothing(db):
    a = _insert(db, "study", "failed")
    assert rq.retry(a, db)["dropped"] == {}


def test_retry_releases_the_rows_held_behind_the_failure(db):
    a = _insert(db, "fetch", "failed")
    b = _insert(db, "study", "queued", after="item17/fetch")
    with rq.connect(db) as conn:
        assert rq.after_reason(_row(db, b), rq.prereq_status(conn, "item17/fetch", b)).startswith(rq.HELD)
    out = rq.retry(a, db)
    assert out["releases"] == ["item17/study"]
    with rq.connect(db) as conn:
        why = rq.after_reason(_row(db, b), rq.prereq_status(conn, "item17/fetch", b))
    assert why and not why.startswith(rq.HELD)


@pytest.mark.parametrize("status", ["queued", "running", "done", "cancelled"])
def test_retry_is_for_failed_and_stopped_rows_only(db, status):
    a = _insert(db, "study", status)
    out = rq.retry(a, db)
    assert not out["ok"] and status in out["error"]
    assert len(rq.rows(db)) == 1


def test_retry_refuses_a_row_that_does_not_exist(db):
    rq.rows(db)
    assert rq.retry(99, db) == {"ok": False, "error": "no task 99"}


def test_retry_refuses_a_failure_a_later_run_already_fixed(db):
    a = _insert(db, "study", "failed")
    b = _insert(db, "study", "done")
    out = rq.retry(a, db)
    assert not out["ok"] and f"task {b}" in out["error"]
    assert len(rq.rows(db)) == 2


def test_retry_refuses_while_a_rerun_is_live(db):
    a = _insert(db, "study", "failed")
    b = _insert(db, "study", "queued")
    out = rq.retry(a, db)
    assert not out["ok"] and f"live again as task {b}" in out["error"]
    assert len(rq.rows(db)) == 2


def test_retry_refuses_arguments_a_new_row_would_not_take(db):
    a = _insert(db, "study", "failed", priority=1)
    with rq.connect(db) as conn:
        conn.execute("UPDATE tasks SET study = 'Item 17' WHERE id = ?", (a,))
    out = rq.retry(a, db)
    assert not out["ok"] and "slug" in out["error"]


def test_a_refusal_names_what_was_asked(db):
    a = _insert(db, "study", "done")
    assert "is retried" in rq.retry(a, db)["error"]
    assert "is dismissed" in rq.dismiss(a, "no longer wanted", db)["error"]


def test_retry_goes_through_the_same_checks_as_a_new_row(db, monkeypatch):
    a = _insert(db, "study", "failed", kind="script")

    def refuse(*_a, **_k):
        raise rq.Refused("that script is no longer tracked")

    monkeypatch.setattr(rq, "build_argv", refuse)
    out = rq.retry(a, db)
    assert out == {"ok": False, "error": "that script is no longer tracked"}
    assert len(rq.rows(db)) == 1


def test_retry_clears_a_dismissal_by_being_newer(db):
    a = _insert(db, "study", "failed")
    rq.dismiss(a, "no longer wanted", db)
    out = rq.retry(a, db)
    assert out["ok"]
    assert _states(db)[a] == {"state": "retrying", "by": out["id"]}


# --------------------------------------------------------------------------- an older table
def test_a_table_from_before_gains_the_dismissal_columns(db):
    a = _insert(db, "study", "failed")
    with rq.connect(db) as conn:
        conn.execute("ALTER TABLE tasks DROP COLUMN dismissed_at")
        conn.execute("ALTER TABLE tasks DROP COLUMN dismissed_why")
    assert rq.dismiss(a, "no longer wanted", db)["ok"]


# --------------------------------------------------------------------------- a study's report
def _failed_steps_on_the_board(db):
    """The study's failed steps as its report reads them: through the board's copy of the queue rows."""
    reg = {"hypotheses": [{"id": 17, "study": "item17", "status": "declared"}]}
    [row] = hypotheses.board(reg, rq.rows(db), lambda p: (None, None))["rows"]
    return studyreport.failed_steps(row["queue"]["tasks"])


def test_a_dismissed_failure_is_not_one_of_a_studys_failed_steps(db):
    a = _insert(db, "smoke", "failed", finished_at="2026-10-25T10:05:00")
    _insert(db, "study", "failed", finished_at="2026-10-25T10:06:00")
    assert _failed_steps_on_the_board(db) == ["study", "smoke"]
    rq.dismiss(a, "the smoke run is not needed", db)
    assert _failed_steps_on_the_board(db) == ["study"]


def test_dismissing_the_newest_failure_covers_the_older_ones(db):
    a = _insert(db, "study", "failed")
    b = _insert(db, "study", "failed")
    _insert(db, "study", "cancelled")
    assert rq.dismiss(b, "kept the recorded result", db)["ok"]
    assert _states(db)[a] == {"state": "dismissed", "by": b}
    c = _insert(db, "study", "failed")
    assert _states(db)[a] == _states(db)[b] == {"state": "open", "by": c}


# --------------------------------------------------------------------------- a decision
ASKED = json.dumps({"log": "x", "decision": {"item72": {"said": "a1 fail to pass", "digest": "d"}}})


def _add_again(db):
    return rq.add("reproduce", "script", {}, step="item72", path=db)


def test_a_row_that_waits_for_a_decision_is_not_queued_again_until_it_is_set_aside(db):
    a = _insert(db, "item72", "failed", study="reproduce", result=ASKED)
    with pytest.raises(rq.Refused, match=f"decision .task {a}.*accept --study item72.*queue-dismiss"):
        _add_again(db)
    assert "decision" in rq.retry(a, db)["error"]
    assert rq.dismiss(a, "kept", db)["ok"]
    assert _add_again(db)["status"] == "queued"


@pytest.mark.parametrize("result", [None, json.dumps({"log": "x"})])
def test_a_plain_failure_is_queued_again_as_before(db, result):
    _insert(db, "item72", "failed", study="reproduce", result=result)
    assert _add_again(db)["status"] == "queued"


def test_a_reports_decision_is_kept_in_the_rows_result():
    asked = {"item72": {"said": "a1 fail to pass", "digest": "d"}}
    row = {"kind": "script", "args": "{}"}
    from pathlib import Path

    assert rq.result_of(row, {"decision": asked}, Path("x.log"))["decision"] == asked
    assert "decision" not in rq.result_of(row, {}, Path("x.log"))
