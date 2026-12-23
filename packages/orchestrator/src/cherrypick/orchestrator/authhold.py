"""Auth holds: a job or daemon whose broker login was refused (`invalid_grant`), held until repaired.

A refused login does not heal by retrying: a process left to retry holds the dead token and its
restarts pile up copies. A process that meets one exits `EXIT_AUTH_DEAD`; the supervisor (for a
job) or the watchdog (for a streamer, which nobody holds the exit code of) calls `place`.

The hold is an ordinary `holds.json` entry with `reason: "auth"` and the `login`, so everything
that already respects a hold leaves it down. It sends one CRITICAL notice per login, not per job:
one revoked token takes down every process on that login at once. `run.py restart <name>` releases
an auth hold (a `stop` hold still needs `start`), and a login still dead is held and announced
again on its next exit.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from . import holds as _holds

REASON = "auth"


def login_of(argv: Iterable[str]) -> str:
    """The broker login a job's command names (`--login NAME`), `main` when it names none."""
    args = list(argv)
    for i, a in enumerate(args):
        if a == "--login" and i + 1 < len(args):
            return args[i + 1]
        if a.startswith("--login="):
            return a.split("=", 1)[1]
    return "main"


def login_of_streamer(label: str) -> str:
    """`streamer` streams for `main`; `streamer.<name>` for login `<name>`."""
    return label.split(".", 1)[1] if "." in label else "main"


def is_auth_hold(h: dict[str, Any] | None) -> bool:
    return bool(h) and h.get("reason") == REASON


def held_for(login: str) -> list[str]:
    """Names auth-held for `login`, sorted."""
    return sorted(n for n, h in _holds.all_holds().items() if is_auth_hold(h) and h.get("login") == login)


def repair_command(login: str) -> str:
    return f"python -m cherrypick.core.auth setup --login {login}"


def _notify(level: str, key: str, title: str, msg: str) -> None:
    """Best effort, like the supervisor's network warning: a failed push must not stop the hold."""
    try:
        from cherrypick.notify.notifier import Notifier
        from cherrypick.orchestrator import config as cfgmod

        Notifier((cfgmod.load_config() or {}).get("notify")).notify(level, key, title, msg)
    except Exception:  # noqa: BLE001
        pass


def place(name: str, login: str, error: str | None, *, by: str) -> bool:
    """Hold `name` for a refused `login`. True when the hold is new. Notifies once per login."""
    if _holds.is_held(name):
        return False
    first = not held_for(login)
    _holds.hold(name, by=by, reason=REASON, login=login, error=(error or "")[:300])
    if first:
        _notify(
            "CRITICAL",
            f"auth.{login}",
            f"Broker login '{login}' refused",
            f"The broker refused login '{login}' (invalid_grant), so {name} is held and will not "
            f"restart. Re-enter it with `{repair_command(login)}`, then `cherrypick restart {name}`.",
        )
    return True
