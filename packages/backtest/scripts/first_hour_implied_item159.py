"""Item 159: item 81's first-hour persistence forecast, with the 10:30 0DTE implied move as a control.

The declaration is research/items/item159.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

A forecast study, not a trade, on the full set's SPX same-day store at one minute (`SPX-60s-full.db`).
Item 81 found that a first hour wider than its recent median is followed by a wider rest of the day,
beyond the HAR terms and the gap. Its model never held what the options market already charged at
10:30. This item adds that charge, the same-day at-the-money straddle at 10:30 over the forward (log),
to item 81's controls, and asks again whether the first hour's width (`w`) still carries the rest of
the day. If it does, the market under-prices it and a long-premium trade is worth designing; if not,
the persistence is true and priced.

The feature, the HAR terms, the gap and the outcome are item 81's, copied (a study does not load
another study's script). The rule is `FORECAST_RULE`.

- `study`: one read over every session from `FORECAST_RULE["from"]`, written to
  `{results}/results.json`: `arms` and `verdict` (`{"persistence": word}`) beside what is reported.
- `study --smoke`: the sessions through `SMOKE_THROUGH`, to `{results}/smoke.json`, never a verdict.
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
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from cherrypick.core import progress as core_progress
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import common

ITEM = 159

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, fixed by the declaration before any run.
FORECAST_RULE = {
    "kind": "forecast",
    "symbol": "SPX",
    "store_tag": "full",
    "from": "2022-05-16",
    "min_samples": 380,
    "max_gap_days": 4,
    "har": [1, 5, 22],
    "ib_median_sessions": 20,
    "ib_end": "10:30",
    "outcome_from": "10:30",
    "implied_at": "10:30",
    "implied_within_minutes": 5,
    "test": {"outcome": "y", "sign": 1, "min_effect": 0.10},
    "t_bar": 2.0,
    "min_n": 200,
    "bootstrap": {"block": 10, "resamples": 10000, "seed": 159},
    "splits": [],
    "halves": "2024-09-01",
    "coverage": {"max_skipped_share": 0.05},
}

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`. Nothing is fetched.
CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)

SMOKE_THROUGH = "2022-09-30"
ARM = "persistence"
ET = ZoneInfo("America/New_York")
PASS, FAIL, NO_VERDICT = "pass", "fail", "no verdict"
HAR_TERMS = ("ln_r1", "ln_r5", "ln_r22", "gap")
CONTROLS = (*HAR_TERMS, "ln_im")
FEATURE = "w"
HISTORY = 22
PUT, CALL = 0, 1


# --------------------------------------------------------------------------- item 81's pieces, copied


def hhmm(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def minute_of(ts: float) -> int:
    t = datetime.fromtimestamp(ts, ET)
    return t.hour * 60 + t.minute


def ib_of(samples: list[tuple[float, float]], ib_end: int) -> tuple[float, float] | None:
    """The first hour's (low, high): every stamp before `ib_end`."""
    ib = [px for ts, px in samples if minute_of(ts) < ib_end]
    return (min(ib), max(ib)) if ib else None


def day_row(
    day: str,
    samples: list[tuple[float, float]],
    prior_close: float,
    history: list[float],
    ib_history: list[float],
    *,
    ib_end: int,
    outcome_from: int,
    median_n: int,
) -> dict | None:
    """One session's feature, HAR controls, gap and outcome (item 81's, less its extension outcome).
    `history` holds the prior sessions' range ÷ close and `ib_history` their first-hour range ÷ prior
    close, oldest first."""
    ib = ib_of(samples, ib_end)
    rest = [px for ts, px in samples if minute_of(ts) >= outcome_from]
    if ib is None or len(rest) < 2 or len(history) < HISTORY or len(ib_history) < median_n:
        return None
    ib_frac = (ib[1] - ib[0]) / prior_close
    med = statistics.median(ib_history[-median_n:])
    rest_range = max(rest) - min(rest)
    if ib_frac <= 0 or med <= 0 or rest_range <= 0 or min(history[-HISTORY:]) <= 0:
        return None
    return {
        "date": day,
        "w": math.log(ib_frac / med),
        "y": math.log(rest_range / prior_close),
        "ln_r1": math.log(history[-1]),
        "ln_r5": math.log(sum(history[-5:]) / 5),
        "ln_r22": math.log(sum(history[-HISTORY:]) / HISTORY),
        "gap": abs(samples[0][1] - prior_close) / prior_close,
    }


