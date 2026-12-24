"""The earnings live ledger: `~/.cherrypick/data/earnings/live_trades.db`.

A file of its own. It is not the paper ledger, and not `earnings_trades.db`, which holds the hand
orders placed before v0.12.0 and which nothing writes. Its path never follows `EARNINGS_DATA_DIR`:
that override points the paper ledger somewhere else, and a live loop that honored it could write real
fills into a paper folder.

**Same tables, so the same readers and the same exit rules work.** `trades`, `position_marks`,
`management_events`, `loop_iterations` and `open_leg_symbols` are the paper schema
(`db_paper._DDL` and its migrations). The live file adds:

- columns on `trades` for what only a broker gives, and `twin_order_id`, the paper trade a position
  was selected from;
- `live_orders`: one row per order the loop placed or found, keyed by its client id;
- `live_decisions`: one row per decision, the refused ones included;
- `live_selections`: the one selection made in a session. The first one stands.

`pnl` stays gross, as in paper. Fees go in `entry_cost` and `exit_cost`, and `fees_source` says where
they came from. The `account` column is masked (`****1234`) as it is written, and
every other text is stored with any value under an account key masked. A bare number inside a broker's
message is not recognizable, so a caller masks that before it writes one.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time

from cherrypick.core import db as _core_db
from cherrypick.core import home as _home
from cherrypick.core.redact import mask_account, redact_accounts

from cherrypick.earnings import db_paper as _paper

ARM = "live:iron_condor"

_LIVE_DDL = """
CREATE TABLE IF NOT EXISTS live_orders (
    client_id           TEXT PRIMARY KEY,
    broker_order_id     TEXT,
    trade_id            TEXT,
    twin_order_id       TEXT,
    side                TEXT NOT NULL,
    symbol              TEXT NOT NULL,
    session_date        TEXT NOT NULL,
    step                INTEGER NOT NULL DEFAULT 0,
    limit_price         REAL NOT NULL,
    worst_case          REAL,
    reason              TEXT,
    account             TEXT,
    state               TEXT NOT NULL,
    final               INTEGER NOT NULL DEFAULT 0,
    placed_at           REAL,
    cancel_requested_at REAL,
    fill_price          REAL,
    filled_at           REAL,
    fees                REAL,
    fees_source         TEXT,
    spec_json           TEXT
);
CREATE INDEX IF NOT EXISTS idx_live_orders_final ON live_orders(final, side);

CREATE TABLE IF NOT EXISTS live_decisions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    decided_at    REAL NOT NULL,
    session_date  TEXT NOT NULL,
    mode          TEXT NOT NULL,
    symbol        TEXT,
    trade_id      TEXT,
    twin_order_id TEXT,
    action        TEXT NOT NULL,
    reason        TEXT,
    detail_json   TEXT
);
CREATE INDEX IF NOT EXISTS idx_live_decisions_session ON live_decisions(session_date);

CREATE TABLE IF NOT EXISTS live_selections (
    session_date   TEXT PRIMARY KEY,
    selected_at    REAL NOT NULL,
    selection_json TEXT NOT NULL
);
"""

_LIVE_COLUMNS = {
    "account": "TEXT",
    "twin_order_id": "TEXT",
    "entry_order_id": "TEXT",
    "exit_order_id": "TEXT",
    "fees_source": "TEXT",
    "needs_review": "TEXT",
}
_LIVE_MIGRATIONS = [
    ("trades", name, f"ALTER TABLE trades ADD COLUMN {name} {decl}") for name, decl in _LIVE_COLUMNS.items()
]


def ledger_path() -> str:
    return os.path.join(str(_home.home()), "data", "earnings", "live_trades.db")


def connect(path: str | None = None) -> sqlite3.Connection:
    """Open the live ledger for writing, creating and migrating it."""
    target = path or ledger_path()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    conn = _core_db.connect(target, pragmas=("journal_mode=WAL", "synchronous=NORMAL"))
    conn.executescript(_paper._DDL + _LIVE_DDL)
    _core_db.apply_additive_migrations(conn, _paper._MIGRATIONS + _LIVE_MIGRATIONS)
    conn.commit()
    return conn


def connect_ro(path: str | None = None) -> sqlite3.Connection:
    """The ledger read-only. A missing file raises and creates nothing."""
    return _core_db.connect_ro(path or ledger_path())


def _clean(value):
    return redact_accounts(value) if isinstance(value, str) else value


def _upsert(conn, table: str, key: str, row: dict) -> None:
    """Insert the row, or update the given columns of the one with its key."""
    row = {k: _clean(v) for k, v in row.items()}
    if row.get("account") is not None:
        row["account"] = mask_account(row["account"])
    others = [c for c in row if c != key]
    with conn:
        if conn.execute(f"SELECT 1 FROM {table} WHERE {key} = ?", (row[key],)).fetchone():
            if others:
                conn.execute(
                    f"UPDATE {table} SET {', '.join(f'{c} = ?' for c in others)} WHERE {key} = ?",
                    [row[c] for c in others] + [row[key]],
                )
        else:
            conn.execute(
                f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' for _ in row)})",
                list(row.values()),
            )


def _rows(conn, sql: str, args: tuple = ()) -> list[dict]:
    return [dict(r) for r in conn.execute(sql, args)]


# --------------------------------------------------------------------------- positions
def save_trade(conn, row: dict) -> None:
    """Write a position, or the changed columns of one. Its arm is always the live arm's."""
    _upsert(conn, "trades", "order_id", {**row, "arm": ARM})


