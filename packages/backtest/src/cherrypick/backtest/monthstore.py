"""Move an intraday store's closed months to Parquet (`month-store`).

A quote row takes about 90 bytes in SQLite and 11 to 18 in a compressed column file. A month that is over
is no longer written to, bar a late answer or two, so each (symbol, month) becomes one Parquet file in
`<store>.months/` and the store keeps the newest `KEEP_MONTHS` months, the whole request log, and a table
saying which months have moved (`core.intradaychains`, the one reader of both).

**What a pass does**, one store at a time:

1. takes the vendor session's lock, so no fetch writes meanwhile, and folds the store's log into it;
2. writes each closed month still in SQLite to a new file, in key order. A month that moved before and has
   rows or answers since is written again whole, old and new together, as a file of another name;
3. builds `<store>.new`: the request log, the months kept, and the table of moved months;
4. reads **every** expiry of the old store and of the new one through the reader, and compares every row
   and value, the request log row for row, and runs `quick_check` on the new file;
5. swaps the two names. The old file stays as `<store>.fat` until `drop_old`.

**If it stops anywhere before the swap** the store is as it was: it names none of the new files, so nothing
reads them, and the next pass clears them. The swap is the one step that puts them to use.

It works on the full set's stores only (`fullset.INTRADAY_STORES`). `intraday_chains.db` has the same
tables, but finished study scripts query it directly, so it must keep every row itself.

Everything it writes sits in the licensed vendor directory: the backup skips it and `purge` removes it.
Nothing a study runs on may import this module: it would mark finished results stale.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from cherrypick.core import intradaychains as ic
from cherrypick.core import progress as core_progress
from cherrypick.core.clock import ET

from . import fullset, intradayfetch, leanstore
from .leanstore import KEY, QUOTES, REQUESTS, Stopped, _beside, _sidecars, _uri
from .vendor import VendorRefusal, thetadata

JOB = "backtest-month-store"
#: The newest calendar months a store keeps in SQLite, this one included: where the fetch writes.
KEEP_MONTHS = 2
#: The Parquet files' rows a block: a read takes whole blocks, and an expiry's day is 5 to 35 thousand.
BLOCK_ROWS = 32_768
#: The most of the store's own size a pass may need for its files and new store (pilot: under a quarter).
SPACE_SHARE = 0.4
#: Months written or compared at once, each in a process of its own.
WORKERS = 4


def first_kept(today: str) -> str:
    """The oldest month ("YYYY-MM") that stays in SQLite on `today`."""
    n = int(today[:4]) * 12 + int(today[5:7]) - KEEP_MONTHS
    return f"{n // 12:04d}-{n % 12 + 1:02d}"


def _sessions(path: Path) -> list[tuple[str, str]]:
    conn = sqlite3.connect(_uri(path, "ro"), uri=True)
    try:
        return leanstore._sessions(conn, "main")
    finally:
        conn.close()


def _touched(path: Path, months: dict[tuple[str, str], ic.Month]) -> set[tuple[str, str]]:
    """The moved months the request log has an answer for since they moved."""
    if not months:
        return set()
    conn = sqlite3.connect(_uri(path, "ro"), uri=True)
    try:
        since = min(m.moved_at for m in months.values())
        return {
            (symbol, session[:7])
            for symbol, session, at in conn.execute(
                f"SELECT symbol, session, fetched_at FROM {REQUESTS} "
                "WHERE status IN ('complete', 'empty') AND fetched_at > ?",
                (since,),
            )
            if (symbol, session[:7]) in months and at > months[symbol, session[:7]].moved_at
        }
    finally:
        conn.close()


def _last_answer(path: Path) -> float:
    """The newest time in the request log. A month is never stamped as moved before an answer its file
    holds, even when the clock has been set back since."""
    conn = sqlite3.connect(_uri(path, "ro"), uri=True)
    try:
        return conn.execute(f"SELECT MAX(fetched_at) FROM {REQUESTS}").fetchone()[0] or 0.0
    finally:
        conn.close()


def _moved(path: Path) -> dict[tuple[str, str], ic.Month]:
    conn = sqlite3.connect(_uri(path, "ro"), uri=True)
    try:
        return ic.moved_months(conn)
    finally:
        conn.close()


def _plan(path: Path, kept_from: str) -> tuple[dict, set[tuple[str, str]], list[tuple[str, str]]]:
    """(the moved months, the (symbol, month) pairs to write, the (symbol, session) pairs that stay)."""
    moved, days = _moved(path), _sessions(path)
    todo = {(s, d[:7]) for s, d in days if d[:7] < kept_from} | _touched(path, moved)
    return moved, todo, [(s, d) for s, d in days if (s, d[:7]) not in todo]


def _write_month(path: str, symbol: str, month: str, file: str) -> tuple[str, str, int, dict]:
    """Write one month as the reader answers it now, whether or not part of it moved before."""
    import polars as pl

    store = ic.IntradayChains.open(path)
    try:
        frames, held = [], {}
        for day in store.sessions(symbol, month):
            for exp in store.expirations(symbol, day):
                frame = store.frame(symbol, day, exp)
                frames.append(
                    frame.select(pl.lit(day).alias("session"), pl.lit(exp).alias("expiration"), *ic.COLUMNS)
                )
                held.setdefault(day, []).append(exp)
    finally:
        store.close()
    if not frames:
        return symbol, month, 0, {}
    whole = pl.concat(frames)
    with open(file, "xb") as fh:
        whole.write_parquet(fh, compression="zstd", compression_level=3, row_group_size=BLOCK_ROWS)
        fh.flush()
        os.fsync(fh.fileno())
    return symbol, month, len(whole), held


def _compare_month(
    old: str, new: str, months: str, symbol: str, month: str
) -> tuple[str, str, int, list[str]]:
    """Every row of a symbol's month, read through the reader from both stores: (.., rows, differences)."""
    a = ic.IntradayChains.open(old)
    b = ic.IntradayChains.open(new, months=Path(months))
    found, rows = [], 0
    try:
        days = a.sessions(symbol, month)
        if days != b.sessions(symbol, month):
            return symbol, month, 0, [f"{symbol} {month}: other sessions"]
        for day in days:
            expiries = a.expirations(symbol, day)
            if expiries != b.expirations(symbol, day):
                found.append(f"{symbol} {day}: other expiries")
                continue
            for exp in expiries:
                one, two = a.frame(symbol, day, exp), b.frame(symbol, day, exp)
                rows += len(one)
                if not one.equals(two):
                    found.append(
                        f"{symbol} {day} {exp}: {len(one)} rows before, {len(two)} after, not the same"
                    )
        return symbol, month, rows, found
    finally:
        a.close()
        b.close()


