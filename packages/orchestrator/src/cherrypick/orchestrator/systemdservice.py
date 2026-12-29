"""`run.py service` on Linux -- OPTIONAL: run the supervisor as a systemd user service.

Off unless chosen (`service.enabled`, default false). The default stays the crontab entry, which starts
a stopped supervisor within two minutes. The service starts it at boot, restarts it in seconds when it
exits, and restarts it when it hangs.

- It is a **user** unit (`~/.config/systemd/user/<service.id>.service`): no root, and the broker login
  stays the user's own.
- **Lingering is required** (`loginctl enable-linger "$USER"`). Without it systemd stops a user's
  services when they log out and starts none at boot. `status` and `doctor` say when it is off.
- **Only the supervisor is stopped** (`KillMode=process`). systemd's default ends every process of the
  unit, so a restart of the supervisor would take a live tick with it, perhaps mid-order. Its jobs keep
  running and the next supervisor adopts them, as everywhere else.
- **Exit codes.** A stop exits 0 and stays stopped; `supervise --restart` exits non-zero and comes back.
- **Hangs.** The supervisor tells systemd after every pass that it is alive (`Notify`); after
  `WATCHDOG_SECONDS` of silence systemd ends it with SIGABRT, which leaves a stack trace in
  logs/supervisor-fault.log, and starts a new one.
- **The crontab entry stays** as the fallback. It starts the service, never a rival, unless the service
  will not start.

`prepare` writes the unit and PRINTS the commands that switch over; a person runs them.
"""

from __future__ import annotations

import getpass
import os
import socket
import subprocess
from collections.abc import Callable, MutableMapping
from pathlib import Path
from typing import Any

from . import winservice
from .tasks import SUITE_TZ
from .util import CREATE_NO_WINDOW

# Well above any pass (a pass takes well under a second; the slowest stops a child or sends a
# notification), and half the age at which the two-minute check calls a supervisor hung.
WATCHDOG_SECONDS = 300
START_SECONDS = 180

START_FAILED_HELP = (
    "`journalctl --user -u {id}` says why. `run.py service status` and `run.py doctor` show the state."
)

#: Carried from the shell that ran `prepare`: a user service gets systemd's short PATH, so `node`, `dolt`
#: and `claude` would go missing. systemd itself supplies the session bus the keyring needs.
_CARRIED = ("PATH", "PYTHON_KEYRING_BACKEND", "CHERRYPICK_HOME")


# --------------------------------------------------------------------------- the unit file (pure)
def _quoted(value: str) -> str:
    """One quoted word of a unit file: `%` starts a specifier there, so it is doubled."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'


def _command(*words: str) -> str:
    # `$` starts a variable in a command line only.
    return " ".join(_quoted(w).replace("$", "$$") for w in words)


def build_unit(s: dict[str, Any], *, python: str, launcher: str, workdir: str, env: dict[str, str]) -> str:
    delay = int((s.get("restart_delays_seconds") or [30])[0])
    lines = "\n".join(f"Environment={_quoted(f'{k}={v}')}" for k, v in env.items())
    return f"""# Written by `run.py service prepare`; rewritten on every prepare. Edit config.json's
# `service` block instead of this file.
[Unit]
Description=cherrypick supervisor (every scheduled job is its child)
# Never give up: the two-minute check raises the alarm when it does not stay up.
StartLimitIntervalSec=0

[Service]
Type=notify
NotifyAccess=main
ExecStart={_command(python, launcher, "supervise")}
ExecStop={_command(python, launcher, "supervise", "--stop")}
# The stop is a request the supervisor takes at its next pass: wait for it, or systemd ends it first.
ExecStop=/bin/sh -c "while kill -0 $MAINPID 2>/dev/null; do sleep 0.5; done"
WorkingDirectory={workdir.replace("%", "%%")}
{lines}
Restart=on-failure
RestartSec={delay}
TimeoutStartSec={START_SECONDS}
TimeoutStopSec={int(s["stop_timeout_seconds"])}
WatchdogSec={WATCHDOG_SECONDS}
# Only the supervisor, never its jobs: a live tick may be mid-order. The next supervisor adopts them.
KillMode=process

