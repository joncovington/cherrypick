"""`python -m cherrypick.core.excursions` -- one position's excursion as JSON, for the console.

Commands:
    read --db PATH --schema SCHEMA --position-id ID
    list --db PATH --schema SCHEMA [--start YYYY-MM-DD] [--end YYYY-MM-DD] [--era ERA]

`read` is {"ok": true, "schema": ..., "position_id": ..., **excursion(...)}. A position the module
keeps no marks for is ok with `recorded: false` and the reason: that is an answer, not a failure.

`list` is {"ok": true, "schema": ..., **positions(...)}: every closed record over the window, read as
`core.metrics` reads them (`ledgers.read_window`), so each position pairs with its net. An unknown
schema or an unreadable db is {"ok": false, "error": ...}, never a traceback.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys

from cherrypick.core import ledgers

from . import excursion, positions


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


def cmd_list(args) -> dict:
    records, why = ledgers.read_window(args.db, args.schema, args.start, args.end, args.era)
    if records is None:
        return {"ok": False, "error": why}
    try:
        conn = ledgers.connect_ro(args.db)
        try:
            out = positions(conn, args.schema, records)
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return {"ok": False, "error": f"cannot read {args.db!r}: {exc}"}
    return {"ok": True, "schema": args.schema, **out}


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
    args = ap.parse_args(argv)
    result = {"read": cmd_read, "list": cmd_list}[args.cmd](args)
    print(json.dumps(result))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
