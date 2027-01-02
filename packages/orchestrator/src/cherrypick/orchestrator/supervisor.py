"""The supervisor daemon — the suite's in-process replacement for ~13 Task Scheduler entries.

One long-lived process (kept alive by the single remaining OS task, `cherrypick-supervisor`, whose
`ensure-supervisor` probe restarts it within ~2 minutes) evaluates the job table derived from config
(`jobspec.derive_jobs`) on a ~1s wall-clock loop and spawns each due job as a short-lived headless
subprocess — the same `--once` ticks the scheduler used to fire, preserving per-iteration crash
isolation. The one exception is a sub-minute-cadence module loop (flies paper at 15s), which runs as
a supervised RESIDENT child using the module's own `--interval` mode, restarted on death and on
silence (the streamer's stale-restart pattern).

State surfaces (both atomic writes; the scheduler-state replacements every consumer re-sources from):
- `state/supervisor.last.json`  — heartbeat: is the daemon alive, and how recently it looped.
- `state/supervisor-jobs.json`  — per-job registry: enabled/reason, last_start, running_pid,
  last_exit_code/at, next_run, missed/backoff. `running_pid` alive is the SCHED_S_TASK_RUNNING
  (267009) equivalent the live-loop freshness check keys on.

Reliability rules carried over:
- Single instance via the shared PID lock (never steals from a live PID).
- Every child spawns with CREATE_NO_WINDOW (test_headless.py covers this file automatically).
- Overlap guard: a job whose previous run is still alive is skipped, replacing schtasks'
  no-double-fire behavior. A supervisor restart ADOPTS a still-alive prior child (marked
  `orphaned`) rather than killing or duplicating it — the MEIC lock lesson.
- Per-job crash backoff (cap 10 min) so one broken command can't hot-loop.
- Clean shutdown via a stop file (`state/supervisor.stop`) — no console events, which are exactly
  what made long-lived daemons fragile on Windows before.
- No network, no broker, no AI: the daemon decides from config + clock + local files only.
"""

from __future__ import annotations

import atexit
import faulthandler
import json
import os
import socket
import subprocess
import sys
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from cherrypick.core import exitcodes
from cherrypick.core import home as _home
from cherrypick.core import live as _live
from cherrypick.core import looplock as _looplock
from cherrypick.core import procs as _procs
from cherrypick.core import progress as _progress
from cherrypick.core.auth.dead import EXIT_AUTH_DEAD

from . import authhold as _authhold
from . import config as cfgmod
from . import datagaps, jobspec, systemdservice, timeutil
from . import holds as _holds
from .util import (
    CREATE_NO_WINDOW,
    NEW_SESSION,
    atomic_write_json,
    file_holders,
    never_throttle,
    pid_alive,
    port_owner_pid,
    read_json,
    rotate_if_large,
)


def _child_env(spec: jobspec.JobSpec) -> dict[str, str]:
    """A job's environment: the supervisor's own, with a scheduled run named for `core.progress`, so
    the console tells the nightly fetch from a run a person started. A resident job (the console
    among them) is not named: what it starts on someone's behalf is theirs, not the schedule's."""
    env = dict(os.environ)
    env.pop(_progress.SCHEDULED_ENV, None)
    if spec.kind != jobspec.KIND_RESIDENT:
        env[_progress.SCHEDULED_ENV] = spec.id
    return env


def _throttle_word(off: bool) -> str:
    """How a process's power throttling came out (`never_throttle`), for the log and job state."""
    return "off" if off else "left to Windows"


HEARTBEAT_FILE = "supervisor.last.json"
JOBS_FILE = "supervisor-jobs.json"
LOCK_FILE = "supervisor.lock"
STOP_FILE = "supervisor.stop"

# This module lives at src/cherrypick/orchestrator/supervisor.py, so the repo-root run.py is THREE
# parents up (same resolution as watchdog._RUN_PY — cli.py, one level shallower, uses two).
_LAUNCHER = Path(__file__).resolve().parents[3] / "run.py"

# How stale the heartbeat may be before ensure-supervisor treats the daemon as dead. The loop writes
# it every HEARTBEAT_WRITE_SECONDS; 90s tolerates a slow pass or a paused clock without flapping.
HEARTBEAT_WRITE_SECONDS = 5
# The job registry is written at once when anything in it changed, and this often when nothing did, so its
# `written_at` still says it is current.
REGISTRY_REFRESH_SECONDS = 30
STATE_WRITE_LOG_SECONDS = 300  # at most one "write skipped" line per this, however many skips
HEARTBEAT_FRESH_SECONDS = 90

# A resident orphan (adopted from a prior supervisor) that died while we held no handle. Not a real
# exit status -- the code is unknowable by construction -- so it is given one that cannot collide
# with a child's own, and is treated as a failure purely so the backoff ladder bounds the respawn.
_EXIT_UNKNOWN = -3

# A windowed resident that exited 0 before it had settled. Not a session end -- a loop cannot finish
# a session in a second -- so it is recorded distinctly and takes the backoff ladder.
_EXIT_TOO_SOON = -4

_BACKOFF_BASE_SECONDS = 30
_BACKOFF_CAP_SECONDS = 600
# The longest gap between passes across which a job switching on is taken to have switched at the
# later pass. Passes run about a second apart; a longer gap is sleep or a supervisor that was down,
# and a switch seen after one is not dated (a pass that itself took this long errs toward a miss).
SWITCH_DATABLE_GAP_SECONDS = 180
# A resident child younger than this is never judged for silence — the settling grace the streamer
# taught (a just-started process hasn't had time to produce output yet).
_RESIDENT_SETTLE_SECONDS = 90

# A resident job declaring a `port` gets this many failed spawn attempts before the supervisor will
# even consider reclaiming that port from an untracked process — roughly 3-4 minutes at the default
# 30s backoff base. Short enough that a genuinely stuck job (the 2026-08-23 incident: an orphaned
# console child held :5070 for 9 hours and ~1600 failures) recovers on its own within minutes; long
# enough that a developer's own `pnpm dev:server` iteration, or the normal adopt-on-restart path,
# is never mistaken for the stuck case. Adoption (`adopt_prior_state`) already handles the ordinary
# "supervisor restarted, child is still mine" case without ever reaching this ladder.
_PORT_RECLAIM_AFTER_FAILURES = 8


def heartbeat_path() -> Path:
    return cfgmod.STATE_DIR / HEARTBEAT_FILE


def jobs_path() -> Path:
    return cfgmod.STATE_DIR / JOBS_FILE


# ------------------------------------------------------------------ child stderr
_STDERR_TAIL_LINES = 15
_STDERR_TAIL_BYTES = 64_000
_STDERR_LINE_CHARS = 300


def stderr_log_path(job_id: str) -> Path:
    """Where a job's stderr goes (`logs/jobs/<id>.stderr.log`); see `Supervisor._open_stderr`."""
    return cfgmod.log_file(f"jobs/{job_id}.stderr.log")


def stderr_tail(job_id: str, offset: int | None) -> str | None:
    """The last lines this run wrote to stderr, account numbers masked, or None if it wrote
    nothing. Read from the offset its launch recorded, so a previous run's traceback is never
    reported as this one's. Masked because a traceback quotes whatever it was handed, and this text
    travels: into supervisor.log, the job registry, `status`, the watchdog's findings."""
    try:
        path = stderr_log_path(job_id)
        size = path.stat().st_size
        start = offset if isinstance(offset, int) and 0 <= offset <= size else 0
        start = max(start, size - _STDERR_TAIL_BYTES)
        with path.open("rb") as fh:
            fh.seek(start)
            data = fh.read()
    except OSError:
        return None
    lines = [
        line[:_STDERR_LINE_CHARS]
        for line in data.decode("utf-8", errors="replace").splitlines()
        # The outcome line is for the code below, and as the last line would hide what the job said.
        if line.strip() and not line.startswith("--- ") and not exitcodes.is_outcome_line(line)
    ]
    if not lines:
        return None
    from cherrypick.core.redact import redact_accounts

    return redact_accounts("\n".join(lines[-_STDERR_TAIL_LINES:]))


def stderr_outcome(job_id: str, offset: int | None) -> dict[str, Any] | None:
    """The outcome line (`core.exitcodes`) this run wrote to stderr, whole however long it is."""
    try:
        path = stderr_log_path(job_id)
        size = path.stat().st_size
        with path.open("rb") as fh:
            fh.seek(offset if isinstance(offset, int) and 0 <= offset <= size else 0)
            return exitcodes.parse_outcome(fh.read().decode("utf-8", errors="replace"))
    except OSError:
        return None


# ------------------------------------------------------------------ process identity
_SAME_PROCESS_TOLERANCE_S = 2.0
_STOP_CHILD_TIMEOUT_S = 10.0


def same_process(pid: int | None, started_at: float | None) -> bool:
    """Is `pid` still the process the supervisor launched? Alive, AND -- when its creation time was
    recorded at launch -- created at that same moment. Windows hands a dead process's number to the
    next thing that starts, so a bare PID is not an identity: on 2026-09-13 the supervisor's own
    lock PID came back as NordVPN.exe. Where either time is unknown, liveness alone answers (the
    `core.looplock` posture: never decide "gone" on a guess)."""
    if not pid or not pid_alive(pid):
        return False
    if started_at is None:
        return True
    now = _looplock.process_start_time(pid)
    if now is None:
        return True
    return abs(float(now) - float(started_at)) <= _SAME_PROCESS_TOLERANCE_S


# ------------------------------------------------------------------ requested runs (2026-11-02)
_RUN_REQUEST_MAX_AGE_S = 120


def run_request_path(job_id: str) -> Path:
    return cfgmod.state_file(f"run-requested.{job_id}.json")


