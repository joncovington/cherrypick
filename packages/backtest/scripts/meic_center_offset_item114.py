"""Item 114: MEIC's condor centred below spot against one at spot, entered in the same hour.

The declaration is research/edge-hypotheses-plan.md section 114; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

    python packages/backtest/scripts/meic_center_offset_item114.py study --smoke
    python packages/backtest/scripts/meic_center_offset_item114.py study --window design
    python packages/backtest/scripts/meic_center_offset_item114.py study --window holdout
    python packages/backtest/scripts/meic_center_offset_item114.py study --window W --from-run RUN_ID

Runs the backtest's own MEIC replay (`cherrypick.backtest.runner`, MEIC's own engine over the 60 s
vendor store), one run per window: the runner spends a holdout for its spec before any verdict, so one
run cut at a split cannot hold here (the declaration says so). The holdout run replays `sampler` only if
its design passed (`study.holdout_arms.passed`) and spends nothing otherwise. `--from-run` reads a
stored run of that window again and replays nothing. An interrupted run resumes (`runner.run`).

**The arm, as declared.** `sampler` is the registry's `pm-200` (16 delta, 10 wide, its credit floor,
call-delta ceilings and 2x per-side stop) entering 10:00-14:30 whenever its gates allow and at least
ten minutes after its last entry, with no overlap or buying-power cap. It samples entries; it is not a
rule anyone would trade. MEIC records each condor's centre offset at entry
(`entry_center_offset_value`, `((short put + short call) / 2 - spot) / spot`), so MEIC gains no code.

**The verdict** (`judge`). A trade is `below` when its offset is under -`THRESHOLD`, `at` when within
`THRESHOLD` either way, `above` otherwise. A cell is one session-hour holding at least one `below` and
one `at` entry; its value is `below`'s mean net per trade less `at`'s. A session's cells are averaged
into one value. All must hold: the session values' t at least `t_bar`; their mean positive in each
time-half (design only); positive among up-closing and among down-closing sessions apart; positive with
`below` kept to midpoints more than `STEP_POINTS` further below spot than the threshold; positive at
`pass_stress` times fees and slippage. Sample floors per window (`WINDOW_RULE`) for all sessions and for
each subset; under one, or a window missing more than `max_missing_share` of its trading days, or an
unreadable ledger, or a `sampler` that never entered, is no verdict.
"""

from __future__ import annotations

import argparse
import json
import math
import numbers
import os
import sqlite3
import statistics
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from cherrypick.core import calendar as core_calendar
from cherrypick.core import db as core_db
from cherrypick.core import home, jsonio, robustness, treasury, volindex
from cherrypick.core import progress as core_progress
from cherrypick.core.jsonio import write_text_atomic
from cherrypick.core.procs import default_workers

from cherrypick.backtest import paths, results, runner, store
from cherrypick.backtest import settings as _settings
from cherrypick.backtest.study import holdout_arms
from cherrypick.backtest.study import rule as kit_rule

ITEM = 114

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The kit's three bars on `sampler` as a whole, reported for context and never judged: one session's
#: net over the buying power its condors held, less the bill for a day. Delta does not apply: a condor
#: enters near delta-neutral. Each window is its own run, so the rule has no split.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 114},
    "delta": False,
    "splits": [],
}

#: The judged rule, fixed by the declaration before any run.
VERDICT = {
    "t_bar": 2.0,
    "pass_stress": 1.5,  # fees and slippage scaled by this, the session mean must stay positive
    "max_missing_share": 0.05,  # more trading days without a result (refused or absent) = no verdict
}
#: Sample floors per window: sessions holding a cell, and sessions in each subset.
WINDOW_RULE = {
    "design": {"min_sessions": 100, "min_subset": 30},
    "holdout": {"min_sessions": 50, "min_subset": 15},
}

#: Paper's `regime_center_offset_pct`, never tuned.
THRESHOLD = 0.001
#: The neighbours, reported only.
NEIGHBOURS = (0.0005, 0.002)
#: Half a five-point strike step, in points on the midpoint: the grid alone can move it this far.
STEP_POINTS = 2.5

