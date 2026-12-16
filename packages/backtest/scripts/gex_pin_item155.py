"""Item 155: does SPX close near its largest-exposure strike more often than near a strike the same
distance on the other side of spot, on both sides at once? Item 12's pin read, made one that can fire.

The declaration is research/items/item155.md; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

    python packages/backtest/scripts/gex_pin_item155.py study --smoke
    python packages/backtest/scripts/gex_pin_item155.py study

Signal only: no option is priced. Over every complete session the full set's SPX same-day store holds
from 2020-01-03, at each decision time (`TIMES`) the spot is the store's last at or before it and the
profile is its latest `gex_profile_history` snapshot at or before it, at most `STALE_MINUTES` old
(never a later one). From the profile, by level type (`LEVELS`):

- **gamma:** each strike's absolute net exposure, through `core.quotehistory.profile_surface`
  (`core.gex`, the one engine);
- **oi:** each strike's call plus put open interest.

On each side of spot the level `K` is the strike of largest exposure. Its baseline is the mirror point
`2 x spot - K`, the same distance `d` on the other side. A session scores, per side,
`hit - control`: `hit` is 1 when the official close lands within `d / 2` of `K`, `control` is 1 when it
lands within `d / 2` of the mirror. Drift moves the close toward one side and away from the other, so
it lifts one side's score and lowers the other's; a pin lifts both. Item 12's read compared the two
sides by direction alone, which made them complements, so it could never pass.

A level nearer spot than `MIN_DISTANCE` points is not read (its band would be under a strike wide).

**The verdict** (`FORECAST_RULE`): an arm (one time, one level type) passes when, on BOTH sides, the mean
score is above zero at a one-sided t of `t_bar` or more after Holm across the six arms, and above zero
in each half either side of `halves`. Fewer than `min_n` scored sessions on a side is no verdict.

- `study`: the whole window, to `{results}/results.json`.
- `study --smoke`: the first `SMOKE_SESSIONS` sessions, to `{results}/smoke.json`, never a verdict.
"""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
import statistics
import sys
from datetime import date, datetime
from pathlib import Path

from cherrypick.core import calendar as cal
from cherrypick.core import progress as core_progress
from cherrypick.core.clock import ET
from cherrypick.core.jsonio import write_text_atomic
from cherrypick.core.quotehistory import profile_surface

from cherrypick.backtest.study import common

ITEM = 155

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, fixed by the declaration before any run. A signal read prices nothing, so it
#: carries no capital or tail bar: it is declared as a FORECAST_RULE.
FORECAST_RULE = {
    "t_bar": 2.0,
    "holm": {"alpha": 0.05},
    "halves": "2023-07-01",
    "min_n": 100,
    "both_sides": True,
    "band": "half the level's distance from spot",
    "baseline": "the mirror point, the same distance on the other side of spot",
}

WINDOW = {"symbol": "SPX", "store": "SPX-60s-full.db", "store_tag": "full", "from": "2020-01-03"}
#: Decision times, minutes after midnight ET: 10:00, 12:00, 14:00.
TIMES = {"1000": 600, "1200": 720, "1400": 840}
LEVELS = ("gamma", "oi")
SIDES = ("above", "below")
#: A profile or a spot older than this at the decision is no reading.
STALE_MINUTES = 15
#: A level nearer spot than this, in index points, is not read.
MIN_DISTANCE = 5.0
SMOKE_SESSIONS = 20
#: The source the store labels an official close with: the vendor's index print, or the public file's.
OFFICIAL = ("thetadata:index_eod", "cboe:index_close")

