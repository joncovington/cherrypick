"""The ladder's shares, read lot by lot from its own ledger.

The ladder buys a name in lots and sells each on its own at its target, so the broker's trade history
cannot say which lot a sale closed: on 2026-12-08 the ladder sold its 10:46 SOXL lot ($33.03) while a
first-in-first-out reading said the 08:15 one ($34.18). The orchestrator copies the ladder's open live
lots into the snapshot (`ladder_lots`); here the broker's shares on a name, up to the ladder's count,
become one trade built from those lots, and any shares beyond it stay an ordinary shares trade.

No rule judges a ladder trade: the ladder places and moves its own sells. Its money is a mark before
fees, at the bid (what a sell to close fills against; with none, the last session's closing bid,
so named): each lot's (bid - cost) x shares, the lots adding up to the trade. `to_target` is how far
the bid must still rise for the lot's target: (target - bid) / bid.

Pure: snapshot pieces in, trade pieces out.
"""

from __future__ import annotations

from typing import Any

LADDER = "LADDER"


def _f(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def by_symbol(lots: list[dict[str, Any]] | None, account: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """{SYMBOL: open lots} held in this account. The ladder records its account masked, so a lot is this
    account's when both the broker login and the mask match. A lot with no login is the main one's."""
    login = account.get("login") or "main"
    out: dict[str, list[dict[str, Any]]] = {}
    for lot in lots or []:
        if (lot.get("login") or "main") != login:
            continue
        if lot.get("account") == account.get("account") and lot.get("symbol"):
            out.setdefault(str(lot["symbol"]).upper(), []).append(lot)
    return out


def _share_leg(legs: list[dict[str, Any]]) -> dict[str, Any] | None:
    held = [
        leg for leg in legs if leg.get("instrument_type") == "Equity" and (_f(leg.get("quantity")) or 0) > 0
    ]
    return held[0] if len(held) == 1 else None


def _part(leg: dict[str, Any], qty: float) -> dict[str, Any]:
    """The leg cut to `qty` shares: every per-position figure scaled with it."""
    whole = _f(leg.get("quantity")) or 0.0
    share = qty / whole if whole else 0.0
    out = {**leg, "quantity": qty}
    for key in ("value", "open_pl", "day_pl", "mark_doubt"):
        if _f(leg.get(key)) is not None:
            out[key] = _f(leg[key]) * share
    return out


def split(
    legs: list[dict[str, Any]], lots: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, str | None]:
    """(the legs left for the ordinary grouping, the ladder's share leg or None, a mismatch line or None).

    The ladder takes the broker's shares up to its lots' count; shares beyond it are left. A ladder
    holding more than the broker shows keeps every lot and says so."""
    leg = _share_leg(legs)
    ladder_qty = sum(_f(lot.get("quantity")) or 0.0 for lot in lots)
    if leg is None or ladder_qty <= 0:
        return legs, None, None
    broker_qty = _f(leg.get("quantity")) or 0.0
    mismatch = None
    if abs(broker_qty - ladder_qty) >= 1e-9:
        mismatch = f"broker {broker_qty:g} ≠ ladder {ladder_qty:g}"
    rest = [other for other in legs if other is not leg]
    taken = min(broker_qty, ladder_qty)
    if broker_qty > ladder_qty:
        rest.append(_part(leg, broker_qty - ladder_qty))
    return rest, _part(leg, taken), mismatch


def reading(
    lots: list[dict[str, Any]],
    leg: dict[str, Any],
    mismatch: str | None,
    closing: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The trade's `ladder` block: each lot marked at the bid, and the totals they add up to. With no bid
    on the leg (a weekend, a holiday) the mark is `closing`, the last session's closing bid the snapshot
    carries (`ladder_closing_bids`), named as such with its time."""
    bid = _f(leg.get("bid"))
    source, at = "bid", None
    if bid is None and closing and _f(closing.get("bid")):
        bid, source, at = _f(closing["bid"]), "closing bid", closing.get("at")
    rows = []
    for lot in sorted(lots, key=lambda x: (str(x.get("buy_time")), str(x.get("position_id")))):
        shares = _f(lot.get("quantity")) or 0.0
        cost, target = _f(lot.get("buy_price")), _f(lot.get("target_price"))
        rows.append(
            {
                "position_id": lot.get("position_id"),
                "bought": lot.get("buy_time"),
                "shares": shares,
                "cost": cost,
                "target": target,
                "sell": lot.get("sell"),
                "pnl": None if bid is None or cost is None else round((bid - cost) * shares, 2),
                "to_target": None if not bid or target is None else (target - bid) / bid,
            }
        )
    priced = all(r["pnl"] is not None for r in rows)
    waiting = [r for r in rows if r["to_target"] is not None]
    nearest = min(waiting, key=lambda r: r["to_target"]) if waiting else None
    return {
        "lots": rows,
        "shares": sum(r["shares"] for r in rows),
        "cost": round(sum(r["shares"] * (r["cost"] or 0.0) for r in rows), 2),
        "pnl": round(sum(r["pnl"] for r in rows), 2) if priced else None,
        "mark": bid,
        "mark_source": source,
        "mark_at": at,
        "next_target": nearest["target"] if nearest else None,
        "to_next": nearest["to_target"] if nearest else None,
        "broker_shares": _f(leg.get("quantity")) if not mismatch else None,
        "mismatch": mismatch,
    }


def as_ladder_trade(trade: dict[str, Any], block: dict[str, Any], broker_shares: float) -> dict[str, Any]:
    """An evaluated share trade made the ladder's: its basis, money and verdict from the lots, no rule."""
    block = {**block, "broker_shares": broker_shares}
    cost, pnl = block["cost"], block["pnl"]
    trade.update(
        {
            "trade_id": f"{trade['underlying']}-ladder",
            "trade_id_provisional": False,
            "merged_ids": [],
            "trade_ident": None,
            "grouped_by": "ladder",
            "shape": "ladder lots",
            "basis": "ladder",
            "kind": "debit",
            "cost": cost,
            "pnl_gross": pnl,
            "pnl_net": None,
            "fees": None,
            "capture": (pnl / cost) if pnl is not None and cost else None,
            "fired": [],
            "roll": None,
            "exit_levels": None,
            "intent_ask": None,
            "ladder": block,
            "recommendation": {
                "action": LADDER,
                "evidence": None,
                "rule": "ladder",
                "reason": "the ladder places and moves its own sells; no rule judges its lots",
                "agreeing": [],
                "conflicts": [],
            },
            "explanation": (
                f"{len(block['lots'])} ladder lot{'s' if len(block['lots']) != 1 else ''}, "
                f"{block['shares']:g} shares, ${cost:,.2f} paid; marked at the bid, before fees."
            ),
        }
    )
    return trade
