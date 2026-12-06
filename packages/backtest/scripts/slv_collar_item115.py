"""Item 115: does a defined-risk collar on SLV shares improve a long position after costs, against
shares alone, a put alone and a covered call?

The declaration is research/edge-hypotheses-plan.md section 115; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

- `plan`: write the chain-path requests this study needs (`{results}/path_requests.json`), one per
  Friday weekly expiry.
- `study`: one run over the whole history. The design window is judged; the holdout is read only for a
  test that passed the design, and is never reported otherwise. Written to `{results}/results.json`.
- `study --smoke`: the same on the sample of paths fetched so far, never a verdict.

The book is 100 SLV shares held from the stored session nearest 45 days before each Friday expiry
(40 to 50 days) to the first session three or fewer days before it. Four arms on the same cycles:

- N: the shares alone (the control);
- P: the shares and a long put at the listed strike nearest at or below 0.92 of the entry close;
- C: the shares and a short call at the listed strike nearest at or above 1.09 of the entry close;
- K: the shares, that put and that call (the collar). Strikes are chosen by percent of the entry close,
  never by the credit they bring.

Marks are the store's end-of-day quotes at mid; each option leg pays the suite's slippage and per-leg
fees both ways (`fees.slippage_dollars`, `fees.ic_open_fee`, `fees.ic_close_fee`), and the shares pay
the stock fill's pass-through fees. The stress takes 1.5x fees and a quarter of the spread. A leg
without a quote at the exit is priced adversely (a short bought at intrinsic plus its entry spread, a
long sold at intrinsic less it, never below zero). The shares' close is SLV's raw daily close from the
technicals history store (SLV pays no dividend and has not split).

The measure is the cycle's net in basis points of the shares' notional (100 x the entry close). An arm
is scored by its return per unit of tail risk, the mean over the absolute mean of its worst 20% of
cycles (the denominator never under one basis point). The collar beats another arm when that ratio is
higher, judged by a seeded stationary bootstrap of the paired cycles (neighboring weekly cycles
overlap, so the mean block is seven). Three tests, K against N, P and C, Holm at 0.05.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sqlite3
import statistics
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core import bs, fees, legbars
from cherrypick.core import calendar as cal
from cherrypick.core import progress as core_progress
from cherrypick.core import stats as core_stats
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.inputs import Inputs

ITEM = 115

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The kit's rule as data: the design part ends where the holdout starts, and each part needs 40
#: cycles for a verdict. The bars the kit's `evaluate` reads (capital, delta, tail) do not judge this
#: study, which compares four arms by return per unit of tail risk (`JUDGED`), so `evaluate` is never
#: called; the literal stays because the register reads a declared rule from it.
RULE = {
    "t_bar": 2.0,
    "min_n": 40,
    "holdout_min_n": 40,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 115},
    "delta": False,
    "splits": ["2025-07-01"],
}

#: The judged rule, fixed by the declaration before any run.
JUDGED = {
    "tests": [["K", "N"], ["K", "P"], ["K", "C"]],
    "alpha": 0.05,
    "tail_share": 0.20,
    "tail_floor_bp": 1.0,
    "best_removed": 5,
    "block": 7.0,
    "resamples": 10_000,
    "stress_fees": 1.5,
    "stress_slippage_frac_of_spread": 0.25,
    "min_cycles": {"design": 40, "holdout": 40},
}

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`.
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

SYMBOL = "SLV"
ENTRY_DTE = 45
ENTRY_MIN_DTE = 40
ENTRY_MAX_DTE = 50
CLOSE_DTE = 3
PUT_FRAC = 0.92
CALL_FRAC = 1.09
BOOK_SHARES = 100
ARMS = ("N", "P", "C", "K")
TESTS = tuple(map(tuple, JUDGED["tests"]))
SEED = ITEM
#: The backtest config's own windows (declared once, never tuned), by entry date.
DESIGN = (date(2022, 5, 16), date(2025, 6, 30))
HOLDOUT = (date(2025, 7, 1), date(2026, 10, 12))
#: The last expiry the plan asks for: the store's newest session is later than this by the exit gap.
LAST_EXPIRY = date(2026, 11, 20)
#: The stress charges the declared share of the spread with no cap, so a wide, low-priced leg is not
#: held to the suite's working cap of a share of its mid.
STRESS_COSTS = {
    "tastytrade_costs": {
        "slippage_frac_of_spread": JUDGED["stress_slippage_frac_of_spread"],
        "slippage_cap_frac_of_mid": None,
    }
}

Quote = tuple  # (bid, ask)


# ------------------------------------------------------------------------------------------------
# Pure.


def exit_two_sided(q) -> bool:
    """A quote that prices a leg at the exit: a bid from zero (a worthless leg quotes 0 bid) and an ask
    above it."""
    return q is not None and q[0] is not None and q[1] is not None and q[0] >= 0 and q[1] > 0 and q[1] >= q[0]


def mid(q) -> float:
    return (q[0] + q[1]) / 2.0


def friday_expiry(day: date) -> date:
    """The Friday's expiry: the Friday, the trading day before it when it is a holiday."""
    return day if cal.is_trading_day(day) else cal.previous_trading_day(day)


