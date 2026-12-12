"""Item 130: Item 97's call spread, stopped when SPX takes back the prior session's low, from 2020

The declaration is research/edge-hypotheses-plan.md section 130; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

Item 97's signal and spread, with two changes declared before any run: the level is the previous
session's daily low (the broker's SPX daily bars, so a session after a day the same-day store does not
hold still has one), and the judged arm closes at the first one-minute sample at or above that low (the
engine's `touch` exit). The signal is a pure function (`firing_minute`) on 30-minute bars cut by
`core.signals.from_trail`; the spread is an automation entered at the firing minute (`arm_at`) and
replayed by `cherrypick.automations.driver`, the engine paper runs. Three passes over one window:

1. **The signal**: every session's spot trail, read once, in order; each session's firing minute.
2. **The arms**: `ARM` (stopped) and `HOLD` (item 97's hold to settlement, reported only) at that minute.
3. **The placebo**: every session gets `CONTROL_RULE["draws"]` copies of the stopped spread, each at an
   entry minute and stop distance drawn together from the arm's own entries (seed 130).

Two literals decide it, and a pass needs both: `RULE` (the kit's three bars on the arm's trades, no
split) and `CONTROL_RULE` (the arm's net against its placebo's per-session mean).

A minute-store study on the kit (`common.step` over `minutesource.source(MINUTE)`): the kit reads the
window's full sessions, opens the store read-only behind the licence, fingerprints what `trades` says
it read (`inputs.saw`), and writes the result and its rows, the mid fill beside the verdict's. The
hold arm, the placebo and the counts reach `result_doc` as `Fills.extra`.

- `study`: writes `{results}/results.json` and `trades.jsonl` beside it.
- `study --smoke`: the window's first `MINUTE["smoke_sessions"]` sessions with `SMOKE_DRAWS` placebo draws,
  to `smoke.json`, never a verdict.
"""

from __future__ import annotations

import copy
import math
import random
import statistics
import sys
from collections.abc import Sequence
from datetime import date

from cherrypick.core import progress

from cherrypick.backtest.study import cli, common, minutesource
from cherrypick.backtest.study import reported as kit_reported

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The kit's three bars on the stopped arm's trades, one read over the whole run (no design part).
RULE = {
    "t_bar": 2.0,
    "min_n": 150,
    "tail": {"per_year": "sample", "resamples": 10000, "seed": 130},
    "delta": True,
    "splits": [],
}

#: Against chance, fixed by the declaration before any run.
CONTROL_RULE = {"draws": 20, "seed": 130, "t_bar": 2.0, "halves": "2023-07-01", "min_n": 150}

#: The window: the full set's SPX same-day store at one minute, from the vendor's first session; a
#: session the store holds no same-day expiry for has no trade. The smoke reads the first 30 sessions:
#: the signal's EMA needs two stored sessions of bars, and before 2022-05-16 only about three sessions
#: in five are stored, so the first ten held no firing.
MINUTE = {"store": "SPX-60s-full.db", "from": "2020-01-02", "through": "2026-12-08", "smoke_sessions": 30}
SYMBOL = "SPX"

#: The signal as item 97 states it; the level is the previous session's daily low.
SIGNAL = {
    "bar_minutes": 30,
    "break_pct": 0.03,  # the close below the previous session's low by this much more, in percent
    "roc_n": 3,  # the close's rate of change over this many bars, below zero
    "ema_n": 20,  # the close below this many bars' EMA
    "latest": "15:00",  # no entry on a bar that ends after this
}

#: The core costs config passed to the replay: empty, so core's fee schedule and slippage model decide
#: and the home config cannot move a verdict.
COSTS: dict = {}

RATE_STALE_DAYS = 10
SMOKE_DRAWS = 2

ARM = "breakdown-call-spread-stop"
HOLD = "breakdown-call-spread-hold"
PLACEBO = "~p"

