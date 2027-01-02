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
`unknown` with why. So does a trade whose closing cannot be told from another's: two trades held one
contract and nothing in the order says whose it closed (`traderecord.build` with `own_legs`).

**Plans made afterwards are never totalled with plans made at entry**, and an order a loop has claimed since
is left out and counted.

Advice only: this module knows no broker.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from typing import Any

from cherrypick.core.calendar import is_trading_day, next_trading_day

from cherrypick.manage import chains as _chains
from cherrypick.manage import entryplan as _entryplan
from cherrypick.manage import evaluate as _evaluate
from cherrypick.manage import rules as _rules
from cherrypick.manage.entrydelta import _when
from cherrypick.manage.premium import CASH_ONLY, _f
from cherrypick.manage.wheel import occ

MULTIPLIER = 100
INTRADAY = "not recorded"
UNREAD = "its trade is not in the history that was read"
NOT_READ = "not in the history read"
CARRIED = "carried on in another order's trade"


def _missing(rec: dict[str, Any], read: dict[str, Any]) -> str:
    return f"it was {CARRIED}" if rec["id"] in read["carried"] else UNREAD


def _masked(account: str) -> str:
    return f"****{str(account)[-4:]}"


def _symbol(text: Any) -> str:
    return " ".join(str(text or "").split())


def _same_day(rec: dict[str, Any]) -> bool:
    """A trade saved with a stop only, its last day the day it opened (entryplan._stop_only)."""
    last, opened = rec["plan"]["time_exit"] or {}, rec["order"]["opened"]
    expiries = {(occ(leg["symbol"]) or {}).get("expiration") for leg in rec["order"]["legs"]}
    return last.get("rule") == "expiry" and last["date"] == opened and opened in expiries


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


def _joined(rec: dict[str, Any], orders: list[str], read: dict[str, Any]) -> dict[str, Any] | None:
    """The trade this order joined as it stood when its plan was saved: its orders, their cash and the trade
    records they belong to. None when any of it is not on record, or it is not as many orders as were saved.
    An order added since is no part of it."""
    by_order, account = read["by_order"], rec["order"]["account"]
    if not orders or any(o not in by_order for o in orders):
        return None
    saved = _when(rec["snapshot_at"])
    filled = {o: _when(min(str(r.get("executed_at")) for r in by_order[o])) for o in orders}
    if saved is None or None in filled.values():
        return None
    then = [o for o in orders if filled[o] <= saved]
    if len(then) != rec["trade"]["orders"]:
        return None
    parts = []
    for o in then:
        found = read["records"].get(f"hand:{account}:{o}")
        if found:
            parts.append(found)
        elif not any(str(r.get("action") or "").endswith("to Close") for r in by_order[o]):
            return None  # it opened something, and no record says how that ended
    cash = sum(_f(r.get("value")) or 0.0 for o in then for r in by_order[o])
    return {"orders": set(then), "cash": cash, "parts": parts, "rows": [r for o in then for r in by_order[o]]}


def _pmcc_shorts(
    rec: dict[str, Any],
    joined: dict[str, Any] | None,
    read: dict[str, Any],
    rules: dict[str, Any],
    planned: str,
) -> tuple[list[str], str | None]:
    """(the contracts the last day is about, why it cannot be told): the shorts this order sold, when the
    rules saved with its plan mark the trade a PMCC, whose long is meant to outlive them
    (evaluate._closes_whole). Empty when it is no PMCC, or when the day is not the one the rules give
    those shorts, which makes it the long's. Another short then held and expiring sooner may be
    the one the day was for."""
    name, opened = rec["order"]["underlying"], rec["order"]["opened"]
    others: list[dict[str, Any]] = []
    if joined is not None:
        ids = list(dict.fromkeys(r["order_id"] for r in joined["rows"]))  # as the broker spells them
        gone = [read["contracts_ended"].get(p["id"], {}) for p in joined["parts"]]
        for order in _chains.from_orders(ids, joined["rows"], [])["orders"]:
            if str(order["order_id"]) == rec["order"]["order_id"]:
                continue
            for leg in order["legs"]:
                symbol = _symbol(leg["symbol"])
                over = any(symbol in g and g[symbol] <= opened for g in gone)
                if leg["action"].endswith("to Open") and not over:
                    others.append(leg)
    legs = _entryplan._raw_legs(name, [*rec["order"]["legs"], *others], None)
    own, others = legs[: len(rec["order"]["legs"])], legs[len(rec["order"]["legs"]) :]
    shorts = [leg for leg in own if leg["right"] and leg["quantity"] < 0]
    raw = [
        *[leg for leg in own if leg["right"]],
        *[leg for leg in others if leg["right"] and leg["quantity"] > 0],
    ]
    intent = _rules.trade_intent(rules, name, (rec["trade"] or {}).get("trade_id"), raw)
    if not shorts or not _evaluate._marked_pmcc(raw, intent, rules):
        return [], None
    due = min(leg["expiration"] for leg in shorts)
    if any(leg["right"] and leg["quantity"] < 0 and leg["expiration"] < due for leg in others):
        return [], "its day may be for a nearer short of the same PMCC"
    clocks = (rules["debit"]["time_exit"]["short_leg_dte"], rules["credit"]["time_exit"]["dte"])
    clocks += (rules["directional"]["time_exit"]["dte"],)
    if planned not in {_evaluate._exit_day(date.fromisoformat(due), int(n)) for n in clocks}:
        return [], None
    return [_symbol(leg["symbol"]) for leg in shorts if leg["expiration"] == due], None


