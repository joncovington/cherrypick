"""The saved exit plan of each hand order held against what was done (`audit` verb).

Pure: it reads the entry-plan store, one stored snapshot's history, the trade IDs and the stored evaluations,
all handed to it, and writes nothing.

**An order is judged by its own plan when its legs stand alone** (`risk_at_entry` gives a figure), even where
the evaluation joined it to another: two diagonals on one short contract each keep their own stop. Only an
order that cannot stand alone (a call sold against shares or a long already held) is judged by the levels of
the trade it joined, saved beside it. `basis` says which.

**Each check is its own.** `at_close` compares the broker's gross cash with the planned loss, to the cent and
with no tolerance. `past_sessions` is the sessions whose stored evaluation (its last mark) had the trade past
its stop while it was still held. What happened inside a day is not recorded, and every stop line says so: a
trade closed inside its stop may have been past it at noon.

**What is not known is never a pass.** A level, an account size or a history that could not be read gives
`unknown` with why.

**Plans made afterwards are never totalled with plans made at entry**, and an order a loop has claimed since
is left out and counted.

Advice only: this module knows no broker.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from typing import Any

from cherrypick.core.calendar import is_trading_day

from cherrypick.manage import entryplan as _entryplan
from cherrypick.manage import evaluate as _evaluate
from cherrypick.manage.premium import CASH_ONLY, _f

MULTIPLIER = 100
INTRADAY = "not recorded"


def _masked(account: str) -> str:
    return f"****{str(account)[-4:]}"


def _symbol(text: Any) -> str:
    return " ".join(str(text or "").split())


def _same_day(rec: dict[str, Any]) -> bool:
    """A trade saved with a stop only, its last day the day it opened (entryplan._stop_only)."""
    last = rec["plan"]["time_exit"] or {}
    return last.get("rule") == "expiry" and last["date"] == rec["order"]["opened"]


def _settling(rec: dict[str, Any], found: dict[str, Any], rows: list[dict[str, Any]], session: str) -> bool:
    """Whether a same-day index trade has expired and its settlement is not all in the history."""
    if found["status"] == "open":
        return session >= rec["order"]["opened"]
    symbols = {_symbol(leg["symbol"]) for leg in rec["order"]["legs"]}
    kinds: dict[str, set[str]] = {}
    for r in rows:
        if _symbol(r.get("symbol")) in symbols:
            kinds.setdefault(_symbol(r["symbol"]), set()).add(str(r.get("transaction_sub_type")))
    return any(k & {"Assignment", "Exercise"} and not k & CASH_ONLY for k in kinds.values())


def _joined_cash(rec: dict[str, Any], orders: list[str], by_order: dict[str, list[dict[str, Any]]]) -> float:
    """The cash of the trade this order joined, as it stood when the plan was saved."""
    return sum(
        _f(r.get("value")) or 0.0
        for oid in orders
        for r in by_order.get(oid, [])
        if str(r.get("executed_at")) <= rec["filled_at"]
    )


def _plan_stop(
    rec: dict[str, Any], orders: list[str], by_order: dict[str, list[dict[str, Any]]]
) -> tuple[str, float | None, str, str | None]:
    """(basis, the P&L the stop allows, `no stop` or `unknown` when there is none, why)."""
    if rec["risk"]["risk"] is not None:
        stop = rec["plan"]["stop"]
        if stop:
            return "its own plan", stop["pnl_gross"], "", None
        why = rec["plan"]["missing"].get("stop") or "the plan has no stop"
        return "its own plan", None, "unknown" if why.startswith("needs a quote") else "no stop", why
    basis = "the trade it joined"
    if not rec["trade"] or rec["trade"]["exit_levels"] is None:
        return basis, None, "unknown", "it cannot stand alone, and no levels of a trade it joined were saved"
    stop = rec["trade"]["exit_levels"].get("stop")
    if not stop:
        return basis, None, "no stop", "no rule set a stop for the trade it joined"
    if not orders:
        return basis, None, "unknown", "the orders of the trade it joined are not on record"
    return basis, round(stop["close_value"] + _joined_cash(rec, orders, by_order), 2), "", None


def _own_pnl(rec: dict[str, Any], account: dict[str, Any]) -> float | None:
    """The order's legs at one evaluation's marks, on its own cash; None when they are not all still held
    and priced."""
    held: dict[str, list[dict[str, Any]]] = {}
    for trade in account.get("trades") or []:
        for leg in trade["legs"]:
            held.setdefault(_evaluate._leg_symbol(leg), []).append(leg)
    total = rec["order"]["cash"]
    for leg in rec["order"]["legs"]:
        sign = -1 if leg["action"].startswith("Sell") else 1
        found = [x for x in held.get(_symbol(leg["symbol"]), []) if x["quantity"] * sign > 0]
        if sum(abs(x["quantity"]) for x in found) < leg["quantity"] or any(
            not x.get("priced") or x.get("mid") is None for x in found
        ):
            return None
        per = MULTIPLIER if found[0]["right"] else 1
        total += sign * leg["quantity"] * found[0]["mid"] * per
    return round(total, 2)


def _joined_pnl(rec: dict[str, Any], account: dict[str, Any]) -> float | None:
    wanted = rec["trade"]["trade_id"]
    for trade in account.get("trades") or []:
        if wanted == trade["trade_id"] or wanted in (trade.get("merged_ids") or []):
            return trade.get("pnl_gross")
    return None


def _marks(
    rec: dict[str, Any],
    allowed: float,
    basis: str,
    until: str,
    evaluations: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """The sessions the trade was held past its stop at the day's last mark, and how many could be read."""
    key = rec["order"]["account"]
    read = _own_pnl if basis == "its own plan" else _joined_pnl
    past, seen, unread = [], 0, 0
    for session, found in sorted(evaluations.items()):
        # A weekend's or holiday's evaluation repeats the last session's marks.
        if not rec["order"]["opened"] <= session <= until or not is_trading_day(date.fromisoformat(session)):
            continue
        # The first evaluations name an account only by its mask.
        account = next(
            (
                a
                for a in found.get("accounts") or []
                if (a.get("account_key") or a.get("account")) in (key, _masked(key))
            ),
            {},
        )
        pnl = read(rec, account)
        if pnl is None:
            unread += 1
            continue
        seen += 1
        if pnl < allowed:
            past.append({"session": session, "pnl_gross": pnl})
    return {"past_sessions": past, "sessions_read": seen, "sessions_unread": unread}


