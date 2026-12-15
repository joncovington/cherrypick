"""The store's settlement closes, set to the official close where the suite holds one.

An index option settles on the index's official close. The fetch writes that close from the vendor's
index tier where the account reaches it; for a session it does not reach, the fetch has only the
session's last underlying price before the bell, which is not the print and can sit points from it.
The suite keeps the index's public daily file (`core.volindex.closes`), so a session that file holds
(or, for XSP, a tenth of SPX's: `FOLLOWS`) is settled on its close instead: the fetch writes it at
fetch time, and `correct` replaces the last prices an older fetch left. A session the file does not
hold keeps its last price and its label.

Every reader of `daily_closes` settles on what is written there (the replay runner, the automation
engine's history, the studies), so the correction is made in the store, once, and no reader changes.
A corrected row carries `SOURCE`; the runner folds corrected rows into a run's data stamp, so a
stored run made on a session's last price is not taken for one made on its official close.
"""

from __future__ import annotations

import sqlite3
import time

#: The label of a close taken from the index's public daily file.
SOURCE = "cboe:index_close"
#: How a source label ends when the close is the session's last underlying price.
LAST_PRICE = ":last_underlying"
#: An index with no public file of its own that settles on a fixed share of another's close: the
#: index it follows and the divisor. XSP is a tenth of SPX, to the cent.
FOLLOWS: dict[str, tuple[str, float]] = {"XSP": ("SPX", 10.0)}


def public_for(symbol: str, read) -> dict[str, float]:
    """`symbol`'s official closes from the public files: its own (`read(symbol)`), or for an index in
    `FOLLOWS` the followed index's close over the divisor, rounded to the cent."""
    symbol = symbol.upper()
    if symbol not in FOLLOWS:
        return read(symbol)
    parent, divisor = FOLLOWS[symbol]
    return {day: round(close / divisor, 2) for day, close in read(parent).items() if close > 0}


def usable(public: dict[str, float], day: str) -> float | None:
    """The public file's close for `day`, when it is a positive number."""
    close = public.get(day)
    try:
        close = float(close) if close is not None else None
    except (TypeError, ValueError):
        return None
    return close if close is not None and close > 0 else None


def correct(conn: sqlite3.Connection, symbol: str, public: dict[str, float], *, apply: bool = True) -> dict:
    """Replace `symbol`'s last-price closes with the public file's, where it holds the session.
    Returns how many were corrected and how many were left; with `apply` false nothing is written.
    The caller commits."""
    symbol = symbol.upper()
    rows = conn.execute(
        "SELECT trade_date FROM daily_closes WHERE symbol = ? AND source LIKE ? ORDER BY trade_date",
        (symbol, f"%{LAST_PRICE}"),
    ).fetchall()
    found = [(day, usable(public, day)) for (day,) in rows]
    fixes = [(close, SOURCE, time.time(), symbol, day) for day, close in found if close is not None]
    if apply and fixes:
        conn.executemany(
            "UPDATE daily_closes SET close = ?, source = ?, recorded_at = ? "
            "WHERE symbol = ? AND trade_date = ?",
            fixes,
        )
    return {"symbol": symbol, "corrected": len(fixes), "left": len(found) - len(fixes), "applied": apply}


def corrected(conn: sqlite3.Connection, symbol: str, days: list[str]) -> list[tuple[str, float]]:
    """The sessions among `days` whose close came from the public file, each with its close."""
    wanted = set(days)
    return [
        (day, close)
        for day, close in conn.execute(
            "SELECT trade_date, close FROM daily_closes WHERE symbol = ? AND source = ? ORDER BY trade_date",
            (symbol.upper(), SOURCE),
        )
        if day in wanted
    ]
