"""doctor's process checks: more than one streamer on a cache, suite processes nothing accounts for,
and a process list it cannot read.

On 2026-12-23 six copies of one streamer ran on one cache, each restart leaving the last behind, and
nothing said so until the cache locked. These read the OS process list (`watchdog._list_processes`)
and compare it with what the suite believes is running. Report-only: doctor stops nothing.

A process belongs to a job or streamer when its command line ends with that one's argv (the
watchdog's duplicate rule, reused through `_duplicate_groups`). It is accounted for when the
supervisor's registry holds its PID with the same creation time (a reused PID accounts for nothing),
when a streamer's own `--status` names it, when it is the supervisor or doctor itself, or when it
descends from one of those. A parent that is gone does not make an orphan: the supervisor adopts
children it did not launch. Details carry names, PIDs and start times, never a command line.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from .doctor import FAIL, OK, WARN, Check

_SAME_START_TOLERANCE_S = 2.0


def _norm(text: str) -> str:
    from .watchdog import _norm_cmd

    return _norm_cmd(text)


def _when(ts: float | None) -> str:
    if ts is None:
        return "start unknown"
    return "started " + datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")


def _runs_streamer(norm: str, sig: str) -> bool:
    """A streamer is launched as a bare `run.py` from its own folder, so its argv alone would also
    match any other program's `.../run.py`: the argv must stand on its own or sit in `streamer/`."""
    return bool(sig) and (norm.endswith(f" {sig}") or norm.endswith(f"streamer/{sig}"))


def _owner(cmd: str, jobs: dict[str, str], streamers: dict[str, str]) -> str | None:
    """The job or streamer this command line runs, by the longest matching ending."""
    norm = _norm(cmd)
    hits = [(len(sig), name) for name, sig in jobs.items() if sig and norm.endswith(sig)]
    hits += [(len(sig), name) for name, sig in streamers.items() if _runs_streamer(norm, sig)]
    return max(hits)[1] if hits else None


def process_checks(
    processes: list[dict[str, Any]] | None,
    *,
    jobs: dict[str, str],
    streamers: dict[str, str],
    registry: dict[str, dict[str, Any]],
    daemon_pids: dict[str, int | None],
    supervisor_pid: int | None,
    self_pids: set[int],
    start_time: Callable[[int], float | None],
) -> list[Check]:
    """`jobs` and `streamers` map a name to its normalized signature."""
    from .watchdog import _duplicate_groups

    if processes is None:
        return [
            Check("processes", WARN, "Process list unreadable: run doctor elevated to check for duplicates.")
        ]
    checks: list[Check] = []
    unreadable = [p for p in processes if not (p.get("cmd") or "").strip()]
    readable = [p for p in processes if (p.get("cmd") or "").strip()]

    jobs = {k: _norm(v) for k, v in jobs.items()}
    streamers = {k: _norm(v) for k, v in streamers.items()}
    streaming = [p for p in readable if any(_runs_streamer(_norm(p["cmd"]), s) for s in streamers.values())]
    for label, pids in sorted(_duplicate_groups(streaming, streamers).items()):
        listed = ", ".join(f"pid {pid} ({_when(start_time(pid))})" for pid in pids)
        checks.append(
            Check(
                f"processes.{label}",
                FAIL,
                f"{len(pids)} copies of {label} on one cache: {listed}. `cherrypick restart {label}` "
                "leaves one; an elevated copy needs an elevated shell to stop.",
            )
        )

    accounted: set[int] = set(self_pids)
    if supervisor_pid:
        accounted.add(int(supervisor_pid))
    by_pid = {int(p["pid"]): p for p in processes if p.get("pid")}
    for st in registry.values():
        pid, started = st.get("running_pid"), st.get("pid_started_at")
        if not pid or int(pid) not in by_pid:
            continue
        now = start_time(int(pid))
        if started is None or now is None or abs(float(now) - float(started)) <= _SAME_START_TOLERANCE_S:
            accounted.add(int(pid))
    accounted |= {int(p) for p in daemon_pids.values() if p}

    def _covered(pid: int) -> bool:
        seen: set[int] = set()
        while pid and pid not in seen:
            if pid in accounted:
                return True
            seen.add(pid)
            parent = int(by_pid.get(pid, {}).get("ppid") or 0)
            born, parent_born = start_time(pid), start_time(parent) if parent else None
            if born is not None and parent_born is not None and parent_born > born:
                return False  # the parent is gone and its PID now belongs to a later process
            pid = parent
        return False

    orphans = []
    for p in readable:
        name = _owner(p["cmd"], jobs, streamers)
        if name is None or _covered(int(p["pid"])):
            continue
        orphans.append(f"{name} pid {p['pid']} ({_when(start_time(int(p['pid'])))})")
    if orphans:
        checks.append(
            Check(
                "processes.orphans",
                WARN,
                f"{len(orphans)} suite process(es) nothing accounts for: {'; '.join(orphans)}. "
                "`cherrypick ps` shows what the supervisor owns.",
            )
        )
    if unreadable:
        checks.insert(
            0,
            Check(
                "processes",
                WARN,
                f"{len(unreadable)} python/node process(es) whose command line could not be read "
                "(elevated, most likely): run doctor elevated to check them.",
            ),
        )
    elif not checks:
        checks.append(Check("processes", OK, f"{len(readable)} python/node processes, none unaccounted."))
    return checks


# --------------------------------------------------------------------------- doctor's wiring
def doctor_process_checks(cfg: dict[str, Any]) -> list[Check]:
    """Gather the inputs from the OS, the supervisor's registry and each streamer's `--status`."""
    import os

    from cherrypick.core import looplock

    from . import config as cfgmod
    from . import jobspec, supersnap, supervisor, timeutil
    from . import watchdog as wd
    from .util import first_json, read_json

    processes = wd._list_processes()
    jobs_list, _ = jobspec.derive_jobs(
        cfg,
        pythonw=cfgmod.pythonw_exe(),
        launcher=str(supervisor._LAUNCHER),
        now=timeutil.now_et(cfg.get("timezone", "America/New_York")),
        arm_records=supervisor.read_arm_records(cfg),
    )
    jobs = {j.id: " ".join(str(a) for a in j.argv[1:]) for j in jobs_list}
    streamers: dict[str, str] = {}
    daemon_pids: dict[str, int | None] = {}
    for label, spec in cfgmod.streamer_specs(cfg).items():
        streamers[label] = " ".join(str(a) for a in spec.get("start_argv") or [])
        try:
            r = wd._run_module(cfgmod.module_root(spec, "streamer"), spec["status_argv"], timeout=15)
            daemon_pids[label] = (first_json(r.stdout) or {}).get("pid")
        except Exception:  # noqa: BLE001 -- a status we cannot read accounts for nothing
            daemon_pids[label] = None
    hb = read_json(supervisor.heartbeat_path()) or {}
    me = {os.getpid(), os.getppid()}
    return process_checks(
        processes,
        jobs=jobs,
        streamers=streamers,
        registry=supersnap.all_job_states(),
        daemon_pids=daemon_pids,
        supervisor_pid=hb.get("pid"),
        self_pids=me,
        start_time=looplock.process_start_time,
    )
