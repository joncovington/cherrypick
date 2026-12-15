"""Item 125: the skate band's range, back-to-back true-range blocks against the rolling high-low.

The declaration is research/edge-hypotheses-plan.md section 125; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

- `plan`: pick the names, read their report dates, lay out every entry (one position per name at a
  time, a listed expiry 12 to 16 calendar days out), figure each entry's three bands from the
  split-adjusted daily bars, and write the entries (`plan.json`) and the chain requests this study
  needs (`path_requests.json`, one entry session per request) beside each other.
- `study`: price every entry's strike under each band from its entry chain, settle it at the
  expiry close, and judge each side's block-less-current difference per expiry cycle by the
  declared RULE (the kit's three bars over one holdout part, Holm across the two sides, a coverage floor),
  written to `{results}/results.json` with what is reported beside it.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core import calendar as cal
from cherrypick.core import fees, legbars, treasury
from cherrypick.core import progress as core_progress
from cherrypick.core import robustness as core_robustness
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import checks as ck
from cherrypick.backtest.study import reported as kit_reported
from cherrypick.backtest.study import rows as kit_rows
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run
from cherrypick.backtest.study.inputs import Inputs

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = (
    {
        "on": "2026-12-09",
        "what": "A leg is priced when its quote is two-sided; core.legbars' spread bar (10% of the mid "
        "or a nickel, set from intraday readings) no longer drops it, and the subset of pairs whose legs "
        "pass it is reported beside the verdict, never judged. Each band's leg is counted in the skips "
        "on its own, not only the first that failed.",
        "why": "The bar was set from intraday readings and the store holds end-of-day quotes, so it "
        "left out entries the costs already charge for; the skips named the first band checked when "
        "both failed.",
        "decided": "user, 2026-12-09, after reading the first result: its verdict, its coverage and its "
        "skip reasons",
        "before_read": False,
    },
)

#: The pass rule as data, filled by the declaration before any run. Every None must become a value:
#: the kit refuses a rule with one, so nothing is judged until the declaration says how.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 125},
    "delta": True,
    # The suite's split is 2020-01-01; the store's pre-2020 14-day chains are too few to judge (the
    # owner's call, 2026-12-08), so there is no design part: every cycle from 2021 is holdout.
    "splits": [],
    "holm": {"alpha": 0.05, "bars": ["capital", "delta"]},
    "coverage": {"max_skipped_share": 0.10},
}

#: The trade, declared (the plan's section 125 states each in words).
SPEC = {
    "first_entry": "2021-01-04",
    "dte": (12, 16),
    "haircut": 0.75,
    "neighbours": (0.65, 0.85),
    "smoothing": 10,
    "hv_returns": 30,
    "cost_stress": 1.5,  # reported beside the verdict, never judged
    "cost_reported": 2.0,
    "stress_fill_frac": 0.25,
    "universe": {"min_two_sided": 0.60, "min_strikes": 15},
    "report_due_days": 80,
    "report_gap_days": 120,
}
SIDES = ("put", "call")
BANDS = ("current", "block", "hv")
JUDGED = tuple(f"{s}:block-current" for s in SIDES)
EPS = 1e-9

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


def out_dir() -> Path:
    from cherrypick.backtest import paths

    d = paths.results_dir() / "research" / "item125"
    d.mkdir(parents=True, exist_ok=True)
    return d


def chain_store():
    import sqlite3

    from cherrypick.backtest import paths, settings

    db = paths.vendor_dir(settings.load()) / "eod_chains.db"
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True)


# ------------------------------------------------------------------------------------------------
# Pure: the bands.


def _rng(highs, lows, closes, i: int, n: int, true_range: bool) -> float | None:
    """The highest high less the lowest low of the n sessions ending at i; with `true_range` the close
    before them joins both ends. None before the history reaches."""
    if i - n < 0:
        return None
    hh, ll = max(highs[i - n + 1 : i + 1]), min(lows[i - n + 1 : i + 1])
    if true_range:
        pc = closes[i - n]
        hh, ll = max(hh, pc), min(ll, pc)
    return hh - ll


def current_range(highs, lows, closes, i: int, n: int, smoothing: int) -> float | None:
    """`technicals skate`'s range: the mean of the last `smoothing` sessions' n-session high-low."""
    got = [_rng(highs, lows, closes, i - k, n, False) for k in range(smoothing)]
    return None if any(g is None for g in got) else sum(got) / smoothing


def block_range(highs, lows, closes, i: int, n: int, blocks: int) -> float | None:
    """The mean of `blocks` back-to-back n-session true ranges, the last ending at i."""
    got = [_rng(highs, lows, closes, i - k * n, n, True) for k in range(blocks)]
    return None if any(g is None for g in got) else sum(got) / blocks


def hv_move(closes, i: int, n: int, returns: int) -> float | None:
    """The close times its `returns`-day historical volatility (sample deviation of daily log returns,
    times the root of 252) times the root of n/252: a one-sigma move over n sessions."""
    if i - returns < 0:
        return None
    rs = [math.log(closes[j] / closes[j - 1]) for j in range(i - returns + 1, i + 1)]
    m = sum(rs) / returns
    hv = math.sqrt(sum((r - m) ** 2 for r in rs) / (returns - 1) * 252)
    return closes[i] * hv * math.sqrt(n / 252)


def offsets(highs, lows, closes, i: int, n: int) -> dict[str, float] | None:
    """Each band's distance from the close at session i (before any haircut for the two ranges), or
    None when a band's history does not reach."""
    s = SPEC["smoothing"]
    got = {
        "current": current_range(highs, lows, closes, i, n, s),
        "block": block_range(highs, lows, closes, i, n, s),
        "hv": hv_move(closes, i, n, SPEC["hv_returns"]),
    }
    return None if any(v is None for v in got.values()) else got


