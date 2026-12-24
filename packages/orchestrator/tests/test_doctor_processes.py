"""doctor's process checks: two streamers on one cache, a suite process nothing accounts for, and a
list it cannot read (#2186 item 9). Report-only: doctor stops nothing."""

from __future__ import annotations

from cherrypick.orchestrator import doctor, procscan

# Signatures as the checks build them: a job's argv after the interpreter; a streamer's start argv
# under its own folder (it runs as `run.py` from there, so its cwd is part of who it is).
JOBS = {"account-alerts": "-m cherrypick.core.live.account_alerts", "console": "run.py console"}
STREAMERS = {"streamer": "run.py", "streamer.margin": "run.py --instance margin"}
HOME = "C:/Users/someone/cherrypick"


def _p(pid, cmd, ppid=1):
    return {"pid": pid, "ppid": ppid, "cmd": cmd}


def _run(processes, *, registry=None, daemon_pids=None, supervisor_pid=None, self_pids=(), started=None):
    started = started or {}
    return procscan.process_checks(
        processes,
        jobs=JOBS,
        streamers=STREAMERS,
        registry=registry or {},
        daemon_pids=daemon_pids or {},
        supervisor_pid=supervisor_pid,
        self_pids=set(self_pids),
        start_time=lambda pid: started.get(pid, 1000.0 + pid),
    )


def _by(checks):
    return {c.name: c for c in checks}


def test_two_main_streamers_fail_and_an_instance_is_not_main():
    procs = [
        _p(10, "pythonw.exe run.py"),
        _p(11, "pythonw.exe run.py"),
        _p(12, "pythonw.exe run.py --instance margin"),
    ]
    c = _by(_run(procs, daemon_pids={"streamer": 10, "streamer.margin": 12}))
    assert c["processes.streamer"].status == doctor.FAIL
    assert "10" in c["processes.streamer"].detail and "11" in c["processes.streamer"].detail
    assert "processes.streamer.margin" not in c


def test_a_launcher_and_its_child_count_once():
    procs = [_p(10, "pythonw.exe run.py"), _p(11, "python.exe run.py", ppid=10)]
    c = _by(_run(procs, daemon_pids={"streamer": 11}))
    assert "processes.streamer" not in c


def test_a_job_process_the_registry_does_not_hold_is_an_orphan():
    procs = [_p(20, "pythonw.exe -m cherrypick.core.live.account_alerts", ppid=999)]
    c = _by(_run(procs))
    assert c["processes.orphans"].status == doctor.WARN
    assert "account-alerts" in c["processes.orphans"].detail and "20" in c["processes.orphans"].detail


def test_a_registry_pid_whose_start_time_matches_accounts_for_it():
    procs = [_p(20, "pythonw.exe -m cherrypick.core.live.account_alerts", ppid=999)]
    reg = {"account-alerts": {"running_pid": 20, "pid_started_at": 1020.0}}
    assert "processes.orphans" not in _by(_run(procs, registry=reg))


def test_a_reused_pid_accounts_for_nothing():
    procs = [_p(20, "pythonw.exe -m cherrypick.core.live.account_alerts")]
    reg = {"account-alerts": {"running_pid": 20, "pid_started_at": 5.0}}
    assert _by(_run(procs, registry=reg))["processes.orphans"].status == doctor.WARN


def test_an_adopted_child_whose_parent_is_gone_is_not_an_orphan():
    procs = [_p(20, "pythonw.exe -m cherrypick.core.live.account_alerts", ppid=6852)]
    reg = {"account-alerts": {"running_pid": 20, "pid_started_at": None}}
    assert "processes.orphans" not in _by(_run(procs, registry=reg))


def test_a_descendant_of_an_accounted_process_is_accounted():
    procs = [_p(30, "pythonw.exe run.py console"), _p(31, "python.exe run.py console", ppid=30)]
    reg = {"console": {"running_pid": 30, "pid_started_at": None}}
    assert "processes.orphans" not in _by(_run(procs, registry=reg))


def test_a_streamer_its_status_names_is_accounted_and_another_is_not():
    procs = [_p(10, "pythonw.exe run.py"), _p(12, "pythonw.exe run.py --instance margin")]
    c = _by(_run(procs, daemon_pids={"streamer": 10}))
    assert "streamer.margin" in c["processes.orphans"].detail and "12" in c["processes.orphans"].detail


def test_doctor_itself_and_the_supervisor_are_accounted():
    procs = [_p(40, "pythonw.exe run.py console"), _p(41, "pythonw.exe run.py console")]
    assert "processes.orphans" not in _by(_run(procs, supervisor_pid=40, self_pids={41}))


def test_an_unreadable_command_line_warns_with_the_count():
    procs = [_p(10, ""), _p(11, ""), _p(12, "pythonw.exe run.py")]
    c = _by(_run(procs, daemon_pids={"streamer": 12}))
    assert c["processes"].status == doctor.WARN and "2" in c["processes"].detail
    assert "elevated" in c["processes"].detail


def test_a_list_that_cannot_be_read_warns():
    c = _by(_run(None))
    assert c["processes"].status == doctor.WARN and "unreadable" in c["processes"].detail.lower()


def test_all_accounted_is_ok():
    procs = [_p(10, "pythonw.exe run.py")]
    c = _by(_run(procs, daemon_pids={"streamer": 10}))
    assert c["processes"].status == doctor.OK and set(c) == {"processes"}


def test_no_detail_holds_a_command_line_or_a_path():
    procs = [
        _p(20, f"{HOME}/python.exe -m cherrypick.core.live.account_alerts"),
        _p(10, f"{HOME}/python.exe run.py"),
        _p(11, f"{HOME}/python.exe run.py"),
    ]
    for c in _run(procs):
        assert HOME not in c.detail and "python.exe" not in c.detail


def test_another_program_s_run_py_is_not_a_streamer():
    procs = [
        _p(10, "pythonw.exe run.py"),
        _p(50, f"python.exe {HOME}/packages/other/run.py"),
        _p(51, f"python.exe {HOME}/scripts/library_run.py"),
    ]
    assert set(_by(_run(procs, daemon_pids={"streamer": 10}))) == {"processes"}


def test_a_streamer_started_by_its_full_path_still_counts():
    procs = [_p(10, "pythonw.exe run.py"), _p(11, f"python.exe {HOME}/packages/streamer/run.py")]
    assert _by(_run(procs, daemon_pids={"streamer": 10}))["processes.streamer"].status == doctor.FAIL


def test_a_dead_parent_whose_pid_was_reused_does_not_cover_its_child():
    """The accounted process now holding the parent's number started after the child did."""
    procs = [_p(30, "pythonw.exe run.py console"), _p(10, "pythonw.exe run.py", ppid=30)]
    reg = {"console": {"running_pid": 30, "pid_started_at": 9000.0}}
    c = _by(_run(procs, registry=reg, started={30: 9000.0, 10: 100.0}))
    assert "streamer pid 10" in c["processes.orphans"].detail