def open_trades(conn) -> list[dict]:
    """Every position not yet closed, whatever its status says."""
    return _rows(conn, "SELECT * FROM trades WHERE closed_at IS NULL ORDER BY opened_at, order_id")


def save_mark(conn, spec: dict) -> int:
    with conn:
        return _paper.insert_mark(conn, spec)


def save_event(conn, spec: dict) -> int:
    with conn:
        return _paper.insert_management_event(conn, {**spec, "arm": ARM})


def save_iteration(conn, spec: dict) -> None:
    with conn:
        _paper.insert_iteration(conn, spec)


def events(conn, order_id: str, session: str | None = None) -> list[dict]:
    """A position's management events, oldest first; one session's when it is given."""
    sql, args = "SELECT * FROM management_events WHERE order_id = ?", (order_id,)
    if session is not None:
        sql, args = sql + " AND session_date = ?", (*args, session)
    return _rows(conn, sql + " ORDER BY id", args)


# --------------------------------------------------------------------------- orders
def save_order(conn, row: dict) -> None:
    """Write an order, or the changed columns of one. A client id names one broker order for good:
    a second broker id under it raises, or the first would drop out of `known_order_ids`."""
    new = row.get("broker_order_id")
    if new is not None:
        found = conn.execute(
            "SELECT broker_order_id FROM live_orders WHERE client_id = ?", (row["client_id"],)
        ).fetchone()
        if found and found[0] is not None and str(found[0]) != str(new):
            raise ValueError(f"client id {row['client_id']} already names another broker order")
    _upsert(conn, "live_orders", "client_id", row)


def working_orders(conn, side: str | None = None) -> list[dict]:
    """Orders the broker has not ended, oldest first."""
    sql, args = "SELECT * FROM live_orders WHERE final = 0", ()
    if side is not None:
        sql, args = sql + " AND side = ?", (side,)
    return _rows(conn, sql + " ORDER BY placed_at, client_id", args)


def known_order_ids(conn) -> list[str]:
    """Every broker order id on file: what an orphan sweep compares against."""
    return [
        str(r[0])
        for r in conn.execute("SELECT broker_order_id FROM live_orders WHERE broker_order_id IS NOT NULL")
    ]


# --------------------------------------------------------------------------- decisions and the selection
def decisions(conn, session: str, *, action: str | None = None) -> list[dict]:
    """One session's decisions, oldest first, their `detail` read back."""
    sql, args = "SELECT * FROM live_decisions WHERE session_date = ?", (session,)
    if action is not None:
        sql, args = sql + " AND action = ?", (*args, action)
    rows = _rows(conn, sql + " ORDER BY id", args)
    return [{**r, "detail": json.loads(r.pop("detail_json") or "{}")} for r in rows]


def record_once(conn, *, session: str, action: str, **fields) -> bool:
    """`record_decision`, unless this session already holds the same action, trade and reason. A loop
    that meets one refusal every minute writes it once."""
    key = [fields.get(name) for name in ("twin_order_id", "symbol", "reason")]
    found = conn.execute(
        "SELECT 1 FROM live_decisions WHERE session_date = ? AND action = ? AND twin_order_id IS ? "
        "AND symbol IS ? AND reason IS ?",
        (session, action, key[0], key[1], _clean(key[2])),
    ).fetchone()
    if found:
        return False
    record_decision(conn, session=session, action=action, **fields)
    return True


def record_decision(
    conn,
    *,
    session: str,
    mode: str,
    action: str,
    symbol: str | None = None,
    trade_id: str | None = None,
    twin_order_id: str | None = None,
    reason: str | None = None,
    detail: dict | None = None,
    at: float | None = None,
) -> None:
    with conn:
        conn.execute(
            "INSERT INTO live_decisions (decided_at, session_date, mode, symbol, trade_id, twin_order_id, "
            "action, reason, detail_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                time.time() if at is None else at,
                session,
                mode,
                symbol,
                trade_id,
                twin_order_id,
                action,
                _clean(reason),
                None if detail is None else _clean(json.dumps(detail)),
            ),
        )


def latch_selection(conn, session: str, selection: dict, *, at: float | None = None) -> bool:
    """Keep this session's selection. False, with nothing written, when it already has one."""
    with conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO live_selections (session_date, selected_at, selection_json) "
            "VALUES (?, ?, ?)",
            (session, time.time() if at is None else at, _clean(json.dumps(selection))),
        )
    return cur.rowcount == 1


def selection(conn, session: str) -> dict | None:
    row = conn.execute(
        "SELECT selection_json FROM live_selections WHERE session_date = ?", (session,)
    ).fetchone()
    return json.loads(row[0]) if row else None