def _later_long(rec: dict[str, Any], joined: dict[str, Any] | None) -> bool:
    """Whether a long in what the plan covers outlives a short of it."""
    legs = rec["order"]["legs"] if joined is None else joined["rows"]
    ends: dict[str, set[str]] = {"Buy to Open": set(), "Sell to Open": set()}
    for leg in legs:
        if (option := occ(leg.get("symbol"))) and leg.get("action") in ends:
            ends[leg["action"]].add(option["expiration"])
    return any(x < max(ends["Buy to Open"], default="") for x in ends["Sell to Open"])


def _ended(part: dict[str, Any], read: dict[str, Any]) -> str | None:
    """The day a trade was over for its last day: when its options were gone, for shares an assignment left
    are no part of the plan; shares bought in the order itself are."""
    gone = None if part["entry_shares"] else read["options_ended"].get(part["id"])
    return gone or part["closed"]


def _plan_stop(
    rec: dict[str, Any], joined: dict[str, Any] | None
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
    if joined is None:
        return basis, None, "unknown", "the orders of the trade it joined are not all on record"
    return basis, round(stop["close_value"] + joined["cash"], 2), "", None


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


def _joined_pnl(joined: dict[str, Any], account: dict[str, Any]) -> float | None:
    """The joined trade's P&L at one evaluation, while it is still made of the same orders."""
    for trade in account.get("trades") or []:
        if {str(o) for o in (trade.get("trade_ident") or {}).get("orders") or []} == joined["orders"]:
            return trade.get("pnl_gross")
    return None


def _marks(
    rec: dict[str, Any],
    allowed: float,
    joined: dict[str, Any] | None,
    found: dict[str, Any],
    gone_from: str | None,
    evaluations: dict[str, dict[str, Any]],
    session: str,
) -> dict[str, Any]:
    """The sessions the trade was held past its stop at the day's last mark, and how many could be read.
    `joined` is the trade to price when the order is not judged alone. From `gone_from`, the day any of the
    order's own contracts was or may have been closed, its plan's value is not what is held: unread."""
    key = rec["order"]["account"]
    past, seen, unread = [], 0, 0
    day = date.fromisoformat(rec["order"]["opened"])
    if not is_trading_day(day):
        day = next_trading_day(day)
    while True:
        at = day.isoformat()
        # Its closing day ends without it.
        if at > session or (found["closed"] and at >= found["closed"]):
            break
        # The first evaluations name an account only by its mask.
        account = next(
            (
                a
                for a in evaluations.get(at, {}).get("accounts") or []
                if (a.get("account_key") or a.get("account")) in (key, _masked(key))
            ),
            {},
        )
        if joined is not None:
            pnl = _joined_pnl(joined, account)
        else:
            pnl = None if gone_from and at >= gone_from else _own_pnl(rec, account)
        if pnl is None:
            unread += 1
        else:
            seen += 1
            if pnl < allowed:
                past.append({"session": at, "pnl_gross": pnl})
        day = next_trading_day(day)
    return {"past_sessions": past, "sessions_read": seen, "sessions_unread": unread}


def _stop(
    rec: dict[str, Any],
    found: dict[str, Any] | None,
    joined: dict[str, Any] | None,
    read: dict[str, Any],
    evaluations: dict[str, dict[str, Any]],
    session: str,
    settling: bool,
) -> dict[str, Any]:
    basis, allowed, none, why = _plan_stop(rec, joined)
    alone = basis == "its own plan"
    out = {"basis": basis, "planned_pnl_gross": allowed, "at_close": none, "why": why, "past_by": None}
    out |= {"past_sessions": [], "sessions_read": 0, "sessions_unread": 0, "intraday": INTRADAY}
    if allowed is None:
        return out
    if found is None:
        return {**out, "at_close": "unknown", "why": _missing(rec, read)}
    if settling:
        return {**out, "at_close": "pending settlement"}
    if not _same_day(rec):  # the daily review leaves a same-day trade out, so only its cash can be held
        days = [read["closing_from"].get(found["id"]), read["unclear"].get(found["id"], {}).get("from")]
        closing = min((d for d in days if d), default=None)
        out |= _marks(rec, allowed, None if alone else joined, found, closing, evaluations, session)
    parts = [found] if alone else joined["parts"]
    if unclear := next((read["unclear"][p["id"]]["why"] for p in parts if p["id"] in read["unclear"]), None):
        return {**out, "at_close": "unknown", "why": unclear}
    if any(p["status"] != "closed" for p in parts):
        return {**out, "at_close": "open"}
    over = round(allowed - sum(p["gross"] for p in parts), 2)
    return {**out, "at_close": "past", "past_by": over} if over > 0 else {**out, "at_close": "not reached"}


def _time(
    rec: dict[str, Any],
    found: dict[str, Any] | None,
    joined: dict[str, Any] | None,
    read: dict[str, Any],
    rules: dict[str, Any],
    session: str,
    settling: bool,
) -> dict[str, Any]:
    """The day it was over (`_ended`), or today while it is held, against the last day its plan gives."""
    own = rec["risk"]["risk"] is not None
    levels = (rec["trade"] or {}).get("exit_levels")
    out: dict[str, Any] = {"basis": "its own plan" if own else "the trade it joined"}
    out |= {"planned": None, "days_past": None, "why": None}
    if not own and levels is None:
        why = "it cannot stand alone, and no levels of a trade it joined were saved"
        return {**out, "result": "unknown", "why": why}
    planned = rec["plan"]["time_exit"] if own else levels.get("time_exit")
    if not planned:
        return {**out, "result": "no date"}
    out["planned"] = planned["date"]
    if rec["plan"]["wheel_put"]:
        return {
            **out,
            "result": "review only",
            "why": "a put on a name you wheel is reviewed that day, not closed",
        }
    if found is None:
        return {**out, "result": "unknown", "why": _missing(rec, read)}
    if not own and joined is None:
        why = "the orders of the trade it joined are not all on record"
        return {**out, "result": "unknown", "why": why}
    symbols, why = _pmcc_shorts(rec, None if own else joined, read, rules, planned["date"])
    if why:
        return {**out, "result": "unknown", "why": why}
    if symbols:
        out["basis"] = "its short, in a trade marked a PMCC"
    parts = [found] if own else [p for p in joined["parts"] if p["entry_legs"]]
    if unclear := next((read["unclear"][p["id"]]["why"] for p in parts if p["id"] in read["unclear"]), None):
        return {**out, "result": "unknown", "why": unclear}
    if settling:
        return {**out, "result": "pending settlement"}
    if symbols:
        ended = [read["contracts_ended"].get(rec["id"], {}).get(symbol) for symbol in symbols]
    else:
        ended = [_ended(p, read) for p in parts]
    over = all(ended)
    days = (date.fromisoformat(max(ended) if over else session) - date.fromisoformat(planned["date"])).days
    if days > 0 and planned.get("rule") == "earnings_trade" and _later_long(rec, None if own else joined):
        why = "the rules close a winner after its report and keep a loser's long: which it was is not saved"
        return {**out, "result": "unknown", "why": why}
    if days > 0:
        return {**out, "result": "past" if over else "overdue", "days_past": days}
    return {**out, "result": "on time" if over else "not due"}


def _size(rec: dict[str, Any]) -> dict[str, Any]:
    share, cap = rec["risk"]["share"], rec["risk"]["cap"]
    if share is None:
        why = "no risk figure" if rec["risk"]["risk"] is None else "no account value at entry"
        return {"result": "unknown", "share": None, "cap": cap, "why": why}
    return {"result": "within" if share <= cap else "over", "share": share, "cap": cap, "why": None}


def _rolls(found: dict[str, Any] | None, rolls: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """Each order that closed lots of this trade and opened new ones, and how the closed lots ended; None
    when the trade is not in the history."""
    if found is None:
        return None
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
        if r["trade"] == found["id"]
    ]


def _money(found: dict[str, Any] | None, read: dict[str, Any], settling: bool) -> dict[str, Any] | None:
    """A closed trade's broker cash: gross less fees less settlement is net. None while it is open, its
    settlement has not booked, or some of it may be another trade's."""
    if not found or found["status"] != "closed" or settling or found["id"] in read["unclear"]:
        return None
    return {k: found[k] for k in ("gross", "fees", "settlement", "net")}


def _totals(rows: list[dict[str, Any]], across: int) -> dict[str, Any]:
    """`across` is the trades whose money is held by one of another timing, or by one with no plan."""
    shut = sum(r["status"] == "closed" for r in rows)
    closed = [r["money"] for r in rows if r["money"]]
    missing = sum(r["status"] == NOT_READ for r in rows)
    # A joined trade's loss can be in two orders' lines, so only orders judged on their own plans are summed
    # and the others are counted.
    past = [
        r["stop"] for r in rows if r["stop"]["at_close"] == "past" and r["stop"]["basis"] == "its own plan"
    ]
    unread = sum(m["net"] is None for m in closed)

    def total(name: str) -> float | None:
        # A sum missing a trade would read as the whole, and one missing its fees would not add up to its
        # net, so none is given.
        if shut > len(closed) or missing or across:
            return None
        return None if unread and name != "gross" else round(sum(m[name] for m in closed), 2)

    return {
        "orders": len(rows),
        "closed": shut,
        "not_in_history": missing,
        "carried_across": across,
        "money_unread": shut - len(closed),
        "fixed_max_loss": dict(Counter(r["fixed_max_loss"]["result"] for r in rows)),
        "size": dict(Counter(r["size"]["result"] for r in rows)),
        "stop": dict(Counter(r["stop"]["at_close"] for r in rows)),
        "past_on_joined_trade": sum(r["stop"]["at_close"] == "past" for r in rows) - len(past),
        "past_stop_by": round(sum(s["past_by"] for s in past), 2),
        "held_past_stop_at_a_last_mark": sum(bool(r["stop"]["past_sessions"]) for r in rows),
        "time": dict(Counter(r["time"]["result"] for r in rows)),
        "rolled_a_loser": sum(any(x["result"] == "rolled a loser" for x in r["rolls"] or []) for r in rows),
        "rolls_unread": sum(r["rolls"] is None for r in rows),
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
    """Every saved plan against the history of `snapshot`. `built` is `traderecord.from_snapshot` of it with
    `own_legs` and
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
            # An assignment joined these to another order's trade, whose money holds theirs.
            "carried": {m: r["id"] for r in block["records"] for m in r["merged"]},
            **{k: block[k] for k in ("rolls", "unclear", "closing_from", "options_ended", "contracts_ended")},
        }
    nothing: dict[str, Any] = {"rows": [], "by_order": {}, "records": {}, "carried": {}, "rolls": []}
    nothing |= {"unclear": {}, "closing_from": {}, "options_ended": {}, "contracts_ended": {}}
    ids = trade_ids.get("ids") or {}
    out: list[dict[str, Any]] = []
    timings: dict[str, str] = {}
    carried: dict[str, str] = {}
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
        # A carried order closed when the trade that holds its cash did.
        ended = found or read["records"].get(read["carried"].get(rec["id"]))
        if year and ended and ended["closed"] and not ended["closed"].startswith(year):
            left_out["other_year"] += 1
            continue
        timings[rec["id"]] = rec["timing"]
        if rec["id"] in read["carried"]:
            carried[rec["id"]] = read["carried"][rec["id"]]
        joined_ids = [
            str(o) for o in (ids.get((rec["trade"] or {}).get("trade_id")) or {}).get("orders") or []
        ]
        joined = _joined(rec, joined_ids, read)
        rules = store["rules"][rec["rules"]]["rules"]
        settling = bool(found and _same_day(rec) and _settling(rec, found, read["rows"], session))
        out.append(
            {
                "account": _masked(order["account"]),
                "underlying": order["underlying"],
                "shape": rec["plan"]["shape"],
                "order_id": order["order_id"],
                "trade_id": (rec["trade"] or {}).get("trade_id"),
                "opened": order["opened"],
                "closed": found["closed"] if found else None,
                "status": found["status"] if found else CARRIED if rec["id"] in read["carried"] else NOT_READ,
                "timing": rec["timing"],
                "fixed_max_loss": {
                    "result": "met" if rec["risk"]["risk"] is not None else "not met",
                    "risk": rec["risk"]["risk"],
                    "why": rec["risk"]["risk_reason"],
                },
                "size": _size(rec),
                "stop": _stop(rec, found, joined, read, evaluations, session, settling),
                "time": _time(rec, found, joined, read, rules, session, settling),
                "rolls": _rolls(found, read["rolls"]),
                "money": _money(found, read, settling),
            }
        )
    across = Counter(
        t
        for rid, into in carried.items()
        if timings[rid] != timings.get(into)
        for t in (timings[rid], timings.get(into))
        if t
    )
    out.sort(key=lambda r: (r["opened"], r["underlying"], r["order_id"]))
    return {
        "session": session,
        "errors": errors,
        "left_out": dict(left_out),
        "totals": {
            t: _totals([r for r in out if r["timing"] == t], across[t])
            for t in sorted({r["timing"] for r in out})
        },
        "orders": out,
    }


def first_session(store: dict[str, Any]) -> str | None:
    """The oldest opening on record: no evaluation before it says anything about a saved plan."""
    return min((r["order"]["opened"] for r in store["records"].values()), default=None)
