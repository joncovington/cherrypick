"""Item 171: a monthly at-the-money straddle bought at a low IV rank, against one bought at any other.

The declaration is research/items/item171.md; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

- `plan`: write the chain-path requests this study needs (`{results}/path_requests.json`: per name
  and monthly expiry, a path the store already holds from 66 days before through the expiry, else
  that path for the queue to fetch).
- `study`: one run over the whole history. The judged arm's word needs both of its rules: `RULE`
  (the study kit's three bars on the straddles bought at a low rank, the floor) and `COMPARE_RULE`
  (those straddles against the ones bought at any other rank, clustered by cycle, the test).
  Written to `{results}/results.json` as the kit's verdict block with the arm's one-line `why`.
"""

from __future__ import annotations

import json
import math
import statistics
import sys
from collections import defaultdict
from datetime import date, timedelta

from cherrypick.core import bs, fees, legbars, robustness
from cherrypick.core import calendar as cal
from cherrypick.core import progress as core_progress

from cherrypick.backtest.study import chainsource, cli, common
from cherrypick.backtest.study import checks as ck
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run
from cherrypick.backtest.study import splits as kit_splits

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The floor: the kit's three bars on the straddles bought at a low rank, one row per entry, one read
#: over the whole window. Rows of one cycle move together across names, so the kit's t overstates
#: here; it is a floor (the low-rank straddles earn above the bill and beyond their delta), never the
#: test (COMPARE_RULE is).
RULE = {
    "t_bar": 1.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 171, "max_ratio": 2.0},
    "delta": True,
    "splits": [],
}

#: The test: per entry, net over the debit paid, the straddles bought at a low rank against those
#: bought at any other rank on the same names and cycles, standard errors clustered by cycle (CR1).
#: One-sided t >= t_bar, both sides at their floor, and the difference above zero in each time-half
#: and each name-half (B9).
COMPARE_RULE = {
    "t_bar": 2.0,
    "min_entries": 100,
    "cluster": "cycle",
    "halves": "2022-01-01",
}

#: The universe: the names whose monthly paths from 2016 the store already holds (path dates read
#: before declaring, never a price): item 127's 28 and item 92's four funds. Today's list: hindsight.
NAMES = (
    "AAPL", "AMD", "AMZN", "BAC", "CAT", "COST", "CVX", "DIS", "GLD", "GOOGL", "HD", "IWM", "JPM", "KO",
    "MCD", "MSFT", "NVDA", "PEP", "PG", "QQQ", "SLV", "SMH", "SOXL", "SPY", "TJX", "TLT", "TQQQ", "TSLA",
    "UNH", "V", "WMT", "XOM",
)  # fmt: skip
#: Funds: no earnings reports, reported apart from the stocks.
FUNDS = ("GLD", "IWM", "QQQ", "SLV", "SMH", "SOXL", "SPY", "TLT", "TQQQ")

SPEC = {
    "expiry": "the monthly (third-Friday) expiry",
    "entry": "the first trading session 60 calendar days before the expiry, or the next; none under 45",
    "first_expiry": "2016-03-18",
    "last_expiry": "2026-12-18",
    "structure": "one long call and one long put at the listed strike nearest the parity forward",
    "exit": {
        "close_days_to_expiry": 21,
        "marks": "the first close at or inside 21 days to expiry with both legs quoted two-sided;"
        " settled at the expiry forward when none comes",
    },
    "fills": "mid with core's slippage model (verdict), core option fees",
    "buying_power": "the debit paid x 100",
    "iv": {
        "what": "the mean of the Black-76 IVs (r = 0, the chain's parity forward) of the out-of-the-money"
        " put and call nearest the forward, on the monthly expiry nearest 30 days out",
        "tenor_days": 30,
        "tenor_range": [14, 66],
    },
    "ivr_lookback": 252,
    "ivr_min_readings": 200,
    "low_rank_under": 20,
    "reported_ranks_under": [10, 30],
    "liquidity": "each leg's bid-ask within core.legbars' spread bar (10% of mid or a nickel) at entry;"
    " open interest is not in the store",
    "splits": "an entry with a split's ex-date after it and on or before its expiry is skipped",
    "coverage": {"min_two_sided": 0.60, "min_strikes": 15},
}

JUDGED = "low"
REST = "rest"
RATE_STALE_DAYS = 10
CRASH = ("2020-02-01", "2020-04-30")
TARGET_DAYS, MIN_DAYS = 60, 45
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
# Pure: the calendar, the IV and its rank (item 127's, copied so neither study can move the other).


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


