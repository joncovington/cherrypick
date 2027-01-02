"""`state/data-gaps.json`: lost data recorded once, whichever process says so, and shown by `status`."""

from __future__ import annotations

import json
import threading
from datetime import date

from cherrypick.core import exitcodes, looplock

from cherrypick import cli
from cherrypick.orchestrator import datagaps, supersnap

LOST = exitcodes.parse_outcome(exitcodes.outcome_line({"a": 81, "b": 81, "c": 75, "d": 0}))


def test_each_lost_part_is_one_row_however_often_it_is_said():
    assert datagaps.record("job", "2026-12-31", LOST) == 2
    assert datagaps.record("job", "2026-12-31", LOST) == 0
    assert datagaps.record("job", "2027-01-04", LOST) == 2
    assert [r["part"] for r in datagaps.load()] == ["a", "b", "a", "b"]  # never the part that is only waiting


def test_a_job_that_names_no_part_is_one_row_for_the_whole_job():
    assert datagaps.record("job", "2026-12-31") == 1
    assert datagaps.record("job", "2026-12-31") == 0
    assert datagaps.load()[0]["part"] is None


def test_a_part_that_names_its_day_is_one_row_whichever_run_finds_it_gone():
    """A late run that evening and the next trading morning's both find the same session's reading gone."""
    said = exitcodes.parse_outcome(exitcodes.outcome_line({"a": 81}, days={"a": "2026-12-31"}))
    assert datagaps.record("job", "2026-12-31", said) == 1
    assert datagaps.record("job", "2027-01-04", said) == 0
    assert [r["day"] for r in datagaps.load()] == ["2026-12-31"]
    said["parts"]["a"]["day"] = "not a day"  # unreadable: the run's own day stands
    assert datagaps.record("job", "2027-01-04", said) == 1
    assert datagaps.load()[-1]["day"] == "2027-01-04"


def test_an_account_number_in_what_it_said_is_masked():
    said = exitcodes.parse_outcome(exitcodes.outcome_line({"a": 81}, said={"a": "account=5WX12345 gone"}))
    datagaps.record("job", "2026-12-31", said)
    assert "5WX12345" not in datagaps.path().read_text(encoding="utf-8")


def test_two_writers_at_once_lose_no_row(monkeypatch):
    """The supervisor and a pipeline both write it. One process is one lock holder, so the lock is stood
    in for here by threads taking turns on the same file."""
    monkeypatch.setattr(looplock, "pid_alive", lambda pid: True)
    monkeypatch.setattr(datagaps, "LOCK_TRIES", 200)
    monkeypatch.setattr(datagaps, "LOCK_PAUSE_SECONDS", 0.01)
    threads = [threading.Thread(target=datagaps.record, args=(f"job{i}", "2026-12-31")) for i in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(r["job"] for r in datagaps.load()) == sorted(f"job{i}" for i in range(12))
    assert not datagaps.path().with_suffix(".lock").exists()


def test_a_lock_nobody_gives_up_does_not_lose_the_gap(monkeypatch):
    monkeypatch.setattr(datagaps, "LOCK_PAUSE_SECONDS", 0)
    monkeypatch.setattr(looplock, "acquire", lambda *a, **k: False)
    datagaps.record("job", "2026-12-31")
    assert [r["job"] for r in datagaps.load()] == ["job"]


def test_status_shows_the_recent_gaps(monkeypatch, capsys):
    datagaps.record("old", "2026-01-02")
    datagaps.record("new", "2026-12-31")
    assert [r["job"] for r in datagaps.recent(date(2027, 1, 1))] == ["new"]
    monkeypatch.setattr(datagaps, "recent", lambda today: [{"job": "new"}])
    monkeypatch.setattr(supersnap, "supervisor_alive", lambda *a: True)
    monkeypatch.setattr(supersnap, "supervisor_snapshot", lambda cfg: {})
    cli.cmd_status({})
    assert json.loads(capsys.readouterr().out)["data_gaps"] == [{"job": "new"}]
