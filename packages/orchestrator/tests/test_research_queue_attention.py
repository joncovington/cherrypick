"""The standing list of research-queue rows that need someone: failures nothing has fixed and rows
held behind a prerequisite. The watchdog reads it without ever writing to the queue's table."""

from __future__ import annotations

import inspect
import sqlite3

import pytest

from cherrypick.orchestrator import researchqueue as rq
from cherrypick.orchestrator import watchdog as wd


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(rq, "build_argv", lambda *a, **k: ["x"])
    return tmp_path / "q.db"


def _insert(db, step, status, study="item17", after=None):
    with rq.connect(db) as conn:
        cur = conn.execute(
            "INSERT INTO tasks (study, step, kind, args, after, status, created_at)"
            " VALUES (?, ?, 'script', '{}', ?, ?, '2026-10-25T10:00:00')",
            (study, step, after, status),
        )
        return cur.lastrowid


def _ids(found):
    return [r["id"] for r in found["failed"]], [r["id"] for r, _ in found["held"]]


def test_an_empty_queue_needs_no_one(db):
    rq.rows(db)
    assert rq.attention(db) == {"failed": [], "held": []}


def test_open_failures_are_listed_newest_first_one_per_job(db):
    a = _insert(db, "study", "failed")
    _insert(db, "fetch", "failed")
    _insert(db, "fetch", "done")  # fixed since
    b = _insert(db, "plan", "stopped")
    c = _insert(db, "smoke", "failed")
    rq.dismiss(c, "the smoke run is not needed", db)
    _insert(db, "report", "failed")
    _insert(db, "report", "queued")  # running again
    d = _insert(db, "study", "failed")  # the same job failing twice is one failure, its newest
    assert a < d
    assert _ids(rq.attention(db)) == ([d, b], [])


def test_held_rows_are_listed_with_why(db):
    a = _insert(db, "fetch", "failed")
    b = _insert(db, "study", "queued", after="item17/fetch")
    _insert(db, "report", "queued", after="item17/study")  # waits on a queued row: not held
    c = _insert(db, "loop", "queued", after="item17/gone")
    found = rq.attention(db)
    assert _ids(found) == ([a], [b, c])
    assert [why for _, why in found["held"]] == [
        "item17/fetch is failed; re-queue it and this row runs once it is done",
        "item17/gone is missing; re-queue it and this row runs once it is done",
    ]


def test_only_a_queued_row_is_held(db):
    _insert(db, "fetch", "failed")
    for status in ("running", "done", "cancelled", "failed"):
        _insert(db, f"was-{status}", status, after="item17/fetch")
    b = _insert(db, "study", "queued", after="item17/fetch")
    assert [r["id"] for r, _ in rq.attention(db)["held"]] == [b]


def test_a_dismissed_failure_still_shows_what_it_holds(db):
    a = _insert(db, "fetch", "failed")
    b = _insert(db, "study", "queued", after="item17/fetch")
    rq.dismiss(a, "the data is not coming", db)
    assert _ids(rq.attention(db)) == ([], [b])


def test_reading_never_writes_or_creates(db, tmp_path):
    missing = tmp_path / "none.db"
    assert rq.attention(missing) is None and not missing.exists()
    _insert(db, "study", "failed")
    with rq.connect(db) as conn:  # a table from before dismissals existed
        conn.execute("ALTER TABLE tasks DROP COLUMN dismissed_at")
        conn.execute("ALTER TABLE tasks DROP COLUMN dismissed_why")
    assert len(rq.attention(db)["failed"]) == 1
    with sqlite3.connect(db) as conn:
        assert "dismissed_at" not in {r[1] for r in conn.execute("PRAGMA table_info(tasks)")}


def test_a_path_with_uri_marks_in_it_is_still_read(tmp_path, monkeypatch):
    monkeypatch.setattr(rq, "build_argv", lambda *a, **k: ["x"])
    odd = tmp_path / "a#b %41"
    odd.mkdir()
    a = _insert(odd / "q.db", "study", "failed")
    assert _ids(rq.attention(odd / "q.db")) == ([a], [])


def test_a_table_that_cannot_be_read_is_none(tmp_path):
    bad = tmp_path / "q.db"
    bad.write_text("not a database", encoding="utf-8")
    assert rq.attention(bad) is None


# --------------------------------------------------------------------------- the watchdog's finding
def test_the_finding_lists_each_row_once_with_what_to_do(db):
    a = _insert(db, "fetch", "failed")
    b = _insert(db, "study", "queued", after="item17/fetch")
    (f,) = wd._research_queue_findings(rq.attention(db))
    assert (f.key, f.status) == ("research.queue", wd.WARN)
    assert f.title == "2 research task(s) need someone"
    assert f"item17/fetch failed (task {a})" in f.message
    assert f"item17/study held (task {b}): item17/fetch is failed" in f.message
    assert "queue-retry" in f.message and "queue-dismiss" in f.message
    assert "queue-list" in f.message  # where each row's log is, now the runner sends no notice
    assert f.members == (f"failed:{a}", f"held:{b}")