[Install]
WantedBy=default.target
"""


def parse_show(text: str) -> dict[str, Any]:
    """`systemctl --user show` -> {installed, state, boot_start}. Pure. The states are the ones
    `winservice` reports, so the callers read one vocabulary."""
    p = dict(ln.split("=", 1) for ln in text.splitlines() if "=" in ln)
    if p.get("LoadState") in (None, "", "not-found"):
        return {"installed": False, "state": None}
    active = p.get("ActiveState", "")
    # "activating" covers the wait before a restart too: systemd has it in hand.
    states = {"active": "RUNNING", "reloading": "RUNNING", "activating": "START_PENDING"}
    states.update({"deactivating": "STOP_PENDING", "failed": "FAILED"})
    return {
        "installed": True,
        "state": states.get(active, "STOPPED"),
        "boot_start": p.get("UnitFileState") == "enabled",
    }


def steps(service_id: str) -> list[str]:
    return [
        'loginctl enable-linger "$USER"   (if refused, the same with sudo)',
        "systemctl --user daemon-reload",
        "python packages/orchestrator/run.py supervise --stop   (wait ~15 s)",
        f"systemctl --user enable --now {service_id}.service",
    ]


def undo_steps(service_id: str, unit: str) -> list[str]:
    return [
        f"systemctl --user disable --now {service_id}.service",
        f'rm "{unit}"',
        "systemctl --user daemon-reload",
        "set config.json `service.enabled` to false, then: python packages/orchestrator/run.py install",
        "loginctl disable-linger   (only if nothing else of yours needs it)",
    ]


# --------------------------------------------------------------------------- systemd
def unit_path(service_id: str) -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "systemd" / "user" / f"{service_id}.service"


def _run(argv: list[str], timeout: float) -> subprocess.CompletedProcess | None:
    env = dict(os.environ)
    if hasattr(os, "getuid"):  # cron and `su` leave it out, and systemctl --user needs it
        env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    try:
        return subprocess.run(
            argv, capture_output=True, text=True, timeout=timeout, env=env, creationflags=CREATE_NO_WINDOW
        )
    except (OSError, subprocess.SubprocessError):
        return None


def _systemctl(*args: str, timeout: float = 15) -> subprocess.CompletedProcess | None:
    return _run(["systemctl", "--user", *args], timeout)


def query(service_id: str) -> dict[str, Any]:
    r = _systemctl("show", f"{service_id}.service", "-p", "LoadState,ActiveState,UnitFileState")
    if r is None or r.returncode != 0:
        # No systemd, or no user manager (logged out without lingering): nothing there can start it.
        why = (r.stderr.strip()[:200] if r else "") or "systemctl --user did not answer"
        return {"installed": None, "state": None, "detail": why}
    return parse_show(r.stdout)


def start(service_id: str) -> bool:
    """Waits until the supervisor has finished its first pass, or systemd gives up on it."""
    r = _systemctl("start", f"{service_id}.service", timeout=START_SECONDS + 10)
    return bool(r and r.returncode == 0)


def set_boot_start(service_id: str, on: bool) -> dict[str, Any]:
    """Whether systemd starts the service at boot. It neither starts nor stops it now."""
    word = "enable" if on else "disable"
    r = _systemctl(word, f"{service_id}.service")
    ok = bool(r and r.returncode == 0)
    return {"ok": ok, "detail": f"{word}d" if ok else (r.stderr.strip()[:200] if r else f"{word} failed")}


def lingering() -> bool | None:
    """Whether this user's services run while they are logged out; None when it cannot be read."""
    r = _run(["loginctl", "show-user", getpass.getuser(), "-p", "Linger", "--value"], 15)
    answer = r.stdout.strip() if r and r.returncode == 0 else ""
    return {"yes": True, "no": False}.get(answer)


# --------------------------------------------------------------------------- the commands
def prepare(cfg: dict[str, Any], *, launcher: str, workdir: str, anchor_task: str) -> dict[str, Any]:
    s = winservice.settings(cfg)
    if not s["enabled"]:
        return {
            "ok": False,
            "error": "service mode is off: set config.json `service.enabled` to true first (it is opt-in)",
        }
    if _systemctl("show", "-p", "Version") is None:
        return {"ok": False, "error": "no systemd here; the crontab entry keeps the supervisor running"}
    env = {k: os.environ[k] for k in _CARRIED if os.environ.get(k)} | {"TZ": SUITE_TZ}
    unit = unit_path(s["id"])
    unit.parent.mkdir(parents=True, exist_ok=True)
    unit.write_text(
        build_unit(s, python=winservice.console_python(), launcher=launcher, workdir=workdir, env=env),
        encoding="utf-8",
    )
    return {
        "ok": True,
        "unit": str(unit),
        "run_these": steps(s["id"]),
        "then": "reboot once, do not log in for five minutes, then check `run.py service status` and "
        "`run.py doctor`",
    }


def status(cfg: dict[str, Any]) -> dict[str, Any]:
    s = winservice.settings(cfg)
    return {"enabled": bool(s["enabled"]), "id": s["id"], **query(s["id"]), "lingering": lingering()}


def uninstall(cfg: dict[str, Any], *, anchor_task: str) -> dict[str, Any]:
    sid = winservice.settings(cfg)["id"]
    return {"ok": True, "run_these": undo_steps(sid, str(unit_path(sid)))}


# --------------------------------------------------------------------------- talking to systemd
class Notify:
    """The supervisor's word to systemd: ready, then alive after each pass. Silent when systemd did not
    start this process.

    It takes the variables out of the environment, so a job never inherits them and speaks for the
    supervisor."""

    def __init__(self, environ: MutableMapping[str, str] | None = None, send: Callable | None = None):
        environ = os.environ if environ is None else environ
        self.address = environ.pop("NOTIFY_SOCKET", None)
        for name in ("WATCHDOG_USEC", "WATCHDOG_PID"):
            environ.pop(name, None)
        self._send = send or self._to_socket

    def __bool__(self) -> bool:
        return bool(self.address)

    def _to_socket(self, message: bytes) -> None:
        address = "\0" + self.address[1:] if self.address.startswith("@") else self.address
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.settimeout(1)
            sock.sendto(message, address)

    def say(self, message: str) -> None:
        if not self.address:
            return
        try:
            self._send(message.encode())
        except OSError:
            pass  # a missed word costs at most a restart; an exception here would cost the supervisor
