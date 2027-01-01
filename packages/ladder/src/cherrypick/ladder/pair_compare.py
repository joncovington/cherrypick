"""A paper pair's lots beside the real ladder's and paper's `live-shadow`, one row per buy level.

Reads the pair's `on` ledger from `start_date`, never its `dry_run` or `trial`, and writes nothing. The
three are the same trade seen three ways, so each has its own total and none is added to another. Both
others follow the `live` block and not the pair's: `block_differs` lists what the two set differently,
and is to be read first.

A level one side did not buy says why where that side's journal knows (`_why`): `cap`, `settled_cash`,
`halted`, another of its blocks, `not_filled` (it had the order resting) or `not_running`."""

from __future__ import annotations

import os
from contextlib import closing
from datetime import datetime

from cherrypick.ladder import analytics, db, live_account, live_db, live_gates, paper_loop

SIDES = ("pair", "live", "paper")
#: Not trading settings: how each side is switched, not what it buys.
_NOT_COMPARED = frozenset(
    {"enabled", "stage", "start_date", "dry_run", "gate0_confirmed", "arm_persists", "validate_dry_run"}
)
_WORDS = {
    "name_cap_full": "cap",
    "total_cap_full": "cap",
    "group_cap_full": "cap",
    "dollar_ceiling": "cap",
    "over_cap": "cap",
    "settled_cash_short": "settled_cash",
    "half_day_no_entries": "half_day",
}
_MONEY = ("entry_value", "exit_value", "gross_pnl", "fees", "settlement", "slippage", "net_pnl")
_TICK_WINDOW_SECONDS = 120


class _Side:
    """One ledger, open read-only; an absent one has traded nothing."""

    def __init__(self, path: str, arm: str | None):
        self.conn = db.connect_ro(path) if os.path.exists(path) else None
        self.arm = arm

    def rows(self, sql: str, args: tuple = ()) -> list[dict]:
        return [dict(r) for r in self.conn.execute(sql, args)] if self.conn is not None else []

    def lots(self, since: str) -> list[dict]:
        where, args = "buy_session >= ?", [since]
        if self.arm is not None:
            where, args = f"{where} AND arm = ?", [*args, self.arm]
        return self.rows(f"SELECT * FROM ladder_positions WHERE {where} ORDER BY buy_time, id", tuple(args))

    def ticked(self, since: str) -> set[str]:
        found = self.rows(
            "SELECT DISTINCT session_date AS day FROM ladder_loop_iterations WHERE session_date >= ?",
            (since,),
        )
        return {r["day"] for r in found}

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()


def _seconds(stamp) -> float | None:
    try:
        return datetime.fromisoformat(str(stamp)).timestamp()
    except (TypeError, ValueError):
        return None


def _why(side: _Side, day: str, symbol: str, level: float, at: float | None) -> str | None:
    """Why a side has no lot at a level another bought at `at`, from its own journal, or None."""
    arm = "" if side.arm is None else " AND arm = ?"
    args = (day, symbol) if side.arm is None else (day, symbol, side.arm)
    for r in side.rows(
        "SELECT reason, first_ts, last_ts FROM ladder_decisions WHERE trade_date = ? AND symbol IN (?, '-') "
        f"AND (mode = 'blocked' OR (mode = 'entry' AND accepted = 0)){arm} ORDER BY id DESC",
        args,
    ):
        first, last = _seconds(r["first_ts"]), _seconds(r["last_ts"])
        covers = None in (at, first, last) or (
            first - _TICK_WINDOW_SECONDS <= at <= last + _TICK_WINDOW_SECONDS
        )
        if covers:
            word = str(r["reason"]).split(" ")[0].rstrip(":")
            return _WORDS.get(word, word)
    ran = side.rows("SELECT ran_at FROM ladder_loop_iterations WHERE session_date = ?", (day,))
    if not any(at is None or abs(float(r["ran_at"]) - at) <= _TICK_WINDOW_SECONDS for r in ran):
        return "not_running"
    if side.arm is None and side.rows(
        "SELECT 1 FROM ladder_orders WHERE side = 'buy' AND symbol = ? AND placed_session = ? "
        "AND ABS(limit_price - ?) < 0.005",
        (symbol, day, level),
    ):
        return "not_filled"
    return None