def request_run(job_id: str, by: str) -> None:
    """Ask for one EARLY run of an interval job: at the next pass if it is idle, nothing if it is
    running (that run is already doing the work). Never a restart: nothing is stopped. What
    `live-fill-alerts` asks when a live loop's order fills or ends, so the loop confirms it in
    seconds rather than at its next minute."""
    atomic_write_json(run_request_path(job_id), {"requested_at": time.time(), "by": by})


def consume_run_request(job_id: str) -> dict | None:
    """The pending run request for `job_id`, removed as it is read; None if there is none or it is
    older than `_RUN_REQUEST_MAX_AGE_S` (an early run long after the event is no longer early)."""
    path = run_request_path(job_id)
    req = read_json(path)
    if not isinstance(req, dict) or not req:
        return None
    try:
        path.unlink()
    except OSError:
        pass
    try:
        fresh = time.time() - float(req.get("requested_at")) <= _RUN_REQUEST_MAX_AGE_S
    except (TypeError, ValueError, AttributeError):
        return None
    return req if fresh else None


# ------------------------------------------------------------------ requested restarts
_RESTART_REQUEST_MAX_AGE_S = 600


def restart_request_path(job_id: str) -> Path:
    return cfgmod.state_file(f"restart-requested.{job_id}.json")


def request_restart(job_id: str, by: str, request_id: str | None = None) -> None:
    """Ask the supervisor to restart `job_id`. It acts on its next pass (`_apply_restart_request`):
    a running child is stopped -- tree and all, confirmed gone by PID AND creation time -- before
    anything is launched, so a restart can never leave two. The exit is logged as requested: no
    failure, no backoff, no churn. `request_id` lets the asker match the supervisor's answer
    (`last_restart` in the registry) to its own request.

    The same file still marks an exit someone ELSE caused as requested (a kill already in flight),
    but nobody should need to kill by hand any more: `run.py restart <job>` writes this and waits."""
    atomic_write_json(restart_request_path(job_id), {"requested_at": time.time(), "by": by, "id": request_id})


def consume_restart_request(job_id: str) -> dict | None:
    """The pending request for `job_id`, removed as it is read; None if there is none or it is older
    than `_RESTART_REQUEST_MAX_AGE_S` (a request whose kill never happened must not excuse a crash
    hours later)."""
    path = restart_request_path(job_id)
    req = read_json(path)
    if not isinstance(req, dict) or not req:  # read_json answers a missing file with {}
        return None
    try:
        path.unlink()
    except OSError:
        pass
    try:
        fresh = time.time() - float(req.get("requested_at")) <= _RESTART_REQUEST_MAX_AGE_S
    except (TypeError, ValueError, AttributeError):
        return None
    return req if fresh else None


def pending_requests() -> set[str] | None:
    """The names of the run and restart request files waiting in the state dir, from one listing, so a
    pass opens a request only for a job that has one. None when the dir cannot be listed: every job is
    then asked for its own files."""
    try:
        with os.scandir(cfgmod.STATE_DIR) as found:
            return {e.name for e in found if e.name.startswith(("run-requested.", "restart-requested."))}
    except OSError:
        return None


def lock_path() -> Path:
    return cfgmod.STATE_DIR / LOCK_FILE


def stop_path() -> Path:
    return cfgmod.STATE_DIR / STOP_FILE


def arm_record_path(module: str) -> Path:
    """The per-module live arm record (`state/<module>-live-arm.json`) — written only by the
    module's own human-confirmed arm command, read by the supervisor (job enablement) and the
    watchdog (dead-man's backstop). One file, three readers, zero ambiguity about 'armed'. The
    filename is `cherrypick.core.live`'s; only the state dir is this package's (patchable)."""
    return cfgmod.STATE_DIR / _live.arm_record_name(module)


def read_arm_records(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """{live key: arm record} -- `<module>` for the main login's live account, `<module>.<login>` for
    each further one the module's config lists (`config.live_accounts`)."""
    records: dict[str, dict[str, Any]] = {}
    for name, mcfg in cfgmod.enabled_modules(cfg).items():
        if mcfg.get("live"):
            for key in [name, *(f"{name}.{login}" for login in cfgmod.live_accounts(cfg, name))]:
                rec = read_json(arm_record_path(key), default=None)
                if isinstance(rec, dict) and rec:
                    records[key] = rec
    return records


def _log(msg: str) -> None:
    try:
        path = cfgmod.log_file("supervisor.log")
        rotate_if_large(path)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now().isoformat(timespec='seconds')} {msg}\n")
    except OSError:
        pass


# ------------------------------------------------------------------ death breadcrumbs
# Four supervisor deaths between 2026-08-25 and 2026-09-01 left NOTHING behind: no shutdown line, no
# traceback, no Windows error event — just a fresh heartbeat beside a dead pid. Under pythonw both
# stdout and stderr are the null device, so an exception escaping the loop, a fatal interpreter
# fault, and an external TerminateProcess all look identical from outside. These breadcrumbs exist
# to make the three cases distinguishable after the fact:
#   FATAL line in supervisor.log        → an exception escaped the loop (full traceback follows)
#   trace in supervisor-fault.log       → the interpreter itself faulted (faulthandler)
#   "process exiting" line, nothing else → some code path exited without raising
#   none of the above                   → the process was killed from outside (TerminateProcess
#                                          bypasses atexit and faulthandler both)
# Armed only for a REAL daemon (run() without max_passes): a test run must not leave "exiting"
# lines in the live log at interpreter exit — noise in exactly the trail this exists to create.

_ALIVE_LOG_SECONDS = 3600  # cadence of the periodic "alive" line (module constant so tests can shrink it)
_fault_log_handle = None  # keeps the faulthandler file object alive; GC closing it would break the trap


