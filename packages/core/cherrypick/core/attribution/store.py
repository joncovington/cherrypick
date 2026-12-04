"""The stored attribution of a ledger too large to price on a page read.

MEIC's condors are attributed along the quote history, about 0.15 to 0.3 s each, and its paper ledger holds
tens of thousands: the first full read is most of an hour. So the nightly `attribution-meic` job
prices each closed condor once (`price_ledger`) into a store under the cherrypick home, in
time-budgeted chunks a later run resumes, and the page reads the stored rows (`listing`, `lookup`)
over its own window instead. The ledger is only ever read.

What is kept, per (ledger, position id; MEIC's `ic_order_id` is unique in its ledger): the trade's
`meic.row` (every figure rounded to the cent so a row adds up), or the reason it is not priced; the
pricing version; and a fingerprint of the position's pricing inputs (`excursions.meic_pricing_inputs`
and the ledger's money fields for the record). A stored row is used only while both still match, so a
condor settled again, or a change to the pricing, is priced again on the next run; a test pins the
pricing code to `PRICER_VERSION`, so it cannot change without the version. A position stored with a
reason is tried again on every run, after the ones never priced (a recording gap filled later is then
priced), except a session before the quote history, which no later run can price. A record the store
has no current row for is counted as not priced yet, never drawn as zero.
"""

from __future__ import annotations

import ast
import hashlib
import inspect
import textwrap
import time
from functools import lru_cache
from pathlib import Path

from cherrypick.core import american, bs, excursions, home, quotehistory
from cherrypick.core import attribution as A
from cherrypick.core.attribution import meic
from cherrypick.core.clock import now_iso
from cherrypick.core.db import connect, connect_ro

#: The one schema read so far. Any other module is "not read for this module".
STORED_SCHEMAS = frozenset({"meic_ic"})
NOT_READ = "not read for this module"

#: Bumped whenever the pricing changes what a stored row would say. `pricer_digest()` is pinned to it
#: (tests/test_attribution_store.py), so a change to that code fails the suite until the version moves
#: with it, and the store then prices every position again.
PRICER_VERSION = 1

#: A closed record the nightly job has not priced yet.
NOT_PRICED_YET = "not priced yet: the nightly attribution job prices each closed condor"

#: Refusals no later run can turn into a price: kept, never tried again.
PERMANENT = frozenset({excursions.BEFORE_QUOTES})

#: The ledger record's own money fields, part of a row's fingerprint beside the pricing inputs.
_RECORD_FIELDS = ("arm", "session", "gross_pnl", "cost", "fees", "settlement", "net_pnl", "slippage")

MONEY = (*A.FACTORS, "residual", "marked", "unmarked", "gross", "fees", "settlement", "net")

#: Rows written per transaction: a run stopped part way keeps what it priced, and a page read waits at
#: most one short batch.
BATCH = 500

#: `listing` hands over this many rows, newest session first, unless asked for another count; the
#: totals always cover every row.
ROWS_LIMIT = 1000

_REAL = (*A.FACTORS, "residual", "theta_vega", "crossing_theta_vega", "marked", "unmarked", "gross")
_REAL += ("fees", "settlement", "net", "slippage_in_gross", "coverage")
_COLUMNS = (
    ("ledger", "TEXT NOT NULL"),
    ("position_id", "TEXT NOT NULL"),
    ("version", "INTEGER NOT NULL"),
    ("fingerprint", "TEXT NOT NULL"),
    ("arm", "TEXT"),
    ("session", "TEXT"),
    ("symbol", "TEXT"),
    *((k, "REAL") for k in _REAL),
    ("unpriced_leg_steps", "INTEGER"),
    ("samples", "INTEGER"),
    ("entry_time", "TEXT"),
    ("exit_time", "TEXT"),
    ("first_mark", "TEXT"),
    ("last_mark", "TEXT"),
    ("over_bound", "INTEGER"),
    ("cause_t0", "TEXT"),
    ("cause_t1", "TEXT"),
    ("cause_residual", "REAL"),
    ("cause_reason", "TEXT"),
    ("reason", "TEXT"),
    ("priced_at", "TEXT NOT NULL"),
)
_DDL = (
    "CREATE TABLE IF NOT EXISTS attribution ("
    + ", ".join(f"{name} {kind}" for name, kind in _COLUMNS)
    + ", PRIMARY KEY (ledger, position_id))"
)
_INSERT = "INSERT OR REPLACE INTO attribution VALUES (" + ", ".join(f":{name}" for name, _ in _COLUMNS) + ")"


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
    """The sha256 of the code a stored row depends on: the attribution calculation and its MEIC
    adapter, the two pricing models, the excursions helpers it reads times and the quote history's
    start through, and `quotehistory.session`, as syntax trees without docstrings, so a comment, a
    docstring or a reformat does not change it and anything else does. The calendar and the clock's
    session tables are not in it: a holiday added for a later year changes no stored session."""
    files = [A.__file__, meic.__file__, bs.__file__, american.__file__]
    trees = [ast.parse(Path(f).read_text(encoding="utf-8")) for f in files]
    trees.append(ast.parse(textwrap.dedent(inspect.getsource(excursions.as_et))))
    trees.append(ast.parse(textwrap.dedent(inspect.getsource(quotehistory.session))))
    dumped = "\n".join(ast.dump(_without_docstrings(t)) for t in trees)
    dumped += f"\n{excursions.QUOTE_HISTORY_FROM}|{excursions.BEFORE_QUOTES}"
    return hashlib.sha256(dumped.encode()).hexdigest()


