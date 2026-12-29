"""A paper pair's condors beside paper's `live-shadow` and the main live account's, session by session.

Reads the pair's `on` ledger from `start_date`, never its `dry_run` or `trial`. Each venue has its own
total and none is added to another: they are the same trade seen three ways."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from cherrypick.core import db as _core_db

from cherrypick.meic import live_account as _live_account
from cherrypick.meic import paper
from cherrypick.meic import paths as _paths

SHADOW_ARM = "live-shadow"
_COLUMNS = (
    "trade_date, symbol, put_strike, call_strike, wing_width, put_wing, call_wing, entry_time, quantity, "
    "net_credit, status, exit_reason, put_stop_cost, call_stop_cost, pnl, fees"
)
_NOT_COMPARED = frozenset({"enabled", "stage", "start_date", "dry_run", "gate0_confirmed", "kill"})


def _condors(db: Path, arm: str, symbol: str, since: str) -> list[dict]:
    if not db.exists():
        return []
    with closing(sqlite3.connect(f"file:{db}?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        cols = {r[1] for r in con.execute("PRAGMA table_info(ic_trades)")}
        if not cols:
            return []
        source = "fees_source" if "fees_source" in cols else "NULL AS fees_source"
        rows = con.execute(
            f"SELECT {_COLUMNS}, {source} FROM ic_trades WHERE {_core_db.arm_column(con, 'ic_trades')} = ? "
            "AND symbol = ? AND trade_date >= ? AND status NOT IN ('cancelled', 'pending') "
            "ORDER BY trade_date, entry_time",
            (arm, symbol, since),
        ).fetchall()
    return [_condor(dict(r)) for r in rows]


def _side(r: dict, side: str) -> str:
    """How a side ended: `stopped`, `expired`, or `open`."""
    if r[f"{side}_stop_cost"] is not None:
        return "stopped"
    if r["exit_reason"] == "partial_fill":
        return "partial_fill"
    return "expired" if r["status"] in ("expired", "stopped") else "open"


def _condor(r: dict) -> dict:
    known = r["pnl"] is not None and r["fees"] is not None and r["status"] in ("expired", "stopped", "closed")
    return {
        "session": r["trade_date"],
        "put_strike": r["put_strike"],
        "call_strike": r["call_strike"],
        "put_wing": r["put_wing"] or r["wing_width"],
        "call_wing": r["call_wing"] or r["wing_width"],
        "entry_time": r["entry_time"],
        "quantity": r["quantity"],
        "net_credit": r["net_credit"],
        "put_side": _side(r, "put"),
        "call_side": _side(r, "call"),
        "gross_pnl": r["pnl"],
        "fees": r["fees"],
        "fees_source": r["fees_source"],
        "net_pnl": round(r["pnl"] - r["fees"], 2) if known else None,
    }


def _strikes(condors: list[dict]) -> list[tuple]:
    return sorted((c["put_strike"], c["call_strike"], c["put_wing"], c["call_wing"]) for c in condors)


def verdict(venues: dict[str, list[dict]]) -> str:
    traded = {v: _strikes(c) for v, c in venues.items() if c}
    if len(traded) == 1:
        return f"only_{next(iter(traded))}"
    first, *rest = traded.values()
    return "same_strikes" if all(s == first for s in rest) else "different_strikes"


def _total(sessions: list[dict], venue: str) -> dict:
    condors = [c for s in sessions for c in s[venue]]
    nets = [c["net_pnl"] for c in condors]
    return {
        "condors": len(condors),
        "unfinished": nets.count(None),
        "net_pnl": round(sum(n for n in nets if n is not None), 2)
        if any(n is not None for n in nets)
        else None,
    }


def compare(config: dict, login: str, since: str | None = None) -> dict:
    """`config` is MEIC's whole config. The totals cover the sessions the pair and paper both traded."""
    login = _live_account.login_name(login)
    if not _live_account.is_paper(login):
        raise _live_account.LiveAccountError(f"{login} is not a paper pair")
    block = _live_account.config_view(config, login)["live"]
    main = config.get("live") or {}
    symbol = str(block.get("symbol") or "").upper()
    since = max(since or "", str(block.get("start_date") or ""))
    data, live = _paths.data_dir(), "live"
    books = {
        "pair": _condors(data / login / "meic_trades.db", live, symbol, since),
        "paper": _condors(_paths.paper_db_path(), SHADOW_ARM, symbol, since),
        "main": _condors(data / "meic_trades.db", live, symbol, since),
    }
    # From the pair's first session on: before it there is nothing to compare.
    first = min((c["session"] for c in books["pair"]), default=None)
    days = sorted({c["session"] for b in books.values() for c in b if first and c["session"] >= first})
    sessions = []
    for day in days:
        venues = {v: [c for c in b if c["session"] == day] for v, b in books.items()}
        sessions.append({"session": day, "verdict": verdict(venues), **venues})
    both = [s for s in sessions if s["pair"] and s["paper"]]
    keys = sorted(k for k in {*block, *main} - _NOT_COMPARED if not k.startswith("_"))
    differs = {k: {"pair": block.get(k), "live": main.get(k)} for k in keys if block.get(k) != main.get(k)}
    return {
        "ok": True,
        "account_name": login,
        "symbol": symbol,
        "since": since or None,
        "shadow_arm": SHADOW_ARM,
        "shadow_enabled": SHADOW_ARM in paper.all_profile_names(paper.load_profiles()),
        "block_differs": differs,
        "sessions": sessions,
        "totals": {"sessions": len(both), **{v: _total(both, v) for v in books}},
    }