def entry_day(expiry: str) -> str | None:
    """The first trading session 60 calendar days before `expiry`, or the next; None under 45 days."""
    d = date.fromisoformat(expiry) - timedelta(days=TARGET_DAYS)
    if not cal.is_trading_day(d):
        d = cal.next_trading_day(d)
    return d.isoformat() if (date.fromisoformat(expiry) - d).days >= MIN_DAYS else None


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
# Pure: the straddle.


def _mid(q: dict) -> float:
    return (q["bid"] + q["ask"]) / 2.0


def _tight(q: dict) -> bool:
    return legbars._tight(q["ask"] - q["bid"], _mid(q), legbars.LEG_BARS)


def open_legs(chain) -> list[dict] | str:
    """The call and the put at the listed strike nearest the forward that both quote two-sided, the
    lower strike on a tie; or why there is no straddle."""
    if chain is None or chain.forward is None:
        return "no entry forward"
    both = [
        k
        for k in chain.by["C"]
        if k in chain.by["P"] and legbars.two_sided(chain.by["C"][k]) and legbars.two_sided(chain.by["P"][k])
    ]
    if not both:
        return "no strike quoted on both sides"
    k = min(both, key=lambda x: (abs(x - chain.forward), x))
    legs = [chain.by["C"][k], chain.by["P"][k]]
    if not all(_tight(q) for q in legs):
        return "a leg too wide"
    return legs


def mark(chain, legs: list[dict]) -> list[dict] | None:
    """The legs' quotes on a later session; None unless both are two-sided, a zero bid allowed."""
    if chain is None:
        return None
    quotes = [chain.by[q["right"]].get(q["strike"]) for q in legs]
    return quotes if all(common.two_sided(q) for q in quotes) else None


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


def trade(symbol: str, expiry: str, entry: str, chain_on, sessions: list[str]) -> dict:
    """One straddle bought at `entry` and sold at the first marked close at or inside 21 days to the
    expiry, or {"skip": why}. `chain_on(session)` reads the expiry's chain; `sessions` are the path's
    trading days in order."""
    c0 = chain_on(entry)
    legs = open_legs(c0)
    if isinstance(legs, str):
        return {"skip": legs}
    deltas = [c0.delta(q) for q in legs]
    iv0 = atm_iv(c0)
    if any(d is None for d in deltas) or iv0 is None:
        return {"skip": "no entry delta"}
    debit = 100.0 * sum(_mid(q) for q in legs)
    slip_open = fees.slippage_dollars(legs, 1, {}, symbol=symbol)
    fee_open = fees.ic_open_fee(symbol, 1, legs=2, sell_legs=0, ndigits=4)
    close_by = SPEC["exit"]["close_days_to_expiry"]
    exit_session, kind, value, f1, iv1 = None, None, None, None, None
    slip_close = fee_close = settlement = 0.0
    last_chain = None
    for s in sessions:
        if s <= entry or (date.fromisoformat(expiry) - date.fromisoformat(s)).days > close_by:
            continue
        chain = chain_on(s)
        if s >= expiry:
            last_chain = chain
            break
        quotes = mark(chain, legs)
        if quotes is None or chain.forward is None:
            continue
        exit_session, kind, value, f1, iv1 = (
            s,
            "time",
            100.0 * sum(_mid(q) for q in quotes),
            chain.forward,
            atm_iv(chain),
        )
        slip_close = fees.slippage_dollars(quotes, 1, {}, symbol=symbol)
        fee_close = fees.ic_close_fee(symbol, 1, legs=2, sell_legs=2, ndigits=4)
        break
    if exit_session is None:
        f1 = settle_forward(last_chain)
        if f1 is None:
            return {"skip": "no exit mark and no expiry forward"}
        exit_session, kind = expiry, "settled"
        value = 100.0 * sum(bs.intrinsic(f1, q["strike"], q["right"]) for q in legs)
        settlement = sum(
            fees.assignment_round_trip_fee(
                100, q["strike"], f1, direction="long" if q["right"] == "C" else "short", ndigits=4
            )
            for q in legs
            if bs.intrinsic(f1, q["strike"], q["right"]) > 0
        )
    costs = fee_open + fee_close + settlement
    slippage = slip_open + slip_close
    return {
        "symbol": symbol,
        "cycle": expiry,
        "entry": entry,
        "exit": exit_session,
        "exit_kind": kind,
        "debit": debit,
        "net": value - debit - costs - slippage,
        "fees": costs,
        "slippage": slippage,
        "bp": debit,
        "days": max((date.fromisoformat(exit_session) - date.fromisoformat(entry)).days, 1),
        "delta": 100.0 * sum(deltas),
        "f0": c0.forward,
        "f1": f1,
        "iv0": iv0,
        "iv1": iv1,
        "implied_move": debit / 100.0 / c0.forward,
        "realised_move": abs(f1 / c0.forward - 1.0),
    }


