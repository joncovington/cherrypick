"""One closed trade as it went: its price and its net while it was open, what it held, and the cycles of a
long that was rolled. Read only, for the console's history page.

- **Its net while it was open** is the open read's own (`openread._path`): the entry plus the mark, less the
  entry's fees and slippage. The last point is the booked net, which has the closing costs in it too.
- **Best and worst** are over the same points, the booked net among them, so neither is ever passed by how it
  ended.
- **A rolled long** is walked both ways by `rolled_from`. Each cycle is a trade of its own with its own net,
  and `together` adds the ones that have ended; the one still open has no booked net and is in no sum.
- **The day a trade closed** is the session it ended, except that a settled one counts on the day its
  settlement was booked, usually the next morning.
"""

from __future__ import annotations

from datetime import date

from . import day as day_mod
from . import openread
from .paper_loop import close_minute


def closed_on(pos: dict) -> str | None:
    """The day a closed trade counts on."""
    booked = pos.get("exit_time")
    if pos.get("exit_reason") == "settlement" and booked:
        return booked[:10]
    return pos.get("exit_session") or (booked[:10] if booked else None)


def _row(conn, sql: str, value: str | None) -> dict | None:
    r = conn.execute(sql, (value,)).fetchone() if value else None
    return None if r is None else dict(r)


def _chain(conn, pos: dict) -> list[dict]:
    """Every cycle of the same long, oldest first; the trade alone when it never rolled."""
    chain, seen = [pos], {pos["position_id"]}
    if "rolled_from" not in pos:  # a ledger from before rolls, which no loop has opened since
        return chain

    def walk(sql: str, key: str, front: bool) -> None:
        at = pos
        while True:
            at = _row(conn, sql, at.get(key))
            if at is None or at["position_id"] in seen:
                return
            seen.add(at["position_id"])
            chain.insert(0 if front else len(chain), at)

    rows = "SELECT * FROM automations_positions WHERE"
    walk(f"{rows} position_id = ?", "rolled_from", True)
    walk(f"{rows} rolled_from = ? ORDER BY id LIMIT 1", "position_id", False)
    return chain


def _end(pos: dict) -> dict | None:
    """Where the graphs finish. A settled trade ends at its expiry's close, on the price it settled at."""
    session = pos.get("exit_session")
    if not session:
        return None
    minute, spot = pos.get("exit_minute"), pos.get("exit_spot")
    if minute is None:
        minute = close_minute(date.fromisoformat(session))
    if spot is None:
        spot = pos.get("settle_price")
    return {"session": session, "minute": minute, "spot": spot, "net": pos.get("net_pnl")}


def read(conn, position_id: str, *, mark_minutes: float = 15) -> dict:
    """The closed trade `position_id`; `found` is False for one the ledger does not hold closed."""
    pos = _row(
        conn, "SELECT * FROM automations_positions WHERE position_id = ? AND status = 'closed'", position_id
    )
    if pos is None:
        return {"ok": True, "found": False}
    costs = (pos.get("entry_fees") or 0.0) + (pos.get("entry_slippage") or 0.0)
    marks = openread._marks(conn, position_id)
    path = openread._path(pos, marks, costs, openread.MISSED_MARKS * mark_minutes, _end(pos))
    nets = [p[3] for p in path["points"] if p[3] is not None]
    chain = _chain(conn, pos)
    ended = [p for p in chain if p["status"] == "closed"]
    return {
        "ok": True,
        "found": True,
        "position_id": position_id,
        "automation": pos["arm"],
        "symbol": pos["symbol"],
        "rolled": pos.get("rolled_from") is not None,
        "expiration": pos["expiration"],
        "quantity": pos["quantity"],
        "legs": day_mod._legs(pos),
        # A share, signed as cash: what it took in (+) or paid (-) at the middle price.
        "entry_price": pos.get("entry_mid"),
        "exit_price": pos.get("exit_mid"),
        "max_loss": pos.get("capital"),
        "sessions_held": len(path["sessions"]),
        # Was there any price between the entry and the close?
        "priced": any(m["value"] is not None for m in marks),
        "best": max(nets, default=None),
        "worst": min(nets, default=None),
        "path": path,
        "chain": [
            {
                "position_id": p["position_id"],
                "from": p["entry_session"],
                "closed_on": closed_on(p) if p["status"] == "closed" else None,
                "net": p.get("net_pnl") if p["status"] == "closed" else None,
            }
            for p in chain
        ],
        "together": openread._sum(p.get("net_pnl") for p in ended),
    }
