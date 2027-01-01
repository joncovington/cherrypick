"""The ladder's changes under test: each paper arm beside the one arm it changes a rule of, and the rules
that changed while the record ran. `cli changes` for paper, `cli changes --live` for the live ledger.

Read only. `core.changes` reads arms against a control the ladder has none of, on sold trades alone. A lot
here is sold only at a gain or by a falling target, so an arm's losses are all in what it still holds: the
gap has to count open lots. The interval and the reading are still core's (`stats.paired_comparison`,
`changes.reading`): ten shared sessions at the least, then a 95% range clear of zero.

**Whom an arm is read against** (`against_of`) comes from its own two rules: a falling target against the
arm with the same buys and a fixed one, any other buy rule against the `session` arm with its target. A
follower is live's twin and no change.

**What is counted** (`_book`): the lots bought from the pair's start on, on both sides, and nothing older. The
start is the later of the two arms' first days (the day it joined, where the record has it, or its first
lot), or a rule change since that touched either. A lot the other
arm already held is one the newer arm could never have bought, so its gain says nothing about the change.

**One gap.** An arm's total at a session's close is `performance`'s: sold net, plus what the open lots would
net at that close's last bid. A session's gap is what one arm's total moved less what the other's did, so the
sessions add up to the gap between the two totals. Everything is as of the last session that is over, so a
reading does not move while one is under way. A session where a held fund has no bid on either side has no
total: the next one that has carries both, and until one does the figures stay as of the row's own `to`.

**Which lots made it** (`_apart`): the same lots, each as it stood at that same close, so they add up to the
gap; one bought or sold since is not yet so. Arms share the loop's ticks, so a lot of one and a lot of the
other are one buy when both bought the fund on the same tick (`_match`), whatever their levels.

**The funds.** Two arms that list different funds (`symbols`) are read on the ones both trade, which the row
names (`funds`): a lot of any other is left out of every figure on it. `funds` is None where neither leaves
one out. An arm's caps still count all it holds, so a limit filled by another fund's lots shows here as a buy
missed.

Arms share fills, so nothing is summed across them.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from cherrypick.core import calendar as _cal
from cherrypick.core import changes as _changes
from cherrypick.core import clock as _et
from cherrypick.core import stats as _stats

from cherrypick.ladder import (
    analytics,
    arms,
    day,
    db,
    live_gates,
    paper_loop,
    performance,
    rules,
    stream_request,
)

#: Fewer sessions than this draw no range on the chart: two points always look certain.
PATH_FROM = 3
#: The lots a card lists before the rest, the biggest differences first.
LOTS_SHOWN = 5
#: Rule changes that restart no count: an arm joining changes no other arm, and no arm had bought on a half
#: day when half days were closed to buys.
NOT_A_RESTART = frozenset({"arms", "arm_added", "half_day_no_entries"})
_SIZE = ("lot_dollars", "min_shares", "max_open_lots", "max_open_lots_total")
_LIVE_LIMITS = (
    "lot_dollars",
    "max_open_lots",
    "max_open_lots_total",
    "max_open_lots_per_group",
    "max_open_dollars",
)


def _kind(key: str) -> tuple[str, str | None]:
    """A journal key's kind, and the one arm it names (`arm_added:decay`), if it names one."""
    kind, _, arm = str(key).partition(":")
    return kind, arm or None


def _restarts(brk: dict) -> bool:
    """Whether a rule change restarts a count. An arm's first `symbols` row does not where it lists the funds
    the arm bought already."""
    kind = _kind(brk["key"])[0]
    return kind not in NOT_A_RESTART and not (kind == "symbols" and brk["old_value"] == brk["new_value"])


def touches(brk: dict, arm: str) -> bool:
    """Whether a rule change restarts an arm's count: one naming an arm is that arm's alone, any other is
    every arm's."""
    return _restarts(brk) and _kind(brk["key"])[1] in (None, arm)


def _meet(a: dict, b: dict) -> bool:
    """Whether two arms trade a fund in common."""
    mine, theirs = a.get("symbols"), b.get("symbols")
    return None in (mine, theirs) or bool(set(mine) & set(theirs))


def _funds_of_both(a: dict, b: dict, listed: list[str]) -> list[str] | None:
    """The funds both arms buy, or None where neither buys one the other does not."""
    mine, theirs = (set(p.get("symbols", listed)) for p in (a, b))
    return None if mine == theirs else sorted(mine & theirs)


