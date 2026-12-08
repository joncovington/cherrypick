"""An arm marked whole: its closed net, each position it holds at its mark, the two together, and the
deepest the two fell below their high, from one replay so the figures reconcile (`arm_marked`).

Kept out of the pricer module (`excursions/__init__.py`, whose source `store.pricer_digest` pins):
this reads an arm, never prices one position, so a change here re-prices nothing.
"""

from __future__ import annotations

import json
from functools import partial
from typing import NamedTuple

from . import _cols, as_et, iso_et


def _has(conn, table: str, cache: dict) -> bool:
    """Whether the ledger has `table`, asked once per read: every arm of one ledger shares the answer."""
    key = ("has", table)
    if key not in cache:
        cache[key] = bool(_cols(conn, table))
    return cache[key]


class _Fall:
    """The deepest an arm's marked value fell below its running high, over the ticks it is given in
    time order. The high starts at zero, as `analysis.underwater`'s does."""

    def __init__(self) -> None:
        self.high, self.high_at, self.low = 0.0, None, 0.0
        self.deepest: dict | None = None
        self.ticks = 0
        self.last_at = None

    def add(self, value: float, at) -> None:
        self.ticks += 1
        self.last_at = at
        if value > self.high:
            self.high, self.high_at = value, iso_et(at)
        elif value - self.high < self.low:
            self.low = value - self.high
            self.deepest = {
                "depth": round(self.low, 2),
                "at": iso_et(at),
                "high": round(self.high, 2),
                "high_at": self.high_at,
            }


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
    if not _has(conn, "ladder_snapshots", cache):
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

    fall = _Fall()
    by_session: dict[str, float] = {}
    e = 0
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
        fall.add(value, at)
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
        "as_of": None if fall.last_at is None else iso_et(fall.last_at),
        "ticks": fall.ticks,
        "deepest": fall.deepest,
        "by_session": by_session,
    }


class _Held(NamedTuple):
    since: object  # aware datetime of the entry
    until: object  # aware datetime of the close; None while held


def _recorded_marked(
    conn, arm: str, closed: list[dict], positions_sql: str, marks_sql: str, at: str
) -> dict | None:
    """The arm marked whole at each position's own recorded mark: on every mark, the net of the
    positions it has closed so far plus each one it holds at its latest usable mark (gross, before
    closing costs, the basis `core.excursions` prices the position's MAE and MFE from). A position
    with no usable mark yet adds nothing until it closes, then its recorded net; `unmarked` counts
    those with none while held. A position held now with no usable mark leaves `open` and `marked`
    unknown, never a partial sum, as does one held now whose entry time cannot be read (counted held
    and unmarked); None where no position of the arm can be read. A position the read
    sold but whose times the replay cannot read still counts its recorded net in `closed` (at its exit
    where that parses, else after the last mark), so closed plus open is the read's closed net plus
    what is held. `positions_sql` gives (id, entry time, exit time, status) of the open and closed ones
    and `marks_sql` (row id, time, position id, gross at the mark or NULL where unusable) for `?` = arm
    and, after it, `?` = a JSON list of the position ids to read (`WHERE ... IN json_each`); the replay
    puts them in real time itself, since the stamps are text and offsets do not sort as text.
    """
    sold = {r["position_id"]: float(r["net_pnl"]) for r in closed if r.get("net_pnl") is not None}
    held: dict[str, _Held] = {}
    booked_only = 0  # sold with no readable entry: never held in the replay, so never "unmarked"
    unplaced = 0.0  # sold in the read at times the ledger does not say: in closed, never in the fall
    unplaced_n = 0
    held_unplaced = 0  # held now with no readable entry: no mark can be placed, so open is unknown
    for pid, entered, exited, status in conn.execute(positions_sql, (arm,)):
        since = as_et(entered)
        until = as_et(exited) if status == "closed" else None
        if status == "closed" and pid in sold and (since is None or until is None):
            if until is None:
                unplaced += sold[pid]
                unplaced_n += 1
            else:
                held[pid] = _Held(until, until)  # no entry to mark from: booked at its exit alone
                booked_only += 1
            continue
        if since is None and status == "open":
            held_unplaced += 1
            continue
        if since is None or (status == "closed" and pid not in sold):
            continue  # outside the read window
        held[pid] = _Held(since, until)
    if not (held or unplaced_n or held_unplaced):
        return None  # nothing the replay can read: not "nothing held, $0.00"
    closes = sorted((p.until, pid) for pid, p in held.items() if p.until is not None)
    mark: dict[str, float] = {}  # each position still held at its latest usable mark
    marked: set[str] = set()  # every position that had one while held
    closed_net = open_sum = 0.0
    fall = _Fall()
    e = 0

    def _flush(when) -> None:
        # To the cent: the running sum carries float residue far under one, which is no fall.
        fall.add(round(closed_net + open_sum, 2), when)

    def close_through(when, *, inclusive: bool = True, flush: bool = True) -> None:
        """Book each close before `when` (at it too, if `inclusive`; every one left, given None), valued
        as it lands: a position that closes at a loss after its last mark falls by its recorded net,
        not by its mark. Each instant is flushed once, unless `flush` is off for the caller to do it."""
        nonlocal closed_net, open_sum, e
        while e < len(closes) and (
            when is None or closes[e][0] < when or (inclusive and closes[e][0] == when)
        ):
            closed_at, pid = closes[e]
            closed_net += sold[pid]
            open_sum -= mark.pop(pid, 0.0)
            e += 1
            if flush and (e == len(closes) or closes[e][0] != closed_at):
                _flush(closed_at)

    def end_pass(when) -> None:
        """One tick for the pass at `when`: every mark of it applied, then the closes at that instant,
        then one valuation, so no tick reads a book half through its own instant."""
        nonlocal last_pass
        close_through(when, flush=False)
        _flush(when)
        last_pass = when

    pending = None  # the time of the marks read and not yet valued: one pass marks every position
    last_pass = None  # the last pass that marked anything: the strip's "as of" beside open
    stamped = sorted(
        (
            (as_et(ts), row_id, pid, gross)
            for row_id, ts, pid, gross in conn.execute(marks_sql, (arm, json.dumps(sorted(held))))
        ),
        key=lambda r: (r[0] is None, r[0], r[1]),
    )
    for when, _, pid, gross in stamped:
        p = held.get(pid)
        if when is None or p is None or when < p.since or (p.until is not None and when >= p.until):
            continue
        if pending is not None and when != pending:
            end_pass(pending)
        close_through(when, inclusive=False)  # closes between passes land as their own ticks
        pending = when
        if gross is not None:
            open_sum += float(gross) - mark.get(pid, 0.0)
            mark[pid] = float(gross)
            marked.add(pid)
    if pending is not None:
        end_pass(pending)
    close_through(None)  # closes after the last mark
    closed_net += unplaced
    now = [pid for pid, p in held.items() if p.until is None]
    readable = not held_unplaced and all(pid in mark for pid in now)
    open_value = sum(mark[pid] for pid in now) if readable else None
    return {
        "basis": f"gross_at_{at}",
        "at": at,
        "closed": round(closed_net, 2),
        "open": None if open_value is None else round(open_value, 2),
        "open_n": len(now) + held_unplaced,
        "marked": None if open_value is None else round(closed_net + open_value, 2),
        "as_of": None if last_pass is None else iso_et(last_pass),
        "ticks": fall.ticks,
        "deepest": fall.deepest,
        "unmarked": len(held) - booked_only - len(marked) + held_unplaced,
    }


