"""Every lot sold, and what each arm's sold and open lots come to. `cli sold` for paper, `cli sold --live`
for the live ledger, `cli sold-lot` for the price while one of them was held.

Read only. Money is signed cash for the whole lot: `entry` and `exit` make `gross`, and less `fees`,
`settlement` and `slippage` it is `net`, each stored by the loop when the lot sold. A lot belongs to the day
it sold. The open side is `held`'s own rows, so an arm's `total` is the today tab's "Total, sold and open"
while the paper loop runs. Outside its hours `held` takes a fresher overnight bid, which the today tab does
not; `overnight` then gives its day and time.

A range of days picks sold lots only. The open lots are as they are now and belong to no past range, so a
ranged read has no `open` and no `total` (owner's call). A fund narrows both sides.

Arms share fills. Lots with one `fill` were bought and sold by the same two trades, whatever each arm's size;
nothing here is summed across arms.
"""

from __future__ import annotations

from cherrypick.core import clock as _et

from cherrypick.ladder import db, held, live_db, rules
from cherrypick.ladder.day import _hm

#: Days held, both ends in; the last is past the group's own 18-day mark.
HOLD_BANDS = ((0, 0), (1, 4), (5, 18), (19, None))
PATH_POINTS = 120

_MONEY = ("entry", "exit", "gross", "fees", "settlement", "slippage", "net")


def _cost(v: float | None) -> float | None:
    return None if v is None else -float(v) + 0.0


def _row(r: dict) -> dict:
    return {
        "position_id": r["position_id"],
        "arm": r["arm"],
        "symbol": r["symbol"],
        "shares": r["quantity"],
        "fill": "|".join(str(r[k]) for k in ("symbol", "buy_time", "buy_price", "sell_time", "sell_price")),
        "buy_price": r["buy_price"],
        "bought_session": r["buy_session"],
        "bought_time": _hm(r["buy_time"]),
        "sell_price": r["sell_price"],
        "sold_session": r["sell_session"],
        "sold_time": _hm(r["sell_time"]),
        "days": r["hold_days"],
        # None where the ledger has none: live records no previous close.
        "ref_close": r["ref_close"],
        "buy_level": r["buy_level"],
        "target": r["target_price"],
        "reason": r["exit_reason"],
        "entry": r["entry_value"],
        "exit": r["exit_value"],
        "gross": r["gross_pnl"],
        "fees": _cost(r["fees"]),
        # Live only: the two fills' own fees, and whether they are the broker's or the schedule's.
        "buy_fees": _cost(r.get("buy_fees")),
        "sell_fees": _cost(r.get("sell_fees")),
        "fees_source": r.get("fees_source"),
        "settlement": _cost(r["settlement"]),
        "slippage": _cost(r["slippage"]),
        "net": r["net_pnl"],
        "net_pct": r["net_pct"],
    }


def _bands(days: list[int | None]) -> list[int]:
    known = [d for d in days if d is not None]
    return [sum(1 for d in known if d >= lo and (hi is None or d <= hi)) for lo, hi in HOLD_BANDS]


def _sold(rows: list[dict]) -> dict:
    """The rows' own sums; one unrecorded figure makes its column's sum None, never a zero."""

    def total(key: str) -> float | None:
        vals = [r[key] for r in rows]
        return None if None in vals else round(sum(vals), 2) + 0.0

    days = [r["days"] for r in rows if r["days"] is not None]
    sums = {k: total(k) for k in _MONEY}
    return {
        "lots": len(rows),
        **sums,
        "per_lot": round(sums["net"] / len(rows), 2) + 0.0 if rows and sums["net"] is not None else None,
        "bands": _bands([r["days"] for r in rows]),
        "longest_days": max(days, default=None),
        "on_schedule_fee": sum(1 for r in rows if r["fees_source"] == "modeled"),
    }


def _open(funds: list[dict]) -> dict:
    """The open lots' sums over `held`'s funds; `overnight` is the newest overnight bid among them, if any."""
    lots = [r for f in funds for r in f["lots"]]
    ages = [r["days"] for r in lots]
    late = [(f["bid_date"], f["bid_time"]) for f in funds if f["lots"] and f["source"] == "overnight"]
    return {
        **held._sums(lots),
        "bands": _bands(ages),
        "oldest_days": max(ages, default=None),
        "overnight": dict(zip(("date", "time"), max(late), strict=True)) if late else None,
    }


def _read(conn, date_from: str | None, date_to: str | None, fund: str | None) -> tuple[list[dict], list[str]]:
    """(the sold lots asked for, newest sale first; every fund the ledger ever held)."""
    sql, args = "SELECT * FROM ladder_positions WHERE status = 'closed'", []
    for clause, v in (("sell_session >= ?", date_from), ("sell_session <= ?", date_to), ("symbol = ?", fund)):
        if v is not None:
            sql += f" AND {clause}"
            args.append(v)
    rows = [_row(dict(r)) for r in conn.execute(sql + " ORDER BY sell_time DESC, id DESC", args)]
    funds = [r[0] for r in conn.execute("SELECT DISTINCT symbol FROM ladder_positions ORDER BY symbol")]
    return rows, funds


