"""One reader of an intraday option-chain store (`intraday_chain_quotes` and its request log).

The stores hold a bar's quotes per (symbol, session, expiration, bar, strike, right), written by the
backtest package's `intradayfetch`. A caller asks for rows by that key and never spells SQL, so how a
store keeps its rows on disk can change in one place.

Rows come back exactly as stored, in key order (bar, then strike, then right): a right keeps the store's
own spelling (`CALL`/`PUT`), a missing price stays None, and nothing is filtered. What a right is called
and which quotes count as two-sided differ between studies, so each caller decides those.

**Closed months.** A store may keep a past month of a symbol as a Parquet file (backtest `monthstore`),
in the folder `months_dir` names beside it. The store's own table `intraday_chain_months` says which
months have moved, to which file, when, and what each holds: a file it does not name is never read, and a
file it names that is gone raises `MonthMissing`, never an empty answer. A request the log records after
its month moved (a refused one that came in later, a refetch) was written to SQLite: it replaces what the
file holds for its window, an empty answer included.

Reading a moved month needs polars, which only the vendor's client brings (or core's `parquet` extra); it
is imported when a store has such a month and never before.

Read-only: a store is opened `mode=ro`, and a missing one raises rather than being created.
"""

from __future__ import annotations

import json
import sqlite3
from collections import OrderedDict
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import NamedTuple

from .db import connect_ro

#: The columns a caller may ask `quotes` for.
COLUMNS = ("bar", "strike", "right", "bid", "ask", "delta", "iv", "underlying")
TEXT = ("session", "expiration", "bar", "right")
#: Both spellings of each right, whatever a store uses.
RIGHTS = {"C": ("C", "CALL"), "P": ("P", "PUT")}
#: The months of a store that have moved to Parquet, in the store itself. `held` is JSON:
#: {session: [expiration, ...]}.
MONTHS = "intraday_chain_months"
MONTHS_SCHEMA = f"""CREATE TABLE IF NOT EXISTS {MONTHS} (
    symbol TEXT NOT NULL, month TEXT NOT NULL, file TEXT NOT NULL, rows INTEGER NOT NULL,
    held TEXT NOT NULL, moved_at REAL NOT NULL,
    PRIMARY KEY (symbol, month))"""
#: The next session after one: one seek on the table's key.
NEXT_SESSION_SQL = "SELECT MIN(session) FROM intraday_chain_quotes WHERE symbol = ? AND session > ?"
#: How many expiries of moved months are kept in memory once read: a study asks for a few bars of the
#: same ones again and again.
KEEP = 16


class MonthMissing(RuntimeError):
    """A month the store says has moved cannot be read: its file, or polars, is not there."""


class Month(NamedTuple):
    file: str
    rows: int
    held: dict[str, list[str]]
    moved_at: float


def months_dir(store: Path | str) -> Path:
    """The folder a store's moved months live in: `<name>.months`, beside it."""
    return Path(store).with_suffix(".months")


def moved_months(conn: sqlite3.Connection) -> dict[tuple[str, str], Month]:
    """{(symbol, "YYYY-MM"): its file} of an open store; empty for one that has moved none."""
    there = "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?"
    if not conn.execute(there, (MONTHS,)).fetchone():
        return {}
    return {
        (symbol, month): Month(file, rows, json.loads(held), moved_at)
        for symbol, month, file, rows, held, moved_at in conn.execute(
            f"SELECT symbol, month, file, rows, held, moved_at FROM {MONTHS}"
        )
    }


def _polars():
    try:
        import polars
    except ImportError as exc:
        raise MonthMissing("this store keeps past months as Parquet, which needs polars") from exc
    return polars


