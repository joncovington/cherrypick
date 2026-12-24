"""Broker-login operations: the pre-open login check and `auth-rotate`.

Both run `python -m cherrypick.core.auth` as a child, so no secret crosses into this process: the
child reads or takes the values, makes one forced token refresh, and prints only a class
(`ok`, `auth_dead`, `outage`, `other`, `missing`) and the broker's trimmed error.

The pre-open check (`cherrypick preopen-check`, a daily supervisor job before the open) tries every
configured login and reports each under `auth.<login>`, the key an auth hold's notice uses, so a
refused login is one conversation however it was found.

`auth-rotate` takes a login's new values (hidden input, in the child), proves them with a refresh
before anything is saved, then restarts what runs on that login: each enabled resident job whose
command names it (`main` = no `--login`) and that login's streamer. Interval and daily jobs get no
restart (owner's call, 2026-12-23): a `<module>-live` tick is a new process that reads the new token
on its next run, and a restart would force a tick. A resident that runs only beside an armed live
loop (an arm record's companion, MEIC's order-alert daemon) is named and left alone too: it starts
live ticks as its children, and a restart ends its whole tree. A job held on purpose stays held; an auth hold
for the login is released by the restart.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Iterable
from typing import Any

from . import authhold, jobspec, supervisor, timeutil
from . import config as cfgmod
from . import holds as _holds
from .util import CREATE_NO_WINDOW, first_json

CHECK_TIMEOUT_S = 60

Child = Callable[[str], dict[str, Any]]


def _core_auth(*args: str) -> list[str]:
    return [cfgmod.python_exe(), "-m", "cherrypick.core.auth", *args]


def _check_child(login: str) -> dict[str, Any]:
    """Run the core `check` for one login; `{}` when it answers nothing readable."""
    try:
        r = subprocess.run(
            _core_auth("check", "--login", login),
            capture_output=True,
            text=True,
            timeout=CHECK_TIMEOUT_S,
            creationflags=CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "class": "other", "error": f"check did not run: {exc}"[:300]}
    return first_json(r.stdout) or {}


# --------------------------------------------------------------------------- pre-open check
def _finding(login: str, ans: dict[str, Any]):
    from . import watchdog as wd

    key = f"auth.{login}"
    klass = ans.get("class")
    err = (ans.get("error") or "")[:200]
    if klass in ("ok", "missing"):
        detail = "refreshed a token" if klass == "ok" else "no stored values (not used here)"
        return wd.Finding(key, wd.OK, f"Broker login '{login}'", detail)
    if klass == "auth_dead":
        return wd.Finding(
            key,
            wd.CRITICAL,
            f"Broker login '{login}' refused",
            f"The pre-open check could not refresh a token for login '{login}': the broker refused "
            f"it (invalid_grant). Every job on that login will be held when it next starts. Re-enter "
            f"it with `{authhold.repair_command(login)}` or `cherrypick auth-rotate --login {login}`.",
        )
    what = "the broker answered with an error page (an outage)" if klass == "outage" else err or "no answer"
    return wd.Finding(
        key,
        wd.WARN,
        f"Broker login '{login}' not verified",
        f"The pre-open check could not verify login '{login}': {what}. It will be tried again by "
        "every job that starts on it.",
    )


def run_login_check(cfg: dict[str, Any] | None = None, *, child: Child | None = None) -> dict[str, Any]:
    """One forced refresh per configured login, before the open. Failing logins are named in the
    result and sent as notices through the watchdog's dedup path. Writes no heartbeat."""
    from cherrypick.notify import Notifier

    from . import watchdog as wd

    cfg = cfgmod.load_config() if cfg is None else cfg
    child = child or _check_child
    logins = [entry["name"] for entry in cfgmod.broker_logins(cfg)]
    answers = {login: child(login) for login in logins}
    findings = [_finding(login, ans) for login, ans in answers.items()]
    wd._process_notifications(
        findings,
        Notifier(cfg.get("notify")),
        (cfg.get("watchdog", {}) or {}).get("renotify_minutes", 60),
    )
    failing = [f.key.split(".", 1)[1] for f in findings if f.status != wd.OK]
    return {
        "ok": not failing,
        "failing": failing,
        "logins": {login: ans.get("class") or "other" for login, ans in answers.items()},
    }


# --------------------------------------------------------------------------- rotation
def targets(login: str, jobs: Iterable[Any], streamers: Iterable[str]) -> list[tuple[str, str]]:
    """(`job`|`daemon`, name) to restart after `login` rotates: enabled residents naming it, then
    its streamer. Never an interval or daily job."""
    out = [
        ("job", j.id)
        for j in jobs
        if j.kind == jobspec.KIND_RESIDENT and j.enabled and authhold.login_of(j.argv) == login
    ]
    out += [("daemon", s) for s in streamers if authhold.login_of_streamer(s) == login]
    return out


def _derive(cfg: dict[str, Any], arm_records: dict[str, Any] | None) -> list[Any]:
    jobs, _ = jobspec.derive_jobs(
        cfg,
        pythonw=cfgmod.pythonw_exe(),
        launcher=str(cfgmod.ROOT / "run.py"),
        now=timeutil.now_et(cfg.get("timezone", "America/New_York")),
        arm_records=arm_records,
    )
    return jobs


def rotate(
    cfg: dict[str, Any],
    login: str,
    *,
    child: Child | None = None,
    jobs: Iterable[Any] | None = None,
    streamers: Iterable[str] | None = None,
    restart_job: Callable[[str], dict[str, Any]],
    restart_daemon: Callable[[str], dict[str, Any]],
) -> dict[str, Any]:
    """Prove and save `login`'s new values in the child, then restart its targets. Nothing restarts
    unless the child saved a verified pair."""
    if child is None:
        from .connect import rotate_login as child  # the interactive prompts live there
    ans = child(login)
    if not (ans.get("ok") and ans.get("saved")):
        return {"ok": False, "login": login, "child": ans, "targets": []}
    companions: list[str] = []
    if jobs is None:
        jobs = _derive(cfg, None)
        known = {j.id for j in jobs}
        armed = _derive(cfg, supervisor.read_arm_records(cfg))
        companions = [n for _, n in targets(login, (j for j in armed if j.id not in known), ())]
    if streamers is None:
        streamers = list(cfgmod.streamer_specs(cfg))
    done: list[dict[str, Any]] = []
    for kind, name in targets(login, jobs, streamers):
        held = _holds.is_held(name)
        if held and not authhold.is_auth_hold(held):
            done.append({"name": name, "held": _holds.describe(name, held)})
            continue
        rec = restart_job(name) if kind == "job" else restart_daemon(name)
        done.append({"name": name, **{k: rec.get(k) for k in ("ok", "old_pid", "new_pid", "state", "error")}})
    done += [
        {
            "name": name,
            "not_restarted": "beside an armed live loop, and a restart could end a live tick it started; "
            f"it holds the old token until `cherrypick restart {name}`",
        }
        for name in companions
    ]
    return {
        "ok": all(t.get("ok", True) for t in done),
        "login": login,
        "child": ans,
        "targets": done,
    }
