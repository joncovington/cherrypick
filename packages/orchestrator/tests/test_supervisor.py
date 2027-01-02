"""The supervisor daemon's state machine (supervisor.py), driven one pass at a time with fake
clocks and fake child processes — no real spawns, no real scheduler.

The properties pinned here are the ones the OS scheduler used to provide: no double-fire (overlap
guard), crash containment (per-job backoff), an authoritative run record (the registry), and — new
obligations the scheduler never had — adopt-don't-kill on restart and resident-child silence
supervision.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from cherrypick.orchestrator import config as cfgmod
from cherrypick.orchestrator import datagaps, supersnap, supervisor

ET = ZoneInfo("America/New_York")
MONDAY_NOON = datetime(2026, 8, 10, 12, 0, tzinfo=ET)


class FakeProc:
    _next_pid = 91000

    def __init__(self, argv, **kw):
        self.argv = list(argv)
        self.kw = kw
        FakeProc._next_pid += 1
        self.pid = FakeProc._next_pid
        self._code = None
        self.terminated = False

    def poll(self):
        return self._code

    def exit(self, code):
        self._code = code

    def terminate(self):
        self.terminated = True
        self._code = -15

    def kill(self):
        self._code = -9

    def wait(self, timeout=None):
        return self._code


@pytest.fixture
def spawned(monkeypatch, tmp_path):
    """Patch Popen inside supervisor.py, isolate logs, and pretend every fake PID is alive."""
    procs: list[FakeProc] = []

    def fake_popen(argv, **kw):
        p = FakeProc(argv, **kw)
        procs.append(p)
        return p

    monkeypatch.setattr(supervisor.subprocess, "Popen", fake_popen)

    # Never a real taskkill: a fake PID can be a real process's number on this machine. A tree kill
    # here ends only the fake child with that PID. Tests that need a different kill re-patch it.
    def fake_tree(pid):
        for p in procs:
            if p.pid == pid and p.poll() is None:
                p.terminate()
        return True

    monkeypatch.setattr(supervisor, "_terminate_tree", fake_tree)
    # Fake PIDs have no creation time; identity tests set one explicitly.
    monkeypatch.setattr(supervisor._looplock, "process_start_time", lambda pid: None)
    # No test resolves a real hostname: DNS "answers" unless a test says otherwise.
    monkeypatch.setattr(supervisor, "dns_resolves", lambda *a, **k: True)
    # Nor opens a real port: the Dolt server "answers" unless a test says otherwise.
    monkeypatch.setattr(supervisor, "dolt_answers", lambda *a, **k: True)
    logs = tmp_path / "logs"
    logs.mkdir()
    monkeypatch.setattr(cfgmod, "LOGS_DIR", logs, raising=False)
    monkeypatch.setattr(cfgmod, "log_file", lambda name: logs / name)
    # fake children read as alive while unexited
    real_alive = supervisor.pid_alive
    monkeypatch.setattr(
        supervisor,
        "pid_alive",
        lambda pid: any(p.pid == pid and p.poll() is None for p in procs) or real_alive(pid),
    )
    return procs


def base_cfg(**overrides):
    cfg = {
        "timezone": "America/New_York",
        "modules": {},
        "watchdog": {"interval_minutes": 10},
        "trade_notify": {"task_name": "cherrypick-trade-notify", "interval_seconds": 30},
    }
    cfg.update(overrides)
    return cfg


def flies_cfg(tmp_path):
    return base_cfg(
        modules={
            "flies": {
                "enabled": True,
                "path": str(tmp_path),
                "paper": {
                    "kind": "self_healing",
                    "once_argv": ["-m", "cherrypick.flies.paper_loop", "--once"],
                    "tick_interval_seconds": 15,
                    "log": "flies_paper.log",
                },
            }
        }
    )


def test_launcher_path_resolves_to_a_real_run_py():
    """The daemon spawns `pythonw <launcher> <verb>` — a wrong parents[] depth makes every run.py
    verb exit 2 silently (caught live at the 2026-08-09 cutover; the -m module jobs masked it)."""
    assert supervisor._LAUNCHER.name == "run.py" and supervisor._LAUNCHER.exists()


def test_pass_spawns_due_jobs_and_writes_state(spawned):
    sup = supervisor.Supervisor(base_cfg())
    res = sup.pass_once(now=MONDAY_NOON)
    assert "watchdog" in res["started"] and "trade-notify" in res["started"]
    # streamer-health fires too: Monday noon is inside its 09:00-16:00 window
    assert "streamer-health" in res["started"]
    # registry + heartbeat on disk, atomically (no .tmp remnants)
    reg = json.loads(supervisor.jobs_path().read_text(encoding="utf-8"))
    assert reg["jobs"]["watchdog"]["running_pid"] == next(p.pid for p in spawned if "watchdog" in p.argv)
    hb = json.loads(supervisor.heartbeat_path().read_text(encoding="utf-8"))
    assert hb["pid"] == os.getpid() and hb["jobs"] == res["jobs"]
    assert not list(supervisor.jobs_path().parent.glob("*.tmp"))


def test_every_spawned_job_is_opted_out_of_power_throttling(spawned, monkeypatch):
    """Each child is handed to `never_throttle` by its OWN handle at spawn, and the outcome is kept in
    its state. A child with no handle is left alone: `never_throttle(None)` would mean the supervisor."""
    calls = []

    def fake_never_throttle(handle=None):
        calls.append(handle)
        return handle is not None

    monkeypatch.setattr(supervisor, "never_throttle", fake_never_throttle)
    real_popen = supervisor.subprocess.Popen

    def with_handle(argv, **kw):
        p = real_popen(argv, **kw)
        p._handle = 10_000 + p.pid
        return p

    monkeypatch.setattr(supervisor.subprocess, "Popen", with_handle)
    sup = supervisor.Supervisor(base_cfg())
    res = sup.pass_once(now=MONDAY_NOON)
    assert res["started"]
    assert sorted(calls) == sorted(10_000 + p.pid for p in spawned)
    assert all(sup._state[j]["power_throttling"] == "off" for j in res["started"])


def test_a_child_without_a_handle_never_opts_out_the_supervisor(spawned, monkeypatch):
    calls = []
    monkeypatch.setattr(supervisor, "never_throttle", lambda handle=None: calls.append(handle) or True)
    sup = supervisor.Supervisor(base_cfg())
    res = sup.pass_once(now=MONDAY_NOON)
    assert res["started"] and calls == []
    assert all(sup._state[j]["power_throttling"] == "left to Windows" for j in res["started"])


def test_overlap_guard_never_double_fires(spawned):
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=MONDAY_NOON)
    n = len(spawned)
    # force every interval due again while children are still running
    for st in sup._state.values():
        st["next_run_epoch"] = 0
    sup.pass_once(now=MONDAY_NOON)
    assert len(spawned) == n  # nothing re-spawned


def test_finished_child_respawns_when_due(spawned):
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=MONDAY_NOON)
    for p in spawned:
        p.exit(0)
    for st in sup._state.values():
        st["next_run_epoch"] = 0
    res = sup.pass_once(now=MONDAY_NOON)
    assert "watchdog" in res["started"]
    st = sup._state["watchdog"]
    assert st["last_exit_code"] == 0 and st["consecutive_failures"] == 0


def test_a_run_request_runs_an_idle_job_early_and_never_stops_a_running_one(spawned):
    """2026-11-02: what live-fill-alerts asks when a live loop's order fills. Shown to fail without
    `_apply_run_request`: the idle job waited for its next interval."""
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=MONDAY_NOON)
    proc = next(p for p in spawned if "watchdog" in p.argv)
    # Running: the request is spent and nothing is stopped or started beside it.
    supervisor.request_run("watchdog", by="test")
    res = sup.pass_once(now=MONDAY_NOON)
    assert "watchdog" not in res["started"] and proc.poll() is None
    assert not supervisor.run_request_path("watchdog").exists()
    # Idle and not yet due: the request runs it now.
    proc.exit(0)
    assert "watchdog" not in sup.pass_once(now=MONDAY_NOON)["started"]
    supervisor.request_run("watchdog", by="test")
    assert "watchdog" in sup.pass_once(now=MONDAY_NOON)["started"]


def test_a_stale_run_request_is_dropped(spawned):
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=MONDAY_NOON)
    next(p for p in spawned if "watchdog" in p.argv).exit(0)
    sup.pass_once(now=MONDAY_NOON)
    supervisor.atomic_write_json(
        supervisor.run_request_path("watchdog"), {"requested_at": time.time() - 3600, "by": "test"}
    )
    assert "watchdog" not in sup.pass_once(now=MONDAY_NOON)["started"]


def test_nonzero_exit_backs_off_exponentially(spawned):
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=MONDAY_NOON)
    watchdog_proc = next(p for p in spawned if "watchdog" in p.argv)
    watchdog_proc.exit(1)
    sup._state["watchdog"]["next_run_epoch"] = 0
    res = sup.pass_once(now=MONDAY_NOON)
    st = sup._state["watchdog"]
    assert st["last_exit_code"] == 1 and st["consecutive_failures"] == 1
    assert st["backoff_until"] > time.time()
    assert "watchdog" not in res["started"]  # backoff holds even though due
    # backoff expiry allows the next spawn
    st["backoff_until"] = time.time() - 1
    st["next_run_epoch"] = 0
    res = sup.pass_once(now=MONDAY_NOON)
    assert "watchdog" in res["started"]


def test_job_backoff_cap_override_shortens_the_wait(spawned, monkeypatch):
    """A job's own backoff_cap_seconds (e.g. the console dev knob) wins over the supervisor's normal
    10-minute cap, without needing enough consecutive failures to reach it exponentially."""
    real_derive_jobs = supervisor.jobspec.derive_jobs

    def capped_derive_jobs(*a, **kw):
        jobs, errors = real_derive_jobs(*a, **kw)
        jobs = [
            supervisor.jobspec.replace(j, backoff_cap_seconds=5) if j.id == "watchdog" else j for j in jobs
        ]
        return jobs, errors

    monkeypatch.setattr(supervisor.jobspec, "derive_jobs", capped_derive_jobs)

    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=MONDAY_NOON)
    watchdog_proc = next(p for p in spawned if "watchdog" in p.argv)
    watchdog_proc.exit(1)
    sup._state["watchdog"]["next_run_epoch"] = 0
    sup.pass_once(now=MONDAY_NOON)
    st = sup._state["watchdog"]
    delay = st["backoff_until"] - time.time()
    assert 0 < delay <= 5  # not the normal 30s first-failure delay, let alone the 600s cap


def test_adopts_alive_orphan_and_clears_dead_one(spawned):
    """A restarted supervisor never kills or duplicates a prior child (the MEIC lock lesson)."""
    supervisor.Supervisor(base_cfg()).pass_once(now=MONDAY_NOON)  # leaves a registry behind
    alive_pid = os.getpid()  # a PID that is definitely alive
    reg = json.loads(supervisor.jobs_path().read_text(encoding="utf-8"))
    reg["jobs"]["watchdog"]["running_pid"] = alive_pid
    reg["jobs"]["trade-notify"]["running_pid"] = 999999999  # definitely dead
    supervisor.jobs_path().write_text(json.dumps(reg), encoding="utf-8")

    sup = supervisor.Supervisor(base_cfg())
    sup.adopt_prior_state()
    assert sup._state["watchdog"]["orphaned"] is True
    assert sup._state["trade-notify"]["running_pid"] is None
    n = len(spawned)
    sup._state["watchdog"]["next_run_epoch"] = 0
    sup.pass_once(now=MONDAY_NOON)
    # the alive orphan still counts for the overlap guard — watchdog was NOT re-spawned
    assert not any("watchdog" in p.argv for p in spawned[n:])


def test_resident_child_starts_in_window_only(spawned, tmp_path):
    sup = supervisor.Supervisor(flies_cfg(tmp_path))
    before_open = datetime(2026, 8, 10, 9, 0, tzinfo=ET)
    sup.pass_once(now=before_open)
    assert not any("--interval" in p.argv for p in spawned)  # resident waits for its window
    n = len(spawned)
    res = sup.pass_once(now=MONDAY_NOON)
    assert "flies-paper" in res["started"]
    child = next(p for p in spawned if "--interval" in p.argv)
    assert child.argv[-2:] == ["--interval", "15"]
    # the off-session --once twin does NOT fire inside the window
    assert not any(p.argv[-1] == "--once" for p in spawned[n:])


def test_windowless_resident_start_counter_resets_at_the_day_boundary(spawned):
    """The console churn latch of 2026-08-21: `starts_in_window` only reset in the window-shut
    branch, and a windowless resident has no window-shut, so one evening's 27 deliberate
    rebuild/restart cycles kept the churn WARN firing on a day with ZERO restarts. A windowless
    job's window is the calendar day."""
    from cherrypick.orchestrator import jobspec

    spec = jobspec.JobSpec(
        id="console", argv=("node", "server.js"), kind=jobspec.KIND_RESIDENT, interval_seconds=30
    )
    sup = supervisor.Supervisor(base_cfg())
    child = FakeProc(["node", "server.js"])
    spawned.append(child)  # registers the pid as alive for _job_running

    st = {"running_pid": child.pid, "starts_in_window": 27, "starts_window_day": "2026-08-09"}
    sup._manage_resident(spec, st, MONDAY_NOON, holidays=set())
    assert "starts_in_window" not in st  # yesterday's storm is not today's alarm
    assert st["starts_window_day"] == "2026-08-10"

    # Same day: the counter is NOT touched — churn detection within a day stays intact.
    st["starts_in_window"] = 7
    sup._manage_resident(spec, st, MONDAY_NOON, holidays=set())
    assert st["starts_in_window"] == 7


