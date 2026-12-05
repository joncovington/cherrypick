"""An arm marked whole: its closed net, each position it holds at its mark, the two together, and the
deepest the two fell below their high, from one replay so the figures reconcile (`arm_marked`).

Kept out of the pricer module (`excursions/__init__.py`, whose source `store.pricer_digest` pins):
this reads an arm, never prices one position, so a change here re-prices nothing.
"""

from __future__ import annotations

from . import _cols, as_et, iso_et


def _ladder_marked(conn, arm: str, closed: list[dict]) -> dict | None:
    """The arm marked whole on every snapshot tick: the net of the lots it has sold so far plus each
    lot it holds at the fund's bid (gross, before closing costs). `closed` are the arm's sold lots in
    the read window (`core.metrics read`'s records); a lot sold in the window was held before it, so
    it is priced at the bid until its sale and counts its recorded net after. Every lot still held is
    priced now. None where the ledger keeps no snapshots."""
    if not _cols(conn, "ladder_snapshots"):
        return None
    sold = {r["position_id"]: r for r in closed if r.get("net_pnl") is not None}
    lots = []
    for pid, symbol, qty, cost, bought, status, sell_time in conn.execute(
        "SELECT position_id, symbol, quantity, buy_price, buy_time, status, sell_time FROM ladder_positions "
        "WHERE arm = ? AND status IN ('open', 'closed')",
        (arm,),
    ):
        held_from = as_et(bought)
        if held_from is None or (status == "closed" and pid not in sold):
            continue
        until = as_et(sell_time) if status == "closed" else None
        net = float(sold[pid]["net_pnl"]) if status == "closed" else None
        lots.append((held_from, until, symbol, float(qty), float(cost), net))
    if not lots:
        return None
    events = sorted(
        [(t0, 0, i) for i, (t0, *_rest) in enumerate(lots)]
        + [(t1, 1, i) for i, (_t0, t1, *_r) in enumerate(lots) if t1 is not None]
    )
    symbols = sorted({lot[2] for lot in lots})
    first = min(lot[0] for lot in lots)
    ticks = conn.execute(
        f"SELECT ts, symbol, bid FROM ladder_snapshots WHERE symbol IN ({','.join('?' * len(symbols))}) "
        "AND trade_date >= ? AND status = 'ok' AND bid IS NOT NULL ORDER BY ts, id",
        (*symbols, first.date().isoformat()),
    ).fetchall()
    bid: dict[str, float] = {}
    held: set[int] = set()
    closed_net = 0.0
    high = 0.0  # the running high starts at zero, as `analysis.underwater`'s does
    high_at: str | None = None
    deepest = None
    last_at: str | None = None
    e = 0

    def mark() -> float | None:
        value = closed_net
        for i in held:
            sym, qty, cost = lots[i][2], lots[i][3], lots[i][4]
            if sym not in bid:
                return None
            value += qty * (bid[sym] - cost)
        return value

    n = 0
    for ts, sym, price in ticks:
        at = as_et(ts)
        if at is None or at < first:
            if at is not None:
                bid[sym] = float(price)
            continue
        while e < len(events) and events[e][0] <= at:
            _, kind, i = events[e]
            if kind == 0:
                held.add(i)
            else:
                held.discard(i)
                closed_net += lots[i][5]
            e += 1
        bid[sym] = float(price)
        value = mark()
        if value is None:
            continue
        n += 1
        last_at = iso_et(at)
        if value > high:
            high, high_at = value, last_at
        if deepest is None or value - high < deepest["depth"]:
            deepest = {
                "depth": round(value - high, 2),
                "at": last_at,
                "high": round(high, 2),
                "high_at": high_at,
            }
    for _, kind, i in events[e:]:  # sales after the last tick
        if kind == 1:
            held.discard(i)
            closed_net += lots[i][5]
        else:
            held.add(i)
    now = mark()
    open_now = None if now is None else now - closed_net
    return {
        "basis": "gross_at_bid",
        "closed": round(closed_net, 2),
        "open": None if open_now is None else round(open_now, 2),
        "open_n": len(held),
        "marked": None if now is None else round(now, 2),
        "as_of": last_at,
        "ticks": n,
        "deepest": deepest if deepest is not None and deepest["depth"] < 0 else None,
    }


#: The schemas whose arms are marked whole (`arm_marked`). Any other has no marked arm figures.
ARM_MARKED = {"ladder_lot": _ladder_marked}


def arm_marked(conn, schema: str, arm: str, closed: list[dict]) -> dict | None:
    """An arm's closed net, its open positions at their marks, the two together, and the deepest the
    two fell below their high so far, from one replay so the figures reconcile. None for a schema
    that does not mark its arms whole."""
    fn = ARM_MARKED.get(schema)
    return None if fn is None else fn(conn, arm, closed)
