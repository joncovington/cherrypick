"""Welch's t: two independent samples with unequal variances, and its Welch–Satterthwaite degrees of
freedom.

A module of its own, not re-exported by `cherrypick.core.stats`: study scripts import that package
directly and record its file in their version, so an edit there would mark every one of them stale.
Callers import `cherrypick.core.stats.welch`.

Labels nothing pass or fail.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from . import mean_sd


def welch_t(a: Sequence[float], b: Sequence[float]) -> dict:
    """`a` against `b`: each side's count and mean, the difference `mean_a - mean_b`, Welch's t and its
    degrees of freedom. `t` and `df` are None when a side has under two values or neither side has any
    spread."""
    a, b = [float(x) for x in a], [float(x) for x in b]
    mean_a, sd_a = mean_sd(a)
    mean_b, sd_b = mean_sd(b)
    out = {
        "n_a": len(a),
        "n_b": len(b),
        "mean_a": mean_a,
        "mean_b": mean_b,
        "diff": mean_a - mean_b if mean_a is not None and mean_b is not None else None,
        "t": None,
        "df": None,
    }
    if sd_a is None or sd_b is None:
        return out
    va, vb = sd_a**2 / len(a), sd_b**2 / len(b)
    if va + vb == 0:
        return out
    out["t"] = out["diff"] / math.sqrt(va + vb)
    out["df"] = (va + vb) ** 2 / (va**2 / (len(a) - 1) + vb**2 / (len(b) - 1))
    return out