def test_offsession_tick_fires_outside_window(spawned, tmp_path):
    sup = supervisor.Supervisor(flies_cfg(tmp_path))
    evening = datetime(2026, 8, 10, 16, 20, tzinfo=ET)  # settlement time
    res = sup.pass_once(now=evening)
    assert "flies-paper-offsession" in res["started"]
    assert not any("--interval" in p.argv for p in spawned)


def _settle(st, seconds=1000):
    """Back-date a child's start so it counts as settled (the tests' stand-in for a clock)."""
    from datetime import timedelta, timezone

    st["last_start"] = (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()


def test_a_windowed_resident_that_exits_cleanly_is_believed_not_respawned(spawned, tmp_path):
    """The 16:00 storm, and the rule that ends it.

    A session-scoped loop exiting 0 is a statement -- "my own gate closed" -- not "the run finished,
    go again". Read as the latter it erased the only throttle there is (`code == 0` resets backoff)
    while `in_window` still said 16:00 for the whole inclusive minute, and the ~1s loop respawned
    calendars 53 times and flies 53 times in that one minute, with no backoff line between them.
    """
    sup = supervisor.Supervisor(flies_cfg(tmp_path))
    sup.pass_once(now=MONDAY_NOON)
    child = next(p for p in spawned if "--interval" in p.argv)
    st = sup._state["flies-paper"]
    _settle(st)  # it ran a full session before its gate closed
    child.exit(0)

    n = len(spawned)
    for _ in range(20):  # twenty passes is twenty seconds of the old storm
        sup.pass_once(now=MONDAY_NOON)
    assert len(spawned) == n, "a module that says it is finished is believed, not restarted"
    assert st["resident_state"] == "module reports session complete"
    assert st["backoff_until"] is None, "this is not a failure and must not scar the ladder"


def test_the_next_window_starts_the_module_again(spawned, tmp_path):
    """Believing it is scoped to THIS window. The mark is spent the moment the window shuts, so
    tomorrow's session is never suppressed by yesterday's clean exit."""
    sup = supervisor.Supervisor(flies_cfg(tmp_path))
    sup.pass_once(now=MONDAY_NOON)
    child = next(p for p in spawned if "--interval" in p.argv)
    st = sup._state["flies-paper"]
    _settle(st)
    child.exit(0)
    sup.pass_once(now=MONDAY_NOON)
    assert st.get("module_stopped")

    sup.pass_once(now=datetime(2026, 8, 10, 16, 20, tzinfo=ET))  # window shut
    assert not st.get("module_stopped"), "the mark is spent when the window closes"
    res = sup.pass_once(now=datetime(2026, 8, 11, 12, 0, tzinfo=ET))  # next session
    assert "flies-paper" in res["started"]


def test_a_resident_that_exits_instantly_backs_off_instead_of_declaring_itself_done(spawned, tmp_path):
    """The backstop. A child exiting 0 the moment it starts is a misconfiguration, not a session
    end -- and taking it at its word would stop the job for its whole window on the first tick. It
    takes the ladder instead, which bounds the spawn rate without ever declaring the job finished."""
    sup = supervisor.Supervisor(flies_cfg(tmp_path))
    sup.pass_once(now=MONDAY_NOON)
    child = next(p for p in spawned if "--interval" in p.argv)
    st = sup._state["flies-paper"]
    child.exit(0)  # never settled: last_start is now
    sup.pass_once(now=MONDAY_NOON)
    assert not st.get("module_stopped")
    assert st["consecutive_failures"] == 1 and st["backoff_until"] > time.time()


def test_an_unwindowed_resident_exiting_cleanly_is_still_restarted(spawned, tmp_path):
    """The console declares no window on purpose -- a read surface only up during RTH cannot read the
    session that just ended -- so "terminal for the window" is meaningless for it, and a server
    exiting cleanly is never expected. Believing it there would take the suite's only read surface
    down and leave it down."""
    cfg = base_cfg()
    cfg["console"] = {"enabled": True, "path": str(tmp_path / "console")}
    entry = tmp_path / "console" / "server" / "dist"
    entry.mkdir(parents=True, exist_ok=True)
    (entry / "index.js").write_text("//")
    (tmp_path / "console" / "run.py").write_text("#")
    sup = supervisor.Supervisor(cfg)
    sup.pass_once(now=MONDAY_NOON)
    st = sup._state.get("console")
    assert st is not None and st.get("running_pid"), "console job should be running to test its exit"
    child = next(p for p in spawned if "dashboard" in p.argv)
    _settle(st)
    child.exit(0)
    res = sup.pass_once(now=MONDAY_NOON)
    assert not st.get("module_stopped"), "an unwindowed resident never declares a session complete"
    assert "console" in res["started"], "the read surface is brought back up"


def test_a_dead_adopted_orphan_is_throttled_rather_than_hot_looped(spawned, tmp_path):
    """The second storm path. An orphan adopted from a prior supervisor dies with an unknowable exit
    code, and this branch used to record nothing at all -- leaving backoff untouched, so the respawn
    was ungated exactly like the clean-exit case. We cannot tell a finished session from a crash, so
    it counts as a failure to bound the rate while still being restarted."""
    sup = supervisor.Supervisor(flies_cfg(tmp_path))
    st = sup._state.setdefault("flies-paper", {})
    st.update({"running_pid": 999_999, "kind": "resident"})  # a pid that is not alive
    sup._handles.pop("flies-paper", None)
    sup.pass_once(now=MONDAY_NOON)
    assert st["last_exit_code"] == supervisor._EXIT_UNKNOWN
    assert st["consecutive_failures"] >= 1 and st["backoff_until"] > time.time()


def test_an_adopted_orphan_gone_at_its_window_end_is_a_session_end_not_a_failure(spawned, tmp_path):
    """2026-09-24: a 15:00 supervisor restart adopted flies' and calendars' children; both finished
    their sessions at 16:00, were read as unknown failures, and were respawned into the closing
    minute, where the module's gate had already shut -- a second failure each, and a scar that sat
    in the registry overnight. A windowed resident gone in its window's last minute has done what a
    session end looks like, so it is taken as one: no failure, no respawn."""
    sup = supervisor.Supervisor(flies_cfg(tmp_path))
    st = sup._state.setdefault("flies-paper", {})
    st.update({"running_pid": 999_999, "kind": "resident"})  # adopted, and no longer alive
    sup._handles.pop("flies-paper", None)
    res = sup.pass_once(now=datetime(2026, 8, 10, 16, 0, 20, tzinfo=ET))
    assert st.get("consecutive_failures", 0) == 0 and st.get("backoff_until") is None
    assert st["last_exit_code"] != supervisor._EXIT_UNKNOWN
    assert "flies-paper" not in res["started"], "not respawned into the closing minute"


def test_an_adopted_orphan_gone_mid_window_is_still_throttled_as_unknown(spawned, tmp_path):
    # The end-of-window reading must not leak into the window: mid-session a vanished child may be a
    # crash, and the existing throttled-unknown path is the right one there.
    sup = supervisor.Supervisor(flies_cfg(tmp_path))
    st = sup._state.setdefault("flies-paper", {})
    st.update({"running_pid": 999_999, "kind": "resident"})
    sup._handles.pop("flies-paper", None)
    sup.pass_once(now=datetime(2026, 8, 10, 15, 59, tzinfo=ET))
    assert st["last_exit_code"] == supervisor._EXIT_UNKNOWN
    assert st["consecutive_failures"] >= 1


def _port_job(port=5070, reclaim=True):
    from cherrypick.orchestrator import jobspec

    return jobspec.JobSpec(
        id="console",
        argv=("node", "server.js"),
        kind=jobspec.KIND_RESIDENT,
        interval_seconds=30,
        port=port,
        reclaim_stuck_port=reclaim,
    )


def test_stuck_port_is_not_reclaimed_before_the_failure_threshold(spawned, monkeypatch):
    """A first, or third, failed spawn must never trigger a kill — that would turn a normal restart
    race (or a developer's own manual console) into collateral damage. Only sustained failure counts
    as 'stuck'."""
    killed: list[int] = []
    monkeypatch.setattr(supervisor, "_terminate_tree", lambda pid: killed.append(pid) or True)
    monkeypatch.setattr(supervisor, "port_owner_pid", lambda port: 424242)
    monkeypatch.setattr(supervisor, "pid_alive", lambda pid: pid == 424242)
    sup = supervisor.Supervisor(base_cfg())
    spec = _port_job()
    st = {"consecutive_failures": supervisor._PORT_RECLAIM_AFTER_FAILURES - 1}
    sup._manage_resident(spec, st, MONDAY_NOON, holidays=set())
    assert killed == []


def test_stuck_port_is_reclaimed_from_an_untracked_pid_after_sustained_failure(spawned, monkeypatch):
    """The 2026-08-23 incident: an orphaned console child held :5070 for 9 hours and ~1600 failed
    spawns because nothing ever recognized the port-holder as neither ours nor reachable. Past the
    failure threshold, an untracked but alive port-holder gets its whole tree killed and the ladder
    resets so the very next attempt gets a clean shot at the port."""
    killed: list[int] = []
    monkeypatch.setattr(supervisor, "_terminate_tree", lambda pid: killed.append(pid) or True)
    monkeypatch.setattr(supervisor, "port_owner_pid", lambda port: 424242)
    monkeypatch.setattr(supervisor, "pid_alive", lambda pid: pid == 424242)
    sup = supervisor.Supervisor(base_cfg())
    spec = _port_job()
    st = {"consecutive_failures": supervisor._PORT_RECLAIM_AFTER_FAILURES}
    sup._manage_resident(spec, st, MONDAY_NOON, holidays=set())
    assert killed == [424242]
    assert st["consecutive_failures"] == 0
    assert st["backoff_until"] is None


def test_stuck_port_reclaim_never_kills_a_pid_the_supervisor_already_recognizes(spawned, monkeypatch):
    """A job's own child mid-restart, or a sibling job's tracked pid, must never look 'untracked' just
    because ITS OWN state row has no running_pid at this instant."""
    killed: list[int] = []
    monkeypatch.setattr(supervisor, "_terminate_tree", lambda pid: killed.append(pid) or True)
    monkeypatch.setattr(supervisor, "port_owner_pid", lambda port: 555)
    monkeypatch.setattr(supervisor, "pid_alive", lambda pid: pid == 555)
    sup = supervisor.Supervisor(base_cfg())
    sup._state["other-job"] = {"running_pid": 555}  # some other tracked job happens to hold the port
    spec = _port_job()
    st = {"consecutive_failures": supervisor._PORT_RECLAIM_AFTER_FAILURES}
    sup._manage_resident(spec, st, MONDAY_NOON, holidays=set())
    assert killed == []


def test_stuck_port_reclaim_is_opt_outable(spawned, monkeypatch):
    killed: list[int] = []
    monkeypatch.setattr(supervisor, "_terminate_tree", lambda pid: killed.append(pid) or True)
    monkeypatch.setattr(supervisor, "port_owner_pid", lambda port: 424242)
    monkeypatch.setattr(supervisor, "pid_alive", lambda pid: pid == 424242)
    sup = supervisor.Supervisor(base_cfg())
    spec = _port_job(reclaim=False)
    st = {"consecutive_failures": supervisor._PORT_RECLAIM_AFTER_FAILURES}
    sup._manage_resident(spec, st, MONDAY_NOON, holidays=set())
    assert killed == []


def test_silent_resident_child_is_restarted_with_backoff(spawned, tmp_path, monkeypatch):
    cfg = flies_cfg(tmp_path)
    # The real tree kill shells out to taskkill, which would run against a fake pid here. What the
    # tree kill does is pinned separately below; this test is about the restart/backoff semantics.
    killed: list[int] = []
    monkeypatch.setattr(supervisor, "_terminate_tree", lambda pid: killed.append(pid) or True)
    sup = supervisor.Supervisor(cfg)
    sup.pass_once(now=MONDAY_NOON)
    child = next(p for p in spawned if "--interval" in p.argv)
    st = sup._state["flies-paper"]
    # Age the child past the settle grace and its HEARTBEAT past the silence window. Silence is
    # measured against the loop's published liveness, not its log -- a log is a side effect of having
    # something to say, and supervising on it killed the quiet module every two minutes for days.
    beat = cfgmod.resident_heartbeat_path("flies")
    beat.parent.mkdir(parents=True, exist_ok=True)
    beat.write_text("x")
    old = time.time() - 1000
    os.utime(beat, (old, old))
    from datetime import timedelta, timezone

    st["last_start"] = (datetime.now(timezone.utc) - timedelta(seconds=1000)).isoformat()
    sup.pass_once(now=MONDAY_NOON)
    assert child.terminated
    assert killed == [child.pid], "the child's whole tree must be taken down, not just the handle"
    assert st["running_pid"] is None and st["backoff_until"] > time.time()
    # after backoff expires the child is restarted
    st["backoff_until"] = time.time() - 1
    res = sup.pass_once(now=MONDAY_NOON)
    assert "flies-paper" in res["started"]


def test_healthy_resident_child_clears_stale_failure_history(spawned, tmp_path):
    """A resident job never exits cleanly in normal operation, so the only other place
    consecutive_failures/backoff_until reset (a code-0 exit) never fires for it. Once it has been
    alive, settled, and not silent, that history must clear -- or a crash-loop from hours ago keeps
    inflating the backoff on the next unrelated failure long after the job recovered."""
    sup = supervisor.Supervisor(flies_cfg(tmp_path))
    sup.pass_once(now=MONDAY_NOON)
    st = sup._state["flies-paper"]
    # simulate scar tissue from a crash-loop that happened well before this (still-alive) child
    st["consecutive_failures"] = 25
    st["backoff_until"] = time.time() - 5000  # long expired, but never cleared
    # a fresh, current heartbeat keeps it from being judged silent
    beat = cfgmod.resident_heartbeat_path("flies")
    beat.parent.mkdir(parents=True, exist_ok=True)
    beat.write_text("x")
    from datetime import timedelta, timezone

    old_start = datetime.now(timezone.utc) - timedelta(seconds=1000)
    st["last_start"] = old_start.isoformat()
    sup.pass_once(now=MONDAY_NOON)
    assert st["consecutive_failures"] == 0
    assert st["backoff_until"] is None


def test_fresh_resident_child_is_never_judged_silent(spawned, tmp_path):
    """The settling grace: a just-started child hasn't published a heartbeat yet and must not be
    restart-looped (the streamer's settling lesson)."""
    sup = supervisor.Supervisor(flies_cfg(tmp_path))
    sup.pass_once(now=MONDAY_NOON)
    child = next(p for p in spawned if "--interval" in p.argv)
    sup.pass_once(now=MONDAY_NOON)  # heartbeat file doesn't even exist yet
    assert not child.terminated


def test_a_module_that_publishes_no_heartbeat_is_never_judged_silent(spawned, tmp_path):
    """The safe degrade, and the reason this change could not disable a job instead.

    A module that never writes a heartbeat is simply not silence-supervised: `_resident_silent`
    returns False for a file that does not exist, so the supervisor leaves it alone rather than
    killing a process it cannot judge. Restarting on "I can't tell" is what produced the original
    bug, and refusing to derive the job at all would have taken a trading loop down over telemetry.
    The gap is reported by the watchdog instead, where a diagnosis belongs.
    """
    sup = supervisor.Supervisor(flies_cfg(tmp_path))
    sup.pass_once(now=MONDAY_NOON)
    child = next(p for p in spawned if "--interval" in p.argv)
    st = sup._state["flies-paper"]
    from datetime import timedelta, timezone

    # Well past both the settle grace and the silence window, with no heartbeat ever written.
    st["last_start"] = (datetime.now(timezone.utc) - timedelta(seconds=5000)).isoformat()
    assert not cfgmod.resident_heartbeat_path("flies").exists()
    sup.pass_once(now=MONDAY_NOON)
    assert not child.terminated, "an unjudgeable child is left running, never killed on suspicion"


def test_run_honors_stop_file_and_lock(spawned, monkeypatch):
    monkeypatch.setattr(supervisor.time, "sleep", lambda s: None)
    # a stop requested BEFORE startup is stale (it targeted a previous daemon) and is cleared —
    # uninstall avoids the race by deleting the anchor before requesting stop
    supervisor.request_stop()
    res = supervisor.run(base_cfg(), max_passes=2)
    assert res["ok"] and res["passes"] == 2
    assert not supervisor.stop_path().exists()

    # a stop arriving mid-run ends the loop on the next pass boundary
    orig = supervisor.Supervisor.pass_once

    def stop_after_first(self, now=None):
        out = orig(self, now)
        supervisor.request_stop()
        return out

    monkeypatch.setattr(supervisor.Supervisor, "pass_once", stop_after_first)
    res = supervisor.run(base_cfg(), max_passes=10)
    assert res["ok"] and res["passes"] == 1
    assert not supervisor.stop_path().exists()  # consumed on shutdown

    # a live holder blocks a second instance
    supervisor.lock_path().write_text(str(os.getpid()))
    res = supervisor.run(base_cfg(), max_passes=1)
    assert not res["ok"] and "already running" in res["detail"]


# ------------------------------------------------- death breadcrumbs (added 2026-09-01)
def test_an_exception_escaping_the_loop_is_logged_before_the_daemon_dies(spawned, monkeypatch):
    """Four supervisor deaths between 08-25 and 09-01 left no trace at all: under pythonw an
    escaping exception dies into the null device. The FATAL line + traceback are the only record
    that a death was code rather than an external kill."""
    monkeypatch.setattr(supervisor.time, "sleep", lambda s: None)

    def boom(self, now=None):
        raise RuntimeError("boom")

    monkeypatch.setattr(supervisor.Supervisor, "pass_once", boom)
    with pytest.raises(RuntimeError):
        supervisor.run(base_cfg(), max_passes=5)
    log = cfgmod.log_file("supervisor.log").read_text(encoding="utf-8")
    assert "FATAL: unhandled RuntimeError" in log
    assert "Traceback" in log and "boom" in log


def test_the_periodic_alive_line_carries_pid_and_rss(spawned, monkeypatch):
    """The hourly trend line: with only a final heartbeat to go on, a slow leak and a sudden kill
    look identical. Interval shrunk to 0 so a bounded run crosses it."""
    monkeypatch.setattr(supervisor.time, "sleep", lambda s: None)
    monkeypatch.setattr(supervisor, "_ALIVE_LOG_SECONDS", 0)
    supervisor.run(base_cfg(), max_passes=2)
    log = cfgmod.log_file("supervisor.log").read_text(encoding="utf-8")
    assert "alive (pid" in log and "rss" in log


def test_heartbeat_carries_the_daemons_own_memory(spawned):
    """The heartbeat survives a silent death, so rss rides it — a memory-driven kill leaves its
    final reading behind in the file rather than dying with the process."""
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=MONDAY_NOON)
    hb = json.loads(supervisor.heartbeat_path().read_text(encoding="utf-8"))
    assert isinstance(hb["rss_mb"], (int, float)) and hb["rss_mb"] > 0