def _build(
    path: Path, new: Path, stay: list[tuple[str, str]], months: dict[tuple[str, str], ic.Month]
) -> int:
    """Write the new store; returns the quote rows it keeps. Thrown away if anything stops."""
    ddl = leanstore._schema(path)
    conn = sqlite3.connect(_uri(new, "rwc"), uri=True, isolation_level=None)
    try:
        conn.execute("ATTACH ? AS old", (_uri(path, "ro"),))
        conn.execute(f"PRAGMA main.page_size = {conn.execute('PRAGMA old.page_size').fetchone()[0]}")
        for setting in ("journal_mode = OFF", "synchronous = OFF", "cache_size = -262144"):
            conn.execute(f"PRAGMA main.{setting}")
        conn.execute(ddl[REQUESTS])
        lean = "" if leanstore.is_lean(ddl[QUOTES]) else " WITHOUT ROWID"
        conn.execute(f"{ddl[QUOTES].rstrip().rstrip(';')}{lean}")
        conn.execute(ic.MONTHS_SCHEMA)
        conn.execute(f"INSERT INTO main.{REQUESTS} SELECT * FROM old.{REQUESTS}")
        conn.executemany(
            f"INSERT INTO main.{ic.MONTHS} (symbol, month, file, rows, held, moved_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [(*k, m.file, m.rows, json.dumps(m.held), m.moved_at) for k, m in sorted(months.items())],
        )
        return sum(
            conn.execute(
                f"INSERT INTO main.{QUOTES} SELECT * FROM old.{QUOTES} WHERE symbol = ? AND session = ? "
                f"ORDER BY {', '.join(KEY)}",
                pair,
            ).rowcount
            for pair in stay
        )
    finally:
        conn.close()