def build_rows(sessions: dict[str, list[tuple[float, float]]], rule: dict) -> tuple[list[dict], dict]:
    """Every day item 81's model reads, and the counts dropped. A short session or a calendar gap
    restarts both histories, so no series runs across a hole."""
    rows: list[dict] = []
    dropped = {"short": 0, "gap": 0, "history": 0, "incomplete": 0}
    history: list[float] = []
    ib_history: list[float] = []
    prev: str | None = None
    ib_end = hhmm(rule["ib_end"])
    for d in sorted(sessions):
        samples = sessions[d]
        if len(samples) < rule["min_samples"]:
            dropped["short"] += 1
            prev, history, ib_history = None, [], []
            continue
        prior_close = sessions[prev][-1][1] if prev is not None else None
        if (
            prev is not None
            and (date.fromisoformat(d) - date.fromisoformat(prev)).days > rule["max_gap_days"]
        ):
            dropped["gap"] += 1
            history, ib_history, prior_close = [], [], None
        elif (
            prior_close is not None
            and len(history) >= HISTORY
            and len(ib_history) >= rule["ib_median_sessions"]
        ):
            row = day_row(
                d, samples, prior_close, history, ib_history,
                ib_end=ib_end, outcome_from=hhmm(rule["outcome_from"]),
                median_n=rule["ib_median_sessions"],
            )  # fmt: skip
            if row is None:
                dropped["incomplete"] += 1
            else:
                rows.append(row)
        elif prior_close is not None:
            dropped["history"] += 1
        px = [p for _, p in samples]
        ib = ib_of(samples, ib_end)
        if prior_close is not None and ib is not None:
            ib_history.append((ib[1] - ib[0]) / prior_close)
        history.append((max(px) - min(px)) / px[-1])
        prev = d
    return rows, dropped


def solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting; raises ValueError on a singular system."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        if abs(m[p][c]) < 1e-12:
            raise ValueError("singular design matrix")
        m[c], m[p] = m[p], m[c]
        for r in range(n):
            if r != c:
                f = m[r][c] / m[c][c]
                for k in range(c, n + 1):
                    m[r][k] -= f * m[c][k]
    return [m[i][n] / m[i][i] for i in range(n)]


def _x(rows: list[dict], controls: tuple[str, ...]) -> list[list[float]]:
    return [[1.0, *(r[c] for c in controls), r[FEATURE]] for r in rows]


def _normal(x: list[list[float]], y: list[float], idx) -> tuple[list[list[float]], list[float]]:
    k = len(x[0])
    xtx = [[0.0] * k for _ in range(k)]
    xty = [0.0] * k
    for i in idx:
        xi, yi = x[i], y[i]
        for a in range(k):
            xa = xi[a]
            xty[a] += xa * yi
            row = xtx[a]
            for b in range(a, k):
                row[b] += xa * xi[b]
    for a in range(k):
        for b in range(a):
            xtx[a][b] = xtx[b][a]
    return xtx, xty


def ols(rows: list[dict], outcome: str, controls: tuple[str, ...] = CONTROLS) -> dict[str, float]:
    """Least squares of `outcome` on the controls and the feature, by the normal equations."""
    xtx, xty = _normal(_x(rows, controls), [r[outcome] for r in rows], range(len(rows)))
    return dict(zip(("const", *controls, FEATURE), solve(xtx, xty), strict=True))


def coef_or_none(rows: list[dict], outcome: str, controls: tuple[str, ...] = CONTROLS, name: str = FEATURE):
    if len(rows) <= len(controls) + 2:
        return None
    try:
        return ols(rows, outcome, controls)[name]
    except ValueError:
        return None


def stationary_indices(n: int, block: int, rng: random.Random) -> list[int]:
    """One stationary-bootstrap resample (Politis and Romano): runs of mean length `block`, wrapping."""
    out, i = [], rng.randrange(n)
    p = 1.0 / block
    while len(out) < n:
        out.append(i)
        i = rng.randrange(n) if rng.random() < p else (i + 1) % n
    return out


def boot_se(
    rows: list[dict], outcome: str, *, block: int, resamples: int, seed: int, rep=None
) -> float | None:
    """The bootstrap standard error of the feature's coefficient over the rows in time order."""
    x, y = _x(rows, CONTROLS), [r[outcome] for r in rows]
    rng = random.Random(seed)
    draws = []
    if rep is not None:
        rep.phase("bootstrap", total=resamples, unit="draws")
    for k in range(resamples):
        xtx, xty = _normal(x, y, stationary_indices(len(rows), block, rng))
        try:
            draws.append(solve(xtx, xty)[-1])
        except ValueError:
            pass
        if rep is not None and k % 100 == 99:
            rep.advance("bootstrap", n=100)
    if len(draws) < 2:
        return None
    mean = sum(draws) / len(draws)
    return math.sqrt(sum((d - mean) ** 2 for d in draws) / (len(draws) - 1))


