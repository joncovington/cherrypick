"""`python -m cherrypick.core.attribution` -- Greek P&L attribution for MEIC's closed 0DTE condors, as JSON.

Commands:
    price --db PATH [--db PATH ...] [--budget-seconds N] [--store PATH] [--history-db PATH]
    list --db PATH --schema SCHEMA [--start YYYY-MM-DD] [--end YYYY-MM-DD] [--era ERA] [--arm ARM]
         [--symbol SYMBOL] [--limit N] [--store PATH]
    read --db PATH --schema SCHEMA --position-id ID [--steps] [--store PATH] [--history-db PATH]

`price` is the nightly job (`attribution-meic`): each ledger's closed condors the store has no current
row for, priced into the store (`store.price_ledger`) until `--budget-seconds` (default 600, 0 for no
limit) is spent, the budget shared over the ledgers in the order given. The next run takes up what is
left, so a first backfill of tens of thousands runs in chunks. {"ok": ..., "ledgers": [{"db",
"records", "priced", "refused", "kept", "remaining", "budget_spent", "seconds"} or {"db", "skipped"} or
{"db", "error"}]}. A ledger that is not there is skipped, not a failure.

`list` is the stored attribution over a window (`store.listing`): per-arm and overall totals summed in
core, the rows, the trades it could not read under their reason, those not priced yet, and every trade
whose residual is past the bound with its cause. `--symbol` reads that symbol's trades alone, totals
included. A schema other than MEIC's is ok with `read: false`
and the reason: that is an answer, not a failure.

`read` is one condor: its stored row (priced live where the store has none yet, `stored` says which),
its money laid out to add up (marked P&L split into theta, vega, delta, gamma, vanna + charm and the
residual; `unmarked`, the part of the ledger's gross off the marked path; gross; fees; settlement, None
where the ledger records none; net), where its marked path starts and ends and how much of the trade
that covers, when each side left the book (`exits`), and with `--steps` every step. Money is
whole-position dollars, to the cent.

The ledgers are opened read-only; the store is the only thing written.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from functools import lru_cache
from pathlib import Path

from cherrypick.core import attribution as A
from cherrypick.core import ledgers, quotehistory
from cherrypick.core.attribution import meic, store

DEFAULT_BUDGET_SECONDS = 600


def _not_read(schema: str) -> dict | None:
    if ledgers.canonical_schema(schema) in store.STORED_SCHEMAS:
        return None
    return {"ok": True, "schema": schema, "read": False, "reason": store.NOT_READ}


def cmd_list(args) -> dict:
    if (answer := _not_read(args.schema)) is not None:
        return answer
    try:
        with ledgers.open_window(args.db, args.schema, args.start, args.end, args.era) as (conn, records):
            if args.symbol is not None:
                records = [r for r in records if r.get("symbol") == args.symbol]
            out = store.listing(conn, records, db=args.db, store=args.store, arm=args.arm, limit=args.limit)
    except (ledgers.WindowRefused, sqlite3.Error) as refused:
        return {"ok": False, "error": str(refused)}
    return {"ok": True, "schema": args.schema, "read": True, **out}


def cmd_read(args) -> dict:
    if (answer := _not_read(args.schema)) is not None:
        return answer
    try:
        with ledgers.open_window(args.db, args.schema) as (conn, records):
            record = next((r for r in records if str(r.get("position_id")) == args.position_id), None)
            if record is None:
                return {"ok": False, "error": f"no closed position {args.position_id!r}"}
            got = None if args.steps else store.lookup(conn, record, db=args.db, store=args.store)
            load = lru_cache(maxsize=2)(
                lambda symbol, day: quotehistory.session(symbol, day, history_db=args.history_db)
            )
            stored = got is not None
            if got is None:  # not in the store yet, or the steps are wanted (it keeps none)
                got = meic.priced(conn, args.position_id, record, load, steps=args.steps)
            exits = store.leg_exits(conn, args.position_id)
    except (ledgers.WindowRefused, sqlite3.Error) as refused:
        return {"ok": False, "error": str(refused)}
    base = {"ok": True, "schema": args.schema, "position_id": args.position_id, "stored": stored}
    if isinstance(got, str):
        return {**base, "attributed": False, "reason": got}
    return {
        **base,
        "attributed": True,
        **A.clock_note(),
        **got,
        "exits": exits,
        "coverage_floor": store.LOW_COVERAGE,
        "reasons": A.RESIDUAL_REASONS,
    }


def cmd_price(args) -> dict:
    where = store.default_store(args.store)
    budget = args.budget_seconds or None
    started = time.monotonic()
    done = []
    for db in args.db:
        if not Path(db).exists():
            done.append({"db": db, "skipped": "no ledger at this path"})
            continue
        left = None if budget is None else max(0.0, budget - (time.monotonic() - started))
        began = time.monotonic()
        try:
            with ledgers.open_window(db, args.schema) as (conn, records):
                counts = store.price_ledger(
                    conn, records, db=db, store=where, history_db=args.history_db, budget_seconds=left
                )
        except (ledgers.WindowRefused, sqlite3.Error) as refused:
            done.append({"db": db, "error": str(refused)})
            continue
        done.append({"db": db, **counts, "seconds": round(time.monotonic() - began, 1)})
    return {
        "ok": not any("error" in d for d in done),
        "schema": args.schema,
        "store": str(where),
        "budget_seconds": budget,
        "ledgers": done,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m cherrypick.core.attribution", description=__doc__)
    schemas = sorted(set(ledgers.READERS) | set(ledgers.SCHEMA_ALIASES))
    sub = ap.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("price")
    pr.add_argument("--db", required=True, action="append", help="a ledger to price; repeat for more")
    pr.add_argument("--schema", choices=sorted(store.STORED_SCHEMAS), default="meic_ic")
    pr.add_argument(
        "--budget-seconds",
        type=float,
        default=DEFAULT_BUDGET_SECONDS,
        help="stop after this long and leave the rest for the next run; 0 for no limit",
    )
    pr.add_argument("--store", help="the stored attribution, if not the default")
    pr.add_argument("--history-db", help="the quote history, if not the default")
    ls = sub.add_parser("list")
    ls.add_argument("--db", required=True)
    ls.add_argument("--schema", required=True, choices=schemas)
    ls.add_argument("--start")
    ls.add_argument("--end")
    ls.add_argument("--era")
    ls.add_argument("--arm", help="rows of this arm only; the totals still cover every arm")
    ls.add_argument("--symbol", help="trades of this symbol only, in the totals too")
    ls.add_argument(
        "--limit", type=int, default=store.ROWS_LIMIT, help="rows to return, newest session first"
    )
    ls.add_argument("--store", help="the stored attribution, if not the default")
    rd = sub.add_parser("read")
    rd.add_argument("--db", required=True)
    rd.add_argument("--schema", required=True, choices=schemas)
    rd.add_argument("--position-id", required=True)
    rd.add_argument("--steps", action="store_true", help="include every step")
    rd.add_argument("--store", help="the stored attribution, if not the default")
    rd.add_argument("--history-db", help="the quote history, if not the default")
    args = ap.parse_args(argv)
    result = {"price": cmd_price, "list": cmd_list, "read": cmd_read}[args.cmd](args)
    print(json.dumps(result))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
