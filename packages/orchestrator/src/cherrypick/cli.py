#!/usr/bin/env python3
"""cherrypick - unattended paper-trading orchestrator (CLI entry point).

Drives sibling trading modules (MEICAgent, EarningsAgent) in place for hands-off PAPER data
collection, with a watchdog + notifications so a walk-away user is told (or at least has it logged)
whenever something stalls. Never touches live trading; never sits on a module's loop decision path.

Subcommands:
  init                 Scaffold + validate config.json (first-run onboarding); --force to overwrite.
  install              Register the ONE OS anchor task (cherrypick-supervisor), start the supervisor
                       daemon (which derives and fires every job from config), delete legacy per-job
                       tasks, and start the streamer/services if down. Refuses while flies is
                       live-armed for today (--force overrides).
  uninstall            Anchor task off first, then stop the supervisor, remove legacy tasks, and
                       stop managed services.
  upgrade              Move this install to a newer release (--to vX.Y.Z; default the latest): refuses
                       while a live loop is armed or a live position is open, and outside the quiet
                       window after the close (--force-window waives the window only); shows the
                       target's notes, backs up, fetches, stops, installs, migrates, starts and
                       verifies. --dry-run stops after the notes; --yes skips the question.
                       --rollback undoes the last upgrade: old code, and the pre-upgrade backup put
                       back over the data, because ledgers migrate forward and old code must never
                       read data the new code has touched.
  migrations           The data migrations a release ships: applied and pending ids. --dry-run
                       previews, --apply runs the pending ones (what `upgrade` calls on the new code).
  status               Show the supervisor job registry + heartbeats (falls back to the legacy
                       schtasks snapshot on a pre-cutover box).
  doctor               One green/red readiness check (read-only). --fast skips the authenticated
                       broker round-trip (local/offline checks only).
  watchdog             Run one watchdog pass (the supervisor's 10-minute job invokes this).
  supervise            Run the supervisor daemon loop in the foreground (--stop asks a running
                       daemon to exit). The anchor task keeps it alive via ensure-supervisor.
  ensure-supervisor    The anchor task's probe: restart the supervisor if its heartbeat is stale;
                       escalate one CRITICAL after 3 consecutive failed probes.
  streamer-health      One streamer-liveness pass (the supervisor's 60s in-session job) — the
                       whole-session replacement for the retired pre-open task.
  preopen-check        The pre-open login check (a daily job, 08:30 ET): one token refresh per broker
                       login in a core child; a refused or unverified login raises auth.<login>.
  auth-rotate          --login NAME: enter a login's new values (hidden), prove them with a token
                       refresh before saving, then restart the residents and streamer on it
                       (never a <module>-live job: its next tick reads the new token).
  report               Unified cross-module paper P&L (read-only): totals + per-profile breakdown.
                       --eod (today ET) or --date YYYY-MM-DD restricts to one session; default all-time.
                       --live reads the live-tagged ledgers (modules' live_db) instead — a separate
                       view that never feeds calibrate/promotion (those read paper only).
  review               Build the cross-module end-of-day fact set (packages/review) and its render.
                       --final marks the session final and re-runs reconciliation; without it the
                       pass is provisional. What the two daily review-provisional/review-final
                       supervisor jobs run.
  archive              End-of-month rotation: zip each finished month's dated reports + rotated log
                       backups into logs/archive/<YYYY-MM>/<scope>.zip and remove the originals (the
                       scheduled cherrypick-log-archive task runs this). --month YYYY-MM; --dry-run.
  backup               Nightly backup of the suite's own data (configs, state, every ledger and artifact;
                       not the Dolt clones, stream caches or logs) into one verified zip under
                       backup.dest (default ~/.cherrypick/backups). Only the latest is kept, rewritten
                       nightly; a night with problems never replaces it. The suite-backup job (01:30
                       ET) runs this. --dry-run lists what it would hold; --list; --verify re-checks
                       it; --restore-to DIR extracts it into DIR (never into the live home).
  ps                   Every job and daemon by name: running PID, held or not, last exit and whether
                       it was asked for. Read-only.
  restart NAME         Restart a job or daemon by name. The supervisor stops the old process,
                       confirms it gone by PID and creation time, then starts one; the command waits
                       for that answer. Never kills anything itself.
  stop NAME | --all    Hold a job or daemon (state/holds.json) so nothing starts it, and stop it.
                       --all is the full stop after uninstall, refused while anything could restart.
  start NAME           Release a hold; the supervisor (or ensure) starts it again.
  restart-console      Alias for `restart console`. Never scheduled, never called from the watchdog.
  reconcile            Paper↔live isolation guard: query the real broker account (read-only) and flag
                       any open positions/BP a paper-only suite shouldn't have. On-demand; never trades.
  positions            Live P/L by underlying for the REAL broker account: positions priced from the
                       stream cache first, the feed only for what the cache lacks. --detail for legs,
                       --account <last4> for one account, --json. Read-only; never trades.
  connect              Guided per-module onboarding (--module): set OAuth creds (via the module's own
                       hidden-input tool) and select the live-trading account. Never trades.
  account              List (--module), set (--set <last4|index>), or clear (--clear) a module's
                       designated live-trading account. Masked; never trades.
  calibrate            Per-arm paper calibration readings and their qualification checks; judges no arm.
  run-earnings-entry   Run EarningsAgent's paper entry now (invoked by its daily task).
  run-earnings-exit    Run EarningsAgent's paper exit now (invoked by its daily task).
  ensure-dolt          Start any module's declared Dolt server if down (invoked by its keep-alive task).
  bootstrap            Run the evening jobs that build the income lists' universe once, now (market files,
                       dollar volume, security list, IV rank, liquidity), as the installer does.
  notify-test          Fire a test notification through all configured channels.
  notify-trades        Push new paper entries/exits to the trade channels (also runs on each watchdog tick).
  notify-status        Post the hourly suite-status digest card (own job, webhook push). --close posts
                       the day's CLOSE card (the daily 16:35 job); --force posts on a non-trading day too.
  notify-send          Post a hand-written message (--channel, --file; --kind correction|note,
                       --refers-to <message id>, --image, --date <session>, --dry-run) through the
                       same send and outbound record as every scheduled post.
  sent                 What the suite sent to webhooks: a session's (--date) or the last --days.
                       --stale names inputs changed since a post went out; --verify asks Discord
                       whether each message still exists; --kind narrows; --json for the records.
  secrets-set          Store a webhook URL in the keyring (--channel; --url or prompt). Telegram:
                       --url is the bot token, --chat-id the chat; either omitted is prompted.
  secrets-status       Show which push-channel secrets are configured (secret-free).
  secrets-delete       Remove a stored secret (--channel).
  queue-add            Queue a research task (orchestrator/researchqueue.py), named --study/--step
                       (slugs; step defaults to the kind): --task
                       fetch-chains|fetch-chain-paths|fetch-intraday-chains|fetch-addon-weeklies|fetch-flow|fetch-oi|
                       fetch-sessions|
                       script, --task-args JSON,
                       --output (a script's conclusion file), --not-before / --stop-by (ET,
                       YYYY-MM-DDTHH:MM), --priority N (higher runs first; default 0).
                       Allow-listed kinds only.
  queue-auto           Queue the chain of each declared study, from item 117 on, whose card is whole
                       and whose script is committed on main here and has never been queued; say
                       why any other could not be (the research-auto-queue job runs it).
  fullset-refresh      Plan the full set through the last finished session and queue its chain again,
                       quietly (the fullset-refresh job runs it; says why when it queues nothing).
  library-uncovered    Each library candidate refused because our data did not cover it, as it stands
                       now, with possible fixes per uncovered need. Reads only; queues no fetch.
  library-requeue      Screen again each refused library candidate our data covers now (the
                       library-requeue job runs it). Adds queue rows only.
  library-rescreen     Screen once more, on its long window, each library candidate whose first
                       result had no point with enough trades to be read. Dry run unless --apply;
                       adds queue rows only.
  queue-list           The research queue's rows, newest first (--study narrows), why a queued one
                       waits, and where a finished one's result is.
  queue-cancel         Cancel a queued task (--task-id).
  queue-stop           Stop a running task (--task-id): its runner ends it and everything it
                       started within seconds, removes the progress files and any output this run
                       wrote, and cancels the row.
  queue-retry          Queue a failed or stopped task's job again (--task-id): the same kind,
                       arguments, output, prerequisite and priority, checked as a new row is.
                       Rows held behind the failure wait on the new row.
  queue-dismiss        Set a failed or stopped task aside (--task-id, --why "..."): it stays
                       failed and stops asking for attention.
  study-card           A study's card (--study itemN): why it exists and what its result would
                       change. --card '{json}' writes an older study's card; --acted
                       proposed|done|declined|none (--link, --note) records what was done.
  queue-priority       Reorder a queued task (--task-id, --priority N): the ready row with the
                       highest priority runs next, the oldest among equals.
  queue-run            Run ready tasks one after another, each to its end; --lane vendor|local
                       runs one lane (the research-queue-vendor and research-queue-local[-2] jobs).
  remind-add           Add a dated reminder (orchestrator/reminders.py): --title, --file (the
                       message), --due (ET, YYYY-MM-DDTHH:MM), --done-when / --checks (JSON lists of
                       allow-listed conditions), --renotify-hours. Pushed until --done-when holds.
  remind-list          The reminders, with each live one's conditions as read now.
  remind-done          Close a reminder by hand (--reminder-id, --note).
  automations-legs-convert  Rewrite this machine's automations stored in the older leg spelling
                       (side/right) in the written one (action/qty/side); the module proves no
                       automation loads differently. Dry run unless --apply; one save, backed up.
  remind-cancel        Drop a reminder (--reminder-id).
  remind-run           Push the due reminders, close the met ones (the supervisor's reminders job).
  external-check       Judge one external report file (the path after the verb) against the
                       contract: print what the console card will draw, or every reason it is
                       invalid. Exit 0 valid, 1 invalid. docs/guide/external-reports.md.
  external-run         Run one `external_reports` entry (its id after the verb): the person's
                       script, then the check, then the Discord post when the entry asks for one.
                       The supervisor's `external-<id>` job.
  pipeline             Run an ordered data run's steps (`morning-data` or `evening-data`, after the
                       verb), each as its own subprocess; a failed step stops the run unless it is
                       independent. The result per step is in the job's `status` row and
                       state/pipeline.<name>.json. --fresh ignores steps an earlier failed run
                       today finished. The supervisor's pipeline jobs.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from cherrypick.core.jsonio import write_json_atomic

from cherrypick.notify import Notifier
from cherrypick.notify import secrets as notify_secrets
from cherrypick.orchestrator import (
    accounts,
    backup,
    calibrate,
    configedit,
    connect,
    doctor,
    execution,
    hypotheses,
    init,
    logrotate,
    migrate,
    reconcile,
    report,
    servicecfg,
    settings_serve,
    status_digest,
    studycard,
    tasks,
    timeutil,
    trade_notifier,
    watchdog,
)
from cherrypick.orchestrator import config as cfgmod
from cherrypick.orchestrator import (
    positions as positions_mod,
)
from cherrypick.orchestrator import proc as _proc
from cherrypick.orchestrator.util import (
    CREATE_NO_WINDOW,
    NEW_SESSION,
    atomic_write_json,
    first_json,
    never_throttle,
    port_owner_pid,
)

# The OS scheduler invokes the in-place launcher `pythonw <repo>/run.py <cmd>`. This module is
# <repo>/src/cherrypick/cli.py, so the repo-root launcher is two parents up. (Renamed from
# cherrypick.py to run.py in the src-layout packaging — a root cherrypick.py would shadow the
# cherrypick namespace package — so scheduled tasks must be re-registered via `python run.py install`.)
_LAUNCHER = Path(__file__).resolve().parents[2] / "run.py"


def _emit(obj) -> None:
    # Scheduled tasks run under pythonw.exe where sys.stdout is None; the real work (logs, heartbeats,
    # notifications) is already done by the time we get here, so emitting is best-effort only.
    if sys.stdout is None:
        return
    try:
        json.dump(obj, sys.stdout, indent=2, default=str)
        print()
    except (ValueError, OSError):
        pass


def _module_log(name: str) -> Path:
    return cfgmod.log_file(f"{name}.log")


def _append_log(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"ts": datetime.now(timezone.utc).isoformat(), **record}) + "\n")


# --------------------------------------------------------------------------- install/uninstall
def _ensure_module_checkout(name: str, mcfg: dict) -> dict:
    """Make sure a module's code is on disk before we register its tasks.

    Policy (confirmed): clone only when the managed checkout is absent; never touch an existing one.
    An explicit `path` is a dev-managed working copy — we verify it exists but never clone over it.
    Runs only at install time via the OS shell's `git`, so it stays off the watchdog reliability path.
    """
    root = cfgmod.module_root(mcfg, name)
    if mcfg.get("path"):
        detail = f"in-place path {root}" + ("" if root.exists() else " MISSING")
        return {"ok": root.exists(), "detail": detail}
    if root.exists():
        return {"ok": True, "detail": f"already present at {root}"}
    repo = mcfg.get("repo")
    if not repo:
        return {"ok": False, "detail": "no 'repo' and no 'path' configured; cannot locate module"}
    root.parent.mkdir(parents=True, exist_ok=True)
    argv = ["git", "clone"]
    if mcfg.get("ref"):
        argv += ["--branch", str(mcfg["ref"])]
    argv += [str(repo), str(root)]
    r = subprocess.run(argv, capture_output=True, text=True, creationflags=CREATE_NO_WINDOW)
    if r.returncode != 0:
        return {"ok": False, "detail": f"git clone failed: {(r.stderr or r.stdout).strip()[:200]}"}
    return {"ok": True, "detail": f"cloned to {root}"}


def cmd_install(cfg, force: bool = False) -> None:
    """Install = ONE anchor task + the supervisor daemon. The supervisor derives every job
    (watchdog, notifiers, module loops, dailies) from config each pass, so nothing else needs
    registering — and every legacy per-job task is unconditionally deleted (the eod-digest deletion
    pattern) so the two mechanisms can never double-fire."""
    from cherrypick.orchestrator import supersnap, supervisor

    results = {}
    pyw = cfgmod.pythonw_exe()
    modules = cfgmod.enabled_modules(cfg)

    # Refuse to cut over while any live module (flies, bwb, meic) is armed for today: deleting a
    # legacy live task mid-armed-day must never silently disarm real orders. --force overrides.
    today = timeutil.now_et(cfg.get("timezone", "America/New_York")).date().isoformat()
    for name, mcfg in modules.items():
        if not mcfg.get("live"):
            continue
        rec = supervisor.read_arm_records(cfg).get(name)
        if rec and str(rec.get("date")) == today and not force:
            _emit(
                {
                    "ok": False,
                    "error": f"{name} is LIVE-ARMED for today ({supervisor.arm_record_path(name)}). "
                    "Install would delete its legacy task mid-day. Disarm first "
                    f"(python -m cherrypick.{name}.live_loop --uninstall-task) or re-run with --force.",
                }
            )
            sys.exit(1)

    # "Turn the suite on" means everything: a process someone stopped (`run.py stop`) is started
    # again here, and the report says which, so a hold is never silently carried into a fresh install.
    from cherrypick.orchestrator import holds as _holds

    released = _holds.release_all()
    results["holds"] = {"ok": True, "detail": f"released: {', '.join(released)}" if released else "none held"}

    for name, mcfg in modules.items():
        # Materialize the module checkout; the supervisor spawns its ticks from this path.
        chk = _ensure_module_checkout(name, mcfg)
        results[f"{name}.checkout"] = chk
        if not chk.get("ok"):
            continue

    # The one remaining OS task: a 2-minute keep-alive probe that (re)starts the supervisor.
    # The OS guarantees the probe; the probe guarantees the daemon; the daemon fires everything.
    anchor_tr = tasks.build_tr(pyw, str(_LAUNCHER), "ensure-supervisor")
    service = _service_mode(cfg)
    if service and tasks.exists(supersnap.ANCHOR_TASK):
        # Service mode (optional, `run.py service`): the anchor was set to run with nobody logged on;
        # re-creating it here would quietly put it back to logged-on only.
        results["anchor_task"] = {"ok": True, "detail": "kept as configured (service mode)"}
    else:
        results["anchor_task"] = tasks.create_minute_task(supersnap.ANCHOR_TASK, anchor_tr, 2, run_now=False)

    if os.name == "nt":
        # An unattended Windows PC restarts itself for updates outside its active hours: say so now if
        # that window falls on the suite's day, while the person installing is there (2026-10-09).
        from cherrypick.orchestrator import winupdate

        try:
            results["windows_update"] = winupdate.check_config(cfg)
        except Exception as exc:  # noqa: BLE001 -- advice only; never fails an install
            results["windows_update"] = {"status": "unknown", "detail": f"{type(exc).__name__}: {exc}"}
        if results["windows_update"].get("status") == "warn":
            print(f"WARNING: {results['windows_update']['detail']}", file=sys.stderr)

    results.update(_service_boot_start(cfg, True))  # `uninstall` turned it off

    # Start the supervisor now rather than waiting for the anchor's first fire.
    if supersnap.supervisor_alive():
        results["supervisor"] = {"ok": True, "detail": "already running"}
    else:
        started = _start_supervisor(cfg)
        results["supervisor"] = {"ok": started, "detail": "started" if started else "start failed"}

    # Unconditionally delete every legacy per-job task (idempotent — deleting an absent task is a
    # successful no-op), so a partially-cutover box can't have schtasks and the supervisor both
    # firing the same command.
    for legacy in tasks.legacy_task_names(cfg):
        results[f"legacy.{legacy}"] = tasks.delete(legacy)

    # Start the standalone market-data producer (top-level `streamer`) if enabled — the same
    # start-detached-if-down contract as a service. The watchdog keeps it alive in-session thereafter;
    # its single-instance guard prevents a duplicate start (e.g. if it's already running).
    # One producer per instance (`streamer.instances`, a login each), each under its own label.
    for label, streamer_spec in cfgmod.streamer_specs(cfg).items():
        sroot = cfgmod.module_root(streamer_spec, "streamer")
        results[label] = (
            _ensure_daemon(sroot, streamer_spec, label, producer=True)
            if sroot.exists()
            else {"ok": False, "detail": f"checkout not found at {sroot}"}
        )

    # generic background services (e.g. the gex spot-trail recorder): start each detached if it's down.
    # The watchdog keeps them alive thereafter; single-instance guards prevent duplicate starts.
    for svc in cfgmod.enabled_services(cfg):
        sroot = cfgmod.module_root(svc, svc["id"])
        results[f"service.{svc['id']}"] = (
            _ensure_daemon(sroot, svc)
            if sroot.exists()
            else {"ok": False, "detail": f"checkout not found at {sroot}"}
        )

    _emit({"ok": all(v.get("ok", True) for v in results.values()), "installed": results})


def _ensure_daemon(root: Path, spec: dict, stamp_id: str | None = None, *, producer: bool = False) -> dict:
    """Ensure a detached background daemon is up: check `status_argv` (prints {"running": bool}) and
    launch `start_argv` detached if it is down. Shared by the streamer and the generic `services`.

    A launch here is also where the config stamp comes from — `install` is what usually FOLLOWS a
    config edit, so stamping the freshly started process is what lets a later edit be detected as
    stale (see servicecfg). An already-running daemon is stamped too, adopting whatever it has.
    `producer` marks a market-data streamer, whose stamp also carries the subscription union.
    """
    try:
        r = subprocess.run(
            [cfgmod.python_exe(), *spec["status_argv"]],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=15,
            creationflags=CREATE_NO_WINDOW,
        )
        running = bool(first_json(r.stdout).get("running")) if r.returncode == 0 else False
    except Exception:
        running = False
    if running:
        _stamp_service_config(root, spec, stamp_id, producer=producer)
        return {"ok": True, "detail": "already running"}
    started = watchdog._start_streamer(root, spec["start_argv"])
    if started:
        _stamp_service_config(root, spec, stamp_id, producer=producer)
    return {"ok": started, "detail": "started" if started else "start failed"}


def _stamp_service_config(
    root: Path, spec: dict, stamp_id: str | None = None, *, producer: bool = False
) -> None:
    """Record what config a daemon was launched with. `services[]` entries name themselves with `id`;
    the streamer block carries none, so its caller passes the same label the watchdog stamps under
    ("streamer") — the two must agree or every tick would see a missing stamp.

    A `producer` also stamps the stream-request union it just bound, for the same reason: install is
    what usually follows the config edit, and a producer started here subscribed exactly today's
    union. Without it the first watchdog tick would adopt that union instead of comparing against it,
    silently absorbing any request change made between the install and that tick.
    """
    sid = stamp_id or spec.get("id")
    if not sid:
        return
    try:
        from cherrypick.core import streamrequests as _sr

        digest, source = servicecfg.effective_config(spec, root)
        # A producer instance bound its OWN folder's union, so that is the one stamped.
        with _sr.instance(spec.get("instance")):
            subs = servicecfg.subscription_snapshot() if producer else None
        servicecfg.write_stamp(sid, digest, source, subs)
    except Exception:  # stamping is a convenience, never a reason to fail an install
        pass


def _format_uninstall_report(results: dict[str, dict]) -> tuple[str, int]:
    """Render `cmd_uninstall`'s per-task results the way `doctor.format_report` renders checks --
    `[ OK ]`/`[FAIL]` lines a walk-away user can scan, not a JSON blob they have to parse to learn
    whether every task actually went away. Also names what uninstall deliberately leaves running,
    since that's exactly the ambiguity a user reaching for "stopped and confirmed stopped" needs
    resolved without having to already know the /uninstall doc by heart."""
    lines = ["cherrypick uninstall", "=" * 60]
    worst = 0
    for name, r in results.items():
        ok = r.get("ok", True)
        worst = max(worst, 0 if ok else 1)
        lines.append(f"{'[ OK ]' if ok else '[FAIL]'} {name:<24} {r.get('detail', '')}")
    lines += [
        "-" * 60,
        "Left running by design (uninstall does not touch these):",
        "  - streamer (packages/streamer) -- the suite's shared market-data producer",
        "  - the console (packages/console) on :5070 -- the supervisor owned it, but node is its",
        "    GRANDchild (run.py is a launcher), so it outlives the daemon. Kill the TREE to stop it.",
        "  - Dolt sql-server on :3306, if something outside cherrypick started it",
        "  Stop these yourself for a full stop -- see docs/operations.md.",
        "=" * 60,
        f"Result: {'ALL REMOVED' if worst == 0 else 'FAILURES -- action needed'}",
    ]
    return "\n".join(lines), worst


def cmd_uninstall(cfg) -> None:
    """Unschedule + stop, in the one order that can't resurrect anything: anchor task first (so
    nothing restarts the supervisor), then the supervisor itself (stop file, then terminate), then
    every legacy task name (idempotent; covers a pre-cutover box too), then the managed services."""
    import time as _time

    from cherrypick.orchestrator import supersnap, supervisor
    from cherrypick.orchestrator.util import pid_alive, read_json

    results = {}
    # 1. The anchor goes first — deleting it after stopping the supervisor would leave a window
    # where the next probe fire restarts what we're stopping (the old dolt-keep-alive hazard).
    results["anchor_task"] = tasks.delete(supersnap.ANCHOR_TASK)

    # A Linux service would bring the suite back at the next boot.
    results.update(_service_boot_start(cfg, False))

    # 2. Stop the supervisor: polite stop file, ≤10s wait, then terminate.
    pid = (read_json(supervisor.heartbeat_path()) or {}).get("pid")
    if pid and pid_alive(pid):
        supervisor.request_stop()
        deadline = _time.time() + 10
        while _time.time() < deadline and pid_alive(pid):
            _time.sleep(0.5)
        if pid_alive(pid):
            supervisor._terminate_pid(pid)
            results["supervisor"] = {"ok": not pid_alive(pid), "detail": f"terminated pid {pid}"}
        else:
            results["supervisor"] = {"ok": True, "detail": f"stopped cleanly (pid {pid})"}
    else:
        results["supervisor"] = {"ok": True, "detail": "not running"}

    # 3. A surviving live arm record on a stopped box is a silent live loop — remove it and say so.
    for name, mcfg in cfgmod.enabled_modules(cfg).items():
        if not mcfg.get("live"):
            continue
        rec_path = supervisor.arm_record_path(name)
        if rec_path.exists():
            try:
                rec_path.unlink()
                results[f"{name}.live_arm"] = {
                    "ok": True,
                    "detail": "LIVE ARM RECORD REMOVED — check the broker UI for resting orders",
                }
            except OSError as exc:
                results[f"{name}.live_arm"] = {"ok": False, "detail": str(exc)}

    # 4. Every legacy per-job task by its resolved name (idempotent — also cleans a pre-cutover box).
    for legacy in tasks.legacy_task_names(cfg):
        results[f"legacy.{legacy}"] = tasks.delete(legacy)
    # Stop generic background services (e.g. the gex recorder) — unlike the streamer, these are the
    # orchestrator's own daemons, so a full uninstall stops them.
    for svc in cfgmod.enabled_services(cfg):
        # Drop the launch stamp either way: a stopped service's stamp describes a process that no
        # longer exists, and leaving it behind would make the next install's adopt look like a
        # config change and recycle a freshly started daemon for nothing.
        servicecfg.clear_stamp(svc["id"])
        if svc.get("stop_argv"):
            sroot = cfgmod.module_root(svc, svc["id"])
            try:
                r = subprocess.run(
                    [cfgmod.python_exe(), *svc["stop_argv"]],
                    cwd=str(sroot),
                    capture_output=True,
                    text=True,
                    timeout=15,
                    creationflags=CREATE_NO_WINDOW,
                )
                results[f"service.{svc['id']}"] = {
                    "ok": r.returncode == 0,
                    "detail": (r.stdout or r.stderr).strip()[:200],
                }
            except Exception as exc:
                results[f"service.{svc['id']}"] = {"ok": False, "detail": str(exc)}
    report, worst = _format_uninstall_report(results)
    print(report)
    sys.exit(0 if worst == 0 else 1)


# --------------------------------------------------------------------------- status
def cmd_upgrade(cfg, args) -> None:
    """`upgrade` / `upgrade --rollback` (orchestrator.upgrade). Prints its own progress; exit 1 on a
    refusal or a step that stopped."""
    from cherrypick.orchestrator import upgrade as _upgrade

    opts = _upgrade.Options(
        to=args.to, yes=args.yes, force_window=args.force_window, dry_run=args.dry_run, rollback=args.rollback
    )
    sys.exit(_upgrade.run(cfg, opts))


def cmd_migrations(args) -> None:
    """Applied and pending data migrations; `--dry-run` previews and `--apply` runs the pending ones."""
    from cherrypick.orchestrator import migrations

    if args.apply or args.dry_run:
        res = migrations.run_pending(dry_run=not args.apply)
        _emit(res)
        if not res["ok"]:
            sys.exit(1)
        return
    _emit(migrations.listing())


def cmd_status(cfg) -> None:
    from cherrypick.orchestrator import datagaps, supersnap, timeutil

    # Supervisor-driven boxes report the job registry (+ the anchor task's OS truth) — the
    # `registry_snapshot` schtasks sweep survives only as the pre-cutover fallback.
    if supersnap.supervisor_alive():
        out = {"supervisor": supersnap.supervisor_snapshot(cfg), "heartbeats": {}}
    else:
        out = {"tasks": tasks.registry_snapshot(cfg), "heartbeats": {}}
    for hb in (
        "watchdog.last.json",
        "earnings_entry.last.json",
        "earnings_exit.last.json",
    ):
        p = cfgmod.STATE_DIR / hb
        if p.exists():
            try:
                out["heartbeats"][hb] = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                out["heartbeats"][hb] = {"error": "unreadable"}
    out["data_gaps"] = datagaps.recent(timeutil.now_et().date())
    _emit(out)


# --------------------------------------------------------------------------- dolt keep-alive
def _dolt_service_dir(svc: dict) -> Path:
    """Resolve a `dolt_service.data_dir` portably: expand `~`, and resolve a relative path against the
    cherrypick runtime ROOT. Config must not carry absolute/machine paths (a portability guardrail)."""
    p = Path(svc.get("data_dir", "")).expanduser()
    if not p.is_absolute():
        p = (cfgmod.ROOT / p).resolve()
    return p


def _start_dolt(data_dir: Path) -> bool:
    """Launch `dolt sql-server` detached from data_dir (benign, no window; dolt refuses to double-bind
    the port). `dolt` comes from PATH so no install path is hardcoded."""
    if not data_dir.exists():
        return False
    try:
        flags = 0
        if os.name == "nt":
            flags = 0x00000008 | 0x08000000 | 0x00000200  # DETACHED | NO_WINDOW | NEW_GROUP
        proc = subprocess.Popen(
            ["dolt", "sql-server"],
            cwd=str(data_dir),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
            start_new_session=NEW_SESSION,  # POSIX: out of this process's group (DETACHED's twin)
        )
        # A long-lived server started outside the supervisor's _spawn: opted out of Windows power
        # throttling the same way (util.never_throttle, the 2026-11-03 boundary).
        child = getattr(proc, "_handle", None)
        if child is not None:
            never_throttle(int(child))
        return True
    except OSError:
        return False


def _ensure_dolt(cfg) -> None:
    """Idempotently ensure each module's declared Dolt server is up. Invoked by the per-module
    `dolt_service` keep-alive task. Decision is stdlib-only (socket reachability); remediation is a
    benign, non-trading subprocess start — it never touches the broker or a paper DB. Keeping the port
    occupied also stops a module runner from self-starting an empty Dolt in the wrong directory."""
    from cherrypick.orchestrator import holds

    results = {}
    held = holds.is_held(_proc.DOLT_DAEMON)
    for name, mcfg in cfgmod.dolt_hosts(cfg).items():
        paper = mcfg.get("paper", {})
        svc = paper.get("dolt_service")
        if not svc:
            continue
        host = paper.get("dolt_host", "127.0.0.1")
        port = paper.get("dolt_port", 3306)
        if watchdog._dolt_reachable(host, port):
            results[name] = {"ok": True, "detail": "already up"}
            continue
        if held:
            # Stopped on purpose (`run.py stop dolt-server`, or a restart's gap): not ours to undo.
            results[name] = {"ok": True, "detail": f"held -- {holds.describe(_proc.DOLT_DAEMON, held)}"}
            continue
        data_dir = _dolt_service_dir(svc)
        started = _start_dolt(data_dir)
        results[name] = {
            "ok": started,
            "detail": f"started in {data_dir}" if started else f"start failed (missing dir? {data_dir})",
        }
    _emit({"ok": all(v["ok"] for v in results.values()) if results else True, "dolt": results})


def _dolt_target(cfg) -> dict | None:
    """The one Dolt sql-server the suite runs: the first module `config.dolt_hosts` names (every
    reader of Dolt shares the one server and port)."""
    for mcfg in cfgmod.dolt_hosts(cfg).values():
        paper = mcfg.get("paper", {})
        if paper.get("dolt_service"):
            return {
                "data_dir": _dolt_service_dir(paper["dolt_service"]),
                "host": paper.get("dolt_host", "127.0.0.1"),
                "port": int(paper.get("dolt_port", 3306)),
            }
    return None


def cmd_dolt_server(cfg, action: str) -> None:
    """`dolt-server-status|start|stop`: the managed-daemon contract (`proc.daemons`) for the Dolt
    sql-server, so `run.py status|start|stop|restart dolt-server` work like the streamer's -- and
    under the Windows service go through the supervisor (`daemonreq`), the only process allowed to
    stop a server it started from session 0 (2026-10-09). Status and start print one JSON object.

    Stop ends the process LISTENING on the Dolt port, and only if that process is dolt: a guess is
    never acted on (`util.port_owner_pid` returns None rather than one). Dolt's storage is journaled,
    so a stop is what a crash would be, which it recovers from on start."""
    target = _dolt_target(cfg)
    if target is None:
        _emit({"ok": False, "running": False, "error": "no Dolt server is wanted (config.dolt_hosts)"})
        sys.exit(1)
    host, port = target["host"], target["port"]
    up = watchdog._dolt_reachable(host, port)
    pid = port_owner_pid(port) if up else None
    if action == "status":
        _emit({"ok": True, "running": up, "pid": pid, "port": port, "data_dir": str(target["data_dir"])})
        return
    if action == "start":
        if up:
            _emit({"ok": True, "running": True, "pid": pid, "detail": "already running"})
            return
        started = _start_dolt(target["data_dir"])
        _emit({"ok": started, "detail": "started" if started else f"start failed in {target['data_dir']}"})
        sys.exit(0 if started else 1)
    if not up:
        _emit({"ok": True, "running": False, "detail": "not running"})
        return
    rec = _stop_dolt_pid(pid)
    _emit(rec)
    sys.exit(0 if rec["ok"] else 1)


def _image_name(pid: int) -> str | None:
    """A process's executable name, or None when it cannot be read (never a guess)."""
    try:
        import psutil  # type: ignore

        return psutil.Process(pid).name()
    except ImportError:
        pass
    except Exception:
        return None
    try:
        if os.name == "nt":
            r = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                timeout=15,
                creationflags=CREATE_NO_WINDOW,
            )
            first = (r.stdout or "").strip().splitlines()[:1]
            name = first[0].split(",")[0].strip('"') if first and first[0].startswith('"') else ""
            return name or None
        comm = Path(f"/proc/{pid}/comm")
        return comm.read_text().strip() if comm.exists() else None
    except Exception:
        return None


