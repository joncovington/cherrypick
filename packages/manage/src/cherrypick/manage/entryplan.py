"""The exit plan of every order placed by hand, recorded once when it is first seen, so the plan can be
audited against what was done.

**One record per opening order**, keyed by its trade-record id (`traderecord.py`: `hand:<account>:<order>`).
An order that closes anything (a roll, a partial close) gets none: the opening order's plan stands. A fill
a loop's ledger holds is never the hand's; one the ledger claims only later is marked `claimed`, its plan
left as it was.

**There is no second calculation here.** An order that is the whole of an evaluated trade takes that
trade's own levels. One that joined a trade (an add, a short sold against a held long) is put through
`evaluate.evaluate_trade` by itself, as a chain of that one order, and the joined trade's levels are kept
beside it: two diagonals sharing a short contract have a plan each.

**A same-day trade on an `exclude.zero_dte_underlyings` name gets a stop and no other exit.** The daily
review judges none of its legs, so there are no levels to copy: its stop is the one that review would give
the same legs at the same cash a day before they expire, read as a plain credit or debit even near even
money (the owner's rule names no other stop), and its last day is the day they expire.

**Every record says when it was made.** `timing` is `at_entry` when the snapshot was finished within
`entry_plan.max_gap_seconds` of the order's last fill, the same session; otherwise `late`, with why. A
trade already open when the record began gets one only from `backfill`, run by hand: `timing: "backfill"`,
priced from its fills alone. A plan made afterwards can never read as one made at entry, and only one saved
by an evaluation prices an exit ticket (`carried`).

**An order no longer held, or with a leg unquoted, is priced from its fills alone**: a line its cash, its
dates and its payoff at a single expiry settle is given; one that needs a quote or the model is null with
its reason in `missing`.

**Nothing is rewritten.** A later reading of the order that differs is named in `differs`. The effective
ruleset is stored once per distinct hash and each record names its own. A damaged store is left alone.

Advice only: this module knows no broker, and `record` touches the one store file.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from cherrypick.core.jsonio import write_json_atomic

from cherrypick.manage import chains as _chains
from cherrypick.manage import evaluate as _evaluate
from cherrypick.manage import exitplan as _exitplan
from cherrypick.manage import pmcc as _pmcc
from cherrypick.manage import rules as _rules
from cherrypick.manage import shapes as _shapes
from cherrypick.manage import traderecord as _traderecord
from cherrypick.manage import wheel as _wheel
from cherrypick.manage.entrydelta import _when
from cherrypick.manage.premium import _et_day

MULTIPLIER = 100
LINES = ("take_profit", "stop", "price_stop", "time_exit")
# A broker order in one of these can fill no further.
DONE = {"filled", "cancelled", "rejected", "expired", "removed", "partially removed"}


def _history(snapshot: dict[str, Any], account: str) -> dict[str, Any]:
    """The block holding one account's history and the day's orders."""
    if account == snapshot.get("history_account"):
        return snapshot
    return (snapshot.get("accounts_history") or {}).get(account) or {}


def _order_rows(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        if r.get("transaction_type") == "Trade" and r.get("order_id") is not None:
            out.setdefault(str(r["order_id"]), []).append(r)
    return out


def _timing(rows: list[dict[str, Any]], snapshot: dict[str, Any], max_gap: float) -> dict[str, Any]:
    """When the order last filled, when the plan's quotes were taken, and whether that is at entry."""
    last = max(rows, key=lambda r: str(r.get("executed_at")))["executed_at"]
    filled, taken = _when(last), _when(snapshot.get("generated_at"))
    gap = (taken - filled).total_seconds() if filled and taken else None
    why = None
    if gap is None:
        why = "the fill or the snapshot has no readable time"
    elif str(_et_day(last)) != str(snapshot.get("session")):
        why = "filled on an earlier session"
    elif gap < 0:
        why = "the fill is stamped after the snapshot"
    elif gap > max_gap:
        why = f"the snapshot came more than {max_gap:g} seconds after the fill"
    return {
        "filled_at": last,
        "snapshot_at": snapshot.get("generated_at"),
        "gap_seconds": None if gap is None else round(gap, 1),
        "timing": "late" if why else "at_entry",
        "late_reason": why,
    }


