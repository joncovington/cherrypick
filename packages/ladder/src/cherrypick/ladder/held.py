"""What each arm holds now: every open lot at its fund's bid, how far it is from its sale, how low it has
been, and how much more the arm may buy. `cli held` for paper, `cli held --live` for the live ledger.

Read only, and a now read: a past session is `day.py`'s. A lot's mark is `analytics.summary`'s (the bid the
paper loop recorded, or a fresher overnight one outside its hours), gross, so the rows here and the arms'
figures there agree where every lot has a bid. A lot with no bid has no worth: it is counted in `unmarked`
and left out of the sums here, where `summary` gives the arm no figure. `net` is what the
priced lots would net if sold at the bid (`rules.money`), the part "Total, sold and open" counts.

Live stores no price. Its lots' lowest bid is read from the prices the paper loop recorded since each lot
was bought, and its loss limit is judged here at the same recorded bids: the live loop judges it at the
stream's own quote every minute, and that is the one that stops buys. Its limits count the lots the live
planner counts (`live_tick.plan_inputs`): `live.arm`'s, less one waiting for a person's review.
"""

from __future__ import annotations

import math
from datetime import date, timedelta

from cherrypick.core import clock as _et

from cherrypick.ladder import analytics, live_db, live_gates, paper_loop, rules, stream_request
from cherrypick.ladder.day import _hm, _limits, _live_params, _on_fund, live_on


def _next_target(lot: dict, age: int) -> dict | None:
    """The lower price a `decay` lot's sale steps down to next, and the first day it is asked; None for a
    fixed target, or once it is at its floor."""
    if lot["target_rule"] != "decay" or age > rules.DECAY_BREAKEVEN_DAYS:
        return None
    last = rules.DECAY_HOLD_DAYS if age <= rules.DECAY_HOLD_DAYS else rules.DECAY_BREAKEVEN_DAYS
    price = rules.target("decay", cost=lot["buy_price"], shares=lot["quantity"], age=last + 1)
    return {
        "price": price,
        "from": (date.fromisoformat(lot["buy_session"]) + timedelta(days=last + 1)).isoformat(),
    }


def _low(recorded: dict | None, mark: dict) -> dict | None:
    """{price, date, time}: the lowest bid on record since the lot was bought, the mark itself included (an
    overnight bid can be under every one the loop recorded)."""
    seen = [x for x in (recorded, {"bid": mark["bid"], "at": mark["at"]}) if x and x["bid"] is not None]
    if not seen:
        return None
    low = min(seen, key=lambda x: x["bid"])
    return {"price": low["bid"], "date": (low["at"] or "")[:10] or None, "time": _hm(low["at"])}


def _row(lot: dict, mark: dict, low: dict | None, today: str, target: float | None) -> dict:
    age = rules.age_days(date.fromisoformat(lot["buy_session"]), date.fromisoformat(today))
    bid = mark["bid"]
    sale = None if bid is None else rules.money(lot["quantity"], lot["buy_price"], bid)
    return {
        "position_id": lot["position_id"],
        "symbol": lot["symbol"],
        "shares": lot["quantity"],
        "price": lot["buy_price"],
        "bought_session": lot["buy_session"],
        "bought_time": _hm(lot["buy_time"]),
        "days": age,
        "old": age > analytics.HOSPITAL_DAYS,
        "target": target,
        "stage": rules.target_stage(lot["target_rule"], age),
        "next_target": _next_target(lot, age),
        "low": _low(low, mark),
        "cost": lot["entry_value"],
        "bid": bid,
        "worth": mark["value_at_bid"],
        # Gross at the bid, before any fee.
        "mark": mark["change_at_bid"],
        "fees": None if sale is None else -sale["fees"],
        "to_go_pct": None if not bid or target is None else round((target / bid - 1) * 100, 2),
    }


def _sums(rows: list[dict]) -> dict:
    """The rows' own sums. The money is the priced lots' alone; `unmarked` and `unmarked_cost` say what is
    left out, and every figure is None when no lot has a price."""
    priced = [r for r in rows if r["mark"] is not None]
    known = bool(priced) or not rows

    def total(key: str) -> float | None:
        return round(sum(r[key] for r in priced), 2) + 0.0 if known else None

    mark, fees = total("mark"), total("fees")
    return {
        "open": len(rows),
        "cost": total("cost"),
        "worth": total("worth"),
        "mark": mark,
        "fees": fees,
        "net": None if mark is None or fees is None else round(mark + fees, 2),
        "unmarked": len(rows) - len(priced),
        "unmarked_cost": round(sum(r["cost"] for r in rows if r["mark"] is None), 2) + 0.0,
    }


def _book(rows: list[dict]) -> dict:
    going = [r["to_go_pct"] for r in rows if r["to_go_pct"] is not None]
    return {
        **_sums(rows),
        "oldest_days": max((r["days"] for r in rows), default=None),
        "over_18": sum(1 for r in rows if r["old"]),
        "in_loss": sum(1 for r in rows if r["mark"] is not None and r["mark"] < 0),
        "nearest_pct": min(going) if going else None,
    }


