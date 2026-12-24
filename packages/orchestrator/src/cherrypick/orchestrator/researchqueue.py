"""The research queue: long research tasks run by the supervisor from rows in a table, in two lanes:
fetches one at a time, scripts `research_queue.local_slots` at a time.

A study's fetch can take nine hours and wants the vendor account's one session; run by hand from a
terminal or an assistant's session, it dies with that session and collides with the nightly
`backtest-fetch`. Here a task is a ROW (`state/research_queue.db`), added with `run.py queue-add`, and
the supervisor's queue jobs (one per lane, below) take the oldest ready row every minute and runs it, then the
next ready row straight away (`run_ready`), so a chain of rows has no gap between them.

**Two lanes** (2026-11-18, the user's ask). A row's lane is its kind's: `vendor` for a kind that needs
the vendor's one session (every fetch), `local` for one that needs nothing (a script). Each lane runs
one row at a time, its own job (`research-queue-vendor` with `--lane vendor`, `research-queue-local` with
`--lane local`), so a study replaying for a day no longer holds up a fetch, and a fetch of weeks no
longer holds up a study. Within a lane every rule below holds as it did; a chain's `after` order
holds across lanes. A run given no lane checks and takes every row, the one-lane queue it was.

**Local slots.** The local lane runs `research_queue.local_slots`
rows at once (2), one job per slot (`research-queue-local`, `research-queue-local-2`), so a day-long
study no longer holds up a Builder run or a smoke. The pick and the row's start are one
`BEGIN IMMEDIATE` transaction, so two jobs never start one row, and a row waits while another that
declares the same `output` runs (`output_wait`). The backtest runner never takes over a run whose
owner is alive, so two studies of one spec each replay their own.

**Priority** (2026-11-03, the user's ask): a row's `priority` (a whole number, default 0) orders the
queue: the ready row with the highest priority runs first, the oldest among equals. Set it on the way
in (`queue-add --priority`) or later on a queued row (`queue-priority`). It never preempts the row
that is running, and it never releases a row from its `after`, `not_before`, the session lock or the
blackout: a raised row whose prerequisite waits still waits, so raise the chain, not just its end.

**A study whose inputs are in runs first** (2026-11-03, the user's rule, `run_order`): a ready row of
a kind that needs no vendor session (`script`) and waits `after` a prerequisite -- so that
prerequisite is done -- runs before any other ready row, whatever its priority. Priority, then age,
orders within each group. A script with no `after` is not one: nothing says its inputs were fetched.

**What a row may run is an allow-list, never a command line** (`KINDS`). The supervisor is a Windows
service with the broker credentials in reach, so a row that could name any command would be
unreviewed code run by it. A kind builds its own argv from the row's arguments:
- `fetch-chains` / `fetch-chain-paths` / `fetch-intraday-chains` / `fetch-addon-weeklies` /
  `fetch-flow` / `fetch-oi` / `fetch-stock-minutes`: the backtest package's resumable ThetaData
  fetches, given a request or plan file (the stock minute fetch: a list of symbols and a date span).
  Each is bounded by `--stop-by`, and a fetch that stops is queued again to resume.
  `fetch-sessions` is the 0DTE store's own `fetch` over a date span, into a declared store variant
  (`store_tag`, e.g. items 42 and 44's wide store), of SPX or another declared `dataset` (QQQ, NDX
  for item 68); the nightly job stays the plain SPX store's writer.
- `script`: a Python file checked into one of `SCRIPT_DIRS` (git must know it), with string
  arguments, no shell. Studies on the backtest engine live in `packages/backtest/scripts/`
  (2026-11-08), everything else in `scripts/`. It may not need the ThetaData session: it cannot be stopped
  mid-run.

**When a task may start** (`ready`):
- one task at a time per slot (the vendor lane has one, the local lane `local_slots`); a `running`
  row whose process is gone (a reboot, a killed supervisor) is put back to `queued`, and a fetch
  resumes where it stopped, as does a script's backtest run (backtest `runner.run` keeps each
  finished session, 2026-10-28);
- a ThetaData task waits while anything holds the session lock (`state/thetadata-session.lock`, the
  backtest package's), and never starts inside `BLACKOUT` ET on a trading day, the nightly
  `backtest-fetch`'s window; its `--stop-by` is the next blackout start, or the row's own stop-by if
  sooner;
- `not_before` holds a row back until then;
- `after` makes a row wait for the newest row of another name to finish `done`. One whose
  prerequisite failed, stopped or was cancelled is HELD, as is one whose `after` chain loops back on
  itself (a cycle, which would otherwise wait forever). The runner says nothing of a hold or a
  failure: both are on the watchdog's `research.queue` finding (`attention`) until dealt with.
  Re-queuing the prerequisite releases it: the new row is the newest by that name.

**A failure's standing** is read from the rows, never stored (`failure_state`): a failed or stopped
row is resolved once a later row of its name finished, retrying while one is live, dismissed when
it, or the newest failure of its name, was set aside with a reason (`dismiss`, the one part that is
stored), and otherwise open. A failure that asks for the owner's decision (`result.decision`, a
reproduce run whose verdict changed) is not queued again until it is set aside. `retry` queues
the same job again through `add`.

**Names** (2026-10-24): a row is `study/step`, both lowercase slugs checked on the way in. The study
is its category (`item17`, `flow-tags`); the step is what it does there (`plan`, `fetch-chains`,
`study`), defaulting to the kind. There is one live row per name, so the same fetch is never queued
twice, and never a free-text label.

**Outcomes** (`status`): `done`, `failed` (a non-zero exit), `stopped` (its own stop-by passed), or
back to `queued` (a fetch stopped by a blackout, to resume after it; one that found its store
locked, once: `lock_retry`; or one that fetched nothing, once: `repeat_pass`). A finished row's `result`
points to what it produced (`result_of`): a fetch's counts and the request or plan file it worked
through; a script's declared `output`, which must exist (exit 0 without it is `failed`); always its
log, `logs/research-queue/<id>.log`. Each finish is one notification; a failure's note keeps the last
line the task wrote, which the watchdog's `research.queue` finding says.

**A row that did nothing is not done** (`postcheck`, 2026-11-14). Exit 0 is not enough:
- a session fetch that reports another symbol than its row's `dataset` failed (item 68's fetches
  ran SPX for QQQ and NDX rows and exited 0);
- a fetch that had requests to work through and fetched none of them failed (all empty or refused);
  one with nothing left to do (a resume over a complete store) is done;
- a fetch done with at least `THIN_SHARE` of its requests empty or refused is done, with the share in
  its note and a warning in place of the plain notice;
- a script that printed a report with a `refused` key failed, whatever its exit code;
- a script whose declared output is a study kit verdict block (`rule` and `arms`) with an arm judged
  on no trades failed (`zero_trade_arms`), except on a smoke (`"smoke": true`) an arm it names in
  `warmup_arms` with why (a gate that reads more history than the sample holds): that one is done,
  with the excused arms in its note and a warning.

**The job runs only the code it started on** (`watch_code`, 2026-11-14). `run_ready` keeps picking
rows for as long as any is ready, so a merge mid-chain never reached it (#825's priority, #967's
`dataset`). Before each row it compares the source of the modules it had loaded with what is on disk
now, and on a change it stops and leaves the rest of the chain to the next interval's fresh process.

**A finished study records its own verdict** (`record_verdict`). When an `itemNN` study's `study*` row
finishes with the study kit's verdict block (and, where the register row names its result, wrote that
file), the verdict goes into the study's row of the register on this machine, with its drafted Result
paragraph, through `verdictstore`, and the finish notice says so; a study already recorded, or a result
without the kit's block, is named and left alone. It never fails the row.

Deterministic, no AI. This module reads and writes its own table and log files and, through
`verdictstore`, the register on this machine; it drives the fetches and scripts by subprocess -- it
imports no other package.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import subprocess
import sys
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from cherrypick.core import home as _home
from cherrypick.core import procs as _procs
from cherrypick.core import progress as _progress
from cherrypick.core.clock import ET

from . import vendorlicence
from .util import CREATE_NO_WINDOW, NEW_SESSION, pid_alive

DB_NAME = "research_queue.db"
# The nightly backtest-fetch (18:45 ET, trading days) and its run: no ThetaData task starts inside it.
BLACKOUT = ("18:30", "20:30")
THETADATA = "thetadata"
SESSION_LOCK = "thetadata-session.lock"  # the backtest package's (vendor/thetadata.py SESSION_LOCK)
STATUSES = ("queued", "running", "done", "failed", "stopped", "cancelled")

# A row's name is `study/step`, both slugs: the study is its category (item17, flow-tags), the step
# what it does there (plan, fetch-chains, study). One live row per name; a free-text label never.
SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
LIVE = ("queued", "running")
#: A prerequisite in one of these states never releases the rows behind it.
DEAD = ("failed", "stopped", "cancelled")
#: Studies whose finished rows are logged, never announced: the full set's nightly refresh
#: (`fullsetrefresh`, the user's call of 2026-12-05). A failed or held one is still on the watchdog's
#: `research.queue` list.
QUIET_STUDIES = frozenset({"fullset-refresh"})

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    study TEXT NOT NULL,
    step TEXT NOT NULL,
    kind TEXT NOT NULL,
    args TEXT NOT NULL,
    output TEXT,
    result TEXT,
    needs TEXT NOT NULL DEFAULT '',
    not_before TEXT,
    stop_by TEXT,
    after TEXT,
    priority INTEGER NOT NULL DEFAULT 0,
    lock_retries INTEGER NOT NULL DEFAULT 0,
    repeat_passes INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'queued',
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    runs INTEGER NOT NULL DEFAULT 0,
    pid INTEGER,
    exit_code INTEGER,
    note TEXT
);
"""


# ------------------------------------------------------------------------------------------------
# Kinds: the allow-list.


#: Where a `script` row's file may sit, repo-relative. The study chain (`hypotheses.CHAIN_PATHS`)
#: reads the same list.
SCRIPT_DIRS = ("scripts/", "packages/backtest/scripts/")


class Refused(ValueError):
    """A row the allow-list will not run, with why."""


def repo_root() -> Path:
    """The monorepo checkout this module runs from: the first parent holding `scripts/` and `packages/`."""
    for p in Path(__file__).resolve().parents:
        if (p / "scripts").is_dir() and (p / "packages").is_dir():
            return p
    raise Refused("no repo checkout found above the orchestrator package")


def _file_arg(args: dict, key: str) -> str:
    v = args.get(key)
    if not isinstance(v, str) or not v:
        raise Refused(f"needs {key!r}, a file path")
    p = Path(v).expanduser()
    if not p.is_file():
        raise Refused(f"{key} {v!r} is not a file")
    return str(p)


def _workers(args: dict, default: int, most: int = 4) -> str:
    n = args.get("workers", default)
    if not isinstance(n, int) or not 1 <= n <= most:
        raise Refused(f"workers must be 1-{most}")
    return str(n)