def test_a_state_file_windows_will_not_replace_is_skipped_not_fatal(spawned, monkeypatch):
    """2026-10-09: the heartbeat's target was held open past the replace retries and the
    PermissionError killed the daemon. A pass now skips that write, says so once, and the next pass
    writes it."""
    real = supervisor.atomic_write_json
    held = {supervisor.heartbeat_path(), supervisor.jobs_path()}

    def refuse(path, obj):
        if path in held:
            raise PermissionError(5, "Access is denied", str(path))
        real(path, obj)

    monkeypatch.setattr(supervisor, "atomic_write_json", refuse)
    asked = []
    monkeypatch.setattr(
        supervisor, "file_holders", lambda paths: asked.append(paths) or ["MsMpEng.exe (pid 4242)"]
    )
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=MONDAY_NOON)  # must not raise
    sup.pass_once(now=MONDAY_NOON)
    log = cfgmod.log_file("supervisor.log").read_text(encoding="utf-8")
    assert log.count("write skipped this pass") == 1  # throttled: one line, not one per pass
    assert "job registry write skipped" in log and "another process held the file" in log
    assert "held by MsMpEng.exe (pid 4242)" in log and asked == [[str(supervisor.jobs_path())]]
    held.clear()
    sup._last_heartbeat = 0.0
    sup.pass_once(now=MONDAY_NOON)
    assert json.loads(supervisor.heartbeat_path().read_text(encoding="utf-8"))["pid"] == os.getpid()


