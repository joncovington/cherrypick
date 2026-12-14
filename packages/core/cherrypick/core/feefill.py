"""The fee each fee-less closed MEIC row would have paid, for a reader outside Python (#1858).

`python -m cherrypick.core.feefill --db <meic ledger>` prints one JSON object, keyed by
`ic_order_id`: `{"fee": <dollars>, "estimated": <bool>}` for every closed row with a gross and no
recorded fee that `core.ledgers.meic_fee_fill` can price. `estimated` is true on a live row only (a
paper fee is modeled either way). A row it cannot price is left out: its reader keeps it n/r.
Read-only: the ledger is opened read-only and nothing is written.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from cherrypick.core import db as core_db
from cherrypick.core import ledgers


def fills(conn) -> dict:
    arm = core_db.arm_column(conn, "ic_trades")
    cols = {c[1] for c in conn.execute("PRAGMA table_info(ic_trades)")}
    mode = ", execution_mode" if "execution_mode" in cols else ""
    rows = conn.execute(
        f"SELECT ic_order_id, {arm} AS arm, pnl, fees{mode} FROM ic_trades"
        " WHERE exit_time IS NOT NULL AND pnl IS NOT NULL AND fees IS NULL"
    ).fetchall()
    out = {}
    for r in rows:
        fee = ledgers.meic_fee_fill(conn, r["ic_order_id"])
        if fee is not None:
            out[r["ic_order_id"]] = {"fee": fee, "estimated": ledgers.meic_is_live(r)}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m cherrypick.core.feefill", description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True, type=Path, help="the MEIC ledger (paper or live)")
    args = ap.parse_args(argv)
    if not args.db.exists():
        print("{}")
        return 0
    conn = sqlite3.connect(f"{args.db.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        print(json.dumps(fills(conn), sort_keys=True))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
