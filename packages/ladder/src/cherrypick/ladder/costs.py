"""What fees took, and whether paper fills like live. `cli costs` for paper, `cli costs --live` for the live
ledger beside its paper twin, lot by lot.

Read only, and no lot's money is worked out here: an arm's sums and `total` are the history tab's (`sold`),
and the days live and its twin are compared over are the arms tab's (`arms`). This adds three readings.

`share_pct` is the fees as a percent of the gross, None where the gross is zero or a loss.

The two sides of a fee. The live ledger keeps each side to a hundredth of a cent and a lot's fee to the
cent, so the two rounded on their own need not come to the fee. The buys are rounded once for each source and
the sales are the rest of the recorded fee: every row and every column adds up to history's fee. The sales so
carry the rounding of every lot, up to about half a cent for each.

A fill beside its twin. A live lot and the twin's are the same buy when fund, session and step agree, as
`pair_compare` pairs them. Two fills are the same at the same price, live's being the average of its order.
Where they are not, `worth` is live's recorded cash less its shares at the twin's price, above zero where live
did better: for a twin of live's size the lots' worth adds up to the difference between the two grosses.
A lot or a sale only one side has is counted and
compared with nothing, and so is a lot live restated for a split. The quote's width is the paper loop's, read
at the tick the twin filled: live records none.

Arms share fills, so nothing is summed across them. Live and its twin are never summed either.
"""

from __future__ import annotations

from cherrypick.core import clock as _et

from cherrypick.ladder import arms, day, held, live_db, live_gates, paper_loop, sold
from cherrypick.ladder.day import _hm
from cherrypick.ladder.pair_compare import _step


def _share(book: dict) -> float | None:
    gross, fees = book["gross"], book["fees"]
    return None if not gross or gross <= 0 or fees is None else round(-fees / gross * 100, 2) + 0.0


def _add(values: list) -> float | None:
    return None if None in values else round(sum(values), 2) + 0.0


def _split(rows: list[dict]) -> dict:
    """One source's fees by side, in cents that add up; None where a side was never recorded."""
    both, buys = _add([r["fees"] for r in rows]), _add([r["buy_fees"] for r in rows])
    known = both is not None and buys is not None and None not in [r["sell_fees"] for r in rows]
    return {
        "lots": len(rows),
        "buys": buys if known else None,
        "sales": round(both - buys, 2) + 0.0 if known else None,
        "both": both,
    }


def _by_source(rows: list[dict]) -> dict:
    """The sold lots' fees by who said them and by side, with their sum and the average for one lot. The
    average is kept to a tenth of a cent: a side is often under one."""
    words = {"broker": "broker", "modeled": "schedule"}
    groups: dict[str | None, list[dict]] = {}
    for r in rows:
        groups.setdefault(words.get(r["fees_source"]), []).append(r)
    parts = [{"source": s, **_split(groups[s])} for s in ("broker", "schedule", None) if s in groups]
    total = {
        "lots": len(rows),
        **{k: _add([p[k] for p in parts]) for k in ("buys", "sales", "both")},
    }
    each = None
    if rows and total["buys"] is not None and total["both"] is not None:
        both = round(total["both"] / len(rows), 3)
        buys = round(sum(r["buy_fees"] for r in rows) / len(rows), 3)
        each = {"buys": buys + 0.0, "sales": round(both - buys, 3) + 0.0, "both": both + 0.0}
    return {"sources": parts, "all": total, "each": each}


def _width(bid: float | None, ask: float | None) -> float | None:
    return None if bid is None or ask is None else round(ask - bid, 4) + 0.0


def _range(widths: list[float | None]) -> dict | None:
    """The narrowest and the widest quote of those on record."""
    known = [w for w in widths if w is not None]
    return {"low": min(known), "high": max(known)} if known else None


def _fill(lot: dict) -> dict:
    return {
        "shares": lot["quantity"],
        "buy_price": lot["buy_price"],
        "bought_time": _hm(lot["buy_time"]),
        "sell_price": lot["sell_price"],
        "sold_session": lot["sell_session"],
        "sold_time": _hm(lot["sell_time"]),
    }


def _quotes(lot: dict) -> dict:
    return {
        "buy_width": _width(lot["buy_bid"], lot["buy_ask"]),
        "sell_width": _width(lot["sell_bid"], lot["sell_ask"]),
    }


def _widths(rows: list[dict]) -> dict | None:
    return _range([r[k] for r in rows for k in ("buy_width", "sell_width")])


def _lots(conn, arm: str | None = None) -> list[dict]:
    where, args = ("", ()) if arm is None else (" WHERE arm = ?", (arm,))
    return [
        dict(r)
        for r in conn.execute(f"SELECT * FROM ladder_positions{where} ORDER BY buy_time DESC, id DESC", args)
    ]


def _key(lot: dict) -> tuple:
    return lot["buy_session"], lot["symbol"], _step(lot)


def _gap(price: float, cash: float, shares: int, twin: float, side: int) -> dict:
    """Live's price less the twin's, and what that was worth: live's recorded cash less what its shares
    come to at the twin's price. `side` is -1 for a buy."""
    return {
        "gap": round(price - twin, 4) + 0.0,
        "worth": round(cash - side * round(shares * twin, 2), 2) + 0.0,
    }


