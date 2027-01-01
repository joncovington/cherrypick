"""One reader of an intraday option-chain store (`intraday_chain_quotes` and its request log).

The stores hold a bar's quotes per (symbol, session, expiration, bar, strike, right), written by the
backtest package's `intradayfetch`. A caller asks for rows by that key and never spells SQL, so how a
store keeps its rows on disk can change in one place.

Rows come back exactly as stored, in key order (bar, then strike, then right): a right keeps the store's
own spelling (`CALL`/`PUT`), a missing price stays None, and nothing is filtered. What a right is called
and which quotes count as two-sided differ between studies, so each caller decides those.

Read-only: a store is opened `mode=ro`, and a missing one raises rather than being created.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Sequence
from pathlib import Path

from .db import connect_ro

#: The columns a caller may ask `quotes` for.
COLUMNS = ("bar", "strike", "right", "bid", "ask", "delta", "iv", "underlying")
#: Both spellings of each right, whatever a store uses.
RIGHTS = {"C": ("C", "CALL"), "P": ("P", "PUT")}


class IntradayChains:
    """An intraday chain store, read by key. Built on an open connection, or with `open(path)`."""

    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn

    @classmethod
    def open(cls, path: Path | str) -> IntradayChains:
        return cls(connect_ro(path, row_factory=None))

    def close(self) -> None:
        self._conn.close()

    def quotes(
        self,
        symbol: str,
        session: str,
        expiration: str,
        bars: str | Iterable[str],
        columns: Sequence[str],
        *,
        strikes: Iterable[float] | None = None,
        band: tuple[float, float] | None = None,
        right: str | None = None,
    ) -> list[tuple]:
        """`columns` of one expiry's rows at `bars` (one "HH:MM", or several), in key order. `strikes`
        keeps those strikes, `band` a range with both ends in it, `right` ("C" or "P") one side."""
        if unknown := [c for c in columns if c not in COLUMNS]:
            raise ValueError(f"not a quote column: {', '.join(unknown)}")
        where, args = "symbol = ? AND session = ? AND expiration = ?", [symbol, session, expiration]
        wanted = [bars] if isinstance(bars, str) else sorted(set(bars))
        where += f" AND bar IN ({_marks(wanted)})"
        args += wanted
        if strikes is not None:
            ks = sorted(set(strikes))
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
        end = {"C": "MAX", "P": "MIN"}[right]
        return self._conn.execute(
            f"SELECT {end}(strike) FROM intraday_chain_quotes WHERE symbol = ? AND session = ? "
            "AND expiration = ? AND bar = ? AND UPPER(right) IN (?, ?)",
            (symbol, session, expiration, bar, *RIGHTS[right]),
        ).fetchone()[0]

    def next_expiration(self, symbol: str, session: str, after: str) -> str | None:
        """The first expiration past `after` the store holds quotes of on `session`."""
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
