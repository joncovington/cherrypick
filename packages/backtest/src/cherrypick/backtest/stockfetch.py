"""The stock minute fetch: each stock's quote every minute of a session, extended hours 04:00 to
20:00 ET, and the session's end-of-day close, for the ladder's funds and any other stock named. The
stock Value tier serves history from `HISTORY_FROM` (2021-01-04; the vendor's date listing names
earlier dates its history refuses, so it is not read for the start).

**What is kept,** per (symbol, session), in `stock_minutes.db` beside the other licensed stores:

- `stock_days`: the day's status, its minute count, the session's own end-of-day `close`, how long
  the vendor took and when it was fetched (`fetched_at`);
- `stock_quotes`: each minute's bid, ask and their sizes, `ts` epoch seconds.

**Prices are as served.** The vendor does not adjust its stock history for splits (checked across a
known split, 2026-12-09), and nothing here restates it: a reader restates through `study.splits`.
Session D's `close` is the vendor's end-of-day close for D, so a reader that wants D's reference
close takes D-1's; the first served session has none before it.

A day is written whole or not at all: it is `complete` only when its minutes and its close are
written in one transaction. No minutes is `empty`; a refusal, or minutes with no close yet (the
vendor publishes the day's end-of-day after the session), is `refused` with the reason, and holds no
minute. The fetch is resumable: a `complete` day is skipped unless `refetch`, and every other day is
asked again. A half day is asked like any other and is complete with whatever minutes it has.

A refusal that is the account's stops the pass: `vendor.FATAL` always, and `permission_denied` while
the pass has written no day (a tier that does not serve stocks, or a span before its history);
once a day is written, a later `permission_denied` is that day's.
"""

from __future__ import annotations

import sqlite3
import time
from datetime import UTC, date, datetime

from cherrypick.core import calendar as _cal
from cherrypick.core.db import connect_ro

from . import fetchprogress, paths
from .fetchpool import DRAIN, OK, run_pool
from .storeopen import open_store
from .vendor import FATAL, VendorRefusal

JOB = "backtest-fetch-stock-minutes"
HISTORY_FROM = "2021-01-04"
#: A full session's minutes from 04:00 to 20:00 inclusive, as served: what the status read compares
#: a complete full session with, so a short day shows. It decides nothing about completeness.
FULL_MINUTES = 961

DDL = (
    """CREATE TABLE IF NOT EXISTS stock_days (
        symbol TEXT NOT NULL, session TEXT NOT NULL, status TEXT NOT NULL, reason TEXT,
        rows INTEGER, close REAL, vendor_seconds REAL, fetched_at TEXT NOT NULL,
        PRIMARY KEY (symbol, session))""",
    """CREATE TABLE IF NOT EXISTS stock_quotes (
        symbol TEXT NOT NULL, session TEXT NOT NULL, ts REAL NOT NULL, bid REAL, ask REAL,
        bid_size INTEGER, ask_size INTEGER,
        PRIMARY KEY (symbol, session, ts))""",
)


def db_path(settings: dict):
    return paths.vendor_dir(settings) / "stock_minutes.db"


def connect(settings: dict) -> sqlite3.Connection:
    paths.ensure_vendor_dir(settings)
    return open_store(db_path(settings), *DDL, row_factory=sqlite3.Row)


def status(conn, symbol: str, session: str) -> str | None:
    row = conn.execute(
        "SELECT status FROM stock_days WHERE symbol = ? AND session = ?", (symbol.upper(), session)
    ).fetchone()
    return row["status"] if row else None


def sessions(start: str, end: str) -> list[str]:
    """Trading days in [start, end], half days included."""
    d, last, out = date.fromisoformat(start), date.fromisoformat(end), []
    if not _cal.is_trading_day(d):
        d = _cal.next_trading_day(d)
    while d <= last:
        out.append(d.isoformat())
        d = _cal.next_trading_day(d)
    return out


def plan(symbols, start: str, end: str) -> list[tuple[str, str]]:
    """Every (session, symbol): the sessions in order, each with every symbol."""
    syms = [s.strip().upper() for s in symbols if s.strip()]
    return [(d, s) for d in sessions(start, end) for s in syms]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def write_day(conn, symbol: str, session: str, rows: list[dict], close: float | None, seconds: float) -> str:
    """The day whole, or its refusal for want of a close: one transaction. Returns the status."""
    sym = symbol.upper()
    state = "empty" if not rows else ("complete" if close is not None else "refused")
    with conn:
        conn.execute("DELETE FROM stock_quotes WHERE symbol = ? AND session = ?", (sym, session))
        if state == "complete":
            conn.executemany(
                "INSERT OR REPLACE INTO stock_quotes VALUES (?,?,?,?,?,?,?)",
                [(sym, session, r["ts"], r["bid"], r["ask"], r["bid_size"], r["ask_size"]) for r in rows],
            )
        conn.execute(
            "INSERT OR REPLACE INTO stock_days VALUES (?,?,?,?,?,?,?,?)",
            (
                sym,
                session,
                state,
                "no_close: the vendor has no end-of-day close for the session yet"
                if state == "refused"
                else None,
                len(rows) if state == "complete" else None,
                close if state == "complete" else None,
                round(seconds, 2),
                _now(),
            ),
        )
    return state