def _rss_mb() -> float | None:
    """This process's resident set in MB — stdlib only (ctypes/psapi on Windows), per the daemon's
    no-third-party invariant. The last value rides the heartbeat, so a memory-driven death leaves
    its final reading behind. None when the platform call fails; never raises."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class _PMC(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            # Explicit argtypes/restype, not ctypes.windll defaults: the default c_int return of
            # GetCurrentProcess truncates the pseudo-handle on 64-bit and the call fails with 0.
            k32 = ctypes.WinDLL("kernel32")
            psapi = ctypes.WinDLL("psapi")
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PMC), wintypes.DWORD]
            psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
            pmc = _PMC()
            pmc.cb = ctypes.sizeof(_PMC)
            if psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
                return round(pmc.WorkingSetSize / (1024 * 1024), 1)
        else:
            import resource

            # Linux: the CURRENT resident set from /proc (ru_maxrss is the peak). macOS has no /proc
            # and reports ru_maxrss in BYTES, not Linux's KB -- read as KB it was 1024x too large.
            try:
                with open("/proc/self/statm", encoding="ascii") as fh:
                    pages = int(fh.read().split()[1])
                return round(pages * os.sysconf("SC_PAGE_SIZE") / (1024 * 1024), 1)
            except (OSError, ValueError, IndexError):
                pass
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            return round(peak / (1024 * 1024 if sys.platform == "darwin" else 1024), 1)
    except Exception:
        pass
    return None


def _arm_death_breadcrumbs() -> None:
    """faulthandler into its own log (interpreter faults), atexit marker (non-raising exits).
    Best-effort twice over: a breadcrumb that could fail the daemon would invert its purpose."""
    global _fault_log_handle
    try:
        fh = cfgmod.log_file("supervisor-fault.log").open("a", encoding="utf-8")
        fh.write(f"--- armed {datetime.now().isoformat(timespec='seconds')} pid {os.getpid()}\n")
        fh.flush()
        faulthandler.enable(file=fh)
        _fault_log_handle = fh
    except OSError:
        pass
    try:
        atexit.register(lambda: _log(f"process exiting (atexit, pid {os.getpid()})"))
    except Exception:
        pass


def _terminate_pid(pid: int) -> bool:
    """Terminate one process, leaving anything it spawned alone. Only ever called on PIDs this daemon
    recorded as its own child, or on the daemon itself (`cherrypick uninstall`)."""
    try:
        import psutil  # type: ignore

        psutil.Process(pid).terminate()
        return True
    except ImportError:
        pass
    except Exception:
        return False
    try:
        if os.name == "nt":
            import ctypes

            process_terminate = 0x0001
            handle = ctypes.windll.kernel32.OpenProcess(process_terminate, False, pid)
            if not handle:
                return False
            ok = bool(ctypes.windll.kernel32.TerminateProcess(handle, 1))
            ctypes.windll.kernel32.CloseHandle(handle)
            return ok
        os.kill(pid, 15)
        return True
    except (OSError, SystemError):
        return False


#: The tree kill lives in `core.procs` so the research queue can stop a task with it too; the name stays
#: here for this daemon's callers (`proc`, the CLI) and their tests.
_terminate_tree = _procs.terminate_tree


# Starting fixed-time jobs safely (see jobspec's note of 2026-10-08).
NETWORK_PROBE_HOSTS = ("api.tastyworks.com", "github.com")
NETWORK_RECHECK_SECONDS = 30.0
NETWORK_WARN_AFTER_SECONDS = 15 * 60
FIXED_SPAWN_SPACING_SECONDS = 10.0


def dns_resolves(hosts=NETWORK_PROBE_HOSTS, resolver=socket.getaddrinfo) -> bool:
    """Whether DNS answers for any probe host. Resolution only -- no connection, no request."""
    for host in hosts:
        try:
            resolver(host, 443)
            return True
        except OSError:
            continue
    return False


# Jobs that read the local Dolt server wait for it (jobspec.needs_dolt). The keep-alive that starts it
# runs every 15 minutes off-hours, so a job held for Dolt also asks for the keep-alive at once, at most
# every DOLT_KICK_SECONDS so a server still starting up is not launched twice.
DOLT_RECHECK_SECONDS = 10.0
DOLT_KICK_SECONDS = 120.0
DOLT_PROBE_TIMEOUT_SECONDS = 2.0


def dolt_server(cfg: dict[str, Any]) -> tuple[str, int, str] | None:
    """(host, port, keep-alive job id) of the suite's Dolt server, or None when nothing should wait for
    it: no module keeps one (`config.dolt_hosts`), or `dolt-server` is held, stopped on purpose, when a
    reader fails at once as it always did rather than waiting out its catch-up window."""
    from .proc import DOLT_DAEMON

    for name, mcfg in cfgmod.dolt_hosts(cfg).items():
        if _holds.is_held(DOLT_DAEMON):
            return None
        paper = mcfg.get("paper") or {}
        return str(paper.get("dolt_host", "127.0.0.1")), int(paper.get("dolt_port", 3306)), f"{name}-dolt"
    return None


def dolt_answers(host: str, port: int) -> bool:
    """Whether the Dolt server accepts a TCP connection. A connect only, no query."""
    try:
        with socket.create_connection((host, port), timeout=DOLT_PROBE_TIMEOUT_SECONDS):
            return True
    except OSError:
        return False


class Supervisor:
    """The daemon's state machine, factored so tests can drive single passes with a fake clock."""

    def __init__(self, cfg: dict[str, Any] | None = None):
        self._cfg = cfg
        self._cfg_pinned = cfg is not None  # tests pass cfg directly; production reloads on mtime
        self._cfg_mtime: float | None = None
        self._handles: dict[str, subprocess.Popen] = {}
        self._state: dict[str, dict[str, Any]] = {}
        # For `_track_switch`. Whether a job absent from the registry is new to the table: False once
        # a registry that should exist could not be read, since then every job looks new and treating
        # them so would hide every real miss of that day. The ids the registry held when read, and
        # the time of the last pass, so a switch seen after a gap (asleep, or the supervisor down) is
        # known to be undatable.
        self._registry_known = True
        self._known_ids: set[str] = set()
        self._last_pass_at: datetime | None = None
        self._errors: dict[str, str] = {}
        self._holidays: set[str] = set()
        self._holidays_day: str | None = None
        self._started_at = datetime.now().astimezone().isoformat(timespec="seconds")
        self._loop_seq = 0
        self._last_heartbeat = 0.0
        self._net_ok: bool | None = None
        self._net_checked = 0.0
        self._net_down_since: float | None = None
        self._net_warned = False
        self._dolt_up: bool | None = None
        self._dolt_checked = 0.0
        self._dolt_kicked = 0.0
        self._last_fixed_spawn = 0.0
        self._table: tuple[Any, tuple[list[jobspec.JobSpec], dict[str, str]]] | None = None
        self._registry_body: str | None = None  # what the registry file holds, less its stamp
        self._registry_written = 0.0

    # ----------------------------------------------------------------- config / derivation
    def _table_key(self, cfg: dict[str, Any], now: datetime) -> tuple:
        """Everything a change of which must show in the job table at the next pass: the suite config,
        each enabled module's own config, and every arm record it could have. The minute stands for the
        rest: an arm's cutoff falls on a whole minute, and what is read from disk besides (a ledger that
        now holds a trade, the console's build) may show up to a minute late."""

        def stamp(path: Path) -> tuple[int, int] | None:
            try:
                st = path.stat()
            except OSError:
                return None
            return st.st_mtime_ns, st.st_size

        logins = cfgmod.broker_login_names(cfg)[1:]
        files = []
        for name in cfgmod.enabled_modules(cfg):
            files.append(stamp(_home.config_path(name)))
            files += [stamp(arm_record_path(k)) for k in (name, *(f"{name}.{login}" for login in logins))]
        return self._cfg_mtime, now.strftime("%Y-%m-%d %H:%M"), tuple(files)

    def _derive(self, cfg: dict[str, Any], now: datetime) -> tuple[list[jobspec.JobSpec], dict[str, str]]:
        """The job table, built again only when `_table_key` changed. Never kept while a job failed to
        derive (it is tried again each pass), or with a pinned config, which its owner may edit in place."""
        key = None if self._cfg_pinned else self._table_key(cfg, now)
        if key is not None and self._table is not None and self._table[0] == key:
            return self._table[1]
        # The key was read before the files it stands for, so a change in between is seen next pass.
        table = jobspec.derive_jobs(
            cfg,
            pythonw=cfgmod.pythonw_exe(),
            launcher=str(_LAUNCHER),
            now=now,
            arm_records=read_arm_records(cfg),
        )
        self._table = (key, table) if key is not None and not table[1] else None
        return table

    def _load_cfg(self) -> dict[str, Any]:
        if self._cfg_pinned:
            return self._cfg or {}
        try:
            path = cfgmod.effective_config_path()
            mtime = path.stat().st_mtime
            if self._cfg is None or mtime != self._cfg_mtime:
                self._cfg = cfgmod.load_config()
                self._cfg_mtime = mtime
                _log(f"config loaded ({path.name}, mtime {mtime})")
        except Exception as exc:
            # Keep running on the last good config — a transient config problem must not kill the
            # daemon that everything else's liveness depends on.
            _log(f"config reload failed, keeping last good: {type(exc).__name__}: {exc}")
        return self._cfg or {}

    def _holiday_set(self, now: datetime) -> set[str]:
        day = now.strftime("%Y-%m-%d")
        if day != self._holidays_day:
            self._holidays = timeutil.load_holidays()
            self._holidays_day = day
        return self._holidays

    # ----------------------------------------------------------------- state bookkeeping
    def adopt_prior_state(self) -> None:
        """Load the persisted registry. A still-alive prior child is ADOPTED (orphaned=true, still
        counted by the overlap guard) — never killed, never duplicated. Dead PIDs are cleared."""
        data = read_json(jobs_path())
        self._state = dict((data or {}).get("jobs") or {})
        # Read, with a jobs table (an empty one included). Absent or unparseable is not known.
        self._registry_known = isinstance(data, dict) and isinstance(data.get("jobs"), dict)
        self._known_ids = set(self._state)
        for jid, st in self._state.items():
            pid = st.get("running_pid")
            if pid and same_process(pid, st.get("pid_started_at")):
                st["orphaned"] = True
                _log(f"{jid}: adopted running child pid {pid} from a prior supervisor")
            elif pid:
                st["running_pid"] = None

    def _track_switch(
        self, spec: jobspec.JobSpec, st: dict[str, Any], now: datetime, continuous: bool, first: bool
    ) -> None:
        """Record when a job came on (`enabled_since`) and went off (`off_since`) on its registry row.

        A fixed-time occurrence the job was off for, from its time to the close of its catch-up, was
        never its to run, so it is not stamped missed (`jobspec._past_window`). Only a switch this
        process can date is recorded as one:
          - a job new to the table counts as coming on now, while the registry was read, on a pass
            that follows the last one closely (`continuous`) or is this process's first (`first`: a
            job a restart brings in with new code did not exist in the one before);
          - off to on counts only when the previous pass was moments ago (`continuous`). Seen after a
            gap, the switch could have happened any time in it, so `enabled_since` is left unset and
            the occurrence reads as a miss;
          - `off_since` is set only on going off from on. A job first seen off has been off as far as
            this registry knows, so it carries none and reads as off for every earlier window.
        A supervisor that was down through a window still has that window's misses reported by the
        jobs it already knew; a job new at the restart is not one of them.
        Only config switches fixed-time jobs: the jobs whose `enabled` moves with live state (an arm
        record) are resident or interval jobs, which `_past_window` never sees. A row with neither
        field reads as a miss.

        The switch is kept in its own field, `switched_on`, not read from the row's `enabled`: a failed
        derivation writes `enabled: false` (and skips this), and its recovery is not a switch. A row
        without `switched_on` takes its `enabled` once."""
        on = bool(spec.enabled)  # some specs compute it (`a and b`), which can be None or ""
        was = st.get("switched_on", st.get("enabled"))
        was_on = None if was is None else bool(was)
        new = spec.id not in self._known_ids and was_on is None
        if on:
            if (new and self._registry_known and (continuous or first)) or (was_on is False and continuous):
                st["enabled_since"] = now.isoformat()
            elif was_on is False:
                st.pop("enabled_since", None)
        elif was_on is True:
            st["off_since"] = now.isoformat()
            st.pop("enabled_since", None)
        st["switched_on"] = on

    def _job_running(self, spec: jobspec.JobSpec, st: dict[str, Any], now: datetime | None = None) -> bool:
        handle = self._handles.get(spec.id)
        if handle is not None:
            code = handle.poll()
            if code is None:
                return True
            self._record_exit(spec, st, code)
            del self._handles[spec.id]
            return False
        pid = st.get("running_pid")
        if pid and same_process(pid, st.get("pid_started_at")):
            # Adopted orphan still going. By identity, not a bare PID: a reused number would read as
            # "still running" forever and the job would silently never run again.
            return True
        if pid and self._at_window_end(spec, now):
            # ...except when it went at its window's end. A windowed resident's module loop closes
            # its own gate on the window's last minute and exits, so an adopted child gone by then
            # has done exactly what a session end looks like -- and a crash in that same minute
            # changes nothing, because the window is shutting either way. Counting it as a failure
            # (2026-09-24: flies and calendars, both adopted at a 15:00 supervisor restart) left a
            # failure scar and then respawned each into the closing minute, where the module's gate
            # had already shut: an instant exit 0, recorded as too-soon, a second failure. Take the
            # module at its word instead, the same as a handled child exiting 0 after settling.
            st["running_pid"] = None
            st["last_exit_code"] = None  # still unknowable; not dressed up as a 0
            st["last_exit_at"] = _utc_iso()
            st["module_stopped"] = True
            st["consecutive_failures"] = 0
            st["backoff_until"] = None
            _log(f"{spec.id}: adopted child gone at its window's end — taken as session complete")
            return False
        if pid:
            # Orphan finished while we weren't holding a handle: exit code unknowable. This used to
            # record nothing at all, which left `backoff_until` untouched and so gave a dead orphan
            # no throttle whatsoever -- the same respawn storm as the clean-exit path, by a second
            # route. We cannot tell a finished session from a crash here, so take the middle: count
            # it as a failure so the ladder bounds the rate, but keep restarting it. An unknown is
            # throttled and made visible, never silently stopped and never hot-looped.
            self._record_exit(spec, st, _EXIT_UNKNOWN)
        return False

    def _record_exit(self, spec: jobspec.JobSpec, st: dict[str, Any], code: int) -> None:
        st["running_pid"] = None
        st.pop("pid_started_at", None)
        st["last_exit_code"] = code
        st["last_exit_at"] = _utc_iso()
        st.pop("last_exit_class", None)  # set again below only for a job whose codes are read
        if spec.steps:
            # A pipeline's per-step results, where `status` and the console's System page read them.
            from . import pipeline

            st["steps"] = pipeline.summary(spec.id)
        st.pop("last_exit_requested", None)  # set again below only if this exit was asked for
        req = consume_restart_request(spec.id)
        if req is not None:
            self._mark_requested(spec, st, code, f"restart requested by {req.get('by') or 'unknown'}")
            st["last_restart"] = {"id": req.get("id"), "at": time.time(), "result": "restarted"}
            return
        if code == EXIT_AUTH_DEAD:
            # Refused at login: a retry cannot fix it, a person re-entering the login can. Held,
            # not backed off, so it neither churns nor counts as a failure (authhold.py).
            login = _authhold.login_of(spec.argv)
            st["consecutive_failures"] = 0
            st["backoff_until"] = None
            tail = stderr_tail(spec.id, st.get("stderr_offset"))
            _authhold.place(spec.id, login, tail, by="supervisor")
            _log(f"{spec.id}: broker login '{login}' refused (exit {code}) — held until it is re-entered")
            return
        # A WINDOWED resident exiting 0 is a statement -- "my own gate closed", or "another instance
        # holds my lock" -- not "the run finished, go again". Reading it as the latter is what
        # produced the 16:00 storm: the module's gate closes on the dot while `in_window` still says
        # 16:00 (whole minutes, inclusive), so the child exited 0, `code == 0` erased the only
        # throttle there is, and the ~1s loop respawned it 53 times in that minute -- with flies
        # doing the same beside it, and not one backoff line between them.
        #
        # Believe it only once it has SETTLED, though. A child that exits 0 the instant it starts is
        # a misconfiguration, not a session end, and taking that at its word would stop the job for
        # its whole window on the first tick. That one takes the ladder, which bounds the spawn rate
        # without ever declaring the job done.
        if code == 0 and self._resident_windowed(spec):
            if self._resident_settled(spec, st):
                st["module_stopped"] = True
                st["consecutive_failures"] = 0
                st["backoff_until"] = None
                _log(f"{spec.id}: module reports session complete (exit 0) — idle until its window reopens")
                return
            code = _EXIT_TOO_SOON

        if code != 0 and self._record_read_exit(spec, st, code):
            return
        if code == 0:
            # The attempt that worked, counting the failures before it (status shows it).
            st["attempt"] = int(st.get("consecutive_failures") or 0) + 1
            st["consecutive_failures"] = 0
            st["backoff_until"] = None
            st.pop("last_error", None)
        else:
            if jobspec.is_fixed_time(spec):
                # A fixed-time job's attempts are counted per day: yesterday's exhausted retries
                # must not leave today's first failure looking like the limit has been passed. A job
                # that runs several times a day counts per run (its stamp names the slot), so a
                # failed morning run does not use up the evening's retries.
                today = timeutil.now_et().strftime("%Y-%m-%d")
                if spec.times_et and st.get("last_fire_day"):
                    today = str(st["last_fire_day"])
                if st.get("failure_day") != today:
                    st["failure_day"] = today
                    st["consecutive_failures"] = 0
            n = int(st.get("consecutive_failures") or 0) + 1
            st["consecutive_failures"] = n
            st["attempt"] = n
            cap = spec.backoff_cap_seconds or _BACKOFF_CAP_SECONDS
            delay = min(cap, _BACKOFF_BASE_SECONDS * (2 ** (n - 1)))
            # An entry that names its own delay (external reports: `retry_delay_minutes`) waits exactly that.
            if spec.retry_delay_seconds:
                delay = spec.retry_delay_seconds
            st["backoff_until"] = time.time() + delay
            _log(f"{spec.id}: exit {code} (attempt {n}), backoff {delay}s")
            retries = spec.retries or jobspec.RETRY_ON_FAILURE.get(spec.id, 0)
            if jobspec.read_exit(spec.id, code) in (exitcodes.EXIT_USAGE, exitcodes.EXIT_DISAGREES):
                retries = 0  # a retry would say the same
            if jobspec.is_fixed_time(spec) and n <= retries:
                # Un-stamp the occurrence so it fires again once the backoff lapses -- still only
                # inside its catch-up window, which should_start keeps enforcing.
                st.pop("last_fire_day", None)
                st.pop("last_fire_month", None)
                _log(
                    f"{spec.id}: will retry ({n} of {retries}) after the backoff, inside its catch-up window"
                )
            # What the child said on the way out, where people already look: this log, the job
            # registry (`status`), and the watchdog's churn finding. A bare "exit 1" was all
            # `report-edition` left on 2026-09-30; its own stderr held the reason.
            tail = stderr_tail(spec.id, st.get("stderr_offset"))
            if tail:
                st["last_error"] = tail
                _log(f"{spec.id}: stderr (last lines):\n    " + tail.replace("\n", "\n    "))
            else:
                st.pop("last_error", None)

    def _record_read_exit(self, spec: jobspec.JobSpec, st: dict[str, Any], code: int) -> bool:
        """The exits of a job whose codes are read (`jobspec.EXIT_CODES_READ`) that are not failures:
        data lost for good, and a source that is down or has not posted yet. True when it was one and
        is settled here; every other exit, and every other job, goes on to the failure rules."""
        read = jobspec.read_exit(spec.id, code) if jobspec.is_fixed_time(spec) else None
        if read is None:
            return False
        word = exitcodes.CLASSES[read]
        st["last_exit_class"] = word
        outcome = stderr_outcome(spec.id, st.get("stderr_offset")) if code != 0 else None
        if read == exitcodes.EXIT_LOST or datagaps.names_lost(outcome):
            day = str(st.get("last_fire_day") or timeutil.now_et().strftime("%Y-%m-%d"))[:10]
            try:
                datagaps.record(spec.id, day, outcome)
            except OSError as exc:
                _log(f"{spec.id}: the gap could not be written to {datagaps.path().name}: {exc}")
        if read == exitcodes.EXIT_LOST:
            st["attempt"] = int(st.get("consecutive_failures") or 0) + 1
            st["consecutive_failures"] = 0
            st["backoff_until"] = None
            st.pop("last_error", None)
            _log(f"{spec.id}: exit {code} ({word}) -- recorded as a gap, not retried")
            return True
        if read not in (exitcodes.EXIT_SOURCE_DOWN, exitcodes.EXIT_NOT_POSTED):
            return False
        # Waiting, not failing: the count of failures is left as it is. A fixed delay, because the
        # network probe asks for other hosts and would let the job start again at once.
        tail = stderr_tail(spec.id, st.get("stderr_offset"))
        if tail:
            st["last_error"] = tail
        else:
            st.pop("last_error", None)
        wait = _BACKOFF_CAP_SECONDS
        if jobspec.may_try_again(spec, st, timeutil.now_et() + timedelta(seconds=wait)):
            st.pop("last_fire_day", None)
            st.pop("last_fire_month", None)
            st["backoff_until"] = time.time() + wait
            _log(f"{spec.id}: exit {code} ({word}) -- tried again in {wait}s, no retry used")
        else:
            # The stamp stays, so the watchdog reports it: nothing would come back to say it was missed.
            st["backoff_until"] = None
            _log(f"{spec.id}: exit {code} ({word}) -- its window closes before another try")
        return True

    # ----------------------------------------------------------------- restarts and holds
    def _mark_requested(self, spec: jobspec.JobSpec, st: dict[str, Any], code: int, why: str) -> None:
        """An exit someone asked for: not a failure, not churn, nothing to back off from -- and
        `last_exit_requested`, so a reader of the exit code (the live-loop freshness check) does
        not alarm on a kill's code."""
        st["last_exit_requested"] = True
        st["backoff_until"] = None
        st["skip_start_count"] = True
        st["module_stopped"] = False
        st.pop("last_error", None)
        _log(f"{spec.id}: {why} (exit {code}) — not a failure")

    def _child_alive(self, spec: jobspec.JobSpec, st: dict[str, Any]) -> bool:
        """Is this job's child running -- by the handle this supervisor holds, or else by the
        registry's PID AND creation time (an adopted child)?"""
        handle = self._handles.get(spec.id)
        if handle is not None:
            return handle.poll() is None
        return same_process(st.get("running_pid"), st.get("pid_started_at"))

    def _stop_child(self, spec: jobspec.JobSpec, st: dict[str, Any]) -> tuple[bool, int]:
        """End this job's child -- the TREE, since a launcher's real server is its child -- and wait
        until it is provably gone. Returns (gone, exit code). Nothing may be launched in its place
        until this says gone: that wait is what makes a restart unable to leave two running."""
        pid = st.get("running_pid")
        started = st.get("pid_started_at")
        handle = self._handles.get(spec.id)
        if pid:
            _terminate_tree(int(pid))
        if handle is not None and handle.poll() is None:
            handle.terminate()
        deadline = time.time() + _STOP_CHILD_TIMEOUT_S
        while True:
            if handle is not None:
                code = handle.poll()
                if code is not None:
                    self._handles.pop(spec.id, None)
                    return True, code
            elif not same_process(pid, started):
                return True, _EXIT_UNKNOWN
            if time.time() >= deadline:
                return False, _EXIT_UNKNOWN
            time.sleep(0.25)

    def _apply_run_request(self, spec: jobspec.JobSpec, st: dict[str, Any]) -> None:
        """Act on `request_run`: an idle, enabled interval job runs at this pass (its schedule, window
        and overlap guard still apply). A running one is left alone -- never stopped -- and the
        request is spent, since that run is already confirming what changed."""
        req = consume_run_request(spec.id)
        if req is None or spec.kind != jobspec.KIND_INTERVAL or not spec.enabled:
            return
        if self._child_alive(spec, st):
            return
        st["next_run_epoch"] = 0
        _log(f"{spec.id}: early run requested by {req.get('by') or 'unknown'}")

    def _apply_restart_request(self, spec: jobspec.JobSpec, st: dict[str, Any]) -> None:
        """Act on `run.py restart <job>`: stop the running child (confirmed gone) and let this same
        pass launch it again; a job not running is simply launched now. A child that will not exit
        is NOT replaced -- the request is dropped and the failure reported, and the overlap guard
        keeps anything new from starting beside it."""
        req = read_json(restart_request_path(spec.id))
        if not isinstance(req, dict) or not req:  # read_json answers a missing file with {}
            return
        if self._child_alive(spec, st):
            by = req.get("by") or "unknown"
            _log(f"{spec.id}: restart requested by {by} — stopping pid {st.get('running_pid')}")
            gone, code = self._stop_child(spec, st)
            if not gone:
                consume_restart_request(spec.id)
                st["last_restart"] = {
                    "id": req.get("id"),
                    "at": time.time(),
                    "result": "old process did not exit",
                }
                pid, wait = st.get("running_pid"), _STOP_CHILD_TIMEOUT_S
                _log(f"{spec.id}: pid {pid} did not exit in {wait:.0f}s — not restarted")
                return
            self._record_exit(spec, st, code)  # consumes the request and marks the exit requested
        elif self._handles.get(spec.id) is not None or st.get("running_pid"):
            # It has already exited -- a kill already in flight. That exit IS the requested one:
            # settle it here, where the request is still on file, not later as a crash.
            handle = self._handles.pop(spec.id, None)
            code = handle.poll() if handle is not None else None
            self._record_exit(spec, st, _EXIT_UNKNOWN if code is None else code)
        else:
            consume_restart_request(spec.id)
            self._mark_requested(
                spec, st, 0, f"restart requested by {req.get('by') or 'unknown'} while not running"
            )
            if jobspec.is_fixed_time(spec):
                # A daily or monthly job is not running between its times, so "restart" means: run it
                # once now (2026-10-09 -- it used to record the request, say "started", and run
                # nothing). An EXTRA run: the day is not stamped fired, so its scheduled run still
                # comes; the usual holds (network, one browser job, overlap) still apply.
                st["run_now"] = req.get("id") or True
                _log(f"{spec.id}: run-now requested by {req.get('by') or 'unknown'}")
                result = "queued to run now"
            else:
                result = "started"
            st["last_restart"] = {"id": req.get("id"), "at": time.time(), "result": result}
        if spec.kind == jobspec.KIND_INTERVAL:
            st["next_run_epoch"] = 0  # "restart" of a periodic job means: run it now

    def _apply_hold(self, spec: jobspec.JobSpec, st: dict[str, Any], hold: dict[str, Any]) -> None:
        """A held job must not run: stop its child if it has one, as a requested exit. Retried on the
        next pass if the child will not go."""
        st["held"] = hold
        if spec.kind == jobspec.KIND_RESIDENT:
            st["resident_state"] = "held"
        if not self._child_alive(spec, st):
            if st.get("running_pid"):
                self._record_exit(spec, st, _EXIT_UNKNOWN)  # gone already: settle the registry
            return
        gone, code = self._stop_child(spec, st)
        if gone:
            st["running_pid"] = None
            st.pop("pid_started_at", None)
            st["last_exit_code"] = code
            st["last_exit_at"] = _utc_iso()
            self._mark_requested(spec, st, code, f"stopped: held by {hold.get('by') or 'unknown'}")
        else:
            _log(f"{spec.id}: held, but pid {st.get('running_pid')} did not exit — retrying next pass")

    def _known_pids(self) -> set[int]:
        """PIDs this supervisor spawned or adopted this run — its own, plus every job's tracked
        `running_pid` (live handles and adopted orphans alike). Deliberately broad: a false "known"
        only means a stuck-port kill is skipped for a pass, which is safe; a false "unknown" is what
        would kill a legitimate process, which is not."""
        pids = {os.getpid()}
        for handle in self._handles.values():
            pids.add(handle.pid)
        for st in self._state.values():
            pid = st.get("running_pid")
            if pid:
                pids.add(int(pid))
        return pids

    def _reclaim_stuck_port(self, spec: jobspec.JobSpec, st: dict[str, Any]) -> None:
        """Before spawning a resident job that declares a `port`, check whether something we did not
        spawn or adopt is already squatting on it.

        This exists because the ordinary failure path had no way to recover from it: a console child
        left running by a manual/dev launch (or a supervisor that itself died uncleanly) can hold
        :5070 indefinitely while every subsequent spawn attempt fails with EADDRINUSE and the
        supervisor climbs its own backoff ladder forever — 9 hours and ~1600 failures on 2026-08-23,
        entirely invisible to `adopt_prior_state` because that PID was never in OUR registry to adopt.

        Gated on `_PORT_RECLAIM_AFTER_FAILURES` consecutive failures so this never fires on the
        normal first-attempt case, and on the PID not being one we already recognize as ours so it
        can never kill a job's own legitimate child mid-restart.
        """
        n = int(st.get("consecutive_failures") or 0)
        if n < _PORT_RECLAIM_AFTER_FAILURES:
            return
        owner = port_owner_pid(spec.port)
        if not owner or owner in self._known_pids() or not pid_alive(owner):
            return
        _log(
            f"{spec.id}: port {spec.port} held by untracked pid {owner} after {n} failed spawns — reclaiming"
        )
        _terminate_tree(owner)
        # Reset the ladder: the failures so far were the port fight, not this job's own health, and
        # charging the post-reclaim spawn attempt against that history would jump straight to a long
        # backoff on what should read as a clean recovery.
        st["consecutive_failures"] = 0
        st["backoff_until"] = None

    def _open_stderr(self, spec: jobspec.JobSpec, st: dict[str, Any]):
        """The file this child's stderr goes to: `logs/jobs/<id>.stderr.log`, appended, one header
        line per launch, its offset kept so an exit can read back just this run's output.

        A FILE, never a pipe. The supervisor would have to drain a pipe while the child runs, and a
        pipe dies with the supervisor -- a child that outlives a supervisor restart (the adopt path)
        would then fail on its next write. A file it simply keeps writing. Until 2026-10-01 this was
        the null device, so nine console restarts and a collector's exit 1 that morning left nothing
        behind: a traceback had nowhere to land. A job that sets `keep_stdout` writes its stdout here
        too, summary lines of healthy runs included; other healthy jobs write nothing.
        `rotate_if_large` bounds the files like the supervisor's own log.
        Any failure to open falls back to the null device -- losing the evidence must never stop a
        job from starting."""
        try:
            path = stderr_log_path(spec.id)
            path.parent.mkdir(parents=True, exist_ok=True)
            rotate_if_large(path, max_bytes=1_000_000, keep=2)
            fh = path.open("ab")
            fh.write(
                f"--- {datetime.now().isoformat(timespec='seconds')} start: {' '.join(spec.argv)}\n".encode()
            )
            fh.flush()
            st["stderr_offset"] = fh.tell()
            return fh
        except OSError:
            st.pop("stderr_offset", None)
            return subprocess.DEVNULL

    def _serve_daemon_requests(self, cfg: dict[str, Any]) -> None:
        """Run each queued daemon stop/start/restart (`daemonreq`) as a `--direct` child of this
        process, so it acts with the supervisor's rights: under the Windows service a daemon started
        from session 0 cannot be stopped from the desktop (2026-10-09). The child files its own result;
        this pass never waits on it. Anything but a known verb of a configured daemon is refused."""
        from . import daemonreq, proc  # lazily: proc imports this module

        try:
            requests = daemonreq.take(set(proc.daemons(cfg)))
        except Exception as exc:  # noqa: BLE001 -- a bad queue must not stop the pass
            _log(f"daemon requests: could not read the queue: {type(exc).__name__}: {exc}")
            return
        for req in requests:
            result = daemonreq.result_path(req["id"])
            argv = [
                cfgmod.pythonw_exe(),
                str(_LAUNCHER),
                req["verb"],
                req["name"],
                "--direct",
                "--result",
                str(result),
            ]
            try:
                subprocess.Popen(
                    argv,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=CREATE_NO_WINDOW,
                    start_new_session=NEW_SESSION,
                )
                _log(f"{req['name']}: {req['verb']} requested -- running it with the supervisor's rights")
            except OSError as exc:
                atomic_write_json(result, {"ok": False, "error": f"spawn failed: {exc}"})

    def _spawn(self, spec: jobspec.JobSpec, st: dict[str, Any]) -> bool:
        err = self._open_stderr(spec, st)
        try:
            handle = subprocess.Popen(
                list(spec.argv),
                cwd=spec.cwd or None,
                env=_child_env(spec),
                stdout=err if spec.keep_stdout else subprocess.DEVNULL,
                stderr=err,
                creationflags=CREATE_NO_WINDOW,
                # POSIX: its own process group, so a tree kill of this child is a kill of this child.
                start_new_session=NEW_SESSION,
            )
        except OSError as exc:
            self._record_exit(spec, st, -1)
            _log(f"{spec.id}: spawn failed: {exc}")
            return False
        finally:
            # The child holds its own inherited copy; the supervisor's is not needed past launch.
            if err is not subprocess.DEVNULL:
                err.close()
        self._handles[spec.id] = handle
        # Every job a windowless service child, so Windows would throttle it (see `never_throttle`);
        # opted out at spawn, the result kept in the job's state where `ps` and the console read it.
        child = getattr(handle, "_handle", None)  # Windows only; None would mean the supervisor itself
        st["power_throttling"] = _throttle_word(child is not None and never_throttle(int(child)))
        st["running_pid"] = handle.pid
        # The other half of the child's identity: a PID alone can be reused (see `same_process`).
        st["pid_started_at"] = _looplock.process_start_time(handle.pid)
        st["last_start"] = _utc_iso()
        st.pop("orphaned", None)
        return True

    # ----------------------------------------------------------------- one pass
    def pass_once(self, now: datetime | None = None) -> dict[str, Any]:
        cfg = self._load_cfg()
        tz = cfg.get("timezone", "America/New_York")
        now = now or timeutil.now_et(tz)
        holidays = self._holiday_set(now)
        jobs, errors = self._derive(cfg, now)
        for jid, err in errors.items():
            if self._errors.get(jid) != err:
                _log(f"{jid}: derivation failed, job disabled: {err}")
        self._errors = errors
        self._prune_retired(jobs, errors)
        self._serve_daemon_requests(cfg)

        started: list[str] = []
        held = _holds.all_holds()
        asked = pending_requests()
        browser_busy = any(
            self._job_running(spec, self._state.setdefault(spec.id, {}))
            for spec in jobs
            if jobspec.uses_browser(spec)
        )
        last, self._last_pass_at = self._last_pass_at, now
        continuous = last is not None and 0 <= (now - last).total_seconds() <= SWITCH_DATABLE_GAP_SECONDS
        for spec in jobs:
            st = self._state.setdefault(spec.id, {})
            if spec.id not in errors:
                self._track_switch(spec, st, now, continuous, first=last is None)
            elif "switched_on" not in st and "enabled" in st:
                # A failed derivation is not a switch. Keep what the job was before it failed, since
                # the `enabled: false` written below would otherwise read as that on recovery.
                st["switched_on"] = st["enabled"]
            self._known_ids.add(spec.id)
            st.update(
                {
                    "enabled": spec.enabled,
                    "enabled_reason": spec.enabled_reason,
                    "kind": spec.kind,
                    "interval_seconds": spec.interval_seconds or None,
                    "schedule": spec.describe(),
                    "step_times": [s.at_et for s in spec.steps if s.enabled] or None,
                }
            )
            # Asked-for stops and restarts first, so nothing below can launch beside a child that
            # is being replaced or that someone has stopped (`run.py stop|restart <job>`).
            if spec.id in held and _authhold.is_auth_hold(held[spec.id]):
                # `run.py restart` on a job held for a refused login: the person has re-entered it.
                if restart_request_path(spec.id).exists():
                    _holds.release(spec.id)
                    del held[spec.id]
                    _log(f"{spec.id}: auth hold released by a restart request")
            if spec.id in held:
                self._apply_hold(spec, st, held[spec.id])
                continue
            st.pop("held", None)
            if asked is None or f"restart-requested.{spec.id}.json" in asked:
                self._apply_restart_request(spec, st)
            if asked is None or f"run-requested.{spec.id}.json" in asked:
                self._apply_run_request(spec, st)
            if spec.kind == jobspec.KIND_RESIDENT:
                # What this job's liveness is judged against, recorded so a reader does not have to
                # re-derive the whole job table to find out. `heartbeat_seen` false means the module
                # publishes nothing, which is NOT silence-supervised (deliberately -- restarting on
                # "I can't tell" is the failure this whole area is recovering from) and so is a gap
                # only the watchdog can report.
                st["silence_file"] = spec.silence_file
                st["heartbeat_seen"] = bool(spec.silence_file and os.path.exists(spec.silence_file))
                if self._manage_resident(spec, st, now, holidays):
                    started.append(spec.id)
                continue
            if self._job_running(spec, st):
                continue  # overlap guard — schtasks' no-double-fire, preserved
            if st.get("backoff_until") and time.time() < float(st["backoff_until"]):
                continue
            fire, reason, patch = jobspec.should_start(spec, st, now, holidays)
            run_now = bool(st.get("run_now")) and jobspec.is_fixed_time(spec)
            if run_now and not spec.enabled:
                _log(f"{spec.id}: run-now dropped -- the job is disabled ({spec.enabled_reason})")
                st.pop("run_now", None)
                run_now = False
            if run_now and not fire:
                fire, patch = True, {}  # out of schedule: nothing stamped, the scheduled run still comes
            if fire and jobspec.is_fixed_time(spec):
                hold = self._fixed_start_hold(spec, browser_busy)
                if hold is not None:
                    # The patch is NOT applied, so the job is not stamped fired: it stays due and is
                    # asked again next pass, until it starts or its catch-up window closes.
                    st["waiting"] = hold
                    continue
            st.pop("waiting", None)
            st.update(patch)
            if spec.kind == jobspec.KIND_INTERVAL and spec.enabled:
                st["next_run"] = _epoch_iso(st.get("next_run_epoch"))
            if fire and self._spawn(spec, st):
                started.append(spec.id)
                st.pop("run_now", None)
                if jobspec.is_fixed_time(spec):
                    self._last_fixed_spawn = time.time()
                    browser_busy = browser_busy or jobspec.uses_browser(spec)

        self._loop_seq += 1
        self._write_state_file("job registry", lambda: self._write_registry(errors))
        self._write_state_file("heartbeat", lambda: self._write_heartbeat(now, len(jobs)))
        return {"started": started, "jobs": len(jobs), "errors": errors}

    def _write_state_file(self, what: str, write) -> None:
        """One of the per-pass state writes, skipped rather than fatal when Windows refuses the
        replace past its retries (2026-10-09: the heartbeat's target held open for over 2 s killed the
        daemon, the third such death in a day). A refused write is tried again on a later pass from the
        state in memory, so a skipped write loses nothing; one held for good leaves the heartbeat to
        go stale, which is what the anchor's wedged-supervisor check acts on."""
        try:
            write()
        except PermissionError as exc:
            self._state_write_skips = getattr(self, "_state_write_skips", 0) + 1
            last = getattr(self, "_state_write_logged", 0.0)
            if time.time() - last >= STATE_WRITE_LOG_SECONDS:
                self._state_write_logged = time.time()
                # Asked at once, while the holder is still likely to be there: the two skips of
                # 2026-10-09 could not be pinned on anyone afterwards.
                holders = file_holders([p for p in (exc.filename, exc.filename2) if p])
                if holders:
                    who = f"; held by {', '.join(holders)}"
                elif holders == []:
                    who = "; Restart Manager names no process, so a kernel filter (antivirus, indexer)"
                else:
                    who = ""
                _log(
                    f"{what} write skipped this pass ({self._state_write_skips} so far): another "
                    f"process held the file -- {exc}{who}"
                )

    def _fixed_start_hold(self, spec: jobspec.JobSpec, browser_busy: bool) -> str | None:
        """Why a due fixed-time job must wait this pass, or None to start it."""
        if jobspec.needs_network(spec) and not self._network_ok():
            return "network"
        if jobspec.needs_dolt(spec) and not self._dolt_ok():
            return "dolt"
        if jobspec.uses_browser(spec) and browser_busy:
            return "browser"
        if time.time() - self._last_fixed_spawn < FIXED_SPAWN_SPACING_SECONDS:
            return "spacing"
        return None

    def _network_ok(self) -> bool:
        """DNS, re-probed at most every NETWORK_RECHECK_SECONDS. Logs each change; warns once when it
        stays down past NETWORK_WARN_AFTER_SECONDS."""
        t = time.time()
        if self._net_ok is None or t - self._net_checked >= NETWORK_RECHECK_SECONDS:
            ok = dns_resolves()
            self._net_checked = t
            if ok and self._net_ok is False:
                down = int(t - (self._net_down_since or t))
                _log(f"network back after {down}s -- releasing the jobs held for it")
            if not ok and self._net_ok is not False:
                _log("network unavailable (DNS does not resolve) -- holding fixed-time jobs that need it")
                self._net_down_since = t
            if ok:
                self._net_down_since = None
                self._net_warned = False
            self._net_ok = ok
        if (
            not self._net_ok
            and not self._net_warned
            and self._net_down_since is not None
            and t - self._net_down_since >= NETWORK_WARN_AFTER_SECONDS
        ):
            self._net_warned = True
            self._warn_network(int(t - self._net_down_since))
        return bool(self._net_ok)

    def _dolt_ok(self) -> bool:
        """Whether the Dolt server answers, re-probed at most every DOLT_RECHECK_SECONDS. While it does
        not, the keep-alive job is asked to run now. True when nothing should wait (`dolt_server`)."""
        target = dolt_server(self._load_cfg())
        if target is None:
            self._dolt_up = None  # held or not kept: what was known before the hold is stale after it
            return True
        host, port, keeper = target
        t = time.time()
        if self._dolt_up is None or t - self._dolt_checked >= DOLT_RECHECK_SECONDS:
            ok = dolt_answers(host, port)
            self._dolt_checked = t
            if ok and self._dolt_up is False:
                _log("Dolt server answering -- releasing the jobs held for it")
            if not ok and self._dolt_up is not False:
                _log(f"Dolt server not answering on {host}:{port} -- holding fixed-time jobs that read it")
            self._dolt_up = ok
        if not self._dolt_up and t - self._dolt_kicked >= DOLT_KICK_SECONDS:
            st = self._state.get(keeper)
            if st is not None and not st.get("running_pid"):
                self._dolt_kicked = t
                st["next_run_epoch"] = 0
                _log(f"{keeper}: early run asked for a job held for the Dolt server")
        return bool(self._dolt_up)

    def _warn_network(self, seconds: int) -> None:
        msg = (
            f"DNS has not resolved for {seconds // 60} min; scheduled fetches are held until it does "
            "(each until its catch-up window closes)."
        )
        _log(f"WARNING: {msg}")
        try:  # best effort: the warning is about the network, so a push may well fail too
            from cherrypick.notify.notifier import Notifier

            Notifier(self._load_cfg().get("notify")).notify(
                "WARNING", "supervisor", "Network unavailable", msg
            )
        except Exception:  # noqa: BLE001
            pass

    def _manage_resident(
        self, spec: jobspec.JobSpec, st: dict[str, Any], now: datetime, holidays: set[str]
    ) -> bool:
        want, why = jobspec.resident_should_run(spec, now, holidays)
        alive = self._job_running(spec, st, now)
        if not want:
            # Outside its window the child exits on its own (the module loop is session-scoped);
            # never terminate here — a settlement or final write may still be in flight.
            st["resident_state"] = why or "idle"
            # The window is shut, so the module's "I am done" is spent: the next open starts clean.
            # Cleared here rather than on the opening edge because this branch is the only place
            # that runs for certain between two windows. The start counter resets with it, which is
            # what makes it mean "starts since this window opened" and therefore readable as churn.
            st.pop("module_stopped", None)
            st.pop("starts_in_window", None)
            st.pop("starts_window_day", None)
            return False
        # A job with NO window never takes the branch above, so without this its start counter
        # accumulated for the life of the registry: the console latched a churn WARN on 2026-08-21
        # showing 27 starts — every one of them from the previous evening's deliberate
        # rebuild/restart cycles, none from the day the alert fired. A windowless resident's
        # "window" is the calendar day; windowed jobs reset at window close as before, and this
        # extra day-boundary reset is a no-op for them (no suite window spans midnight).
        today = now.date().isoformat()
        if st.get("starts_window_day") != today:
            st.pop("starts_in_window", None)
            st["starts_window_day"] = today
        if alive:
            st["resident_state"] = "running"
            if self._resident_silent(spec, st):
                pid = st.get("running_pid")
                _log(f"{spec.id}: silent > {spec.silence_seconds}s, restarting (pid {pid})")
                handle = self._handles.pop(spec.id, None)
                # Kill the tree first: a launcher-style job (the console's run.py -> node) keeps its
                # real server alive if only the tracked PID is terminated, and the replacement then
                # cannot bind. Then reap the handle so no zombie is left behind.
                if pid:
                    _terminate_tree(pid)
                if handle is not None and handle.poll() is None:
                    handle.terminate()
                    try:
                        handle.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        handle.kill()
                self._record_exit(spec, st, -2)  # silence counts as a failure → backoff
                return False
            # A resident job never exits cleanly in normal operation, so `_record_exit(code=0)` --
            # the only other place failure/backoff bookkeeping resets -- never fires for it. Left
            # alone, a scar from hours-old failures (a crash-loop the night before, say) sits in
            # `consecutive_failures` forever: it doesn't block anything while the child stays alive,
            # but the NEXT unrelated failure computes its backoff off that stale count instead of
            # starting over, jumping straight to the 10-minute cap instead of the normal 30s.
            # Settled + alive + not silent is this job's version of a clean exit: clear the scar.
            if self._resident_settled(spec, st) and (
                st.get("consecutive_failures") or st.get("backoff_until") is not None
            ):
                st["consecutive_failures"] = 0
                st["backoff_until"] = None
                _log(f"{spec.id}: settled and healthy, failure/backoff history cleared")
            return False
        if st.get("module_stopped"):
            # The module said its session was over. Believe it for the rest of this window rather
            # than restarting it into the same gate once a second. If it said so WRONGLY it now
            # stays down until the window reopens, which is the trade this makes deliberately --
            # a loud silence over a quiet restart loop -- and `watchdog._check_resident_health`
            # is what makes the silence loud.
            st["resident_state"] = "module reports session complete"
            return False
        if st.get("backoff_until") and time.time() < float(st["backoff_until"]):
            st["resident_state"] = "backoff"
            return False
        if spec.port and spec.reclaim_stuck_port:
            self._reclaim_stuck_port(spec, st)
        ok = self._spawn(spec, st)
        st["resident_state"] = "running" if ok else "start failed"
        if ok:
            # Starts since this window opened. Deliberately NOT `consecutive_failures`, which cannot
            # serve: a clean exit resets it, and a clean exit is exactly the storm's own signature --
            # the 2026-08-17 registry showed 0 failures beside 161 spawns. This is the only number
            # that would have made either the churn or the storm legible to anything but a human
            # reading supervisor.log.
            #
            # A start that follows a REQUESTED restart is not churn: someone asked for it
            # (`restart-console`, a rebuild), and counting it is how nine deliberate console
            # restarts read as a crash-looping job on 2026-09-30.
            if not st.pop("skip_start_count", False):
                st["starts_in_window"] = int(st.get("starts_in_window") or 0) + 1
            _log(f"{spec.id}: resident child started (pid {st['running_pid']})")
        return ok

    def _prune_retired(self, jobs: list[jobspec.JobSpec], errors: dict[str, str]) -> None:
        """Drop registry rows for jobs config no longer derives.

        A retired job's row was kept forever, frozen at whatever it last did — and because it is no
        longer evaluated, it is never marked missed either. `earnings-entry` sat at `enabled: true`
        with a fire date from the day before its lifecycle cutover, which is indistinguishable from a
        scheduled job that has silently stopped firing, and cost a real diagnosis to tell apart.
        Registry rows are a picture of what the supervisor is driving; a job it is not driving does
        not belong in it.

        Two things are deliberately NOT pruned. A row whose child is still alive stays, or the
        overlap guard loses track of a process it would otherwise still reap. And a job whose
        derivation FAILED this pass stays too: that job is missing because something is broken, not
        because it was retired, and dropping its history would erase the evidence.

        A child that has EXITED since its job stopped being derived goes with its row and handle,
        though. Nothing else polls an underived job, so the exit used to wait for the job to come
        back and was read then as that day's: 2026-10-26 the meic live loop self-disarmed at 17:00
        (the arm record, and so the companion job, gone), the alert daemon exited at 17:00:01, and
        the next morning's arm reaped that exit as "session complete" and idled the daemon all day.
        """
        keep = {spec.id for spec in jobs} | set(errors)
        for jid in [j for j in self._state if j not in keep]:
            st = self._state[jid]
            handle = self._handles.get(jid)
            if handle is not None:
                if handle.poll() is None:
                    continue
                self._handles.pop(jid, None)
            elif st.get("running_pid") and same_process(st["running_pid"], st.get("pid_started_at")):
                continue
            self._state.pop(jid, None)
            _log(f"{jid}: no longer derived from config — registry row dropped")

    def _resident_settled(self, spec: jobspec.JobSpec, st: dict[str, Any]) -> bool:
        """True once a resident child has been alive long enough to be judged at all -- the
        streamer's settling grace. Silence and recovery are both decided only past this point."""
        started = _iso_epoch(st.get("last_start"))
        if started is None:
            return False
        return time.time() - started >= max(_RESIDENT_SETTLE_SECONDS, spec.silence_seconds)

    def _at_window_end(self, spec: jobspec.JobSpec, now: datetime | None) -> bool:
        """A windowed resident, in or past the last minute of its window (`in_window` counts the end
        minute as inside, whole minutes). False without a clock or a window -- the caller then keeps
        the old, conservative reading."""
        if now is None or not self._resident_windowed(spec) or spec.window_invert:
            return False
        eh, em = (int(x) for x in str(spec.window_end).split(":"))
        return (now.hour, now.minute) >= (eh, em)

    def _resident_windowed(self, spec: jobspec.JobSpec) -> bool:
        """A resident job whose clean exit could mean "my session is over".

        Both halves are load-bearing. **Resident**, because an interval job exiting 0 has genuinely
        finished a run and is gated by `next_run_epoch` — nothing about it needs believing.
        **Windowed**, because the console declares no window and no trading-day gate on purpose (a
        read surface only up during RTH cannot read the session that just ended), so "terminal for
        the window" is meaningless for it and a server exiting cleanly is never expected. Believing
        an unwindowed resident would take the suite's only read surface down and leave it down.
        """
        return spec.kind == jobspec.KIND_RESIDENT and bool(spec.window_start and spec.window_end)

    def _resident_silent(self, spec: jobspec.JobSpec, st: dict[str, Any]) -> bool:
        if not spec.silence_file or not spec.silence_seconds:
            return False
        if not self._resident_settled(spec, st):
            return False  # settling — never judge a child younger than the silence window
        try:
            age = time.time() - os.path.getmtime(spec.silence_file)
        except OSError:
            return False  # no file yet: the settle grace above covers startup
        return age > spec.silence_seconds

    # ----------------------------------------------------------------- state files
    def _write_registry(self, errors: dict[str, str]) -> None:
        body = json.dumps([errors, self._state], default=str)
        t = time.time()
        if body == self._registry_body and 0 <= t - self._registry_written < REGISTRY_REFRESH_SECONDS:
            return
        atomic_write_json(
            jobs_path(),
            {
                "schema": 1,
                "written_at": _utc_iso(),
                "supervisor_pid": os.getpid(),
                "derive_errors": errors,
                "jobs": self._state,
            },
        )
        # Only after a write that went through: a refused one is tried again next pass.
        self._registry_body, self._registry_written = body, t

    def _write_heartbeat(self, now: datetime, job_count: int, force: bool = False) -> None:
        t = time.time()
        if not force and t - self._last_heartbeat < HEARTBEAT_WRITE_SECONDS:
            return
        self._last_heartbeat = t
        atomic_write_json(
            heartbeat_path(),
            {
                "ts": _utc_iso(),
                "et": now.isoformat(),
                "pid": os.getpid(),
                "started_at": self._started_at,
                "loop_seq": self._loop_seq,
                "jobs": job_count,
                "resident_children": sum(
                    1
                    for s in self._state.values()
                    if s.get("kind") == jobspec.KIND_RESIDENT and s.get("running_pid")
                ),
                # The daemon's own memory, refreshed with every write — so a silent death leaves
                # its final reading in this file (the breadcrumbs note above _rss_mb).
                "rss_mb": _rss_mb(),
            },
        )