def weekly_expiries(first: date, last: date) -> list[date]:
    """Every Friday weekly expiry from `first` through `last`, each once, in order."""
    d = first + timedelta(days=(4 - first.weekday()) % 7)
    out: list[date] = []
    while d <= last:
        e = friday_expiry(d)
        if first <= e <= last:
            out.append(e)
        d += timedelta(days=7)
    return out


def requests() -> list[dict]:
    """The chain paths the study reads: one per Friday weekly expiry whose entry could fall in a
    window, from `ENTRY_MAX_DTE` days before it through the expiry."""
    first = DESIGN[0] + timedelta(days=ENTRY_MIN_DTE)
    return [
        {
            "symbol": SYMBOL,
            "expiration": e.isoformat(),
            "start": (e - timedelta(days=ENTRY_MAX_DTE)).isoformat(),
            "through": e.isoformat(),
        }
        for e in weekly_expiries(first, LAST_EXPIRY)
    ]


def entry_session(expiry: date, sessions: list[date]) -> date | None:
    """The stored session whose days to `expiry` are nearest `ENTRY_DTE` within the entry range (the
    further out one on a tie); None when none falls there."""
    fits = [s for s in sessions if ENTRY_MIN_DTE <= (expiry - s).days <= ENTRY_MAX_DTE]
    return min(fits, key=lambda s: (abs((expiry - s).days - ENTRY_DTE), -(expiry - s).days)) if fits else None


def exit_session(expiry: date, entry: date, sessions: list[date]) -> date | None:
    """The first stored session after the entry that is `CLOSE_DTE` or fewer days from the expiry."""
    return next((d for d in sorted(sessions) if d > entry and (expiry - d).days <= CLOSE_DTE), None)


def pick_put(puts: dict[float, dict], spot: float) -> float | None:
    """The listed strike nearest at or below `PUT_FRAC` of the close with a two-sided quote."""
    ks = [k for k, q in puts.items() if k <= PUT_FRAC * spot + 1e-9 and legbars.two_sided(q)]
    return max(ks) if ks else None


def pick_call(calls: dict[float, dict], spot: float) -> float | None:
    """The listed strike nearest at or above `CALL_FRAC` of the close with a two-sided quote."""
    ks = [k for k, q in calls.items() if k >= CALL_FRAC * spot - 1e-9 and legbars.two_sided(q)]
    return min(ks) if ks else None


def exit_quote(q, entry_q, right: str, strike: float, qty: int, spot: float) -> dict:
    """The exit quote of a leg: its own when it prices, else adverse (a short at intrinsic plus its
    entry spread, a long at intrinsic less it, never below zero), as a zero-width quote."""
    if exit_two_sided(q):
        return {"bid": q[0], "ask": q[1], "filled": False}
    spread = entry_q[1] - entry_q[0]
    value = bs.intrinsic(spot, strike, right)
    px = value + spread if qty < 0 else max(0.0, value - spread)
    return {"bid": px, "ask": px, "filled": True}