def _stop_dolt_pid(pid: int | None, *, terminate=None, name_of=None) -> dict:
    """End `pid` if it is a dolt process; refuse anything else, and an unknown owner."""
    from cherrypick.orchestrator import supervisor as _sup

    terminate = terminate or _sup._terminate_tree
    name_of = name_of or _image_name
    if pid is None:
        return {
            "ok": False,
            "error": "the Dolt port is open but its owner could not be identified; nothing stopped",
        }
    name = (name_of(pid) or "").lower()
    if not name.startswith("dolt"):
        shown = name or "unreadable"
        return {"ok": False, "error": f"pid {pid} on the Dolt port is {shown!r}, not dolt; nothing stopped"}
    if not terminate(pid):
        return {"ok": False, "error": f"could not stop dolt pid {pid}", "pid": pid}
    return {"ok": True, "stopped_pid": pid}


def dolt_sql_argv(target: dict, database: str, query: str) -> list[str]:
    """A `dolt sql` that connects to the running server by address -- never by the
    `.dolt/sql-server.info` file, which a bare `dolt` command reads and, on Windows, DELETES when the
    server was started by the service: dolt's liveness check treats OpenProcess's Access Denied as a
    dead process (dolt 2.4 `process_windows.go`), and without the file the CLI opens the clone
    read-only while the server holds its lock (2026-10-09: every `dolt pull` failed)."""
    return [
        "dolt",
        "--host",
        str(target["host"]),
        "--port",
        str(target["port"]),
        "--no-tls",
        "-u",
        "root",
        "-p",
        "",
        "--use-db",
        database,
        "sql",
        "-q",
        query,
    ]


def cmd_dolt_sql(cfg, database: str | None, query: str | None) -> None:
    """`run.py dolt-sql <database> --query "..."`: a query through the running server, the safe way
    to look at the suite's Dolt clones by hand (`dolt_sql_argv` says why a bare `dolt` is not)."""
    target = _dolt_target(cfg)
    if target is None or not database or not query:
        _emit(
            {"ok": False, "error": 'usage: run.py dolt-sql <database> --query "<sql>" (needs a dolt_service)'}
        )
        sys.exit(2)
    r = subprocess.run(
        dolt_sql_argv(target, database, query),
        capture_output=True,
        text=True,
        timeout=600,
        creationflags=CREATE_NO_WINDOW,
    )
    sys.stdout.write(r.stdout)
    sys.stderr.write(r.stderr)
    sys.exit(r.returncode)


# --------------------------------------------------------------------------- earnings runners
def _run_earnings(cfg, phase: str) -> None:
    """phase = 'entry' | 'exit'. Invoked by the daily scheduled task."""
    tz = cfg.get("timezone", "America/New_York")
    holidays = timeutil.load_holidays()
    now = timeutil.now_et(tz)
    today = now.strftime("%Y-%m-%d")
    mcfg = cfg.get("modules", {}).get("earnings")
    hb_path = cfgmod.state_file(f"earnings_{phase}.last.json")
    log_path = _module_log("earnings_paper")

    if not mcfg or not mcfg.get("enabled"):
        _emit({"ok": True, "skipped": "earnings module disabled"})
        return
    if not timeutil.is_trading_day(now, holidays):
        rec = {"date": today, "ok": True, "skipped": "not a trading day", "phase": phase}
        write_json_atomic(hb_path, rec)
        _append_log(log_path, rec)
        _emit(rec)
        return

    paper = mcfg["paper"]
    root = cfgmod.module_root(mcfg, "earnings")
    argv = [a.replace("{today}", today) for a in paper[f"{phase}_argv"]]

    try:
        r = subprocess.run(
            [cfgmod.python_exe(), *argv],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=1800,
            creationflags=CREATE_NO_WINDOW,
        )
        try:
            result = json.loads(r.stdout or "{}")
        except json.JSONDecodeError:
            result = {"raw": (r.stdout or "")[:2000]}
        ok = r.returncode == 0 and result.get("ok", True) is not False
        error = None if ok else (result.get("error") or (r.stderr or "")[:500])
    except Exception as exc:
        ok, result, error = False, {}, f"{type(exc).__name__}: {exc}"

    rec = {
        "date": today,
        "phase": phase,
        "ok": ok,
        "error": error,
        "opened": (result or {}).get("opened"),
        "closed": (result or {}).get("closed"),
        "stranded": (result or {}).get("stranded"),
    }
    write_json_atomic(hb_path, rec)
    _append_log(log_path, {**rec, "result": result})

    if not ok:
        Notifier(cfg.get("notify")).notify(
            "CRITICAL",
            f"earnings.{phase}",
            f"Earnings paper {phase} failed",
            f"{error or 'see logs/earnings_paper.log'}",
        )
    elif rec["stranded"]:
        # The run itself succeeded but left positions it could not close for a second
        # (or later) consecutive sweep. Silent stranding is how a position vanishes from
        # every closed-trade metric -- say so, once per daily run, while it persists.
        names = ", ".join(
            f"{s.get('symbol', '?')} ({s.get('reason', 'unknown')} x{s.get('close_attempts', '?')})"
            for s in rec["stranded"][:5]
        )
        Notifier(cfg.get("notify")).notify(
            "WARNING",
            "earnings.stranded",
            f"Earnings paper: {len(rec['stranded'])} position(s) stranded at close",
            names,
        )

    # Push any fills this run produced right away instead of waiting for the next trade-notify tick.
    # Best-effort: a notify hiccup must never fail the scheduled earnings run itself.
    if ok:
        try:
            trade_notifier.run(cfg)
        except Exception:
            pass
    _emit(rec)


