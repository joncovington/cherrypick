"""Item 111: MEIC's live rule with its OTM floors put back: less drawdown for what it earns?

The declaration is research/edge-hypotheses-plan.md section 111; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

    python packages/backtest/scripts/meic_otm_floor_item111.py study --smoke
    python packages/backtest/scripts/meic_otm_floor_item111.py study --window design [--capital N]
    python packages/backtest/scripts/meic_otm_floor_item111.py study --window holdout [--capital N]
    python packages/backtest/scripts/meic_otm_floor_item111.py study --window W --from-run RUN_ID

Runs the backtest's own MEIC replay (`cherrypick.backtest.runner`, MEIC's own engine over the 60 s
vendor store), one run per window. The holdout run replays `floor` only if its design passed
(`study.holdout_arms.passed`), with `n1` beside it as the paired base, and spends nothing otherwise.
`--from-run` reads a stored run of that window again and replays nothing, so a holdout spent by a run
whose reading failed is never lost.

**The arms, as declared.** `n1` is live's rule as item 73 built it: the registry's `pm-200` entering
14:00-14:30, one condor a session (`daily_ic_trade_target` 1, staggered at least ten minutes), its
stop resting at the broker's model. `floor` is `n1` with live's old OTM floors back: the short call at
least 0.35% above spot and the short put at least 0.30% below, at the tick it would enter. A tick that
fails waits for the next. Nothing else differs. `floor-half` and `floor-1.5x` (the neighbors) scale
both floors by a half and by one and a half, replayed in the design window only, reported and never
judged.

**The verdict** is `EFFICIENCY`, on `floor` against `n1`. One observation is one session; a session
with no entry counts at zero, net and buying power alike. The checks are listed in `judge`. A window
under `EFFICIENCY["min_sessions"]`, missing more than `max_missing_share` of its trading days (refused by
the replay or absent from the store), or with an unreadable ledger, is no verdict. Live's quarterly
call floor (`quarterly_expiry_min_call_otm_pct`, from the base config) applies to both arms on a
quarterly expiry, so there the call floor is the same for `n1` and `floor`. The kit's three bars
(`RULE`) on each arm are reported beside it, never judged: item 84
already failed `n1` on them. The result names the judged rule `efficiency_rule` and the reported one
`kit_bars_reported`, so no tool reads the kit's block as this study's verdict.

`--capital` (local only, never in the repo) adds a sizing read per arm: the most whole condors whose
99th-percentile 100-session drawdown stays within `SIZING_DD_SHARE` of it. Reported, never judged.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import sqlite3
import statistics
import sys
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core import calendar as core_calendar
from cherrypick.core import db as core_db
from cherrypick.core import home, killcriteria, robustness, treasury
from cherrypick.core import progress as core_progress
from cherrypick.core import stats as core_stats
from cherrypick.core.procs import default_workers

from cherrypick.backtest import paths, results, runner
from cherrypick.backtest import settings as _settings
from cherrypick.backtest.study import holdout_arms
from cherrypick.backtest.study import rule as kit_rule

ITEM = 111

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The kit's three bars, reported for each arm and never judged: one session's net over the buying
#: power its condor held, less the bill for a day (a 0DTE condor holds it one session). Delta does
#: not apply: a condor enters near delta-neutral, so financing its delta is the bill the capital bar
#: already charges. Each window is its own run, so the rule has no split.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 111},
    "delta": False,
    "splits": [],
}

#: The judged rule, fixed by the declaration before any run.
EFFICIENCY = {
    "min_sessions": 100,
    "max_missing_share": 0.05,  # more trading days without a result (refused or absent) = no verdict
    "horizon": 100,  # sessions in the drawdown bootstrap's path
    "resamples": 10_000,  # the drawdown bootstrap
    "seed": 111,
    "paired_draws": 2_000,  # the paired bootstrap of the efficiency gap
    "paired_share": 0.95,  # the share of paired draws the floor must win
    "pass_stress": 1.5,  # the floor's own net must stay positive at this multiple of its fees
}

#: Two calm weeks inside the design window where 16-delta shorts sit close to spot: the smoke must show
#: the floor refusing ticks and moving entries there, or the long run is not worth starting.
SMOKE_SPAN = ("2024-06-03", "2024-06-14")

#: The research-queue chain: the smoke, then the design window. The holdout is queued by hand after a
#: design pass.
CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {
        "step": "study-design",
        "kind": "script",
        "args": ["study", "--window", "design"],
        "output": "{results}/study-design.json",
    },
)

BASE_ARM = "pm-200"
BASE = "n1"
FLOOR = "floor"
WINDOW = ("14:00", "14:30")
SPACING_MINUTES = 10
#: Live's stop rests at the broker (`live.resting_stop`, limit a tenth above the trigger).
RESTING = {"stop_resting": True, "stop_resting_limit_frac": 0.1}
#: Live's floors until 2026-10-15, the two keys `floor` changes and nothing else.
FLOORS = {"min_call_otm_pct": 0.0035, "min_put_otm_pct": 0.003}
#: pm-200's own floors: off in all but name. `n1` must hold them, or it is not live's rule.
BASE_FLOORS = {"min_call_otm_pct": 0.0001, "min_put_otm_pct": 0.0001}
NEIGHBORS = {"floor-half": 0.5, "floor-1.5x": 1.5}
#: Every arm the design replays, in the order results list them.
ARMS = (BASE, FLOOR, *NEIGHBORS)
#: MEIC's `entry_attempts.block_detail` words for a floor refusal, held to `paper.py` by a test.
FLOOR_REASONS = ("call_otm_below_floor", "put_otm_below_floor")
SYMBOL = "SPX"
CADENCE = 60
DAYS_HELD = 1
RATE_STALE_DAYS = 10
SIZING_DD_SHARE = 0.30


def out_dir() -> Path:
    d = paths.results_dir() / "research" / f"item{ITEM}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def result_path(step: str) -> Path:
    """Where a step writes: `smoke.json` for the smoke, `study-<window>.json` for a window."""
    return out_dir() / ("smoke.json" if step == "smoke" else f"study-{step}.json")


# --------------------------------------------------------------------------- the arms


def study_registry(registry: dict) -> dict:
    """The machine's MEIC arm registry with `n1`, `floor` and the two neighbors added."""
    profiles = dict(registry.get("profiles") or {})
    if not isinstance(profiles.get(BASE_ARM), dict):
        raise SystemExit(f"the MEIC registry has no {BASE_ARM!r} arm to build on")
    live = {k: v for k, v in profiles[BASE_ARM].items() if not k.startswith("_")}
    if float(live.get("stop_trigger_ratio", 0)) != 2.0 or not live.get("per_side_stop_management"):
        raise SystemExit(f"{BASE_ARM!r} no longer stops at 2.0x: the arms are declared on it")
    for k, v in BASE_FLOORS.items():
        if float(live.get(k, -1)) != v:
            raise SystemExit(f"{BASE_ARM!r} {k} is {live.get(k)!r}, not {v}: n1 would not be live's rule")
    live.update(
        enabled=True,
        paper_entry_window_start=WINDOW[0],
        entry_window_end=WINDOW[1],
        stagger_entries=True,
        min_minutes_between_entries=SPACING_MINUTES,
        daily_ic_trade_target=1,
        **RESTING,
    )
    profiles[BASE] = live
    profiles[FLOOR] = {**live, **FLOORS}
    for name, scale in NEIGHBORS.items():
        profiles[name] = {**live, **{k: round(v * scale, 6) for k, v in FLOORS.items()}}
    return {**registry, "profiles": profiles}