def test_breadcrumbs_are_not_armed_for_a_bounded_test_run(spawned, monkeypatch):
    """A bounded (test) run must never register the atexit marker: at interpreter exit it would
    write 'process exiting' into the LIVE supervisor.log — noise in exactly the diagnostic trail
    the breadcrumbs exist to create."""
    armed = []
    monkeypatch.setattr(supervisor, "_arm_death_breadcrumbs", lambda: armed.append(True))
    monkeypatch.setattr(supervisor.time, "sleep", lambda s: None)
    supervisor.run(base_cfg(), max_passes=1)
    assert not armed


def test_snapshot_reflects_daemon_state(spawned):
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=MONDAY_NOON)
    snap = supersnap.supervisor_snapshot(base_cfg(), query_anchor=False)
    assert snap["supervisor"]["running"] is True  # our own live PID + fresh heartbeat
    assert snap["jobs"]["watchdog"]["running_pid"]
    info = supersnap.job_run_info("watchdog", snap)
    assert info and info["last_run_time"]
    # the disabled opt-in stays visible with its reason
    assert snap["jobs"]["reconcile"]["enabled"] is False


def test_derive_error_disables_one_job_and_is_reported(spawned):
    cfg = base_cfg()
    cfg["watchdog"]["interval_minutes"] = 0  # invalid → watchdog job fails derivation
    sup = supervisor.Supervisor(cfg)
    res = sup.pass_once(now=MONDAY_NOON)
    assert "watchdog" in res["errors"]
    assert "trade-notify" in res["started"]  # everything else unaffected
    reg = json.loads(supervisor.jobs_path().read_text(encoding="utf-8"))
    assert "watchdog" in reg["derive_errors"]


@pytest.mark.unit
def test_registry_drops_jobs_config_no_longer_derives(tmp_path, monkeypatch):
    """A retired job's row used to sit at `enabled: true` forever, frozen at its last fire.

    Because it is no longer evaluated it is never marked missed either, so it looks exactly like a
    scheduled job that has silently stopped firing — the earnings entry/exit rows after the 2026-08-12
    lifecycle cutover, which cost a real diagnosis to tell apart.
    """
    from cherrypick.orchestrator import supervisor as sup

    s = sup.Supervisor.__new__(sup.Supervisor)
    s._handles = {}
    s._state = {
        "watchdog": {"enabled": True},
        "earnings-entry": {"enabled": True, "last_fire_day": "2026-08-11"},
        "flies-paper": {"enabled": True, "running_pid": 4242},
        "broken-job": {"enabled": False},
    }
    monkeypatch.setattr(sup, "same_process", lambda pid, started: pid == 4242)

    class _Spec:
        def __init__(self, jid):
            self.id = jid

    s._prune_retired([_Spec("watchdog")], {"broken-job": "config error"})

    assert "watchdog" in s._state, "a derived job stays"
    assert "earnings-entry" not in s._state, "a retired job's row goes"
    # A live child must keep its row or the overlap guard loses the process it would reap.
    assert "flies-paper" in s._state, "a row with a running child is never dropped"
    # Missing because it FAILED to derive, not because it was retired — its history is evidence.
    assert "broken-job" in s._state, "a derivation failure keeps its row"


def test_an_exit_after_a_job_stops_being_derived_is_not_read_as_the_next_days(spawned, monkeypatch):
    """2026-10-26/27: the meic live loop self-disarmed at 17:00, taking its companion job (the
    alert daemon) out of the derived table; the daemon exited a second later. Nothing polled an
    underived job, so the next morning's arm reaped that exit as "session complete" and the daemon
    sat idle through the whole armed day."""
    from cherrypick.orchestrator import jobspec

    table: list[jobspec.JobSpec] = []
    monkeypatch.setattr(supervisor.jobspec, "derive_jobs", lambda cfg, **kw: (list(table), {}))
    spec = jobspec.JobSpec(
        id="meic-alert-daemon",
        argv=("pythonw", "-m", "cherrypick.meic.alert_daemon"),
        kind=jobspec.KIND_RESIDENT,
        interval_seconds=120,
        window_start="00:00",
        window_end="17:00",
    )
    sup = supervisor.Supervisor(base_cfg())

    table.append(spec)
    assert "meic-alert-daemon" in sup.pass_once(now=MONDAY_NOON)["started"]
    first = spawned[-1]
    _settle(sup._state["meic-alert-daemon"])

    table.clear()  # disarmed at 17:00 -- the companion is no longer derived...
    assert "CHERRYPICK_SCHEDULED_JOB" not in first.kw["env"]  # a resident is not a scheduled run
    sup.pass_once(now=datetime(2026, 8, 10, 17, 0, tzinfo=ET))
    first.exit(0)  # ...and the daemon reaches its own deadline a second later
    sup.pass_once(now=datetime(2026, 8, 10, 17, 1, tzinfo=ET))
    assert "meic-alert-daemon" not in sup._state, "the exited child's row goes with its job"

    table.append(spec)  # armed again the next morning
    res = sup.pass_once(now=datetime(2026, 8, 11, 8, 43, tzinfo=ET))
    assert "meic-alert-daemon" in res["started"], "yesterday's exit is not today's session end"
    assert not sup._state["meic-alert-daemon"].get("module_stopped")


@pytest.mark.unit
def test_daemon_reloads_config_when_the_file_mtime_moves(tmp_path, monkeypatch):
    """The production daemon (constructed with cfg=None) must pick up a config edit on the next
    pass -- the whole promise of "a cadence change is a config edit, no install step"."""
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(json.dumps({"marker": "old"}), encoding="utf-8")
    monkeypatch.setattr(cfgmod, "effective_config_path", lambda: cfg_file)
    monkeypatch.setattr(cfgmod, "load_config", lambda: json.loads(cfg_file.read_text(encoding="utf-8")))

    s = supervisor.Supervisor(None)
    assert s._load_cfg()["marker"] == "old"

    cfg_file.write_text(json.dumps({"marker": "new"}), encoding="utf-8")
    os.utime(cfg_file, (time.time() + 5, time.time() + 5))  # force a distinct mtime
    assert s._load_cfg()["marker"] == "new"


