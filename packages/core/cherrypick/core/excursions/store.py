"""The stored excursions of a ledger too large to price on a page read.

MEIC's condors are priced from the quote history (`_meic_from_quotes`), about 0.4 s each on a cold
session, and its paper ledger holds tens of thousands of them: minutes for one read. So the nightly
`excursions-meic` job prices each closed condor once (`price_ledger`) into a store under the
cherrypick home, and the page reads the stored rows (`lookup`) over its own window instead.

What is kept, per (ledger, position id): the pricing outcome (`price_one`'s row, or the reason it is
not priced), the pricer version, and the record's close (`fingerprint`). A stored row is used only
while both still match, so a condor settled again by hand, or a change to the pricer, is priced
again on the next run. A position stored with a reason is tried again on every run: a refusal costs
under a millisecond, and a recording gap filled later is then priced. The ledger itself is opened
read-only and never written.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from cherrypick.core import home
from cherrypick.core.db import connect_ro

from . import _session_loader, price_one, session_order

#: Schemas whose excursions the page reads from the store rather than pricing them itself.
STORED_SCHEMAS = frozenset({"meic_ic"})

#: Bumped whenever `price_one` or the pricing under it changes what a stored row would say.
PRICER_VERSION = 1

#: A closed record the nightly job has not priced yet (it closed after the last run).
NOT_PRICED_YET = "not priced yet: the nightly excursions job prices each closed condor"

_DDL = """
CREATE TABLE IF NOT EXISTS excursions (
    ledger      TEXT NOT NULL,
    position_id TEXT NOT NULL,
    version     INTEGER NOT NULL,
    fingerprint TEXT NOT NULL,
    mae         REAL,
    mfe         REAL,
    n           INTEGER,
    basis       TEXT,
    reason      TEXT,
    priced_at   TEXT NOT NULL,
    PRIMARY KEY (ledger, position_id)
)
"""


def default_store() -> Path:
    return home.data_dir("excursions") / "store.db"


def ledger_key(db) -> str:
    """The ledger's own path, resolved, so the same file read from two spellings is one ledger."""
    return str(Path(db).resolve())


def fingerprint(record: dict) -> str:
    """The record's close: a condor whose exit or gross changes is priced again."""
    return json.dumps([record.get("exit_time"), record.get("gross_pnl")])


def _stored(store: Path, ledger: str) -> dict[str, sqlite3.Row]:
    if not Path(store).exists():
        return {}
    conn = connect_ro(store)
    try:
        rows = conn.execute("SELECT * FROM excursions WHERE ledger = ?", (ledger,)).fetchall()
    finally:
        conn.close()
    return {r["position_id"]: r for r in rows}


def _current(row, record) -> bool:
    return row is not None and row["version"] == PRICER_VERSION and row["fingerprint"] == fingerprint(record)


def _outcome(row) -> dict | str:
    if row["reason"] is not None:
        return row["reason"]
    return {"mae": row["mae"], "mfe": row["mfe"], "n": row["n"], "basis": row["basis"]}


def lookup(store, db):
    """A `price(position_id, record)` for `positions` that answers from the store: the stored
    outcome while it is current, else `NOT_PRICED_YET`. Also returns when the ledger was last
    priced (None if never)."""
    have = _stored(Path(store), ledger_key(db))
    last = max((r["priced_at"] for r in have.values()), default=None)

    def price(pid, record):
        row = have.get(pid)
        return _outcome(row) if _current(row, record) else NOT_PRICED_YET

    return price, last


def price_ledger(conn, schema: str, records, *, db, store, history_db=None, now=None) -> dict:
    """Price every record of `conn` (a read-only ledger) the store holds no current priced row for,
    and write each outcome. Returns {"records", "priced", "not_priced", "kept"}: how many it read,
    priced now, could not price now (each stored with its reason), and left as stored."""
    now = now or datetime.now(timezone.utc).isoformat(timespec="seconds")
    ledger = ledger_key(db)
    store = Path(store)
    have = _stored(store, ledger)
    load = lru_cache(maxsize=2)(_session_loader(history_db))
    out_rows, counts, seen = [], {"records": len(records), "priced": 0, "not_priced": 0, "kept": 0}, set()
    for r in session_order(records):
        if r.get("position_id") is None:
            counts["not_priced"] += 1
            continue
        pid = str(r["position_id"])
        if pid in seen:
            continue
        seen.add(pid)
        row = have.get(pid)
        if _current(row, r) and row["reason"] is None:
            counts["kept"] += 1
            continue
        got = price_one(conn, schema, pid, load)
        priced = not isinstance(got, str)
        counts["priced" if priced else "not_priced"] += 1
        vals = got if priced else {"mae": None, "mfe": None, "n": None, "basis": None}
        out_rows.append(
            (
                ledger,
                pid,
                PRICER_VERSION,
                fingerprint(r),
                vals["mae"],
                vals["mfe"],
                vals["n"],
                vals["basis"],
                None if priced else got,
                now,
            )
        )
    store.parent.mkdir(parents=True, exist_ok=True)
    # One short transaction at the end, so a page read waits at most that long (sqlite's busy timeout)
    # and never sees half a run.
    w = sqlite3.connect(store)
    try:
        w.execute(_DDL)
        with w:
            w.executemany("INSERT OR REPLACE INTO excursions VALUES (?,?,?,?,?,?,?,?,?,?)", out_rows)
    finally:
        w.close()
    return counts


__all__ = [
    "NOT_PRICED_YET",
    "PRICER_VERSION",
    "STORED_SCHEMAS",
    "default_store",
    "fingerprint",
    "ledger_key",
    "lookup",
    "price_ledger",
]
