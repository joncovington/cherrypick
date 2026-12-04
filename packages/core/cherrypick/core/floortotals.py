"""A net total beside the same total without the trades that settled at a floor.

A position with a far leg that is still open at its near expiry settles there with each far leg at its
intrinsic value: a floor, not a measured close (`automations.engine.settle_position` marks the trade
`floor_settled`). Leaving those trades out is not neutral, since the ones held to expiry day skew toward
losers, so every surface that totals trades shows both figures: the whole net, which stays the headline,
and the net of the trades that were measured.

This module is the one place that decides which trade is a floor settlement (`is_floor`) and how the two
totals split. A run's trade, a ledger row and any other dict read the same way: the marker is a truthy
`floor_settled` key, and a row without it (every row recorded before the marker existed) is measured.
Pure functions over rows the caller already holds.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any

#: The key a trade or ledger row carries when it settled at a floor.
KEY = "floor_settled"


def is_floor(row: Mapping[str, Any]) -> bool:
    """True when `row` settled with a far leg at its floor; no marker or a null one reads measured."""
    return bool(row.get(KEY))


def measured(rows: Iterable[Mapping[str, Any]]) -> list:
    """The rows that were not floor-settled, in order."""
    return [r for r in rows if not is_floor(r)]


def totals(rows: Iterable[Mapping[str, Any]], net_of: Callable[[Any], float]) -> dict:
    """The net of `rows` whole and without the floor-settled ones, each counted once.

    `net_of(row)` is a row's net. Returns `trades`, `net` (every row: the headline), `floor_settled` (a
    count), `net_floor` (those rows' net) and `net_priced` (the rest, None when every row is floor-settled
    or there are none), so `net` is `net_priced + net_floor` when any row was measured. The mean of each is
    over its own rows; a mean with no rows is None.
    """
    rows = list(rows)
    whole = [net_of(r) for r in rows]
    floor = [n for r, n in zip(rows, whole, strict=True) if is_floor(r)]
    rest = [n for r, n in zip(rows, whole, strict=True) if not is_floor(r)]
    return {
        "trades": len(whole),
        "net": round(sum(whole), 2),
        "mean_net": round(sum(whole) / len(whole), 2) if whole else None,
        "floor_settled": len(floor),
        "net_floor": round(sum(floor), 2),
        "net_priced": round(sum(rest), 2) if rest else None,
        "mean_net_priced": round(sum(rest) / len(rest), 2) if rest else None,
    }