def _stop(
    rec: dict[str, Any],
    found: dict[str, Any] | None,
    joined: list[dict[str, Any]],
    orders: list[str],
    by_order: dict[str, list[dict[str, Any]]],
    rows: list[dict[str, Any]],
    evaluations: dict[str, dict[str, Any]],
    session: str,
) -> dict[str, Any]:
    basis, allowed, none, why = _plan_stop(rec, orders, by_order)
    out = {"basis": basis, "planned_pnl_gross": allowed, "at_close": none, "why": why, "past_by": None}
    out |= {"past_sessions": [], "sessions_read": 0, "sessions_unread": 0, "intraday": INTRADAY}
    if allowed is None:
        return out
    if found is None:
        return {**out, "at_close": "unknown", "why": "its trade is not in the history that was read"}
    if _same_day(rec):
        # The daily review leaves these legs out, so only the cash can be held against the plan.
        if _settling(rec, found, rows, session):
            return {**out, "at_close": "pending settlement"}
    else:
        out |= _marks(rec, allowed, basis, found["closed"] or session, evaluations)
    parts = [found] if basis == "its own plan" else joined
    if not parts or any(x["status"] != "closed" for x in parts):
        return {**out, "at_close": "open"}
    over = round(allowed - sum(x["gross"] for x in parts), 2)
    return {**out, "at_close": "past", "past_by": over} if over > 0 else {**out, "at_close": "not reached"}


def _time(rec: dict[str, Any], found: dict[str, Any] | None, session: str) -> dict[str, Any]:
    """The day it closed, or today while it is open, against the last day its plan gives."""
    levels = (rec["trade"] or {}).get("exit_levels") or {}
    own = rec["risk"]["risk"] is not None or not levels.get("time_exit")
    planned = (rec["plan"] if own else levels)["time_exit"]
    out = {
        "basis": "its own plan" if own else "the trade it joined",
        "planned": planned["date"] if planned else None,
        "days_past": None,
    }
    if not planned:
        return {**out, "result": "no date"}
    if found is None:
        return {**out, "result": "unknown"}
    days = (date.fromisoformat(found["closed"] or session) - date.fromisoformat(planned["date"])).days
    late = "past" if found["status"] == "closed" else "overdue"
    if days > 0:
        return {**out, "result": late, "days_past": days}
    return {**out, "result": "on time" if found["status"] == "closed" else "not due"}


def _size(rec: dict[str, Any]) -> dict[str, Any]:
    share, cap = rec["risk"]["share"], rec["risk"]["cap"]
    if share is None:
        why = "no risk figure" if rec["risk"]["risk"] is None else "no account value at entry"
        return {"result": "unknown", "share": None, "cap": cap, "why": why}
    return {"result": "within" if share <= cap else "over", "share": share, "cap": cap, "why": None}