def _tracked_script(args: dict, root: Path, tracked: Callable[[Path, Path], bool]) -> list[str]:
    rel = args.get("path")
    if not isinstance(rel, str) or not rel.endswith(".py"):
        raise Refused(f"a script needs 'path', a .py file under {' or '.join(SCRIPT_DIRS)}")
    p = (root / rel).resolve()
    if not any((root / d).resolve() in p.parents for d in SCRIPT_DIRS) or not p.is_file():
        raise Refused(f"{rel!r} is not a file under {' or '.join(SCRIPT_DIRS)}")
    if not tracked(root, p):
        raise Refused(f"{rel!r} is not checked into the repo: commit it first")
    extra = args.get("args", [])
    if not isinstance(extra, list) or not all(isinstance(a, str) for a in extra):
        raise Refused("a script's 'args' must be a list of strings")
    return [str(p), *extra]


def git_tracked(root: Path, path: Path) -> bool:
    """Whether git knows `path` in the checkout at `root` (committed or staged, not merely present)."""
    try:
        r = subprocess.run(
            ["git", "-C", str(root), "ls-files", "--error-unmatch", str(path)],
            capture_output=True,
            timeout=30,
            creationflags=CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


def backtest_stores() -> dict | None:
    """Where the backtest declares its vendor stores (`read stores`: {dir, files}), or None when it
    cannot say (not installed, or the read failed)."""
    try:
        r = subprocess.run(
            [sys.executable, "-m", "cherrypick.backtest", "read", "stores"],
            capture_output=True,
            text=True,
            timeout=60,
            creationflags=CREATE_NO_WINDOW,
        )
        out = json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    return out if isinstance(out, dict) and out.get("ok") else None


def check_store_output(output: str, stores: dict | None) -> None:
    """A declared output named like a declared vendor store must BE that store: the runner judges a
    finished row by whether its output exists, so a store's name in the wrong directory turns a
    complete fetch into a failure and holds every row after it (item 19, 2026-10-26: `vendor/` for
    `vendor/thetadata/`). Unchecked when the backtest cannot say where its stores live."""
    if stores is None:
        return
    p = Path(output).expanduser()
    if p.name not in stores.get("files", []):
        return
    where = Path(stores["dir"]) / p.name
    if p.resolve() != where.resolve():
        raise Refused(f"output {output!r} names the vendor store {p.name}, which lives at {where}")


# kind -> (what it needs, whether --stop-by bounds it)
KINDS: dict[str, tuple[tuple[str, ...], bool]] = {
    "fetch-chains": ((THETADATA,), True),
    # Each expiry's daily path (backtest `fetch-chain-paths`, 2026-10-28): the same store and session.
    "fetch-chain-paths": ((THETADATA,), True),
    # A single name's chain at intraday bars (backtest `fetch-intraday-chains`, item 31): the same session.
    "fetch-intraday-chains": ((THETADATA,), True),
    # SPXW weekly minute greeks over each position's life (backtest `fetch-addon-weeklies`, item 35).
    "fetch-addon-weeklies": ((THETADATA,), True),
    "fetch-flow": ((THETADATA,), True),
    # Open interest per contract per name-day (backtest `fetch-oi`, item 30): the same session.
    "fetch-oi": ((THETADATA,), True),
    # Stock quotes each minute and each session's close (backtest `fetch-stock-minutes`): the same session.
    "fetch-stock-minutes": ((THETADATA,), True),
    # 0DTE sessions over a span into a declared store variant (backtest `fetch --store-tag`, item 42).
    "fetch-sessions": ((THETADATA,), True),
    "script": ((), False),
}

#: Where each fetch kind writes, for a finished row's result.
FETCH_STORES = {
    "fetch-chains": "eod_chains.db",
    "fetch-chain-paths": "eod_chains.db",
    "fetch-intraday-chains": "intraday_chains.db",
    "fetch-addon-weeklies": "addon_weeklies.db",
    "fetch-flow": "flow store",
    "fetch-oi": "open_interest.db",
    "fetch-stock-minutes": "stock_minutes.db",
    "fetch-sessions": "0DTE store variant",
}

#: The fetches that take a `limit` (a sample of the requests, for a smoke row), and its bound.
LIMITED = ("fetch-chains", "fetch-chain-paths")
MAX_LIMIT = 100_000

#: The store variants `fetch-sessions` may write (backtest `store.TAGS`). Never the plain store: the
#: nightly `backtest-fetch` is its writer.
STORE_TAGS = ("wide", "full", "added")

#: The 0DTE datasets `fetch-sessions` may name (backtest `settings.DEFAULTS["datasets"]`); absent, SPX,
#: the fetch verb's own default. Spelt here, as `STORE_TAGS` is, so a typo never queues.
DATASETS = ("SPX", "QQQ", "NDX", "XSP", "SPY", "IWM", "GLD", "TLT")
#: On the `added` tag the dataset is an underlying added to the full set (backtest `fullsetadd`), any
#: root spelt as the set spells one (`fullset.SYMBOL`); the fetch refuses one never added.
ADDED_SYMBOL = re.compile(r"^[A-Z][A-Z.]{0,5}$")


def _day_arg(args: dict, key: str) -> str:
    v = args.get(key)
    try:
        date.fromisoformat(v)
    except (TypeError, ValueError):
        raise Refused(f"needs {key!r}, a date YYYY-MM-DD") from None
    return v


def _sessions_argv(args: dict, python: str) -> list[str]:
    tag = args.get("store_tag")
    if tag not in STORE_TAGS:
        raise Refused(f"fetch-sessions needs 'store_tag', one of {', '.join(STORE_TAGS)}")
    cadence = args.get("cadence", 60)
    if type(cadence) is not int or not 1 <= cadence <= 3600:
        raise Refused("fetch-sessions' 'cadence' is whole seconds, 1 to 3600")
    lo, hi = _day_arg(args, "from"), _day_arg(args, "to")
    if lo > hi:
        raise Refused("fetch-sessions' 'from' is after its 'to'")
    dataset = args.get("dataset", "SPX")
    if tag == "added":
        if not isinstance(dataset, str) or not ADDED_SYMBOL.match(dataset) or dataset in DATASETS:
            raise Refused("fetch-sessions on the 'added' tag names an added underlying, not one of the set's")
    elif dataset not in DATASETS:
        raise Refused(f"fetch-sessions' 'dataset' is one of {', '.join(DATASETS)}")
    # One request in flight a session against Standard's four concurrent (backtest fetch.fetch).
    argv = [python, "-m", "cherrypick.backtest", "fetch", "--store-tag", tag, "--cadence", str(cadence),
            "--from", lo, "--to", hi, "--workers", _workers(args, 1, most=4)]  # fmt: skip
    # A store fetched before its unlisted days were recorded gets them without pulling a session.
    listing_only = args.get("listing_only", False)
    if type(listing_only) is not bool:
        raise Refused("fetch-sessions' 'listing_only' is true or false")
    if listing_only:
        argv.append("--listing-only")
    # SPX is the verb's default: its rows keep the argv they always had.
    return argv if dataset == "SPX" else [*argv, "--dataset", dataset]


def _stock_minutes_argv(args: dict, python: str) -> list[str]:
    symbols = args.get("symbols")
    if (
        not isinstance(symbols, list)
        or not symbols
        or not all(isinstance(x, str) and ADDED_SYMBOL.match(x) for x in symbols)
    ):
        raise Refused("fetch-stock-minutes needs 'symbols', a list of stock symbols such as [\"TQQQ\"]")
    lo, hi = _day_arg(args, "from"), _day_arg(args, "to")
    if lo > hi:
        raise Refused("fetch-stock-minutes' 'from' is after its 'to'")
    # The stock tier serves two requests at a time (backtest settings, Value).
    return [python, "-m", "cherrypick.backtest", "fetch-stock-minutes", "--symbols", ",".join(symbols),
            "--from", lo, "--to", hi, "--workers", _workers(args, 2, most=2)]  # fmt: skip


def build_argv(
    kind: str,
    args: dict,
    python: str,
    stop_by: str | None = None,
    root: Path | None = None,
    tracked: Callable[[Path, Path], bool] | None = None,
) -> list[str]:
    """The task's command, built by its kind from its arguments; `Refused` for anything else."""
    if kind in ("fetch-chains", "fetch-chain-paths", "fetch-intraday-chains", "fetch-addon-weeklies"):
        argv = [python, "-m", "cherrypick.backtest", kind]
        argv += ["--requests", _file_arg(args, "requests"), "--workers", _workers(args, 3)]
        # A sample fetch for a smoke row (#1072): at most `limit` requests this run.
        if "limit" in args:
            if kind not in LIMITED:
                raise Refused(f"{kind} takes no 'limit'")
            n = args["limit"]
            if type(n) is not int or not 1 <= n <= MAX_LIMIT:
                raise Refused(f"'limit' is a whole number of requests, 1 to {MAX_LIMIT}")
            argv += ["--limit", str(n)]
    elif kind in ("fetch-flow", "fetch-oi"):
        argv = [python, "-m", "cherrypick.backtest", kind]
        argv += ["--plan", _file_arg(args, "plan"), "--workers", _workers(args, 3)]
    elif kind == "fetch-sessions":
        argv = _sessions_argv(args, python)
    elif kind == "fetch-stock-minutes":
        argv = _stock_minutes_argv(args, python)
    elif kind == "script":
        return [python, *_tracked_script(args, root or repo_root(), tracked or git_tracked)]
    else:
        raise Refused(f"unknown kind {kind!r}; allowed: {', '.join(KINDS)}")
    if stop_by:
        argv += ["--stop-by", stop_by]
    return argv


# ------------------------------------------------------------------------------------------------
# Pure: when a task may run.


def _hm(s: str) -> tuple[int, int]:
    h, m = s.split(":")
    return int(h), int(m)


def blackout(cfg: dict[str, Any] | None) -> tuple[str, str]:
    """The ThetaData blackout ("HH:MM", "HH:MM" ET) around `backtest.fetch_at`, by the queue's
    settings: 18:30-20:30 at the defaults."""
    from . import config as cfgmod

    at = cfgmod.backtest_settings(cfg or {})["fetch_at"]
    q = cfgmod.research_queue_settings(cfg or {})
    h, m = _hm(at)
    base = datetime(2000, 1, 1, h, m)

    def fmt(d: datetime) -> str:
        return d.strftime("%H:%M")

    return (
        fmt(base - timedelta(minutes=q["blackout_before_minutes"])),
        fmt(base + timedelta(minutes=q["blackout_after_minutes"])),
    )


def in_blackout(
    now: datetime, is_trading_day: Callable[[date], bool], window: tuple[str, str] = BLACKOUT
) -> bool:
    """Inside the nightly backtest-fetch window on a trading day (ET)."""
    t = now.astimezone(ET)
    lo, hi = (t.replace(hour=h, minute=m, second=0, microsecond=0) for h, m in map(_hm, window))
    return is_trading_day(t.date()) and lo <= t < hi


def next_blackout(
    now: datetime, is_trading_day: Callable[[date], bool], window: tuple[str, str] = BLACKOUT
) -> datetime:
    """The next blackout start (ET) at or after `now`."""
    t = now.astimezone(ET)
    h, m = _hm(window[0])
    for k in range(15):
        d = t.date() + timedelta(days=k)
        start = datetime(d.year, d.month, d.day, h, m, tzinfo=ET)
        if start >= t and is_trading_day(d):
            return start
    return t + timedelta(days=14)


def stop_by_for(
    row: dict, now: datetime, is_trading_day: Callable[[date], bool], window: tuple[str, str] = BLACKOUT
) -> str | None:
    """The `--stop-by` (ET, YYYY-MM-DDTHH:MM) a bounded task runs under: the next blackout for a
    ThetaData task, or the row's own stop-by if sooner; None for a task nothing bounds."""
    needs = set(filter(None, (row.get("needs") or "").split(",")))
    if not KINDS.get(row["kind"], ((), False))[1]:
        return None
    bounds = []
    if THETADATA in needs:
        bounds.append(next_blackout(now, is_trading_day, window))
    if row.get("stop_by"):
        bounds.append(datetime.fromisoformat(row["stop_by"]).replace(tzinfo=ET))
    return min(bounds).strftime("%Y-%m-%dT%H:%M") if bounds else None


HELD = "held:"


def after_reason(row: dict, after_status: str | None) -> str | None:
    """Why a row's `after` prerequisite keeps it back, or None. One whose prerequisite failed,
    stopped, was cancelled or does not exist is HELD, never run on what the prerequisite left behind
    -- a study run once on a partial store would spend its declared test -- and so is one in a cycle
    of `after` rows, which no finish could ever release. Re-queuing the prerequisite releases a held
    row by itself: the new row is the newest by that name, and its status is the one read."""
    after = row.get("after")
    if not after or after_status == "done":
        return None
    if after_status == "cycle":
        return f"{HELD} the --after chain from {after} comes back on itself (a cycle); cancel a row in it"
    if after_status in ("queued", "running"):
        return f"waits for {after} ({after_status})"
    return f"{HELD} {after} is {after_status or 'missing'}; re-queue it and this row runs once it is done"


def study_first(row: dict) -> bool:
    """A study row whose inputs are in: a kind that needs no vendor session, waiting `after` a
    prerequisite. Among READY rows only, where that prerequisite is already `done`."""
    needs = KINDS.get(row.get("kind"), ((), False))[0]
    return THETADATA not in needs and bool(row.get("after"))


LANES = ("vendor", "local")


def lane_of(row: dict) -> str:
    """`vendor` for a kind that needs the vendor's one session, `local` for anything else."""
    return "vendor" if THETADATA in KINDS.get(row.get("kind"), ((), False))[0] else "local"


def slots(cfg: dict[str, Any] | None, lane: str | None) -> int:
    """How many rows a run may have going at once: `research_queue.local_slots` in the local lane,
    one in the vendor lane (the vendor's one session) and one across both, the one-lane queue."""
    from . import config as cfgmod

    return cfgmod.research_queue_settings(cfg or {})["local_slots"] if lane == "local" else 1


def output_wait(row: dict, running: list[dict]) -> str | None:
    """Why a row may not start beside the running ones, or None: two rows that write one file never
    run at once, so the second waits for the first."""

    def where(p: str | None) -> str | None:
        return os.path.normcase(os.path.abspath(os.path.expanduser(p))) if p else None

    out = where(row.get("output"))
    other = next(
        (r for r in running if out and where(r.get("output")) == out and r.get("id") != row.get("id")), None
    )
    return f"waits for {name(other)}, which writes the same output" if other else None


def run_order(row: dict) -> tuple:
    """The sort key among ready rows (smallest runs first): a study row whose inputs are in before
    everything else, then the highest priority, then the oldest."""
    return (0 if study_first(row) else 1, -int(row.get("priority") or 0), row["id"])


def positions(queued: list[dict]) -> dict[int, int]:
    """Each queued row's place in its own lane's order (`queue_order` per lane), by id."""
    out: dict[int, int] = {}
    for lane in LANES:
        for i, r in enumerate(queue_order([r for r in queued if lane_of(r) == lane]), start=1):
            out[r["id"]] = i
    return out


def queue_order(queued: list[dict]) -> list[dict]:
    """Queued rows (each with `waits`, "ready" or why not) in the order the runner would take them as
    things stand: the ready ones by `run_order`, then the waiting ones by priority, oldest first. What
    `queue-list` reports as each row's `position`, so a reader never re-derives the rule."""
    is_ready = [r for r in queued if r.get("waits") == "ready"]
    waiting = [r for r in queued if r.get("waits") != "ready"]
    return sorted(is_ready, key=run_order) + sorted(
        waiting, key=lambda r: (-int(r.get("priority") or 0), r["id"])
    )


def wait_chain(row: dict, rows: list[dict]) -> list[dict]:
    """The rows a queued row waits behind, nearest first: its `after` prerequisite (the newest row by
    that name), then that row's own while it is queued, and so on. Ends at the first row that is not
    itself queued behind another (running, failed, held, done) or when the name has no row; a cycle
    stops where it comes back on itself."""
    chain: list[dict] = []
    seen = {row["id"]}
    cur = row
    while cur.get("after"):
        named = [r for r in rows if name(r) == cur["after"]]
        if not named:
            break
        nxt = max(named, key=lambda r: r["id"])
        if nxt["id"] in seen:
            break
        seen.add(nxt["id"])
        chain.append(nxt)
        if nxt["status"] != "queued":
            break
        cur = nxt
    return chain


def behind(row: dict, rows: list[dict]) -> str | None:
    """Where a queued row's wait really ends, when that is further than its own prerequisite:
    `study/step (status)` of the last row in its chain, else None."""
    chain = _open_chain(row, rows)
    if len(chain) < 2:
        return None
    return f"{name(chain[-1])} ({chain[-1]['status']})"


def _open_chain(row: dict, rows: list[dict]) -> list[dict]:
    """`wait_chain` without a finished row at its end: a `done` prerequisite holds nothing back, so
    what a row waits for is the last row still queued or running (or one that failed or is gone)."""
    chain = wait_chain(row, rows)
    return chain[:-1] if chain and chain[-1]["status"] == "done" else chain


def _held(row: dict) -> bool:
    return str(row.get("waits") or "").startswith(HELD)


def waits_on_fetch(row: dict, rows: list[dict]) -> bool:
    """Whether a queued row sits behind a fetch that is running or will run, anywhere in its chain.
    Such a row is no local work to do: it starts when the vendor lane has delivered. A chain with a
    held row in it (a prerequisite failed, was cancelled or is missing) delivers nothing, so a row
    behind it is held, not waiting, however many fetches sit between."""
    chain = wait_chain(row, rows)
    if _held(row) or any(_held(r) for r in chain):
        return False
    return any(r["status"] in ("running", "queued") and lane_of(r) == "vendor" for r in chain)


def lane_report(rows: list[dict]) -> dict[str, dict]:
    """Each lane at a glance: what it runs, how many rows are ready, and when it is idle, why. The
    local lane counts only the rows that are not waiting on a queued fetch (those are the vendor
    chain's, `waiting_on_fetch`), so "idle" there means no local work exists, not that a study is late.
    Every row carries `status`, a queued one its `waits` ("ready" or why not)."""
    out: dict[str, dict] = {}
    for lane in LANES:
        mine = [r for r in rows if lane_of(r) == lane]
        running = [r for r in mine if r["status"] == "running"]
        queued = [r for r in mine if r["status"] == "queued"]
        on_fetch = [r for r in queued if lane == "local" and waits_on_fetch(r, rows)]
        fetch_ids = {r["id"] for r in on_fetch}
        own = [r for r in queued if r["id"] not in fetch_ids]
        ready_now = [r for r in own if r.get("waits") == "ready"]
        idle = None
        if not running and not ready_now:
            roots = sorted({n for r in own if (n := behind(r, rows) or _first_wait(r, rows))})
            if not queued:
                idle = "nothing queued"
            elif not own:
                idle = (
                    f"nothing to run that is not waiting on a fetch ({len(on_fetch)} wait on a queued fetch)"
                )
            else:
                own_reasons = sorted({str(r.get("waits") or "unknown") for r in own})[:2]
                idle = f"{len(own)} queued, none ready: " + (
                    f"behind {', '.join(roots)}" if roots else "; ".join(own_reasons)
                )
        out[lane] = {
            "running": ", ".join(name(r) for r in running) or None,
            "ready": len(ready_now),
            "queued": len(own),
            "waiting_on_fetch": len(on_fetch),
            "idle": idle,
        }
    return out


def _first_wait(row: dict, rows: list[dict]) -> str | None:
    chain = _open_chain(row, rows)
    return f"{name(chain[-1])} ({chain[-1]['status']})" if chain else None


def ready(
    row: dict,
    now: datetime,
    is_trading_day: Callable[[date], bool],
    session_held: bool,
    window: tuple[str, str] = BLACKOUT,
    after_status: str | None = None,
) -> str | None:
    """None when the row may start now, else why not (a short reason the list shows). A row with an
    `after` prerequisite waits until that row is `done` (`after_status`, from `prereq_status`)."""
    why = after_reason(row, after_status)
    if why:
        return why
    t = now.astimezone(ET)
    if row.get("not_before") and t < datetime.fromisoformat(row["not_before"]).replace(tzinfo=ET):
        return f"held until {row['not_before']} ET"
    if row.get("stop_by") and t >= datetime.fromisoformat(row["stop_by"]).replace(tzinfo=ET):
        return "its stop-by has passed"
    if THETADATA in (row.get("needs") or "").split(","):
        if in_blackout(now, is_trading_day, window):
            return f"inside the {window[0]}-{window[1]} ET backtest-fetch window"
        if session_held:
            return "the ThetaData session is held by another process"
    return None


def last_json(text: str) -> dict:
    """The report a backtest verb printed last: the JSON object starting on the last line that opens
    with `{` (nested keys are indented, so only the report's own brace is at column 0), or {}."""
    idx = text.rfind("\n{")
    if idx >= 0:
        start = idx + 1
    elif text.startswith("{"):
        start = 0
    else:
        return {}
    try:
        out = json.loads(text[start:])
    except ValueError:
        return {}
    return out if isinstance(out, dict) else {}


def outcome(row: dict, exit_code: int, report: dict, now: datetime) -> str:
    """The row's status after a run. A fetch that stopped goes back to the queue to resume, unless
    the row's own stop-by is what stopped it (within a minute: `--stop-by` has minute precision)."""
    if exit_code != 0:
        return "failed"
    if report.get("stopped"):
        own = row.get("stop_by")
        if own and now.astimezone(ET) >= datetime.fromisoformat(own).replace(tzinfo=ET) - timedelta(
            minutes=1
        ):
            return "stopped"
        return "queued"
    return "done"


#: What a failure says when another writer held the store it wrote to.
LOCKED = "database is locked"
#: How often a fetch that failed that way is queued again by itself.
LOCK_RETRIES = 1
#: How long a fetch queued again by itself waits first: the writer that held the store, or the
#: vendor's trouble, is likely still there a minute on.
AGAIN_WAIT_MINUTES = 10
#: How a pass that had requests to work through and fetched none of them is noted (`postcheck`).
NOTHING_FETCHED = "nothing fetched:"
#: How often such a pass is run again by itself.
REPEAT_PASSES = 1


def lock_retry(row: dict, note: str | None, exit_code: int) -> bool:
    """Whether a failed row is queued once more by itself: a vendor fetch that found its store locked
    by another writer, and has not been queued again for that before. A fetch resumes where it
    stopped, so a second run costs nothing; a script is not known to be safe to run twice, and any
    other failure wants someone. `runs` cannot count this: a blackout resume and a recovered row
    raise it too."""
    return (
        lane_of(row) == "vendor"
        and exit_code != 0  # a clean exit failed for what it reported is not a lock, whatever it quotes
        and LOCKED in (note or "").lower()
        and (row.get("lock_retries") or 0) < LOCK_RETRIES
    )


def repeat_pass(row: dict, note: str | None, exit_code: int, report: dict) -> bool:
    """Whether a fetch that fetched nothing is run once more by itself. The vendor's fixed answer is
    only known as fixed when it comes twice (`postcheck`: a repeat pass whose every request was
    refused again as before is done), and a passing fault is gone on the second ask; either way the
    second pass settles it without anyone queuing it. Only a pass that ran to its end (exit 0) and
    was failed for fetching nothing, once per row, and only when something was refused: an empty
    answer is final, so a pass of nothing but those would find nothing left to ask and end done
    without a word."""
    return (
        lane_of(row) == "vendor"
        and exit_code == 0
        and (note or "").startswith(NOTHING_FETCHED)
        and int(report.get("refused") or 0) > 0
        and (row.get("repeat_passes") or 0) < REPEAT_PASSES
    )


#: A finished fetch with this share of its requests empty or refused, or more, is done but said out loud.
THIN_SHARE = 0.5


def _row_args(row: dict) -> dict:
    return json.loads(row["args"]) if isinstance(row.get("args"), str) else (row.get("args") or {})


#: The largest declared output the zero-trade check reads; a bigger file is left unread.
OUTPUT_READ_LIMIT = 50 * 1024 * 1024


def output_doc(row: dict) -> dict | None:
    """A script row's declared output as JSON, when it is a JSON object under `OUTPUT_READ_LIMIT`."""
    out = row.get("output")
    if not out or not str(out).endswith(".json"):
        return None
    p = Path(out).expanduser()
    try:
        if p.stat().st_size > OUTPUT_READ_LIMIT:
            return None
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def verdict_words(doc: dict | None) -> str | None:
    """A study's verdict as its finish notice names it: each arm and its word, words only (a verdict
    block's `{arm: word}`), or None for a result without one."""
    v = (doc or {}).get("verdict")
    if not isinstance(v, dict) or not v or not all(isinstance(w, str) for w in v.values()):
        return None
    return ", ".join(f"{a} {w}" for a, w in v.items())


def _read_forward(row: dict, doc: dict | None) -> str:
    """A provisional study's forward read from its forward retest's result (`verdictstore.read_forward`),
    said in words for the finish notice. A study that is not provisional is left alone. Never raises."""
    from . import verdictstore

    if not row.get("output"):
        return "forward read not recorded: the row names no result file"
    try:
        out = Path(str(row["output"])).expanduser()
        rec = verdictstore.read_forward(str(row.get("study")), out, doc, by=f"queue task {row['id']}")
    except verdictstore.NotProvisional:
        return "a forward retest of a study that is not provisional: nothing read"
    except verdictstore.Refused as exc:
        return f"forward read not recorded: {exc}"
    except (OSError, ValueError, KeyError) as exc:
        return f"forward read not recorded ({type(exc).__name__}: {exc})"
    if not rec["recorded"]:
        return "forward read collecting: its window has not closed"
    said = f"forward read recorded on this machine: {rec['state']}, now {rec['status'].replace('_', ' ')}"
    return said if rec.get("result_line") is not False else f"{said}; its Result line could not be written"


def _reread_short(row: dict, doc: dict | None) -> int | None:
    """The row's script's `REREAD_DAYS` when its result says only `no verdict`, else None. A script
    that cannot be read, or declares a bad value, is None: the result is recorded as it would be."""
    from . import hypotheses, studychain

    words = hypotheses.verdicts(doc)
    if not words or any(w["verdict"] != "no verdict" for w in words):
        return None
    rel = _row_args(row).get("path")
    if not isinstance(rel, str):
        return None
    try:
        return studychain.read_reread(repo_root() / rel)
    except (studychain.BadChain, OSError, SyntaxError):
        return None


def record_verdict(row: dict, doc: dict | None) -> str:
    """Record a finished study row's verdict in the register on this machine (`verdictstore`), with its
    Result paragraph, and say what happened in words for the finish notice. Only a `study*` step of an
    `itemNN` study records (a smoke, plan or context row writes a verdict block too, and is not the
    result); where the register lists a result file, only that file. Never raises: a study left
    unrecorded is named, and the queue goes on.

    A study whose script declares `REREAD_DAYS` and whose result says only `no verdict` is short of its
    sample, not finished: it is left `declared`, so the auto-queue reads it again (`studyautoqueue`).
    Recording that `no verdict` would close it after one read. A pass or a fail is recorded as ever."""
    from . import hypotheses, verdictdraft, verdictstore

    study, step = str(row.get("study") or ""), str(row.get("step") or "")
    if not verdictstore.ITEM_STUDY.match(study):
        return "not a register study's result: not recorded"
    # A forward retest's step whose result is a yearly verdict block, whatever the recipe names it.
    if hypotheses.is_forward_step(step) and verdictdraft.is_yearly((doc or {}).get("rule")):
        return _read_forward(row, doc)
    if not step.startswith("study"):
        return "not a register study's result: not recorded"
    try:
        reg = hypotheses.load()
        entry = next((h for h in reg.get("hypotheses", []) if h.get("study") == study), None)
        if entry is None:
            return f"no register row for {study}: not recorded"
        if entry.get("status") != "declared":
            return f"the register already records {study} ({entry.get('status')}): not recorded"
        out = Path(str(row.get("output"))).expanduser()
        listed = [
            _home.home() / p.removeprefix(verdictstore.RESULT_PREFIX) for p in entry.get("results") or []
        ]
        if listed and out.resolve() not in {p.resolve() for p in listed}:
            return f"{out.name} is not the result {study}'s row names: not recorded"
        if (days := _reread_short(row, doc)) is not None:
            return f"short of its sample: its no verdict is not recorded; it is read again in {days} days"
        rec = verdictstore.record_finished(
            study,
            out,
            doc,
            item=int(entry["id"]),
            by=f"queue task {row['id']}",
            script=_row_args(row).get("path"),
        )
    except verdictstore.Refused as exc:
        return f"not recorded: {exc}"
    except (OSError, ValueError, KeyError) as exc:
        return f"not recorded ({type(exc).__name__}: {exc})"
    return f"recorded on this machine as {rec['status'].replace('_', ' ')}"


def unrecordable(row: dict, doc: dict | None) -> str | None:
    """Why a smoke's result could not be recorded once its study finishes, or None. Only the smoke of a
    study the queue records by itself (`studyautoqueue.records_itself`) is held to `core.studyresult`'s
    shape, against the rule its script declares in this checkout (the record itself also needs that
    script unchanged on main), so a study that would end unrecorded fails in minutes, not after its
    whole run. An observation's smoke (its script declares `OBSERVATION`) is held to
    `core.observationresult`'s shape instead."""
    from cherrypick.core import observationresult, studyresult

    from . import studyautoqueue

    if (
        row.get("kind") != "script"
        or not str(row.get("step") or "").startswith("smoke")
        or not studyautoqueue.records_itself(str(row.get("study") or ""))
    ):
        return None
    rel = _row_args(row).get("path")
    try:
        source = (repo_root() / str(rel)).read_text(encoding="utf-8")
        if observationresult.declares_observation(source):
            # An observation's smoke is held to its own shape: no verdict, its literals echoed.
            found = observationresult.problems(doc, *observationresult.declared(source))
            if found:
                raise studyresult.Unrecordable("; ".join(found))
            return None
        studyresult.verdicts(doc, studyresult.declared_rule(source))
    except studyresult.Unrecordable as exc:
        return f"its result could not be recorded when the study finishes: {exc}"
    except (OSError, Refused) as exc:
        return f"its result could not be recorded when the study finishes: {rel} could not be read ({exc})"
    return None


def zero_trade_arms(doc: dict | None) -> list[str]:
    """The arms a study kit verdict block (top-level `rule` and `arms`, each arm with its `n`) judged
    on no trades: a study that read nothing it was asked to (items 47 and 54 ran on zero trades)."""
    if not isinstance(doc, dict) or "rule" not in doc or not isinstance(doc.get("arms"), dict):
        return []
    return sorted(a for a, b in doc["arms"].items() if isinstance(b, dict) and b.get("n") == 0)


def warmup_arms(doc: dict | None) -> dict[str, str]:
    """The arms a smoke (`"smoke": true`) says cannot trade on its sample, each with why: a gate that
    reads a history the sample does not hold (item 104's skew needs 126 readings). Only a smoke names
    them; a full study's empty arm is never excused."""
    if not isinstance(doc, dict) or doc.get("smoke") is not True:
        return {}
    if not isinstance(doc.get("warmup_arms"), dict):
        return {}
    return {str(a): str(why) for a, why in doc["warmup_arms"].items() if str(why).strip()}


def _some_arm_traded(doc: dict | None) -> bool:
    """A smoke (`"smoke": true`) where some arm traded: its other empty arms are a short sample's,
    such as a VIX band or a rare signal the sample never met (items 157 and 160, #2136), so they pass
    with a warning and the full study judges them. Never true for a full study."""
    if not isinstance(doc, dict) or doc.get("smoke") is not True or not isinstance(doc.get("arms"), dict):
        return False
    return any(isinstance(b, dict) and (b.get("n") or 0) > 0 for b in doc["arms"].values())


def postcheck(row: dict, report: dict, doc: dict | None = None) -> tuple[str | None, str | None]:
    """A row that exited 0 and finished: (why it did nothing and so failed, or None; a warning to put
    on a done row, or None). Judged from the report the task printed last and, for a script, its
    declared output (`doc`); a report without the counts a check reads leaves the row as it was."""
    kind = row["kind"]
    if kind == "script":
        why = report.get("refused")
        if why:
            return f"exited 0 but refused: {why}", None
        empty = zero_trade_arms(doc)
        excused = warmup_arms(doc)
        unexplained = [a for a in empty if a not in excused]
        if unexplained and not _some_arm_traded(doc):
            return f"judged no trades in arm(s) {', '.join(unexplained)}", None
        if empty:
            said = []
            if unexplained:
                said.append(f"no trades in {', '.join(unexplained)} on the sample")
            by_why: dict[str, list[str]] = {}
            for a in empty:
                if a in excused:
                    by_why.setdefault(excused[a], []).append(a)
            if by_why:
                warm = "; ".join(f"{', '.join(arms)} ({why})" for why, arms in by_why.items())
                said.append(f"warm-up arm(s) {warm}")
            return None, "smoke: " + "; ".join(said)
        return None, None
    if kind == "fetch-sessions":
        want = str(_row_args(row).get("dataset", "SPX")).upper()
        got = report.get("symbol")
        if got is not None and str(got).upper() != want:
            return f"fetched {got}, not the row's dataset {want}", None
        if "fetched" not in report:
            return None, None
        todo = int(report.get("sessions", 0)) - int(report.get("skipped", 0))
        fetched, missed = int(report["fetched"]), int(report.get("refused", 0))
        unit = "sessions"
    elif kind in FETCH_STORES:
        if "complete" not in report:
            return None, None
        fetched = int(report["complete"])
        missed = int(report.get("empty", 0)) + int(report.get("refused", 0))
        todo = int(report["todo"]) if "todo" in report else fetched + missed
        unit = "requests"
    else:
        return None, None
    if todo <= 0:
        return None, None
    settled = int(report.get("settled", 0))
    if fetched == 0 and missed and settled == missed:
        # A repeat pass whose every request the vendor refused again with the fixed answer it gave
        # before (chainfetch.SETTLED): nothing is left it will serve, so the pass is done, said so.
        return None, f"nothing left the vendor will serve: {settled} of {todo} {unit} refused again as before"
    if fetched == 0:
        return f"{NOTHING_FETCHED} {missed} of {todo} {unit} empty or refused", None
    if missed / todo >= THIN_SHARE:
        return None, f"{missed} of {todo} {unit} empty or refused"
    return None, None


def last_line(log: Path, limit: int = 4096) -> str | None:
    """The last non-blank line a task wrote to its log, or None."""
    try:
        with log.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - limit))
            tail = fh.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    lines = [ln.strip() for ln in tail.splitlines() if ln.strip()]
    return lines[-1][:300] if lines else None


