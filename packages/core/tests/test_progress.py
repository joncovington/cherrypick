"""core.progress: a job's own file, a child's sibling, and the view joined from both."""

from __future__ import annotations

import json
import os

import pytest

from cherrypick.core import looplock, progress

_REAL_PID_REUSED = progress._pid_reused


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture(autouse=True)
def _no_inherited_file(monkeypatch, tmp_path):
    monkeypatch.delenv(progress.ENV, raising=False)
    monkeypatch.delenv(progress.SCHEDULED_ENV, raising=False)
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path / "home"))
    # The fake clocks below start at 1000.0, long before this test process: only the reuse test
    # asks the real question.
    monkeypatch.setattr(progress, "_pid_reused", lambda pid, since: False)


def _doc(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_track_counts_a_loop_overall_and_per_symbol_and_finishes_its_file(tmp_path, monkeypatch):
    monkeypatch.setattr(progress, "_pid_alive", lambda pid: True)
    rows = [{"fund": "SPY"}, {"fund": "QQQ"}, {"fund": "SPY"}]
    seen = []
    for r in progress.track(rows, job="item-study", phase="trades", key=lambda r: r["fund"]):
        seen.append(r["fund"])
    assert seen == ["SPY", "QQQ", "SPY"]
    (view,) = progress.read_all()
    assert view["state"] == "done" and view["fraction"] == 1.0
    assert view["by_symbol"]["SPY"] == {"done": 2, "total": 2, "share": 1.0}
    with pytest.raises(RuntimeError):
        for _ in progress.track(rows, job="item-fail", phase="trades"):
            raise RuntimeError("boom")
    view = {v["job"]: v for v in progress.read_all()}["item-fail"]
    assert view["state"] == "failed" and view["note"] == "stopped at 0/3"


def test_a_phase_split_by_symbol_counts_each_and_the_whole(tmp_path, monkeypatch):
    monkeypatch.setattr(progress, "_pid_alive", lambda pid: True)
    clock, path = Clock(), tmp_path / "q7.json"
    rep = progress.Reporter("fetch", path=path, clock=clock, throttle_s=0)
    keys = ["SPX", "SPX", "QQQ", "SPX"]
    assert progress.counts_by(keys) == {"SPX": 3, "QQQ": 1}
    rep.phase("requests", total=len(keys), unit="windows", by=progress.counts_by(keys))
    rep.advance("requests", key="SPX")
    rep.advance("requests", key="SPX", skipped=True)
    rep.advance("requests", key="IWM")  # not opened with it: counted, with no total
    clock.t += 10
    view = progress.read_job("q7", tmp_path, now=clock.t)
    assert view["fraction"] == pytest.approx(3 / 4)
    assert view["by_symbol"] == {
        "SPX": {"done": 2, "total": 3, "share": pytest.approx(0.6667, abs=1e-4)},
        "QQQ": {"done": 0, "total": 1, "share": 0.0},
        "IWM": {"done": 1, "total": None, "share": None},
    }
    assert "[IWM 1]" in view["line"]
    rep.advance("requests", key="QQQ")
    assert "[QQQ 1/1]" in progress.read_job("q7", tmp_path, now=clock.t)["line"]
    rep.phase("requests", total=2)  # reopened without a split: the old split goes
    assert progress.read_job("q7", tmp_path, now=clock.t)["by_symbol"] is None


def test_a_hand_started_job_writes_its_own_file_and_names_it_for_children(tmp_path):
    rep = progress.Reporter("backtest-validate", clock=Clock())
    assert rep.path == progress.progress_dir() / f"backtest-validate-{os.getpid()}.json"
    assert os.environ[progress.ENV] == str(rep.path)
    assert _doc(rep.path)["state"] == "running"


def test_phases_count_and_the_final_state_is_written_on_exit(tmp_path):
    path = tmp_path / "q3.json"
    with progress.Reporter("validate", path=path, clock=Clock(), throttle_s=0) as rep:
        rep.phase("sessions", total=4, unit="days")
        rep.advance("sessions", current="2026-10-13")
        rep.advance("sessions", current="2026-10-14")
        doc = _doc(path)
        assert doc["phases"][0]["done"] == 2 and doc["phases"][0]["current"] == "2026-10-14"
    assert _doc(path)["state"] == "done"


def test_an_exception_leaves_the_job_marked_failed(tmp_path):
    path = tmp_path / "q4.json"
    with pytest.raises(RuntimeError), progress.Reporter("run", path=path, clock=Clock()):
        raise RuntimeError("boom")
    assert _doc(path)["state"] == "failed"


def test_a_failure_the_job_wrote_is_not_overwritten_on_a_normal_exit(tmp_path):
    path = tmp_path / "q10.json"
    with progress.Reporter("check", path=path, clock=Clock()) as rep:
        rep.finish("failed")  # then returns an error reply, no exception
    assert _doc(path)["state"] == "failed"


def test_writes_are_throttled_but_phase_changes_are_not(tmp_path):
    clock = Clock()
    path = tmp_path / "q5.json"
    rep = progress.Reporter("run", path=path, clock=clock, throttle_s=1.0)
    rep.phase("sessions", total=10)
    rep.advance("sessions")  # same instant: held back
    assert _doc(path)["phases"][0]["done"] == 0
    clock.t += 2
    rep.advance("sessions")
    assert _doc(path)["phases"][0]["done"] == 2


def test_flush_writes_past_the_throttle(tmp_path):
    """A step that will take minutes is written when it starts, not when the next write is due."""
    clock = Clock()
    path = tmp_path / "q6.json"
    rep = progress.Reporter("run", path=path, clock=clock, throttle_s=1.0)
    rep.phase("load", total=3)
    rep.advance("load")
    rep.at("load", "history")  # same instant: held back
    assert _doc(path)["phases"][0]["current"] is None
    rep.flush()
    got = _doc(path)["phases"][0]
    assert (got["done"], got["current"]) == (1, "history")


def test_a_child_reports_beside_its_parent_and_the_view_nests_them(tmp_path, monkeypatch):
    """A validation and its replay subprocess are two processes; neither may write the other's file."""
    clock = Clock()
    root = tmp_path / "q3.json"
    parent = progress.Reporter("validate", path=root, clock=clock, throttle_s=0)
    parent.phase("decisions", total=3, unit="sources")
    parent.advance("decisions", 0, current="vendor")
    # The child: another pid owns the root file.
    monkeypatch.setattr(progress, "_owner_pid", lambda p: os.getpid() + 1)
    monkeypatch.setattr(progress, "_pid_alive", lambda pid: True)
    child = progress.Reporter("meic-replay-check", clock=clock, throttle_s=0)
    assert child.parent == "q3" and child.path.name == f"q3.{os.getpid()}.json"
    child.phase("sessions", total=4, unit="days")
    child.advance("sessions", 2, current="2026-10-15")
    view = progress.read_job("q3", tmp_path, now=clock.t)
    assert [p["name"] for p in view["phases"]] == ["decisions", "sessions"]
    assert view["fraction"] == pytest.approx((0 + 2 / 4) / 3, abs=1e-4)
    assert "decisions 0/3 sources (vendor) · sessions 2/4 days (2026-10-15)" in view["line"]


def test_every_live_child_joins_the_view_outermost_first(tmp_path, monkeypatch):
    """A reproduce run's study and the runner inside it are both children of the reproduce file. The
    study notes each runner log line, so it is often the latest written: the view must still carry the
    runner's sessions, nested inside the study's phase (2026-12-20, item 149 read "replay 0/1")."""
    monkeypatch.setattr(progress, "_pid_alive", lambda pid: True)

    def write(name, doc):
        (tmp_path / f"{name}.json").write_text(json.dumps(doc), encoding="utf-8")

    base = {"pid": 1, "state": "running", "note": None}
    write(
        "q9",
        {
            **base,
            "job": "reproduce",
            "parent": None,
            "started_at": 100.0,
            "updated_at": 100.0,
            "phases": [{"name": "studies", "done": 0, "total": 1, "started_at": 100.0}],
        },
    )
    write(
        "q9.2",
        {
            **base,
            "job": "study",
            "parent": "q9",
            "started_at": 110.0,
            "updated_at": 500.0,
            "phases": [{"name": "replay", "done": 0, "total": 1, "started_at": 110.0}],
        },
    )
    write(
        "q9.3",
        {
            **base,
            "job": "runner",
            "parent": "q9",
            "started_at": 120.0,
            "updated_at": 499.0,
            "phases": [
                {
                    "name": "sessions",
                    "done": 3,
                    "total": 4,
                    "started_at": 120.0,
                    "by": {"SPX": {"done": 3, "total": 4}},
                }
            ],
        },
    )
    write(
        "q9.4",
        {
            **base,
            "job": "old",
            "parent": "q9",
            "state": "done",
            "started_at": 105.0,
            "updated_at": 106.0,
            "phases": [{"name": "gone", "done": 1, "total": 1}],
        },
    )
    view = progress.read_job("q9", tmp_path, now=500.0)
    assert [p["name"] for p in view["phases"]] == ["studies", "replay", "sessions"]
    assert view["fraction"] == pytest.approx(3 / 4, abs=1e-4)
    assert "sessions 3/4" in view["line"]
    # The chip reads the innermost split, the runner's symbol, not the reproduce run's study key.
    (tmp_path / "q9.json").write_text(
        json.dumps(
            {
                **base,
                "job": "reproduce",
                "parent": None,
                "started_at": 100.0,
                "updated_at": 100.0,
                "phases": [
                    {
                        "name": "studies",
                        "done": 0,
                        "total": 1,
                        "started_at": 100.0,
                        "by": {"item149": {"done": 0, "total": 1}},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    view = progress.read_job("q9", tmp_path, now=500.0)
    assert view["by_symbol"] == {"SPX": {"done": 3, "total": 4, "share": 0.75}}


def test_the_eta_comes_from_the_overall_fraction(tmp_path, monkeypatch):
    monkeypatch.setattr(progress, "_pid_alive", lambda pid: True)
    clock = Clock(1000.0)
    path = tmp_path / "q6.json"
    rep = progress.Reporter("run", path=path, clock=clock, throttle_s=0)
    rep.phase("sessions", total=4)
    clock.t = 1600.0
    rep.advance("sessions")  # a quarter done in 600 s
    view = progress.read_job("q6", tmp_path, now=clock.t)
    assert view["eta_s"] == 1800 and "~00:30 remaining" in view["line"]


def test_the_eta_does_not_count_a_phase_the_job_has_closed(tmp_path, monkeypatch):
    """The time before the first counted phase opened is no part of the pace of what is left: a long
    load the job has closed does not inflate the estimate for the sessions after it."""
    monkeypatch.setattr(progress, "_pid_alive", lambda pid: True)
    clock = Clock(1000.0)
    path = tmp_path / "q12.json"
    rep = progress.Reporter("run", path=path, clock=clock, throttle_s=0)
    rep.phase("load", total=3, unit="steps")
    clock.t = 4800.0  # an hour on the load
    rep.close_phase("load")
    rep.phase("sessions", total=100, unit="days")
    clock.t = 4900.0
    rep.advance("sessions", 10)  # 10 s each
    view = progress.read_job("q12", tmp_path, now=clock.t)
    assert view["rate"] == {"phase": "sessions", "seconds_each": 10.0}
    assert view["eta_s"] == 900, "90 sessions left at 10 s each, not the job's hour over 10%"


def test_the_eta_does_not_count_an_open_phase_that_counts_nothing(tmp_path, monkeypatch):
    """The share leaves a phase with no total out, so the time it has been open is no pace either."""
    monkeypatch.setattr(progress, "_pid_alive", lambda pid: True)
    clock = Clock(1000.0)
    path = tmp_path / "q13.json"
    rep = progress.Reporter("run", path=path, clock=clock, throttle_s=0)
    rep.at("load", "history")  # opens `load` with no total, and it stays open
    clock.t = 4800.0
    rep.phase("sessions", total=100, unit="days")
    clock.t = 4900.0
    rep.advance("sessions", 10)
    view = progress.read_job("q13", tmp_path, now=clock.t)
    assert view["eta_s"] == 900, "90 sessions left at 10 s each, not the hour `load` has been open"


def test_a_job_counted_in_steps_estimates_only_the_step_under_way(tmp_path, monkeypatch):
    """2026-11-18: the full set's SPX fetch, 1296 of 1511 sessions in five hours, then a VIX pass,
    read 43% and six hours left: the overall share counted the light VIX step the same as the
    sessions. The steps are unlike, so the time left is the running step's, from its own pace."""
    monkeypatch.setattr(progress, "_pid_alive", lambda pid: True)
    clock = Clock(1000.0)
    path = tmp_path / "q11.json"
    rep = progress.Reporter("fetch", path=path, clock=clock, throttle_s=0)
    rep.phase("steps", total=2, unit="steps")
    rep.at("steps", "sessions")
    rep.phase("sessions", total=100, unit="sessions")
    clock.t = 1800.0
    rep.advance("sessions", 80)  # 10 s each
    view = progress.read_job("q11", tmp_path, now=clock.t)
    assert view["fraction"] == 0.4
    assert view["eta_s"] == 200, "20 sessions left at 10 s each, not the job's pace over 40%"
    assert view["steps_after"] == 1
    assert "~00:03 remaining in this step, then 1 more step" in view["line"]
    rep.close_phase("sessions")
    rep.advance("steps", current="vix")
    rep.phase("vix", total=10, unit="sessions")
    clock.t = 1810.0
    rep.advance("vix", 5)
    view = progress.read_job("q11", tmp_path, now=clock.t)
    assert view["eta_s"] == 10 and view["steps_after"] == 0
    assert view["line"].endswith("<00:01 remaining in this step")


def test_a_job_without_steps_says_nothing_of_steps(tmp_path, monkeypatch):
    monkeypatch.setattr(progress, "_pid_alive", lambda pid: True)
    clock = Clock(1000.0)
    path = tmp_path / "q12.json"
    rep = progress.Reporter("run", path=path, clock=clock, throttle_s=0)
    rep.phase("sessions", total=4)
    clock.t = 1600.0
    rep.advance("sessions")
    view = progress.read_job("q12", tmp_path, now=clock.t)
    assert view["steps_after"] is None and "step" not in view["line"]


def test_the_rate_is_the_innermost_counted_phase_per_item(tmp_path, monkeypatch):
    monkeypatch.setattr(progress, "_pid_alive", lambda pid: True)
    clock = Clock(1000.0)
    path = tmp_path / "q9.json"
    rep = progress.Reporter("run", path=path, clock=clock, throttle_s=0)
    rep.phase("days", total=10)
    clock.t = 1100.0
    rep.phase("paths", total=50, unit="expiries")  # nested; its own clock starts here
    clock.t = 1182.0
    rep.advance("paths", 10, current="TSLA 2018-12-28")
    view = progress.read_job("q9", tmp_path, now=clock.t)
    assert view["rate"] == {"phase": "paths", "seconds_each": 8.2}
    assert "(TSLA 2018-12-28) · 8.2 s/path · ~" in view["line"]


def test_a_resumed_split_shows_what_it_holds_at_once_not_after_its_first_item(tmp_path, monkeypatch):
    # A fetch whose first request takes a minute must not read 0 of N for that minute.
    monkeypatch.setattr(progress, "_pid_alive", lambda pid: True)
    clock, path = Clock(), tmp_path / "q7.json"
    rep = progress.Reporter("fetch", path=path, clock=clock, throttle_s=60)
    rep.split("sessions", ["SPX"] * 5, unit="sessions", done=["SPX"] * 3)
    (phase,) = _doc(path)["phases"]
    assert (phase["done"], phase["total"], phase["by"]["SPX"]["done"]) == (3, 5, 3)


def test_skipped_items_count_as_done_but_not_toward_the_rate_or_the_eta(tmp_path, monkeypatch):
    """2026-11-06: item 44 resumed with 493 of 783 sessions finished; counted as worked, they read
    4.3 s a session and 18 minutes left where it took 57 s and about four hours."""
    monkeypatch.setattr(progress, "_pid_alive", lambda pid: True)
    clock = Clock(1000.0)
    path = tmp_path / "q7.json"
    rep = progress.Reporter("run", path=path, clock=clock, throttle_s=0)
    rep.phase("sessions", total=100, unit="days")
    rep.advance("sessions", 60, skipped=True)  # a resume's finished sessions, read back at once
    clock.t = 1600.0
    rep.advance("sessions", 10)  # ten replayed in 600 s
    view = progress.read_job("q7", tmp_path, now=clock.t)
    assert view["fraction"] == 0.7, "skipped sessions still count toward the share done"
    assert view["rate"] == {"phase": "sessions", "seconds_each": 60.0}
    assert view["eta_s"] == 1800, "30 left at 60 s each"
    assert "60.0 s/session" in view["line"] and "~00:30 remaining" in view["line"]
    rep.phase("sessions", total=100)  # a phase reopened starts afresh
    assert "skipped" not in rep.doc["phases"][0]


def test_a_fast_phase_reads_as_items_per_second_and_an_uncounted_one_has_no_rate():
    def line(rate):
        return progress.summary_line({"phases": [], "eta_s": None, "rate": rate})

    assert line({"phase": "symbol-days", "seconds_each": 0.25}) == "4.0 symbol-days/s"
    assert line({"phase": "symbol-days", "seconds_each": 2.0}) == "2.0 s/symbol-day"
    assert line(None) == ""


def test_the_eta_reads_as_hours_and_minutes():
    def line(eta_s):
        return progress.summary_line({"phases": [], "eta_s": eta_s})

    assert line(5 * 3600 + 7 * 60) == "~05:07 remaining"
    assert line(29) == "<00:01 remaining"


def test_a_live_job_with_no_update_reads_stalled_and_a_dead_one_orphaned(tmp_path, monkeypatch):
    clock = Clock(1000.0)
    path = tmp_path / "q7.json"
    rep = progress.Reporter("run", path=path, clock=clock)
    rep.phase("sessions", total=4)
    monkeypatch.setattr(progress, "_pid_alive", lambda pid: True)
    assert progress.read_job("q7", tmp_path, now=1000.0 + progress.STALL_SECONDS + 1)["state"] == "stalled"
    monkeypatch.setattr(progress, "_pid_alive", lambda pid: False)
    assert progress.read_job("q7", tmp_path, now=1001.0)["state"] == "orphaned"


def test_a_job_whose_pid_now_names_a_younger_process_reads_orphaned(tmp_path, monkeypatch):
    """2026-12-02: a fetch died and its PID came back as a service's svchost, so the card read
    `stalled` for hours. A process created after the job started cannot be the job. The real probe:
    this test process, as the job's PID, against a start an hour before it existed."""
    import time

    monkeypatch.setattr(progress, "_pid_reused", _REAL_PID_REUSED)
    born = looplock.process_start_time(os.getpid())
    if born is None:
        pytest.skip("no creation-time probe on this platform")
    path = tmp_path / "fetch-1.json"
    rep = progress.Reporter("fetch", path=path, clock=lambda: born - 3600)
    rep.phase("sessions", total=4)
    assert progress.read_job("fetch-1", tmp_path, now=time.time())["state"] == "orphaned"
    current = progress.Reporter("fetch", path=tmp_path / "fetch-2.json")
    current.phase("sessions", total=4)
    assert progress.read_job("fetch-2", tmp_path)["state"] == "running"


def test_a_scheduled_run_says_which_job_and_a_hand_run_says_hand(tmp_path, monkeypatch):
    """The console's "started by hand" lane held the supervisor's nightly fetch: a file outside the
    queue was all it could see. The supervisor names its job; a file from before the field says
    neither."""
    monkeypatch.setenv(progress.SCHEDULED_ENV, "backtest-fetch")
    progress.Reporter("fetch", path=tmp_path / "a.json").finish("done")
    monkeypatch.delenv(progress.SCHEDULED_ENV)
    progress.Reporter("fetch", path=tmp_path / "b.json").finish("done")
    (tmp_path / "c.json").write_text(
        json.dumps(
            {
                "job": "fetch",
                "pid": 1,
                "parent": None,
                "started_at": 1.0,
                "updated_at": 1.0,
                "state": "done",
                "phases": [],
            }
        ),
        encoding="utf-8",
    )
    origin = {v["file"]: (v["origin"], v["scheduled_job"]) for v in progress.read_all(tmp_path)}
    assert origin == {"a": ("scheduled", "backtest-fetch"), "b": ("hand", None), "c": (None, None)}


def test_a_stale_file_from_a_dead_run_is_taken_over_not_nested_under(tmp_path, monkeypatch):
    path = tmp_path / "q8.json"
    path.write_text(json.dumps({"job": "old", "pid": 999999, "state": "running", "phases": []}))
    monkeypatch.setattr(progress, "_pid_alive", lambda pid: False)
    rep = progress.Reporter("run", path=path, clock=Clock())
    assert rep.parent is None and rep.path == path and _doc(path)["pid"] == os.getpid()


def test_prune_keeps_running_and_recent_files(tmp_path, monkeypatch):
    monkeypatch.setattr(progress, "_pid_alive", lambda pid: False)
    old = 1000.0
    now = old + 31 * 86400
    for name, state, stamp in (("q1", "done", old), ("q2", "done", now - 60), ("q3", "failed", old)):
        (tmp_path / f"{name}.json").write_text(json.dumps({"pid": 1, "state": state, "updated_at": stamp}))
    assert progress.prune(tmp_path, now=now) == 2
    assert [p.stem for p in tmp_path.glob("*.json")] == ["q2"]


def test_prune_daily_looks_once_a_day(tmp_path, monkeypatch):
    monkeypatch.setattr(progress, "_pid_alive", lambda pid: False)
    now = 1000.0 + 40 * 86400

    def old_file():
        (tmp_path / "q1.json").write_text(json.dumps({"pid": 1, "state": "done", "updated_at": 1000.0}))

    old_file()
    assert progress.prune_daily(tmp_path, now=now) == 1
    old_file()
    assert progress.prune_daily(tmp_path, now=now + 86399) == 0
    assert progress.prune_daily(tmp_path, now=now + 86400) == 1
    assert progress.read_all(tmp_path) == []  # the stamp is not read as a job


def test_prune_daily_makes_no_folder(tmp_path):
    assert progress.prune_daily(tmp_path / "none") == 0
    assert not (tmp_path / "none").exists()


def test_read_all_never_opens_a_file_it_does_not_want(tmp_path, monkeypatch):
    for stem in ("q1", "q1.77", "q2", "fetch-9"):
        doc = {"job": stem, "pid": 1, "state": "done", "phases": [], "parent": "q1" if "." in stem else None}
        (tmp_path / f"{stem}.json").write_text(json.dumps(doc))
    opened = []
    load = progress._load
    monkeypatch.setattr(progress, "_load", lambda path: opened.append(path.stem) or load(path))
    views = progress.read_all(tmp_path, want=lambda stem: not stem.startswith("q1"))
    assert sorted(v["file"] for v in views) == ["fetch-9", "q2"] == sorted(opened)


def test_a_failed_write_never_raises_into_the_job(tmp_path, monkeypatch):
    def broken(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(progress, "write_json_atomic", broken)
    with progress.Reporter("run", path=tmp_path / "q9.json", clock=Clock()) as rep:
        rep.phase("sessions", total=2)
        rep.advance("sessions")


def test_a_split_with_nothing_held_does_not_write_a_second_time(tmp_path, monkeypatch):
    monkeypatch.setattr(progress, "_pid_alive", lambda pid: True)
    clock, path = Clock(), tmp_path / "q7.json"
    rep = progress.Reporter("fetch", path=path, clock=clock, throttle_s=60)
    writes = []
    real = rep._write
    rep._write = lambda **kw: (writes.append(kw), real(**kw))[1]
    rep.split("sessions", ["SPX"] * 5, unit="sessions", done=(k for k in ()))  # a generator, empty
    assert [w for w in writes if w.get("force")] == [{"force": True}]  # the phase's own, no flush after


def test_a_second_reporter_in_one_process_nests_instead_of_overwriting(tmp_path):
    """A study's reporter and the backtest runner's own, in one process, on the queue's file: the
    runner's sessions are counted beside the study's replay, and its finish leaves the study running."""
    clock = Clock()
    root = tmp_path / "q9.json"
    study = progress.Reporter("item167-study", path=root, clock=clock, throttle_s=0)
    study.split("replay", ["SPX"], unit="runs")
    runner = progress.Reporter("backtest-run-meic", path=root, clock=clock, throttle_s=0)
    assert runner.parent == "q9" and runner.path != root
    runner.phase("sessions", total=4, unit="days", by={"SPX": 4})
    runner.advance("sessions", key="SPX", current="2023-04-10")
    study.note("2023-04-10 ok")
    view = progress.read_job("q9", tmp_path, now=clock.t)
    assert [p["name"] for p in view["phases"]] == ["replay", "sessions"]
    assert "sessions 1/4 days" in view["line"]
    runner.finish("done")
    assert _doc(root)["state"] == "running"
    later = progress.Reporter("backtest-run-meic", path=root, clock=clock, throttle_s=0)
    assert later.parent == "q9" and later.path != root  # a finished sibling's name may be reused


def test_a_reporter_after_the_last_one_finished_takes_the_file_again(tmp_path):
    clock = Clock()
    root = tmp_path / "q10.json"
    progress.Reporter("first", path=root, clock=clock, throttle_s=0).finish("done")
    again = progress.Reporter("second", path=root, clock=clock, throttle_s=0)
    assert again.parent is None and again.path == root
