"""cherrypick.advisor — the deterministic half of the advisor's variants (#1548).

A model proposes variants of one saved automation, and the backtest's replay tests them. This package
builds the sealed brief the model reads, by whitelist, and turns its reply into a write-once batch.

It never invokes AI and never opens a socket. The one AI touchpoint is ``scripts/advisor_variants.py``,
outside every package — the same fence that holds ``scripts/eod_narrative.py``, for the same reason:
``packages/*`` is what the trading loops import.
"""

from __future__ import annotations

__all__ = ["PACKAGE"]

PACKAGE = "advisor"
