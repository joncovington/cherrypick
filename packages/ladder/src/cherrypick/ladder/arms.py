"""How the arms differ, what each holds and has made, and what it waits for. `cli arms` for paper, `cli arms
--live` for live's own rule and limits beside its paper twin.

Read only, and nothing here is worked out twice: the levels are the today tab's (`day`), the open lots and the
room the open lots tab's (`held`), the money the history tab's (`sold`). This adds each rule's whole ladder of
levels with what the price has reached, how far the nearest buy and sale are from the bid, and live beside its
twin over the days both ran.

Arms share fills, so nothing is summed across them. Live and its twin are never summed either.
"""

from __future__ import annotations

from datetime import date, datetime

from cherrypick.core import calendar as _cal
from cherrypick.core import clock as _et

from cherrypick.ladder import analytics, day, held, paper_loop, rules, sold, stream_request


def _targets(p: dict) -> dict:
    """When the arm sells, from its own rule: gain over cost, and a falling target's two later steps."""
    falls = p["target"] == "decay"
    return {
        "rule": p["target"],
        "gain": float(p["gain"]),
        "hold_days": rules.DECAY_HOLD_DAYS if falls else None,
        "breakeven_days": rules.DECAY_BREAKEVEN_DAYS if falls else None,
        "floor": rules.DECAY_FLOOR if falls else None,
    }


def _rule(p: dict) -> dict:
    """`levels` holds each fund the arm trades by its own drop and gain; empty where it has none. `symbols` is
    the funds it buys where it lists its own, None where it buys every one (a follower's are live's)."""
    return {
        "entry": p["entry"],
        "drop": float(p["drop"]),
        "target": _targets(p),
        "levels": p.get("levels", {}),
        "symbols": p.get("symbols"),
    }


def _bids(paper, quotes: dict | None, in_session: bool, funds: list[str]) -> dict[str, dict | None]:
    """Each fund's bid with its day, time and source, by the open lots' own rule (`overlay_mark`)."""
    recorded = analytics.latest_marks(paper)
    out: dict[str, dict | None] = {}
    for f in funds:
        m = analytics.overlay_mark(recorded.get(f), (quotes or {}).get(f), in_session=in_session)
        out[f] = (
            None
            if m is None
            else {
                "bid": m["bid"],
                "date": (m["at"] or "")[:10] or None,
                "time": day._hm(m["at"]),
                "source": m["source"],
            }
        )
    return out


def _low(paper, symbol: str, since: str) -> dict | None:
    """The lowest ask the paper loop recorded for the fund from `since` on: what a resting buy meets."""
    if paper is None or not day._has_table(paper, "ladder_snapshots"):
        return None
    r = paper.execute(
        "SELECT ask, ts FROM ladder_snapshots WHERE symbol = ? AND ts >= ? AND kind = 'tick' "
        "AND status = 'ok' AND bid IS NOT NULL AND ask IS NOT NULL ORDER BY ask, ts LIMIT 1",
        (symbol, since),
    ).fetchone()
    return None if r is None else {"price": r[0], "date": r[1][:10], "time": day._hm(r[1])}