def default_store(override=None) -> Path:
    """The store: `override` where given, else `data/attribution/store.db` under the cherrypick home."""
    return Path(override) if override else home.data_dir("attribution") / "store.db"


def _ledger_key(db) -> str:
    """The ledger's own path, resolved, so the same file read from two spellings is one ledger."""
    return str(Path(db).resolve())


def _stored(store: Path, ledger: str) -> dict:
    if not store.exists():
        return {}
    conn = connect_ro(store)
    try:
        if (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'attribution'"
            ).fetchone()
            is None
        ):
            return {}  # a store file nothing was written to yet
        rows = conn.execute("SELECT * FROM attribution WHERE ledger = ?", (ledger,)).fetchall()
    finally:
        conn.close()
    return {r["position_id"]: r for r in rows}


def _fingerprint(inputs: dict, position_id: str, record: dict) -> str:
    return f"{inputs.get(position_id, '')}#{tuple(record.get(k) for k in _RECORD_FIELDS)!r}"


def _current(row, fingerprint: str) -> bool:
    return row is not None and row["version"] == PRICER_VERSION and row["fingerprint"] == fingerprint


def _values(ledger: str, position_id: str, fingerprint: str, got: dict | str) -> dict:
    """The stored row for one outcome: a `meic.row`, or a refusal's reason with every figure empty."""
    vals = {name: None for name, _ in _COLUMNS}
    vals |= {"ledger": ledger, "position_id": position_id, "version": PRICER_VERSION}
    vals |= {"fingerprint": fingerprint, "priced_at": now_iso()}
    if isinstance(got, str):
        return vals | {"reason": got}
    cause = got["over_bound_cause"] or {}
    vals |= {k: v for k, v in got.items() if k in vals}
    vals |= {"over_bound": int(got["over_bound"]), "cause_reason": cause.get("reason")}
    return (
        vals
        | {"cause_t0": cause.get("t0"), "cause_t1": cause.get("t1")}
        | {"cause_residual": cause.get("residual")}
    )


_INTERNAL = {"ledger", "version", "fingerprint", "reason", "priced_at"}


def _as_row(r) -> dict:
    """A stored row as `meic.row` gave it (without steps)."""
    out = {name: r[name] for name, _ in _COLUMNS if name not in _INTERNAL}
    out["over_bound"] = bool(out["over_bound"])
    cause = {k: out.pop(f"cause_{k}") for k in ("t0", "t1", "residual", "reason")}
    out["over_bound_cause"] = cause if out["over_bound"] else None
    return out


def price_ledger(
    conn, records, *, db, store=None, history_db=None, budget_seconds=None, clock=time.monotonic
) -> dict:
    """Price the records of `conn` (a read-only ledger) the store holds no current priced row for, until
    done or `budget_seconds` is spent (None: no limit), and write each outcome; the next run takes up
    what is left. Never-priced records go first, the stored refusals a filled gap might price after.
    Returns {"records", "priced", "refused", "kept", "remaining", "budget_spent"}: how many it read,
    priced now, refused now (each stored with its reason; a record with no id is counted and not
    stored), left as stored (priced, or a permanent refusal), left for a later run, and whether the
    budget ended the run."""
    ledger, where = _ledger_key(db), default_store(store)
    inputs = excursions.meic_pricing_inputs(conn)
    with connect(where, row_factory=None) as made:  # the table first, so a run cut short leaves one
        made.execute(_DDL)
    made.close()
    have = _stored(where, ledger)
    load = lru_cache(maxsize=2)(lambda symbol, day: quotehistory.session(symbol, day, history_db=history_db))
    new, retry = [], []
    counts = {"records": len(records), "priced": 0, "refused": 0, "kept": 0}
    counts["refused"] = sum(1 for r in records if r.get("position_id") is None)
    for pid, record in excursions.unique_positions(records):
        fp, row = _fingerprint(inputs, pid, record), have.get(pid)
        if not _current(row, fp):
            new.append((pid, record, fp, row))
        elif row["reason"] is None or row["reason"] in PERMANENT:
            counts["kept"] += 1
        else:
            retry.append((pid, record, fp, row))
    todo = new + retry
    started, done = clock(), 0
    w = connect(where, row_factory=None)
    try:
        batch: list[dict] = []
        for pid, record, fp, row in todo:
            if budget_seconds is not None and clock() - started >= budget_seconds:
                break
            done += 1
            got = meic.priced(conn, pid, record, load)
            counts["refused" if isinstance(got, str) else "priced"] += 1
            if isinstance(got, str) and row is not None and row["reason"] == got and _current(row, fp):
                continue  # the same refusal as stored: nothing to write
            batch.append(_values(ledger, pid, fp, got))
            if len(batch) >= BATCH:
                with w:
                    w.executemany(_INSERT, batch)
                batch = []
        with w:
            w.executemany(_INSERT, batch)
    finally:
        w.close()
    return {**counts, "remaining": len(todo) - done, "budget_spent": done < len(todo)}