def _utc_iso() -> str:
    from datetime import timezone

    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _epoch_iso(epoch: float | None) -> str | None:
    if not epoch:
        return None
    from datetime import timezone

    return datetime.fromtimestamp(float(epoch), tz=timezone.utc).isoformat(timespec="seconds")


def _iso_epoch(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value).timestamp()
    except ValueError:
        return None


# Whether systemd started this process (`systemdservice`), for the start and crash messages.
_under_systemd = False


def run(cfg: dict[str, Any] | None = None, *, max_passes: int | None = None) -> dict[str, Any]:
    """Run the daemon loop until the stop file appears (or `max_passes`, for tests).

    Single-instance: refuses to start when a live supervisor holds the lock. A stale stop file left
    by a previous shutdown is cleared at startup so it can't kill a fresh daemon.
    """
    global _under_systemd
    systemd = systemdservice.Notify()  # before anything is spawned: no job may inherit its socket
    _under_systemd = bool(systemd)
    cfgmod.ensure_dirs()
    if not os.environ.get("CHERRYPICK_SUPERVISOR_NO_LOCK"):
        from .util import acquire_pid_lock, release_pid_lock

        if not acquire_pid_lock(lock_path()):
            return {"ok": False, "detail": "supervisor already running"}
    try:
        stop_path().unlink(missing_ok=True)
        sup = Supervisor(cfg)
        sup.adopt_prior_state()
        if max_passes is None:  # a real daemon, not a test's bounded run — see _arm_death_breadcrumbs
            _arm_death_breadcrumbs()
        _log(f"supervisor started (pid {os.getpid()}; power throttling {_throttle_word(never_throttle())})")
        passes = 0
        last_alive_log = time.time()
        restart = False
        previous = _take_last_exit() if max_passes is None else None
        try:
            while True:
                if stop_path().exists():
                    restart = bool((read_json(stop_path()) or {}).get("restart"))
                    _log("stop file seen — " + ("restarting" if restart else "shutting down"))
                    stop_path().unlink(missing_ok=True)
                    break
                sup.pass_once()
                passes += 1
                systemd.say("READY=1\nWATCHDOG=1")  # started; and alive, after every pass
                if passes == 1 and max_passes is None:
                    _announce_start(sup, previous)
                if time.time() - last_alive_log >= _ALIVE_LOG_SECONDS:
                    _log(f"alive (pid {os.getpid()}, loop_seq {sup._loop_seq}, rss {_rss_mb() or '?'} MB)")
                    last_alive_log = time.time()
                if max_passes is not None and passes >= max_passes:
                    break
                time.sleep(1)
        except BaseException as exc:
            # Under pythonw an escaping exception dies into the null device — this line and the
            # traceback below are the only record the death was code, not a kill. Re-raised, not
            # swallowed: the anchor's restart is the remedy, and surviving here could hot-loop a
            # fault every pass forever.
            _log(
                f"FATAL: unhandled {type(exc).__name__} escaped the loop (pid {os.getpid()}) — daemon exiting"
            )
            _log(traceback.format_exc().rstrip())
            if max_passes is None and isinstance(exc, Exception):
                _note_exit(f"crashed ({type(exc).__name__})")
                _announce_crash(exc, sup._load_cfg())
            raise
        if max_passes is None:
            _note_exit("was restarted on request" if restart else "was stopped")
        return {"ok": True, "passes": passes, **({"restart": True} if restart else {})}
    finally:
        if not os.environ.get("CHERRYPICK_SUPERVISOR_NO_LOCK"):
            release_pid_lock(lock_path())


