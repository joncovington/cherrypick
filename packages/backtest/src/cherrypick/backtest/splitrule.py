"""Where a history is cut into parts (#1772): the one rule the package's tools read a split by.

- **A split date opens the part after it.** A day before the first split is in part 0, a day on or
  after it in part 1, and so on (`part`). With one split, part 0 is the design part and part 1 the
  held-out part (`before`; `is_design` reads no split as every day design).
- **Days are compared as `YYYY-MM-DD` text**, a trade by its entry session's first ten characters
  (`session_of`). A trade with no session sorts before every split, so it is a design trade.
- **A split is fixed a share of the way through a span in calendar days** (`split_at`), rounded by
  Python's `round` (half to even). The design part's last day is the day before the split
  (`day_before`).
- **The runner's windows are closed intervals** `[first, last]`, as `settings.windows` holds them; a
  run over the whole history ends at `OPEN_END`. Two windows touch when they share a day (`overlaps`).

Pure functions of their arguments, standard library only.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta
from typing import Any, TypeVar

#: The end of a run over the whole history: past any day a store holds.
OPEN_END = "9999-12-31"

T = TypeVar("T", bound=Mapping[str, Any])


def part(day: str, splits: Sequence[str]) -> int:
    """The index of the part `day` falls in: 0 before the first split, 1 from it, and so on."""
    return sum(1 for s in splits if day >= s)


def before(day: str, split: str) -> bool:
    """Whether `day` is in the design part of a history cut once at `split`. A missing split raises
    TypeError when a day is compared (an empty list compares none); only `is_design` reads it as no
    held-out part."""
    return day < split


def is_design(day: str, split: str | None) -> bool:
    """`before`, where no split leaves every day in the design part (the placebo's reading)."""
    return split is None or before(day, split)


def session_of(trade: Mapping[str, Any]) -> str:
    """A trade's entry day, as a split reads it: its session's first ten characters, "" with none."""
    return str(trade.get("session") or "")[:10]


def design_days(days: Iterable[str], split: str) -> list[str]:
    """The days before the split, in their order."""
    return [d for d in days if before(d, split)]


def held_days(days: Iterable[str], split: str) -> list[str]:
    """The days from the split on, in their order."""
    return [d for d in days if not before(d, split)]


def design_trades(trades: Iterable[T], split: str) -> list[T]:
    """The trades entered before the split (`session_of`), in their order."""
    return [t for t in trades if before(session_of(t), split)]


def held_trades(trades: Iterable[T], split: str) -> list[T]:
    """The trades entered from the split on (`session_of`), in their order."""
    return [t for t in trades if not before(session_of(t), split)]


def split_at(first: str, last: str, share: float) -> str:
    """The day `share` of the way from `first` to `last` in calendar days: the held-out part's first."""
    a, b = date.fromisoformat(first), date.fromisoformat(last)
    return (a + timedelta(days=round((b - a).days * share))).isoformat()


def day_before(day: str) -> str:
    """The calendar day before `day`: a design part's last, given its split."""
    return (date.fromisoformat(day) - timedelta(days=1)).isoformat()


def overlaps(lo: str, hi: str, first: str, last: str) -> bool:
    """Whether the closed spans `[lo, hi]` and `[first, last]` share a day."""
    return lo <= last and hi >= first