def _run_review(cfg, *, final: bool) -> None:
    """Invoked by the two daily review passes (see cfgmod.review_settings). Runs packages/review,
    which reads every module's ledger read-only and writes only into its own home.

    Two passes because the modules do not all finish together: the provisional pass captures the
    0DTE modules complete with earnings still carrying overnight, and the final pass the next
    morning closes that session out. `--final` also re-runs the reconciliation, which re-counts each
    module with independent SQL -- a scope difference between the fact set and a ledger is worth
    knowing about the morning it appears, not whenever someone next looks. It runs with `--rebuild`:
    review rebuilds each final set that a ledger correction left disagreeing and checks it again, so
    only what still disagrees afterwards is a warning, and the rebuilt sessions ride in the record.

    WHICH session the final pass closes out is review's own contract, not this scheduler's, so no
    `--session` is passed: `cherrypick.review build --final` resolves the prior trading day itself
    (facts.session_to_finalise). This docstring described that behaviour for a while before the
    code did -- review defaulted to today, so the 10:15 pass finalised the session it was running
    45 minutes into. Keep the knowledge on review's side; a second copy here is a second thing to
    drift.

    A failure here is a WARNING, never CRITICAL: nothing downstream of this places, closes or sizes
    anything, so the cost of a bad pass is a missing report. The suite keeps trading either way.
    """
    hb_path = cfgmod.state_file("review.last.json")
    log_path = _module_log("review")
    verb = "final" if final else "provisional"

    argv = ["-m", "cherrypick.review", "build"] + (["--final"] if final else [])
    try:
        r = subprocess.run(
            [cfgmod.python_exe(), *argv],
            capture_output=True,
            text=True,
            timeout=900,
            creationflags=CREATE_NO_WINDOW,
        )
        try:
            result = json.loads(r.stdout or "{}")
        except json.JSONDecodeError:
            result = {"raw": (r.stdout or "")[:2000]}
        ok = r.returncode == 0 and result.get("ok", True) is not False
        error = None if ok else (result.get("error") or (r.stderr or "")[:500])
    except Exception as exc:
        ok, result, error = False, {}, f"{type(exc).__name__}: {exc}"

    reconciled = None
    if ok and final:
        try:
            rr = subprocess.run(
                [cfgmod.python_exe(), "-m", "cherrypick.review", "reconcile", "--rebuild"],
                capture_output=True,
                text=True,
                timeout=1800,  # up to 30 rebuilds (each a full build and render) beside the checks
                creationflags=CREATE_NO_WINDOW,
            )
            reconciled = json.loads(rr.stdout or "{}")
        except Exception as exc:  # noqa: BLE001 -- a failed check must not fail the report
            reconciled = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    rec = {
        "ok": ok,
        "pass": verb,
        "error": error,
        "session": (result or {}).get("session"),
        "status": (result or {}).get("status"),
        "reconciled": reconciled,
    }
    write_json_atomic(hb_path, rec)
    _append_log(log_path, {**rec, "result": result})

    notifier = Notifier(cfg.get("notify"))
    if not ok:
        notifier.notify(
            "WARNING", "review", f"Suite review ({verb}) failed", f"{error or 'see logs/review.log'}"
        )
    elif reconciled and reconciled.get("ok") is False:
        # The fact set built, but it does not agree with the ledgers it claims to summarise. That is
        # a data-integrity finding, not a cosmetic one -- every surface reads this artifact.
        attempts = reconciled.get("rebuilt") or []
        if reconciled.get("error"):
            # The check itself did not finish (a timeout, unreadable output): say that, not "0 disagree".
            body = f"the reconciliation did not finish: {reconciled['error']}"
        else:
            body = f"{len(reconciled.get('failures') or [])} session(s) disagree with their ledgers"
            if attempts:
                failed = sum(1 for r in attempts if not r.get("ok"))
                body += f" after rebuilding {len(attempts) - failed}" + (
                    f" ({failed} rebuild(s) failed)" if failed else ""
                )
        notifier.notify("WARNING", "review", "Suite review reconciliation mismatch", body)
    _emit(rec)


def _manage_post_due(cfg, session: str | None, every: int, sig: list[str] | None = None) -> bool:
    """Whether this manage run posts, and, when it does, the record of it for the next run to read.

    With `sig` (the trades needing action, `managepost.signature`; given while `manage.on_change` is on)
    a run posts when that set differs from the last post's, `every` minutes being the floor between posts
    (`managepost.post_due_on_change`). Without it, by the timer alone (`managepost.post_due`) over
    `state/manage.last_post.json`."""
    from cherrypick.orchestrator import managepost

    path = cfgmod.state_file("manage.last_post.json")
    try:
        last = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        last = None
    now = timeutil.now_et(cfg.get("timezone", "America/New_York"))
    if sig is None:
        if not managepost.post_due(last, now, session, every):
            return False
        write_json_atomic(path, {"session": session, "at": now.isoformat()}, indent=None)
        return True
    if not managepost.post_due_on_change(last, now, session, every, sig):
        return False
    write_json_atomic(path, {"session": session, "at": now.isoformat(), "signature": sig}, indent=None)
    return True


def _run_manage(cfg) -> None:
    """Invoked by the daily manage-eval job (see cfgmod.manage_settings), or by hand.

    Takes the broker snapshot here (orchestrator/managesnap.py: three read-only broker reads) and hands
    it to packages/manage, which judges it against the configured ruleset and writes the evaluation
    into its own home for the console. The evaluation is advice: nothing on this path places, closes
    or sizes an order, so a failed pass costs a missing page and is a WARNING.
    """
    _emit(_manage_full(cfg, "scheduled run"))


def _manage_full(cfg, reason: str = "scheduled run") -> dict:
    """One full snapshot and evaluation, its posts included; the run's record. The scheduled runs call it
    through `_run_manage`, and `manage-marks` calls it on the minute a fill or a new day needs one
    (`managerefresh.why_full`)."""
    from cherrypick.orchestrator import managesnap

    hb_path = cfgmod.state_file("manage.last.json")
    log_path = _module_log("manage")
    settings = cfgmod.manage_settings(cfg)
    result: dict = {}
    try:
        snapshot = managesnap.build(cfg)
        snap_path = cfgmod.state_file("manage.snapshot.json")
        write_json_atomic(snap_path, snapshot)
        if not (snapshot.get("positions") or {}).get("ok"):
            raise RuntimeError(
                (snapshot.get("positions") or {}).get("error") or "broker positions unavailable"
            )
        r = subprocess.run(
            [cfgmod.python_exe(), "-m", "cherrypick.manage", "evaluate", "--snapshot", str(snap_path)],
            capture_output=True,
            text=True,
            timeout=300,
            creationflags=CREATE_NO_WINDOW,
        )
        try:
            result = json.loads(r.stdout or "{}")
        except json.JSONDecodeError:
            result = {"raw": (r.stdout or "")[:2000]}
        ok = r.returncode == 0 and result.get("ok", True) is not False
        error = None if ok else (result.get("error") or (r.stderr or "")[:500])
        if snapshot.get("metrics_error"):
            result["metrics_error"] = snapshot["metrics_error"]
    except Exception as exc:
        ok, error = False, f"{type(exc).__name__}: {exc}"

    counts = (result or {}).get("counts") or {}
    # `reason` says why this run happened (the scheduled time, a fill, a position change, a scan): in the
    # run record the console and `status` read, and in the post.
    rec = {
        "ok": ok,
        "error": error,
        "session": (result or {}).get("session"),
        "counts": counts,
        "reason": reason,
    }
    write_json_atomic(hb_path, rec)
    _append_log(log_path, {**rec, "result": result})

    notifier = Notifier(cfg.get("notify"))
    written = (result or {}).get("written")
    try:
        doc = json.loads(Path(written).read_text(encoding="utf-8")) if ok and written else {}
    except (OSError, json.JSONDecodeError):
        doc = {}
    from cherrypick.orchestrator import managepost

    # While runs follow the account, a post follows the trades needing action, not the clock.
    sig = managepost.signature(doc) if doc and settings["on_change"]["enabled"] else None
    if not ok:
        notifier.notify(
            "WARNING", "manage", "Position evaluation failed", f"{error or 'see logs/manage.log'}"
        )
    elif doc.get("early") or doc.get("pre_open"):
        # Marks from before the open, or its first half hour, are not to be acted on: the list waits
        # for the first run past `early.verdicts_from` (needs-a-look still posts, below).
        rec["list_held"] = "early" if doc.get("early") else "pre_open"
    elif settings["notify"] and _manage_post_due(cfg, rec["session"], settings["notify_every_minutes"], sig):
        # A run posts its list, the all-hold one included: the runs are at times a person chose
        # (`manage.at`, `manage.also_at`) to read what needs managing -- no more often than
        # `manage.notify_every_minutes`, so frequent runs refresh the console without flooding Discord.
        # With `manage.on_change` on, only when the trades needing action changed (see above).
        at = timeutil.now_et(cfg.get("timezone", "America/New_York")).strftime("%H:%M")
        if doc:
            title, message, embed = managepost.build(doc, at, reason)
        else:
            acting = {a: n for a, n in counts.items() if a not in managepost.QUIET}
            title = "Position evaluation"
            message = (
                ", ".join(f"{n} {a.lower().replace('_', ' ')}" for a, n in sorted(acting.items()))
                or "nothing needs action"
            ) + "; see the console's Live page"
            embed = None
        notifier.notify(
            "INFO", "manage", title, message, embed, session=rec["session"], inputs=[written] if doc else ()
        )
    if ok:
        _manage_attention(cfg, settings, written, rec["session"], notifier)
    return rec


def _manage_attention(cfg, settings: dict, written: str | None, session: str | None, notifier) -> None:
    """Post the evaluation's needs-a-look names not yet posted today, and the day's loss once a session
    when it crosses its alert (managealert.py). Best effort: a failure here is logged and never fails
    the run that wrote the evaluation."""
    from cherrypick.orchestrator import managealert

    posts = []
    if settings.get("attention_notify"):
        posts.append(("manage-attention", managealert.run, "manage.attention-alerts.json"))
    if settings.get("day_loss_notify"):
        posts.append(("manage-day-loss", managealert.run_day_loss, "manage.day-loss-alert.json"))
    for job, post, state in posts:
        try:
            post(written, session, cfgmod.state_file(state), notifier)
        except Exception as exc:  # noqa: BLE001 -- an alert is a side effect; the evaluation is the product
            _append_log(_module_log("manage"), {"job": job, "error": f"{type(exc).__name__}: {exc}"})


def _run_time_spreads(cfg, force: bool = False) -> None:
    """The time-spread scanner: the `manage-time-spreads` job at
    about 10:30 ET on trading days, or by hand (`--force` scans outside regular hours). Runs the
    read-only scan script, then, when manage is on and the scan wrote the day's file, one full manage
    snapshot so Live, portfolio sizes the new rows now rather than at the next full run. Advice only:
    nothing on this path places an order."""
    from cherrypick.orchestrator import jobspec

    launcher = str(Path(__file__).resolve().parents[2] / "run.py")
    script = jobspec._suite_script(launcher, "fetch_time_spreads.py")
    log_path = _module_log("manage")
    try:
        r = subprocess.run(
            [cfgmod.python_exe(), script, *(["--force"] if force else [])],
            capture_output=True,
            text=True,
            timeout=1200,
            creationflags=CREATE_NO_WINDOW,
        )
        try:
            result = json.loads(r.stdout or "{}")
        except json.JSONDecodeError:
            result = {"raw": (r.stdout or "")[-2000:]}
        ok = r.returncode == 0 and result.get("ok", True) is not False
        error = None if ok else (result.get("reason") or (r.stderr or "")[-500:])
    except Exception as exc:  # noqa: BLE001 -- a failed scan is a missing card, never a trade
        ok, result, error = False, {}, f"{type(exc).__name__}: {exc}"
    rec = {
        "job": "time-spreads",
        "ok": ok,
        "error": error,
        **{k: result.get(k) for k in ("written", "passing", "structures")},
    }
    _append_log(log_path, rec)
    if ok and result.get("written") and cfgmod.manage_settings(cfg)["enabled"]:
        rec["manage"] = _manage_full(cfg, "time-spread scan").get("ok")
    _emit({**result, **rec})
    if not ok:
        sys.exit(1)


def _run_income_refresh() -> None:
    """The `report-income-refresh` job: the income chains read again during the day, then, only when that
    read was complete, the income lists built from them. Both write their own `intraday` files; the recorded
    lists are untouched. Outside the measuring window (the afternoon of an early close) there is nothing to
    refresh and nothing is lost, so that run is not a failure. Read-only against the broker."""
    from cherrypick.core import exitcodes

    from cherrypick.orchestrator import jobspec

    launcher = str(Path(__file__).resolve().parents[2] / "run.py")
    fetch = jobspec._suite_script(launcher, "fetch_screener_greeks.py")
    steps = (
        ("fetch", [fetch, "income", "--intraday"], 1500),
        ("lists", ["-m", "cherrypick.technicals", "income-lists", "--intraday"], 300),
    )
    rec: dict = {"job": "income-refresh", "ok": True, "error": None}
    for step, args, timeout in steps:
        try:
            r = subprocess.run(
                [cfgmod.python_exe(), *args],
                capture_output=True,
                text=True,
                timeout=timeout,
                creationflags=CREATE_NO_WINDOW,
            )
            result = first_json(r.stdout) or {}
            code = r.returncode
            said = result.get("reason") or result.get("problem") or (r.stderr or "")[-500:] or f"exit {code}"
        except Exception as exc:  # noqa: BLE001 -- the page keeps the last list
            result, code, said = {}, 1, f"{type(exc).__name__}: {exc}"
        if step == "fetch" and code == exitcodes.EXIT_LOST:
            rec["skipped"] = result.get("skipped") or "outside the measuring window"
            break
        rec[step] = {k: result[k] for k in ("names", "planned", "quoted", "rows", "seconds") if k in result}
        if code != 0:
            rec.update(ok=False, error=f"{step}: {said}")
            break
    _emit(rec)
    if not rec["ok"]:
        print(rec["error"], file=sys.stderr)
        sys.exit(1)


def _run_exit_plans(cfg) -> None:
    """The `manage-exit-plans` job: when today's income lists are newer than the exit plans made from
    them, hand the file to `packages/manage exit-plans`. The lists can land hours late or be built again,
    so the job looks every few minutes and does nothing when the plans are current. Advice only: no broker
    read, and nothing on this path places an order."""
    today = timeutil.now_et(cfg.get("timezone", "America/New_York")).date().isoformat()
    from cherrypick.core import home

    lists = home.data_dir("technicals", env="TECHNICALS_DATA_DIR") / "income-lists" / f"{today}.json"
    plans = home.data_dir("manage", env="MANAGE_DATA_DIR") / f"exit-plans-{today}.json"

    def read(path: Path, field: str):
        try:
            return json.loads(path.read_text(encoding="utf-8")).get(field)
        except (OSError, ValueError):
            return None

    built = read(lists, "built_at")
    if built is None:
        _emit({"ok": True, "skipped": "no income lists today"})
        return
    if read(plans, "lists_built_at") == built:
        _emit({"ok": True, "skipped": "the plans are current"})
        return
    try:
        r = subprocess.run(
            [cfgmod.python_exe(), "-m", "cherrypick.manage", "exit-plans", "--lists", str(lists)],
            capture_output=True,
            text=True,
            timeout=300,
            creationflags=CREATE_NO_WINDOW,
        )
        try:
            result = json.loads(r.stdout or "{}")
        except json.JSONDecodeError:
            result = {"raw": (r.stdout or "")[:2000]}
        ok = r.returncode == 0 and result.get("ok") is True
        error = None if ok else (result.get("error") or (r.stderr or "")[-500:])
    except Exception as exc:  # noqa: BLE001 -- a missing plan is a missing box, never a trade
        ok, result, error = False, {}, f"{type(exc).__name__}: {exc}"
    rec = {**result, "job": "exit-plans", "ok": ok, "error": error}
    _append_log(_module_log("manage"), rec)
    _emit(rec)
    if not ok:
        sys.exit(1)


def _manage_positions_change(cfg, now, today: str, every_seconds: int) -> str | None:
    """What differs between the broker's held legs and the stored snapshot's, or None. The broker is
    read at most once per `every_seconds` (`state/manage.positions-check.json`), through the same
    read-only `positions` the snapshot starts with; a failed read, or no snapshot for today, is "cannot
    tell", never a difference."""
    from cherrypick.orchestrator import managerefresh
    from cherrypick.orchestrator import positions as positions_mod

    path = cfgmod.state_file("manage.positions-check.json")
    try:
        last = json.loads(path.read_text(encoding="utf-8")).get("at")
    except (OSError, json.JSONDecodeError, AttributeError):
        last = None
    if isinstance(last, (int, float)) and 0 <= now.timestamp() - last < every_seconds:
        return None
    write_json_atomic(path, {"at": now.timestamp()}, indent=None)
    stored = managerefresh.stored_legs(cfgmod.state_file("manage.snapshot.json"), today)
    if stored is None:
        return None
    try:
        current = managerefresh.held_legs(positions_mod.run(cfg))
    except Exception:  # noqa: BLE001 -- an unreadable broker is no news; the schedule still runs
        return None
    return managerefresh.leg_changes(stored, current)


