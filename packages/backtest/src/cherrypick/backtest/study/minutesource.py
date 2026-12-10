"""Where a minute-store study's data comes from (#2000), items 122-124's plumbing: the full sessions
of a declared window, read from one minute store. Nothing is planned or fetched.

- `MINUTE_KEYS`: what a script's `MINUTE` declares (the store's file, the window, the smoke's
  sessions); `source(MINUTE)` refuses one with a key missing or unfilled.
- `sessions_in`: the window's regular full sessions, holidays and early closes left out (item 122's
  copy, pinned by test). A smoke reads the first `smoke_sessions` of them.
- `minute_store`: the store under the vendor folder, opened read-only, refused while the vendor's
  licence allows no new work.
- `MinuteInputs`: the sessions to read, whether this is a smoke (`smoke`), and a hash of what the
  study read of them (`saw`), which the result carries as `inputs`.

Stamped: a study that imports this module rests on what it imports (`studyversion.FOLLOWED`).
"""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core import calendar as cal

from cherrypick.backtest import licensing, paths, settings

MINUTE_KEYS = frozenset({"store", "from", "through", "smoke_sessions"})


def sessions_in(start: str, through: str) -> list[str]:
    """Every regular full session from `start` through `through`: holidays and early closes left out
    (item 122's)."""
    d, end, out = date.fromisoformat(start), date.fromisoformat(through), []
    while d <= end:
        if cal.is_trading_day(d) and not cal.is_early_close(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


class MinuteInputs:
    """The sessions a minute-store study reads, and a hash of what it read of them (items 122-124's
    fingerprint): `saw` each session's values, in order, as the run reads them."""

    def __init__(self, store: str, sessions: list[str], *, smoke: bool = False):
        self.store, self.sessions, self.smoke = store, list(sessions), smoke
        self._digest = hashlib.sha256()

    def saw(self, text: str) -> None:
        self._digest.update(text.encode())

    def fingerprint(self, conn=None) -> dict:
        return {"stores": [self.store], "sessions": len(self.sessions), "sha256": self._digest.hexdigest()}


def minute_store(store: str) -> sqlite3.Connection:
    """A minute store under the vendor folder, opened read-only; refused while the vendor's licence
    allows no new work (items 122-124's)."""
    s = settings.load()
    if not licensing.status(s)["active"]:
        raise SystemExit(f"the vendor's licence does not allow new work: {store} is its store")
    return sqlite3.connect(f"file:{paths.vendor_dir(s) / store}?mode=ro", uri=True)


class MinuteSource:
    """A minute-store study's source: its declared window, read from its store."""

    plan = None  # nothing to plan or fetch

    def __init__(self, minute: dict):
        if set(minute) != MINUTE_KEYS:
            raise ValueError(f"MINUTE holds exactly {', '.join(sorted(MINUTE_KEYS))}")
        if unfilled := sorted(k for k, v in minute.items() if v is None):
            raise ValueError(f"MINUTE is not filled: {', '.join(unfilled)}")
        self.minute = dict(minute)

    def open(self, results: Path, smoke: bool) -> tuple[MinuteInputs, sqlite3.Connection]:
        days = sessions_in(self.minute["from"], self.minute["through"])
        sessions = days[: self.minute["smoke_sessions"]] if smoke else days
        inputs = MinuteInputs(self.minute["store"], sessions, smoke=smoke)
        return inputs, minute_store(self.minute["store"])


def source(minute: dict) -> MinuteSource:
    return MinuteSource(minute)