def _raw_legs(
    underlying: str, legs: list[dict[str, Any]], held: dict[str, dict[str, Any]] | None
) -> list[dict[str, Any]]:
    """The order's legs as a broker snapshot spells them, at the fill's price; marked at the held leg's
    quote, or at the fill when `held` is None."""
    out = []
    for leg in legs:
        quantity = -leg["quantity"] if leg["action"].startswith("Sell") else leg["quantity"]
        occ = _wheel.occ(leg["symbol"])
        per = MULTIPLIER if occ else 1
        quoted = held[leg["symbol"]] if held is not None else {}
        mid = float(quoted["mid"]) if quoted else leg["price"]
        out.append(
            {
                **quoted,
                "symbol": leg["symbol"],
                "underlying": underlying,
                "instrument_type": "Equity Option" if occ else "Equity",
                "right": occ["right"] if occ else None,
                "strike": occ["strike"] if occ else None,
                "expiration": occ["expiration"] if occ else None,
                "quantity": quantity,
                "open_price": leg["price"],
                "mid": mid,
                "priced": True,
                "value": quantity * mid * per,
                "open_pl": quantity * (mid - leg["price"]) * per,
            }
        )
    return out


def _unquoted_gaps(trade: dict[str, Any], expiries: list[str], rules: dict[str, Any]) -> dict[str, str]:
    """The lines that fills alone cannot settle. At one expiry the payoff is arithmetic, so none is."""
    if len(expiries) < 2:
        return {}
    why = "needs a quote: the legs expire on different days"
    gaps = {"price_stop": why}
    if _shapes.risk_judged(trade["shape"]):
        return {**gaps, "take_profit": why, "stop": why}
    if trade["kind"] == "credit":
        return {**gaps, "stop": why}
    if trade["shape"] in rules["debit"]["take_profit"]["max_gain_cap"]["shapes"]:
        gaps["take_profit"] = why
    return gaps


def _plan(
    trade: dict[str, Any], opened: date, cash: float, rules: dict[str, Any], gaps: dict[str, str]
) -> dict[str, Any]:
    """The lines read off a judged trade: each with its whole-position value, its gross P&L on the
    order's own cash, its rule and its evidence; `missing` says why one is null."""
    found = _exitplan.lines(trade, opened, rules)
    price_stop = trade["exit_levels"].get("price_stop")
    if price_stop:
        price_stop = {
            **price_stop,
            "rule": "debit.price_stop",
            "evidence": rules["debit"]["price_stop"]["evidence"],
        }
    found["price_stop"] = price_stop
    missing = {}
    for name in LINES:
        if name in gaps:
            found[name] = None
        if found[name] is None:
            missing[name] = gaps.get(name) or f"no rule sets one for this {trade['shape'] or 'position'}"
        elif "close_value" in found[name]:
            found[name]["pnl_gross"] = round(found[name]["close_value"] + cash, 2)
    return {
        "kind": trade["kind"],
        "shape": trade["shape"],
        "intent": trade["intent"],
        "wheel_put": trade["wheel_put"],
        **{name: found[name] for name in LINES},
        "missing": missing,
    }


def _same_day_index(name: str, opened: date, expiries: list[str], rules: dict[str, Any]) -> bool:
    """A trade with a leg expiring the day it opened, on a name whose same-day legs the review leaves out."""
    names = {s.upper() for s in rules["exclude"]["zero_dte_underlyings"]}
    return name.upper() in names and opened.isoformat() in expiries


def _stop_only(plan: dict[str, Any], opened: date, rules: dict[str, Any]) -> dict[str, Any]:
    """A same-day trade's plan: its stop, and the day its legs expire as its last."""
    why = "a same-day trade has a stop only: it is closed there or settles that day"
    return {
        **plan,
        "take_profit": None,
        "price_stop": None,
        "time_exit": {
            "date": opened.isoformat(),
            "days": 0,
            "rule": "expiry",
            "count": 0,
            "falls_on": None,
            "evidence": rules["expiry"]["evidence"],
        },
        "missing": {
            "take_profit": why,
            "price_stop": why,
            **{k: v for k, v in plan["missing"].items() if k == "stop"},
        },
    }