def book_bp(value: float, spot: float) -> dict:
    """A cycle's net in dollars and in basis points of the shares' notional (100 x the entry close)."""
    return {"net": value, "bp": 1e4 * value / (BOOK_SHARES * spot)}


def option_net(legs: list[tuple], entry_q: list[Quote], exit_q: list[dict], spot: float) -> dict:
    """The options' net in dollars and in basis points of 100 x `spot`, at the working costs and the
    stress. Entry and exit at mid; slippage and fees on both sides. `legs` are (qty, right, strike)."""
    n = len(legs)
    sells = sum(1 for q, _, _ in legs if q < 0)
    gross = 100.0 * sum(
        qty * (mid((x["bid"], x["ask"])) - mid(e))
        for (qty, _, _), e, x in zip(legs, entry_q, exit_q, strict=True)
    )
    fee = fees.ic_open_fee(SYMBOL, 1, legs=n, sell_legs=sells, ndigits=4) + fees.ic_close_fee(
        SYMBOL, 1, legs=n, sell_legs=n - sells, ndigits=4
    )
    two = [{"bid": x["bid"], "ask": x["ask"]} for x in exit_q if not x["filled"]]
    out = {"gross": gross, "fees": fee}
    for label, cfg, f in (("working", {}, 1.0), ("stress", STRESS_COSTS, JUDGED["stress_fees"])):
        slip = fees.slippage_dollars([{"bid": e[0], "ask": e[1]} for e in entry_q], 1, cfg)
        slip += fees.slippage_dollars(two, 1, cfg) if two else 0.0
        out[label] = book_bp(gross - slip - f * fee, spot)
    return out


def share_net(spot: float, x_spot: float) -> dict:
    """The shares' net in dollars and basis points, at the working and the stress fees."""
    gross = BOOK_SHARES * (x_spot - spot)
    fee = fees.stock_trade_fee(BOOK_SHARES, spot, side="buy", ndigits=4) + fees.stock_trade_fee(
        BOOK_SHARES, x_spot, side="sell", ndigits=4
    )
    out = {"gross": gross, "fees": fee}
    for label, f in (("working", 1.0), ("stress", JUDGED["stress_fees"])):
        out[label] = book_bp(gross - f * fee, spot)
    return out


def tail(values: list[float], share: float = JUDGED["tail_share"]) -> float | None:
    """The mean of the worst `share` of the values (at least one)."""
    if not values:
        return None
    k = max(1, int(share * len(values)))
    return statistics.fmean(sorted(values)[:k])


def ratio(values: list[float]) -> float | None:
    """Return per unit of tail risk: the mean over the absolute mean of the worst 20%, which is never
    taken as under `tail_floor_bp`."""
    if not values:
        return None
    return statistics.fmean(values) / max(-tail(values), JUDGED["tail_floor_bp"])


def ratio_diff_p(
    xs: list[float], rs: list[float], resamples: int = JUDGED["resamples"], seed: int = SEED
) -> float:
    """The one-sided p that arm x's ratio is not above arm r's, by a seeded stationary bootstrap of
    the paired cycles: the share of resamples with x not above r (the observed one counted)."""
    n = len(xs)
    if n < 2:
        return 1.0
    rng = random.Random(seed)
    at_most = 0
    for _ in range(resamples):
        idx = core_stats.stationary_indices(n, JUDGED["block"], rng)
        if ratio([xs[i] for i in idx]) - ratio([rs[i] for i in idx]) <= 0:
            at_most += 1
    return (at_most + 1) / (resamples + 1)


def drop_best(cycles: list[dict], x: str, ref: str, k: int = JUDGED["best_removed"]) -> list[dict]:
    """The cycles without the `k` on which x gained most over ref."""
    ranked = sorted(cycles, key=lambda c: c["arms"][x]["bp"] - c["arms"][ref]["bp"])
    return ranked[:-k] if len(ranked) > k else []


def _mean(xs) -> float | None:
    xs = list(xs)
    return statistics.fmean(xs) if xs else None