def band_level(close: float, offset: float, band: str, side: str, haircut: float) -> float:
    """The strike line: the close less the offset for a put, plus it for a call. The HV band carries
    no haircut (its own multiplier is one sigma)."""
    off = offset if band == "hv" else haircut * offset
    return close - off if side == "put" else close + off


# ------------------------------------------------------------------------------------------------
# Pure: the calendar and the entries.


def weekly_expiry(friday: date) -> date:
    """The week's expiry: its Friday, or the trading day before on a holiday."""
    return friday if cal.is_trading_day(friday) else cal.previous_trading_day(friday)


def expiry_for(d: date) -> date | None:
    """The one weekly expiry 12 to 16 calendar days after `d` (a five-day span holds at most one)."""
    lo, hi = SPEC["dte"]
    for k in range(lo, hi + 1):
        f = d + timedelta(days=k)
        if f.weekday() == 4:
            e = weekly_expiry(f)
            return e if lo <= (e - d).days <= hi else None
    return None


def sessions_to(sessions: list[str], i: int, expiry: str) -> int:
    """N: the trading sessions after session i through the expiry."""
    n = 0
    for s in sessions[i + 1 :]:
        if s > expiry:
            break
        n += 1
    return n


def earnings_state(reports: list[str], start: str, end: str) -> str:
    """`crosses` when a report falls from start through end; `clear` when none does and the calendar
    shows the quarter around the span; else `unknown`, which is never clear (item 25's reading)."""
    if any(start <= r <= end for r in reports):
        return "crosses"
    prev = max((r for r in reports if r < start), default=None)
    nxt = min((r for r in reports if r > end), default=None)
    if prev is None:
        return "unknown"
    gap = lambda a, b: (date.fromisoformat(b) - date.fromisoformat(a)).days  # noqa: E731
    if nxt is not None:
        return "clear" if gap(prev, nxt) <= SPEC["report_gap_days"] else "unknown"
    return "clear" if gap(prev, end) < SPEC["report_due_days"] else "unknown"


def plan_name(
    sym: str, bars: list, reports: list[str], listed, last_entry: str
) -> tuple[list[dict], Counter]:
    """One name's entries. `bars` are the split-adjusted daily bars (date, high, low, close,
    price_factor); `listed(entry, expiry)` says whether the expiry can be priced on that session (held
    in the store, or fetchable). Flat after each expiry; a half day is never an entry day; a span that
    holds a report (or an unknown one) or a split is not entered."""
    dates = [b.date for b in bars]
    at = {d: k for k, d in enumerate(dates)}
    hi, lo, cl = [b.high for b in bars], [b.low for b in bars], [b.close for b in bars]
    pf = [b.price_factor for b in bars]
    out: list[dict] = []
    why: Counter = Counter()
    flat_after = ""
    for i, d in enumerate(dates):
        if d < SPEC["first_entry"] or d > last_entry or d <= flat_after:
            continue
        day = date.fromisoformat(d)
        if cal.is_early_close(day):
            why["half_day"] += 1
            continue
        e = expiry_for(day)
        if e is None:
            continue
        exp = e.isoformat()
        j = at.get(exp)
        if j is None:
            why["no_expiry_bar"] += 1
            continue
        if abs(pf[j] - pf[i]) > EPS:
            why["split"] += 1
            continue
        state = earnings_state(reports, d, exp)
        if state != "clear":
            why["earnings" if state == "crosses" else "earnings_unknown"] += 1
            continue
        if not listed(d, exp):
            why["not_held"] += 1
            continue
        n = sessions_to(dates, i, exp)
        offs = offsets(hi, lo, cl, i, n)
        if offs is None:
            why["short_history"] += 1
            continue
        raw = 1.0 / pf[i]  # adjusted price x raw = the price that session quoted
        out.append({
            "symbol": sym, "entry": d, "expiry": exp, "n": n,
            "close": round(cl[i] * raw, 6), "settle": round(cl[j] * raw, 6),
            "offsets": {k: round(v * raw, 6) for k, v in offs.items()},
        })  # fmt: skip
        flat_after = exp
    return out, why