# --------------------------------------------------------------------------- the implied move


def implied_move(quotes: list[tuple[int, float, float, float]]) -> float | None:
    """The same-day at-the-money straddle over the forward, from one sample's quotes (side, strike,
    bid, ask). The at-the-money strike is the one whose call and put mids are nearest each other,
    among strikes two-sided on both sides; the forward is that strike plus call less put (parity)."""
    sides: dict[float, dict[int, float]] = {}
    for side, strike, bid, ask in quotes:
        if bid > 0 and ask >= bid:
            sides.setdefault(strike, {})[side] = (bid + ask) / 2
    both = [(k, s[CALL], s[PUT]) for k, s in sides.items() if CALL in s and PUT in s]
    if not both:
        return None
    k, c, p = min(both, key=lambda t: (abs(t[1] - t[2]), t[0]))
    forward = k + c - p
    return (c + p) / forward if forward > 0 else None


def implied_at(conn: sqlite3.Connection, symbol: str, day: str, at: str, within: int) -> float | None:
    """The implied move from the day's first same-day-expiry sample at or after `at`, no later than
    `within` minutes past it."""
    y, mo, d = map(int, day.split("-"))
    h, mi = map(int, at.split(":"))
    lo = datetime(y, mo, d, h, mi, tzinfo=ET).timestamp()
    sample = conn.execute(
        "SELECT id FROM gex_quote_samples WHERE symbol = ? AND trade_date = ? AND ts >= ? AND ts < ? "
        "AND expiration = ? ORDER BY ts LIMIT 1",
        (symbol, day, lo, lo + 60 * within, day),
    ).fetchone()
    if sample is None:
        return None
    quotes = conn.execute(
        "SELECT side, strike, bid, ask FROM gex_quotes WHERE sample_id = ?", (sample[0],)
    ).fetchall()
    return implied_move(quotes)


# --------------------------------------------------------------------------- the run


def load(conn: sqlite3.Connection, rule: dict, through: str | None, rep) -> tuple[dict, dict]:
    """Each complete session's one-minute spots (the store's own ledger names them), and its implied
    move at 10:30 (None where none is read)."""
    days = [
        d
        for (d,) in conn.execute(
            "SELECT trade_date FROM vendor_sessions WHERE symbol = ? AND trade_date >= ? "
            "AND status = 'complete' ORDER BY trade_date",
            (rule["symbol"], rule["from"]),
        )
        if through is None or d <= through
    ]
    rep.split("sessions", [rule["symbol"]] * len(days), unit="days")
    sessions: dict[str, list[tuple[float, float]]] = {}
    implied: dict[str, float | None] = {}
    for d in days:
        minutes: list[tuple[float, float]] = []
        for ts, px in conn.execute(
            "SELECT ts, spot FROM gex_spot_history WHERE symbol = ? AND trade_date = ? AND spot > 0 "
            "ORDER BY ts",
            (rule["symbol"], d),
        ):
            minutes.append((float(ts), float(px)))
            if len(minutes) % 50 == 0:  # a session's minutes are hundreds of rows: say so as they come
                rep.at("sessions", f"{d} minute {len(minutes)}")
        sessions[d] = minutes
        rep.at("sessions", f"{d} 10:30 straddle")
        implied[d] = implied_at(conn, rule["symbol"], d, rule["implied_at"], rule["implied_within_minutes"])
        rep.advance("sessions", key=rule["symbol"], current=d)
    return sessions, implied


def with_implied(rows: list[dict], implied: dict[str, float | None]) -> tuple[list[dict], list[str]]:
    """The rows with `ln_im` attached, and the days item 81's model reads that have no implied move."""
    out, skipped = [], []
    for r in rows:
        im = implied.get(r["date"])
        if im is None or im <= 0:
            skipped.append(r["date"])
        else:
            out.append({**r, "ln_im": math.log(im)})
    return out, skipped


