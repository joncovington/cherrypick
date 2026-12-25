"""The queue's progress is what each job writes (core.progress), read from files: a task is handed its
file when it starts, and queue-list attaches it -- and any run started by hand -- without spawning."""

from __future__ import annotations

import json
import os
from types import SimpleNamespace

import pytest
from cherrypick.core import progress

from cherrypick.orchestrator import researchqueue as rq


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path / "home"))
    monkeypatch.delenv(progress.ENV, raising=False)
    monkeypatch.setattr(rq, "build_argv", lambda *a, **k: ["x"])
    monkeypatch.setattr(rq, "session_held", lambda state_dir=None: False)
    monkeypatch.setattr(rq, "log_dir", lambda: tmp_path / "logs")
    monkeypatch.setattr(rq, "db_path", lambda: tmp_path / "q.db")
    return tmp_path / "q.db"


class _Proc:
    pid = 4321
    returncode = 0

    def communicate(self, timeout=None):
        return "", None


def test_a_task_is_handed_its_own_progress_file(db):
    from datetime import datetime

    rq.add("item19", "script", {}, step="study", path=db)
    seen = {}

    def spawn(argv, **kw):
        seen.update(kw)
        return _Proc()

    rq.run_next(
        path=db,
        now=lambda: datetime(2026, 10, 27, 12, 0, tzinfo=rq.ET),
        is_trading_day=lambda d: False,
        spawn=spawn,
        notify=lambda *a: None,
    )
    with rq.connect(db) as conn:
        task_id = conn.execute("SELECT id FROM tasks").fetchone()[0]
    assert seen["env"][progress.ENV] == str(rq.progress_file(task_id))
    assert rq.progress_file(task_id).name == f"q{task_id}.json"


def test_queue_list_reads_progress_files_and_shows_hand_started_runs(db, monkeypatch, capsys):
    from cherrypick import cli

    rq.add("item19", "script", {}, step="study", path=db)
    with rq.connect(db) as conn:
        task_id = conn.execute("SELECT id FROM tasks").fetchone()[0]
    queued = progress.Reporter("backtest-validate", path=rq.progress_file(task_id), throttle_s=0)
    queued.phase("sessions", total=4, unit="days")
    queued.advance("sessions", 1, current="2026-10-13")
    monkeypatch.delenv(progress.ENV, raising=False)
    by_hand = progress.Reporter("backtest-run-meic")  # no file given: a run started by hand
    by_hand.phase("sessions", total=10)

    def no_spawning(*a, **k):
        raise AssertionError("queue-list must not start a process to measure progress")

    monkeypatch.setattr(rq.subprocess, "run", no_spawning)
    cli.cmd_queue_list({}, SimpleNamespace(study=None))
    out = json.loads(capsys.readouterr().out)
    row = out["tasks"][0]
    assert row["progress"]["phases"][0]["done"] == 1 and "sessions 1/4 days" in row["progress"]["line"]
    assert [v["job"] for v in out["by_hand"]] == ["backtest-run-meic"]
    assert out["by_hand"][0]["file"] == f"backtest-run-meic-{os.getpid()}"


def test_only_a_queue_rows_progress_carries_its_symbol_counts(db, monkeypatch, capsys):
    """Finished full-set runs hold thousands of them each, and no page shows a hand run's."""
    from cherrypick import cli

    rq.add("item19", "script", {}, step="study", path=db)
    with rq.connect(db) as conn:
        task_id = conn.execute("SELECT id FROM tasks").fetchone()[0]
    for path in (rq.progress_file(task_id), None):
        monkeypatch.delenv(progress.ENV, raising=False)  # a reporter leaves its file for its children
        job = progress.Reporter("backtest-fetch", path=path, throttle_s=0)
        job.phase("days", total=2)
        job.advance("days", 1, key="SPX")
    cli.cmd_queue_list({}, SimpleNamespace(study=None))
    out = json.loads(capsys.readouterr().out)
    assert out["tasks"][0]["progress"]["by_symbol"]["SPX"]["done"] == 1
    assert [v["job"] for v in out["by_hand"]] == ["backtest-fetch"]
    hand = out["by_hand"][0]
    assert "by_symbol" not in hand and "by" not in hand["phases"][0] and hand["phases"][0]["done"] == 1


def test_queue_list_says_a_row_waits_for_the_running_one_that_writes_its_output(db, monkeypatch, capsys):
    from cherrypick import cli

    rq.add("item19", "script", {}, step="study", path=db)
    rq.add("item19", "script", {}, step="rerun", path=db)
    rq.add("item20", "script", {}, step="study", path=db)
    with rq.connect(db) as conn:
        conn.execute("UPDATE tasks SET output = 'research/item19.json' WHERE study = 'item19'")
        conn.execute("UPDATE tasks SET status = 'running', pid = ? WHERE step = 'study' AND study = 'item19'",
                     (os.getpid(),))  # fmt: skip
    cli.cmd_queue_list({}, SimpleNamespace(study=None))
    out = json.loads(capsys.readouterr().out)
    waits = {t["name"]: t.get("waits") for t in out["tasks"]}
    assert waits["item19/rerun"] == "waits for item19/study, which writes the same output"
    assert waits["item20/study"] == "ready"


def test_queue_list_keeps_an_open_decision_past_its_newest_rows(db, monkeypatch, capsys):
    from cherrypick import cli

    asked = json.dumps({"log": "x", "decision": {"item72": {"said": "a1 fail to pass", "digest": "d"}}})
    with rq.connect(db) as conn:
        for step, result, aside in (
            ("item72", asked, None),
            ("item43", asked, "2026-12-01"),
            ("item9", None, None),
        ):
            conn.execute(
                "INSERT INTO tasks (study, step, kind, args, status, created_at, result, dismissed_at)"
                " VALUES ('reproduce', ?, 'script', '{}', 'failed', '2026-10-25T10:00:00', ?, ?)",
                (step, result, aside),
            )
        conn.executemany(
            "INSERT INTO tasks (study, step, kind, args, status, created_at)"
            " VALUES ('item1', ?, 'script', '{}', 'done', '2026-10-25T10:00:00')",
            [(f"s{i}",) for i in range(200)],
        )
    cli.cmd_queue_list({}, SimpleNamespace(study=None))
    tasks = json.loads(capsys.readouterr().out)["tasks"]
    assert len(tasks) == 201 and [t["step"] for t in tasks if t["study"] == "reproduce"] == ["item72"]