# ------------------------------------------------------------------------------------------------
# The table.


def db_path() -> Path:
    return _home.state_dir() / DB_NAME


def connect(path: Path | None = None) -> sqlite3.Connection:
    p = path or db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


# Columns added after the table first shipped, each added to an older queue on connect: `after`
# (2026-10-25), a row that waits for another row's success; `priority` (2026-11-03), the order the
# queue is run in; `dismissed_at` and `dismissed_why`, a failure set aside and the reason;
# `lock_retries`, how often a fetch was queued again after finding its store locked, and
# `repeat_passes`, how often after a pass that fetched nothing; `stop_requested_at`, when someone asked
# a running row to stop (`request_stop`).
ADDED_COLUMNS = (
    ("after", "TEXT"),
    ("priority", "INTEGER NOT NULL DEFAULT 0"),
    ("dismissed_at", "TEXT"),
    ("dismissed_why", "TEXT"),
    ("lock_retries", "INTEGER NOT NULL DEFAULT 0"),
    ("repeat_passes", "INTEGER NOT NULL DEFAULT 0"),
    ("stop_requested_at", "TEXT"),
)


def _columns(conn: sqlite3.Connection) -> set[str]:
    return {r[1] for r in conn.execute("PRAGMA table_info(tasks)")}


def _migrate(conn: sqlite3.Connection) -> None:
    """Add any missing column. Two processes (the supervisor's job and a `queue-list`) can both see
    it missing and both add it; the second's duplicate-column error means it is there, so it passes."""
    have = _columns(conn)
    for col, typ in ADDED_COLUMNS:
        if col in have:
            continue
        try:
            conn.execute(f"ALTER TABLE tasks ADD COLUMN {col} {typ}")
        except sqlite3.OperationalError as exc:
            if "duplicate column" not in str(exc).lower():
                raise