def _window_start(p: dict, mine: list[dict], symbol: str, session: str, windows: dict) -> str:
    """The moment the arm's levels started from: the session's first tick, the close a `close_reset` arm
    prices from, or a `chain` arm's last buy when that is later than the session's start."""
    if p["entry"] == "close_reset":
        key = (windows.get(symbol) or (None, None))[1]
        if key is not None:
            m = _et.close_min(date.fromisoformat(key))
            at = datetime.fromisoformat(key).replace(hour=m // 60, minute=m % 60, tzinfo=_et.ET)
            return at.isoformat(timespec="seconds")
    if p["entry"] == "chain" and paper_loop.chain_anchor(mine) is not None:
        return max(session, max(x["buy_time"] for x in mine))
    return session


def _in_window(p: dict, mine: list[dict], symbol: str, session: str, windows: dict) -> list[dict]:
    """The lots bought at this window's levels, in the order bought; `chain` has no window."""
    if p["entry"] == "chain":
        return []
    if p["entry"] == "close_reset":
        key = (windows.get(symbol) or (None, None))[1]
        return [x for x in mine if key is not None and day._window_of(x) == key]
    return [x for x in mine if x["buy_session"] == session]


def _levels(p: dict, lots: list[dict], symbol: str, session: str, refs: dict, windows: dict, paper) -> dict:
    """One arm's whole ladder on `symbol` for `session`: the price it starts from, then every level down to
    the fund's cap, each with whether the price has reached it, when it was bought, and what a level still
    to come waits for (`day._steps`' own words)."""
    mine = [x for x in lots if x["symbol"] == symbol]
    ref, anchor, _ = day._entry_state(p, mine, symbol, session, refs, windows)
    start = ref if anchor is None else anchor
    out = {"start": start, "from_last_lot": anchor is not None, "steps": []}
    if start is None:
        return out
    bought = _in_window(p, mine, symbol, session, windows)
    low = _low(paper, symbol, _window_start(p, mine, symbol, session, windows))

    def step(price: float, waits: str | None, lot: dict | None) -> dict:
        return {
            "price": price,
            "reached": lot is not None or (low is not None and low["price"] <= price),
            "bought_date": None if lot is None else lot["buy_session"],
            "bought_time": None if lot is None else day._hm(lot["buy_time"]),
            "waits": waits,
        }

    for k, lot in enumerate(bought[:1] if p["entry"] == "once" else bought):
        price = rules.buy_level(
            p["entry"], ref_close=ref, last_buy=None, drop=float(p["drop"]), bought_today=k
        )
        if price is not None:
            out["steps"].append(step(price, None, lot))
    ahead = 1 if p["entry"] == "chain" else max(1, int(p["max_open_lots"]) - len(bought))
    for s in day._steps(p, lots, symbol, session, refs, windows=windows, ahead=ahead):
        out["steps"].append(step(s["price"], s["waits"], None))
    return out


def _session(read: dict, paper, config: dict, funds: list[str]) -> tuple[dict, dict | None]:
    """(the session whose levels are the ones ahead, its closes): the day read, whose closes the caller has
    (None), until its hours are over and its close has posted, then the next one. A loop that has not run
    lately leaves a day read that is too old for either, so the session is then the calendar's own, from
    the closes the paper loop recorded or the cache holds."""

    def of(d: str) -> dict:
        return {"date": d, "half_day": _cal.is_early_close(date.fromisoformat(d))}

    nxt = read["next_session"]
    now = _et.now_et()
    today = now.date()
    late = now.strftime("%H:%M") >= read["hours"]["end"]
    if read["date"] == today.isoformat():
        return (of(nxt["date"]), nxt["ref_closes"]) if nxt is not None and late else (of(read["date"]), None)
    ahead = _cal.next_trading_day(today)
    runs = _cal.is_trading_day(today)
    last = _cal.previous_trading_day(today).isoformat()
    if late or not runs:
        refs = day._next_refs(paper, config, funds, today.isoformat() if runs else last, ahead.isoformat())
        if not runs or any(v is not None for v in refs.values()):
            return of(ahead.isoformat()), refs
    return of(today.isoformat()), day._next_refs(paper, config, funds, last, today.isoformat())


def _next_buy(levels: dict, bid: dict | None) -> dict | None:
    """The first level not bought yet, and how far under the bid it is, in percent of the bid."""
    s = next((s for s in levels["steps"] if s["bought_date"] is None), None)
    if s is None:
        return None
    under = None if bid is None or not bid["bid"] else round((1 - s["price"] / bid["bid"]) * 100, 2)
    return {"price": s["price"], "waits": s["waits"], "below_pct": under}


def _nearest(rows: list[dict]) -> dict | None:
    """The open lot whose sell price is closest to its bid."""
    going = [r for r in rows if r["to_go_pct"] is not None]
    if not going:
        return None
    r = min(going, key=lambda r: r["to_go_pct"])
    return {"symbol": r["symbol"], "price": r["target"], "to_go_pct": r["to_go_pct"]}


def _since(conn, arm: str) -> str | None:
    """The first day on the arm's record: the session it joined, or its first lot where that is earlier."""
    first = conn.execute("SELECT MIN(buy_session) FROM ladder_positions WHERE arm = ?", (arm,)).fetchone()[0]
    known = [d for d in (first, day._twin_from(conn, arm)) if d is not None]
    return min(known, default=None)


def paper_arms(config: dict, conn, *, quotes: dict | None = None, in_session: bool = True) -> dict:
    """Every arm that runs, holds or ever sold a lot, in the registry's order."""
    marking = {"quotes": quotes, "in_session": in_session}
    read = day.paper_day(config, conn)
    now = {a["arm"]: a for a in held.paper_held(config, conn, **marking)["arms"]}
    made = sold.paper_sold(config, conn, **marking)
    params = paper_loop.arms(config)
    names = stream_request.names(config)
    funds = list(names)
    session, refs = _session(read, conn, config, funds)
    if refs is None:
        refs = {s: f["ref_close"] for s, f in read["funds"].items()}
    windows = day._reset_windows(conn, config, params, funds, _et.today_iso())
    bids = _bids(conn, quotes, in_session, funds)
    lots = [dict(r) for r in conn.execute("SELECT * FROM ladder_positions ORDER BY buy_time, id")]
    out = []
    for m in made["arms"]:
        arm, p, h = m["arm"], params.get(m["arm"]), now.get(m["arm"])
        rows = [r for f in (h["funds"] if h else []) for r in f["lots"]]
        mine = [x for x in lots if x["arm"] == arm]
        levels = {}
        if p is not None:
            for f in funds:
                q = day._on_fund({arm: p}, names, f).get(arm)
                if q is not None:
                    levels[f] = _levels(q, mine, f, session["date"], refs, windows, conn)
        out.append(
            {
                "arm": arm,
                "enabled": p is not None,
                "since": _since(conn, arm),
                "rule": None if p is None else _rule(p),
                "levels": levels,
                "next_buys": {f: _next_buy(v, bids[f]) for f, v in levels.items()},
                "next_sale": _nearest(rows),
                "stages": {
                    s: sum(1 for r in rows if r["stage"] == s) for s in ("gain", "breakeven", "floor")
                },
                "room": h["room"] if h else None,
                "held": {
                    s: sum(1 for r in rows if r["symbol"] == s) for s in sorted({r["symbol"] for r in rows})
                },
                "lots": rows,
                "sold": m["sold"],
                "open": m["open"],
                "total": m["total"],
            }
        )
    return {
        "ok": True,
        "mode": "paper",
        "date": _et.today_iso(),
        "session": session,
        "hours": read["hours"],
        "live_arm": read["live_arm"],
        "live_funds": next((p["funds"] for p in params.values() if "follows" in p), []),
        "twin_arm": paper_loop.twin_arm(config),
        "funds": [{"symbol": f, "bid": bids[f], "low": _low(conn, f, session["date"])} for f in funds],
        "arms": out,
    }


def _side(rows: list[dict], funds: list[dict], cut: str, since: str) -> dict:
    """One book over the days both ran: its lots sold from `cut` on, its open lots now, and the two
    together. `left_out` is what it sold before `cut`."""
    before = [r for r in rows if r["sold_session"] < cut]
    book = sold._book([r for r in rows if r["sold_session"] >= cut], funds, None, False)
    return {
        "since": since,
        **book,
        "left_out": {"net": sold._sold(before)["net"], "days": sorted(r["sold_session"] for r in before)},
    }


def _beside(live, paper, config: dict, live_read: dict, marking: dict, funds: list[str]) -> dict | None:
    """Live beside its paper twin (the arm the live today tab pairs it with), both from the later of the two
    starts: live's first order at the broker, or its first lot, and the twin's first session. The funds are
    live's own and any other it holds or sold over those days, so none of its money is left out. `follows`
    says the twin takes live's sizes. None until live has sent an order and the twin has run."""
    first = day.live_start(live)
    follower = paper_loop.twin_arm(config)
    arm = follower or live_read["arm"]
    began = _since(paper, arm)
    if first is None or began is None:
        return None
    cut = max(first, began)
    live_rows = sold.live_sold(config, live, paper, **marking)["lots"]
    funds = {*funds, *(f["symbol"] for f in live_read["funds"])} | {
        r["symbol"] for r in live_rows if r["sold_session"] >= cut
    }
    twin_rows = [
        r
        for r in sold.paper_sold(config, paper, **marking)["lots"]
        if r["arm"] == arm and r["symbol"] in funds
    ]
    twin = next((a for a in held.paper_held(config, paper, **marking)["arms"] if a["arm"] == arm), None)
    twin_funds = [f for f in (twin["funds"] if twin else []) if f["symbol"] in funds]
    return {
        "twin_arm": arm,
        "follows": follower is not None,
        "from": cut,
        # What the comparison reads: a twin's lot on any other fund is on neither side.
        "funds": sorted(funds),
        "live": _side(live_rows, live_read["funds"], cut, first),
        "twin": _side(twin_rows, twin_funds, cut, began),
    }


def live_arms(config: dict, live, paper, *, quotes: dict | None = None, in_session: bool = True) -> dict:
    """Live's rule and its levels, its limits, the sale each lot waits for, and the book beside the twin's."""
    if paper is None:
        return {"ok": False, "error": "no paper ledger: live's prices are the ones the paper loop records"}
    marking = {"quotes": quotes, "in_session": in_session}
    read = day.live_day(config, live, paper)
    now = held.live_held(config, live, paper, **marking)
    p = day._live_params(config)
    levels: dict[str, dict] = {}
    funds = p["funds"] if p is not None else read["funds"]
    session, refs = _session(read, paper, config, funds)
    bids = _bids(paper, quotes, in_session, funds)
    if p is not None:
        if refs is None:
            refs = day._live_refs(live, p, read["fund_days"], session["date"])
        lots = [dict(r) for r in live.execute("SELECT * FROM ladder_positions ORDER BY buy_time, id")]
        levels = {f: _levels(day.live_on(p, f), lots, f, session["date"], refs, {}, paper) for f in funds}
    return {
        "ok": True,
        "mode": "live",
        "date": _et.today_iso(),
        "session": session,
        "hours": read["hours"],
        "arm": now["arm"],
        "dry_run": now["dry_run"],
        "rule": None if p is None else _rule(p),
        "funds": [{"symbol": f, "bid": bids[f], "low": _low(paper, f, session["date"])} for f in funds],
        "levels": levels,
        "next_buys": {f: _next_buy(v, bids[f]) for f, v in levels.items()},
        "lots": [r for f in now["funds"] for r in f["lots"]],
        "room": now["room"],
        "beside": _beside(live, paper, config, now, marking, funds),
    }


__all__ = ["live_arms", "paper_arms"]