def _funds(rows: list[dict], marks: dict[str, dict]) -> list[dict]:
    """The arm's lots a fund at a time, highest price paid first, each fund with its bid and its sums."""
    out = []
    for symbol in sorted({r["symbol"] for r in rows}):
        mine = sorted((r for r in rows if r["symbol"] == symbol), key=lambda r: -r["price"])
        m = marks.get(symbol) or {}
        at = m.get("at")
        out.append(
            {
                "symbol": symbol,
                "bid": m.get("bid"),
                "bid_date": (at or "")[:10] or None,
                "bid_time": _hm(at),
                "source": m.get("source"),
                "lots": mine,
                **_sums(mine),
            }
        )
    return out


def _more_lots(p: dict, caps: dict[str, dict], taken: dict[str, int]) -> int:
    """How many more lots the lot limits allow, added one at a time in the funds' order as the planner adds
    them: each fund's own cap, the cap in all and, where the arm has them, its correlated groups'."""
    now = dict(taken)
    groups = [set(m) for m in (p.get("correlated_groups") or {}).values()]
    added = 0
    for fund, cap in caps.items():
        mine = [g for g in groups if fund in g]
        while (
            now[fund] < int(cap["max_open_lots"])
            and sum(now.values()) < int(p["max_open_lots_total"])
            and all(sum(now.get(m, 0) for m in g) < int(p["max_open_lots_per_group"]) for g in mine)
        ):
            now[fund] += 1
            added += 1
    return added


def _room(p: dict, caps: dict[str, dict], rows: list[dict], resting: list[dict] = ()) -> dict:
    """The arm's limits and what is left of them. A resting buy takes a place under its fund's own cap and
    none under the account's, as live counts it: `used_dollars` is what the open lots cost. `rows` are the
    lots its limits count; `caps` is each fund's {max_open_lots, lot_dollars}. `lots` is what can be reached:
    the funds' caps plus what is still held on a fund the arm no longer buys. `more` is how many more
    full-size lots fit, and `binds` the limit that leaves none (`lots` or `dollars`)."""
    limits = _limits(p, [int(c["max_open_lots"]) for c in caps.values()])
    taken = {f: 0 for f in caps}
    for r in [*rows, *resting]:
        taken[r["symbol"]] = taken.get(r["symbol"], 0) + 1
    unlisted = sum(1 for r in rows if r["symbol"] not in caps)
    held = -sum(r["cost"] for r in rows)
    waiting = sum(o["shares"] * o["limit_price"] for o in resting)
    sizes = {f: float(c["lot_dollars"]) for f, c in caps.items()}
    opened = {f: sum(1 for r in rows if r["symbol"] == f) for f in {*caps, *(r["symbol"] for r in rows)}}
    more = _more_lots(p, caps, opened)
    binds = None if more else "lots"
    if more and limits["dollars"] is not None:
        left = float(limits["dollars"]) - held
        more = max(0, min(more, math.floor(left / min(sizes.values()) + 1e-9)))
        binds = binds or (None if more else "dollars")
    if more and p.get("caps_on_fills"):
        full = live_gates.over_cap({**p, "symbols": p["funds"]}, [(r["symbol"], -r["cost"]) for r in rows])
        on = [f for f in caps if live_gates.ladder(p, f)["enabled"]]
        more = 0 if full else min(more, sum(int(caps[f]["max_open_lots"]) - taken[f] for f in on))
        binds = None if more else "dollars" if full and full["limit"] == "max_open_dollars" else "lots"
    return {
        "lots": min(int(p["max_open_lots_total"]), limits["lots"] + unlisted),
        "dollars": limits["dollars"],
        "open": len(rows),
        "taken": len(rows) + len(resting),
        "per_fund": [
            {
                "symbol": f,
                "open": sum(1 for r in rows if r["symbol"] == f),
                "taken": taken[f],
                "lots": int(c["max_open_lots"]),
                "lot_dollars": sizes[f],
            }
            for f, c in caps.items()
        ],
        "used_dollars": round(held, 2) + 0.0,
        "resting_buys": len(resting),
        "resting_dollars": round(waiting, 2) + 0.0,
        "more": more,
        "binds": binds,
    }


