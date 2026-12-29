"""The OPTIONAL Linux service mode (`run.py service`, orchestrator/systemdservice.py): a systemd user
service. Off unless chosen; when on, the two-minute check never starts a rival beside it. Every systemd
answer is stubbed, so these run the same on Windows."""

from __future__ import annotations

import configparser
import subprocess

import pytest

from cherrypick import cli
from cherrypick.orchestrator import doctor, servicemode, supervisor, systemdservice, winservice

ON = {"service": {"enabled": True}}
SID = "cherrypick-supervisor-svc"


def _unit(**over):
    text = systemdservice.build_unit(
        {**winservice.DEFAULTS, **over},
        python="/opt/my suite/.venv/bin/python",
        launcher="/opt/my suite/packages/orchestrator/run.py",
        workdir="/opt/my suite",
        env={"PATH": "/usr/bin:/home/u/100%/bin", "TZ": "America/New_York"},
    )
    read = configparser.RawConfigParser(strict=False, delimiters=("=",))
    read.optionxform = str
    read.read_string(text)
    return text, read


def _answers(monkeypatch, replies):
    """Stand in for systemd: `replies` maps a verb to (exit code, stdout) or None for no answer."""
    asked = []

    def run(argv, timeout):
        asked.append(argv)
        verb = argv[2] if argv[0] == "systemctl" else "loginctl"
        got = replies.get(verb, (0, ""))
        return None if got is None else subprocess.CompletedProcess(argv, got[0], got[1], "why")

    monkeypatch.setattr(systemdservice, "_run", run)
    monkeypatch.setattr(servicemode, "backend", lambda: systemdservice)
    return asked


def _shown(active, load="loaded", boot="enabled"):
    return (0, f"LoadState={load}\nActiveState={active}\nUnitFileState={boot}\n")


# --------------------------------------------------------------------------- the unit
def test_stopping_the_supervisor_never_ends_its_jobs():
    """systemd's default ends every process of the unit: a supervisor restart would kill a live tick."""
    assert _unit()[1]["Service"]["KillMode"] == "process"


def test_a_stop_stays_stopped_and_a_requested_restart_comes_back():
    _, unit = _unit(restart_delays_seconds=[7, 60], stop_timeout_seconds=9)
    s = unit["Service"]
    assert s["Restart"] == "on-failure" and supervisor.RESTART_EXIT != 0  # a stop exits 0
    assert s["RestartSec"] == "7" and s["TimeoutStopSec"] == "9"
    assert unit["Unit"]["StartLimitIntervalSec"] == "0"  # never gives up
    assert unit["Install"]["WantedBy"] == "default.target"


def test_a_path_with_a_space_or_a_percent_sign_survives():
    text, unit = _unit()
    assert unit["Service"]["ExecStart"] == (
        '"/opt/my suite/.venv/bin/python" "/opt/my suite/packages/orchestrator/run.py" "supervise"'
    )
    assert 'Environment="PATH=/usr/bin:/home/u/100%%/bin"' in text
    assert systemdservice._command("/a$b") == '"/a$$b"'


def test_the_stop_is_asked_for_and_waited_for():
    text, _ = _unit()
    asked, waited = (ln for ln in text.splitlines() if ln.startswith("ExecStop="))
    assert asked.endswith('"supervise" "--stop"') and "kill -0 $MAINPID" in waited


# --------------------------------------------------------------------------- reading systemd
@pytest.mark.parametrize(
    "active,state",
    [
        ("active", "RUNNING"),
        ("activating", "START_PENDING"),
        ("deactivating", "STOP_PENDING"),
        ("failed", "FAILED"),
        ("inactive", "STOPPED"),
    ],
)
def test_the_state_is_read(active, state):
    got = systemdservice.parse_show(_shown(active)[1])
    assert got == {"installed": True, "state": state, "boot_start": True}


def test_a_missing_unit_and_a_silent_systemd_are_told_apart(monkeypatch):
    assert systemdservice.parse_show(_shown("inactive", load="not-found")[1])["installed"] is False
    _answers(monkeypatch, {"show": None})
    assert systemdservice.query(SID)["installed"] is None


# --------------------------------------------------------------------------- never a rival
def test_the_two_minute_check_starts_the_service_never_a_rival(monkeypatch):
    spawned = []
    monkeypatch.setattr(cli, "_spawn_supervisor_detached", lambda: spawned.append(1) or True)
    asked = _answers(monkeypatch, {"show": _shown("inactive")})
    assert cli._start_supervisor(ON, {}) and spawned == []
    assert asked[-1][:3] == ["systemctl", "--user", "start"]
    # systemd is already waiting to restart it: a detached start here would take the lock from it.
    _answers(monkeypatch, {"show": _shown("activating"), "start": (1, "")})
    assert cli._start_supervisor(ON, {}) and spawned == []


def test_a_service_that_will_not_start_gets_its_grace_then_the_usual_way(monkeypatch, fake_notifier):
    spawned = []
    monkeypatch.setattr(cli, "_spawn_supervisor_detached", lambda: spawned.append(1) or True)
    monkeypatch.setattr(cli, "Notifier", lambda c: fake_notifier)
    _answers(monkeypatch, {"show": _shown("failed"), "start": (1, "")})
    state = {}
    assert not cli._start_supervisor(ON, state) and spawned == []
    state["service_down_since"] -= cli.SERVICE_RESTART_GRACE_S + 1
    assert cli._start_supervisor(ON, state) and spawned == [1]
    (note,) = fake_notifier.sent
    assert note["key"] == "service.start_failed" and f"journalctl --user -u {SID}" in note["message"]


