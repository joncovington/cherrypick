"""Item 127: each name's own IV rank as an entry filter for monthly short puts and put spreads.

The declaration is research/edge-hypotheses-plan.md section 127; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

A retest of item 92's IV-rank arms on other names: the vol index gives way to each name's own
at-the-money implied vol, read off the vendor's end-of-day chains, and the trade and its management
are item 92's, copied here so a later change to one study cannot move the other.

- `plan`: write the chain-path requests (`{results}/path_requests.json`: per name and monthly expiry,
  a path the store already holds from 66 days before through the expiry, else that path for the queue
  to fetch) and each stock's report dates (`{results}/reports.json`,
  Yahoo's joined with Dolt's, read once; the study reads only that file).
- `study`: one run over the whole history. Each judged arm's word needs both of its rules:
  `FILTER_RULE` (the entries IV rank keeps against those it skips, clustered by cycle, the test) and
  `RULE` (the study kit's three bars on the kept entries, the floor). Written to
  `{results}/results.json` with each arm's one-line `why`, `long_run` year by year, and everything
  reported beside the verdict cut to the parts the bars read, so a design that did not pass shows no
  holdout. Then `trades.jsonl` beside it: the judged arms' entries at the verdict fill in those parts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core import bs, fees, legbars, robustness, treasury
from cherrypick.core import calendar as cal
from cherrypick.core import progress as core_progress
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import checks as ck
from cherrypick.backtest.study import rows as kit_rows
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run
from cherrypick.backtest.study.inputs import Inputs

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The floor: the kit's three bars on the kept entries, one row per entry, cut at the suite's split.
#: Rows of one cycle move together across names, so the kit's t overstates here; it is a floor that the
#: kept trades earn above the bill and beyond their delta, never the test (FILTER_RULE is).
RULE = {
    "t_bar": 1.0,
    "min_n": 100,
    "holdout_min_n": 60,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 127},
    "delta": True,
    "splits": ["2020-01-01"],
}

#: The test: per entry, net over buying power, the entries IV rank keeps against those it skips on the
#: same structure, standard errors clustered by cycle (CR1). Design: one-sided t >= t_bar, both sides at
#: their floor, and the difference above zero in each design time-half and each name-half (B9).
#: Holdout, read only after a design pass of both rules: the difference above zero.
FILTER_RULE = {
    "t_bar": 2.0,
    "min_entries": 100,
    "holdout_min_entries": 60,
    "cluster": "cycle",
    "split": "2020-01-01",
    "halves": "2018-07-01",
}

#: The universe: the names whose monthly paths from 2016 the store already holds (fetched for other
#: studies; dates read before declaring, never a price), less item 92's
#: four funds (their years to 2021-05 were read by item 92's design), kept only where the technicals
#: liquidity verdict of 2026-12-09 said `tradable` (CL, JNJ and KMB read `thin`): hindsight, declared.
NAMES = (
    "AAPL", "AMD", "AMZN", "BAC", "CAT", "COST", "CVX", "DIS", "GOOGL", "HD", "JPM", "KO", "MCD", "MSFT",
    "NVDA", "PEP", "PG", "SLV", "SMH", "SOXL", "TJX", "TLT", "TQQQ", "TSLA", "UNH", "V", "WMT", "XOM",
)  # fmt: skip
#: Funds: no report dates.
FUNDS = ("SLV", "SMH", "SOXL", "TLT", "TQQQ")

#: The base trade, item 92's, and the filter.
SPEC = {
    "expiry": "the monthly (third-Friday) expiry",
    "entry": "the first trading session 60 calendar days before the expiry, or the next; none under 45",
    "first_expiry": "2016-03-18",
    "last_expiry": "2026-11-20",
    "structures": {
        "put": {"short_delta": 0.16},
        "spread": {"short_delta": 0.20, "long_delta": 0.10},
    },
    "exit": {
        "profit_target_pct_of_credit": 50,
        "stop_loss_multiple_of_credit": 1.0,
        "spread_stop_pct_of_max_loss_when_credit_stop_cannot_fire": 50,
        "close_days_to_expiry": 21,
        "marks": "each session's close; a session without a mark holds",
    },
    "fills": "mid with core's slippage model (verdict), core option fees",
    "buying_power": {"put": "strike x 100 (cash-secured)", "spread": "width x 100 less the credit"},
    "iv": {
        "what": "the mean of the Black-76 IVs (r = 0, the chain's parity forward) of the out-of-the-money"
        " put and call nearest the forward, on the monthly expiry nearest 30 days out",
        "tenor_days": 30,
        "tenor_range": [14, 66],
    },
    "ivr_lookback": 252,
    "ivr_min_readings": 200,
    "judged_rank": 30,
    "reported_ranks": [50, 70],
    "liquidity": "the short leg's bid-ask within core.legbars' spread bar (10% of mid or a nickel) at"
    " entry; open interest is not in the store",
    "coverage": {"min_two_sided": 0.60, "min_strikes": 15},
    "report_window_days": 30,
}

STRUCTURES = tuple(SPEC["structures"])
JUDGED = f"ivr{SPEC['judged_rank']}"
ARMS = tuple(f"{s}-{JUDGED}" for s in STRUCTURES)
REPORTED = tuple(
    f"{s}-{k}" for s in STRUCTURES for k in ("base", *(f"ivr{r}" for r in SPEC["reported_ranks"]))
)
RATE_STALE_DAYS = 10
CRASH = ("2020-02-01", "2020-04-30")

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`. The paths are
#: nearly all held already, so the fetch rows fetch only the few the store lacks.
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

SMOKE_NAMES = 2


def out_dir() -> Path:
    from cherrypick.backtest import paths

    d = paths.results_dir() / "research" / "item127"
    d.mkdir(parents=True, exist_ok=True)
    return d


def monthly_expiries() -> list[str]:
    """Every monthly expiry from the first declared to the last."""
    d, out = date.fromisoformat(SPEC["first_expiry"]), []
    while d.isoformat() <= SPEC["last_expiry"]:
        if is_monthly(d.isoformat()):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def requests(stored: dict[tuple[str, str], list[tuple[str, str]]]) -> list[dict]:
    """One path per declared name and monthly expiry, from 66 days before it through the expiry: a path
    the store already holds whole (`stored`, complete paths by name and expiry) when one covers those
    dates, its own dates kept so the fetch rows find it done; else the 66-day path, for the queue to
    fetch."""
    out = []
    for exp in monthly_expiries():
        start = (date.fromisoformat(exp) - timedelta(days=TARGET_DAYS + 6)).isoformat()
        for sym in NAMES:
            held = sorted(w for w in stored.get((sym, exp), []) if w[0] <= start and w[1] == exp)
            s0, s1 = held[-1] if held else (start, exp)
            out.append({"symbol": sym, "expiration": exp, "start": s0, "through": s1})
    return out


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


def chain_store():
    import sqlite3

    from cherrypick.backtest import paths, settings

    db = paths.vendor_dir(settings.load()) / "eod_chains.db"
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True)


# ------------------------------------------------------------------------------------------------
# Pure: the calendar, the IV and its rank.


def is_monthly(expiry: str) -> bool:
    """A third-Friday expiry, or the Thursday before a holiday third Friday (the date the store labels it;
    the holiday itself is never one)."""
    d = date.fromisoformat(expiry)
    if d.weekday() == 4:
        return 15 <= d.day <= 21 and cal.is_trading_day(d)
    return (
        d.weekday() == 3
        and 15 <= (d + timedelta(days=1)).day <= 21
        and not cal.is_trading_day(d + timedelta(days=1))
    )


TARGET_DAYS, MIN_DAYS = 60, 45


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


def ranks(rank: float) -> dict[str, bool]:
    return {f"ivr{r}": rank >= r for r in (SPEC["judged_rank"], *SPEC["reported_ranks"])}


def report_soon(reports: list[str] | None, entry: str) -> bool | None:
    """Whether a report falls within `report_window_days` after `entry`; None when not known (a stock
    with no report dates bracketing the window). Funds have none: False."""
    if reports is None:
        return False
    end = (date.fromisoformat(entry) + timedelta(days=SPEC["report_window_days"])).isoformat()
    if not any(r < entry for r in reports) or not any(r > end for r in reports):
        return None
    return any(entry <= r <= end for r in reports)


# ------------------------------------------------------------------------------------------------
# Pure: the legs, the marks and the exit (item 92's, copied).


def _mid(q: dict) -> float:
    return (q["bid"] + q["ask"]) / 2.0


def open_legs(chain, structure: str) -> list[dict] | str:
    """The structure's legs at entry (the short put first), or why there are none."""
    if chain is None or chain.forward is None:
        return "no entry forward"
    deltas = SPEC["structures"][structure]
    short = chain.nearest("P", deltas["short_delta"])
    if short is None or not short["bid"]:
        return "no short leg"
    ask, bid = short["ask"], short["bid"]
    if not legbars._tight(ask - bid, (ask + bid) / 2.0, legbars.LEG_BARS):
        return "short leg too wide"
    if "long_delta" not in deltas:
        return [short]
    long = chain.nearest("P", deltas["long_delta"], beyond=short["strike"])
    if long is None or not long["ask"]:
        return "no long leg"
    return [short, long]