class IntradayChains:
    """An intraday chain store, read by key. Built on an open connection (and the folder of its moved
    months), or with `open(path)`."""

    def __init__(self, conn: sqlite3.Connection, months: Path | None = None):
        self._conn = conn
        self._dir = months
        self._months = moved_months(conn)
        self._kept: OrderedDict[tuple[str, str, str], object] = OrderedDict()

    @classmethod
    def open(cls, path: Path | str, *, months: Path | None = None) -> IntradayChains:
        """`months` names the folder of moved months when it is not the store's own (`months_dir`)."""
        conn = connect_ro(path, row_factory=None)
        try:
            return cls(conn, months or months_dir(path))
        except BaseException:
            conn.close()
            raise

    def close(self) -> None:
        self._kept.clear()
        self._conn.close()

    # --- moved months --------------------------------------------------------------------------------

    def _month(self, symbol: str, session: str) -> Month | None:
        return self._months.get((symbol, session[:7]))

    def _later(self, symbol: str, session: str, expiration: str, month: Month) -> list[tuple[str, str]]:
        """The windows of an expiry answered after its month moved: SQLite holds those, not the file."""
        return self._conn.execute(
            'SELECT start, "end" FROM intraday_chain_requests WHERE symbol = ? AND session = ? '
            "AND expiration = ? AND status IN ('complete', 'empty') AND fetched_at > ?",
            (symbol, session, expiration, month.moved_at),
        ).fetchall()

    def frame(self, symbol: str, session: str, expiration: str):
        """Every row of one expiry as a polars frame of `COLUMNS`, in key order, wherever it is kept."""
        key = (symbol, session, expiration)
        if key in self._kept:
            self._kept.move_to_end(key)
            return self._kept[key]
        pl = _polars()
        month = self._month(symbol, session)
        rows = self._conn.execute(
            f"SELECT {', '.join(COLUMNS)} FROM intraday_chain_quotes WHERE symbol = ? AND session = ? "
            "AND expiration = ? ORDER BY bar, strike, right",
            key,
        ).fetchall()
        schema = {c: pl.String if c in TEXT else pl.Float64 for c in COLUMNS}
        out = pl.DataFrame(rows, schema=schema, orient="row")
        if month is not None and expiration in month.held.get(session, ()):
            file = (self._dir or Path()) / month.file
            if self._dir is None or not file.is_file():
                raise MonthMissing(f"{symbol} {session[:7]} moved to {month.file}, which is not there")
            filed = (
                pl.scan_parquet(file)
                .filter((pl.col("session") == session) & (pl.col("expiration") == expiration))
                .select(COLUMNS)
                .collect()
            )
            for start, end in self._later(*key, month):
                filed = filed.filter(~pl.col("bar").is_between(pl.lit(start), pl.lit(end)))
            out = pl.concat([filed, out]).sort("bar", "strike", "right") if len(out) else filed
        self._kept[key] = out
        if len(self._kept) > KEEP:
            self._kept.popitem(last=False)
        return out

    # --- reads ---------------------------------------------------------------------------------------

    def quotes(
        self,
        symbol: str,
        session: str,
        expiration: str,
        bars: str | Iterable[str] | None,
        columns: Sequence[str],
        *,
        strikes: Iterable[float] | None = None,
        band: tuple[float, float] | None = None,
        right: str | None = None,
    ) -> list[tuple]:
        """`columns` of one expiry's rows at `bars` (one "HH:MM", several, or None for every bar), in key
        order. `strikes` keeps those strikes, `band` a range with both ends in it, `right` ("C" or "P")
        one side."""
        if unknown := [c for c in columns if c not in COLUMNS]:
            raise ValueError(f"not a quote column: {', '.join(unknown)}")
        wanted = None if bars is None else [bars] if isinstance(bars, str) else sorted(set(bars))
        ks = None if strikes is None else sorted({float(k) for k in strikes})
        if self._month(symbol, session) is not None:
            pl = _polars()
            keep = []
            if wanted is not None:
                keep.append(pl.col("bar").is_in(wanted))
            if ks is not None:
                keep.append(pl.col("strike").is_in(ks))
            if band is not None:
                keep.append(pl.col("strike").is_between(*(pl.lit(float(x)) for x in band)))
            if right is not None:
                keep.append(pl.col("right").str.to_uppercase().is_in(RIGHTS[right]))
            got = self.frame(symbol, session, expiration)
            return (got.filter(*keep) if keep else got).select(columns).rows()
        where, args = "symbol = ? AND session = ? AND expiration = ?", [symbol, session, expiration]
        if wanted is not None:
            where += f" AND bar IN ({_marks(wanted)})"
            args += wanted
        if ks is not None:
            where += f" AND strike IN ({_marks(ks)})"
            args += ks
        if band is not None:
            where += " AND strike BETWEEN ? AND ?"
            args += list(band)
        if right is not None:
            where += " AND UPPER(right) IN (?, ?)"
            args += RIGHTS[right]
        return self._conn.execute(
            f"SELECT {', '.join(columns)} FROM intraday_chain_quotes WHERE {where} "
            "ORDER BY bar, strike, right",
            args,
        ).fetchall()

    def farthest_strike(
        self, symbol: str, session: str, expiration: str, bar: str, right: str
    ) -> float | None:
        """The far out-of-the-money end of what a bar lists: its highest call or its lowest put."""
        listed = self.quotes(symbol, session, expiration, bar, ("strike",), right=right)
        return None if not listed else listed[-1 if right == "C" else 0][0]

    def sessions(self, symbol: str, month: str = "") -> list[str]:
        """Every session the store holds quotes of `symbol` for, in one "YYYY-MM" if given. One key seek
        each: a `SELECT DISTINCT` walks every row, which takes many minutes on the largest stores."""
        found, day = set(), month
        while (day := self._conn.execute(NEXT_SESSION_SQL, (symbol, day)).fetchone()[0]) is not None:
            if not day.startswith(month):
                break
            found.add(day)
        for (sym, name), moved in self._months.items():
            if sym == symbol and name.startswith(month):
                found |= {d for d in moved.held if d not in found and self.expirations(symbol, d)}
        return sorted(found)

    def expirations(self, symbol: str, session: str) -> list[str]:
        """The expirations the store holds quotes of on `session`, in order."""
        found = {
            e
            for (e,) in self._conn.execute(
                "SELECT DISTINCT expiration FROM intraday_chain_quotes WHERE symbol = ? AND session = ?",
                (symbol, session),
            )
        }
        month = self._month(symbol, session)
        for exp in month.held.get(session, ()) if month else ():
            # One whose every window was asked again since and came back empty is held no more.
            if exp not in found and (
                not self._later(symbol, session, exp, month) or len(self.frame(symbol, session, exp))
            ):
                found.add(exp)
        return sorted(found)

    def next_expiration(self, symbol: str, session: str, after: str) -> str | None:
        """The first expiration past `after` the store holds quotes of on `session`."""
        if self._month(symbol, session) is not None:
            return next((e for e in self.expirations(symbol, session) if e > after), None)
        return self._conn.execute(
            "SELECT MIN(expiration) FROM intraday_chain_quotes WHERE symbol = ? AND session = ? "
            "AND expiration > ?",
            (symbol, session, after),
        ).fetchone()[0]

    def requested_sessions(self, symbol: str, since: str) -> list[str]:
        """The sessions from `since` on that were asked for, whatever came of it, from the request log."""
        return [
            d
            for (d,) in self._conn.execute(
                "SELECT DISTINCT session FROM intraday_chain_requests WHERE symbol = ? AND session >= ? "
                "ORDER BY session",
                (symbol, since),
            )
        ]

    def request(
        self, symbol: str, session: str, expiration: str, start: str, end: str, interval: str
    ) -> tuple[str, int, int] | None:
        """What came of one request: (status, rows, bars), or None when it was never recorded."""
        return self._conn.execute(
            "SELECT status, rows, bars FROM intraday_chain_requests WHERE symbol = ? AND session = ? "
            'AND expiration = ? AND start = ? AND "end" = ? AND interval = ?',
            (symbol, session, expiration, start, end, interval),
        ).fetchone()


def _marks(values: Sequence) -> str:
    return ",".join("?" * len(values))
