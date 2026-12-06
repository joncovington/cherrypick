"""Stopping one running research-queue row (`queue-stop`): the request is a flag on the row, and the
queue's own runner, which started the task, ends its process tree, removes what the run left behind
and cancels the row."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime

import pytest

from cherrypick.orchestrator import researchqueue as rq
from cherrypick.orchestrator import supervisor
from cherrypick.orchestrator.util import pid_alive

ET = rq.ET


@pytest.fixture
def q(tmp_path, monkeypatch):
    """A queue with one script row, its progress folder and log folder in the test's own space."""
    monkeypatch.setattr(rq, "backtest_stores", lambda: None)
    monkeypatch.setattr(rq, "_vendor_licence", lambda: None)
    monkeypatch.setattr(rq, "session_held", lambda state_dir=None: False)
    monkeypatch.setattr(rq, "log_dir", lambda: tmp_path / "logs")
    progress = tmp_path / "progress"
    progress.mkdir()
    monkeypatch.setattr(rq._progress, "progress_dir", lambda: progress)
    req = tmp_path / "requests.json"
    req.write_text(json.dumps({"requests": []}), encoding="utf-8")
    db = tmp_path / "q.db"
    rq.add("item17", "fetch-chains", {"requests": str(req)}, step="fetch", path=db)
    return {"db": db, "progress": progress, "tmp": tmp_path}


def _status(db, task_id=1):
    return next(r for r in rq.rows(db) if r["id"] == task_id)


def _set(db, sql, *args):
    with rq.connect(db) as conn:
        conn.execute(sql, args)


# --- the request --------------------------------------------------------------------------------------


def test_a_running_row_takes_the_request_and_nothing_else_does(q):
    db = q["db"]
    assert rq.request_stop(1, path=db) == {
        "ok": False,
        "error": "task 1 has not started: cancel it with queue-cancel",
    }
    _set(db, "UPDATE tasks SET status = 'running', pid = 4242 WHERE id = 1")
    out = rq.request_stop(1, path=db)
    assert out == {"ok": True, "id": 1, "status": "stop requested", "within_seconds": rq.STOP_POLL_SECONDS}
    assert _status(db)["stop_requested_at"]
    _set(db, "UPDATE tasks SET status = 'done' WHERE id = 1")
    assert rq.request_stop(1, path=db)["error"] == "task 1 is done; only a running task is stopped"
    assert rq.request_stop(9, path=db)["error"] == "no task 9"


def test_cancel_points_a_running_row_at_queue_stop(q):
    _set(q["db"], "UPDATE tasks SET status = 'running' WHERE id = 1")
    assert rq.cancel(1, path=q["db"])["error"] == "task 1 is running: stop it with queue-stop"


# --- waiting on the task ----------------------------------------------------------------------------


class _Slow:
    """A task that has not ended until it is stopped."""

    def __init__(self, on_wait=None):
        self.pid, self.returncode, self.waits, self.on_wait, self.ended = 4242, None, 0, on_wait, False

    def communicate(self, timeout=None):
        self.waits += 1
        if self.on_wait:
            self.on_wait(self.waits)
        if not self.ended:
            raise subprocess.TimeoutExpired("task", timeout)
        self.returncode = 1
        return "half a run\n", None


def test_the_wait_asks_at_each_look_and_stops_the_tree_once():
    proc, asked, stopped = _Slow(), iter([False, True, True, True]), []

    def stop(pid):
        stopped.append(pid)
        # The tree takes a look or two to go: the task is still there at the next wait.
        proc.on_wait = lambda waits: setattr(proc, "ended", waits >= 4)

    out, was = rq.wait_or_stop(proc, lambda: next(asked), stop, poll=0)
    assert (out, was, stopped) == ("half a run\n", True, [4242])


def test_a_task_that_ends_by_itself_was_not_stopped():
    proc = _Slow()
    proc.ended = True
    assert rq.wait_or_stop(proc, lambda: True, lambda pid: None, poll=0) == ("half a run\n", False)


GRANDCHILD = "import time; time.sleep(120)"
CHILD = (
    "import subprocess, sys; "
    f"g = subprocess.Popen([sys.executable, '-c', {GRANDCHILD!r}]); "
    "print(g.pid, flush=True); "
    "g.wait()"
)