def against_of(arm: str, params: dict[str, dict]) -> str | None:
    """The running arm this one changes a rule of, or None for one that changes nothing or shares no fund."""
    p = params[arm]
    if "follows" in p:
        return None
    rows = [(a, q) for a, q in params.items() if "follows" not in q]
    at = [a for a, _ in rows].index(arm)
    entry, target = p["entry"], p["target"]
    # The same two rules: another setting differs, and the arm listed first is the one it is tried against.
    wanted = [(rows[:at], entry, target)]
    if target != "fixed":
        wanted.append((rows, entry, "fixed"))
    if entry != "session":
        wanted += [(rows, "session", target), (rows, "session", "fixed")]
    for among, e, t in wanted:
        found = next(
            (a for a, q in among if a != arm and (q["entry"], q["target"]) == (e, t) and _meet(p, q)), None
        )
        if found is not None:
            return found
    return None


def _rule(p: dict) -> dict:
    return {**arms._rule(p), "size": {k: p[k] for k in _SIZE}}


def _differs(a: dict, b: dict) -> list[str]:
    """Which of the rules two arms do not share."""
    keys = {"entry": ("entry",), "drop": ("drop",), "target": ("target",), "gain": ("gain",), "size": _SIZE}
    out = [name for name, of in keys.items() if any(a[k] != b[k] for k in of)]
    return [*out, "levels"] if a.get("levels", {}) != b.get("levels", {}) else out


def _book(lots: list[dict], arm: str, since: str) -> list[dict]:
    """The one rule for what a comparison counts: the arm's lots bought from `since` on."""
    return [x for x in lots if x["arm"] == arm and x["buy_session"] >= since]


def _moves(mine: list[dict], theirs: list[dict], closes: list[str], bids: dict) -> dict:
    """Each session's move in the two totals, over the sessions where both have one."""
    days, own, other, last, unpriced = [], {}, {}, (0.0, 0.0), 0
    for s in closes:
        now = tuple(performance._point(x, s, bids, {})["total"] for x in (mine, theirs))
        if None in now:
            unpriced += 1
            continue
        own[s], other[s] = round(now[0] - last[0], 2), round(now[1] - last[1], 2)
        days.append(s)
        last = now
    return {"days": days, "own": own, "other": other, "totals": last, "unpriced": unpriced}


def _r(x: float) -> float:
    return round(x, 2) + 0.0


def _path(days: list[str], diffs: list[float]) -> list[list]:
    """`[session, mean, low, high]` as sessions add up, the last one the row's own figures."""
    out = []
    for n in range(PATH_FROM, len(diffs) + 1):
        low, high = _stats.bootstrap_ci(diffs[:n])
        out.append([days[n - 1], _r(sum(diffs[:n]) / n), _r(low), _r(high)])
    return out


def _stage(lot: dict, to: str) -> str | None:
    """Where a lot's target stood when it sold, or at the session `to` while it was held. None for a sale
    with no day on record."""
    end = lot["sell_session"] if performance._sold_by(lot, to) else to
    if end is None:
        return None
    age = rules.age_days(date.fromisoformat(lot["buy_session"]), date.fromisoformat(end))
    return rules.target_stage(lot["target_rule"], age)


def _reached(mine: list[dict], to: str) -> dict:
    """What a falling target has done by `to`: at each lower step the lots sold and the lots waiting, and the
    first session the oldest lot still short of it can get there."""
    lots = [(x, performance._sold_by(x, to), _stage(x, to)) for x in mine if x["buy_session"] <= to]
    order = ("gain", "breakeven", "floor")
    out = {}
    for step, days in (("breakeven", rules.DECAY_HOLD_DAYS), ("floor", rules.DECAY_BREAKEVEN_DAYS)):
        short = [x["buy_session"] for x, sold, at in lots if not sold and order.index(at) < order.index(step)]
        out[step] = {
            "sold": sum(1 for _, sold, at in lots if sold and at == step),
            "waiting": sum(1 for _, sold, at in lots if not sold and at == step),
            "next": _session_after(min(short), days) if short else None,
        }
    return out


def _session_after(bought: str, days: int) -> str:
    """The first session a lot is held for more than `days` calendar days."""
    d = date.fromisoformat(bought) + timedelta(days=days + 1)
    while not _cal.is_trading_day(d):
        d += timedelta(days=1)
    return d.isoformat()