def judge(
    rows: list[dict], skipped: list[str], rule: dict, *, resamples: int | None = None, rep=None
) -> dict:
    """The one declared test: the feature's coefficient with the implied move among the controls,
    its bootstrap t, its sign in both halves, and the coverage floor."""
    spec = rule["test"]
    outcome, sign = spec["outcome"], spec["sign"]
    eligible = len(rows) + len(skipped)
    out: dict = {"n": len(rows), "coverage": {"eligible": eligible, "skipped": len(skipped)}}
    if len(rows) < rule["min_n"]:
        return {**out, "verdict": NO_VERDICT, "why": f"{len(rows)} days < {rule['min_n']}"}
    coef = ols(rows, outcome)[FEATURE]
    bs = rule["bootstrap"]
    se = boot_se(
        rows, outcome, block=bs["block"], resamples=resamples or bs["resamples"], seed=bs["seed"], rep=rep
    )
    t = coef / se if se else None
    halves = {
        "first": coef_or_none([r for r in rows if r["date"] < rule["halves"]], outcome),
        "second": coef_or_none([r for r in rows if r["date"] >= rule["halves"]], outcome),
    }
    checks = {
        "effect": sign * coef >= spec["min_effect"],
        "t": t is not None and sign * t >= rule["t_bar"],
        "halves": all(v is not None and sign * v > 0 for v in halves.values()),
    }
    out.update({"coef": coef, "se": se, "t": t, "halves": halves, "checks": checks})
    word = PASS if all(checks.values()) else FAIL
    if eligible and len(skipped) / eligible > rule["coverage"]["max_skipped_share"]:
        if word == PASS:
            return {
                **out,
                "verdict": NO_VERDICT,
                "why": "more days without a 10:30 implied move than the floor",
            }
    why = (
        "survives the implied move"
        if word == PASS
        else "fails: " + ", ".join(k for k, v in checks.items() if not v)
    )
    return {**out, "verdict": word, "why": why}


def reported(rows: list[dict]) -> dict:
    """Beside the verdict, never judged: item 81's model on the same days without the implied move,
    and the implied move's own coefficient."""
    return {
        "w_without_implied": coef_or_none(rows, "y", HAR_TERMS),
        "ln_im_coef": coef_or_none(rows, "y", CONTROLS, "ln_im"),
    }


def fingerprint(sessions: dict[str, list]) -> dict:
    """What the run read, as counts and a hash of them: never a price."""
    lines = "\n".join(f"{d}:{len(s)}" for d, s in sorted(sessions.items()))
    return {
        "sessions": len(sessions),
        "first": min(sessions) if sessions else None,
        "last": max(sessions) if sessions else None,
        "sha256": hashlib.sha256(lines.encode()).hexdigest(),
    }


def study(conn: sqlite3.Connection, smoke: bool, rep, *, resamples: int | None = None) -> dict:
    rule = FORECAST_RULE
    sessions, implied = load(conn, rule, SMOKE_THROUGH if smoke else None, rep)
    base, dropped = build_rows(sessions, rule)
    rows, skipped = with_implied(base, implied)
    arm = judge(rows, skipped, rule, resamples=resamples, rep=rep)
    return {"rows": rows, "skipped": skipped, "dropped": dropped, "arm": arm, "inputs": fingerprint(sessions)}


def result_doc(run: dict, smoke: bool = False) -> dict:
    rows = run["rows"]
    doc = {
        "licence": common.LICENSE,
        "item": ITEM,
        "rule": FORECAST_RULE,
        "window": {"from": rows[0]["date"] if rows else None, "through": rows[-1]["date"] if rows else None},
        "arms": {ARM: run["arm"]},
        "verdict": {ARM: run["arm"]["verdict"]},
        "reported": reported(rows),
        "beside": {"dropped": run["dropped"], "without_implied": run["skipped"], "inputs": run.get("inputs")},
    }
    if smoke:
        doc["smoke"], doc["verdict"] = True, "smoke"
    return doc


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    st = sub.add_parser("study")
    st.add_argument("--smoke", action="store_true", help=f"the sessions through {SMOKE_THROUGH}")
    st.add_argument("--out", default=None)
    args = p.parse_args(argv)
    from cherrypick.backtest import settings, store

    s = store.tagged(settings.load(None), "full")
    db = store.db_path(s, FORECAST_RULE["symbol"], 60)
    out = (
        Path(args.out)
        if args.out
        else common.out_dir(ITEM) / ("smoke.json" if args.smoke else "results.json")
    )
    job = f"first_hour_implied_item159-{'smoke' if args.smoke else 'study'}"
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        with core_progress.Reporter(job) as rep:
            run = study(conn, args.smoke, rep)
            rep.phase("write", total=1, unit="files")
            out.parent.mkdir(parents=True, exist_ok=True)
            write_text_atomic(out, json.dumps(result_doc(run, args.smoke), indent=1, default=str))
            rep.advance("write")
    finally:
        conn.close()
    print(json.dumps({"written": str(out), "verdict": "smoke" if args.smoke else run["arm"]["verdict"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