def path_requests(entries: list[dict]) -> list[dict]:
    """One request per entry: its entry session's chain on its expiry. Ordered by entry so the 20-path
    sample holds whole early cycles for the smoke."""
    keys = sorted({(e["entry"], e["symbol"], e["expiry"]) for e in entries})
    return [{"symbol": s, "expiration": x, "start": d, "through": d} for d, s, x in keys]


# ------------------------------------------------------------------------------------------------
# Pure: one leg, entered at the entry chain, held to expiry.


def _mid(q: dict) -> float:
    return (q["bid"] + q["ask"]) / 2.0


def spread_ok(q: dict | None) -> bool:
    """`core.legbars`' spread bar on one leg: two-sided, within 10% of its mid or a nickel. The store
    holds no open interest, so that bar is not read."""
    return bool(q) and legbars.two_sided(q) and legbars._tight(q["ask"] - q["bid"], _mid(q), legbars.LEG_BARS)


def pick_strike(chain, side: str, level: float) -> dict | None:
    """The first listed strike at or below the level for a put, at or above it for a call."""
    right = "P" if side == "put" else "C"
    ks = chain.by[right]
    if side == "put":
        below = [k for k in ks if k <= level + EPS]
        return ks[max(below)] if below else None
    above = [k for k in ks if k >= level - EPS]
    return ks[min(above)] if above else None


def leg_trade(symbol: str, chain, side: str, level: float, settle: float, close: float) -> dict:
    """One short option at the band level, held to expiry and settled at intrinsic, or {"skip": why}.
    Costs: the broker's opening fee, the suite's slippage model, $5 for an in-the-money settlement;
    `slip_q` is the same leg at a quarter of the spread, for the stress fill. Any two-sided quote is
    sold, its spread charged by the costs; `tight` says whether it passes `core.legbars`' spread bar,
    for the subset reported beside the verdict."""
    if chain is None:
        return {"skip": "no chain"}
    if chain.forward is None:
        return {"skip": "no forward"}
    q = pick_strike(chain, side, level)
    if q is None:
        return {"skip": "no strike"}
    if not legbars.two_sided(q):
        return {"skip": "one-sided"}
    delta = chain.delta(q)
    if delta is None:
        return {"skip": "no delta"}
    right = q["right"]
    k = q["strike"]
    owed = 100.0 * max(0.0, (k - settle) if right == "P" else (settle - k))
    credit = 100.0 * _mid(q)
    slip = fees.slippage_dollars([q], 1, {}, symbol=symbol)
    slip_q = fees.slippage_dollars(
        [q], 1, {"tastytrade_costs": {"slippage_frac_of_spread": SPEC["stress_fill_frac"]}}, symbol=symbol
    )
    fee = fees.ic_open_fee(symbol, 1, legs=1, sell_legs=1, ndigits=4)
    settlement = fees.ic_expire_fee(1) if owed > 0 else 0.0
    return {
        "strike": k,
        "credit": credit,
        "owed": owed,
        "fees": fee,
        "slip": slip,
        "slip_q": slip_q,
        "settlement": settlement,
        "net": credit - owed - fee - slip - settlement,
        "delta": -100.0 * delta,
        "f0": chain.forward,
        "bp": 100.0 * (k if side == "put" else close),
        "tight": spread_ok(q),
    }


def cost_net(t: dict, mult: float, fill: str = "model") -> float:
    """A leg's net with its costs scaled by `mult`, at the model fill or the quarter-spread fill."""
    slip = t["slip_q"] if fill == "quarter" else t["slip"]
    return t["credit"] - t["owed"] - mult * (t["fees"] + slip + t["settlement"])


