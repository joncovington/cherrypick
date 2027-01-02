"""Rebuild an intraday chain store so that it keeps each row once (`lean-store`).

`intraday_chain_quotes` has a six-column key, and SQLite keeps an ordinary table's key twice: in the row
and in the key's index. The same table `WITHOUT ROWID` is stored in its key's own index, once. Every
query reads the same, and the fetch writes to it as before: its `CREATE TABLE IF NOT EXISTS` finds the
table there.

**What a pass does**, one store at a time:

1. takes the vendor session's lock, which every fetch holds while it writes, so none can write meanwhile
   (a fetch that starts waits its turn), and folds the store's write-ahead log into it;
2. builds `<store>.lean` beside it, a session at a time in key order;
3. checks it (below), then swaps the two names. The old file stays as `<store>.fat` until `drop_old`.

**The checks.** For every symbol and session, each old row is looked up in the new file by its key and
every value compared, and both files must hold the same number of rows there and the same sessions.
The request log must be the same row for row, and SQLite's `quick_check` must pass.

**If it stops anywhere**, the store is as it was: until the swap it is only read, and a swap that fails
halfway is undone. A half-built file is thrown away by the next pass.

**Run it while no study reads the store.** On Windows an open store cannot be renamed, so the swap waits
for its readers and then gives up. Elsewhere a reader keeps the old file it opened, which is as good.

Both extra files sit in the licensed vendor directory, so the backup skips them and `purge` removes them.
Nothing a study runs on may import this module: it would mark finished results stale.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import time
from pathlib import Path

from cherrypick.core import progress as core_progress
from cherrypick.core.intradaychains import MONTHS

from . import intradayfetch
from .vendor import VendorRefusal, thetadata

JOB = "backtest-lean-store"
QUOTES, REQUESTS = "intraday_chain_quotes", "intraday_chain_requests"
KEY = ("symbol", "session", "expiration", "bar", "strike", "right")
VALUES = ("bid", "ask", "delta", "iv", "underlying")
#: The most of the old file's size a rebuilt one is expected to take (samples of every store: 0.57).
SPACE_SHARE = 0.65
#: How long the swap waits for a reader to let go of the store, in seconds.
SWAP_WAIT_S = 120
#: SQLite instructions between two signs of life while it checks a whole file in one call.
BEAT = 50_000_000


class Stopped(Exception):
    """The pass cannot go on; the store is as it was."""


def _beside(path: Path, suffix: str) -> Path:
    return path.with_name(path.name + suffix)


def _sidecars(path: Path) -> tuple[Path, Path]:
    return _beside(path, "-wal"), _beside(path, "-shm")


def _uri(path: Path, mode: str) -> str:
    return f"{path.resolve().as_uri()}?mode={mode}"


def _schema(path: Path) -> dict[str, str]:
    """{table: its DDL}. Refused unless the store holds its two tables and nothing else, bar the list of
    the months it has moved (`monthstore`, which leaves a store lean)."""
    conn = sqlite3.connect(_uri(path, "ro"), uri=True)
    try:
        rows = conn.execute("SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL").fetchall()
        have = {name: sql for name, sql in rows}
        if set(have) - {MONTHS} != {QUOTES, REQUESTS}:
            raise Stopped(f"{path.name} does not hold the two intraday tables alone: {sorted(have)}")
        columns = tuple(c[1] for c in conn.execute(f"PRAGMA table_info({QUOTES})"))
        if columns != KEY + VALUES:
            raise Stopped(f"{path.name}'s quotes have other columns: {', '.join(columns)}")
        return have
    finally:
        conn.close()


def is_lean(ddl: str) -> bool:
    return "WITHOUT ROWID" in " ".join(ddl.upper().split())


def _sessions(conn: sqlite3.Connection, db: str) -> list[tuple[str, str]]:
    """Every (symbol, session) with rows, one key seek each: a `SELECT DISTINCT` would read the store."""
    out: list[tuple[str, str]] = []
    symbol = ""
    while (
        symbol := conn.execute(
            f"SELECT MIN(symbol) FROM {db}.{QUOTES} WHERE symbol > ?", (symbol,)
        ).fetchone()[0]
    ) is not None:
        day = ""
        sql = f"SELECT MIN(session) FROM {db}.{QUOTES} WHERE symbol = ? AND session > ?"
        while (day := conn.execute(sql, (symbol, day)).fetchone()[0]) is not None:
            out.append((symbol, day))
    return out


def _merge_log(path: Path) -> None:
    """Fold the store's write-ahead log into it, so the one file is all of it."""
    conn = sqlite3.connect(_uri(path, "rw"), uri=True, timeout=60)
    try:
        busy = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
    finally:
        conn.close()
    if busy or _unmerged(path):
        raise Stopped(f"{path.name} is being read or written; its log could not be merged")


def _unmerged(path: Path) -> bool:
    wal = _sidecars(path)[0]
    return wal.exists() and wal.stat().st_size > 0