@pytest.mark.unit
def test_cli_supervise_does_not_pin_the_daemon_to_a_config_snapshot(monkeypatch):
    """Passing the CLI's pre-loaded cfg into supervisor.run() pins the daemon to that snapshot and
    silently disables the mtime reload -- config edits then need a restart nobody knows to perform.
    That is exactly how an enabled notifier sat derived-as-disabled for a day (2026-08-13)."""
    import cherrypick.cli as cli

    seen = {}

    def fake_run(cfg=None, **kw):
        seen["cfg"] = cfg
        return {"ok": True, "passes": 0}

    monkeypatch.setattr(supervisor, "run", fake_run)
    cli.cmd_supervise({"anything": True}, stop=False)
    assert seen["cfg"] is None, "supervise must let the daemon load (and reload) its own config"


# --------------------------------------------------------------------------- starting fixed-time jobs safely
# 2026-10-08: power came back at 19:08 ET and the supervisor started every evening job still inside
# its catch-up window in the same second, before DNS was up. A daily job counts as fired the moment
# it starts, so market-files died on getaddrinfo and was never retried, and two browser jobs started
# together and one crashed.

from cherrypick.orchestrator import jobspec  # noqa: E402

EVENING = datetime(2026, 8, 10, 19, 8, tzinfo=ET)


def _daily(job_id, script=None, at="17:15", catchup=300):
    argv = (
        ("pythonw", f"C:/repo/scripts/{script}")
        if script
        else ("pythonw", "-m", "cherrypick.technicals", "land")
    )
    return jobspec.JobSpec(id=job_id, argv=argv, kind=jobspec.KIND_DAILY, at_et=at, catchup_minutes=catchup)


@pytest.fixture
def fixed_jobs(monkeypatch):
    """Drive the supervisor over a hand-built job table instead of the derived one."""
    table: list[jobspec.JobSpec] = []
    monkeypatch.setattr(supervisor.jobspec, "derive_jobs", lambda cfg, **kw: (list(table), {}))
    monkeypatch.setattr(supervisor, "FIXED_SPAWN_SPACING_SECONDS", 0.0)
    monkeypatch.setattr(supervisor, "NETWORK_RECHECK_SECONDS", 0.0)
    return table


def test_a_network_job_waits_for_dns_without_being_stamped_fired(spawned, fixed_jobs, monkeypatch):
    fixed_jobs.append(_daily("market-files", "fetch_market_files.py"))
    dns = {"up": False}
    monkeypatch.setattr(supervisor, "dns_resolves", lambda *a, **k: dns["up"])
    sup = supervisor.Supervisor(base_cfg())

    res = sup.pass_once(now=EVENING)
    assert res["started"] == []
    st = sup._state["market-files"]
    assert st["waiting"] == "network" and st.get("last_fire_day") is None  # still due

    dns["up"] = True
    res = sup.pass_once(now=EVENING)
    assert res["started"] == ["market-files"]
    assert "waiting" not in sup._state["market-files"]


def test_a_local_job_is_not_held_for_the_network(spawned, fixed_jobs, monkeypatch):
    fixed_jobs.append(_daily("technicals-land"))  # runs `-m cherrypick.technicals land`: local Dolt only
    monkeypatch.setattr(supervisor, "dns_resolves", lambda *a, **k: False)
    res = supervisor.Supervisor(base_cfg()).pass_once(now=EVENING)
    assert res["started"] == ["technicals-land"]


def test_a_held_job_still_misses_once_its_catch_up_window_closes(spawned, fixed_jobs, monkeypatch):
    fixed_jobs.append(_daily("market-files", "fetch_market_files.py", at="17:15", catchup=60))
    monkeypatch.setattr(supervisor, "dns_resolves", lambda *a, **k: False)
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=EVENING.replace(hour=17, minute=20))
    late = EVENING.replace(hour=18, minute=30)  # past 17:15 + 60 min
    res = sup.pass_once(now=late)
    assert res["started"] == []
    assert sup._state["market-files"].get("last_fire_day") == late.strftime("%Y-%m-%d")  # stamped missed


def test_fixed_time_starts_are_spaced_apart(spawned, fixed_jobs, monkeypatch):
    fixed_jobs.extend([_daily("a", "fetch_a.py"), _daily("b", "fetch_b.py")])
    monkeypatch.setattr(supervisor, "FIXED_SPAWN_SPACING_SECONDS", 10.0)
    sup = supervisor.Supervisor(base_cfg())
    res = sup.pass_once(now=EVENING)
    assert res["started"] == ["a"] and sup._state["b"]["waiting"] == "spacing"
    sup._last_fixed_spawn -= 11
    assert sup.pass_once(now=EVENING)["started"] == ["b"]


def test_two_browser_jobs_never_run_at_once(spawned, fixed_jobs):
    fixed_jobs.extend(
        [
            _daily("report-charts", "fetch_vendor_edition.py"),
            _daily("report-edition", "fetch_vendor_edition.py"),
        ]
    )
    sup = supervisor.Supervisor(base_cfg())
    assert sup.pass_once(now=EVENING)["started"] == ["report-charts"]
    assert sup._state["report-edition"]["waiting"] == "browser"
    assert sup.pass_once(now=EVENING)["started"] == []  # the vendor browser is still up
    next(p for p in spawned if "fetch_vendor_edition.py" in p.argv[-1]).exit(0)
    assert sup.pass_once(now=EVENING)["started"] == ["report-edition"]


def test_a_repeatable_fetch_retries_after_a_failure_and_others_do_not(spawned, fixed_jobs):
    fixed_jobs.extend(
        [_daily("market-files", "fetch_market_files.py"), _daily("report-charts", "fetch_vendor_edition.py")]
    )
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=EVENING)  # both start: one browser job, spacing off in this fixture
    for p in spawned:
        p.exit(1)
    sup.pass_once(now=EVENING)  # records both failures
    for jid in ("market-files", "report-charts"):
        sup._state[jid]["backoff_until"] = time.time() - 1
    res = sup.pass_once(now=EVENING)
    assert "market-files" in res["started"]  # retried inside its window
    assert "report-charts" not in res["started"]  # the vendor collector's cooldown decides, not us


def _with_retries(retries, delay=600, catchup=300):
    spec = _daily("external-x", "x.py", at="17:15", catchup=catchup)
    return jobspec.JobSpec(
        id=spec.id, argv=spec.argv, kind=spec.kind, at_et=spec.at_et, catchup_minutes=catchup,
        retries=retries, retry_delay_seconds=delay,
    )  # fmt: skip


def _fail_and_let_the_delay_lapse(sup, spawned, now):
    spawned[-1].exit(1)
    sup.pass_once(now=now)  # records the failure
    sup._state["external-x"]["backoff_until"] = time.time() - 1


LATE_AFTERNOON = datetime(2026, 8, 10, 17, 20, tzinfo=ET)


def test_an_entrys_own_retries_run_again_after_its_delay_and_stop_at_the_limit(spawned, fixed_jobs):
    fixed_jobs.append(_with_retries(2))
    sup = supervisor.Supervisor(base_cfg())
    assert sup.pass_once(now=LATE_AFTERNOON)["started"] == ["external-x"]
    spawned[-1].exit(1)
    sup.pass_once(now=LATE_AFTERNOON)
    # Inside the delay nothing starts; the attempt count is in the registry for status.
    assert sup._state["external-x"]["attempt"] == 1
    assert sup.pass_once(now=LATE_AFTERNOON)["started"] == []
    for expected_attempt in (2, 3):
        sup._state["external-x"]["backoff_until"] = time.time() - 1
        assert sup.pass_once(now=LATE_AFTERNOON)["started"] == ["external-x"]  # a retry
        spawned[-1].exit(1)
        sup.pass_once(now=LATE_AFTERNOON)
        assert sup._state["external-x"]["attempt"] == expected_attempt
    sup._state["external-x"]["backoff_until"] = time.time() - 1
    assert sup.pass_once(now=LATE_AFTERNOON)["started"] == []  # 1 run + 2 retries, then no more


def test_the_delay_is_the_entrys_own_not_the_crash_ladders(spawned, fixed_jobs):
    fixed_jobs.append(_with_retries(1, delay=600))
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=LATE_AFTERNOON)
    spawned[-1].exit(1)
    sup.pass_once(now=LATE_AFTERNOON)
    wait = float(sup._state["external-x"]["backoff_until"]) - time.time()
    assert 590 < wait <= 600  # the ladder's first step would be 30 s


def test_a_retry_never_runs_past_the_catch_up_window(spawned, fixed_jobs):
    fixed_jobs.append(_with_retries(3, catchup=60))  # 17:15 to 18:15
    sup = supervisor.Supervisor(base_cfg())
    assert sup.pass_once(now=LATE_AFTERNOON)["started"] == ["external-x"]
    _fail_and_let_the_delay_lapse(sup, spawned, LATE_AFTERNOON)
    assert sup.pass_once(now=EVENING)["started"] == []  # 19:08 is past the window


def test_success_on_the_second_attempt_is_recorded_once_and_does_not_run_again(spawned, fixed_jobs):
    fixed_jobs.append(_with_retries(2))
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=LATE_AFTERNOON)
    _fail_and_let_the_delay_lapse(sup, spawned, LATE_AFTERNOON)
    assert sup.pass_once(now=LATE_AFTERNOON)["started"] == ["external-x"]
    spawned[-1].exit(0)
    sup.pass_once(now=LATE_AFTERNOON)
    st = sup._state["external-x"]
    assert st["attempt"] == 2 and st["consecutive_failures"] == 0
    st["backoff_until"] = None
    assert sup.pass_once(now=LATE_AFTERNOON)["started"] == []  # done for the day
    assert len(spawned) == 2


def test_a_job_with_no_retries_does_not_run_again(spawned, fixed_jobs):
    fixed_jobs.append(_with_retries(0))
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=LATE_AFTERNOON)
    _fail_and_let_the_delay_lapse(sup, spawned, LATE_AFTERNOON)
    assert sup.pass_once(now=LATE_AFTERNOON)["started"] == []