# ------------------------------------------------------------------------------------------------
# Pure: the kit's rows.


def cycle_rows(
    pairs: list[dict], rate, *, band: str, base: str | None, mult: float = 1.0, fill: str = "model"
) -> list[dict]:
    """The kit's rows, one per expiry: every name's leg under `band` on that expiry summed, less its leg
    under `base` when one is given (the paired difference, `rate` 0: both bands hold the same capital,
    the base's). Each leg's entry delta is financed on the base's capital, so the bill cancels in a
    difference. A row is dated by its earliest entry."""
    by: dict[str, list[dict]] = defaultdict(list)
    for p in pairs:
        by[p["expiry"]].append(p)
    out = []
    for e in sorted(by):
        ps = sorted(by[e], key=lambda p: p["entry"])
        r = rate(ps[0]["entry"])
        ref = base or band
        bp = sum(p[ref]["bp"] for p in ps)
        days = sum(p["days"] * p[ref]["bp"] for p in ps) / bp

        def fin(p: dict, b: str, ref: str = ref, r: float = r) -> float:
            return ck.financed_delta(p[b]["delta"], p[b]["f0"], p["settle"], p[ref]["bp"], r, p["days"])

        net = sum(cost_net(p[band], mult, fill) for p in ps)
        financed = sum(fin(p, band) for p in ps)
        if base is not None:
            net -= sum(cost_net(p[base], mult, fill) for p in ps)
            financed -= sum(fin(p, base) for p in ps)
        out.append({
            "date": ps[0]["entry"], "expiry": e, "net": round(net, 4), "bp": round(bp, 4),
            "days": days, "rate": 0.0 if base is not None else r, "financed": round(financed, 4),
            "entries": len(ps),
        })  # fmt: skip
    return out


def price_pairs(entries: list[dict], chain_for, haircut: float) -> tuple[dict[str, list[dict]], dict]:
    """Each side's priced pairs (every band's leg on one entry) and each side's coverage: an entry is
    eligible when its chain is listed (`chain_for` returns the chain, or None for a path the store
    answered empty, which is not eligible, or raises LookupError for one never answered, which is
    skipped); a listed entry is skipped when the current or the block band's leg cannot be priced,
    each band's reason counted on its own.
    The HV band is reported only: its leg is priced where it can be (`hv` None where not) and never
    decides whether a pair is judged."""
    pairs = {s: [] for s in SIDES}
    cover = {s: {"eligible": [], "skipped": [], "why": Counter()} for s in SIDES}
    for e in entries:
        try:
            chain = chain_for(e)
        except LookupError:
            for s in SIDES:
                cover[s]["eligible"].append(e["entry"])
                cover[s]["skipped"].append(e["entry"])
                cover[s]["why"]["not fetched"] += 1
            continue
        if chain is None:
            continue
        days = max((date.fromisoformat(e["expiry"]) - date.fromisoformat(e["entry"])).days, 1)
        for s in SIDES:
            cover[s]["eligible"].append(e["entry"])
            legs: dict = {}
            failed = False
            for b in BANDS:
                level = band_level(e["close"], e["offsets"][b], b, s, haircut)
                t = leg_trade(e["symbol"], chain, s, level, e["settle"], e["close"])
                if "skip" not in t:
                    legs[b] = t
                elif b == "hv":
                    legs[b] = None
                    cover[s]["why"]["hv (reported only): " + t["skip"]] += 1
                else:
                    cover[s]["why"][f"{b}: {t['skip']}"] += 1
                    failed = True
            if failed:
                cover[s]["skipped"].append(e["entry"])
            else:
                keep = {k: e[k] for k in ("symbol", "entry", "expiry", "settle", "close")}
                pairs[s].append({**keep, "days": days, **legs})
    return pairs, cover


# ------------------------------------------------------------------------------------------------
# The result.


def rate_reader():
    seen: dict[str, float] = {}

    def rate(session: str) -> float:
        if session not in seen:
            got = treasury.yield_before(session, "3m")
            if got is None or (date.fromisoformat(session) - got[0]).days > 10:
                raise SystemExit(f"no Treasury 3-month yield within 10 days before {session}")
            seen[session] = got[1] / 100.0
        return seen[session]

    return rate


def report(rows: list[dict]) -> dict:
    """What the study reports beside the verdict for one arm: the cycles and entries it read."""
    return {"n": len(rows), "entries": sum(r.get("entries", 0) for r in rows)}