# ------------------------------------------------------------------------------------------------
# Pure: the rows and the rules.


def entry_row(t: dict, rate: float) -> dict:
    """The kit's row for one entry: its net, the debit as buying power, the days held, the bill rate at
    entry and its entry delta financed on the debit; the study's own readings beside them."""
    return {
        "date": t["entry"], "symbol": t["symbol"], "cycle": t["cycle"], "exit": t["exit"],
        "net": round(t["net"], 2), "bp": round(t["bp"], 2), "days": t["days"], "rate": rate,
        "financed": ck.financed_delta(t["delta"], t["f0"], t["f1"], t["bp"], rate, t["days"]),
        "how": t["exit_kind"], "rank": round(t["rank"], 2), "fees": round(t["fees"], 4),
        "slippage": round(t["slippage"], 2), "iv0": t["iv0"], "iv1": t["iv1"],
        "implied_move": t["implied_move"], "realised_move": t["realised_move"],
    }  # fmt: skip


def clustered_difference(low: list[dict], rest: list[dict]) -> dict:
    """Mean net over the debit of the low-rank straddles less the others', with a one-sided t from
    standard errors clustered by cycle (a two-parameter regression on a low indicator, CR1; item
    127's arithmetic)."""
    xs = [(r["net"] / r["bp"], 1.0, r["cycle"]) for r in low] + [
        (r["net"] / r["bp"], 0.0, r["cycle"]) for r in rest
    ]
    n, nk = len(xs), len(low)
    if nk == 0 or nk == n:
        return {"low": nk, "rest": n - nk, "difference": None, "t": None}
    mk = statistics.fmean(x for x, d, _ in xs if d)
    ms = statistics.fmean(x for x, d, _ in xs if not d)
    b = mk - ms
    det = n * nk - nk * nk
    row = [-nk / det, n / det]
    groups: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for x, d, g in xs:
        u = x - (mk if d else ms)
        groups[g][0] += u
        groups[g][1] += u * d
    meat = [[0.0, 0.0], [0.0, 0.0]]
    for s0, s1 in groups.values():
        meat[0][0] += s0 * s0
        meat[0][1] += s0 * s1
        meat[1][0] += s1 * s0
        meat[1][1] += s1 * s1
    G = len(groups)
    scale = (G / (G - 1)) * ((n - 1) / (n - 2)) if G > 1 and n > 2 else float("nan")
    var = scale * sum(row[i] * meat[i][j] * row[j] for i in range(2) for j in range(2))
    se = math.sqrt(var) if var == var and var > 0 else None
    return {"low": nk, "rest": n - nk, "clusters": G, "difference": b, "t": (b / se) if se else None}


def compare(low: list[dict], rest: list[dict]) -> dict:
    """COMPARE_RULE on the low-rank straddles against the rest: the whole run, each time-half and each
    name-half, and its word."""
    cr = COMPARE_RULE

    def part(keep):
        return clustered_difference([r for r in low if keep(r)], [r for r in rest if keep(r)])

    whole = part(lambda r: True)
    halves = {
        "first_half": part(lambda r: r["date"] < cr["halves"]),
        "second_half": part(lambda r: r["date"] >= cr["halves"]),
        "name_half_0": part(lambda r: robustness.name_half(r["symbol"]) == 0),
        "name_half_1": part(lambda r: robustness.name_half(r["symbol"]) == 1),
    }
    if min(whole["low"], whole["rest"]) < cr["min_entries"] or whole["t"] is None:
        word = ck.NO_VERDICT
    elif whole["t"] >= cr["t_bar"] and all(
        h["difference"] is not None and h["difference"] > 0 for h in halves.values()
    ):
        word = ck.PASS
    else:
        word = ck.FAIL
    return {"whole": whole, **halves, "verdict": word}


def combine(bars: str, test: str) -> str:
    """A pass needs both rules; a failure of either fails it."""
    if ck.FAIL in (bars, test):
        return ck.FAIL
    if bars == ck.PASS and test == ck.PASS:
        return ck.PASS
    return ck.NO_VERDICT


def explain(kit_why: str, bars: str, test: str) -> str:
    """One line on how the judged arm got its combined word."""
    if test == ck.FAIL:
        return (
            f"the low-rank straddles did not beat the others by t {COMPARE_RULE['t_bar']}, "
            "or in every time- and name-half"
        )
    if bars == ck.FAIL:
        return f"the bars failed: {kit_why}"
    if test == ck.NO_VERDICT:
        return f"the comparison has under {COMPARE_RULE['min_entries']} entries a side"
    if bars == ck.NO_VERDICT:
        return f"the comparison passed; the bars gave no verdict: {kit_why}"
    return "the comparison and the bars both passed"