def close_cost(chain, legs: list[dict]) -> float | None:
    """What buying the position back costs at mid, whole-position dollars; None without a two-sided
    quote on every leg (no mark that session)."""
    if chain is None:
        return None
    total = 0.0
    for i, leg in enumerate(legs):
        q = chain.by["P"].get(leg["strike"])
        if (
            q is None
            or q["bid"] is None
            or q["ask"] is None
            or q["ask"] <= 0
            or q["bid"] < 0
            or q["bid"] > q["ask"]
        ):
            return None
        total += (1.0 if i == 0 else -1.0) * _mid(q) * 100.0
    return total


def exit_rule(credit: float, width: float | None, cost: float, days_left: int) -> str | None:
    """The owner's credit-trade rules on one mark: the stop first, then the target, then the time."""
    ex = SPEC["exit"]
    loss = cost - credit
    stop_at = ex["stop_loss_multiple_of_credit"] * credit
    if width is not None and credit + stop_at > width:  # the credit stop cannot fire on this spread
        stop_at = ex["spread_stop_pct_of_max_loss_when_credit_stop_cannot_fire"] / 100.0 * (width - credit)
    if loss >= stop_at:
        return "stop"
    if cost <= (1 - ex["profit_target_pct_of_credit"] / 100.0) * credit:
        return "target"
    if days_left <= ex["close_days_to_expiry"]:
        return "time"
    return None