def _reported_rule() -> dict:
    """The rule for what is reported beside the verdict: the same bars and split, no Holm and no
    coverage floor (those belong to the judged sides)."""
    return {k: v for k, v in RULE.items() if k not in ("holm", "coverage")}


def _side_reads(block: dict) -> dict[str, set[int]]:
    """Each side's parts its judged verdict read, so nothing beside it shows an unread holdout."""
    reads = kit_reported.read_parts(block)
    return {s: reads.get(f"{s}:block-current", set()) for s in SIDES}


def beside(
    pairs: dict[str, list[dict]], block: dict, rate, rep: core_progress.Reporter | None = None
) -> dict:
    """Everything reported beside the verdict, each side cut to the parts its verdict read: each
    band's own legs under the same bars, the HV band against the current one, the costs at 1.5 and 2
    times, the quarter-spread fill, the haircut neighbours, each band's mean distance from the close,
    the pairs whose current and block legs both pass `core.legbars`' spread bar (`@spread bar`, with
    their share), the per-name sign count, each name-half's mean difference, and the smallest difference per
    cycle on capital the read cycles could detect (`core.robustness.planned_mde`)."""
    splits = RULE["splits"]
    reads = _side_reads(block)
    out: dict = {}
    for s in SIDES:
        ps = kit_reported.only_read([{**p, "date": p["entry"]} for p in pairs[s]], reads[s], splits)
        if not ps:
            out[s] = {"read": "nothing: the side held no pairs"}
            continue
        with_hv = [p for p in ps if p["hv"] is not None]
        arms = {b: cycle_rows(ps, rate, band=b, base=None) for b in ("current", "block")}
        if with_hv:
            arms["hv"] = cycle_rows(with_hv, rate, band="hv", base=None)
            arms["hv-current"] = cycle_rows(with_hv, rate, band="hv", base="current")
        for m in (SPEC["cost_stress"], SPEC["cost_reported"]):
            arms[f"block-current@costs x{m}"] = cycle_rows(ps, rate, band="block", base="current", mult=m)
        arms["block-current@quarter fill"] = cycle_rows(
            ps, rate, band="block", base="current", fill="quarter"
        )
        tight = [p for p in ps if p["block"]["tight"] and p["current"]["tight"]]
        if tight:
            arms["block-current@spread bar"] = cycle_rows(tight, rate, band="block", base="current")
        if rep is not None:
            rep.at("bars", s)
        own = study_run.with_reasons(kit_rule.evaluate(_reported_rule(), arms))
        if rep is not None:
            rep.advance("bars", key=s)
        per_name: dict[str, float] = defaultdict(float)
        halves: dict[int, list[float]] = defaultdict(list)
        for p in ps:
            d = cost_net(p["block"], 1.0) - cost_net(p["current"], 1.0)
            per_name[p["symbol"]] += d
            halves[core_robustness.name_half(p["symbol"])].append(d)
        dist = {
            b: sum(abs(p[b]["strike"] - p["close"]) / p["close"] for p in got) / len(got)
            for b in BANDS
            if (got := [p for p in ps if p[b] is not None])
        }
        same = sum(1 for p in ps if p["block"]["strike"] == p["current"]["strike"])
        diff = cycle_rows(ps, rate, band="block", base="current")
        mde = core_robustness.planned_mde([r["net"] / r["bp"] for r in diff], len(diff))
        out[s] = {
            "bars": {
                a: {k: v for k, v in b.items() if k in ("verdict", "why", "parts")}
                for a, b in own["arms"].items()
            },
            "mean_distance": dist,
            "same_strike_share": same / len(ps),
            "spread_bar_share": len(tight) / len(ps),
            "names_block_ahead": sum(1 for v in per_name.values() if v > 0),
            "names_block_behind": sum(1 for v in per_name.values() if v < 0),
            "names": len(per_name),
            "name_halves_mean_difference": {str(h): sum(v) / len(v) for h, v in sorted(halves.items())},
            "mde_per_cycle_on_capital": mde,
        }
    return out