PASS, FAIL, NO_VERDICT = "pass", "fail", "no verdict"

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`. Nothing is fetched.
CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)


def arm_names() -> list[str]:
    return [f"{lt}-{t}" for t in TIMES for lt in LEVELS]


# --------------------------------------------------------------------------- pure pieces
def levels(rows: list[dict], spot: float) -> dict[str, dict[str, float | None]]:
    """The largest-exposure strike above and below spot, by level type."""
    out: dict[str, dict[str, float | None]] = {lt: {"above": None, "below": None} for lt in LEVELS}
    surf = profile_surface(rows, spot)
    if surf.get("ok"):
        per = surf["per_strike"]
        for side, keep in (("above", lambda k: k > spot), ("below", lambda k: k < spot)):
            best = max((s for s in per if keep(s["strike"])), key=lambda s: abs(s["net_gex"]), default=None)
            out["gamma"][side] = float(best["strike"]) if best else None
    for side, keep in (("above", lambda k: k > spot), ("below", lambda k: k < spot)):

        def total(r):
            return float(r.get("call_oi") or 0) + float(r.get("put_oi") or 0)

        held = [r for r in rows if keep(float(r["strike"])) and total(r) > 0]
        best = max(held, key=total, default=None)
        out["oi"][side] = float(best["strike"]) if best else None
    return out


def score(level: float | None, spot: float, close: float) -> int | None:
    """`hit - control` for one level: 1, 0 or -1; None when the level is not read."""
    if level is None:
        return None
    d = abs(level - spot)
    if d < MIN_DISTANCE:
        return None
    mirror = 2 * spot - level
    hit = abs(close - level) < d / 2
    control = abs(close - mirror) < d / 2
    return int(hit) - int(control)


def latest_at(series: list[tuple[int, object]], minute: int):
    """The last item at or before `minute`, at most `STALE_MINUTES` old, else None."""
    best = None
    for m, v in series:
        if minute - STALE_MINUTES <= m <= minute:
            best = v
        elif m > minute:
            break
    return best


def session_scores(
    spots: list[tuple[int, float]], profiles: list[tuple[int, list[dict]]], close: float
) -> dict:
    """{arm: {side: score}} for one session; an arm or side with no reading is left out."""
    out: dict[str, dict[str, int]] = {}
    for tname, minute in TIMES.items():
        spot, rows = latest_at(spots, minute), latest_at(profiles, minute)
        if spot is None or rows is None:
            continue
        lv = levels(rows, spot)
        for lt in LEVELS:
            for side in SIDES:
                s = score(lv[lt][side], spot, close)
                if s is not None:
                    out.setdefault(f"{lt}-{tname}", {})[side] = s
    return out


def side_line(xs: list[int]) -> dict:
    """n, mean, one-sided t and its p (normal tail) for one side's scores."""
    n = len(xs)
    if n < 2:
        return {"n": n, "mean": statistics.fmean(xs) if xs else None, "t": None, "p": None}
    mean, sd = statistics.fmean(xs), statistics.stdev(xs)
    t = mean / (sd / math.sqrt(n)) if sd > 0 else None
    p = 0.5 * math.erfc(t / math.sqrt(2)) if t is not None else None
    return {"n": n, "mean": mean, "t": t, "p": p}


def judge(scored: dict[str, list[tuple[str, dict[str, int]]]], rule: dict = FORECAST_RULE) -> dict:
    """Each arm's word and why from its sessions' scores [(date, {side: score})]."""
    halves = rule["halves"]
    lines = {}
    for arm, rows in scored.items():
        per = {}
        for side in SIDES:
            xs = [(d, s[side]) for d, s in rows if side in s]
            per[side] = {
                "window": side_line([x for _, x in xs]),
                "first": side_line([x for d, x in xs if d < halves]),
                "second": side_line([x for d, x in xs if d >= halves]),
            }
        lines[arm] = per
    # Holm across the arms on the window: an arm's p is its weaker side's, since both must hold.
    ps = {
        a: max((lines[a][s]["window"]["p"] if lines[a][s]["window"]["p"] is not None else 1.0) for s in SIDES)
        for a in lines
    }
    m = len(ps)
    holm_ok, failed_before = {}, False
    for i, (a, p) in enumerate(sorted(ps.items(), key=lambda kv: kv[1])):
        ok = not failed_before and p <= rule["holm"]["alpha"] / (m - i)
        failed_before = failed_before or not ok
        holm_ok[a] = ok
    arms = {}
    for a, per in lines.items():
        n = min(per[s]["window"]["n"] for s in SIDES)
        if n < rule["min_n"]:
            word, why = NO_VERDICT, f"{n} scored sessions on its thinner side, under {rule['min_n']}"
        else:
            bad = []
            for s in SIDES:
                w = per[s]["window"]
                if not (w["t"] is not None and w["mean"] > 0 and w["t"] >= rule["t_bar"]):
                    bad.append(f"the {s} side's score is not above zero at t {rule['t_bar']}")
                elif not all(
                    per[s][h]["mean"] is not None and per[s][h]["mean"] > 0 for h in ("first", "second")
                ):
                    bad.append(f"the {s} side is not above zero in both halves")
            if not bad and not holm_ok[a]:
                bad.append("both sides clear the bar but not after Holm across the six arms")
            word = FAIL if bad else PASS
            why = (
                "; ".join(bad) if bad else "the close lands near the level more than its mirror on both sides"
            )
        arms[a] = {"n": n, "verdict": word, "why": why, "sides": per, "holm_p": ps[a]}
    return arms


# --------------------------------------------------------------------------- the store
def minute_of(ts: float) -> int:
    t = datetime.fromtimestamp(ts, ET)
    return t.hour * 60 + t.minute


def day_span(day: str) -> tuple[float, float]:
    d = date.fromisoformat(day)
    lo = datetime(d.year, d.month, d.day, 9, 30, tzinfo=ET).timestamp()
    hi = datetime(d.year, d.month, d.day, 16, 0, tzinfo=ET).timestamp()
    return lo, hi


def sessions(conn: sqlite3.Connection, smoke: bool) -> list[str]:
    """Complete stored sessions from the window's start that are full trading days."""
    days = [
        d
        for (d,) in conn.execute(
            "SELECT trade_date FROM vendor_sessions WHERE symbol = ? AND status = 'complete' "
            "AND trade_date >= ? ORDER BY trade_date",
            (WINDOW["symbol"], WINDOW["from"]),
        )
        if cal.is_trading_day(date.fromisoformat(d)) and not cal.is_early_close(date.fromisoformat(d))
    ]
    return days[:SMOKE_SESSIONS] if smoke else days


def official_closes(conn: sqlite3.Connection) -> dict[str, float]:
    return {
        d: float(c)
        for d, c, src in conn.execute(
            "SELECT trade_date, close, source FROM daily_closes WHERE symbol = ?", (WINDOW["symbol"],)
        )
        if src in OFFICIAL and c
    }


def load_day(
    conn: sqlite3.Connection, day: str
) -> tuple[list[tuple[int, float]], list[tuple[int, list[dict]]]]:
    """The session's spot trail and its profiles, each by minute, read by indexed range only."""
    spots = [
        (minute_of(ts), float(s))
        for ts, s in conn.execute(
            "SELECT ts, spot FROM gex_spot_history WHERE symbol = ? AND trade_date = ? ORDER BY ts",
            (WINDOW["symbol"], day),
        )
    ]
    lo, hi = day_span(day)
    grouped: dict[float, list[dict]] = {}
    for ts, strike, coi, poi, cg, pg in conn.execute(
        "SELECT ts, strike, call_oi, put_oi, call_gamma, put_gamma FROM gex_profile_history "
        "WHERE symbol = ? AND ts >= ? AND ts <= ? ORDER BY ts",
        (WINDOW["symbol"], lo, hi),
    ):
        grouped.setdefault(ts, []).append(
            {"strike": strike, "call_oi": coi, "put_oi": poi, "call_gamma": cg, "put_gamma": pg}
        )
    return spots, [(minute_of(ts), rows) for ts, rows in sorted(grouped.items())]


def study(conn: sqlite3.Connection, smoke: bool, rep: core_progress.Reporter) -> dict:
    days = sessions(conn, smoke)
    closes = official_closes(conn)
    rep.split("sessions", [WINDOW["symbol"]] * len(days), unit="sessions")
    scored: dict[str, list[tuple[str, dict[str, int]]]] = {a: [] for a in arm_names()}
    no_close = []
    for day in days:
        close = closes.get(day)
        if close is None:
            no_close.append(day)
        else:
            spots, profiles = load_day(conn, day)
            for arm, sides in session_scores(spots, profiles, close).items():
                scored[arm].append((day, sides))
        rep.advance("sessions", key=WINDOW["symbol"], current=day)
    return {"days": days, "scored": scored, "no_close": no_close}


def result_doc(run: dict, smoke: bool = False) -> dict:
    arms = judge(run["scored"])
    doc = {
        "licence": common.LICENSE,
        "item": ITEM,
        "rule": FORECAST_RULE,
        "window": {**WINDOW, "sessions": [run["days"][0], run["days"][-1]] if run["days"] else None},
        "arms": arms,
        "verdict": {a: b["verdict"] for a, b in arms.items()},
        "beside": {"sessions": len(run["days"]), "without_an_official_close": len(run["no_close"])},
    }
    if smoke:
        doc["smoke"], doc["verdict"] = True, "smoke"
    return doc


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    st = sub.add_parser("study")
    st.add_argument("--smoke", action="store_true", help=f"the first {SMOKE_SESSIONS} sessions")
    st.add_argument("--out", default=None)
    args = p.parse_args(argv)
    from cherrypick.backtest import settings, store

    s = store.tagged(settings.load(None), "full")
    db = store.db_path(s, WINDOW["symbol"], 60)
    out = (
        Path(args.out)
        if args.out
        else common.out_dir(ITEM) / ("smoke.json" if args.smoke else "results.json")
    )
    job = f"gex_pin_item155-{'smoke' if args.smoke else 'study'}"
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
    print(json.dumps({"written": str(out), "verdict": "smoke" if args.smoke else "done"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