def _build(
    rec: dict[str, Any],
    rows: list[dict[str, Any]],
    snapshot: dict[str, Any],
    account: dict[str, Any] | None,
    judged: dict[str, Any] | None,
    rules: dict[str, Any],
    rules_hash: str,
    *,
    backfill: str | None = None,
) -> dict[str, Any]:
    """One order's record. `account` is its positions in the snapshot, `judged` its evaluation. A
    `backfill`, the day one is run, takes no quote and no net liq: today's say nothing of its entry."""
    name, oid = rec["underlying"], str(rows[0]["order_id"])
    chain = _chains.from_orders([rows[0]["order_id"]], rows, [])
    (order,) = chain["orders"]
    opened = date.fromisoformat(rec["opened"])
    timing = _timing(rows, snapshot, float(rules["entry_plan"]["max_gap_seconds"]))
    if backfill:
        timing |= {
            "timing": "backfill",
            "late_reason": "made from its fills after the trade was open",
            "made_on": backfill,
        }
    metrics = (snapshot.get("metrics") or {}).get(name) or {}

    held = {
        _evaluate._leg_symbol(leg): leg
        for u in (account or {}).get("underlyings") or []
        for leg in u.get("legs") or []
        if leg.get("priced") and leg.get("mid") is not None
    }
    quoted = not backfill and rec["status"] == "open" and all(leg["symbol"] in held for leg in order["legs"])
    raw = _raw_legs(name, order["legs"], held if quoted else None)
    options = [leg for leg in raw if leg["right"]]

    joined = next(
        (
            t
            for t in (judged or {}).get("trades") or []
            if oid in [str(o) for o in (t.get("trade_ident") or {}).get("orders") or []]
        ),
        None,
    )
    whole = bool(
        joined
        and joined["basis"] == "order_chain"
        and [str(o) for o in joined["trade_ident"]["orders"]] == [oid]
        and {_evaluate._leg_symbol(leg): leg["quantity"] for leg in joined["legs"]}
        == {leg["symbol"]: leg["quantity"] for leg in raw}
    )
    spot = metrics.get("last")
    if not options:
        plan = {
            "kind": rec["kind"],
            "shape": rec["shape"],
            "intent": None,
            "wheel_put": False,
            **dict.fromkeys(LINES),
            "missing": dict.fromkeys(LINES, "no rule sets one for shares"),
        }
    elif whole and quoted:
        plan = _plan(joined, opened, order["net"], rules, {})
    else:
        expiries = sorted({leg["expiration"] for leg in options})
        same_day = _same_day_index(name, opened, expiries, rules)
        # Legs expiring today have no level in the review; a day earlier they have their stop.
        judged_on = opened - timedelta(days=1) if same_day else opened
        judged_by = (
            {**rules, "directional": {**rules["directional"], "enabled": False}} if same_day else rules
        )
        if quoted and (spot is not None or len(expiries) > 1):
            at = metrics
        elif len(expiries) == 1:
            # Only centres the payoff's price grid: at a single expiry no price or volatility enters it.
            at = {"last": sum(leg["strike"] for leg in options) / len(options)}
        else:
            at = {}
        if backfill:  # a report's date is no quote, and an earnings trade is out the day after it
            at |= {k: metrics.get(k) for k in ("earnings_date", "earnings_time")}
        trade = _evaluate.evaluate_trade(
            name,
            raw,
            at,
            judged_on,
            None,
            judged_by,
            chain,
            seen=snapshot.get("earnings_trades_seen") if backfill else None,
            broker_greeks=snapshot.get("broker_greeks") if quoted else None,
            trade_id=(joined or {}).get("trade_id"),
            div_yield=_pmcc._yield(
                (snapshot.get("underlying_history") or {}).get(name), opened.isoformat(), spot
            )
            if quoted
            else None,
        )
        gaps = {} if quoted else _unquoted_gaps(trade, expiries, rules)
        plan = _plan(trade, judged_on, order["net"], rules, gaps)
        if same_day:
            plan = _stop_only(plan, opened, rules)

    # The account's size is known at entry only from a snapshot of the same session.
    this_session = not backfill and rec["opened"] == str(snapshot.get("session"))
    net_liq = (judged or {}).get("net_liq") if this_session else None
    cands = rules["portfolio"]["candidates"]
    fees = [_traderecord._fee(r) for r in rows]
    return {
        "id": rec["id"],
        "session": snapshot.get("session"),
        **timing,
        "order": {
            "order_id": oid,
            "account": rec["account"],
            "underlying": name,
            "opened": rec["opened"],
            "legs": order["legs"],
            "cash": round(order["net"], 2),
            "fees": None if None in fees else round(sum(fees), 2),
        },
        "plan": {"priced_from": "quotes" if quoted else "fills", **plan},
        "risk": {
            "risk": rec["risk"],
            "risk_reason": rec["risk_reason"],
            "net_liq": net_liq,
            "net_liq_at": snapshot.get("generated_at") if net_liq else None,
            "share": round(rec["risk"] / net_liq, 6) if rec["risk"] is not None and net_liq else None,
            "cap": _rules.per_trade_risk_pct(cands, plan["shape"]),
            "cap_key": _rules.per_trade_risk_key(cands, plan["shape"]),
        },
        "quotes": {
            "spot": spot,
            "legs": [
                {
                    "symbol": leg["symbol"],
                    **{k: leg.get(k) for k in ("bid", "ask", "mid", "mark_source", "mark_age_seconds")},
                }
                for leg in raw
            ],
        }
        if quoted
        else None,
        "trade": {
            "trade_id": joined["trade_id"],
            "grouped_by": joined.get("grouped_by"),
            "orders": len(joined["trade_ident"]["orders"]),
            "whole": whole,
            "exit_levels": None if backfill else copy.deepcopy(joined["exit_levels"]),
        }
        if joined
        else None,
        "ruleset": rules["ruleset"],
        "rules": rules_hash,
        "claimed": None,
    }