def paper_held(config: dict, conn, *, quotes: dict | None = None, in_session: bool = True) -> dict:
    """Every arm that runs, or still holds a lot, in the registry's order, and the twin's name."""
    today = _et.today_iso()
    marked = analytics.summary(conn, today=date.fromisoformat(today), quotes=quotes, in_session=in_session)
    marks = {m["position_id"]: m for m in marked["open_lots"]}
    lots = [
        dict(r)
        for r in conn.execute("SELECT * FROM ladder_positions WHERE status = 'open' ORDER BY buy_time, id")
    ]
    params = paper_loop.arms(config)
    names = stream_request.names(config)
    out = []
    for arm in [*params, *sorted({x["arm"] for x in lots} - set(params))]:
        rows = [
            _row(
                x,
                marks[x["position_id"]],
                {"bid": x["low_bid"], "at": x["low_bid_time"]},
                today,
                x["target_price"],
            )
            for x in lots
            if x["arm"] == arm
        ]
        p = params.get(arm)
        room = None
        if p is not None:
            caps = {f: _on_fund({arm: p}, names, f)[arm] for f in names if _on_fund({arm: p}, names, f)}
            room = _room(p, caps, rows)
        entry = p["entry"] if p else next(x["entry_rule"] for x in lots if x["arm"] == arm)
        out.append(
            {
                "arm": arm,
                "enabled": p is not None,
                "entry": entry,
                "book": _book(rows),
                "funds": _funds(rows, marked["marks"]),
                "room": room,
            }
        )
    return {
        "ok": True,
        "mode": "paper",
        "date": today,
        "twin_arm": paper_loop.twin_arm(config),
        "arms": out,
    }


def _recorded_low(live, paper, lot: dict) -> dict | None:
    """The lowest bid the paper loop recorded for the lot's fund since it was bought, or since its last
    split: a price from before one is not in the lot's terms."""
    if paper is None:
        return None
    since = max([lot["buy_session"], *(d for p, d in live_db.lot_splits(live) if p == lot["position_id"])])
    r = paper.execute(
        "SELECT bid, ts FROM ladder_snapshots WHERE symbol = ? AND trade_date >= ? AND ts >= ? "
        "AND status = 'ok' AND bid IS NOT NULL ORDER BY bid, ts LIMIT 1",
        (lot["symbol"], since, lot["buy_time"]),
    ).fetchone()
    return {"bid": r[0], "at": r[1]} if r else None


def _live_target(lot: dict, today: str) -> float | None:
    """The price the live loop asks for the lot today: a `decay` lot's by its age, since the ledger keeps the
    one it was bought with."""
    if lot["target_rule"] != "decay":
        return lot["target_price"]
    age = rules.age_days(date.fromisoformat(lot["buy_session"]), date.fromisoformat(today))
    return rules.target("decay", cost=lot["buy_price"], shares=lot["quantity"], age=age)


def live_held(config: dict, live, paper, *, quotes: dict | None = None, in_session: bool = True) -> dict:
    """The live ledger's open lots, each with the sell working for it at the broker, and live's room."""
    from cherrypick.ladder.live_tick import REVIEW_MARK  # lazily, as day.py does: a name only

    today = _et.today_iso()
    arm = str(live_gates.live_block(config).get("arm") or "").strip() or live_gates.DEFAULT_ARM
    marked = analytics.live_summary(
        live, paper, today=date.fromisoformat(today), quotes=quotes, in_session=in_session
    )
    marks = {m["position_id"]: m for m in marked["open_lots"]}
    lots = [
        dict(r)
        for r in live.execute("SELECT * FROM ladder_positions WHERE status = 'open' ORDER BY buy_time, id")
    ]
    working = [
        dict(r)
        for r in live.execute(
            "SELECT side, symbol, lot_id, shares, limit_price, "
            "time_in_force FROM ladder_orders WHERE final != 1 ORDER BY id"
        )
    ]
    sells = {o["lot_id"]: o for o in working if o["side"] == "sell"}
    rows = []
    for x in lots:
        s = sells.get(x["position_id"])
        rows.append(
            {
                **_row(
                    x, marks[x["position_id"]], _recorded_low(live, paper, x), today, _live_target(x, today)
                ),
                "sell": None if s is None else {"limit": s["limit_price"], "tif": s["time_in_force"]},
                # Why the loop plans nothing for the lot and no limit counts it, else None.
                "apart": "review"
                if x["exit_reason"] == REVIEW_MARK
                else (None if x["arm"] == arm else "other_arm"),
            }
        )
    block = live_gates.live_block(config)
    p = _live_params(config)
    room = loss = None
    if p is not None:
        buys = [o for o in working if o["side"] == "buy"]
        counted = [r for r in rows if r["apart"] is None]
        room = _room(p, {f: live_on(p, f) for f in p["funds"]}, counted, buys)
        state = rules.breaker_state(
            [{"symbol": r["symbol"], "cost": r["price"], "shares": r["shares"]} for r in counted],
            {r["symbol"]: r["bid"] for r in counted},
            float(block["max_open_dollars"]),
            float(block["drawdown_breaker_frac"]),
        )
        unpriced = state.get("reason") == "no_mark"
        loss = {
            "limit": -state["limit"],
            "down": None if unpriced else max(0.0, -state["unrealized"]),
            "past": None if unpriced else state["tripped"],
        }
    return {
        "ok": True,
        "mode": "live",
        "date": today,
        "arm": arm,
        "dry_run": block.get("dry_run") is not False,
        "book": _book(rows),
        "funds": _funds(rows, marked["marks"]),
        "room": room,
        "loss": loss,
    }


__all__ = ["live_held", "paper_held"]