def settle_forward(chain) -> float | None:
    """The expiry close's parity forward, a zero bid counted (item 78's rule): K + C - P at the strike
    whose call and put mids are closest."""
    if chain is None:
        return None
    pairs = []
    for k, c in chain.by["C"].items():
        p = chain.by["P"].get(k)
        if p is None:
            continue
        mids = []
        for q in (c, p):
            b, a = q["bid"], q["ask"]
            if b is None or a is None or a <= 0 or b < 0 or b > a:
                break
            mids.append((b + a) / 2.0)
        if len(mids) == 2:
            pairs.append((abs(mids[0] - mids[1]), k, k + mids[0] - mids[1]))
    return min(pairs)[2] if pairs else None


def trade(symbol: str, structure: str, expiry: str, path: list[tuple[str, object]]) -> dict:
    """One entry managed to its exit, or {"skip": why}. `path` is [(session, Chain)] from the entry
    session through the expiry, in order, the entry first."""
    entry_session, c0 = path[0]
    legs = open_legs(c0, structure)
    if isinstance(legs, str):
        return {"skip": legs}
    credit = 100.0 * (_mid(legs[0]) - sum(_mid(q) for q in legs[1:]))
    if credit <= 0:
        return {"skip": "no credit"}
    width = 100.0 * (legs[0]["strike"] - legs[1]["strike"]) if len(legs) == 2 else None
    slip_open = fees.slippage_dollars(legs, 1, {}, symbol=symbol)
    fee_open = fees.ic_open_fee(symbol, 1, legs=len(legs), sell_legs=1, ndigits=4)
    exit_session, kind, cost, f1, settlement, slip_close, fee_close = None, None, None, None, 0.0, 0.0, 0.0
    for session, chain in path[1:]:
        if session >= expiry:
            break
        mark = close_cost(chain, legs)
        if mark is None:
            continue
        why = exit_rule(credit, width, mark, (date.fromisoformat(expiry) - date.fromisoformat(session)).days)
        if why:
            quotes = [chain.by["P"][q["strike"]] for q in legs]
            exit_session, kind, cost, f1 = session, why, mark, chain.forward
            slip_close = fees.slippage_dollars(quotes, 1, {}, symbol=symbol)
            fee_close = fees.ic_close_fee(symbol, 1, legs=len(legs), sell_legs=len(legs) - 1, ndigits=4)
            break
    if exit_session is None:
        last_session, last_chain = path[-1]
        f1 = settle_forward(last_chain) if last_session == expiry else None
        if f1 is None:
            return {"skip": "no exit mark and no expiry forward"}
        owed = bs.intrinsic(f1, legs[0]["strike"], "P") - sum(
            bs.intrinsic(f1, q["strike"], "P") for q in legs[1:]
        )
        exit_session, kind, cost = expiry, "settled", 100.0 * owed
        itm = [q for q in legs if bs.intrinsic(f1, q["strike"], "P") > 0]
        settlement = sum(
            fees.assignment_round_trip_fee(100, q["strike"], f1, direction="long", ndigits=4) for q in itm
        )
    f0 = c0.forward
    net = credit - cost - (fee_open + fee_close) - settlement - (slip_open + slip_close)
    bp = width - credit if width is not None else 100.0 * legs[0]["strike"]
    d0 = c0.delta(legs[0])
    if d0 is None or any(c0.delta(q) is None for q in legs[1:]):
        return {"skip": "no entry delta"}
    delta = -100.0 * d0 + sum(100.0 * c0.delta(q) for q in legs[1:])
    return {
        "symbol": symbol,
        "structure": structure,
        "cycle": expiry,
        "entry": entry_session,
        "exit": exit_session,
        "exit_kind": kind,
        "credit": credit,
        "net": net,
        "fees": fee_open + fee_close + settlement,
        "slippage": slip_open + slip_close,
        "bp": bp,
        "days": max((date.fromisoformat(exit_session) - date.fromisoformat(entry_session)).days, 1),
        "delta": delta,
        "f0": f0,
        "f1": f1,
    }


