"""What the ladder's other real accounts hold, for a further one, which yields to them.

Read by a further account's tick only. It takes no buy on a fund another real account has, and none that
would take every account's ladder together past `live_total`. The main account reads none of this and
never yields. No lock is held: a buy another account places in the same minute is seen on the next tick,
which cancels whatever of this account's no longer fits.

The other ledgers are opened read-only. They are found by config entry and by folder, so an account taken
out of the config while it holds still counts. One that was never written holds nothing. One that cannot
be read is unknown, never empty, and stops this account's buys.
"""

from __future__ import annotations

import os
from typing import Any

from cherrypick.ladder import live_account, live_db, live_gates

MAIN = "main"


def _ledgers(config: dict) -> dict[str, str]:
    """{account: ledger file} for every real account but this process's own."""
    base = live_account.main_dir()
    names = set(live_account.other_blocks(config)) - {MAIN}
    if os.path.isdir(base):
        names |= {e.name for e in os.scandir(base) if e.is_dir() and "." not in e.name}
    names.discard(live_account.login())
    return {MAIN: os.path.join(base, live_account.LEDGER)} | {
        n: os.path.join(base, n, live_account.LEDGER) for n in sorted(names)
    }


def _rows(path: str) -> list[dict]:
    """Each open lot and each resting buy of a ledger: its fund, its shares and what they cost."""
    conn = live_db.connect_ro(path)
    try:
        lots = [(r["symbol"], r["quantity"], r["buy_price"]) for r in live_db.open_lots(conn)]
        buys = [
            (r["symbol"], r["shares"], r["limit_price"])
            for r in live_db.open_orders(conn)
            if r["side"] == "buy"
        ]
    finally:
        conn.close()
    return [{"symbol": str(s).upper(), "shares": int(n), "price": float(p)} for s, n, p in lots + buys]


def read(config: dict) -> dict[str, Any]:
    """{"funds": {fund: account}, "rows": open lots and resting buys, "unreadable": accounts}."""
    out: dict[str, Any] = {"funds": {}, "rows": [], "unreadable": []}
    for name, block in live_account.other_blocks(config).items():
        for fund in sorted(live_account.funds_of(block)):
            out["funds"].setdefault(fund, name)
    for name, path in _ledgers(config).items():
        if not os.path.exists(path):
            continue
        try:
            rows = _rows(path)
        except Exception:  # noqa: BLE001 -- unknown is not empty
            out["unreadable"].append(name)
            continue
        out["rows"] += rows
        for row in rows:
            out["funds"].setdefault(row["symbol"], name)
    return out


def summary(other: dict) -> dict:
    """What the tick keeps for `--status`."""
    dollars = round(sum(r["shares"] * r["price"] for r in other["rows"]), 2)
    return {"funds": other["funds"], "open_dollars": dollars, "unreadable": other["unreadable"]}


# --------------------------------------------------------------------------- what stops a buy
def _fund_blocks(other: dict) -> dict[str, str]:
    return {fund: "fund_in_other_account" for fund in other["funds"]}


def _ledger_problem(other: dict) -> str | None:
    bad = other["unreadable"]
    if not bad:
        return None
    return f"other_ledger_unreadable: {', '.join(bad)}: what it holds is unknown"


def _total_problem(config: dict) -> str | None:
    bad = live_gates.total_problems(config)
    return f"live_total_invalid: {'; '.join(bad)}" if bad else None


def blocks(config: dict, other: dict, funds: list[str]) -> tuple[dict[str, str], list[str]]:
    """({fund: why it takes no buy}, the alerts to journal). `funds` are this account's own."""
    alerts = [p for p in (_ledger_problem(other), _total_problem(config)) if p]
    out: dict[str, str] = {}
    for problem in alerts:
        for fund in funds:
            out.setdefault(fund, problem.partition(":")[0])
    if live_gates.live_block(config).get("borrow") is True:
        for fund in funds:
            out.setdefault(fund, "borrow_not_built")
    return {**_fund_blocks(other), **out}, alerts
