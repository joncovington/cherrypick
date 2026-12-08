"""An arm marked whole: its closed net, each position it holds at its mark, the two together, and the
deepest the two fell below their high, from one replay so the figures reconcile (`arm_marked`).

Kept out of the pricer module (`excursions/__init__.py`, whose source `store.pricer_digest` pins):
this reads an arm, never prices one position, so a change here re-prices nothing.
"""

from __future__ import annotations

from . import _cols, as_et, iso_et


def _ladder_ticks(conn, cache: dict) -> list[tuple]:
    """Every usable snapshot tick, (time, symbol, bid) in time order, read once per connection: the
    snapshots are per fund, so every arm reads the same ones."""
    if "ladder" not in cache:
        rows = conn.execute(
            "SELECT ts, symbol, bid FROM ladder_snapshots WHERE status = 'ok' AND bid IS NOT NULL "
            "ORDER BY ts, id"
        )
        cache["ladder"] = [(at, sym, float(bid)) for ts, sym, bid in rows if (at := as_et(ts)) is not None]
    return cache["ladder"]


def _ladder_marked(conn, arm: str, closed: list[dict], cache: dict) -> dict | None:
    """The arm marked whole on every snapshot tick: the net of the lots it has sold so far plus each
    lot it holds at the fund's bid (gross, before closing costs). `closed` are the arm's sold lots in
    the read window (`core.metrics read`'s records); a lot sold in the window was held before it, so
    it is priced at the bid until its sale and counts its recorded net after. Every lot still held is
    priced now. `by_session` is the marked value at each session's last usable tick (ET date), for a
    read that compares two arms session by session. None where the ledger keeps no snapshots."""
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
        if status == "closed" and until is None:
            continue  # sold, at a time the ledger does not say: never held open for good
        net = float(sold[pid]["net_pnl"]) if status == "closed" else None
        lots.append((held_from, until, symbol, float(qty), float(cost), net))
    if not lots:
        return None
    events = sorted(
        [(lot[0], 0, i) for i, lot in enumerate(lots)]
        + [(lot[1], 1, i) for i, lot in enumerate(lots) if lot[1] is not None]
    )
    first = min(lot[0] for lot in lots)
    # Per fund, the shares held and their cost: an arm's open value is sum(shares * bid - cost).
    shares: dict[str, float] = {}
    paid: dict[str, float] = {}
    bid: dict[str, float] = {}
    closed_net = 0.0

    def apply(kind: int, i: int) -> None:
        nonlocal closed_net
        _t0, _t1, sym, qty, cost, net = lots[i]
        sign = 1.0 if kind == 0 else -1.0
        shares[sym] = shares.get(sym, 0.0) + sign * qty
        paid[sym] = paid.get(sym, 0.0) + sign * qty * cost
        if kind == 1:
            closed_net += net

    def open_value() -> float | None:
        total = 0.0
        for sym, n in shares.items():
            if abs(n) < 1e-9:
                continue
            if sym not in bid:
                return None
            total += n * bid[sym] - paid[sym]
        return total

    high = 0.0  # the running high starts at zero, as `analysis.underwater`'s does
    high_at: str | None = None
    low = 0.0
    deepest = None
    last_at = None
    by_session: dict[str, float] = {}
    n = e = 0
    for at, sym, price in _ladder_ticks(conn, cache):
        bid[sym] = price
        if at < first:
            continue
        while e < len(events) and events[e][0] <= at:
            apply(events[e][1], events[e][2])
            e += 1
        held = open_value()
        if held is None:
            continue
        value = closed_net + held
        by_session[at.date().isoformat()] = round(value, 2)
        n += 1
        last_at = at
        if value > high:
            high, high_at = value, iso_et(at)
        elif value - high < low:
            low = value - high
            deepest = {"depth": round(low, 2), "at": iso_et(at), "high": round(high, 2), "high_at": high_at}
    for _, kind, i in events[e:]:  # sales after the last tick
        apply(kind, i)
    held = open_value()
    return {
        "basis": "gross_at_bid",
        "at": "bid",
        "closed": round(closed_net, 2),
        "open": None if held is None else round(held, 2),
        "open_n": sum(1 for lot in lots if lot[1] is None),
        "marked": None if held is None else round(closed_net + held, 2),
        "as_of": None if last_at is None else iso_et(last_at),
        "ticks": n,
        "deepest": deepest,
        "by_session": by_session,
    }


#: The schemas whose arms are marked whole (`arm_marked`). Any other has no marked arm figures.
ARM_MARKED = {"ladder_lot": _ladder_marked}


def arm_marked(
    conn, schema: str, arm: str, closed: list[dict], cache: dict | None = None, *, by_session: bool = False
) -> dict | None:
    """An arm's closed net, its open positions at their marks, the two together, and the deepest the
    two fell below their high so far, from one replay so the figures reconcile. None for a schema
    that does not mark its arms whole. `cache` shares what every arm of one ledger reads alike (the
    fund ticks) across the arms of one read. With `by_session`, also the marked value at each
    session's last usable tick (`by_session`, keyed by the session), left out otherwise so the
    metrics read does not carry a series per arm."""
    fn = ARM_MARKED.get(schema)
    if fn is None:
        return None
    out = fn(conn, arm, closed, {} if cache is None else cache)
    if out is not None and not by_session:
        out.pop("by_session", None)
    return out
