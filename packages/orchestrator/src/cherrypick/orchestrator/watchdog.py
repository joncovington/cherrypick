"""cherrypick watchdog — the walk-away reliability guarantee, minimal form.

Runs on its own schedule (a Windows task, every N minutes). Each run it checks that every enabled
module's paper pipeline is registered, alive, and producing fresh data during the trading session,
and that the day's scheduled paper runs actually happened. Findings are:
  - always written to logs/watchdog.log (the floor), and
  - notified (with de-dup + re-notify throttling) on any WARN/CRITICAL and on recovery.

It performs only benign, non-trading remediation (restart the data streamer). It never places,
cancels, or closes an order, and it never touches live trading — its authority is data + alerts.
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from cherrypick.core import calendar as core_calendar
from cherrypick.core import exitcodes
from cherrypick.core import home as core_home
from cherrypick.core import streamcache as _streamcache
from cherrypick.core import streamrequests as _streamrequests

from cherrypick.notify import Notifier

from . import authhold as _authhold
from . import brokerstatus as _brokerstatus
from . import config as cfgmod
from . import eval_activity, jobspec, servicecfg, tasks, timeutil, util
from . import holds as _holds
from .util import CREATE_NO_WINDOW, NEW_SESSION, first_json, never_throttle

_WATCHDOG_LOG = cfgmod.LOGS_DIR / "watchdog.log"
_STATE_FILE = cfgmod.STATE_DIR / "watchdog_state.json"
_HEARTBEAT = cfgmod.STATE_DIR / "watchdog.last.json"

# The in-place launcher (pythonw run.py <verb>) for detached EOD subprocesses. watchdog.py lives at
# src/cherrypick/orchestrator/watchdog.py, so the repo-root run.py is three parents up from its dir.
_RUN_PY = Path(__file__).resolve().parents[3] / "run.py"
# Reserved (non-finding) state key marking the day the EOD digest/insight were fired, so they fire once.

OK, WARN, CRITICAL = "OK", "WARN", "CRITICAL"
_RANK = {OK: 0, WARN: 1, CRITICAL: 2}


@dataclass
class Finding:
    key: str
    status: str
    title: str
    message: str
    # For a finding that lists incidents (failed or missed jobs): one id per incident. It is
    # re-announced only when a new one joins, never on the clock while the list just shrinks.
    members: tuple[str, ...] = field(default=())


# --------------------------------------------------------------------------- helpers
def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


# ----------------------------------------------------------------- supervisor dual-read
# During the schtasks→supervisor transition every registration check reads BOTH ways: when a live
# supervisor is driving this box (fresh heartbeat + live PID), job presence comes from its registry;
# otherwise the legacy scheduled-task checks apply unchanged. The fallback branch is deleted with
# the transition window (P6).
def _supervisor_driving() -> bool:
    from . import supersnap  # local import: avoids a cycle at module load

    return supersnap.supervisor_alive()


# Module reason codes, said in words for a message a person reads.
_REASON_WORDS = {
    "no_fresh_quotes": "no fresh price quote to settle at",
    "no_snapshot": "no market snapshot",
    "stale_cache": "the market data is stale",
}


def _pre_cutover() -> bool:
    """A box that has never run the supervisor (no heartbeat file ever written): only there do the
    legacy scheduled tasks drive anything. On a supervisor box whose supervisor is down -- restarting,
    or not yet back after a power cut -- a missing legacy task is not news, and reporting it raised
    false "paper task missing" CRITICALs on 2026-10-08. `_check_supervisor` owns that alarm."""
    from . import supervisor

    return not supervisor.heartbeat_path().exists()


def _supervisor_job(job_id: str) -> dict[str, Any] | None:
    from . import supersnap

    return supersnap.job_state(job_id)


def _check_supervisor(cfg: dict[str, Any]) -> list[Finding]:
    """Belt-and-suspenders over the supervisor itself: the anchor task restarts a dead supervisor
    (ensure-supervisor), and this finding catches the inverse faults the anchor can't see — the
    anchor task being deleted while the supervisor still runs (nothing would restart it after the
    next crash), and a wedged/dead supervisor observed from a still-firing legacy watchdog task
    mid-transition. Skipped entirely on a box that has neither an anchor nor a heartbeat (pre-
    cutover), so the dual-read period stays alarm-free."""
    from . import supersnap, supervisor

    # The heartbeat file is the post-cutover marker: the supervisor writes it on its first pass and
    # it persists thereafter. No file → pre-cutover box → skip (and never spawn a schtasks query).
    if not supervisor.heartbeat_path().exists():
        return []
    anchor_exists = tasks.exists(supersnap.ANCHOR_TASK)
    findings: list[Finding] = []
    hb = util.read_json(supervisor.heartbeat_path())
    if supersnap.supervisor_alive(hb):
        findings.append(
            Finding(
                "supervisor.alive",
                OK,
                "Supervisor",
                f"running (heartbeat {supersnap.heartbeat_age_seconds(hb):.0f}s old)",
            )
        )
    else:
        # supervisor_alive is heartbeat-freshness AND pid-liveness, so say WHICH half failed: the
        # 2026-09-01 alert read "Heartbeat is 2s old (limit 90s). Not running." — self-contradictory
        # on its face, when what it had actually caught was the check's most interesting case, a
        # daemon dead seconds after its last heartbeat.
        age = supersnap.heartbeat_age_seconds(hb)
        pid = (hb or {}).get("pid")
        if age is None:
            what = "No supervisor heartbeat found."
        elif age > supervisor.HEARTBEAT_FRESH_SECONDS:
            what = (
                f"Heartbeat is {age:.0f}s stale (limit {supervisor.HEARTBEAT_FRESH_SECONDS}s) — "
                f"pid {pid} is wedged or long gone."
            )
        else:
            what = (
                f"Heartbeat is fresh ({age:.0f}s old) but pid {pid} is dead — the daemon just "
                "crashed or was killed. Its death breadcrumbs are in logs/supervisor.log and "
                "logs/supervisor-fault.log."
            )
        findings.append(
            Finding(
                "supervisor.alive",
                CRITICAL,
                "Supervisor is not running",
                what + " Scheduled jobs are not being fired. ensure-supervisor should restart it "
                "within ~2 min; check logs/supervisor.log.",
            )
        )
    if anchor_exists:
        findings.append(Finding("supervisor.anchor", OK, "Supervisor anchor task", "registered"))
    else:
        findings.append(
            Finding(
                "supervisor.anchor",
                CRITICAL,
                "Supervisor anchor task missing",
                f"Scheduled task '{supersnap.ANCHOR_TASK}' is not registered — nothing will restart "
                "the supervisor if it dies. Run: cherrypick install",
            )
        )
    return findings


def _check_job_registry_drift(cfg: dict[str, Any]) -> list[Finding]:
    """Jobs config DERIVES that the running supervisor has never heard of — see
    `supersnap.jobs_missing_from_registry` for why this is invisible everywhere else.

    Deliberately WARN rather than CRITICAL: nothing is broken *right now*, the missed work is
    whatever the undelivered jobs would have done, and the remedy is a human restarting the daemon
    rather than something to page about at 3am."""
    from . import supersnap

    findings: list[Finding] = []
    for job_id, reason in sorted(supersnap.jobs_failing_derivation().items()):
        findings.append(
            Finding(
                "supervisor.job_derive_failed",
                WARN,
                f"Job {job_id} could not be built from config",
                f"{reason}. It is not scheduled and will not fire; the supervisor keeps its row so "
                "the history is not erased. Fix the config or the derivation, then restart it.",
            )
        )

    missing = supersnap.jobs_missing_from_registry(cfg)
    if missing is None:
        return findings  # not answerable; `_check_supervisor` owns the dead-daemon alarm
    if not missing:
        return [*findings, Finding("supervisor.jobs_current", OK, "Supervisor job table", "matches config")]
    return [
        *findings,
        Finding(
            "supervisor.jobs_stale",
            WARN,
            "Supervisor is running a stale job table",
            f"{len(missing)} job(s) derived from config that the running supervisor has never seen: "
            f"{', '.join(missing)}. They will not run until it restarts: `run.py supervise --restart`.",
        ),
    ]


def _check_console(cfg: dict[str, Any]) -> list[Finding]:
    """The console (the suite's only read surface since 2026-08-12) is a supervisor-managed
    resident job like a module's paper loop, but with no paper-freshness backstop: a module's own
    (b) check would eventually flag a stalled resident loop by proxy (no new trade writes), while
    the console produces no other artifact whose staleness would out it.

    **That parenthetical was wrong about modules, and cost four days.** A module's freshness check
    does NOT backstop a stuck resident loop: a restart loop keeps writing (each new child records a
    loop iteration), so the paper DB reads 0 min old precisely BECAUSE the job is thrashing.
    `calendars-paper` was restarted 107 times on 2026-08-17 under an unbroken `OK / 0 min old`.
    `_check_resident_health` is the check that actually covers that, for every resident job
    including this one; what stays here is the console's job-presence and enabled state.

    Found live on 2026-08-14:
    its job sat un-running (backoff/orphaned bookkeeping) for ~21 hours with nothing surfacing it,
    because process-liveness/HTTP checks were deliberately never added here (console_settings:
    "keeps the reliability path free of network calls") and nothing else read `resident_state`.
    This reads the same registry the supervisor already keeps, same as `_check_meic`'s job-presence
    check, just for the one job kind (resident) a module-style freshness check can't backstop."""
    from . import supersnap

    settings = cfgmod.console_settings(cfg)
    if not settings["enabled"]:
        return []
    if not _supervisor_driving():
        return []  # pre-cutover box: the console job isn't derived/tracked here yet either
    st = supersnap.job_state("console")
    if st is None:
        return [
            Finding(
                "console.task",
                CRITICAL,
                "Console job missing",
                "Supervisor has no 'console' job. Check config + logs/supervisor.log.",
            )
        ]
    if not st.get("enabled", False):
        return [
            Finding(
                "console.task",
                CRITICAL,
                "Console job disabled",
                f"Supervisor job 'console' is disabled: {st.get('enabled_reason') or 'unknown'}",
            )
        ]
    state = st.get("resident_state")
    if state in ("backoff", "start failed"):
        return [
            Finding(
                "console.task",
                WARN,
                "Console is not running",
                f"Resident state '{state}' — the suite's only read surface is down. Check "
                "logs/supervisor.log and logs/console/.",
            )
        ]
    # "running" is healthy; "idle" never applies (console declares no window); an unset state means
    # the supervisor hasn't evaluated it on this box yet. None of those are worth alarming on.
    return [Finding("console.task", OK, "Console", state or "not yet evaluated")]


# Starts in one window past which a resident job is churning rather than running. Generous on
# purpose: a couple of genuine crashes in a session is bad luck, and this must fire on the shape the
# 2026-08-17 sessions had (49 and 107) rather than on noise.
_RESIDENT_CHURN_STARTS = 6


def _last_error_line(st: dict[str, Any] | None) -> str | None:
    """The last line of what a job wrote to stderr before its most recent failed exit -- for a
    traceback, the exception itself. The supervisor stores it (`last_error`, already masked); a
    finding that can quote it says why, not only that, a job is failing."""
    tail = (st or {}).get("last_error")
    if not isinstance(tail, str) or not tail.strip():
        return None
    return tail.strip().splitlines()[-1][:200]


def _check_resident_health(cfg: dict[str, Any]) -> list[Finding]:
    """Restart churn and unexpected stops across every resident job.

    The gap this closes was found the hard way. On 2026-08-17 `calendars-paper` was killed and
    restarted 107 times and the watchdog reported it `OK — supervised, 0 min old` on every single
    tick. Three reasons, all structural:

    * `_check_console`'s own docstring states the assumption — *"a module's paper loop gets an
      indirect backstop from its own freshness check (no new trade writes eventually goes stale)"*.
      **That is false for a restart loop.** The restart's own `record_iteration` write keeps the
      paper DB fresh, so freshness reads 0 min old precisely BECAUSE the job is thrashing.
    * `resident_state` reads `"running"` on every pass during a storm, so the one signal that was
      being read said nothing.
    * `consecutive_failures` cannot serve either: a clean exit resets it, and a clean exit is the
      storm's own signature (161 spawns beside 0 failures).

    So this reads `starts_in_window`, which the supervisor keeps for exactly this, plus the two
    states that are now silent by design rather than by accident: a job the module stopped early,
    and a job publishing no heartbeat (which is deliberately not silence-supervised — restarting on
    "I can't tell" is the bug that started all of this, so the diagnosis belongs here instead).
    """
    from . import supersnap

    if not _supervisor_driving():
        return []
    findings: list[Finding] = []
    for jid, st in sorted(supersnap.all_job_states().items()):
        if st.get("kind") != jobspec.KIND_RESIDENT or not st.get("enabled", False):
            continue
        starts = int(st.get("starts_in_window") or 0)
        if starts > _RESIDENT_CHURN_STARTS:
            said = _last_error_line(st)
            findings.append(
                Finding(
                    f"{jid}.churn",
                    WARN,
                    f"{jid} is restarting repeatedly",
                    f"{starts} starts since its window opened. A supervised job that keeps being "
                    "restarted is not running -- check logs/supervisor.log for the reason "
                    "(silence, or a crash) and the module's own log beside it."
                    + (f" Last error: {said}" if said else ""),
                )
            )
        # A resident that publishes no heartbeat is not silence-supervised at all. That degrade is
        # deliberate -- the alternative was killing a process nobody can judge, which is the bug
        # this area is recovering from, and refusing to derive the job would take a trading loop
        # down over telemetry. But it is not free, and this is the only place that says so.
        if st.get("silence_file") and not st.get("heartbeat_seen") and st.get("running_pid"):
            findings.append(
                Finding(
                    f"{jid}.heartbeat",
                    WARN,
                    f"{jid} publishes no heartbeat",
                    f"Nothing has been written to {cfgmod.portable_path(Path(st['silence_file']))}, so a "
                    "wedged loop here would never be caught. The module should touch it at the top of "
                    "every tick (cherrypick.core.home.heartbeat_path).",
                )
            )
        # Stopped early by its own exit. The supervisor believes a session-scoped loop that says it
        # is finished (that is what ended the 16:00 respawn storm), so if it said so WRONGLY nothing
        # brings it back until the window reopens -- and this is the only thing that would say so.
        if st.get("module_stopped") and st.get("resident_state") == "module reports session complete":
            findings.append(
                Finding(
                    f"{jid}.stopped",
                    WARN,
                    f"{jid} stopped itself mid-window",
                    "The module exited cleanly and the supervisor is honoring that until its window "
                    "reopens. Expected at the session's end; anything earlier means the loop's own "
                    "gate closed early, or another instance held its lock.",
                )
            )
    return findings


def _file_age_minutes(path: Path) -> float | None:
    try:
        if not path.exists():
            return None
        return (datetime.now().timestamp() - path.stat().st_mtime) / 60.0
    except OSError:
        return None


def _run_module(module_root: Path, argv: list[str], timeout: int = 25) -> subprocess.CompletedProcess:
    return subprocess.run(
        [cfgmod.python_exe(), *[str(a) for a in argv]],
        cwd=str(module_root),
        capture_output=True,
        text=True,
        timeout=timeout,
        creationflags=CREATE_NO_WINDOW,
    )


# How long a daemon's `--status` may take: it normally answers in 1-2 s, so the first wait is already
# generous, and the second is for a machine too busy to start a process at all.
_STATUS_TIMEOUTS_S = (15, 30)


def _read_daemon_status(root: Path, argv: list[str]) -> tuple[bool | None, dict[str, Any], str]:
    """A daemon's own `--status`: whether it runs (None: could not be read), the payload, and why it
    could not be read ("" when it was).

    Asked a second time before giving up. On 2026-12-31 one failed read, with the nightly backup loading
    the machine, warned about a recorder that was running throughout, and the warning did not say
    whether the read had timed out or failed."""
    why: list[str] = []
    for timeout in _STATUS_TIMEOUTS_S:
        try:
            r = _run_module(root, argv, timeout=timeout)
            if r.returncode == 0:
                status = first_json(r.stdout) or {}
                return bool(status.get("running")), status, ""
            err = (getattr(r, "stderr", "") or "").strip().splitlines()
            why.append(f"exit {r.returncode}" + (f" ({err[-1].strip()[:160]})" if err else ""))
        except subprocess.TimeoutExpired:
            why.append(f"no answer in {timeout} s")
        except Exception as exc:
            why.append(f"{type(exc).__name__}: {str(exc)[:160]}")
    # The message reaches the console and the phone: no home path in it.
    said = ", then ".join(why).replace(str(Path.home()), "~")
    return None, {}, f"Asked for its status twice: {said}."


def _dolt_reachable(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=3):
            return True
    except OSError:
        return False


def _streamer_identity(status: dict[str, Any]) -> str:
    """`pid=… since=…` for the off-hours finding, or "" when the status cannot say.

    Off-session the watchdog deliberately checks liveness only, and liveness was a bare boolean —
    so a producer replaced overnight and a producer that never moved wrote the identical line. The
    two are different facts about the box, and only one of them means somebody or something is
    restarting the sole market-data producer at 2am.
    """
    pid = status.get("pid")
    since = status.get("connected_since")
    bits = []
    if pid is not None:
        bits.append(f"pid={pid}")
    if since:
        bits.append(f"since={since}")
    return f" [{' '.join(bits)}]" if bits else ""


def _streamer_idle(status: dict[str, Any]) -> bool:
    """Whether a producer has nothing to stream: it reports zero subscribed symbols AND the request
    folder it reads (the caller's `streamrequests.instance`) asks for no symbol or leg. A missing
    count or an unreadable folder is "cannot tell", so not idle."""
    if status.get("subscribed_symbols") != 0:
        return False
    try:
        return not _streamrequests.union_symbols() and not _streamrequests.union_legs()
    except Exception:
        return False


def _streamer_stale_age(status: dict[str, Any]) -> float | None:
    """Seconds since the streamer last received ANY market event, or None if it can't be read.

    Prefers the numeric age the streamer computes itself; falls back to `last_event_at` so a module
    reporting only a timestamp still works.
    """
    for key in ("oldest_event_age_s", "stale_age_s"):
        value = status.get(key)
        if isinstance(value, (int, float)):
            return float(value)
    last = status.get("last_event_at")
    if isinstance(last, str):
        try:
            seen = datetime.fromisoformat(last)
            now = datetime.now(seen.tzinfo) if seen.tzinfo else datetime.now()
            return (now - seen).total_seconds()
        except ValueError:
            return None
    return None


def _streamer_underlying_stale_age(status: dict[str, Any]) -> float | None:
    """Seconds since the freshest SUBSCRIBED UNDERLYING last updated its spot, or None if unreported.

    Distinct from `_streamer_stale_age` (freshest of ANY event): option quotes tick constantly and
    mask a dead underlying-spot feed, so a streamer can look healthy on the global age while every
    underlying's spot has been frozen for hours (the 2026-07-22 stall — spot froze at 10:05 ET, option
    quotes ran to 20:00, nothing restarted). A producer that doesn't report this field degrades cleanly
    to the global-age check.
    """
    value = status.get("underlyings_stale_age_s")
    return float(value) if isinstance(value, (int, float)) else None


def _streamer_chain_fetch_errors(status: dict[str, Any]) -> dict[str, str]:
    """Symbols whose 0DTE chain fetch is currently failing (`stream_symbol_health.chain_fetch_error`
    non-null), or `{}` if unreported/healthy.

    Distinct from `_streamer_stale_age`/`_streamer_underlying_stale_age` (both freshest-of-any-symbol):
    a chain fetch retries in-process for ~2 minutes (`cherrypick.core.streamer`) before giving up and
    disabling that symbol's window — but if it does give up, every OTHER symbol can keep ticking fine
    and mask the dead one from both aggregate ages indefinitely (the 2026-07-31 XSP incident: ~40
    minutes silent, running=true and both aggregate ages fresh, because QQQ/SPX were fine). A producer
    that doesn't report this field degrades cleanly to the aggregate-age checks alone.
    """
    errors = status.get("chain_fetch_errors")
    if not isinstance(errors, dict):
        return {}
    # A requested expiration the broker does not list is a REQUEST problem, not a feed stall:
    # restarting cannot list a date, and until 2026-10-04 one such row restarted the producer --
    # and every live module's quotes with it -- on every pass. `_streamer_unlisted_requests` reports
    # them on their own.
    return {k: v for k, v in errors.items() if v != _streamcache.UNLISTED_EXPIRATION_ERROR}


def _streamer_unlisted_requests(status: dict[str, Any]) -> list[str]:
    """`SYMBOL@date` keys a module asked the producer for that the broker does not list."""
    errors = status.get("chain_fetch_errors")
    if not isinstance(errors, dict):
        return []
    return sorted(k for k, v in errors.items() if v == _streamcache.UNLISTED_EXPIRATION_ERROR)


def _streamer_stale_chains(status: dict[str, Any]) -> dict[str, str]:
    """Base windows whose loaded 0DTE chain is dated before the ET session date
    (`stale_chains` from the producer's status), or `{}` if unreported/healthy.

    The 2026-09-10 incident: the nightly DXLink drop reconnected in-process at 23:58 ET, the chain
    fetch reloaded the already-expired 9th, and the process survived the night -- so the 09:00 ET
    pass found it running, every aggregate age fresh (the SPX index ticked, a 1DTE extra window
    ticked), no chain fetch error and no dead underlying, and left it alone. The flies module
    refused all 4,662 entries as `no_0dte_expiration`. A chain for the wrong session is a stall the
    aggregates cannot see, the same shape as a dead chain fetch. A producer that doesn't report
    this field degrades cleanly."""
    stale = status.get("stale_chains")
    return stale if isinstance(stale, dict) else {}


def _streamer_dead_underlyings(status: dict[str, Any]) -> dict[str, float]:
    """Union underlyings whose spot has been individually stale past the producer's dead limit
    during regular hours (`stream_trades` age per symbol), or `{}` if unreported/healthy.

    Distinct from `_streamer_underlying_stale_age`, which deliberately takes the FRESHEST
    underlying so one quiet name can't false-trip — the choice that let TQQQ's dead trade
    subscription hide behind a live SPX for four sessions (2026-08-17..21) while pmcc read
    `no_long_chain` and overview's breadth legs froze. The producer self-heals a stale
    subscription at 10 minutes (cherrypick.core.streamer); this field only names a symbol the
    self-heal has already failed to revive (15 min), so a restart is the right medicine by the
    time the watchdog sees it. A producer that doesn't report this field degrades cleanly."""
    dead = status.get("dead_underlyings")
    return dead if isinstance(dead, dict) else {}


def _streamer_stale_detail(
    global_age: float | None,
    underlying_age: float | None,
    limit: int,
    chain_errors: dict[str, str] | None = None,
    dead_underlyings: dict[str, float] | None = None,
    stale_chains: dict[str, str] | None = None,
) -> str:
    """Name whichever feed(s) are stale, so the alert distinguishes a whole-stream silence from an
    underlying-spot-only stall, a single symbol's dead chain fetch, a single symbol's dead spot
    subscription, or a chain dated before the session (all different causes)."""
    parts = []
    if stale_chains:
        named = ", ".join(f"{sym} chain dated {exp}" for sym, exp in stale_chains.items())
        parts.append(f"serving yesterday's expiration: {named}")
    if global_age is not None and global_age > limit:
        parts.append(f"no events for {global_age:.0f}s")
    if underlying_age is not None and underlying_age > limit:
        parts.append(f"underlying spot frozen for {underlying_age:.0f}s")
    if chain_errors:
        named = ", ".join(f"{sym}: {err}" for sym, err in chain_errors.items())
        parts.append(f"chain fetch failing for {named}")
    if dead_underlyings:
        named = ", ".join(f"{sym} {age:.0f}s" for sym, age in dead_underlyings.items())
        parts.append(f"dead spot subscription for {named}")
    return " and ".join(parts) or f"stale (limit {limit}s)"


def _streamer_connection_age(status: dict[str, Any]) -> float | None:
    """Seconds since the current connection was established, so a just-restarted streamer isn't
    judged stale before it has resubscribed."""
    started = status.get("connected_since")
    if not isinstance(started, str):
        return None
    try:
        since = datetime.fromisoformat(started)
    except ValueError:
        return None
    now = datetime.now(since.tzinfo) if since.tzinfo else datetime.now()
    return (now - since).total_seconds()


def _stop_streamer(module_root: Path, streamer: dict[str, Any]) -> bool:
    """Ask a stalled streamer to exit before relaunching.

    Without this the restart is a no-op: the daemon is single-instance guarded, so the new process
    would see the old PID alive and refuse to start, leaving the stall in place.

    timeout=30: the streamer's own `stop()` polls for its graceful exit up to its
    `_STOP_WAIT_S` (20s) before falling back to a hard kill, so a subprocess timeout shorter than
    that reports "stop failed" on a daemon that was behaving exactly as designed. Measured
    2026-09-04: the prior 15s timeout produced repeated spurious "recycle failed" warnings across
    ~10 minutes while the daemon's own graceful wait was still in progress.
    """
    stop_argv = streamer.get("stop_argv")
    if not stop_argv:
        status_argv = streamer.get("status_argv") or []
        stop_argv = [*status_argv[:1], "--stop"] if status_argv else None
    if not stop_argv:
        return False
    try:
        _run_module(module_root, stop_argv, timeout=30)
        return True
    except Exception:
        return False


def _start_streamer(module_root: Path, start_argv: list[str]) -> bool:
    """Launch the streamer detached (benign, no-window). Safe: streamer refuses to double-start."""
    try:
        exe = cfgmod.pythonw_exe()
        flags = 0
        if os.name == "nt":
            flags = 0x00000008 | 0x08000000 | 0x00000200  # DETACHED | NO_WINDOW | NEW_GROUP
        proc = subprocess.Popen(
            [exe, *[str(a) for a in start_argv]],
            cwd=str(module_root),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
            close_fds=True,
            start_new_session=NEW_SESSION,  # POSIX: out of the caller's process group
        )
        # A long-lived daemon started outside the supervisor's _spawn: opted out the same way.
        child = getattr(proc, "_handle", None)
        if child is not None:
            never_throttle(int(child))
        return True
    except Exception:
        return False


def _start_and_stamp(
    label: str, root: Path, spec: dict[str, Any], *, producer: bool = False, stopped: bool = True
) -> bool:
    """Start a daemon that is down or was just stopped, and stamp the launch.

    The stamp is what the recycle checks compare against and where the console reads a daemon's start
    time, so every start writes one: without it a daemon brought back after a reboot still carried the
    previous launch's time and config. What is stamped is read BEFORE the start, so an edit made while
    the process comes up still counts as a change since launch. A start that failed leaves the old
    stamp alone, and a stamp that cannot be made never stops the start. `stopped=False` says the stop
    before it failed: the start is still tried, but the old process may hold the lock, so it is not
    stamped as new.
    """
    digest = source = subs = None
    try:
        digest, source = servicecfg.effective_config(spec, root)
        subs = servicecfg.subscription_snapshot() if producer else None
    except Exception:
        pass
    started = _start_streamer(root, spec["start_argv"])
    if started and stopped:
        servicecfg.write_stamp(label, digest, source, subs)
    return started


def _streamer_auth_finding(label: str, h: dict[str, Any]) -> Finding:
    """A streamer held for a refused login: name the login and the two commands that bring it back.

    OK, like any hold: the one CRITICAL notice went out when the hold was placed (authhold.place),
    and a WARN here would re-push every `renotify_minutes`. `doctor` reads it as FAIL."""
    login = h.get("login") or _authhold.login_of_streamer(label)
    return Finding(
        label,
        OK,
        "Streamer held: broker login refused",
        f"Login '{login}' was refused (invalid_grant). Run `{_authhold.repair_command(login)}`, "
        f"then `cherrypick restart {label}`.",
    )


def _streamer_auth_dead(label: str, status: dict[str, Any]) -> Finding | None:
    """Hold a stopped streamer whose last copy exited on a refused login, instead of restarting it."""
    if status.get("running") or not status.get("auth_dead"):
        return None
    login = _authhold.login_of_streamer(label)
    _authhold.place(label, login, "invalid_grant", by="watchdog")
    return _streamer_auth_finding(label, _holds.is_held(label) or {"login": login})


# --------------------------------------------------------------------------- checks
def _check_streamer_health(label: str, root: Path, spec: dict[str, Any]) -> list[Finding]:
    """Liveness + silence-based restart for a market-data streamer.

    The caller session-gates (a streamer is only expected to have fresh events during market hours) and
    supplies the finding `label` (the standalone producer's, `streamer`; MEIC's own streamer, which
    once came through here too, was removed on 2026-10-18). Restart on SILENCE, not
    just death — a live socket that has gone quiet still reports running=true. The 2026-07-20 stall: the
    streamer reconnected, then received nothing for 8 minutes while reporting running=true and its own
    stale_warning=false (that flag only trips at 600s). Nothing restarted it; MEIC degraded to REST and
    the flies module refused every iteration on stale quotes. This is the load-bearing bit of the
    walk-away guarantee, so it lives in one place both producers share (a copy would drift).

    A HELD streamer (`run.py stop streamer`) is left alone: restarting what someone stopped on
    purpose undid every stop, and alarming on it fired for a shutdown nobody needed told about.
    """
    held = _holds.is_held(label)
    if _authhold.is_auth_hold(held):
        return [_streamer_auth_finding(label, held)]
    if held:
        return [Finding(label, OK, "Streamer", f"stopped on purpose: {_holds.describe(label, held)}")]
    findings: list[Finding] = []
    running, status, unread = _read_daemon_status(root, spec["status_argv"])
    dead = _streamer_auth_dead(label, status)
    if dead is not None:
        return [dead]

    stale_age = _streamer_stale_age(status)
    underlying_age = _streamer_underlying_stale_age(status)
    chain_errors = _streamer_chain_fetch_errors(status)
    dead_underlyings = _streamer_dead_underlyings(status)
    stale_chains = _streamer_stale_chains(status)
    limit = spec.get("stale_restart_seconds", 240)
    # A stall is the whole stream going quiet, OR the underlying-spot feed dying while option quotes
    # keep the global age fresh (2026-07-22), OR a single symbol's chain fetch exhausting its in-process
    # retries while every other symbol stays fresh (2026-07-31), OR one symbol's spot subscription
    # dying mid-flight while others keep every aggregate fresh (2026-08-17, TQQQ) — judge on
    # whichever signal fires.
    # A producer with nothing to stream has nothing to be silent about: it subscribed no symbol and
    # no module asks it for one, so its event age is only the age of its last event ever (an idle
    # login's instance, 2026-11-12, restarted every five minutes on that). It still reads as stalled
    # on every other signal, and one that subscribed nothing while something is asked for is judged
    # as before.
    stale_candidates = (
        [] if _streamer_idle(status) else [a for a in (stale_age, underlying_age) if a is not None]
    )
    worst_stale = max(stale_candidates) if stale_candidates else None
    # ...OR a base window serving a chain dated before the session (2026-09-10) while every one of
    # the above stays healthy.
    is_stalled = (
        (worst_stale is not None and worst_stale > limit)
        or bool(chain_errors)
        or bool(dead_underlyings)
        or bool(stale_chains)
    )
    detail = _streamer_stale_detail(
        stale_age, underlying_age, limit, chain_errors, dead_underlyings, stale_chains
    )
    connection_age = _streamer_connection_age(status)
    # Don't count a connection that has not had time to populate yet — a restart takes a few seconds to
    # resubscribe, and without this the next tick would see stale data and restart again, forever.
    settling = connection_age is not None and connection_age < limit
    if running and is_stalled and not settling and spec.get("auto_restart"):
        stopped = _stop_streamer(root, spec)
        started = _start_and_stamp(label, root, spec, producer=True, stopped=stopped)
        findings.append(
            Finding(
                label,
                WARN,
                "Streamer stalled — restarted" if started else "Streamer stalled — restart failed",
                f"Connected but {detail} (limit {limit}s). "
                + ("Restart issued." if started else "Could not relaunch; quotes stay stale."),
            )
        )
    elif running and is_stalled:
        findings.append(
            Finding(
                label,
                WARN,
                "Streamer stalled",
                f"Connected but {detail} (auto_restart off).",
            )
        )
    elif running is False and spec.get("auto_restart"):
        started = _start_and_stamp(label, root, spec, producer=True)
        findings.append(
            Finding(
                label,
                WARN,
                "Streamer was down — restarted" if started else "Streamer down — restart failed",
                "Auto-restart issued."
                if started
                else "Could not launch streamer; paper GEX/quotes degrade to REST.",
            )
        )
    elif running is False:
        findings.append(
            Finding(
                label,
                WARN,
                "Streamer down",
                "Streamer not running during market hours (auto_restart off).",
            )
        )
    elif running is None:
        findings.append(
            Finding(
                label,
                WARN,
                "Streamer status unknown",
                f"{unread} Not restarted: it may be running. The next check asks again.",
            )
        )
    else:
        findings.append(_recycle_streamer_if_stale(label, root, spec, settling))
    churn = _streamer_churn_finding(label, status)
    if churn is not None:
        findings.append(churn)
    failing = _streamer_failing_finding(label, status, spec)
    if failing is not None:
        findings.append(failing)
    unlisted = _streamer_unlisted_requests(status)
    if unlisted:
        findings.append(
            Finding(
                f"{label}.unlisted_expirations",
                WARN,
                "Streamer asked for unlisted expirations",
                f"{', '.join(unlisted)}: a module requested a date the broker does not list. Not a "
                "stall (a restart cannot list it); the requesting module's expiration plan is wrong.",
            )
        )
    return findings


# How much forward earnings calendar the scanner needs to keep finding candidates. Below this it
# is running out, not out — the distinction that makes the warning actionable rather than a
# post-mortem.
_EARNINGS_CALENDAR_MIN_DAYS = 7


def _earnings_calendar_drop(raw: dict[str, Any]) -> str | None:
    """Why the calendar is suspect when a pull deleted most of the announcements ahead of today and
    they have not come back. `scripts/refresh_dolt_data.py` decides that and keeps the record until
    they recover; this only reports it. None when there is no record."""
    drop = raw.get("earnings_calendar_drop")
    if not isinstance(drop, dict):
        return None
    return (
        f"The pull on {drop.get('pulled_on')} cut the announcements dated after {drop.get('after')} from "
        f"{drop.get('before_pull')} to {drop.get('after_pull')}, and they have not come back: upstream's "
        "calendar update deleted future dates. The pull itself worked, so rerunning it will not "
        "restore them; compare the earnings clone's last two earnings_calendar commits."
    )


def _check_earnings_calendar(cfg: dict[str, Any]) -> list[Finding]:
    """Warn while the earnings announcement calendar is RUNNING OUT, not after it has.

    The failure this exists for (2026-08-25): the module had not paper traded for eleven sessions
    and nothing anywhere said so. Dolt was up, its tables were full, the loop ticked and the config
    was enabled — but the local clone was 55 commits behind, so the calendar ended on 2026-08-14 and
    the scanner had nothing to scan. It is invisible by nature: "no candidates today" and "a quiet
    earnings week" are the same observation, and this module produces no ledger row either way.

    Reads the state file `scripts/refresh_dolt_data.py` writes, never Dolt itself — the reliability
    path is stdlib and files only, and adding a MySQL driver to it would put a network client on the
    one path that must never have one.
    """
    if not cfgmod.dolt_read(cfg):
        return []
    raw = _read_json_file(cfgmod.state_file("dolt_data.json"))
    if raw is None:
        return [
            Finding(
                "earnings.calendar",
                WARN,
                "Earnings calendar coverage unknown",
                "No state/dolt_data.json — the morning-data pipeline's earnings-dolt-pull step has never "
                "completed, so "
                "nothing is refreshing the announcement calendar the scanner reads.",
            )
        ]
    max_date = raw.get("earnings_calendar_max_date")
    if not isinstance(max_date, str):
        return [
            Finding(
                "earnings.calendar",
                WARN,
                "Earnings calendar unreadable",
                "The last pull could not read earnings_calendar; a calendar nothing can query is "
                "as useless to the scanner as an empty one."
                + (f" Error: {raw['earnings_calendar_error']}." if raw.get("earnings_calendar_error") else "")
                + " If it reads fine now, `python scripts/refresh_dolt_data.py --recheck` clears this "
                "without waiting for the next pull.",
            )
        ]
    try:
        remaining = (datetime.fromisoformat(max_date).date() - timeutil.now_et().date()).days
    except ValueError:
        return []
    drop = _earnings_calendar_drop(raw)
    if remaining < _EARNINGS_CALENDAR_MIN_DAYS:
        return [
            Finding(
                "earnings.calendar",
                WARN,
                "Earnings calendar running out",
                f"The announcement calendar reaches only {max_date} ({remaining} day(s) ahead). "
                "Past it the scanner finds nothing and the module stops trading SILENTLY — no "
                "error, no ledger row. "
                + (drop or "Run scripts/refresh_dolt_data.py or check the earnings-dolt-pull step."),
            )
        ]
    if drop:
        return [
            Finding(
                "earnings.calendar",
                WARN,
                "Earnings calendar lost future announcements",
                f"The calendar still reaches {max_date}, but the scanner has fewer earnings to "
                f"look at. {drop}",
            )
        ]
    return [
        Finding(
            "earnings.calendar",
            OK,
            "Earnings calendar",
            f"covers to {max_date} ({remaining} days ahead).",
        )
    ]


def _read_json_file(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _streamer_window_strike_count(cfg: dict[str, Any]) -> int:
    """The producer's base ATM window width: its own config, then the suite config's `streamer`
    block, then the engine's default (`streamrequests.configured_strike_count`)."""
    return _streamrequests.configured_strike_count(cfg)


def _streamer_subscription_budget(cfg: dict[str, Any]) -> int:
    """The ceiling the registry estimate is held to, resolved where a module's own request is judged
    (`streamrequests.configured_budget`): the producer's own config, then the suite config's
    `streamer` block, then the default."""
    return _streamrequests.configured_budget(cfg)


def _check_subscription_budget(cfg: dict[str, Any]) -> list[Finding]:
    """Main's budget finding (`streamer.budget`, as always), then one per producer instance
    (`streamer.<login>.budget`) over that instance's own requests: each login has its own allowance,
    so each is held to the ceiling on its own, never to a sum."""
    findings = _check_one_budget(cfg, "streamer.budget")
    for name in cfgmod.streamer_instances(cfg):
        with _streamrequests.instance(name):
            findings += _check_one_budget(cfg, f"streamer.{name}.budget")
    return findings


def _check_one_budget(cfg: dict[str, Any], key: str) -> list[Finding]:
    """Warn when the DECLARED registry would cost a producer more than the suite's ceiling.

    The 2026-08-24 outage was discovered at an open, in production: a module had declared something
    expensive and nothing said so until the producer was already crash-looping and every trading
    module was starving. `cherrypick.core.streamer`'s pacing removed that failure mode; this exists
    so the next expensive declaration announces itself when it is DECLARED.

    Estimated from the same registry union the producer subscribes from, so the two cannot disagree
    about what was asked for — and reported with the single most expensive symbol named, because a
    total alone does not say which declaration to look at (that morning's book was dominated by one
    symbol's widened window). Report-only: what to shed is a measurement decision, not the
    watchdog's to make.
    """
    budget = _streamer_subscription_budget(cfg)
    try:
        status = _streamrequests.budget_status(
            default_strike_count=_streamer_window_strike_count(cfg), budget=budget
        )
    except Exception:  # noqa: BLE001 — a registry read must never fail the tick
        return []
    if not status["over"]:
        return [
            Finding(
                key,
                OK,
                "Subscription budget",
                f"~{status['total']:,} of {status['budget']:,} across {status['windows']} window(s).",
            )
        ]
    worst = status["worst"] or {}
    return [
        Finding(
            key,
            WARN,
            "Declared subscriptions over budget",
            f"The registry would cost ~{status['total']:,} subscriptions against a budget of "
            f"{status['budget']:,} ({status['windows']} windows). Largest: {worst.get('symbol')} at "
            f"~{worst.get('subscriptions', 0):,} over {worst.get('windows')} window(s) at "
            f"{worst.get('strike_count')} strikes/side"
            + (" (widened by a module hint)" if worst.get("hinted") else "")
            + ". A producer restart would subscribe this; shed before it does.",
        )
    ]


# A producer reconnecting more than this often is churning rather than recovering. A healthy day is
# 0-2 reconnects; 2026-08-24's rate-limit spiral ran ~60/hour for a whole morning while every branch
# above reported the streamer as running and, between kills, streaming.
_RECONNECT_CHURN_PER_HOUR = 6.0
_RECONNECT_CHURN_MIN_DELTA = 3


def _streamer_churn_state_path() -> Path:
    return cfgmod.state_file("streamer-reconnects.json")


# Consecutive failed connections before a producer that cannot connect is announced: about a minute
# of the 2-4-8-16-32 s backoff. One failed call is not an outage.
_RECONNECT_ALERT_FAILURES = 5


def _streamer_failing_finding(label: str, status: dict[str, Any], spec: dict[str, Any]) -> Finding | None:
    """WARN once a producer's run of failed connections reaches `reconnect_alert_failures`.

    The churn check above counts reconnects of a producer that does connect; one that never connects
    (2026-12-23: the broker served an error page, then refused every login) wrote nothing it could
    count. The producer records each failed attempt on its status row, carried across restarts, and
    this reads it. The one notice for a streamer outage: its class says whether the broker is
    serving an error page. None when the producer keeps no such record."""
    count = status.get("consecutive_failures")
    if not isinstance(count, (int, float)):
        return None
    limit = int(spec.get("reconnect_alert_failures", _RECONNECT_ALERT_FAILURES))
    key = f"{label}.reconnects"
    if count < limit:
        return Finding(key, OK, "Streamer connections", f"{int(count)} failed in a row (alert at {limit}).")
    why = (
        "the broker is answering with an error page (an outage); it keeps retrying"
        if status.get("last_error_class") == "outage"
        else f"last error: {(status.get('last_error') or 'unknown')[:160]}"
    )
    return Finding(
        key,
        WARN,
        "Streamer cannot connect",
        f"{int(count)} failed connections in a row since {status.get('failing_since') or 'unknown'}; "
        f"{why}. Quotes are not arriving.",
    )


def _streamer_churn_finding(label: str, status: dict[str, Any]) -> Finding | None:
    """WARN when a producer is RECONNECTING repeatedly — the state no other check can see.

    Every branch above judges one instant: is it running, is its data fresh. A producer in a
    reconnect loop passes all of them between kills, which is exactly how 2026-08-24 went
    unreported — 79 reconnects in a morning, and the only symptoms that surfaced were two trading
    modules complaining about stale quotes, a diagnosis one level removed from the cause. This is
    the same lesson `starts_in_window` already encodes for resident jobs: **a process that keeps
    coming back looks healthy at every instant and is not.**

    Report-only, deliberately. Churn means the producer is ALREADY restarting itself, so a restart
    is not a remedy — it is another instance of the problem (the suite's own rule that ambiguity is
    reported, never remediated, and that restart is the most expensive remedy there is).
    """
    count = status.get("reconnect_count")
    if not isinstance(count, (int, float)):
        return None
    now = datetime.now(timezone.utc).timestamp()
    state = util.read_json(_streamer_churn_state_path())
    prev = state.get(label) or {}
    finding = None
    prev_count, prev_at = prev.get("count"), prev.get("at")
    if isinstance(prev_count, (int, float)) and isinstance(prev_at, (int, float)):
        delta = count - prev_count
        hours = max((now - prev_at) / 3600.0, 1e-6)
        rate = delta / hours
        # A counter that went DOWN means the daemon restarted and reset it — not churn, and not a
        # comparable baseline, so it only re-baselines.
        if delta >= _RECONNECT_CHURN_MIN_DELTA and rate >= _RECONNECT_CHURN_PER_HOUR:
            finding = Finding(
                f"{label}.churn",
                WARN,
                "Streamer reconnect churn",
                f"{int(delta)} reconnect(s) in {(now - prev_at) / 60:.0f} min "
                f"(~{rate:.0f}/hour, total {int(count)}). It is restarting itself, so quotes are "
                "arriving in bursts even while it reports running; check the streamer log for the "
                "reason before restarting anything.",
            )
    try:
        state[label] = {"count": count, "at": now}
        _streamer_churn_state_path().write_text(json.dumps(state), encoding="utf-8")
    except OSError:
        pass  # telemetry about telemetry: never fail the tick over it
    return finding


# The live loops that take no new entry on the last trading day of a quarter (2026-09-30), by how
# each is armed: flies and bwb by a per-day arm record, meic by its own `enable_live_trading` flag.
QUARTER_END_ARMED_BY_RECORD = ("flies", "bwb")
QUARTER_END_ARMED_BY_FLAG = ("meic",)


def _check_quarter_end_live(cfg: dict[str, Any], now: datetime) -> list[Finding]:
    """A live loop armed on a quarter-end session: WARN, which reaches Discord through the notify
    channels (renotified per `renotify_minutes` while it holds). The loops refuse every new entry
    that day on their own; this tells whoever armed one that the day will place nothing new. Read
    off files only -- the arm records and the module's own config -- never by importing a module."""
    from cherrypick.core import calendar as _cal
    from cherrypick.core import live as _live

    from . import liveops

    today = now.date()
    if not _cal.is_quarterly_expiry(today):
        return []
    warning = _live.quarter_end_warning(today.isoformat()) or ""
    armed = [m for m in live_armed_modules(now) if m in QUARTER_END_ARMED_BY_RECORD]
    for name, mcfg in cfgmod.enabled_modules(cfg).items():
        if (
            name in QUARTER_END_ARMED_BY_FLAG
            and liveops._live_enabled(name, cfgmod.module_root(mcfg, name))[0]
        ):
            armed.append(name)
    return [
        Finding(
            f"{name}.live_quarter_end",
            WARN,
            f"{name.upper() if len(name) <= 4 else name.capitalize()} LIVE armed on a quarter-end session",
            warning,
        )
        for name in armed
    ]


def live_armed_modules(now: datetime | None = None) -> list[str]:
    """The live accounts (`<module>`, or `<module>.<login>` for a further one) whose arm record is
    valid right now (dated today in ET, or a standing arm, before its disarm time plus grace) -- the same
    test the supervisor uses to enable a `<module>-live` job, read off the
    `<module>-live-arm.json` files the modules' human-confirmed arm commands write."""
    now = now or timeutil.now_et()
    armed = []
    for path in sorted(cfgmod.STATE_DIR.glob("*-live-arm.json")):
        rec = util.read_json(path, default=None)
        name = path.name[: -len("-live-arm.json")]
        module = name.partition(".")[0]
        if isinstance(rec, dict) and jobspec.arm_record_valid(rec, {}, now, module=module)[0]:
            armed.append(name)
    return armed


# A live tick takes seconds (the ladder's lock gives one three minutes); one still running this long
# past the cutoff under a standing arm is stuck, and the backstop halts as it does for a per-day arm.
STANDING_STUCK_TICK_MINUTES = 5


def _running_minutes(started: Any, now: datetime) -> float:
    """Minutes since a job run started (`job_run_info`'s `last_run_time`), or infinity when unknown, so
    a run whose start cannot be read counts as stuck rather than fine."""
    try:
        then = datetime.fromisoformat(str(started))
    except ValueError:
        return float("inf")
    if then.tzinfo is None:
        then = then.astimezone()
    return (now.astimezone(then.tzinfo) - then).total_seconds() / 60


def _arm_stands(name: str, login: str | None, record: Any) -> bool:
    """Whether this live account's arm outlives its day. A further account's (`login`) is judged as the
    main one's is: by its module and its own record's stamp."""
    return jobspec.record_stands(name, record)


def _login_has_no_live_job(cfg: dict[str, Any], name: str, login: str) -> bool:
    """Whether a further account of an enabled module has stopped running for good: it is off with nothing
    held or working, or its entry or login is gone, and no tick of it is in flight. The tick is asked
    about before the ledger is, so a buy it was placing is in the ledger by the time that is read. A
    module config that cannot be read answers False: a half-saved file must not disarm anyone."""
    from . import supersnap

    if (supersnap.job_run_info(f"{name}-live.{login}") or {}).get("still_running"):
        return False
    doc = cfgmod.read_module_doc(name)
    return isinstance(doc, dict) and login not in cfgmod.live_accounts(cfg, name, doc)


def _standing_arms_of_disabled_modules(cfg: dict[str, Any]) -> list[Finding]:
    """A standing arm (`jobspec.record_stands`) that no live job is left to read: its module is switched
    off in the suite config, or it is a further account's (`<module>.<login>`) and that account is off and
    flat or no longer listed (`_login_has_no_live_job`; one that is off and still holds keeps its job, and
    its own tick ends the arm). No
    tick sees the gate go off, so the watchdog ends the arm here, and switching the module or the account
    back on needs a fresh YES. The records are found by file, so an account no config names any more is
    seen too. Journaled under the account's own key as the arm command's own disarm is (`core.live`'s arm
    journal), with actor `watchdog`."""
    from cherrypick.core import live as _live
    from cherrypick.core.auth import accountnames as _names

    enabled = cfgmod.enabled_modules(cfg)
    findings: list[Finding] = []
    for path in sorted(cfgmod.STATE_DIR.glob("*-live-arm.json")):
        key = path.name[: -len("-live-arm.json")]
        name, _, login = key.partition(".")
        rec = util.read_json(path, default=None)
        if not jobspec.record_stands(name, rec) or _names.is_paper_key(key):
            continue
        module_off = name not in enabled
        if not module_off and not (login and _login_has_no_live_job(cfg, name, login)):
            continue
        label = f"{name.capitalize()} ({login})" if login else name.capitalize()
        what = "module" if module_off else "account"
        try:
            path.unlink()
        except OSError:
            findings.append(
                Finding(
                    f"{key}.live_disarm",
                    CRITICAL,
                    f"{label} standing arm left while the {what} is off",
                    f"The {what} is switched off but its standing arm record could not be removed; "
                    f"delete {path.name} by hand.",
                )
            )
            continue
        _live.record_event(
            key, "disarm", record_date=rec.get("date"), actor="watchdog", reason=f"{what}_disabled"
        )
        if module_off:
            why = "The module, or a capability it needs, is off in the suite config"
            after = (
                "While it is off nothing manages what it holds, and a resting order stays at the broker "
                "until its session ends: check both."
            )
        else:
            why = "The account is off with nothing held or resting, or is no longer listed"
            after = (
                "If it was taken off the list while it held shares, nothing manages them: check the broker."
            )
        findings.append(
            Finding(
                f"{key}.live_disarm",
                OK,
                f"{label} standing arm ended ({what} switched off)",
                f"{why}, so its standing arm from {rec.get('date')} was removed. Switching it back on "
                f"needs a fresh arm. {after}",
            )
        )
    return findings


def _recycle_streamer_if_stale(label: str, root: Path, spec: dict[str, Any], settling: bool) -> Finding:
    """A streamer that is up and streaming, but on config — or a subscription set — from before the
    last edit.

    Two ways to be stale, same file-versus-process gap (see servicecfg): the config file moved under a
    process that read it once at launch, or a module's stream request now names an underlying this
    process never subscribed (underlyings bind once, when the streamer is built; legs do not — those
    are re-read every poll and need no restart).

    Reached only from the healthy branch, so the stall path always wins: a streamer that is silent is
    restarted for silence, and its config gets stamped by that restart anyway. `settling` is honoured
    for the same reason it exists on the stall path — a streamer restarted seconds ago has not had
    time to resubscribe, and recycling it again would be the start of a loop.

    The producer is stamped under its finding label (`streamer`).
    """
    healthy = Finding(label, OK, "Streamer", "running")
    if settling:
        return healthy
    try:
        state = servicecfg.staleness(spec, root, label, check_subscriptions=True)
    except Exception:  # never fail the tick over a stale check
        return healthy

    subs = state.get("subscriptions")
    if state["adopt"]:
        servicecfg.write_stamp(label, state["hash"], state["source"], subs)
        return healthy
    if not state["stale"]:
        return healthy

    # A WINDOW-ONLY growth waits while live trading is armed (2026-09-25). A recycle is a ~20s gap in
    # the one quote cache every loop reads, and a live tick in the gap refuses on stale data. A wider
    # window is a nicety that can wait for the disarm; a new SYMBOL is blindness and still recycles.
    # The stamp is left alone, so the recycle happens on the first check after the arm lapses.
    short = state.get("shortfall") or {}
    if state.get("kind") == "subscriptions" and not short.get("symbols"):
        armed = live_armed_modules()
        if armed:
            return Finding(
                label,
                OK,
                "Streamer",
                f"running · holding a window-only recycle while {', '.join(armed)} live is armed "
                f"({servicecfg.describe_shortfall(short)})",
            )

    if state.get("kind") == "subscriptions":
        why = state["reason"]
        headline = "subscriptions"
    else:
        why = f"config changed since launch ({state.get('source') or 'streamer config'})"
        headline = "config"
    if not spec.get("auto_restart"):
        return Finding(
            label,
            WARN,
            f"Streamer running stale {headline}",
            f"Streamer {why}; auto_restart is off, so restart it by hand.",
        )
    stopped = _stop_streamer(root, spec)
    started = _start_streamer(root, spec["start_argv"]) if stopped else False
    if started:
        servicecfg.write_stamp(label, state["hash"], state["source"], subs)
        return Finding(
            label,
            WARN,
            f"Streamer recycled onto new {headline}",
            f"Streamer {why}; stopped and restarted so it picks them up.",
        )
    return Finding(
        label,
        WARN,
        f"Streamer stale {headline} — recycle failed",
        f"Streamer {why} but the {'restart' if stopped else 'stop'} failed; "
        "it is still producing on the old one.",
    )


def _check_producer(cfg: dict[str, Any], in_session: bool, extended_hours: bool = False) -> list[Finding]:
    """Watchdog the standalone market-data streamer (the suite's sole producer) when it is configured as
    a top-level `streamer` block.

    Dormant unless that block exists and is enabled. It is the only producer the watchdog knows: the
    module-owned streamer MEIC kept as a rollback path was removed on 2026-10-18. Session-gated +
    silence restart via `_check_streamer_health`.

    Off-session it still emits one informational OK finding (liveness only — `--status` reads files and
    the PID, never the broker) so the log and dashboard always say what the producer is doing; without
    it, "overall OK" on a weekend is indistinguishable from the streamer never being checked at all.
    Never WARN and never restart off-session: there is nothing to stream, staleness is meaningless, and
    the first in-session tick (from NEAR_OPEN, 9:15 ET) auto-starts it before the bell.

    The one exception is `streamer.overnight_symbols`: in `extended_hours` (`timeutil.in_extended_hours`)
    a producer configured with them is kept up for those symbols' quotes (`_check_streamer_overnight`).
    """
    findings: list[Finding] = []
    for label, spec in cfgmod.streamer_specs(cfg).items():
        # Each instance's checks read its own request folder (the growth recycle, the stamp).
        with _streamrequests.instance(spec.get("instance")):
            findings += _check_one_producer(label, spec, in_session, extended_hours)
    return findings


def _overnight_symbols(spec: dict[str, Any]) -> list[str]:
    raw = spec.get("overnight_symbols") or []
    if not isinstance(raw, list):
        return []
    return [str(s).strip().upper() for s in raw if str(s).strip()]


def _check_streamer_overnight(
    label: str, root: Path, spec: dict[str, Any], symbols: list[str]
) -> list[Finding]:
    """Keep the producer up outside the session for `overnight_symbols`' quotes.

    An ETF's bid/ask follow its overnight venue from Sunday 20:00 ET to Friday 20:00 ET, and a
    position held overnight is marked against them, but the session gate left a dead producer down
    until 09:15: on 2026-12-08 the machine rebooted at 01:44 ET and nothing restarted it. So here a
    down producer is started, and a running one is restarted only when EVERY watched symbol's quote
    has gone silent past `overnight_stale_seconds` (default 900). None of the session's signals
    apply: the index and the option chains are quiet overnight by design, and judging them would
    restart all night. A watched symbol with no quote row is one no module requests, which a restart
    cannot fix, so it is named and nothing is restarted. Holds and the settling window are honored
    as in session.
    """
    held = _holds.is_held(label)
    if _authhold.is_auth_hold(held):
        return [_streamer_auth_finding(label, held)]
    if held:
        return [Finding(label, OK, "Streamer", f"stopped on purpose: {_holds.describe(label, held)}")]
    title = "Streamer" if label == "streamer" else f"Streamer ({label})"
    watched = ", ".join(symbols)
    running, status, unread = _read_daemon_status(root, spec["status_argv"])
    if running is None:
        return [
            Finding(label, WARN, f"{title}: status unreadable overnight", f"{unread} Watching {watched}.")
        ]
    dead = _streamer_auth_dead(label, status)
    if dead is not None:
        return [dead]
    if not running:
        if not spec.get("auto_restart"):
            return [
                Finding(label, WARN, f"{title} down overnight", f"auto_restart off; {watched} quotes stale.")
            ]
        if _start_and_stamp(label, root, spec, producer=True):
            return [
                Finding(
                    label, WARN, f"{title} was down overnight — started", f"Kept up for {watched} quotes."
                )
            ]
        return [
            Finding(label, WARN, f"{title} down overnight — start failed", f"{watched} quotes stay stale.")
        ]
    ages = status.get("underlying_quote_ages_s")
    ages = ages if isinstance(ages, dict) else {}
    seen = {s: float(ages[s]) for s in symbols if isinstance(ages.get(s), (int, float))}
    missing = [s for s in symbols if s not in seen]
    if not seen:
        return [
            Finding(
                label,
                WARN,
                f"{title}: overnight symbols not streamed",
                f"No quote for {', '.join(missing)}: no module requests it, so a restart cannot help.",
            )
        ]
    freshest_sym = min(seen, key=seen.get)
    freshest = seen[freshest_sym]
    limit = int(spec.get("overnight_stale_seconds", 900))
    connection_age = _streamer_connection_age(status)
    settling = connection_age is not None and connection_age < int(spec.get("stale_restart_seconds", 240))
    note = f" (no quote for {', '.join(missing)})" if missing else ""
    if freshest > limit and not settling:
        detail = f"Freshest watched quote {freshest_sym} is {freshest:.0f}s old (limit {limit}s){note}."
        if not spec.get("auto_restart"):
            return [Finding(label, WARN, f"{title} silent overnight (auto_restart off)", detail)]
        stopped = _stop_streamer(root, spec)
        started = _start_and_stamp(label, root, spec, producer=True, stopped=stopped)
        outcome = "restarted" if started else "restart failed"
        return [Finding(label, WARN, f"{title} silent overnight — {outcome}", detail)]
    return [
        Finding(
            label,
            WARN if missing else OK,
            title,
            f"running overnight; {freshest_sym} quote {freshest:.0f}s old{note}{_streamer_identity(status)}",
        )
    ]


def _check_one_producer(
    label: str, spec: dict[str, Any], in_session: bool, extended_hours: bool = False
) -> list[Finding]:
    """One producer's check (`_check_producer`), its findings under its own label: `streamer` for
    main, `streamer.<login>` for an instance."""
    root = cfgmod.module_root(spec, "streamer")
    if not root.exists():
        msg = f"not found at {cfgmod.portable_path(root)}"
        if not in_session:
            return [Finding(label, OK, label, f"off-hours; checkout {msg}")]
        return [Finding(label, WARN, f"{label} checkout missing", msg)]
    overnight = _overnight_symbols(spec)
    if not in_session and extended_hours and overnight:
        return _check_streamer_overnight(label, root, spec, overnight)
    if not in_session:
        running, status, unread = _read_daemon_status(root, spec["status_argv"])
        if running is None:
            msg = f"off-hours; status unreadable — will be checked at the next in-session tick. {unread}"
        elif running:
            # WHICH producer, not merely that one exists. The boolean alone cannot see a process
            # swap: on 2026-09-02 this line read "running" at 06:32 and again at 06:42 UTC with a
            # different process in between, started at 06:37:34 by something still unidentified —
            # and that restart's reconnect snapshot poisoned curve's regime basis for the session.
            # `--status` already returns both fields; carrying them makes the swap self-evident in
            # the log rather than something to reconstruct afterwards.
            msg = f"running (off-hours; staleness not checked){_streamer_identity(status)}"
        else:
            start = timeutil.parse_hhmm(spec.get("session_start"), timeutil.NEAR_OPEN)
            msg = f"not running (off-hours; auto-start at the first in-session tick, {start:%H:%M} ET)"
        return [Finding(label, OK, "Streamer" if label == "streamer" else f"Streamer ({label})", msg)]
    return _check_streamer_health(label, root, spec)


def _check_meic(name: str, mcfg: dict[str, Any], in_session: bool) -> list[Finding]:
    """Health checks for a `self_healing` module (one that registers its own recurring task).

    Alert text is built from the module NAME rather than hardcoded to MEIC. It was hardcoded, which
    was harmless while MEIC was the only self_healing module and actively misleading once a second
    one existed — a missing flies task raised a CRITICAL titled for MEIC, pointing the operator at
    the wrong module entirely. Same fault as the SLA heartbeat naming, different function.
    """
    findings: list[Finding] = []
    paper = mcfg.get("paper", {})
    label = name.upper() if len(name) <= 4 else name.capitalize()

    # (a) the paper loop has a driver. Supervisor-driven boxes check the job registry (the file the
    # supervisor maintains); pre-cutover boxes fall back to the scheduled task — dual-read until the
    # transition window closes.
    task_name = paper.get("task_name")
    if _supervisor_driving():
        st = _supervisor_job(f"{name}-paper")
        if st is None:
            findings.append(
                Finding(
                    f"{name}.task",
                    CRITICAL,
                    f"{label} paper job missing",
                    f"Supervisor has no '{name}-paper' job. Check config + logs/supervisor.log.",
                )
            )
        elif not st.get("enabled", False):
            findings.append(
                Finding(
                    f"{name}.task",
                    CRITICAL,
                    f"{label} paper job disabled",
                    f"Supervisor job '{name}-paper' is disabled: {st.get('enabled_reason') or 'unknown'}",
                )
            )
        else:
            findings.append(Finding(f"{name}.task", OK, f"{label} paper job", "supervised"))
    elif not _pre_cutover():
        pass  # supervisor box, supervisor down: `_check_supervisor` says so, once
    elif task_name and not tasks.exists(task_name):
        findings.append(
            Finding(
                f"{name}.task",
                CRITICAL,
                f"{label} paper task missing",
                f"Scheduled task '{task_name}' is not registered. Run: cherrypick install",
            )
        )
    else:
        findings.append(Finding(f"{name}.task", OK, f"{label} paper task", "registered"))

    # (b) freshness during the session. The log lives in the shared logs home
    # (~/.cherrypick/logs/<name>/), NOT the module checkout -- config declares it
    # checkout-relative for historical reasons, so resolve the basename against
    # module_logs_dir exactly like the dashboard does. Resolving against `root`
    # silently misses (the old bug: _file_age_minutes returns None for a missing
    # file, so half the freshness signal was dead with no error).
    if in_session:
        log_rel = paper.get("log")
        # Three candidate signals, freshest wins. The DB mtime and the log are both conditional
        # writes — in WAL mode the main DB file's mtime only moves on a checkpoint, and a log line
        # is a side effect of having something to say — so a healthy-but-idle loop (calendars, most
        # weeks: no positions, nothing to mark, nothing to log) looked dead through both and this
        # check flapped WARN for most of 2026-08-21's session. The heartbeat is the one file a
        # resident loop writes UNCONDITIONALLY every tick (cherrypick.core.home.heartbeat_path — the
        # same lesson the supervisor learned from calendars' 107 restarts on 2026-08-17); a module
        # that doesn't write one degrades cleanly to the two conditional signals.
        ages = [
            a
            for a in (
                _file_age_minutes(cfgmod.paper_db_path(mcfg, name)) if paper.get("paper_db") else None,
                _file_age_minutes(cfgmod.module_logs_dir(name) / Path(log_rel).name) if log_rel else None,
                _file_age_minutes(core_home.heartbeat_path(name)),
            )
            if a is not None
        ]
        fresh_limit = paper.get("freshness_minutes", 20)
        if not ages:
            findings.append(
                Finding(
                    f"{name}.fresh",
                    WARN,
                    f"{label} paper has no output yet",
                    "No paper DB or log file found during market hours.",
                )
            )
        elif min(ages) > fresh_limit:
            message = f"No paper write in {min(ages):.0f} min (limit {fresh_limit}). Is the task running?"
            # A loop that exits nonzero every tick is not "not running": say what it last exited with
            # and, when the supervisor kept it, why (a config refusal at start looked like a silent
            # loop until someone ran the module by hand, 2026-11-27).
            job = _supervisor_job(f"{name}-paper") if _supervisor_driving() else None
            if job is not None and _tick_failed(job):
                message = (
                    f"No paper write in {min(ages):.0f} min (limit {fresh_limit}). "
                    f"The loop's last recorded exit was {job.get('last_exit_code')}"
                )
                said = _last_error_line(job)
                message += f": {said}" if said else "; logs/jobs has its stderr."
            findings.append(Finding(f"{name}.fresh", WARN, f"{label} paper data is stale", message))
        else:
            findings.append(Finding(f"{name}.fresh", OK, f"{label} paper fresh", f"{min(ages):.0f} min old"))
    else:
        findings.append(Finding(f"{name}.fresh", OK, f"{label} paper", "off-hours (freshness not checked)"))
    return findings


def _check_earnings(name: str, mcfg: dict[str, Any], now_et: datetime, is_trading: bool) -> list[Finding]:
    findings: list[Finding] = []
    paper = mcfg.get("paper", {})

    # (a) entry/exit have a driver (supervisor job registry, or the scheduled tasks pre-cutover).
    #
    # Only for the two-daily-jobs shape. A self-healing earnings module runs ONE continuous job
    # (`<name>-paper`, checked by the generic module coverage) whose loop does entry and exit from
    # its own clock — so looking up `earnings-entry` there would raise a CRITICAL for a job that is
    # correctly absent, every tick. entry_task_name/exit_task_name are kept in config for deleting
    # the pre-cutover scheduled tasks by name, so their presence is not the discriminator; the kind
    # is.
    if paper.get("kind") == "cherrypick_scheduled":
        findings.extend(_check_scheduled_entry_exit_jobs(name, paper))

    # (b) Dolt reachability (only meaningful on trading days)
    findings.extend(_check_earnings_dolt(name, paper, is_trading))
    # (c) entry SLA — unchanged by the cutover: the loop writes the same heartbeat files.
    findings.extend(_check_earnings_entry_sla(name, mcfg, paper, now_et, is_trading))
    return findings


def _check_scheduled_entry_exit_jobs(name: str, paper: dict[str, Any]) -> list[Finding]:
    findings: list[Finding] = []
    for tkey, label in (("entry_task_name", "entry"), ("exit_task_name", "exit")):
        tn = paper.get(tkey)
        if not tn:
            continue
        if _supervisor_driving():
            st = _supervisor_job(f"{name}-{label}")
            if st is None or not st.get("enabled", False):
                why = "missing" if st is None else f"disabled: {st.get('enabled_reason') or 'unknown'}"
                findings.append(
                    Finding(
                        f"{name}.task.{label}",
                        CRITICAL,
                        f"Earnings {label} job {why.split(':')[0]}",
                        f"Supervisor job '{name}-{label}' is {why}. Check config + logs/supervisor.log.",
                    )
                )
            else:
                findings.append(Finding(f"{name}.task.{label}", OK, f"Earnings {label} job", "supervised"))
        elif not _pre_cutover():
            pass  # supervisor box, supervisor down: `_check_supervisor` says so, once
        elif not tasks.exists(tn):
            findings.append(
                Finding(
                    f"{name}.task.{label}",
                    CRITICAL,
                    f"Earnings {label} task missing",
                    f"Scheduled task '{tn}' is not registered. Run: cherrypick install",
                )
            )
        else:
            findings.append(Finding(f"{name}.task.{label}", OK, f"Earnings {label} task", "registered"))
    return findings


def _check_earnings_dolt(name: str, paper: dict[str, Any], is_trading: bool) -> list[Finding]:
    findings: list[Finding] = []
    if paper.get("requires_dolt") and is_trading:
        if _dolt_reachable(paper.get("dolt_host", "127.0.0.1"), paper.get("dolt_port", 3306)):
            findings.append(Finding(f"{name}.dolt", OK, "Dolt server", "reachable"))
        else:
            findings.append(
                Finding(
                    f"{name}.dolt",
                    WARN,
                    "Dolt server unreachable",
                    "EarningsAgent paper entry self-starts Dolt, but a persistent outage will block entries.",
                )
            )

    return findings


def _check_earnings_entry_sla(
    name: str, mcfg: dict[str, Any], paper: dict[str, Any], now_et: datetime, is_trading: bool
) -> list[Finding]:
    """After entry_time+grace on a trading day, the entry run must have happened.

    Unchanged by the lifecycle cutover: the loop writes the same heartbeat files the scheduled verb
    used to, so the file and its shape are the contract rather than who writes it.

    The grace matters: the scan starts AT entry_time and may run for many minutes, and the
    heartbeat is only written when it returns — so a comparison against entry_time alone raised
    CRITICAL for a run that was simply still in progress (the same false-alarm class
    _check_settlement's grace fixed).
    """
    findings: list[Finding] = []
    if is_trading and paper.get("entry_time"):
        try:
            eh, em = [int(x) for x in paper["entry_time"].split(":")]
            grace = int(paper.get("entry_sla_grace_minutes", 35))
            deadline = now_et.replace(hour=eh, minute=em, second=0, microsecond=0) + timedelta(minutes=grace)
            grace_passed = now_et >= deadline
        except Exception:
            grace_passed = False
        if grace_passed:
            # Heartbeat path and alert wording both derive from the module name. They were hardcoded
            # to Earnings, which was invisible while Earnings was the only scheduled module and
            # actively misleading once a second one existed: another module's missed run would raise
            # a CRITICAL reading "Earnings paper entry did not run".
            entry_state, _ = cfgmod.sla_state_files(name, mcfg)
            hb = _read_heartbeat(entry_state)
            today = now_et.strftime("%Y-%m-%d")
            label = f"{name.capitalize()} paper entry"
            log_hint = paper.get("log") or f"{name}_paper.log"
            if hb.get("date") != today:
                findings.append(
                    Finding(
                        f"{name}.entry_sla",
                        CRITICAL,
                        f"{label} did not run",
                        f"No successful entry heartbeat for {today} after {paper['entry_time']} ET.",
                    )
                )
            elif not hb.get("ok", False):
                findings.append(
                    Finding(
                        f"{name}.entry_sla",
                        WARN,
                        f"{label} reported an error",
                        f"Last entry: {hb.get('error') or f'see logs/{log_hint}'}",
                    )
                )
            else:
                findings.append(Finding(f"{name}.entry_sla", OK, label, "ran today"))
    return findings


_read_heartbeat = util.read_json  # one implementation of the best-effort JSON read


# --------------------------------------------------------------------------- drawdown (drift) alert
def _drawdown_finding(key: str, label: str, net: float, floor: float, crit_mult: float) -> Finding | None:
    """WARN when net P&L breaches `floor`; CRITICAL when it breaches floor*crit_mult. None if healthy."""
    if net <= floor * crit_mult:
        status = CRITICAL
    elif net <= floor:
        status = WARN
    else:
        return None
    return Finding(
        key,
        status,
        f"{label} paper drawdown",
        f"Net paper P&L {net:+.2f} at/below alert floor {floor:+.2f} "
        f"(critical below {floor * crit_mult:+.2f}).",
    )


def _check_drawdown(cfg: dict[str, Any]) -> list[Finding]:
    """Report-driven drawdown alert. Opt-in via cfg['watchdog']['drawdown']; file-only, never trades."""
    dd = cfg.get("watchdog", {}).get("drawdown") or {}
    if not dd:
        return []
    from . import report  # local import: report is read-only and only needed when the alert is on

    try:
        rep = report.run(cfg)
    except Exception:
        return []  # a report hiccup must never break the reliability path

    findings: list[Finding] = []
    crit_mult = dd.get("critical_multiplier", 2)

    suite = rep.get("suite", {})
    if dd.get("suite_floor") is not None and suite.get("trades"):
        f = _drawdown_finding(
            "drawdown.suite", "Suite", suite.get("net_pnl", 0.0), dd["suite_floor"], crit_mult
        )
        if f:
            findings.append(f)

    for name, floor in (dd.get("module_floors") or {}).items():
        m = rep.get("modules", {}).get(name, {})
        if floor is not None and m.get("ok") and m.get("trades"):
            f = _drawdown_finding(f"drawdown.{name}", name, m.get("net_pnl", 0.0), floor, crit_mult)
            if f:
                findings.append(f)
    return findings


# --------------------------------------------------------------------------- state + notify
def _load_state() -> dict[str, Any]:
    return _read_heartbeat(_STATE_FILE) or {}


def _save_state(state: dict[str, Any]) -> None:
    cfgmod.ensure_dirs()
    _STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def _check_eval_activity(
    name: str, mcfg: dict[str, Any], now_et: datetime, in_session: bool, settings: dict[str, Any]
) -> list[Finding]:
    """Is the loop actually EVALUATING candidates (not just writing a file), and is it deciding sensibly?

    Freshness only proves the loop ran; this proves it did meaningful work. Rejecting every candidate is
    HEALTHY (a legit gate — e.g. MEIC on regime_gex_negative), so this WARNs only on: stopped evaluating
    mid-session, iterating-but-evaluating-nothing, evals dominated by errors, or 0 entries for a reason
    that isn't a known gate. Session-gated and schema-keyed — returns nothing for a module with no reader
    (earnings, event-driven). Reads the paper DB read-only; off the notify path's stdlib-only floor."""
    if not in_session:
        return []
    act = eval_activity.for_module(mcfg, name, now_et.date().isoformat(), settings["window_minutes"])
    if act is None:
        return []
    label = name.upper() if len(name) <= 4 else name.capitalize()
    status, detail = eval_activity.assess(
        act,
        window_min=settings["window_minutes"],
        eval_stale_min=settings["stale_minutes"],
        error_frac_warn=settings["error_fraction"],
    )
    finding = WARN if status == eval_activity.WARN else OK
    return [Finding(f"{name}.eval_activity", finding, f"{label} eval activity", detail)]


# The trade-notify job runs every 30s in session (less often off it) and the watchdog tick runs it
# again, and every pass that gets the lock either writes its state or, when nothing changed, touches
# the file's mtime (2026-10-12: it no longer rewrites an unchanged file). A state file this old means
# passes are failing before the save, not that the market was quiet.
_TRADE_NOTIFY_STALE_MIN = 30


def _check_trade_notify(cfg: dict[str, Any]) -> list[Finding]:
    """Is the trade notifier recording what it sends?

    Its failures are invisible by construction: this tick calls it inside a bare except, and the
    job's own output goes nowhere. On 2026-09-24 pmcc's and bwb's formatters raised on a renamed
    column from 09:31 ET, the state was never saved, and every flies event of the day went out ~95
    times -- 7,726 notifications for 553 events -- with no finding anywhere. Two shapes, both read
    from the notifier's own state file: a module whose pass raised (`last_error`, set by
    `trade_notifier._process_isolated` and cleared by its next clean pass), and a whole run failing
    before it saves (the file stops moving). Silent when no module asks for trade notifications."""
    from . import trade_notifier

    wanted = any(
        (m.get("paper") or {}).get("notify_trades") or (m.get("live") or {}).get("notify_trades")
        for m in cfgmod.enabled_modules(cfg).values()
    )
    path = trade_notifier._STATE
    if not wanted or not path.exists():
        return []  # nothing asked for, or never activated (the first pass seeds rather than sends)

    findings: list[Finding] = []
    age_min = (datetime.now(timezone.utc).timestamp() - path.stat().st_mtime) / 60
    if age_min > _TRADE_NOTIFY_STALE_MIN:
        findings.append(
            Finding(
                "trade_notify.saved",
                WARN,
                "Trade notifications are not being recorded",
                f"The notifier last saved its state {age_min:.0f} min ago (it runs every 30s). Every "
                "pass that fails before saving re-sends everything it sent since, so expect repeats. "
                "Run `python run.py notify-trades` to see the error.",
            )
        )
    else:
        findings.append(Finding("trade_notify.saved", OK, "Trade notifications", "recording"))

    state = util.read_json(path)
    failing = {
        name: st["last_error"]
        for name, st in (state.items() if isinstance(state, dict) else [])
        if isinstance(st, dict) and isinstance(st.get("last_error"), dict)
    }
    if failing:
        detail = "; ".join(
            f"{name}: {e.get('error')} (since {e.get('at')})" for name, e in sorted(failing.items())
        )
        findings.append(
            Finding(
                "trade_notify.errors",
                WARN,
                f"Trade notifications failing for {', '.join(sorted(failing))}",
                f"{detail}. Those modules' events are not being sent; the others are unaffected.",
            )
        )
    else:
        findings.append(Finding("trade_notify.errors", OK, "Trade notifier modules", "no errors"))
    return findings


# How long after the close a session's recordings are judged: the recorder's last samples have landed.
_COVERAGE_AFTER_CLOSE = timedelta(minutes=15)
_COVERAGE_SERVICE = "gex-recorder"


def _coverage_state_path() -> Path:
    return cfgmod.state_file("recording_coverage.json")


def _last_judgeable_session(now_et: datetime) -> str:
    """The latest trading session whose close passed `_COVERAGE_AFTER_CLOSE` ago (ET)."""
    from cherrypick.core import calendar as _calendar

    day = now_et.date()
    while True:
        if _calendar.is_trading_day(day):
            hh, mm = (int(x) for x in _calendar.session_close_hhmm(day).split(":"))
            close = datetime(day.year, day.month, day.day, hh, mm, tzinfo=now_et.tzinfo)
            if now_et >= close + _COVERAGE_AFTER_CLOSE:
                return day.isoformat()
        day -= timedelta(days=1)


# The symbols scripts/fetch_profile_bars.py records (its SYMBOLS); a test pins the two together.
PROFILE_BARS_SYMBOLS = ("SPX", "SPY", "NDX", "QQQ", "/ES", "/NQ")
# Judged this long after the job's time, so its two retries have had their chance.
_PROFILE_BARS_GRACE = timedelta(hours=3)
# Minutes a symbol may lack from a full regular session before it counts as incomplete.
_PROFILE_BARS_SLACK_MIN = 3


def _profile_bars_db() -> Path:
    return core_home.data_dir("market-files") / "profile_bars.db"


def _profile_bars_session(now_et: datetime, at_hhmm: str) -> tuple[str, str] | None:
    """(session, its close hh:mm): the latest trading day whose recorder run is `_PROFILE_BARS_GRACE`
    past, or None if none is within the last fortnight."""
    from cherrypick.core import calendar as _calendar

    hh, mm = (int(x) for x in at_hhmm.split(":"))
    day = now_et.date()
    for _ in range(15):
        if _calendar.is_trading_day(day):
            due = datetime(day.year, day.month, day.day, hh, mm, tzinfo=now_et.tzinfo) + _PROFILE_BARS_GRACE
            if now_et >= due:
                return day.isoformat(), _calendar.session_close_hhmm(day)
        day -= timedelta(days=1)
    return None


def _check_profile_bars(cfg: dict[str, Any], now_et: datetime) -> list[Finding]:
    """Did the `profile-bars` job keep the last session's minutes for every symbol? (2026-11-14.)

    The broker hands back only its newest 8,000 one-minute bars -- about six days of a future -- so a
    run that fails quietly for a week loses those days for good, and the Profile tab would only show
    them as missing columns. The job's own exit says whether ONE run worked; this says whether the
    STORE holds the session, whichever run wrote it. Each symbol short of a full regular session (less
    `_PROFILE_BARS_SLACK_MIN`) is a `members` entry, so a session's gaps notify once and the next
    complete session posts the all-clear. A plain read of the store; nothing is run."""
    tc = cfgmod.technicals_settings(cfg)
    if not (tc.get("switch") and tc.get("profile_bars")):
        return []
    judged = _profile_bars_session(now_et, tc.get("profile_bars_at", "17:15"))
    if judged is None:
        return []
    session, close = judged
    ch, cm = (int(x) for x in close.split(":"))
    expected = (ch * 60 + cm) - (9 * 60 + 30)
    path = _profile_bars_db()
    if not path.exists():
        return [
            Finding(
                "recording.profile_bars",
                WARN,
                "Profile bars never recorded",
                f"{path} does not exist: the profile-bars job (17:15 ET) has not written. Check its last "
                "error on the System page.",
                members=(f"{session}:store",),
            )
        ]
    import sqlite3

    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        try:
            held = dict(
                conn.execute(
                    "SELECT symbol, COUNT(*) FROM profile_bars WHERE et_day = ? AND et_time >= '09:30' "
                    "AND et_time < ? GROUP BY symbol",
                    (session, close),
                ).fetchall()
            )
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return [
            Finding(
                "recording.profile_bars",
                WARN,
                "Profile bars unreadable",
                f"{path}: {type(exc).__name__}: {exc}",
            )
        ]
    short = {
        sym: held.get(sym, 0)
        for sym in PROFILE_BARS_SYMBOLS
        if held.get(sym, 0) < expected - _PROFILE_BARS_SLACK_MIN
    }
    if not short:
        return [
            Finding(
                "recording.profile_bars",
                OK,
                "Profile bars complete",
                f"{session}: all {len(PROFILE_BARS_SYMBOLS)} symbols hold the session's {expected} minutes.",
            )
        ]
    listed = "; ".join(f"{sym} {n}/{expected} min" for sym, n in short.items())
    return [
        Finding(
            "recording.profile_bars",
            WARN,
            f"{session}: profile bars incomplete for {len(short)} symbol(s)",
            f"The profile-bars store is short of {session}'s regular session for: {listed}. The broker keeps "
            "only its newest 8,000 minutes (about six days of a future), so rerun "
            "`python scripts/fetch_profile_bars.py` before then, after checking the job's last error.",
            members=tuple(f"{session}:{sym}" for sym in short),
        )
    ]


def _check_recording_coverage(cfg: dict[str, Any], now_et: datetime) -> list[Finding]:
    """Did the gex recorder keep a whole session of every series it owns? (2026-10-14.)

    The recorder's heartbeat proves the process is alive, not that each series is on disk, and the
    two came apart on 2026-10-13: from 14:53 the spot trail and the chain's quotes stopped (the
    recorder found no SPX spot) while the GEX regime series kept writing, and nothing said so. The
    quote history is the suite's only record of those quotes, so a missed hour is lost for good.

    Once per finished session, `run.py coverage --session D` in the gex checkout (by subprocess, as
    this package drives modules) judges every series against its own cadence; the verdict is cached
    in `state/recording_coverage.json`, so the module runs once a session, not every tick. Each
    failing series is a `members` entry, so a session's gaps notify once and the next complete
    session posts the all-clear."""
    svc = next((s for s in cfgmod.enabled_services(cfg) if s.get("id") == _COVERAGE_SERVICE), None)
    if svc is None:
        return []
    session = _last_judgeable_session(now_et)
    path = _coverage_state_path()
    cache = util.read_json(path)
    verdict = cache.get(session)
    if verdict is None:
        try:
            r = _run_module(
                cfgmod.module_root(svc, _COVERAGE_SERVICE),
                ["run.py", "coverage", "--session", session],
                timeout=60,
            )
            payload = first_json(r.stdout or "")
        except Exception as exc:  # noqa: BLE001 -- a check that cannot run must not break the sweep
            return [
                Finding(
                    "recording.coverage",
                    WARN,
                    "Recording coverage unknown",
                    f"Could not judge {session}'s recordings: {type(exc).__name__}: {exc}",
                )
            ]
        if not isinstance(payload, dict) or not payload.get("ok"):
            return [
                Finding(
                    "recording.coverage",
                    WARN,
                    "Recording coverage unknown",
                    f"gex coverage gave no verdict for {session} (exit {r.returncode}).",
                )
            ]
        verdict = {
            "complete": bool(payload.get("complete")),
            "failing": list(payload.get("failing") or []),
            "detail": {
                k: [f"{g['from']}-{g['to']}" for g in (v.get("gaps") or [])]
                or ("missing" if not v.get("ok") else [])
                for k, v in (payload.get("series") or {}).items()
                if not v.get("ok")
            },
        }
        cache[session] = verdict
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            keep = dict(sorted(cache.items())[-30:])  # a month of verdicts is plenty to look back on
            path.write_text(json.dumps(keep, indent=2), encoding="utf-8")
        except OSError:
            pass  # uncached: the next tick asks again, which costs one subprocess
    if verdict.get("complete"):
        return [
            Finding("recording.coverage", OK, "Recordings complete", f"{session}: every series recorded.")
        ]
    listed = "; ".join(f"{k} {v}" for k, v in sorted((verdict.get("detail") or {}).items()))
    return [
        Finding(
            "recording.coverage",
            WARN,
            f"{session}: {len(verdict['failing'])} recording(s) incomplete",
            f"The gex recorder did not keep a whole session of: {listed}. Quote history cannot be "
            "re-fetched, so the gap is permanent; check the recorder log for the cause.",
            members=tuple(f"{session}:{k}" for k in verdict["failing"]),
        )
    ]


# How often the backtest is asked how current its stores are: they change once a night.
_FRESHNESS_EVERY = timedelta(hours=1)


def _freshness_state_path() -> Path:
    return cfgmod.state_file("store_freshness.json")


def _store_freshness_off(cfg: dict[str, Any]) -> str | None:
    """Why no store is expected to be kept current, or None: new work may not use the vendor (its licence
    ended, or no backtest set up). The keyring is never read here. (The refresh's own switch is read
    on every call of `_check_store_freshness`, before this.)"""
    from . import backtestgate

    gate = backtestgate.backtest_feature_keyless()
    return None if gate["available"] else "; ".join(gate["reasons"])


def _ask_store_freshness(cfg: dict[str, Any]) -> dict[str, Any]:
    """The backtest's verdict, kept small for the cache: each store behind with its last session and how
    far behind, how many are current and how many it could not judge; or why it was not asked
    (`off`) or could not answer (`error`). Never raises: a reply of any shape becomes one of these."""
    off = _store_freshness_off(cfg)
    if off:
        return {"off": off}
    try:
        r = _run_module(cfgmod.ROOT, ["-m", "cherrypick.backtest", "read", "freshness"], timeout=30)
        payload = first_json(r.stdout or "")
        if (
            not isinstance(payload, dict)
            or not payload.get("ok")
            or not isinstance(payload.get("stores"), list)
        ):
            return {"error": str((payload or {}).get("error") or f"no verdict (exit {r.returncode})")}
        stores = [s for s in payload["stores"] if isinstance(s, dict) and isinstance(s.get("file"), str)]
        state = {s["file"]: s.get("state") for s in stores}
        return {
            "through": payload.get("through"),
            "behind": {
                s["file"]: {"last": s.get("last"), "behind": s.get("behind")}
                for s in stores
                if s.get("state") == "behind"
            },
            "fresh": sum(v == "fresh" for v in state.values()),
            # A row the reply could not name is counted here too, never dropped unsaid.
            "unknown": sum(v not in ("fresh", "behind") for v in state.values())
            + len(payload["stores"])
            - len(stores),
        }
    except Exception as exc:  # noqa: BLE001 -- a check that cannot run must not break the sweep
        return {"error": f"{type(exc).__name__}: {exc}"}


#: A cached verdict older than this is not shown by `doctor`: the watchdog that asks has stopped.
_FRESHNESS_STALE = 3 * _FRESHNESS_EVERY


def _check_store_freshness(cfg: dict[str, Any], now_et: datetime, ask: bool = True) -> list[Finding]:
    """Is every store a new study reads kept current? (#1769.)

    The nightly refresh (`fullset-refresh`) queues the full set's fetches each trading morning, and the
    backtest's own nightly fetch keeps the minute bars; a refresh that stops, or a fetch that keeps
    failing, leaves a store behind with nothing else to say so. At most once an hour the backtest's
    `read freshness` (by subprocess, as modules are driven) gives each store's last session and how many
    sessions it is behind the latest closed one; the verdict is cached in `state/store_freshness.json`.
    One more than a session behind is `behind`. Each store behind is a `members` entry, so the finding
    posts when a store joins and once when the list empties. A read that fails keeps the last verdict
    (so its stores do not read as cleared) and is its own warning, `backtest.freshness.read`. Nothing
    is said while the refresh is off or new work may not use the vendor. `ask=False` (doctor) reads the
    cache only, and says nothing of one older than `_FRESHNESS_STALE`."""
    if not cfgmod.research_queue_settings(cfg)["fullset_refresh"]["enabled"]:
        return []
    path = _freshness_state_path()
    cache = util.read_json(path)
    try:
        age = now_et - datetime.fromisoformat(str(cache.get("at")))
    except (ValueError, TypeError):  # never asked, or a stamp that cannot be read
        age = None
    if ask and (age is None or age >= _FRESHNESS_EVERY):
        stamp, new = now_et.isoformat(timespec="seconds"), _ask_store_freshness(cfg)
        cache = (
            {**cache, "at": stamp, "error": new["error"]} if "error" in new else {"at": stamp, "verdict": new}
        )
        try:
            util.atomic_write_json(path, cache)
        except OSError:
            pass  # uncached: the next tick asks again, which costs one subprocess
    elif not ask and (age is None or age >= _FRESHNESS_STALE):
        return []
    verdict = cache.get("verdict") or {}
    if "off" in verdict:
        return []
    out = []
    if cache.get("error"):
        out.append(
            Finding(
                "backtest.freshness.read", WARN, "Store freshness unknown",
                f"The backtest could not say how current its stores are: {cache['error']}",
            )
        )  # fmt: skip
    if "through" not in verdict:
        return out
    through, behind = verdict["through"], verdict.get("behind") or {}
    unjudged = f"; {verdict['unknown']} not judged" if verdict.get("unknown") else ""
    if not behind:
        return out + [
            Finding(
                "backtest.freshness", OK, "Stores current",
                f"{verdict.get('fresh', 0)} store(s) current through {through}{unjudged}.",
            )
        ]  # fmt: skip
    names = sorted(behind)
    listed = "; ".join(f"{f} last {behind[f]['last']} ({behind[f]['behind']} behind)" for f in names)
    from . import backtestgate, fullsetrefresh

    refresh = util.read_json(cfgmod.state_file("fullset-refresh.json"))
    no_key = refresh.get(fullsetrefresh.KEY_SKIP) if isinstance(refresh, dict) else None
    why = (
        "The fullset-refresh job queues their fetches each trading morning; a failed or held one is "
        "on the research-queue list."
    )
    if no_key:  # the job alone reads the keyring and leaves the date; this tick reads only the file
        why = f"The fullset-refresh job found {backtestgate.NO_KEY} on {no_key}, so it could not fetch them."
    return out + [
        Finding(
            "backtest.freshness",
            WARN,
            f"{len(behind)} store(s) behind {through}",
            f"New studies read stores that are behind: {listed}{unjudged}. {why}",
            members=tuple(names),
        )
    ]


def _check_settlement(name: str, mcfg: dict[str, Any], now_et: datetime, is_trading: bool) -> list[Finding]:
    """Warn when a module is past the close on a trading day with open positions it has not settled.

    The freshness check misses this: the loop itself is running fine (writing its DB/log every tick),
    it just cannot settle. The flies 2026-07-22 incident — 5 open 0DTE positions left unsettled for
    9 hours because the market-data feed went stale and settlement refuses a stale price — logged
    "cannot settle" every 2 minutes with zero alert. The module already reports this through its
    `--status` (session_settled / positions_today / data_reason); the watchdog just was not reading it.

    Opt-in via `paper.settlement_check` so it only shells to `--status` for a module that exposes the
    signal (never MEIC's status path). Gated to the module's settle time + a retry buffer (not merely
    the close): a module settles a bit after the close (flies at 16:20) and retries for a few
    minutes, so open positions in that window are NOT yet overdue — firing at the close alone
    false-alarmed every day between 16:00 and 16:20. The close is the day's own (13:00 on an early
    close, `timeutil.session_close`), so the grace starts there.
    """
    paper = mcfg.get("paper", {})
    if not (is_trading and paper.get("settlement_check") and paper.get("status_argv")):
        return []
    grace = int(paper.get("settlement_grace_minutes", 30))  # past settle time (~16:20) + retries
    close = timeutil.session_close(now_et)  # the day's own close: 13:00 on an early close
    close_min = close.hour * 60 + close.minute
    if now_et.hour * 60 + now_et.minute < close_min + grace:
        return []
    label = name.upper() if len(name) <= 4 else name.capitalize()
    try:
        r = _run_module(cfgmod.module_root(mcfg), paper["status_argv"], timeout=15)
        status = first_json(r.stdout) if r.returncode == 0 else None
    except Exception:
        status = None
    # Can't read the signal — say nothing (don't fire, don't clear a prior alert).
    if not status or "session_settled" not in status or "positions_today" not in status:
        return []
    open_count = status.get("positions_today") or 0
    if status.get("session_settled") is False and open_count > 0:
        code = str(status.get("data_reason") or "")
        reason = _REASON_WORDS.get(code) or code.replace("_", " ") or "no settlement price yet"
        return [
            Finding(
                f"{name}.settle_overdue",
                WARN,
                f"{label} settlement overdue",
                f"{open_count} open position(s) not settled after the close: {reason}. It retries each tick.",
            )
        ]
    return [Finding(f"{name}.settle_overdue", OK, f"{label} settlement", "settled or no open positions")]


#: A module's config check where its `paper` block names none, so a home whose config predates the key is
#: covered too. `"config_check_argv": []` turns it off.
_CONFIG_CHECK_DEFAULTS: dict[str, list[str]] = {
    "automations": ["-m", "cherrypick.automations.cli", "check"],
    "meic": ["-m", "cherrypick.meic.cli", "check"],
    "earnings": ["-m", "cherrypick.earnings.paper_loop", "check"],
    "weeklyput": ["-m", "cherrypick.weeklyput.cli", "check"],
    "ladder": ["-m", "cherrypick.ladder.cli", "check"],
}


def _mtime_ns(path: Any) -> int | None:
    try:
        return Path(path).stat().st_mtime_ns if path else None
    except OSError:
        return None


def _check_config_loads(name: str, mcfg: dict[str, Any], now_et: datetime) -> list[Finding]:
    """Would the module's loop refuse its config? Said ahead of the session, not at its first tick.

    2026-11-25 to 11-27: a group name left stale in the automations config made every tick of its loop
    refuse, from the evening before, and the first alert came 45 minutes after the open, after two
    arms' windows had closed. The loop loads its config only inside the session, so nothing else could.

    Declared by `paper.config_check_argv` (automations, meic, earnings, weeklyput and ladder have a
    default), a module command that loads the config as the loop does and writes nothing (automations'
    own loader, the others through `core.configcheck`), answering `{ok}` or `{ok: false, error, path}`,
    with `reads` naming any other file the answer rests on (MEIC's arm registry). It runs on any day at
    any hour, once for each change to one of those files' mtimes and once a new day (a group `start` or
    a dated budget change can begin to apply on a later day); between those the answer is the cached
    one, so a quiet tick costs a few file stats. A refusal is a finding only, never a restart. When the
    check gives no answer (it crashed, hung or printed nothing), nothing is said, and that no-answer is
    kept for the day and the file's version so a hung check costs one run, not one a tick."""
    paper = mcfg.get("paper") or {}
    argv = paper["config_check_argv"] if "config_check_argv" in paper else _CONFIG_CHECK_DEFAULTS.get(name)
    if not argv:
        return []
    label = name.upper() if len(name) <= 4 else name.capitalize()
    state_path = cfgmod.state_file("config_check.json")
    state = util.read_json(state_path) or {}
    entry = state.get(name) if isinstance(state.get(name), dict) else {}
    day = now_et.date().isoformat()

    def fingerprint(answer: dict | None) -> list[int | None]:
        # The module's home config, the file the answer names, and every other file it read (MEIC's
        # arm registry), so an edit to any of them is checked again the same tick.
        answer = answer or {}
        reads = answer.get("reads") if isinstance(answer.get("reads"), list) else []
        return [_mtime_ns(core_home.config_path(name)), _mtime_ns(answer.get("path"))] + [
            _mtime_ns(p) for p in reads
        ]

    result = entry.get("result") if isinstance(entry.get("result"), dict) else None
    # The files the fingerprint watches: the last answer's `path` and `reads`, kept across a run that
    # gave no answer, so an edit to MEIC's registry after a timed-out check is still seen.
    basis = entry.get("basis") if isinstance(entry.get("basis"), dict) else result
    # An entry with no result is a run that gave no answer: kept for the day and the file's version,
    # so a check that hangs or crashes costs one run, not one per tick.
    if not (entry and entry.get("day") == day and entry.get("fingerprint") == fingerprint(basis)):
        try:
            r = _run_module(cfgmod.module_root(mcfg, name), argv, timeout=30)
            result = first_json(r.stdout) if r.returncode == 0 else None
        except Exception:
            result = None
        if not isinstance(result, dict) or not isinstance(result.get("ok"), bool):
            result = None
        if result is not None:
            basis = {"path": result.get("path"), "reads": result.get("reads") or []}
        state[name] = {
            "day": day,
            "fingerprint": fingerprint(basis),
            "basis": basis,
            "result": result,
        }
        try:
            util.atomic_write_json(state_path, state)
        except Exception:
            pass
    if result is None:
        return []
    if result["ok"]:
        return [Finding(f"{name}.config", OK, f"{label} config", "loads")]
    where = cfgmod.portable_path(result["path"]) if result.get("path") else "its config"
    return [
        Finding(
            f"{name}.config",
            WARN,
            f"{label} config refused",
            f"The {name} loop would refuse {where}: {result.get('error') or 'no reason given'}. "
            "It cannot start a session until the file loads.",
        )
    ]


_TASK_STILL_RUNNING = 267009  # SCHED_S_TASK_RUNNING (0x41301) -- an in-progress tick, not a failure


def _scheduler_age_minutes(info: dict[str, Any], now_et: datetime) -> float | None:
    """Minutes since the scheduler's own reported last run, or None if unparseable.

    `last_run_time` is in the SCHEDULER's local zone (whatever the machine runs, e.g. Mountain),
    which is generally not the same zone as `now_et` (Eastern) — both are timezone-AWARE in
    production, so the subtraction is correct regardless of the offset difference. The
    aware/naive fallback below only matters for tests that pass a naive `now_et` fixture.
    """
    last_run = info.get("last_run_time")
    if not isinstance(last_run, str):
        return None
    try:
        ts = datetime.fromisoformat(last_run)
    except ValueError:
        return None
    now = now_et
    if ts.tzinfo is not None and now.tzinfo is None:
        now = now.replace(tzinfo=ts.tzinfo)
    elif ts.tzinfo is None and now.tzinfo is not None:
        ts = ts.replace(tzinfo=now.tzinfo)
    return (now - ts).total_seconds() / 60


def _held(status: dict | None) -> str:
    """A sentence naming each held IC from the module's status (meic's `open_ics`, 2026-11-02), or
    the empty string -- so an alert names what is unwatched, not just how many."""
    ics = (status or {}).get("open_ics") or []
    return (" Held: " + "; ".join(ics) + ".") if ics else ""


def _login_flag(login: str | None) -> str:
    return f" --login {login}" if login else ""


def _account_log(log_name: str, login: str | None) -> str:
    """A further live account's log name: `meic_live.log` -> `meic_live.<login>.log`."""
    if not login:
        return log_name
    stem, dot, ext = log_name.rpartition(".")
    return f"{stem}.{login}.{ext}" if dot else f"{log_name}.{login}"


def _check_live(
    name: str, mcfg: dict[str, Any], now_et: datetime, in_session: bool, login: str | None = None
) -> list[Finding]:
    """Watchdog the module's LIVE loop — active only when the module config carries a `live`
    block with a `task_name`.

    Three checks plus the disarm backstop:
      (a) armed-window task check: the live loop self-disarms after `disarm_time`, so a missing
          task is only CRITICAL while the module's own status says it should be armed.
      (b) freshness in-session (CRITICAL) — a registered-but-silent live loop is the dangerous
          state, since real working orders may be resting unwatched. On Windows this reads the
          scheduler's OWN last-run record (`tasks.last_run_info`) rather than a log file's mtime —
          a live tick that legitimately has nothing to log (e.g. two already-completed, risk-free
          positions sitting quiet for 30+ minutes) used to read as "silent" and false-alarm; the
          task having *run* is what matters, not whether it *logged* anything. POSIX cron has no
          run-history to query, so it falls back to the log-mtime check `last_run_info` replaces.
      (c) settle-overdue after close + grace, via the module's live `--status` JSON.
      (d) disarm backstop (the dead-man's switch's second layer): far outside market hours, a
          live task STILL registered means self-disarm failed — the watchdog sets the suite
          halt flag (its own liveops surface; every live tick then refuses at readiness) and
          raises CRITICAL. Purely risk-reducing: it never touches the module's task itself.
    """
    live = mcfg.get("live") or {}
    task_name = live.get("task_name")
    if not task_name:
        return []
    label = name.upper() if len(name) <= 4 else name.capitalize()
    # A further live account (`login`): its findings, arm record, job and status are its own --
    # `<module>.<login>.live_*`, `<module>.<login>-live-arm.json`, `<module>-live.<login>`, `--login`.
    key = name if login is None else f"{name}.{login}"
    job_id = f"{name}-live" if login is None else f"{name}-live.{login}"
    login_args = [] if login is None else ["--login", login]
    if login is not None:
        label = f"{label} ({login})"
        task_name = f"{task_name}.{login}"  # no legacy task ever existed for one
    findings: list[Finding] = []

    status = None
    if live.get("status_argv"):
        try:
            r = _run_module(cfgmod.module_root(mcfg), [*live["status_argv"], *login_args], timeout=15)
            status = first_json(r.stdout) if r.returncode == 0 else None
        except Exception:
            status = None

    # The armed SIGNAL, per driver. Post-cutover (a supervisor heartbeat exists on this box) the
    # module's arm record is authoritative — the same file that enables the supervisor's
    # `<name>-live` job — with the legacy task registration still honored as a transition-window
    # belt-and-braces (a stale schtasks entry must still trip the backstop). Pre-cutover it is the
    # schtasks registration, exactly as before. Checked record-first so the disarmed steady state
    # costs no schtasks spawn on a supervisor box.
    from . import supersnap, supervisor

    hb_exists = supervisor.heartbeat_path().exists()
    sup_alive = _supervisor_driving()
    arm_rec = util.read_json(supervisor.arm_record_path(key), default=None) or None
    if hb_exists:
        registered = bool(arm_rec) or tasks.exists(task_name)
        armed_desc = "arm record present" if arm_rec else f"task '{task_name}' registered"
    else:
        registered = tasks.exists(task_name)
        armed_desc = f"task '{task_name}' registered"
    armed_for = (status or {}).get("armed_for")
    today = now_et.date().isoformat()
    # A standing arm (`live.arm_persists`) is valid on every trading day: its record's date is
    # the day it was given, never stale on its own, and it outlives each day's window by design.
    standing = _arm_stands(name, login, arm_rec)

    # A dead supervisor while live is armed is a SILENT live loop — no ticks are being fired, no
    # stops are being watched. Strictly stronger than any freshness read: raise it before anything
    # else (except that the disarm backstop below still runs on its own signal).
    supervisor_down_while_armed = (
        hb_exists and not sup_alive and (str((arm_rec or {}).get("date")) == today or armed_for == today)
    )
    if supervisor_down_while_armed:
        findings.append(
            Finding(
                f"{key}.live_supervisor",
                CRITICAL,
                f"{label} LIVE armed but the supervisor is down",
                "The arm record says live is armed for today, but the supervisor heartbeat is "
                "stale — no live ticks are being fired and resting orders are unwatched. "
                "ensure-supervisor should restart it within ~2 min; if not, disarm "
                "(--uninstall-task) and flatten manually.",
            )
        )

    # (d) Disarm backstop first — it's the check that must never be skipped.
    disarm_hhmm = str(live.get("disarm_time", "17:00"))
    try:
        h, m = disarm_hhmm.split(":")
        disarm_minute = int(h) * 60 + int(m)
    except ValueError:
        disarm_minute = 17 * 60
    grace = int(live.get("disarm_grace_minutes", 30))
    now_minute = now_et.hour * 60 + now_et.minute
    past_disarm_window = now_minute >= disarm_minute + grace or (armed_for and armed_for != today)
    if standing:
        # Only a tick stuck past the cutoff is a failed stop; the record itself stays. A tick that began
        # just before the cutoff and is still finishing as the watchdog passes is not stuck.
        info = supersnap.job_run_info(job_id) or {}
        past_disarm_window = (
            now_minute >= disarm_minute + grace
            and bool(info.get("still_running"))
            and _running_minutes(info.get("last_run_time"), now_et) >= STANDING_STUCK_TICK_MINUTES
        )
    # A record the supervisor no longer acts on (a past day's, or today's past the window) while no
    # live tick is running and no legacy task exists is INERT: the job that would read it is off. It
    # outlives the window only when the machine was off at disarm time -- the tick that deletes it
    # never ran. Remove it, and do NOT halt: halting on it re-set the suite halt on every pass after
    # the 2026-10-08 power cut, blocking the next day's live entries for a record nothing obeyed.
    if registered and past_disarm_window and hb_exists and arm_rec and not tasks.exists(task_name):
        info = supersnap.job_run_info(job_id) or {}
        if not info.get("still_running"):
            try:
                supervisor.arm_record_path(key).unlink()
                removed = True
            except OSError:
                removed = False
            findings.append(
                Finding(
                    f"{key}.live_disarm",
                    OK,
                    f"{label} live disarmed (stale arm record removed)",
                    f"The arm record for {arm_rec.get('date')} outlived its {disarm_hhmm} disarm because no "
                    f"live tick ran then (machine off?). Nothing was trading; "
                    + ("it was removed." if removed else "removing it failed -- delete it by hand."),
                )
            )
            return findings
    if registered and past_disarm_window:
        from . import liveops

        flag = liveops.halt_flag_path()
        try:
            flag.parent.mkdir(parents=True, exist_ok=True)
            flag.touch()
        except OSError:
            pass
        findings.append(
            Finding(
                f"{key}.live_disarm",
                CRITICAL,
                f"{label} LIVE still running past disarm",
                f"{armed_desc} after {disarm_hhmm}+{grace}m (armed for {armed_for}). Halt set: no new "
                f"live entries. Disarm (`live_loop --uninstall-task`), find why it did not stop, then "
                "clear the halt.",
            )
        )
        return findings  # halted state — the armed-window checks below would only add noise

    # A loop that manages what it holds without an arm (meic, 2026-11-02) is watched the same way
    # while today's book holds anything: its ticks are what stop and settle those positions.
    from .jobspec import MANAGES_WHILE_DISARMED

    holding = bool(status) and status.get("session_settled") is False
    # A loop whose positions are held for several sessions (earnings) says so: open after the close is
    # then its normal state, and only a position past its expiration is late.
    multi_session = bool((status or {}).get("holds_overnight"))
    # Its unarmed job's day starts at the open, so until its first ticks are due every record on file is
    # the day before's, and says nothing about today.
    h, m = (int(x) for x in jobspec.MANAGE_WINDOW_START.split(":"))
    since_open = now_minute - (h * 60 + m)
    day_starting = multi_session and not registered and since_open <= int(live.get("freshness_minutes", 5))
    watched = "live is armed" if registered else "the live book holds positions"
    if registered or (holding and name in MANAGES_WHILE_DISARMED):
        # (b) freshness while armed (or holding) and in session: the ticks must actually be RUNNING.
        if in_session and sup_alive:
            # Supervisor-driven: the job registry is the run record — `still_running` is the
            # SCHED_S_TASK_RUNNING equivalent, last_start/last_exit_code replace the scheduler's
            # LastRunTime/LastTaskResult. Same false-alarm posture: a quiet-but-running tick is OK.
            fresh_minutes = int(live.get("freshness_minutes", 5))
            job = supersnap.job_state(job_id)
            info = supersnap.job_run_info(job_id)
            if job is None or not job.get("enabled", False):
                why = "missing from the supervisor registry" if job is None else "disabled"
                findings.append(
                    Finding(
                        f"{key}.live_fresh",
                        CRITICAL,
                        f"{label} LIVE job not running",
                        f"{watched.capitalize()}, but supervisor job '{job_id}' is {why}"
                        + (" — arming did not take. " if registered else ". ")
                        + "Check the arm record and logs/supervisor.log.",
                    )
                )
            elif info is None:
                # enabled but never started: a just-armed loop's first tick lands within one
                # interval — not an alarm state yet; the next watchdog tick re-judges.
                findings.append(
                    Finding(f"{key}.live_fresh", OK, f"{label} live loop", "armed, first tick pending")
                )
            elif info["still_running"]:
                findings.append(Finding(f"{key}.live_fresh", OK, f"{label} live loop", "tick running"))
            elif info.get("held"):
                # Stopped on purpose (`run.py stop`). Not a crash, so not the CRITICAL below -- but
                # live is armed and in session, so it is still worth one line: nothing is watching
                # whatever this loop left resting.
                findings.append(
                    Finding(
                        f"{key}.live_fresh",
                        WARN,
                        f"{label} LIVE loop stopped on purpose",
                        f"{_holds.describe(job_id, info['held'])} while {watched} and the market "
                        f"is open — check the broker for resting orders, or `run.py start {job_id}`.",
                    )
                )
            else:
                try:
                    started = datetime.fromisoformat(str(info["last_run_time"]))
                    if started.tzinfo is None:
                        started = started.replace(tzinfo=timezone.utc)
                    age_min = (now_et.astimezone(timezone.utc) - started).total_seconds() / 60
                except ValueError:
                    age_min = None
                failed = _tick_failed(info)
                if day_starting and age_min is not None and age_min > since_open + 1:
                    findings.append(
                        Finding(
                            f"{key}.live_fresh", OK, f"{label} live loop", "first tick of the day pending"
                        )
                    )
                elif age_min is None or age_min > fresh_minutes or failed:
                    if age_min is None:
                        shown = "unparseable last-start time"
                    elif failed:
                        shown = f"last tick {age_min:.0f} min ago, exit={info.get('last_exit_code')}"
                        said = _last_error_line(job)
                        if said:
                            shown += f" ({said})"
                    else:
                        shown = f"last tick {age_min:.0f} min ago"
                    findings.append(
                        Finding(
                            f"{key}.live_fresh",
                            CRITICAL,
                            f"{label} LIVE loop silent",
                            f"supervisor registry reports {shown} while {watched} and the market "
                            "is open — real working orders may be resting unwatched." + _held(status),
                        )
                    )
                else:
                    findings.append(Finding(f"{key}.live_fresh", OK, f"{label} live loop", "fresh"))
        elif in_session and not supervisor_down_while_armed:
            fresh_minutes = int(live.get("freshness_minutes", 5))
            scheduler_info = tasks.last_run_info(task_name)
            if scheduler_info is not None:
                age_min = _scheduler_age_minutes(scheduler_info, now_et)
                last_result = scheduler_info.get("last_task_result")
                # 267009 (0x41301) is SCHED_S_TASK_RUNNING -- Task Scheduler's sentinel for "this
                # instance hasn't finished yet," reported while a tick is still mid-execution (e.g.
                # a slow broker call). Not a failure; flagging it as one false-CRITICALed a live tick
                # the watchdog simply happened to poll while it was still running.
                failed = last_result not in (0, None, _TASK_STILL_RUNNING)
                if age_min is None or age_min > fresh_minutes or failed:
                    if age_min is None:
                        shown = "unparseable last-run time"
                    elif failed:
                        shown = f"last run {age_min:.0f} min ago, result={last_result}"
                    else:
                        shown = f"last ran {age_min:.0f} min ago"
                    findings.append(
                        Finding(
                            f"{key}.live_fresh",
                            CRITICAL,
                            f"{label} LIVE loop silent",
                            f"scheduler reports {shown} while the live task is armed and the market "
                            "is open — real working orders may be resting unwatched.",
                        )
                    )
                else:
                    findings.append(Finding(f"{key}.live_fresh", OK, f"{label} live loop", "fresh"))
            else:
                # POSIX (or a scheduler query failure): fall back to the log-mtime check.
                log_path = cfgmod.module_logs_dir(name) / _account_log(
                    str(live.get("log", "flies_live.log")), login
                )
                try:
                    age_min = (now_et.timestamp() - os.path.getmtime(log_path)) / 60
                except OSError:
                    age_min = None
                if age_min is None or age_min > fresh_minutes:
                    shown = "missing" if age_min is None else f"{age_min:.0f} min old"
                    findings.append(
                        Finding(
                            f"{key}.live_fresh",
                            CRITICAL,
                            f"{label} LIVE loop silent",
                            f"live log {shown} while the live task is armed and the market is open — "
                            "real working orders may be resting unwatched.",
                        )
                    )
                else:
                    findings.append(Finding(f"{key}.live_fresh", OK, f"{label} live loop", "fresh"))
    elif armed_for == today and now_minute < disarm_minute:
        # (a) status says armed-for-today but the armed signal is gone mid-window.
        missing = "no arm record and no legacy task" if hb_exists else f"{task_name} not registered"
        findings.append(
            Finding(
                f"{key}.live_task",
                CRITICAL,
                f"{label} LIVE armed signal missing",
                f"{missing}, but the module's status says armed for {armed_for}.",
            )
        )

    # (c2) orphaned orders: the last tick's broker-truth sweep found working orders the ledger
    # has never heard of — real orders resting unwatched. Always CRITICAL, session or not.
    # flies reports a COUNT and bwb the LIST itself (its arming skill shows them to a human):
    # comparing bwb's list with `> 0` raised, and the raise skipped the settle check below.
    orphans = status.get("orphaned_orders") if status else None
    n_orphans = len(orphans) if isinstance(orphans, (list, tuple)) else int(orphans or 0)
    if n_orphans > 0:
        findings.append(
            Finding(
                f"{key}.live_orphans",
                CRITICAL,
                f"{label} ORPHANED live orders",
                f"{n_orphans} working order(s) at the broker unknown to the live "
                "ledger — review in the broker UI before any further arming.",
            )
        )
    elif status and "orphaned_orders" in status:
        findings.append(Finding(f"{key}.live_orphans", OK, f"{label} live orders", "all accounted for"))

    # (c7) positions held and a live gate unmet (2026-11-02): the master switch off, the designation
    # unreadable. Every broker act is refused, so nothing stops, closes or settles what is open --
    # turning live off must be a choice someone is told about. Not gated on arming or the session.
    # A loop whose gates include some that stop only entries (earnings: the arm, the limits) names the
    # ones that stop management in `manage_blockers`; the others leave what is held managed.
    unmet = (status or {}).get("manage_blockers", (status or {}).get("unmet_gates")) or []
    if holding and unmet:
        pending = len((status or {}).get("pending_orders") or []) or (status or {}).get("working_orders") or 0
        left = (
            "Nothing rests at the broker to protect them"
            if multi_session
            else "Stops resting at the broker are the only protection"
        )
        findings.append(
            Finding(
                f"{key}.live_unmanaged",
                CRITICAL,
                f"{label} LIVE positions UNMANAGED",
                f"{status.get('open_positions') or 0} open live position(s) and {pending} pending order(s), "
                f"and the loop cannot act: unmet {unmet}. {left} -- restore the gate, or manage them in "
                "the broker UI." + _held(status),
            )
        )
    elif status and "unmet_gates" in status:
        findings.append(Finding(f"{key}.live_unmanaged", OK, f"{label} live positions", "managed or flat"))

    # (c8) the loop's own CRITICAL lines today (2026-11-02): a module never talks to a notification
    # channel, so these reached only its log until the watchdog pushed them. One incident per line,
    # so each is announced once and the finding clears with the day.
    criticals = (status or {}).get("criticals_today")
    if criticals:
        members = tuple(dict.fromkeys(f"{c.get('at')}|{c.get('message')}" for c in criticals))
        findings.append(
            Finding(
                f"{key}.live_critical",
                CRITICAL,
                f"{label} LIVE loop reported CRITICAL",
                "; ".join(f"{str(c.get('at'))[11:16]} {c.get('message')}" for c in criticals[-3:])
                + _held(status),
                members=members,
            )
        )
    elif status and "criticals_today" in status:
        findings.append(Finding(f"{key}.live_critical", OK, f"{label} live loop", "nothing critical today"))

    # (c3) a held submission: the broker seam refuses every live order until a submit of unknown
    # outcome is resolved, or an order found at the broker that nothing recorded is acknowledged.
    # Persisted since 2026-10-08, so it survives the tick -- and someone has to hear about it.
    held = (status or {}).get("broker_held") or {}
    if held.get("unresolved") or held.get("unrecorded"):
        findings.append(
            Finding(
                f"{key}.live_held",
                CRITICAL,
                f"{label} live submissions HELD",
                f"unresolved {held.get('unresolved') or []}, unrecorded {held.get('unrecorded') or {}} -- "
                "no live order goes out until a read of today's orders resolves it or a human "
                "acknowledges the unrecorded order.",
            )
        )

    # (c5) a past session's live book still open (2026-10-08): settlement runs only inside an armed
    # day's ticks, so a machine down between the close and the disarm left it open, silently. Not
    # gated on arming or the session -- the point is that nothing is running to notice.
    overdue = (status or {}).get("overdue_settlement") or []
    if overdue and multi_session:
        late = ", ".join(f"{o.get('symbol')} (expired {o.get('session')})" for o in overdue)
        findings.append(
            Finding(
                f"{key}.live_overdue",
                CRITICAL,
                f"{label} LIVE position open past its expiration",
                f"{late}. The loop never settles one itself: check at the broker what it became, assigned "
                "shares included, and what the ledger should say.",
            )
        )
    elif overdue:
        days = ", ".join(
            f"{o.get('session')} ({o.get('positions', 0)} open, "
            f"{o.get('pending_entries', 0)} pending entries)"
            for o in overdue
        )
        findings.append(
            Finding(
                f"{key}.live_overdue",
                CRITICAL,
                f"{label} LIVE book from a past session never settled",
                f"{days}. The hourly `settle-overdue-live` job settles a session at its official "
                "close once one is published and no entry is pending; by hand: "
                f"`python -m cherrypick.{name}.live_loop --settle{_login_flag(login)} "
                "--date <session> --price <close>`; "
                "cancel a pending entry whose order expired. Until then the ledger's net, the "
                "daily-loss breaker and the margin cap read positions that no longer exist.",
            )
        )

    # (c6) the live ledger exists but cannot be read (2026-10-27). meic's status used to read that as
    # an empty ledger -- settled, nothing open, nothing overdue -- so this is the one finding that
    # says the others above are blind. Not gated on arming, like (c5).
    unreadable = (status or {}).get("ledger_unreadable")
    if unreadable:
        findings.append(
            Finding(
                f"{key}.live_ledger",
                CRITICAL,
                f"{label} LIVE ledger unreadable",
                f"{unreadable}. Settlement, overdue and open-position checks cannot see the book until "
                "it reads; check for a lock held by another process before anything else.",
            )
        )

    # (c4) the broker unreachable while armed and in session (2026-10-08). The seam swallows every
    # broker failure and the tick exits 0, so neither the supervisor nor the freshness check above
    # can see an expired login, a dead network or a broker outage -- only this record can.
    # A condor held unarmed needs the broker as much as an armed loop does.
    if in_session and (registered or (holding and multi_session and not day_starting)):
        outage = _broker_outage_finding(
            key,
            label,
            (status or {}).get("broker_health") or {},
            now_et,
            int(live.get("broker_outage_minutes", 3)),
            watched,
        )
        if outage is not None:
            findings.append(outage)

    # (c) live settlement overdue: same shape as the paper check, over the live status.
    close = timeutil.session_close(now_et)  # the day's own close: 13:00 on an early close
    close_min = close.hour * 60 + close.minute
    settle_grace = int(live.get("settlement_grace_minutes", 30))
    if status and now_minute >= close_min + settle_grace:
        if (
            not multi_session
            and status.get("session_settled") is False
            and (status.get("open_positions") or 0) > 0
        ):
            findings.append(
                Finding(
                    f"{key}.live_settle_overdue",
                    WARN,
                    f"{label} LIVE settlement overdue",
                    f"{status.get('open_positions')} open live position(s) past the close still "
                    "unsettled — run the provisional settle or --settle --price <official>." + _held(status),
                )
            )
        else:
            findings.append(
                Finding(f"{key}.live_settle_overdue", OK, f"{label} live settlement", "settled or flat")
            )
    return findings


def _log_findings(findings: list[Finding], overall: str) -> None:
    cfgmod.ensure_dirs()
    # Own-log rotation: logrotate refuses active .log files by design, so without this the
    # watchdog's log grew forever (and was re-read on every dashboard render).
    util.rotate_if_large(_WATCHDOG_LOG)
    with _WATCHDOG_LOG.open("a", encoding="utf-8") as fh:
        fh.write(
            json.dumps({"ts": _utcnow(), "overall": overall, "findings": [asdict(f) for f in findings]})
            + "\n"
        )


def _norm_cmd(text: str) -> str:
    return " ".join(str(text).lower().replace("\\", "/").replace('"', "").split())


def _jobs_by_signature(signatures: dict[str, str]) -> dict[str, list[str]]:
    """{signature: [job_id, ...]}: the jobs that run as one command line. Usually one; the research
    queue's local lane runs `research_queue.local_slots` jobs on the same argv, one row each."""
    out: dict[str, list[str]] = {}
    for jid, sig in signatures.items():
        if sig:
            out.setdefault(sig, []).append(jid)
    return {sig: sorted(ids) for sig, ids in out.items()}


def _duplicate_groups(
    processes: list[dict[str, Any]], signatures: dict[str, str], enabled: set[str] | None = None
) -> dict[str, list[int]]:
    """{job_id: [pid, ...]} for every command line more OS processes are running as than there are
    jobs that run it, keyed by the first of those jobs.

    A process belongs to a job when its command line ENDS with the job's argv (interpreter dropped,
    normalized) -- an ending, not a substring, so `notify-status` is not `notify-status --close`. A
    match whose parent also matched is the same instance seen twice (a launcher and its child), so
    only the top of each chain counts. Jobs that share an argv (the local queue lane's slots) expect
    one process each, so two local slots running is not a duplicate and a third process is. With
    `enabled` given, only the enabled ones are expected to run (one at least, as for any job).

    The slots cannot be told apart by their command line, so one slot running twice while another is
    between ticks reads as the two slots and is not reported; the queue's lock keeps the two from
    taking the same row."""
    out: dict[str, list[int]] = {}
    for sig, ids in _jobs_by_signature(signatures).items():
        expected = len(ids) if enabled is None else max(1, sum(1 for jid in ids if jid in enabled))
        procs = [p for p in processes if _norm_cmd(p.get("cmd") or "").endswith(sig)]
        pids = {p.get("pid") for p in procs}
        top = [p for p in procs if p.get("ppid") not in pids]
        if len(top) > expected:
            out[ids[0]] = sorted(int(p["pid"]) for p in top)
    return out


def _is_python_or_node(exe: str) -> bool:
    base = os.path.basename(exe.replace("\\", "/")).lower()
    return base.startswith("python") or base.startswith("node")


def _list_processes_proc(proc: str = "/proc") -> list[dict[str, Any]] | None:
    """Linux: the same rows from /proc (cmdline is NUL-separated argv; the parent PID is the second
    field after the ")" that closes the command name in `stat`). None when /proc cannot be read."""
    try:
        pids = [d for d in os.listdir(proc) if d.isdigit()]
    except OSError:
        return None
    rows = []
    for pid in pids:
        try:
            with open(os.path.join(proc, pid, "cmdline"), "rb") as fh:
                argv = [a.decode("utf-8", "replace") for a in fh.read().split(b"\0") if a]
            with open(os.path.join(proc, pid, "stat"), encoding="utf-8", errors="replace") as fh:
                ppid = int(fh.read().rsplit(")", 1)[1].split()[1])
        except (OSError, IndexError, ValueError):
            continue  # gone, or a kernel thread
        if argv and _is_python_or_node(argv[0]):
            rows.append({"pid": int(pid), "ppid": ppid, "cmd": " ".join(argv)})
    return rows


def parse_ps(text: str) -> list[dict[str, Any]]:
    """macOS: rows from `ps -axww -o pid=,ppid=,command=` (pure)."""
    rows = []
    for line in text.splitlines():
        f = line.split(None, 2)
        if len(f) == 3 and f[0].isdigit() and f[1].isdigit() and _is_python_or_node(f[2].split()[0]):
            rows.append({"pid": int(f[0]), "ppid": int(f[1]), "cmd": f[2]})
    return rows


def _list_processes() -> list[dict[str, Any]] | None:
    """[{pid, ppid, cmd}] for every python and node process, from the OS itself; None when it cannot
    say. Windows: one CIM query. Linux: /proc. macOS: `ps` (2026-10-08 OS audit -- the duplicate check
    was Windows-only). Stdlib and the OS shell, as the watchdog's reliability path requires."""
    if sys.platform.startswith("linux"):
        return _list_processes_proc()
    if sys.platform == "darwin":
        try:
            r = subprocess.run(
                ["ps", "-axww", "-o", "pid=,ppid=,command="],
                capture_output=True,
                text=True,
                timeout=30,
                creationflags=CREATE_NO_WINDOW,
            )
            return parse_ps(r.stdout) if r.returncode == 0 else None
        except Exception:  # noqa: BLE001 -- "cannot say" is an answer
            return None
    if os.name != "nt":
        return None
    query = (
        "Get-CimInstance Win32_Process -Filter \"Name like 'python%' or Name like 'node%'\" | "
        "Select-Object ProcessId,ParentProcessId,CommandLine | ConvertTo-Json -Compress"
    )
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", query],
            capture_output=True,
            text=True,
            timeout=30,
            creationflags=CREATE_NO_WINDOW,
        )
        data = json.loads(r.stdout or "[]")
    except Exception:  # noqa: BLE001 -- "cannot say" is an answer, never a crash on this path
        return None
    rows = data if isinstance(data, list) else [data]
    return [
        {"pid": d.get("ProcessId"), "ppid": d.get("ParentProcessId"), "cmd": d.get("CommandLine") or ""}
        for d in rows
        if isinstance(d, dict) and d.get("ProcessId")
    ]


def _check_duplicate_processes(cfg: dict[str, Any]) -> list[Finding]:
    """Every layer that should prevent a second copy of a job -- one supervisor, its overlap guard,
    each loop's lock, ports -- checked against the one thing that cannot be wrong about it: the OS
    process list (2026-10-01). Two copies of anything with `--live` in its argv could double an order,
    so that is CRITICAL; any other duplicate is a WARN."""
    from cherrypick.core.auth import accountnames as _names

    from . import supervisor

    processes = _list_processes()
    if processes is None:
        return []
    jobs, _ = jobspec.derive_jobs(
        cfg,
        pythonw=cfgmod.pythonw_exe(),
        launcher=str(supervisor._LAUNCHER),
        now=timeutil.now_et(cfg.get("timezone", "America/New_York")),
        arm_records=supervisor.read_arm_records(cfg),
    )
    signatures = {spec.id: _norm_cmd(" ".join(str(a) for a in spec.argv[1:])) for spec in jobs}
    # A paper pair's tick has the flag too, and no real order behind it: a second copy is a WARN.
    live = {spec.id for spec in jobs if "--live" in spec.argv and not _names.is_paper_key(spec.id)}
    enabled = {spec.id for spec in jobs if spec.enabled}
    dupes = _duplicate_groups(processes, signatures, enabled)
    if not dupes:
        return [
            Finding(
                "duplicates", OK, "No duplicate processes", f"{len(processes)} python/node processes checked"
            )
        ]
    sharing = {ids[0]: ids for ids in _jobs_by_signature(signatures).values()}
    findings = []
    for jid, pids in sorted(dupes.items()):
        ids = sharing.get(jid, [jid])
        expected = max(1, sum(1 for i in ids if i in enabled))
        if len(ids) > 1:
            title = f"{jid} is running {len(pids)} times for {expected} slot(s)"
            remedy = f"`run.py ps` shows which ones the supervisor owns ({', '.join(ids)})."
        else:
            title = f"{jid} is running {len(pids)} times"
            remedy = (
                f"`run.py ps` shows which one the supervisor owns; `run.py restart {jid}` leaves exactly one."
            )
        findings.append(
            Finding(
                f"duplicates.{jid}",
                CRITICAL if any(i in live for i in ids) else WARN,
                title,
                f"pids {', '.join(map(str, pids))}. {remedy}",
            )
        )
    return findings


def _broker_outage_finding(
    name: str,
    label: str,
    health: dict[str, Any],
    now_et: datetime,
    minutes: int,
    watched: str = "live is armed",
) -> Finding | None:
    """CRITICAL when every broker call has failed for `minutes` or more (`failing_since` survives
    from the first failure to the next success), else None. One failed call is not an outage: the
    next tick's orphan sweep is another try a minute later."""
    since = health.get("failing_since")
    if not since:
        return None
    try:
        start = datetime.fromisoformat(str(since))
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        age_min = (now_et.astimezone(timezone.utc) - start).total_seconds() / 60
    except ValueError:
        return None
    if age_min < minutes:
        return None
    return Finding(
        f"{name}.live_broker",
        CRITICAL,
        f"{label} LIVE loop cannot reach the broker",
        f"every broker call has failed for {age_min:.0f} min ({health.get('failures')} failures; last: "
        f"{health.get('last_error')}) while {watched} and the market is open -- fills are not "
        "being confirmed and resting orders are unwatched. Check the login (`cherrypick.core.auth "
        "status`), the network and the broker's status page.",
    )


def _tick_failed(info: dict[str, Any]) -> bool:
    """Did a job's last run FAIL? A non-zero exit, unless that exit was a stop or restart someone
    asked for -- its code is the kill's, not a failure's, and alarming on it is what made every
    deliberate restart of a live loop read as a CRITICAL (2026-10-01)."""
    return info.get("last_exit_code") not in (0, None) and not info.get("last_exit_requested")


# A hold this old was not a deliberate pause any more; it was forgotten.
_HOLD_FORGOTTEN_HOURS = 12


# The live-positions job runs every 5 minutes in session; older than this, its verdict is history.
_LIVE_POSITIONS_FRESH_SECONDS = 20 * 60
_ACCOUNT_REST_STALE_SECONDS = 300


def _check_account_alerts(
    in_session: bool, now: datetime | None = None, login: str | None = None
) -> list[Finding]:
    """The account-alert service's own status file (core.live.account_alerts): a fill only its REST
    read saw means the stream is dropping events, and a REST read failing for minutes means the
    fallback is blind too. Its silence is the supervisor's resident check. File-only.

    `login` reads an extra broker login's service: its findings carry the login in their ids and
    titles, so they never merge with main's, and a REST read failing there is how a revoked or
    expired token on that login shows (`account_alerts.<login>.rest`)."""
    from cherrypick.core.live import account_alerts as _aa

    if not in_session:
        return []
    now = now or datetime.now(timezone.utc)
    extra = login not in (None, "", "main")
    prefix = f"account_alerts.{login}" if extra else "account_alerts"
    on = f" ({login})" if extra else ""
    status = _aa.read_status(login) if extra else _aa.read_status()
    if not status or status.get("day") != now.astimezone().date().isoformat():
        return []  # not started today: the supervisor's resident check says why
    findings = []
    missed = status.get("stream_missed_fills") or []
    if missed:
        findings.append(
            Finding(
                f"{prefix}.stream",
                WARN,
                f"Order stream missed fills{on}",
                f"{len(missed)} fill(s) today reached the suite only through the REST read "
                f"({', '.join(missed[-5:])}). Notices still went out; the stream is unreliable today.",
                members=tuple(f"missed:{oid}" for oid in missed),
            )
        )
    else:
        findings.append(Finding(f"{prefix}.stream", OK, f"Order stream{on}", "no fill missed today"))
    try:
        last_ok = datetime.fromisoformat(str(status.get("last_rest_ok_at")))
        rest_age = (now - last_ok.astimezone(timezone.utc)).total_seconds()
    except (TypeError, ValueError):
        rest_age = None
    if status.get("rest_failures") and (rest_age is None or rest_age > _ACCOUNT_REST_STALE_SECONDS):
        findings.append(
            Finding(
                f"{prefix}.rest",
                WARN,
                f"Order REST read failing{on}",
                f"{status.get('rest_failures')} failed read(s); last error: {status.get('last_rest_error')}. "
                "Only the stream is reporting order events.",
            )
        )
    else:
        findings.append(Finding(f"{prefix}.rest", OK, f"Order REST read{on}", "reading"))
    return findings


def _check_live_positions(in_session: bool) -> list[Finding]:
    """The broker's positions against the live ledgers, as the `live-positions` job last saw them
    (orchestrator/livepositions.py). A disagreement seen on two checks running is CRITICAL: a live
    loop is deciding from a book that is not the account's. File-only, like every check here."""
    from . import livepositions as _lp

    if not in_session:
        return []
    state = _lp.read_state()
    if not state:
        return []
    try:
        at = datetime.fromisoformat(str(state.get("generated_at")))
        age = (datetime.now(timezone.utc) - at).total_seconds()
    except (TypeError, ValueError):
        return []
    if age > _LIVE_POSITIONS_FRESH_SECONDS:
        return []
    verdict = state.get("verdict")
    if verdict == _lp.MISMATCH:
        lines = [
            f"{a['account']} ({', '.join(a.get('modules') or [])}): "
            + "; ".join(_lp.describe(d) for d in a.get("confirmed") or [])
            for a in state.get("accounts") or []
            if a.get("confirmed")
        ]
        return [
            Finding(
                "live_positions",
                CRITICAL,
                "Broker positions do not match the live ledger",
                " | ".join(lines)
                + " -- seen on two checks running. Find the fill or close the ledger missed before the "
                "next entry; `run.py live-positions` re-checks.",
            )
        ]
    if verdict == _lp.UNKNOWN:
        return [
            Finding(
                "live_positions",
                WARN,
                "Live positions could not be checked",
                "; ".join(state.get("unknown") or []) or "unknown",
            )
        ]
    if verdict in (_lp.MATCH, _lp.SETTLING):
        return [Finding("live_positions", OK, "Live positions match the ledger", str(verdict))]
    return []


# A daily or monthly job's failure or miss stays news for a day; after that the next scheduled run
# is the one to judge.
_FIXED_JOB_LOOKBACK_SECONDS = 24 * 3600


def _failed_steps(st: dict[str, Any]) -> list[dict[str, Any]]:
    """The failed steps in a pipeline's registry row; none for any other job."""
    steps = (st.get("steps") or {}).get("steps") if isinstance(st.get("steps"), dict) else None
    return [s for s in steps or [] if s.get("status") == "failed"]


def _step_announced(step: dict[str, Any]) -> bool:
    """Whether a failed step sends its own alert (`jobspec.NOTIFIES_OWN_FAILURE`). One that never started
    (127) said nothing."""
    return step.get("exit_code") != 127 and jobspec.notifies_own_failure(str(step.get("id")))


def _said_exit(code: Any, word: Any) -> str:
    return f"exit {code}, {word}" if word and word != "failed" else f"exit {code}"


def _failed_pipeline_step(st: dict[str, Any]) -> dict[str, Any] | None:
    """The step a pipeline's registry row says failed (`pipeline.summary`): the one that stopped the
    last run, else the first that failed; None for any other job or a run with no failed step. A step
    that sends its own alert is named only when no other failed."""
    failed = _failed_steps(st)
    if not failed:
        return None
    failed = [s for s in failed if not _step_announced(s)] or failed
    wanted = st["steps"].get("failed_step")
    return next((s for s in failed if s.get("id") == wanted), failed[0])


def _fixed_time_job_findings(jobs: dict[str, dict[str, Any]], now: datetime) -> list[Finding]:
    """Daily and monthly jobs that FAILED (non-zero exit, no retry left) or were MISSED (their window
    closed before they could start) in the last day. Pure over the registry rows.

    The supervisor has always recorded both and told no one (2026-10-08): a nightly fetch could fail
    or never run for days with only the console's job table to show it. A failure with a retry still
    pending (`RETRY_ON_FAILURE` cleared its fire stamp) is not news yet; a job that alerts on its own
    failure (`jobspec.NOTIFIES_OWN_FAILURE`, and `MISS_WATCHED_ELSEWHERE` for a miss) is not repeated,
    nor is a pipeline whose failed steps all do; a stop someone asked for is not a failure, and neither
    is data lost for good (`state/data-gaps.json`)."""
    now_utc = now.astimezone(timezone.utc)

    def recent(stamp) -> bool:
        try:
            at = datetime.fromisoformat(str(stamp))
        except (TypeError, ValueError):
            return False
        if at.tzinfo is None:
            at = at.replace(tzinfo=timezone.utc)
        return 0 <= (now_utc - at).total_seconds() <= _FIXED_JOB_LOOKBACK_SECONDS

    missed, failed, missed_ids, failed_ids = [], [], [], []
    for jid, st in sorted(jobs.items()):
        if st.get("kind") not in (jobspec.KIND_DAILY, jobspec.KIND_MONTHLY) or not st.get("enabled", True):
            continue
        if st.get("held") or st.get("running_pid"):
            continue
        if st.get("missed") and recent(st["missed"]) and jid not in jobspec.MISS_WATCHED_ELSEWHERE:
            missed.append(jid)
            missed_ids.append(f"{jid}@{st['missed']}")
            continue
        code = st.get("last_exit_code")
        retry_pending = not (st.get("last_fire_day") or st.get("last_fire_month"))
        steps = _failed_steps(st)
        own = jobspec.notifies_own_failure(jid) or (bool(steps) and all(_step_announced(s) for s in steps))
        if (
            code not in (0, None)
            and not st.get("last_exit_requested")
            and not retry_pending
            and not own
            and st.get("last_exit_class") != exitcodes.CLASSES[exitcodes.EXIT_LOST]
            and recent(st.get("last_exit_at"))
        ):
            said = (str(st.get("last_error") or "").strip().splitlines() or [""])[-1][:120]
            stop = _failed_pipeline_step(st)
            if stop:
                # A pipeline names the step that failed, with that step's own exit code.
                shown = _said_exit(stop.get("exit_code"), stop.get("class"))
                failed.append(f"{jid} step {stop['id']} ({shown}{': ' + said if said else ''})")
            else:
                shown = _said_exit(code, st.get("last_exit_class"))
                failed.append(f"{jid} ({shown}{': ' + said if said else ''})")
            failed_ids.append(f"{jid}@{st.get('last_exit_at')}")
    # One finding per kind, not per job: after an outage every window of the day closes at once, and
    # twenty-six separate warnings bury the one that matters.
    # An empty list is an OK finding, not no finding: that is what lets the notifier say "cleared"
    # once, instead of leaving the warning's state behind with nothing ever announcing the end.
    findings = []
    if failed:
        findings.append(
            Finding(
                "jobs.failed",
                WARN,
                f"{len(failed)} scheduled job(s) failed",
                _first_few(failed, sep="; ") + ". logs/supervisor.log has the runs.",
                members=tuple(failed_ids),
            )
        )
    else:
        findings.append(Finding("jobs.failed", OK, "Scheduled job failures", "none in the last day"))
    if missed:
        findings.append(
            Finding(
                "jobs.missed",
                WARN,
                f"{len(missed)} scheduled job(s) did not run",
                f"{_first_few(missed)}. Their windows closed before they could start (machine off, "
                "network down, or held); `run.py ps` lists them.",
                members=tuple(missed_ids),
            )
        )
    else:
        findings.append(Finding("jobs.missed", OK, "Missed scheduled jobs", "none in the last day"))
    return findings


def _first_few(items: list[str], n: int = 8, sep: str = ", ") -> str:
    """The first `n` items and how many more -- a list a person can read on a phone."""
    head = sep.join(items[:n])
    return head + (f" and {len(items) - n} more" if len(items) > n else "")


def _check_fixed_time_jobs(now: datetime) -> list[Finding]:
    from . import supersnap

    return _fixed_time_job_findings(supersnap.all_job_states(), now)


def _research_queue_findings(found: dict | None, quiet: list[tuple[dict, str]] = ()) -> list[Finding]:
    """The research queue's rows that need someone (`researchqueue.attention`): failures nothing has
    fixed, retried or dismissed, and rows held behind a prerequisite. One member per row, so it is
    posted again only when a new row joins and says all-clear once when the list empties. Nothing
    when there is no reading: `_check_research_queue` says so itself. A failed row carries the first
    line of its note, since the runner sends no notice of its own. Each row is named by its study's
    title (`hypotheses.shown`); a prerequisite named in why a row is held keeps its `study/step`,
    the name `--after` takes. A running row in `quiet` (`researchqueue.quiet`) has reported nothing
    for the stall time: a long stretch its script does not count."""
    if found is None:
        return []

    def why_failed(r: dict) -> str:
        said = (str(r.get("note") or "").strip().splitlines() or [""])[0][:120]
        return f": {said}" if said else ""

    from . import hypotheses

    known = hypotheses.names() if found["failed"] or found["held"] or quiet else {}
    rows = [
        (f"failed:{r['id']}", f"{hypotheses.shown(r, known)} {r['status']} (task {r['id']}){why_failed(r)}")
        for r in found["failed"]
    ]
    rows += [
        (f"held:{r['id']}", f"{hypotheses.shown(r, known)} held (task {r['id']}): {why}")
        for r, why in found["held"]
    ]
    rows += [
        (
            f"quiet:{r['id']}",
            f"{hypotheses.shown(r, known)} running (task {r['id']}) but {why}: a stretch its script does "
            "not report (core.progress)",
        )
        for r, why in quiet
    ]
    from . import studyautoqueue

    # A declared study the auto-queue job could not queue (#1766): it waits on someone as surely.
    rows += [
        (f"unqueued:{h['study']}", f"{h['study']} not queued by itself: {h['why']}")
        for h in studyautoqueue.held()
    ]
    why = studyautoqueue.paused()
    if why:
        rows.append(("unqueued:paused", f"declared studies are not queued by themselves: {why}"))
    if not rows:
        return [Finding("research.queue", OK, "Research queue", "nothing failed or held")]
    return [
        Finding(
            "research.queue",
            WARN,
            f"{len(rows)} research task(s) need someone",
            _first_few([line for _, line in rows], sep="; ")
            + ". `run.py queue-list` has each row's log; `queue-retry --task-id N` runs a failed one again; "
            '`queue-dismiss --task-id N --why "..."` sets it aside.',
            members=tuple(member for member, _ in rows),
        )
    ]


#: How long the check waits before reading a queue that did not open a second time.
_QUEUE_REREAD_SECONDS = 2.0


def _pause(seconds: float) -> None:
    import time

    time.sleep(seconds)


def _check_research_queue(again: bool = True) -> list[Finding]:
    """The standing list, and whether it could be read at all. The list is the only voice a failed or
    held research task has, so a queue that is there and cannot be read is a finding of its own
    (`research.queue.read`), never silence; no queue yet is nothing to say. `again=False` reads once
    and does not wait: for a caller that reports what it sees now and is asked again soon (doctor)."""
    from . import researchqueue

    found, fault, quiet = None, "", []
    try:
        if not researchqueue.db_path().exists():
            return []
        quiet = researchqueue.quiet()
        found = researchqueue.attention()
        if found is None and again:
            # A table that did not open is read once more, a moment on, before saying so: a writer
            # in the middle of a commit is over by then.
            _pause(_QUEUE_REREAD_SECONDS)
            found = researchqueue.attention()
    except Exception as exc:  # a fault in the reading itself, named so it is not taken for a lock
        fault = f" ({type(exc).__name__}: {exc})"
    if found is None:
        return [
            Finding(
                "research.queue.read",
                WARN,
                "The research queue could not be read",
                f"state/research_queue.db is there but was not read{fault}: a failed or held research "
                "task would go unsaid until it is. `run.py queue-list` reads it the long way.",
            )
        ]
    return [
        *_research_queue_findings(found, quiet),
        Finding("research.queue.read", OK, "Research queue read", "the queue's table opens"),
    ]


def _check_holds() -> list[Finding]:
    """Everything stopped on purpose (`run.py stop`). Listed at OK -- a stop someone asked for is not
    news, and alarming on it is what this replaced -- until it outlives `_HOLD_FORGOTTEN_HOURS`, when
    a forgotten stop could cost a session nobody meant to skip."""
    held = _holds.all_holds()
    if not held:
        return []
    now = datetime.now(timezone.utc).timestamp()  # `time` here is datetime.time, not the module
    stale = []
    for name, h in held.items():
        try:
            if now - float(h.get("at")) > _HOLD_FORGOTTEN_HOURS * 3600:
                stale.append(name)
        except (TypeError, ValueError):
            stale.append(name)
    listed = "; ".join(_holds.describe(n, h) for n, h in sorted(held.items()))
    if stale:
        return [
            Finding(
                "holds",
                WARN,
                f"Stopped for over {_HOLD_FORGOTTEN_HOURS}h: {', '.join(sorted(stale))}",
                f"{listed}. `run.py start <name>` resumes one; `install` resumes all.",
            )
        ]
    return [Finding("holds", OK, "Stopped on purpose", listed)]


def _check_kill_latches() -> list[Finding]:
    """A live arm its written kill criteria blocked (B1, `core.killcriteria`). CRITICAL for as long as
    the latch stands: the arm opens nothing until a person reviews it and clears the latch."""
    from cherrypick.core import killcriteria as _kill
    from cherrypick.core.auth import accountnames as _names

    findings = []
    for path in sorted((core_home.state_dir() / "kill").glob("*.json")):
        if _names.is_paper_key(path.stem):
            continue  # a paper pair's: it blocks that pair alone, and its own status says so
        held = _kill.latched(path.stem) or {}
        findings.append(
            Finding(
                f"kill.{path.stem}",
                CRITICAL,
                f"{path.stem} live arm {held.get('arm', '?')} blocked by its kill criteria",
                f"{'; '.join(held.get('reasons') or [])} (since {held.get('at', '?')}). Entries only; "
                "nothing was closed. Review, then "
                f"`python -m cherrypick.core.killcriteria clear --module {path.stem}`.",
            )
        )
    return findings


def _check_services(cfg: dict[str, Any]) -> list[Finding]:
    """Keep the generic background services (e.g. the gex spot-trail recorder) alive: check each one's
    `status_argv` and, if down and `auto_restart`, relaunch it detached. Benign, non-trading remediation
    — the same shape as the streamer's keep-alive. Not session-gated: a service says on its own whether
    it should be up (the recorder is cheap to run all day)."""
    findings: list[Finding] = []
    for svc in cfgmod.enabled_services(cfg):
        sid = svc["id"]
        root = cfgmod.module_root(svc, sid)
        held = _holds.is_held(sid)
        if held:  # stopped on purpose: neither restarted nor alarmed on (see _check_streamer_health)
            findings.append(
                Finding(f"service.{sid}", OK, sid, f"stopped on purpose: {_holds.describe(sid, held)}")
            )
            continue
        if not root.exists():
            msg = f"not found at {cfgmod.portable_path(root)}"
            findings.append(Finding(f"service.{sid}", WARN, f"{sid} checkout missing", msg))
            continue
        running, status, unread = _read_daemon_status(root, svc["status_argv"])
        if running is False and svc.get("auto_restart"):
            started = _start_and_stamp(sid, root, svc)
            findings.append(
                Finding(
                    f"service.{sid}",
                    WARN,
                    f"{sid} was down — restarted" if started else f"{sid} down — restart failed",
                    "Auto-restart issued." if started else "Could not launch service.",
                )
            )
        elif running is False:
            findings.append(
                Finding(f"service.{sid}", WARN, f"{sid} down", "Service not running (auto_restart off).")
            )
        elif running is None:
            findings.append(
                Finding(
                    f"service.{sid}",
                    WARN,
                    f"{sid} status unknown",
                    f"{unread} Not restarted: it may be running. The next check asks again.",
                )
            )
        elif status.get("stalled") is True:
            # Alive but wedged: the service's own published heartbeat went silent (see the gex
            # recorder's status contract). A pid check cannot see this — the 2026-07-23 shape with a
            # different cause — and a plain start would lose to the wedged pid's single-instance
            # lock, so the remedy is the stale-config recycle: stop, then start. Same auto_restart
            # gate as every other touch.
            age = status.get("heartbeat_age_seconds")
            silent = f"heartbeat silent {int(age)}s" if isinstance(age, (int, float)) else "heartbeat silent"
            if svc.get("auto_restart"):
                stopped = _stop_streamer(root, svc)
                started = _start_and_stamp(sid, root, svc) if stopped else False
                findings.append(
                    Finding(
                        f"service.{sid}",
                        WARN,
                        f"{sid} stalled — recycled" if started else f"{sid} stalled — recycle failed",
                        f"Process alive but {silent}; "
                        + (
                            "stopped and relaunched."
                            if started
                            else f"the {'restart' if stopped else 'stop'} failed and it is still wedged."
                        ),
                    )
                )
            else:
                findings.append(
                    Finding(
                        f"service.{sid}",
                        WARN,
                        f"{sid} stalled",
                        f"Process alive but {silent}; auto_restart is off, so recycle it by hand.",
                    )
                )
        else:
            findings.append(_recycle_if_stale(svc, root, sid))
    return findings


def _recycle_if_stale(svc: dict[str, Any], root: Path, sid: str) -> Finding:
    """A service that is UP but running config from before the last edit gets stopped and started so
    it re-reads. See servicecfg: liveness cannot see this, because nothing is wrong with the process.

    Gated on `auto_restart` — the same permission that lets the watchdog relaunch a service that is
    down. A service the orchestrator may not restart is not one it may recycle either, so a service
    with `auto_restart` off is only reported, never touched.
    """
    try:
        state = servicecfg.staleness(svc, root, sid)
    except Exception:  # a stale-check hiccup must never fail the tick
        return Finding(f"service.{sid}", OK, sid, "running")

    if state["adopt"]:
        # First sighting: record what it is running now so the NEXT change is catchable. Nothing is
        # restarted — with no prior stamp there is no evidence of staleness, only the absence of it.
        servicecfg.write_stamp(sid, state["hash"], state["source"])
        return Finding(f"service.{sid}", OK, sid, "running")
    if not state["stale"]:
        return Finding(f"service.{sid}", OK, sid, "running")

    where = state.get("source") or "service entry"
    if not svc.get("auto_restart"):
        return Finding(
            f"service.{sid}",
            WARN,
            f"{sid} running stale config",
            f"Config changed since launch ({where}); auto_restart is off, so restart it by hand.",
        )

    stopped = _stop_streamer(root, svc)
    started = _start_streamer(root, svc["start_argv"]) if stopped else False
    if started:
        # Stamp only the config the NEW process actually launched with. Stamping a failed recycle
        # would mark the stale process as current and never try again.
        servicecfg.write_stamp(sid, state["hash"], state["source"])
        return Finding(
            f"service.{sid}",
            WARN,
            f"{sid} recycled onto new config",
            f"Config changed since launch ({where}); stopped and restarted so it re-reads.",
        )
    return Finding(
        f"service.{sid}",
        WARN,
        f"{sid} stale config — recycle failed",
        f"Config changed since launch ({where}) but the {'restart' if stopped else 'stop'} failed; "
        "it is still running the old config.",
    )


def _delivered(results: Any) -> bool:
    """`notify.delivered`, tolerant of a test double that returns nothing (counted as delivered)."""
    from cherrypick.notify import delivered

    return delivered(results) if isinstance(results, dict) else True


# Pushes that all failed over this window, with at least this many tries, mean delivery is broken.
_DELIVERY_WINDOW_SECONDS = 2 * 3600
_DELIVERY_MIN_FAILURES = 3


# What a push channel's secret is called in a finding. Every name in PUSH_CHANNELS is checked; one
# missing here just reads "secret". The keys stay `notify.<ch>_webhook` for the URL channels (their
# history in watchdog state) and `notify.telegram_unconfigured` for telegram.
_SECRET_NOUN = {"telegram": "bot token and chat ID"}


def _delivery_findings(
    cfg_channels: list[str], sent: list[dict[str, Any]], push_secret_state
) -> list[Finding]:
    """Is notification delivery itself working? Pure over the outbound record and a secret probe.
    - a configured push channel with no secret stored: every push to it is skipped, and skipped
      pushes are not even recorded -- the one failure the outbound record cannot show;
    - a keyring that could not be read is said as that, not as a missing secret (re-entering a
      secret that is fine is the wrong fix);
    - every recorded push in the window failed (at least `_DELIVERY_MIN_FAILURES`): the webhook is
      revoked, the bot is dead, the service is down, or the network is.

    `cfg_channels` is every channel ANY push route names (alerts, trade fills, digest), and
    `push_secret_state(ch)` answers `notify.secrets.state`: "set", "not set" or "keyring unavailable"."""
    from cherrypick.notify.secrets import PUSH_CHANNELS, SET, UNAVAILABLE

    findings = []
    for ch in PUSH_CHANNELS:
        if ch not in cfg_channels:
            continue
        st = push_secret_state(ch)
        if st == SET:
            continue
        key = "notify.telegram_unconfigured" if ch == "telegram" else f"notify.{ch}_webhook"
        noun = _SECRET_NOUN.get(ch, "webhook")
        if st == UNAVAILABLE:
            findings.append(
                Finding(
                    key,
                    WARN,
                    f"{ch} secret could not be read: the OS keyring is unavailable",
                    f"{ch} pushes are skipped until it answers. Nothing needs re-entering.",
                )
            )
            continue
        findings.append(
            Finding(
                key,
                WARN,
                f"{ch} is a notification channel but has no {noun}",
                f"every {ch} push is skipped. `run.py secrets-set --channel {ch}` stores it.",
            )
        )
    by_channel: dict[str, list[dict[str, Any]]] = {}
    for e in sent:
        if e.get("channel") in PUSH_CHANNELS:
            by_channel.setdefault(e["channel"], []).append(e)
    for ch, entries in sorted(by_channel.items()):
        if len(entries) >= _DELIVERY_MIN_FAILURES and not any(e.get("ok") for e in entries):
            last = entries[-1]
            findings.append(
                Finding(
                    f"notify.{ch}_failing",
                    WARN,
                    f"{ch} pushes are failing",
                    f"all {len(entries)} {ch} posts in the last {_DELIVERY_WINDOW_SECONDS // 3600} h failed "
                    f"(last: {last.get('status') or ''} {last.get('error') or ''}). Alerts are reaching the "
                    "log and any other channel only. `run.py notify-test` tries every channel.",
                )
            )
    return findings


def _disk_finding(
    free_bytes: int, total_bytes: int, warn_gb: float, critical_gb: float, where: str
) -> Finding:
    """Free space on the suite's home drive (2026-10-08 audit: nothing watched it). A full disk stops
    every ledger write, the backup and the logs at once -- and the log floor of every alert with them."""
    free_gb = free_bytes / 1024**3
    detail = f"{free_gb:.1f} GB free of {total_bytes / 1024**3:.0f} GB on {where}"
    if free_gb < critical_gb:
        return Finding("disk.free", CRITICAL, "Disk almost full", f"{detail}: ledgers and logs fail next.")
    if free_gb < warn_gb:
        return Finding("disk.free", WARN, "Disk space low", f"{detail} (warns under {warn_gb:g} GB).")
    return Finding("disk.free", OK, "Disk space", detail)


def _check_disk_space(cfg: dict[str, Any]) -> list[Finding]:
    import shutil

    ds = cfg.get("disk_space") or {}
    where = core_home.home()
    try:
        usage = shutil.disk_usage(where)
    except OSError:
        return []
    return [
        _disk_finding(
            usage.free, usage.total, float(ds.get("warn_gb", 10)), float(ds.get("critical_gb", 2)), str(where)
        )
    ]


_SNAPSHOT_VERSION_RE = re.compile(rb'"snapshot_version"\s*:\s*(\d+)')


def _snapshot_version(path: Path) -> int | None:
    """A stored manage snapshot's version, read off the file's head (it is the first key, and the
    file runs to megabytes); the whole file only when the head does not carry it."""
    try:
        with path.open("rb") as fh:
            m = _SNAPSHOT_VERSION_RE.search(fh.read(512))
        if m:
            return int(m.group(1))
        value = json.loads(path.read_text(encoding="utf-8")).get("snapshot_version")
        return int(value) if value is not None else None
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def _refreshed_at(today: str) -> datetime | None:
    """When the quotes of today's refreshed income lists were taken, None without a complete list."""
    path = core_home.data_dir("technicals", env="TECHNICALS_DATA_DIR") / "income-lists" / "intraday"
    doc = _read_json_file(path / f"{today}.json") or {}
    if not doc.get("chain_complete"):
        return None
    try:
        return datetime.fromisoformat(str(doc.get("chain_taken_at")))
    except ValueError:
        return None


def _check_income_refresh(cfg: dict[str, Any], now: datetime) -> list[Finding]:
    """WARN when the last two refreshes of the income lists that were due today (`report-income-refresh`)
    both used up their catch-up and no list has been built from quotes taken since the earlier of them was
    due. One refresh that fails or never starts is not news: the page keeps the last list with its time,
    and the next one is an hour away. The job's failures and misses are reported nowhere else.

    Posted once a day (`members`), and OK only when a refresh did land, so that "Recovered" is never said
    of a day that just ended. Otherwise there is no finding: while the job is off, outside the measuring
    window, and from the recorded run on (`income_chains_at`), when that day's own list takes over. A time
    whose catch-up was over before the job was switched on is not counted (`enabled_since`)."""
    mr = cfgmod.market_report_settings(cfg)
    times = jobspec.income_refresh_times(mr)
    if not times:
        return []

    def at(hhmm: str) -> datetime:
        h, m = jobspec._hhmm(hhmm)
        return now.replace(hour=h, minute=m, second=0, microsecond=0)

    close = timeutil.session_close(now)
    ends = now.replace(hour=close.hour, minute=close.minute, second=0, microsecond=0) - timedelta(minutes=30)
    if not core_calendar.is_trading_day(now.date()) or not (
        at("10:00") <= now < min(at(str(mr["income_chains_at"])), ends)
    ):
        return []
    catchup = timedelta(minutes=jobspec.CATCHUP_MINUTES["report-income-refresh"])
    came_on = jobspec._stamp_time((_supervisor_job("report-income-refresh") or {}).get("enabled_since"))
    due = [t for t in map(at, times) if came_on is None or t + catchup > came_on]
    over = [t for t in due if t + catchup <= now][-2:]
    taken = _refreshed_at(now.date().isoformat())
    key, title = "screeners.refresh", "Income list refresh"
    clock = f"{taken.astimezone(now.tzinfo):%H:%M} ET" if taken else None
    if len(over) == 2 and (taken is None or taken < over[0]):
        have = f"quotes from {clock}" if clock else "the last recorded list"
        return [
            Finding(
                key,
                WARN,
                title,
                f"the {over[0]:%H:%M} and {over[1]:%H:%M} ET refreshes of the income lists brought nothing "
                f"new: the Screeners page still shows {have}. logs/supervisor.log has the runs of "
                "report-income-refresh.",
                members=(now.date().isoformat(),),
            )
        ]
    return [Finding(key, OK, title, f"the quotes are from {clock}")] if clock else []


def _check_manage_snapshot(cfg: dict[str, Any]) -> list[Finding]:
    """WARN while the newest manage snapshot was taken by older code than is installed: a merge that
    raises SNAPSHOT_VERSION lands after the day's last run, and until the next one the views that need
    the new fields read empty (2026-10-20: a v11 snapshot under v14 code left wheel and PMCC blank with
    only a field-level note). No broker read is made here -- the next scheduled run takes the fresh
    snapshot; this says why the tabs are thin until it does. The console's manage tabs show this
    finding as their banner. Off while manage is."""
    from . import managesnap

    if not cfgmod.manage_settings(cfg)["enabled"]:
        return []
    found = sorted(core_home.data_dir("manage", env="MANAGE_DATA_DIR").glob("snapshot-*.json"))
    if not found:
        return []
    latest = found[-1]
    version, code = _snapshot_version(latest), managesnap.SNAPSHOT_VERSION
    session = latest.stem.removeprefix("snapshot-")
    title = "manage snapshot version"
    if version is None:
        return [Finding("manage.snapshot_version", WARN, title, f"the {session} snapshot states no version")]
    if version < code:
        return [
            Finding(
                "manage.snapshot_version",
                WARN,
                title,
                f"the {session} snapshot is v{version} and the installed code takes v{code}: views that "
                "need the newer fields read empty until the next scheduled manage run takes a fresh one",
            )
        ]
    return [Finding("manage.snapshot_version", OK, title, f"the {session} snapshot is v{version}, current")]


def _check_config_health() -> list[Finding]:
    """CRITICAL while `config.json` cannot be parsed: the suite is running on the last good copy, so
    no edit made since then is in effect -- including the one that broke it (2026-10-08 audit)."""
    marker = util.read_json(cfgmod.broken_marker_path(), default=None)
    if not marker:
        return []
    return [
        Finding(
            "config.unreadable",
            CRITICAL,
            "config.json is unreadable -- running on the last good copy",
            f"{marker.get('path')}: {marker.get('error')} (noticed {marker.get('noticed_at')}). Every job "
            f"is using {marker.get('running_on')}, so changes since it was saved are NOT in effect. "
            "Fix the file (`run.py config-backup` keeps history if enabled); the warning clears on the "
            "first good read.",
        )
    ]


def _check_notify_delivery(cfg: dict[str, Any]) -> list[Finding]:
    from cherrypick.notify import notifier as _notifier
    from cherrypick.notify import secrets as _secrets

    since = (datetime.now(timezone.utc) - timedelta(seconds=_DELIVERY_WINDOW_SECONDS)).isoformat()
    try:
        sent = _notifier.read_outbound(since=since)
    except OSError:
        sent = []
    # Every route a push can take, not just the alert list: a channel named only in trade_channels
    # (or the digest's) with no secret skips every fill push without a trace.
    notify_cfg = cfg.get("notify") or {}
    channels = {
        *(notify_cfg.get("channels") or []),
        *(notify_cfg.get("trade_channels") or []),
        *cfgmod.status_digest_settings(cfg)["channels"],
    }
    return _delivery_findings(sorted(channels), sent, _secrets.state)


def _add_broker_status(cfg: dict[str, Any], findings: list[Finding], now: datetime | None = None) -> None:
    """Say in each alert about a broker what that broker's status page last reported.

    Read from the file the `broker-status` job leaves; the tick never asks a page itself. A page that
    reports nothing is said only where no broker call succeeds, because there it points at our login or
    network; a stalled streamer has causes of its own."""
    try:
        state = util.read_json(cfgmod.STATE_DIR / _brokerstatus.STATE_NAME) or {}
        if not state:
            return
        now = now or datetime.now(timezone.utc)
        labels = set(cfgmod.streamer_specs(cfg))
        health = _brokerstatus.health_records()
        for f in findings:
            live = f.key.endswith(".live_broker")
            unreachable = live or f.key in {f"{x}.reconnects" for x in labels}
            if f.status == OK or not (unreachable or f.key in labels):
                continue
            # A streamer has no contact record and is tastytrade's, the default.
            broker = _brokerstatus.broker_of(health.get(f.key.removesuffix(".live_broker")) if live else None)
            said = _brokerstatus.note(broker, state.get(broker) or {}, now, say_clear=unreachable)
            if said:
                f.message = f"{f.message} {said}"
    except Exception:  # noqa: BLE001 -- a missing sentence must never cost the alert
        pass


def _process_notifications(
    findings: list[Finding], notifier: Notifier, renotify_minutes: int, now: datetime | None = None
) -> None:
    state = _load_state()
    now = now or datetime.now(timezone.utc)
    for f in findings:
        prev = state.get(f.key)
        if f.status in (WARN, CRITICAL):
            last_notified = prev and prev.get("last_notified")
            elapsed_ok = True
            if prev and prev.get("status") == f.status and last_notified:
                try:
                    elapsed_ok = (
                        now - datetime.fromisoformat(last_notified)
                    ).total_seconds() >= renotify_minutes * 60
                except ValueError:
                    elapsed_ok = True
            changed = (prev is None) or (prev.get("status") != f.status)
            told = set((prev or {}).get("members_told") or ())
            if f.members and prev and prev.get("last_notified") and "members_told" not in prev:
                told = set(f.members)  # state saved before members existed: already announced
            if f.members:
                # A list of incidents (2026-10-09): re-announced when one joins, never on the clock.
                # After an outage the list only shrinks through the day as jobs run again, and an
                # hourly repost of the shrinking list read as a new problem each time.
                elapsed_ok = bool(set(f.members) - told) or not (prev and prev.get("last_notified"))
            if changed or elapsed_ok:
                sent = _delivered(notifier.notify(f.status, f.key, f.title, f.message))
                # Stamped as notified only when a push landed (2026-10-08): a failed one is tried
                # again next tick rather than waiting out `renotify_minutes` -- or forever.
                state[f.key] = {
                    "status": f.status,
                    "first_seen": (prev or {}).get("first_seen", now.isoformat()),
                    "last_notified": now.isoformat() if sent else None,
                }
                if f.members:
                    state[f.key]["members_told"] = sorted(set(f.members) if sent else told)
            else:
                state[f.key] = {**prev, "status": f.status}
                if f.members:  # saved even unchanged: an adopted pre-upgrade list must stick
                    state[f.key]["members_told"] = sorted(told)
        else:  # OK
            if prev and prev.get("status") in (WARN, CRITICAL):
                if not _delivered(notifier.notify("INFO", f.key, f"Recovered: {f.title}", f.message)):
                    continue  # keep the entry: the recovery is announced again next tick
            state.pop(f.key, None)
    _save_state(state)


# --------------------------------------------------------------------------- entrypoint
def run_streamer_health(cfg: dict[str, Any] | None = None, *, require_enabled: bool = True) -> dict[str, Any]:
    """The dedicated producer check: streamer liveness only, on its own tight cadence.

    Under the supervisor this runs as the `streamer-health` job — every 60s across the whole
    session (09:00–16:00 ET, trading days), which is strictly broader than the pre-open window the
    old `cherrypick-preopen` task covered. The reasons that task existed all survive here: don't
    multiply the full 10-minute tick's work (module checks, dashboard render, EOD triggers) to
    protect streamer liveness; a streamer that died overnight must be caught before the 09:30–09:35
    opening range, which cannot be reconstructed once missed and needs the 240s settling window
    before quotes are trustworthy again.

    It reuses `_check_streamer_health` rather than copying it: that function carries the 2026-07-20
    silence-restart lesson (a live-but-quiet socket reporting running=true), and a second copy would
    drift from it. Findings go through the same notify path, so a failure here alerts exactly like
    any other. Writes no heartbeat — the full tick owns that, and a second writer would make
    "when did the watchdog last run" ambiguous.
    """
    cfg = cfgmod.load_config() if cfg is None else cfg
    if require_enabled:
        sh = (cfg.get("watchdog", {}) or {}).get("streamer_health", {}) or {}
        if not sh.get("enabled", True):
            return {"ok": True, "skipped": "streamer-health not enabled"}

    tz = cfg.get("timezone", "America/New_York")
    now = timeutil.now_et(tz)
    if not timeutil.is_trading_day(now, timeutil.load_holidays()):
        # Run by hand, or by a scheduler without a day-of-week filter, weekends and holidays
        # reach here and stop here.
        return {"ok": True, "skipped": "not a trading day"}

    findings: list[Finding] = []
    for label, spec in cfgmod.streamer_specs(cfg).items():
        root = cfgmod.module_root(spec, "streamer")
        if root.exists():
            with _streamrequests.instance(spec.get("instance")):
                findings += _check_streamer_health(label, root, spec)

    if not findings:
        return {"ok": True, "skipped": "no streamer configured"}

    overall = OK
    for f in findings:
        if _RANK[f.status] > _RANK[overall]:
            overall = f.status
    _add_broker_status(cfg, findings)
    _log_findings(findings, overall)
    notifier = Notifier(cfg.get("notify"))
    renotify = cfg.get("watchdog", {}).get("renotify_minutes", 60)
    _process_notifications(findings, notifier, renotify)
    return {
        "ok": True,
        "overall": overall,
        "findings": [{"key": f.key, "status": f.status, "title": f.title} for f in findings],
    }


def run(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfgmod.load_config() if cfg is None else cfg  # an explicit {} must stay {}, not fall back
    tz = cfg.get("timezone", "America/New_York")
    holidays = timeutil.load_holidays()
    now = timeutil.now_et(tz)
    in_session = timeutil.is_session_window(now, holidays)
    is_trading = timeutil.is_trading_day(now, holidays)

    ea_cfg = cfg.get("eval_activity", {})
    ea_settings = {
        "window_minutes": ea_cfg.get("window_minutes", 30),
        "stale_minutes": ea_cfg.get("stale_minutes", 10),
        "error_fraction": ea_cfg.get("error_fraction", 0.5),
    }

    findings: list[Finding] = []
    for name, mcfg in cfgmod.enabled_modules(cfg).items():
        kind = mcfg.get("paper", {}).get("kind")
        try:
            if kind == "self_healing":
                findings += _check_meic(name, mcfg, in_session)
                findings += _check_settlement(name, mcfg, now, is_trading)
                findings += _check_eval_activity(name, mcfg, now, in_session, ea_settings)
            elif kind == "cherrypick_scheduled":
                findings += _check_earnings(name, mcfg, now, is_trading)
            # Any kind, any day, any hour: a config the loop would refuse shows before it is needed.
            findings += _check_config_loads(name, mcfg, now)
            # The live-loop check is kind-independent: any module may declare a `live` block.
            findings += _check_live(name, mcfg, now, in_session)
            # ...and once more for each further live account the module trades (`live_accounts`).
            if (mcfg.get("live") or {}).get("task_name"):
                for login in cfgmod.live_accounts(cfg, name):
                    findings += _check_live(name, mcfg, now, in_session, login=login)
        except Exception as exc:
            findings.append(
                Finding(
                    f"{name}.error",
                    CRITICAL,
                    f"Watchdog check failed for {name}",
                    f"{type(exc).__name__}: {exc}",
                )
            )

    try:
        findings += _standing_arms_of_disabled_modules(cfg)
    except Exception as exc:
        findings.append(
            Finding(
                "live_standing.error",
                CRITICAL,
                "Standing-arm check failed",
                f"{type(exc).__name__}: {exc}",
            )
        )

    try:
        findings += _check_quarter_end_live(cfg, now)
    except Exception as exc:
        findings.append(
            Finding(
                "live_quarter_end.error",
                WARN,
                "Quarter-end live check failed",
                f"{type(exc).__name__}: {exc}",
            )
        )

    # The supervisor + its anchor task (skips itself entirely on a pre-cutover box).
    try:
        findings += _check_supervisor(cfg)
    except Exception as exc:
        findings.append(
            Finding("supervisor.error", WARN, "Supervisor check failed", f"{type(exc).__name__}: {exc}")
        )

    # Jobs config derives that the running daemon has never heard of — invisible to every other
    # surface, because they enumerate the registry a stale supervisor wrote.
    try:
        findings += _check_job_registry_drift(cfg)
    except Exception as exc:
        findings.append(
            Finding(
                "supervisor.jobs_error",
                WARN,
                "Supervisor job-table check failed",
                f"{type(exc).__name__}: {exc}",
            )
        )

    # The console: the suite's only read surface, and the one resident job with no other artifact
    # (paper writes, a log) whose staleness would catch it if its restart loop got stuck.
    try:
        findings += _check_console(cfg)
    except Exception as exc:
        findings.append(
            Finding("console.error", WARN, "Console check failed", f"{type(exc).__name__}: {exc}")
        )

    # Every resident job's restart churn and self-stops. A module's freshness check cannot backstop
    # these -- a restart loop's own writes keep the paper DB looking fresh -- which is exactly how
    # 107 restarts in a session went unreported.
    try:
        findings += _check_resident_health(cfg)
    except Exception as exc:
        findings.append(
            Finding("resident.error", WARN, "Resident job check failed", f"{type(exc).__name__}: {exc}")
        )

    # Drift alert: report-driven paper-drawdown check (opt-in). Flows through the same notify path.
    findings += _check_drawdown(cfg)

    # Keep generic background services (e.g. the gex spot-trail recorder) alive.
    findings += _check_services(cfg)
    findings += _check_holds()
    findings += _check_kill_latches()
    findings += _check_live_positions(in_session)
    findings += _check_account_alerts(in_session)
    for login in cfgmod.broker_login_names(cfg)[1:]:
        findings += _check_account_alerts(in_session, login=login)
    findings += _check_fixed_time_jobs(now)
    findings += _check_research_queue()
    findings += _check_notify_delivery(cfg)
    findings += _check_config_health()
    findings += _check_disk_space(cfg)
    findings += _check_manage_snapshot(cfg)
    try:
        findings += _check_income_refresh(cfg, now)
    except Exception as exc:
        findings.append(
            Finding(
                "screeners.refresh", WARN, "Income list refresh check failed", f"{type(exc).__name__}: {exc}"
            )
        )
    try:
        findings += _check_duplicate_processes(cfg)
    except Exception as exc:
        findings.append(
            Finding(
                "duplicates.error", WARN, "Duplicate-process check failed", f"{type(exc).__name__}: {exc}"
            )
        )
    # Declared-cost check: the next expensive declaration should announce itself here rather than
    # at an open (see _check_subscription_budget).
    findings += _check_subscription_budget(cfg)
    # The data dependency that stops earnings silently (see _check_earnings_calendar).
    findings += _check_earnings_calendar(cfg)
    # Does the profile-bars store hold the last session for every symbol? The broker keeps only days
    # of minutes, so a quiet failure has a deadline (see _check_profile_bars).
    try:
        findings += _check_profile_bars(cfg, now)
    except Exception as exc:
        findings.append(
            Finding(
                "recording.profile_bars", WARN, "Profile bars check failed", f"{type(exc).__name__}: {exc}"
            )
        )
    # Did the recorder keep every series it owns for the last finished session? Its heartbeat cannot
    # say (see _check_recording_coverage).
    try:
        findings += _check_recording_coverage(cfg, now)
    except Exception as exc:
        findings.append(
            Finding(
                "recording.coverage", WARN, "Recording coverage check failed", f"{type(exc).__name__}: {exc}"
            )
        )
    # Are the stores a new study reads kept current? A refresh that stops says nothing by itself
    # (see _check_store_freshness).
    try:
        findings += _check_store_freshness(cfg, now)
    except Exception as exc:
        findings.append(
            Finding(
                "backtest.freshness", WARN, "Store freshness check failed", f"{type(exc).__name__}: {exc}"
            )
        )
    # The trade notifier runs below inside a bare except; its own state is the only trace of a
    # failure (see _check_trade_notify).
    try:
        findings += _check_trade_notify(cfg)
    except Exception as exc:
        findings.append(
            Finding(
                "trade_notify.check_error", WARN, "Trade-notify check failed", f"{type(exc).__name__}: {exc}"
            )
        )

    # Watchdog the standalone market-data producer (the top-level `streamer` block), the only one.
    # The streamer's own start (`streamer.session_start`, 2026-10-15): it may come up before the
    # 09:15 every other session check keys on, so quotes are warm well before the bell.
    streamer_start = timeutil.parse_hhmm((cfg.get("streamer") or {}).get("session_start"), timeutil.NEAR_OPEN)
    findings += _check_producer(
        cfg,
        timeutil.is_session_window(now, holidays, start=streamer_start),
        extended_hours=timeutil.in_extended_hours(now, holidays),
    )

    overall = OK
    for f in findings:
        if _RANK[f.status] > _RANK[overall]:
            overall = f.status

    _add_broker_status(cfg, findings)
    _log_findings(findings, overall)
    notifier = Notifier(cfg.get("notify"))
    renotify = cfg.get("watchdog", {}).get("renotify_minutes", 60)
    _process_notifications(findings, notifier, renotify)

    # Paper-trade entry/exit notifications — best-effort, independent of the health-alert path so a
    # trade-notify hiccup can never break the reliability check.
    try:
        from . import trade_notifier

        trade_notifier.run(cfg)
    except Exception:
        pass

    cfgmod.ensure_dirs()
    _HEARTBEAT.write_text(
        json.dumps(
            {
                "ts": _utcnow(),
                "et": now.isoformat(),
                "overall": overall,
                "in_session": in_session,
                "is_trading_day": is_trading,
                "findings": [asdict(f) for f in findings],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    return {"overall": overall, "findings": [asdict(f) for f in findings]}


if __name__ == "__main__":
    result = run()
    json.dump(result, sys.stdout, indent=2)
    print()
