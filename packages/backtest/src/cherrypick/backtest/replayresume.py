"""An automations replay that a reboot cuts short carries on from the session it stopped at (#1636).

A caller of `cherrypick.automations.driver.run` that replays session by session on one `Book` (the
Builder's backtest, `scripts/automation_backtest.py`, and the settings grid and advisor variants through
`scripts/exit_grid.py`'s `replay`, and item 90's study, `scripts/signal_entries_item90.py`, for each of
its two passes) opens a `Resume` with what its replay reads,
skips the sessions it says are done, and hands it the book after each session:

    rs = replayresume.open_resume("automation_backtest-run", parts, CODE)
    book, done = rs.start(driver.Book, sessions)
    for session in sessions:
        if session in done:
            continue
        book = driver.run(..., [session], book=book)
        rs.saved(book, session)
    ... write the result ...
    rs.finish()

The driver itself is unchanged, and so is every result: a resumed replay's book is the one an
uninterrupted replay would hold, because the driver carries nothing between sessions but the book.

**The key** is every input the caller names (`parts`: the arms, the symbol, the sessions, the
source and its store, the costs, the vol index closes up to the last session) and the code the
replay runs: the committed tree of each named source tree (`code_pin`). A run whose key matches a
stopped one carries on from it. Anything else starts afresh: other inputs, other code, uncommitted
changes in that code (nothing is saved then), a run that is still going (its file names its
process; this run neither reads nor writes it), or saved sessions that are not this run's first ones
in order. A failed save stops the saving, never the run. Inputs a caller leaves out of `parts` are
not checked, so it names every one that can change between a stop and its retry.

**The state** (the book and the sessions done) is pickled, written whole or not at all, at most
every `EVERY_S` seconds, so a stop loses at most that much replay. It lives under the backtest
results directory (`replays/pending/`), the licensed tree `purge` clears, since a book holds
replayed vendor quotes. `finish` deletes it once the result is written.
"""

from __future__ import annotations

import os
import pickle
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from cherrypick.core import looplock
from cherrypick.core.jsonio import canonical_sha256, replace_with_retry

from . import paths

#: The longest a stop can cost, in seconds of replay: the book is saved no more often than this.
EVERY_S = 60.0
#: The repo root: this file sits at packages/backtest/src/cherrypick/backtest/.
REPO = Path(__file__).resolve().parents[5]


def code_pin(trees: tuple[str, ...], repo: Path | None = None, run=subprocess.run) -> str | None:
    """The committed tree (or file) of each repo-relative path in `trees`, joined, with `+dirty` when
    any has uncommitted changes. None when one cannot be read (not a checkout, a path not committed)."""
    repo = repo or REPO
    pins = []
    try:
        for tree in trees:
            r = run(["git", "-C", str(repo), "rev-parse", f"HEAD:{tree}"], capture_output=True, text=True)
            if r.returncode != 0 or not r.stdout.strip():
                return None
            pins.append(r.stdout.strip())
        dirty = run(
            ["git", "-C", str(repo), "status", "--porcelain", "--", *trees], capture_output=True, text=True
        )
    except OSError:
        return None
    if dirty.returncode != 0:
        return None
    return ",".join(pins) + ("+dirty" if dirty.stdout.strip() else "")


def pending_dir() -> Path:
    return paths.results_dir() / "replays" / "pending"


def resume_key(job: str, parts: dict, code: str) -> str:
    return canonical_sha256({"job": job, "parts": parts, "code": code})[:16]


class Resume:
    """One replay's saved state. `path` None: nothing is read or saved (a run that cannot resume)."""

    def __init__(
        self, path: Path | None, why_not: str | None = None, *, clock: Callable[[], float] = time.monotonic
    ):
        self.path, self.why_not, self._clock = path, why_not, clock
        self._done: list[str] = []
        self._last = clock()

    def start(self, new_book: Callable[[], Any], sessions: list[str]) -> tuple[Any, list[str]]:
        """The stopped run's book and the sessions it finished (the first of `sessions`, in order), or
        a new book and none."""
        state = _read(self.path) if self.path is not None and self.path.is_file() else None
        if state is None:
            return new_book(), []
        owner = state.get("pid")
        if owner and owner != os.getpid() and _alive(owner, self.path):
            self.path, self.why_not = None, f"another run (pid {owner}) is replaying it"
            return new_book(), []
        done = list(state["done"])
        if done != sessions[: len(done)]:
            # The book is cumulative: only a stop after the first sessions, in order, can carry on.
            return new_book(), []
        self._done = done
        return state["book"], list(done)

    def saved(self, book: Any, session: str) -> None:
        """Record `session` done with `book` as it stands after it, written once `EVERY_S` has passed
        since the last write."""
        if self.path is None or self.why_not:
            return
        self._done.append(session)
        now = self._clock()
        if now - self._last >= EVERY_S:
            try:
                self._write(book)
            except Exception as exc:  # noqa: BLE001 -- saving only spares a retry; it never stops a run
                # No more saves; `finish` still clears what an earlier one wrote.
                self.why_not = f"saving failed: {type(exc).__name__}: {exc}"
                self._tmp().unlink(missing_ok=True)
                return
            self._last = now

    def finish(self) -> None:
        """The result is written: the saved state goes."""
        if self.path is not None:
            self.path.unlink(missing_ok=True)

    def _tmp(self) -> Path:
        return self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")

    def _write(self, book: Any) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._tmp()
        with open(tmp, "wb") as fh:
            pickle.dump(
                {"pid": os.getpid(), "done": self._done, "book": book}, fh, protocol=pickle.HIGHEST_PROTOCOL
            )
            fh.flush()
            os.fsync(fh.fileno())
        replace_with_retry(tmp, self.path)


def open_resume(job: str, parts: dict, trees: tuple[str, ...], *, code: str | None = None) -> Resume:
    """The resume for a replay of `parts` on the code in `trees` (`code`, when the caller already has
    the pin). One that cannot resume says why in `why_not`."""
    code = code if code is not None else code_pin(trees)
    if code is None:
        return Resume(None, "its code is not a committed checkout")
    if code.endswith("+dirty"):
        return Resume(None, "its code has uncommitted changes")
    return Resume(pending_dir() / f"{job}-{resume_key(job, parts, code)}.pkl")


def _read(path: Path) -> dict | None:
    try:
        with open(path, "rb") as fh:
            state = pickle.load(fh)  # noqa: S301 -- written by this module under the user's own home
    except Exception:  # noqa: BLE001 -- an unreadable state is a fresh start, never a failed run
        return None
    if not isinstance(state, dict) or not isinstance(state.get("done"), list) or "book" not in state:
        return None
    return state


def _alive(pid: int, path: Path) -> bool:
    if not looplock.pid_alive(pid):
        return False
    try:
        return not looplock.pid_reused(pid, path.stat().st_mtime)
    except OSError:
        return False