def _rolls(found: dict[str, Any] | None, rolls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each order that closed lots of this trade and opened new ones, and how the closed lots ended."""
    return [
        {
            "order_id": r["order_id"],
            "day": r["day"],
            "closed_pnl_gross": r["closed_pnl_gross"],
            "result": "unknown"
            if r["closed_pnl_gross"] is None
            else "rolled a loser"
            if r["closed_pnl_gross"] < 0
            else "not a loser",
        }
        for r in rolls
        if found and r["trade"] == found["id"]
    ]


def _money(found: dict[str, Any] | None) -> dict[str, Any] | None:
    """A closed trade's broker cash: gross less fees less settlement is net. None while it is open."""
    if not found or found["status"] != "closed":
        return None
    return {k: found[k] for k in ("gross", "fees", "settlement", "net")}


def _totals(rows: list[dict[str, Any]]) -> dict[str, Any]:
    closed = [r["money"] for r in rows if r["money"]]
    past = [r["stop"] for r in rows if r["stop"]["at_close"] == "past"]
    unread = sum(m["net"] is None for m in closed)

    def total(name: str) -> float | None:
        # A sum missing a trade's fees would not add up to its net, so none is given.
        return None if unread and name != "gross" else round(sum(m[name] for m in closed), 2)

    return {
        "orders": len(rows),
        "closed": len(closed),
        "fixed_max_loss": dict(Counter(r["fixed_max_loss"]["result"] for r in rows)),
        "size": dict(Counter(r["size"]["result"] for r in rows)),
        "stop": dict(Counter(r["stop"]["at_close"] for r in rows)),
        "past_stop_by": round(sum(s["past_by"] for s in past), 2),
        "held_past_stop_at_a_last_mark": sum(bool(r["stop"]["past_sessions"]) for r in rows),
        "time": dict(Counter(r["time"]["result"] for r in rows)),
        "rolled_a_loser": sum(any(x["result"] == "rolled a loser" for x in r["rolls"]) for r in rows),
        **{k: total(k) for k in ("gross", "fees", "settlement", "net")},
        "fees_unread": unread,
    }


def audit(
    store: dict[str, Any],
    snapshot: dict[str, Any],
    built: dict[str, Any],
    trade_ids: dict[str, Any],
    evaluations: dict[str, dict[str, Any]],
    *,
    year: str | None = None,
) -> dict[str, Any]:
    """Every saved plan against the history of `snapshot`. `built` is `traderecord.from_snapshot` of it and
    `evaluations` the stored ones by session. `year` keeps the trades closed in it and those still open."""
    session = str(snapshot["session"])
    errors: dict[str, str] = {}
    accounts: dict[str, dict[str, Any]] = {}
    for key, block in built["accounts"].items():
        error = block.get("error") or "; ".join(block.get("ledger_errors") or [])
        if not built["ledger_copy"]:
            error = "the snapshot has no copy of the loops' ledgers"
        if error:
            errors[_masked(key)] = error
            continue
        rows = _entryplan._history(snapshot, key).get("account_transactions") or []
        accounts[key] = {
            "rows": rows,
            "by_order": _entryplan._order_rows(rows),
            "records": {r["id"]: r for r in block["records"]},
            "rolls": block["rolls"],
        }
    nothing: dict[str, Any] = {"rows": [], "by_order": {}, "records": {}, "rolls": []}
    ids = trade_ids.get("ids") or {}
    out: list[dict[str, Any]] = []
    left_out = Counter({"claimed": 0, "after_snapshot": 0, "other_year": 0})
    for rec in store["records"].values():
        order = rec["order"]
        if rec["claimed"]:
            left_out["claimed"] += 1
            continue
        if order["opened"] > session:
            left_out["after_snapshot"] += 1
            continue
        read = accounts.get(order["account"], nothing)
        found = read["records"].get(rec["id"])
        if year and found and found["closed"] and not found["closed"].startswith(year):
            left_out["other_year"] += 1
            continue
        joined_ids = [
            str(o) for o in (ids.get((rec["trade"] or {}).get("trade_id")) or {}).get("orders") or []
        ]
        joined = [
            r for o in joined_ids if (r := read["records"].get(f"hand:{order['account']}:{o}")) is not None
        ]
        out.append(
            {
                "account": _masked(order["account"]),
                "underlying": order["underlying"],
                "shape": rec["plan"]["shape"],
                "order_id": order["order_id"],
                "trade_id": (rec["trade"] or {}).get("trade_id"),
                "opened": order["opened"],
                "closed": found["closed"] if found else None,
                "status": found["status"] if found else "not in the history read",
                "timing": rec["timing"],
                "fixed_max_loss": {
                    "result": "met" if rec["risk"]["risk"] is not None else "not met",
                    "risk": rec["risk"]["risk"],
                    "why": rec["risk"]["risk_reason"],
                },
                "size": _size(rec),
                "stop": _stop(
                    rec, found, joined, joined_ids, read["by_order"], read["rows"], evaluations, session
                ),
                "time": _time(rec, found, session),
                "rolls": _rolls(found, read["rolls"]),
                "money": _money(found),
            }
        )
    out.sort(key=lambda r: (r["opened"], r["underlying"], r["order_id"]))
    return {
        "session": session,
        "errors": errors,
        "left_out": dict(left_out),
        "totals": {
            t: _totals([r for r in out if r["timing"] == t]) for t in sorted({r["timing"] for r in out})
        },
        "orders": out,
    }


def first_session(store: dict[str, Any]) -> str | None:
    """The oldest opening on record: no evaluation before it says anything about a saved plan."""
    return min((r["order"]["opened"] for r in store["records"].values()), default=None)