# ---------------------------------------------------------------- start and crash announcements
# The owner asked (2026-10-09) to see every supervisor start on Discord -- after a reboot, a power
# cut, a code update -- with what matters at that moment, and every crash. One message per start,
# sent after the first pass so it can say how many jobs are scheduled; a crash at most every 15 min.
_CRASH_NOTIFY_EVERY_S = 15 * 60


def _service_kind() -> str | None:
    """The kind of service this supervisor runs as, or None for a plain background process."""
    from cherrypick.notify.notifier import _windows_session_id

    if _under_systemd:
        return "systemd service"
    return "Windows service" if _windows_session_id() == 0 else None


def last_exit_path() -> Path:
    return cfgmod.state_file("supervisor.last_exit.json")


def _note_exit(why: str) -> None:
    try:
        atomic_write_json(last_exit_path(), {"why": why, "at": _utc_iso()})
    except OSError:
        pass


def _take_last_exit() -> str | None:
    rec = read_json(last_exit_path())
    try:
        last_exit_path().unlink()
    except OSError:
        pass
    return (rec or {}).get("why") if isinstance(rec, dict) else None


def _system_uptime_s() -> float | None:
    try:
        if os.name == "nt":
            import ctypes

            k32 = ctypes.WinDLL("kernel32")
            k32.GetTickCount64.restype = ctypes.c_uint64
            return k32.GetTickCount64() / 1000.0
        with open("/proc/uptime", encoding="ascii") as fh:
            return float(fh.read().split()[0])
    except Exception:  # noqa: BLE001 -- a detail of an announcement, never a failure
        return None


