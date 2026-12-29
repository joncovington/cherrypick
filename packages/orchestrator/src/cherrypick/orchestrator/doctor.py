"""`cherrypick doctor` — one green/red readiness check.

Highest-leverage onboarding/reliability artifact: a single command that tells the walk-away user
whether the unattended paper setup is actually healthy *right now* — interpreter, config, module
paths, broker/keyring, streamer, scheduled tasks, paper DB writability, clock/timezone, and Dolt.
Read-only: it never installs, restarts, or trades.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cherrypick.core import home as _home

from . import config as cfgmod
from . import eval_activity, tasks, timeutil
from .util import CREATE_NO_WINDOW, first_json

OK, WARN, FAIL = "ok", "warn", "fail"
_MARK = {OK: "[ OK ]", WARN: "[WARN]", FAIL: "[FAIL]"}


@dataclass
class Check:
    name: str
    status: str
    detail: str


_ARTIFACT_SUFFIXES = (".db", ".log")
# `dashboard.html` is a legacy name: nothing has generated one since the console became the suite's
# only read surface (2026-08-12). It stays in the sweep so a checkout carrying a pre-cutover copy
# still gets it flagged and removed.
_ARTIFACT_NAMES = ("dashboard.html",)
_SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".ruff_cache", "node_modules", ".tmp", ".venv"}


def find_stray_artifacts(roots: list[Path], *, limit: int = 50) -> list[Path]:
    """Runtime files that leaked into a checkout — everything runtime now lives under the cherrypick
    home, so a `*.db`/`*.log` anywhere, a leftover `dashboard.html`, a `state/*.json`, or a
    `reports/*.html` inside a checkout root is a leak. Cache/VCS dirs (`.git`, `__pycache__`, …) are
    skipped. Pure filesystem read — the `no-leak` guard and its test share it."""
    found: list[Path] = []
    for root in roots:
        if not root.exists():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
            here = Path(dirpath)
            for fn in filenames:
                is_leak = (
                    fn.endswith(_ARTIFACT_SUFFIXES)
                    or fn in _ARTIFACT_NAMES
                    or (here.name == "reports" and fn.endswith(".html"))
                    or (here.name == "state" and fn.endswith(".json"))
                )
                if is_leak:
                    found.append(here / fn)
                    if len(found) >= limit:
                        return found
    return found


def _run(module_root: Path, argv: list[str], timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(
        [cfgmod.python_exe(), *[str(a) for a in argv]],
        cwd=str(module_root),
        capture_output=True,
        text=True,
        timeout=timeout,
        creationflags=CREATE_NO_WINDOW,
    )


def connection_verdict(stdout: str | None) -> tuple[bool, str]:
    """Read a module's `get_connection_status` output: (connected, one-line detail). Pure.

    Both CLI shapes answer `ok: False` with a `hint` when no credentials are stored (tt.py always
    did; the broker_cli shape since 2026-10-12), and exit non-zero, so the JSON is read whatever the
    exit code. `credentials_present: false` is never connected, whatever `ok` says -- a module built
    before that fix still said `ok: True` there. The detail carries the hint or the error rather than
    the raw output, which the secrets block pushed past any useful truncation."""
    out = first_json(stdout)
    connected = bool(out.get("ok") or out.get("connected") or out.get("authenticated"))
    if out.get("credentials_present") is False:
        connected = False
    if connected:
        count = out.get("account_count")
        return True, "connected" + (f" ({count} account(s))" if count is not None else "")
    if out.get("credentials_present") is False:
        why = "no credentials stored"
        return False, f"{why} -- {out['hint']}" if out.get("hint") else why
    why = out.get("error") or out.get("hint")
    if why:
        return False, f"not connected: {why}"
    return False, f"get_connection_status not ok: {(stdout or '').strip()[:160] or 'no output'}"


def _dolt_databases(host: str, port: int, user: str = "root") -> set[str] | None:
    """The set of database names the Dolt (MySQL-protocol) server serves, or None if it couldn't
    be determined — no MySQL client installed, or the query failed. Optional by design: doctor is
    read-only diagnostics (never the reliability path, which stays stdlib-only), and a None result
    degrades gracefully to a reachability-only report rather than a hard cherrypick dependency."""
    try:
        import mysql.connector  # optional; only this diagnostic uses it
    except Exception:
        return None
    try:
        conn = mysql.connector.connect(host=host, port=int(port), user=user, connection_timeout=5)
        try:
            cur = conn.cursor()
            cur.execute("SHOW DATABASES")
            names = {row[0] for row in cur.fetchall()}
            cur.close()
            return names
        finally:
            conn.close()
    except Exception:
        return None


def _dolt_status(reachable: bool, required: list[str], present: set[str] | None) -> tuple[str, str]:
    """Classify the Dolt check. Reachability alone is not health: a server rooted at the wrong data
    dir answers on the port while serving none of the required databases (the failure that silently
    broke the earnings entry on 2026-07-11, masked by a port-only check). When `required` databases
    are declared and a client is available, missing databases are a hard FAIL."""
    if not reachable:
        return WARN, "not reachable (earnings entry self-starts it)"
    if not required:
        return OK, "reachable"
    if present is None:
        return OK, "reachable (db-presence check skipped: no MySQL client)"
    missing = [db for db in required if db not in present]
    if missing:
        return FAIL, f"reachable but MISSING databases: {', '.join(missing)} (serving wrong data dir?)"
    return OK, f"reachable; databases present: {', '.join(required)}"


def _writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".cherrypick_write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _supervisor_driving() -> bool:
    """True when a live supervisor owns this box's scheduling (fresh heartbeat + live PID) — the
    dual-read switch every task-registration check branches on until the transition window closes."""
    from . import supersnap  # local import: avoids a cycle at module load

    return supersnap.supervisor_alive()


def _job_check(key: str, job_id: str, enabled: bool = True) -> Check:
    """One supervisor-job registration check — the `tasks.exists` equivalent, read from the job
    registry file (zero subprocess spawns). Keeps the off-by-choice-is-healthy distinction."""
    from . import supersnap

    st = supersnap.job_state(job_id)
    if enabled and st and st.get("enabled"):
        return Check(key, OK, f"supervised (job {job_id})")
    if enabled and st is not None:
        return Check(key, WARN, f"job {job_id} disabled: {st.get('enabled_reason') or 'unknown'}")
    if enabled:
        return Check(key, WARN, f"job {job_id} missing from supervisor registry (check supervisor.log)")
    return Check(key, OK, f"disabled (job {job_id} off)")


def _supervisor_checks(cfg: dict[str, Any], fast: bool) -> list[Check]:
    """The supervisor's own health for doctor: daemon liveness, the anchor task, and — full mode
    only — the legacy-task drift sweep (a pre-cutover `cherrypick-*` task still registered means the
    cutover was incomplete and something may double-fire). Empty on a pre-cutover box (no heartbeat
    file has ever been written), so the dual-read period stays noise-free."""
    from . import supersnap, supervisor

    if not supervisor.heartbeat_path().exists():
        return []
    checks: list[Check] = []
    age = supersnap.heartbeat_age_seconds()
    if supersnap.supervisor_alive():
        checks.append(Check("supervisor", OK, f"running (heartbeat {age:.0f}s old)"))
    else:
        detail = f"heartbeat {age:.0f}s old" if age is not None else "no heartbeat"
        checks.append(
            Check(
                "supervisor",
                FAIL,
                f"NOT running ({detail}; limit {supervisor.HEARTBEAT_FRESH_SECONDS}s) — "
                "run: cherrypick ensure-supervisor",
            )
        )
    if not fast:
        anchor = tasks.exists(supersnap.ANCHOR_TASK)
        checks.append(
            Check(
                "supervisor.anchor",
                OK if anchor else FAIL,
                "anchor task registered"
                if anchor
                else f"anchor task '{supersnap.ANCHOR_TASK}' missing — nothing restarts a dead "
                "supervisor (run: cherrypick install)",
            )
        )
        # A job config declares that the supervisor could not BUILD is invisible from both
        # directions — omitted from the derived table, its registry row deliberately kept — so it
        # gets its own line rather than folding into the drift check below.
        for job_id, reason in sorted(supersnap.jobs_failing_derivation().items()):
            checks.append(
                Check(
                    "supervisor.job_derive_failed",
                    WARN,
                    f"job {job_id} could not be built from config: {reason} — it will not fire",
                )
            )

        # The same derivation the watchdog renders — one answer, two surfaces, so doctor and the
        # watchdog cannot disagree about whether the daemon is running the job table config describes.
        undelivered = supersnap.jobs_missing_from_registry(cfg)
        if undelivered is not None:
            checks.append(
                Check(
                    "supervisor.jobs",
                    WARN if undelivered else OK,
                    f"supervisor never derived {len(undelivered)} job(s) config declares: "
                    f"{', '.join(undelivered)} — it loads jobspec once at startup, so these will "
                    "not fire (run: cherrypick supervise --stop, then cherrypick ensure-supervisor)"
                    if undelivered
                    else "job table matches config",
                )
            )
        leftovers = [n for n in tasks.legacy_task_names(cfg) if tasks.exists(n)]
        checks.append(
            Check(
                "supervisor.legacy_tasks",
                WARN if leftovers else OK,
                f"legacy scheduled task(s) still registered — incomplete cutover, may double-fire: "
                f"{', '.join(leftovers)} (run: cherrypick install)"
                if leftovers
                else "no legacy scheduled tasks remain",
            )
        )
    return checks


BACKUP_STALE_HOURS = 36  # one missed night, plus the slack a late catch-up run needs


def _config_backup_check(cfg: dict[str, Any]) -> Check:
    """The config-history job: off is fine (it is opt-in); on but not set up, failing, or a push
    that keeps failing is a WARN, because the person believes their settings are being kept."""
    from . import config_backup as cb

    s = cfgmod.config_backup_settings(cfg)
    if not s["enabled"]:
        return Check("config_backup", OK, "off (opt in: run.py config-backup --init --enable)")
    if not (_home.home() / ".git").exists():
        detail = "switched on, but the cherrypick home is not a git repo (run.py config-backup --init)"
        return Check("config_backup", WARN, detail)
    last = cb.last_state()
    if not last:
        return Check("config_backup", OK, f"on, every {s['interval_minutes']} min; no pass recorded yet")
    if not last.get("ok", False):
        why = last.get("push_error") or last.get("error") or "unknown error"
        return Check("config_backup", WARN, f"last pass failed at {last.get('at')}: {why[:160]}")
    return Check("config_backup", OK, f"on, every {s['interval_minutes']} min; last pass {last.get('at')}")


def _backup_check(cfg: dict[str, Any]) -> Check:
    """How old the newest nightly backup is. A backup job that silently stops running looks exactly
    like one that works until the night it is needed, so its age is a readiness row, not a log line."""
    from . import backup

    s = backup.settings(cfg)
    if not s["enabled"]:
        return Check("backup", WARN, "nightly backup disabled in config (backup.enabled)")
    dest = cfgmod.portable_path(s["dest"])
    age = backup.newest_age_hours(cfg)
    if age is None:
        return Check(
            "backup", WARN, f"no backup yet in {dest} (first runs at {s['at']} ET; or: cherrypick backup)"
        )
    if age > BACKUP_STALE_HOURS:
        return Check("backup", WARN, f"backup is {age:.0f}h old (> {BACKUP_STALE_HOURS}h) in {dest}")
    return Check("backup", OK, f"backup {age:.0f}h old in {dest}")


def _suite_task_checks(cfg: dict[str, Any]) -> list[Check]:
    """The orchestrator's own recurring tasks — the ones `install` registers that are not a module's.

    These were unchecked, so a green `doctor` meant "the paper pipeline is registered", not "the
    suite is". The likely failure is not a task never created; it is one left registered against a
    **stale checkout path** after a move, or silently absent after an `install` that partly failed.

    Each task's name is resolved through the same `*_settings` helper `install`/`uninstall` use, so
    a config-driven rename cannot desync the check from what was actually registered.

    **Off-by-choice reads differently from missing.** `reconcile` and the Follow Feed notifier are
    opt-in; "not registered because not enabled" is a healthy state, and reporting it as a warning
    would train the operator to ignore this whole section — which is the failure mode that let
    `holidays_loaded=0` sit in the docs as an accepted gap.
    """
    if _supervisor_driving():
        sh = (cfg.get("watchdog", {}) or {}).get("streamer_health", {}) or {}
        return [
            _job_check("task.trade_notify", "trade-notify"),
            _job_check("task.log_archive", "log-archive", cfgmod.archive_settings(cfg)["enabled"]),
            _job_check("task.reconcile", "reconcile", cfgmod.reconcile_schedule_settings(cfg)["enabled"]),
            # streamer-health is preopen's whole-session replacement under the supervisor
            _job_check("task.streamer_health", "streamer-health", sh.get("enabled", True)),
            # The suite's only read surface had no entry here at all until 2026-08-14 — a green
            # doctor never meant "the console is registered", same gap this function's docstring
            # describes for the other jobs below.
            _job_check("task.console", "console", cfgmod.console_settings(cfg)["enabled"]),
        ]
    resolved = [
        ("trade_notify", (cfg.get("trade_notify", {}) or {}).get("task_name"), True),
        ("log_archive", cfgmod.archive_settings(cfg)["task_name"], cfgmod.archive_settings(cfg)["enabled"]),
        (
            "reconcile",
            cfgmod.reconcile_schedule_settings(cfg)["task_name"],
            cfgmod.reconcile_schedule_settings(cfg)["enabled"],
        ),
        ("preopen", cfgmod.preopen_settings(cfg)["task_name"], cfgmod.preopen_settings(cfg)["enabled"]),
    ]
    checks: list[Check] = []
    for label, name, enabled in resolved:
        if not name:
            continue
        registered = tasks.exists(name)
        if enabled and registered:
            status, detail = OK, f"registered ({name})"
        elif enabled:
            status, detail = WARN, f"enabled but not registered (run: cherrypick install) [{name}]"
        elif registered:
            # A task still firing for a feature that has been switched off. Benign for these
            # (each command re-reads config and no-ops), but it is drift worth seeing.
            detail = f"disabled in config but still registered (run: cherrypick install) [{name}]"
            status = WARN
        else:
            status, detail = OK, "disabled (not registered)"
        checks.append(Check(f"task.{label}", status, detail))
    return checks


def _capability_checks(cfg: dict[str, Any]) -> list[Check]:
    """Recorded capabilities against what the machine has now. A recorded capability the machine
    lacks is a WARN (its features are scheduled and will fail); one it has but never recorded is
    OK with a pointer (its features are simply off)."""
    from . import capabilities as caps

    recorded = cfgmod.capabilities(cfg)
    out: list[Check] = []
    for name, found in caps.detect(cfg).items():
        if recorded[name] and not found["present"]:
            out.append(Check(f"capability.{name}", WARN, f"recorded present, but {found['detail']}"))
        elif recorded[name]:
            out.append(Check(f"capability.{name}", OK, found["detail"]))
        elif found["present"]:
            out.append(
                Check(
                    f"capability.{name}",
                    OK,
                    f"available but not recorded, so its features are off ({found['detail']}); "
                    "run.py capabilities --detect --write to use it",
                )
            )
        elif name == "dolt":
            # Required from 2026-10-19: without it the earnings module, the technicals engines and
            # the Dolt-backed Screeners tabs are off. A WARN, not a FAIL: -SkipDolt is a choice.
            detail = (
                "not set up: the earnings module, the technicals report and four Screeners tabs are "
                f"off; run the installer again to set it up ({found['detail']})"
            )
            out.append(Check(f"capability.{name}", WARN, detail))
        else:
            detail = f"not present; its features are off ({found['detail']})"
            out.append(Check(f"capability.{name}", OK, detail))
    return out


def service_check(settings: dict[str, Any], state: dict[str, Any]) -> Check | None:
    """The optional service mode (`run.py service`), from its settings and the system's answer. Pure.
    Nothing to say when it is off and not installed -- the default."""
    sid = settings.get("id")
    if not settings.get("enabled"):
        if state.get("installed"):
            return Check("service", WARN, f"'{sid}' is installed but service mode is off in config")
        return None
    if state.get("installed") is None and state.get("detail"):
        return Check("service", WARN, f"service mode is on but '{sid}' could not be read: {state['detail']}")
    if not state.get("installed"):
        return Check(
            "service", WARN, f"service mode is on but '{sid}' is not installed: run.py service prepare"
        )
    if state.get("state") != "RUNNING":
        return Check("service", FAIL, f"'{sid}' is installed but {state.get('state') or 'not running'}")
    if state.get("lingering") is False:
        return Check(
            "service",
            WARN,
            f"'{sid}' stops when you log out: run `loginctl enable-linger $USER`",
        )
    if state.get("boot_start") is False:
        return Check("service", WARN, f"'{sid}' does not start at boot: systemctl --user enable {sid}")
    return Check("service", OK, f"'{sid}' running (the supervisor runs with nobody logged on)")


def module_streamer_checks(name: str, mcfg: dict[str, Any]) -> list[Check]:
    """A module's own `streamer` block, which nothing reads any more. Pure.

    MEIC's in-module streamer was the rollback producer until 2026-10-18; install and the watchdog no
    longer start one. A disabled block is inert and says nothing. An enabled one is someone's
    rollback that is not happening, so it warns rather than going quiet."""
    if not (mcfg.get("streamer") or {}).get("enabled"):
        return []
    return [
        Check(
            f"{name}.streamer",
            WARN,
            f"modules.{name}.streamer is enabled, but module-owned streamers were removed and nothing "
            "starts it; the standalone `streamer` is the only producer. Delete the block.",
        )
    ]


def earnings_live_leftover_check(config_path: Path | None) -> Check | None:
    """A WARN for an earnings config that still carries `enable_live_trading`. Pure but for the one read.

    The live loop's switch is `live.enabled`; the top-level key is from before v0.12.0 and nothing reads
    it. It does nothing, so it misleads, and the warning says it can go. Silent when the file is absent
    or unreadable, or has no such key (a value of false counts as having it)."""
    if config_path is None:
        return None
    try:
        doc = json.loads(Path(config_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict):
        return None
    if "enable_live_trading" not in doc:
        return None
    return Check(
        "earnings.live_config",
        WARN,
        "the `enable_live_trading` key in your earnings config does nothing and can be deleted: "
        "the live loop's switch is `live.enabled`",
    )


def removed_config_checks(cfg: dict[str, Any], desk_config: Path | None = None) -> list[Check]:
    """A WARN for each piece of configuration whose feature was removed in v0.12.0, all of it ignored:
    the `quikoptions` block (external reports, docs/guide/external-reports.md, replace it), and the
    manual desk's `desk_notify` block and its own `~/.cherrypick/config/desk.json`. They do nothing,
    so they mislead, and each warning says it can go. Silent when none is present."""
    out: list[Check] = []
    if "quikoptions" in cfg:
        out.append(
            Check(
                "config.quikoptions",
                WARN,
                "the `quikoptions` block in config.json was removed in v0.12.0 and is ignored; "
                "external reports replace it (docs/guide/external-reports.md), and the block can be deleted",
            )
        )
    if "desk_notify" in cfg:
        out.append(
            Check(
                "config.desk_notify",
                WARN,
                "the manual desk was removed in v0.12.0; the `desk_notify` block in config.json is "
                "ignored and can be deleted",
            )
        )
    desk_config = desk_config if desk_config is not None else _home.config_path("desk")
    if desk_config.exists():
        out.append(
            Check(
                "config.desk",
                WARN,
                f"the manual desk was removed in v0.12.0; {cfgmod.portable_path(desk_config)} is "
                "ignored and can be deleted",
            )
        )
    return out


def external_report_checks(cfg: dict[str, Any]) -> list[Check]:
    """One WARN per `external_reports` entry that cannot become a job, with the reason."""
    from . import external_reports as extrep

    return [
        Check(f"external.{e['id'] or 'entry'}", WARN, f"external report not scheduled: {e['problem']}")
        for e in extrep.entries(cfg)
        if e["problem"]
    ]


def _research_queue_checks() -> list[Check]:
    """The research tasks that need someone, and whether the queue could be read: the watchdog's own
    findings (`watchdog._check_research_queue`), so the two surfaces cannot disagree. Nothing when
    there is no queue yet. Read once, without the watchdog's wait: doctor is asked for often. A
    reading that raises costs this one line, never the report."""
    from . import watchdog  # local import avoids a cycle at module load

    try:
        findings = watchdog._check_research_queue(again=False)
    except Exception as exc:
        return [
            Check("research.queue.read", WARN, f"the research queue check raised {type(exc).__name__}: {exc}")
        ]
    return [
        Check(f.key, OK if f.status == watchdog.OK else WARN, f"{f.title}: {f.message}") for f in findings
    ]


def _store_freshness_checks(cfg: dict[str, Any]) -> list[Check]:
    """How current the stores new studies read are: the watchdog's own finding from its cached verdict
    (`watchdog._check_store_freshness`, never a subprocess here), so the two surfaces agree. Nothing
    before the watchdog has asked, or while no store is expected to be kept current."""
    from . import watchdog  # local import avoids a cycle at module load

    try:
        findings = watchdog._check_store_freshness(cfg, timeutil.now_et(), ask=False)
    except Exception as exc:
        return [
            Check("backtest.freshness", WARN, f"the store freshness check raised {type(exc).__name__}: {exc}")
        ]
    return [
        Check(f.key, OK if f.status == watchdog.OK else WARN, f"{f.title}: {f.message}") for f in findings
    ]


def _producer_due(producer: dict[str, Any]) -> bool:
    """Should this producer be up now, by the watchdog's rule: inside the session window, or in extended
    hours when it watches `overnight_symbols`."""
    holidays = timeutil.load_holidays()
    start = timeutil.parse_hhmm(producer.get("session_start"), timeutil.NEAR_OPEN)
    if timeutil.is_session_window(timeutil.now_et(), holidays, start=start):
        return True
    return bool(producer.get("overnight_symbols")) and timeutil.in_extended_hours(timeutil.now_et(), holidays)


def auth_hold_checks() -> list[Check]:
    """One FAIL per broker login something is held for (`authhold.py`): what is down and how to
    bring it back. A refused login takes down every process on it, so they are grouped by login."""
    from . import authhold, holds

    by_login: dict[str, list[str]] = {}
    for name, h in holds.all_holds().items():
        if authhold.is_auth_hold(h):
            by_login.setdefault(str(h.get("login") or "main"), []).append(name)
    return [
        Check(
            f"auth.{login}",
            FAIL,
            f"broker login '{login}' refused; held: {', '.join(sorted(names))}. "
            f"Run `{authhold.repair_command(login)}`, then `cherrypick restart <name>` for each.",
        )
        for login, names in sorted(by_login.items())
    ]


def run(cfg: dict[str, Any] | None = None, fast: bool = False) -> list[Check]:
    """Run the readiness checks. `fast=True` skips the broker/keyring check — the only one that makes
    an authenticated broker round-trip (a 35s-timeout subprocess) — so it's safe to poll on a short
    cadence (the `dashboard --serve` live-checks card) without hammering the broker or its rate limits.
    Everything else (interpreter, clock, paths, config, paper-DB writability, task registration,
    streamer liveness, Dolt reachability, notify) is local/cheap and always runs."""
    checks: list[Check] = []
    try:
        cfg = cfgmod.load_config() if cfg is None else cfg  # an explicit {} must stay {}, not fall back
    except Exception as exc:
        return [Check("config", FAIL, f"Could not load config.json: {exc}")]

    # interpreter
    # portable_path, like every other path this command prints. The interpreter lives under the user
    # home on Windows, so the raw value carries the username onto the dashboard's System card — the
    # one surface in the suite that renders doctor's details verbatim to a browser.
    checks.append(Check("python", OK, f"{sys.version.split()[0]} @ {cfgmod.portable_path(sys.executable)}"))
    checks.extend(removed_config_checks(cfg))
    checks.extend(external_report_checks(cfg))
    checks.extend(auth_hold_checks())
    if not fast:  # a process-list query per poll is too much for the polled card
        try:
            from .procscan import doctor_process_checks

            checks.extend(doctor_process_checks(cfg))
        except Exception as exc:  # noqa: BLE001 -- a check that cannot run says so, never fails doctor
            checks.append(Check("processes", WARN, f"process check did not run: {type(exc).__name__}"))

    from . import servicemode

    if os.name == "nt":
        # Windows Update's automatic restarts against the suite's day (2026-10-09).
        from . import winupdate

        try:
            wu = winupdate.check_config(cfg)
        except Exception as exc:  # noqa: BLE001 -- a diagnostic must not break doctor
            wu = {"status": "unknown", "detail": f"{type(exc).__name__}: {exc}"}
        checks.append(Check("windows_update", {"ok": OK, "warn": WARN}.get(wu["status"], WARN), wu["detail"]))

    svc_settings = servicemode.settings(cfg)
    svc_state = servicemode.query(svc_settings["id"])
    if svc_settings["enabled"] and hasattr(servicemode.backend(), "lingering"):
        svc_state["lingering"] = servicemode.backend().lingering()
    svc = service_check(svc_settings, svc_state)
    if svc is not None:
        checks.append(svc)

    # cherrypick-core is a required, installed dependency (packages/core) -- not a submodule with a
    # graceful degrade path. Without it, every module and most of this orchestrator's own read
    # surfaces fail; catching it here turns a confusing ModuleNotFoundError deep in a detached
    # subprocess (the streamer launches with output -> DEVNULL) into a visible doctor red instead.
    if importlib.util.find_spec("cherrypick.core") is None:
        checks.append(
            Check("cherrypick.core", FAIL, "not installed -- run: pip install -e <repo>/packages/core")
        )
    else:
        checks.append(Check("cherrypick.core", OK, "installed"))

    # onboarding: broker credentials per module, keyring-only (presence + source, never values).
    # WARN (yellow), never FAIL: a paper-only suite runs fine without broker credentials
    # everywhere except earnings' scanner — the confirmed onboarding-redesign decision.
    try:
        from . import accounts as _accounts

        ob = _accounts.onboarding_status(cfg)
        if ob.get("ok"):
            missing = [m["module"] for m in ob["modules"] if m["credentials"] == "missing"]
            parts = [
                f"{m['module']}: creds {m['credentials']}"
                + (f", account {m['account']} ({m['account_source']})" if m["account"] else "")
                for m in ob["modules"]
                if m["credentials"] != "n/a"
            ]
            detail = "; ".join(parts) or "no modules with a keyring service"
            checks.append(
                Check(
                    "onboarding",
                    WARN if missing else OK,
                    detail + (" — run `cherrypick connect`" if missing else ""),
                )
            )
        else:
            checks.append(Check("onboarding", WARN, ob.get("error", "keyring unavailable")))
    except Exception as exc:  # the panel is informational; it must never break doctor
        checks.append(Check("onboarding", WARN, f"status unavailable: {exc}"))

    # clock / timezone
    tz = cfg.get("timezone", "America/New_York")
    holidays = timeutil.load_holidays()
    now = timeutil.now_et(tz)
    checks.append(
        Check(
            "clock/tz",
            OK,
            f"{now.strftime('%Y-%m-%d %H:%M %Z')} | trading_day={timeutil.is_trading_day(now, holidays)} "
            f"| in_session={timeutil.is_session_window(now, holidays)} | holidays_loaded={len(holidays)}",
        )
    )

    checks.extend(_capability_checks(cfg))

    modules = cfgmod.enabled_modules(cfg)
    if not modules:
        checks.append(Check("modules", WARN, "no modules enabled in config.json"))
    for name, state in cfgmod.module_states(cfg).items():
        if state["configured"] and not state["enabled"]:
            checks.append(
                Check(
                    f"{name}.capabilities",
                    OK,
                    f"switched on, off until this machine has {', '.join(state['missing'])} "
                    "(run.py capabilities --detect)",
                )
            )

    broker_checked = False
    for name, mcfg in modules.items():
        root = cfgmod.module_root(mcfg, name)
        in_place = bool(mcfg.get("path"))
        missing_detail = (
            f"in-place path missing: {cfgmod.portable_path(root)}"
            if in_place
            else f"not installed: {cfgmod.portable_path(root)} (run: cherrypick install)"
        )
        checks.append(
            Check(
                f"{name}.path",
                OK if root.exists() else FAIL,
                cfgmod.portable_path(root) if root.exists() else missing_detail,
            )
        )
        if not root.exists():
            continue

        # module config present — home-first (~/.cherrypick/config/<pkg>.json), else the legacy in-repo
        # config, mirroring how the module itself resolves it (see each module's paths.config_path()).
        mc = next(
            (
                c
                for c in (_home.config_path(name), root / "config" / "config.json", root / "config.json")
                if c.exists()
            ),
            None,
        )
        # A fresh install has no config of its own and runs the shipped example, which every module
        # falls back to (core.home.load_module_config; meic's and earnings' own config_path). That is
        # the base install working as designed, not a missing file.
        example = next(
            (
                c
                for c in (root / "config" / "config.example.json", root / "config.example.json")
                if c.exists()
            ),
            None,
        )
        if mc:
            # `~/.cherrypick/config/<mod>.json`, not the resolved absolute path: the sibling `.path`
            # and `.paper_db` checks already render portably.
            config_check = Check(f"{name}.config", OK, cfgmod.portable_path(mc))
        elif example:
            config_check = Check(
                f"{name}.config",
                OK,
                f"the shipped example (no ~/.cherrypick/config/{name}.json of your own yet)",
            )
        else:
            config_check = Check(f"{name}.config", WARN, "module config not found (home, in-repo or example)")
        checks.append(config_check)
        if name == "earnings":
            leftover = earnings_live_leftover_check(mc)
            if leftover:
                checks.append(leftover)

        paper = mcfg.get("paper", {})
        # paper DB dir writable (resolved the same way every read surface resolves it, so this checks
        # the file the module actually writes — not a stale checkout-relative default)
        db_dir = cfgmod.paper_db_path(mcfg, name).parent
        checks.append(
            Check(
                f"{name}.paper_db",
                OK if _writable(db_dir) else FAIL,
                f"{cfgmod.portable_path(db_dir)} {'writable' if _writable(db_dir) else 'NOT writable'}",
            )
        )

        # eval activity — during RTH, is the loop actually evaluating candidates and deciding sensibly
        # (not just writing a file)? Session-gated: off-hours a stopped loop is expected, not a fault.
        if timeutil.is_session_window(now, holidays):
            act = eval_activity.for_module(
                mcfg, name, now.date().isoformat(), cfg.get("eval_activity", {}).get("window_minutes", 30)
            )
            if act is not None:
                ea_cfg = cfg.get("eval_activity", {})
                status, detail = eval_activity.assess(
                    act,
                    window_min=ea_cfg.get("window_minutes", 30),
                    eval_stale_min=ea_cfg.get("stale_minutes", 10),
                    error_frac_warn=ea_cfg.get("error_fraction", 0.5),
                )
                mark = OK if status == eval_activity.OK else WARN
                checks.append(Check(f"{name}.eval_activity", mark, detail))

        # scheduled task(s) — or, on a supervisor-driven box, the matching supervisor job(s)
        #
        # The entry/exit pair only exists for the two-daily-jobs shape. A `self_healing` module runs
        # ONE continuous job whose loop does entry and exit from its own clock, so looking up
        # `<name>-entry` there warns about a job that is CORRECTLY absent — every single run.
        # `entry_task_name`/`exit_task_name` stay in config for deleting the pre-cutover scheduled
        # tasks by name, so their presence is not the discriminator; the kind is.
        #
        # `watchdog._check_scheduled_entry_exit_jobs` has drawn that distinction since the 2026-08-12
        # earnings cutover and carries the comment explaining it. This surface did not, and warned on
        # every doctor run for the thirteen days since — the cost being that two permanent WARNs
        # teach a reader to skim past the section where a real one would appear.
        task_keys = (("task_name", "paper"),)
        if paper.get("kind") == "cherrypick_scheduled":
            task_keys += (("entry_task_name", "entry"), ("exit_task_name", "exit"))
        for tkey, suffix in task_keys:
            tn = paper.get(tkey)
            if not tn:
                continue
            if _supervisor_driving():
                checks.append(_job_check(f"{name}.task[{name}-{suffix}]", f"{name}-{suffix}"))
                continue
            reg = tasks.exists(tn)
            checks.append(
                Check(
                    f"{name}.task[{tn}]",
                    OK if reg else WARN,
                    "registered" if reg else "not registered (run: cherrypick install)",
                )
            )

        # broker/keyring — check once, via the first module that can. Skipped in fast mode: it's the
        # only authenticated broker round-trip, unsafe to poll on the live-checks cadence.
        if not broker_checked and not fast:
            try:
                r = _run(root, [*cfgmod.broker_tool(mcfg, name), "get_connection_status"], timeout=35)
                ok, detail = connection_verdict(r.stdout or r.stderr)
                checks.append(Check("broker/keyring", OK if ok else FAIL, detail))
                broker_checked = True
            except Exception as exc:
                checks.append(Check("broker/keyring", FAIL, f"connection check error: {exc}"))
                broker_checked = True

        # A module-owned streamer (MEIC's rollback path) was removed on 2026-10-18 and nothing starts
        # one any more, so an enabled block left in a kept config is a rollback that silently isn't.
        checks.extend(module_streamer_checks(name, mcfg))

        # dolt — port reachability plus (when declared) that the required databases are actually served
        if paper.get("requires_dolt"):
            from .watchdog import _dolt_reachable  # local import avoids cycle at module load

            host = paper.get("dolt_host", "127.0.0.1")
            port = paper.get("dolt_port", 3306)
            reachable = _dolt_reachable(host, port)
            required = paper.get("dolt_databases") or []
            present = (
                _dolt_databases(host, port, paper.get("dolt_user", "root"))
                if reachable and required
                else None
            )
            status, detail = _dolt_status(reachable, required, present)
            checks.append(Check(f"{name}.dolt", status, detail))

            svc = paper.get("dolt_service")
            if svc and svc.get("task_name"):
                if _supervisor_driving():
                    checks.append(_job_check(f"{name}.dolt_service", f"{name}-dolt"))
                else:
                    reg = tasks.exists(svc["task_name"])
                    checks.append(
                        Check(
                            f"{name}.dolt_service",
                            OK if reg else WARN,
                            "keep-alive task registered"
                            if reg
                            else "keep-alive task missing (run: cherrypick install)",
                        )
                    )

    # watchdog task (or its supervisor job)
    wt = cfg.get("watchdog", {}).get("task_name")
    if wt:
        if _supervisor_driving():
            checks.append(_job_check("watchdog.task", "watchdog"))
        else:
            registered = tasks.exists(wt)
            checks.append(
                Check(
                    "watchdog.task",
                    OK if registered else WARN,
                    "registered" if registered else "not registered (run: cherrypick install)",
                )
            )

    checks.extend(_supervisor_checks(cfg, fast))
    checks.extend(_research_queue_checks())
    checks.extend(_store_freshness_checks(cfg))
    checks.extend(_suite_task_checks(cfg))
    checks.append(_backup_check(cfg))
    checks.append(_config_backup_check(cfg))

    # notify reachability — can the walk-away user actually be told?
    channels = cfg.get("notify", {}).get("channels", ["log"])
    from cherrypick.notify import secrets as _secrets  # local import; keyring

    # A dedicated webhook (one job's channel) is not a push channel: the notifier skips it, so
    # listing one here would look like an alert route that never fires.
    dedicated = [ch for ch in channels if ch in _secrets.DEDICATED]
    if dedicated:
        checks.append(
            Check(
                "notify.dedicated",
                WARN,
                f"{', '.join(dedicated)} in notify.channels is a dedicated webhook, not a push channel: "
                "no alert is ever sent there",
            )
        )
    detail_bits = []
    for ch in channels:
        if ch in ("log", "desktop"):
            detail_bits.append(f"{ch}=on")
        elif ch in _secrets.PUSH_CHANNELS:
            detail_bits.append(f"{ch}={_secrets.status([ch])[ch]}")
    # A push channel is configured if desktop is on (Windows) or a channel's secret is stored
    # (a webhook URL for slack/discord, the bot token + chat ID pair for telegram).
    has_push = ("desktop" in channels and os.name == "nt") or any(
        ch in _secrets.PUSH_CHANNELS and _secrets.is_set(ch) for ch in channels
    )
    checks.append(
        Check(
            "notify.channels",
            # Log-only is the shipped default (push channels are opt-in), so it is not a warning.
            OK,
            f"{', '.join(detail_bits)}"
            + (
                ""
                if has_push
                else "  (log only: push channels are off by default; console toasts still show)"
            ),
        )
    )

    # standalone market-data producer (top-level `streamer`): the suite's single stream-cache writer.
    # The standalone producer is the only one (module-owned streamers were removed on 2026-10-18),
    # so its health shows on `cherrypick doctor` and
    # the served dashboard's system card. Reads the streamer's own --status (its cache/state), never the
    # broker — a cheap local subprocess.
    for label, producer in cfgmod.streamer_specs(cfg).items():  # main, then each login's instance
        root = cfgmod.module_root(producer, "streamer")
        if not root.exists():
            checks.append(Check(label, FAIL, f"checkout not found at {cfgmod.portable_path(root)}"))
        else:
            try:
                r = _run(root, producer["status_argv"], timeout=15)
                status = first_json(r.stdout) if r.returncode == 0 else {}
                running = bool(status.get("running"))
                age = next(
                    (
                        status[k]
                        for k in ("oldest_event_age_s", "stale_age_s")
                        if isinstance(status.get(k), (int, float))
                    ),
                    None,
                )
                if not running and not _producer_due(producer):
                    # The watchdog's own rule: off-hours a producer is down by design and starts at the
                    # first in-session tick; only one kept up overnight for its symbols is due then.
                    checks.append(
                        Check(label, OK, "not running (off-hours; the watchdog starts it in session)")
                    )
                elif not running:
                    checks.append(Check(label, WARN, "not running (start with: cherrypick install)"))
                else:
                    fresh = f"last event {age:.0f}s ago" if age is not None else "running"
                    limit = producer.get("stale_restart_seconds", 240)
                    # A connected-but-silent streamer is the 34-hour-stall failure — flag it, but only
                    # during market hours (off-hours a quiet feed is expected, not a fault).
                    if age is not None and age > limit and timeutil.is_market_hours():
                        checks.append(
                            Check(
                                label,
                                WARN,
                                f"running but silent — {fresh} (watchdog restarts at {limit}s)",
                            )
                        )
                    else:
                        quiet = "  (quiet off-hours)" if age is not None and age > limit else ""
                        checks.append(Check(label, OK, f"running, {fresh}{quiet}"))
            except Exception as exc:
                checks.append(Check(label, WARN, f"status error: {exc}"))

    # Resident jobs: churn and self-stops. Same gap and the same reason the console got an entry
    # here on 2026-08-14 — a green doctor never meant "the loop is actually running", and for a
    # thrashing job every other signal reads healthy (its restarts keep its own data fresh).
    try:
        from . import jobspec as _jobspec  # local imports avoid a cycle at module load, as above
        from . import supersnap as _supersnap
        from .watchdog import _RESIDENT_CHURN_STARTS

        for jid, st in sorted(_supersnap.all_job_states().items()):
            if st.get("kind") != _jobspec.KIND_RESIDENT or not st.get("enabled", False):
                continue
            starts = int(st.get("starts_in_window") or 0)
            state = st.get("resident_state") or "not yet evaluated"
            if starts > _RESIDENT_CHURN_STARTS:
                checks.append(Check(f"resident.{jid}", WARN, f"restarting repeatedly — {starts} starts"))
            elif st.get("silence_file") and not st.get("heartbeat_seen") and st.get("running_pid"):
                checks.append(Check(f"resident.{jid}", WARN, "running but publishes no heartbeat"))
            else:
                checks.append(Check(f"resident.{jid}", OK, state))
    except Exception as exc:
        checks.append(Check("resident", WARN, f"resident job check failed: {exc}"))

    # background services (e.g. the gex spot-trail recorder): report each enabled daemon's status
    for svc in cfgmod.enabled_services(cfg):
        sid = svc["id"]
        root = cfgmod.module_root(svc, sid)
        if not root.exists():
            where = cfgmod.portable_path(root)
            checks.append(Check(f"service.{sid}", WARN, f"checkout not found at {where}"))
            continue
        try:
            r = _run(root, svc["status_argv"], timeout=15)
            running = bool(first_json(r.stdout).get("running")) if r.returncode == 0 else None
        except Exception:
            running = None
        if running:
            checks.append(Check(f"service.{sid}", OK, "running"))
        elif running is False:
            checks.append(Check(f"service.{sid}", WARN, "not running (install/watchdog starts it)"))
        else:
            checks.append(Check(f"service.{sid}", WARN, "status unknown (could not read status_argv)"))

    # no-leak guard: runtime output (DBs, logs, dashboard, state, reports) must live under the cherrypick
    # home, never inside a checkout. Advisory (WARN) — leftovers don't break anything, but they signal a
    # path resolver regressed or a pre-home-cutover file needs sweeping (see `cherrypick migrate-home`).
    roots = [cfgmod.ROOT] + [cfgmod.module_root(m, n) for n, m in cfgmod.enabled_modules(cfg).items()]
    stray = find_stray_artifacts(roots)
    if stray:
        sample = ", ".join(p.name for p in stray[:4]) + (" …" if len(stray) > 4 else "")
        checks.append(
            Check(
                "repo.no_leak",
                WARN,
                f"{len(stray)} runtime file(s) inside a checkout (should be under ~/.cherrypick): {sample}",
            )
        )
    else:
        checks.append(Check("repo.no_leak", OK, "no runtime artifacts in the checkout"))
    return checks


def format_report(checks: list[Check]) -> tuple[str, int]:
    lines = ["cherrypick doctor", "=" * 60]
    worst = 0
    rank = {OK: 0, WARN: 1, FAIL: 2}
    for c in checks:
        lines.append(f"{_MARK[c.status]} {c.name:<24} {c.detail}")
        worst = max(worst, rank[c.status])
    summary = {0: "ALL GREEN", 1: "WARNINGS (non-blocking)", 2: "FAILURES — action needed"}[worst]
    lines += ["=" * 60, f"Result: {summary}"]
    return "\n".join(lines), worst
