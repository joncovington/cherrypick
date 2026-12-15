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

A floor settlement is one of several ways a close can be modeled instead of read from quotes. `KINDS`
names them: `floor_settled`, `estimated` (a leg priced from a stand-in quote), `bounded` (a leg beyond
the stored band, priced at the end of its range that costs most) and `no_official_close` (a replay
settlement on the last stored spot because the store held no close) and `fee_estimated` (a live
row whose fee is the modeled schedule until the broker's figure is reconciled). `kinds` names the ones a row
carries and `totals` counts each beside the headline. Only `floor_settled` leaves `net_priced`: the
other kinds are counted, not taken out, so `net` and `net_priced` keep their definitions.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any

#: The key a trade or ledger row carries when it settled at a floor.
KEY = "floor_settled"

#: Every way a close is modeled, as the truthy key a trade or ledger row carries. New kinds are added
#: here, at the end.
KINDS = ("floor_settled", "estimated", "bounded", "no_official_close", "fee_estimated")


def is_floor(row: Mapping[str, Any]) -> bool:
    """True when `row` settled with a far leg at its floor; no marker or a null one reads measured."""
    return bool(row.get(KEY))


def kinds(row: Mapping[str, Any]) -> list[str]:
    """The modeled kinds `row` carries (a truthy key), in `KINDS` order; none for a measured close."""
    return [k for k in KINDS if row.get(k)]


def measured(rows: Iterable[Mapping[str, Any]]) -> list:
    """The rows that were not floor-settled, in order."""
    return [r for r in rows if not is_floor(r)]


def totals(rows: Iterable[Mapping[str, Any]], net_of: Callable[[Any], float]) -> dict:
    """The net of `rows` whole and without the floor-settled ones, each counted once.

    `net_of(row)` is a row's net. Returns `trades`, `net` (every row: the headline), `floor_settled` (a
    count), `net_floor` (those rows' net) and `net_priced` (the rest, None when every row is floor-settled
    or there are none), so `net` is `net_priced + net_floor` when any row was measured. The mean of each is
    over its own rows; a mean with no rows is None. `modeled` counts the rows carrying each kind in
    `KINDS` (every kind present, 0 when none; a row with two kinds counts under each).
    """
    n = n_floor = 0
    modeled = dict.fromkeys(KINDS, 0)
    net = net_floor = net_priced = 0.0
    for r in rows:
        v = net_of(r)
        n += 1
        net += v
        for k in kinds(r):
            modeled[k] += 1
        if is_floor(r):
            n_floor += 1
            net_floor += v
        else:
            net_priced += v
    n_priced = n - n_floor
    return {
        "trades": n,
        "net": round(net, 2),
        "mean_net": round(net / n, 2) if n else None,
        "floor_settled": n_floor,
        "net_floor": round(net_floor, 2),
        "net_priced": round(net_priced, 2) if n_priced else None,
        "mean_net_priced": round(net_priced / n_priced, 2) if n_priced else None,
        "modeled": modeled,
    }