#: A usable mark's gross: the entry value plus what closing would bring. Must match the per-position
#: path's SQL in `excursions._automations_path` (pinned by `PRICER_VERSION`, so it is not shared).
_USABLE_GROSS = "CASE WHEN m.usable = 1 AND m.mark_value IS NOT NULL THEN p.entry_value + m.mark_value END"


class _MarkTable(NamedTuple):
    """A ledger that records each position's own mark (`_USABLE_GROSS`): its positions table and
    exit-time column, its marks table, and the price its marks are taken at."""

    positions: str
    exit_col: str
    marks: str
    at: str


def _mark_table_marked(spec: _MarkTable, conn, arm: str, closed: list[dict], cache: dict) -> dict | None:
    """The arm marked whole from a `_MarkTable` ledger (`_recorded_marked`). None where it keeps no marks."""
    if not _has(conn, spec.marks, cache):
        return None
    return _recorded_marked(
        conn,
        arm,
        closed,
        f"SELECT position_id, entry_time, {spec.exit_col}, status FROM {spec.positions} "
        "WHERE arm = ? AND status IN ('open', 'closed')",
        f"SELECT m.id, m.ts, m.position_id, {_USABLE_GROSS} "
        f"FROM {spec.marks} m JOIN {spec.positions} p ON p.position_id = m.position_id "
        "WHERE p.arm = ? AND m.position_id IN (SELECT value FROM json_each(?))",
        spec.at,
    )


#: Automations: any defined-risk structure at mid, whatever the arm trades.
AUTOMATIONS = _MarkTable("automations_positions", "exit_time", "automations_marks", "mid")

#: The schemas whose arms are marked whole (`arm_marked`). Any other has no marked arm figures.
ARM_MARKED = {"ladder_lot": _ladder_marked, "automations_trade": partial(_mark_table_marked, AUTOMATIONS)}

#: Each marked schema's positions table, whose open rows say which arms hold something now.
_POSITIONS = {"ladder_lot": "ladder_positions", "automations_trade": AUTOMATIONS.positions}


def held_arms(conn, schema: str) -> list[str]:
    """The arms of a marked schema holding a position now, sorted; none for any other schema."""
    table = _POSITIONS.get(schema)
    if table is None or not _cols(conn, table):
        return []
    return [
        a for (a,) in conn.execute(f"SELECT DISTINCT arm FROM {table} WHERE status = 'open' ORDER BY arm")
    ]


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