@pytest.mark.parametrize("cfg,show", [({}, _shown("active")), (ON, _shown("", load="not-found")), (ON, None)])
def test_off_not_installed_or_no_user_manager_is_the_usual_way(monkeypatch, cfg, show):
    """No answer means nobody is logged in and lingering is off: systemd cannot start it, so cron must."""
    spawned = []
    monkeypatch.setattr(cli, "_spawn_supervisor_detached", lambda: spawned.append(1) or True)
    asked = _answers(monkeypatch, {"show": show})
    assert cli._start_supervisor(cfg, {}) and spawned == [1]
    assert not any("start" in a for a in asked)
    if not cfg:
        assert asked == []  # off: systemd is not even asked


def test_uninstall_turns_the_boot_start_off_and_install_on(monkeypatch):
    """Left on, the next boot would bring back a suite someone had uninstalled."""
    asked = _answers(monkeypatch, {"show": _shown("active")})
    assert cli._service_boot_start(ON, False)["service"]["ok"] and "disable" in asked[-1]
    assert cli._service_boot_start(ON, True)["service"]["ok"] and "enable" in asked[-1]
    assert cli._service_boot_start({}, False) == {}
    monkeypatch.setattr(servicemode, "backend", lambda: winservice)
    monkeypatch.setattr(winservice, "query", lambda sid: {"installed": True, "state": "RUNNING"})
    assert cli._service_boot_start(ON, False) == {}


# --------------------------------------------------------------------------- prepare, status, doctor
def test_prepare_writes_the_unit_and_runs_nothing(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("PATH", "/home/u/.nvm/bin:/usr/bin")
    monkeypatch.delenv("PYTHON_KEYRING_BACKEND", raising=False)
    asked = _answers(monkeypatch, {})
    call = {"launcher": "/s/run.py", "workdir": "/s", "anchor_task": "a"}
    off = systemdservice.prepare({}, **call)
    assert not off["ok"] and "opt-in" in off["error"] and not (tmp_path / "xdg").exists()
    out = systemdservice.prepare(ON, **call)
    text = (tmp_path / "xdg" / "systemd" / "user" / f"{SID}.service").read_text(encoding="utf-8")
    assert "PATH=/home/u/.nvm/bin:/usr/bin" in text and "TZ=America/New_York" in text
    assert "PYTHON_KEYRING_BACKEND" not in text
    assert "enable-linger" in out["run_these"][0] and "enable --now" in out["run_these"][-1]
    assert all("show" in a for a in asked)


def test_prepare_says_so_where_there_is_no_systemd(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    _answers(monkeypatch, {"show": None})
    out = systemdservice.prepare(ON, launcher="r", workdir="w", anchor_task="a")
    assert not out["ok"] and "no systemd" in out["error"] and not (tmp_path / "xdg").exists()


@pytest.mark.parametrize(
    "extra,status,says",
    [
        ({}, doctor.OK, "running"),
        ({"lingering": False}, doctor.WARN, "enable-linger"),
        ({"lingering": None}, doctor.OK, "running"),
        ({"boot_start": False}, doctor.WARN, "does not start at boot"),
        ({"installed": None, "detail": "no bus"}, doctor.WARN, "no bus"),
    ],
)
def test_doctor_warns_when_a_logout_or_a_reboot_would_stop_the_suite(extra, status, says):
    state = {"installed": True, "state": "RUNNING", **extra}
    got = doctor.service_check({"enabled": True, "id": SID}, state)
    assert got.status == status and says in got.detail


def test_lingering_is_read_and_unknown_stays_unknown(monkeypatch):
    for reply, want in (((0, "yes\n"), True), ((0, "no\n"), False), ((1, ""), None), (None, None)):
        _answers(monkeypatch, {"loginctl": reply})
        assert systemdservice.lingering() is want


# --------------------------------------------------------------------------- telling systemd
def test_the_supervisor_reports_after_each_pass_and_its_jobs_cannot():
    env = {"NOTIFY_SOCKET": "/run/x", "WATCHDOG_USEC": "1", "WATCHDOG_PID": "2", "PATH": "p"}
    said = []
    n = systemdservice.Notify(env, said.append)
    n.say("READY=1\nWATCHDOG=1")
    assert said == [b"READY=1\nWATCHDOG=1"] and env == {"PATH": "p"}


def test_outside_systemd_nothing_is_said_and_a_dead_socket_is_no_error():
    said = []
    n = systemdservice.Notify({}, said.append)
    n.say("READY=1")
    assert said == [] and not n

    def gone(message):
        raise ConnectionRefusedError

    systemdservice.Notify({"NOTIFY_SOCKET": "/run/x"}, gone).say("READY=1")


def test_the_loop_speaks_only_after_a_pass(monkeypatch):
    """Ready before the first pass, or alive from anywhere but the loop, would hide a hung supervisor."""
    order = []
    monkeypatch.setenv("CHERRYPICK_SUPERVISOR_NO_LOCK", "1")
    monkeypatch.setattr(supervisor.time, "sleep", lambda s: None)
    monkeypatch.setattr(supervisor.Supervisor, "pass_once", lambda self: order.append("pass"))
    monkeypatch.setattr(systemdservice.Notify, "say", lambda self, m: order.append("say"))
    supervisor.run({"modules": {}}, max_passes=2)
    assert order == ["pass", "say", "pass", "say"]