def _state(path: Path) -> tuple[int, int, bool]:
    st = path.stat()
    return st.st_size, st.st_mtime_ns, _unmerged(path)


def _build(path: Path, new: Path, ddl: dict[str, str], rep: core_progress.Reporter) -> int:
    """Write the lean copy; returns its rows. It is thrown away if anything stops, so it is written
    without a journal."""
    conn = sqlite3.connect(_uri(new, "rwc"), uri=True, isolation_level=None)
    try:
        conn.execute("ATTACH ? AS old", (_uri(path, "ro"),))
        conn.execute(f"PRAGMA main.page_size = {conn.execute('PRAGMA old.page_size').fetchone()[0]}")
        for setting in ("journal_mode = OFF", "synchronous = OFF", "cache_size = -262144"):
            conn.execute(f"PRAGMA main.{setting}")
        conn.execute(ddl[REQUESTS])
        conn.execute(f"{ddl[QUOTES].rstrip().rstrip(';')} WITHOUT ROWID")
        conn.execute(f"INSERT INTO main.{REQUESTS} SELECT * FROM old.{REQUESTS}")
        todo = _sessions(conn, "old")
        rep.split("copy", [s for s, _ in todo], unit="sessions")
        rows = 0
        for symbol, day in todo:
            rows += conn.execute(
                f"INSERT INTO main.{QUOTES} SELECT * FROM old.{QUOTES} WHERE symbol = ? AND session = ? "
                f"ORDER BY {', '.join(KEY)}",
                (symbol, day),
            ).rowcount
            rep.advance("copy", key=symbol, current=f"{symbol} {day}")
        return rows
    finally:
        conn.close()


def compare(old: Path, new: Path, rep: core_progress.Reporter) -> list[str]:
    """What differs between the two files' contents; empty when they hold the same."""
    conn = sqlite3.connect(_uri(new, "ro"), uri=True)
    try:
        conn.execute("ATTACH ? AS old", (_uri(old, "ro"),))
        todo = _sessions(conn, "old")
        if todo != _sessions(conn, "main"):
            return ["the two files hold different sessions"]
        rep.split("compare", [s for s, _ in todo], unit="sessions")
        where = "WHERE symbol = ? AND session = ?"
        same = (
            f"SELECT COUNT(*) FROM old.{QUOTES} o CROSS JOIN main.{QUOTES} n ON "
            + " AND ".join(f"n.{c} = o.{c}" for c in KEY)
            + " WHERE o.symbol = ? AND o.session = ? AND "
            + " AND ".join(f"n.{c} IS o.{c}" for c in VALUES)
        )
        found = []
        for symbol, day in todo:
            counts = [
                conn.execute(f"SELECT COUNT(*) FROM {db}.{QUOTES} {where}", (symbol, day)).fetchone()[0]
                for db in ("old", "main")
            ] + [conn.execute(same, (symbol, day)).fetchone()[0]]
            if len(set(counts)) > 1:
                found.append("{} {}: {} rows before, {} after, {} the same".format(symbol, day, *counts))
            rep.advance("compare", key=symbol, current=f"{symbol} {day}")
        for a, b in (("old", "main"), ("main", "old")):
            only = f"SELECT COUNT(*) FROM (SELECT * FROM {a}.{REQUESTS} EXCEPT SELECT * FROM {b}.{REQUESTS})"
            if n := conn.execute(only).fetchone()[0]:
                found.append(f"{n} rows of the request log are only in the {a} file")
        return found
    finally:
        conn.close()


def _quick_check(path: Path, rep: core_progress.Reporter) -> str:
    rep.phase("check", total=1, unit="files")
    conn = sqlite3.connect(_uri(path, "ro"), uri=True)
    try:
        conn.set_progress_handler(rep.flush, BEAT)  # it answers None, which lets SQLite carry on
        found = conn.execute("PRAGMA quick_check").fetchone()[0]
    finally:
        conn.close()
    rep.advance("check")
    return found


def _settle(path: Path) -> None:
    """Put the finished file in the journal mode every store is in, and on the disk."""
    conn = sqlite3.connect(_uri(path, "rw"), uri=True)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
    finally:
        conn.close()
    with open(path, "rb+") as fh:
        os.fsync(fh.fileno())
    if any(p.exists() for p in _sidecars(path)):
        raise Stopped(f"{path.name} did not close cleanly")


def _swap(path: Path, new: Path, fat: Path) -> None:
    """Give the store's name to the new file and keep the old one as `fat`. Undone when it fails."""
    until = time.monotonic() + SWAP_WAIT_S
    while True:
        try:
            os.rename(path, fat)
            break
        except PermissionError as exc:  # Windows: something has it open
            if time.monotonic() >= until:
                raise Stopped(f"{path.name} stayed open elsewhere for {SWAP_WAIT_S} s: {exc}") from exc
            time.sleep(1)
    try:
        # The old file's log is empty (checked just before). Left here it would sit beside the new file.
        for side in _sidecars(path):
            side.unlink(missing_ok=True)
        os.rename(new, path)
    except OSError as exc:
        os.rename(fat, path)
        raise Stopped(
            f"the new file could not take the store's name, so the old one has it back: {exc}"
        ) from exc