#: Two weeks inside the design window. The smoke shows `sampler` entering through the morning and at
#: least one cell holding both classes; it writes counts only, never a difference.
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
ARM = "sampler"
WINDOW = ("10:00", "14:30")
SPACING_MINUTES = 10
#: pm-200's stop and shape, which the arm is declared on: checked, never set.
DECLARED_BASE = {
    "stop_trigger_ratio": 2.0,
    "per_side_stop_management": True,
    "wing_width_points": 10,
    "short_delta_target": 0.16,
}
#: What `study_registry` sets on the arm.
SET_ON_ARM = {
    "paper_entry_window_start": WINDOW[0],
    "entry_window_end": WINDOW[1],
    "stagger_entries": True,
    "min_minutes_between_entries": SPACING_MINUTES,
    "daily_ic_trade_target": 999,
    "max_concurrent_ics": 999,
    "overlap_scope": "none",
}
#: Caps the arm must not carry: "no overlap or buying-power cap".
NO_CAPS = ("max_open_bp_dollars",)
#: What the arm of a stored run must carry to be this study's.
DECLARED = {**DECLARED_BASE, **SET_ON_ARM}
SYMBOL = "SPX"
CADENCE = 60
DAYS_HELD = 1
RATE_STALE_DAYS = 10
VIX = "VIX"


def out_dir() -> Path:
    d = paths.results_dir() / "research" / f"item{ITEM}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def result_path(step: str) -> Path:
    """Where a step writes: `smoke.json` for the smoke, `study-<window>.json` for a window."""
    return out_dir() / ("smoke.json" if step == "smoke" else f"study-{step}.json")


# --------------------------------------------------------------------------- the arm


def study_registry(registry: dict) -> dict:
    """The machine's MEIC arm registry with `sampler` added, built on `pm-200`."""
    profiles = dict(registry.get("profiles") or {})
    if not isinstance(profiles.get(BASE_ARM), dict):
        raise SystemExit(f"the MEIC registry has no {BASE_ARM!r} arm to build on")
    base = {k: v for k, v in profiles[BASE_ARM].items() if not k.startswith("_")}
    moved = [k for k, v in DECLARED_BASE.items() if base.get(k) != v]
    if moved:
        raise SystemExit(f"{BASE_ARM!r} no longer holds {moved} as declared: the arm is declared on it")
    capped = [k for k in NO_CAPS if base.get(k) is not None]
    if capped:
        raise SystemExit(f"{BASE_ARM!r} carries {capped}: the sampler is declared without a cap")
    profiles[ARM] = {**base, "enabled": True, **SET_ON_ARM}
    return {**registry, "profiles": profiles}


def read_design(window: tuple[str, str]) -> dict | None:
    """The design result, if it is the declared design window's; None when absent or unreadable."""
    try:
        doc = json.loads(result_path("design").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("smoke") or list(doc.get("span") or []) != list(window):
        return None
    return doc


# --------------------------------------------------------------------------- reading the run


def session_rows(run_id: str) -> dict[str, dict]:
    """{session: {net, trades}} for `sampler` from the run's session results."""
    conn = results.connect()
    try:
        return {
            day: {"net": net or 0.0, "trades": trades or 0}
            for day, net, trades in conn.execute(
                "SELECT session, net, trades FROM session_results WHERE run_id = ? AND arm = ?",
                (run_id, ARM),
            )
        }
    finally:
        conn.close()


def ledger(ledger_dir: Path) -> dict:
    """`sampler`'s closed condors in the run's finished session ledgers (`rows`), the ledgers without the
    runner's `.ok.json` marker (`unfinished`: a refused session's partial ledger, never read) and the
    marked ones that could not be read (`unreadable`, which makes the window no verdict). A file is read
    whole or not at all. Each row's net is MEIC's `pnl - fees` (`core.ledgers`' `meic_ic`), its cost
    the fees plus the modelled slippage the pnl already carries."""
    out: dict = {"rows": [], "unfinished": [], "unreadable": []}
    for db in sorted(ledger_dir.glob("*.db")):
        if not db.with_suffix(".ok.json").exists():
            out["unfinished"].append(db.name)
            continue
        conn = sqlite3.connect(db)
        conn.row_factory = sqlite3.Row
        try:
            arm_col = core_db.arm_column(conn, "ic_trades")
            rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT trade_date, entry_time, entry_center_offset_value AS offset,"
                    " underlying_price_entry AS spot, wing_width, net_credit, quantity, pnl, fees,"
                    " COALESCE(slippage_dollars, 0) AS slippage FROM ic_trades"
                    f" WHERE {arm_col} = ? AND exit_time IS NOT NULL",
                    (ARM,),
                )
            ]
        except sqlite3.Error:
            out["unreadable"].append(db.name)
            continue
        finally:
            conn.close()
        out["rows"] += [trade(r) for r in rows]
    return out