def test_yesterdays_exhausted_retries_do_not_cost_today_its_own(spawned, fixed_jobs):
    fixed_jobs.append(_with_retries(1))
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=LATE_AFTERNOON)
    st = sup._state["external-x"]
    st["consecutive_failures"], st["failure_day"] = 5, "2000-01-01"  # a long-ago bad run
    _fail_and_let_the_delay_lapse(sup, spawned, LATE_AFTERNOON)
    assert st["attempt"] == 1
    assert sup.pass_once(now=LATE_AFTERNOON)["started"] == ["external-x"]


def test_the_network_warning_is_sent_once_after_fifteen_minutes(spawned, fixed_jobs, monkeypatch):
    fixed_jobs.append(_daily("market-files", "fetch_market_files.py"))
    monkeypatch.setattr(supervisor, "dns_resolves", lambda *a, **k: False)
    warned: list[int] = []
    monkeypatch.setattr(supervisor.Supervisor, "_warn_network", lambda self, s: warned.append(s))
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=EVENING)
    assert warned == []
    sup._net_down_since -= supervisor.NETWORK_WARN_AFTER_SECONDS + 1
    sup.pass_once(now=EVENING)
    sup.pass_once(now=EVENING)
    assert len(warned) == 1


def test_the_rules_read_the_job_table():
    """Which jobs the holds apply to, from what each job runs -- not a hand-kept list."""
    assert jobspec.needs_network(_daily("x", "fetch_iv_rank.py"))
    assert not jobspec.needs_network(_daily("technicals-land"))
    assert jobspec.uses_browser(_daily("x", "fetch_vendor_edition.py"))
    assert not jobspec.uses_browser(_daily("x", "fetch_market_files.py"))
    tagged = jobspec.JobSpec(
        id="reconcile",
        argv=("pythonw", "run.py", "reconcile"),
        kind=jobspec.KIND_DAILY,
        at_et="16:30",
        tags=("network",),
    )
    assert jobspec.needs_network(tagged)


def test_every_real_network_job_is_gated():
    """The suite's own job table: jobs that reach the broker or the web through a package module
    (not a scripts/ file) carry the network tag, so the DNS gate does not miss them."""
    cfg = base_cfg(
        modules={
            "flies": {
                "enabled": True,
                "path": "C:/repo/flies",
                "paper": {
                    "kind": "self_healing",
                    "once_argv": ["-m", "cherrypick.flies.paper_loop", "--once"],
                    "fee_reconcile_at": "09:15",
                    "fee_reconcile_argv": ["-m", "cherrypick.flies.fee_reconcile", "--symbol", "SPX"],
                },
            }
        }
    )
    jobs, _ = jobspec.derive_jobs(
        cfg, pythonw="pythonw", launcher="C:/repo/packages/orchestrator/run.py", now=EVENING
    )
    by_id = {j.id: j for j in jobs}
    assert jobspec.needs_network(by_id["flies-fee-reconcile"])
    assert jobspec.needs_network(by_id["reconcile"])


# --------------------------------------------------------------------------- waiting for the Dolt server
# 2026-12-02: power came back at 20:37 ET. The Dolt keep-alive had last run before the second boot and
# was not due for 13 minutes; earnings-moves spent all three attempts on a closed port.


def _dolt_cfg():
    return base_cfg(
        capabilities={"dolt": True},
        modules={
            "earnings": {
                "enabled": True,
                "path": "C:/repo/earnings",
                "paper": {"dolt_service": {"interval_minutes": 15}, "dolt_port": 3306},
            }
        },
    )


def _keepalive(interval=900):
    return jobspec.JobSpec(
        id="earnings-dolt",
        argv=("pythonw", "run.py", "ensure-dolt"),
        kind=jobspec.KIND_INTERVAL,
        interval_seconds=interval,
    )


def test_a_dolt_job_waits_for_the_server_and_asks_the_keep_alive_to_run_now(spawned, fixed_jobs, monkeypatch):
    fixed_jobs.extend([_daily("earnings-moves", "fetch_earnings_moves.py"), _keepalive()])
    dolt = {"up": False}
    monkeypatch.setattr(supervisor, "dolt_answers", lambda *a, **k: dolt["up"])
    monkeypatch.setattr(supervisor, "DOLT_RECHECK_SECONDS", 0.0)
    sup = supervisor.Supervisor(_dolt_cfg())
    # As on 12-02: the keep-alive's next run inherited from the supervisor before the reboot, 13 min out.
    sup._state["earnings-dolt"] = {"next_run_epoch": time.time() + 780}
    res = sup.pass_once(now=EVENING)
    assert res["started"] == ["earnings-dolt"]  # asked to run at once, and it did
    st = sup._state["earnings-moves"]
    assert st["waiting"] == "dolt" and st.get("last_fire_day") is None  # still due, retries unspent

    spawned[-1].exit(0)
    dolt["up"] = True
    assert sup.pass_once(now=EVENING)["started"] == ["earnings-moves"]
    assert "waiting" not in sup._state["earnings-moves"]


def test_the_keep_alive_is_asked_at_most_every_two_minutes(spawned, fixed_jobs, monkeypatch):
    fixed_jobs.extend([_daily("earnings-moves", "fetch_earnings_moves.py"), _keepalive()])
    monkeypatch.setattr(supervisor, "dolt_answers", lambda *a, **k: False)
    sup = supervisor.Supervisor(_dolt_cfg())
    sup._state["earnings-dolt"] = {"next_run_epoch": time.time() + 780}
    assert sup.pass_once(now=EVENING)["started"] == ["earnings-dolt"]  # asked
    spawned[-1].exit(0)
    assert sup.pass_once(now=EVENING)["started"] == []  # still down, but too soon to ask again
    sup._dolt_kicked -= supervisor.DOLT_KICK_SECONDS + 1
    assert sup.pass_once(now=EVENING)["started"] == ["earnings-dolt"]


def test_a_job_that_reads_no_dolt_is_not_held_for_it(spawned, fixed_jobs, monkeypatch):
    fixed_jobs.append(_daily("market-files", "fetch_market_files.py"))
    monkeypatch.setattr(supervisor, "dolt_answers", lambda *a, **k: False)
    assert supervisor.Supervisor(_dolt_cfg()).pass_once(now=EVENING)["started"] == ["market-files"]


def test_nothing_waits_for_a_dolt_server_stopped_on_purpose_or_not_kept(spawned, fixed_jobs, monkeypatch):
    """A held `dolt-server` was stopped by a person: a reader fails at once, as before, instead of
    waiting out its catch-up window into a miss. With no server kept, there is nothing to wait for."""
    fixed_jobs.append(_daily("earnings-moves", "fetch_earnings_moves.py"))
    monkeypatch.setattr(supervisor, "dolt_answers", lambda *a, **k: False)
    assert supervisor.Supervisor(base_cfg()).pass_once(now=EVENING)["started"] == ["earnings-moves"]
    spawned[-1].exit(0)

    monkeypatch.setattr(supervisor._holds, "all_holds", lambda: {"dolt-server": {"by": "test", "at": 0}})
    assert supervisor.dolt_server(_dolt_cfg()) is None
    assert supervisor.Supervisor(_dolt_cfg()).pass_once(now=EVENING)["started"] == ["earnings-moves"]


def test_the_dolt_rule_reads_what_a_job_runs():
    assert jobspec.needs_dolt(_daily("x", "fetch_earnings_moves.py"))
    assert jobspec.needs_dolt(_daily("technicals-land"))  # `-m cherrypick.technicals land`
    for verb in (
        ("earnings-calendar",),
        ("history", "land"),
        ("history", "fundamentals"),
    ):
        assert jobspec.argv_reads_dolt(("pythonw", "-m", "cherrypick.technicals", *verb)), verb
    for verb in (("report",), ("stage-lists",), ("history", "check"), ("iv-rank",)):
        assert not jobspec.argv_reads_dolt(("pythonw", "-m", "cherrypick.technicals", *verb)), verb
    assert not jobspec.needs_dolt(_daily("x", "fetch_market_files.py"))
    tagged = jobspec.JobSpec(
        id="earnings-entry", argv=("pythonw", "run.py", "run-earnings-entry"), kind=jobspec.KIND_DAILY,
        at_et="15:45", tags=("dolt",),
    )  # fmt: skip
    assert jobspec.needs_dolt(tagged)
    step = jobspec.PipelineStep(id="x", argv=_daily("technicals-land").argv, at_et="18:35")
    pipe = jobspec.JobSpec(
        id="evening-data", argv=("pythonw", "run.py", "pipeline", "evening-data"), kind=jobspec.KIND_DAILY,
        at_et="18:35", steps=(step,),
    )  # fmt: skip
    assert not jobspec.needs_dolt(pipe)  # held step by step inside the run, not whole


# Opening a connection is reading Dolt: a MySQL driver imported, or one of the suite's Dolt connect
# helpers called (earnings' `scanner._dolt_connect`, technicals' `land._connect`, core.sources').
# Importing a package module is not: most of them read files (fetch_sectors.py reads the calendar's).
_READS_DOLT = re.compile(
    r"^\s*(?:import|from)\s+(?:mysql|pymysql|MySQLdb)\b|\b_dolt_connect\(|\b_?land\._connect\(",
    re.MULTILINE,
)


def test_dolt_scripts_is_every_script_that_reads_dolt():
    """A new script that reads Dolt joins DOLT_SCRIPTS, or the gate misses it."""
    scripts = Path(__file__).resolve().parents[3] / "scripts"
    found = {p.name for p in scripts.glob("*.py") if _READS_DOLT.search(p.read_text(encoding="utf-8"))}
    assert found == set(jobspec.DOLT_SCRIPTS)


def test_the_dolt_import_rule_sees_each_way_in():
    for line in (
        "    import mysql.connector",
        "import mysql.connector as _mysql",
        "import pymysql",
        "    conn = scanner._dolt_connect(cfg, 'earnings')",
        "    conn = _land._connect(cfg, cfg['stocks_db'])",
    ):
        assert _READS_DOLT.search(line), line
    for line in (
        "# `scanner.exit_debit_bounds`, the range",
        "from cherrypick.technicals import earnings_calendar, fundamentals",
        "    conn = history.connect(path)",
    ):
        assert not _READS_DOLT.search(line), line


