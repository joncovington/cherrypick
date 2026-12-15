"""Item 153: item 97's breakdown call spread held to settlement, read once from 2020.

The declaration is research/items/item153.md; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

The signal and the structure are item 97's, unchanged. The signal is a pure function
(`firing_minute`) on 30-minute bars cut by `core.signals.from_trail`, with `core.indicators.ema`. The
structure is an automation entered at the firing minute (`arm_at`) and replayed by
`cherrypick.automations.driver`, the engine paper runs, so every strike, fill and fee is paper's
arithmetic. Every session settles at the official SPX close (`official_history`): the public daily
file, else the store's close when its source is the index's end-of-day print. Three passes over one
window:

1. **The signal**: every session's spot trail, read once, in order; each session's firing minute.
2. **The arm**: the structure at that minute on each session it fired.
3. **The placebo**: every session gets `CONTROL_RULE["draws"]` copies of the structure, each at a
   fixed minute drawn from the arm's own entry minutes (seed 153). Any session, never only the ones
   the signal fired on.

Two literals decide it, and a pass needs both: `RULE` (the kit's three bars on the arm's trades, one
read with no split, the tail bar at two years of mean net) and `CONTROL_RULE` (the arm's mean net
against its placebo's per-session mean, over the window and in each half of it).

- `study`: writes `{results}/results.json` with `verdict` (`{arm: word}`, the bars and the control
  together) and the arm's one-line `why` beside the bars' own word in `arms`, what is reported beside
  it and `long_run`. Then `trades.jsonl` beside it: the arm's rows at the verdict fill, never a
  placebo draw.
- `study --smoke`: the first `SMOKE_SESSIONS` sessions from `SMOKE_FROM` with two draws, to `smoke.json`,
  never a verdict.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import random
import statistics
import sys
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path

from cherrypick.core import progress as core_progress
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import rows as kit_rows
from cherrypick.backtest.study import rule as kit_rule

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The kit's three bars, on the arm's trades, over one read. A trade whose entry delta cannot be read is
#: skipped and counted: more than `coverage.max_skipped_share` of the entries is no verdict.
RULE = {
    "t_bar": 2.0,
    "min_n": 150,
    "tail": {"per_year": "sample", "resamples": 10000, "seed": 153, "max_ratio": 2.0},
    "delta": True,
    "splits": [],
    "coverage": {"max_skipped_share": 0.05},
}

#: Against chance, fixed by the declaration before any run: over the window, and in each half of it
#: either side of `halves`.
CONTROL_RULE = {"draws": 20, "seed": 153, "t_bar": 2.0, "halves": "2023-07-01", "min_n": 150}

#: The window: the full set's SPX same-day store at one minute.
WINDOW = {"symbol": "SPX", "store": "SPX-60s-full.db", "from": "2020-01-03", "through": "2026-12-11"}

#: The span items 97 and 130 read for this arm, reported apart from the rest.
READ_BEFORE = {"from": "2022-05-16", "through": "2026-11-20"}

#: The store's close is the settlement price only from this source; the public file gives the rest.
OFFICIAL = "thetadata:index_eod"

#: The signal as the source states it.
SIGNAL = {
    "bar_minutes": 30,
    "break_pct": 0.03,  # the close below the prior session's low by this much more, in percent
    "roc_n": 3,  # the close's rate of change over this many bars, below zero
    "ema_n": 20,  # the close below this many bars' EMA
    "latest": "15:00",  # no entry on a bar that ends after this
}

SMOKE_SESSIONS = 10
#: The smoke's first session: a stretch the arm trades in. The window's own first sessions are too
#: calm for an entry, and a smoke with no trade shows nothing.
SMOKE_FROM = "2020-02-20"
SMOKE_DRAWS = 2

ARM = "breakdown-call-spread"

#: The structure as the source states it, in our engine's words; `arm_at` gives it its entry minute.
STRUCTURE = {
    "name": ARM,
    "symbol": "SPX",
    "enabled": True,
    "expiry": {"kind": "dte", "days": 0, "tolerance": 0},
    "weekdays": [0, 1, 2, 3, 4],
    "legs": [
        {
            "name": "short_call",
            "right": "C",
            "side": -1,
            "strike": {"rule": "delta", "target": 0.30, "match": "nearest"},
        },
        {
            "name": "long_call",
            "right": "C",
            "side": 1,
            "strike": {"rule": "from_leg", "leg": "short_call", "points": 15, "match": "exact"},
        },
    ],
    "gates": [],
    "size": {"contracts": 1},
    "limits": {"max_open": 1, "per_day": 1},
    "exit": {},
}

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`. Nothing is fetched:
#: the store already holds the window. The smoke runs first, so a crash or no trades shows in minutes.
CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)

PASS, FAIL, NO_VERDICT, NOT_READ = "pass", "fail", "no verdict", "not read"
RATE_STALE_DAYS = 10
PLACEBO = "~p"


# --------------------------------------------------------------------------- pure pieces


def hhmm(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def minute_of(text: str) -> int:
    h, mm = text.split(":")
    return int(h) * 60 + int(mm)


def bar_ticks(trail: Sequence[tuple[int, float]]) -> list[tuple[int, float]]:
    """A 60 s store's samples as ticks for `core.signals.from_trail`: the sample at minute m is the close
    of the one-minute bar ending at m, so it is placed in that bar (m - 1). A 30-minute bar's close is
    then the sample at its end (10:00's for the 09:30 bar), and the 16:00 sample closes the last bar."""
    return [(m - 1, p) for m, p in trail]


def firing_minute(
    bars: Sequence,
    session: str,
    prior_ok: Callable[[str, str], bool],
    signal: dict = SIGNAL,
) -> int | None:
    """The minute `session`'s signal fires (its bar's end), or None.

    `bars` are 30-minute bars, oldest first, over several sessions ending with `session`'s. The signal:
    a bar's close below the previous session's low by `break_pct` percent more, crossing there (armed
    at the session's start, re-armed only once a close is back above the level), while the close's
    rate of change over `roc_n` bars is below zero and the close is below the `ema_n`-bar EMA (both
    across the close). A cross the two conditions stop is spent. The first firing on a bar ending by
    `latest` counts. The previous session must be the trading day before (`prior_ok`), else nothing."""
    from cherrypick.core import indicators as ind

    idx = [i for i, b in enumerate(bars) if b.session == session]
    if not idx:
        return None
    first = idx[0]
    prev = [i for i in range(first) if bars[i].session == bars[first - 1].session] if first else []
    if not prev or not prior_ok(bars[prev[0]].session, session):
        return None
    level = min(bars[i].low for i in prev) * (1.0 - signal["break_pct"] / 100.0)
    closes = [b.close for b in bars]
    ema = ind.ema(closes, signal["ema_n"])
    latest = minute_of(signal["latest"])
    n = signal["roc_n"]
    armed = True
    for i in idx:
        if bars[i].end > latest:
            break
        below = bars[i].close < level
        if not below:
            armed = True
            continue
        if not armed:
            continue
        armed = False
        roc = (closes[i] / closes[i - n] - 1.0) if i >= n else None
        if roc is not None and roc < 0 and ema[i] is not None and closes[i] < ema[i]:
            return bars[i].end
    return None


def arm_at(minute: int, name: str = ARM) -> dict:
    """The structure entered at a fixed `minute`, a one-minute time entry."""
    a = copy.deepcopy(STRUCTURE)
    a["name"] = name
    a["entry"] = {"kind": "time", "at": hhmm(minute), "window": 1}
    return a


def placebo_name(draw: int) -> str:
    return f"{ARM}{PLACEBO}{draw:02d}"


def draw_minutes(
    sessions: list[str], pool: list[int], draws: int, rng: random.Random
) -> dict[str, list[int]]:
    """Each session's `draws` entry minutes, drawn with replacement from the arm's entry minutes over
    the window. An arm that never entered draws nothing."""
    return {s: ([rng.choice(pool) for _ in range(draws)] if pool else []) for s in sessions}


def max_loss_dollars(trade: dict) -> float:
    """A defined-risk credit spread's buying power: the wing less the credit, whole position."""
    calls = sorted(g["strike"] for g in trade["legs"] if g["right"] == "C")
    width = (calls[-1] - calls[0]) if len(calls) == 2 else 0.0
    return round((width - trade["entry_mid"]) * 100.0 * trade["quantity"], 2)


def position_delta(trade: dict, deltas: dict[tuple[float, str], float]) -> float | None:
    """The structure's delta in shares at entry, from each leg's quoted delta; None when one is missing."""
    total = 0.0
    for g in trade["legs"]:
        d = deltas.get((float(g["strike"]), g["right"]))
        if d is None:
            return None
        total += g["side"] * d * 100.0 * trade["quantity"]
    return total


def welch(a: list[float], b: list[float]) -> dict:
    """Mean of `a` less mean of `b`, with Welch's t and its one-sided p (normal tail)."""
    if len(a) < 2 or len(b) < 2:
        return {"n": len(a), "n_control": len(b), "diff": None, "t": None, "p": None}
    ma, mb = statistics.fmean(a), statistics.fmean(b)
    se = math.sqrt(statistics.variance(a) / len(a) + statistics.variance(b) / len(b))
    t = (ma - mb) / se if se > 0 else None
    p = 0.5 * math.erfc(t / math.sqrt(2)) if t is not None else None
    return {"n": len(a), "n_control": len(b), "mean": ma, "control_mean": mb, "diff": ma - mb, "t": t, "p": p}


def judge_control(arm_rows: list[dict], placebo_rows: list[dict], rule: dict) -> dict:
    """The arm's trades against its placebo's per-session means over the whole window: the difference
    > 0 at t >= t_bar and > 0 in each half either side of `halves`. The floor counts the arm's trades."""
    halves = rule["halves"]

    def nets(rows, lo=None, hi=None):
        return [r["net"] for r in rows if (lo is None or r["date"] >= lo) and (hi is None or r["date"] < hi)]

    whole = welch(nets(arm_rows), nets(placebo_rows))
    first = welch(nets(arm_rows, hi=halves), nets(placebo_rows, hi=halves))
    second = welch(nets(arm_rows, lo=halves), nets(placebo_rows, lo=halves))
    out = {"window": whole, "halves": {"first": first, "second": second}}
    if whole["n"] < rule["min_n"]:
        out["verdict"] = NO_VERDICT
        out["why"] = f"{whole['n']} trades, under {rule['min_n']}"
        return out
    ok = (
        whole["t"] is not None
        and whole["diff"] > 0
        and whole["t"] >= rule["t_bar"]
        and all(h["diff"] is not None and h["diff"] > 0 for h in (first, second))
    )
    out["verdict"] = PASS if ok else FAIL
    return out


def combine(bars: str, control: str) -> str:
    """The arm passes only on both literals; a failure of either fails it."""
    if FAIL in (bars, control):
        return FAIL
    if bars == PASS and control == PASS:
        return PASS
    return NO_VERDICT


def explain(kit_why: str, bars: str, control: dict) -> str:
    """One line on how the arm got its combined word (`combine`): the kit's own line when the bars
    decided it, else the placebo control's."""
    if bars == FAIL or (bars == NO_VERDICT and control["verdict"] != FAIL):
        return kit_why
    lead = "the bars passed" if bars == PASS else "the bars gave no verdict"
    if control["verdict"] == FAIL:
        return f"{lead}; the arm did not beat its placebo by the declared t in both halves"
    if control["verdict"] == NO_VERDICT:
        return f"{lead}; the placebo control: {control.get('why') or 'too little to judge'}"
    return "the bars and the placebo control both passed"


def per_session_means(rows: list[dict]) -> list[dict]:
    """Placebo rows pooled per session: one row a session, its draws' mean net."""
    by: dict[str, list[float]] = {}
    for r in rows:
        by.setdefault(r["date"], []).append(r["net"])
    return [{"date": d, "net": statistics.fmean(v)} for d, v in sorted(by.items())]


def describe(rows: list[dict], key: str = "net") -> dict:
    if not rows:
        return {"n": 0}
    v = [r[key] for r in rows]
    return {
        "n": len(v),
        "mean": round(statistics.fmean(v), 2),
        "sum": round(sum(v), 2),
        "win_rate": round(sum(1 for x in v if x > 0) / len(v), 4),
    }


def reported(rows: list[dict]) -> dict:
    """Context, never judged: every year, the mid-fill net beside the verdict fill, and the part items
    97 and 130 read apart from the part they did not."""
    years: dict[str, list[dict]] = {}
    for r in rows:
        years.setdefault(r["date"][:4], []).append(r)
    read = [r for r in rows if READ_BEFORE["from"] <= r["date"] <= READ_BEFORE["through"]]
    fresh = [r for r in rows if not READ_BEFORE["from"] <= r["date"] <= READ_BEFORE["through"]]
    exits: dict[str, int] = {}
    for r in rows:
        exits[r["exit"]] = exits.get(r["exit"], 0) + 1
    return {
        "years": {y: describe(v) for y, v in sorted(years.items())},
        "window": {"verdict_fill": describe(rows), "mid_fill": describe(rows, "net_mid")},
        "read_by_items_97_and_130": describe(read),
        "not_read_before": describe(fresh),
        "exits": exits,
        "costs": {
            "fees": round(sum(r["fees"] for r in rows), 2),
            "slippage": round(sum(r["slippage"] for r in rows), 2),
        },
    }


# --------------------------------------------------------------------------- the replay


def _rate_reader():
    from cherrypick.core import treasury

    seen: dict[str, float] = {}

    def rate(session: str) -> float:
        if session not in seen:
            got = treasury.yield_before(session, "3m")
            if got is None or (date.fromisoformat(session) - got[0]).days > RATE_STALE_DAYS:
                raise SystemExit(f"no Treasury 3-month yield within {RATE_STALE_DAYS} days before {session}")
            seen[session] = got[1] / 100.0
        return seen[session]

    return rate


def out_dir() -> Path:
    from cherrypick.backtest import paths

    d = paths.results_dir() / "research" / "item153"
    d.mkdir(parents=True, exist_ok=True)
    return d


def kit_row(trade: dict, h, rate, *, with_delta: bool) -> dict | None:
    """One trade as the kit reads it. None when its entry delta cannot be read (counted)."""
    from cherrypick.backtest.study import checks as ck

    bp = max_loss_dollars(trade)
    row = {
        "date": trade["session"],
        "net": trade["net"]["verdict"],
        "net_mid": trade["net"]["mid"],
        "bp": bp,
        "days": 1,
        "rate": rate(trade["session"]),
        "minute": trade["entry_minute"],
        "exit": trade["exit_kind"],
        "fees": trade["fees"],
        "slippage": trade["slippage"]["verdict"],
    }
    if with_delta:
        quotes = h.rows(trade["session"], trade["expiry"], trade["entry_minute"])
        deltas = {(float(q["strike"]), q["right"]): q["delta"] for q in quotes if q.get("delta") is not None}
        d = position_delta(trade, deltas)
        f0 = h.spot_at(trade["session"], trade["entry_minute"])
        f1 = h.settle(trade["session"])
        if d is None or f0 is None or f1 is None:
            return None
        row["financed"] = ck.financed_delta(d, f0, f1, bp, row["rate"], 1)
    return row


def fingerprint(h, sessions: list[str]) -> dict:
    """What the run read: the store's sessions and each one's stored minutes, hashed."""
    digest = hashlib.sha256()
    for s in sessions:
        digest.update(f"{s}:{len(h.minutes(s))};".encode())
    return {"store": WINDOW["store"], "sessions": len(sessions), "minutes_sha256": digest.hexdigest()}


def official_history(store: Path, symbol: str, public: dict[str, float]):
    """`StoreHistory` on `store` whose closes are the official SPX close: the public file's where it
    holds the session, else the store's own when its source is the index's end-of-day print. A close
    from any other source is dropped, so such a session settles on its last stored spot and the
    engine marks it modeled; `unofficial(h, sessions)` counts them."""
    import sqlite3

    from cherrypick.automations import history

    h = history.StoreHistory(store, symbol)
    conn = sqlite3.connect(f"file:{Path(store).as_posix()}?mode=ro", uri=True)
    try:
        own = {
            d: float(c)
            for d, c in conn.execute(
                "SELECT trade_date, close FROM daily_closes WHERE symbol = ? AND source = ?",
                (symbol, OFFICIAL),
            )
        }
    finally:
        conn.close()
    h.closes = {**own, **{d: float(c) for d, c in public.items()}}
    return h


def unofficial(h, sessions: list[str]) -> list[str]:
    """The sessions with no official close."""
    return [d for d in sessions if d not in h.closes]


def _prior_ok(prev: str, session: str) -> bool:
    from cherrypick.core import calendar as cal

    return cal.previous_trading_day(date.fromisoformat(session)).isoformat() == prev


def signal_minutes(
    h,
    sessions: list[str],
    job: str = "breakdown_call_spread_held_item153-study",
    rep: core_progress.Reporter | None = None,
) -> dict[str, int | None]:
    """Pass 1: each session's firing minute, every trail read once, in order."""
    from cherrypick.core import signals

    keep = 40  # bars carried: the EMA's 20 and the session before, with room
    bars: list = []
    out: dict[str, int | None] = {}
    for s in core_progress.track(
        sessions,
        job=job,
        phase="signal-sessions",
        unit="days",
        key=lambda _: WINDOW["symbol"],
        current=str,
        reporter=rep,
    ):
        bars = bars[-keep:] + signals.from_trail(s, bar_ticks(h.trail(s, 960)), SIGNAL["bar_minutes"])
        out[s] = firing_minute(bars, s, _prior_ok)
    return out


def cmd_study(args) -> int:
    from cherrypick.automations import arms as arms_mod
    from cherrypick.automations import config as ens_config
    from cherrypick.core import calendar as cal
    from cherrypick.core import volindex

    from cherrypick.backtest import licensing, paths, settings

    s = settings.load(None)
    if not licensing.status(s)["active"]:
        raise SystemExit("the vendor's licence does not allow new work: item 153 reads its store")
    problems = arms_mod.validate(arm_at(600))
    if problems:
        raise SystemExit(f"{ARM}: {problems[0]}")
    store = paths.vendor_dir(s) / WINDOW["store"]
    h = official_history(store, WINDOW["symbol"], volindex.closes("SPX"))
    sessions = [
        d
        for d in h.sessions
        if WINDOW["from"] <= d <= WINDOW["through"] and cal.is_trading_day(date.fromisoformat(d))
    ]
    draws = CONTROL_RULE["draws"]
    if args.smoke:
        sessions, draws = [d for d in sessions if d >= SMOKE_FROM][:SMOKE_SESSIONS], SMOKE_DRAWS
    cfg = ens_config.load_config()
    vix = volindex.closes("VIX")
    rate = _rate_reader()

    job = (
        "breakdown_call_spread_held_item153-smoke"
        if args.smoke
        else "breakdown_call_spread_held_item153-study"
    )
    with core_progress.Reporter(job) as rep:
        doc, rows = study(h, sessions, draws, cfg=cfg, vix=vix, rate=rate, job=job, rep=rep)
        if args.smoke:
            doc = {**doc, "smoke": True, "verdict": "smoke"}
        name = "smoke.json" if args.smoke else "results.json"
        path = Path(args.out) if args.out else out_dir() / name
        rep.at("write", path.name)
        write_text_atomic(path, json.dumps(doc, indent=1, default=str))
        kit_rows.write(path.parent, trade_lines(doc, rows), smoke=args.smoke)
    print(json.dumps({"written": str(path), "verdict": doc["verdict"]}))
    return 0


def study(h, sessions: list[str], draws: int, *, cfg, vix, rate, job: str, rep: core_progress.Reporter):
    """The three passes and the document, each pass counted in `rep`: the document and the arm's kit
    rows."""
    from cherrypick.automations import driver

    # Pass 1: the signal.
    fired = signal_minutes(h, sessions, job, rep)

    # Pass 2: the arm, at each session's firing minute.
    book = driver.Book()
    for session in core_progress.track(
        sessions,
        job=job,
        phase="arm-sessions",
        unit="days",
        key=lambda _: WINDOW["symbol"],
        current=str,
        reporter=rep,
    ):
        minute = fired.get(session)
        if minute is not None:
            driver.run({ARM: arm_at(minute)}, h, [session], costs=cfg, vix_daily=vix, book=book)
    trades = [t for t in book.trades if t["arm"] == ARM]

    # Pass 3: the placebo, each session's draws from the arm's entry minutes.
    rng = random.Random(CONTROL_RULE["seed"])
    plan = draw_minutes(sessions, sorted(t["entry_minute"] for t in trades), draws, rng)
    pbook = driver.Book()
    for session in core_progress.track(
        sessions,
        job=job,
        phase="placebo-sessions",
        unit="days",
        key=lambda _: WINDOW["symbol"],
        current=str,
        reporter=rep,
    ):
        todays = {placebo_name(i + 1): arm_at(m, placebo_name(i + 1)) for i, m in enumerate(plan[session])}
        if todays:
            driver.run(todays, h, [session], costs=cfg, vix_daily=vix, book=pbook)

    rep.at("write", "the verdict")
    rows, missing_delta = [], []
    for t in trades:
        r = kit_row(t, h, rate, with_delta=True)
        if r is None:
            missing_delta.append(t["session"])
        else:
            rows.append(r)
    placebo = [kit_row(t, h, rate, with_delta=False) for t in pbook.trades]
    fired_days = [d for d, m in fired.items() if m is not None]
    doc = document(
        rows=rows,
        placebo=placebo,
        missing_delta=missing_delta,
        reasons=dict(book.why.get(ARM, {})),
        sessions=sessions,
        signal={"sessions": len(sessions), "fired": len(fired_days), "entered": len(trades)},
        inputs=fingerprint(h, sessions),
        unofficial=unofficial(h, sessions),
    )
    return doc, rows


def document(
    *,
    rows: list[dict],
    placebo: list[dict],
    missing_delta: list[str],
    reasons: dict,
    sessions: list[str],
    signal: dict,
    inputs: dict,
    unofficial: list[str],
    market=None,
) -> dict:
    """The result from the kit rows: pure but for `market` (the long run's SPY and VIX closes), read from
    this machine's stores when None. `missing_delta` names the sessions of trades whose entry delta
    could not be read, counted against the coverage floor; `unofficial` the sessions with no official
    close."""
    from cherrypick.backtest.study import run as study_run

    coverage = {ARM: {"eligible": [r["date"] for r in rows] + missing_delta, "skipped": missing_delta}}
    bars = kit_rule.evaluate(RULE, {ARM: rows}, coverage=coverage)
    control = judge_control(rows, per_session_means(placebo), CONTROL_RULE)
    verdict = {ARM: combine(bars["verdict"][ARM], control["verdict"])}
    kit_why = study_run.with_reasons(bars)["arms"][ARM]["why"]
    return {
        "licence": "derived from licensed vendor data: never commit or publish",
        "item": 153,
        "rule": RULE,
        "control_rule": CONTROL_RULE,
        "signal": SIGNAL,
        "structure": STRUCTURE,
        "window": {
            **WINDOW,
            "sessions": [sessions[0], sessions[-1]] if sessions else None,
            "splits": RULE["splits"],
        },
        "arms": {ARM: {**bars["arms"][ARM], "why": explain(kit_why, bars["verdict"][ARM], control)}},
        "bars": bars,
        "control": {ARM: control},
        "verdict": verdict,
        "reported": {
            ARM: {
                **reported(rows),
                "placebo": describe(placebo),
                "missing_delta": len(missing_delta),
                "signal": signal,
                "reasons": reasons,
                "entry_minutes": describe([{"net": r["minute"]} for r in rows]),
                "sessions_without_an_official_close": len(unofficial),
            }
        },
        "inputs": inputs,
        "long_run": study_run.long_run(bars, {ARM: rows}, RULE["splits"], market=market),
    }


def trade_lines(doc: dict, rows: list[dict]) -> list[dict]:
    """`trades.jsonl`'s lines: the arm's rows at the verdict fill under the result's `inputs`. Placebo
    draws are never written."""
    first, last = doc["window"]["sessions"] or (WINDOW["from"], WINDOW["through"])
    return kit_rows.lines(
        study="item153",
        block=doc["bars"],
        inputs=doc["inputs"],
        by_fill={"verdict": {ARM: rows}},
        verdict_fill="verdict",
        judged={"from": first, "through": last},
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    p = sub.add_parser("study")
    p.add_argument("--out", default=None)
    p.add_argument("--smoke", action="store_true", help=f"the first {SMOKE_SESSIONS} sessions, two draws")
    p.set_defaults(fn=cmd_study)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
