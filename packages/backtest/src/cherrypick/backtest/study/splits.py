"""One place that adjusts a share path across a split, from a committed split calendar (#1087).

**The convention, stated once.** A split's ex-date is the first session at the new share count: the
bar dated on it is already post-split. Every bar BEFORE the ex-date is restated onto the post-split
basis: prices times `for / to`, volumes times `to / for`. A forward split (`to` > `for`) lowers the old
prices; a reverse split (`to` < `for`) raises them. The newest bars are never touched, so the series
ends on the prices the market quotes today. Dividends are not adjusted here (`cherrypick.technicals`
adjusts those, and is the reference this layer is tested against); this is the split half only.

**The calendar** is `splits.csv` beside this file: public facts only (ticker, ex-date, ratio) for the
symbols the share studies read, from 2010-01-01 where the source's history for the ticker reaches (VXX
holds the three reverse splits since 2021; the older series' earlier splits are not in the table). The
calendar lists only tickers that split, so a ticker it does not hold has no splits and its path is
returned unchanged: unknown is a no-op, not an error. A ticker is matched upper-cased and trimmed, so
`aapl` finds AAPL. A split whose ex-date is
at or before the path's first bar, or after its last, changes nothing, so a calendar entry never has to
be cut to the path. A ratio that is zero or negative, a bad date, and a path out of date order or with a
repeated date are refused.

Option strikes and multipliers are out of scope: this adjusts share paths only.
The pure core (`split_factors`) takes the splits as an argument, so a test or a study can pass its own.
"""

from __future__ import annotations

import csv
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from functools import cache
from pathlib import Path

CALENDAR = Path(__file__).with_name("splits.csv")


def _check_iso(d: str) -> None:
    """Dates compare as strings, so only the zero-padded YYYY-MM-DD form is accepted."""
    if date.fromisoformat(d).isoformat() != d:
        raise ValueError(f"{d!r} is not a YYYY-MM-DD date")


@dataclass(frozen=True)
class Split:
    ticker: str
    ex_date: str  # ISO date of the first session at the new share count
    to: int  # new shares ...
    for_: int  # ... for this many old ones

    def __post_init__(self) -> None:
        _check_iso(self.ex_date)
        if self.to <= 0 or self.for_ <= 0:
            raise ValueError(
                f"{self.ticker} {self.ex_date}: split ratio {self.to}:{self.for_} is not positive"
            )


@dataclass(frozen=True)
class Bar:
    date: str  # ISO session date
    open: float
    high: float
    low: float
    close: float
    volume: float


@cache
def load_calendar(path: Path = CALENDAR) -> dict[str, tuple[Split, ...]]:
    """The calendar by ticker, each ticker's splits in date order. Refuses a row out of order, a
    repeated (ticker, ex-date) and a ratio that is not positive."""
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(line for line in fh if not line.startswith("#"))
        rows = [Split(r["ticker"], r["ex_date"], int(r["to"]), int(r["for"])) for r in reader]
    keys = [(s.ticker, s.ex_date) for s in rows]
    if keys != sorted(keys):
        raise ValueError(f"{path.name} is not sorted by ticker, then ex-date")
    if len(set(keys)) != len(keys):
        raise ValueError(f"{path.name} holds a (ticker, ex-date) twice")
    out: dict[str, list[Split]] = {}
    for s in rows:
        out.setdefault(s.ticker, []).append(s)
    return {t: tuple(v) for t, v in out.items()}


def splits_for(ticker: str, calendar: dict[str, tuple[Split, ...]] | None = None) -> tuple[Split, ...]:
    """The ticker's splits, oldest first; none for a ticker the calendar does not hold. The ticker is
    matched upper-cased and trimmed."""
    return (load_calendar() if calendar is None else calendar).get(ticker.strip().upper(), ())


def split_factors(dates: Sequence[str], splits: Sequence[Split]) -> list[float]:
    """The price factor of each session: adjusted price = raw price x factor, adjusted volume = raw
    volume / factor. A bar before a split's ex-date takes `for / to` of it; a bar on or after, none.
    `dates` are ISO sessions, strictly increasing."""
    for a, b in zip(dates, dates[1:], strict=False):
        if not a < b:
            raise ValueError(f"path dates are not strictly increasing at {a}, {b}")
    for d in dates:
        _check_iso(d)
    if not dates:
        return []
    # Newest to oldest, one running product: a split dated after the last bar is not in the path.
    pending = sorted((s for s in splits if s.ex_date <= dates[-1]), key=lambda s: s.ex_date, reverse=True)
    k = 0
    factors = [1.0] * len(dates)
    running = 1.0
    for i in range(len(dates) - 1, -1, -1):
        while k < len(pending) and pending[k].ex_date > dates[i]:
            running *= pending[k].for_ / pending[k].to
            k += 1
        factors[i] = running
    return factors


def adjust_closes(
    ticker: str,
    dates: Sequence[str],
    closes: Sequence[float],
    calendar: dict[str, tuple[Split, ...]] | None = None,
) -> list[float]:
    """A close series on the post-split basis, from the calendar's splits for `ticker`."""
    if len(dates) != len(closes):
        raise ValueError("dates and closes differ in length")
    f = split_factors(dates, splits_for(ticker, calendar))
    return [c * k for c, k in zip(closes, f, strict=True)]


def adjust_bars(
    ticker: str, bars: Sequence[Bar], calendar: dict[str, tuple[Split, ...]] | None = None
) -> list[Bar]:
    """Bars on the post-split basis: prices times the factor, volume divided by it."""
    f = split_factors([b.date for b in bars], splits_for(ticker, calendar))
    return [
        replace(b, open=b.open * k, high=b.high * k, low=b.low * k, close=b.close * k, volume=b.volume / k)
        for b, k in zip(bars, f, strict=True)
    ]
