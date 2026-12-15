"""The long run beside the verdict (#1770): each arm's trades year by year, reported and never judged.

A result judges its declared parts; nothing in it says how the rule did in each year, or in a falling
market against a rising one. `long_run` gives, per arm, one row a year from the first trade read to the
last: the sessions it traded, its net, its worst drawdown inside the year, and the market that year in
words; then one row for the whole run. It changes no verdict.

**Only what the verdict read.** The rows are cut to the parts each arm's verdict read
(`reported.only_read`), so a holdout left unread by a failed design never shows here; `left_out` names
the parts that were not, so the table can say where it stops.

**The sessions it covers.** A daily same-day rule reaches the earliest years only on the weekdays that
had an expiry then. Each year's `sessions` holds the weekdays the arm traded, `from` the day its
coverage began inside the year (the run's first trade in its first year; in a later year, the day it
first traded the last of the weekdays new to the run, as when an index added its Tuesday and
Thursday expiries) when that is after January, and `to` the run's last trade in its last year. The
console words them.

**The market in words**: rising, falling or flat from SPY's return over
the year (from the last close before it; beyond 5% either way), and calm or volatile from the year's
mean VIX close (under 16, over 22). Both are read from stores already on this machine (the stock
history's daily bars, by file and read-only; the Cboe VIX file), only to the run's last trade, so the
words move with the study's own window and not with a store that grew after it; a year either cannot
read says nothing rather than a guess.

**Against bills** (#1771): under the yearly rule each year row carries `bills`, that year's part of
the verdict: `held` (its net beat the bill on its buying power), `counted` (it held the rule's
`min_trades`) and `hard` (a counted year the baseline arm lost); the whole-run row carries the arm's
year counts (`counted`, `held`, `hard`, `hard_held`) and whether they are the verdict's `majority`,
and the block names the `baseline` and the
floor. A study under dated splits has none of them.

**By VIX band**: each arm's `bands` splits the same trades by MEIC's VIX bands (`study.bands`), each
tagged by the last VIX close before its entry. One row a band, lowest first, then one for trades
entered before the series' first close: its trades, net, mean net a trade and, from `BAND_T_MIN`
trades, the capital bar's t (the mean of net less the bill on its buying power). A band is a
reading: a good one is a lead for a new declared item, never a result.

**The tail beside the market's**: each arm's `tail_reference` gives the ratio its tail bar read (the
99th-percentile year drawdown over a year of mean net), the multiple it was judged at, and the same
ratio for holding SPY over the arm's own window, from its weekly closes on the rule's resamples and
seed. A window the stock history does not cover from end to end, one with too few weeks to bootstrap,
or one the market lost over says so in words and gives no figure.

**Drawdown** is the worst fall of the year's running net from its high, the running sum starting at
zero (`core.killcriteria.drawdown_and_streak`), over the arm's trades in entry order, as a negative
dollar figure. The whole-run row's is over every trade read.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from datetime import date, timedelta
from statistics import fmean

from cherrypick.core import home, killcriteria, volindex

from . import bands as kit_bands
from . import checks as ck
from . import reported as kit_reported
from . import rule as kit_rule

#: SPY's return over a year beyond which it is rising or falling.
TREND = 0.05
#: The year's mean VIX close under which it is calm, and over which it is volatile.
CALM, VOLATILE = 16.0, 22.0
MARKET = "SPY"
#: The fewest trades a band needs before its t is shown; under it the count alone.
BAND_T_MIN = 30
#: Weekly returns a year, for the market's tail ratio.
WEEKS = 52
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def market_closes(symbol: str = MARKET) -> dict[str, float]:
    """`symbol`'s daily closes by ISO session from the stock history, read-only; empty without it."""
    db = home.data_dir("technicals", env="TECHNICALS_DATA_DIR") / "history.db"
    if not db.exists():
        return {}
    try:
        conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        try:
            rows = conn.execute(
                "SELECT date, close FROM bars WHERE symbol = ? ORDER BY date", (symbol,)
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return {}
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


def sessions(days: list[str], first: bool, last: bool, seen_before: set[int]) -> dict:
    """A year's coverage from its sorted trade dates: the weekdays traded, the day coverage began
    inside the year when after January (the run's first trade in its first year; in a later year, the
    day it first traded the last of the weekdays new to the run), and the run's last day in its last
    year. `seen_before` is the weekdays the run traded in earlier years."""
    first_on: dict[int, str] = {}
    for d in days:
        first_on.setdefault(date.fromisoformat(d).weekday(), d)
    new = [d for w, d in first_on.items() if w not in seen_before]
    start = days[0] if first else max(new, default=None)
    return {
        "weekdays": [WEEKDAYS[w] for w in sorted(first_on)],
        "from": start if start and start[5:7] != "01" else None,
        "to": days[-1] if last else None,
    }


def _summary(rows: list[dict]) -> dict:
    """The trades' count, net and worst drawdown: the running net's worst fall from its high, as a
    negative dollar figure (0.0 when it never fell)."""
    nets = [float(r["net"]) for r in rows]
    dd, _ = killcriteria.drawdown_and_streak(nets)
    return {"n": len(nets), "net": round(sum(nets), 2), "drawdown": -dd if dd else 0.0}


def _arm(rows: list[dict], closes: Mapping[str, float], vix: Mapping[str, float]) -> dict:
    rows = sorted(rows, key=lambda r: r["date"])
    if not rows:
        return {"years": [], "all": None}
    by_year: dict[int, list[dict]] = {}
    for r in rows:
        by_year.setdefault(int(r["date"][:4]), []).append(r)
    order = sorted(by_year)
    years, seen = [], set()
    for y in order:
        days = [r["date"] for r in by_year[y]]
        cover = sessions(days, y == order[0], y == order[-1], seen)
        seen |= {date.fromisoformat(d).weekday() for d in days}
        years.append(
            {"year": y, "sessions": cover, **_summary(by_year[y]), "market": market_words(y, closes, vix)}
        )
    whole = {"years": len(order), **_summary(rows), "from": rows[0]["date"], "to": rows[-1]["date"]}
    return {"years": years, "all": whole}


def _capital_excess(r: dict) -> float:
    """A trade's net less the bill on its buying power, the capital bar's measure; its net alone when
    the row carries no rate or day count."""
    if "rate" not in r or "days" not in r:
        return float(r["net"])
    return kit_rule._excess(r)


def band_rows(rows: list[dict], vix: Mapping[str, float]) -> dict:
    """The arm's trades by VIX band, reported and never judged."""
    if not vix:
        return {"words": kit_bands.NO_VIX, "rows": []}
    prior = kit_bands.prior_closes(dict(vix), {r["date"] for r in rows})
    groups: dict[str, list[dict]] = {}
    for r in rows:
        close = prior.get(r["date"])
        groups.setdefault(kit_bands.NO_PRIOR if close is None else kit_bands.band_of(close), []).append(r)
    names = [(name, None if top == float("inf") else top) for name, top in kit_bands.MEIC_BANDS]
    if kit_bands.NO_PRIOR in groups:
        names.append((kit_bands.NO_PRIOR, None))
    out = []
    for name, top in names:
        got = groups.get(name, [])
        row = {"band": name, "top": top, "n": len(got)}
        if got:
            nets = [float(r["net"]) for r in got]
            stats = ck._mean_t([_capital_excess(r) for r in got]) if len(got) >= BAND_T_MIN else {}
            row.update(net=round(sum(nets), 2), mean=fmean(nets), t=stats.get("t"))
        out.append(row)
    return {"rows": out}


def _deciding_tail(arm: dict) -> dict | None:
    """The tail bar that decided the arm: a yearly rule's history, or the last part read."""
    read = [
        p for p in [arm.get("history"), *(arm.get("parts") or [])] if p and (p.get("bars") or {}).get("tail")
    ]
    if arm.get("history") and read:
        return read[0]["bars"]["tail"]
    return read[-1]["bars"]["tail"] if read else None


def _weekly(closes: Mapping[str, float], first: str, last: str) -> list[float]:
    """Close-to-close returns from each week's last close to the next, inside [first, last]."""
    by_week: dict[tuple[int, int], float] = {}
    for d in sorted(closes):
        if first <= d <= last:
            by_week[tuple(date.fromisoformat(d).isocalendar()[:2])] = closes[d]
    marks = list(by_week.values())
    return [b / a - 1 for a, b in zip(marks, marks[1:], strict=False)]


def market_tail(closes: Mapping[str, float], first: str, last: str, tail_rule: dict) -> dict:
    """Holding the market over [first, last] on the tail bar's own measure: its ratio, or words when
    the window cannot answer."""
    window = {"symbol": MARKET, "from": first, "to": last}
    if not closes:
        return {**window, "words": "no stock history on this machine"}
    if min(closes) > first or max(closes) < last:
        return {**window, "words": f"the stock history does not cover {first} to {last}"}
    returns = _weekly(closes, first, last)
    out = ck.tail_check(
        returns, per_year=WEEKS, min_n=killcriteria.MIN_EVIDENCE, resamples=tail_rule["resamples"],
        seed=tail_rule["seed"],
    )  # fmt: skip
    if "year_net" not in out:
        return {**window, "weeks": len(returns), "words": f"{len(returns)} weeks, too few to bootstrap"}
    if out["year_net"] <= 0:
        return {**window, "weeks": len(returns), "words": f"{MARKET} lost over the window"}
    return {**window, "weeks": len(returns), "ratio": out["drawdown_p99_year"] / out["year_net"]}


def tail_reference(arm: dict, rule: dict, rows: list[dict], closes: Mapping[str, float]) -> dict | None:
    """The arm's tail ratio, the multiple it was judged at and the market's over the same window.
    None for a block that echoes no tail rule (nothing to resample by)."""
    tail_rule = (rule or {}).get("tail")
    if not isinstance(tail_rule, dict) or not rows:
        return None
    own = _deciding_tail(arm) or {}
    year, dd = own.get("year_net"), own.get("drawdown_p99_year")
    out = {"bar": float(tail_rule.get("max_ratio", 1.0)), "ratio": None}
    if year is not None and dd is not None and year > 0:
        out["ratio"] = dd / year
    else:
        out["why"] = own.get("why") or ("no tail bar was read" if not own else "it did not earn over the run")
    days = sorted(r["date"] for r in rows)
    out["market"] = market_tail(closes, days[0], days[-1], tail_rule)
    return out


def _year_of(part: dict) -> int:
    """The calendar year a yearly part covers: its start's, or for the first part (which starts at
    the run's first trade) the year of the day before its end."""
    if part.get("from"):
        return int(part["from"][:4])
    return (date.fromisoformat(part["before"]) - timedelta(days=1)).year


def _bills(arm: dict) -> tuple[dict[int, dict], dict]:
    """A yearly arm's years against bills, by calendar year, and its whole-run counts."""
    by_year = {
        _year_of(p): {"held": p["beat_bills"], "counted": p["counted"], "hard": p["hard"]}
        for p in arm["parts"]
        if "counted" in p
    }
    bar = arm["years"]
    whole = {
        "counted": bar["counted"],
        "held": bar["beat_bills"],
        "majority": bar["majority"],
        "hard": bar["hard"],
        "hard_held": bar["hard_beat"],
    }
    return by_year, whole


def long_run(
    block: dict,
    arms: dict[str, list[dict]],
    splits=None,
    market: tuple[Mapping[str, float], Mapping[str, float]] | None = None,
) -> dict:
    """Each arm's year-by-year table over the parts its verdict read, its trades by VIX band, its tail
    ratio beside the market's, and the parts it left out; under
    the yearly rule each year against bills as well. `splits` is the rule's; none, or a yearly rule's
    word, reads the block's own cuts (`rule.cuts_for`). `market` is (SPY closes, VIX closes) by
    session; read from this machine's stores when not given."""
    splits = kit_rule.cuts_for(block, splits)
    yearly = block.get("rule", {}).get("splits") == kit_rule.YEARLY
    closes, vix = market if market is not None else (market_closes(), volindex.closes("VIX"))
    parts = kit_reported.read_parts(block)
    kept = {a: kit_reported.only_read(rows, parts[a], splits) for a, rows in arms.items()}
    end = max((r["date"] for rows in kept.values() for r in rows), default="")
    closes = {d: c for d, c in closes.items() if d <= end}
    vix = {d: v for d, v in vix.items() if d <= end}
    out = {}
    for a, rows in kept.items():
        table = _arm(rows, closes, vix)
        if rows:
            table["bands"] = band_rows(rows, vix)
            reference = tail_reference(block["arms"][a], block.get("rule") or {}, rows, closes)
            if reference is not None:
                table["tail_reference"] = reference
        table["left_out"] = [
            {"from": p.get("from"), "before": p.get("before")}
            for i, p in enumerate(block["arms"][a]["parts"])
            if i not in parts[a]
        ]
        if yearly:
            by_year, whole = _bills(block["arms"][a])
            for row in table["years"]:
                row["bills"] = by_year.get(row["year"])
            if table["all"] is not None:
                table["all"]["bills"] = whole
        out[a] = table
    doc = {"reported": "beside the verdict, never judged", "market": MARKET, "arms": out}
    if yearly:
        years = block["rule"]["years"]
        doc["bills"] = {"baseline": years["baseline"], "min_trades": years["min_trades"]}
    return doc