def read_design(window: tuple[str, str], path: Path | None = None) -> dict | None:
    """The design result, if it is the declared design window's; None when absent or unreadable."""
    f = path or result_path("design")
    try:
        doc = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("smoke") or list(doc.get("span") or []) != list(window):
        return None
    return doc


# --------------------------------------------------------------------------- reading the run


def session_rows(run_id: str) -> dict[str, dict[str, dict]]:
    """{arm: {session: {net, fees, trades}}} from the run's session results."""
    conn = results.connect()
    try:
        out: dict[str, dict[str, dict]] = {}
        for arm, day, net, fees, trades in conn.execute(
            "SELECT arm, session, net, fees, trades FROM session_results WHERE run_id = ?", (run_id,)
        ):
            out.setdefault(arm, {})[day] = {"net": net or 0.0, "fees": fees or 0.0, "trades": trades or 0}
        return out
    finally:
        conn.close()


def ledger(ledger_dir: Path) -> dict:
    """What the run's finished session ledgers hold: every condor (`rows`), per arm the count of each
    floor refusal (`refusals`), the ledgers without the runner's `.ok.json` marker (`unfinished`: a
    refused session's partial ledger, never read) and the marked ones that could not be read
    (`unreadable`: their sessions keep a net in the session results but lose their buying power, so
    `judge` makes any of them no verdict). A file is read whole or not at all."""
    out: dict = {"rows": [], "refusals": {}, "unfinished": [], "unreadable": []}
    for db in sorted(ledger_dir.glob("*.db")):
        if not db.with_suffix(".ok.json").exists():
            out["unfinished"].append(db.name)
            continue
        conn = sqlite3.connect(db)
        conn.row_factory = sqlite3.Row
        try:
            arm_col = core_db.arm_column(conn, "ic_trades")
            att_col = core_db.arm_column(conn, "entry_attempts")
            rows = [
                dict(r)
                for r in conn.execute(
                    f"SELECT {arm_col} AS arm, trade_date, entry_time, put_strike, call_strike, wing_width,"
                    " net_credit, quantity, put_stop_cost, call_stop_cost FROM ic_trades"
                )
            ]
            q = ",".join("?" * len(FLOOR_REASONS))
            counts = conn.execute(
                f"SELECT {att_col}, block_detail, COUNT(*) FROM entry_attempts WHERE block_detail IN ({q})"
                f" GROUP BY {att_col}, block_detail",
                FLOOR_REASONS,
            ).fetchall()
        except sqlite3.Error:
            out["unreadable"].append(db.name)
            continue
        finally:
            conn.close()
        out["rows"] += rows
        for arm, reason, n in counts:
            by = out["refusals"].setdefault(arm, {})
            by[reason] = by.get(reason, 0) + n
    return out


