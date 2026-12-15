"""MEIC's VIX bands for a new study: core's `volindex.MEIC_BANDS`, the same object MEIC's loops read.

Each band is its name and the highest VIX it holds, lowest first. A study that reports or filters by
band takes them from here, so its bands are MEIC's. Studies finished before this module keep their
own copies.

A trade is tagged by the last VIX close before its entry session (`prior_closes`, then `band_of`):
what was known when it was entered, never the day's own close. The long run beside a result and
Compare's band card both tag this way.
"""

from __future__ import annotations

import bisect

from cherrypick.core.volindex import MEIC_BANDS

__all__ = ["MEIC_BANDS", "NO_PRIOR", "NO_VIX", "band_of", "prior_closes"]

#: The group for a trade entered before the VIX series' first close, so the groups add up.
NO_PRIOR = "no prior close"
NO_VIX = "no Cboe VIX history in the market files"


def prior_closes(series: dict[str, float], sessions: set[str]) -> dict[str, float | None]:
    """Each session's last VIX close strictly before it (`volindex.before(series, s, 1)`), by bisection
    over the sorted dates: what was known at an entry that day."""
    days = sorted(series)
    out: dict[str, float | None] = {}
    for s in sessions:
        i = bisect.bisect_left(days, s)
        out[s] = series[days[i - 1]] if i > 0 else None
    return out


def band_of(v: float) -> str:
    """The band a VIX close falls in: the first whose top it does not exceed."""
    for name, top in MEIC_BANDS:
        if v <= top:
            return name
    return MEIC_BANDS[-1][0]