def carried(path: Path) -> dict[str, Any]:
    """{record id: its legs and exit lines} of every plan an evaluation saved that is still the hand's, for
    the snapshot to carry, so a re-run of it reads the plans of its own day. A backfilled one has no claim
    over the evaluation's own levels. An unreadable store carries none."""
    try:
        store = json.loads(path.read_text(encoding="utf-8"))
        return {
            rid: {
                "legs": {
                    " ".join(leg["symbol"].split()): -leg["quantity"]
                    if leg["action"].startswith("Sell")
                    else leg["quantity"]
                    for leg in rec["order"]["legs"]
                },
                **{name: rec["plan"][name] for name in ("take_profit", "stop", "time_exit", "missing")},
                "wheel_put": rec["plan"]["wheel_put"],
                "timing": rec["timing"],
            }
            for rid, rec in store["records"].items()
            if rec["claimed"] is None and rec["timing"] != "backfill"
        }
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _empty() -> dict[str, Any]:
    return {"added": [], "late": 0, "claimed": 0, "waiting": 0, "errors": {}}


def _load(path: Path) -> dict[str, Any] | None:
    """The store, empty when there is none yet, or None when it cannot be read. `since` is the first session
    whose orders are recorded as they are seen: null until an evaluation has set it."""
    if not path.exists():
        return {"since": None, "rules": {}, "records": {}, "differs": []}
    try:
        read = json.loads(path.read_text(encoding="utf-8"))
        since = read["since"]
        if since is not None:
            date.fromisoformat(since)
        parts = {"rules": dict, "records": dict, "differs": list}
        return {**read, "since": since, **{k: kind(read[k]) for k, kind in parts.items()}}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _openings(
    snapshot: dict[str, Any], out: dict[str, Any]
) -> tuple[set[str], list[tuple[str, dict[str, Any], list[dict[str, Any]], bool]]]:
    """The accounts that could be read, and (account, trade record, fills, still filling) for each order
    placed by hand that opened lots and closed none. An account with no readable history or ledger gives
    none and is named in `errors`."""
    read, found = set(), []
    built = _traderecord.from_snapshot(snapshot)
    for key, block in built["accounts"].items():
        error = block.get("error") or "; ".join(block.get("ledger_errors") or [])
        if not built["ledger_copy"]:
            error = "the snapshot has no copy of the loops' ledgers"
        if error:
            out["errors"][f"****{str(key)[-4:]}"] = error
            continue
        read.add(key)
        view = _history(snapshot, key)
        rows = _order_rows(view.get("account_transactions") or [])
        filling = {
            str(o.get("id"))
            for o in view.get("working_orders") or []
            if str(o.get("status") or "").lower() not in DONE
        }
        for rec in block["records"]:
            oid = rec["id"].rsplit(":", 1)[-1]
            if rec["origin"] == "hand" and oid in rows and not any(_chains._closes(r) for r in rows[oid]):
                found.append((key, rec, rows[oid], oid in filling))
    return read, found