def _newest(conn, full_name: str):
    study, _, step = full_name.partition("/")
    return conn.execute(
        "SELECT id, status, after FROM tasks WHERE study = ? AND step = ? ORDER BY id DESC LIMIT 1",
        (study, step),
    ).fetchone()


def prereq_status(conn, after: str | None, row_id: int | None = None) -> str | None:
    """The status of the newest row named `after` (study/step): None when a row has no prerequisite,
    "missing" when none by that name exists. Given the dependent row's id, "cycle" when the chain of
    queued prerequisites -- each the newest row by its `after` name -- comes back to a row already on
    it: `s/study --after s/study`, or A after B and B after A, would otherwise wait forever."""
    if not after:
        return None
    r = _newest(conn, after)
    if r is None:
        return "missing"
    if row_id is not None:
        seen = {row_id}
        cur = r
        while cur is not None and cur["status"] == "queued":
            if cur["id"] in seen:
                return "cycle"
            seen.add(cur["id"])
            cur = _newest(conn, cur["after"]) if cur["after"] else None
    return r["status"]


def _now_iso() -> str:
    return datetime.now(ET).strftime("%Y-%m-%dT%H:%M:%S")


def name(row: dict) -> str:
    """A row's one display name: `study/step`."""
    return f"{row['study']}/{row['step']}"