#: Item 97's structure; `arm_at` gives it its entry minute and, for the stopped arm, its stop.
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
#: the stores already hold the window. The smoke runs first, so a crash or no trades shows in minutes.
CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)

PASS, FAIL, NO_VERDICT = "pass", "fail", "no verdict"


# --------------------------------------------------------------------------- pure pieces


def hhmm(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def minute_of(text: str) -> int:
    h, mm = text.split(":")
    return int(h) * 60 + int(mm)


def bar_ticks(trail: Sequence[tuple[int, float]]) -> list[tuple[int, float]]:
    """A 60 s store's samples as ticks for `core.signals.from_trail` (item 97's): the sample at minute m
    closes the one-minute bar ending at m, so it is placed in that bar (m - 1)."""
    return [(m - 1, p) for m, p in trail]


def prior_low(lows: dict[str, float], session: str) -> float | None:
    """The previous trading day's daily low, or None when the daily bars do not hold it."""
    from cherrypick.core import calendar as cal

    return lows.get(cal.previous_trading_day(date.fromisoformat(session)).isoformat())


def firing_minute(bars: Sequence, session: str, low: float | None, signal: dict = SIGNAL) -> int | None:
    """The minute `session`'s signal fires (its bar's end), or None: item 97's rule on `low`, the
    previous session's daily low.

    `bars` are 30-minute bars, oldest first, over the stored sessions ending with `session`'s. A bar's
    close below `low` by `break_pct` percent more, crossing there (armed at the session's start,
    re-armed only once a close is back above the level), while the close's rate of change over `roc_n`
    bars is below zero and the close is below the `ema_n`-bar EMA (both across the stored bars). A cross
    the two conditions stop is spent. The first firing on a bar ending by `latest` counts."""
    from cherrypick.core import indicators as ind

    if low is None:
        return None
    idx = [i for i, b in enumerate(bars) if b.session == session]
    level = low * (1.0 - signal["break_pct"] / 100.0)
    closes = [b.close for b in bars]
    ema = ind.ema(closes, signal["ema_n"])
    latest = minute_of(signal["latest"])
    n = signal["roc_n"]
    armed = True
    for i in idx:
        if bars[i].end > latest:
            break
        if bars[i].close >= level:
            armed = True
            continue
        if not armed:
            continue
        armed = False
        roc = (closes[i] / closes[i - n] - 1.0) if i >= n else None
        if roc is not None and roc < 0 and ema[i] is not None and closes[i] < ema[i]:
            return bars[i].end
    return None


def stop_points(low: float, entry_spot: float) -> float:
    """The stop as the engine's `touch`: points from the entry spot up to the previous session's low."""
    return round(low - entry_spot, 2)


def arm_at(minute: int, name: str, points: float | None = None) -> dict:
    """The structure entered at a fixed `minute` (a one-minute time entry), closed at the first sample
    `points` or more above its entry spot when `points` is given, else held to settlement."""
    a = copy.deepcopy(STRUCTURE)
    a["name"] = name
    a["entry"] = {"kind": "time", "at": hhmm(minute), "window": 1}
    a["exit"] = {"touch": {"points": points}} if points is not None else {}
    return a


def placebo_name(draw: int) -> str:
    return f"{ARM}{PLACEBO}{draw:02d}"


def draw_entries(
    sessions: list[str], pool: list[tuple[int, float]], draws: int, rng: random.Random
) -> dict[str, list[tuple[int, float]]]:
    """Each session's `draws` (entry minute, stop points) pairs, drawn together with replacement from
    the arm's own entries. No entries draws nothing."""
    return {s: [rng.choice(pool) for _ in range(draws)] if pool else [] for s in sessions}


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
    """The arm's trades against its placebo's per-session means over the one part: the difference above
    zero at t >= t_bar, and above zero in each half."""
    halves = rule["halves"]

    def nets(rows, lo=None, hi=None):
        return [r["net"] for r in rows if (lo is None or r["date"] >= lo) and (hi is None or r["date"] < hi)]

    whole = welch(nets(arm_rows), nets(placebo_rows))
    first = welch(nets(arm_rows, hi=halves), nets(placebo_rows, hi=halves))
    second = welch(nets(arm_rows, lo=halves), nets(placebo_rows, lo=halves))
    out = {"whole": whole, "halves": {"first": first, "second": second}}
    if whole["n"] < rule["min_n"]:
        return {**out, "verdict": NO_VERDICT, "why": f"{whole['n']} trades, under {rule['min_n']}"}
    ok = (
        whole["t"] is not None
        and whole["diff"] > 0
        and whole["t"] >= rule["t_bar"]
        and all(h["diff"] is not None and h["diff"] > 0 for h in (first, second))
    )
    return {**out, "verdict": PASS if ok else FAIL}


def combine(bars: str, control: str) -> str:
    """The arm passes only on both literals; a failure of either fails it."""
    if FAIL in (bars, control):
        return FAIL
    if bars == PASS and control == PASS:
        return PASS
    return NO_VERDICT


def explain(kit_why: str, bars: str, control: dict) -> str:
    """One line on how the arm got its combined word: the kit's own line when the bars decided it, else
    the placebo control's."""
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


def paired(a: list[dict], b: list[dict]) -> dict:
    """`a` less `b` on the sessions both traded: the mean difference and its t (sessions independent)."""
    nb = {r["date"]: r["net"] for r in b}
    d = [r["net"] - nb[r["date"]] for r in a if r["date"] in nb]
    if len(d) < 2:
        return {"n": len(d), "mean": None, "t": None}
    sd = statistics.stdev(d)
    return {
        "n": len(d),
        "mean": round(statistics.fmean(d), 2),
        "t": None if sd == 0 else statistics.fmean(d) / (sd / math.sqrt(len(d))),
    }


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


def report(rows: list[dict]) -> dict:
    """Beside the verdict, for the rows its verdict read: every year, exits by kind, costs."""
    years: dict[str, list[dict]] = {}
    exits: dict[str, int] = {}
    for r in rows:
        years.setdefault(r["date"][:4], []).append(r)
        exits[r["exit"]] = exits.get(r["exit"], 0) + 1
    return {
        "years": {y: describe(v) for y, v in sorted(years.items())},
        "exits": exits,
        "costs": {
            "fees": round(sum(r["fees"] for r in rows), 2),
            "slippage": round(sum(r["slippage"] for r in rows), 2),
        },
    }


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


def document(arms: dict[str, list[dict]], run: dict) -> dict:
    """The result from the kit rows: the kit's block on the stopped arm (`common.result_doc`), its word
    combined with the placebo control's, and what is reported beside it, every figure read only from the
    parts the bars read (`reported.only_read`). `run` is what `trades` kept beside the arm (`Fills.extra`):
    the hold arm's rows, the placebo's, the mid fill's, the window's sessions and the whole-run counts."""
    (arm,) = arms
    rows = arms[arm]
    doc = common.result_doc(130, RULE, arms, report)
    bars_word = doc["verdict"][arm]
    control = judge_control(rows, per_session_means(run.get("placebo", [])), CONTROL_RULE)
    word = combine(bars_word, control["verdict"])
    doc["arms"][arm] = {**doc["arms"][arm], "verdict": word,
                        "why": explain(doc["arms"][arm]["why"], bars_word, control)}  # fmt: skip
    doc["verdict"] = {arm: word}
    from cherrypick.core import robustness

    parts = kit_reported.read_parts(doc)[arm]

    def cut(xs: list[dict]) -> list[dict]:
        return kit_reported.only_read(xs, parts, RULE["splits"])

    sessions = run.get("sessions") or []
    doc.update(
        {
            "bars_verdict": {arm: bars_word},
            "control_rule": CONTROL_RULE,
            "control": {arm: control if cut(rows) else {"verdict": control["verdict"]}},
            "signal": SIGNAL,
            "structure": STRUCTURE,
            "stop": "the first one-minute sample at or above the previous session's daily low",
            "window": {**MINUTE, "sessions": [sessions[0], sessions[-1]] if sessions else None},
        }
    )
    hold = cut(run.get("hold", []))
    read = cut(rows)
    doc["reported"][arm] = {
        **doc["reported"][arm],
        "mid": describe(cut(run.get("mid", []))),
        "hold": {**describe(hold), **report(hold)},
        "stop_less_hold": paired(cut(rows), hold),
        "placebo": describe(cut(run.get("placebo", []))),
        "planned_mde": robustness.planned_mde([r["net"] - r["financed"] for r in read], len(read))
        if read
        else None,
        "counts": run.get("counts", {}),
    }
    return doc


# --------------------------------------------------------------------------- the replay


def kit_row(trade: dict, h, rate, fill: str = "verdict") -> dict | None:
    """One trade as the kit reads it, at `fill`. None when its entry delta or exit spot cannot be read
    (counted). The delta is financed from the entry spot to the exit's: the stop minute's, or the
    settlement price."""
    from cherrypick.backtest.study import checks as ck

    bp = max_loss_dollars(trade)
    row = {
        "date": trade["session"],
        "net": trade["net"][fill],
        "bp": bp,
        "days": 1,
        "rate": rate(trade["session"]),
        "minute": trade["entry_minute"],
        "exit": trade["exit_kind"],
        "fees": trade["fees"],
        "slippage": trade["slippage"][fill],
    }
    quotes = h.rows(trade["session"], trade["expiry"], trade["entry_minute"])
    deltas = {(float(q["strike"]), q["right"]): q["delta"] for q in quotes if q.get("delta") is not None}
    d = position_delta(trade, deltas)
    f0 = h.spot_at(trade["session"], trade["entry_minute"])
    out = trade.get("exit_minute")
    f1 = h.spot_at(trade["session"], out) if out is not None else h.settle(trade["session"])
    if d is None or f0 is None or f1 is None:
        return None
    row["financed"] = ck.financed_delta(d, f0, f1, bp, row["rate"], 1)
    return row


def history():
    """The store as paper's engine reads it (`automations.history.StoreHistory`)."""
    from cherrypick.automations import history as hist

    from cherrypick.backtest import paths, settings

    return hist.StoreHistory(paths.vendor_dir(settings.load()) / MINUTE["store"], SYMBOL)


def daily_lows() -> dict[str, float]:
    """SPX's daily lows from the broker's daily bars, the file `scripts/fetch_index_bars.py` writes."""
    import sqlite3

    from cherrypick.technicals import paths as tpaths

    conn = sqlite3.connect(f"file:{tpaths.index_bars().as_posix()}?mode=ro", uri=True)
    try:
        rows = conn.execute("SELECT date, low FROM index_bars WHERE symbol = 'SPX' AND low > 0").fetchall()
    finally:
        conn.close()
    return {d: float(lo) for d, lo in rows}


def replay(todays: dict[str, dict], h, session: str, book) -> None:
    """One session of `todays` arms through paper's engine, at core's costs (`COSTS`)."""
    from cherrypick.automations import driver
    from cherrypick.core import volindex

    driver.run(todays, h, [session], costs=COSTS, vix_daily=volindex.closes("VIX"), book=book)


def trades(inputs: minutesource.MinuteInputs, conn, rep: progress.Reporter) -> common.Fills:
    """The three passes over `inputs.sessions`, each counted in `rep`: the stopped arm's trades at the
    verdict fill and at mid, with the hold arm, the placebo and the counts as `extra` for `result_doc`.
    What each session read (its minutes and the low it used) goes to `inputs.saw`. A smoke draws
    `SMOKE_DRAWS` placebo copies a session."""
    from cherrypick.automations import arms as arms_mod
    from cherrypick.automations import driver
    from cherrypick.core import signals

    if problems := arms_mod.validate(arm_at(600, ARM, 10.0)):
        raise SystemExit(f"{ARM}: {problems[0]}")
    h, lows, rate = history(), daily_lows(), common.rate_reader(RATE_STALE_DAYS)
    sessions = inputs.sessions

    rep.split("signal", [SYMBOL] * len(sessions), unit="days")
    bars: list = []
    fired: dict[str, int | None] = {}
    for s in sessions:
        minutes = h.minutes(s)
        low = prior_low(lows, s)
        inputs.saw(f"{s}:{len(minutes)}:{low};")
        if minutes:
            bars = bars[-40:] + signals.from_trail(s, bar_ticks(h.trail(s, 960)), SIGNAL["bar_minutes"])
            fired[s] = firing_minute(bars, s, low)
        rep.advance("signal", key=SYMBOL, current=s)

    rep.split("arms", [SYMBOL] * len(sessions), unit="days")
    book, entered = driver.Book(), 0
    for s in sessions:
        minute = fired.get(s)
        spot = h.spot_at(s, minute) if minute is not None else None
        if minute is not None and spot is not None:
            points = stop_points(prior_low(lows, s), spot)
            replay({ARM: arm_at(minute, ARM, points), HOLD: arm_at(minute, HOLD)}, h, s, book)
            entered += 1
        rep.advance("arms", key=SYMBOL, current=s)
    stopped = [t for t in book.trades if t["arm"] == ARM]

    rng = random.Random(CONTROL_RULE["seed"])
    pool = sorted(
        (
            t["entry_minute"],
            stop_points(prior_low(lows, t["session"]), h.spot_at(t["session"], t["entry_minute"])),
        )
        for t in stopped
    )
    plan = draw_entries(sessions, pool, SMOKE_DRAWS if inputs.smoke else CONTROL_RULE["draws"], rng)
    rep.split("placebo", [SYMBOL] * len(sessions), unit="days")
    pbook = driver.Book()
    for s in sessions:
        todays = {placebo_name(i + 1): arm_at(m, placebo_name(i + 1), p) for i, (m, p) in enumerate(plan[s])}
        if todays and h.minutes(s):
            replay(todays, h, s, pbook)
        rep.advance("placebo", key=SYMBOL, current=s)

    rep.at("write", "the kit rows")
    rows, mid, hold, missing = [], [], [], 0
    for t in stopped:
        r = kit_row(t, h, rate)
        if r is None:
            missing += 1
        else:
            rows.append(r)
            mid.append(kit_row(t, h, rate, "mid"))
    hold = [r for t in book.trades if t["arm"] == HOLD and (r := kit_row(t, h, rate)) is not None]
    extra = {
        "hold": hold,
        "mid": mid,
        "placebo": [{"date": t["session"], "net": t["net"]["verdict"]} for t in pbook.trades],
        "sessions": sessions,
        "counts": {
            "sessions": len(sessions),
            "stored": sum(1 for s in sessions if s in fired),
            "no_prior_low": sum(1 for s in sessions if prior_low(lows, s) is None),
            "fired": sum(1 for m in fired.values() if m is not None),
            "entered": entered,
            "traded": len(stopped),
            "missing_delta": missing,
            "reasons": dict(book.why.get(ARM, {})),
        },
    }
    return common.Fills(model={ARM: rows}, mid={ARM: mid}, extra=extra)


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The result: the kit's block on the stopped arm, combined with the placebo control, and what is
    reported beside it (`document`), from what `trades` kept beside the arm."""
    return document(arms, extra or {})


def main(argv: list[str] | None = None) -> int:
    """`study` (`--smoke`, `--out`), run by the kit (`common.step`): the store opened read-only, the
    progress file, the rows beside the result (`trades.jsonl`) and the result, a smoke marked."""
    args = cli.parse(argv, plan=False, description=__doc__.split("\n\n")[0])
    return common.step(args, 130, minutesource.source(MINUTE), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