def report(rows: list[dict]) -> dict:
    """What the study reports beside the verdict for one arm. `common.result_doc` hands it only the
    rows in a part that arm's verdict read."""
    if not rows:
        return {"n": 0}
    kinds: dict[str, int] = defaultdict(int)
    for r in rows:
        kinds[r.get("how", "")] += 1
    moved = [r for r in rows if r.get("iv1") is not None and r.get("iv0")]
    return {
        "n": len(rows),
        "win_rate": sum(1 for r in rows if r["net"] > 0) / len(rows),
        "net": sum(r["net"] for r in rows),
        "mean_net": statistics.fmean(r["net"] for r in rows),
        "mean_return_on_debit": statistics.fmean(r["net"] / r["bp"] for r in rows),
        "mean_days": statistics.fmean(r["days"] for r in rows),
        "exits": dict(kinds),
        "mean_iv_change": statistics.fmean(r["iv1"] - r["iv0"] for r in moved) if moved else None,
        "mean_implied_move": statistics.fmean(r["implied_move"] for r in rows if "implied_move" in r)
        if any("implied_move" in r for r in rows)
        else None,
        "mean_realised_move": statistics.fmean(r["realised_move"] for r in rows if "realised_move" in r)
        if any("realised_move" in r for r in rows)
        else None,
    }