def _match(mine: list[dict], theirs: list[dict]) -> list[tuple[dict | None, dict | None]]:
    """The two arms' lots side by side: one buy where both bought the fund on the same tick, the same price
    and size first where a tick filled several, and the rest beside nothing."""
    out: list[tuple[dict | None, dict | None]] = []
    for of in (("symbol", "buy_time", "buy_price", "quantity"), ("symbol", "buy_time")):
        waiting: dict[tuple, list[dict]] = {}
        for y in theirs:
            waiting.setdefault(tuple(y[k] for k in of), []).append(y)
        alone = []
        for x in mine:
            same = waiting.get(tuple(x[k] for k in of))
            if same:
                out.append((x, same.pop(0)))
            else:
                alone.append(x)
        mine, theirs = alone, [y for ys in waiting.values() for y in ys]
    return out + [(x, None) for x in mine] + [(None, y) for y in theirs]


def _side(lot: dict | None, to: str, bids: dict) -> dict | None:
    """One lot as it stood at a close: net once sold, else its change at the bid with the fees apart."""
    if lot is None:
        return None
    sold = performance._sold_by(lot, to)
    prices = (lot["sell_price"], lot["target_price"])
    at_bid = None if sold else rules.money(lot["quantity"], lot["buy_price"], bids[(to, lot["symbol"])])
    return {
        "shares": lot["quantity"],
        "paid": lot["buy_price"],
        "open": not sold,
        "sold": lot["sell_session"] if sold else None,
        "sold_price": lot["sell_price"] if sold else None,
        "stage": _stage(lot, to) if sold else None,
        # The price had already passed the target when the loop met it: sold at the bid, over the target.
        "above": sold and None not in prices and prices[0] > prices[1],
        # Signed cash: net for a sold lot, before fees for an open one.
        "value": lot["net_pnl"] if sold else at_bid["gross_pnl"],
        "fees": None if sold else -at_bid["fees"],
    }


def _alike(own: dict | None, other: dict | None) -> bool:
    """Whether both arms made one trade: the same buy, and the same sale or none yet. The target each had set
    is the rule, not the trade: two arms can hold one lot with different targets, or sell it to one bid."""
    return bool(own and other) and all(
        own[k] == other[k] for k in ("shares", "paid", "open", "sold", "value")
    )


def _apart(mine: list[dict], theirs: list[dict], to: str, bids: dict) -> dict:
    """The lots the two arms do not share, the biggest differences first, and the sums that add up to
    it: the gap on lots sold, on open lots at the bid, and in the open lots' fees."""
    rows, alike = [], {"sold": 0, "open": 0}
    sums = {"sold": 0.0, "open": 0.0, "fees": 0.0}
    held = ([x for x in lots if x["buy_session"] <= to] for lots in (mine, theirs))
    for x, y in _match(*held):
        own, other = _side(x, to, bids), _side(y, to, bids)
        for side, sign in ((own, 1), (other, -1)):
            if side is not None:
                sums["open" if side["open"] else "sold"] += sign * side["value"]
                sums["fees"] += sign * (side["fees"] or 0.0)
        if _alike(own, other):
            alike["open" if own["open"] else "sold"] += 1
            continue
        either = x or y
        diff = (own["value"] if own else 0.0) - (other["value"] if other else 0.0)
        rows.append(
            {
                "symbol": either["symbol"],
                "bought": either["buy_session"],
                "time": day._hm(either["buy_time"]),
                "own": own,
                "against": other,
                "diff": _r(diff),
            }
        )
    rows.sort(key=lambda r: (-abs(r["diff"]), r["bought"], r["time"] or "", r["symbol"]))
    # One lot left over is shown, not counted in a line as long as its own.
    rest = rows[LOTS_SHOWN:] if len(rows) > LOTS_SHOWN + 1 else []
    return {
        "differ": len(rows),
        "first": min((r["bought"] for r in rows), default=None),
        "alike": alike,
        **{k: _r(v) for k, v in sums.items()},
        "more": {"lots": len(rest), "diff": _r(sum(r["diff"] for r in rest))},
        "rows": rows,
    }