def entry_hour(entry_time) -> str:
    """The entry's hour as two digits, from MEIC's ISO entry time ("2022-10-07 09:45:00-04:00"). A
    value that does not parse stops the study: a slice would key every cell wrongly or drop it."""
    try:
        return f"{datetime.fromisoformat(str(entry_time)).hour:02d}"
    except ValueError:
        raise SystemExit(f"an entry time that is not ISO: {entry_time!r}") from None


def trade(r: dict) -> dict:
    """One condor as the measures read it: its session, hour, offset, spot, net, cost and buying power."""
    pnl, fees = r.get("pnl"), r.get("fees")
    net = None if pnl is None or fees is None else float(pnl) - float(fees)
    width, credit = float(r.get("wing_width") or 0), float(r.get("net_credit") or 0)
    return {
        "date": r["trade_date"],
        "hour": entry_hour(r.get("entry_time")),
        "offset": r.get("offset"),
        "spot": r.get("spot"),
        "net": net,
        "cost": float(fees or 0) + float(r.get("slippage") or 0),
        "bp": round((width - credit) * 100 * int(r.get("quantity") or 1), 2),
    }


def session_moves(settings: dict, days: list[str]) -> dict[str, int]:
    """Each session's direction (`direction`) from its first stored spot sample and its settlement
    close; a session missing either is left out. The store is opened read-only."""
    db = store.db_path(settings, SYMBOL, CADENCE)
    conn = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        out = {}
        for d in days:
            first = conn.execute(
                "SELECT spot FROM gex_spot_history WHERE symbol = ? AND trade_date = ? ORDER BY ts LIMIT 1",
                (SYMBOL, d),
            ).fetchone()
            close = conn.execute(
                "SELECT close FROM daily_closes WHERE symbol = ? AND trade_date = ?", (SYMBOL, d)
            ).fetchone()
            if first and close and first[0] is not None and close[0] is not None:
                out[d] = direction(float(first[0]), float(close[0]))
        return out
    finally:
        conn.close()


def direction(open_: float, close: float) -> int:
    """+1 for a session that closed above its open, -1 below, 0 unchanged (in neither subset)."""
    return (close > open_) - (close < open_)


# --------------------------------------------------------------------------- the measures


def side(offset: float | None, threshold: float = THRESHOLD) -> str | None:
    """`below`, `at` or `above` spot at `threshold`; None without an offset."""
    if offset is None:
        return None
    if offset < -threshold:
        return "below"
    if offset > threshold:
        return "above"
    return "at"


def beyond_step(t: dict) -> bool:
    """Whether a condor's midpoint sits more than `STEP_POINTS` further below spot than the threshold,
    in points (offset x entry spot), so the strike grid alone cannot have put it below."""
    if t.get("offset") is None or not t.get("spot"):
        return False
    spot = float(t["spot"])
    return float(t["offset"]) * spot < -(THRESHOLD * spot + STEP_POINTS)