# ------------------------------------------------------------------------------------------------
# Pure: the rows and the rules.


def entry_rows(entries: list[dict], rate) -> list[dict]:
    """The kit's rows, one per entry: its net, buying power, days held, the bill rate at entry, and its
    entry delta financed on its own buying power."""
    out = []
    for t in sorted(entries, key=lambda t: (t["entry"], t["symbol"])):
        r = rate(t["entry"])
        out.append({
            "date": t["entry"], "symbol": t["symbol"], "cycle": t["cycle"], "net": t["net"], "bp": t["bp"],
            "days": t["days"], "rate": r, "credit": t["credit"], "how": t["exit_kind"],
            "financed": ck.financed_delta(t["delta"], t["f0"], t["f1"], t["bp"], r, t["days"]),
        })  # fmt: skip
    return out


def clustered_difference(kept: list[dict], skipped: list[dict]) -> dict:
    """Mean net over buying power of the kept entries less the skipped ones', with a one-sided t from
    standard errors clustered by cycle (a two-parameter regression on a kept indicator, CR1)."""
    xs = [(t["net"] / t["bp"], 1.0, t["cycle"]) for t in kept] + [
        (t["net"] / t["bp"], 0.0, t["cycle"]) for t in skipped
    ]
    n, nk = len(xs), len(kept)
    if nk == 0 or nk == n:
        return {"kept": nk, "skipped": n - nk, "difference": None, "t": None}
    mk = statistics.fmean(x for x, d, _ in xs if d)
    ms = statistics.fmean(x for x, d, _ in xs if not d)
    b = mk - ms
    sxx = [[n, nk], [nk, nk]]
    det = sxx[0][0] * sxx[1][1] - sxx[0][1] * sxx[1][0]
    inv = [[sxx[1][1] / det, -sxx[0][1] / det], [-sxx[1][0] / det, sxx[0][0] / det]]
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
    row = [inv[1][0], inv[1][1]]
    var = scale * sum(row[i] * meat[i][j] * row[j] for i in range(2) for j in range(2))
    se = math.sqrt(var) if var == var and var > 0 else None
    return {"kept": nk, "skipped": n - nk, "clusters": G, "difference": b, "t": (b / se) if se else None}


def filter_parts(entries: list[dict], flt: str) -> dict:
    """Kept against skipped in the design, each design time-half, each name-half, and the holdout."""
    fr = FILTER_RULE

    def diff(ts):
        return clustered_difference(
            [t for t in ts if t["ranks"][flt]], [t for t in ts if not t["ranks"][flt]]
        )

    design = [t for t in entries if t["entry"] < fr["split"]]
    return {
        "design": diff(design),
        "time_halves": {
            "first": diff([t for t in design if t["entry"] < fr["halves"]]),
            "second": diff([t for t in design if t["entry"] >= fr["halves"]]),
        },
        "name_halves": {
            str(h): diff([t for t in design if robustness.name_half(t["symbol"]) == h]) for h in (0, 1)
        },
        "holdout": diff([t for t in entries if t["entry"] >= fr["split"]]),
    }


