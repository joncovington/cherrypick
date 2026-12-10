"""The plumbing every study script carried its own copy of (#2000), for new and rebuilt studies.

Each piece is copied from a recorded script and pinned to it by `tests/test_study_common.py`. No
finished script imports this module: the stamp hashes every module a script imports directly, so an
edit here would mark each importer's recorded result stale. `orchestrator/tests/
test_study_common_importers.py` holds the finished scripts to that; a rebuild that moves one here
names it there.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import date
from pathlib import Path

from cherrypick.core import treasury

from cherrypick.backtest import paths, settings

#: The licence note a result carries (the wording 41 recorded scripts use).
LICENCE = "derived from licensed vendor data: never commit or publish"


def out_dir(item: int) -> Path:
    """The item's results folder, made if missing (item 122's)."""
    d = paths.results_dir() / "research" / f"item{item}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def rate_reader(stale_days: int) -> Callable[[str], float]:
    """The Treasury 3-month yield before a session, as a fraction, read once per session (item 92's).
    A yield more than `stale_days` before the session, or none, stops the run."""
    seen: dict[str, float] = {}

    def rate(session: str) -> float:
        if session not in seen:
            got = treasury.yield_before(session, "3m")
            if got is None or (date.fromisoformat(session) - got[0]).days > stale_days:
                raise SystemExit(f"no Treasury 3-month yield within {stale_days} days before {session}")
            seen[session] = got[1] / 100.0
        return seen[session]

    return rate


def chain_store() -> sqlite3.Connection:
    """The end-of-day chain store, opened read-only (item 127's)."""
    db = paths.vendor_dir(settings.load()) / "eod_chains.db"
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True)


def two_sided(q: dict | None) -> bool:
    """Quoted on both sides, a zero bid allowed (item 122's: a far long put can bid nothing). The
    positive-bid form is `core.legbars.two_sided`."""
    return bool(
        q and q["bid"] is not None and q["ask"] is not None and q["ask"] >= q["bid"] >= 0 and q["ask"] > 0
    )
