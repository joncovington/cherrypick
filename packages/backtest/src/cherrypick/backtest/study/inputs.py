"""A study reads only the chain paths it declared (#1117).

The end-of-day chain store is shared: every study's fetches land in it. A study that read every path
the store holds for its names would read more as other studies fetched more, and its result would
move with no change to its code (the first reproduce run found item 70 doing exactly that). So a
study on the kit reads through `Inputs`, built from its own requests file (the plan step's output,
`fetch-chain-paths`' input): a path it did not request is refused, and a session outside a requested
path's dates is not read.

`fingerprint` records what the study can read, as counts and a hash of them (never a price), so a
result says which inputs it rests on and the reproduce step can tell "the inputs changed" from "the
code changed": a study writes it into its result as `inputs`.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import date
from pathlib import Path

from cherrypick.core import calendar as cal

from cherrypick.backtest.chainfetch import read_path_requests

from .chains import Chain


def _trading_day(session: str) -> bool:
    """Whether a stored session is an exchange trading day; one that is not a date is kept, so a
    malformed row shows up downstream rather than vanishing here."""
    try:
        return cal.is_trading_day(date.fromisoformat(session[:10]))
    except ValueError:
        return True


#: How `fingerprint` counts, written into it as `method`. A result whose fingerprint has no method
#: counted from the path records, which another study's fetch could move the study past unseen; the
#: reproduce step does not compare the two.
FINGERPRINT_METHOD = "read"


class Undeclared(KeyError):
    """A path the study's requests file does not name."""


class Inputs:
    """The chain paths one study declared, read from `requests` (`{"requests": [{symbol, expiration,
    start, through}]}`)."""

    def __init__(self, requests: Path | str):
        self.file = Path(requests)
        self.keys = read_path_requests(self.file)
        self.windows: dict[tuple[str, str], list[tuple[str, str]]] = {}
        for sym, exp, start, through in self.keys:
            self.windows.setdefault((sym, exp), []).append((start, through))

    def _window(self, symbol: str, expiry: str) -> list[tuple[str, str]]:
        w = self.windows.get((symbol.upper(), expiry[:10]))
        if w is None:
            raise Undeclared(f"{symbol} {expiry} is not in {self.file.name}: the study did not request it")
        return w

    def sessions(self, conn: sqlite3.Connection, symbol: str, expiry: str) -> list[str]:
        """The stored sessions of a declared path, inside its requested dates, in order. Only exchange
        trading days: the vendor answers a day it has none for (a Saturday, a holiday) with a stored
        row of its own, which a study would read as a session and mark a position on."""
        out: set[str] = set()
        for start, through in self._window(symbol, expiry):
            out.update(
                r[0]
                for r in conn.execute(
                    "SELECT DISTINCT session FROM eod_chain_quotes WHERE symbol = ? AND expiration = ? "
                    "AND session BETWEEN ? AND ?",
                    (symbol.upper(), expiry[:10], start, through),
                )
            )
        return sorted(s for s in out if _trading_day(s))

    def chain(self, conn: sqlite3.Connection, symbol: str, session: str, expiry: str) -> Chain | None:
        """One session's chain of a declared path, or None when the store holds none for it, or the day
        is not a trading day (the stored row is the vendor's placeholder, never a market)."""
        if not any(start <= session <= through for start, through in self._window(symbol, expiry)):
            raise Undeclared(f"{symbol} {expiry} on {session} is outside the dates the study requested")
        if not _trading_day(session):
            return None
        rows = conn.execute(
            "SELECT strike, right, bid, ask FROM eod_chain_quotes "
            "WHERE symbol = ? AND session = ? AND expiration = ?",
            (symbol.upper(), session, expiry[:10]),
        ).fetchall()
        return Chain(rows, session, expiry[:10]) if rows else None

    def fingerprint(self, conn: sqlite3.Connection) -> dict:
        """What the declared paths hold now: per path its recorded status (from `eod_chain_paths`,
        `missing` when this key was never fetched) and the sessions and quote rows the study can read
        there (the trading days `sessions` returns, and the rows `chain` reads on them), summed, and a
        hash of the per-path tuples. Counts only.

        The counts are read from the quotes, not from the path record, because the store is shared:
        another study's fetch of an overlapping path writes sessions inside this study's dates that
        its own path record never counts (the reproduce run found item 70 moving that way). A change
        that keeps every count (a re-fetch that rewrites prices in place) does not move it."""
        per = []
        for sym, exp, start, through in self.keys:
            r = conn.execute(
                "SELECT status FROM eod_chain_paths WHERE symbol = ? AND expiration = ? "
                "AND start = ? AND through = ?",
                (sym, exp, start, through),
            ).fetchone()
            held = [
                n
                for session, n in conn.execute(
                    "SELECT session, COUNT(*) FROM eod_chain_quotes WHERE symbol = ? AND expiration = ? "
                    "AND session BETWEEN ? AND ? GROUP BY session",
                    (sym, exp, start, through),
                )
                if _trading_day(session)
            ]
            per.append([sym, exp, start, through, r[0] if r else "missing", len(held), sum(held)])
        digest = hashlib.sha256(json.dumps(per, separators=(",", ":")).encode()).hexdigest()
        return {
            "method": FINGERPRINT_METHOD,
            "requests": self.file.name,
            "paths": len(per),
            "complete": sum(1 for p in per if p[4] == "complete"),
            "sessions": sum(int(p[5]) for p in per),
            "rows": sum(int(p[6]) for p in per),
            "sha256": digest,
        }
