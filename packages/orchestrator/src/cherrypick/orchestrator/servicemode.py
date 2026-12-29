"""Which optional service this machine can run the supervisor as (`run.py service`, `service.enabled`).

Windows has `winservice` (WinSW), Linux `systemdservice` (a systemd user service). Both answer the same
calls: `query`, `start`, `prepare`, `status` and `uninstall`. macOS has neither and stays
on its crontab entry. Everything that asks "is this machine in service mode" goes through here, so the
two-minute check never starts a rival beside a service it does not know about.
"""

from __future__ import annotations

import os
import sys
from types import ModuleType
from typing import Any

from . import systemdservice, winservice


def backend() -> ModuleType | None:
    if os.name == "nt":
        return winservice
    return systemdservice if sys.platform.startswith("linux") else None


def settings(cfg: dict[str, Any] | None) -> dict[str, Any]:
    return winservice.settings(cfg or {})


def query(service_id: str) -> dict[str, Any]:
    b = backend()
    return b.query(service_id) if b else {"installed": False, "state": None}


def installed(cfg: dict[str, Any] | None) -> dict[str, Any] | None:
    """The service's settings when service mode is on AND the service is installed, else None: the
    default, where the two-minute check starts the supervisor itself."""
    s = settings(cfg)
    if not s["enabled"] or backend() is None:
        return None
    return s if query(s["id"]).get("installed") else None