def lookup(conn, record: dict, *, db, store=None) -> dict | str | None:
    """One record's stored outcome while it is current: its `meic.row` (without steps), or the reason
    it is not priced; None where the store holds no current row for it."""
    have = _stored(default_store(store), _ledger_key(db))
    pid = str(record["position_id"])
    row = have.get(pid)
    if not _current(row, _fingerprint(excursions.meic_pricing_inputs(conn), pid, record)):
        return None
    return row["reason"] if row["reason"] is not None else _as_row(row)


#: The figures a group's totals add up, row by row. Slippage is the measure inside gross, never a cost.
_SUMMED = (*MONEY, "theta_vega", "crossing_theta_vega", "slippage_in_gross")


def new_totals() -> dict:
    return {
        "trades": 0,
        "not_priced_yet": 0,
        "over_bound": 0,
        "settlement_not_recorded": 0,
        **{k: 0.0 for k in _SUMMED},
    }


def add_to(totals: dict, row: dict) -> None:
    """One priced row into a group's totals. Sums are of the rows' own cents, so a group adds up
    like a row does; a settlement the ledger does not record is counted, and adds nothing."""
    totals["trades"] += 1
    totals["over_bound"] += bool(row["over_bound"])
    totals["settlement_not_recorded"] += row["settlement"] is None
    for k in _SUMMED:
        if row[k] is not None:
            totals[k] = round(totals[k] + row[k], 2)


def listing(conn, records, *, db, store=None, arm=None, limit=ROWS_LIMIT) -> dict:
    """The stored attribution of a window's closed `records` (`ledgers.open_window`'s), sums done here:
    {"stored": {store, priced_at}, "clock", the clock's constants, "residual_bound", "reasons",
    "arms": {arm: totals}, "total": totals, "not_read": {reason: n}, "not_priced_yet", "over_bound":
    [rows' ids and cause], "rows": [priced rows, newest session first, at most `limit`], "rows_total"}.
    A record with no current row is counted `not_priced_yet` (overall and in its arm), never a zero; a
    refusal is counted under its reason in `not_read`. `arm` limits the rows and the over-bound list."""
    where = default_store(store)
    have = _stored(where, _ledger_key(db))
    inputs = excursions.meic_pricing_inputs(conn)
    arms: dict[str, dict] = {}
    total, not_read, rows = new_totals(), {}, []
    for pid, record in excursions.unique_positions(records):
        key = record.get("arm") or ""
        stored = have.get(pid)
        if not _current(stored, _fingerprint(inputs, pid, record)):
            arms.setdefault(key, new_totals())["not_priced_yet"] += 1
            total["not_priced_yet"] += 1
        elif stored["reason"] is not None:
            not_read[stored["reason"]] = not_read.get(stored["reason"], 0) + 1
        else:
            row = _as_row(stored)
            add_to(arms.setdefault(key, new_totals()), row)
            add_to(total, row)
            if arm is None or key == arm:
                rows.append(row)
    over = [
        {
            **{k: row[k] for k in ("position_id", "arm", "session", "residual", "marked")},
            "cause": row["over_bound_cause"],
        }
        for row in rows
        if row["over_bound"]
    ]
    no_id = sum(1 for r in records if r.get("position_id") is None)
    if no_id:
        not_read["the record has no position id"] = no_id
    rows.sort(key=lambda r: (str(r["session"]), r["position_id"]), reverse=True)
    return {
        "stored": {
            "store": str(where),
            "priced_at": max((r["priced_at"] for r in have.values()), default=None),
        },
        "clock": A.TRADING,
        "overnight_fraction": A.OVERNIGHT_FRACTION,
        "non_trading_day_fraction": A.NON_TRADING_DAY_FRACTION,
        "residual_bound": {"fraction": A.RESIDUAL_BOUND_FRACTION, "floor": A.RESIDUAL_BOUND_FLOOR},
        "reasons": A.RESIDUAL_REASONS,
        "arms": arms,
        "total": total,
        "not_read": not_read,
        "not_priced_yet": total["not_priced_yet"],
        "over_bound": over,
        "rows": rows[: max(0, limit)],
        "rows_total": len(rows),
    }