def _add(
    store: dict[str, Any],
    out: dict[str, Any],
    found: tuple[str, dict[str, Any], list[dict[str, Any]], bool],
    snapshot: dict[str, Any],
    result: dict[str, Any],
    rules: dict[str, Any],
    source: str | None,
    *,
    backfill: str | None = None,
) -> None:
    """Build one order's record into the store. One order's failure never costs another's."""
    key, rec, rows, _ = found
    text = json.dumps(rules, sort_keys=True)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    accounts = {a.get("account_key"): a for a in (snapshot.get("positions") or {}).get("accounts") or []}
    judged = {a.get("account_key"): a for a in result.get("accounts") or []}
    try:
        new = _build(
            rec, rows, snapshot, accounts.get(key), judged.get(key), rules, digest, backfill=backfill
        )
    except Exception as exc:  # noqa: BLE001 -- one order's plan never costs another's
        out["errors"][f"****{str(key)[-4:]} {rec['underlying']}"] = f"{type(exc).__name__}: {exc}"[:300]
        return
    store["records"][rec["id"]] = new
    store["rules"].setdefault(digest, {"source": source, "rules": json.loads(text)})
    out["added"].append(rec["id"])
    out["late"] += new["timing"] == "late"


def record(
    snapshot: dict[str, Any],
    result: dict[str, Any],
    rules: dict[str, Any],
    path: Path,
    rules_source: str | None = None,
) -> dict[str, Any] | None:
    """Add a record for each hand order the store lacks and return what was done, or None when the
    record is off. It starts on its first call and never reaches back: an order filled on an earlier
    session than that is left to `backfill`."""
    if not rules["entry_plan"]["enabled"]:
        return None
    out = _empty()
    started = path.exists()
    store = _load(path)
    if store is None:
        return {**out, "errors": {"store": f"{path.name} cannot be read; nothing was recorded"}}
    before = json.dumps(store, sort_keys=True)
    store["since"] = store["since"] or snapshot["session"]
    read, openings = _openings(snapshot, out)
    for found in openings:
        _, rec, rows, filling = found
        if (rec["opened"] or "") < store["since"]:
            continue
        if filling:
            out["waiting"] += 1
            continue
        have = store["records"].get(rec["id"])
        if have is None:
            _add(store, out, found, snapshot, result, rules, rules_source)
            continue
        (order,) = _chains.from_orders([rows[0]["order_id"]], rows, [])["orders"]
        now = (order["legs"], round(order["net"], 2))
        if now != (have["order"]["legs"], have["order"]["cash"]) and rec["id"] not in store["differs"]:
            store["differs"].append(rec["id"])
    ledger = _traderecord._ledger_index(snapshot.get("live_ledger_positions"))
    for have in store["records"].values():
        order = have["order"]
        if order["account"] in read and have["claimed"] is None and order["order_id"] in ledger:
            have["claimed"] = {"loop": ledger[order["order_id"]][0], "session": snapshot["session"]}
            out["claimed"] += 1
    if not started or json.dumps(store, sort_keys=True) != before:
        write_json_atomic(path, store)
    return out


def backfill(
    snapshot: dict[str, Any],
    result: dict[str, Any],
    rules: dict[str, Any],
    path: Path,
    rules_source: str | None = None,
    *,
    made_on: str,
    apply: bool = False,
) -> dict[str, Any] | None:
    """A record for each hand trade still open that the store lacks, made after the fact: priced from its
    fills alone, dated from its open, `timing: "backfill"`. Returns what was done with the new records, and
    writes only with `apply`. An order the evaluation is still to record is left to it."""
    if not rules["entry_plan"]["enabled"]:
        return None
    out = _empty()
    store = _load(path)
    if store is None:
        return {
            **out,
            "records": [],
            "errors": {"store": f"{path.name} cannot be read; nothing was recorded"},
        }
    for found in _openings(snapshot, out)[1]:
        _, rec, _, filling = found
        if rec["status"] != "open" or rec["id"] in store["records"]:
            continue
        if store["since"] is not None and (rec["opened"] or "") >= store["since"]:
            continue
        if filling:
            out["waiting"] += 1
            continue
        _add(store, out, found, snapshot, result, rules, rules_source, backfill=made_on)
    if apply and out["added"]:
        # Read again at the last moment: an evaluation may have saved a plan while these were made.
        now = _load(path) or store
        for part in ("rules", "records"):
            now[part] = {**store[part], **now[part]}
        write_json_atomic(path, now)
    return {**out, "records": [store["records"][rid] for rid in out["added"]]}


def timings(path: Path) -> dict[str, int] | None:
    """How many records the store holds of each `timing`; None when it cannot be read."""
    store = _load(path)
    if store is None:
        return None
    return dict(Counter(r["timing"] for r in store["records"].values()))