def test_a_failed_row_carries_why_it_failed(db):
    a = _insert(db, "study", "failed")
    with rq.connect(db) as conn:
        conn.execute(
            "UPDATE tasks SET note = ? WHERE id = ?", ("exit 1: no such store" + chr(10) + "x" * 400, a)
        )
    (f,) = wd._research_queue_findings(rq.attention(db))
    assert f"item17/study failed (task {a}): exit 1: no such store" in f.message
    assert "x" * 130 not in f.message  # one line of it, cut to a readable length


def test_a_long_first_line_is_cut_at_120_characters(db):
    a = _insert(db, "study", "failed")
    with rq.connect(db) as conn:
        conn.execute("UPDATE tasks SET note = ? WHERE id = ?", ("x" * 400, a))
    (f,) = wd._research_queue_findings(rq.attention(db))
    assert f"(task {a}): " + "x" * 120 + "." in f.message


def test_a_table_that_did_not_open_is_read_once_more_before_it_is_said(db, monkeypatch):
    rq.rows(db)
    monkeypatch.setattr(rq, "db_path", lambda: db)
    answers, calls = [None, {"failed": [], "held": []}], []

    def flaky(path=None):
        calls.append(1)
        return answers.pop(0) if answers else None

    monkeypatch.setattr(rq, "attention", flaky)
    assert [(f.key, f.status) for f in wd._check_research_queue()] == [
        ("research.queue", wd.OK),
        ("research.queue.read", wd.OK),
    ]
    calls.clear()
    paused = []
    monkeypatch.setattr(wd, "_QUEUE_REREAD_SECONDS", 0.5)
    monkeypatch.setattr(wd, "_pause", paused.append)
    assert [f.status for f in wd._check_research_queue()] == [wd.WARN]
    assert len(calls) == 2 and paused == [0.5]  # a pause between the two, or the second is the first again


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    monkeypatch.setattr(wd, "_QUEUE_REREAD_SECONDS", 0)


def test_a_file_with_no_table_yet_needs_no_one(tmp_path, monkeypatch):
    empty = tmp_path / "q.db"
    empty.write_bytes(b"")  # a first connect interrupted before the schema
    assert rq.attention(empty) == {"failed": [], "held": []}
    monkeypatch.setattr(rq, "db_path", lambda: empty)
    assert [(f.key, f.status) for f in wd._check_research_queue()] == [
        ("research.queue", wd.OK),
        ("research.queue.read", wd.OK),
    ]


def test_a_queue_that_is_there_and_cannot_be_read_is_said(tmp_path, monkeypatch):
    bad = tmp_path / "q.db"
    monkeypatch.setattr(rq, "db_path", lambda: bad)
    assert wd._check_research_queue() == []  # no queue yet: nothing to say
    bad.write_text("not a database", encoding="utf-8")
    (f,) = wd._check_research_queue()
    assert (f.key, f.status) == ("research.queue.read", wd.WARN)
    assert "failed or held" in f.message


def test_a_queue_that_reads_clears_the_cannot_read_finding(db, monkeypatch):
    rq.rows(db)
    monkeypatch.setattr(rq, "db_path", lambda: db)
    assert [(f.key, f.status) for f in wd._check_research_queue()] == [
        ("research.queue", wd.OK),
        ("research.queue.read", wd.OK),
    ]


def test_a_long_list_is_cut_short_in_words_and_whole_in_members(db):
    ids = [_insert(db, f"step-{i}", "failed") for i in range(11)]
    (f,) = wd._research_queue_findings(rq.attention(db))
    assert f.title == "11 research task(s) need someone"
    assert "and 3 more" in f.message and f.message.count("(task ") == 8
    assert f.members == tuple(f"failed:{i}" for i in reversed(ids))


def test_the_watchdog_run_includes_the_check():
    # `run` gathers every check by name; one left out raises nothing and says nothing.
    assert "findings += _check_research_queue()" in inspect.getsource(wd.run)


def test_an_empty_list_is_an_all_clear_and_no_reading_is_no_finding_here(db):
    rq.rows(db)
    (f,) = wd._research_queue_findings(rq.attention(db))
    assert (f.key, f.status, f.members) == ("research.queue", wd.OK, ())
    assert wd._research_queue_findings(None) == []


def test_the_check_reads_the_queue_and_survives_its_failure(db, monkeypatch):
    _insert(db, "study", "failed")
    monkeypatch.setattr(rq, "db_path", lambda: db)
    assert [f.status for f in wd._check_research_queue()] == [wd.WARN, wd.OK]

    def boom(path=None):
        raise RuntimeError("x")

    monkeypatch.setattr(rq, "attention", boom)
    (f,) = wd._check_research_queue()
    assert (f.key, f.status) == ("research.queue.read", wd.WARN)
    assert "RuntimeError: x" in f.message  # a fault in the reading is named, not passed off as a lock