def _code_version() -> str | None:
    try:
        r = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(_LAUNCHER.parents[2]),
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=CREATE_NO_WINDOW,
        )
        return r.stdout.strip() or None
    except Exception:  # noqa: BLE001
        return None


def startup_message(info: dict[str, Any]) -> tuple[str, str, str]:
    """(level, title, message) announcing a start. Pure; `info` is gathered by `_announce_start`."""
    up = info.get("uptime_s")
    after_boot = up is not None and up < 15 * 60
    how = f"as a {info['service']}" if info.get("service") else "as a background process"
    title = "Supervisor started" + (" after a reboot" if after_boot else "")
    first = [f"Running {how}"]
    if after_boot:
        first.append(f"{up / 60:.0f} min after boot")
    if info.get("previous"):
        first.append(f"previous one {info['previous']}")
    second = []
    if info.get("code"):
        second.append(f"code {info['code']}")
    second.append(f"{info.get('jobs', 0)} jobs scheduled")
    second.append("network ok" if info.get("dns_ok") else "NO NETWORK (DNS fails): jobs that need it wait")
    armed = info.get("armed") or []
    live = ("Live: HALT SET (no new live entries until cleared)" if info.get("halt") else "Live: no halt") + (
        f"; armed today: {', '.join(armed)}" if armed else "; nothing armed today"
    )
    level = "WARNING" if (not info.get("dns_ok") or info.get("halt")) else "INFO"
    sentences = [", ".join(first), ", ".join(second), live]
    return level, title, ". ".join(t[:1].upper() + t[1:] for t in sentences) + "."


