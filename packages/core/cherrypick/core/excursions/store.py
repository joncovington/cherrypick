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

from functools import lru_cache
from pathlib import Path

from cherrypick.core import home
from cherrypick.core.clock import now_iso
from cherrypick.core.db import connect, connect_ro

from . import _session_loader, price_one, unique_positions

#: Schemas whose excursions the page reads from the store rather than pricing them itself. The
#: orchestrator's `excursions-meic` job prices the one there is (its test checks they agree).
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


#: Rows written per transaction: a run stopped part way keeps what it priced, and a page read waits at
#: most one short batch (sqlite's busy timeout). Each row stands alone, so a part-written run is never
#: wrong, only behind.
BATCH = 500

_INSERT = (
    "INSERT OR REPLACE INTO excursions VALUES "
    "(:ledger, :position_id, :version, :fingerprint, :mae, :mfe, :n, :basis, :reason, :priced_at)"
)


def default_store(override=None) -> Path:
    """The store: `override` where given, else `data/excursions/store.db` under the cherrypick home."""
    return Path(override) if override else home.data_dir("excursions") / "store.db"


def _ledger_key(db) -> str:
    """The ledger's own path, resolved, so the same file read from two spellings is one ledger. A
    ledger that moves is priced again in full under its new path."""
    return str(Path(db).resolve())


def _fingerprint(record: dict) -> str:
    """The record's close: a condor whose exit or gross changes is priced again."""
    return f"{record.get('exit_time')}|{record.get('gross_pnl')!r}"


def _stored(store: Path, ledger: str) -> dict:
    if not store.exists():
        return {}
    conn = connect_ro(store)
    try:
        if (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'excursions'"
            ).fetchone()
            is None
        ):
            return {}  # a store file nothing was written to yet
        rows = conn.execute("SELECT * FROM excursions WHERE ledger = ?", (ledger,)).fetchall()
    finally:
        conn.close()
    return {r["position_id"]: r for r in rows}


def _current(row, record) -> bool:
    return row is not None and row["version"] == PRICER_VERSION and row["fingerprint"] == _fingerprint(record)


def _outcome(row) -> dict | str:
    if row["reason"] is not None:
        return row["reason"]
    return {"mae": row["mae"], "mfe": row["mfe"], "n": row["n"], "basis": row["basis"]}


def pricer_for(schema: str, db, store=None):
    """(price, stored) for `positions` over `db`: for a schema in `STORED_SCHEMAS`, a
    `price(position_id, record)` that answers from the store (the stored outcome while it is current,
    else `NOT_PRICED_YET`) and {"store", "priced_at"} saying where from and when the ledger was last
    priced (when its newest outcome was stored; None if never); for any other schema (None, None),
    so it is priced on the read."""
    from cherrypick.core import ledgers

    if ledgers.canonical_schema(schema) not in STORED_SCHEMAS:
        return None, None
    where = default_store(store)
    have = _stored(where, _ledger_key(db))

    def price(pid, record):
        row = have.get(pid)
        return _outcome(row) if _current(row, record) else NOT_PRICED_YET

    last = max((r["priced_at"] for r in have.values()), default=None)
    return price, {"store": str(where), "priced_at": last}


def price_ledger(conn, schema: str, records, *, db, store=None, history_db=None) -> dict:
    """Price every record of `conn` (a read-only ledger) the store holds no current priced row for,
    and write each outcome. Returns {"records", "priced", "not_priced", "kept"}: how many it read,
    priced now, could not price now (each stored with its reason; a record with no id is counted and
    not stored), and left as stored."""
    ledger, where = _ledger_key(db), default_store(store)
    with connect(where, row_factory=None) as made:  # the table first, so a run cut short leaves one
        made.execute(_DDL)
    made.close()
    have = _stored(where, ledger)
    load = lru_cache(maxsize=2)(_session_loader(history_db))
    no_id = sum(1 for r in records if r.get("position_id") is None)
    counts = {"records": len(records), "priced": 0, "not_priced": no_id, "kept": 0}
    w = connect(where, row_factory=None)
    try:
        batch: list[dict] = []
        for pid, r in unique_positions(records):
            row = have.get(pid)
            if _current(row, r) and row["reason"] is None:
                counts["kept"] += 1
                continue
            got = price_one(conn, schema, pid, load)
            vals = got if isinstance(got, dict) else {}
            counts["priced" if vals else "not_priced"] += 1
            if not vals and _current(row, r) and row["reason"] == got:
                continue  # the same refusal as stored: nothing to write
            batch.append(
                {
                    "ledger": ledger,
                    "position_id": pid,
                    "version": PRICER_VERSION,
                    "fingerprint": _fingerprint(r),
                    "mae": vals.get("mae"),
                    "mfe": vals.get("mfe"),
                    "n": vals.get("n"),
                    "basis": vals.get("basis"),
                    "reason": None if vals else got,
                    "priced_at": now_iso(),
                }
            )
            if len(batch) >= BATCH:
                with w:
                    w.executemany(_INSERT, batch)
                batch = []
        with w:
            w.executemany(_INSERT, batch)
    finally:
        w.close()
    return counts


__all__ = [
    "NOT_PRICED_YET",
    "PRICER_VERSION",
    "STORED_SCHEMAS",
    "default_store",
    "price_ledger",
    "pricer_for",
]