def compare(
    cycles: list[dict], x: str, ref: str, *, resamples: int = JUDGED["resamples"], seed: int = SEED
) -> dict:
    """The paired reading of arm x against arm ref on the same cycles."""
    xs = [c["arms"][x]["bp"] for c in cycles]
    rs = [c["arms"][ref]["bp"] for c in cycles]
    sx = [c["arms"][x]["stress_bp"] for c in cycles]
    sr = [c["arms"][ref]["stress_bp"] for c in cycles]
    kept = drop_best(cycles, x, ref)
    kx, kr = [c["arms"][x]["bp"] for c in kept], [c["arms"][ref]["bp"] for c in kept]
    lost = [c["arms"][x]["bp"] - c["arms"][ref]["bp"] for c in cycles if c["arms"]["N"]["bp"] < 0]
    r1, r0 = ratio(xs), ratio(rs)
    return {
        "cycles": len(cycles),
        "ratio_x": r1,
        "ratio_ref": r0,
        "ratio_diff": None if r1 is None else r1 - r0,
        "p": ratio_diff_p(xs, rs, resamples, seed),
        "stress_ratio_diff": None if not cycles else ratio(sx) - ratio(sr),
        "ratio_diff_without_best_five": None if not kept else ratio(kx) - ratio(kr),
        "tail_x": tail(xs),
        "tail_ref": tail(rs),
        "mean_x": _mean(xs),
        "mean_ref": _mean(rs),
        "mean_diff": _mean(a - b for a, b in zip(xs, rs, strict=True)),
        "mean_diff_when_shares_lost": _mean(lost),
    }


def design_decision(cmp: dict, holm_reject: bool, cycles: int) -> dict:
    """The declared design rule for one test."""
    floor = JUDGED["min_cycles"]["design"]
    if cycles < floor:
        return {"decision": "no verdict", "why": f"{cycles} design cycles < {floor}"}
    # Past the floor every cycle count is positive, so none of these readings is None.
    checks = {
        "ratio_holm": cmp["ratio_diff"] > 0 and holm_reject,
        "stress_ratio_positive": cmp["stress_ratio_diff"] > 0,
        "best_five_removed_positive": cmp["ratio_diff_without_best_five"] > 0,
        "tail_no_worse": cmp["tail_x"] >= cmp["tail_ref"],
    }
    return {"decision": "pass" if all(checks.values()) else "fail", "checks": checks}


def holdout_decision(design: dict, cmp: dict, cycles: int) -> dict:
    """A design pass is confirmed by the same sign at p < alpha with the tail no worse."""
    if design.get("decision") != "pass":
        return {"decision": "not judged", "why": "no design pass"}
    floor = JUDGED["min_cycles"]["holdout"]
    if cycles < floor:
        return {"decision": "no verdict", "why": f"{cycles} holdout cycles < {floor}"}
    d = cmp["ratio_diff"]
    ok = d is not None and d > 0 and cmp["p"] < JUDGED["alpha"] and cmp["tail_x"] >= cmp["tail_ref"]
    return {"decision": "pass" if ok else "fail"}


def verdict_word(design_tests: dict, holdout_tests: dict | None) -> str:
    """The collar's one word: `pass` only when K is confirmed against every other arm; `no verdict`
    when every design test judged too few cycles, or a design pass met a holdout too short to judge;
    `fail` otherwise."""
    if design_tests and all(t.get("decision") == "no verdict" for t in design_tests.values()):
        return "no verdict"
    if holdout_tests is None:
        return "fail"
    decisions = [t.get("decision") for t in holdout_tests.values()]
    if decisions and all(d == "pass" for d in decisions):
        return "pass"
    # A test the design did not pass is `not judged`: K has already failed it, whatever the rest read.
    if any(d in ("fail", "not judged") for d in decisions):
        return "fail"
    return "no verdict" if any(d == "no verdict" for d in decisions) else "fail"


def window_of(day: date) -> str | None:
    for name, (a, b) in (("design", DESIGN), ("holdout", HOLDOUT)):
        if a <= day <= b:
            return name
    return None


# ------------------------------------------------------------------------------------------------
# The replay.


def quote_of(chain, right: str, strike: float) -> Quote | None:
    """One leg's (bid, ask) in a chain, or None when the chain does not list it."""
    row = chain.by[right].get(strike)
    return None if row is None else (row["bid"], row["ask"])


