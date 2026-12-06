"""The long run beside the verdict (#1770): each arm's trades year by year, reported and never judged.

A result judges its declared parts; nothing in it says how the rule did in each year, or in a falling
market against a rising one. `long_run` gives, per arm, one row a year from the first trade read to the
last: the sessions it traded, its net, its worst drawdown inside the year, and the market that year in
words; then one row for the whole run. It changes no verdict.

**Only what the verdict read.** The rows are cut to the parts each arm's verdict read
(`reported.only_read`), so a holdout left unread by a failed design never shows here; `left_out` names
the parts that were not, so the table can say where it stops.

**The sessions it covers.** A daily same-day rule reaches the earliest years only on the weekdays that
had an expiry then. Each year says which weekdays the arm traded ("every day", or the days by name),
from which month in its first year, and to which day in its last.

**The market in words** (the user's rule, 2026-12-05): rising, falling or flat from SPY's return over
the year (from the last close before it; beyond 5% either way), and calm or volatile from the year's
mean VIX close (under 16, over 22). Both are read from stores already on this machine (the stock
history's daily bars, the Cboe VIX file); a year either cannot read says nothing rather than a guess.

**Drawdown** is the worst fall of the year's running net from its high, the running sum starting at
zero (`core.killcriteria.drawdown_and_streak`), over the arm's trades in entry order, as a negative
dollar figure. The whole-run row's is over every trade read.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from datetime import date
from statistics import fmean

from cherrypick.core import home, killcriteria, volindex

from . import reported as kit_reported
from .rule import NOT_READ

#: SPY's return over a year beyond which it is rising or falling.
TREND = 0.05
#: The year's mean VIX close under which it is calm, and over which it is volatile.
CALM, VOLATILE = 16.0, 22.0
MARKET = "SPY"
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def market_closes(symbol: str = MARKET) -> dict[str, float]:
    """`symbol`'s daily closes by ISO session from the stock history, read-only; empty without it."""
    db = home.data_dir("technicals") / "history.db"
    if not db.exists():
        return {}
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT date, close FROM bars WHERE symbol = ? ORDER BY date", (symbol,)
        ).fetchall()
    except sqlite3.Error:
        return {}
    finally:
        conn.close()
    return {str(d)[:10]: float(c) for d, c in rows if c}


def market_words(year: int, closes: Mapping[str, float], vix: Mapping[str, float]) -> str | None:
    """The year's market in words: its trend from `closes` and, when its mean VIX says so, calm or
    volatile. None when the year has no close."""
    y = str(year)
    days = sorted(d for d in closes if d[:4] == y)
    if not days:
        return None
    before = [d for d in closes if d < f"{y}-01-01"]
    base = closes[max(before)] if before else closes[days[0]]
    change = closes[days[-1]] / base - 1
    words = "rising" if change > TREND else "falling" if change < -TREND else "flat"
    levels = [v for d, v in vix.items() if d[:4] == y]
    if levels:
        mean = fmean(levels)
        words += ", calm" if mean < CALM else ", volatile" if mean > VOLATILE else ""
    return words


def sessions_words(days: list[str], first: bool, last: bool) -> str:
    """The weekdays a year's trades fell on ("every day" for all five), from which month in the run's
    first year and to which day in its last."""
    seen = {date.fromisoformat(d).weekday() for d in days}
    words = "every day" if seen >= set(range(5)) else " ".join(WEEKDAYS[i] for i in sorted(seen) if i < 5)
    start, end = date.fromisoformat(min(days)), date.fromisoformat(max(days))
    if first and start.month > 1:
        words += f" from {MONTHS[start.month - 1]}"
    if last:
        words += f" to {MONTHS[end.month - 1]} {end.day}"
    return words


def _drawdown(rows: list[dict]) -> float:
    dd, _ = killcriteria.drawdown_and_streak([float(r["net"]) for r in rows])
    return -dd if dd else 0.0


def _arm(rows: list[dict], closes: Mapping[str, float], vix: Mapping[str, float]) -> dict:
    rows = sorted(rows, key=lambda r: r["date"])
    if not rows:
        return {"years": [], "all": None}
    by_year: dict[int, list[dict]] = {}
    for r in rows:
        by_year.setdefault(int(r["date"][:4]), []).append(r)
    order = sorted(by_year)
    years = [
        {
            "year": y,
            "sessions": sessions_words([r["date"] for r in by_year[y]], y == order[0], y == order[-1]),
            "n": len(by_year[y]),
            "net": round(sum(float(r["net"]) for r in by_year[y]), 2),
            "drawdown": _drawdown(by_year[y]),
            "market": market_words(y, closes, vix),
        }
        for y in order
    ]
    whole = {
        "years": len(order),
        "n": len(rows),
        "net": round(sum(float(r["net"]) for r in rows), 2),
        "drawdown": _drawdown(rows),
        "from": rows[0]["date"],
        "to": rows[-1]["date"],
    }
    return {"years": years, "all": whole}


def long_run(
    block: dict,
    arms: dict[str, list[dict]],
    splits: list[str],
    market: tuple[Mapping[str, float], Mapping[str, float]] | None = None,
) -> dict:
    """Each arm's year-by-year table over the parts its verdict read, and the parts it left out.
    `market` is (SPY closes, VIX closes) by session; read from this machine's stores when not given."""
    closes, vix = market if market is not None else (market_closes(), volindex.closes("VIX"))
    parts = kit_reported.read_parts(block)
    out = {}
    for a, rows in arms.items():
        table = _arm(kit_reported.only_read(rows, parts[a], splits), closes, vix)
        table["left_out"] = [
            {"from": p.get("from"), "before": p.get("before")}
            for p in block["arms"][a]["parts"]
            if p.get("verdict") == NOT_READ
        ]
        out[a] = table
    return {"reported": "beside the verdict, never judged", "market": MARKET, "arms": out}
