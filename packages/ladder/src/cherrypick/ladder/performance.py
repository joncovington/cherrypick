"""What each arm has made with everything counted, how far it fell on the way and what it tied up. `cli
performance` for paper, `cli performance --live` for the live ledger beside its paper twin.

Read only, and no money is defined here: an arm's sums and `total` are the history tab's (`sold`), its room
and open lots the open lots tab's (`held`), and live beside its twin the arms tab's (`arms`). This adds the
path to that total, a session at a time. A session's point is what the lots sold by then made, plus what the
lots still open would net if sold at the last bid the paper loop read that session (`rules.money`, both fees
in). Live records no bid, so its lots take paper's.

`since` counts from a later day the way the arms tab counts live beside its twin: the lots sold from that day
on, and every lot open whenever it was bought.

The last point is the reading now. It is a session of its own while one is in progress, and it stands apart
from the last close when a fresher overnight bid moved the total. A session where an open lot's fund has no
bid has no total: it is counted in `unpriced`, left out of the fall, and never carried forward.

Arms share fills, so nothing is summed across them. Live and its twin are never summed either.
"""

from __future__ import annotations

from datetime import date

from cherrypick.core import calendar as _cal
from cherrypick.core import clock as _et

from cherrypick.ladder import analytics, arms, day, db, held, paper_loop, rules, sold