def cycle(
    expiry: date, sessions: list[date], chain_of, closes: dict[date, float]
) -> tuple[dict | None, str | None]:
    """Every arm on one expiry, or (None, why). `chain_of(session)` is that session's chain (the kit's
    `Chain`, or None); `closes` maps a session to SLV's raw close."""
    start = entry_session(expiry, sessions)
    if start is None:
        return None, "no_entry_session"
    window = window_of(start)
    if window is None:
        return None, "outside_windows"
    spot = closes.get(start)
    if not spot:
        return None, "no_entry_close"
    entry = chain_of(start)
    if entry is None:
        return None, "no_entry_chain"
    put_k, call_k = pick_put(entry.by["P"], spot), pick_call(entry.by["C"], spot)
    if put_k is None:
        return None, "no_put"
    if call_k is None:
        return None, "no_call"
    stop = exit_session(expiry, start, sessions)
    if stop is None:
        return None, "no_exit_session"
    x_spot = closes.get(stop)
    if not x_spot:
        return None, "no_exit_close"
    out_chain = chain_of(stop)
    if out_chain is None:
        return None, "no_exit_chain"

    put = (1, "P", put_k)
    call = (-1, "C", call_k)
    shares = share_net(spot, x_spot)
    out = {
        "expiry": expiry.isoformat(),
        "entry": start.isoformat(),
        "exit": stop.isoformat(),
        "entry_dte": (expiry - start).days,
        "spot": spot,
        "put_pct": put_k / spot,
        "call_pct": call_k / spot,
        "collar_credit": mid(quote_of(entry, "C", call_k)) - mid(quote_of(entry, "P", put_k)),
        "window": window,
        "arms": {
            "N": {
                "bp": shares["working"]["bp"],
                "stress_bp": shares["stress"]["bp"],
                "net": shares["working"]["net"],
                "forced_legs": 0,
            }
        },
    }
    for arm, legs in (("P", [put]), ("C", [call]), ("K", [put, call])):
        entry_q = [quote_of(entry, r, k) for _, r, k in legs]
        exit_q = [
            exit_quote(quote_of(out_chain, r, k), eq, r, k, qty, x_spot)
            for (qty, r, k), eq in zip(legs, entry_q, strict=True)
        ]
        n = option_net(legs, entry_q, exit_q, spot)
        out["arms"][arm] = {
            "bp": shares["working"]["bp"] + n["working"]["bp"],
            "stress_bp": shares["stress"]["bp"] + n["stress"]["bp"],
            "net": shares["working"]["net"] + n["working"]["net"],
            "option_bp": n["working"]["bp"],
            "fees": shares["fees"] + n["fees"],
            "forced_legs": sum(1 for x in exit_q if x["filled"]),
        }
    return out, None


def in_window(cycles: list[dict], window: str) -> list[dict]:
    return [c for c in cycles if c["window"] == window]


def arm_summary(cycles: list[dict], arm: str) -> dict:
    v = [c["arms"][arm]["bp"] for c in cycles]
    return {
        "cycles": len(v),
        "mean": _mean(v),
        "stress_mean": _mean(c["arms"][arm]["stress_bp"] for c in cycles),
        "mean_dollars": _mean(c["arms"][arm]["net"] for c in cycles),
        "tail": tail(v),
        "worst": min(v) if v else None,
        "ratio": ratio(v),
        "win_share": _mean(1.0 if x > 0 else 0.0 for x in v),
        "forced_legs": sum(c["arms"][arm]["forced_legs"] for c in cycles),
    }


def entry_summary(cycles: list[dict]) -> dict:
    """What the entries looked like: how many fell at each days-to-expiry, and the collar's own net."""
    dte = Counter(c["entry_dte"] for c in cycles)
    return {
        "by_entry_dte": {str(k): dte[k] for k in sorted(dte)},
        "collar_credit_mean": _mean(c["collar_credit"] for c in cycles),
        "put_pct_mean": _mean(c["put_pct"] for c in cycles),
        "call_pct_mean": _mean(c["call_pct"] for c in cycles),
    }


