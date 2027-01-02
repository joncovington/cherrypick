"""The real account's trades as records a return on risk can be read from (`trades` verb).

One account's broker history (`account_transactions`) plus the loops' live-ledger copy (snapshot v22
`live_ledger_positions`) becomes one record per trade: where it came from, its shape and risk at
entry, its cash, its fees and how it ended. A pure function of the snapshot: no clock, no network.

Rules:
- **Origin is the ledger's word.** A fill whose order id a loop's ledger holds is that loop's, and a
  loop's trade is the loop's own position (flies built one fly from several orders sharing strikes).
  Every other fill is `hand`.
- **A hand trade is its order chain**: the opening order and every order that closes or rolls its lots,
  first in, first out per contract. An order that closes a trade's lots and opens new ones (a roll)
  keeps the new lots on that trade.
- **A loop order's fills close its own position's lots first**; every other closing row (a hand order,
  an expiry, an assignment) closes the oldest lots on the symbol. A cash-settled row with no quantity is
  shared among the lots its quantity row closed, by contracts, to the cent.
- **An assignment joins the shares to the option's trade** (`wheel.match_deliveries`): the shares it
  delivers open lots on the option's trade, and shares it takes away close their lots there, merging
  the trade that bought them.
- **Risk at entry** is the largest loss at expiry of the entry legs at the entry cash, whole-position
  dollars. Owner's calls (2026-12-13): a naked short put is cash-secured in an IRA and its Reg T
  requirement in a margin account (from the name's close on the entry day); a multi-expiry debit risks
  its debit; one rule for loop and hand trades. Otherwise an undefined risk is null with a reason.
- **Net is the broker's cash** (`gross - fees - settlement`); a row whose fees cannot be read makes it
  null. Nothing is dropped: rows outside every record land in a stated bucket.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from .premium import CASH_ONLY, _et_day, _f, _signed_qty
from .shapes import classify
from .wheel import match_deliveries

MULTIPLIER = 100.0
EPS = 1e-9
# Reg T for a short equity option: 20% of the underlying less the amount out of the money, at least
# 10% of the strike, per share.
REG_T_RATE, REG_T_FLOOR = 0.20, 0.10
SETTLEMENT_SUBTYPES = {"Expiration", "Assignment", "Exercise", *CASH_ONLY}


# --------------------------------------------------------------------------- rows
def _occ(symbol: str) -> dict[str, Any] | None:
    s = str(symbol or "")
    if len(s) < 15 or s[-9] not in "CP" or not s[-8:].isdigit() or not s[-15:-9].isdigit():
        return None
    return {"right": s[-9], "strike": int(s[-8:]) / 1000.0, "expiration": s[-15:-9]}


def _is_futures(row: dict[str, Any]) -> bool:
    sym = str(row.get("symbol") or row.get("underlying_symbol") or "")
    return sym.startswith("/") or str(row.get("instrument_type") or "").startswith("Future")


def _fee(row: dict[str, Any]) -> float | None:
    """value - net_value: the row's fees, positive; null when either is missing."""
    v, n = _f(row.get("value")), _f(row.get("net_value"))
    return None if v is None or n is None else round(v - n, 6)


def _shares_qty(row: dict[str, Any]) -> float:
    """Shares the row adds (+) or removes (-)."""
    q = abs(_f(row.get("quantity")) or 0.0)
    a = f"{row.get('action') or ''} {row.get('transaction_sub_type') or ''}"
    if "Buy" in a or "Receive" in a:
        return q
    if "Sell" in a or "Deliver" in a:
        return -q
    return 0.0


def _qty(row: dict[str, Any]) -> float:
    return _signed_qty(row) if _occ(row.get("symbol")) else _shares_qty(row)


def _ledger_index(ledger: dict[str, Any] | None) -> dict[str, tuple[str, str, str | None, str]]:
    """{order id: (loop, position key, arm, role)}."""
    out: dict[str, tuple[str, str, str | None, str]] = {}
    for loop, block in sorted((ledger or {}).items()):
        for pos in (block or {}).get("positions") or []:
            for o in pos.get("orders") or []:
                out.setdefault(
                    str(o["order_id"]), (loop, str(pos["key"]), pos.get("arm"), o.get("role") or "entry")
                )
    return out