def record_refusal(conn, symbol: str, session: str, refusal: VendorRefusal) -> None:
    sym = symbol.upper()
    with conn:
        conn.execute("DELETE FROM stock_quotes WHERE symbol = ? AND session = ?", (sym, session))
        conn.execute(
            "INSERT OR REPLACE INTO stock_days (symbol, session, status, reason, fetched_at) "
            "VALUES (?,?,?,?,?)",
            (sym, session, "refused", f"{refusal.reason}: {refusal.detail}"[:300], _now()),
        )


def _stops_the_pass(reason: str, written: int) -> bool:
    return reason in FATAL or (reason == "permission_denied" and not written)


def _vendor_day(client, sym: str, session: str) -> tuple[list[dict], float]:
    """One symbol-day's vendor call, timed. Runs on a worker thread: it touches no store."""
    t = time.monotonic()
    rows = client.stock_quotes(sym, session)
    return rows, time.monotonic() - t


def fetch_plan(
    settings: dict,
    client,
    plan: list[tuple[str, str]],
    *,
    workers: int = 1,
    refetch: bool = False,
    stop=None,
    log=print,
) -> dict:
    """Every (session, symbol) of `plan` not already complete, in its order, `workers` vendor calls
    at a time on the account's one session. Each symbol's closes are asked once, over its days still
    to fetch, when its first day's minutes are in. The store is written on this thread only.
    `stop()`, when given, is asked before each new request: true lets the running ones finish and
    ends the fetch."""
    conn = connect(settings)
    counts = {"complete": 0, "empty": 0, "refused": 0, "skipped": 0}
    seconds: list[float] = []
    written = 0
    try:
        todo, skipped = [], []
        for session, sym in plan:
            sym = sym.upper()
            if not refetch and status(conn, sym, session) == "complete":
                counts["skipped"] += 1
                skipped.append(sym)
            else:
                todo.append((session, sym))
        with fetchprogress.track(
            JOB, "days", "symbol-days", (s.upper() for _, s in plan), skipped, counts
        ) as counter:
            closes: dict[str, dict] = {}
            fatal = None

            def closes_of(sym: str) -> dict:
                if sym not in closes:
                    days = [d for d, s in todo if s == sym]
                    closes[sym] = client.stock_closes(sym, min(days), max(days))
                return closes[sym]

            def submit(ex, key):
                return ex.submit(_vendor_day, client, key[1], key[0])

            def handle(key, fut):
                nonlocal fatal, written
                session, sym = key
                try:
                    rows, took = fut.result()
                except VendorRefusal as refusal:
                    if _stops_the_pass(refusal.reason, written):
                        fatal = fatal or refusal
                        return DRAIN
                    record_refusal(conn, sym, session, refusal)
                    counts["refused"] += 1
                    log(f"{sym} {session}: refused ({refusal.reason})")
                else:
                    try:
                        close = closes_of(sym).get(session)
                    except VendorRefusal as refusal:
                        if _stops_the_pass(refusal.reason, written):
                            fatal = fatal or refusal
                            return DRAIN
                        closes[sym] = {}
                        close = None
                    state = write_day(conn, sym, session, rows, close, took)
                    counts[state] += 1
                    if state == "complete":
                        written += 1
                    seconds.append(took)
                    log(f"{sym} {session}: {state}, {len(rows)} minutes, {took:.1f}s")
                counter.advance(sym, f"{sym} {session}")
                return OK

            counts["stopped"] = run_pool(todo, submit, handle, workers=workers, stop=stop)
            if fatal is not None:
                log(f"stopping: {fatal}")
                counter.note(f"stopping: {fatal}")
                raise fatal
    finally:
        conn.close()
    return {
        **counts,
        "planned": len(plan),
        "vendor_seconds_median": sorted(seconds)[len(seconds) // 2] if seconds else None,
        "vendor_seconds_total": round(sum(seconds), 1),
    }


def status_report(settings: dict) -> dict:
    """Counts only, never a price: per symbol its days by status, its first and last complete
    session, and how many complete full sessions hold fewer minutes than a full one. Reads
    `stock_days` alone."""
    path = db_path(settings)
    if not path.exists():
        return {"store": None}
    conn = connect_ro(path, row_factory=None)
    try:
        rows = conn.execute(
            "SELECT symbol, session, status, rows FROM stock_days ORDER BY symbol, session"
        ).fetchall()
    finally:
        conn.close()
    out: dict[str, dict] = {}
    for sym, session, state, n in rows:
        s = out.setdefault(
            sym, {"days": {}, "first_complete": None, "last_complete": None, "short_full_sessions": 0}
        )
        s["days"][state] = s["days"].get(state, 0) + 1
        if state == "complete":
            s["first_complete"] = s["first_complete"] or session
            s["last_complete"] = session
            if (n or 0) < FULL_MINUTES and not _cal.is_early_close(date.fromisoformat(session)):
                s["short_full_sessions"] += 1
    return {"store": str(path), "symbols": out}