def neighbours(entries: list[dict], chain_for, block: dict, rate, rep: core_progress.Reporter) -> dict:
    """The block-less-current difference at the haircut's neighbours, each side cut to the parts its
    verdict read: reported, never used to re-choose. Each pass reports overall and per symbol."""
    splits = RULE["splits"]
    reads = _side_reads(block)
    out: dict = {}
    for h in SPEC["neighbours"]:
        phase = f"haircut {h}"
        rep.split(phase, [e["symbol"] for e in entries], unit="entries")

        def counted(e: dict, phase: str = phase):
            try:
                return chain_for(e)
            finally:
                rep.advance(phase, key=e["symbol"], current=e["entry"])

        pairs, _ = price_pairs(entries, counted, h)
        arms = {}
        for s in SIDES:
            ps = kit_reported.only_read([{**p, "date": p["entry"]} for p in pairs[s]], reads[s], splits)
            if ps:
                arms[f"{s}:block-current"] = cycle_rows(ps, rate, band="block", base="current")
        if arms:
            rep.at(phase, "the kit's bars")
            got = study_run.with_reasons(kit_rule.evaluate(_reported_rule(), arms))
            out[str(h)] = {
                a: {k: v for k, v in b.items() if k in ("verdict", "why")} for a, b in got["arms"].items()
            }
    return out


def result_doc(arms: dict[str, list[dict]], coverage: dict | None = None) -> dict:
    """The result: the kit's verdict block judged by RULE with each arm's one-line `why`, the shape the
    queue records a verdict from (`cherrypick.core.studyresult`), and what is reported beside it.
    `coverage` is each arm's eligible and skipped entry dates; without it every row counts as one
    eligible entry with none skipped."""
    if coverage is None:
        coverage = {a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()}
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": "derived from licensed vendor data: never commit or publish", "item": 125, **block}
    # Everything reported beside the verdict covers only the parts each arm's verdict read.
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    # Year by year over the same parts, with the market each year: reported, never judged (#1770).
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    return doc


def rows_file(arms: dict[str, list[dict]], doc: dict) -> list[dict]:
    """The rows file beside the result (`study.rows`): each arm's trades over the run, cut to the parts
    its verdict read, under the one fill `model`, so the study can be compared with others."""
    days = sorted(r["date"] for rows in arms.values() for r in rows)
    span = {"from": days[0], "through": days[-1]} if days else {"from": "", "through": ""}
    return kit_rows.lines(
        study="item125", block=doc, inputs=doc["inputs"], by_fill={"model": arms}, verdict_fill="model",
        judged=span,
    )  # fmt: skip


# ------------------------------------------------------------------------------------------------
# The plan (reads the history store, the chain store's path records, report dates; no price).


def pick_names() -> dict:
    """The names: every stock in the skate universe today (hindsight), leveraged and other funds
    left out and named."""
    from cherrypick.technicals import liquidity, securities, skate

    lev = set(skate.leveraged_funds())
    tradable = sorted(
        {s for s, v in liquidity.load().items() if v.get("verdict") == liquidity.TRADABLE}
        | liquidity.reference_tradable()
    )
    day = date.today().isoformat()
    rows, _ = securities.latest(day)
    types = {r["symbol"]: r.get("type") for r in rows}
    stocks, left = [], {}
    for s in tradable:
        ss, bs = s.replace("/", "."), s.replace(".", "/")
        if ss in lev or bs in lev:
            left[s] = "leveraged, inverse or volatility fund"
        elif (types.get(ss) or types.get(bs)) in skate.FUND_TYPES:
            left[s] = "fund"
        else:
            stocks.append(s)
    return {
        "label": "the skate universe's stocks, today's list: hindsight",
        "names": stocks,
        "left_out": left,
    }


def quality_years(doc: dict, sym: str) -> tuple[set[str], set[str]]:
    """The years the name's chains meet the store's quality floor (`storequality.meets`) in the
    store's quality report `doc`, and the years the report holds no quotes for at all (never fetched:
    from 2021 they are fetched, and the floor cannot be read before they are)."""
    from cherrypick.backtest import storequality

    u = SPEC["universe"]
    ok, unread = set(), set()
    for y in range(int(SPEC["first_entry"][:4]), date.today().year + 1):
        short = storequality.meets(
            doc, sym, [str(y)], min_two_sided=u["min_two_sided"], min_strikes=u["min_strikes"]
        )
        if not short:
            ok.add(str(y))
        elif all(r.endswith("no quotes") for r in short):
            unread.add(str(y))
    return ok, unread