def condor_bp(r: dict) -> float:
    return (
        (float(r.get("wing_width") or 0) - float(r.get("net_credit") or 0))
        * 100
        * int(r.get("quantity") or 1)
    )


def by_arm_day(rows: list[dict]) -> dict[str, dict[str, list[dict]]]:
    out: dict[str, dict[str, list[dict]]] = {}
    for r in rows:
        out.setdefault(r["arm"], {}).setdefault(r["trade_date"], []).append(r)
    for days in out.values():
        for v in days.values():
            v.sort(key=lambda r: r.get("entry_time") or "")
    return out


def series(sessions: dict[str, dict], condors: dict[str, list[dict]], days: list[str]) -> list[dict]:
    """One arm's sessions in order, every session of the run: net, fees and buying power held, each
    zero where the arm entered nothing."""
    out = []
    for d in days:
        s = sessions.get(d) or {}
        out.append({
            "date": d,
            "net": float(s.get("net") or 0.0),
            "fees": float(s.get("fees") or 0.0),
            "bp": round(sum(condor_bp(r) for r in condors.get(d, [])), 2),
            "trades": int(s.get("trades") or 0),
        })  # fmt: skip
    return out


# --------------------------------------------------------------------------- the measures


def _mean(xs: list[float]) -> float | None:
    return round(statistics.fmean(xs), 4) if xs else None


def t_stat(xs: list[float]) -> float | None:
    if len(xs) < 2:
        return None
    sd = statistics.stdev(xs)
    return statistics.fmean(xs) / (sd / math.sqrt(len(xs))) if sd > 0 else None