def test_the_suites_own_dolt_readers_are_gated():
    from test_jobspec import derive, suite_cfg

    cfg = suite_cfg()
    cfg["modules"]["earnings"]["paper"]["requires_dolt"] = True
    by_id = {j.id: j for j in derive(cfg, pipelines=True)[0]}
    # The late earnings-calendar pass stays a job of its own; its evening pass is a pipeline step.
    for job_id in (
        "earnings-entry",
        "pmcc-earnings-refresh",
        "technicals-earnings-calendar",
    ):
        assert jobspec.needs_dolt(by_id[job_id]), job_id
    assert not jobspec.needs_dolt(by_id["earnings-exit"])
    steps = {s.id: s for j in by_id.values() for s in j.steps}
    for step_id in (
        "earnings-dolt-pull", "technicals-land", "technicals-history", "technicals-fundamentals",
        "technicals-earnings-calendar", "earnings-moves",
    ):  # fmt: skip
        assert jobspec.argv_reads_dolt(steps[step_id].argv), step_id
    assert not jobspec.argv_reads_dolt(steps["technicals-dollar-volume"].argv)


def test_restart_of_a_daily_job_runs_it_once_now_without_stealing_its_scheduled_run(spawned, monkeypatch):
    # 2026-10-09: `run.py restart <daily job>` recorded the request, said "started", and ran nothing.
    from cherrypick.orchestrator import jobspec

    spec = jobspec.JobSpec(
        id="report-browser-check",
        argv=("py", "fetch_vendor_edition.py", "smoke"),
        kind=jobspec.KIND_DAILY,
        at_et="06:40",
        catchup_minutes=15,
    )
    monkeypatch.setattr(jobspec, "derive_jobs", lambda cfg, **kw: ([spec], {}))

    def runs():
        return [p for p in spawned if "smoke" in p.argv]

    early = MONDAY_NOON.replace(hour=5, minute=0)
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=early)  # 05:00: not due yet
    assert runs() == []

    supervisor.request_restart("report-browser-check", by="test", request_id="r1")
    sup.pass_once(now=early)
    st = sup._state["report-browser-check"]
    assert len(runs()) == 1 and st["last_restart"]["result"] == "queued to run now" and "run_now" not in st

    runs()[0].exit(0)
    sup.pass_once(now=early)
    assert len(runs()) == 1  # once, not every pass

    sup._last_fixed_spawn = 0.0  # the start-spacing guard counts real seconds; these passes are an hour apart
    sup.pass_once(now=MONDAY_NOON.replace(hour=6, minute=41))
    assert len(runs()) == 2  # the scheduled 06:40 run still came


# --------------------------------------------------------------------------- what an exit code says
@pytest.fixture
def coded(spawned, fixed_jobs, monkeypatch):
    """One fixed-time job and a clock. `finish(code)` ends its run; `read()` opts it in to the codes."""

    class Coded:
        now = EVENING
        sup = None

        def add(self, spec):
            fixed_jobs.append(spec)
            self.id = spec.id
            self.sup = supervisor.Supervisor(base_cfg())
            return self

        def read(self):
            monkeypatch.setattr(jobspec, "EXIT_CODES_READ", frozenset({self.id}))
            return self

        def start(self):
            """The next pass once any backoff has lapsed."""
            if self.id in self.sup._state:
                self.sup._state[self.id]["backoff_until"] = None
            return self.sup.pass_once(now=self.now)["started"] == [self.id]

        def finish(self, code, said=""):
            st = self.sup._state[self.id]
            if said:
                log = supervisor.stderr_log_path(self.id)
                log.parent.mkdir(parents=True, exist_ok=True)
                with log.open("a", encoding="utf-8") as fh:
                    fh.write(said)
            spawned[-1].exit(code)
            self.sup._job_running(fixed_jobs[0], st)
            return st

    c = Coded()
    monkeypatch.setattr(supervisor.timeutil, "now_et", lambda *a: c.now)
    return c


RETRIED = "profile-bars"  # two retries in `jobspec.RETRY_ON_FAILURE`


@pytest.mark.parametrize("code", [2, 65, 69, 75, 80, 81])
def test_a_job_that_has_not_opted_in_is_retried_whatever_its_code(coded, code):
    """A guard: live loops and residents pass through here too, and 2 and 3 mean other things there."""
    coded.add(_daily(RETRIED, "x.py"))
    assert coded.start()
    st = coded.finish(code)
    assert st["consecutive_failures"] == 1 and "last_fire_day" not in st
    assert "last_exit_class" not in st and st["last_exit_code"] == code
    assert 25 < st["backoff_until"] - time.time() <= 30  # the ladder's first step
    assert datagaps.load() == []


@pytest.mark.parametrize("code, word", [(2, "usage"), (65, "data disagrees")])
def test_an_exit_a_retry_would_repeat_is_a_failure_and_is_not_retried(coded, code, word):
    coded.add(_daily(RETRIED, "x.py")).read()
    assert coded.start()
    st = coded.finish(code)
    assert st["consecutive_failures"] == 1 and st["last_exit_class"] == word and st["last_fire_day"]
    assert not coded.start()


@pytest.mark.parametrize("code, word", [(69, "not posted yet"), (75, "source down")])
def test_a_source_that_is_down_is_waited_for_without_using_up_the_retries(coded, code, word):
    coded.add(_daily(RETRIED, "x.py", at="17:15", catchup=180)).read()
    assert coded.start()
    for _ in range(4):  # more than the two retries a failure gets
        st = coded.finish(code, "no route\n")
        assert st["last_exit_class"] == word and st["last_error"].endswith("no route")
        assert not st.get("consecutive_failures")
        assert 590 < st["backoff_until"] - time.time() <= 600  # a fixed wait, not the ladder
        assert coded.start()
    # 20:08: the next try would fall past 17:15 + 180 min, so it is left stamped for the watchdog.
    coded.now = EVENING.replace(hour=20)
    st = coded.finish(code)
    assert st["last_fire_day"] == "2026-08-10" and not coded.start()
    from cherrypick.orchestrator import watchdog

    at = datetime.fromisoformat(st["last_exit_at"]) + timedelta(minutes=1)
    (found,) = [
        f for f in watchdog._fixed_time_job_findings({RETRIED: {**st, "kind": "daily"}}, at) if f.members
    ]
    assert found.key == "jobs.failed" and word in found.message


def test_a_wait_never_reaches_into_the_next_day(coded):
    """Past midnight the occurrence is another day's: freed, it would be neither run nor reported."""
    coded.add(_daily("profile-bars", "x.py", at="18:35", catchup=720)).read()
    coded.now = EVENING.replace(hour=23, minute=40)
    assert coded.start()
    assert "last_fire_day" not in coded.finish(75)
    assert coded.start()
    coded.now = EVENING.replace(hour=23, minute=55)
    assert coded.finish(75).get("last_fire_day") == "2026-08-10"


def test_a_job_with_no_window_is_not_waited_for(coded):
    coded.add(_daily("x", "x.py", catchup=0)).read()
    assert coded.start()
    assert coded.finish(75).get("last_fire_day") and not coded.start()


def test_a_slot_waits_inside_its_own_window_only(coded):
    coded.add(_slotted()).read()  # 07:45 with 40 minutes
    coded.now = _at(7, 45)
    assert coded.start()
    assert "last_fire_day" not in coded.finish(75)
    assert coded.start()
    coded.now = _at(8, 20)
    assert coded.finish(75).get("last_fire_day") == "2026-08-10@07:45"


def test_a_partial_fetch_is_retried_as_a_failure_is(coded):
    coded.add(_daily(RETRIED, "x.py")).read()
    for n in (1, 2):
        assert coded.start()
        st = coded.finish(80)
        assert st["consecutive_failures"] == n and st["last_exit_class"] == "partial"
    assert coded.start()
    coded.finish(80)
    assert not coded.start()  # one run and two retries


@pytest.mark.parametrize("code", [75, 80])
def test_a_part_lost_beside_one_that_is_down_is_recorded_though_the_job_goes_on(coded, code):
    from cherrypick.core import exitcodes

    coded.add(_daily(RETRIED, "x.py")).read()
    assert coded.start()
    st = coded.finish(code, exitcodes.outcome_line({"rr": 81, "vix": 75}, days={"rr": "2026-08-07"}) + "\n")
    assert [(r["part"], r["day"]) for r in datagaps.load()] == [("rr", "2026-08-07")]
    assert "last_fire_day" not in st  # still tried again, for the other


def test_lost_data_is_recorded_as_a_gap_and_is_not_a_failure(coded):
    from cherrypick.core import exitcodes

    coded.add(_daily(RETRIED, "x.py")).read()
    assert coded.start()
    said = "other words\n" + exitcodes.outcome_line({"rr": 81, "vix": 0}, said={"rr": "x" * 2000}) + "\n"
    st = coded.finish(81, said)
    assert st["consecutive_failures"] == 0 and st["last_exit_class"] == "lost" and "last_error" not in st
    assert not coded.start()
    (gap,) = datagaps.load()
    assert (gap["job"], gap["part"], gap["day"], len(gap["said"])) == (RETRIED, "rr", "2026-08-10", 300)


def test_a_refused_login_is_held_as_before_when_codes_are_read(coded):
    coded.add(_daily(RETRIED, "x.py")).read()
    assert coded.start()
    st = coded.finish(78)
    assert st["consecutive_failures"] == 0
    from cherrypick.orchestrator import holds

    assert holds.is_held(RETRIED)


def test_the_class_goes_when_the_next_run_works(coded):
    coded.add(_daily(RETRIED, "x.py")).read()
    assert coded.start()
    coded.finish(75)
    assert coded.start()
    assert "last_exit_class" not in coded.finish(0)


# --------------------------------------------------------------------------- a daily job at several times
def _slotted(retries=0):
    return jobspec.JobSpec(
        id="slotted",
        argv=("pythonw", "C:/repo/scripts/fetch_market_files.py", "fetch"),
        kind=jobspec.KIND_DAILY,
        times_et=("07:45", "18:45"),
        slot_catchup_minutes=(40, 600),
        catchup_minutes=40,
        retries=retries,
    )


def _at(h, m):
    return MONDAY_NOON.replace(hour=h, minute=m)