def fetch_reports(names: list[str], rep: core_progress.Reporter | None = None) -> dict:
    """Each stock's report dates: Yahoo's (yfinance) from late 2014, joined with Dolt's earnings
    calendar from 2020, so a date one source misses the other may hold. Read once into the results folder;
    the study reads only that file."""
    import yfinance as yf
    from cherrypick.technicals import land

    got: dict[str, set[str]] = defaultdict(set)
    failed = []
    if rep is not None:
        rep.split("report dates", names, unit="names")
    for s in names:
        if rep is not None:
            rep.at("report dates", s)
        try:
            df = yf.Ticker(s.replace(".", "-")).get_earnings_dates(limit=60)
            for ts in df.index:
                got[s].add(ts.tz_convert("America/New_York").date().isoformat())
        except Exception as exc:  # noqa: BLE001 -- a name Yahoo cannot answer keeps Dolt's dates only
            failed.append(f"{s}: {type(exc).__name__}")
        if rep is not None:
            rep.advance("report dates", key=s, current=s)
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
    return {"source": "Yahoo via yfinance, joined with Dolt earnings_calendar", "failed": failed,
            "dates": {s: sorted(got.get(s, set())) for s in names}}  # fmt: skip


def plan(rep=None) -> dict:
    from cherrypick.technicals import paths as tpaths
    from cherrypick.technicals import skate, store

    from cherrypick.backtest import paths as bpaths

    quality = json.loads((bpaths.results_dir() / "quality" / "eod_chains.json").read_text(encoding="utf-8"))
    uni = pick_names()
    names = uni["names"]
    reports = fetch_reports(names, rep)
    hist = store.connect(tpaths.history_db())
    entries: list[dict] = []
    dropped: dict[str, dict] = {}
    if rep is not None:
        rep.split("names", names, unit="names")
    try:
        for sym in names:
            bars = skate.price_bars(hist, sym)
            if len(bars) < 300:
                dropped[sym] = {"short history": 1}
                continue
            good, unread = quality_years(quality, sym)
            last_entry = (date.fromisoformat(bars[-1].date) - timedelta(days=SPEC["dte"][1])).isoformat()

            def listed(d: str, exp: str, good: set[str] = good, unread: set[str] = unread) -> bool:
                return d[:4] in good or d[:4] in unread

            got, why = plan_name(sym, bars, reports["dates"].get(sym, []), listed, last_entry)
            for e in got:
                # A year the store had not read is held to the floor by the study, on what it fetched.
                e["unread"] = e["entry"][:4] in unread
            entries += got
            dropped[sym] = dict(why)
            if rep is not None:
                rep.advance("names", key=sym)
    finally:
        hist.close()
    entries.sort(key=lambda e: (e["entry"], e["symbol"]))
    return {"spec": SPEC, "universe": uni, "reports": reports, "dropped": dropped, "entries": entries}


def cmd_plan(args) -> int:
    out = Path(args.out).parent if args.out else out_dir()
    with study_run.reporter("125-plan", False) as rep:
        doc = plan(rep)
    write_text_atomic(out / "plan.json", json.dumps(doc))
    path = Path(args.out) if args.out else out / "path_requests.json"
    write_text_atomic(path, json.dumps({"requests": path_requests(doc["entries"])}, indent=1))
    print(
        json.dumps(
            {"written": str(path), "entries": len(doc["entries"]), "names": len(doc["universe"]["names"])}
        )
    )
    return 0


# ------------------------------------------------------------------------------------------------
# The study.


def chain_reader(inputs: Inputs, conn):
    """`chain_for(entry)`: the entry session's chain, None for a path the store answered empty (not
    listed), LookupError for one it never answered. A path an earlier study already fetched counts as
    answered when the session has quotes."""

    def chain_for(e: dict):
        ch = inputs.chain(conn, e["symbol"], e["entry"], e["expiry"])
        if ch is not None:
            return ch
        st = conn.execute(
            "SELECT status FROM eod_chain_paths "
            "WHERE symbol = ? AND expiration = ? AND start = ? AND through = ?",
            (e["symbol"], e["expiry"], e["entry"], e["entry"]),
        ).fetchone()
        if st and st[0] == "empty":
            return None
        raise LookupError(f"{e['symbol']} {e['expiry']} on {e['entry']} not answered")

    return chain_for


