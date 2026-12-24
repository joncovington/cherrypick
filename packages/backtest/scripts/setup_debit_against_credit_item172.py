"""Item 172: a debit spread against the credit spread on the same chart-setup entries, at a low IV rank.

The declaration is research/items/item172.md; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

- `plan`: read each declared name's chart-setup entries from the technicals history store (public
  daily bars) and each stock's report dates, write them beside the requests (`plan.json`,
  `reports.json`), and write the chain-path requests (`{results}/path_requests.json`: per name and
  monthly expiry, a path the store already holds from 66 days before through the expiry, else that
  path for the queue to fetch).
- `study`: one run over the whole history. Each judged arm (a debit spread at one long delta, entered
  at a low IV rank) needs both of its rules: `RULE` (the study kit's three bars, the floor) and
  `COMPARE_RULE` (the debit spread less the credit spread on the same entries, clustered by expiry,
  the test). Written to `{results}/results.json` as the kit's verdict block with each arm's `why`.
"""

from __future__ import annotations

import hashlib
import json
import math
import statistics
import sys
from collections import defaultdict
from datetime import date, timedelta

from cherrypick.core import bs, fees, legbars, robustness, volindex
from cherrypick.core import calendar as cal
from cherrypick.core import progress as core_progress
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import bands as kit_bands
from cherrypick.backtest.study import chainsource, cli, common
from cherrypick.backtest.study import checks as ck
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run
from cherrypick.backtest.study import splits as kit_splits

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The floor: the kit's three bars on each debit spread's low-rank entries, one row per entry, one
#: read over the whole window. Rows of one expiry move together across names, so the kit's t
#: overstates here; it is a floor, never the test (COMPARE_RULE is).
RULE = {
    "t_bar": 1.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 172, "max_ratio": 2.0},
    "delta": True,
    "splits": [],
}

#: The test, per judged arm: on the low-rank entries, each entry's return on risk as the debit spread
#: less its return on risk as the credit spread, the mean at one-sided t >= t_bar with standard
#: errors clustered by expiry, above zero in each time-half and each name-half (B9). t 2.2 sits above
#: Holm's one-sided bar for three arms (0.05 / 3, about t 2.13), so Holm never binds.
COMPARE_RULE = {
    "t_bar": 2.2,
    "min_entries": 100,
    "cluster": "expiry",
    "halves": "2022-01-01",
}

#: The universe: item 171's 32 names, whose monthly paths from 2016 the store already holds (path
#: dates read before declaring, never a price). Today's list: hindsight.
NAMES = (
    "AAPL", "AMD", "AMZN", "BAC", "CAT", "COST", "CVX", "DIS", "GLD", "GOOGL", "HD", "IWM", "JPM", "KO",
    "MCD", "MSFT", "NVDA", "PEP", "PG", "QQQ", "SLV", "SMH", "SOXL", "SPY", "TJX", "TLT", "TQQQ", "TSLA",
    "UNH", "V", "WMT", "XOM",
)  # fmt: skip
#: Funds: no earnings reports.
FUNDS = ("GLD", "IWM", "QQQ", "SLV", "SMH", "SOXL", "SPY", "TLT", "TQQQ")

SPEC = {
    "signals": "the technicals chart setups, each long setup bullish and each short mirror bearish"
    " (creditspreads.SPREAD_SIDE), parameters unchanged; one entry per name, session and direction",
    "entry": "the close of the session after the signal",
    "expiry": "the latest monthly (third-Friday) expiry 30 to 45 days after entry; none, no trade",
    "expiry_days": [30, 45],
    "first_expiry": "2016-03-18",
    "last_expiry": "2026-12-18",
    "debit": {
        "what": "a vertical in the setup's direction (calls when bullish, puts when bearish): long the"
        " strike nearest the long delta, short the strike nearest that delta less 0.20, further out",
        "long_deltas": [0.30, 0.45, 0.60],
        "short_delta_less": 0.20,
    },
    "credit": {
        "what": "the credit-spread list's shape on the other side (puts when bullish, calls when"
        " bearish): short the strike nearest 0.40 delta, long the strike nearest 0.20 delta beyond it",
        "short_delta": 0.40,
        "long_delta": 0.20,
    },
    "delta_tolerance": 0.08,
    "delta": "Black-76 at r = 0 off the chain's mids and parity forward; an in-the-money strike takes"
    " the delta of the out-of-the-money option at its strike, plus or minus one",
    "exit": "held to the expiry and settled at intrinsic from the expiry close's parity forward",
    "fills": "mid with core's slippage model (verdict), core option fees, exercise and assignment fees",
    "risk": {"debit": "the debit x 100", "credit": "the width x 100 less the credit"},
    "iv": {
        "what": "the mean of the Black-76 IVs (r = 0, the chain's parity forward) of the out-of-the-money"
        " put and call nearest the forward, on the monthly expiry nearest 30 days out",
        "tenor_days": 30,
        "tenor_range": [14, 66],
    },
    "ivr_lookback": 252,
    "ivr_min_readings": 200,
    "low_rank_under": 20,
    "liquidity": "every leg's bid-ask within core.legbars' spread bar (10% of mid or a nickel) at entry;"
    " open interest is not in the store",
    "splits": "an entry with a split's ex-date after it and on or before its expiry is skipped",
    "vix_bands": {
        "what": "reported, never judged: Cboe's VIX close on the entry session, under 15, 15 to 20, over 20",
        "edges": [15.0, 20.0],
    },
    "coverage": {"min_two_sided": 0.60, "min_strikes": 15},
}

