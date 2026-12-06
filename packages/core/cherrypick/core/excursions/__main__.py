"""`python -m cherrypick.core.excursions` -- one position's excursion as JSON, for the console.

Commands:
    read --db PATH --schema SCHEMA --position-id ID
    list --db PATH --schema SCHEMA [--start YYYY-MM-DD] [--end YYYY-MM-DD] [--era ERA] [--store PATH]
    price --schema SCHEMA --db PATH [--db PATH ...] [--store PATH] [--history-db PATH]

`read` is {"ok": true, "schema": ..., "position_id": ..., **excursion(...)}. A position the module
keeps no marks for is ok with `recorded: false` and the reason: that is an answer, not a failure.

`list` is {"ok": true, "schema": ..., **positions(...), "distribution_by_tag": {arm: {"mae", "mfe":
{median, n}}}, "arms_share_lots": bool}: every closed record over the window, read as `core.metrics`
reads them (`ledgers.open_window`), so each position pairs with its net; each arm's medians over its
own positions alone; and whether the schema's arms hold the same lots (`ledgers.arms_share_lots`),
where only the per-arm figures mean anything. An unknown schema or an unreadable db is {"ok": false,
"error": ...}, never a traceback. For a schema in `store.STORED_SCHEMAS` (MEIC) the positions come from
the store the nightly job writes, not priced on the read, and `stored` says from where and when it last
priced: a record it has not priced yet is counted under `store.NOT_PRICED_YET`.

`price` is the nightly job (`excursions-meic`): each ledger's closed records priced into the store
(`store.price_ledger`), {"ok": ..., "ledgers": [{"db", "records", "priced", "not_priced", "kept"} or
{"db", "skipped"} or {"db", "error"}]}. A ledger that is not there is skipped, not a failure.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import statistics
import sys
from pathlib import Path

from cherrypick.core import ledgers

from . import excursion, positions, store


def cmd_read(args) -> dict:
    try:
        conn = ledgers.connect_ro(args.db)
        try:
            out = excursion(conn, args.schema, args.position_id)
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return {"ok": False, "error": f"cannot read {args.db!r}: {exc}"}
    return {"ok": True, "schema": args.schema, "position_id": args.position_id, **out}


def by_tag(rows: list[dict]) -> dict:
    """Each arm's MAE and MFE medians over its own priced positions. An arm's page reads its own, and a
    module whose arms hold the same lots (ladder) reads one per arm rather than a pooled median that
    counts a lot once per arm holding it. Here rather than beside `positions`, whose module source
    `store.pricer_digest` pins: summarising re-prices nothing."""
    tags: dict[str, list[dict]] = {}
    for row in rows:
        tags.setdefault(row["tag"], []).append(row)

    def median(values: list[float]) -> dict:
        return {"median": round(statistics.median(values), 2) if values else None, "n": len(values)}

    return {tag: {k: median([r[k] for r in mine]) for k in ("mae", "mfe")} for tag, mine in tags.items()}


def cmd_list(args) -> dict:
    try:
        with ledgers.open_window(args.db, args.schema, args.start, args.end, args.era) as (conn, records):
            price, stored = store.pricer_for(args.schema, conn, args.db, getattr(args, "store", None))
            # Each under its arm as core.metrics groups it (`open_window`), so a position and its net pair.
            out = positions(conn, args.schema, records, price=price)
    except (ledgers.WindowRefused, sqlite3.Error) as refused:
        return {"ok": False, "error": str(refused)}
    return {
        "ok": True,
        "schema": args.schema,
        **({"stored": stored} if stored else {}),
        **out,
        "distribution_by_tag": by_tag(out["positions"]),
        "arms_share_lots": ledgers.arms_share_lots(args.schema),
    }


def cmd_price(args) -> dict:
    where = store.default_store(args.store)
    done = []
    for db in args.db:
        if not Path(db).exists():
            done.append({"db": db, "skipped": "no ledger at this path"})
            continue
        try:
            with ledgers.open_window(db, args.schema) as (conn, records):
                counts = store.price_ledger(
                    conn, args.schema, records, db=db, store=where, history_db=args.history_db
                )
        except (ledgers.WindowRefused, sqlite3.Error) as refused:
            done.append({"db": db, "error": str(refused)})
            continue
        done.append({"db": db, **counts})
    return {
        "ok": not any("error" in d for d in done),
        "schema": args.schema,
        "store": str(where),
        "ledgers": done,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m cherrypick.core.excursions", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    rd = sub.add_parser("read")
    rd.add_argument("--db", required=True)
    rd.add_argument(
        "--schema", required=True, choices=sorted(set(ledgers.READERS) | set(ledgers.SCHEMA_ALIASES))
    )
    rd.add_argument("--position-id", required=True)
    ls = sub.add_parser("list")
    ls.add_argument("--db", required=True)
    ls.add_argument(
        "--schema", required=True, choices=sorted(set(ledgers.READERS) | set(ledgers.SCHEMA_ALIASES))
    )
    ls.add_argument("--start")
    ls.add_argument("--end")
    ls.add_argument("--era")
    ls.add_argument("--store", help="the stored excursions, if not the default (STORED_SCHEMAS only)")
    pr = sub.add_parser("price")
    pr.add_argument("--schema", required=True, choices=sorted(store.STORED_SCHEMAS))
    pr.add_argument("--db", required=True, action="append", help="a ledger to price; repeat for more")
    pr.add_argument("--store", help="the stored excursions, if not the default")
    pr.add_argument("--history-db", help="the quote history, if not the default")
    args = ap.parse_args(argv)
    result = {"read": cmd_read, "list": cmd_list, "price": cmd_price}[args.cmd](args)
    print(json.dumps(result))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