def test_a_slotted_job_fires_once_per_slot_and_stamps_the_slot(spawned, fixed_jobs):
    fixed_jobs.append(_slotted())
    sup = supervisor.Supervisor(base_cfg())
    assert sup.pass_once(now=_at(7, 45))["started"] == ["slotted"]
    assert sup._state["slotted"]["last_fire_day"] == "2026-08-10@07:45"
    spawned[-1].exit(0)
    sup.pass_once(now=_at(7, 46))
    assert sup.pass_once(now=_at(8, 0))["started"] == []
    assert sup.pass_once(now=_at(18, 45))["started"] == ["slotted"]
    assert sup._state["slotted"]["last_fire_day"] == "2026-08-10@18:45"
    assert len(spawned) == 2


def test_a_slotted_job_missed_slot_is_stamped_missed(spawned, fixed_jobs):
    fixed_jobs.append(_slotted())
    sup = supervisor.Supervisor(base_cfg())
    sup._state["slotted"] = {"enabled": True}  # a job the registry already knew: the box was asleep
    assert sup.pass_once(now=_at(9, 0))["started"] == []  # 07:45 + 40m has passed
    st = sup._state["slotted"]
    assert st["last_fire_day"] == "2026-08-10@07:45" and st["missed"]
    assert sup.pass_once(now=_at(18, 45))["started"] == ["slotted"]
    assert sup._state["slotted"]["missed"] is None


def test_a_job_first_seen_after_its_window_is_not_stamped_missed(spawned, fixed_jobs):
    # A daily job added to the table in the evening never had its morning; reporting it missed
    # would be a false alarm.
    fixed_jobs.append(_slotted())
    sup = supervisor.Supervisor(base_cfg())
    assert sup.pass_once(now=_at(9, 0))["started"] == []
    st = sup._state["slotted"]
    assert st["last_fire_day"] == "2026-08-10@07:45" and st.get("missed") is None
    assert st["enabled_since"] == _at(9, 0).isoformat()
    # It still runs at its next time, and from then on a miss is a miss.
    assert sup.pass_once(now=_at(18, 45))["started"] == ["slotted"]


def _off(spec):
    return dataclasses.replace(spec, enabled=False, enabled_reason="off in config")


def test_a_job_added_off_and_switched_on_after_its_window_is_not_missed(spawned, fixed_jobs):
    # First seen off at 08:00 (after 07:45 opened), on at 09:00: off for all of the window as far as
    # the registry knows, so not a miss. First sight off is not a switch off.
    fixed_jobs.append(_off(_slotted()))
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=_at(8, 0))
    assert "off_since" not in sup._state["slotted"]
    sup.pass_once(now=_at(8, 59))
    fixed_jobs[-1] = _slotted()
    sup.pass_once(now=_at(9, 0))
    assert sup._state["slotted"].get("missed") is None


def test_a_job_switched_on_after_its_window_is_not_stamped_missed(spawned, fixed_jobs):
    fixed_jobs.append(_off(_slotted()))
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=_at(7, 0))
    assert "enabled_since" not in sup._state["slotted"]
    assert "off_since" not in sup._state["slotted"]  # first seen off is not a switch off
    sup.pass_once(now=_at(8, 59))  # the supervisor running, the job still off
    fixed_jobs[-1] = _slotted()
    sup.pass_once(now=_at(9, 0))  # switched on in config, seen a pass later
    assert sup._state["slotted"]["enabled_since"] == _at(9, 0).isoformat()
    assert sup._state["slotted"].get("missed") is None


def test_a_new_job_first_seen_after_a_gap_is_still_missed(spawned, fixed_jobs):
    # Running at 07:00, then asleep until 09:00, when a job new to the table appears: it may have
    # been added at 07:01, so its arrival cannot be dated. (A process's first pass is different: a
    # job a restart brings in with new code did not exist before it.)
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=_at(7, 0))
    fixed_jobs.append(_slotted())
    sup.pass_once(now=_at(9, 0))
    st = sup._state["slotted"]
    assert "enabled_since" not in st and st["missed"]


def test_a_job_switched_on_across_a_gap_is_still_missed(spawned, fixed_jobs):
    # Off at 07:00, then nothing until 09:00 (asleep, or the supervisor down), and on at 09:00. It
    # may have come on at 07:01 and missed its 07:45 window, so the switch cannot be dated.
    fixed_jobs.append(_off(_slotted()))
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=_at(7, 0))
    fixed_jobs[-1] = _slotted()
    sup.pass_once(now=_at(9, 0))
    st = sup._state["slotted"]
    assert "enabled_since" not in st and st["missed"]


def test_a_failed_derivation_and_its_recovery_are_not_switches(spawned, fixed_jobs, monkeypatch):
    # On, then a bad block from 07:00 to 09:00 (the job derived off, the row written enabled false),
    # then fixed. The 07:45 window was missed because of the failure, and stays a miss.
    good, failing = {"on": False}, _off(_slotted())

    def derive(cfg, **kw):
        return ([_slotted()], {}) if good["on"] else ([failing], {"slotted": "bad block"})

    monkeypatch.setattr(supervisor.jobspec, "derive_jobs", derive)
    sup = supervisor.Supervisor(base_cfg())
    sup._state["slotted"] = {"enabled": True}
    for minute in range(0, 120, 2):  # continuous passes, 07:00 to 08:58
        sup.pass_once(now=_at(7, 0) + timedelta(minutes=minute))
    st = sup._state["slotted"]
    assert st["enabled"] is False and "off_since" not in st
    good["on"] = True
    sup.pass_once(now=_at(9, 0))
    assert "enabled_since" not in st and st["missed"]


def test_a_job_switched_off_and_on_after_its_window_opened_is_still_missed(spawned, fixed_jobs):
    # On when 07:45 came (a job the registry knew), off at 07:50, on again at 09:00: its window.
    fixed_jobs.append(_off(_slotted()))
    sup = supervisor.Supervisor(base_cfg())
    sup._state["slotted"] = {"enabled": True}
    sup.pass_once(now=_at(7, 50))
    sup.pass_once(now=_at(8, 59))
    fixed_jobs[-1] = _slotted()
    sup.pass_once(now=_at(9, 0))
    assert sup._state["slotted"]["missed"]


def test_an_unreadable_registry_does_not_make_every_job_new(spawned, fixed_jobs, tmp_path, monkeypatch):
    # With the registry lost, every row looks new; treating them so would hide a real morning's misses.
    monkeypatch.setattr(supervisor, "jobs_path", lambda: tmp_path / "missing.json")
    fixed_jobs.append(_slotted())
    sup = supervisor.Supervisor(base_cfg())
    sup.adopt_prior_state()
    sup.pass_once(now=_at(9, 0))
    st = sup._state["slotted"]
    assert "enabled_since" not in st and st["missed"]


def test_an_empty_registry_that_was_read_still_knows_a_new_job(spawned, fixed_jobs, tmp_path, monkeypatch):
    path = tmp_path / "jobs.json"
    path.write_text('{"jobs": {}}', encoding="utf-8")
    monkeypatch.setattr(supervisor, "jobs_path", lambda: path)
    fixed_jobs.append(_slotted())
    sup = supervisor.Supervisor(base_cfg())
    sup.adopt_prior_state()
    sup.pass_once(now=_at(9, 0))
    st = sup._state["slotted"]
    assert st["enabled_since"] == _at(9, 0).isoformat() and st.get("missed") is None


def test_a_retry_stays_inside_its_slot_and_each_slot_has_its_own_count(spawned, fixed_jobs):
    fixed_jobs.append(_slotted(retries=1))
    sup = supervisor.Supervisor(base_cfg())
    sup.pass_once(now=_at(7, 45))
    spawned[-1].exit(1)
    sup.pass_once(now=_at(7, 46))  # the failure; the stamp is lifted for the retry
    assert "last_fire_day" not in sup._state["slotted"]
    sup._state["slotted"]["backoff_until"] = time.time() - 1
    assert sup.pass_once(now=_at(7, 50))["started"] == ["slotted"]  # the retry, still slot 07:45
    assert sup._state["slotted"]["last_fire_day"] == "2026-08-10@07:45"
    spawned[-1].exit(1)
    sup.pass_once(now=_at(7, 51))
    sup._state["slotted"]["backoff_until"] = time.time() - 1
    assert sup.pass_once(now=_at(7, 55))["started"] == []  # one retry, used
    # The evening slot is a new run with a retry of its own.
    assert sup.pass_once(now=_at(18, 45))["started"] == ["slotted"]
    spawned[-1].exit(1)
    sup.pass_once(now=_at(18, 46))
    assert sup._state["slotted"]["attempt"] == 1
    assert "last_fire_day" not in sup._state["slotted"]


def test_run_now_of_a_slotted_job_is_an_extra_run_that_stamps_nothing(spawned, fixed_jobs):
    fixed_jobs.append(_slotted())
    sup = supervisor.Supervisor(base_cfg())
    supervisor.request_restart("slotted", by="test", request_id="r1")
    assert sup.pass_once(now=_at(5, 0))["started"] == ["slotted"]
    assert "last_fire_day" not in sup._state["slotted"]
    spawned[-1].exit(0)
    sup.pass_once(now=_at(5, 1))
    sup._last_fixed_spawn = 0.0
    assert sup.pass_once(now=_at(7, 45))["started"] == ["slotted"]  # the scheduled slot still comes


def test_a_scheduled_job_is_named_to_its_progress_file(spawned, fixed_jobs, monkeypatch):
    """The console's "started by hand" lane held the nightly fetch: nothing told it the supervisor
    started it. Every spawn but a resident's carries the job's id; one inherited from the
    supervisor's own environment never leaks through."""
    monkeypatch.setenv("CHERRYPICK_SCHEDULED_JOB", "inherited")
    fixed_jobs.append(_slotted())
    sup = supervisor.Supervisor(base_cfg())
    assert sup.pass_once(now=_at(7, 45))["started"] == ["slotted"]
    assert spawned[-1].kw["env"]["CHERRYPICK_SCHEDULED_JOB"] == "slotted"
    assert os.environ["CHERRYPICK_SCHEDULED_JOB"] == "inherited"  # the supervisor's own is untouched