VIX_BANDS = ("under 15", "15 to 20", "over 20")
NO_CLOSE = "no VIX close that session"

ARMS = tuple(f"debit{round(d * 100)}" for d in SPEC["debit"]["long_deltas"])
CREDIT = "credit"
RATE_STALE_DAYS = 10
PATH_DAYS = 66
SMOKE_NAMES = 2

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`.
#: A sample of the paths is fetched first and the study runs on it (`smoke`), so a crash or an arm that
#: judges no trades shows in minutes, not after the whole fetch (#1072); the queue's study-first
#: rule runs the smoke as soon as the sample is in. The paths are nearly all held already, so the
#: fetch rows fetch only the few the store lacks, and the smoke reads the first two names whole.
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
# Pure: the calendar, the IV and its rank (item 127's, copied so no study can move another).


def is_monthly(expiry: str) -> bool:
    """A third-Friday expiry, or the Thursday before a holiday third Friday (the date the store labels
    it; the holiday itself is never one)."""
    d = date.fromisoformat(expiry)
    if d.weekday() == 4:
        return 15 <= d.day <= 21 and cal.is_trading_day(d)
    return (
        d.weekday() == 3
        and 15 <= (d + timedelta(days=1)).day <= 21
        and not cal.is_trading_day(d + timedelta(days=1))
    )


def monthly_expiries() -> list[str]:
    """Every monthly expiry from the first declared to the last."""
    d, out = date.fromisoformat(SPEC["first_expiry"]), []
    while d.isoformat() <= SPEC["last_expiry"]:
        if is_monthly(d.isoformat()):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def expiry_for(entry: str, monthlies: list[str] | None = None) -> str | None:
    """The latest declared monthly expiry 30 to 45 days after `entry`; None when there is none."""
    lo, hi = SPEC["expiry_days"]
    d0 = date.fromisoformat(entry)
    ok = [e for e in (monthlies or monthly_expiries()) if lo <= (date.fromisoformat(e) - d0).days <= hi]
    return max(ok) if ok else None


def tenor_expiry(session: str, expiries: list[str]) -> str | None:
    """Of the monthly expiries whose path holds `session`, the one nearest `tenor_days` out, inside
    `tenor_range`; the nearer-dated on a tie."""
    lo, hi = SPEC["iv"]["tenor_range"]
    d0 = date.fromisoformat(session)
    days = [((date.fromisoformat(e) - d0).days, e) for e in expiries]
    ok = [(abs(n - SPEC["iv"]["tenor_days"]), n, e) for n, e in days if lo <= n <= hi]
    return min(ok)[2] if ok else None


def atm_iv(chain) -> float | None:
    """The mean of the out-of-the-money put's and call's IVs nearest the forward; None without both."""
    if chain is None or not chain.forward:
        return None
    ivs = []
    for right in ("P", "C"):
        legs = chain.otm(right)
        iv = chain.iv(legs[0]) if legs else None
        if iv is None or iv <= 0.0001:
            return None
        ivs.append(iv)
    return sum(ivs) / 2.0


def iv_rank(series: dict[str, float], entry: str) -> float | None:
    """The reading of the session before `entry` placed in the readings of the `ivr_lookback` trading
    sessions ending with it, (last - low) / (high - low) x 100; None when that session has no reading,
    fewer than `ivr_min_readings` of the sessions have one, or the readings are flat."""
    d = cal.previous_trading_day(date.fromisoformat(entry))
    window = []
    last = series.get(d.isoformat())
    if last is None:
        return None
    for _ in range(SPEC["ivr_lookback"]):
        v = series.get(d.isoformat())
        if v is not None:
            window.append(v)
        d = cal.previous_trading_day(d)
    if len(window) < SPEC["ivr_min_readings"]:
        return None
    lo, hi = min(window), max(window)
    return None if hi == lo else 100.0 * (last - lo) / (hi - lo)


def report_in_trade(reports: list[str] | None, entry: str, expiry: str) -> bool | None:
    """Whether a report falls from `entry` through `expiry`; None when not known (a stock whose report
    dates do not bracket the trade). Funds have none: False."""
    if reports is None:
        return False
    if not any(r < entry for r in reports) or not any(r > expiry for r in reports):
        return None
    return any(entry <= r <= expiry for r in reports)


#: A split the kit's calendar (`study/splits.csv`) does not hold, seen in the store's strike ladder
#: (dates and strikes only) and named in the declaration.
SPLITS_BESIDE_THE_CALENDAR = {"TJX": ("2018-11-07",)}


def split_inside(symbol: str, entry: str, expiry: str, known=None) -> bool:
    """Whether a split's ex-date falls after `entry` and on or before `expiry`: the store restates a
    path's strikes from the ex-date, so a position opened before it cannot be marked or settled on
    the strikes it was opened at. `known` (a test's own ex-dates) replaces the calendar."""
    if known is None:
        known = [s.ex_date for s in kit_splits.splits_for(symbol)]
        known += SPLITS_BESIDE_THE_CALENDAR.get(symbol, ())
    return any(entry < d <= expiry for d in known)


# ------------------------------------------------------------------------------------------------
# Pure: the legs and the two structures.


def _mid(q: dict) -> float:
    return (q["bid"] + q["ask"]) / 2.0


def _tight(q: dict) -> bool:
    return legbars._tight(q["ask"] - q["bid"], _mid(q), legbars.LEG_BARS)


def delta_at(chain, right: str, strike: float) -> float | None:
    """The delta of `right` at `strike`: its own when it is out of the money, else the other right's
    at the same strike plus one (a call) or minus one (a put), since an in-the-money mid solves a poor
    IV. None without the out-of-the-money option's delta."""
    out = strike > chain.forward if right == "C" else strike < chain.forward
    if out:
        q = chain.by[right].get(strike)
        return chain.delta(q) if q else None
    other = chain.by["P" if right == "C" else "C"].get(strike)
    d = chain.delta(other) if other else None
    if d is None:
        return None
    return d + 1.0 if right == "C" else d - 1.0


def nearest_delta(chain, right: str, target: float, beyond: float | None = None) -> dict | None:
    """The two-sided quote on `right` whose |delta| is nearest `target` and within the declared
    tolerance, strictly further out of the money than `beyond` when given (above it for a call, below
    it for a put); the nearer the money on a tie. Carries its `delta`."""
    best = None
    for k, q in chain.by[right].items():
        if beyond is not None and (k <= beyond if right == "C" else k >= beyond):
            continue
        if not legbars.two_sided(q):
            continue
        d = delta_at(chain, right, k)
        if d is None:
            continue
        gap = abs(abs(d) - target)
        key = (gap, abs(k - chain.forward))
        if gap <= SPEC["delta_tolerance"] and (best is None or key < best[0]):
            best = (key, {**q, "delta": d})
    return None if best is None else best[1]


def structure_legs(chain, name: str, side: str) -> tuple[dict, dict] | str:
    """(long leg, short leg) of `name` (a debit arm or the credit spread) for a `bull` or `bear`
    entry, or why there is none."""
    if name == CREDIT:
        right = "P" if side == "bull" else "C"
        short = nearest_delta(chain, right, SPEC["credit"]["short_delta"])
        if short is None:
            return "no strike near the delta"
        long = nearest_delta(chain, right, SPEC["credit"]["long_delta"], beyond=short["strike"])
    else:
        right = "C" if side == "bull" else "P"
        target = int(name.removeprefix("debit")) / 100.0
        long = nearest_delta(chain, right, target)
        if long is None:
            return "no strike near the delta"
        short = nearest_delta(chain, right, target - SPEC["debit"]["short_delta_less"], beyond=long["strike"])
    if long is None or short is None:
        return "no strike near the delta"
    if not (_tight(long) and _tight(short)):
        return "a leg too wide"
    return long, short


def exercise_fee(q: dict, held: str, f1: float) -> float:
    """The exercise or assignment of one leg in the money at the expiry, by the shares it leaves."""
    if bs.intrinsic(f1, q["strike"], q["right"]) <= 0:
        return 0.0
    long_shares = (q["right"] == "C") == (held == "long")
    return fees.assignment_round_trip_fee(
        100, q["strike"], f1, direction="long" if long_shares else "short", ndigits=4
    )


def price(symbol: str, name: str, side: str, c0, f1: float, days: int) -> dict:
    """One structure opened on the entry chain and settled at the expiry forward, or {"skip": why}."""
    legs = structure_legs(c0, name, side)
    if isinstance(legs, str):
        return {"skip": legs}
    long, short = legs
    width = 100.0 * abs(long["strike"] - short["strike"])
    paid = 100.0 * (_mid(long) - _mid(short))  # above zero for the debit spread, below for the credit
    owed = 100.0 * (
        bs.intrinsic(f1, long["strike"], long["right"]) - bs.intrinsic(f1, short["strike"], short["right"])
    )
    if name == CREDIT:
        if not 0 < -paid < width:
            return {"skip": "no credit inside the width"}
        risk = width + paid
    else:
        if not 0 < paid < width:
            return {"skip": "no debit inside the width"}
        risk = paid
    cost = fees.ic_open_fee(symbol, 1, legs=2, sell_legs=1, ndigits=4)
    cost += exercise_fee(long, "long", f1) + exercise_fee(short, "short", f1)
    slippage = fees.slippage_dollars([long, short], 1, {}, symbol=symbol)
    return {
        "net": owed - paid - cost - slippage,
        "bp": risk,
        "days": days,
        "delta": 100.0 * (long["delta"] - short["delta"]),
        "fees": cost,
        "slippage": slippage,
        "premium": paid,
        "width": width,
        "long": long["strike"],
        "short": short["strike"],
    }


def settle_forward(chain) -> float | None:
    """The expiry close's parity forward, a zero bid counted (item 78's rule): K + C - P at the strike
    whose call and put mids are closest."""
    if chain is None:
        return None
    pairs = []
    for k, c in chain.by["C"].items():
        p = chain.by["P"].get(k)
        if common.two_sided(c) and common.two_sided(p):
            pairs.append((abs(_mid(c) - _mid(p)), k, k + _mid(c) - _mid(p)))
    return min(pairs)[2] if pairs else None


def entry_trades(symbol: str, side: str, entry: str, expiry: str, c0, c1) -> dict:
    """Every structure of one entry, {name: its priced dict or {"skip": why}}, with the forwards; or
    {"skip": why} when the entry or the expiry cannot be read at all."""
    if c0 is None or c0.forward is None:
        return {"skip": "no entry forward"}
    f1 = settle_forward(c1)
    if f1 is None:
        return {"skip": "no expiry forward"}
    days = max((date.fromisoformat(expiry) - date.fromisoformat(entry)).days, 1)
    return {
        "f0": c0.forward,
        "f1": f1,
        "structures": {n: price(symbol, n, side, c0, f1, days) for n in (*ARMS, CREDIT)},
    }


# ------------------------------------------------------------------------------------------------
# Pure: the rows and the rules.


def row(e: dict, name: str, rate: float) -> dict:
    """The kit's row for one structure of one entry, the entry's own facts beside it."""
    t = e["structures"][name]
    return {
        "date": e["entry"], "symbol": e["symbol"], "cycle": e["expiry"], "exit": e["expiry"],
        "side": e["side"], "setups": e["setups"], "rank": round(e["rank"], 2),
        "report_in_trade": e["report_in_trade"],
        "net": round(t["net"], 2), "bp": round(t["bp"], 2), "days": t["days"], "rate": rate,
        "financed": ck.financed_delta(t["delta"], e["f0"], e["f1"], t["bp"], rate, t["days"]),
        "fees": round(t["fees"], 4), "slippage": round(t["slippage"], 2), "premium": round(t["premium"], 2),
        "width": t["width"],
    }  # fmt: skip


def clustered_mean(values: list[tuple[float, str]]) -> dict:
    """The mean of paired differences with a one-sided t from standard errors clustered by the second
    item (CR1 on a constant: the cluster sums of the residuals)."""
    n = len(values)
    if n < 2:
        return {"n": n, "mean": None, "t": None}
    b = statistics.fmean(x for x, _ in values)
    sums: dict[str, float] = defaultdict(float)
    for x, g in values:
        sums[g] += x - b
    G = len(sums)
    if G < 2:
        return {"n": n, "clusters": G, "mean": b, "t": None}
    var = (G / (G - 1)) * sum(s * s for s in sums.values()) / (n * n)
    se = math.sqrt(var) if var > 0 else None
    return {"n": n, "clusters": G, "mean": b, "t": (b / se) if se else None}


def paired(debit: list[dict], credit: list[dict]) -> list[tuple[float, str, dict]]:
    """Each debit row beside the credit row of the same entry (name, session and direction): its
    return on risk less the credit spread's, the expiry it clusters on, and the debit row."""
    by = {(r["symbol"], r["date"], r["side"]): r for r in credit}
    out = []
    for r in debit:
        c = by.get((r["symbol"], r["date"], r["side"]))
        if c is not None:
            out.append((r["net"] / r["bp"] - c["net"] / c["bp"], r["cycle"], r))
    return out


def compare(pairs: list[tuple[float, str, dict]]) -> dict:
    """COMPARE_RULE on one arm's pairs: the whole run, each time-half and each name-half, its word."""
    cr = COMPARE_RULE

    def part(keep):
        return clustered_mean([(x, g) for x, g, r in pairs if keep(r)])

    whole = part(lambda r: True)
    halves = {
        "first_half": part(lambda r: r["date"] < cr["halves"]),
        "second_half": part(lambda r: r["date"] >= cr["halves"]),
        "name_half_0": part(lambda r: robustness.name_half(r["symbol"]) == 0),
        "name_half_1": part(lambda r: robustness.name_half(r["symbol"]) == 1),
    }
    if whole["n"] < cr["min_entries"] or whole["t"] is None:
        word = ck.NO_VERDICT
    elif whole["t"] >= cr["t_bar"] and all(h["mean"] is not None and h["mean"] > 0 for h in halves.values()):
        word = ck.PASS
    else:
        word = ck.FAIL
    return {"whole": whole, **halves, "verdict": word}


def vix_band(close: float | None) -> str:
    """The declared band of a VIX close: under 15, 15 to 20, over 20; `NO_CLOSE` without one."""
    if close is None:
        return NO_CLOSE
    low, high = SPEC["vix_bands"]["edges"]
    return VIX_BANDS[0] if close < low else VIX_BANDS[1] if close <= high else VIX_BANDS[2]


def by_vix_band(items: list, vix: dict[str, float], figure, day=lambda x: x["date"]) -> dict:
    """`figure` of the items in each declared VIX band, each tagged by Cboe's VIX close on its entry
    session (the entry is priced at that close); the ones on a session without a close apart."""
    if not vix:
        return {"words": kit_bands.NO_VIX}
    groups: dict[str, list] = {name: [] for name in VIX_BANDS}
    for x in items:
        groups.setdefault(vix_band(vix.get(day(x))), []).append(x)
    return {name: figure(got) for name, got in groups.items()}


def paired_by_vix_band(pairs: list[tuple[float, str, dict]], vix: dict[str, float]) -> dict:
    """The paired difference, debit less credit, in each VIX band: its mean and clustered t, no word."""
    return by_vix_band(
        pairs, vix, lambda got: clustered_mean([(x, g) for x, g, _ in got]), day=lambda p: p[2]["date"]
    )


def combine(bars: str, test: str) -> str:
    """A pass needs both rules; a failure of either fails it."""
    if ck.FAIL in (bars, test):
        return ck.FAIL
    if bars == ck.PASS and test == ck.PASS:
        return ck.PASS
    return ck.NO_VERDICT


def explain(kit_why: str, bars: str, test: str) -> str:
    """One line on how a judged arm got its combined word."""
    if test == ck.FAIL:
        return (
            f"the debit spread did not beat the credit spread by t {COMPARE_RULE['t_bar']} on the same "
            "entries, or in every time- and name-half"
        )
    if bars == ck.FAIL:
        return f"the bars failed: {kit_why}"
    if test == ck.NO_VERDICT:
        return f"the comparison has under {COMPARE_RULE['min_entries']} paired entries"
    if bars == ck.NO_VERDICT:
        return f"the comparison passed; the bars gave no verdict: {kit_why}"
    return "the comparison and the bars both passed"


def report(rows: list[dict]) -> dict:
    """What the study reports beside the verdict for one group of rows."""
    if not rows:
        return {"n": 0}
    return {
        "n": len(rows),
        "win_rate": sum(1 for r in rows if r["net"] > 0) / len(rows),
        "net": sum(r["net"] for r in rows),
        "mean_net": statistics.fmean(r["net"] for r in rows),
        "mean_return_on_risk": statistics.fmean(r["net"] / r["bp"] for r in rows),
        "mean_risk": statistics.fmean(r["bp"] for r in rows),
    }


def cuts(rows: list[dict]) -> dict:
    """One group of rows by direction, report in the trade, fund or stock, name and year."""
    return {
        "all": report(rows),
        "bull": report([r for r in rows if r.get("side") == "bull"]),
        "bear": report([r for r in rows if r.get("side") == "bear"]),
        "report_in_trade": report([r for r in rows if r.get("report_in_trade") is True]),
        "no_report_in_trade": report([r for r in rows if r.get("report_in_trade") is False]),
        "report_not_known": report([r for r in rows if r.get("report_in_trade") is None]),
        "funds": report([r for r in rows if r.get("symbol") in FUNDS]),
        "stocks": report([r for r in rows if r.get("symbol") not in FUNDS]),
        "names": {s: report([r for r in rows if r.get("symbol") == s]) for s in NAMES},
        "years": {
            y: report([r for r in rows if r["date"][:4] == y]) for y in sorted({r["date"][:4] for r in rows})
        },
    }


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None, vix: dict | None = None) -> dict:
    """The kit's verdict block on each debit spread's low-rank entries by RULE (the floor), then the
    declared test: a pass also needs COMPARE_RULE against the credit spread on the same entries.
    Beside it, never judged: the same comparison at any other rank, the credit spread and each debit
    spread at any other rank under the same bars, the cuts (by VIX band too, from `vix`, Cboe's closes
    in the market files when None), the cost stress and the skips."""
    extra = extra or {}
    vix = volindex.closes("VIX") if vix is None else vix
    credit = extra.get(CREDIT) or {}
    rest = extra.get("rest") or {}
    judged = {a: arms.get(a, []) for a in arms}
    block = study_run.with_reasons(kit_rule.evaluate(RULE, judged))
    doc = {"licence": common.LICENSE, "item": 172, **block}
    doc["comparison"], doc["comparison_at_other_ranks"], doc["comparison_by_vix_band"] = {}, {}, {}
    for a, rows in judged.items():
        low_pairs = paired(rows, credit.get("low") or [])
        rest_pairs = paired(rest.get(a) or [], credit.get("rest") or [])
        test = compare(low_pairs)
        arm = block["arms"][a]
        bars = arm["verdict"]
        arm["bars_verdict"] = bars
        arm["why"] = explain(arm.get("why", ""), bars, test["verdict"])
        arm["verdict"] = block["verdict"][a] = combine(bars, test["verdict"])
        doc["comparison"][a] = test
        doc["comparison_at_other_ranks"][a] = compare(rest_pairs)
        doc["comparison_by_vix_band"][a] = {
            "low_rank": paired_by_vix_band(low_pairs, vix),
            "other_ranks": paired_by_vix_band(rest_pairs, vix),
        }
    doc["verdict"], doc["arms"] = block["verdict"], block["arms"]
    doc["compare_rule"] = COMPARE_RULE
    doc["spec"] = SPEC
    doc["names"] = list(NAMES)
    doc["reported"] = study_run.reported_beside(block, judged, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, judged, RULE["splits"])
    side = {f"{a}-rest": rows for a, rows in rest.items() if rows}
    side.update({f"{CREDIT}-{band}": rows for band, rows in credit.items() if rows})
    if side:
        own = study_run.with_reasons(kit_rule.evaluate(RULE, side))
        doc["beside"] = {
            k: {**{x: y for x, y in v.items() if x in ("verdict", "why", "parts")}, "report": report(side[k])}
            for k, v in own["arms"].items()
        }
    doc["cuts"] = {a: cuts(rows) for a, rows in {**judged, **side}.items()}
    doc["cuts_by_vix_band"] = {a: by_vix_band(rows, vix, report) for a, rows in {**judged, **side}.items()}
    doc["cost_stress"] = {
        a: robustness.cost_stress([r["net"] for r in rows], [r["fees"] + r["slippage"] for r in rows])
        for a, rows in judged.items()
        if len(rows) > 1 and all("fees" in r for r in rows)
    }
    doc["planned_mde"] = {}
    for a, rows in judged.items():
        by_cycle: dict[str, list[float]] = defaultdict(list)
        for x, g, _ in paired(rows, credit.get("low") or []):
            by_cycle[g].append(x)
        means = [statistics.fmean(v) for v in by_cycle.values()]
        doc["planned_mde"][a] = (
            robustness.planned_mde(means, len(means), paired=True) if len(means) > 1 else None
        )
    for k in ("skips", "dropped", "planned", "reports_sha256"):
        if k in extra:
            doc[k] = extra[k]
    doc["corrections"] = list(REPLAY_CORRECTIONS)
    return doc


# ------------------------------------------------------------------------------------------------
# The plan: the signals (public daily bars), the report dates and the paths.


def signal_entries(dates: list[str], runs: dict[str, list], sides: dict[str, str]) -> list[dict]:
    """One entry per session and direction from a name's setup runs: the session after each signal,
    the setups that signalled it listed. `runs` is {setup: trades with `.entry`, an index into
    `dates`}; `sides` maps a setup to the credit side the list sells on it (`P` is bullish)."""
    found: dict[tuple[str, str], list[str]] = defaultdict(list)
    for setup, trades in runs.items():
        side = "bull" if sides[setup] == "P" else "bear"
        for t in trades:
            if t.entry + 1 < len(dates):
                found[(dates[t.entry + 1], side)].append(setup)
    return [{"entry": d, "side": s, "setups": sorted(set(v))} for (d, s), v in sorted(found.items())]


def plan_entries(by_name: dict[str, list[dict]]) -> dict:
    """The entries with a declared expiry 30 to 45 days out, per name, and how many had none."""
    monthlies = monthly_expiries()
    entries, without = [], 0
    for sym in NAMES:
        for e in by_name.get(sym, []):
            exp = expiry_for(e["entry"], monthlies)
            if exp is None:
                without += 1
            else:
                entries.append({"symbol": sym, **e, "expiry": exp})
    return {"entries": entries, "no_expiry": without}


def read_signals() -> dict[str, list[dict]]:
    """Each declared name's entries from the technicals history store, as of its last bar."""
    from cherrypick.technicals import creditspreads, setups, store, study
    from cherrypick.technicals import paths as tech_paths

    conn = store.connect(tech_paths.history_db())
    try:
        out = {}
        for sym in NAMES:
            nm = study.load(conn, sym, date.today().isoformat())
            if nm is not None:
                runs = {sid: setups.run(sid, nm.readings) for sid in creditspreads.SPREAD_SIDE}
                out[sym] = signal_entries(nm.dates, runs, creditspreads.SPREAD_SIDE)
        return out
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
            df = yf.Ticker(s.replace(".", "-")).get_earnings_dates(limit=60)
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
    """One path per declared name and monthly expiry, from 66 days before it through the expiry (the
    rank's readings need every one): a path the store already holds whole when one covers those
    dates, its own dates kept so the fetch rows find it done; else the 66-day path."""
    out = []
    for exp in monthly_expiries():
        start = (date.fromisoformat(exp) - timedelta(days=PATH_DAYS)).isoformat()
        for sym in NAMES:
            held = sorted(w for w in stored.get((sym, exp), []) if w[0] <= start and w[1] == exp)
            s0, s1 = held[-1] if held else (start, exp)
            out.append({"symbol": sym, "expiration": exp, "start": s0, "through": s1})
    return out


def requests() -> list[dict]:
    """The plan: write the entries and the report dates beside the requests, and return the paths."""
    results = common.out_dir(172)
    write_text_atomic(results / "plan.json", json.dumps({"spec": SPEC, **plan_entries(read_signals())}))
    stocks = [s for s in NAMES if s not in FUNDS]
    write_text_atomic(results / "reports.json", json.dumps(fetch_reports(stocks), indent=1))
    conn = chainsource.chain_store()
    try:
        return path_requests(stored_paths(conn))
    finally:
        conn.close()


# ------------------------------------------------------------------------------------------------
# The run.


def path_days(inputs, sym: str, expiry: str) -> list[str]:
    """The trading days inside a declared path's requested dates, from the calendar, so no read scans
    the store for them: a day the store holds no chain for reads as None."""
    out: set[str] = set()
    for start, through in inputs.windows.get((sym, expiry), []):
        d, end = date.fromisoformat(start), date.fromisoformat(through)
        while d <= end:
            if cal.is_trading_day(d):
                out.add(d.isoformat())
            d += timedelta(days=1)
    return sorted(out)


def coverage_floor() -> dict:
    """The store's quality report, which the declared coverage floor is read against."""
    from cherrypick.backtest import paths

    path = paths.results_dir() / "quality" / "eod_chains.json"
    if not path.exists():
        raise SystemExit(f"no store quality report at {path}: the coverage floor cannot be read")
    return json.loads(path.read_text(encoding="utf-8"))


def meets_floor(quality: dict | None, entries: list[dict]) -> tuple[list[dict], list[str]]:
    """The entries in name-years that meet the declared coverage floor, and why each other was dropped.
    `quality` None (a test's invented store) keeps every entry."""
    if quality is None:
        return entries, []
    from cherrypick.backtest import storequality

    c = SPEC["coverage"]
    short: dict[tuple[str, str], list[str]] = {}
    for t in entries:
        key = (t["symbol"], t["entry"][:4])
        if key not in short:
            short[key] = storequality.meets(
                quality, key[0], [key[1]], min_two_sided=c["min_two_sided"], min_strikes=c["min_strikes"]
            )
    kept = [t for t in entries if not short[(t["symbol"], t["entry"][:4])]]
    return kept, sorted(r for rs in short.values() for r in rs)


def trades(
    inputs: chainsource.Inputs, conn, rep: core_progress.Reporter, *, quality="read", rate=None
) -> common.Fills:
    """Every planned entry priced as each debit spread and as the credit spread, with its rank: each
    debit spread's low-rank entries as a judged arm, the rest and the credit spread as extras. Reads
    the store only through `inputs`, and reports each chain read, overall and per name."""
    folder = inputs.file.parent
    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
    raw = (folder / "reports.json").read_bytes()
    reports = json.loads(raw)["dates"]
    names = [s for s in NAMES if any(k[0] == s for k in inputs.keys)]
    if getattr(inputs, "smoke", False):
        names = names[:SMOKE_NAMES]
    by_name: dict[str, list[str]] = {s: [] for s in names}
    for sym, exp, _, _ in inputs.keys:
        if sym in by_name and exp not in by_name[sym]:
            by_name[sym].append(exp)
    covering: dict[str, dict[str, list[str]]] = {s: defaultdict(list) for s in names}
    for s in names:
        for e in by_name[s]:
            for d in path_days(inputs, s, e):
                covering[s][d].append(e)
    todo = [e for e in plan["entries"] if e["symbol"] in by_name]
    rep.split("readings", [s for s in names for _ in covering[s]], unit="days")
    rep.split("entries", [e["symbol"] for e in todo], unit="entries")
    priced, skips = [], defaultdict(int)
    for sym in names:
        series: dict[str, float] = {}
        for d in sorted(covering[sym]):
            e = tenor_expiry(d, covering[sym][d])
            if e is not None:
                iv = atm_iv(inputs.chain(conn, sym, d, e))
                if iv is not None:
                    series[d] = iv
            rep.advance("readings", key=sym, current=d)
        for e in (x for x in todo if x["symbol"] == sym):
            entry, exp = e["entry"], e["expiry"]
            held = covering[sym].get(entry, [])
            if exp not in by_name[sym] or exp not in held:
                skips["entry outside the declared paths"] += 1
            elif split_inside(sym, entry, exp):
                skips["a split inside the trade"] += 1
            elif (rank := iv_rank(series, entry)) is None:
                skips["no IV rank"] += 1
            else:
                rep.at("entries", f"{sym} {entry}")
                got = entry_trades(
                    sym, e["side"], entry, exp, inputs.chain(conn, sym, entry, exp),
                    inputs.chain(conn, sym, exp, exp),
                )  # fmt: skip
                if "skip" in got:
                    skips[got["skip"]] += 1
                else:
                    soon = report_in_trade(None if sym in FUNDS else reports.get(sym, []), entry, exp)
                    priced.append({**e, **got, "rank": rank, "report_in_trade": soon})
                    for n, t in got["structures"].items():
                        if "skip" in t:
                            skips[f"{n}: {t['skip']}"] += 1
            rep.advance("entries", key=sym, current=entry)
    priced, dropped = meets_floor(coverage_floor() if quality == "read" else quality, priced)
    rate = rate or common.rate_reader(RATE_STALE_DAYS)
    priced.sort(key=lambda e: (e["entry"], e["symbol"], e["side"]))
    low_edge = SPEC["low_rank_under"]

    def rows(name: str, low: bool) -> list[dict]:
        return [
            row(e, name, rate(e["entry"]))
            for e in priced
            if "skip" not in e["structures"][name] and (e["rank"] < low_edge) == low
        ]

    extra = {
        "rest": {a: rows(a, False) for a in ARMS},
        CREDIT: {"low": rows(CREDIT, True), "rest": rows(CREDIT, False)},
        "skips": dict(skips),
        "dropped": dropped,
        "planned": {"entries": len(plan["entries"]), "no_expiry": plan.get("no_expiry")},
        "reports_sha256": hashlib.sha256(raw).hexdigest(),
    }
    return common.Fills({a: rows(a, True) for a in ARMS}, extra=extra)


def main(argv: list[str] | None = None) -> int:
    """`plan` and `study` (`--smoke`, `--out`), run by the kit (`common.step`): the requests file, the
    progress file, the rows beside the result (`trades.jsonl`) and the result, a smoke marked."""
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(args, 172, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
