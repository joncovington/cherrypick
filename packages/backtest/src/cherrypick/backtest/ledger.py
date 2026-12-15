"""The suite's one trial ledger (#1772), built dormant: written beside the stores that count today, read by
nothing until the flip.

A **trial** is one trade, by the hash of what decides it, on one window: a trade tried on another window
is another look at the data and another trial, and the same trade on the same window adds nothing.
Every tool that tries a trade writes it here as well as to its own store: the runner's design and
whole-history runs, a library plan, an idea search's menu, a settings grid and a variant batch. The
family is the whole suite: one count, whichever tool made the trial.

It holds a hash, a window, the tool, a name and a time, and no figure, so it sits outside `results/`
(`ledger/trials.db` in the data home) and a purge leaves it. Nothing reads it yet: `count` is the one
reader, kept for the flip and the tests. Every count a result shows still comes from the old stores
(`results.trial_count`, `library.count`), and `READ_FROM` is the date the readers move here.

A tool with an old store of its own (the runner, the library) writes here after it, best-effort: that
store can seed this one, so a failed write here fails nothing. The batches (idea search, settings grid,
variant batch) have no old store and write here before their replay, so a failed write stops them early
and a result on disk is always counted.

The key is `(trade_sha, first, last)`, the library's own, so seeding it from the library's ledger lands
on the same rows. The runner's trials carry no window of their own (a spec's design and whole-history
runs are one trial there): they are written here with the window the run read, so a spec run on both
is two trials here.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Mapping
from contextlib import closing
from pathlib import Path
from typing import Any

from cherrypick.core import automationkey, db, jsonio

from . import ideasearch, paths

#: The day the suite's trial counts are read from this ledger instead of the stores that count today.
#: None until the flip names one (#1772); a dated code constant, never a config key.
READ_FROM: str | None = None

DDL = (
    "CREATE TABLE IF NOT EXISTS trials (trade_sha TEXT NOT NULL, first TEXT NOT NULL, last TEXT NOT NULL, "
    "tool TEXT NOT NULL, name TEXT NOT NULL, point TEXT NOT NULL, counted_at REAL NOT NULL, "
    "PRIMARY KEY (trade_sha, first, last))"
)


def ledger_path() -> Path:
    return paths.data_dir() / "ledger" / "trials.db"


def _open():
    path = ledger_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = db.connect(path, row_factory=None)
    conn.execute(DDL)
    return closing(conn)


def record(tool: str, name: str, points: Mapping[str, str], first: str, last: str) -> int:
    """Count each point's trade once on the window `first..last`: the rows added. `points` maps a point's
    id to its trade's hash; `tool` and `name` say what counted it."""
    with _open() as conn, conn:
        return conn.executemany(
            "INSERT OR IGNORE INTO trials (trade_sha, first, last, tool, name, point, counted_at) "
            "VALUES (?,?,?,?,?,?,?)",
            [(sha, first, last, tool, name, point, time.time()) for point, sha in points.items()],
        ).rowcount


def count() -> int:
    """Every distinct trade-on-a-window the suite has tried."""
    if not ledger_path().exists():
        return 0
    with _open() as conn:
        return conn.execute("SELECT COUNT(*) FROM trials").fetchone()[0]


def idea_points(base: Mapping[str, Any] | None, run: str, trades, feats, split: str) -> dict[str, str]:
    """An idea search's trials: the run's own trade with one idea's skips, each named by the run's trade
    hash (its automation's, or its own name where the run holds none), the idea's id in the menu and the
    split, which decides the design sessions the menu is read on."""
    base_sha = automationkey.spec_sha(base) if isinstance(base, Mapping) else jsonio.canonical_sha256(run)
    return {
        idea: jsonio.canonical_sha256({"base": base_sha, "idea": idea, "split": split})
        for idea in ideasearch.menu_ids(trades, feats, split)
    }


def arm_points(arms: Mapping[str, Mapping[str, Any]]) -> dict[str, str]:
    """A grid's or a variant batch's trials: each point's arm, by the hash of the trade it describes."""
    return {point: automationkey.spec_sha(arm) for point, arm in arms.items()}


def try_record(tool: str, name: str, points: Mapping[str, str], first: str, last: str) -> int:
    """`record`, for a tool whose own store counts and can seed this one (the runner's run rows and the
    library's ledger keep their windows): a failed write is left for the flip's seeding and does not
    fail the run or the plan."""
    try:
        return record(tool, name, points, first, last)
    except (sqlite3.Error, OSError):
        return 0
