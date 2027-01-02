"""Item 178: monthly put spreads ranked against each other by a vol forecast and by neighboring strikes.

The declaration is research/items/item178.md; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

- `plan`: write the chain-path requests (`{results}/path_requests.json`), and beside them each name's
  split-adjusted daily prices (`prices.json`) and each stock's report dates (`reports.json`), read once.
- `study`: one run over the whole history. Each month the names' 20/10-delta put spreads are scored at the
  close before entry, ranked, and traded a session later. An arm's word needs both of its rules:
  `RANK_RULE` (the top third less the bottom third, month by month, the test) and `RULE` (the study kit's
  three bars on the top third alone, the floor). Written to `{results}/results.json`.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import statistics
import sys
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import date, timedelta

from cherrypick.core import bs, fees, legbars, robustness, volindex
from cherrypick.core import calendar as cal
from cherrypick.core import progress as core_progress
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import chainsource, cli, common
from cherrypick.backtest.study import checks as ck
from cherrypick.backtest.study import splits as kit_splits

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The floor: the kit's three bars on an arm's top third alone, one row a month. The test is RANK_RULE.
RULE = {
    "t_bar": 1.0,
    "min_n": 80,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 178, "max_ratio": 2.0},
    "delta": True,
    "splits": [],
}

#: The test, per arm: each month's top-third return on max loss less the bottom third's.
RANK_RULE = {
    "t_bar": 2.0,
    "newey_west_lag": 1,
    "min_months": 80,
    "min_names": 9,
    "halves": "2021-06-01",
    "name_halves": True,
    "cost_stress": 1.5,
    "net_of_financed_delta": True,
    "max_unfilled_share": 0.10,
}

#: The universe, item 127's 28: liquid names whose monthly paths from 2016 the store holds (hindsight).
NAMES = (
    "AAPL", "AMD", "AMZN", "BAC", "CAT", "COST", "CVX", "DIS", "GOOGL", "HD", "JPM", "KO", "MCD", "MSFT",
    "NVDA", "PEP", "PG", "SLV", "SMH", "SOXL", "TJX", "TLT", "TQQQ", "TSLA", "UNH", "V", "WMT", "XOM",
)  # fmt: skip
#: Funds: no report dates.
FUNDS = ("SLV", "SMH", "SOXL", "TLT", "TQQQ")

SPEC = {
    "first_expiry": "2016-03-18",
    "last_expiry": "2026-11-20",
    "entry_days": 60,
    "min_entry_days": 45,
    "path_days": 66,
    "short_delta": 0.20,
    "long_delta": 0.10,
    "exit": {"target": 0.50, "stop_credit": 1.0, "stop_max_loss": 0.50, "days_left": 21},
    "forecast": {
        "first": "2012-01-01",
        "horizon": 42,
        "lookbacks": [1, 5, 21, 63],
        "min_variance": 1e-8,
        "reports": 8,
        "min_reports": 4,
    },
    "neighbors": 3,
    "min_neighbors": 2,
    "min_quote_width": 0.01,
    "coverage": {"min_two_sided": 0.60, "min_strikes": 15},
    "thirds": 3,
    "many_names": 12,
    "vix_edges": [15.0, 20.0],
}
ARMS = ("forecast", "strike")
#: The forecast's reported variants: the lookbacks each leaves out.
FORECASTS = {"forecast": (), "forecast_no1": (1,), "forecast_no63": (63,)}
#: The neighbors a side of the strike score and its reported variants.
NEIGHBORS = {"strike": SPEC["neighbors"], "strike_2": 2, "strike_4": 4}
RATE_STALE_DAYS = 10
CRASH = ("2020-02-01", "2020-04-30")
#: Dates no further apart than this are one report, named a few days apart by its two sources.
SAME_REPORT_DAYS = 10
#: Two-for-one splits the kit's calendar (`study/splits.csv`) does not hold, seen in the price series.
SPLITS_BESIDE_THE_CALENDAR = {"TJX": ("2012-02-03", "2018-11-07")}
#: The smoke reads this many months from here: every name, so a ranking exists.
SMOKE_FROM, SMOKE_MONTHS = "2018-01-01", 3

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`.
#: A sample of the paths is fetched first and the study runs on it (`smoke`), so a crash or an arm that
#: judges no trades shows in minutes, not after the whole fetch (#1072); the queue's study-first
#: rule runs the smoke as soon as the sample is in.
CHAIN = (
    {"step": "plan", "kind": "script", "args": ["plan"], "output": "{results}/path_requests.json"},
    {
        "step": "fetch-sample",
        "kind": "fetch-chain-paths",
        "task_args": {"requests": "{results}/path_requests.json", "limit": 20},
    },
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {
        "step": "fetch-chains",
        "kind": "fetch-chain-paths",
        "task_args": {"requests": "{results}/path_requests.json"},
    },
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)


# ------------------------------------------------------------------------------------------------
# Pure: the calendar and the report dates.


def is_monthly(expiry: str) -> bool:
    """A third-Friday expiry, or the Thursday before a holiday third Friday (item 127's)."""
    d = date.fromisoformat(expiry)
    if d.weekday() == 4:
        return 15 <= d.day <= 21 and cal.is_trading_day(d)
    return (
        d.weekday() == 3
        and 15 <= (d + timedelta(days=1)).day <= 21
        and not cal.is_trading_day(d + timedelta(days=1))
    )


def monthly_expiries() -> list[str]:
    d, out = date.fromisoformat(SPEC["first_expiry"]), []
    while d.isoformat() <= SPEC["last_expiry"]:
        if is_monthly(d.isoformat()):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _on_or_after(d: date) -> date:
    return d if cal.is_trading_day(d) else cal.next_trading_day(d)


def month_days(expiry: str) -> dict | None:
    """The month's sessions: `signal` (the one before entry), `entry` (the first 60 calendar days before
    the expiry, or the next) and `out` (the time exit's). None when the entry has under 45 days."""
    exp = date.fromisoformat(expiry)
    entry = _on_or_after(exp - timedelta(days=SPEC["entry_days"]))
    if (exp - entry).days < SPEC["min_entry_days"]:
        return None
    return {
        "expiry": expiry,
        "signal": cal.previous_trading_day(entry).isoformat(),
        "entry": entry.isoformat(),
        "out": _on_or_after(exp - timedelta(days=SPEC["exit"]["days_left"])).isoformat(),
    }


def sessions_after(first: str, last: str) -> int:
    """The trading sessions after `first` through `last`."""
    d, end, n = date.fromisoformat(first), date.fromisoformat(last), 0
    while d < end:
        d += timedelta(days=1)
        n += cal.is_trading_day(d)
    return n


def report_state(reports: list[str] | None, signal: str, out: str, expiry: str) -> str:
    """`clear`, `tail` (a report after the time exit, on or before the expiry), `in trade` (one from the
    signal session through the time exit) or `unknown` (known dates do not bracket the trade). A fund
    (None) is always clear."""
    if reports is None:
        return "clear"
    if any(signal <= r <= out for r in reports):
        return "in trade"
    later = [r for r in reports if r > out]
    if not later or not any(r < signal for r in reports):
        return "unknown"
    return "tail" if min(later) <= expiry else "clear"


def report_events(reports: list[str]) -> list[tuple[str, str]]:
    """The reports, each as its first and last date: dates a few days apart are one report."""
    out: list[tuple[str, str]] = []
    for r in sorted(set(reports)):
        if out and (date.fromisoformat(r) - date.fromisoformat(out[-1][1])).days <= SAME_REPORT_DAYS:
            out[-1] = (out[-1][0], r)
        else:
            out.append((r, r))
    return out


def split_inside(symbol: str, first: str, expiry: str) -> bool:
    """Whether a split's ex-date falls after `first` and on or before `expiry`: the store restates a
    path's strikes from the ex-date, so the trade could not be marked on the strikes it was opened at."""
    known = [s.ex_date for s in kit_splits.splits_for(symbol)]
    return any(first < d <= expiry for d in (*known, *SPLITS_BESIDE_THE_CALENDAR.get(symbol, ())))


# ------------------------------------------------------------------------------------------------
# Pure: the volatility forecast.


class Prices:
    """One name's adjusted daily bars `[date, open, high, low, close]`, each day's variance (the squared
    overnight return plus Garman-Klass), and the days a report touches."""

    def __init__(self, bars: list, reports: list[str] | None = None):
        self.days = [b[0] for b in bars]
        self.closes = [b[4] for b in bars]
        floor = SPEC["forecast"]["min_variance"]
        self.var = [floor]
        for prev, (_, o, h, lo, c) in zip(bars, bars[1:], strict=False):
            h, lo = max(h, o, c), min(lo, o, c)
            inside = 0.5 * math.log(h / lo) ** 2 - (2 * math.log(2) - 1) * math.log(c / o) ** 2
            self.var.append(max(math.log(o / prev[4]) ** 2 + inside, floor))
        self.events = report_events(reports or [])
        touched = {0}  # the first day has no overnight return
        for r in reports or []:
            i = bisect_left(self.days, r)
            touched |= {i, i + 1}
        self.kept = [i for i in range(len(self.days)) if i not in touched]
        self._sum = [0.0]
        for i in self.kept:
            self._sum.append(self._sum[-1] + self.var[i])

    def _mean(self, a: int, b: int) -> float:
        return (self._sum[b] - self._sum[a]) / (b - a)

    def features(self, i: int) -> list[float] | None:
        """The logs of the mean daily variance over the last 1, 5, 21 and 63 kept sessions through `i`."""
        b = bisect_right(self.kept, i)
        ns = SPEC["forecast"]["lookbacks"]
        return None if b < max(ns) else [math.log(self._mean(b - n, b)) for n in ns]

    def target(self, i: int) -> tuple[float, str] | None:
        """The log of the mean daily variance over the kept sessions of the next 42, and the day it ends."""
        end = i + SPEC["forecast"]["horizon"]
        if end >= len(self.days):
            return None
        a, b = bisect_right(self.kept, i), bisect_right(self.kept, end)
        return (math.log(self._mean(a, b)), self.days[end]) if b > a else None

    def at(self, day: str) -> int | None:
        i = bisect_left(self.days, day)
        return i if i < len(self.days) and self.days[i] == day else None

    def report_variance(self, signal: str) -> float | None:
        """The mean squared move from the close before a report to the close of the session after it, over
        the last eight whose move was over by the signal session; None with fewer than four."""
        moves = []
        for first, last in self.events:
            a, b = bisect_left(self.days, first) - 1, bisect_left(self.days, last) + 1
            if a >= 0 and b < len(self.days) and self.days[b] <= signal:
                moves.append(math.log(self.closes[b] / self.closes[a]) ** 2)
        f = SPEC["forecast"]
        return statistics.fmean(moves[-f["reports"] :]) if len(moves) >= f["min_reports"] else None

    def realized(self, first: str, last: str) -> float:
        """The summed daily variance after `first` through `last`."""
        return sum(self.var[bisect_right(self.days, first) : bisect_right(self.days, last)])


def solve(a: list[list[float]], b: list[float]) -> list[float] | None:
    """The square system's solution by elimination with pivoting, or None when it has none."""
    n = len(b)
    m = [[*row, v] for row, v in zip(a, b, strict=True)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(m[r][i]))
        if abs(m[p][i]) < 1e-12:
            return None
        m[i], m[p] = m[p], m[i]
        for r in range(i + 1, n):
            f = m[r][i] / m[i][i]
            for c in range(i, n + 1):
                m[r][c] -= f * m[i][c]
    x = [0.0] * n
    for i in reversed(range(n)):
        x[i] = (m[i][n] - sum(m[i][c] * x[c] for c in range(i + 1, n))) / m[i][i]
    return x


def training_rows(prices: dict[str, Prices]) -> list[tuple[str, list[float], float]]:
    """(the day the target ends, [1, features], target) of every name-session, by that day."""
    first, out = SPEC["forecast"]["first"], []
    for sym in sorted(prices):
        p = prices[sym]
        for i in p.kept:
            if p.days[i] < first:
                continue
            x, y = p.features(i), p.target(i)
            if x is not None and y is not None:
                out.append((y[1], [1.0, *x], y[0]))
    return sorted(out, key=lambda r: r[0])


def fit_models(rows: list, signals: list[str], tick=lambda day: None) -> dict[str, dict]:
    """Per signal session, each forecast's coefficients and its back-transform (the mean of the
    exponentiated residuals), fitted on the rows whose target ended before that session."""
    ns = SPEC["forecast"]["lookbacks"]
    size = len(ns) + 1
    xx, xy = [[0.0] * size for _ in range(size)], [0.0] * size
    cols = {k: [0, *(1 + j for j, n in enumerate(ns) if n not in out)] for k, out in FORECASTS.items()}
    done, models = 0, {}
    for day in sorted(set(signals)):
        while done < len(rows) and rows[done][0] < day:
            _, x, y = rows[done]
            for i in range(size):
                xy[i] += x[i] * y
                for j in range(size):
                    xx[i][j] += x[i] * x[j]
            done += 1
        models[day] = {}
        for k, c in cols.items():
            beta = solve([[xx[i][j] for j in c] for i in c], [xy[i] for i in c]) if done > size else None
            if beta is not None:
                pairs = list(zip(c, beta, strict=True))
                smear = (
                    math.fsum(math.exp(y - sum(b * x[i] for i, b in pairs)) for _, x, y in rows[:done]) / done
                )
                models[day][k] = (pairs, smear)
        tick(day)
    return models


def predict(model: tuple, features: list[float]) -> float:
    """The forecast mean daily variance."""
    pairs, smear = model
    x = [1.0, *features]
    return math.exp(sum(b * x[i] for i, b in pairs)) * smear


# ------------------------------------------------------------------------------------------------
# Pure: the spread and its scores.


def _mid(q: dict) -> float:
    return (q["bid"] + q["ask"]) / 2.0


def _tight(q: dict) -> bool:
    return legbars._tight(q["ask"] - q["bid"], _mid(q), legbars.LEG_BARS)


def atm_iv(chain) -> float | None:
    """The mean of the out-of-the-money put's and call's IVs nearest the forward (item 127's)."""
    ivs = []
    for right in ("P", "C"):
        legs = chain.otm(right)
        iv = chain.iv(legs[0]) if legs else None
        if iv is None:
            return None
        ivs.append(iv)
    return sum(ivs) / 2.0


def pick_strikes(chain) -> tuple[float, float] | str:
    """The short and long strikes on the signal session's chain, or why there are none."""
    if chain is None or chain.forward is None:
        return "no signal forward"
    short = chain.nearest("P", SPEC["short_delta"])
    if short is None:
        return "no short leg"
    if not _tight(short):
        return "short leg too wide"
    long = chain.nearest("P", SPEC["long_delta"], beyond=short["strike"])
    if long is None:
        return "no long leg"
    if not 0 < _mid(short) - _mid(long) < short["strike"] - long["strike"]:
        return "no credit inside the width"
    return short["strike"], long["strike"]


def neighbor_iv(chain, strike: float, other: float, a_side: int) -> float | None:
    """The put's implied vol at `strike` read off its neighbors: the `a_side` nearest two-sided strikes
    each side, `other` (the spread's other leg) left out, a quadratic in log strike weighted by the
    inverse square of each quote's bid-ask in vol. None with fewer than two a side."""
    f, years, puts = chain.forward, chain.years, chain.by["P"]
    usable = [k for k in sorted(puts) if k != other and chain.iv(puts[k]) is not None]
    below = [k for k in usable if k < strike][-a_side:]
    above = [k for k in usable if k > strike][:a_side]
    if min(len(below), len(above)) < min(SPEC["min_neighbors"], a_side):
        return None
    xx, xy = [[0.0] * 3 for _ in range(3)], [0.0] * 3
    scale = math.log(above[-1] / below[0])
    for k in (*below, *above):
        iv = chain.iv(puts[k])
        d1 = (math.log(f / k) + iv * iv * years / 2) / (iv * math.sqrt(years))
        vega = f * math.sqrt(years) * math.exp(-d1 * d1 / 2) / math.sqrt(2 * math.pi)
        width = max(puts[k]["ask"] - puts[k]["bid"], SPEC["min_quote_width"]) / max(vega, 1e-9)
        x = math.log(k / strike) / scale
        row = (1.0, x, x * x)
        for i in range(3):
            xy[i] += row[i] * iv / width**2
            for j in range(3):
                xx[i][j] += row[i] * row[j] / width**2
    top = max(xx[i][i] for i in range(3))
    got = solve([[v / top for v in r] for r in xx], [v / top for v in xy])
    return got[0] if got and got[0] > 0 else None


def scores(symbol: str, chain, strikes: tuple[float, float], variances: dict, rv21: float) -> dict:
    """Every ranking's score of one spread on the signal session's chain, None where it has none.
    `variances` is each forecast's total variance to the expiry. An arm's score is before costs: a few
    dollars weigh more on a small max loss, and would sort the names by it. The trades carry the costs."""
    legs = [chain.by["P"][k] for k in strikes]
    ivs = [chain.iv(q) for q in legs]
    atm = atm_iv(chain)
    credit = 100.0 * (_mid(legs[0]) - _mid(legs[1]))
    risk = 100.0 * (strikes[0] - strikes[1]) - credit
    cost = (
        fees.ic_open_fee(symbol, 1, legs=2, sell_legs=1, ndigits=4)
        + fees.ic_close_fee(symbol, 1, legs=2, sell_legs=1, ndigits=4)
        + 2 * fees.slippage_dollars(legs, 1, {}, symbol=symbol)
    )

    def edge(vols) -> float | None:
        if any(v is None or v <= 0 for v in vols):
            return None
        short, long = (
            bs.price(chain.forward, k, chain.years, v, "P", 0.0) for k, v in zip(strikes, vols, strict=True)
        )
        return (credit - 100.0 * (short - long)) / risk

    out = {"atm_iv": atm, "iv_over_rv21": atm / rv21 if atm else None, "low_cost": -cost / risk}
    for k, total in variances.items():
        ratio = math.sqrt(total / (atm * atm * chain.years)) if atm and total else None
        out[k] = edge([iv * ratio for iv in ivs]) if ratio else None
    for k, n in NEIGHBORS.items():
        out[k] = edge([neighbor_iv(chain, strikes[0], strikes[1], n),
                       neighbor_iv(chain, strikes[1], strikes[0], n)])  # fmt: skip
    return out


# ------------------------------------------------------------------------------------------------
# Pure: the trade (item 127's marks and exits).


def close_cost(chain, strikes: tuple[float, float]) -> float | None:
    """What buying the spread back costs at mid, in dollars; None without a quote on both legs."""
    if chain is None:
        return None
    legs = [chain.by["P"].get(k) for k in strikes]
    if not all(common.two_sided(q) for q in legs):
        return None
    return 100.0 * (_mid(legs[0]) - _mid(legs[1]))


def exit_rule(credit: float, width: float, cost: float, days_left: int) -> str | None:
    """The owner's credit-trade rules on one mark: the stop first, then the target, then the time."""
    ex = SPEC["exit"]
    stop_at = ex["stop_credit"] * credit
    if credit + stop_at > width:  # the credit stop cannot fire on this spread
        stop_at = ex["stop_max_loss"] * (width - credit)
    if cost - credit >= stop_at:
        return "stop"
    if cost <= (1 - ex["target"]) * credit:
        return "target"
    return "time" if days_left <= ex["days_left"] else None


def settle_forward(chain) -> float | None:
    """The expiry close's parity forward, a zero bid counted (item 78's rule)."""
    if chain is None:
        return None
    pairs = []
    for k, c in chain.by["C"].items():
        p = chain.by["P"].get(k)
        if common.two_sided(c) and common.two_sided(p):
            pairs.append((abs(_mid(c) - _mid(p)), k, k + _mid(c) - _mid(p)))
    return min(pairs)[2] if pairs else None


def trade(symbol: str, strikes, expiry: str, sessions: list[str], chain_at, *, hold: bool = False) -> dict:
    """The spread sold at the first session's close and managed to its exit, or {"skip": why}.
    `chain_at(session)` gives a session's chain or None; `hold` keeps it to settlement."""
    c0 = chain_at(sessions[0])
    if c0 is None or c0.forward is None:
        return {"skip": "no entry forward"}
    legs = [c0.by["P"].get(k) for k in strikes]
    if not all(q and legbars.two_sided(q) for q in legs):
        return {"skip": "a leg not quoted at entry"}
    if not _tight(legs[0]):
        return {"skip": "short leg too wide at entry"}
    deltas = [c0.delta(q) for q in legs]
    width = 100.0 * (strikes[0] - strikes[1])
    credit = 100.0 * (_mid(legs[0]) - _mid(legs[1]))
    if not 0 < credit < width or None in deltas:
        return {"skip": "no credit inside the width at entry"}
    fee = fees.ic_open_fee(symbol, 1, legs=2, sell_legs=1, ndigits=4)
    slippage = fees.slippage_dollars(legs, 1, {}, symbol=symbol)
    exp, done = date.fromisoformat(expiry), None
    for s in sessions[1:] if not hold else ():
        if s >= expiry:
            break
        chain = chain_at(s)
        mark = close_cost(chain, strikes)
        if mark is None or chain.forward is None:
            continue
        why = exit_rule(credit, width, mark, (exp - date.fromisoformat(s)).days)
        if why:
            done = (s, why, mark, chain.forward)
            fee += fees.ic_close_fee(symbol, 1, legs=2, sell_legs=1, ndigits=4)
            slippage += fees.slippage_dollars([chain.by["P"][k] for k in strikes], 1, {}, symbol=symbol)
            break
    if done is None:
        f1 = settle_forward(chain_at(expiry)) if sessions[-1] == expiry else None
        if f1 is None:
            return {"skip": "no exit mark and no expiry forward"}
        owed = bs.intrinsic(f1, strikes[0], "P") - bs.intrinsic(f1, strikes[1], "P")
        done = (expiry, "settled", 100.0 * owed, f1)
        # The assigned short put buys the shares, the exercised long put sells them.
        fee += sum(
            fees.assignment_round_trip_fee(100, k, f1, direction=side, ndigits=4)
            for k, side in zip(strikes, ("long", "short"), strict=True)
            if bs.intrinsic(f1, k, "P") > 0
        )
    s1, kind, cost, f1 = done
    return {
        "entry": sessions[0], "exit": s1, "how": kind, "credit": credit,
        "net": credit - cost - fee - slippage, "bp": width - credit, "fees": fee, "slippage": slippage,
        "days": max((date.fromisoformat(s1) - date.fromisoformat(sessions[0])).days, 1),
        "delta": 100.0 * (deltas[1] - deltas[0]), "f0": c0.forward, "f1": f1,
    }  # fmt: skip


def with_financed(t: dict, rate) -> dict:
    """The trade with the bill's rate at entry and its entry delta financed on its max loss."""
    if "skip" in t:
        return t
    r = rate(t["entry"])
    return {
        **t,
        "rate": r,
        "financed": ck.financed_delta(t["delta"], t["f0"], t["f1"], t["bp"], r, t["days"]),
    }


# ------------------------------------------------------------------------------------------------
# Pure: the ranking and the rules.


def ends(names: list[dict], by: str, cut: int = SPEC["thirds"]) -> tuple[list, list, list]:
    """The names in score order (ties by symbol) as top, middle and bottom; each end a `cut`-th of
    them, rounded down."""
    ranked = sorted(
        (n for n in names if n["scores"].get(by) is not None), key=lambda n: (-n["scores"][by], n["symbol"])
    )
    k = len(ranked) // cut
    return ranked[:k], ranked[k : len(ranked) - k], ranked[len(ranked) - k :]


def on_risk(t: dict) -> float:
    return t["net"] / t["bp"]


def at_costs(multiple: float):
    return lambda t: (t["net"] - (multiple - 1) * (t["fees"] + t["slippage"])) / t["bp"]


def past_delta(t: dict) -> float:
    return (t["net"] - t["financed"]) / t["bp"]


def filled(names: list[dict], which: str = "trade") -> list[dict]:
    return [n for n in names if "skip" not in n[which]]


def ranked_months(months: list[dict]) -> list[dict]:
    """The months with the declared floor of scored names."""
    return [m for m in months if len(m["names"]) >= RANK_RULE["min_names"]]


def differences(
    months: list[dict], by: str, *, figure=on_risk, cut=SPEC["thirds"], keep=None, which="trade"
) -> list[tuple[str, float]]:
    """(entry session, the top's mean figure less the bottom's) per month with a filled trade each side.
    `keep` ranks inside a part of the names only."""
    out = []
    for m in months:
        top, _, bottom = ends([n for n in m["names"] if keep is None or keep(n)], by, cut)
        top, bottom = filled(top, which), filled(bottom, which)
        if top and bottom:
            gap = statistics.fmean(figure(n[which]) for n in top) - statistics.fmean(
                figure(n[which]) for n in bottom
            )
            out.append((m["entry"], gap))
    return out


def newey_west_t(xs: list[float], lag: int) -> float | None:
    """The mean over its Newey-West standard error (Bartlett weights; item 46's)."""
    n = len(xs)
    if n < 3:
        return None
    mean = statistics.fmean(xs)
    e = [x - mean for x in xs]
    s = sum(v * v for v in e) / n
    for j in range(1, min(lag, n - 1) + 1):
        s += 2 * (1 - j / (lag + 1)) * sum(e[i] * e[i - j] for i in range(j, n)) / n
    return mean / math.sqrt(s / n) if s > 0 else None


def reading(diffs: list[tuple[str, float]]) -> dict:
    xs = [x for _, x in diffs]
    return {
        "months": len(xs),
        "mean": statistics.fmean(xs) if xs else None,
        "t": newey_west_t(xs, RANK_RULE["newey_west_lag"]),
    }


def rank_test(months: list[dict], by: str) -> dict:
    """RANK_RULE on one arm: the monthly top-less-bottom difference, every check it must hold on, the
    share of ranked names not filled, and its word."""
    rr = RANK_RULE
    use = ranked_months(months)
    diffs = differences(use, by)
    whole = reading(diffs)
    halves = {
        "first_half": [d for d in diffs if d[0] < rr["halves"]],
        "second_half": [d for d in diffs if d[0] >= rr["halves"]],
        "cost_stress": differences(use, by, figure=at_costs(rr["cost_stress"])),
        "net_of_delta": differences(use, by, figure=past_delta),
    }
    for h in (0, 1):
        halves[f"name_half_{h}"] = differences(
            use, by, keep=lambda n, h=h: robustness.name_half(n["symbol"]) == h
        )
    held = {k: reading(v) for k, v in halves.items()}
    ranked = sum(len(m["names"]) for m in use)
    missed = ranked - sum(len(filled(m["names"])) for m in use)
    share = missed / ranked if ranked else None
    below = [k for k, v in held.items() if v["mean"] is None or v["mean"] <= 0]
    if whole["months"] < rr["min_months"] or whole["t"] is None:
        word, why = ck.NO_VERDICT, f"under {rr['min_months']} months ranked"
    elif share > rr["max_unfilled_share"]:
        word, why = ck.NO_VERDICT, "too many ranked names not filled at entry"
    elif whole["t"] < rr["t_bar"]:
        word, why = ck.FAIL, f"the top third did not beat the bottom third by t {rr['t_bar']}"
    elif below:
        word, why = ck.FAIL, f"the top third's lead did not hold on {', '.join(below)}"
    else:
        word, why = ck.PASS, "the top third beat the bottom third on every check"
    return {"whole": whole, **held, "ranked": ranked, "unfilled": missed, "unfilled_share": share,
            "verdict": word, "why": why}  # fmt: skip


def combine(bars: str, test: str) -> str:
    """A pass needs both rules; a failure of either fails it."""
    if ck.FAIL in (bars, test):
        return ck.FAIL
    return ck.PASS if bars == test == ck.PASS else ck.NO_VERDICT


def explain(kit_why: str, bars: str, test: dict) -> str:
    if test["verdict"] == ck.FAIL:
        return test["why"]
    if bars == ck.FAIL:
        return f"the top third alone failed its bars: {kit_why}"
    if test["verdict"] == ck.NO_VERDICT:
        return test["why"]
    if bars == ck.NO_VERDICT:
        return f"the ranking passed; the bars gave no verdict: {kit_why}"
    return "the ranking and the bars both passed"


def month_row(names: list[dict], m: dict, *, mid: bool = False) -> dict:
    """One month's trades as the kit's row: net, max loss and financed delta add; days are weighted by max
    loss and the rate by both, so the bill charged is the sum of the trades' bills (item 177's)."""
    ts = [n["trade"] for n in names]
    bp = sum(t["bp"] for t in ts)
    held = sum(t["bp"] * t["days"] for t in ts)
    return {
        "date": m["entry"], "cycle": m["expiry"], "names": len(ts),
        "net": round(sum(t["net"] + (t["slippage"] if mid else 0.0) for t in ts), 2),
        "bp": round(bp, 2), "days": held / bp,
        "rate": sum(t["bp"] * t["days"] * t["rate"] for t in ts) / held,
        "financed": round(sum(t["financed"] for t in ts), 2),
        "cost": round(sum(t["fees"] + t["slippage"] for t in ts), 2),
    }  # fmt: skip


def top_rows(months: list[dict], by: str, *, mid: bool = False) -> list[dict]:
    """The top third's row of each month the ranking counts (a filled trade on both sides)."""
    out = []
    for m in ranked_months(months):
        top, _, bottom = ends(m["names"], by)
        if filled(top) and filled(bottom):
            out.append(month_row(filled(top), m, mid=mid))
    return out


# ------------------------------------------------------------------------------------------------
# Pure: what is reported beside the verdict.


def _ranks(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    out, i = [0.0] * len(xs), 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in order[i : j + 1]:
            out[k] = (i + j) / 2
        i = j + 1
    return out


def rank_correlation(months: list[dict], by: str) -> dict:
    """The mean monthly rank correlation of score and return, over the filled names."""
    out = []
    for m in months:
        ns = [n for n in filled(m["names"]) if n["scores"].get(by) is not None]
        if len(ns) > 2:
            a, b = _ranks([n["scores"][by] for n in ns]), _ranks([on_risk(n["trade"]) for n in ns])
            if len(set(a)) > 1 and len(set(b)) > 1:
                out.append((m["entry"], statistics.correlation(a, b)))
    return reading(out)


def group(names: list[dict]) -> dict:
    """One group of filled trades: counts, mean return on max loss, win rate and exits by kind."""
    ts = [n["trade"] for n in filled(names)]
    if not ts:
        return {"n": 0}
    return {
        "n": len(ts),
        "mean_return": statistics.fmean(on_risk(t) for t in ts),
        "win_rate": sum(t["net"] > 0 for t in ts) / len(ts),
        "exits": dict(Counter(t["how"] for t in ts)),
    }


def vix_band(close: float | None) -> str:
    low, high = SPEC["vix_edges"]
    if close is None:
        return "no close"
    return "under 15" if close < low else "15 to 20" if close <= high else "over 20"


def forecast_error(months: list[dict]) -> dict:
    """Root mean squared log error of the forecast's and the implied total variance against what followed."""
    ns = [n for m in months for n in m["names"] if n.get("realized")]

    def rmse(key: str) -> float | None:
        if not ns:
            return None
        return math.sqrt(statistics.fmean(math.log(n["realized"] / n[key]) ** 2 for n in ns))

    return {"n": len(ns), "forecast": rmse("forecast_variance"), "implied": rmse("implied_variance")}


def beside(months: list[dict], by: str, vix: dict[str, float]) -> dict:
    """Everything the declaration reports for one arm, never judged."""
    use = ranked_months(months)
    thirds = [ends(m["names"], by) for m in use]
    diffs = differences(use, by)
    variants = [k for k in (FORECASTS if by == "forecast" else NEIGHBORS) if k != by]

    def part(keep) -> dict:
        return reading([d for d in diffs if keep(d[0])])

    return {
        "thirds": {
            k: group([n for t in thirds for n in t[i]]) for i, k in enumerate(("top", "middle", "bottom"))
        },
        "rank_correlation": rank_correlation(use, by),
        "stocks_only": reading(differences(use, by, keep=lambda n: n["symbol"] not in FUNDS)),
        "months_with_many_names": reading(
            differences([m for m in use if len(m["names"]) >= SPEC["many_names"]], by)
        ),
        "without_2020_crash": part(lambda d: not CRASH[0] <= d <= CRASH[1]),
        "from_2020": part(lambda d: d >= "2020-01-01"),
        "years": {y: part(lambda d, y=y: d[:4] == y) for y in sorted({d[0][:4] for d in diffs})},
        "vix_bands": {
            b: part(lambda d, b=b: vix_band(vix.get(d)) == b)
            for b in ("under 15", "15 to 20", "over 20", "no close")
        },
        "no_report_before_expiry": reading(differences(use, by, keep=lambda n: n["reports"] != "tail")),
        "report_before_expiry": group([n for t in thirds for n in t[0] if n["reports"] == "tail"]),
        "priced_at_the_signal_session": reading(differences(use, by, which="at_signal")),
        "held_to_settlement": reading(differences(use, by, which="held")),
        "before_costs": reading(differences(use, by, figure=at_costs(0.0))),
        "twice_the_costs": reading(differences(use, by, figure=at_costs(2.0))),
        "quarters": reading(differences(use, by, cut=4)),
        "halves": reading(differences(use, by, cut=2)),
        "variants": {k: reading(differences(use, k)) for k in variants},
        "names": {
            s: {
                k: group([n for t in thirds for n in t[i] if n["symbol"] == s])
                for i, k in ((0, "top"), (2, "bottom"))
            }
            for s in NAMES
        },
    }


def overlap(months: list[dict]) -> float | None:
    """The share of one arm's top third the other arm's holds too."""
    both = total = 0
    for m in ranked_months(months):
        a, b = ({n["symbol"] for n in ends(m["names"], k)[0]} for k in ARMS)
        both, total = both + len(a & b), total + len(a)
    return both / total if total else None


def report(rows: list[dict]) -> dict:
    """The top third's months: how many, their summed net and the mean return on max loss."""
    if not rows:
        return {"n": 0}
    return {
        "n": len(rows),
        "net": sum(r["net"] for r in rows),
        "mean_return": statistics.fmean(r["net"] / r["bp"] for r in rows),
    }


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None, vix: dict | None = None) -> dict:
    """The kit's verdict block on each arm's top third by RULE (the floor), then the declared test: a pass
    also needs RANK_RULE. Beside it, never judged, everything the declaration reports."""
    extra = extra or {}
    months = extra.get("months") or []
    vix = volindex.closes("VIX") if vix is None and months else vix or {}
    doc = common.result_doc(178, RULE, arms, report)
    doc["ranking"] = {}
    for a, arm in doc["arms"].items():
        test = rank_test(months, a)
        bars = arm["verdict"]
        arm["bars_verdict"] = bars
        arm["why"] = explain(arm["why"], bars, test)
        arm["verdict"] = doc["verdict"][a] = combine(bars, test["verdict"])
        doc["ranking"][a] = test
    doc.update(rank_rule=RANK_RULE, spec=SPEC, names=list(NAMES), corrections=list(REPLAY_CORRECTIONS))
    use = ranked_months(months)
    doc["beside"] = {a: beside(months, a, vix) for a in arms if use}
    doc["other_rankings"] = {k: reading(differences(use, k)) for k in ("atm_iv", "iv_over_rv21", "low_cost")}
    doc["top_thirds_shared"] = overlap(months)
    doc["forecast_error"] = forecast_error(use)
    doc["planned_mde"], doc["robustness"] = {}, {}
    for a, rows in arms.items():
        xs = [x for _, x in differences(use, a)]
        doc["planned_mde"][a] = robustness.planned_mde(xs, len(xs), paired=True) if len(xs) > 1 else None
        if len(rows) > 1 and all("cost" in r for r in rows):
            nets = [r["net"] for r in rows]
            doc["robustness"][a] = {
                "cost_stress": robustness.cost_stress(nets, [r["cost"] for r in rows]),
                "drawdown_range": robustness.drawdown_range(
                    nets, resamples=RULE["tail"]["resamples"], seed=RULE["tail"]["seed"]
                ),
            }
    doc["ranked_names"] = {m["expiry"]: len(m["names"]) for m in months}
    for k in ("skips", "unfilled", "dropped", "files"):
        if k in extra:
            doc[k] = extra[k]
    return doc


# ------------------------------------------------------------------------------------------------
# The plan: the public prices, the report dates and the paths.


def adjusted(symbol: str, raw: list[tuple]) -> list[list]:
    """Raw `(date, open, high, low, close)` bars on today's share basis, by the kit's split calendar and
    the two splits beside it. Dividends are left in the overnight return."""
    splits = [
        *kit_splits.splits_for(symbol),
        *(kit_splits.Split(symbol, d, 2, 1) for d in SPLITS_BESIDE_THE_CALENDAR.get(symbol, ())),
    ]
    good = [b for b in raw if all(x and x > 0 for x in b[1:])]
    factors = kit_splits.split_factors([b[0] for b in good], sorted(splits, key=lambda s: s.ex_date))
    return [[b[0], *(x * f for x in b[1:])] for b, f in zip(good, factors, strict=True)]


def read_prices() -> dict[str, list]:
    """Each name's daily bars through the last expiry, from the technicals history store."""
    from cherrypick.technicals import paths as tech_paths

    conn = sqlite3.connect(f"file:{tech_paths.history_db()}?mode=ro", uri=True)
    try:
        return {
            s: adjusted(
                s,
                conn.execute(
                    "SELECT date, open, high, low, close FROM bars "
                    "WHERE symbol = ? AND date <= ? ORDER BY date",
                    (s, SPEC["last_expiry"]),
                ).fetchall(),
            )
            for s in NAMES
        }
    finally:
        conn.close()


def fetch_reports(names: list[str]) -> dict:
    """Each stock's report dates: Yahoo's (yfinance) joined with Dolt's earnings calendar, read once
    into the results folder; the study reads only that file (item 127's)."""
    import yfinance as yf
    from cherrypick.technicals import land

    got: dict[str, set[str]] = defaultdict(set)
    failed = []
    for s in names:
        try:
            df = yf.Ticker(s).get_earnings_dates(limit=60)
            for ts in df.index:
                got[s].add(ts.tz_convert("America/New_York").date().isoformat())
        except Exception as exc:  # noqa: BLE001 -- a name Yahoo cannot answer keeps Dolt's dates only
            failed.append(f"{s}: {type(exc).__name__}")
    db = land._connect(land.DEFAULTS, "earnings")
    try:
        cur = db.cursor()
        marks = ",".join(["%s"] * len(names))
        cur.execute(
            f"SELECT act_symbol, date FROM earnings_calendar WHERE act_symbol IN ({marks})", list(names)
        )
        for sym, d in cur.fetchall():
            got[str(sym)].add(d.isoformat() if hasattr(d, "isoformat") else str(d)[:10])
    finally:
        db.close()
    return {
        "source": "Yahoo via yfinance, joined with Dolt earnings_calendar",
        "failed": failed,
        "dates": {s: sorted(got.get(s, set())) for s in names},
    }


def stored_paths(conn) -> dict[tuple[str, str], list[tuple[str, str]]]:
    """The store's complete paths of the declared names, by name and expiry: their dates only."""
    marks = ",".join("?" * len(NAMES))
    out: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
    for sym, exp, start, through in conn.execute(
        f"SELECT symbol, expiration, start, through FROM eod_chain_paths WHERE status = 'complete' "
        f"AND symbol IN ({marks})",
        NAMES,
    ):
        out[(sym, exp)].append((start, through))
    return out


def path_requests(stored: dict[tuple[str, str], list[tuple[str, str]]]) -> list[dict]:
    """One path per name and monthly expiry, from 66 days before it through the expiry: a path the store
    holds whole when one covers those dates, its own dates kept so the fetch finds it done; else the
    66-day path."""
    out = []
    for exp in monthly_expiries():
        start = (date.fromisoformat(exp) - timedelta(days=SPEC["path_days"])).isoformat()
        for sym in NAMES:
            held = sorted(w for w in stored.get((sym, exp), []) if w[0] <= start and w[1] == exp)
            s0, s1 = held[-1] if held else (start, exp)
            out.append({"symbol": sym, "expiration": exp, "start": s0, "through": s1})
    return out


def requests() -> list[dict]:
    """The plan: write the prices and the report dates beside the requests, and return the paths."""
    results = common.out_dir(178)
    write_text_atomic(results / "prices.json", json.dumps(read_prices()))
    stocks = [s for s in NAMES if s not in FUNDS]
    write_text_atomic(results / "reports.json", json.dumps(fetch_reports(stocks), indent=1))
    conn = chainsource.chain_store()
    try:
        return path_requests(stored_paths(conn))
    finally:
        conn.close()


# ------------------------------------------------------------------------------------------------
# The run.


def coverage_gaps(quality: dict | None, symbol: str, year: str) -> list[str]:
    """Why a name-year misses the declared coverage floor; empty when it meets it. `quality` None (a
    test's invented store) meets it."""
    if quality is None:
        return []
    from cherrypick.backtest import storequality

    c = SPEC["coverage"]
    return storequality.meets(
        quality, symbol, [year], min_two_sided=c["min_two_sided"], min_strikes=c["min_strikes"]
    )


def read_quality() -> dict:
    """The store's quality report, which the coverage floor is read against."""
    from cherrypick.backtest import paths

    path = paths.results_dir() / "quality" / "eod_chains.json"
    if not path.exists():
        raise SystemExit(f"no store quality report at {path}: the coverage floor cannot be read")
    return json.loads(path.read_text(encoding="utf-8"))


def name_month(sym: str, m: dict, chain_at, prices: Prices, models: dict, reports, rate) -> dict:
    """One name in one month: its scores at the signal session and its trades, or {"skip": why}."""
    signal, expiry = m["signal"], m["expiry"]
    state = report_state(reports, signal, m["out"], expiry)
    if state in ("in trade", "unknown"):
        return {"skip": "a report in the trade" if state == "in trade" else "report dates not known"}
    if split_inside(sym, signal, expiry):
        return {"skip": "a split inside the trade"}
    i = prices.at(signal)
    feats = prices.features(i) if i is not None else None
    if feats is None or any(k not in models for k in FORECASTS):
        return {"skip": "no forecast"}
    jump = prices.report_variance(signal) if state == "tail" else 0.0
    if jump is None:
        return {"skip": "too few past reports"}
    chain = chain_at(signal)
    strikes = pick_strikes(chain)
    if isinstance(strikes, str):
        return {"skip": strikes}
    left = sessions_after(signal, expiry)
    variances = {k: predict(models[k], feats) * left + jump for k in FORECASTS}
    rv21 = math.sqrt(252 * math.exp(feats[SPEC["forecast"]["lookbacks"].index(21)]))
    got = scores(sym, chain, strikes, variances, rv21)
    if any(got[a] is None for a in ARMS):
        return {"skip": "an arm has no score"}
    days, d = [], date.fromisoformat(signal)
    while d.isoformat() <= expiry:
        days.append(d.isoformat())
        d = cal.next_trading_day(d)
    return {
        "symbol": sym,
        "reports": state,
        "strikes": list(strikes),
        "scores": got,
        "forecast_variance": variances["forecast"],
        "implied_variance": got["atm_iv"] ** 2 * chain.years,
        "realized": prices.realized(signal, expiry),
        "trade": with_financed(trade(sym, strikes, expiry, days[1:], chain_at), rate),
        "at_signal": with_financed(trade(sym, strikes, expiry, days, chain_at), rate),
        "held": with_financed(trade(sym, strikes, expiry, days[1:], chain_at, hold=True), rate),
    }


def trades(
    inputs: chainsource.Inputs, conn, rep: core_progress.Reporter, *, quality="read", rate=None
) -> common.Fills:
    """Every month's names scored and traded, and each arm's top third as its rows. Reads the store only
    through `inputs`, one session's chain at a time, naming each, and counts the name-months."""
    folder = inputs.file.parent
    raw = {f: (folder / f).read_bytes() for f in ("prices.json", "reports.json")}
    dates = json.loads(raw["reports.json"])["dates"]
    prices = {
        s: Prices(bars, None if s in FUNDS else dates.get(s, []))
        for s, bars in json.loads(raw["prices.json"]).items()
    }
    planned: dict[str, list[str]] = defaultdict(list)
    for sym, exp, _, _ in inputs.keys:
        if sym not in planned[exp]:
            planned[exp].append(sym)
    calendar = [m for e in sorted(planned) if (m := month_days(e)) is not None]
    if getattr(inputs, "smoke", False):
        calendar = [m for m in calendar if m["entry"] >= SMOKE_FROM][:SMOKE_MONTHS]
    rep.phase("forecast", total=len(calendar), unit="months")
    models = fit_models(
        training_rows(prices),
        [m["signal"] for m in calendar],
        lambda day: rep.advance("forecast", current=day),
    )
    quality = read_quality() if quality == "read" else quality
    rate = rate or common.rate_reader(RATE_STALE_DAYS)
    rep.split("names", [s for m in calendar for s in sorted(planned[m["expiry"]])], unit="name-months")
    months, skips, unfilled, dropped = [], Counter(), Counter(), set()
    for m in calendar:
        names = []
        for sym in sorted(planned[m["expiry"]]):
            held: dict[str, object] = {}

            def chain_at(day: str, sym=sym, m=m, held=held):
                if day not in held:
                    rep.at("names", f"{m['expiry']} {sym} {day}")
                    held[day] = inputs.chain(conn, sym, day, m["expiry"])
                return held[day]

            if gaps := coverage_gaps(quality, sym, m["entry"][:4]):
                dropped.update(gaps)
                got = {"skip": "the year misses the coverage floor"}
            else:
                got = name_month(
                    sym, m, chain_at, prices[sym], models[m["signal"]],
                    None if sym in FUNDS else dates.get(sym, []), rate,
                )  # fmt: skip
            if "skip" in got:
                skips[got["skip"]] += 1
            else:
                names.append(got)
                if "skip" in got["trade"]:
                    unfilled[got["trade"]["skip"]] += 1
            rep.advance("names", key=sym, current=m["expiry"])
        months.append({**m, "names": names})
    extra = {
        "months": months,
        "skips": dict(skips),
        "unfilled": dict(unfilled),
        "dropped": sorted(dropped),
        "files": {f: hashlib.sha256(b).hexdigest() for f, b in raw.items()},
    }
    return common.Fills(
        {a: top_rows(months, a) for a in ARMS}, {a: top_rows(months, a, mid=True) for a in ARMS}, extra
    )


def main(argv: list[str] | None = None) -> int:
    """`plan` and `study` (`--smoke`, `--out`), run by the kit (`common.step`): the requests file, the
    progress file, the rows beside the result (`trades.jsonl`) and the result, a smoke marked."""
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(args, 178, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