def _beside_lot(live: dict | None, twin: dict | None, restated: bool) -> dict:
    either = live or twin
    out = {
        "symbol": either["symbol"],
        "bought_session": either["buy_session"],
        "step": _step(either),
        "live": None if live is None else _fill(live),
        "twin": None if twin is None else _fill(twin),
        "split": restated,
        "buy": None,
        "sale": None,
        "worth": None,
        **(_quotes(twin) if twin is not None else {"buy_width": None, "sell_width": None}),
    }
    if live is None or twin is None or restated:
        return out
    out["buy"] = _gap(live["buy_price"], live["entry_value"], live["quantity"], twin["buy_price"], -1)
    if live["sell_price"] is not None and twin["sell_price"] is not None:
        out["sale"] = _gap(live["sell_price"], live["exit_value"], live["quantity"], twin["sell_price"], 1)
    out["worth"] = _add([f["worth"] for f in (out["buy"], out["sale"]) if f is not None])
    return out


def _fills(config: dict, live, paper, live_read: dict, marking: dict) -> dict | None:
    """Live's lots beside its twin's over the days both ran. None until both have."""
    p = day._live_params(config)
    funds = p["funds"] if p is not None else day.live_day(config, live, paper)["funds"]
    pair = arms._beside(live, paper, config, live_read, marking, funds)
    if pair is None:
        return None
    cut = pair["from"]
    funds = {*pair["funds"], *(x["symbol"] for x in _lots(live))}
    ours, theirs = _lots(live), [x for x in _lots(paper, pair["twin_arm"]) if x["symbol"] in funds]
    split = {p for p, _ in live_db.lot_splits(live)} if day._has_table(live, "ladder_lot_splits") else set()
    # Newest first, as `ours` is, so taking both from the end pairs a step bought twice in the order it was.
    waiting: dict[tuple, list[dict]] = {}
    for x in theirs:
        if x["buy_session"] >= cut:
            waiting.setdefault(_key(x), []).append(x)
    rows = []
    for x in reversed(ours):
        if x["buy_session"] >= cut:
            same = waiting.get(_key(x))
            twin = same.pop() if same else None
            rows.append((x["buy_time"], _beside_lot(x, twin, x["position_id"] in split)))
    rows += [(x["buy_time"], _beside_lot(None, x, False)) for left in waiting.values() for x in left]
    out = [r for _, r in sorted(rows, key=lambda r: (r[0], r[1]["step"]), reverse=True)]
    met = [r for r in out if r["live"] and r["twin"]]
    fills = [f for r in out for f in (r["buy"], r["sale"]) if f is not None]
    return {
        "twin_arm": pair["twin_arm"],
        "follows": pair["follows"],
        "from": cut,
        "compared": len(fills),
        "same": sum(1 for f in fills if f["gap"] == 0),
        "buys": sum(1 for r in out if r["buy"]),
        "sales": sum(1 for r in out if r["sale"]),
        "worth": round(sum(f["worth"] for f in fills), 2) + 0.0,
        "width": _widths(met),
        "live_only": sum(1 for r in out if r["twin"] is None),
        "twin_only": sum(1 for r in out if r["live"] is None),
        # Sold on one side and still open on the other: the buys compare, the sale has nothing to yet.
        "one_sold": sum(
            1
            for r in met
            if not r["split"] and (r["live"]["sell_price"] is None) != (r["twin"]["sell_price"] is None)
        ),
        "split": sum(1 for r in met if r["split"]),
        "earlier": {
            "live": sum(1 for x in ours if x["buy_session"] < cut),
            "twin": sum(1 for x in theirs if x["buy_session"] < cut),
        },
        "lots": out,
    }


def paper_costs(config: dict, conn, *, quotes: dict | None = None, in_session: bool = True) -> dict:
    """Every arm's money with its fees, and the quote at each fill of live's twin (the arm live trades by,
    where none follows it)."""
    made = sold.paper_sold(config, conn, quotes=quotes, in_session=in_session)
    rows = [{**a, "since": arms._since(conn, a["arm"]), "share_pct": _share(a["sold"])} for a in made["arms"]]
    read = [a for a in rows if a["share_pct"] is not None]
    high = max((a["share_pct"] for a in read), default=None)
    arm = (
        paper_loop.twin_arm(config)
        or str(live_gates.live_block(config).get("arm") or "").strip()
        or live_gates.DEFAULT_ARM
    )
    lots = [
        {
            "symbol": x["symbol"],
            "bought_session": x["buy_session"],
            "step": _step(x),
            **_fill(x),
            **_quotes(x),
        }
        for x in _lots(conn, arm)
    ]
    return {
        "ok": True,
        "mode": "paper",
        "date": _et.today_iso(),
        "twin_arm": made["twin_arm"],
        "since": min((a["since"] for a in rows if a["since"] is not None), default=None),
        "highest": None
        if high is None
        else {"share_pct": high, "arms": [a["arm"] for a in read if a["share_pct"] == high]},
        "arms": rows,
        "quotes": {"arm": arm, "width": _widths(lots), "lots": lots},
        "breaks": made["breaks"],
    }


def live_costs(config: dict, live, paper, *, quotes: dict | None = None, in_session: bool = True) -> dict:
    """The live ledger's money as one book, its fees by source and side, and its fills beside the twin's."""
    if paper is None:
        return {"ok": False, "error": "no paper ledger: live's prices are the ones the paper loop records"}
    marking = {"quotes": quotes, "in_session": in_session}
    made = sold.live_sold(config, live, paper, **marking)
    book = made["arms"][0]
    return {
        "ok": True,
        "mode": "live",
        "date": _et.today_iso(),
        "arm": book["arm"],
        "since": day.live_start(live),
        **{k: book[k] for k in ("sold", "open", "total")},
        "share_pct": _share(book["sold"]),
        "fees": _by_source(made["lots"]),
        "fills": _fills(config, live, paper, held.live_held(config, live, paper, **marking), marking),
        "breaks": made["breaks"],
    }


__all__ = ["live_costs", "paper_costs"]