def session_values(trades: list[dict], *, threshold: float = THRESHOLD, a: str = "below",
                   keep_a=None, stress: float = 1.0) -> dict[str, float]:  # fmt: skip
    """{session: value}: the mean over its session-hour cells of `a`'s mean net per trade less `at`'s,
    for cells holding at least one of each. `keep_a` narrows `a`'s trades (the step check); `stress`
    scales each trade's cost (net - (stress - 1) x cost). A trade with no net or hour is left out."""
    cells: dict[tuple[str, str], tuple[list[float], list[float]]] = {}
    for t in trades:
        if t.get("net") is None or not t.get("hour"):
            continue
        s = side(t.get("offset"), threshold)
        if s not in (a, "at") or (s == a and keep_a is not None and not keep_a(t)):
            continue
        net = t["net"] - (stress - 1.0) * t["cost"]
        cells.setdefault((t["date"], t["hour"]), ([], []))[s == "at"].append(net)
    per_session: dict[str, list[float]] = {}
    for (day, _hour), (xs, ats) in cells.items():
        if xs and ats:
            per_session.setdefault(day, []).append(statistics.fmean(xs) - statistics.fmean(ats))
    return {d: statistics.fmean(v) for d, v in sorted(per_session.items())}


def cell_summary(trades: list[dict], **kw) -> dict:
    """`summary` of `session_values(trades, **kw)`."""
    return summary(list(session_values(trades, **kw).values()))


def t_stat(xs: list[float]) -> float | None:
    if len(xs) < 2:
        return None
    sd = statistics.stdev(xs)
    return statistics.fmean(xs) / (sd / math.sqrt(len(xs))) if sd > 0 else None


def summary(values: list[float]) -> dict:
    return {"n": len(values), "mean": statistics.fmean(values) if values else None, "t": t_stat(values)}