def _lots(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM ladder_positions ORDER BY buy_time, id")]


def _splits(conn) -> dict[str, list[tuple]]:
    """position id -> its (ex date, shares before, price before), oldest first."""
    out: dict[str, list[tuple]] = {}
    if day._has_table(conn, "ladder_lot_splits"):
        for r in conn.execute(
            "SELECT position_id, ex_date, shares_before, price_before FROM ladder_lot_splits ORDER BY ex_date"
        ):
            out.setdefault(r[0], []).append((r[1], r[2], r[3]))
    return out


def _sold_by(lot: dict, session: str) -> bool:
    return lot["status"] == "closed" and (lot["sell_session"] or "") <= session


def _worth(lot: dict, session: str, bids: dict, splits: dict) -> float | None:
    """What an open lot would net at the session's last bid, on the terms it had then: a later split changed
    the lot's shares and price, never the bid the loop had already recorded."""
    bid = bids.get((session, lot["symbol"]))
    if bid is None:
        return None
    then = next(((n, p) for ex, n, p in splits.get(lot["position_id"], []) if ex > session), None)
    shares, price = then or (lot["quantity"], lot["buy_price"])
    return rules.money(shares, price, bid)["net_pnl"]


def _point(lots: list[dict], session: str, bids: dict, splits: dict) -> dict:
    """The book at one session's close. One figure never recorded makes its sum None, never a zero."""
    nets = [x["net_pnl"] for x in lots if _sold_by(x, session)]
    held_then = [x for x in lots if x["buy_session"] <= session and not _sold_by(x, session)]
    marks = [_worth(x, session, bids, splits) for x in held_then]
    made = None if None in nets else round(sum(nets), 2) + 0.0
    open_net = None if None in marks else round(sum(marks), 2) + 0.0
    return {
        "session": session,
        "sold": made,
        "open": open_net,
        "total": None if made is None or open_net is None else round(made + open_net, 2) + 0.0,
        "cost": round(sum(-(x["entry_value"] or 0.0) for x in held_then), 2) + 0.0,
        "now": False,
    }


def _path(lots: list[dict], book: dict, bids: dict, splits: dict, window: dict, start: str | None) -> dict:
    """One book's points over the window, how far below its best total each was, and what it tied up.

    The best total starts at what the book stood at when the window opened: zero for one not begun."""
    since, closes, running = window["since"], window["closes"], window["running"]
    began = start or window["today"]
    lots = [x for x in lots if x["status"] != "closed" or x["sell_session"] >= since]
    points = [_point(lots, s, bids, splits) for s in closes if s >= max(since, began)]
    high = 0.0
    if began < since:
        before = _cal.previous_trading_day(date.fromisoformat(since)).isoformat()
        high = _point(lots, before, bids, splits)["total"]
    open_lots = [x for x in lots if x["status"] != "closed"]
    opened = book["open"]
    now = {
        "session": window["today"],
        "sold": book["sold"]["net"],
        "open": None if opened["unmarked"] else opened["net"],
        "total": book["total"],
        "cost": round(sum(-(x["entry_value"] or 0.0) for x in open_lots), 2) + 0.0,
        "now": True,
    }
    money = ("sold", "open", "total", "cost")
    closed = list(points)
    if running or not points or any(points[-1][k] != now[k] for k in money):
        points.append(now)
    for p in points:
        if p["total"] is None:
            p["below"] = None
            continue
        high = p["total"] if high is None else max(high, p["total"])
        p["below"] = round(p["total"] - high, 2) + 0.0
    deep = min((p for p in points if p["below"] is not None), key=lambda p: p["below"], default=None)
    most = max(closed, key=lambda p: p["cost"], default=None)
    return {
        "points": [{k: v for k, v in p.items() if k != "cost"} for p in points],
        # The book's own days, from its start: zero for one not begun.
        "sessions": 0 if start is None else sum(1 for s in closes if s >= max(since, began)) + running,
        "unpriced": sum(1 for p in closed if p["total"] is None),
        "fall": None
        if deep is None
        else {
            "deepest": deep["below"],
            "session": deep["session"] if deep["below"] < 0 else None,
            "now": deep["now"] and deep["below"] < 0,
            "below_now": points[-1]["below"],
        },
        "tied_up": {
            "now": now["cost"],
            "average": round(sum(p["cost"] for p in closed) / len(closed), 2) if closed else None,
            "most": most["cost"] if most else None,
            "most_session": most["session"] if most and most["cost"] else None,
        },
    }


def _window(config: dict, first: str | None, since: str | None, in_session: bool) -> dict:
    """The days read: every session over from `since` (or `first`) to now, and whether one is in progress."""
    today = _et.today_iso()
    on = date.fromisoformat(today)
    base = paper_loop.defaults(config)
    start = min(max(since or first or today, first or today), today)
    clock_now = _et.now_et().strftime("%H:%M")
    trades = _cal.is_trading_day(on)
    over = trades and clock_now >= base["session_end"]
    closes = analytics._sessions(start, today)
    return {
        "since": start,
        # The first session counted: `start` itself, or the one after it where nothing traded that day.
        "opens": closes[0] if closes else today,
        "today": today,
        "closes": [s for s in closes if s < today or over],
        "running": trades and not over and in_session and clock_now >= base["session_start"],
    }


def _at(paper, opens: list[dict]) -> dict | None:
    """When the newest price here was read: the paper loop's last, or an open lot's later overnight bid."""
    ticks = analytics.latest_marks(paper).values()
    seen = [(m["at"][:10], day._hm(m["at"]) or "") for m in ticks]
    seen += [(o["overnight"]["date"], o["overnight"]["time"] or "") for o in opens if o["overnight"]]
    return None if not seen else dict(zip(("date", "time"), max(seen), strict=True))


def _starts(conn, first: str | None, began: dict[str, str], today: str) -> tuple[list[dict], list[dict]]:
    """(the days a reader may count from, the breaks on record): the first day, each arm's own, and each day a
    rule changed."""
    breaks = db.measurement_breaks(conn) if day._has_table(conn, "measurement_breaks") else []
    if first is None:
        return [], breaks
    days = {first, *began.values(), *(b["break_date"] for b in breaks)}
    return [
        {
            "date": d,
            "arms": [a for a, on in began.items() if on == d],
            "breaks": [b["key"] for b in breaks if b["break_date"] == d],
        }
        for d in sorted(days)
        if first <= d <= today
    ], breaks


def _head(mode: str, window: dict, at: dict | None, starts: list[dict], breaks: list[dict]) -> dict:
    return {
        "ok": True,
        "mode": mode,
        "date": window["today"],
        "at": at,
        "since": window["since"],
        "sessions": len(window["closes"]) + window["running"],
        "starts": starts,
        "breaks": breaks,
    }


def _room(room: dict | None) -> dict | None:
    return None if room is None else {k: room[k] for k in ("lots", "dollars", "open")}


def _apart(a: dict, twin: str | None, opens: str) -> str | None:
    """Why an arm takes no place in the order, or None. Arms are placed only over the same days."""
    if a["arm"] == twin:
        return "twin"
    if not a["enabled"]:
        return "off"
    if a["since"] is None:
        return "not_begun"
    if a["since"] > opens:
        return "late"
    return "no_price" if a["total"] is None or a["sold"]["net"] is None else None


def _places(rows: list[dict], key) -> dict[str, int]:
    """arm -> its place, best first; arms that made the same share one."""
    made = {a["arm"]: key(a) for a in rows}
    return {arm: 1 + sum(1 for w in made.values() if w > v) for arm, v in made.items()}


def _deepest(rows: list[dict]) -> dict | None:
    """The furthest any arm but live's twin fell, and the arms that fell that far. None with none to read."""
    read = [a for a in rows if a["apart"] != "twin" and a["since"] is not None and a["fall"] is not None]
    if not read:
        return None
    low = min(a["fall"]["deepest"] for a in read)
    at = [a for a in read if a["fall"]["deepest"] == low]
    return {"arms": [a["arm"] for a in at], **{k: at[0]["fall"][k] for k in ("deepest", "session", "now")}}


def paper_performance(
    config: dict, conn, *, since: str | None = None, quotes: dict | None = None, in_session: bool = True
) -> dict:
    """Every arm that runs, holds or ever sold a lot. `rank` is by total, sold and open; `rank_sold` is the
    place its sold lots alone would give it."""
    now = held.paper_held(config, conn, quotes=quotes, in_session=in_session)
    rows, _ = sold._read(conn, None, None, None)
    lots, bids, splits = _lots(conn), analytics._session_bids(conn), _splits(conn)
    known = {a["arm"]: a for a in now["arms"]}
    names = [*known, *sorted({x["arm"] for x in lots} - set(known))]
    began = {a: d for a in names if (d := arms._since(conn, a)) is not None}
    first = min(began.values(), default=None)
    window = _window(config, first, since, in_session)
    out = []
    for arm in names:
        a = known.get(arm)
        mine = [r for r in rows if r["arm"] == arm and r["sold_session"] >= window["since"]]
        book = sold._book(mine, a["funds"] if a else [], None, False)
        start = began.get(arm)
        path = _path([x for x in lots if x["arm"] == arm], book, bids, splits, window, start)
        row = {"arm": arm, "enabled": bool(a and a["enabled"]), "since": start, **book, **path}
        row["room"] = _room(a["room"] if a else None)
        row["apart"] = _apart(row, now["twin_arm"], window["opens"])
        out.append(row)
    placed = [a for a in out if a["apart"] is None]
    by_total = _places(placed, lambda a: a["total"])
    by_sold = _places(placed, lambda a: a["sold"]["net"])
    for a in out:
        a["rank"], a["rank_sold"] = by_total.get(a["arm"]), by_sold.get(a["arm"])
    order = sorted(placed, key=lambda a: a["rank"])
    starts, breaks = _starts(conn, first, began, window["today"])
    return {
        **_head("paper", window, _at(conn, [a["open"] for a in out]), starts, breaks),
        "twin_arm": now["twin_arm"],
        "lead": None
        if len(order) < 2
        else {
            "arm": order[0]["arm"],
            "next": order[1]["arm"],
            "ahead": round(order[0]["total"] - order[1]["total"], 2) + 0.0,
        },
        "deepest": _deepest(out),
        "arms": out,
    }


def _beside(live, paper, config: dict, live_read: dict, marking: dict, bids: dict) -> dict | None:
    """The arms tab's comparison, with how far each side fell over those days and what lies between them."""
    p = day._live_params(config)
    funds = p["funds"] if p is not None else day.live_day(config, live, paper)["funds"]
    pair = arms._beside(live, paper, config, live_read, marking, funds)
    if pair is None:
        return None
    window = _window(config, pair["from"], None, marking["in_session"])
    twin = [x for x in _lots(paper) if x["arm"] == pair["twin_arm"] and x["symbol"] in pair["funds"]]
    for side, lots, conn in (("live", _lots(live), live), ("twin", twin, paper)):
        book = pair[side]
        book["fall"] = _path(lots, book, bids, _splits(conn), window, book["since"])["fall"]
    a, b = pair["live"]["total"], pair["twin"]["total"]
    return {**pair, "apart": None if a is None or b is None else round(a - b, 2) + 0.0}


def live_performance(
    config: dict,
    live,
    paper,
    *,
    since: str | None = None,
    quotes: dict | None = None,
    in_session: bool = True,
) -> dict:
    """The live ledger as one book, every lot in it whichever arm bought it, and live beside its twin. The
    comparison keeps its own days (the later of the two starts) whatever `since` asks."""
    if paper is None:
        return {"ok": False, "error": "no paper ledger: live's prices are the ones the paper loop records"}
    marking = {"quotes": quotes, "in_session": in_session}
    now = held.live_held(config, live, paper, **marking)
    first = day.live_start(live)
    window = _window(config, first, since, in_session)
    bids = analytics._session_bids(paper)
    rows = [r for r in sold._read(live, None, None, None)[0] if r["sold_session"] >= window["since"]]
    book = sold._book(rows, now["funds"], None, False)
    path = _path(_lots(live), book, bids, _splits(live), window, first)
    starts, breaks = _starts(live, first, {}, window["today"])
    return {
        **_head("live", window, _at(paper, [book["open"]]), starts, breaks),
        "arm": now["arm"],
        "first_buy": live.execute("SELECT MIN(buy_session) FROM ladder_positions").fetchone()[0],
        "book": {"since": first, **book, **path, "room": _room(now["room"])},
        "beside": _beside(live, paper, config, now, marking, bids),
    }


__all__ = ["live_performance", "paper_performance"]