def _state(read: dict, same: bool, used: int | None) -> str:
    """The row's one word. A rule no lot has reached yet made none of its gap, so it is not read as one."""
    if used == 0:
        return "unused"
    if read["sessions"] < _changes.MIN_SESSIONS:
        return "short"
    if same:
        return "same"
    return {"ready": "ready", "leaning": "leaning"}.get(read["reading"], "cant")


def _pair(
    arm: str, other: str, params: dict, lots: list[dict], bids: dict, began: dict, log, closes, listed
) -> dict:
    """One change: the two arms from the pair's start to the last session that is over."""
    a, b = params[arm], params[other]
    funds = _funds_of_both(a, b, listed)
    if funds is not None:
        lots = [x for x in lots if x["symbol"] in funds]
    differs = _differs(a, b)
    out = {
        "arm": arm,
        "against": other,
        "since": None,
        "restarted": False,
        # The funds compared where the two list different ones, else None.
        "funds": funds,
        "differs": differs,
        "rules": {"own": _rule(a), "against": _rule(b)},
    }
    start = None if None in (began.get(arm), began.get(other)) else max(began[arm], began[other])
    if start is not None:
        again = [x["break_date"] for x in log if touches(x, arm) or touches(x, other)]
        out["restarted"] = max(again, default=start) > start
        start = out["since"] = max([start, *again])
    days = [] if start is None else [d for d in closes if d >= start]
    mine, theirs = (_book(lots, x, start or "9999") for x in (arm, other))
    m = _moves(mine, theirs, days, bids)
    vs = _stats.paired_comparison(m["own"], m["other"], fill=None)
    read = _changes.reading(vs)
    diffs = _stats.paired_diffs(m["own"], m["other"], fill=None)[1]
    to = m["days"][-1] if m["days"] else None
    falls = a["target"] == "decay" and b["target"] != "decay"
    reached = _reached(mine, to) if falls and to else None
    used = None
    if differs == ["target"] and falls:
        used = sum(x["sold"] + x["waiting"] for x in reached.values()) if reached else 0
    enough = vs["sessions"] >= _changes.MIN_SESSIONS
    return {
        **out,
        "sessions": vs["sessions"],
        "unpriced": m["unpriced"],
        # The last session both had a price for: every figure here is as of its close.
        "to": to,
        "total": None if not m["days"] else {"own": _r(m["totals"][0]), "against": _r(m["totals"][1])},
        "gap": None if not m["days"] else _r(m["totals"][0] - m["totals"][1]),
        "mean": vs["mean_diff"] if enough else None,
        "range": vs["ci"] if enough else None,
        "direction": read["direction"],
        "to_go": read["sessions_to_decision"],
        "used": used,
        # What the falling target has done; None where the other arm's falls too or neither does.
        "reached": reached,
        "lots": None if to is None else _apart(mine, theirs, to, bids),
        "state": _state(read, not any(diffs), used),
        "left_out": {
            side: sum(1 for x in lots if x["arm"] == who and start is not None and x["buy_session"] < start)
            for side, who in (("own", arm), ("against", other))
        },
        "path": _path(m["days"], diffs),
    }


def _limits(text: str | None) -> dict[str, float] | None:
    """The figures of a `live_limits` row (`lot_dollars 1500; max_open_lots 2; ...`)."""
    found = re.findall(r"([a-z_]+) (\d+(?:\.\d+)?)(?:;|$)", text or "")
    return {k: float(v) for k, v in found} or None


def _joined(brk: dict) -> list[str]:
    """The arms a journal row says joined, if it is one that does."""
    kind, named = _kind(brk["key"])
    if kind == "arm_added" and named:
        return [named]
    if kind != "arms":
        return []
    old, new = ({x.strip() for x in (brk[k] or "").split(",")} for k in ("old_value", "new_value"))
    return [x.strip() for x in (brk["new_value"] or "").split(",") if x.strip() in new - old - {""}]


def _log(breaks: list[dict], closes: list[str]) -> list[dict]:
    """The rule changes on record, newest first, each with whom it reached and the sessions over since."""
    out = []
    for b in breaks:
        kind, named = _kind(b["key"])
        joined = _joined(b)
        out.append(
            {
                "date": b["break_date"],
                "kind": "joined" if joined else "limits" if kind == "live_limits" else "rule",
                "key": b["key"],
                # Empty for a change that reached every arm.
                "arms": joined or ([named] if named else []),
                "restarts": _restarts(b),
                "was": b["old_value"],
                "now": b["new_value"],
                "limits": {"was": _limits(b["old_value"]), "now": _limits(b["new_value"])}
                if kind == "live_limits"
                else None,
                "note": b["note"],
                "sessions": sum(1 for d in closes if d >= b["break_date"]),
            }
        )
    return out[::-1]