def asks_decision(row: dict) -> bool:
    """Whether a row failed asking for the owner's decision (`result.decision`)."""
    return row["status"] in FAILED and bool(json.loads(row["result"] or "{}").get("decision"))


def _open_decision(conn: sqlite3.Connection, study: str, step: str) -> int | None:
    """The newest row of this name when it failed asking for the owner's decision (`result.decision`,
    a reproduce run whose verdict changed) and is not set aside: running it again asks the same."""
    row = conn.execute(
        "SELECT id, status, result, dismissed_at FROM tasks WHERE study = ? AND step = ?"
        " AND status != 'cancelled' ORDER BY id DESC LIMIT 1",
        (study, step),
    ).fetchone()
    return row["id"] if row and not row["dismissed_at"] and asks_decision(row) else None


def add(
    study: str,
    kind: str,
    args: dict,
    *,
    step: str | None = None,
    output: str | None = None,
    not_before: str | None = None,
    stop_by: str | None = None,
    after: str | None = None,
    priority: int = 0,
    path: Path | None = None,
    root: Path | None = None,
    tracked: Callable[[Path, Path], bool] | None = None,
    stores: Callable[[], dict | None] | None = None,
    licence: Callable[[], dict | None] | None = None,
) -> dict:
    """Queue one task, named `study/step` (step defaults to the kind). Everything is checked now, so
    a row the runner would refuse is never added: the kind and arguments (`build_argv`), both names
    as slugs, the times, a script's declared `output` (where its conclusion will be; a vendor store's
    name only at that store's own path, `check_store_output`), and that no other live row has the
    same name, nor a failed one that still waits for the owner's decision (`_open_decision`)."""
    step = step or kind
    for what, v in (("study", study), ("step", step)):
        if not isinstance(v, str) or not SLUG.match(v):
            raise Refused(
                f"{what} {v!r} must be a lowercase slug (letters, digits, single dashes), e.g. item17"
            )
    build_argv(kind, args, sys.executable, root=root, tracked=tracked)
    _check_priority(priority)
    for v in (not_before, stop_by):
        if v is not None:
            datetime.fromisoformat(v)  # ValueError on a malformed time
    if output is not None and not output.strip():
        output = None
    if output is not None:
        check_store_output(output, (stores or backtest_stores)())
    needs = ",".join(KINDS[kind][0])
    if THETADATA in KINDS[kind][0]:
        lic = (licence or _vendor_licence)()
        if vendorlicence.ended(lic):
            raise Refused(
                f"the vendor licence ended on {lic.get('terminated_on')}: no new vendor data is fetched"
            )
    with connect(path) as conn:
        live = conn.execute(
            "SELECT id, status FROM tasks WHERE study = ? AND step = ? AND status IN (?, ?)",
            (study, step, *LIVE),
        ).fetchone()
        if live is not None:
            raise Refused(f"{study}/{step} is already {live['status']} as task {live['id']}")
        if (asked := _open_decision(conn, study, step)) is not None:
            raise Refused(
                f"{study}/{step} waits for the owner's decision (task {asked}): record its result with "
                f"`reproduce_studies.py accept --study {step}`, or keep the recorded one with "
                f"`queue-dismiss --task-id {asked} --why ...`"
            )
        if after is not None:
            if after == f"{study}/{step}":
                raise Refused(f"--after {after!r} is this row's own name: a row cannot wait for itself")
            if prereq_status(conn, after) in (None, "missing"):
                raise Refused(f"--after {after!r} names no row (study/step)")
            # This row becomes the newest by its name, so a queued prerequisite chain that comes back
            # to the name would wait on it forever.
            cur, seen = _newest(conn, after), set()
            while cur is not None and cur["status"] == "queued" and cur["after"] and cur["id"] not in seen:
                if cur["after"] == f"{study}/{step}":
                    raise Refused(f"--after {after!r} waits, through --after, on {study}/{step}: a cycle")
                seen.add(cur["id"])
                cur = _newest(conn, cur["after"])
        cur = conn.execute(
            "INSERT INTO tasks (study, step, kind, args, output, needs, not_before, stop_by, after,"
            " priority, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (study, step, kind, json.dumps(args), output, needs, not_before, stop_by, after, priority,
             _now_iso()),
        )  # fmt: skip
        return {
            "id": cur.lastrowid,
            "name": f"{study}/{step}",
            "kind": kind,
            "needs": needs or None,
            "status": "queued",
            "priority": priority,
        }


def _check_priority(priority) -> None:
    if isinstance(priority, bool) or not isinstance(priority, int):
        raise Refused(f"priority {priority!r} must be a whole number")


