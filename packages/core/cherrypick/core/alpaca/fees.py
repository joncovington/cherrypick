"""What Alpaca charges, from its published fee schedule. The paper account charges nothing, so a paper
trade's fee is this, and `core.fees` (tastytrade's) has no part in it.

`SCHEDULE` is that document as revised on `REVISED`. When Alpaca revises it, change the table, or set
only the changed rates in the suite config's `broker.alpaca_fees` (the same keys) until you do."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from decimal import ROUND_CEILING, Decimal

SOURCE = "https://files.alpaca.markets/disclosures/library/BrokFeeSched.pdf"
REVISED = "2026-12-11"

SCHEDULE: dict = {
    "index_commission_per_contract": 0.50,
    "orf_per_contract": 0.015,
    "occ_per_contract": 0.025,
    "cat_per_share": 0.000003,  # a contract is 100
    "sec_rate_on_sales": 0.0000206,
    # Index exchange fee per contract, by root. `premium`: [at or above this price, fee], the highest
    # that applies. `quantity`: the same by contracts executed.
    "index_exchange_per_contract": {
        "SPXW": {"premium": [[0, 0.50], [1, 0.59]]},
        "SPXO": {"premium": [[0, 0.50], [1, 0.59]]},
        "SPX": {"premium": [[0, 0.57], [1, 0.66]]},
        "XSP": {"quantity": [[0, 0.0], [10, 0.07]]},
        "DJX": {"quantity": [[0, 0.0], [10, 0.07]]},
        "VIX": {"premium": [[0, 0.10], [0.11, 0.25], [1, 0.40], [2, 0.45]]},
        "VIXW": {"premium": [[0, 0.10], [0.11, 0.25], [1, 0.40], [2, 0.45]]},
    },
}


def schedule(overrides: Mapping | None = None) -> dict:
    """`SCHEDULE` with `overrides` laid over it; an unknown key raises. A root's exchange fee replaces
    that root's alone."""
    overrides = {k: v for k, v in (overrides or {}).items() if not str(k).startswith("_")}
    unknown = sorted(set(overrides) - set(SCHEDULE))
    if unknown:
        raise ValueError(f"not in Alpaca's fee schedule: {', '.join(unknown)}")
    exchange = "index_exchange_per_contract"
    return {
        **SCHEDULE,
        **overrides,
        exchange: {**SCHEDULE[exchange], **(overrides.get(exchange) or {})},
    }


def _tier(steps: Iterable, value: Decimal) -> Decimal:
    return max((Decimal(str(at)), Decimal(str(fee))) for at, fee in steps if Decimal(str(at)) <= value)[1]


def _exchange(rule: Mapping, price: Decimal, quantity: Decimal) -> Decimal:
    if "premium" in rule:
        return _tier(rule["premium"], price)
    return _tier(rule["quantity"], quantity)


def day_fees(fills: Iterable[Mapping], *, rates: Mapping | None = None) -> dict:
    """The fees on one account's fills of one day: `{commission, exchange, orf, occ, cat, sec, total}`.

    Pass the whole day's fills together: Alpaca adds each kind of fee up over the day and rounds that
    sum up to the cent, so two calls can come to a cent or so more than one. A fill is
    `execution.Broker.status`' own row: `{symbol, action, quantity, fill_price}`, an option by its
    option symbol."""
    from .orders import _OCC

    rates = SCHEDULE if rates is None else rates
    rate = {k: Decimal(str(v)) for k, v in rates.items() if not isinstance(v, Mapping)}
    sums = dict.fromkeys(("commission", "exchange", "orf", "occ", "cat", "sec"), Decimal(0))
    for fill in fills:
        quantity, price = abs(Decimal(str(fill["quantity"]))), abs(Decimal(str(fill["fill_price"])))
        option = _OCC.fullmatch(str(fill["symbol"]).strip())
        shares = quantity * 100 if option else quantity
        sums["cat"] += rate["cat_per_share"] * shares
        if str(fill["action"]).strip().lower().startswith("sell"):
            sums["sec"] += rate["sec_rate_on_sales"] * price * shares
        if not option:
            continue
        sums["orf"] += rate["orf_per_contract"] * quantity
        sums["occ"] += rate["occ_per_contract"] * quantity
        rule = rates["index_exchange_per_contract"].get(option[1])
        if rule is not None:
            sums["commission"] += rate["index_commission_per_contract"] * quantity
            sums["exchange"] += _exchange(rule, price, quantity) * quantity
    cents = {k: v.quantize(Decimal("0.01"), rounding=ROUND_CEILING) for k, v in sums.items()}
    return {**{k: float(v) for k, v in cents.items()}, "total": float(sum(cents.values()))}