def filter_verdict(parts: dict, rule_design_passed: bool) -> dict:
    """FILTER_RULE on one arm. The holdout is read only after a design pass of both rules."""
    fr = FILTER_RULE
    design = parts["design"]
    halves = [*parts["time_halves"].values(), *parts["name_halves"].values()]
    if min(design["kept"], design["skipped"]) < fr["min_entries"] or design["t"] is None:
        d_word = ck.NO_VERDICT
    elif design["t"] >= fr["t_bar"] and all(
        h["difference"] is not None and h["difference"] > 0 for h in halves
    ):
        d_word = ck.PASS
    else:
        d_word = ck.FAIL
    out = {
        "design": {**design, "verdict": d_word},
        "time_halves": parts["time_halves"],
        "name_halves": parts["name_halves"],
    }
    if d_word != ck.PASS or not rule_design_passed:
        out["holdout"] = {"verdict": kit_rule.NOT_READ}
        out["verdict"] = d_word
        return out
    hold = parts["holdout"]
    if min(hold["kept"], hold["skipped"]) < fr["holdout_min_entries"] or hold["difference"] is None:
        h_word = ck.NO_VERDICT
    else:
        h_word = ck.PASS if hold["difference"] > 0 else ck.FAIL
    out["holdout"] = {**hold, "verdict": h_word}
    out["verdict"] = h_word
    return out


def combine(bars: str, filt: str) -> str:
    """A pass needs both rules; a failure of either fails it."""
    if ck.FAIL in (bars, filt):
        return ck.FAIL
    if bars == ck.PASS and filt == ck.PASS:
        return ck.PASS
    return ck.NO_VERDICT


def explain(kit_why: str, bars: str, filt: dict) -> str:
    """One line on how a judged arm got its combined word: the filter's when it failed, else the bars'
    (the kit's own line) when they failed or gave no verdict, else the filter's no verdict."""
    held = filt["holdout"]["verdict"]
    if filt["verdict"] == ck.FAIL:
        if held == ck.FAIL:
            return "in the holdout the kept entries did not beat the skipped ones"
        return (
            f"the kept entries did not beat the skipped ones by t {FILTER_RULE['t_bar']} in design, "
            "or in every time- and name-half"
        )
    if bars == ck.FAIL:
        return f"the bars failed: {kit_why}"
    if filt["verdict"] == ck.NO_VERDICT:
        if held == ck.NO_VERDICT:
            return f"the filter's holdout has under {FILTER_RULE['holdout_min_entries']} entries a side"
        return f"the filter's design has under {FILTER_RULE['min_entries']} entries a side"
    if bars == ck.NO_VERDICT:
        return f"the filter passed; the bars gave no verdict: {kit_why}"
    return "the filter and the bars both passed"


def withhold(block: dict, allowed: dict[str, set[int]]) -> dict:
    """The kit's block with each arm's parts outside `allowed` marked not read, their figures dropped:
    the study's own gate on the kit's holdout. An arm whose design passed but whose holdout is closed
    here gives no verdict on its bars."""
    out = {**block, "verdict": dict(block["verdict"]), "arms": {}}
    for a, b in block["arms"].items():
        parts = [
            p
            if i in allowed[a] or p.get("verdict") == kit_rule.NOT_READ
            else {
                "from": p.get("from"),
                "before": p.get("before"),
                "n": p.get("n"),
                "verdict": kit_rule.NOT_READ,
            }
            for i, p in enumerate(b["parts"])
        ]
        arm = {**b, "parts": parts}
        if parts != b["parts"]:
            arm["verdict"] = out["verdict"][a] = ck.NO_VERDICT
            arm["gated"] = "the holdout is read only after a design pass of both rules"
        out["arms"][a] = arm
    return out


def arm_sets(entries: list[dict]) -> dict[str, list[dict]]:
    """Each judged and reported name's entries."""
    out = {}
    for a in (*ARMS, *REPORTED):
        structure, flt = a.split("-", 1)
        out[a] = [t for t in entries if t["structure"] == structure and (flt == "base" or t["ranks"][flt])]
    return out


def summary(ts: list[dict]) -> dict:
    if not ts:
        return {"entries": 0}
    kinds: dict[str, int] = defaultdict(int)
    for t in ts:
        kinds[t["exit_kind"]] += 1
    return {
        "entries": len(ts),
        "win_rate": sum(1 for t in ts if t["net"] > 0) / len(ts),
        "net": sum(t["net"] for t in ts),
        "mean_net": statistics.fmean(t["net"] for t in ts),
        "mean_return_on_bp": statistics.fmean(t["net"] / t["bp"] for t in ts),
        "credit": statistics.fmean(t["credit"] for t in ts),
        "days": statistics.fmean(t["days"] for t in ts),
        "exits": dict(kinds),
    }