def midpoint(start: str, end: str) -> str:
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    return date.fromordinal((a.toordinal() + b.toordinal()) // 2).isoformat()


def measures(trades: list[dict], moves: dict[str, int], span: tuple[str, str]) -> dict:
    """Every judged figure for one window: all sessions, the halves, the up and down subsets, the step
    check and the cost stress."""
    vals = session_values(trades)
    mid = midpoint(*span)
    return {
        "all": summary(list(vals.values())),
        "halves": {
            "first": summary([v for d, v in vals.items() if d < mid]),
            "second": summary([v for d, v in vals.items() if d >= mid]),
        },
        "up": summary([v for d, v in vals.items() if moves.get(d) == 1]),
        "down": summary([v for d, v in vals.items() if moves.get(d) == -1]),
        "unchanged_or_unknown": sum(1 for d in vals if moves.get(d) not in (1, -1)),
        "beyond_step": cell_summary(trades, keep_a=beyond_step),
        "stress": cell_summary(trades, stress=VERDICT["pass_stress"]),
    }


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
    (kept unrounded since `judge` compares it), any judged date that is not a trading day, and the
    finished ledgers that could not be read."""
    days = trading_days(span)
    have = set(judged) & set(days)
    return {
        "trading_days": len(days),
        "judged": len(have),
        "missing_share": (len(days) - len(have)) / len(days) if days else 1.0,
        "off_calendar": sorted(set(judged) - set(days)),
        "unreadable": list(unreadable),
    }


def judged_days(days: list[str], unfinished: list[str]) -> list[str]:
    """The sessions with a result whose ledger finished. One whose ledger never finished has a result
    row but no trades read, so coverage counts it missing rather than judged."""
    left = {Path(n).stem for n in unfinished}
    return [d for d in days if d not in left]


def positive(block: dict) -> bool:
    return block["mean"] is not None and block["mean"] > 0


def judge(m: dict, window: str, *, entered: bool, cover: dict | None) -> dict:
    """The declared rule over one window's `measures`. Design and holdout differ in their sample
    floors (`WINDOW_RULE`) and in the halves, read in the design only. `cover` is None only for a
    test that judges measures alone."""
    floors = WINDOW_RULE[window]
    if cover is not None:
        if cover["missing_share"] > VERDICT["max_missing_share"]:
            why = f"{cover['missing_share']:.2%} of the window's trading days not judged"
            return {"verdict": "no verdict", "why": why}
        if cover["unreadable"]:
            return {"verdict": "no verdict", "why": f"unreadable ledgers: {', '.join(cover['unreadable'])}"}
    if not entered:
        return {"verdict": "no verdict", "why": f"{ARM} never entered"}
    if m["all"]["n"] < floors["min_sessions"]:
        return {
            "verdict": "no verdict",
            "why": f"{m['all']['n']} sessions hold a cell < {floors['min_sessions']}",
        }
    thin = [k for k in ("up", "down", "beyond_step") if m[k]["n"] < floors["min_subset"]]
    if thin:
        return {
            "verdict": "no verdict",
            "why": f"subsets under {floors['min_subset']} sessions: {', '.join(thin)}",
        }
    if has_nan(m):
        return {"verdict": "no verdict", "why": "a compared figure is not a number"}
    checks = {
        "t_at_bar": m["all"]["t"] is not None and m["all"]["t"] >= VERDICT["t_bar"],
        "up_sessions_positive": positive(m["up"]),
        "down_sessions_positive": positive(m["down"]),
        "beyond_step_positive": positive(m["beyond_step"]),
        "survives_cost_stress": positive(m["stress"]),
    }
    if window == "design":
        checks["each_half_positive"] = all(positive(m["halves"][h]) for h in ("first", "second"))
    return {"verdict": "pass" if all(checks.values()) else "fail", "checks": checks}


# --------------------------------------------------------------------------- reported, never judged


def reported(trades: list[dict], vix_prior: dict[str, float], days: list[str], session_nets: dict) -> dict:
    """What the declaration reports beside the verdict, from the same window's trades."""
    vals = session_values(trades)
    return {
        "above_vs_at": cell_summary(trades, a="above"),
        "neighbours": {str(th): cell_summary(trades, threshold=th) for th in NEIGHBOURS},
        "by_year": {
            y: summary([v for d, v in vals.items() if d[:4] == y]) for y in sorted({d[:4] for d in vals})
        },
        "by_hour": by_hour(trades),
        "by_vix_tercile": by_tercile(vals, vix_prior),
        "within_one_step": within_one_step(trades),
        "classes": classes(trades),
        "mde": robustness.planned_mde(list(vals.values()), len(vals)) if len(vals) > 1 else None,
        "sessions": {
            "window": len(days),
            "entered": sum(1 for d in days if (session_nets.get(d) or {}).get("trades")),
        },
    }


def classes(trades: list[dict]) -> dict[str, int]:
    return {s: sum(1 for t in trades if side(t.get("offset")) == s) for s in ("below", "at", "above")}


def by_hour(trades: list[dict]) -> dict:
    """Per entry hour: the cell difference over the sessions where that hour holds a cell."""
    hours = sorted({t["hour"] for t in trades if t.get("hour")})
    return {h: cell_summary([t for t in trades if t.get("hour") == h]) for h in hours}


def by_tercile(vals: dict[str, float], vix_prior: dict[str, float]) -> dict:
    """The session values split at the window's own terciles of the prior VIX close."""
    known = sorted(vix_prior[d] for d in vals if d in vix_prior)
    if len(known) < 3:
        return {}
    lo, hi = known[len(known) // 3], known[2 * len(known) // 3]
    out: dict[str, list[float]] = {"low": [], "middle": [], "high": []}
    for d, v in vals.items():
        if d in vix_prior:
            x = vix_prior[d]
            out["low" if x < lo else ("high" if x >= hi else "middle")].append(v)
    return {"cuts": [lo, hi], **{b: summary(v) for b, v in out.items()}}


def within_one_step(trades: list[dict]) -> dict:
    below = [t for t in trades if side(t.get("offset")) == "below"]
    near = sum(1 for t in below if not beyond_step(t))
    return {
        "below": len(below),
        "within_one_step": near,
        "share": round(near / len(below), 4) if below else None,
    }


def prior_vix(days: list[str]) -> dict[str, float]:
    """Each session's VIX close before it (the Cboe file), where one exists."""
    series = volindex.closes(VIX)
    out = {}
    for d in days:
        got = volindex.before(series, d, 1)
        if got:
            out[d] = got[0]
    return out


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


def kit_bars(trades: list[dict], session_nets: dict, rate) -> dict:
    """The kit's three bars on `sampler` as a whole, reported only: each session it entered, its net
    over the buying power its condors held. A missing bill reads unavailable, never fails the study."""
    bp: dict[str, float] = {}
    for t in trades:
        bp[t["date"]] = bp.get(t["date"], 0.0) + t["bp"]
    try:
        rows = [
            {"date": d, "net": s["net"] / bp[d], "bp": 1.0, "days": DAYS_HELD, "rate": rate(d)}
            for d, s in sorted(session_nets.items())
            if s.get("trades") and bp.get(d, 0) > 0
        ]
        return kit_rule.evaluate(RULE, {ARM: rows})
    except NoRate as exc:
        return {"unavailable": str(exc)}


# --------------------------------------------------------------------------- the study


def smoke_shows(trades: list[dict], days: list[str]) -> dict:
    """Counts only, never a difference: sessions entered, condors per session, and sessions with a
    cell holding both classes. The smoke fails unless `sampler` enters through the morning (more than
    one condor a session on average) and at least one cell holds both."""
    entered = {t["date"] for t in trades}
    cells = len(session_values(trades))
    per = len(trades) / len(entered) if entered else 0.0
    return {
        "sessions": len(days),
        "sessions_entered": len(entered),
        "condors_per_session": round(per, 2),
        "sessions_with_a_cell": cells,
        "classes": classes(trades),
        "ok": per > 1.0 and cells >= 1,
    }


def stored_report(run_id: str) -> dict:
    """A stored run's report, as `runner.run` wrote it beside its ledgers."""
    f = paths.results_dir() / "runs" / f"{run_id}.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"no readable run report at {f}: {exc}") from None


def point_meic_at_study_registry(window: str) -> None:
    """Build the study's registry (its guards refuse a `pm-200` the arm is no longer declared on) and
    point MEIC's replay at it through `MEIC_RISK_CONFIG`, as the runner's subprocess reads it."""
    registry = json.loads((home.config_dir() / "meic.risk.json").read_text(encoding="utf-8"))
    reg_path = out_dir() / f"meic.risk.{window}.json"
    write_text_atomic(reg_path, json.dumps(study_registry(registry), indent=1))
    os.environ["MEIC_RISK_CONFIG"] = str(reg_path)


def current_hash() -> str:
    """`sampler`'s spec hash as the runner would key it now, over the registry `MEIC_RISK_CONFIG` names."""
    mod = runner.MODULES["meic"]
    config, _paths = mod.load()
    return runner.spec_hash(mod.spec_for(config, ARM, cadence=CADENCE))


def ran_hash(report: dict) -> str | None:
    return ((report.get("arms") or {}).get(ARM) or {}).get("spec_hash")


def arm_problems(report: dict) -> list[str]:
    """Why a stored run's `sampler` is not this study's, read from the spec the run recorded."""
    params = (((report.get("arms") or {}).get(ARM) or {}).get("spec") or {}).get("params")
    if not isinstance(params, dict):
        return [f"the run records no spec for {ARM}"]
    out = [f"{ARM} {k} is {params.get(k)!r}, not {v!r}" for k, v in DECLARED.items() if params.get(k) != v]
    out += [f"{ARM} carries {k}" for k in NO_CAPS if params.get(k) is not None]
    return out


def store_gap(settings: dict, span: tuple[str, str]) -> float:
    """The share of the window's trading days the store holds no complete session with a settlement
    close for, read before a run so a thin store never spends the holdout. Opened read-only and never
    created: an absent, empty or unreadable one is all gap."""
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
    """`obj` with every infinite float written as a string and every NaN as None, for strict readers."""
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


def write(doc: dict, path: Path) -> None:
    # Atomic, so a stop mid-write never leaves a truncated design result for the holdout to read.
    jsonio.write_json_atomic(path, finite(doc), indent=1, default=str)
    print(json.dumps({"written": str(path), "verdict": doc["verdict"]}))


def cmd_study(args) -> int:
    s = _settings.load(None)
    window = "design" if args.smoke else args.window
    if window is None:
        raise SystemExit("--window is required unless --smoke")
    span = SMOKE_SPAN if args.smoke else tuple(s["windows"][window])

    # The holdout is read only after a design pass, by a replay or by --from-run alike. Its arm comes
    # straight from the gate call, here where the runner is handed it: the spend guard
    # (tests/test_holdout_spend_guard.py) reads this source.
    design = read_design(tuple(s["windows"]["design"])) if window == "holdout" else None
    arms = [ARM] if window == "design" else holdout_arms.passed(design, [ARM])
    if not arms:
        return refuse("the design did not pass, or is not on record: the holdout is not read")
    passed_spec = ran_hash(stored_report(design["run_id"])) if window == "holdout" else None

    if args.from_run:
        # Read a stored run again: nothing is replayed and no holdout is spent. Checked against what
        # it recorded, never against today's config.
        report = stored_report(args.from_run)
        if report.get("module") != "meic" or report.get("window") != window:
            return refuse(f"run {args.from_run} is not a meic {window} run")
        if tuple(report.get("span") or ()) != span:
            return refuse(f"run {args.from_run} spans {report.get('span')}, not {list(span)}")
        problems = arm_problems(report)
        if passed_spec is not None and ran_hash(report) != passed_spec:
            problems.append(f"{ARM} is not the spec the design passed")
        if problems:
            return refuse(f"run {args.from_run} is not this study's: {'; '.join(problems)}")
    else:
        point_meic_at_study_registry(window)
        if passed_spec is not None and current_hash() != passed_spec:
            return refuse(f"{ARM} differs from the design run's spec: the holdout is not spent")
        if not args.smoke:
            gap = store_gap(s, span)
            if gap > VERDICT["max_missing_share"]:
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
    session_nets = session_rows(run_id)
    read = ledger(paths.results_dir() / "runs" / run_id)
    trades = read["rows"]
    days = sorted(session_nets)
    doc = {
        "licence": "derived from licensed vendor data: never commit or publish",
        "item": ITEM,
        "window": window,
        "span": list(span),
        "run_id": run_id,
        "spec_hashes": {ARM: ran_hash(report)},
        "refused_sessions": len(report.get("refused") or {}),
        "vix_fallback_sessions": report.get("vix_fallback_sessions"),
        "ledgers_unfinished": read["unfinished"],
    }
    if args.smoke:
        # A look at the sample, never a verdict, and counts only: no difference is computed on it.
        shows = smoke_shows(trades, days)
        doc.update(smoke=True, verdict="smoke", shows=shows)
        write(doc, Path(args.out) if args.out else result_path("smoke"))
        if not shows["ok"]:
            print(f"smoke failed: {shows}: the long run is not started", file=sys.stderr)
            return 1
        return 0

    cover = coverage(span, judged_days(days, read["unfinished"]), read["unreadable"])
    with core_progress.Reporter(f"item{ITEM}-{window}") as rep:
        rep.split("parts", [SYMBOL] * 3, unit="parts")
        moves = session_moves(s, days)
        rep.advance("parts", key=SYMBOL, current="moves")
        m = measures(trades, moves, span)
        block = {"measures": m, **judge(m, window, entered=bool(trades), cover=cover)}
        rep.advance("parts", key=SYMBOL, current="verdict")
        block["reported"] = reported(trades, prior_vix(days), days, session_nets)
        block["kit_bars_reported"] = kit_bars(trades, session_nets, rate_reader())
        rep.advance("parts", key=SYMBOL, current="reported")
    doc.update(
        coverage=cover,
        rule={**VERDICT, **WINDOW_RULE[window], "threshold": THRESHOLD, "step_points": STEP_POINTS},
        arms={ARM: block},
        verdict={ARM: block["verdict"]},
    )
    write(doc, Path(args.out) if args.out else result_path(window))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    p = sub.add_parser("study")
    p.add_argument("--window", choices=("design", "holdout"), default=None)
    p.add_argument("--smoke", action="store_true", help=f"the design rule over {SMOKE_SPAN}, never a verdict")
    p.add_argument("--from-run", default=None, help="read this stored run again; replays and spends nothing")
    p.add_argument("--workers", type=int, default=default_workers())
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