def _lot(r: dict, bids: dict[str, dict]) -> dict:
    out = {
        "buy_level": r["buy_level"],
        "shares": r["quantity"],
        "buy_price": r["buy_price"],
        "buy_time": r["buy_time"],
        "status": r["status"],
        "entry_value": r["entry_value"],
        "sell_price": r["sell_price"],
        "sell_session": r["sell_session"],
        "exit_value": r["exit_value"],
        "gross_pnl": r["gross_pnl"],
        "fees": r["fees"],
        "settlement": r["settlement"],
        "slippage": r["slippage"],
        "net_pnl": r["net_pnl"],
        "fees_source": r.get("fees_source"),
    }
    if r["status"] == "open":
        bid = (bids.get(r["symbol"]) or {}).get("bid")
        # Before the sale's fees, and never part of a net: nothing has been sold.
        out["open_mark"] = None if bid is None else round(r["entry_value"] + r["quantity"] * bid, 2)
    return out


def _step(r: dict) -> int:
    """Which buy of its session a lot was, as its id says."""
    return int(str(r["position_id"]).rsplit(":", 1)[-1])


def _sum(values: list) -> float | None:
    return round(sum(values), 2) if values and None not in values else None


def _total(rows: list[dict], side: str) -> dict:
    lots = [r[side] for r in rows if r[side]]
    closed = [lot for lot in lots if lot["status"] == "closed"]
    marks = [lot["open_mark"] for lot in lots if lot["status"] == "open"]
    return {
        "lots": len(lots),
        "closed": len(closed),
        # One lot with a part not recorded leaves that part, and the net, not recorded.
        **{k: _sum([lot[k] for lot in closed]) for k in _MONEY},
        "open": len(marks),
        "open_mark": _sum(marks),
    }


def compare(config: dict, name: str, since: str | None = None) -> dict:
    """`config` is the ladder's whole config. The totals cover the sessions the pair and paper both ran."""
    name = live_account.paper_name(name)  # a real account is not a pair
    before = live_account.name()
    try:
        live_account.activate(None)
        real = live_db.live_db_path()
        live_account.activate(name)
        block = live_gates.live_block(live_account.config_view(config, name))
        mine = live_account.ledger_path("on")
    finally:
        live_account.activate(before)
    since = max(since or "", str(block.get("start_date") or ""))
    twin = paper_loop.twin_arm(config)
    sides = {
        "pair": _Side(mine, None),
        "live": _Side(real, None),
        "paper": _Side(db.resolve_path(), twin or "live-shadow"),
    }
    with closing(sides["pair"]), closing(sides["live"]), closing(sides["paper"]):
        bids = analytics.latest_marks(sides["paper"].conn)
        ran = {s: sides[s].ticked(since) for s in SIDES}
        first = min(ran["pair"], default=None)
        lots: dict[tuple, dict] = {}
        for s in SIDES if first else ():
            for r in sides[s].lots(max(since, first)):
                lots.setdefault((r["buy_session"], r["symbol"], _step(r)), {})[s] = r
        rows = []
        for (day, symbol, n), found in sorted(lots.items()):
            at = min((t for r in found.values() if (t := _seconds(r["buy_time"])) is not None), default=None)
            level = next(iter(found.values()))["buy_level"]
            rows.append(
                {
                    "session": day,
                    "symbol": symbol,
                    "step": n,
                    "verdict": "same" if len(found) == len(SIDES) else "only_" + "_and_".join(found),
                    "missing": {s: _why(sides[s], day, symbol, level, at) for s in SIDES if s not in found},
                    **{s: _lot(found[s], bids) if s in found else None for s in SIDES},
                }
            )
        waits = sides["live"].rows(
            "SELECT DISTINCT trade_date AS day FROM ladder_decisions WHERE mode = 'blocked' "
            "AND reason LIKE 'settled_cash_short%' AND trade_date >= ? ORDER BY trade_date",
            (max(since, first or "9999"),),
        )
    shared = ran["pair"] & ran["paper"]
    counted = [r for r in rows if r["session"] in shared]
    main = live_gates.live_block(config)
    keys = sorted(k for k in {*block, *main} - _NOT_COMPARED if not str(k).startswith("_"))
    return {
        "ok": True,
        "account_name": name,
        "block_differs": {
            k: {"pair": block.get(k), "live": main.get(k)} for k in keys if block.get(k) != main.get(k)
        },
        "since": since or None,
        "shadow_arm": twin,
        "settled_cash_days": [r["day"] for r in waits],
        "rows": rows,
        "marks": {k: v for k, v in bids.items() if k in {r["symbol"] for r in rows}},
        "totals": {
            "sessions": len(shared),
            "live_sessions": len(shared & ran["live"]),
            **{s: _total(counted, s) for s in SIDES},
        },
    }