def cuts(rows: list[dict]) -> dict:
    """One group of rows by name, year, fund or stock, and without the 2020 crash: reported only."""
    return {
        "all": report(rows),
        "names": {s: report([r for r in rows if r.get("symbol") == s]) for s in NAMES},
        "years": {
            y: report([r for r in rows if r["date"][:4] == y]) for y in sorted({r["date"][:4] for r in rows})
        },
        "funds": report([r for r in rows if r.get("symbol") in FUNDS]),
        "stocks": report([r for r in rows if r.get("symbol") not in FUNDS]),
        "without_2020_crash": report([r for r in rows if not CRASH[0] <= r["date"] <= CRASH[1]]),
    }


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The kit's verdict block on the low-rank straddles by RULE (the floor), then the declared test:
    a pass also needs COMPARE_RULE against the straddles bought at any other rank. Beside it, never
    judged: the other straddles and every straddle under the same bars, the reported rank edges, the
    cuts, the cost stress and the skips."""
    extra = extra or {}
    low = arms.get(JUDGED, [])
    rest = extra.get(REST) or []
    judged = {JUDGED: low}
    block = study_run.with_reasons(kit_rule.evaluate(RULE, judged))
    doc = {"licence": common.LICENSE, "item": 171, **block}
    test = compare(low, rest)
    arm = block["arms"][JUDGED]
    bars = arm["verdict"]
    word = combine(bars, test["verdict"])
    arm["bars_verdict"] = bars
    arm["why"] = explain(arm.get("why", ""), bars, test["verdict"])
    arm["verdict"] = block["verdict"][JUDGED] = word
    doc["verdict"], doc["arms"] = block["verdict"], block["arms"]
    doc["compare_rule"] = COMPARE_RULE
    doc["comparison"] = test
    doc["spec"] = SPEC
    doc["names"] = list(NAMES)
    doc["reported"] = study_run.reported_beside(block, judged, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, judged, RULE["splits"])
    everything = sorted([*low, *rest], key=lambda r: (r["date"], r.get("symbol", "")))
    side = {k: v for k, v in ((REST, rest), ("base", everything)) if v}
    for edge in SPEC["reported_ranks_under"]:
        rows = [r for r in everything if r.get("rank") is not None and r["rank"] < edge]
        if rows:
            side[f"under{edge}"] = rows
    if side:
        own = study_run.with_reasons(kit_rule.evaluate(RULE, side))
        doc["beside"] = {
            k: {**{x: y for x, y in v.items() if x in ("verdict", "why", "parts")}, "report": report(side[k])}
            for k, v in own["arms"].items()
        }
    doc["cuts"] = {JUDGED: cuts(low), REST: cuts(rest)}
    if len(low) > 1 and all("fees" in r for r in low):
        doc["cost_stress"] = robustness.cost_stress(
            [r["net"] for r in low], [r["fees"] + r["slippage"] for r in low]
        )
    by_cycle: dict[str, list[list[float]]] = defaultdict(lambda: [[], []])
    for i, rows in enumerate((low, rest)):
        for r in rows:
            if "cycle" in r:
                by_cycle[r["cycle"]][i].append(r["net"] / r["bp"])
    diffs = [statistics.fmean(a) - statistics.fmean(b) for a, b in by_cycle.values() if a and b]
    doc["planned_mde"] = robustness.planned_mde(diffs, len(diffs), paired=True) if len(diffs) > 1 else None
    for k in ("skips", "dropped"):
        if k in extra:
            doc[k] = extra[k]
    doc["corrections"] = list(REPLAY_CORRECTIONS)
    return doc


# ------------------------------------------------------------------------------------------------
# The run.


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


def requests(stored: dict[tuple[str, str], list[tuple[str, str]]] | None = None) -> list[dict]:
    """One path per declared name and monthly expiry, from 66 days before it through the expiry: a
    path the store already holds whole (`stored`, read from the store's path dates when None) when one
    covers those dates, its own dates kept so the fetch rows find it done; else the 66-day path, for
    the queue to fetch."""
    if stored is None:
        conn = chainsource.chain_store()
        try:
            stored = stored_paths(conn)
        finally:
            conn.close()
    out = []
    for exp in monthly_expiries():
        start = (date.fromisoformat(exp) - timedelta(days=TARGET_DAYS + 6)).isoformat()
        for sym in NAMES:
            held = sorted(w for w in stored.get((sym, exp), []) if w[0] <= start and w[1] == exp)
            s0, s1 = held[-1] if held else (start, exp)
            out.append({"symbol": sym, "expiration": exp, "start": s0, "through": s1})
    return out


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
    """Every declared name's straddle on every declared monthly path, each with its rank: the low-rank
    ones as the judged arm, the others and the counts as extras. Reads the store only through
    `inputs`, and reports each chain read, overall and per name."""
    names = [s for s in NAMES if any(k[0] == s for k in inputs.keys)]
    if getattr(inputs, "smoke", False):
        names = names[:SMOKE_NAMES]
    by_name: dict[str, list[str]] = {s: [] for s in names}
    for sym, exp, _, _ in inputs.keys:
        if sym in by_name and exp not in by_name[sym]:
            by_name[sym].append(exp)
    days = {(s, e): path_days(inputs, s, e) for s in names for e in by_name[s]}
    covering: dict[str, dict[str, list[str]]] = {s: defaultdict(list) for s in names}
    for (s, e), ds in days.items():
        for d in ds:
            covering[s][d].append(e)
    rep.split("readings", [s for s in names for _ in covering[s]], unit="days")
    rep.split("paths", [s for s in names for _ in by_name[s]], unit="paths")
    entries, skips = [], defaultdict(int)
    for sym in names:
        series: dict[str, float] = {}
        for d in sorted(covering[sym]):
            e = tenor_expiry(d, covering[sym][d])
            if e is not None:
                iv = atm_iv(inputs.chain(conn, sym, d, e))
                if iv is not None:
                    series[d] = iv
            rep.advance("readings", key=sym, current=d)
        for exp in sorted(by_name[sym]):
            day = entry_day(exp)
            sessions = days[(sym, exp)]
            if day is None or day not in sessions:
                skips["no entry session"] += 1
            elif split_inside(sym, day, exp):
                skips["a split inside the trade"] += 1
            elif (rank := iv_rank(series, day)) is None:
                skips["no IV rank"] += 1
            else:

                def chain_on(s, sym=sym, exp=exp):
                    rep.at("paths", f"{sym} {exp} {s}")
                    return inputs.chain(conn, sym, s, exp)

                t = trade(sym, exp, day, chain_on, sessions)
                if "skip" in t:
                    skips[t["skip"]] += 1
                else:
                    entries.append({**t, "rank": rank})
            rep.advance("paths", key=sym, current=exp)
    entries, dropped = meets_floor(coverage_floor() if quality == "read" else quality, entries)
    rate = rate or common.rate_reader(RATE_STALE_DAYS)
    rows = [entry_row(t, rate(t["entry"])) for t in sorted(entries, key=lambda t: (t["entry"], t["symbol"]))]
    low = [r for r in rows if r["rank"] < SPEC["low_rank_under"]]
    rest = [r for r in rows if r["rank"] >= SPEC["low_rank_under"]]
    return common.Fills({JUDGED: low}, extra={REST: rest, "skips": dict(skips), "dropped": dropped})


def main(argv: list[str] | None = None) -> int:
    """`plan` and `study` (`--smoke`, `--out`), run by the kit (`common.step`): the requests file, the
    progress file, the rows beside the result (`trades.jsonl`) and the result, a smoke marked."""
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(args, 171, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
