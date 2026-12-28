"""What each arm holds now: every open lot at its fund's bid, how far it is from its sale, how low it has
been, and how much more the arm may buy. `cli held` for paper, `cli held --live` for the live ledger.

Read only, and a now read: a past session is `day.py`'s. A lot's mark is `analytics.summary`'s (the bid the
paper loop recorded, or a fresher overnight one outside its hours), gross, so the rows here and the arms'
figures there agree. A lot with no bid has no worth: it is counted in `unmarked` and left out of the sums,
never taken as a loss of its cost. `net` is what the priced lots would net if sold at the bid
(`rules.money`), the part "Total, sold and open" counts.

Live stores no price. Its lots' lowest bid is read from the prices the paper loop recorded since each lot
was bought, and its loss limit is judged here at the same recorded bids: the live loop judges it at the
stream's own quote every minute, and that is the one that stops buys.
"""

from __future__ import annotations

import math
from datetime import date, timedelta

from cherrypick.core import clock as _et

from cherrypick.ladder import analytics, live_gates, paper_loop, rules, stream_request
from cherrypick.ladder.day import _hm, _limits, _live_params, _on_fund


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


def _row(lot: dict, mark: dict, low: dict | None, today: str) -> dict:
    age = rules.age_days(date.fromisoformat(lot["buy_session"]), date.fromisoformat(today))
    bid, target = mark["bid"], lot["target_price"]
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


def _room(p: dict, caps: dict[str, dict], rows: list[dict], resting: list[dict] = ()) -> dict:
    """The arm's limits and what is left of them, a resting buy counted as if filled (as live counts it).
    `caps` is each fund's {max_open_lots, lot_dollars}. `more` is how many more lots every limit allows."""
    limits = _limits(p, [int(c["max_open_lots"]) for c in caps.values()])
    taken = {f: 0 for f in caps}
    for r in [*rows, *resting]:
        taken[r["symbol"]] = taken.get(r["symbol"], 0) + 1
    held = -sum(r["cost"] for r in rows)
    waiting = sum(o["shares"] * o["limit_price"] for o in resting)
    sizes = {f: float(c["lot_dollars"]) for f, c in caps.items()}
    more = min(
        limits["lots"] - len(rows) - len(resting),
        sum(max(0, int(c["max_open_lots"]) - taken[f]) for f, c in caps.items()),
    )
    if limits["dollars"] is not None and sizes:
        left = float(limits["dollars"]) - held - waiting
        more = min(more, math.floor(left / min(sizes.values()) + 1e-9))
    return {
        "lots": limits["lots"],
        "dollars": limits["dollars"],
        "per_fund": [
            {"symbol": f, "taken": taken[f], "lots": int(c["max_open_lots"]), "lot_dollars": sizes[f]}
            for f, c in caps.items()
        ],
        "held_dollars": round(held, 2) + 0.0,
        "resting_buys": len(resting),
        "resting_dollars": round(waiting, 2) + 0.0,
        "more": max(0, more),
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
            _row(x, marks[x["position_id"]], {"bid": x["low_bid"], "at": x["low_bid_time"]}, today)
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


def _recorded_low(paper, lot: dict) -> dict | None:
    """The lowest bid the paper loop recorded for the lot's fund since it was bought."""
    if paper is None:
        return None
    r = paper.execute(
        "SELECT bid, ts FROM ladder_snapshots WHERE symbol = ? AND trade_date >= ? AND ts >= ? "
        "AND status = 'ok' AND bid IS NOT NULL ORDER BY bid, ts LIMIT 1",
        (lot["symbol"], lot["buy_session"], lot["buy_time"]),
    ).fetchone()
    return {"bid": r[0], "at": r[1]} if r else None


def live_held(config: dict, live, paper, *, quotes: dict | None = None, in_session: bool = True) -> dict:
    """The live ledger's open lots, each with the sell working for it at the broker, and live's room."""
    today = _et.today_iso()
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
            "SELECT side, symbol, lot_id, shares - COALESCE(filled_shares, 0) AS shares, limit_price, "
            "time_in_force FROM ladder_orders WHERE final != 1 ORDER BY id"
        )
    ]
    sells = {o["lot_id"]: o for o in working if o["side"] == "sell"}
    rows = []
    for x in lots:
        s = sells.get(x["position_id"])
        rows.append(
            {
                **_row(x, marks[x["position_id"]], _recorded_low(paper, x), today),
                "sell": None if s is None else {"limit": s["limit_price"], "tif": s["time_in_force"]},
            }
        )
    block = live_gates.live_block(config)
    p = _live_params(config)
    room = loss = None
    if p is not None:
        buys = [o for o in working if o["side"] == "buy"]
        room = _room(p, {f: p for f in p["funds"]}, rows, buys)
        state = rules.breaker_state(
            [{"symbol": r["symbol"], "cost": r["price"], "shares": r["shares"]} for r in rows],
            {r["symbol"]: r["bid"] for r in rows},
            float(block["max_open_dollars"]),
            float(block["drawdown_breaker_frac"]),
        )
        loss = {
            "limit": -state["limit"],
            "down": None if state.get("reason") == "no_mark" else max(0.0, -state["unrealized"]),
            "stops": state["tripped"],
        }
    return {
        "ok": True,
        "mode": "live",
        "date": today,
        "arm": str(block.get("arm") or "").strip() or live_gates.DEFAULT_ARM,
        "dry_run": block.get("dry_run") is not False,
        "book": _book(rows),
        "funds": _funds(rows, marked["marks"]),
        "room": room,
        "loss": loss,
    }


__all__ = ["live_held", "paper_held"]