def midpoint(start: str, end: str) -> str:
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    return date.fromordinal((a.toordinal() + b.toordinal()) // 2).isoformat()


def ratio(mean: float, dd: float | None) -> float | None:
    """Mean over drawdown. A drawdown of zero with a positive mean is infinitely efficient, as
    `path_efficiency` reads it; with a mean at or below zero there is no ratio."""
    if dd:
        return mean / dd
    if dd is None:
        return None
    return math.inf if mean > 0 else None


def efficiency(nets: list[float], rule: dict) -> dict:
    """Mean session net over the 99th-percentile drawdown of a `horizon`-session path, from the
    stationary bootstrap of whole sessions (`killcriteria.derive`, mean block five sessions). The values
    are kept unrounded: `judge` compares them, and a rounding could turn a hair below into a tie."""
    dr = killcriteria.derive(
        list(nets), sessions=len(nets) or None, horizon=rule["horizon"], resamples=rule["resamples"],
        seed=rule["seed"],
    )  # fmt: skip
    if dr.get("insufficient"):
        return {"insufficient": True, "n": len(nets)}
    p99 = dr.get("drawdown_block")
    mean = statistics.fmean(nets)
    return {"n": len(nets), "mean_net": mean, "drawdown_p99": p99, "mean_over_dd": ratio(mean, p99)}


def better(a: tuple[float | None, float | None], b: tuple[float | None, float | None], *, tie: bool) -> bool:
    """Whether efficiency `a` beats `b`, each (mean, mean over drawdown). Mean over drawdown only
    orders paths that earn: with a mean at or below zero a deeper drawdown would read less negative,
    so a path that does not earn never wins, and one that earns beats one that does not. `tie` says
    whether equal ratios count as a win."""
    (ma, ra), (mb, rb) = a, b
    if ma is None or ma <= 0 or ra is None:
        return False
    if mb is None or mb <= 0:
        return True
    if rb is None:
        return False
    return ra >= rb if tie else ra > rb


def path_efficiency(nets: list[float]) -> tuple[float, float | None] | None:
    """(mean, mean over the worst peak-to-trough fall of the path, the peak starting at zero), the
    ratio read by `ratio`. None for an empty path."""
    if not nets:
        return None
    dd, _ = killcriteria.drawdown_and_streak(nets)
    mean = statistics.fmean(nets)
    return mean, ratio(mean, dd)


def paired_share(a: list[float], b: list[float], rule: dict) -> dict:
    """The share of paired bootstrap draws in which `a`'s path efficiency beats `b`'s strictly
    (`better`). Each draw is one path of the run's length, the same session indices for both arms (a
    stationary bootstrap, mean block five sessions, as the drawdown bootstrap's), so a calm or a bad
    stretch lands in both."""
    n = len(a)
    if n != len(b):
        raise ValueError("the two arms must cover the same sessions")
    if n == 0:
        return {"draws": rule["paired_draws"], "share": None}
    rng = random.Random(rule["seed"])
    wins = 0
    for _ in range(rule["paired_draws"]):
        idx = core_stats.stationary_indices(n, killcriteria.BLOCK_SESSIONS, rng, length=n)
        wins += better(path_efficiency([a[i] for i in idx]), path_efficiency([b[i] for i in idx]), tie=False)
    return {"draws": rule["paired_draws"], "share": round(wins / rule["paired_draws"], 4)}


def net_over_bp(rows: list[dict]) -> float | None:
    """Summed net over summed buying power, unrounded (`judge` compares it)."""
    held = sum(r["bp"] for r in rows)
    return sum(r["net"] for r in rows) / held if held > 0 else None


def own(rows: list[dict], start: str, end: str, rule: dict) -> dict:
    nets = [r["net"] for r in rows]
    mid = midpoint(start, end)
    t = t_stat(nets)
    return {
        "n": len(nets),
        "sessions_entered": sum(1 for r in rows if r["trades"]),
        "mean_net": _mean(nets),
        "t": None if t is None else round(t, 3),
        "halves": {
            "first": _mean([r["net"] for r in rows if r["date"] < mid]),
            "second": _mean([r["net"] for r in rows if r["date"] >= mid]),
        },
        "cost_stress": robustness.cost_stress(
            nets, [r["fees"] for r in rows], pass_stress=rule["pass_stress"]
        ),
        "net_over_bp": net_over_bp(rows),
        "efficiency": efficiency(nets, rule),
    }


def halves_efficiency(rows: list[dict], start: str, end: str, rule: dict) -> dict:
    mid = midpoint(start, end)
    return {
        "first": efficiency([r["net"] for r in rows if r["date"] < mid], rule),
        "second": efficiency([r["net"] for r in rows if r["date"] >= mid], rule),
    }


def _point(block: dict) -> tuple[float | None, float | None]:
    """(mean, mean over drawdown) of an `efficiency` block; (None, None) where it is insufficient."""
    if block.get("insufficient"):
        return None, None
    return block.get("mean_net"), block.get("mean_over_dd")


def coverage(span: tuple[str, str], judged: list[str], unreadable: list[str]) -> dict:
    """How much of the window the run judged: its trading days (`core.calendar`, early closes
    included), the sessions with results, the share missing (refused by the replay or absent from the
    store alike) and the marked ledgers that could not be read."""
    d, end, days = date.fromisoformat(span[0]), date.fromisoformat(span[1]), 0
    while d <= end:
        days += core_calendar.is_trading_day(d)
        d += timedelta(days=1)
    have = len(set(judged))
    return {
        "trading_days": days,
        "judged": have,
        "missing_share": round(max(0, days - have) / days, 4) if days else 1.0,
        "unreadable": list(unreadable),
    }


def judge(floor: dict, base: dict, rule: dict, *, halves: bool, cover: dict | None = None) -> dict:
    """`floor` against `n1` on one window, all must hold:
    - its mean session net over its 99th-percentile drawdown at least `n1`'s;
    - its 99th-percentile drawdown below `n1`'s;
    - the paired bootstrap: its path efficiency beats `n1`'s in at least `paired_share` of the draws;
    - with `halves` (the design; the holdout is not split), the first check in each time-half;
    - its summed net over its summed buying power at least `n1`'s;
    - its own mean session net above zero, and still above zero at `pass_stress` times its fees.
    A window under `min_sessions`, missing more than `max_missing_share` of its trading days, or with any
    unreadable ledger (`cover`, from `coverage`) is no verdict.

    Two drawdowns are read, on purpose. The efficiency and drawdown checks use the 99th percentile of
    `horizon`-session paths (`efficiency`), the figure a live kill reads. The paired check needs one
    path per draw, so it reads each drawn path's own worst fall (`path_efficiency`)."""
    n = floor["own"]["n"]
    if n < rule["min_sessions"]:
        return {"verdict": "no verdict", "why": f"{n} sessions < {rule['min_sessions']}"}
    if cover is not None:
        if cover["missing_share"] > rule["max_missing_share"]:
            return {
                "verdict": "no verdict",
                "why": f"{cover['missing_share']:.1%} of the window's days not judged",
            }
        if cover["unreadable"]:
            return {"verdict": "no verdict", "why": f"unreadable ledgers: {', '.join(cover['unreadable'])}"}
    fe, be = floor["own"]["efficiency"], base["own"]["efficiency"]
    f_dd, b_dd = fe.get("drawdown_p99"), be.get("drawdown_p99")  # absent where insufficient
    f_bp, b_bp = floor["own"]["net_over_bp"], base["own"]["net_over_bp"]
    checks = {
        "efficiency_at_least_n1": better(_point(fe), _point(be), tie=True),
        "drawdown_below_n1": f_dd is not None and b_dd is not None and f_dd < b_dd,
        "paired_share_at_bar": (floor["paired"]["share"] or 0) >= rule["paired_share"],
        "net_over_bp_at_least_n1": f_bp is not None and b_bp is not None and f_bp >= b_bp,
        "own_mean_positive": (floor["own"]["mean_net"] or 0) > 0,
        "own_survives_fee_stress": bool(floor["own"]["cost_stress"]["survives"]),
    }
    if halves:
        checks["efficiency_at_least_n1_each_half"] = all(
            better(_point(floor["halves"][h]), _point(base["halves"][h]), tie=True)
            for h in ("first", "second")
        )
    return {"verdict": "pass" if all(checks.values()) else "fail", "checks": checks}


def compare_entries(floor: dict[str, list[dict]], base: dict[str, list[dict]], days: list[str]) -> dict:
    """How the floor changed the entries, session by session: the same condor, skipped, entered later
    (other strikes or time), or entered where `n1` did not."""

    def key(rs):
        return [(r.get("entry_time"), r.get("put_strike"), r.get("call_strike")) for r in rs]

    same = skipped = moved = only_floor = neither = 0
    for d in days:
        f, b = floor.get(d, []), base.get(d, [])
        if not f and not b:
            neither += 1
        elif f and not b:
            only_floor += 1
        elif b and not f:
            skipped += 1
        elif key(f) == key(b):
            same += 1
        else:
            moved += 1
    return {"same": same, "skipped": skipped, "moved": moved, "only_floor": only_floor, "neither": neither}


def stopped_share(condors: dict[str, list[dict]]) -> float | None:
    rs = [r for v in condors.values() for r in v]
    if not rs:
        return None
    hit = sum(1 for r in rs if r.get("put_stop_cost") is not None or r.get("call_stop_cost") is not None)
    return round(hit / len(rs), 4)


def kit_rows(rows: list[dict], rate) -> list[dict]:
    """The kit's rows for one arm: each session it entered, its net over the buying power it held."""
    return [
        {"date": r["date"], "net": r["net"] / r["bp"], "bp": 1.0, "days": DAYS_HELD, "rate": rate(r["date"])}
        for r in rows
        if r["trades"] and r["bp"] > 0
    ]


class NoRate(LookupError):
    """No Treasury 3-month yield close enough before a session."""


def rate_reader():
    seen: dict[str, float] = {}

    def rate(session: str) -> float:
        if session not in seen:
            got = treasury.yield_before(session, "3m")
            if got is None or (date.fromisoformat(session) - got[0]).days > RATE_STALE_DAYS:
                raise NoRate(f"no Treasury 3-month yield within {RATE_STALE_DAYS} days before {session}")
            seen[session] = got[1] / 100.0
        return seen[session]

    return rate


def kit_bars(rows: dict[str, list[dict]], rate) -> dict:
    """The kit's three bars, reported only: a missing bill reads unavailable, never fails the study."""
    try:
        return kit_rule.evaluate(RULE, {a: kit_rows(r, rate) for a, r in rows.items()})
    except NoRate as exc:
        return {"unavailable": str(exc)}


def sizing(block: dict, capital: float | None) -> dict | None:
    if not capital:
        return None
    eff = block["own"]["efficiency"]
    p99 = None if eff.get("insufficient") else eff.get("drawdown_p99")
    return {"dd_share": SIZING_DD_SHARE, "condors": robustness.max_size(p99, capital, SIZING_DD_SHARE)}


# --------------------------------------------------------------------------- the study


def analyze(window: str, span: tuple[str, str], per_arm: dict, condors: dict, refusals: dict, rate,
            capital: float | None, rep: core_progress.Reporter, rule: dict = EFFICIENCY,
            cover: dict | None = None) -> dict:  # fmt: skip
    """The verdict and the reported blocks for one run's arms. Each arm's `floor_refusals` counts the
    ticks MEIC recorded as refused by a floor: the first floor its last candidate failed (the call's is
    checked first), so a tick failing both counts as a call refusal."""
    start, end = span
    days = sorted({d for a in per_arm.values() for d in a})
    names = [a for a in ARMS if a in per_arm]
    rows = {a: series(per_arm[a], condors.get(a, {}), days) for a in names}
    halves = window == "design"
    rep.split("arms", [SYMBOL] * len(names), unit="arms")
    blocks = {}
    for a in names:
        b = {"own": own(rows[a], start, end, rule)}
        if halves:
            b["halves"] = halves_efficiency(rows[a], start, end, rule)
        if a != BASE and BASE in rows:
            b["paired"] = paired_share([r["net"] for r in rows[a]], [r["net"] for r in rows[BASE]], rule)
            b["entries_vs_n1"] = compare_entries(condors.get(a, {}), condors.get(BASE, {}), days)
        b["stopped_share"] = stopped_share(condors.get(a, {}))
        b["floor_refusals"] = refusals.get(a, {})
        b["sizing"] = sizing(b, capital)
        blocks[a] = b
        rep.advance("arms", key=SYMBOL, current=a)
    verdict = {}
    if FLOOR in blocks and BASE in blocks:
        blocks[FLOOR].update(judge(blocks[FLOOR], blocks[BASE], rule, halves=halves, cover=cover))
        verdict[FLOOR] = blocks[FLOOR]["verdict"]
    return {
        "arms": blocks,
        "verdict": verdict,
        "kit_bars_reported": kit_bars(rows, rate),
        "sessions": len(days),
    }


def floor_binds(body: dict) -> bool:
    """Whether the smoke shows the floor at work: `floor` refused a tick on it and entered
    differently from `n1` on at least one session."""
    f = (body.get("arms") or {}).get(FLOOR) or {}
    changed = f.get("entries_vs_n1") or {}
    return bool(f.get("floor_refusals")) and any(changed.get(k) for k in ("skipped", "moved", "only_floor"))


def stored_report(run_id: str) -> dict:
    """A stored run's report, as `runner.run` wrote it beside its ledgers."""
    f = paths.results_dir() / "runs" / f"{run_id}.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"no readable run report at {f}: {exc}") from None


def study_hashes(window: str, arms: list[str]) -> dict[str, str]:
    """Build the study's registry, point MEIC's replay at it, and return each arm's spec hash as the
    runner keys it (`runner.spec_hash` of the merged params), so a stored run can be checked for being
    this study's arms as built now."""
    registry = json.loads((home.config_dir() / "meic.risk.json").read_text(encoding="utf-8"))
    reg_path = out_dir() / f"meic.risk.{window}.json"
    reg_path.write_text(json.dumps(study_registry(registry), indent=1), encoding="utf-8")
    os.environ["MEIC_RISK_CONFIG"] = str(reg_path)
    mod = runner.MODULES["meic"]
    config, _paths = mod.load()
    return {a: runner.spec_hash(mod.spec_for(config, a, cadence=CADENCE)) for a in arms}


def moved_specs(hashes: dict[str, str], report: dict) -> list[str]:
    """The arms whose spec in a stored run's report is not `hashes`' (absent counts as moved)."""
    stored = report.get("arms") or {}
    return [a for a, h in hashes.items() if (stored.get(a) or {}).get("spec_hash") != h]


def finite(obj):
    """`obj` with every infinite float written as the string "inf": strict JSON readers (the console)
    refuse the bare token json.dumps would write."""
    if isinstance(obj, float) and math.isinf(obj):
        return "inf" if obj > 0 else "-inf"
    if isinstance(obj, dict):
        return {k: finite(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [finite(v) for v in obj]
    return obj


def refuse(why: str) -> int:
    print(json.dumps({"refused": why}))
    return 1


def cmd_study(args) -> int:
    s = _settings.load(None)
    window = "design" if args.smoke else args.window
    if window is None:
        raise SystemExit("--window is required unless --smoke")
    span = SMOKE_SPAN if args.smoke else tuple(s["windows"][window])

    # The holdout is read only after a design pass, by a replay or by --from-run alike. Its arms come
    # straight from the gate call, here where the runner is handed them: the spend guard
    # (tests/test_holdout_spend_guard.py) reads this source.
    design = read_design(tuple(s["windows"]["design"])) if window == "holdout" else None
    arms = list(ARMS) if window == "design" else holdout_arms.passed(design, [FLOOR]) + [BASE]
    if FLOOR not in arms:
        return refuse("the design did not pass, or is not on record: the holdout is not read")
    hashes = study_hashes(window, arms)

    if args.from_run:
        # Read a stored run again: nothing is replayed and no holdout is spent. It must be this
        # window's run of this study's arms as built now, or its reading would stand for another rule.
        report = stored_report(args.from_run)
        if report.get("module") != "meic" or report.get("window") != window:
            return refuse(f"run {args.from_run} is not a meic {window} run")
        if tuple(report.get("span") or ()) != span:
            return refuse(f"run {args.from_run} spans {report.get('span')}, not {list(span)}")
        moved = moved_specs(hashes, report)
        if moved:
            return refuse(f"run {args.from_run} holds other specs for {moved} than this study builds now")
    else:
        if window == "holdout":
            # The holdout must judge the specs the design passed: a config edit in between would
            # spend it on another rule.
            moved = moved_specs(hashes, stored_report(design["run_id"]))
            if moved:
                return refuse(f"{moved} differ from the design run's specs: the holdout is not spent")
        report = runner.run(
            s,
            arms,
            window,
            module="meic",
            cadence=CADENCE,
            start=span[0] if args.smoke else None,
            end=span[1] if args.smoke else None,
            spend_holdout=window == "holdout",
            workers=args.workers,
            log=lambda m: print(m, file=sys.stderr),
        )

    run_id = report["run_id"]
    per_arm = {a: v for a, v in session_rows(run_id).items() if a in arms}
    read = ledger(paths.results_dir() / "runs" / run_id)
    condors = by_arm_day([r for r in read["rows"] if r["arm"] in arms])
    judged = sorted({d for v in per_arm.values() for d in v})
    cover = coverage(span, judged, read["unreadable"])
    with core_progress.Reporter(f"item{ITEM}-{'smoke' if args.smoke else window}") as rep:
        body = analyze(window, span, per_arm, condors, read["refusals"], rate_reader(), args.capital, rep,
                       cover=None if args.smoke else cover)  # fmt: skip
    binds = floor_binds(body)
    dead = [a for a, b in body["arms"].items() if not b["own"]["sessions_entered"]]
    if args.smoke:
        # A look at a calm stretch, never a verdict: it shows the floor refusing ticks and moving entries.
        body = {**body, "smoke": True, "floor_binds": binds, "arms_never_entered": dead, "verdict": "smoke"}
    doc = {
        "licence": "derived from licensed vendor data: never commit or publish",
        "item": ITEM,
        "window": window,
        "span": list(span),
        "run_id": run_id,
        "spec_hashes": hashes,
        "coverage": cover,
        "refused_sessions": len(report.get("refused") or {}),
        "vix_fallback_sessions": report.get("vix_fallback_sessions"),
        "ledgers_unfinished": read["unfinished"],
        "efficiency_rule": EFFICIENCY,
        **body,
    }
    path = Path(args.out) if args.out else result_path("smoke" if args.smoke else window)
    path.write_text(json.dumps(finite(doc), indent=1, default=str), encoding="utf-8")
    print(json.dumps({"written": str(path), "verdict": doc["verdict"]}))
    if args.smoke and (not binds or dead):
        print(
            f"smoke failed: floor binds {binds}, arms that never entered {dead}: the long run is not started",
            file=sys.stderr,
        )
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    p = sub.add_parser("study")
    p.add_argument("--window", choices=("design", "holdout"), default=None)
    p.add_argument("--smoke", action="store_true", help=f"the design rule over {SMOKE_SPAN}, never a verdict")
    p.add_argument("--from-run", default=None, help="read this stored run again; replays and spends nothing")
    p.add_argument("--workers", type=int, default=default_workers())
    p.add_argument("--capital", type=float, default=None, help="a sizing read only; never in the repo")
    p.add_argument(
        "--out",
        default=None,
        help="write the result here instead; --window holdout reads only the default design path",
    )
    p.set_defaults(fn=cmd_study)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
