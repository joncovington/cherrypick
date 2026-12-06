"""The stored excursions of a ledger too large to price on a page read.

MEIC's condors are priced from the quote history (`_meic_from_quotes`), about 0.4 s each on a cold
session, and its paper ledger holds tens of thousands of them: minutes for one read. So the nightly
`excursions-meic` job prices each closed condor once (`price_ledger`) into a store under the
cherrypick home, and the page reads the stored rows (`lookup`) over its own window instead.

What is kept, per (ledger, position id; MEIC's `ic_order_id` is unique in its ledger): the pricing
outcome (`price_one`'s row, or the reason it is not priced), the pricer version, and the position's
pricing inputs (`meic_pricing_inputs`: every ledger value the pricer reads). A stored row is used
only while both still match, so a condor settled again by hand, or a change to the pricer, is
priced again on the next run; a test pins the pricer's source to `PRICER_VERSION`, so the pricer
cannot change without the version. A position stored with a reason is tried again on every run (a
recording gap filled later is then priced), except a session before the quote history
(`BEFORE_QUOTES`), which no later run can price. The ledger itself is opened read-only and never
written.
"""

from __future__ import annotations

import ast
import hashlib
import inspect
import textwrap
from functools import lru_cache
from pathlib import Path

from cherrypick.core import home, quotehistory
from cherrypick.core.clock import now_iso
from cherrypick.core.db import connect, connect_ro

from . import BEFORE_QUOTES, _session_loader, meic_pricing_inputs, price_one, unique_positions

#: Schemas whose excursions the page reads from the store rather than pricing them itself. The
#: orchestrator's `excursions-meic` job prices the one there is (its test checks they agree).
STORED_SCHEMAS = frozenset({"meic_ic"})

#: Bumped whenever the pricing changes what a stored row would say. `pricer_digest()` is pinned to it
#: (tests/test_excursions_store.py), so a change to that code fails the suite until the version moves
#: with it.
PRICER_VERSION = 3


def _without_docstrings(tree: ast.AST) -> ast.AST:
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if (
            isinstance(body, list)
            and body
            and isinstance(body[0], ast.Expr)
            and isinstance(getattr(body[0], "value", None), ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            node.body = body[1:] or [ast.Pass()]
    return tree


def pricer_digest() -> str:
    """The sha256 of the code a stored row depends on: the whole excursions module (its pricers,
    helpers and constants -- the quote history's start and the refusal reasons among them) and
    `quotehistory.session`, as syntax trees without docstrings, so a comment, a docstring or a
    reformat does not change it and anything else does."""
    from . import __file__ as excursions_file

    trees = [
        ast.parse(Path(excursions_file).read_text(encoding="utf-8")),
        ast.parse(textwrap.dedent(inspect.getsource(quotehistory.session))),
    ]
    dumped = "\n".join(ast.dump(_without_docstrings(t)) for t in trees)
    return hashlib.sha256(dumped.encode()).hexdigest()


#: Per stored schema, every position's pricing inputs by id (`meic_pricing_inputs`).
_INPUTS = {"meic_ic": meic_pricing_inputs}

#: Refusals no later run can turn into a price: kept, never tried again.
PERMANENT = frozenset({BEFORE_QUOTES})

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


def _current(row, inputs: str) -> bool:
    return row is not None and row["version"] == PRICER_VERSION and row["fingerprint"] == inputs


def _outcome(row) -> dict | str:
    if row["reason"] is not None:
        return row["reason"]
    return {"mae": row["mae"], "mfe": row["mfe"], "n": row["n"], "basis": row["basis"]}


def pricer_for(schema: str, conn, db, store=None):
    """(price, stored) for `positions` over `db` (open read-only as `conn`): for a schema in
    `STORED_SCHEMAS`, a
    `price(position_id, record)` that answers from the store (the stored outcome while it is current,
    else `NOT_PRICED_YET`) and {"store", "priced_at"} saying where from and when the ledger was last
    priced (when its newest outcome was stored; None if never); for any other schema (None, None),
    so it is priced on the read."""
    from cherrypick.core import ledgers

    schema = ledgers.canonical_schema(schema)
    if schema not in STORED_SCHEMAS:
        return None, None
    where = default_store(store)
    have = _stored(where, _ledger_key(db))
    inputs = _INPUTS[schema](conn)

    def price(pid, _record):
        row = have.get(pid)
        return _outcome(row) if _current(row, inputs.get(pid, "")) else NOT_PRICED_YET

    last = max((r["priced_at"] for r in have.values()), default=None)
    return price, {"store": str(where), "priced_at": last}


def price_ledger(conn, schema: str, records, *, db, store=None, history_db=None) -> dict:
    """Price every record of `conn` (a read-only ledger) the store holds no current priced row for,
    and write each outcome. Returns {"records", "priced", "not_priced", "kept"}: how many it read,
    priced now, could not price now (each stored with its reason; a record with no id is counted and
    not stored), and left as stored (priced, or a permanent refusal)."""
    from cherrypick.core import ledgers

    ledger, where = _ledger_key(db), default_store(store)
    inputs = _INPUTS[ledgers.canonical_schema(schema)](conn)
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
        for pid, _r in unique_positions(records):
            row, now_in = have.get(pid), inputs.get(pid, "")
            if _current(row, now_in) and (row["reason"] is None or row["reason"] in PERMANENT):
                counts["kept"] += 1
                continue
            got = price_one(conn, schema, pid, load)
            vals = got if isinstance(got, dict) else {}
            counts["priced" if vals else "not_priced"] += 1
            if not vals and _current(row, now_in) and row["reason"] == got:
                continue  # the same refusal as stored: nothing to write
            batch.append(
                {
                    "ledger": ledger,
                    "position_id": pid,
                    "version": PRICER_VERSION,
                    "fingerprint": now_in,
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
    "PERMANENT",
    "pricer_digest",
    "PRICER_VERSION",
    "STORED_SCHEMAS",
    "default_store",
    "price_ledger",
    "pricer_for",
]