def analyze(cycles: list[dict]) -> dict:
    """The design window: every test, Holm across them, and each arm's own numbers."""
    rows = in_window(cycles, "design")
    readings = {f"{x}|{ref}": compare(rows, x, ref, seed=SEED + i) for i, (x, ref) in enumerate(TESTS)}
    p = {k: v["p"] for k, v in readings.items()}
    reject, adjusted = core_stats.holm(p, JUDGED["alpha"]), core_stats.holm_adjusted(p)
    tests = {
        key: {**cmp, "holm_p": adjusted[key], **design_decision(cmp, reject[key], len(rows))}
        for key, cmp in readings.items()
    }
    return {"cycles": len(rows), "entries": entry_summary(rows), "tests": tests,
            "arms": {a: arm_summary(rows, a) for a in ARMS}}  # fmt: skip


def analyze_holdout(cycles: list[dict], design_tests: dict) -> dict:
    """The holdout, read only for the tests the design passed; nothing else of it is reported."""
    rows = in_window(cycles, "holdout")
    tests = {}
    for i, (x, ref) in enumerate(TESTS):
        key = f"{x}|{ref}"
        if design_tests[key].get("decision") != "pass":
            tests[key] = {"decision": "not judged", "why": "no design pass"}
            continue
        cmp = compare(rows, x, ref, seed=SEED + i)
        tests[key] = {**cmp, **holdout_decision(design_tests[key], cmp, len(rows))}
    judged = {a for key, t in tests.items() if t["decision"] != "not judged" for a in key.split("|")}
    return {
        "cycles": len(rows),
        "tests": tests,
        "arms": {a: arm_summary(rows, a) for a in ARMS if a in judged},
    }


# ------------------------------------------------------------------------------------------------
# The stores.


def out_dir() -> Path:
    from cherrypick.backtest import paths

    d = paths.results_dir() / "research" / "item115"
    d.mkdir(parents=True, exist_ok=True)
    return d


def chain_store():
    from cherrypick.backtest import paths, settings

    db = paths.vendor_dir(settings.load()) / "eod_chains.db"
    return sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)


def load_closes(db: Path | None = None) -> dict[date, float]:
    """SLV's raw daily closes from the technicals history store (read-only)."""
    if db is None:
        from cherrypick.technicals import paths as tpaths

        db = tpaths.history_db()
    conn = sqlite3.connect(f"file:{Path(db).as_posix()}?mode=ro", uri=True)
    try:
        rows = conn.execute("SELECT date, close FROM bars WHERE symbol = ? AND close IS NOT NULL", (SYMBOL,))
        return {date.fromisoformat(d): float(c) for d, c in rows}
    finally:
        conn.close()


def require_closes(closes: dict[date, float], share: float = 0.95) -> None:
    """Refuse to run on a close history that covers too few of the windows' trading days: a thin store
    would drop every cycle as `no_entry_close` and read as too little data, not a broken input."""
    days, d = [], DESIGN[0]
    while d <= LAST_EXPIRY:
        if cal.is_trading_day(d):
            days.append(d)
        d += timedelta(days=1)
    held = sum(1 for d in days if d in closes)
    if held < share * len(days):
        raise SystemExit(
            f"{SYMBOL} closes cover {held} of {len(days)} trading days: the history store is thin"
        )


def closes_fingerprint(closes: dict[date, float]) -> dict:
    """The closes the study can read, as a count and a hash (never a price)."""
    lo, hi = DESIGN[0] - timedelta(days=5), LAST_EXPIRY
    held = sorted((d.isoformat(), c) for d, c in closes.items() if lo <= d <= hi)
    digest = hashlib.sha256(json.dumps(held, separators=(",", ":")).encode()).hexdigest()
    return {"symbol": SYMBOL, "rows": len(held), "sha256": digest}