def document(
    *, entries: list[dict], rows: dict[str, list[dict]], skips: dict, dropped: list[str], market=None
) -> dict:
    """The result from the entries and each name's kit rows: pure but for `market` (the long run's SPY
    and VIX closes), read from this machine's stores when None. Each figure reported beside a verdict
    reads only the parts that verdict's bars read; `skips` and `dropped` are whole-run counts."""
    from cherrypick.backtest.study import reported as kit_reported

    split = RULE["splits"][0]
    by_arm = arm_sets(entries)
    kit = kit_rule.evaluate(RULE, {a: rows[a] for a in ARMS})
    filt, designs = {}, {}
    for a in ARMS:
        structure = a.split("-", 1)[0]
        base = [t for t in entries if t["structure"] == structure]
        rule_design = kit["arms"][a]["parts"][0]["verdict"] == ck.PASS
        filt[a] = filter_verdict(filter_parts(base, JUDGED), rule_design)
        designs[a] = filt[a]["design"]["verdict"]
    # The bars' holdout, like the filter's, is read only after a design pass of both rules.
    kit_read = kit_reported.read_parts(kit)
    allowed = {a: kit_read[a] if designs[a] == ck.PASS else kit_read[a] & {0} for a in ARMS}
    block = withhold(kit, allowed)
    read = kit_reported.read_parts(block)
    # A reported name reads only the parts its structure's judged arm read.
    for r in REPORTED:
        read[r] = read[f"{r.split('-', 1)[0]}-{JUDGED}"]
    reported_block = withhold(kit_rule.evaluate(RULE, {a: rows[a] for a in REPORTED}), read)
    kit_why = study_run.with_reasons(block)["arms"]
    verdicts, arms = {}, {}
    for a in ARMS:
        bars = block["verdict"][a]
        verdicts[a] = combine(bars, filt[a]["verdict"])
        arms[a] = {
            **block["arms"][a],
            "verdict": verdicts[a],
            "bars_verdict": bars,
            "why": explain(kit_why[a]["why"], bars, filt[a]),
        }

    def beside(a: str) -> dict:
        ts = [t for t in by_arm[a] if kit_rule.part_of(t["entry"], RULE["splits"]) in read[a]]
        known = [t for t in ts if t["report_soon"] is not None]
        return {
            "design": summary([t for t in ts if t["entry"] < split]),
            "holdout": summary([t for t in ts if t["entry"] >= split]),
            "names": {s: summary([t for t in ts if t["symbol"] == s]) for s in NAMES},
            "name_halves": {
                str(h): summary([t for t in ts if robustness.name_half(t["symbol"]) == h]) for h in (0, 1)
            },
            "years": {
                y: summary([t for t in ts if t["entry"][:4] == y])
                for y in sorted({t["entry"][:4] for t in ts})
            },
            "without_2020_crash": summary([t for t in ts if not CRASH[0] <= t["entry"] <= CRASH[1]]),
            "report_within_30_days": summary([t for t in known if t["report_soon"]]),
            "no_report_within_30_days": summary([t for t in known if not t["report_soon"]]),
            "report_not_known": summary([t for t in ts if t["report_soon"] is None]),
        }

    def no_report_filter(a: str) -> dict:
        """The filter's design difference on entries with no report in the 30 days after entry."""
        if 0 not in read[a]:
            return {}
        structure = a.split("-", 1)[0]
        ts = [
            t
            for t in entries
            if t["structure"] == structure and t["report_soon"] is False and t["entry"] < split
        ]
        return clustered_difference(
            [t for t in ts if t["ranks"][JUDGED]], [t for t in ts if not t["ranks"][JUDGED]]
        )

    def mde(a: str) -> dict | None:
        """At the cycle, the unit that bounds the power, on the filter's own statistic: each design
        cycle's mean return on buying power over the kept entries less that over the skipped ones."""
        structure = a.split("-", 1)[0]
        by_cycle: dict[str, list[list[float]]] = defaultdict(lambda: [[], []])
        for t in entries:
            if t["structure"] == structure and t["entry"] < split:
                by_cycle[t["cycle"]][0 if t["ranks"][JUDGED] else 1].append(t["net"] / t["bp"])
        diffs = [statistics.fmean(k) - statistics.fmean(x) for k, x in by_cycle.values() if k and x]
        return robustness.planned_mde(diffs, len(diffs), paired=True) if len(diffs) > 1 else None

    def stress(a: str) -> dict:
        """B13 on the kept entries in the parts the verdict read: costs at 1.5 and 2 times, and the
        bootstrap of their own drawdown and losing streak."""
        ts = [t for t in by_arm[a] if kit_rule.part_of(t["entry"], RULE["splits"]) in read[a]]
        if len(ts) < 2:
            return {}
        nets = [t["net"] for t in ts]
        return {
            "cost_stress": robustness.cost_stress(nets, [t["fees"] + t["slippage"] for t in ts]),
            "drawdown_range": robustness.drawdown_range(nets, resamples=RULE["tail"]["resamples"],
                                                        seed=RULE["tail"]["seed"]),
        }  # fmt: skip

    return {
        **block,
        "arms": arms,
        "verdict": verdicts,
        "verdict_bars_only": block["verdict"],
        "filter_rule": FILTER_RULE,
        "filter": filt,
        "spec": SPEC,
        "names": list(NAMES),
        "reported": {
            "rule": reported_block,
            "beside": {a: beside(a) for a in (*ARMS, *REPORTED)},
            "filter_without_reports": {a: no_report_filter(a) for a in ARMS},
            "planned_mde": {a: mde(a) for a in ARMS},
            "robustness": {a: stress(a) for a in ARMS},
        },
        "skips": skips,
        "dropped": dropped,
        "corrections": list(REPLAY_CORRECTIONS),
        "long_run": study_run.long_run(block, {a: rows[a] for a in ARMS}, RULE["splits"], market=market),
    }