def run(settings: dict, store: str, *, apply: bool = False) -> dict:
    """Rebuild one store (or say what a pass would do, without `apply`), and report what was done."""
    report: dict = {"ok": False, "dry_run": not apply, "store": store}
    try:
        path = intradayfetch.db_path(settings, store)
        new, fat = _beside(path, ".lean"), _beside(path, ".fat")
        if not path.exists():
            raise Stopped(f"{store} is not on disk")
        ddl = _schema(path)
        report |= {"lean": is_lean(ddl[QUOTES]), "bytes_before": path.stat().st_size}
        if report["lean"]:
            return report | {"ok": True}
        if fat.exists():
            raise Stopped(f"{fat.name} is still there from an earlier pass")
        need, free = int(path.stat().st_size * SPACE_SHARE), shutil.disk_usage(path.parent).free
        report |= {"bytes_needed": need, "bytes_free": free}
        if free < need:
            raise Stopped("not enough free disk for a second copy")
        if not apply:
            return report | {"ok": True}
        lock = thetadata.take_session(wait_seconds=0)
        try:
            return report | _convert(path, new, fat, ddl)
        finally:
            thetadata.release_session(lock)
    except (Stopped, ValueError, sqlite3.Error, OSError) as exc:
        return report | {"error": str(exc)}
    except VendorRefusal as exc:
        return report | {"error": f"a fetch is running: {exc.detail}"}


def _convert(path: Path, new: Path, fat: Path, ddl: dict[str, str]) -> dict:
    seconds: dict[str, float] = {}

    def timed(step: str, fn, *args):
        began = time.monotonic()
        try:
            return fn(*args)
        finally:
            seconds[step] = round(time.monotonic() - began, 1)

    for left in (new, *_sidecars(new), _beside(new, "-journal")):
        left.unlink(missing_ok=True)
    with core_progress.Reporter(JOB) as rep:
        _merge_log(path)
        before = _state(path)
        rows = timed("copy", _build, path, new, ddl, rep)
        if found := timed("compare", compare, path, new, rep):
            raise Stopped(f"the copy differs, so nothing was swapped: {'; '.join(found[:5])}")
        if (word := timed("check", _quick_check, new, rep)) != "ok":
            raise Stopped(f"the copy fails quick_check, so nothing was swapped: {word}")
        _settle(new)
        if _state(path) != before:
            raise Stopped(f"{path.name} was written during the pass, so nothing was swapped")
        timed("swap", _swap, path, new, fat)
    return {"ok": True, "lean": True, "rows": rows, "bytes_after": path.stat().st_size, "kept": fat.name,
            "seconds": seconds}  # fmt: skip


def drop_old(settings: dict, store: str, *, apply: bool = False) -> dict:
    """Delete the old file a pass kept, once the store itself is lean (or name it, without `apply`)."""
    report: dict = {"ok": False, "dry_run": not apply, "store": store}
    try:
        path = intradayfetch.db_path(settings, store)
        fat = _beside(path, ".fat")
        if not fat.exists():
            raise Stopped(f"no old file is kept for {store}")
        if not path.exists() or not is_lean(_schema(path)[QUOTES]):
            raise Stopped(f"{store} is not rebuilt, so {fat.name} is the only copy")
        report |= {"old": fat.name, "bytes": fat.stat().st_size}
        if apply:
            for f in (fat, *_sidecars(fat)):
                f.unlink(missing_ok=True)
        return report | {"ok": True}
    except (Stopped, ValueError, sqlite3.Error, OSError) as exc:
        return report | {"error": str(exc)}


def run_all(settings: dict, *, apply: bool = False, drop: bool = False, log=lambda _line: None) -> dict:
    """Rebuild every intraday store on disk that is not lean yet, the smallest first, and stop at the
    first that fails. With `drop`, each store's old file goes once that store has passed, so the disk
    needs room for one copy of the largest store rather than of all. A second run carries on."""
    here = [
        (p.stat().st_size, n)
        for n in intradayfetch.STORES
        if (p := intradayfetch.db_path(settings, n)).exists()
    ]
    report: dict = {"ok": True, "dry_run": not apply, "drop_old": drop, "stores": []}
    for _, name in sorted(here):
        done = run(settings, name, apply=apply)
        if done["ok"] and apply and drop and _beside(intradayfetch.db_path(settings, name), ".fat").exists():
            done["dropped"] = drop_old(settings, name, apply=True)
            done["ok"] = done["dropped"]["ok"]
        report["stores"].append(done)
        word = "done" if apply else "rebuilt already" if done.get("lean") else "to rebuild"
        log(f"{name}: {done.get('error') or word}")
        # A dry run asks each store on its own, so one too large for the disk today hides no other.
        if apply and not done["ok"]:
            break
    report["ok"] = all(d["ok"] for d in report["stores"])
    return report