def _breaks(conn) -> list[dict]:
    return db.measurement_breaks(conn) if day._has_table(conn, "measurement_breaks") else []


def _start(first: str, arms_: list[str], closes: list[str], limits: dict | None = None) -> dict:
    return {
        "date": first,
        "kind": "start",
        "key": "start",
        "arms": arms_,
        "restarts": False,
        "was": None,
        "now": None,
        "limits": None if limits is None else {"was": None, "now": limits},
        "note": None,
        "sessions": len(closes),
    }


ORDER = {s: i for i, s in enumerate(("ready", "leaning", "cant", "same", "unused", "short"))}


def paper_changes(config: dict, conn) -> dict:
    """Every running arm that changes a rule of another, the readable ones first, and the rules changed."""
    params = paper_loop.arms(config)
    lots, bids = performance._lots(conn), analytics._session_bids(conn)
    names = [*params, *sorted({x["arm"] for x in lots} - set(params))]
    began = {a: d for a in names if (d := arms._since(conn, a)) is not None}
    breaks = [b for b in _breaks(conn) if b["break_date"] <= _et.today_iso()]
    for b in breaks:
        # `arms._since` knows a join by its `arms` row; an `arm_added` row says the same. An arm that waits
        # days for its first level was running, and not buying is what its rule did.
        for a in _joined(b):
            began[a] = min(began.get(a, b["break_date"]), b["break_date"])
    first = min(began.values(), default=None)
    closes = performance._window(config, first, None, False)["closes"] if first else []
    pairs = [(a, other) for a in params if (other := against_of(a, params)) is not None]
    listed = list(stream_request.listed(config))
    rows = [_pair(a, other, params, lots, bids, began, breaks, closes, listed) for a, other in pairs]
    log = _log(breaks, closes)
    if first is not None:
        log.append(_start(first, [a for a, d in began.items() if d == first], closes))
    return {
        "ok": True,
        "mode": "paper",
        "date": _et.today_iso(),
        "to": closes[-1] if closes else None,
        "min_sessions": _changes.MIN_SESSIONS,
        "changes": sorted(rows, key=lambda r: ORDER[r["state"]]),
        "rules": log,
    }


def live_changes(config: dict, live) -> dict:
    """What live trades by, the rules its lots were bought under, and the changes on its own record."""
    p = day._live_params(config)
    first = day.live_start(live)
    closes = performance._window(config, first, None, False)["closes"] if first else []
    breaks = [b for b in _breaks(live) if b["break_date"] <= _et.today_iso()]
    now = None if p is None else {k: float(p[k]) for k in _LIVE_LIMITS if p.get(k) is not None}
    # Nothing traded by a rule before the first order, and a row with no old value says what was so when the
    # loop began to write it down: up to that order both are how live started, and no change.
    log = []
    if first is not None:
        since = [
            b for b in breaks if b["break_date"] > first or (b["break_date"] == first and b["old_value"])
        ]
        sized = [b for b in since if b["key"] == "live_limits" and b["old_value"]]
        until = [b for b in breaks if b["key"] == "live_limits" and b not in since]
        began = _limits(until[-1]["new_value"]) if until else _limits(sized[0]["old_value"]) if sized else now
        log = [r for r in _log(since, closes) if r["kind"] != "limits" or r["limits"]["was"] is not None]
        log.append(_start(first, [], closes, began))
    return {
        "ok": True,
        "mode": "live",
        "date": _et.today_iso(),
        "to": closes[-1] if closes else None,
        "since": first,
        "arm": str(live_gates.live_block(config).get("arm") or "").strip() or None,
        "funds": [] if p is None else p["funds"],
        "limits": now,
        "bought_by": [
            {"entry": r[0], "target": r[1], "lots": r[2]}
            for r in live.execute(
                "SELECT entry_rule, target_rule, COUNT(*) FROM ladder_positions "
                "GROUP BY entry_rule, target_rule ORDER BY MIN(buy_time)"
            )
        ],
        "rules": log,
    }


__all__ = ["against_of", "live_changes", "paper_changes", "touches"]