def trade_lines(doc: dict, rows: dict[str, list[dict]]) -> list[dict]:
    """`trades.jsonl`'s lines: the judged arms' entry rows at the verdict fill, in the parts their bars
    read, from the run's first entry to its last, under the result's `inputs`. Reported names are never
    written."""
    dates = [r["date"] for rs in rows.values() for r in rs] or [SPEC["first_expiry"], SPEC["last_expiry"]]
    return kit_rows.lines(
        study="item127",
        block=doc,
        inputs=doc["inputs"],
        by_fill={"verdict": {a: rows[a] for a in ARMS}},
        verdict_fill="verdict",
        judged={"from": min(dates), "through": max(dates)},
    )


# ------------------------------------------------------------------------------------------------
# The run.


def rate_reader():
    seen: dict[str, float] = {}

    def rate(session: str) -> float:
        if session not in seen:
            got = treasury.yield_before(session, "3m")
            if got is None or (date.fromisoformat(session) - got[0]).days > RATE_STALE_DAYS:
                raise SystemExit(f"no Treasury 3-month yield within {RATE_STALE_DAYS} days before {session}")
            seen[session] = got[1] / 100.0
        return seen[session]

    return rate


def path_days(inputs: Inputs, sym: str, expiry: str) -> list[str]:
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


def iv_series(inputs: Inputs, conn, sym: str, expiries: list[str], rep, job: str) -> dict[str, float]:
    """The name's daily reading: each session's IV on the monthly expiry nearest 30 days out."""
    covering: dict[str, list[str]] = defaultdict(list)
    for e in expiries:
        for s in path_days(inputs, sym, e):
            covering[s].append(e)
    out = {}
    for s in core_progress.track(
        sorted(covering),
        job=job,
        phase=f"iv {sym}",
        unit="days",
        key=lambda _: sym,
        current=str,
        reporter=rep,
    ):
        e = tenor_expiry(s, covering[s])
        if e is None:
            continue
        iv = atm_iv(inputs.chain(conn, sym, s, e))
        if iv is not None:
            out[s] = iv
    return out


def trades(inputs: Inputs, conn, rep, *, job: str, reports: dict, names=NAMES) -> tuple[list[dict], dict]:
    """Every entry of both structures over every declared path of `names`, each with its rank states,
    and the skips by structure."""
    by_name: dict[str, list[str]] = defaultdict(list)
    for sym, exp, _, _ in inputs.keys:
        if sym in names and exp not in by_name[sym]:
            by_name[sym].append(exp)
    entries, skips = [], {s: defaultdict(int) for s in STRUCTURES}
    for sym in core_progress.track(
        sorted(by_name), job=job, phase="names", unit="names", key=str, current=str, reporter=rep
    ):
        expiries = sorted(by_name[sym])
        series = iv_series(inputs, conn, sym, expiries, rep, job)
        for exp in core_progress.track(
            expiries,
            job=job,
            phase=f"paths {sym}",
            unit="paths",
            key=lambda _: sym,
            current=str,
            reporter=rep,
        ):
            day = entry_day(exp)
            sessions = path_days(inputs, sym, exp)
            if day is None or day not in sessions:
                for s in STRUCTURES:
                    skips[s]["no entry session"] += 1
                continue
            rank = iv_rank(series, day)
            if rank is None:
                for s in STRUCTURES:
                    skips[s]["no IV rank"] += 1
                continue
            path = []
            for s in sessions:
                if s >= day:
                    rep.at(f"paths {sym}", f"{exp} {s}")
                    path.append((s, inputs.chain(conn, sym, s, exp)))
            if path[0][1] is None:
                for s in STRUCTURES:
                    skips[s]["no entry chain"] += 1
                continue
            soon = report_soon(None if sym in FUNDS else reports.get(sym, []), day)
            for s in STRUCTURES:
                t = trade(sym, s, exp, path)
                if "skip" in t:
                    skips[s][t["skip"]] += 1
                else:
                    entries.append({**t, "rank": rank, "ranks": ranks(rank), "report_soon": soon})
    return entries, {s: dict(v) for s, v in skips.items()}


