"""MEIC's VIX bands for a new study: core's `volindex.MEIC_BANDS`, the same object MEIC's loops read.

Each band is its name and the highest VIX it holds, lowest first. A study that reports or filters by
band takes them from here, so its bands are MEIC's. Studies finished before this module keep their
own copies.
"""

from __future__ import annotations

from cherrypick.core.volindex import MEIC_BANDS

__all__ = ["MEIC_BANDS"]