# --------------------------------------------------------------------------- doctor's line
def test_doctor_shows_the_watchdogs_reading_of_the_queue(db, monkeypatch):
    from cherrypick.orchestrator import doctor

    monkeypatch.setattr(rq, "db_path", lambda: db)
    rq.rows(db)
    assert [(c.name, c.status) for c in doctor._research_queue_checks()] == [
        ("research.queue", doctor.OK),
        ("research.queue.read", doctor.OK),
    ]
    a = _insert(db, "study", "failed")
    queue, _read = doctor._research_queue_checks()
    assert (queue.name, queue.status) == ("research.queue", doctor.WARN)
    assert queue.detail.startswith("1 research task(s) need someone: ")
    assert f"item17/study failed (task {a})" in queue.detail and "queue-retry" in queue.detail


def test_doctor_says_nothing_of_a_queue_that_is_not_there(tmp_path, monkeypatch):
    from cherrypick.orchestrator import doctor

    monkeypatch.setattr(rq, "db_path", lambda: tmp_path / "none.db")
    assert doctor._research_queue_checks() == []


def test_doctor_reads_once_and_says_so_when_the_queue_does_not_open(db, monkeypatch):
    from cherrypick.orchestrator import doctor

    monkeypatch.setattr(rq, "db_path", lambda: db)
    rq.rows(db)
    reads = []
    monkeypatch.setattr(rq, "attention", lambda: reads.append(1))
    monkeypatch.setattr(wd, "_pause", lambda s: pytest.fail("doctor is asked for often and never waits"))
    (c,) = doctor._research_queue_checks()
    assert (c.name, c.status) == ("research.queue.read", doctor.WARN)
    assert c.detail.startswith("The research queue could not be read: ")
    assert reads == [1]


def test_a_reading_that_raises_costs_doctor_one_line_not_the_report(monkeypatch):
    from cherrypick.orchestrator import doctor

    def boom(**_):
        raise KeyError("study")

    monkeypatch.setattr(wd, "_check_research_queue", boom)
    (c,) = doctor._research_queue_checks()
    assert (c.name, c.status) == ("research.queue.read", doctor.WARN)
    assert "KeyError" in c.detail


def test_doctor_runs_the_queue_check(monkeypatch):
    from cherrypick.orchestrator import doctor

    # `run` gathers every check by name; one left out raises nothing and says nothing. The fast run
    # is the one asked for most often, so the line must hold there too.
    row = doctor.Check("research.queue", doctor.WARN, "one task needs someone")
    monkeypatch.setattr(doctor, "_research_queue_checks", lambda: [row])
    cfg = {"timezone": "America/New_York", "modules": {}, "notify": {"channels": ["log"]}}
    assert row in doctor.run(cfg, fast=True)


def _running(db, step, started="2026-10-25T10:00:00"):
    i = _insert(db, step, "running")
    with rq.connect(db) as conn:
        conn.execute("UPDATE tasks SET started_at = ? WHERE id = ?", (started, i))
    return i


def test_a_running_task_that_has_reported_nothing_for_the_stall_time_is_quiet(db, tmp_path):
    import json
    from datetime import datetime

    from cherrypick.core import progress
    from cherrypick.core.clock import ET

    start = datetime(2026, 10, 25, 10, 0, tzinfo=ET).timestamp()
    prog = tmp_path / "progress"
    prog.mkdir()
    talking, silent, fileless, young = (_running(db, s) for s in ("talking", "silent", "fileless", "young"))
    with rq.connect(db) as conn:  # started a minute before `now`: not yet quiet without a file
        conn.execute("UPDATE tasks SET started_at = '2026-10-25T10:20:00' WHERE id = ?", (young,))
    for i, at in ((talking, start + 1150), (silent, start + 60)):
        doc = {"job": f"q{i}", "pid": __import__("os").getpid(), "state": "running",
               "updated_at": at, "phases": [{"name": "entries", "done": 1, "total": 9}]}  # fmt: skip
        (prog / f"q{i}.json").write_text(json.dumps(doc), encoding="utf-8")
    now = start + 1260  # 21 minutes in
    got = rq.quiet(db, now=now, directory=prog)
    assert [r["id"] for r, _ in got] == [silent, fileless]
    assert "no progress report for 20 min" in got[0][1]
    assert "no progress file" in got[1][1]
    assert progress.STALL_SECONDS == 600


def test_the_watchdog_names_a_quiet_task(db):
    i = _running(db, "study")
    (f,) = wd._research_queue_findings(
        {"failed": [], "held": []}, [(rq.rows(db)[0], "no progress report for 20 min")]
    )
    assert f.status == wd.WARN and f"quiet:{i}" in f.members
    assert "no progress report for 20 min" in f.message