def coverage(entries: list[dict]) -> tuple[list[dict], list[str]]:
    """The entries in name-years that meet the declared coverage floor, and why each other was dropped."""
    from cherrypick.backtest import paths, storequality

    path = paths.results_dir() / "quality" / "eod_chains.json"
    if not path.exists():
        raise SystemExit(f"no store quality report at {path}: the coverage floor cannot be read")
    doc = json.loads(path.read_text(encoding="utf-8"))
    c = SPEC["coverage"]
    short: dict[tuple[str, str], list[str]] = {}
    for t in entries:
        key = (t["symbol"], t["entry"][:4])
        if key not in short:
            short[key] = storequality.meets(
                doc, key[0], [key[1]], min_two_sided=c["min_two_sided"], min_strikes=c["min_strikes"]
            )
    kept = [t for t in entries if not short[(t["symbol"], t["entry"][:4])]]
    return kept, sorted(r for rs in short.values() for r in rs)


def fetch_reports(names: list[str]) -> dict:
    """Each stock's report dates: Yahoo's (yfinance) joined with Dolt's earnings calendar, read once
    into the results folder; the study reads only that file."""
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
    return {"source": "Yahoo via yfinance, joined with Dolt earnings_calendar", "failed": failed,
            "dates": {s: sorted(got.get(s, set())) for s in names}}  # fmt: skip


def cmd_plan(args) -> int:
    path = Path(args.out) if args.out else out_dir() / "path_requests.json"
    conn = chain_store()
    try:
        reqs = requests(stored_paths(conn))
    finally:
        conn.close()
    write_text_atomic(path, json.dumps({"requests": reqs}, indent=1))
    stocks = [s for s in NAMES if s not in FUNDS]
    write_text_atomic(path.parent / "reports.json", json.dumps(fetch_reports(stocks), indent=1))
    print(json.dumps({"written": str(path)}))
    return 0


def cmd_study(args) -> int:
    results = out_dir()
    inputs = Inputs(results / "path_requests.json")
    raw = (results / "reports.json").read_bytes()
    reports, reports_sha = json.loads(raw)["dates"], hashlib.sha256(raw).hexdigest()
    names = NAMES[:SMOKE_NAMES] if args.smoke else NAMES
    job = "ivr_single_names_item127-smoke" if args.smoke else "ivr_single_names_item127-study"
    conn = chain_store()
    try:
        with core_progress.Reporter(job) as rep:
            entries, skips = trades(inputs, conn, rep, job=job, reports=reports, names=names)
            entries, dropped = coverage(entries)
            rate = rate_reader()
            sets = arm_sets(entries)
            rows = {a: entry_rows(ts, rate) for a, ts in sets.items()}
            rep.at("write", "the verdict")
            doc = {"licence": "derived from licensed vendor data: never commit or publish", "item": 127,
                   **document(entries=entries, rows=rows, skips=skips, dropped=dropped)}  # fmt: skip
            doc["inputs"] = {**inputs.fingerprint(conn), "reports_sha256": reports_sha}
            lines = trade_lines(doc, rows)
            if args.smoke:
                doc = {**doc, "smoke": True, "verdict": "smoke"}
            name = "smoke.json" if args.smoke else "results.json"
            path = Path(args.out) if args.out else results / name
            write_text_atomic(path, json.dumps(doc, indent=1, default=str))
            kit_rows.write(path.parent, lines, smoke=args.smoke)
    finally:
        conn.close()
    print(json.dumps({"written": str(path), "verdict": doc["verdict"]}))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    for name, fn in (("plan", cmd_plan), ("study", cmd_study)):
        p = sub.add_parser(name)
        p.add_argument("--out", default=None)
        if name == "study":
            p.add_argument("--smoke", action="store_true", help=f"the first {SMOKE_NAMES} names only")
        p.set_defaults(fn=fn)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