def _run_manage_marks(cfg) -> None:
    """The `manage-marks` job, once a minute between the full snapshots: the day's stored snapshot moved
    to the stream cache's newer quotes and evaluated again (packages/manage `remark`). No broker call.
    It posts only the needs-a-look names not yet posted today (`_manage_attention`): the full `manage`
    run posts the list, and a missed minute costs a minute of freshness. Only a failure is logged, so
    the manage log keeps one line per full run."""
    from cherrypick.core.live import account_alerts

    from cherrypick.orchestrator import managerefresh, managesnap

    hb_path = cfgmod.state_file("manage.marks.last.json")
    now = timeutil.now_et(cfg.get("timezone", "America/New_York"))
    rec: dict = {"at": now.isoformat(), "ok": True}
    written: str | None = None
    # A trade since the stored snapshot, or no snapshot today yet: this minute takes a full one.
    snap_session, snap_at = managerefresh.stored_snapshot(cfgmod.state_file("manage.snapshot.json"))
    fill_at = managerefresh.latest_fill_any(
        [Path(account_alerts.inbox_path(login)) for login in cfgmod.broker_login_names(cfg)]
    )
    today = now.date().isoformat()
    oc = cfgmod.manage_settings(cfg)["on_change"]
    if oc["enabled"]:
        reason = managerefresh.why_full(
            now,
            today,
            snap_session,
            snap_at,
            fill_at,
            settle_seconds=oc["settle_seconds"],
            min_gap_seconds=oc["min_gap_seconds"],
        )
        quiet_for = (now - snap_at).total_seconds() if snap_at is not None else 0.0
        fill_pending = snap_at is not None and fill_at is not None and fill_at > snap_at
        if (
            reason is None
            and snap_session == today
            and not fill_pending
            and quiet_for >= oc["min_gap_seconds"]
        ):
            # A change no order announces (an assignment, an exercise, a transfer): the broker's held
            # legs against the stored snapshot's, read at most every `positions_check_seconds`.
            reason = managerefresh.why_full(
                now,
                today,
                snap_session,
                snap_at,
                None,
                min_gap_seconds=oc["min_gap_seconds"],
                positions_change=_manage_positions_change(cfg, now, today, oc["positions_check_seconds"]),
            )
    else:
        reason = managerefresh.why_full(now, today, snap_session, snap_at, fill_at)
    if reason is not None:
        full = _manage_full(cfg, reason)
        rec.update({"ok": full["ok"], "full_snapshot": reason, "session": full.get("session")})
        if not full["ok"]:
            rec["error"] = full.get("error")
        write_json_atomic(hb_path, rec)
        _emit(rec)
        return
    try:
        overlay = managesnap.marks_overlay(now.date().isoformat(), now_iso=now.isoformat())
        if overlay is None:
            rec["skipped"] = "no stored snapshot today, or no fresh quote for it"
        else:
            path = cfgmod.state_file("manage.marks.json")
            write_json_atomic(path, overlay)
            r = subprocess.run(
                [cfgmod.python_exe(), "-m", "cherrypick.manage", "remark", "--overlay", str(path)],
                capture_output=True,
                text=True,
                timeout=120,
                creationflags=CREATE_NO_WINDOW,
            )
            try:
                result = json.loads(r.stdout or "{}")
            except json.JSONDecodeError:
                result = {"raw": (r.stdout or "")[:2000]}
            rec.update(
                {
                    "remark": result.get("remark"),
                    "counts": result.get("counts"),
                    "session": result.get("session"),
                }
            )
            if not result.get("stale"):
                written = result.get("written")
            if result.get("stale"):
                # A full snapshot landed between the cache read and the evaluation: the next minute
                # reads against it.
                rec["skipped"] = "a newer snapshot was stored meanwhile"
            elif r.returncode != 0 or result.get("ok") is False:
                rec.update({"ok": False, "error": result.get("error") or (r.stderr or "")[:500]})
    except Exception as exc:
        rec.update({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
    write_json_atomic(hb_path, rec)
    if not rec["ok"]:
        _append_log(_module_log("manage"), {"job": "manage-marks", **rec})
    elif written:
        _manage_attention(
            cfg, cfgmod.manage_settings(cfg), written, rec.get("session"), Notifier(cfg.get("notify"))
        )
    _emit(rec)


def _run_morning(cfg) -> None:
    """Invoked by the daily morning-factpack job (see cfgmod.morning_settings). Runs
    packages/overview, a pure stream-cache + GEX-history consumer that writes only into its own
    home — so like the review, the cost of a bad pass is a missing report, never a trade.

    WHICH session the pack describes is overview's own contract: `cherrypick.overview build`
    resolves today's ET trading day itself, so no `--session` is passed."""
    hb_path = cfgmod.state_file("morning.last.json")
    log_path = _module_log("overview")

    try:
        r = subprocess.run(
            [cfgmod.python_exe(), "-m", "cherrypick.overview", "build"],
            capture_output=True,
            text=True,
            timeout=900,
            creationflags=CREATE_NO_WINDOW,
        )
        try:
            result = json.loads(r.stdout or "{}")
        except json.JSONDecodeError:
            result = {"raw": (r.stdout or "")[:2000]}
        ok = r.returncode == 0 and result.get("ok", True) is not False
        error = None if ok else (result.get("error") or (r.stderr or "")[:500])
    except Exception as exc:
        ok, result, error = False, {}, f"{type(exc).__name__}: {exc}"

    rec = {
        "ok": ok,
        "error": error,
        "session": (result or {}).get("session"),
        "phase": (result or {}).get("phase"),
    }
    write_json_atomic(hb_path, rec)
    _append_log(log_path, {**rec, "result": result})

    if not ok:
        Notifier(cfg.get("notify")).notify(
            "WARNING", "overview", "Morning overview pack failed", f"{error or 'see logs/overview.log'}"
        )
    _emit(rec)


def _console_port(cfg) -> int:
    """The console's listen port: `serve.port` in console.json, else 5070.

    Mirrors `packages/console/shared/src/paths.ts`'s `consolePort()` exactly -- same config path
    (`cherrypick.core.home`, the same resolver this package already uses for `CHERRYPICK_HOME`), same
    default -- so this can never disagree with what the console itself resolved. `cfg` is unused
    today (the port is not itself a `config.json` key) but kept so a future config-level override
    does not change this function's signature. Only reached by `cmd_restart_console`'s port-scan
    fallback; every other command in this file spawns the console without ever needing its port.
    """
    from cherrypick.core import home as corehome

    try:
        raw = json.loads(corehome.config_path("console").read_text(encoding="utf-8"))
        port = (raw.get("serve") or {}).get("port")
        if isinstance(port, int) and 0 < port < 65536:
            return port
    except (OSError, ValueError, AttributeError):
        pass
    return 5070  # DEFAULT_CONSOLE_PORT in packages/console/shared/src/paths.ts


def _find_listening_pid(port: int) -> int | None:
    """Whoever is listening on `port` right now, independent of what the supervisor's own registry
    believes.

    Windows parses `netstat -ano`; elsewhere it is `util.port_owner_pid` (/proc on Linux, lsof on
    macOS -- 2026-10-08 OS audit). Returns None rather than guessing when nothing matches or the probe
    itself fails.
    """
    if os.name != "nt":
        from cherrypick.orchestrator.util import port_owner_pid

        return port_owner_pid(port)
    try:
        out = subprocess.run(
            ["netstat", "-ano"],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=CREATE_NO_WINDOW,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    needle = f":{port} "
    for line in (out or "").splitlines():
        if "LISTENING" in line and needle in line:
            parts = line.split()
            if parts:
                try:
                    return int(parts[-1])
                except ValueError:
                    continue
    return None


def cmd_restart_console(cfg) -> None:
    """`run.py restart console`, kept under its old name (it is in the /console skill and in
    people's hands). Writes `state/restart_console.last.json`, as it always has.

    It used to find a PID itself -- the registry, else whoever listened on the port -- and kill it,
    with the supervisor learning afterwards. Now the supervisor does it (see `orchestrator.proc`):
    stop the tree, confirm it gone, relaunch. The port is still read, but only to REPORT a stray
    listener that is not the new console (the 2026-08-13 case: a registry PID and a different real
    listener). Reclaiming that port is the supervisor's job (`_reclaim_stuck_port`), which kills an
    untracked holder only after its own launches keep failing to bind -- never on a guess here."""
    rec = _proc.restart_job("console")
    port = _console_port(cfg)
    listener = _find_listening_pid(port)
    tree = {rec.get("new_pid")}
    if listener and listener not in tree and rec.get("ok"):
        # node is the launcher's CHILD, so the listener is normally not new_pid itself; say what is
        # on the port and let `ps` / the duplicate check judge it rather than guessing here.
        rec["port_listener"] = {"port": port, "pid": listener}
    write_json_atomic(cfgmod.state_file("restart_console.last.json"), rec)
    _emit(rec)
    if not rec.get("ok"):
        sys.exit(1)


# --------------------------------------------------------------------------- process control
def cmd_ps(cfg) -> None:
    _emit(_proc.ps(cfg))


def _named(cfg, name: str | None):
    if not name:
        _emit({"ok": False, "error": "name a process: `run.py ps` lists them"})
        sys.exit(2)
    found = _proc.resolve(cfg, name)
    if isinstance(found, dict):
        _emit(found)
        sys.exit(2)
    return found


def _via_supervisor(cfg) -> bool:
    """Whether a daemon action must be handed to the supervisor (`daemonreq`): under the Windows
    service the daemons run in session 0, where the desktop cannot stop them, and under the Linux one
    a daemon started from a login session could end with it. Only while that supervisor is alive to
    take the request; with none, the caller acts directly."""
    from cherrypick.orchestrator import servicemode, supersnap

    return bool(servicemode.settings(cfg).get("enabled")) and supersnap.supervisor_alive()


def _daemon_action(cfg, verb: str, name: str, direct: bool) -> dict:
    if not direct and _via_supervisor(cfg):
        from cherrypick.orchestrator import daemonreq

        rec = daemonreq.await_result(daemonreq.request(verb, name))
        return {**rec, "via": "supervisor"}
    if verb == "restart":
        return _proc.restart_daemon(cfg, name, _ensure_daemon)
    if verb == "stop":
        return _proc.stop_daemon(cfg, name)
    return _proc.start_daemon(cfg, name, _ensure_daemon)


def _finish(rec: dict, result: str | None) -> None:
    """Emit, file the record where a supervisor-run child was told to (`--result`), and exit."""
    if result:
        atomic_write_json(result, rec)
    _emit(rec)
    sys.exit(0 if rec.get("ok") else 1)


def cmd_restart(cfg, name: str | None, *, direct: bool = False, result: str | None = None) -> None:
    kind, name = _named(cfg, name)
    rec = _proc.restart_job(name) if kind == "job" else _daemon_action(cfg, "restart", name, direct)
    _finish(rec, result)


def cmd_stop(
    cfg, name: str | None, everything: bool = False, *, direct: bool = False, result: str | None = None
) -> None:
    if everything:
        rec = _proc.stop_all(cfg, anchor_registered=tasks.exists(supersnap_anchor()))
    else:
        kind, name = _named(cfg, name)
        rec = _proc.stop_job(name) if kind == "job" else _daemon_action(cfg, "stop", name, direct)
    _finish(rec, result)


def cmd_start(cfg, name: str | None, *, direct: bool = False, result: str | None = None) -> None:
    kind, name = _named(cfg, name)
    rec = _proc.start_job(name) if kind == "job" else _daemon_action(cfg, "start", name, direct)
    _finish(rec, result)


def supersnap_anchor() -> str:
    from cherrypick.orchestrator import supersnap

    return supersnap.ANCHOR_TASK


# --------------------------------------------------------------------------- misc
def cmd_bootstrap(cfg) -> None:
    """The universe's evening jobs, once, in order, with the supervisor's own commands (bootstrap.py)."""
    from .orchestrator import bootstrap, jobspec

    jobs, _ = jobspec.derive_jobs(
        cfg, pythonw=cfgmod.pythonw_exe(), launcher=str(_LAUNCHER), now=timeutil.now_et(), pipelines=False
    )
    report = bootstrap.run(bootstrap.plan(jobs, sys.executable))
    _emit(report)
    if not report["ok"]:
        sys.exit(1)


def cmd_capabilities(cfg, args) -> None:
    """Show (default), detect (--detect [--write]) or set (--cap name=bool ...) what this machine has.
    See orchestrator/capabilities.py; the installer runs `--detect --write`."""
    from .orchestrator import capabilities as caps

    if args.cap_set:
        try:
            values = caps.parse_set(args.cap_set)
        except ValueError as exc:
            _emit({"ok": False, "error": str(exc)})
            sys.exit(2)
        _emit(caps.write(values))
        return
    if args.detect:
        found = caps.detect(cfg)
        out: dict = {"ok": True, "detected": found}
        if args.write:
            out["written"] = caps.write({k: v["present"] for k, v in found.items()})
        _emit(out)
        return
    _emit(caps.gated_features(cfg))


def cmd_config_backup(cfg, args) -> None:
    """One config-history pass (default), set it up (--init [--remote URL]), or switch the
    scheduled job (--enable / --disable). See orchestrator/config_backup.py."""
    from .orchestrator import config_backup as cb

    if args.enable and args.disable:
        _emit({"ok": False, "error": "--enable and --disable together"})
        sys.exit(2)
    out: dict = {}
    if args.init:
        out["init"] = cb.init(remote=args.remote)
    if args.enable or args.disable:
        out["switch"] = cb.set_enabled(bool(args.enable))
    if not out:
        out = cb.run(push=cfgmod.config_backup_settings(cfg)["push"])
    _emit(out)
    if args.init or args.enable or args.disable:
        ok = all(v.get("ok", True) for v in out.values())
    else:
        ok = out.get("ok", True)
    sys.exit(0 if ok else 1)


def cmd_init(force: bool) -> None:
    result = init.run(force=force)
    _emit(result)
    sys.exit(0 if result.get("ok") else 1)


def cmd_doctor(cfg, fast: bool = False) -> None:
    checks = doctor.run(cfg, fast=fast)
    report, worst = doctor.format_report(checks)
    print(report)
    sys.exit(0 if worst < 2 else 1)


def cmd_watchdog(cfg) -> None:
    _emit(watchdog.run(cfg))


def cmd_preopen_check(cfg) -> None:
    from cherrypick.orchestrator import authops

    res = authops.run_login_check(cfg)
    _emit(res)
    if not res.get("ok"):
        sys.exit(1)


def cmd_auth_rotate(cfg, login: str | None) -> None:
    from cherrypick.core.auth import logins as _logins

    from cherrypick.orchestrator import authops

    try:
        login = _logins.check_login_name(login)
    except _logins.LoginNameError as exc:
        _emit({"ok": False, "error": str(exc)})
        sys.exit(2)
    print(f"Rotating broker login {login!r}: enter the new values (input hidden, blank keeps current).")
    res = authops.rotate(
        cfg,
        login,
        restart_job=_proc.restart_job,
        restart_daemon=lambda name: _daemon_action(cfg, "restart", name, False),
    )
    _emit(res)
    if not res.get("ok"):
        sys.exit(1)


def cmd_streamer_health(cfg) -> None:
    """One streamer-liveness pass — the supervisor's 60s in-session `streamer-health` job."""
    _emit(watchdog.run_streamer_health(cfg))


# --------------------------------------------------------------------------- supervisor
def cmd_supervise(cfg, stop: bool = False, restart: bool = False) -> None:
    """Run the supervisor daemon loop in THIS process (the anchor task launches it detached via
    ensure-supervisor; running it foreground is the manual/diagnostic path). --stop asks a running
    daemon to exit via its stop file."""
    from cherrypick.orchestrator import supervisor

    if stop or restart:
        _emit(supervisor.request_stop(restart=restart))
        return
    # Deliberately NOT the pre-loaded cfg: a non-None cfg PINS the daemon to that snapshot (the
    # test affordance in Supervisor.__init__), and passing it here silently disabled the mtime
    # reload — every config edit needed a daemon restart nobody knew to perform. The daemon loads
    # its own config so edits apply on the next pass, as the scheduling docs promise.
    result = supervisor.run()
    _emit(result)
    if result.get("restart"):
        sys.exit(supervisor.RESTART_EXIT)


def _service_mode(cfg) -> dict | None:
    """The service's settings when the optional service mode is on AND the service is installed
    (`run.py service`), else None -- the default, where the anchor starts the supervisor itself."""
    from cherrypick.orchestrator import servicemode

    return servicemode.installed(cfg)


def _service_boot_start(cfg, on: bool) -> dict:
    """Turn the Linux service's start at boot on or off, as a report entry; {} where there is none. The
    Windows service needs an administrator for that, so `service uninstall` prints it instead."""
    from cherrypick.orchestrator import servicemode

    service, backend = _service_mode(cfg), servicemode.backend()
    if not service or not hasattr(backend, "set_boot_start"):
        return {}
    return {"service": backend.set_boot_start(service["id"], on)}


# How long the anchor lets a stopped service restart itself before starting a supervisor outside
# it: longer than its longest restart delay (2 min). A fallback started inside that gap holds the lock,
# and the service's own supervisor then refuses to start (2026-10-09).
SERVICE_RESTART_GRACE_S = 300


def _start_supervisor(cfg, state: dict | None = None) -> bool:
    """Start the supervisor the way this machine runs it: through the service in service mode (a
    detached spawn there would be a rival the service cannot see), else the detached daemon."""
    service = _service_mode(cfg)
    if service:
        from cherrypick.orchestrator import servicemode

        backend = servicemode.backend()
        if backend.start(service["id"]):
            return True
        # `sc start` is refused without administrator rights even when the service is already up --
        # a fallback then would start a rival beside it (2026-10-08). Running or starting is started.
        if backend.query(service["id"]).get("state") in ("RUNNING", "START_PENDING"):
            return True
        if state is not None:  # the anchor: give the service its own restart first
            import time as _time

            since = float(state.setdefault("service_down_since", _time.time()))
            if _time.time() - since < SERVICE_RESTART_GRACE_S:
                return False
        # The service would not start (a logon failure, a refused `sc start`): a supervisor outside
        # it beats none at all -- the single-instance lock still stops the service from adding a
        # second once it is fixed. Said loudly, because the machine is no longer running as chosen.
        # Found on the first real install (2026-10-08): this path gave up, and nothing restarted the
        # suite after the old supervisor had been stopped for the service to take over.
        started = _spawn_supervisor_detached()
        try:
            Notifier(cfg.get("notify")).notify(
                "CRITICAL",
                "service.start_failed",
                "Supervisor service would not start -- running it the usual way",
                f"The service {service['id']} did not start, so the supervisor was started outside it "
                f"({'started' if started else 'that failed too'}). "
                + backend.START_FAILED_HELP.replace("{id}", service["id"]),
            )
        except Exception:
            pass
        return started
    return _spawn_supervisor_detached()


def cmd_service(cfg, action: str | None) -> None:
    """OPTIONAL service mode (orchestrator/servicemode.py): prepare | status | uninstall."""
    from cherrypick.orchestrator import servicemode, supersnap

    backend = servicemode.backend()
    if backend is None:
        out = {"ok": False, "error": "no service mode on this system; its crontab entry runs the supervisor"}
    elif action == "prepare":
        out = backend.prepare(
            cfg, launcher=str(_LAUNCHER), workdir=str(_LAUNCHER.parents[2]), anchor_task=supersnap.ANCHOR_TASK
        )
    elif action == "uninstall":
        out = backend.uninstall(cfg, anchor_task=supersnap.ANCHOR_TASK)
    elif action in (None, "status"):
        out = backend.status(cfg)
    else:
        out = {"ok": False, "error": f"unknown service action {action!r}: prepare | status | uninstall"}
    _emit(out)
    if out.get("ok") is False:
        sys.exit(1)


def _spawn_supervisor_detached() -> bool:
    """Launch `run.py supervise` as a detached, windowless daemon — the same flags every other
    daemon start here uses (DETACHED | NO_WINDOW | NEW_GROUP), so it survives this process and
    never flashes a console."""
    flags = 0
    if os.name == "nt":
        flags = 0x00000008 | 0x08000000 | 0x00000200  # DETACHED | NO_WINDOW | NEW_GROUP
    try:
        subprocess.Popen(
            [cfgmod.pythonw_exe(), str(_LAUNCHER), "supervise"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
            # POSIX: its own session, so a Ctrl-C in the installer's terminal does not reach it.
            start_new_session=NEW_SESSION,
        )
        return True
    except OSError:
        return False


def cmd_ensure_supervisor(cfg) -> None:
    """The anchor task's probe: fresh heartbeat + live PID → no-op; otherwise start the daemon
    detached. Stdlib + local files only — this is the alerting floor of last resort, so after 3
    consecutive probes that found the supervisor down despite restart attempts it raises ONE
    CRITICAL through the (stdlib, OS-shell) Notifier and holds it until a probe succeeds.
    """
    from cherrypick.orchestrator import supersnap, supervisor

    state_path = cfgmod.state_file("ensure_supervisor.json")
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except Exception:
        state = {}

    if supersnap.supervisor_alive():
        if state.get("failures"):
            state = {"failures": 0, "notified": False}
            write_json_atomic(state_path, state, indent=None)
        _emit({"ok": True, "detail": "supervisor running"})
        return

    # Alive but not beating: it holds the lock, so a fresh start would refuse forever. End that one
    # process -- never its children, which the new supervisor adopts (a live tick may be mid-order)
    # -- and say so (2026-10-08 audit).
    import time

    from cherrypick.core import looplock as _looplock

    from cherrypick.orchestrator.util import read_json

    hb = read_json(supervisor.heartbeat_path())
    wedged = supersnap.wedged_supervisor_pid(
        hb, start_time_fn=_looplock.process_start_time, alive_fn=_looplock.pid_alive
    )
    if wedged is not None:
        supervisor._terminate_pid(wedged)
        for _ in range(20):
            if not _looplock.pid_alive(wedged):
                break
            time.sleep(0.5)
        try:
            Notifier(cfg.get("notify")).notify(
                "WARNING",
                "supervisor.wedged",
                "Supervisor was hung -- restarted",
                f"pid {wedged} was alive with a heartbeat {supersnap.heartbeat_age_seconds(hb) or 0:.0f} s "
                "old, holding the lock so no restart could take it. Ended that process alone (its "
                "jobs keep running and are adopted) and started a new supervisor. logs/supervisor.log "
                "and logs/supervisor-fault.log may say why it stopped.",
            )
        except Exception:
            pass

    started = _start_supervisor(cfg, state)
    failures = int(state.get("failures") or 0) + 1
    notified = bool(state.get("notified"))
    if failures >= 3 and not notified:
        try:
            Notifier(cfg.get("notify")).notify(
                "CRITICAL",
                "supervisor.down",
                "Supervisor is down and not staying up",
                f"{failures} consecutive ensure-supervisor probes found no live supervisor "
                f"(heartbeat {supervisor.heartbeat_path().name} stale/absent) despite restart "
                "attempts. Scheduled jobs — including the watchdog — are NOT running. "
                "Check logs/supervisor.log.",
            )
            notified = True
        except Exception:
            pass
    keep = {k: state[k] for k in ("service_down_since",) if k in state}
    write_json_atomic(state_path, {"failures": failures, "notified": notified, **keep}, indent=None)
    _emit(
        {
            "ok": started,
            "detail": f"supervisor not running — {'started' if started else 'START FAILED'} "
            f"(probe failure #{failures})",
        }
    )


def _account_table(listing: dict) -> None:
    """Print a masked account listing for `cherrypick account`."""
    if not listing.get("ok"):
        print(f"account: {listing.get('error')}")
        return
    live = listing.get("live_enabled")
    live_str = "on" if live is True else "off" if live is False else "unknown"
    print(f"{listing['module']} — live trading: {live_str}")
    desig = listing.get("designated")
    print(f"designated live-trading account: {desig or '(none - SDK picks the first account)'}")
    for i, a in enumerate(listing.get("accounts", []), 1):
        mark = "  <- designated" if a.get("designated") else ""
        bits = [a["account"]]
        if a.get("nickname"):
            bits.append(str(a["nickname"]))
        if a.get("type"):
            bits.append(str(a["type"]))
        print(f"  {i}) {'  '.join(bits)}{mark}")


def _exit_unless_ok(result: dict) -> None:
    """Print a result; exit non-zero on a refusal, so a script sees a change that did not happen."""
    _emit(result)
    if not result.get("ok"):
        sys.exit(1)


def cmd_account(cfg, args) -> None:
    """List / set / clear a designated live-trading account (masked). With --module, the
    module's own designation (its override); WITHOUT --module, the SUITE-WIDE shared default
    every module inherits through the store fallback chain. With --login NAME (an extra login),
    a listing only: designation stays on the main login."""
    module = args.module
    login = getattr(args, "login", None)
    if login not in (None, "", "main"):
        # A module's live account on another login (its config's `live_accounts.<login>`): designate,
        # clear, or (no --module) list the login's accounts.
        if module and args.clear:
            _exit_unless_ok(accounts.clear_login_account(cfg, module, login))
            return
        if module and args.set:
            if not args.yes:
                print(
                    f"This designates the account {module} will use for LIVE orders on the {login} login."
                    " cherrypick never places trades from this command; it only records the destination."
                )
                prompt = (
                    f"Type 'yes' to set {module}'s {login} live-trading account to selection {args.set!r}: "
                )
                if input(prompt).strip() != "yes":
                    _emit({"ok": False, "error": "aborted"})
                    return
            result = accounts.set_login_account(cfg, module, login, args.set)
            _emit(result)
            if not result.get("ok"):
                sys.exit(1)
            return
        if args.set or args.clear:
            _emit({"ok": False, "error": "designating on another login needs --module"})
            sys.exit(1)
        _emit(accounts.list_login(cfg, login))
        return
    if not module:
        if args.clear:
            _exit_unless_ok(accounts.clear_shared_account(cfg))
            return
        if args.set:
            # Setting the destination for LIVE orders — human-confirmed unless --yes.
            if not args.yes:
                print(
                    "This designates the SUITE-WIDE default account every module will use for LIVE"
                    " orders (a per-module designation still overrides). cherrypick never places"
                    " trades; it only records the destination."
                )
                if (
                    input(
                        f"Type 'yes' to set the suite's live-trading account to selection {args.set!r}: "
                    ).strip()
                    != "yes"
                ):
                    _emit({"ok": False, "error": "aborted"})
                    sys.exit(1)
            _exit_unless_ok(accounts.set_shared_account(cfg, args.set))
            return
        _emit(accounts.list_shared(cfg))
        return
    if args.clear:
        _exit_unless_ok(accounts.clear_account(cfg, module))
        return
    if args.set:
        if module in cfgmod.SHARED_ACCOUNT_MODULES:
            _emit(accounts.set_account(cfg, module, args.set))  # the refusal; nothing is written
            sys.exit(1)
        # Setting the destination for LIVE orders — confirm unless --yes.
        if not args.yes:
            print(
                f"This designates the account {module} will use for LIVE orders. cherrypick never places"
                f" trades; it only records the destination."
            )
            if (
                input(
                    f"Type 'yes' to set {module}'s live-trading account to selection {args.set!r}: "
                ).strip()
                != "yes"
            ):
                _emit({"ok": False, "error": "aborted"})
                return
        _exit_unless_ok(accounts.set_account(cfg, module, args.set))
        return
    _account_table(accounts.list_accounts(cfg, module))


def cmd_connect(cfg, args) -> None:
    """With --module: the per-module onboarding (override layer). Without: the SUITE wizard —
    shared login once, optional migration of per-module copies, one suite-wide designation,
    opt-in webhooks, status panel. With --login NAME: connect an extra broker login (its own hidden
    secret entry, then the name added to broker.logins)."""
    login = getattr(args, "login", None)
    if login not in (None, "", "main"):
        _emit(connect.run_login(cfg, login))
        return
    if not args.module:
        _emit(connect.run_suite(cfg))
        return
    _emit(connect.run(cfg, args.module))


def cmd_reconcile(cfg, scheduled: bool = False) -> None:
    result = reconcile.run(cfg)
    report_text, _worst = reconcile.format_report(result)
    print(report_text)
    verdict = result.get("verdict")
    if scheduled and verdict != reconcile.FLAT:
        # The scheduled run (phase 5: daily during live operation) is only useful if someone
        # hears about a bad verdict -- a FLAT day stays quiet, anything else pushes.
        from cherrypick.notify import Notifier

        level = "CRITICAL" if verdict == reconcile.DRIFT else "WARNING"
        title = (
            "Reconcile: DRIFT - undesignated account holds positions"
            if verdict == reconcile.DRIFT
            else "Reconcile: could not verify accounts"
        )
        try:
            Notifier(cfg.get("notify")).notify(level, "reconcile.scheduled", title, reconcile.summary(result))
        except Exception:
            pass  # the report is already printed/logged; notification is best-effort
    # exit by verdict: FLAT -> 0, DRIFT (real account not flat) -> 1, UNKNOWN (couldn't check) -> 2
    sys.exit({reconcile.FLAT: 0, reconcile.DRIFT: 1, reconcile.UNKNOWN: 2}.get(verdict, 2))


def cmd_positions(cfg, args) -> None:
    """Live P/L by underlying. Read-only and advisory, so it exits 0 whenever a report was produced — a
    losing book is not a failed command. An unreachable broker is the failure (2), and a leg nothing
    could price exits 3 so a caller notices rather than reading a total that quietly omits it."""
    result = positions_mod.run(cfg, account=args.account)
    if args.json:
        print(json.dumps(result, indent=2, default=str))
    else:
        print(positions_mod.format_report(result, detail=args.detail))
    if not result.get("ok"):
        sys.exit(2)
    if any(a.get("unpriced_count") for a in result.get("accounts") or []):
        sys.exit(3)


def cmd_notify_trades(cfg, dry_run: bool = False) -> None:
    _emit(trade_notifier.run(cfg, dry_run=dry_run))


def cmd_queue_add(args) -> None:
    """Queue one research task (orchestrator/researchqueue.py). Refused rows are never added."""
    from cherrypick.orchestrator import researchqueue as rq

    try:
        task_args = json.loads(args.task_args)
        if not isinstance(task_args, dict):
            raise ValueError("--task-args must be a JSON object")
        out = rq.add(
            args.study or "",
            args.task or "",
            task_args,
            step=args.step,
            output=args.output,
            not_before=args.not_before,
            stop_by=args.stop_by,
            after=args.after,
            priority=args.priority if args.priority is not None else 0,
        )
    except (rq.Refused, ValueError) as exc:
        _emit({"ok": False, "error": str(exc)})
        sys.exit(2)
    _emit({"ok": True, **out})


def cmd_queue_chain(args) -> None:
    """Queue a study script's CHAIN whole (orchestrator/studychain.py): every step in order, each
    after the one before; nothing is queued when any step is refused."""
    from cherrypick.orchestrator import researchqueue as rq
    from cherrypick.orchestrator import studychain

    if not args.script:
        _emit({"ok": False, "error": "queue-chain needs --script <repo-relative study script>"})
        sys.exit(2)
    try:
        out = studychain.queue_chain(args.script, study=args.study, after=args.after, dry_run=args.dry_run)
    except (rq.Refused, studychain.BadChain, OSError, SyntaxError) as exc:
        _emit({"ok": False, "error": str(exc)})
        sys.exit(2)
    _emit(out)


def cmd_queue_auto(cfg, args) -> None:
    """The research-auto-queue job: queue each due study's chain (orchestrator/studyautoqueue.py) and
    record the ones it could not, for the watchdog's standing list."""
    from datetime import datetime

    from cherrypick.orchestrator import researchqueue as rq
    from cherrypick.orchestrator import studyautoqueue

    out = studyautoqueue.run(hypotheses.load(), notify=rq.notifier(cfg))
    studyautoqueue.save(out, at=datetime.now(rq.ET).isoformat(timespec="seconds"))
    _emit({"ok": True, **out})


def cmd_fullset_refresh(cfg, args) -> None:
    """The fullset-refresh job: queue the full set's chain through the last finished session
    (orchestrator/fullsetrefresh.py), or say why not. Exits 1 when it could not."""
    from cherrypick.orchestrator import fullsetrefresh

    out = fullsetrefresh.run()
    _emit(out)
    if not out.get("ok"):
        sys.exit(1)


def cmd_library_uncovered(cfg, args) -> None:
    """Each library candidate refused because our data did not cover it, as it stands now, with each
    uncovered need's possible fixes (orchestrator/libraryqueue.py `uncovered`). Reads only."""
    from cherrypick.orchestrator import libraryqueue

    _emit(libraryqueue.uncovered(cfg, {}))


def cmd_library_requeue(cfg, args) -> None:
    """The library-requeue job: screen again each refused candidate our data covers now
    (orchestrator/libraryqueue.py `requeue`). Adds queue rows only."""
    from cherrypick.orchestrator import libraryqueue

    _emit(libraryqueue.requeue(cfg, {}))


def cmd_library_rescreen(cfg, args) -> None:
    """Queue the second screen, on its long window, of each candidate whose first result nobody could
    read (orchestrator/libraryqueue.py `rescreen`). Dry run unless --apply; adds queue rows only."""
    from cherrypick.orchestrator import libraryqueue

    out = libraryqueue.rescreen(cfg, {"apply": bool(args.apply)})
    _emit(out)
    if not out.get("ok"):
        sys.exit(1)


def cmd_queue_list(cfg, args) -> None:
    """The queue's rows, newest first, each queued one with why it waits now and its `position` in the
    order the runner would take them (`researchqueue.queue_order`)."""
    from datetime import datetime

    from cherrypick.core import calendar as cal
    from cherrypick.core import progress as _progress

    from cherrypick.orchestrator import researchqueue as rq

    now = datetime.now(rq.ET)
    held = rq.session_held()
    window = rq.blackout(cfg)
    out = []
    # The whole table is read so a chain of `after` rows is followed past the 200 the list shows; the
    # list itself keeps its 200 newest, or one study's, and any older one still waiting for a decision.
    universe = rq.rows(limit=1_000_000)
    mine = [r for r in universe if not args.study or r["study"] == args.study]
    unsettled = {"state": "open", "by": None}
    tasks = mine[:200]
    tasks += [r for r in mine[200:] if rq.asks_decision(r) and rq.failure_state(r, universe) == unsettled]
    with rq.connect() as conn:
        # Per row, not per prerequisite name: whether a chain is a cycle depends on where it starts.
        status_of = {
            r["id"]: rq.prereq_status(conn, r["after"], r["id"])
            for r in universe
            if r["status"] == "queued" and r.get("after")
        }
    # Every job's progress file, read once (core.progress): a queued task's is `q<id>`; anything else
    # is a run outside the queue (a scheduled job or one started by hand, its `origin`), shown
    # beside the queue while it runs and for 30 days after. A queue row the list leaves out has its
    # files left unopened: they outnumber the listed ones several times over, and the page polls.
    listed = {str(r["id"]) for r in tasks}

    def shown(stem: str) -> bool:
        queued = re.match(r"q(\d+)(?:\.|$)", stem)
        return queued is None or queued[1] in listed

    _progress.prune_daily()
    views = {v["file"]: v for v in _progress.read_all(want=shown)}
    running = [r for r in universe if r["status"] == "running"]
    for r in universe:
        if r["status"] == "queued":
            why = rq.ready(r, now, cal.is_trading_day, held, window, status_of.get(r["id"]))
            r["waits"] = why or rq.output_wait(r, running) or "ready"
    known = hypotheses.names()
    for r in tasks:
        r["name"] = rq.name(r)
        # What the study is, beside its slug: None for a study the register does not hold.
        about = known.get(r["study"]) or {}
        r["title"], r["purpose"] = about.get("title"), about.get("purpose")
        r["progress"] = views.get(f"q{r['id']}")
        r["args"] = json.loads(r["args"])
        r["result"] = json.loads(r["result"]) if r.get("result") else None
        out.append(r)
    # Each row's lane, and each queued row's place in its lane's order (ready by run_order, priority
    # included, then waiting).
    places = rq.positions([r for r in out if r["status"] == "queued"])
    for r in out:
        r["lane"] = rq.lane_of(r)
        r["failure"] = rq.failure_state(r, universe)  # a failed row: fixed since, set aside or open
        if r["status"] == "queued":
            r["position"] = places[r["id"]]
            r["behind"] = rq.behind(r, universe)  # where its wait really ends, past its prerequisite
    # Without the per-symbol counts, the view's and each phase's own, which only a queue row's detail
    # shows: with hundreds of finished full-set runs on file they were nearly all of the answer.
    by_hand = [
        {
            **{k: x for k, x in v.items() if k != "by_symbol"},
            "phases": [{k: x for k, x in p.items() if k != "by"} for p in v["phases"]],
        }
        for stem, v in views.items()
        if not (stem.startswith("q") and stem[1:].isdigit())
    ]
    _emit(
        {
            "ok": True,
            "session_held": held,
            "blackout": list(window),
            "lanes": rq.lane_report(universe),
            "tasks": out,
            "by_hand": by_hand,
        }
    )


def cmd_queue_cancel(args) -> None:
    from cherrypick.orchestrator import researchqueue as rq

    if args.task_id is None:
        _emit({"ok": False, "error": "queue-cancel needs --task-id"})
        sys.exit(2)
    out = rq.cancel(args.task_id)
    _emit(out)
    if not out["ok"]:
        sys.exit(1)


def cmd_queue_stop(args) -> None:
    from cherrypick.orchestrator import researchqueue as rq

    if args.task_id is None:
        _emit({"ok": False, "error": "queue-stop needs --task-id"})
        sys.exit(2)
    out = rq.request_stop(args.task_id)
    _emit(out)
    if not out["ok"]:
        sys.exit(1)


def cmd_queue_retry(args) -> None:
    from cherrypick.orchestrator import researchqueue as rq

    if args.task_id is None:
        _emit({"ok": False, "error": "queue-retry needs --task-id"})
        sys.exit(2)
    out = rq.retry(args.task_id)
    _emit(out)
    if not out["ok"]:
        sys.exit(1)


def cmd_queue_dismiss(args) -> None:
    from cherrypick.orchestrator import researchqueue as rq

    if args.task_id is None or not (args.why or "").strip():
        _emit({"ok": False, "error": "queue-dismiss needs --task-id and --why"})
        sys.exit(2)
    out = rq.dismiss(args.task_id, args.why)
    _emit(out)
    if not out["ok"]:
        sys.exit(1)


def cmd_study_card(args) -> None:
    """A study's card, and the two things written beside its declaration on this machine: an older
    row's card (`--card`) and what was done about its result (`--acted`)."""
    if not args.study:
        _emit({"ok": False, "error": "study-card needs --study"})
        sys.exit(2)
    try:
        card = json.loads(args.card) if args.card else None
    except ValueError as exc:
        _emit({"ok": False, "error": f"--card is not JSON ({exc})"})
        sys.exit(2)
    try:
        row = hypotheses.write_card(args.study, card=card, acted=args.acted, link=args.link, note=args.note)
    except hypotheses.Refused as exc:
        _emit({"ok": False, "error": str(exc)})
        sys.exit(1)
    _emit(
        {
            "ok": True,
            "study": args.study,
            "title": row.get("title"),
            "card": row.get("card"),
            "acted": row.get("acted"),
        }
    )


def cmd_queue_priority(args) -> None:
    from cherrypick.orchestrator import researchqueue as rq

    if args.task_id is None or args.priority is None:
        _emit({"ok": False, "error": "queue-priority needs --task-id and --priority"})
        sys.exit(2)
    out = rq.set_priority(args.task_id, args.priority)
    _emit(out)
    if not out["ok"]:
        sys.exit(1)


def cmd_queue_run(cfg, lane: str | None = None) -> None:
    """The supervisor's research-queue jobs: run ready tasks one after another, each to its end, until
    none is ready, in one lane (`--lane vendor|local`) or, without one, across both. The config is
    read again before each later task."""
    from cherrypick.orchestrator import researchqueue as rq

    loads = iter([cfg])
    out = rq.run_ready(lambda: next(loads, None) or cfgmod.load_config(), lane=lane)
    _emit(out)
    if not out.get("ok", True):
        sys.exit(1)


def cmd_automations_legs_convert(cfg, apply: bool) -> None:
    """Rewrite the older leg spelling in this machine's automations config (automationedit.convert_legs).
    Dry run unless --apply; exits 1 on a refusal."""
    from cherrypick.orchestrator import automationedit

    out = automationedit.convert_legs(cfg, apply=apply)
    _emit(out)
    if not out.get("ok"):
        sys.exit(1)


def cmd_remind_add(args) -> None:
    """Add one dated reminder (orchestrator/reminders.py). The message comes from --file, as
    notify-send's, so nothing a shell would expand is lost. Refused rows are never added."""
    from cherrypick.orchestrator import reminders

    try:
        if not args.file:
            raise ValueError("remind-add needs --file (the message)")
        out = reminders.add(
            args.title or "",
            Path(args.file).read_text(encoding="utf-8"),
            args.due or "",
            done_when=json.loads(args.done_when),
            checks=json.loads(args.checks),
            renotify_hours=args.renotify_hours,
        )
    except (reminders.Refused, ValueError, OSError) as exc:
        _emit({"ok": False, "error": str(exc)})
        sys.exit(2)
    _emit({"ok": True, **out})


def cmd_remind_list(cfg) -> None:
    """Every reminder, soonest first; each live one with its conditions as read now."""
    from cherrypick.orchestrator import reminders

    out = reminders.rows()
    for r in out:
        if r["status"] in reminders.LIVE:
            r["now"] = {
                "done_when": [reminders.evaluate(c, cfg)[1] for c in r["done_when"]],
                "checks": [reminders.evaluate(c, cfg)[1] for c in r["checks"]],
            }
    _emit({"ok": True, "reminders": out})


def cmd_remind_close(args, *, done: bool) -> None:
    from cherrypick.orchestrator import reminders

    if args.reminder_id is None:
        _emit({"ok": False, "error": f"remind-{'done' if done else 'cancel'} needs --reminder-id"})
        sys.exit(2)
    out = reminders.mark_done(args.reminder_id, args.note) if done else reminders.cancel(args.reminder_id)
    _emit(out)
    if not out["ok"]:
        sys.exit(1)


def cmd_remind_run(cfg) -> None:
    """The supervisor's reminders job: push the due reminders, close the met ones."""
    from cherrypick.orchestrator import reminders

    _emit(reminders.run(cfg))


def cmd_external_check(path: str | None) -> None:
    """What the console card will draw for one report file, or every reason it is invalid."""
    from cherrypick.core import external_report

    if not path:
        print("external-check needs the report file: run.py external-check <file>")
        sys.exit(2)
    result = external_report.check_file(path)
    for line in external_report.describe(result):
        print(line)
    sys.exit(0 if result.valid else 1)


def cmd_external_run(cfg, report_id: str | None) -> None:
    """The supervisor's `external-<id>` job: the script, the check, the post. Exit 1 when it fails."""
    from cherrypick.orchestrator import external_reports

    out = external_reports.run(cfg, report_id)
    _emit(out)
    if not out.get("ok"):
        sys.exit(1)


def cmd_pipeline(cfg, name: str | None, fresh: bool = False) -> None:
    """The supervisor's `morning-data` and `evening-data` jobs: run the pipeline's steps in order
    (orchestrator/pipeline.py). Its exit code says what is left to do (`pipeline.exit_code`)."""
    from cherrypick.orchestrator import pipeline

    if not name:
        print("pipeline needs a name: " + " | ".join(jobspec_names()), file=sys.stderr)
        sys.exit(2)
    code = pipeline.main(name, cfg, fresh=fresh)
    if code:
        sys.exit(code)


def jobspec_names() -> list[str]:
    from cherrypick.orchestrator import jobspec

    return list(jobspec.PIPELINES)


def cmd_broker_status(cfg) -> None:
    """Ask a broker's status page when an outage is suspected (orchestrator/brokerstatus.py)."""
    from cherrypick.orchestrator import brokerstatus

    _emit(brokerstatus.run(cfg))


def cmd_power_watch(cfg) -> None:
    """Notify every channel while this machine is on battery (orchestrator/powerwatch.py)."""
    from cherrypick.orchestrator import powerwatch

    _emit(powerwatch.run(cfg))


def cmd_live_positions(cfg) -> None:
    """Live accounts' positions vs the live ledgers (orchestrator/livepositions.py). Read-only."""
    from cherrypick.orchestrator import livepositions

    _emit(livepositions.run(cfg))


def cmd_settle_overdue_live(cfg) -> None:
    """Catch-up settlement of past live sessions at the official close (orchestrator/livesettle.py)."""
    from cherrypick.orchestrator import livesettle

    _emit(livesettle.run(cfg))


def cmd_live_fill_alerts(cfg, *, loop: bool = False) -> None:
    """A LIVE fill alert within seconds, from the order-alert inboxes (orchestrator/livefills.py): one
    pass, or with `--loop` the supervisor's resident job until its window closes."""
    from cherrypick.orchestrator import livefills

    _emit(livefills.keep_reading() if loop else livefills.run(cfg))


def cmd_notify_status(cfg, force: bool = False, close: bool = False) -> None:
    _emit(status_digest.run(cfg, force=force, close=close))


def _resolve_session(args) -> str | None:
    """The session an EOD-scoped command targets: an explicit --date wins, else --eod means today
    (ET), else None (the all-time cumulative view)."""
    if getattr(args, "date", None):
        return args.date
    if getattr(args, "eod", False):
        return timeutil.now_et().strftime("%Y-%m-%d")
    return None


def cmd_report(cfg, args) -> None:
    if args.live:
        # The live-tagged view (phase 5): the same schema readers over each module's live_db.
        # A separate function by design -- calibrate reads report.run and must only see paper.
        _emit(report.live_run(cfg, session=_resolve_session(args)))
        return
    _emit(report.run(cfg, session=_resolve_session(args)))


def cmd_archive(cfg, args) -> None:
    """End-of-month log/report rotation: zip each finished month's dated reports + rotated log backups
    into logs/archive/ and remove the originals. What the scheduled `cherrypick-log-archive` task runs.
    Read/maintenance side, files only — never touches the current month or an active .log."""
    _emit(logrotate.run(cfg, month=args.month, dry_run=args.dry_run))


def cmd_backup(cfg, args) -> None:
    """The nightly backup (orchestrator.backup). A failed night -- a copy that errored or a ledger copy
    that failed quick_check -- notifies, because the supervisor records a job's exit code but tells no
    one, and a backup that fails quietly is found out on the day it is needed."""
    if args.list:
        _emit(backup.listing(cfg))
        return
    if args.verify:
        _emit(backup.verify(cfg))
        return
    if args.restore_to:
        _emit(backup.restore(cfg, args.restore_to))
        return
    try:
        backup.lower_priority()
        res = backup.run(cfg, dry_run=args.dry_run)
    except Exception as exc:  # noqa: BLE001 -- a crash is a failed night, and must be heard
        res = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    if not res.get("ok") and not args.dry_run:
        detail = res.get("error") or "; ".join(res.get("problems", [])[:5])
        try:
            Notifier(cfg.get("notify")).notify(
                "WARNING", "backup", "Nightly backup FAILED (previous backup kept)", detail
            )
        except Exception:  # noqa: BLE001 -- best effort; the exit code still says so
            pass
    _emit(res)
    if not res.get("ok"):
        sys.exit(1)


def cmd_settings(cfg, args) -> None:
    """The settings surface: a loopback web editor for the suite's configs + keyring secrets (the one
    mutating HTTP server in the suite — see settings_serve). With --organize it instead reorders live
    config(s) into their example's sections from the CLI and exits (dry-run unless --apply)."""
    if args.organize:
        ids = (
            [t["id"] for t in configedit.targets(cfg) if t["exists"] and t["id"] != "meic-risk"]
            if args.organize == "all"
            else [args.organize]
        )
        results = {tid: configedit.organize(cfg, tid, apply=args.apply) for tid in ids}
        _emit(
            {
                "ok": all(r.get("ok") for r in results.values()),
                "dry_run": not args.apply,
                "targets": {tid: {k: v for k, v in r.items() if k != "text"} for tid, r in results.items()},
            }
        )
        return
    if getattr(args, "json", False):
        # A caller asking for JSON wants an answer, not a foreground config editor and a browser window.
        _emit(
            {
                "ok": False,
                "code": "json_unsupported",
                "error": "settings starts the config editor, so --json is refused; --organize is JSON",
            }
        )
        sys.exit(1)
    _emit(settings_serve.serve(cfg, host=args.host, port=args.port, open_browser=not args.no_browser))


def cmd_migrate_home(cfg, apply: bool) -> None:
    """Move config files into ~/.cherrypick and sweep regenerable leftovers out of the checkouts.
    Dry-run by default (prints the plan and touches nothing); pass --apply to perform it."""
    res = migrate.run(cfg, dry_run=not apply)
    mode = "dry-run - nothing changed" if res["dry_run"] else "applied"
    verb = "would move" if res["dry_run"] else "moved"
    swept = "would sweep" if res["dry_run"] else "swept"
    print(f"cherrypick migrate-home ({mode})")
    for mv in res["moved"]:
        print(f"  {verb} config: {mv['src']} -> {mv['dest']}")
    for d in res["deleted"]:
        print(f"  {swept}: {d}")
    for db in res["db_review"]:
        print(f"  REVIEW (left in place — may hold data): {db}")
    if not (res["moved"] or res["deleted"] or res["db_review"]):
        print("  nothing to migrate — already clean")
    elif res["dry_run"]:
        print("Re-run with --apply to perform the migration.")


def cmd_execution(cfg, args) -> None:
    """B10: each live arm's execution record, weekly beside its P&L (read-only, files only)."""
    result = execution.run(cfg)
    if args.json:
        _emit(result)
        return
    print(execution.format_report(result))


def _trades_since(cfg):
    """Closed paper trades of `arm` in `module` after `date`, for a rule change's re-read (B7)."""
    import sqlite3

    from cherrypick.core import ledgers

    def count(module: str, arm: str, date: str) -> int | None:
        mcfg = (cfg.get("modules") or {}).get(module) or {}
        schema = ledgers.canonical_schema((mcfg.get("paper") or {}).get("trade_schema"))
        path = cfgmod.paper_db_path(mcfg, module)
        if schema not in ledgers.READERS or not path.exists():
            return None
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            return sum(
                1
                for r in ledgers.READERS[schema](conn)
                if r.get("arm") == arm and (r.get("session") or "") > date
            )
        finally:
            conn.close()

    return count


def _queue_rows() -> list[dict]:
    from cherrypick.orchestrator import researchqueue

    try:
        return researchqueue.rows(limit=100_000)
    except Exception:  # no queue on this machine
        return []


def _study_folders() -> set[str]:
    """Result folders under the home: a study run by hand leaves no queue row, only these."""
    from cherrypick.core import home as core_home

    out: set[str] = set()
    for base in ("data/backtest/results/research", "data/research"):
        d = core_home.home() / base
        if d.is_dir():
            out |= {p.name for p in d.iterdir() if p.is_dir()}
    return out


def cmd_hypotheses(cfg, args) -> None:
    """B7: check the register, list rule changes due a re-read, and (--similar) rejected look-alikes."""
    reg = hypotheses.load()
    problems = hypotheses.check(reg)
    tasks = _queue_rows()
    studies = {r["study"] for r in tasks} | _study_folders()
    problems += [
        f"study {s} (queue or result folder): no register row" for s in hypotheses.unregistered(reg, studies)
    ]
    plan = hypotheses.plans_md()
    out = {
        "ok": not problems,
        "problems": problems,
        "rereads": hypotheses.rereads(reg, _trades_since(cfg)),
        # Declared rows whose result is written here: a verdict to record (a list, never a failure).
        "awaiting_verdict": hypotheses.awaiting_verdict(reg, tasks),
        # From item 78 on, a declaration's pass rule is data (a RULE literal); listed, not yet a failure.
        "rule_missing": hypotheses.rule_missing(reg),
        # Rows declared before the card existed that have none yet (#1765); listed, never a failure.
        "card_missing": hypotheses.card_missing(reg),
        # Results that name a consequence and have no action recorded (#1765); listed, never a failure.
        "awaiting_decision": studycard.awaiting_decision(reg),
        # Forward retest results written but not yet recorded in the register (#1085).
        "forward_unread": hypotheses.forward_unread(reg),
        # How many passes chance alone would give at the usual per-item bar (#1079); reported only.
        "false_passes": hypotheses.false_passes(reg, alpha=hypotheses.FALSE_PASS_ALPHA)["overall"],
        # The next free item number in the register and the plan here and on origin/main as last
        # fetched: fetch before declaring.
        "next_id": hypotheses.next_id(reg, plan_md=plan),
    }
    if args.similar:
        proposal = json.loads(args.similar)
        out["similar_rejected"] = [
            # `holdout_seen`, only on a look-alike whose holdout is spent: a re-test has none clean.
            {
                **{k: r.get(k) for k in ("id", "study", "title", "pointer")},
                **({"holdout_seen": r["holdout_seen"]} if r.get("holdout_seen") else {}),
            }
            for r in hypotheses.similar(reg, proposal)
        ]
        out["taken"] = hypotheses.taken(proposal, reg)
        if out["taken"]:
            out["ok"] = False
    _emit(out)
    if out.get("taken"):
        sys.exit(1)
    if problems:
        sys.exit(1)


def _git_out(root, *argv: str) -> str:
    from cherrypick.orchestrator.util import CREATE_NO_WINDOW

    r = subprocess.run(
        ["git", "-C", str(root), *argv],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        creationflags=CREATE_NO_WINDOW,
    )
    return r.stdout if r.returncode == 0 else ""


def cmd_study_times() -> None:
    """#1090: each study's stage dates (declared, script, queued, fetched, studied, recorded) and the
    queue's split of its time, from the register's git history and the research queue. Times only."""
    from cherrypick.orchestrator import studytimes

    root = hypotheses.repo_root()
    reg = hypotheses.load()
    history = []
    commit = None
    # Each commit with the path the register had then (followed across its move from docs/). Newest
    # first, reversed here: git's --follow does not combine with --reverse.
    log = _git_out(
        root, "log", "--follow", "--format=@%H %cI", "--name-only", "--", "research/hypotheses.json"
    )
    for line in log.splitlines():
        if line.startswith("@"):
            commit = line[1:].split(" ", 1)
        elif line.strip() and commit:
            text = _git_out(root, "show", f"{commit[0]}:{line.strip()}")
            try:
                history.append((commit[1], json.loads(text)))
            except ValueError:
                pass
            commit = None
    history.reverse()
    rows = reg.get("hypotheses", [])
    scripts = {s for r in rows for s in (r.get("scripts") or [])[:1]}
    dates = {}
    for s in scripts:
        added = _git_out(root, "log", "--follow", "--diff-filter=A", "--format=%cI", "--", s).split()
        dates[s] = added[-1] if added else None
    plan_dates = {}
    for r in rows:
        if isinstance(r.get("id"), int) and r["id"] >= 18 and not r.get("legacy"):
            found = _git_out(root, "log", "--follow", "-S", f"### {r['id']}. ", "--format=%cI", "--",
                             "research/edge-hypotheses-plan.md").split()  # fmt: skip
            plan_dates[r["id"]] = found[-1] if found else None
    _emit(studytimes.report(reg, history, dates, _queue_rows(), plan_dates=plan_dates))


def cmd_register_rows(args) -> None:
    """#1548: the register's rows for one automation (`hypotheses.rows_for_setup`). Read only; the
    advisor's variants script asks for them so a brief says what was already tried."""
    if not args.setup:
        _emit({"ok": False, "error": "--setup is required"})
        sys.exit(2)
    _emit({"ok": True, "setup": args.setup, "rows": hypotheses.rows_for_setup(hypotheses.load(), args.setup)})


def cmd_draft_verdict(args) -> None:
    """#1074: draft a kit study's Result paragraph and register outcome from its verdict block.
    Prints the draft; writes nothing. Refuses a draft that would carry a study figure."""
    from datetime import datetime

    from cherrypick.core import home as core_home
    from cherrypick.core.clock import ET

    from cherrypick.orchestrator import verdictdraft

    reg = hypotheses.load()
    row = next((r for r in reg.get("hypotheses", []) if r.get("study") == args.study), None)
    if row is None:
        _emit({"ok": False, "error": f"no register row for {args.study!r}"})
        sys.exit(2)
    block, source = None, None
    for p in row.get("results") or []:
        path = core_home.home() / p.removeprefix(hypotheses.RESULT_PREFIX)
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict) and "rule" in doc and isinstance(doc.get("arms"), dict):
            block, source = doc, path
            break
    if block is None:
        _emit(
            {
                "ok": False,
                "error": "no kit verdict block among the row's results (a study on the kit writes one)",
            }
        )
        sys.exit(2)
    day = datetime.now(ET).date().isoformat()
    where = "~/" + source.parent.relative_to(core_home.home().parent).as_posix() + "/"
    out = verdictdraft.draft(row["id"], block, day=day, provisional=args.provisional, results_dir=where)
    _emit({"ok": not out["figures"], "study": args.study, **out})
    if out["figures"]:
        sys.exit(1)


def _paper_trades(cfg):
    """`trades_for(module, schema)`: a module's closed paper trades through core.ledgers, read-only, or
    [] when the module, its reader or its ledger is missing or cannot be read."""
    import sqlite3

    from cherrypick.core import ledgers

    modules = cfg.get("modules") or {}

    def trades_for(module: str, schema: str) -> list[dict]:
        mcfg = modules.get(module)
        reader = ledgers.READERS.get(schema)
        if not mcfg or reader is None:
            return []
        path = cfgmod.paper_db_path(mcfg, module)
        if not path.exists():
            return []
        conn = ledgers.connect_ro(path)
        try:
            return reader(conn)
        except sqlite3.Error:
            return []
        finally:
            conn.close()

    return trades_for


def _forward_check_rows(cfg, *, enrolled: bool = True) -> list[dict]:
    """Every forward check (`forwardcheck.run`): the module ledgers through core.ledgers and the local
    result files. Writes nothing. `enrolled=False` reads the register's rows only and asks no module
    for its status: what the studies board needs, at the cost of a few ledger reads."""
    import sqlite3

    from cherrypick.core import home as core_home
    from cherrypick.core import ledgers

    from cherrypick.orchestrator import forwardcheck

    modules = cfg.get("modules") or {}
    trades_for = _paper_trades(cfg)

    def marked_for(module: str, schema: str, arm: str, sessions: list[str]) -> dict:
        mcfg = modules.get(module)
        path = cfgmod.paper_db_path(mcfg, module) if mcfg else None
        if path is None or not path.exists():
            return {"series": {}, "books": {}}
        conn = ledgers.connect_ro(path)
        try:
            return forwardcheck.marked_sides(conn, schema, arm, sessions)
        except sqlite3.Error:
            return {"series": {}, "books": {}}
        finally:
            conn.close()

    from cherrypick.orchestrator import reminders, vendorlicence

    ended = vendorlicence.ended(vendorlicence.status())
    on = cfgmod.enabled_modules(cfg)
    statuses = (
        {m: reminders.module_status(cfg, m) for m in forwardcheck.ENROLLING if m in on} if enrolled else {}
    )
    out = forwardcheck.run(
        hypotheses.load(),
        trades_for,
        forwardcheck.read_result(core_home.home()),
        licence_ended=ended,
        enrolled_rows=forwardcheck.enrolled(statuses),
        marked_for=marked_for,
    )
    return out


def cmd_forward_checks(cfg) -> None:
    """#1080: each passing item's paper arm against its backtest (collecting, confirm, drift or kill).
    Reads the module ledgers through core.ledgers and the local result files; writes nothing."""
    _emit({"ok": True, "checks": _forward_check_rows(cfg)})


def cmd_scorecard(cfg) -> None:
    """One row per arm and automation in the suite (`orchestrator/scorecard.py`): its research
    verdict, its vs-backtest and vs-control readings, its sample, net and drawdown, and the reason it
    needs a look. Every enabled module's comparison over its current era (`core.compare`), the forward
    checks, the register, and the automations module's members (`cli groups-view`). A forward state
    against a licensed reference is withheld while licensed results are hidden. Writes nothing."""
    from cherrypick.core import compare
    from cherrypick.core import registry as arm_registry

    from cherrypick.orchestrator import groupedit, scorecard

    on = [m for m in compare.MODULE_SCHEMAS if m in set(cfgmod.enabled_modules(cfg))]
    comparisons = [compare.module_comparison(m, registry=arm_registry.module_arms(m)) for m in on]
    members: list[dict] = []
    if "automations" in on:
        view = groupedit.run_module_view(cfg, {}) or {}
        for g in view.get("groups") or []:
            members += list(g.get("members") or [])
        members += list(view.get("ungrouped") or [])
    out = scorecard.build(
        comparisons,
        _forward_check_rows(cfg),
        hypotheses.load(),
        members,
        is_licensed=_licensed_while_closed(),
    )
    _emit({"ok": True, "modules": on, **out})


def _licensed_while_closed():
    """`is_licensed(path)` when the results gate is closed (`backtestgate.results_feature`), else None.
    A file under the backtest package's `results/` or `vendor/` folder counts as licensed; everything
    else (our own data) does not."""
    from cherrypick.core import home as core_home

    from cherrypick.orchestrator import backtestgate

    if backtestgate.results_feature()["available"]:
        return None
    home = core_home.home()
    base = core_home.data_dir("backtest")
    roots = [os.path.normcase(str((base / d).resolve())) for d in ("results", "vendor")]

    def is_licensed(path: str) -> bool:
        p = os.path.normcase(str(Path(path.replace("{home}", home.as_posix())).expanduser().resolve()))
        return any(p == r or p.startswith(r + os.sep) for r in roots)

    return is_licensed


def cmd_hypotheses_board(cfg) -> None:
    """The studies board: each register row with its result files' verdicts and its queue rows.
    The console shows it to every reader, so while the results gate is closed a licensed result's
    figures are taken out (`hypotheses.withhold_licensed`, `_licensed_while_closed`)."""
    out, _read = _board(cfg)
    is_licensed = _licensed_while_closed()
    if is_licensed is not None:
        out = hypotheses.withhold_licensed(out, is_licensed)
    _emit({"ok": True, **out})


def cmd_study_report(args) -> None:
    """One study's result files read as a report (`--study itemN`), or every study active since a
    date with its verdict counts (`--since YYYY-MM-DD`, words and counts only). While the results
    gate is closed, a study with any licensed result file (`_licensed_while_closed`) is refused as
    withheld; a study wholly on our own data is read as always."""
    from cherrypick.core import home as core_home

    from cherrypick.orchestrator import studyreport

    if bool(args.study) == bool(args.since):
        _emit({"ok": False, "error": "study-report needs exactly one of --study or --since"})
        sys.exit(2)
    board, read = _board()
    if args.since:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.since):
            _emit({"ok": False, "error": "--since is a date, YYYY-MM-DD"})
            sys.exit(2)
        _emit({"ok": True, **studyreport.digest(board["rows"], args.since)})
        return
    row = next((r for r in board["rows"] if r["study"] == args.study), None)
    if row is None:
        _emit({"ok": False, "error": f"no register row for study {args.study}"})
        sys.exit(1)
    is_licensed = _licensed_while_closed()
    licensed_folder = core_home.home() / "data" / "backtest" / "results" / "research" / args.study
    if is_licensed is not None and (
        any(is_licensed(r["path"]) for r in row["results"]) or licensed_folder.is_dir()
    ):
        _emit({"ok": False, "error": "withheld: this study's figures come from the vendor's licensed data"})
        sys.exit(1)
    files, seen = [], set()
    for res in row["results"]:
        data, _ = read(res["path"])
        if data is not None and res["name"] not in seen:
            seen.add(res["name"])
            files.append({"name": res["name"], "data": data})
    # A study's design file is often unlisted while its holdout is: read the folder's too.
    folder = core_home.home() / "data" / "backtest" / "results" / "research" / args.study
    if folder.is_dir():
        for p in sorted(folder.glob("*.json")):
            if p.name in seen or not studyreport.is_window_file(p.name):
                continue
            data, _ = read(str(p))
            if data is not None:
                seen.add(p.name)
                files.append({"name": p.name, "data": data})
    obs = studyreport.observation_of(files)
    if obs is not None and studyreport.replay_withheld(obs, *_replay_dates(folder.parent, folder, obs)):
        _emit({"ok": False, "error": studyreport.OBS_WITHHELD})
        sys.exit(1)
    _emit({"ok": True, "study": args.study, **studyreport.report(row, files)})


def _replay_dates(research: Path, folder: Path, observation: dict) -> tuple[dict, dict | None]:
    """For an observation's report: each replayed study's first split, read from its own result (None
    when it has none or cannot be read), and each arm's last row date over every fill, from the
    observation's rows file (None when that cannot be read)."""
    firsts: dict = {}
    for r in (observation.get("replays") or {}).values():
        study = r.get("study") if isinstance(r, dict) else None
        if not isinstance(study, str) or study in firsts:
            continue
        try:
            splits = json.loads((research / study / "results.json").read_text(encoding="utf-8"))["rule"][
                "splits"
            ]
        except (OSError, ValueError, KeyError, TypeError):
            splits = None
        firsts[study] = (
            splits[0] if isinstance(splits, list) and splits and isinstance(splits[0], str) else None
        )
    try:
        lines = (folder / "trades.jsonl").read_text(encoding="utf-8").splitlines()
        rows = [json.loads(x) for x in lines[1:] if x.strip()]
    except (OSError, ValueError):
        return firsts, None
    lasts: dict = {}
    for x in rows:
        if isinstance(x, dict) and isinstance(x.get("date"), str):
            lasts[x.get("arm")] = max(lasts.get(x.get("arm")) or "", x["date"])
    return firsts, lasts


def cmd_study_compare(args) -> None:
    """Studies side by side, window by window (`--studies item122,item123 [--fill mid]`), or every
    study and whether it can be compared. The backtest's `read study-compare` gives the figures; this
    adds the register's words (`studycompare`). While the results gate is closed, a pick with a
    licensed result or result folder is withheld and the backtest is not asked."""
    from cherrypick.core import home as core_home

    from cherrypick.orchestrator import ideaqueue, studycompare

    board, _read = _board()
    is_licensed = _licensed_while_closed()
    if not args.studies:
        _emit(studycompare.listing(board["rows"], None if is_licensed is not None else ideaqueue._backtest))
        return
    folder = core_home.home() / "data" / "backtest" / "results" / "research"
    licensed = None
    if is_licensed is not None:

        def licensed(row: dict) -> bool:
            return (
                any(is_licensed(r["path"]) for r in row.get("results") or [])
                or (folder / row["study"]).is_dir()
            )

    picks = [x.strip() for x in args.studies.split(",") if x.strip()]
    from cherrypick.orchestrator import researchqueue as rq

    root = rq.repo_root()

    def parent_of(row: dict) -> dict | None:
        first = next(iter(row.get("scripts") or []), None)
        return studycompare.read_parent(root / first) if isinstance(first, str) else None

    out = studycompare.compare(
        picks, args.fill, board["rows"], ideaqueue._backtest, licensed=licensed, parent_of=parent_of
    )
    _emit(out)
    if not out.get("ok"):
        sys.exit(1)


def cmd_study_trade_report(args) -> None:
    """One study's trade-analysis report (`--study item158 [--arm A --window K]`): the backtest's
    `read study-trade-report` behind the results gate, a seen holdout cut to its design part
    (`studytradereport`)."""
    from cherrypick.core import home as core_home

    from cherrypick.orchestrator import ideaqueue, studytradereport

    if not args.study:
        _emit({"ok": False, "error": "--study names the study (item158)"})
        sys.exit(1)
    board, _read = _board()
    is_licensed = _licensed_while_closed()
    folder = core_home.home() / "data" / "backtest" / "results" / "research"
    licensed = None
    if is_licensed is not None:

        def licensed(row: dict) -> bool:
            return (
                any(is_licensed(r["path"]) for r in row.get("results") or [])
                or (folder / row["study"]).is_dir()
            )

    out = studytradereport.report(
        args.study,
        board["rows"],
        ideaqueue._backtest,
        licensed=licensed,
        arm=getattr(args, "arm", None),
        window=getattr(args, "window", None),
    )
    _emit(out)
    if not out.get("ok"):
        sys.exit(1)


def _board(cfg=None):
    """The studies board and the reader it used (`read(path) -> (data, modified)`). With `cfg`, each
    row's waiting-on line knows the forward checks its register row declares; without, or when a
    ledger cannot be read, the line says they were not read. A check a module enrolled itself (the
    automations) is on `forward-checks` and the scorecard, not here: reading it asks the module for
    its status, which the board is read too often to do."""
    from datetime import datetime

    from cherrypick.core import home as core_home

    from cherrypick.orchestrator import researchqueue as rq

    home = core_home.home()

    def read(path: str):
        # A queue row's output may be absolute or start with `~`; the register's start with {home}.
        p = Path(path.replace("{home}", home.as_posix())).expanduser()
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            mtime = datetime.fromtimestamp(p.stat().st_mtime, rq.ET).strftime("%Y-%m-%dT%H:%M:%S")
        except (OSError, ValueError):
            return None, None
        return data, mtime

    def notes(path: str):
        # The study's own Markdown beside its result file, capped: it rides in every board read.
        for p in hypotheses.notes_paths(Path(path.replace("{home}", home.as_posix())).expanduser()):
            try:
                return p.read_text(encoding="utf-8")[:65536]
            except OSError:
                continue
        return None

    from cherrypick.orchestrator import studyversion

    queue = _queue_rows()
    root = rq.repo_root()

    def _key(p: str) -> str:
        return os.path.normcase(str(Path(p.replace("{home}", home.as_posix())).expanduser().resolve()))

    # Which script wrote each output, from the queue: a result written before stamping began has no
    # stamp to say, and still has a correction log to be measured against.
    scripts: dict[str, str] = {}
    for q in sorted(queue, key=lambda q: q.get("id") or 0):
        args = q.get("args")
        args = json.loads(args) if isinstance(args, str) else (args or {})
        if q.get("kind") == "script" and q.get("output") and isinstance(args.get("path"), str):
            scripts[_key(q["output"])] = args["path"]

    def version(path: str):
        p = Path(path.replace("{home}", home.as_posix())).expanduser()
        stamped = studyversion.read_stamp(p)
        script = (stamped or {}).get("script") or scripts.get(_key(path))
        try:
            log = studyversion.corrections(root / script) if script else None
        except studyversion.BadLog as exc:
            return {**(studyversion.state(stamped, []) or {}), "error": str(exc)}
        return studyversion.state(stamped, log, root)

    reg = hypotheses.load()
    from cherrypick.orchestrator import vendorlicence

    ended = vendorlicence.ended(vendorlicence.status())

    def has_script(row: dict) -> bool:
        first = next(iter(row.get("scripts") or []), None)
        return not isinstance(first, str) or (root / first).is_file()

    from cherrypick.orchestrator import studychain

    def chain_of(row: dict) -> tuple[bool, int | None]:
        """Whether its first script declares a CHAIN, and its REREAD_DAYS. One that cannot be read
        says it has a chain, so the board asks for it as before."""
        first = next(iter(row.get("scripts") or []), None)
        if row.get("status") != "declared" or not isinstance(first, str) or not (root / first).is_file():
            return True, None
        try:
            return bool(studychain.read_chain(root / first)), studychain.read_reread(root / first)
        except (studychain.BadChain, OSError, SyntaxError):
            return True, None

    def sample_of(row: dict) -> dict | None:
        """Its script's declared SAMPLE, counted from the module's ledger; None when it declares none
        or it cannot be read (the line then says only that the script is run by hand)."""
        from cherrypick.orchestrator import forwardcheck

        first = next(iter(row.get("scripts") or []), None)
        if cfg is None or row.get("status") != "declared" or not isinstance(first, str):
            return None
        try:
            sample = studychain.read_sample(root / first)
            return (
                forwardcheck.sample_count(_paper_trades(cfg)(sample["module"], sample["schema"]), sample)
                if sample
                else None
            )
        except Exception:  # noqa: BLE001 - a sample that cannot be counted costs the line its count
            return None

    try:
        forward = _forward_check_rows(cfg, enrolled=False) if cfg is not None else None
    except Exception:  # a ledger that cannot be read costs the line its count, never the board
        forward = None
    from cherrypick.orchestrator import studyautoqueue

    out = hypotheses.board(
        reg,
        queue,
        read,
        notes,
        version,
        _key,
        licence_ended=ended,
        forward=forward,
        has_script=has_script,
        unqueued={h["study"]: h["why"] for h in studyautoqueue.held()},
        chain_of=chain_of,
        sample_of=sample_of,
    )
    out["unregistered"] = hypotheses.unregistered(reg, set(out["unregistered"]) | _study_folders())
    return out, read


def cmd_retests(args) -> None:
    """B14: the year's re-test rows; --apply queues them (each `<study>/retest-<year>`). With
    --forward (#1085): this month's forward retest of each passed item that declares one, queued as
    its chain (`forward-<YYYY-MM>-<step>`), whole or not at all, a study already live left alone."""
    from cherrypick.orchestrator import researchqueue

    if args.forward:
        from datetime import datetime

        from cherrypick.core.clock import ET

        from cherrypick.orchestrator import studychain, vendorlicence

        names = {
            f"{r['study']}/{r['step']}"
            for r in researchqueue.rows(limit=100_000)
            if r["status"] != "cancelled"
        }
        lic = vendorlicence.status()
        plan = hypotheses.forward_plan(
            hypotheses.load(),
            datetime.now(ET).date(),
            queued=names,
            licence_ended=vendorlicence.ended(lic),
        )
        plan["licence"] = lic
        if args.apply:
            queued, refused = {}, {}
            for study, c in plan["chains"].items():
                try:
                    out = studychain.queue_rows(c["rows"], study)
                    queued[study] = [a["name"] for a in out["added"]]
                except researchqueue.Refused as exc:
                    refused[study] = str(exc)
            plan["queued"], plan["refused"] = queued, refused
        _emit(plan)
        # A refused chain is work the job could not do: exit non-zero so the supervisor says so.
        if plan.get("refused"):
            sys.exit(1)
        return
    if not args.year:
        sys.exit("retests needs --year")
    plan = hypotheses.retest_plan(hypotheses.load(), args.year)
    if args.apply:
        for r in plan["queue"]:
            if r["output"]:
                Path(r["output"]).expanduser().parent.mkdir(parents=True, exist_ok=True)
        plan["queued"] = [
            researchqueue.add(r["study"], r["kind"], r["args"], step=r["step"], output=r["output"])["name"]
            for r in plan["queue"]
        ]
    _emit(plan)


def cmd_calibrate(cfg) -> None:
    _emit(calibrate.run(cfg))


def cmd_notify_test(cfg) -> None:
    res = Notifier(cfg.get("notify")).notify(
        "INFO",
        "notify_test",
        "Notification test",
        "If you can see this (and it is in logs/notify.log), cherrypick can reach you.",
    )
    _emit({"ok": True, "channels": res})


def cmd_sent(args) -> None:
    """Everything the suite sent to a webhook (notify.notifier's outbound record): a session's with
    --date, else the last --days. --stale names the inputs that changed after a post went out;
    --verify asks Discord whether each message still exists. --json for the raw records."""
    from datetime import UTC, datetime, timedelta

    from cherrypick.core.clock import ET as et

    from cherrypick.notify import notifier

    since = None
    if not args.date:
        since = (datetime.now(UTC) - timedelta(days=args.days)).isoformat()
    entries = notifier.read_outbound(session=args.date, since=since, kind=args.kind)
    corrected_by: dict[str, list[str]] = {}
    for e in entries:
        if e.get("refers_to"):
            corrected_by.setdefault(e["refers_to"], []).append(e["ts"])
    for e in entries:
        if args.stale:
            e["changed_inputs"] = notifier.changed_inputs(e)
        if args.verify:
            e["on_discord"] = notifier.verify_message(e)
        if e.get("message_id") in corrected_by:
            e["followed_by"] = corrected_by[e["message_id"]]
    if args.json:
        _emit(entries)
        return
    if not entries:
        print("nothing sent" + (f" for {args.date}" if args.date else f" in the last {args.days} day(s)"))
        return
    for e in entries:
        when = datetime.fromisoformat(e["ts"]).astimezone(et).strftime("%m-%d %H:%M:%S ET")
        state = "sent" if e.get("ok") else f"FAILED ({e.get('error')})"
        text = (e.get("content") or "").strip().splitlines() or [
            ((e.get("embeds") or [{}])[0].get("title") or "") if e.get("embeds") else ""
        ]
        head = f"{when}  {e.get('kind', '?'):<15} {e.get('source', '?'):<22} {e.get('channel', '?'):<18}"
        print(f"{head} {e.get('session') or '-':<10} {state}")
        bits = [f"msg {e['message_id']}"] if e.get("message_id") else []
        if e.get("attachments"):
            bits.append(f"{len(e['attachments'])} image(s)")
        if e.get("refers_to"):
            bits.append(f"follows up {e['refers_to']}")
        if e.get("followed_by"):
            bits.append("followed up " + ", ".join(e["followed_by"]))
        if args.verify:
            bits.append(f"on Discord: {e['on_discord']}")
        print(f"    {text[0][:100]}" + (f"  [{'; '.join(bits)}]" if bits else ""))
        if args.stale:
            if not e.get("inputs"):
                print("    inputs: none recorded (cannot say whether it is stale)")
            for c in e["changed_inputs"]:
                now = "gone" if c["now"].get("missing") else f"changed {c['now'].get('mtime')}"
                print(f"    STALE: {c['path']} {now}")


def cmd_notify_send(args) -> None:
    """Post a hand-written message (a correction, a note) to a webhook through the same send and
    record as every scheduled post. The text comes from --file, so nothing a shell would expand
    (a `$1` in `$17.55M`) can be lost on the way. --dry-run shows what would go."""
    from cherrypick.notify import notifier

    if not args.channel or not args.file:
        _emit({"ok": False, "error": "notify-send needs --channel and --file"})
        sys.exit(2)
    if args.channel not in notify_secrets.WEBHOOKS:
        # `--channel` choices are shared with secrets-set/delete, which also take channels that are
        # not a webhook URL (telegram: a bot token and chat ID). A hand post needs a URL to post to.
        _emit(
            {
                "ok": False,
                "error": "notify-send posts to a webhook: --channel must be one of "
                f"{list(notify_secrets.WEBHOOKS)}",
            }
        )
        sys.exit(2)
    text = Path(args.file).read_text(encoding="utf-8").strip()
    images = [Path(p) for p in (args.image or [])]
    missing = [str(p) for p in images if not p.exists()]
    if not text or missing or len(text) > 2000:
        why = (
            "empty message"
            if not text
            else f"missing image(s): {missing}"
            if missing
            else "over 2000 characters"
        )
        _emit({"ok": False, "error": why})
        sys.exit(2)
    payload = {"content": text, "allowed_mentions": {"parse": []}}
    if images:
        payload["attachments"] = [{"id": i, "filename": p.name} for i, p in enumerate(images)]
    if args.dry_run:
        _emit(
            {
                "ok": True,
                "dry_run": True,
                "channel": args.channel,
                "payload": payload,
                "images": [str(p) for p in images],
            }
        )
        return
    url = notify_secrets.read_entry(args.channel)
    if not url or url is notify_secrets.KEYRING_UNAVAILABLE:
        _emit(
            {
                "ok": False,
                "error": f"no {args.channel} webhook readable "
                f"(cherrypick secrets-set --channel {args.channel})",
            }
        )
        sys.exit(1)
    if not str(args.channel).startswith("discord"):
        payload = {"text": text}
    sent = notifier.send_webhook(
        str(url),
        payload,
        images,
        channel=args.channel,
        source="notify-send",
        kind=args.kind or "note",
        session=args.date,
        refers_to=args.refers_to,
    )
    _emit({"ok": sent["ok"], "message_id": sent["message_id"], "error": sent["error"]})
    if not sent["ok"]:
        sys.exit(1)


def cmd_secrets_set(channel: str | None, url: str | None, chat_id: str | None = None) -> None:
    secret_channels = notify_secrets.PUSH_CHANNELS + notify_secrets.DEDICATED
    if channel not in secret_channels:
        _emit({"ok": False, "error": f"--channel must be one of {list(secret_channels)}"})
        sys.exit(2)
    if channel == "telegram":
        # The bot token rides --url (the one secret-valued flag) and the chat ID --chat-id; either
        # one left out is prompted for without echo, so a script can pass both and a person neither.
        token = (url or "").strip() or getpass.getpass(
            "Paste the Telegram bot token (input hidden): "
        ).strip()
        chat_id = (chat_id or "").strip() or getpass.getpass(
            "Paste the Telegram chat ID (input hidden): "
        ).strip()
        if not token or not chat_id:
            _emit({"ok": False, "error": "both bot token and chat ID are required"})
            sys.exit(2)
        notify_secrets.set_telegram(token, chat_id)
        _emit({"ok": True, "channel": channel, "stored_in": "OS keyring", "status": notify_secrets.status()})
        return
    if not url:
        # Read without echo / shell history. A webhook URL is a bearer secret.
        url = getpass.getpass(f"Paste the {channel} webhook URL (input hidden): ").strip()
    if not url:
        _emit({"ok": False, "error": "no URL provided"})
        sys.exit(2)
    notify_secrets.set_webhook(channel, url)
    _emit({"ok": True, "channel": channel, "stored_in": "OS keyring", "status": notify_secrets.status()})


def cmd_secrets_status() -> None:
    _emit({"ok": True, "keyring_service": notify_secrets.SERVICE_NAME, "webhooks": notify_secrets.status()})


def cmd_secrets_delete(channel: str | None) -> None:
    secret_channels = notify_secrets.PUSH_CHANNELS + notify_secrets.DEDICATED
    if channel not in secret_channels:
        _emit({"ok": False, "error": f"--channel must be one of {list(secret_channels)}"})
        sys.exit(2)
    removed = notify_secrets.delete_webhook(channel)
    _emit({"ok": removed, "channel": channel, "status": notify_secrets.status()})


def build_parser() -> argparse.ArgumentParser:
    """The CLI's argument parser, built separately from `main` so it can be inspected.

    Extracted so a test can assert that every argv the supervisor DERIVES is an argv this parser
    accepts. It was not, silently: the two review jobs passed flags the parser had never been taught
    and exited 2 every day while the job table reported them healthy.
    """
    parser = argparse.ArgumentParser(
        prog="cherrypick", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "command",
        choices=[
            "init",
            "capabilities",
            "bootstrap",
            "config-backup",
            "install",
            "uninstall",
            "upgrade",
            "migrations",
            "status",
            "doctor",
            "watchdog",
            "preopen-check",
            "auth-rotate",
            "streamer-health",
            "supervise",
            "ensure-supervisor",
            "report",
            "archive",
            "backup",
            "reconcile",
            "positions",
            "connect",
            "account",
            "migrate-home",
            "calibrate",
            "execution",
            "hypotheses",
            "hypotheses-board",
            "study-times",
            "draft-verdict",
            "register-rows",
            "forward-checks",
            "scorecard",
            "study-report",
            "study-compare",
            "study-trade-report",
            "retests",
            "run-earnings-entry",
            "run-earnings-exit",
            "review",
            "morning",
            "manage",
            "manage-marks",
            "time-spreads",
            "exit-plans",
            "income-refresh",
            "restart-console",
            "power-watch",
            "broker-status",
            "live-positions",
            "settle-overdue-live",
            "live-fill-alerts",
            "service",
            "ps",
            "restart",
            "stop",
            "start",
            "ensure-dolt",
            "dolt-server-status",
            "dolt-server-start",
            "dolt-server-stop",
            "dolt-sql",
            "notify-test",
            "notify-trades",
            "notify-status",
            "notify-send",
            "sent",
            "secrets-set",
            "secrets-status",
            "secrets-delete",
            "settings",
            "queue-add",
            "queue-chain",
            "queue-auto",
            "fullset-refresh",
            "library-uncovered",
            "library-requeue",
            "library-rescreen",
            "queue-list",
            "queue-cancel",
            "queue-stop",
            "queue-dismiss",
            "study-card",
            "queue-priority",
            "queue-retry",
            "queue-run",
            "remind-add",
            "remind-list",
            "remind-done",
            "automations-legs-convert",
            "remind-cancel",
            "remind-run",
            "external-check",
            "external-run",
            "pipeline",
        ],
    )
    parser.add_argument(
        "--channel",
        choices=list(notify_secrets.PUSH_CHANNELS + notify_secrets.DEDICATED),
        help="Secrets-set/secrets-delete: a push channel, or a dedicated one "
        "(discord_reporting: the reporting channel external reports post to, never suite alerts)",
    )
    parser.add_argument(
        "--url",
        default=None,
        help="Webhook URL for secrets-set, or the bot token for --channel telegram "
        "(omit to be prompted without echo)",
    )
    parser.add_argument(
        "--chat-id",
        default=None,
        help="secrets-set --channel telegram: the chat ID to post to (omit to be prompted)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="For init: overwrite an existing config.json. For install: proceed while flies is "
        "live-armed today. For notify-status: post on a non-trading day too. For time-spreads: scan "
        "outside regular hours.",
    )
    parser.add_argument(
        "--date",
        default=None,
        help="For report/eod-digest: a session day 'YYYY-MM-DD' (default today). For sent: that "
        "session's posts. For notify-send: the session the message is about",
    )
    parser.add_argument(
        "--eod", action="store_true", help="For report: restrict to today's (ET) session instead of all-time"
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="For report: the live-tagged ledgers (modules' live_db) instead of paper. Never feeds "
        "calibrate/promotion -- those read paper only",
    )
    parser.add_argument(
        "--fast",
        action="store_true",
        help="For doctor: skip the authenticated broker check (local/offline checks only)",
    )
    parser.add_argument(
        "--detail",
        action="store_true",
        help="For positions: expand each underlying into its individual legs",
    )
    parser.add_argument(
        "--account",
        default=None,
        help="For positions: restrict to one account by its last 4 digits",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="For positions/execution: emit the structured result instead of the text report",
    )
    parser.add_argument("--module", default=None, help="For connect/account: which module to target")
    parser.add_argument("--year", type=int, default=None, help="For retests: the year to re-run on")
    parser.add_argument(
        "--forward",
        action="store_true",
        help="For retests: each passed item's forward retest this month, on sessions since it was declared",
    )
    parser.add_argument(
        "--similar",
        default=None,
        help='For hypotheses: a proposal as JSON, e.g. {"setup": "down-day", "structure": "put-bwb"}',
    )
    parser.add_argument(
        "--set",
        dest="set",
        default=None,
        help="For account: designate this account (a last-4 or 1-based index)",
    )
    parser.add_argument("--clear", action="store_true", help="For account: unset the designated account")
    parser.add_argument(
        "--login",
        default=None,
        help="For connect/account/auth-rotate: an extra broker login by name (broker.logins); "
        "absent = the main login",
    )
    parser.add_argument(
        "--detect", action="store_true", help="For capabilities: probe this machine for claude and dolt"
    )
    parser.add_argument(
        "--init",
        action="store_true",
        help="For config-backup: make the cherrypick home a config-only git repo",
    )
    parser.add_argument(
        "--remote", default=None, help="For config-backup --init: a git remote URL to push to"
    )
    parser.add_argument(
        "--enable", action="store_true", help="For config-backup: switch the scheduled job on"
    )
    parser.add_argument(
        "--disable", action="store_true", help="For config-backup: switch the scheduled job off"
    )
    parser.add_argument(
        "--write", action="store_true", help="For capabilities --detect: record the answers in config.json"
    )
    parser.add_argument(
        "--cap",
        dest="cap_set",
        nargs="+",
        metavar="NAME=true|false",
        default=None,
        help="For capabilities: record a capability by hand, e.g. --cap claude=false",
    )
    parser.add_argument(
        "--scheduled",
        action="store_true",
        help="For reconcile: notify on a non-FLAT verdict (what the scheduled task passes)",
    )
    # The two review passes. `_run_review` reads --final off sys.argv, but argparse has to KNOW the
    # flag or it rejects the whole command first: both scheduled review jobs were exiting 2 at the
    # parser every day, so no fact set was being built at all. --provisional is accepted and does
    # nothing, because that is the default and a job whose argv states its intent should not fail.
    parser.add_argument(
        "--final",
        action="store_true",
        help="For review: finalise the session (the next-morning pass, after earnings settles)",
    )
    parser.add_argument(
        "--provisional",
        action="store_true",
        help=(
            "For review: build the provisional pass (the default; accepted so the job argv is explicit). "
            "For draft-verdict: the verdict is provisional by declaration"
        ),
    )
    parser.add_argument(
        "--yes", action="store_true", help="For account --set and upgrade: skip the confirmation prompt"
    )
    parser.add_argument(
        "--to", default=None, help="For upgrade: the release to move to, vX.Y.Z (default: the latest release)"
    )
    parser.add_argument(
        "--rollback",
        action="store_true",
        help="For upgrade: undo the last upgrade. Restores the pre-upgrade backup over the data and "
        "brings the old code back; ledgers migrate forward, so old code never reads new data",
    )
    parser.add_argument(
        "--force-window",
        action="store_true",
        help="For upgrade: run outside the quiet window. Waives that check only; an armed live loop "
        "or an open live position still refuses",
    )
    parser.add_argument("--host", default=None, help="For settings: bind host (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="For settings: bind port (default 8804)")
    parser.add_argument("--no-browser", action="store_true", help="For settings: do not open a browser")
    parser.add_argument(
        "--organize",
        nargs="?",
        const="all",
        default=None,
        metavar="TARGET",
        help="For settings: organize live config(s) into their example's sections and exit (no server). "
        "Names one target (orchestrator/meic/earnings/flies/gex/streamer) or all when bare. "
        "Dry-run unless --apply.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="For migrate-home: perform the move; for retests: queue the rows (default is a dry run); "
        "for automations-legs-convert: write the converted legs; for library-rescreen: queue the rows; "
        "for migrations: run the pending migrations",
    )
    parser.add_argument(
        "--month",
        default=None,
        help="For archive: restrict to one month 'YYYY-MM' (default: all finished months)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "For archive: report what would be archived without writing or deleting. "
            "For notify-trades: format every pending event and report it, sending and saving nothing. "
            "For backup: report what tonight's backup would hold, writing nothing"
        ),
    )
    parser.add_argument("--list", action="store_true", help="For backup: show the backup on hand")
    parser.add_argument(
        "--verify",
        action="store_true",
        help="For backup: re-check the backup on hand. "
        "For sent: ask Discord whether each message still exists",
    )
    parser.add_argument(
        "--stale",
        action="store_true",
        help="For sent: name each post's inputs that changed after it went out",
    )
    parser.add_argument(
        "--days", type=int, default=7, help="For sent: how far back, without --date (default 7)"
    )
    parser.add_argument(
        "--kind",
        default=None,
        help="For sent: only this kind (notify, digest, report, morning, weekly, payoff, payoff-intraday, "
        "correction, note). For notify-send: correction or note (default note)",
    )
    parser.add_argument(
        "--file", default=None, help="For notify-send and remind-add: the message text, from a file"
    )
    parser.add_argument(
        "--image", action="append", default=None, help="For notify-send: attach an image (repeatable)"
    )
    parser.add_argument(
        "--refers-to",
        dest="refers_to",
        default=None,
        help="For notify-send: the Discord message id this one corrects or follows up (see `sent`)",
    )
    parser.add_argument(
        "--restore-to",
        dest="restore_to",
        default=None,
        help="For backup: extract the backup into this directory",
    )
    parser.add_argument(
        "--stop",
        action="store_true",
        help="For supervise: ask the running supervisor daemon to exit (via its stop file)",
    )
    parser.add_argument(
        "--restart",
        action="store_true",
        help="For supervise: ask the running supervisor to exit so it is started again with fresh code "
        "(by the Windows service after its restart delay, else by the anchor's next probe)",
    )
    parser.add_argument(
        "--close",
        action="store_true",
        help="For notify-status: post the day's CLOSE card (what the daily status-digest-close job passes)",
    )
    parser.add_argument(
        "name",
        nargs="?",
        default=None,
        help="For restart/stop/start: a supervisor job (console, flies-paper, ...), `streamer`, or a "
        "service id -- `ps` lists them. For service: prepare | status | uninstall. For external-check: "
        "the report file. For external-run: the entry's id. For pipeline: morning-data | evening-data",
    )
    parser.add_argument(
        "--query",
        default=None,
        help="For dolt-sql: the SQL to run, through the running Dolt server (name the database as NAME)",
    )
    parser.add_argument(
        "--loop",
        action="store_true",
        help="For live-fill-alerts: keep reading until the job's window closes (the supervisor's job)",
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="For pipeline: run every step again, ignoring the steps an earlier failed run today finished",
    )
    parser.add_argument(
        "--direct",
        action="store_true",
        help="For restart/stop/start of a daemon: act from this process even under the Windows service "
        "(what the supervisor's own child passes; from the desktop it is refused by session 0)",
    )
    parser.add_argument(
        "--result",
        default=None,
        help="For restart/stop/start: also write the result record to this path (the supervisor's hand-off)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="For stop: every daemon and every job still running (after `uninstall`; refused before)",
    )
    parser.add_argument(
        "--task",
        default=None,
        help=(
            "For queue-add: fetch-chains, fetch-chain-paths, fetch-intraday-chains, "
            "fetch-addon-weeklies, fetch-flow, fetch-oi, fetch-sessions or script"
        ),
    )
    parser.add_argument(
        "--task-args",
        default="{}",
        help='For queue-add: the kind\'s arguments as JSON, e.g. {"requests": "<file>", "workers": 3} '
        'or {"path": "scripts/x.py", "args": ["--item", "17"]}',
    )
    parser.add_argument(
        "--setup",
        default=None,
        help="For register-rows: the register rows whose setup is this (an automation's name)",
    )
    parser.add_argument(
        "--study",
        default=None,
        help="For queue-add: the study a task belongs to, a slug (item17); queue-list narrows to it; "
        "study-trade-report: the study whose report to read",
    )
    parser.add_argument("--arm", default=None, help="For study-trade-report: the arm")
    parser.add_argument("--window", default=None, help="For study-trade-report: the judged window's key")
    parser.add_argument(
        "--step", default=None, help="For queue-add: what the task does there, a slug (default: the kind)"
    )
    parser.add_argument(
        "--studies",
        default=None,
        help="For study-compare: the studies to set side by side, comma separated (item122,item123); "
        "none lists every study and whether it can be compared",
    )
    parser.add_argument(
        "--fill",
        default="model",
        help="For study-compare: model (the verdict's fill) or mid (a reading only)",
    )
    parser.add_argument(
        "--output", default=None, help="For queue-add: the file a script's conclusion is written to"
    )
    parser.add_argument(
        "--not-before", default=None, help="For queue-add: start no earlier (ET, YYYY-MM-DDTHH:MM)"
    )
    parser.add_argument(
        "--stop-by", default=None, help="For queue-add: stop a fetch by then (ET, YYYY-MM-DDTHH:MM)"
    )
    parser.add_argument(
        "--lane",
        default=None,
        choices=("vendor", "local"),
        help="For queue-run: only the rows of this lane (vendor fetches, or local scripts)",
    )
    parser.add_argument(
        "--after",
        default=None,
        help="For queue-add: wait for this row (study/step) to finish done; held if it fails",
    )
    parser.add_argument(
        "--script",
        default=None,
        help="For queue-chain: the study script whose CHAIN to queue, repo-relative",
    )
    parser.add_argument(
        "--task-id",
        type=int,
        default=None,
        help="For queue-cancel / queue-stop / queue-priority / queue-retry / queue-dismiss: the row",
    )
    parser.add_argument("--why", default=None, help="For queue-dismiss: why the failure needs no one")
    parser.add_argument(
        "--since",
        default=None,
        help="For study-report: every study with a result or a finished step since this date (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--priority",
        type=int,
        default=None,
        help="For queue-add / queue-priority: higher runs first (default 0)",
    )
    parser.add_argument("--title", default=None, help="For remind-add: the reminder's title")
    parser.add_argument(
        "--due", default=None, help="For remind-add: when it falls due (ET, YYYY-MM-DDTHH:MM)"
    )
    parser.add_argument(
        "--done-when",
        default="[]",
        help='For remind-add: conditions that close it, as JSON, e.g. [{"kind": "module-disabled", '
        '"module": "curve"}]',
    )
    parser.add_argument(
        "--checks", default="[]", help="For remind-add: conditions reported in the push, as JSON"
    )
    parser.add_argument(
        "--renotify-hours", type=float, default=None, help="For remind-add: push again this often while open"
    )
    parser.add_argument("--reminder-id", type=int, default=None, help="For remind-done/remind-cancel")
    parser.add_argument(
        "--note", default=None, help="For remind-done: why it is closed; study-card: why it was declined"
    )
    parser.add_argument("--card", default=None, help="For study-card: the five card fields as JSON")
    parser.add_argument("--acted", default=None, help="For study-card: proposed, done, declined or none")
    parser.add_argument("--link", default=None, help="For study-card: where the action is (a PR, an issue)")
    return parser


def _market_clock_on_posix(environ=None) -> bool:
    """Run this process (and every child it starts) on the suite's market clock when nothing chose a
    zone: many call sites take `date.today()` as the session date, and on a UTC host the date turns
    over at 19:00/20:00 ET, inside the evening jobs. The cron lines carry TZ already; this covers a
    run.py started by hand or by anything else. An explicit TZ always wins. Windows has no tzset and
    keeps the machine's own zone. True when it set the zone."""
    environ = os.environ if environ is None else environ
    if os.name == "nt" or environ.get("TZ"):
        return False
    environ["TZ"] = "America/New_York"
    import time as _time

    if hasattr(_time, "tzset"):
        _time.tzset()
    return True


def main() -> None:
    _market_clock_on_posix()
    # A default Windows console is cp1252, and the help text and several reports carry glyphs it
    # cannot encode (↔, ×, –) — argparse printing usage tracebacked before any command ran, which
    # made `--help` the first command a new user saw fail. Degrade the odd glyph to '?' instead;
    # a UTF-8 console is unaffected.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, OSError):
            pass

    parser = build_parser()
    args, extra = parser.parse_known_args()
    # WinSW 2.x runs its stop helper as `<stoparguments> + " " + <arguments>`, so `supervise --stop`
    # arrives with a second `"run.py" supervise` behind it. Refusing that exited 2 before the stop
    # file was written, and WinSW then waits on the supervisor with no timeout -- every service stop
    # hung in StopPending until 2026-10-14. Only the stop request tolerates trailing arguments.
    if extra and not (args.command == "supervise" and (args.stop or args.restart)):
        parser.error(f"unrecognized arguments: {' '.join(extra)}")

    # `init` scaffolds config.json, so it must run before the config pre-load (a fresh user has none).
    if args.command == "init":
        cmd_init(args.force)
        return

    cfg = cfgmod.load_config()
    dispatch = {
        "install": lambda: cmd_install(cfg, force=args.force),
        "uninstall": lambda: cmd_uninstall(cfg),
        "upgrade": lambda: cmd_upgrade(cfg, args),
        "migrations": lambda: cmd_migrations(args),
        "status": lambda: cmd_status(cfg),
        "doctor": lambda: cmd_doctor(cfg, fast=args.fast),
        "capabilities": lambda: cmd_capabilities(cfg, args),
        "bootstrap": lambda: cmd_bootstrap(cfg),
        "config-backup": lambda: cmd_config_backup(cfg, args),
        "watchdog": lambda: cmd_watchdog(cfg),
        "preopen-check": lambda: cmd_preopen_check(cfg),
        "auth-rotate": lambda: cmd_auth_rotate(cfg, args.login),
        "streamer-health": lambda: cmd_streamer_health(cfg),
        "supervise": lambda: cmd_supervise(cfg, stop=args.stop, restart=args.restart),
        "ensure-supervisor": lambda: cmd_ensure_supervisor(cfg),
        "report": lambda: cmd_report(cfg, args),
        "archive": lambda: cmd_archive(cfg, args),
        "backup": lambda: cmd_backup(cfg, args),
        "reconcile": lambda: cmd_reconcile(cfg, scheduled=args.scheduled),
        "positions": lambda: cmd_positions(cfg, args),
        "connect": lambda: cmd_connect(cfg, args),
        "account": lambda: cmd_account(cfg, args),
        "migrate-home": lambda: cmd_migrate_home(cfg, args.apply),
        "calibrate": lambda: cmd_calibrate(cfg),
        "execution": lambda: cmd_execution(cfg, args),
        "hypotheses": lambda: cmd_hypotheses(cfg, args),
        "hypotheses-board": lambda: cmd_hypotheses_board(cfg),
        "study-times": cmd_study_times,
        "draft-verdict": lambda: cmd_draft_verdict(args),
        "register-rows": lambda: cmd_register_rows(args),
        "forward-checks": lambda: cmd_forward_checks(cfg),
        "scorecard": lambda: cmd_scorecard(cfg),
        "study-report": lambda: cmd_study_report(args),
        "study-compare": lambda: cmd_study_compare(args),
        "study-trade-report": lambda: cmd_study_trade_report(args),
        "retests": lambda: cmd_retests(args),
        "notify-trades": lambda: cmd_notify_trades(cfg, dry_run=args.dry_run),
        "notify-status": lambda: cmd_notify_status(cfg, force=args.force, close=args.close),
        "power-watch": lambda: cmd_power_watch(cfg),
        "broker-status": lambda: cmd_broker_status(cfg),
        "live-positions": lambda: cmd_live_positions(cfg),
        "service": lambda: cmd_service(cfg, args.name),
        "settle-overdue-live": lambda: cmd_settle_overdue_live(cfg),
        "live-fill-alerts": lambda: cmd_live_fill_alerts(cfg, loop=args.loop),
        "notify-send": lambda: cmd_notify_send(args),
        "sent": lambda: cmd_sent(args),
        "run-earnings-entry": lambda: _run_earnings(cfg, "entry"),
        "run-earnings-exit": lambda: _run_earnings(cfg, "exit"),
        "review": lambda: _run_review(cfg, final="--final" in sys.argv),
        "morning": lambda: _run_morning(cfg),
        "manage": lambda: _run_manage(cfg),
        "manage-marks": lambda: _run_manage_marks(cfg),
        "time-spreads": lambda: _run_time_spreads(cfg, force=args.force),
        "exit-plans": lambda: _run_exit_plans(cfg),
        "income-refresh": _run_income_refresh,
        "restart-console": lambda: cmd_restart_console(cfg),
        "ps": lambda: cmd_ps(cfg),
        "restart": lambda: cmd_restart(cfg, args.name, direct=args.direct, result=args.result),
        "stop": lambda: cmd_stop(cfg, args.name, everything=args.all, direct=args.direct, result=args.result),
        "start": lambda: cmd_start(cfg, args.name, direct=args.direct, result=args.result),
        "ensure-dolt": lambda: _ensure_dolt(cfg),
        "dolt-server-status": lambda: cmd_dolt_server(cfg, "status"),
        "dolt-server-start": lambda: cmd_dolt_server(cfg, "start"),
        "dolt-server-stop": lambda: cmd_dolt_server(cfg, "stop"),
        "dolt-sql": lambda: cmd_dolt_sql(cfg, args.name, args.query),
        "notify-test": lambda: cmd_notify_test(cfg),
        "secrets-set": lambda: cmd_secrets_set(args.channel, args.url, args.chat_id),
        "secrets-status": lambda: cmd_secrets_status(),
        "secrets-delete": lambda: cmd_secrets_delete(args.channel),
        "settings": lambda: cmd_settings(cfg, args),
        "queue-add": lambda: cmd_queue_add(args),
        "queue-chain": lambda: cmd_queue_chain(args),
        "queue-auto": lambda: cmd_queue_auto(cfg, args),
        "fullset-refresh": lambda: cmd_fullset_refresh(cfg, args),
        "library-uncovered": lambda: cmd_library_uncovered(cfg, args),
        "library-requeue": lambda: cmd_library_requeue(cfg, args),
        "library-rescreen": lambda: cmd_library_rescreen(cfg, args),
        "queue-list": lambda: cmd_queue_list(cfg, args),
        "queue-cancel": lambda: cmd_queue_cancel(args),
        "queue-stop": lambda: cmd_queue_stop(args),
        "queue-dismiss": lambda: cmd_queue_dismiss(args),
        "study-card": lambda: cmd_study_card(args),
        "queue-priority": lambda: cmd_queue_priority(args),
        "queue-retry": lambda: cmd_queue_retry(args),
        "queue-run": lambda: cmd_queue_run(cfg, args.lane),
        "remind-add": lambda: cmd_remind_add(args),
        "remind-list": lambda: cmd_remind_list(cfg),
        "remind-done": lambda: cmd_remind_close(args, done=True),
        "automations-legs-convert": lambda: cmd_automations_legs_convert(cfg, args.apply),
        "remind-cancel": lambda: cmd_remind_close(args, done=False),
        "remind-run": lambda: cmd_remind_run(cfg),
        "external-check": lambda: cmd_external_check(args.name),
        "external-run": lambda: cmd_external_run(cfg, args.name),
        "pipeline": lambda: cmd_pipeline(cfg, args.name, fresh=args.fresh),
    }
    dispatch[args.command]()


if __name__ == "__main__":
    main()