def test_a_real_task_and_the_process_it_started_both_end(tmp_path):
    proc = subprocess.Popen([sys.executable, "-c", CHILD], stdout=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 30
    grandchild = None
    while grandchild is None and time.monotonic() < deadline:
        line = proc.stdout.readline().strip()
        grandchild = int(line) if line else None
    assert grandchild and pid_alive(grandchild)
    began = time.monotonic()
    out, was = rq.wait_or_stop(proc, lambda: True, supervisor._terminate_tree, poll=0.2)
    assert was and time.monotonic() - began < 30
    for _ in range(50):
        if not pid_alive(grandchild):
            break
        time.sleep(0.1)
    assert not pid_alive(grandchild)


# --- what a stopped run leaves ------------------------------------------------------------------------


def test_the_progress_files_and_an_output_this_run_wrote_go_and_an_older_output_stays(q):
    folder = q["progress"]
    for name in ("q7.json", "q7.123.json", "q70.json", "q8.json"):
        (folder / name).write_text("{}", encoding="utf-8")
    new, old = q["tmp"] / "new.json", q["tmp"] / "old.json"
    old.write_text("earlier run", encoding="utf-8")
    os.utime(old, (1_000, 1_000))
    new.write_text("partial", encoding="utf-8")
    since = new.stat().st_mtime - 1
    assert rq.clear_partial({"id": 7, "output": str(new)}, since) == ["q7.json", "q7.123.json", "new.json"]
    assert sorted(p.name for p in folder.iterdir()) == ["q70.json", "q8.json"] and not new.exists()
    assert rq.clear_partial({"id": 7, "output": str(old)}, since) == [] and old.exists()
    assert rq.clear_partial({"id": 7, "output": None}, since) == []


def test_the_note_names_what_went():
    assert rq.stopped_note([]) == "stopped by hand (queue-stop)"
    assert (
        rq.stopped_note(["q7.json", "out.json"]) == "stopped by hand (queue-stop); removed q7.json, out.json"
    )


# --- the runner ---------------------------------------------------------------------------------------


def _run(q, proc, stopped):
    sent = []

    def stop(pid):
        stopped.append(pid)
        proc.ended = True

    result = rq.run_next(
        path=q["db"],
        now=lambda: datetime(2026, 10, 24, 20, 0, tzinfo=ET),
        is_trading_day=lambda d: d.weekday() < 5,
        spawn=lambda argv, **kw: proc,
        notify=lambda level, title, msg: sent.append((level, title, msg)),
        stop=stop,
    )
    return result, sent


def test_a_row_asked_to_stop_is_ended_cleared_and_cancelled(q, monkeypatch):
    monkeypatch.setattr(rq, "STOP_POLL_SECONDS", 0)
    (q["progress"] / "q1.json").write_text("{}", encoding="utf-8")

    def ask(waits):
        if waits == 2:
            assert rq.request_stop(1, path=q["db"])["ok"]

    proc, stopped = _Slow(on_wait=ask), []
    result, sent = _run(q, proc, stopped)
    assert stopped == [4242]
    assert result == {"ok": True, "ran": 1, "status": "cancelled", "exit_code": 1, "removed": ["q1.json"],
                      "recovered": []}  # fmt: skip
    row = _status(q["db"])
    assert row["status"] == "cancelled" and row["pid"] is None and row["exit_code"] == 1
    assert row["note"] == "stopped by hand (queue-stop); removed q1.json" and row["stop_requested_at"] is None
    assert row["finished_at"] and row["lock_retries"] == 0 and row["repeat_passes"] == 0
    assert sent == [("INFO", "Research task stopped: item17/fetch", row["note"])]
    assert not (q["progress"] / "q1.json").exists()


def test_a_request_left_on_a_row_is_cleared_when_it_starts_again(q, monkeypatch):
    monkeypatch.setattr(rq, "STOP_POLL_SECONDS", 0)
    _set(q["db"], "UPDATE tasks SET stop_requested_at = '2026-10-24T19:00:00' WHERE id = 1")
    proc, stopped = _Slow(), []
    proc.on_wait = lambda waits: setattr(proc, "ended", waits >= 3)
    result, _ = _run(q, proc, stopped)
    assert stopped == [] and result["status"] == "failed"  # it ran to its own end (exit 1)
    assert _status(q["db"])["stop_requested_at"] is None


# --- a runner that is gone ----------------------------------------------------------------------------


def test_a_row_asked_to_stop_whose_runner_is_gone_is_cancelled_and_cleared(q, monkeypatch):
    out = q["tmp"] / "out.json"
    out.write_text("partial", encoding="utf-8")
    (q["progress"] / "q1.json").write_text("{}", encoding="utf-8")
    started = datetime.fromtimestamp(out.stat().st_mtime - 5, ET).strftime("%Y-%m-%dT%H:%M:%S")
    _set(q["db"], "UPDATE tasks SET status = 'running', pid = 111, output = ?, started_at = ?,"
                  " stop_requested_at = '2026-10-24T19:00:00' WHERE id = 1", str(out), started)  # fmt: skip
    monkeypatch.setattr(rq, "pid_alive", lambda pid: False)
    conn = rq.connect(q["db"])
    with conn:
        assert rq.recover(conn) == []
    conn.close()
    row = _status(q["db"])
    assert row["status"] == "cancelled" and row["pid"] is None and row["stop_requested_at"] is None
    assert row["note"] == "stopped by hand (queue-stop); removed q1.json, out.json" and not out.exists()


def test_a_gone_runner_with_no_request_is_queued_again_as_before(q, monkeypatch):
    _set(
        q["db"],
        "UPDATE tasks SET status = 'running', pid = 111, started_at = '2026-10-24T19:00:00' WHERE id = 1",
    )
    monkeypatch.setattr(rq, "pid_alive", lambda pid: False)
    conn = rq.connect(q["db"])
    with conn:
        assert rq.recover(conn) == [1]
    conn.close()
    assert _status(q["db"])["status"] == "queued"
