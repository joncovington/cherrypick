"""The vendor store: one SQLite file per dataset, in **the gex recorder's own schema**.

Why the recorder's schema: everything that already reads a recorded session -- `core.quotehistory`,
`flies.replay.RecordedSession`, `core.excursions` -- takes a `history_db` path. A vendor session written
in the same tables replays through the same code as a recorded one, with no second reader to drift.
The DDL below is the recorder's (`gex/service.py::_ensure_history_table`, `gex/regime.py` for
`daily_closes`); this package may not import gex, so `tests/test_store.py` holds the two equal by
reading gex's source.

One file per dataset rather than per month: the replay's trailing-range input reads earlier sessions
from the same file, and a month boundary would silently leave the first sessions of every month
without one. ~8 MB a session, so a few GB a dataset, which SQLite holds comfortably.

`vendor_sessions` is this store's own: one row per session attempted, complete or refused, with the
reason. A refusal is recorded, never written as an empty session.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from . import paths
from .storeopen import open_store

#: The recorder's tables, verbatim in structure (column names, order, types, keys).
RECORDER_DDL = (
    "CREATE TABLE IF NOT EXISTS gex_spot_history ("
    "symbol TEXT NOT NULL, trade_date TEXT NOT NULL, ts REAL NOT NULL, spot REAL NOT NULL)",
    "CREATE INDEX IF NOT EXISTS idx_gsh_sym_date ON gex_spot_history(symbol, trade_date)",
    "CREATE TABLE IF NOT EXISTS gex_profile_history ("
    "symbol TEXT NOT NULL, trade_date TEXT NOT NULL, ts REAL NOT NULL, strike REAL NOT NULL, "
    "call_oi REAL, put_oi REAL, call_vol REAL, put_vol REAL, call_gamma REAL, put_gamma REAL, "
    "call_iv REAL, put_iv REAL)",
    "CREATE INDEX IF NOT EXISTS idx_gph_sym_ts ON gex_profile_history(symbol, ts)",
    "CREATE TABLE IF NOT EXISTS gex_quote_samples ("
    "id INTEGER PRIMARY KEY, symbol TEXT NOT NULL, trade_date TEXT NOT NULL, ts REAL NOT NULL, "
    "expiration TEXT NOT NULL)",
    "CREATE INDEX IF NOT EXISTS idx_gqs_sym_date_ts ON gex_quote_samples(symbol, trade_date, ts)",
    "CREATE TABLE IF NOT EXISTS gex_quotes ("
    "sample_id INTEGER NOT NULL, side INTEGER NOT NULL, strike REAL NOT NULL, "
    "bid REAL NOT NULL, ask REAL NOT NULL, mid REAL NOT NULL, age_s REAL, delta REAL, "
    # The recorder's feed-greek columns (2026-10-27), spelled the same so a replay reads either file;
    # a vendor's history has no feed greeks, so they stay null here.
    "delta_age_s REAL, greek_price REAL, greek_iv REAL, "
    "PRIMARY KEY (sample_id, side, strike)) WITHOUT ROWID",
    "CREATE TABLE IF NOT EXISTS daily_closes ("
    "symbol TEXT NOT NULL, trade_date TEXT NOT NULL, close REAL NOT NULL, "
    "recorded_at REAL NOT NULL, source TEXT NOT NULL, "
    "PRIMARY KEY (symbol, trade_date))",
    # The recorder creates this with its first ten columns and adds the flow columns by ALTER;
    # the resulting table is spelt here in one statement, in the same column order.
    "CREATE TABLE IF NOT EXISTS gex_regime_history ("
    "symbol TEXT NOT NULL, trade_date TEXT NOT NULL, ts REAL NOT NULL, spot REAL, "
    "net_gex REAL, net_gex_vol REAL, zero_gamma REAL, call_wall REAL, put_wall REAL, "
    "expiration TEXT, call_volume REAL, put_volume REAL, total_call_gex_vol REAL, total_put_gex_vol REAL, "
    "call_wall_volume REAL, put_wall_volume REAL, volume_contracts REAL, volume_low_strike REAL, "
    "volume_high_strike REAL)",
    "CREATE INDEX IF NOT EXISTS idx_grh_sym_date ON gex_regime_history(symbol, trade_date)",
    "CREATE INDEX IF NOT EXISTS idx_grh_sym_ts ON gex_regime_history(symbol, ts)",
    # The recorder's market series (`gex/regime.py::ensure_tables`). The store holds one reading in it,
    # `vix`, a minute series from VIX options' underlying price or copied from the recorder's own rows
    # (`vixfetch`), which MEIC's replay reads at or before each tick through `core.regime` exactly as it
    # reads the recorder's own.
    "CREATE TABLE IF NOT EXISTS market_regime_history ("
    "trade_date TEXT NOT NULL, ts REAL NOT NULL, reading TEXT NOT NULL, symbol TEXT, "
    "value REAL, basis_ts REAL, usable INTEGER NOT NULL, reason TEXT)",
    "CREATE INDEX IF NOT EXISTS idx_mrh_date_reading ON market_regime_history(trade_date, reading)",
    "CREATE INDEX IF NOT EXISTS idx_mrh_ts ON market_regime_history(ts)",
)

VENDOR_DDL = (
    "CREATE TABLE IF NOT EXISTS vendor_sessions ("
    "symbol TEXT NOT NULL, trade_date TEXT NOT NULL, status TEXT NOT NULL, reason TEXT, "
    "vendor TEXT NOT NULL, root TEXT NOT NULL, expiration TEXT, cadence_seconds REAL, "
    "samples INTEGER, quotes INTEGER, profiles INTEGER, fetched_at REAL NOT NULL, detail TEXT, "
    "PRIMARY KEY (symbol, trade_date))",
    # The trading days of a fetched span on which the vendor listed no same-day expiration: there is
    # no session to fetch, so `vendor_sessions` has no row for them, and a count of the span's
    # sessions reads them here instead of as missing. Never a session; nothing replays them.
    "CREATE TABLE IF NOT EXISTS vendor_unlisted_days ("
    "symbol TEXT NOT NULL, trade_date TEXT NOT NULL, root TEXT NOT NULL, fetched_at REAL NOT NULL, "
    "PRIMARY KEY (symbol, trade_date))",
    # The gamma rebuild (`gammarebuild`): one row per session it rewrote, and the profile values it
    # replaced, kept so a session can be put back. A re-fetch clears both with the session.
    "CREATE TABLE IF NOT EXISTS gamma_rebuilds ("
    "symbol TEXT NOT NULL, trade_date TEXT NOT NULL, rebuilt_at REAL NOT NULL, rows INTEGER NOT NULL, "
    "PRIMARY KEY (symbol, trade_date))",
    "CREATE TABLE IF NOT EXISTS gamma_before_rebuild ("
    "symbol TEXT NOT NULL, trade_date TEXT NOT NULL, ts REAL NOT NULL, strike REAL NOT NULL, "
    "call_gamma REAL, put_gamma REAL, call_iv REAL, put_iv REAL, "
    "PRIMARY KEY (symbol, trade_date, ts, strike)) WITHOUT ROWID",
)

#: How `gex_quotes.side` encodes the right; the recorder's `QUOTE_SIDES`, read by core.quotehistory.
SIDES = {"PUT": 0, "CALL": 1}

COMPLETE = "complete"
REFUSED = "refused"


def cadence_of(settings: dict, cadence: float | None = None) -> int:
    return int(cadence if cadence is not None else settings["store"]["cadence_seconds"])


#: Declared variants of a store, each its own file (`SPX-60s-wide.db`) with its own strike count. A tag
#: is the only way to change how many strikes a session keeps: two strike counts in one file would
#: give some sessions wings the others cannot quote. `wide` is items 42 and 44's, wings to 40 points.
#: `full` is the full set's (`fullset`): the same strikes, and a first session (`from`) that
#: overrides the dataset's own, so its stores reach back to the set's start while the study stores
#: keep theirs. `added` is the same for an underlying added to the set (`fullsetadd`), every one in a
#: single shared file (`shared`: `added-60s.db`), its rows keyed by symbol, so adding one makes no file.
TAGS: dict[str, dict[str, int | str]] = {
    "wide": {"strikes_each_side": 40},
    "full": {"strikes_each_side": 40, "from": "2020-01-01"},
    "added": {"strikes_each_side": 40, "from": "2020-01-01", "shared": "added"},
}


def tagged(settings: dict, tag: str | None) -> dict:
    """The settings pointed at a declared store variant (`TAGS`), or unchanged without one."""
    if tag is None:
        return settings
    if tag not in TAGS:
        raise ValueError(f"unknown store tag {tag!r}; declared: {', '.join(TAGS)}")
    out = {**settings, "store": {**settings["store"], **TAGS[tag], "tag": tag}}
    if int(out["store"]["request_strike_range"]) < int(out["store"]["strikes_each_side"]):
        raise ValueError(f"store tag {tag!r} keeps more strikes than request_strike_range asks for")
    return out


def db_path(settings: dict, symbol: str, cadence: float | None = None) -> Path:
    """One file per (dataset, cadence, tag). Sessions at different cadences never share a file: the
    replay ticks once per stored sample, so a mixed file would replay some days at 15 s and some at 60 s.
    A `shared` tag is one file for every symbol (`added-60s.db`)."""
    tag = settings["store"].get("tag")
    shared = settings["store"].get("shared")
    if shared:
        return paths.vendor_dir(settings) / f"{shared}-{cadence_of(settings, cadence)}s.db"
    suffix = f"-{tag}" if tag else ""
    return paths.vendor_dir(settings) / f"{symbol.upper()}-{cadence_of(settings, cadence)}s{suffix}.db"


def connect(settings: dict, symbol: str, cadence: float | None = None) -> sqlite3.Connection:
    """Open (creating, with its marker directory) the dataset's store for writing."""
    paths.ensure_vendor_dir(settings)
    return open_store(db_path(settings, symbol, cadence), *RECORDER_DDL, *VENDOR_DDL, row_factory=sqlite3.Row)