# --------------------------------------------------------------------------- risk at entry
def _payoff(legs: list[dict[str, Any]], shares: float, cash: float, spot: float) -> float:
    total = cash + shares * spot
    for leg in legs:
        intrinsic = max(0.0, spot - leg["strike"]) if leg["right"] == "C" else max(0.0, leg["strike"] - spot)
        total += leg["quantity"] * MULTIPLIER * intrinsic
    return total


def _uncovered_short_puts(legs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Short puts beyond the long puts of the same expiry."""
    out = []
    for exp in {leg["expiration"] for leg in legs}:
        puts = [leg for leg in legs if leg["right"] == "P" and leg["expiration"] == exp]
        net = sum(leg["quantity"] for leg in puts)
        if net < 0:
            shorts = sorted((leg for leg in puts if leg["quantity"] < 0), key=lambda leg: leg["strike"])
            left = -net
            for leg in shorts:
                take = min(left, -leg["quantity"])
                if take > EPS:
                    out.append({**leg, "quantity": -take})
                left -= take
    return out


def risk_at_entry(
    legs: list[dict[str, Any]], shares: float, entry_cash: float, *, ira: bool, close: float | None
) -> tuple[float | None, str | None]:
    """(risk, reason): the most the entry can lose at expiry, whole-position dollars, or null and why."""
    if shares < -EPS:
        return None, "short shares"
    if not legs:
        return (round(-entry_cash, 2), None) if shares > EPS else (None, "no entry legs")
    if len({leg["expiration"] for leg in legs}) > 1:
        covered = all(sum(x["quantity"] for x in legs if x["right"] == leg["right"]) >= 0 for leg in legs)
        if entry_cash < 0 and covered:
            return round(-entry_cash, 2), None
        return None, "multi-expiry"
    net_calls = sum(leg["quantity"] for leg in legs if leg["right"] == "C") + shares / MULTIPLIER
    if net_calls < -EPS:
        return None, "naked short"
    naked_puts = _uncovered_short_puts(legs)
    if naked_puts and not ira:
        if close is None:
            return None, "naked short (no entry close for Reg T)"
        req = sum(
            -p["quantity"]
            * MULTIPLIER
            * max(REG_T_RATE * close - max(0.0, close - p["strike"]), REG_T_FLOOR * p["strike"])
            for p in naked_puts
        )
        return round(req, 2), None
    strikes = sorted({0.0, *(leg["strike"] for leg in legs)})
    worst = min(_payoff(legs, shares, entry_cash, s) for s in strikes + [strikes[-1] * 2 + 1])
    return round(max(0.0, -worst), 2), None


# --------------------------------------------------------------------------- the record
class _Book:
    def __init__(self) -> None:
        self.trades: dict[str, dict[str, Any]] = {}
        self.parent: dict[str, str] = {}
        self.lots: dict[str, list[list[Any]]] = defaultdict(
            list
        )  # symbol -> [[trade id, qty, unit value], ...]

    def find(self, tid: str) -> str:
        while self.parent.get(tid, tid) != tid:
            tid = self.parent[tid]
        return tid

    def merge(self, keep: str, other: str) -> None:
        keep, other = self.find(keep), self.find(other)
        if keep != other:
            self.parent[other] = keep
            self.trades[keep]["merged"].append(other)

    def trade(self, tid: str, **facts: Any) -> dict[str, Any]:
        if tid not in self.trades:
            self.trades[tid] = {
                "id": tid,
                **facts,
                "rows": [],
                "entry_rows": [],
                "merged": [],
                "unreconciled": False,
                "fees_unread": False,
            }
            self.parent[tid] = tid
        return self.trades[self.find(tid)]

    def open(self, symbol: str, tid: str, qty: float, value: float = 0.0) -> None:
        self.lots[symbol].append([tid, qty, value / abs(qty)])

    def holders(self, symbol: str, qty: float) -> dict[str, float]:
        """{trade id: contracts} of the lots a row of `qty` could close, oldest first."""
        out: dict[str, float] = {}
        for lot in self.lots[symbol]:
            if lot[1] * qty < 0:
                tid = self.find(lot[0])
                out[tid] = out.get(tid, 0.0) + abs(lot[1])
        return out

    def symbols(self, tid: str) -> set[str]:
        return {s for s, lots in self.lots.items() if any(self.find(lot[0]) == tid for lot in lots)}

    def close(
        self, symbol: str, qty: float, prefer: str | None = None, opened_for: list[float] | None = None
    ) -> list[tuple[str, float]]:
        """Close `qty` (signed, the row's) against lots of the other sign: `prefer`'s first, then oldest.
        Returns [(trade id, contracts closed)]; what no lot covers is ("", left). `opened_for` collects the
        signed cash each part was opened for, in the same order."""
        lots = self.lots[symbol]
        order = sorted(
            range(len(lots)), key=lambda i: (self.find(lots[i][0]) != prefer if prefer else False, i)
        )
        left, out = abs(qty), []
        for i in order:
            lot = lots[i]
            if left <= EPS:
                break
            if lot[1] * qty >= 0 or abs(lot[1]) <= EPS:
                continue
            take = min(left, abs(lot[1]))
            lot[1] += take if lot[1] < 0 else -take
            left -= take
            out.append((self.find(lot[0]), take))
            if opened_for is not None:
                opened_for.append(lot[2] * take)
        self.lots[symbol] = [lot for lot in lots if abs(lot[1]) > EPS]
        if left > EPS:
            out.append(("", left))
        return out


def _split(row: dict[str, Any], parts: list[tuple[str, float]]) -> list[tuple[str, float, float | None]]:
    """[(trade id, value, fee)]: the row's value and fees shared by contracts, summing to the cent."""
    v, fee = _f(row.get("value")) or 0.0, _fee(row)
    if len(parts) == 1:
        return [(parts[0][0], v, fee)]  # whole, unrounded: the broker states some values past the cent
    total = sum(q for _, q in parts) or 1.0
    out, v_left, f_left = [], v, fee
    for i, (tid, q) in enumerate(parts):
        if i == len(parts) - 1:
            out.append((tid, round(v_left, 2), None if fee is None else round(f_left, 2)))
        else:
            pv = round(v * q / total, 2)
            pf = None if fee is None else round(fee * q / total, 2)
            v_left -= pv
            if fee is not None:
                f_left -= pf
            out.append((tid, pv, pf))
    return out


def _whose(book: _Book, group: list[dict[str, Any]]) -> tuple[dict[str, str], set[str]]:
    """({contract: the trade an order closes it for}, the trades it cannot be told between). The trade most of
    the order's contracts belong to is the one it closes; trades alike in every contract go oldest first. A
    contract closed in full needs no choice."""
    wanted: dict[str, float] = {}
    for r in group:
        wanted[r["symbol"]] = wanted.get(r["symbol"], 0.0) + _qty(r)
    holders = {sym: book.holders(sym, q) for sym, q in wanted.items()}
    reach: dict[str, int] = {}
    for held in holders.values():
        for t in held:
            reach[t] = reach.get(t, 0) + 1
    chosen: dict[str, str] = {}
    doubtful: set[str] = set()
    for sym, held in holders.items():
        if len(held) < 2 or sum(held.values()) <= abs(wanted[sym]) + EPS:
            continue
        most = max(reach[t] for t in held)
        best = [t for t in book.trades if t in held and reach[t] == most]  # oldest first
        alike = len({frozenset(book.symbols(t)) for t in held}) == 1
        enough = held[best[0]] >= abs(wanted[sym]) - EPS or len(held) == 2
        if alike or (len(best) == 1 and enough):
            chosen[sym] = best[0]
        else:
            doubtful |= set(held)
    return chosen, doubtful


def _mark(unclear: dict[str, dict[str, str]], trades: Any, why: str, day: str) -> None:
    for t in trades:
        unclear.setdefault(t, {"why": why, "from": day})


def build(
    rows: list[dict[str, Any]],
    ledger: dict[str, Any] | None,
    *,
    account: str,
    ira: bool,
    entry_closes: dict[str, dict[str, float]] | None = None,
    own_legs: bool = False,
) -> dict[str, Any]:
    """{records, buckets, history_from, rolls, unclear, closing_from, options_ended, contracts_ended}: one
    account's history as trade records, the last five for the audit alone.

    `own_legs` is the audit's reading, never the stored records': an order closing a contract two trades
    hold closes the lots of the trade whose other legs it closes too, not the oldest. An
    assignment's shares are the trade's whose option it took. Trades holding the same contracts go oldest
    first. Where nothing else says whose it was, or one order rolled two trades at once, the trades are named
    in `unclear`.

    `rolls` is each trade a hand order closed lots of while opening new ones: the day and the gross P&L of
    those lots, null when the history does not hold all of their openings. `closing_from` is the day each
    trade first closed anything, `options_ended` the day the last option of one that holds none was closed,
    `contracts_ended` the day each contract a trade no longer holds was last closed."""
    index = _ledger_index(ledger)
    book = _Book()
    buckets = {
        "futures": {"rows": 0, "value": 0.0},
        "money_movements": {"rows": 0, "value": 0.0},
        "unreconciled": {"rows": 0, "value": 0.0},
    }
    rows = sorted(rows or [], key=lambda r: (str(r.get("executed_at") or ""), str(r.get("id") or "")))
    history_from = str(_et_day(rows[0].get("executed_at"))) if rows else None

    kept = [0.0]  # every amount placed, exact: what `check_sum` holds against the history

    def put(tid: str, row: dict[str, Any], value: float, fee: float | None, *, entry: bool = False) -> None:
        kept[0] += value
        if not tid:
            buckets["unreconciled"]["rows"] += 1
            buckets["unreconciled"]["value"] += value
            return
        t = book.trade(tid)
        t["rows"].append(
            {
                "value": value,
                "fee": fee,
                "settle": row.get("transaction_sub_type") in SETTLEMENT_SUBTYPES,
                "day": str(_et_day(row.get("executed_at"))),
                "sub": row.get("transaction_sub_type"),
            }
        )
        if fee is None:
            t["fees_unread"] = True
        if entry:
            t["entry_rows"].append(row)

    # Assignment and exercise rows matched to the share rows they move.
    option_moves = [
        r
        for r in rows
        if _occ(r.get("symbol")) and r.get("transaction_sub_type") in ("Assignment", "Exercise")
    ]
    share_moves = [
        r
        for r in rows
        if r.get("transaction_type") == "Receive Deliver"
        and not _occ(r.get("symbol"))
        and not _is_futures(r)
        and r.get("transaction_sub_type") not in SETTLEMENT_SUBTYPES | {"Expiration"}
        and r.get("instrument_type") == "Equity"
    ]
    pairs, _, _ = match_deliveries(option_moves, share_moves)
    delivered_by = {id(sh): opt for opt, sh in pairs}
    closed_by_row: dict[int, list[tuple[str, float]]] = {}

    if own_legs:  # an option and the shares it moved book together: the option says whose they are
        for opt, sh in pairs:
            i, j = (next(n for n, r in enumerate(rows) if r is x) for x in (opt, sh))
            if j < i:
                rows.insert(i, rows.pop(j))

    groups: list[list[dict[str, Any]]] = []
    by_order: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        oid = r.get("order_id")
        if oid is None:
            groups.append([r])
        elif str(oid) in by_order:
            by_order[str(oid)].append(r)
        else:
            by_order[str(oid)] = [r]
            groups.append(by_order[str(oid)])

    cash_rows: list[dict[str, Any]] = []
    rolls: list[dict[str, Any]] = []
    unclear: dict[str, dict[str, str]] = {}
    option_closed: dict[str, dict[str, str]] = defaultdict(dict)  # {trade: {contract: day}}
    closing_from: dict[str, str] = {}
    for group in groups:
        head = group[0]
        if head.get("transaction_type") == "Money Movement" or not head.get("symbol"):
            for r in group:
                buckets["money_movements"]["rows"] += 1
                buckets["money_movements"]["value"] += _f(r.get("value")) or 0.0
            continue
        if any(_is_futures(r) for r in group):
            for r in group:
                buckets["futures"]["rows"] += 1
                buckets["futures"]["value"] += _f(r.get("value")) or 0.0
            continue
        oid = str(head["order_id"]) if head.get("order_id") is not None else None
        loop = index.get(oid) if oid else None
        own = None
        if loop:
            own = f"{loop[0]}:{loop[1]}"
            book.trade(own, account=account, origin=loop[0], position=loop[1], arm=loop[2])
        # Close first, so a roll's new legs land on the trade it closed.
        closed_into: list[str] = []
        opening: list[dict[str, Any]] = []
        closed_pnl: dict[str, float] = {}
        unmatched = False
        # An assignment's shares are the trade's whose option it took, when that trade holds them.
        took_from = {t: n for r in group for t, n in closed_by_row.get(id(delivered_by.get(id(r))), ()) if t}
        given = book.find(next(iter(took_from))) if took_from else None
        named = given and book.holders(head["symbol"], _qty(head)).get(given, 0.0) >= abs(_qty(head)) - EPS
        chosen, doubtful = _whose(book, group) if own_legs and not own and not named else ({}, set())
        if doubtful:
            day = str(_et_day(head.get("executed_at")))
            _mark(unclear, doubtful, "a contract two trades held was closed for one", day)
        for r in group:
            if r.get("transaction_sub_type") in CASH_ONLY:
                cash_rows.append(r)
                continue
            sym, q = r["symbol"], _qty(r)
            opt = delivered_by.get(id(r))
            if abs(q) <= EPS:
                put("", r, _f(r.get("value")) or 0.0, _fee(r))
                continue
            closes_lots = any(lot[1] * q < 0 for lot in book.lots[sym])
            if closes_lots:
                opened_for: list[float] = []
                parts = book.close(
                    sym,
                    q,
                    opened_for=opened_for,
                    prefer=own or chosen.get(sym) or given,
                )
                closed_by_row[id(r)] = parts
                unmatched |= not all(t for t, _ in parts)
                unit = (_f(r.get("value")) or 0.0) / abs(q)
                for (t, take), cash in zip(parts, opened_for, strict=False):
                    closed_pnl[t] = closed_pnl.get(t, 0.0) + cash + unit * take
                    closing_from.setdefault(t, str(_et_day(r.get("executed_at"))))
                    if _occ(sym):
                        option_closed[t][sym] = str(_et_day(r.get("executed_at")))
                if opt is not None and id(opt) in closed_by_row:
                    target = next((t for t, _ in closed_by_row[id(opt)] if t), None)
                    if len(took_from) > 1:
                        day = str(_et_day(r.get("executed_at")))
                        _mark(unclear, took_from, "one assignment took the shares of two trades", day)
                    for t, _ in parts:
                        if t and target:
                            book.merge(target, t)
                for t, _ in parts:
                    if t and t not in closed_into:
                        closed_into.append(t)
                for tid, v, fee in _split(r, parts):
                    put(tid, r, v, fee)  # a part no lot covers ("") lands in `unreconciled`
            elif opt is not None and id(opt) in closed_by_row:
                target = next((t for t, _ in closed_by_row[id(opt)] if t), None)
                if len(took_from) > 1:
                    day = str(_et_day(r.get("executed_at")))
                    _mark(unclear, took_from, "one assignment delivered the shares of two trades", day)
                if target:
                    book.open(sym, target, q, _f(r.get("value")) or 0.0)
                    put(target, r, _f(r.get("value")) or 0.0, _fee(r))
                else:
                    put("", r, _f(r.get("value")) or 0.0, _fee(r))
            elif (
                r.get("transaction_type") == "Trade"
                and str(r.get("action") or "").endswith("to Open")
                or (r.get("transaction_type") == "Trade" and not _occ(sym) and q > 0)
            ):
                opening.append(r)
            else:
                # A closing row with nothing open to close: the history entered mid-position.
                closed_by_row[id(r)] = [("", abs(q))]
                unmatched = True
                put("", r, _f(r.get("value")) or 0.0, _fee(r))
        if not opening:
            continue
        if own:
            tid = own
        elif closed_into:
            tid = book.find(closed_into[0])
            day = str(_et_day(head.get("executed_at")))
            for t in [*closed_into, *sorted(doubtful - set(closed_into))]:
                unknown = unmatched or doubtful
                pnl = None if unknown else round(closed_pnl[t], 2)
                rolls.append({"trade": t, "order_id": oid, "day": day, "closed_pnl_gross": pnl})
            if len(closed_into) > 1:
                _mark(unclear, closed_into, "one order rolled two trades at once", day)
        else:
            tid = f"hand:{account}:{oid or head.get('id')}"
            book.trade(tid, account=account, origin="hand", position=None, arm=None)
        entry = own is not None and loop[3] == "entry" or tid.startswith("hand:") and not closed_into
        for r in opening:
            book.open(r["symbol"], tid, _qty(r), _f(r.get("value")) or 0.0)
            put(
                tid,
                r,
                _f(r.get("value")) or 0.0,
                _fee(r),
                entry=entry and not book.trades[book.find(tid)].get("entry_closed"),
            )
        if own is None and not closed_into:
            book.trades[tid]["entry_closed"] = True

    # Cash-settled rows: shared among the lots their quantity row closed (same symbol, same day).
    closings: dict[tuple[str, str], list[tuple[str, float]]] = defaultdict(list)
    for r in rows:
        if (
            id(r) in closed_by_row
            and r.get("transaction_sub_type") not in CASH_ONLY
            and r.get("order_id") is None
        ):
            closings[(r["symbol"], str(_et_day(r.get("executed_at"))))] += closed_by_row[id(r)]
    for r in cash_rows:
        parts = closings.get((r["symbol"], str(_et_day(r.get("executed_at")))))
        if not parts:
            put("", r, _f(r.get("value")) or 0.0, _fee(r))
            continue
        for tid, v, fee in _split(r, parts):
            put(tid, r, v, fee)

    still_open = {book.find(lot[0]) for lots in book.lots.values() for lot in lots if abs(lot[1]) > EPS}
    records = []
    for tid, t in book.trades.items():
        if book.find(tid) != tid:
            continue
        for other in t["merged"]:
            o = book.trades[other]
            t["rows"] += o["rows"]
            t["fees_unread"] |= o["fees_unread"]
        records.append(_record(t, tid in still_open, ira=ira, entry_closes=entry_closes or {}))
    records.sort(key=lambda rec: (rec["opened"] or "", rec["id"]))
    for b in buckets.values():
        b["value"] = round(b["value"], 2)
    return {
        "account": account,
        "history_from": history_from,
        "records": records,
        "rolls": [{**r, "trade": book.find(r["trade"])} for r in rolls],
        "unclear": {book.find(t): why for t, why in unclear.items()},
        "closing_from": {t: day for t, day in closing_from.items() if book.find(t) == t},
        "options_ended": {
            t: max(days.values())
            for t, days in option_closed.items()
            if book.find(t) == t and not any(_occ(x) for x in book.symbols(t))
        },
        "contracts_ended": {
            t: {" ".join(x.split()): day for x, day in days.items() if x not in book.symbols(t)}
            for t, days in option_closed.items()
            if book.find(t) == t
        },
        "buckets": buckets,
        "kept": kept[0],
    }


def _record(
    t: dict[str, Any], held: bool, *, ira: bool, entry_closes: dict[str, dict[str, float]]
) -> dict[str, Any]:
    legs, shares, name = [], 0.0, None
    for r in t["entry_rows"]:
        leg = _occ(r.get("symbol"))
        name = name or r.get("underlying_symbol") or str(r.get("symbol") or "").split(" ")[0]
        if leg:
            legs.append({**leg, "quantity": _signed_qty(r)})
        else:
            shares += _shares_qty(r)
    entry_cash = round(sum(_f(r.get("value")) or 0.0 for r in t["entry_rows"]), 2)
    opened = min((x["day"] for x in t["rows"]), default=None)
    if t["entry_rows"]:
        opened = str(_et_day(t["entry_rows"][0].get("executed_at")))
    shape = classify(legs, -entry_cash) if legs else ("shares" if shares else None)
    close = (entry_closes.get(name) or {}).get(opened) if name and opened else None
    risk, reason = (
        risk_at_entry(legs, shares, entry_cash, ira=ira, close=close)
        if t["entry_rows"]
        else (None, "no entry in history")
    )
    gross = round(sum(x["value"] for x in t["rows"]), 2)
    fees = None if t["fees_unread"] else round(sum(x["fee"] for x in t["rows"] if not x["settle"]), 2)
    settlement = None if t["fees_unread"] else round(sum(x["fee"] for x in t["rows"] if x["settle"]), 2)
    closed = not held and bool(t["entry_rows"])
    net = round(gross - fees - settlement, 2) if closed and fees is not None else None
    last = max(t["rows"], key=lambda x: x["day"]) if t["rows"] else None
    ended = None
    if closed and last:
        ended = {"Expiration": "expired", "Assignment": "assigned", "Exercise": "exercised"}.get(
            last["sub"], "cash settled" if last["sub"] in CASH_ONLY else "closed"
        )
    return {
        "id": t["id"],
        "account": t.get("account"),
        "origin": t.get("origin"),
        "position": t.get("position"),
        "arm": t.get("arm"),
        "underlying": name,
        "opened": opened,
        "closed": last["day"] if closed and last else None,
        "status": "closed" if closed else ("unreconciled" if not t["entry_rows"] else "open"),
        "entry_legs": legs,
        "entry_shares": shares or None,
        "shape": shape,
        "entry_cash": entry_cash,
        "kind": "credit" if entry_cash > 0 else "debit",
        "risk": risk,
        "risk_reason": reason,
        "gross": gross,
        "fees": fees,
        "settlement": settlement,
        "net": net,
        "return_on_risk": round(net / risk, 4) if net is not None and risk else None,
        "ended": ended,
        "merged": sorted(t["merged"]),
    }


# --------------------------------------------------------------------------- totals
def totals(records: list[dict[str, Any]], *, year: str | None = None) -> dict[str, Any]:
    """Closed trades by origin and by shape, by closing day within `year`."""

    def group(key: str) -> dict[str, Any]:
        out: dict[str, dict[str, Any]] = {}
        for r in records:
            if r["status"] != "closed" or (year and not str(r["closed"] or "").startswith(year)):
                continue
            g = out.setdefault(
                r[key] or "?",
                {
                    "trades": 0,
                    "gross": 0.0,
                    "fees": 0.0,
                    "settlement": 0.0,
                    "net": 0.0,
                    "risk_trades": 0,
                    "risk": 0.0,
                    "risk_net": 0.0,
                    "null_net": False,
                },
            )
            g["trades"] += 1
            g["gross"] += r["gross"]
            if r["net"] is None:
                g["null_net"] = True
            else:
                g["fees"] += r["fees"]
                g["settlement"] += r["settlement"]
                g["net"] += r["net"]
                if r["risk"]:
                    g["risk_trades"] += 1
                    g["risk"] += r["risk"]
                    g["risk_net"] += r["net"]
        for g in out.values():
            null = g.pop("null_net")
            for k in ("gross", "fees", "settlement", "net", "risk"):
                g[k] = round(g[k], 2)
            rn = g.pop("risk_net")
            g["return_on_risk"] = None if null or not g["risk"] else round(rn / g["risk"], 4)
            if null:
                g["net"] = None
        return dict(sorted(out.items(), key=lambda kv: (kv[1]["net"] is None, kv[1]["net"] or 0)))

    return {"by_origin": group("origin"), "by_shape": group("shape")}


def check_sum(rows: list[dict[str, Any]], built: dict[str, Any]) -> float:
    """Every amount placed in a record or a bucket less every history row's value, to the cent: zero
    when nothing was dropped. Exact amounts, so a record's rounding to the cent is not counted."""
    total = sum(_f(r.get("value")) or 0.0 for r in rows or [])
    placed = (
        built["kept"] + built["buckets"]["futures"]["value"] + built["buckets"]["money_movements"]["value"]
    )
    return round(placed - total, 2)


# --------------------------------------------------------------------------- the snapshot
def _account_kinds(snapshot: dict[str, Any]) -> dict[str, bool]:
    """{account key: is an IRA} from the positions' account records."""
    accounts = ((snapshot.get("positions") or {}).get("accounts")) or []
    return {
        a.get("account_key"): "IRA" in str((a.get("account_type") or {}).get("type_name") or "")
        for a in accounts
        if a.get("account_key")
    }


def from_snapshot(snapshot: dict[str, Any], *, own_legs: bool = False) -> dict[str, Any]:
    """{accounts: {key: built or {error}}, ledger_copy: bool}: every account's records from one snapshot.
    `own_legs` as `build` has it."""
    ledger = snapshot.get("live_ledger_positions")
    ledger_errors = [
        f"{loop}: {block.get('error')}"
        for loop, block in sorted((ledger or {}).items())
        if (block or {}).get("error")
    ]
    if snapshot.get("live_ledger_positions_error"):
        ledger_errors.append(str(snapshot["live_ledger_positions_error"]))
    histories: dict[str, tuple[list | None, str | None]] = {}
    if snapshot.get("history_account"):
        histories[snapshot["history_account"]] = (
            snapshot.get("account_transactions"),
            snapshot.get("account_transactions_error"),
        )
    for key, block in sorted((snapshot.get("accounts_history") or {}).items()):
        histories[key] = (
            (block or {}).get("account_transactions"),
            (block or {}).get("account_transactions_error"),
        )
    kinds = _account_kinds(snapshot)
    out: dict[str, Any] = {}
    for key, (rows, error) in histories.items():
        if error or rows is None:
            out[key] = {"error": f"no account history: {error or 'not read'}"}
            continue
        built = build(
            rows,
            ledger,
            account=key,
            ira=kinds.get(key, False),
            entry_closes=snapshot.get("entry_closes"),
            own_legs=own_legs,
        )
        built["ira"] = kinds.get(key, False)
        built["check"] = check_sum(rows, built)
        built["ledger_errors"] = ledger_errors
        out[key] = built
    return {"accounts": out, "ledger_copy": ledger is not None}


# --------------------------------------------------------------------------- the store
ENTRY_FIELDS = (
    "id",
    "account",
    "origin",
    "position",
    "arm",
    "underlying",
    "opened",
    "entry_legs",
    "entry_shares",
    "shape",
    "entry_cash",
    "kind",
    "risk",
    "risk_reason",
)
OUTCOME_FIELDS = ("closed", "gross", "fees", "settlement", "net", "return_on_risk", "ended", "merged")


def record(store: dict[str, Any], built: dict[str, Any]) -> dict[str, int]:
    """Add what the store lacks: a record's entry facts once, its outcome once when it closes. Never
    rewrites; a derivation that differs from what is stored is counted in `differs`."""
    stored = store.setdefault("records", {})
    counts = {"added": 0, "closed": 0, "differs": 0}
    for acct in built["accounts"].values():
        if "error" in acct or acct.get("ledger_errors"):
            continue
        for rec in acct["records"]:
            entry = {k: rec[k] for k in ENTRY_FIELDS}
            outcome = {k: rec[k] for k in OUTCOME_FIELDS} if rec["status"] == "closed" else None
            have = stored.get(rec["id"])
            if have is None:
                stored[rec["id"]] = {"entry": entry, "outcome": outcome}
                counts["added"] += 1
                continue
            if have["entry"] != entry:
                counts["differs"] += 1
            if outcome is not None:
                if have.get("outcome") is None:
                    have["outcome"] = outcome
                    counts["closed"] += 1
                elif have["outcome"] != outcome:
                    counts["differs"] += 1
    store["differs"] = store.get("differs", 0) + counts["differs"]
    return counts


def report(built: dict[str, Any], *, year: str | None) -> dict[str, Any]:
    """The `trades` verb's output: totals by origin and shape, and each account's buckets."""
    records = [r for a in built["accounts"].values() if "records" in a for r in a["records"]]
    accounts = {}
    for key, a in built["accounts"].items():
        last4 = str(key)[-4:]
        if "error" in a:
            accounts[f"****{last4}"] = {"error": a["error"]}
            continue
        accounts[f"****{last4}"] = {
            "ira": a["ira"],
            "history_from": a["history_from"],
            "records": len(a["records"]),
            "open": sum(1 for r in a["records"] if r["status"] == "open"),
            "unreconciled": a["buckets"]["unreconciled"],
            "futures": a["buckets"]["futures"],
            "money_movements": a["buckets"]["money_movements"],
            "unaccounted": a["check"],
            "ledger_errors": a["ledger_errors"],
        }
    return {"net_basis": "broker cash", "year": year, "accounts": accounts, **totals(records, year=year)}