def set_priority(task_id: int, priority: int, path: Path | None = None) -> dict:
    """Set a queued row's priority. A row that has started or finished is refused: the order only
    decides what starts next."""
    _check_priority(priority)
    with connect(path) as conn:
        r = conn.execute("SELECT status, priority FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if r is None:
            return {"ok": False, "error": f"no task {task_id}"}
        if r["status"] != "queued":
            return {"ok": False, "error": f"task {task_id} is {r['status']}; only a queued task is reordered"}
        conn.execute("UPDATE tasks SET priority = ? WHERE id = ?", (priority, task_id))
    return {"ok": True, "id": task_id, "priority": priority, "was": r["priority"]}


def result_of(row: dict, report: dict, log: Path) -> dict:
    """What a finished row points to: where its conclusion or fetched data is. A fetch: its report's
    counts and the request or plan file it worked through (the store is the backtest package's). A
    script: its declared output, and whether it exists now. Always the log."""
    args = json.loads(row["args"]) if isinstance(row.get("args"), str) else (row.get("args") or {})
    out: dict[str, Any] = {"log": str(log)}
    keys = ("asked", "already", "todo", "complete", "empty", "refused", "rows", "seconds", "stopped")
    keys += ("fetched", "skipped", "unlisted")  # fetch-sessions' own counts
    counts = {k: report[k] for k in keys if k in report}
    if counts:
        out["report"] = counts
    if isinstance(report.get("decision"), dict):
        out["decision"] = report["decision"]  # what the owner is asked, by study (reproduce_studies.py)
    if row["kind"] == "fetch-sessions":
        out["input"] = f"{args.get('from')}..{args.get('to')}"
        out["store"] = f"backtest {args.get('dataset', 'SPX')} {args.get('store_tag')} 0DTE store"
    elif row["kind"] == "fetch-stock-minutes":
        out["input"] = f"{','.join(args.get('symbols') or [])} {args.get('from')}..{args.get('to')}"
        out["store"] = "backtest " + FETCH_STORES[row["kind"]]
    elif row["kind"] in FETCH_STORES:
        out["input"] = args.get("requests") or args.get("plan")
        out["store"] = "backtest " + FETCH_STORES[row["kind"]]
    if row.get("output"):
        out["output"] = row["output"]
        out["output_exists"] = Path(row["output"]).expanduser().exists()
    return out


def stamp_output(row: dict) -> int | str:
    """Stamp a script row's output with the version of the script that wrote it
    (`orchestrator.studyversion`): the version, or why there is no stamp. A stamp that cannot be
    written leaves the row's outcome as it was."""
    from cherrypick.orchestrator import studyversion

    args = json.loads(row["args"]) if isinstance(row.get("args"), str) else (row.get("args") or {})
    root = repo_root()
    try:
        doc = studyversion.stamp(Path(row["output"]).expanduser(), root / args["path"], root, now=_now_iso())
    except (OSError, ValueError, KeyError) as exc:
        return f"not stamped: {exc}"
    return doc["version"]


def progress_file(task_id: int) -> Path:
    """Where queued task `task_id` reports its progress (`core.progress`)."""
    return _progress.progress_dir() / f"q{task_id}.json"


def rows(path: Path | None = None, *, study: str | None = None, limit: int = 200) -> list[dict]:
    """The rows, newest first; one study's only with `study`."""
    with connect(path) as conn:
        if study:
            out = conn.execute(
                "SELECT * FROM tasks WHERE study = ? ORDER BY id DESC LIMIT ?", (study, limit)
            ).fetchall()
        else:
            out = conn.execute("SELECT * FROM tasks ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in out]


def studies(path: Path | None = None) -> set[str]:
    """Every study that has a row, in any state."""
    with connect(path) as conn:
        return {row[0] for row in conn.execute("SELECT DISTINCT study FROM tasks")}


#: How often a running task's runner looks for a stop request (`request_stop`), in seconds.
STOP_POLL_SECONDS = 5
#: Looks between one stop of a task's tree and the next while it is still there (a kill that failed).
RESTOP_LOOKS = 6


def request_stop(task_id: int, path: Path | None = None) -> dict:
    """Ask the queue to stop a running row. The stop is its runner's to do: the task runs under the
    queue's job, which may hold rights a person's shell does not. Within `STOP_POLL_SECONDS` the runner
    stops the task and everything it started, removes what the run left (`clear_partial`) and cancels
    the row. A queued row is cancelled with `cancel`."""
    with connect(path) as conn:
        r = conn.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if r is None:
            return {"ok": False, "error": f"no task {task_id}"}
        if r["status"] == "queued":
            return {"ok": False, "error": f"task {task_id} has not started: cancel it with queue-cancel"}
        cur = conn.execute(
            "UPDATE tasks SET stop_requested_at = ? WHERE id = ? AND status = 'running'",
            (_now_iso(), task_id),
        )
        if cur.rowcount != 1:
            return {"ok": False, "error": f"task {task_id} is {r['status']}; only a running task is stopped"}
    return {"ok": True, "id": task_id, "status": "stop requested", "within_seconds": STOP_POLL_SECONDS}


def clear_partial(row: dict, since: float) -> list[str]:
    """What a run stopped by hand left behind, removed: its progress files (the task's and its
    children's, which would otherwise read as orphaned) and its declared output when this run wrote it
    (modified at or after `since`, epoch seconds). An output older than the run is kept: it is an
    earlier run's. The names removed."""
    own = progress_file(row["id"])
    # A child writes a sibling named for its pid (`core.progress`): `<stem>.<pid>.json`.
    paths = [own, *sorted(own.parent.glob(f"{own.stem}.*.json"))]
    if row.get("output"):
        out = Path(str(row["output"])).expanduser()
        try:
            if out.is_file() and out.stat().st_mtime >= since:
                paths.append(out)
        except OSError:
            pass
    removed = []
    for path in paths:
        try:
            path.unlink()
            removed.append(path.name)
        except OSError:
            pass
    return removed


def end_stopped(
    conn: sqlite3.Connection, row: dict, exit_code: int | None = None, since: float | None = None
) -> dict:
    """End a row stopped by hand, by its runner or, once the runner is gone, by `recover`: the row is
    cancelled, what the run left is removed (`clear_partial`, against `since`, the runner's own cut-off;
    without one, the row's `started_at`) and the note names what went. Only the run that was asked: a
    row restarted or ended since is left alone, files included. The note, the names removed, and
    whether this call ended the row (`ended`)."""
    note = "stopped by hand (queue-stop)"
    cur = conn.execute(
        "UPDATE tasks SET status = 'cancelled', finished_at = ?, pid = NULL, exit_code = ?, note = ?,"
        " stop_requested_at = NULL WHERE id = ? AND status = 'running' AND pid IS ?",
        (_now_iso(), exit_code, note, row["id"], row["pid"]),
    )
    if cur.rowcount != 1:
        return {"note": note, "removed": [], "ended": False}
    if since is None:
        since = datetime.fromisoformat(row["started_at"]).replace(tzinfo=ET).timestamp()
    removed = clear_partial(row, since)
    if removed:
        note += f"; removed {', '.join(removed)}"
        conn.execute("UPDATE tasks SET note = ? WHERE id = ?", (note, row["id"]))
    return {"note": note, "removed": removed, "ended": True}


def _stop_asked(conn: sqlite3.Connection, task_id: int) -> bool:
    """Whether the row was asked to stop: a request is on it, or another pass's `recover` has already
    ended it (only a stop cancels a running row: `cancel` refuses one)."""
    try:
        r = conn.execute("SELECT status, stop_requested_at FROM tasks WHERE id = ?", (task_id,)).fetchone()
    except sqlite3.Error:
        return False  # a busy store is asked again at the next look
    return bool(r and (r["stop_requested_at"] or r["status"] == "cancelled"))


def wait_or_stop(
    proc, asked: Callable[[], bool], stop: Callable[[int], Any], poll: float = STOP_POLL_SECONDS
):
    """`proc`'s output once it ends, and whether it was stopped: every `poll` seconds `asked()` is
    read, and once it says so `stop(proc.pid)` ends the task's tree, whose output is then drained. A
    tree still there `RESTOP_LOOKS` looks later is stopped again, so a kill that failed is not waited on
    for good."""
    since = None  # looks since the last stop
    while True:
        try:
            out, _ = proc.communicate(timeout=poll)
            return out, since is not None
        except subprocess.TimeoutExpired:
            if since is None and not asked():
                continue
            if since is None or since >= RESTOP_LOOKS:
                stop(proc.pid)
                since = 0
            since += 1


def prune_done(study: str, before: str, path: Path | None = None) -> int:
    """Delete `study`'s `done` rows finished before the date `before` (ISO), and say how many. A name's
    newest `done` row stays whatever its age: it is what resolves an older failure of the name
    (`failure_state`), and when the name's newest row is done it is the one an `after` link reads.
    A failed, stopped or cancelled row is never deleted."""
    with connect(path) as conn:
        return conn.execute(
            "DELETE FROM tasks WHERE study = ? AND status = 'done' AND finished_at < ?"
            " AND id NOT IN (SELECT MAX(id) FROM tasks WHERE study = ? AND status = 'done' GROUP BY step)",
            (study, before, study),
        ).rowcount


def cancel(task_id: int, path: Path | None = None) -> dict:
    """Cancel a queued row. A running one is stopped with `request_stop` (`queue-stop`)."""
    with connect(path) as conn:
        r = conn.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if r is None:
            return {"ok": False, "error": f"no task {task_id}"}
        if r["status"] == "running":
            return {"ok": False, "error": f"task {task_id} is running: stop it with queue-stop"}
        if r["status"] != "queued":
            return {"ok": False, "error": f"task {task_id} is {r['status']}; only a queued task is cancelled"}
        cur = conn.execute(
            "UPDATE tasks SET status = 'cancelled', finished_at = ? WHERE id = ? AND status = 'queued'",
            (_now_iso(), task_id),
        )
        if cur.rowcount != 1:  # a local job started it between the read and here
            return {
                "ok": False,
                "error": f"task {task_id} started just now; stop it with queue-stop",
            }
    return {"ok": True, "id": task_id, "status": "cancelled"}


#: The statuses a run ends in that someone may have to act on.
FAILED = ("failed", "stopped")


def failure_state(row: dict, table: Iterable[dict]) -> dict | None:
    """Where a failed or stopped row stands, read from the rows and never stored; None for any other
    row. A row's study and step are its name, which the queue keeps unique among live rows, so a later
    row of the same name is the same job run again:

    - `resolved`: a later run of the name finished. `by` is the newest such row.
    - `dismissed`: set aside with a reason (`dismiss`) and not run since, or its newest later run
      failed too and was set aside, which `by` names.
    - `retrying`: its newest later row is queued or running. `by` is that row.
    - `open`: none of those, so it still needs someone. `by` is a later run that failed too, if any.
    """
    if row.get("status") not in FAILED:
        return None
    later = [
        r
        for r in table
        if r["id"] > row["id"]
        and r["study"] == row["study"]
        and r["step"] == row["step"]
        and r["status"] != "cancelled"  # a run that never started changes nothing
    ]
    done = [r["id"] for r in later if r["status"] == "done"]
    if done:
        return {"state": "resolved", "by": max(done)}
    newest = max(later, key=lambda r: r["id"], default=None)
    if newest is not None and newest["status"] in LIVE:
        return {"state": "retrying", "by": newest["id"]}
    if (newest or row).get("dismissed_at"):
        return {"state": "dismissed", "by": newest["id"] if newest else None}
    return {"state": "open", "by": newest["id"] if newest else None}


def _waiting_on(conn: sqlite3.Connection, row: dict) -> list[str]:
    """The names of the queued rows whose prerequisite is `row`'s name, oldest first."""
    found = conn.execute(
        "SELECT study, step FROM tasks WHERE status = 'queued' AND after = ? ORDER BY id", (name(row),)
    ).fetchall()
    return [name(dict(r)) for r in found]


def _failure(conn: sqlite3.Connection, task_id: int, verb: str) -> tuple[dict | None, dict | None]:
    """Row `task_id` when `verb` may act on it, else the refusal: it must have failed or been stopped,
    with no later run of its name finished or still live."""
    r = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if r is None:
        return None, {"ok": False, "error": f"no task {task_id}"}
    row = dict(r)
    same = conn.execute(
        "SELECT * FROM tasks WHERE study = ? AND step = ?", (row["study"], row["step"])
    ).fetchall()
    state = failure_state(row, [dict(x) for x in same])
    if state is None:
        return None, {
            "ok": False,
            "error": f"task {task_id} is {row['status']}; only a failed or stopped task is {verb}",
        }
    if state["state"] == "resolved":
        return None, {"ok": False, "error": f"{name(row)} was finished since by task {state['by']}"}
    if state["state"] == "retrying":
        return None, {"ok": False, "error": f"{name(row)} is already live again as task {state['by']}"}
    return row, None


def retry(task_id: int, path: Path | None = None, **checks) -> dict:
    """Queue a failed or stopped row's job again: a new row with the same name, kind, arguments,
    output, prerequisite and priority, through `add` and so through every check a new row gets.
    Its times are left behind, since a stop-by that has passed would keep the new row waiting for
    good; `dropped` names them. Rows held behind the failure wait on the new row instead
    (`releases`), because a prerequisite is read from the newest row of its name."""
    with connect(path) as conn:
        row, refusal = _failure(conn, task_id, "retried")
        if refusal:
            return refusal
        releases = _waiting_on(conn, row)
    try:
        out = add(
            row["study"],
            row["kind"],
            _row_args(row),
            step=row["step"],
            output=row["output"],
            after=row["after"],
            priority=row["priority"],
            path=path,
            **checks,
        )
    except (Refused, ValueError) as exc:
        return {"ok": False, "error": str(exc)}
    dropped = {k: row[k] for k in ("not_before", "stop_by") if row[k]}
    return {"ok": True, **out, "retry_of": task_id, "releases": releases, "dropped": dropped}


def dismiss(task_id: int, why: str | None, path: Path | None = None) -> dict:
    """Set a failed or stopped row aside with the reason it needs no one. Its status stays what it
    was: what happened is kept, and only who must act changes. A dismissed prerequisite still holds
    the rows behind it, which `holds` names so they can be cancelled or pointed elsewhere."""
    why = (why or "").strip()
    if not why:
        return {"ok": False, "error": "a dismissal needs its reason (--why)"}
    with connect(path) as conn:
        row, refusal = _failure(conn, task_id, "dismissed")
        if refusal:
            return refusal
        if (
            row["dismissed_at"]
            and not conn.execute(
                "SELECT 1 FROM tasks WHERE study = ? AND step = ? AND id > ? AND status != 'cancelled'",
                (row["study"], row["step"], task_id),
            ).fetchone()
        ):
            return {"ok": False, "error": f"task {task_id} is already dismissed: {row['dismissed_why']}"}
        conn.execute(
            "UPDATE tasks SET dismissed_at = ?, dismissed_why = ? WHERE id = ?", (_now_iso(), why, task_id)
        )
        holds = _waiting_on(conn, row)
    return {"ok": True, "id": task_id, "name": name(row), "status": row["status"], "why": why, "holds": holds}


def session_held(state_dir: Path | None = None) -> bool:
    """Whether a live process holds the ThetaData session lock (a dead holder's lock is no hold)."""
    lock = (state_dir or _home.state_dir()) / SESSION_LOCK
    try:
        pid = int(lock.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return False
    return pid_alive(pid)


def recover(conn: sqlite3.Connection, stop: Callable[[int], Any] = _procs.terminate_tree) -> list[int]:
    """Rows left `running` by a process that is gone go back to the queue; their ids. One someone asked
    to stop (`request_stop`) is ended instead, as its runner would have: what it left is removed
    (`clear_partial`) and it is cancelled. One asked to stop whose task is still there has its tree
    stopped (`stop`), in case its runner is gone; its runner, or the next pass, then ends the row."""
    back = []
    rows = conn.execute(
        "SELECT id, pid, output, started_at, stop_requested_at FROM tasks WHERE status = 'running'"
    ).fetchall()
    for r in rows:
        if r["pid"] and pid_alive(r["pid"]):
            if r["stop_requested_at"]:
                stop(r["pid"])
            continue
        if r["stop_requested_at"]:
            end_stopped(conn, dict(r))
            continue
        # Only the run this read saw: another job may have re-queued and started it since.
        cur = conn.execute(
            "UPDATE tasks SET status = 'queued', pid = NULL, note = ?"
            " WHERE id = ? AND status = 'running' AND pid IS ?",
            ("its process ended without a result (a restart?); queued again", r["id"], r["pid"]),
        )
        if cur.rowcount == 1:
            back.append(r["id"])
    return back


def held_why(conn: sqlite3.Connection, row: dict) -> str | None:
    """Why a queued row is held by its prerequisite, without the `held:` mark; None when it is not."""
    if not row.get("after"):
        return None
    why = after_reason(row, prereq_status(conn, row["after"], row["id"]))
    return why.removeprefix(HELD).strip() if why and why.startswith(HELD) else None


def held_behind_dead(rows: list[dict]) -> list[dict]:
    """The queued rows whose prerequisite is dead: the newest row by their `after` name (study/step,
    among `rows`) failed, stopped or was cancelled, so they can never run."""
    newest: dict[str, dict] = {}
    for r in rows:
        key = f"{r.get('study')}/{r['step']}"
        if key not in newest or r["id"] > newest[key]["id"]:
            newest[key] = r
    return [
        r
        for r in rows
        if r["status"] == "queued" and r.get("after") in newest and newest[r["after"]]["status"] in DEAD
    ]


def attention(path: Path | None = None) -> dict | None:
    """The rows that need someone, read without writing: `failed`, each job's newest failed or stopped
    row that nothing has fixed, retried or set aside (`failure_state` open), newest first; and `held`,
    each queued row its prerequisite holds back, with why, oldest first. The table is opened
    read-only with a short wait, so a reader on a timer (the watchdog) never creates or migrates it
    and never queues behind a writer. None when there is no file or it cannot be read."""
    conn = None
    try:
        # `as_uri` escapes a `?`, `#` or `%` in the path, which a bare `file:` name would misread.
        uri = f"{(path or db_path()).resolve().as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=1)
        conn.row_factory = sqlite3.Row
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'tasks'").fetchone():
            return {"failed": [], "held": []}  # a file with no table yet: an empty queue, not a fault
        table = [dict(r) for r in conn.execute("SELECT * FROM tasks ORDER BY id DESC")]
        by_name: dict[tuple, list[dict]] = {}
        for r in table:
            by_name.setdefault((r["study"], r["step"]), []).append(r)
        states = ((r, failure_state(r, by_name[r["study"], r["step"]])) for r in table)
        failed = [r for r, s in states if s and s["state"] == "open" and s["by"] is None]
        held = [(r, why) for r in reversed(table) if r["status"] == "queued" and (why := held_why(conn, r))]
        return {"failed": failed, "held": held}
    except sqlite3.Error:
        return None
    finally:
        if conn is not None:
            conn.close()


def quiet(
    path: Path | None = None, *, now: float | None = None, directory: Path | None = None
) -> list[tuple[dict, str]]:
    """Each running row whose job has reported nothing for `core.progress`'s `STALL_SECONDS`, with
    why: its progress file unwritten that long, or none written since the row started. Every long
    stretch of a study, fetch or reproduce run must report (packages/backtest/CLAUDE.md); the stall
    guard sees that only in tests, so this is what sees it in a real run. Read-only, like
    `attention`; an empty list when the table cannot be read."""
    import time

    now = time.time() if now is None else now
    conn = None
    try:
        uri = f"{(path or db_path()).resolve().as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=1)
        conn.row_factory = sqlite3.Row
        running = [dict(r) for r in conn.execute("SELECT * FROM tasks WHERE status = 'running' ORDER BY id")]
    except sqlite3.Error:
        return []
    finally:
        if conn is not None:
            conn.close()
    if not running:
        return []
    views = {v.get("file"): v for v in _progress.read_all(directory, now=now)}
    out = []
    for r in running:
        v = views.get(f"q{r['id']}")
        if v is not None:
            if v.get("state") == "stalled":
                out.append((r, f"no progress report for {int(v['age_s'] // 60)} min"))
            continue
        if r.get("started_at"):
            since = now - datetime.fromisoformat(r["started_at"]).replace(tzinfo=ET).timestamp()
            if since > _progress.STALL_SECONDS:
                out.append((r, f"no progress file in the {int(since // 60)} min since it started"))
    return out


def log_dir() -> Path:
    return _home.home() / "logs" / "research-queue"


# ------------------------------------------------------------------------------------------------
# The run: one task per call, as the supervisor's job.


def _vendor_licence() -> dict | None:
    return vendorlicence.status()


def cancel_lapsed(conn: sqlite3.Connection, licence: Callable[[], dict | None]) -> list[dict]:
    """Once the vendor licence has ended (#1091), cancel every queued row that needs the vendor
    session, each with a note saying so; the cancelled rows. The licence is asked only when such a
    row is queued, and an unreadable licence cancels nothing."""
    rows = [
        dict(r)
        for r in conn.execute("SELECT id, study, step, needs FROM tasks WHERE status = 'queued'").fetchall()
        if THETADATA in (r["needs"] or "").split(",")
    ]
    if not rows:
        return []
    lic = licence()
    if not vendorlicence.ended(lic):
        return []
    note = f"cancelled: the vendor licence ended on {lic.get('terminated_on')}; no new vendor data is fetched"
    done = []
    with conn:
        for r in rows:
            # Still queued: a row the vendor job started since this read is left to run.
            cur = conn.execute(
                "UPDATE tasks SET status = 'cancelled', finished_at = ?, note = ?"
                " WHERE id = ? AND status = 'queued'",
                (_now_iso(), note, r["id"]),
            )
            if cur.rowcount == 1:
                done.append(r)
    return done


def notifier(cfg: dict[str, Any] | None) -> Callable[[str, str, str], Any]:
    """`notify(level, title, msg)` to the suite's channels, as every research-queue notice goes."""
    from cherrypick.notify.notifier import Notifier

    n = Notifier((cfg or {}).get("notify"))
    return lambda level, title, msg: n.notify(level, "research-queue", title, msg)


def run_next(
    cfg: dict[str, Any] | None = None,
    *,
    path: Path | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(ET),
    is_trading_day: Callable[[date], bool] | None = None,
    spawn: Callable[..., subprocess.Popen] = subprocess.Popen,
    notify: Callable[[str, str, str], Any] | None = None,
    licence: Callable[[], dict | None] | None = None,
    lane: str | None = None,
    stop: Callable[[int], Any] = _procs.terminate_tree,
) -> dict:
    """Recover orphaned rows, then run the first ready row by `run_order` (a study whose inputs are
    in, then the highest priority, then the oldest) to its end. Returns what it did. With a `lane`,
    only that lane's rows: one running in it stops the run, one running in the other does not. A row
    asked to stop while it runs (`request_stop`) is ended by `stop` (`core.procs.terminate_tree`),
    cleared (`clear_partial`) and cancelled."""
    if lane is not None and lane not in LANES:
        raise ValueError(f"lane is one of {', '.join(LANES)}")
    if is_trading_day is None:
        from cherrypick.core import calendar as cal

        is_trading_day = cal.is_trading_day
    if notify is None:
        notify = notifier(cfg)
    window = blackout(cfg)
    conn = connect(path)
    try:
        with conn:
            recovered = recover(conn, stop)
        cancelled = cancel_lapsed(conn, licence or _vendor_licence)
        if cancelled:
            from . import hypotheses

            known = hypotheses.names()
            notify(
                "WARNING",
                f"Research fetches cancelled: the vendor licence has ended ({len(cancelled)})",
                ", ".join(hypotheses.shown(r, known) for r in cancelled),
            )
        if conn.in_transaction:
            conn.commit()
        with conn:
            # Taken before the pick and held until the row is marked running: a lane with two slots
            # has two jobs, and neither may pick the row the other is starting. One that waits out
            # the timeout tries again next tick.
            try:
                conn.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as exc:
                return {
                    "ok": True,
                    "ran": None,
                    "why": f"the queue is busy ({exc}); next tick",
                    "recovered": recovered,
                }
            running = [
                dict(r)
                for r in conn.execute(
                    "SELECT id, study, step, kind, output FROM tasks WHERE status = 'running'"
                )
            ]
            busy = [r for r in running if lane is None or lane_of(r) == lane]
            if len(busy) >= slots(cfg, lane):
                if lane is None:
                    why = "a task is running"
                elif len(busy) == 1:
                    why = f"a task is running in the {lane} lane"
                else:
                    why = f"{len(busy)} tasks are running in the {lane} lane"
                return {"ok": True, "ran": None, "why": why, "recovered": recovered}
            held = session_held()
            waiting = {}
            candidates = []
            for r in conn.execute("SELECT * FROM tasks WHERE status = 'queued'").fetchall():
                row = dict(r)
                if lane is not None and lane_of(row) != lane:
                    continue
                after_status = prereq_status(conn, row.get("after"), row["id"])
                why = ready(row, now(), is_trading_day, held, window, after_status) or output_wait(
                    row, running
                )
                if why is None:
                    candidates.append(row)
                else:
                    waiting[row["id"]] = why
            pick = min(candidates, key=run_order) if candidates else None
            if pick is None:
                return {"ok": True, "ran": None, "waiting": waiting, "recovered": recovered}
            stop_by = stop_by_for(pick, now(), is_trading_day, window)
            try:
                argv = build_argv(pick["kind"], json.loads(pick["args"]), sys.executable, stop_by)
            except Refused as exc:
                conn.execute(
                    "UPDATE tasks SET status = 'failed', finished_at = ?, note = ? WHERE id = ?",
                    (_now_iso(), f"refused: {exc}", pick["id"]),
                )
                from . import hypotheses

                notify(
                    "WARNING",
                    f"Research task refused: {hypotheses.shown(pick, hypotheses.names())}",
                    str(exc),
                )
                return {"ok": False, "ran": pick["id"], "refused": str(exc)}
            log = log_dir() / f"{pick['id']}.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            fh = log.open("a", encoding="utf-8")
            fh.write(f"\n=== run {pick['runs'] + 1} at {_now_iso()} ET: {' '.join(argv)}\n")
            fh.flush()
            # The task's progress file (core.progress): the job writes it, its children report beside
            # it, and queue-list reads it -- no counting subprocess per row.
            env = dict(os.environ, **{_progress.ENV: str(progress_file(pick["id"]))})
            # What a stop may remove of the declared output: only a file this run created. One there
            # before is an earlier run's, even once this run has rewritten it; one absent then is this
            # run's whatever its time (a file's clock runs coarser than ours).
            had = bool(pick.get("output")) and Path(str(pick["output"])).expanduser().exists()
            since = math.inf if had else -math.inf
            proc = spawn(
                argv,
                stdout=subprocess.PIPE,
                stderr=fh,
                cwd=str(repo_root()),
                text=True,
                # Below normal: unthrottled research takes only the CPU the live and paper loops leave,
                # and the task's replays inherit the class (2026-11-05).
                creationflags=CREATE_NO_WINDOW | _procs.BELOW_NORMAL_PRIORITY_CLASS,
                # POSIX: the task leads its own group, so a stop (`queue-stop`) ends its whole tree
                # without psutil rather than the one pid.
                start_new_session=NEW_SESSION,
                env=env,
            )
            # The opt-out is not inherited from the queue's job: a task left to Windows ran throttled
            # under the service (2026-11-05). The backtest runner opts out each replay it starts.
            _procs.never_throttle_child(proc)
            conn.execute(
                "UPDATE tasks SET status = 'running', started_at = ?, runs = runs + 1, pid = ?, note = NULL,"
                " stop_requested_at = NULL WHERE id = ?",
                (started := _now_iso(), proc.pid, pick["id"]),
            )
        out, stopped = wait_or_stop(proc, lambda: _stop_asked(conn, pick["id"]), stop)
        fh.write(out or "")
        fh.close()
        # Asked after the last look, or ended by another pass's `recover`: a stop all the same, unless
        # the task finished cleanly by itself first, whose result stands.
        if stopped or (proc.returncode != 0 and _stop_asked(conn, pick["id"])):
            with conn:
                ended = end_stopped(
                    conn, {**pick, "started_at": started, "pid": proc.pid}, proc.returncode, since
                )
            from . import hypotheses

            if ended["ended"]:  # one notice, from whichever pass ended the row
                title = hypotheses.shown(pick, hypotheses.names())
                notify("INFO", f"Research task stopped: {title}", ended["note"])
            return {"ok": True, "ran": pick["id"], "status": "cancelled", "exit_code": proc.returncode,
                    "removed": ended["removed"], "recovered": recovered}  # fmt: skip
        report = last_json(out or "")
        status = outcome(pick, proc.returncode, report, now())
        result = result_of(pick, report, log)
        note = "stopped for the backtest-fetch window; resumes after it" if status == "queued" else None
        warning = None
        # A script that exits 0 without writing the conclusion it declared has not concluded.
        if status == "done" and result.get("output_exists") is False:
            status, note = "failed", f"exited 0 but its declared output {pick['output']} was not written"
        # Nor has a row that did nothing it was asked to (`postcheck`).
        if status == "done":
            written = output_doc(pick) if pick["kind"] == "script" else None
            why, warning = postcheck(pick, report, written)
            # A smoke whose result the queue could not record fails now, not after the whole study.
            why = why or unrecordable(pick, written)
            if why:
                status, note = "failed", why
            elif warning:
                note = warning
        if status == "failed" and note is None:
            said = report.get("refused") or report.get("error") or last_line(log)
            note = (
                said
                if result.get("decision")
                else f"exit {proc.returncode}: {said}"
                if said
                else f"exit {proc.returncode}"
            )
        # A fetch that failed one of two ways is queued again by itself, once for each (`lock_retry`,
        # `repeat_pass`); `again` is the count it goes back under.
        again, not_before = None, pick["not_before"]
        if status == "failed":
            if lock_retry(pick, note, proc.returncode):
                again, note = (
                    "lock_retries",
                    "its store was locked by another writer; queued once more to resume",
                )
            elif repeat_pass(pick, note, proc.returncode, report):
                again, note = "repeat_passes", f"{note}; queued once more to ask again"
            elif pick.get("lock_retries") and LOCKED in (note or "").lower():
                note += " (after being queued once more)"
            elif pick.get("repeat_passes") and note.startswith(NOTHING_FETCHED):
                note += " (asked twice)"
        if again:
            # Back to the queue, as a fetch stopped by the blackout goes, to run a little later.
            status = "queued"
            wait_until = now().astimezone(ET) + timedelta(minutes=AGAIN_WAIT_MINUTES)
            not_before = wait_until.strftime("%Y-%m-%dT%H:%M")
        if pick["kind"] == "script" and result.get("output_exists"):
            result["version"] = stamp_output(pick)
        with conn:
            conn.execute(
                "UPDATE tasks SET status = ?, finished_at = ?, pid = NULL, exit_code = ?, note = ?,"
                " result = ?, lock_retries = lock_retries + ?, repeat_passes = repeat_passes + ?,"
                " not_before = ? WHERE id = ?",
                (
                    status,
                    _now_iso() if status != "queued" else None,
                    proc.returncode,
                    note,
                    json.dumps(result),
                    int(again == "lock_retries"),
                    int(again == "repeat_passes"),
                    not_before,
                    pick["id"],
                ),
            )
        # A failure is not told here: the row's note carries why, and the watchdog's standing list
        # (`attention`) says it once, and again whenever a new row joins.
        if status in ("done", "stopped") and pick["study"] not in QUIET_STUDIES:
            from . import hypotheses

            # Named by its study's title; the notice opens with what the study is for.
            known = hypotheses.names()
            title = hypotheses.shown(pick, known)
            purpose = hypotheses.opening(known.get(pick["study"]))
            where = result.get("output") or result.get("input") or str(log)
            said = f"{purpose}{_summary(report) or 'finished'}; {where}"
            doc = output_doc(pick) if status == "done" and pick["kind"] == "script" else None
            words = verdict_words(doc)
            if words:
                # A study that wrote a verdict: name it, and record it on this machine (never the repo).
                said += f"; verdict: {words}; {record_verdict(pick, doc)}"
            if warning:
                notify("WARNING", f"Research task {status} with gaps: {title}", f"{warning}; {said}")
            else:
                notify("INFO", f"Research task {status}: {title}", said)
        return {
            "ok": status != "failed",
            "ran": pick["id"],
            "status": status,
            "exit_code": proc.returncode,
            "recovered": recovered,
        }
    finally:
        conn.close()


def _loaded_sources() -> list[Path]:
    """The source files of every module this process has loaded from the repo checkout."""
    root = repo_root().resolve()
    out = set()
    for mod in list(sys.modules.values()):
        f = getattr(mod, "__file__", None)
        if not f or not f.endswith(".py"):
            continue
        p = Path(f).resolve()
        if root in p.parents:
            out.add(p)
    return sorted(out)


def _digest(p: Path) -> str | None:
    try:
        return hashlib.sha256(p.read_bytes()).hexdigest()
    except OSError:
        return None


def watch_code(files: Iterable[Path] | None = None) -> Callable[[], bool]:
    """A check that says whether any of `files` (default: the source of every repo module loaded now)
    differs from what it was when the watch began. Only the files loaded at the start are watched: a
    module imported later is read from disk then, so it is already the new code."""
    pinned = {p: _digest(p) for p in (_loaded_sources() if files is None else files)}
    return lambda: any(_digest(p) != h for p, h in pinned.items())


def run_ready(
    load_cfg: Callable[[], dict[str, Any]],
    *,
    run: Callable[[dict[str, Any]], dict] | None = None,
    code_changed: Callable[[], bool] | None = None,
    lane: str | None = None,
) -> dict:
    """Run ready rows one after another until none is ready: a queue job (one lane, or both as one). Config is
    read again before each row, so a blackout or interval changed mid-chain applies to the next one.
    It stops after a row put back to `queued` (a fetch stopped for the blackout), so a row is never
    retried in a loop; every other outcome is final, and a finished row is never picked again. It
    also stops, before starting a row, once its own code has changed on disk (`watch_code`): the
    next interval's process runs the rest on the new code."""
    run = run or (lambda cfg: run_next(cfg, lane=lane))
    code_changed = code_changed or watch_code()
    ran: list[dict] = []
    out: dict = {}
    while True:
        if code_changed():
            ok = all(r.get("ok", True) for r in ran)
            why = "the queue's code changed on disk since this job started; the next run takes the rest"
            return {"ok": ok, "ran": [r["ran"] for r in ran], "runs": ran, "last": out, "restart": why}
        out = run(load_cfg())
        if out.get("ran") is None:
            break
        ran.append(out)
        if out.get("status") == "queued":
            break
    ok = all(r.get("ok", True) for r in ran)
    return {"ok": ok, "ran": [r["ran"] for r in ran], "runs": ran, "last": out}


def _summary(report: dict) -> str:
    keys = ("complete", "empty", "refused", "rows", "seconds", "stopped")
    return ", ".join(f"{k} {report[k]}" for k in keys if k in report)