def run_all(
    inputs: Inputs, conn, closes: dict[date, float], rep: core_progress.Reporter
) -> tuple[list[dict], dict]:
    """Every expiry the requests file names, replayed."""
    expiries = sorted({date.fromisoformat(e) for _, e, _, _ in inputs.keys})
    rep.split("expiries", [SYMBOL] * len(expiries), unit="expiries")
    cycles: list[dict] = []
    drops: dict[str, dict[str, int]] = {"design": {}, "holdout": {}, "outside": {}}
    for exp in expiries:
        sessions = [date.fromisoformat(s) for s in inputs.sessions(conn, SYMBOL, exp.isoformat())]
        iso = exp.isoformat()
        if sessions:
            t, why = cycle(
                exp, sessions, lambda s, iso=iso: inputs.chain(conn, SYMBOL, s.isoformat(), iso), closes
            )
        else:
            t, why = None, "no_path_sessions"  # nothing stored for the path: not fetched, or fetch failed
        rep.advance("expiries", key=SYMBOL, current=iso)
        if t is None:
            # Counted in the window its nominal entry falls in, so a design-only report shows no holdout.
            bucket = drops[window_of(exp - timedelta(days=ENTRY_DTE)) or "outside"]
            bucket[why] = bucket.get(why, 0) + 1
            continue
        cycles.append(t)
    return cycles, drops


def results_doc(cycles: list[dict], drops: dict, read: dict, closes_read: dict, *, smoke: bool) -> dict:
    """The result file's body. Only what the verdict read is reported: the design always, the holdout
    only for a test whose design passed."""
    doc: dict = {
        "licence": "derived from licensed vendor data: never commit or publish",
        "item": ITEM,
        "rule": JUDGED,
        "drops": {"design": drops["design"]},
        "inputs": {**read, "closes": closes_read},
    }
    design_rows = in_window(cycles, "design")
    if smoke:
        doc.update({
            "smoke": True,
            "verdict": "smoke",
            "arms": {a: {"n": len(design_rows)} for a in ARMS},
            "entries": entry_summary(design_rows),
        })  # fmt: skip
        return doc
    doc["design"] = analyze(cycles)
    tests = doc["design"]["tests"]
    any_pass = any(t.get("decision") == "pass" for t in tests.values())
    if any_pass:
        doc["holdout"] = analyze_holdout(cycles, tests)
        doc["drops"]["holdout"] = drops["holdout"]
        word = verdict_word(tests, doc["holdout"]["tests"])
        read_rows = cycles
    else:
        doc["holdout"] = {"verdict": kit_rule.NOT_READ, "why": "no design pass"}
        word = verdict_word(tests, None)
        read_rows = design_rows
    doc["verdict"] = {"K": word}
    doc["confirmed"] = sorted(
        k for k, t in doc["holdout"].get("tests", {}).items() if t.get("decision") == "pass"
    )
    doc["arms"] = {a: {"n": len(read_rows)} for a in ARMS}
    return doc


def finite(obj):
    """`obj` with every infinite float written as a string, so the file stays strict JSON."""
    if isinstance(obj, dict):
        return {k: finite(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [finite(v) for v in obj]
    if isinstance(obj, float) and math.isinf(obj):
        return "inf" if obj > 0 else "-inf"
    return obj


# ------------------------------------------------------------------------------------------------
# The steps.


def cmd_plan(args) -> int:
    path = Path(args.out) if args.out else out_dir() / "path_requests.json"
    reqs = requests()
    write_text_atomic(path, json.dumps({"requests": reqs}, indent=1))
    print(json.dumps({"written": str(path), "paths": len(reqs)}))
    return 0


def cmd_study(args) -> int:
    inputs = Inputs(out_dir() / "path_requests.json")
    closes = load_closes()
    require_closes(closes)
    conn = chain_store()
    job = "item115-smoke" if args.smoke else "item115-study"
    try:
        with core_progress.Reporter(job) as rep:
            cycles, drops = run_all(inputs, conn, closes, rep)
            read = inputs.fingerprint(conn)
    finally:
        conn.close()
    doc = results_doc(cycles, drops, read, closes_fingerprint(closes), smoke=args.smoke)
    name = "smoke.json" if args.smoke else "results.json"
    path = Path(args.out) if args.out else out_dir() / name
    write_text_atomic(path, json.dumps(finite(doc), indent=1, default=str, allow_nan=False))
    print(json.dumps({"written": str(path), "verdict": doc["verdict"]}))
    return 0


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