def _book(rows: list[dict], funds: list[dict], fund: str | None, ranged: bool) -> dict:
    """One arm: what it sold and, for the whole record only, what it holds now and the two together."""
    sold = _sold(rows)
    if ranged:
        return {"sold": sold, "open": None, "total": None}
    now = _open([f for f in funds if fund is None or f["symbol"] == fund])
    known = sold["net"] is not None and now["net"] is not None and not now["unmarked"]
    return {"sold": sold, "open": now, "total": round(sold["net"] + now["net"], 2) + 0.0 if known else None}


def _out(mode: str, conn, arms: list[dict], rows: list[dict], funds: list[str], **asked) -> dict:
    has_breaks = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'measurement_breaks'"
    ).fetchone()
    return {
        "ok": True,
        "mode": mode,
        "date": _et.today_iso(),
        **asked,
        "funds": funds,
        "arms": arms,
        "lots": rows,
        "breaks": db.measurement_breaks(conn) if has_breaks else [],
    }


def paper_sold(
    config: dict,
    conn,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    fund: str | None = None,
    quotes: dict | None = None,
    in_session: bool = True,
) -> dict:
    """Every arm that runs, holds or ever sold a lot, in the registry's order, and all their sold lots."""
    now = held.paper_held(config, conn, quotes=quotes, in_session=in_session)
    rows, funds = _read(conn, date_from, date_to, fund)
    ranged = date_from is not None or date_to is not None
    known = {a["arm"]: a for a in now["arms"]}
    ever = [r[0] for r in conn.execute("SELECT DISTINCT arm FROM ladder_positions ORDER BY arm")]
    arms = []
    for arm in [*known, *(a for a in ever if a not in known)]:
        a = known.get(arm)
        mine = [r for r in rows if r["arm"] == arm]
        book = _book(mine, a["funds"] if a else [], fund, ranged)
        arms.append({"arm": arm, "enabled": bool(a and a["enabled"]), **book})
    asked = {"from": date_from, "to": date_to, "fund": fund, "twin_arm": now["twin_arm"]}
    return _out("paper", conn, arms, rows, funds, **asked)


def live_sold(
    config: dict,
    live,
    paper,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    fund: str | None = None,
    quotes: dict | None = None,
    in_session: bool = True,
) -> dict:
    """The live ledger as one book, every lot in it whichever arm bought it."""
    now = held.live_held(config, live, paper, quotes=quotes, in_session=in_session)
    rows, funds = _read(live, date_from, date_to, fund)
    ranged = date_from is not None or date_to is not None
    arms = [{"arm": now["arm"], "enabled": True, **_book(rows, now["funds"], fund, ranged)}]
    asked = {"from": date_from, "to": date_to, "fund": fund, "twin_arm": None}
    return _out("live", live, arms, rows, funds, **asked)


def _thin(points: list[dict], keep: dict) -> list[dict]:
    """At most about `PATH_POINTS` of them: the first, the last, `keep`, and one in every few between."""
    step = max(1, -(-len(points) // PATH_POINTS))
    last = len(points) - 1
    return [p for i, p in enumerate(points) if i % step == 0 or i == last or p is keep]


def lot_path(conn, position_id: str, *, prices) -> dict | None:
    """The bids the paper loop recorded for the lot's fund from its buy to its sale, and the lowest; None for
    a lot this ledger never sold. `prices` is the ledger holding them: paper's own, for a live lot too. A
    live lot split while held starts at the split: a price from before it is not in the lot's terms."""
    r = conn.execute(
        "SELECT * FROM ladder_positions WHERE position_id = ? AND status = 'closed'", (position_id,)
    ).fetchone()
    if r is None:
        return None
    lot = dict(r)
    has_splits = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'ladder_lot_splits'"
    ).fetchone()
    split = (
        max((d for p, d in live_db.lot_splits(conn) if p == position_id), default=None)
        if has_splits
        else None
    )
    ticks = (
        []
        if prices is None
        else prices.execute(
            "SELECT ts, trade_date, bid FROM ladder_snapshots WHERE symbol = ? AND trade_date >= ? "
            "AND trade_date <= ? AND ts >= ? AND ts <= ? AND status = 'ok' AND bid IS NOT NULL ORDER BY ts",
            (
                lot["symbol"],
                max(lot["buy_session"], split or ""),
                lot["sell_session"],
                lot["buy_time"],
                lot["sell_time"],
            ),
        ).fetchall()
    )
    points = [{"date": d, "time": _hm(ts), "bid": float(bid)} for ts, d, bid in ticks]
    low = min(points, key=lambda p: p["bid"], default=None)
    return {
        "position_id": position_id,
        "split": split,
        "points": _thin(points, low) if low else [],
        "low": None
        if low is None
        else {
            "price": low["bid"],
            "date": low["date"],
            "time": low["time"],
            # Gross, as a mark is.
            "mark": rules.money(lot["quantity"], lot["buy_price"], low["bid"])["gross_pnl"],
        },
    }


__all__ = ["HOLD_BANDS", "live_sold", "lot_path", "paper_sold"]