def _log_differs(old: Path, new: Path) -> list[str]:
    conn = sqlite3.connect(_uri(new, "ro"), uri=True)
    try:
        conn.execute("ATTACH ? AS old", (_uri(old, "ro"),))
        found = []
        for a, b in (("old", "main"), ("main", "old")):
            only = f"SELECT COUNT(*) FROM (SELECT * FROM {a}.{REQUESTS} EXCEPT SELECT * FROM {b}.{REQUESTS})"
            if n := conn.execute(only).fetchone()[0]:
                found.append(
                    f"{n} rows of the request log are only in the {'old' if a == 'old' else 'new'} file"
                )
        return found
    finally:
        conn.close()


def _each(fn, jobs: list[tuple], phase: str, rep: core_progress.Reporter, workers: int) -> list[tuple]:
    """`fn` over `jobs` in processes, one progress count each. Its jobs name symbol and month last but
    one, and every answer starts with them."""
    out = []
    with ProcessPoolExecutor(max_workers=max(1, workers)) as pool:
        waiting = [pool.submit(fn, *job) for job in jobs]
        try:
            for done in as_completed(waiting):
                answer = done.result()
                out.append(answer)
                rep.advance(phase, key=answer[0], current=f"{answer[0]} {answer[1]}")
        except BaseException:
            pool.shutdown(wait=True, cancel_futures=True)
            raise
    return out


def _clear_strays(folder: Path, named: set[str]) -> None:
    """Delete the month files the store does not name: an unfinished pass's, or one replaced since."""
    for f in folder.glob("*.parquet"):
        if f.name not in named:
            try:
                f.unlink()
            except PermissionError:  # Windows: a reader still has it; the next pass takes it
                pass


def run(settings: dict, store: str, *, apply: bool = False, workers: int = WORKERS, today: str | None = None):
    """Move one store's closed months (or say what a pass would move, without `apply`)."""
    report: dict = {"ok": False, "dry_run": not apply, "store": store}
    try:
        if store not in fullset.INTRADAY_STORES:
            raise Stopped(f"{store} is not one of the full set's intraday stores")
        path = intradayfetch.db_path(settings, store)
        if not path.exists():
            raise Stopped(f"{store} is not on disk")
        leanstore._schema(path)
        kept_from = first_kept(today or datetime.now(ET).date().isoformat())
        report |= {"keeps_from": kept_from, "bytes_before": _size(path)}
        fat = _beside(path, ".fat")
        if not apply:
            _, todo, _ = _plan(path, kept_from)
            return report | {"ok": True, "months": len(todo)}
        if fat.exists():
            raise Stopped(f"{fat.name} is still there from an earlier pass")
        lock = thetadata.take_session(wait_seconds=0)
        try:
            return report | _move(path, fat, kept_from, workers)
        finally:
            thetadata.release_session(lock)
    except (Stopped, ic.MonthMissing, ValueError, sqlite3.Error, OSError) as exc:
        return report | {"error": str(exc)}
    except VendorRefusal as exc:
        return report | {"error": f"a fetch is running: {exc.detail}"}


def _size(path: Path) -> int:
    """A store's bytes: its file and its months' files."""
    return path.stat().st_size + sum(f.stat().st_size for f in ic.months_dir(path).glob("*.parquet"))