def fetched_floor(
    conn, entries: list[dict], rep: core_progress.Reporter | None = None
) -> dict[str, list[str]]:
    """The quality floor on each name-year the plan could not read (from 2021, not yet fetched when
    it ran), measured as `storequality` measures a year but on the chains the study fetched for it:
    why each such name-year falls short. A name-year with nothing fetched is not judged here; its
    entries are unlisted or skipped as they come."""
    from cherrypick.backtest import storequality

    agg: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0, 0])  # rows, two-sided, chains
    unread = [e for e in entries if e.get("unread")]
    if rep is not None:
        rep.split("quality floor", [e["symbol"] for e in unread], unit="entries")
    for e in unread:
        if rep is not None:
            rep.advance("quality floor", key=e["symbol"], current=e["entry"])
        n, two = conn.execute(
            "SELECT COUNT(*), SUM(CASE WHEN bid > 0 AND ask >= bid THEN 1 ELSE 0 END) "
            "FROM eod_chain_quotes WHERE symbol = ? AND session = ? AND expiration = ?",
            (e["symbol"], e["entry"], e["expiry"]),
        ).fetchone()
        if n:
            a = agg[(e["symbol"], e["entry"][:4])]
            a[0], a[1], a[2] = a[0] + n, a[1] + (two or 0), a[2] + 1
    u = SPEC["universe"]
    out = {}
    for (sym, y), (n, two, chains) in sorted(agg.items()):
        year = {"two_sided": round(two / n, 4), "strikes_per_chain": round(n / chains / 2, 1)}
        short = storequality.meets(
            {"quotes": {sym: {y: year}}},
            sym,
            [y],
            min_two_sided=u["min_two_sided"],
            min_strikes=u["min_strikes"],
        )
        if short:
            out[f"{sym} {y}"] = short
    return out


def trades(inputs: Inputs, conn, rep: core_progress.Reporter) -> dict:
    """Every entry the requests file names, priced under each band at the declared haircut: each
    side's pairs and coverage. Reports overall and per symbol as it goes."""
    doc = json.loads((inputs.file.parent / "plan.json").read_text(encoding="utf-8"))
    declared = {(s, x, d) for s, x, d, _ in inputs.keys}
    entries = [e for e in doc["entries"] if (e["symbol"], e["expiry"], e["entry"]) in declared]
    floor = fetched_floor(conn, entries, rep)
    entries = [e for e in entries if f"{e['symbol']} {e['entry'][:4]}" not in floor]
    rep.split("entries", [e["symbol"] for e in entries], unit="entries")
    read = chain_reader(inputs, conn)

    def chain_for(e: dict):
        try:
            return read(e)
        finally:
            rep.advance("entries", key=e["symbol"], current=e["entry"])

    pairs, cover = price_pairs(entries, chain_for, SPEC["haircut"])
    return {"entries": entries, "pairs": pairs, "coverage": cover, "floor": floor}


def study_doc(inputs: Inputs, conn, rep: core_progress.Reporter, rate) -> tuple[dict, dict]:
    """The whole study on what `inputs` declares: the judged arms and the result document."""
    got = trades(inputs, conn, rep)
    pairs = got["pairs"]
    arms = {f"{s}:block-current": cycle_rows(pairs[s], rate, band="block", base="current") for s in SIDES}
    coverage = {
        f"{s}:block-current": {k: got["coverage"][s][k] for k in ("eligible", "skipped")} for s in SIDES
    }
    # The kit's bars on the verdict and on each side's tables beside it: seconds each, counted.
    rep.split("bars", ["verdict", *SIDES], unit="tables")
    rep.at("bars", "verdict")
    doc = result_doc(arms, coverage)
    rep.advance("bars", key="verdict")
    doc["beside"] = beside(pairs, doc, rate, rep)
    doc["haircut_neighbours"] = neighbours(got["entries"], chain_reader(inputs, conn), doc, rate, rep)
    doc["skips"] = {s: dict(got["coverage"][s]["why"]) for s in SIDES}
    doc["below_floor_when_fetched"] = got["floor"]
    doc["inputs"] = inputs.fingerprint(conn)
    return arms, doc


def cmd_study(args) -> int:
    results = out_dir()
    inputs = Inputs(results / "path_requests.json")
    conn = chain_store()
    try:
        with study_run.reporter(125, args.smoke) as rep:
            arms, doc = study_doc(inputs, conn, rep, rate_reader())
    finally:
        conn.close()
    kit_rows.write(Path(args.out).parent if args.out else results, rows_file(arms, doc), smoke=args.smoke)
    return study_run.write_result(doc, smoke=args.smoke, results=results, out=args.out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    for name, fn in (("plan", cmd_plan), ("study", cmd_study)):
        p = sub.add_parser(name)
        p.add_argument("--out", default=None)
        if name == "study":
            p.add_argument("--smoke", action="store_true", help="run on the sample fetched so far")
        p.set_defaults(fn=fn)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
