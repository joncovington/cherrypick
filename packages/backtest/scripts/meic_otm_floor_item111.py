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
the replay or absent from the store), or with an unreadable ledger, is no verdict; so is one where `n1`
or `floor` never entered, or where a figure the checks read is NaN. On a quarterly expiry MEIC takes the
larger of an arm's call floor and live's quarterly call floor (`quarterly_expiry_min_call_otm_pct`, from
the base config, recorded in the result), so while that is the larger the two arms share it there. The
kit's three bars (`RULE`) on each arm are reported beside it, never judged: item 84 already failed `n1`
on them. The result names the judged rule `efficiency_rule` and the reported one
`kit_bars_reported`, so no tool reads the kit's block as this study's verdict.

`--capital` (local only, never in the repo) adds a sizing read per arm: the most whole condors whose
99th-percentile 100-session drawdown stays within `SIZING_DD_SHARE` of it. Reported, never judged.
"""

from __future__ import annotations

import argparse
import json
import math
import numbers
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
from cherrypick.core.jsonio import write_text_atomic
from cherrypick.core.procs import default_workers

from cherrypick.backtest import paths, results, runner, store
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
#: pm-200's stop, which the arms are declared on: checked, never set.
STOP = {"stop_trigger_ratio": 2.0, "per_side_stop_management": True}
#: What `study_registry` sets on every arm.
SET_ON_EVERY_ARM = {
    "paper_entry_window_start": WINDOW[0],
    "entry_window_end": WINDOW[1],
    "stagger_entries": True,
    "min_minutes_between_entries": SPACING_MINUTES,
    "daily_ic_trade_target": 1,
    **RESTING,
}
#: What every arm of a stored run must carry to be this study's.
DECLARED = {**STOP, **SET_ON_EVERY_ARM}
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
    if any(live.get(k) != v for k, v in STOP.items()):
        raise SystemExit(f"{BASE_ARM!r} no longer stops at 2.0x: the arms are declared on it")
    for k, v in BASE_FLOORS.items():
        if float(live.get(k, -1)) != v:
            raise SystemExit(f"{BASE_ARM!r} {k} is {live.get(k)!r}, not {v}: n1 would not be live's rule")
    live.update(enabled=True, **SET_ON_EVERY_ARM)
    profiles[BASE] = live
    for name in (FLOOR, *NEIGHBORS):
        profiles[name] = {**live, **arm_floors(name)}
    return {**registry, "profiles": profiles}


def arm_floors(name: str) -> dict[str, float]:
    """The two floors an arm carries: `FLOORS` for `floor`, scaled for each neighbor, `pm-200`'s own for
    `n1`. One definition, read by the build and by the check of a stored run."""
    if name == BASE:
        return dict(BASE_FLOORS)
    scale = 1.0 if name == FLOOR else NEIGHBORS[name]
    return {k: round(v * scale, 6) for k, v in FLOORS.items()}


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


def has_nan(obj) -> bool:
    """Whether any real number inside `obj` (nested dicts and lists) is NaN."""
    if isinstance(obj, dict):
        return any(has_nan(v) for v in obj.values())
    if isinstance(obj, (list, tuple)):
        return any(has_nan(v) for v in obj)
    return isinstance(obj, numbers.Real) and not isinstance(obj, bool) and math.isnan(obj)


def trading_days(span: tuple[str, str]) -> list[str]:
    """The window's trading days (`core.calendar`, early closes included)."""
    d, end, out = date.fromisoformat(span[0]), date.fromisoformat(span[1]), []
    while d <= end:
        if core_calendar.is_trading_day(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def coverage(span: tuple[str, str], judged: list[str], unreadable: list[str]) -> dict:
    """How much of the window the run judged: its trading days, those with results, the share missing
    (refused by the replay or absent from the store alike, kept unrounded since `judge` compares it),
    any judged date that is not a trading day (a stored placeholder never makes up for a missing day),
    and the finished ledgers that could not be read."""
    days = trading_days(span)
    have = set(judged) & set(days)
    return {
        "trading_days": len(days),
        "judged": len(have),
        "missing_share": (len(days) - len(have)) / len(days) if days else 1.0,
        "off_calendar": sorted(set(judged) - set(days)),
        "unreadable": list(unreadable),
    }


def judge(floor: dict, base: dict, rule: dict, *, halves: bool, cover: dict | None) -> dict:
    """`floor` against `n1` on one window, all must hold:
    - its mean session net over its 99th-percentile drawdown at least `n1`'s;
    - its 99th-percentile drawdown below `n1`'s;
    - the paired bootstrap: its path efficiency beats `n1`'s in at least `paired_share` of the draws;
    - with `halves` (the design; the holdout is not split), the first check in each time-half;
    - its summed net over its summed buying power at least `n1`'s;
    - its own mean session net above zero, and still above zero at `pass_stress` times its fees.
    No verdict: a window under `min_sessions`; one missing more than `max_missing_share` of its trading
    days or holding an unreadable ledger (`cover`, from `coverage`; only the smoke passes None); one
    where `n1` or `floor` never entered, which is a broken replay, not a result; and one where a figure
    the checks read is NaN, which would otherwise fail every comparison silently.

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
                "why": f"{cover['missing_share']:.2%} of the window's trading days not judged",
            }
        if cover["unreadable"]:
            return {"verdict": "no verdict", "why": f"unreadable ledgers: {', '.join(cover['unreadable'])}"}
    never = [a for a, b in ((BASE, base), (FLOOR, floor)) if not b["own"]["sessions_entered"]]
    if never:
        return {"verdict": "no verdict", "why": f"{' and '.join(never)} never entered"}
    fe, be = floor["own"]["efficiency"], base["own"]["efficiency"]
    # Every number either block holds, so a NaN anywhere the checks could read is caught, not compared.
    read = [floor["own"], base["own"], floor.get("paired") or {}]
    if halves:
        read += [floor["halves"], base["halves"]]
    if any(has_nan(b) for b in read):
        return {"verdict": "no verdict", "why": "a compared figure is not a number"}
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
            capital: float | None, rep: core_progress.Reporter, rule: dict = EFFICIENCY, *,
            cover: dict | None) -> dict:  # fmt: skip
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


def point_meic_at_study_registry(window: str) -> None:
    """Build the study's registry (its guards refuse a `pm-200` that is no longer live's rule) and point
    MEIC's replay at it through `MEIC_RISK_CONFIG`, as the runner's subprocess reads it."""
    registry = json.loads((home.config_dir() / "meic.risk.json").read_text(encoding="utf-8"))
    reg_path = out_dir() / f"meic.risk.{window}.json"
    write_text_atomic(reg_path, json.dumps(study_registry(registry), indent=1))
    os.environ["MEIC_RISK_CONFIG"] = str(reg_path)


def current_hashes(arms: list[str]) -> dict[str, str]:
    """Each arm's spec hash as the runner would key it now: `runner.run`'s own computation
    (`mod.load`, `mod.spec_for`, `runner.spec_hash`) over the registry `MEIC_RISK_CONFIG` names."""
    mod = runner.MODULES["meic"]
    config, _paths = mod.load()
    return {a: runner.spec_hash(mod.spec_for(config, a, cadence=CADENCE)) for a in arms}


def ran_hashes(report: dict, arms: list[str]) -> dict[str, str | None]:
    """The spec hash a stored run recorded for each arm (None where it holds no such arm)."""
    stored = report.get("arms") or {}
    return {a: (stored.get(a) or {}).get("spec_hash") for a in arms}


def moved_specs(hashes: dict[str, str | None], report: dict) -> list[str]:
    """The arms whose spec in a stored run's report is not `hashes`' (absent counts as moved)."""
    stored = ran_hashes(report, list(hashes))
    return [a for a, h in hashes.items() if h is None or stored[a] != h]


def arm_problems(report: dict, arms: list[str]) -> list[str]:
    """Why a stored run's `arms` are not this study's, read from the specs the run recorded (not today's
    config, which may have moved for any other reason since): each arm is recorded and holds `DECLARED`
    and its own `arm_floors`, and every arm but `n1` differs from `n1` in the two floor keys alone."""
    stored = report.get("arms") or {}

    def params(a):
        return ((stored.get(a) or {}).get("spec") or {}).get("params")

    missing = [a for a in arms if not isinstance(params(a), dict)]
    if missing or BASE not in arms:
        return [f"the run records no spec for {missing or [BASE]}"]
    n1, out = params(BASE), []
    for a in arms:
        p = params(a)
        out += [f"{a} {k} is {p.get(k)!r}, not {v!r}" for k, v in DECLARED.items() if p.get(k) != v]
        out += [f"{a} {k} is {p.get(k)!r}, not {v}" for k, v in arm_floors(a).items() if p.get(k) != v]
        differ = {k for k in set(n1) | set(p) if n1.get(k) != p.get(k)} - set(FLOORS)
        if differ:
            out.append(f"{BASE} and {a} also differ in {sorted(differ)}")
    return out


def store_gap(settings: dict, span: tuple[str, str]) -> float:
    """The share of the window's trading days the store holds no complete session with a settlement
    close for (the runner refuses one without), read before a run so a thin store never spends the
    holdout. The store is opened read-only and never created here: an absent, empty or unreadable one is
    all gap, so the run is refused, never crashed."""
    db = store.db_path(settings, SYMBOL, CADENCE)
    if not db.exists():
        return 1.0
    try:
        conn = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            have = [d for d, close in runner.sessions_in(conn, SYMBOL, span[0], span[1]) if close is not None]
        finally:
            conn.close()
    except sqlite3.Error:
        return 1.0
    return coverage(span, have, [])["missing_share"]


def finite(obj):
    """`obj` with every infinite float written as the string "inf" and every NaN as None: strict JSON
    readers (the console) refuse the bare tokens json.dumps would write."""
    if isinstance(obj, float) and math.isnan(obj):
        return None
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
    # The holdout judges the specs the design passed, whatever today's config says.
    passed_specs = ran_hashes(stored_report(design["run_id"]), arms) if window == "holdout" else None

    if args.from_run:
        # Read a stored run again: nothing is replayed and no holdout is spent. It is checked against
        # what it recorded, never against today's config, so an unrelated edit since (a live setting)
        # cannot make a spent holdout unreadable.
        report = stored_report(args.from_run)
        if report.get("module") != "meic" or report.get("window") != window:
            return refuse(f"run {args.from_run} is not a meic {window} run")
        if tuple(report.get("span") or ()) != span:
            return refuse(f"run {args.from_run} spans {report.get('span')}, not {list(span)}")
        problems = arm_problems(report, arms)
        if passed_specs is not None:
            problems += [f"{a} is not the spec the design passed" for a in moved_specs(passed_specs, report)]
        if problems:
            return refuse(f"run {args.from_run} is not this study's: {'; '.join(problems)}")
    else:
        point_meic_at_study_registry(window)
        if passed_specs is not None:
            # A config edit since the design would spend the holdout on another rule.
            moved = [a for a, h in current_hashes(arms).items() if h != passed_specs[a]]
            if moved:
                return refuse(f"{moved} differ from the design run's specs: the holdout is not spent")
        if not args.smoke:
            gap = store_gap(s, span)
            if gap > EFFICIENCY["max_missing_share"]:
                return refuse(f"the store lacks {gap:.2%} of the window's trading days: nothing is run")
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
    never = [a for a, b in body["arms"].items() if not b["own"]["sessions_entered"]]
    # Only the judged pair failing to enter breaks the smoke: a neighbor's tighter floor may refuse
    # every calm afternoon of the span and says nothing about the replay.
    dead = [a for a in (BASE, FLOOR) if a in never]
    if args.smoke:
        # A look at a calm stretch, never a verdict: it shows the floor refusing ticks and moving entries.
        body = {**body, "smoke": True, "floor_binds": binds, "verdict": "smoke"}
    n1_params = (((report.get("arms") or {}).get(BASE) or {}).get("spec") or {}).get("params") or {}
    doc = {
        "licence": "derived from licensed vendor data: never commit or publish",
        "item": ITEM,
        "window": window,
        "span": list(span),
        "run_id": run_id,
        # what ran, as the runner recorded it: the arms this run holds
        "spec_hashes": {a: h for a, h in ran_hashes(report, arms).items() if h is not None},
        # MEIC takes the larger of an arm's call floor and this on a quarterly expiry.
        "quarterly_call_floor": n1_params.get("quarterly_expiry_min_call_otm_pct"),
        "arms_never_entered": never,
        "coverage": cover,
        "refused_sessions": len(report.get("refused") or {}),
        "vix_fallback_sessions": report.get("vix_fallback_sessions"),
        "ledgers_unfinished": read["unfinished"],
        "efficiency_rule": EFFICIENCY,
        **body,
    }
    path = Path(args.out) if args.out else result_path("smoke" if args.smoke else window)
    write_text_atomic(path, json.dumps(finite(doc), indent=1, default=str, allow_nan=False))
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