def _move(path: Path, fat: Path, kept_from: str, workers: int) -> dict:
    new, folder = _beside(path, ".new"), ic.months_dir(path)
    for left in (new, *_sidecars(new), _beside(new, "-journal")):
        left.unlink(missing_ok=True)
    began = time.monotonic()
    with core_progress.Reporter(JOB) as rep:
        leanstore._merge_log(path)
        before = leanstore._state(path)
        moved, todo, stay = _plan(path, kept_from)
        _clear_strays(folder, {m.file for m in moved.values()})
        if not todo:
            return {"ok": True, "months": 0}
        need, free = int(path.stat().st_size * SPACE_SHARE), shutil.disk_usage(path.parent).free
        if free < need:
            raise Stopped(f"not enough free disk: {free} bytes, and a pass may need {need}")
        folder.mkdir(exist_ok=True)
        at = max(time.time(), _last_answer(path))
        names = {(s, m): f"{s}-{m}.{int(at * 1000)}.parquet" for s, m in todo}
        rep.split("write", [s for s, _ in todo], unit="months")
        jobs = [(str(path), s, m, str(folder / names[s, m])) for s, m in sorted(todo)]
        months = {k: m for k, m in moved.items() if k not in todo}
        for symbol, month, rows, held in _each(_write_month, jobs, "write", rep, workers):
            if rows:
                months[symbol, month] = ic.Month(names[symbol, month], rows, held, at)
        rep.phase("build", total=1, unit="files")
        kept = _build(path, new, stay, months)
        rep.advance("build")
        # Each store's months: the old one's own rows and any it had moved, all of them read again.
        every = sorted({(s, d[:7]) for s, d in stay} | todo | set(moved))
        rep.split("compare", [s for s, _ in every], unit="months")
        jobs = [(str(path), str(new), str(folder), s, m) for s, m in every]
        answers = _each(_compare_month, jobs, "compare", rep, workers)
        found = [line for a in answers for line in a[3]] + _log_differs(path, new)
        if _sessions(new) != stay:
            found.append("the new store holds other sessions than the ones that stay")
        if found:
            raise Stopped(f"the new store differs, so nothing was swapped: {'; '.join(found[:5])}")
        rows = sum(a[2] for a in answers)
        if rows != kept + sum(m.rows for m in months.values()):
            raise Stopped("the new store holds rows the comparison did not read, so nothing was swapped")
        if (word := leanstore._quick_check(new, rep)) != "ok":
            raise Stopped(f"the new store fails quick_check, so nothing was swapped: {word}")
        leanstore._settle(new)
        if leanstore._state(path) != before:
            raise Stopped(f"{path.name} was written during the pass, so nothing was swapped")
        leanstore._swap(path, new, fat)
    return {"ok": True, "months": len(todo), "rows": rows, "rows_in_sqlite": kept, "kept": fat.name,
            "bytes_after": _size(path), "seconds": round(time.monotonic() - began, 1)}  # fmt: skip


def drop_old(settings: dict, store: str, *, apply: bool = False) -> dict:
    """Delete the old file a pass kept, and the month files only it named. Refused unless every file the
    store names is there."""
    report: dict = {"ok": False, "dry_run": not apply, "store": store}
    try:
        path = intradayfetch.db_path(settings, store)
        fat = _beside(path, ".fat")
        if not fat.exists():
            raise Stopped(f"no old file is kept for {store}")
        named = {m.file for m in _moved(path).values()} if path.exists() else set()
        if not named:
            raise Stopped(f"{store} has moved no months, so {fat.name} is the only copy")
        if gone := sorted(f for f in named if not (ic.months_dir(path) / f).is_file()):
            raise Stopped(f"{store} names month files that are not there, so {fat.name} stays: {gone[0]}")
        report |= {"old": fat.name, "bytes": fat.stat().st_size}
        if apply:
            for f in (fat, *_sidecars(fat)):
                f.unlink(missing_ok=True)
            _clear_strays(ic.months_dir(path), named)
        return report | {"ok": True}
    except (Stopped, ValueError, sqlite3.Error, OSError) as exc:
        return report | {"error": str(exc)}


def run_all(settings: dict, *, apply: bool = False, drop: bool = False, workers: int = WORKERS,
            log=lambda _line: None) -> dict:  # fmt: skip
    """Move every full-set store's closed months, the smallest store first, and stop at the first that
    fails. With `drop`, each old file goes once its store has passed. A second run carries on."""
    here = [(p.stat().st_size, n) for n in fullset.INTRADAY_STORES
            if (p := intradayfetch.db_path(settings, n)).exists()]  # fmt: skip
    report: dict = {"ok": True, "dry_run": not apply, "drop_old": drop, "stores": []}
    for _, name in sorted(here):
        done = run(settings, name, apply=apply, workers=workers)
        if done["ok"] and apply and drop and _beside(intradayfetch.db_path(settings, name), ".fat").exists():
            done["dropped"] = drop_old(settings, name, apply=True)
            done["ok"] = done["dropped"]["ok"]
        report["stores"].append(done)
        word = "months moved" if apply else "months to move"
        log(f"{name}: {done.get('error') or '{} {}'.format(done['months'], word)}")
        if apply and not done["ok"]:
            break
    report["ok"] = all(d["ok"] for d in report["stores"])
    return report