def session_status(conn: sqlite3.Connection, symbol: str, day: str) -> str | None:
    row = conn.execute(
        "SELECT status FROM vendor_sessions WHERE symbol = ? AND trade_date = ?", (symbol.upper(), day)
    ).fetchone()
    return row["status"] if row else None


def record_unlisted(conn: sqlite3.Connection, symbol: str, root: str, days: list[str], at: float) -> None:
    """Record `days` as listing no same-day expiration for `symbol` (`vendor_unlisted_days`)."""
    conn.executemany(
        "INSERT OR REPLACE INTO vendor_unlisted_days (symbol, trade_date, root, fetched_at) "
        "VALUES (?, ?, ?, ?)",
        [(symbol.upper(), d, root, at) for d in days],
    )


def clear_session(conn: sqlite3.Connection, symbol: str, day: str) -> None:
    """Remove every row of one session, so a re-fetch never mixes two attempts."""
    sym = symbol.upper()
    conn.execute(
        "DELETE FROM gex_quotes WHERE sample_id IN "
        "(SELECT id FROM gex_quote_samples WHERE symbol = ? AND trade_date = ?)",
        (sym, day),
    )
    for table in (
        "gex_quote_samples",
        "gex_spot_history",
        "gex_profile_history",
        "gex_regime_history",
        "vendor_sessions",
        "gamma_rebuilds",
        "gamma_before_rebuild",
    ):
        conn.execute(f"DELETE FROM {table} WHERE symbol = ? AND trade_date = ?", (sym, day))


def coverage(conn: sqlite3.Connection, symbol: str) -> dict:
    """Sessions by status, the span of complete ones, and every refusal with its reason."""
    sym = symbol.upper()
    rows = conn.execute(
        "SELECT trade_date, status, reason FROM vendor_sessions WHERE symbol = ? ORDER BY trade_date", (sym,)
    ).fetchall()
    complete = [r["trade_date"] for r in rows if r["status"] == COMPLETE]
    return {
        "symbol": sym,
        "complete": len(complete),
        "span": [complete[0], complete[-1]] if complete else None,
        "refused": [
            {"date": r["trade_date"], "reason": r["reason"]} for r in rows if r["status"] != COMPLETE
        ],
    }
