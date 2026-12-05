"""The standing list of research-queue rows that need someone: failures nothing has fixed and rows
held behind a prerequisite. The watchdog reads it without ever writing to the queue's table."""

from __future__ import annotations

import inspect
import sqlite3
from datetime import datetime, timedelta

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
    assert f.members == (f"failed:{a}", f"held:{b}")


def test_a_long_list_is_cut_short_in_words_and_whole_in_members(db):
    ids = [_insert(db, f"step-{i}", "failed") for i in range(11)]
    (f,) = wd._research_queue_findings(rq.attention(db))
    assert f.title == "11 research task(s) need someone"
    assert "and 3 more" in f.message and f.message.count("(task ") == 8
    assert f.members == tuple(f"failed:{i}" for i in reversed(ids))


def test_the_watchdog_run_includes_the_check():
    # `run` gathers every check by name; one left out raises nothing and says nothing.
    assert "findings += _check_research_queue()" in inspect.getsource(wd.run)


def test_an_empty_list_is_an_all_clear_and_an_unreadable_table_is_silence(db):
    rq.rows(db)
    (f,) = wd._research_queue_findings(rq.attention(db))
    assert (f.key, f.status, f.members) == ("research.queue", wd.OK, ())
    assert wd._research_queue_findings(None) == []


def test_the_check_reads_the_queue_and_survives_its_failure(db, monkeypatch):
    _insert(db, "study", "failed")
    monkeypatch.setattr(rq, "db_path", lambda: db)
    assert [f.status for f in wd._check_research_queue()] == [wd.WARN]

    def boom(path=None):
        raise RuntimeError("x")

    monkeypatch.setattr(rq, "attention", boom)
    assert wd._check_research_queue() == []


# --------------------------------------------------------------------------- the runner's part
def test_a_held_row_is_told_once_and_never_again_by_the_runner(db, tmp_path, monkeypatch):
    monkeypatch.setattr(rq, "session_held", lambda state_dir=None: False)
    monkeypatch.setattr(rq, "log_dir", lambda: tmp_path / "logs")
    _insert(db, "fetch", "failed")
    _insert(db, "study", "queued", after="item17/fetch")
    sent = []
    for days in (0, 2, 5):  # the standing list is the watchdog's, so the runner does not repeat itself
        now = datetime(2026, 10, 25, 11, 0, tzinfo=rq.ET) + timedelta(days=days)
        rq.run_next(
            path=db,
            now=lambda now=now: now,
            is_trading_day=lambda d: False,
            spawn=lambda *a, **k: None,
            notify=lambda level, title, msg: sent.append(title),
        )
        with rq.connect(db) as conn:  # held since the first pass, on the test's clock
            conn.execute("UPDATE tasks SET held_at = '2026-10-25T11:00:00' WHERE held_at IS NOT NULL")
    assert sent == ["Research task held: item17/study"]