def _announce_start(sup: Supervisor, previous: str | None) -> None:
    try:
        from cherrypick.notify import Notifier

        from . import liveops

        cfg = sup._load_cfg()
        today = timeutil.now_et(cfg.get("timezone", "America/New_York")).date().isoformat()
        armed = sorted(
            m
            for m, rec in (read_arm_records(cfg) or {}).items()
            if str((rec or {}).get("date")) == today or jobspec.record_stands(m.split(".")[0], rec)
        )
        info = {
            "service": _service_kind(),
            "uptime_s": _system_uptime_s(),
            "previous": previous,
            "code": _code_version(),
            "jobs": sum(1 for st in sup._state.values() if st.get("enabled")),
            "dns_ok": dns_resolves(),
            "halt": liveops.halt_flag_path().exists(),
            "armed": armed,
        }
        level, title, message = startup_message(info)
        Notifier(cfg.get("notify")).notify(level, "supervisor.started", title, message)
    except Exception as exc:  # noqa: BLE001 -- an announcement must never stop the daemon
        _log(f"start announcement failed: {type(exc).__name__}: {exc}")


def _announce_crash(exc: BaseException, cfg: dict[str, Any]) -> None:
    """CRITICAL for a crash, at most every 15 min (a crash loop is one message, not one a minute)."""
    try:
        marker = cfgmod.state_file("supervisor.crash_notified.json")
        last = (read_json(marker) or {}).get("at_epoch") or 0
        if time.time() - float(last) < _CRASH_NOTIFY_EVERY_S:
            return
        from cherrypick.notify import Notifier

        back = {
            "Windows service": "The Windows service restarts it in 30 s to 2 min.",
            "systemd service": "systemd restarts it within a minute.",
        }.get(_service_kind(), "The 2-minute check restarts it.")
        Notifier(cfg.get("notify")).notify(
            "CRITICAL",
            "supervisor.crashed",
            "Supervisor crashed",
            f"{type(exc).__name__}: {str(exc)[:200]}. {back} No jobs start until it is back; "
            "logs/supervisor.log has the traceback.",
        )
        atomic_write_json(marker, {"at_epoch": time.time()})
    except Exception:  # noqa: BLE001
        pass


# The exit code of a supervisor asked to RESTART (`supervise --restart`). Non-zero on purpose: the
# optional Windows service restarts its program only after a failure, so a clean exit would leave
# it stopped -- and restarting it needs administrator rights nobody has at 2 a.m. (2026-10-09).
RESTART_EXIT = 3


def request_stop(restart: bool = False) -> dict[str, Any]:
    """Ask a running supervisor to exit (it polls the stop file every pass). With `restart`, it
    exits with RESTART_EXIT so whatever runs it starts it again with fresh code: the service after
    its restart delay, or the anchor's next probe."""
    cfgmod.ensure_dirs()
    stop_path().write_text(
        json.dumps({"requested_at": _utc_iso(), **({"restart": True} if restart else {})}), encoding="utf-8"
    )
    word = "restart" if restart else "stop"
    return {"ok": True, "detail": f"{word} requested via {stop_path().name}"}


if __name__ == "__main__":
    result = run()
    if sys.stdout is not None:
        json.dump(result, sys.stdout, indent=2)
        print()
