"""`state/data-gaps.json`: data that can no longer be fetched, recorded once.

A job or pipeline step that exits `EXIT_LOST` says the time its data could be read in is over. Nothing
can be done about it, so it is not a failure and is never retried; it is a hole in the record that a
reader of that day should know about. One row per job, part and day, kept for good: `run.py status` shows
the recent ones.

Two processes write it, the supervisor for its jobs and a pipeline for its steps, so the
read-and-rewrite is done under a lock file.
"""

from __future__ import annotations

import json
import time
from datetime import date, timedelta
from typing import Any

from cherrypick.core import exitcodes, looplock

from . import config as cfgmod

LOCK_TRIES = 20
LOCK_PAUSE_SECONDS = 0.1
SHOWN_DAYS = 14


def path():
    return cfgmod.state_file("data-gaps.json")


def load() -> list[dict[str, Any]]:
    try:
        doc = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = doc.get("gaps") if isinstance(doc, dict) else None
    return [r for r in rows or [] if isinstance(r, dict)]


def _lost_parts(outcome: dict[str, Any] | None, day: str) -> dict[str, tuple[str | None, str]]:
    """The parts an outcome line says are lost, each with what it said and the day it is for: the part's
    own, or the run's `day`. {"": ...} stands for the whole job when the line names none."""
    parts = (outcome or {}).get("parts")
    lost = {
        str(name): (p.get("said"), _iso_day(p.get("day")) or day)
        for name, p in (parts.items() if isinstance(parts, dict) else ())
        if isinstance(p, dict) and p.get("code") == exitcodes.EXIT_LOST
    }
    return lost or {"": (None, day)}


def names_lost(outcome: dict[str, Any] | None) -> bool:
    """Whether an outcome line names a lost part, whatever code the whole run settled on: a reading can be
    gone for good beside a source that is only down."""
    parts = (outcome or {}).get("parts")
    return isinstance(parts, dict) and any(
        isinstance(p, dict) and p.get("code") == exitcodes.EXIT_LOST for p in parts.values()
    )


def _iso_day(text: Any) -> str | None:
    try:
        return date.fromisoformat(text).isoformat()
    except (TypeError, ValueError):
        return None


def _release(lock) -> None:
    """Delete our lock file, trying again while Windows refuses: another writer has it open for the moment
    it reads who holds it. `looplock.release` gives up at once, and the lock would then look held for as
    long as the supervisor lives."""
    for _ in range(LOCK_TRIES):
        try:
            lock.unlink()
            return
        except FileNotFoundError:
            return
        except OSError:
            time.sleep(LOCK_PAUSE_SECONDS / 10)


def record(job_id: str, day: str, outcome: dict[str, Any] | None = None) -> int:
    """Add a row for each part of `job_id` that a run on `day` (YYYY-MM-DD) found lost and that has none
    yet; how many were added. A part that names its own day is filed under it: a morning run finds
    yesterday's reading gone. A lock nobody gives up in two seconds is written past: a gap left out is
    worse than the small chance of two writers meeting."""
    from cherrypick.core.jsonio import write_json_atomic
    from cherrypick.core.redact import redact_accounts

    lock = path().with_suffix(".lock")
    held = False
    for _ in range(LOCK_TRIES):
        try:
            held = looplock.acquire(lock)
        except OSError:  # Windows, while the last holder's file is still being deleted
            held = False
        if held:
            break
        time.sleep(LOCK_PAUSE_SECONDS)
    try:
        rows = load()
        known = {(r.get("job"), r.get("part") or "", r.get("day")) for r in rows}
        new = [
            {
                "job": job_id,
                "part": part or None,
                "day": lost_day,
                "said": redact_accounts(str(said))[:300] if said else None,
            }
            for part, (said, lost_day) in _lost_parts(outcome, day).items()
            if (job_id, part, lost_day) not in known
        ]
        if new:
            write_json_atomic(path(), {"gaps": [*rows, *new]})
        return len(new)
    finally:
        if held:
            _release(lock)


def recent(today: date, days: int = SHOWN_DAYS) -> list[dict[str, Any]]:
    since = (today - timedelta(days=days)).isoformat()
    return [r for r in load() if str(r.get("day") or "") >= since]
