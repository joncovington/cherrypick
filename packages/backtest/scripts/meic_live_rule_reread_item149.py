"""Item 149: MEIC's live rule from 2020 on the three bars, with its four open variants.

The declaration is research/items/item149.md; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

    python packages/backtest/scripts/meic_live_rule_reread_item149.py study --smoke
    python packages/backtest/scripts/meic_live_rule_reread_item149.py study

One run of the backtest's own MEIC replay (`cherrypick.backtest.runner`, MEIC's own engine) over the
full set's 60 s SPX store, every complete session from 2020-01-03. Nothing is planned or fetched.

**The arms, as declared.** Each is the registry's `pm-200` entering 14:00-14:30, entries at least ten
minutes apart, its 2x per-side stop resting at the broker's model. `live` takes one condor a session
and `n3` three. `floor` is `live` with the short call at least 0.35% above spot and the short put at
least 0.30% below. `f15` and `f20` are composed, as item 56 composed them, from the replayed entries
of `live` and of live's rule at 15 and 20 wide (`g15`, `g20`): in each session, the width whose first
passing tick comes first, the wide one on a tie. `d12` and `d20` (live at 12 and 20 delta) are
replayed and reported, never judged.

**The verdict** is the kit's (`RULE`): one observation is one session the arm entered, its net over
the buying power its condors held, less the bill for a day. Capital with Holm across the five judged
arms, tail, no delta bar. An arm with more than `coverage.max_skipped_share` of the stored sessions
refused by the replay is no verdict.

- `study`: the whole window, written to `{results}/results.json` as the kit's verdict block.
- `study --smoke`: the window's first weeks (`SPEC["smoke_through"]`), to `{results}/smoke.json`.
"""

from __future__ import annotations

import copy
import json
import os
import sqlite3
import statistics
import sys
from datetime import date
from pathlib import Path

from cherrypick.core import calendar as cal
from cherrypick.core import home, robustness
from cherrypick.core import progress as core_progress
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import cli, common
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run

ITEM = 149

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = (
    {"on": "2026-12-15", "what": "core's calendar holds scheduled FOMC decision days from 2000, so "
     "MEIC's FOMC blackout and post-blackout gate fire on decision days before 2025 that read as "
     "unknown, and the replay's entries on those days change", "why": "a reproduce run moved the "
     "f15 and f20 counts and bars; MEIC's paper.py gate is the only FOMC read in the replay",
     "decided": "user", "before_read": False},
)  # fmt: skip

#: The pass rule as data, fixed by the declaration before any run. No delta bar: a condor is entered
#: near delta-neutral, so financing its delta is the bill the capital bar already charges.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 149, "max_ratio": 2.0},
    "delta": False,
    "splits": [],
    "holm": {"alpha": 0.05, "bars": ["capital"]},
    "coverage": {"max_skipped_share": 0.05},
}

#: The run, as the declaration states it in words.
SPEC = {
    "base_arm": "pm-200",
    "store_tag": "full",
    "first_session": "2020-01-03",
    "smoke_through": "2020-02-14",
    "window": ("14:00", "14:30"),
    "spacing_minutes": 10,
    #: Live's stop rests at the broker (`live.resting_stop`, limit a tenth above the trigger).
    "resting": {"stop_resting": True, "stop_resting_limit_frac": 0.1},
    #: Live's floors until 2026-10-15, the two keys `floor` changes and nothing else.
    "floors": {"min_call_otm_pct": 0.0035, "min_put_otm_pct": 0.003},
    #: pm-200's own floors are off in all but name; `live` must hold them at or under this.
    "base_floor_max": 0.0001,
    #: The part items 23, 43, 50, 56, 73, 84 and 111 read for these arms; the rest is unread.
    "read_before": ("2022-05-16", "2026-10-12"),
    "worst_sessions": 20,
    "rate_stale_days": 10,
}

LIVE = "live"
#: Each composed arm, the replayed wide arm it takes when that width qualifies first, and the width.
FALLBACK = {"f15": ("g15", 15), "f20": ("g20", 20)}
#: The reported neighbors: live at another short delta, nothing else changed.
NEIGHBORS = {"d12": 0.12, "d20": 0.20}
#: The arms the verdict reads, in the order results list them.
JUDGED = (LIVE, "n3", "f15", "f20", "floor")
#: Every arm the runner replays.
REPLAYED = (LIVE, "n3", "g15", "g20", "floor", *NEIGHBORS)

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`: the smoke first, so a
#: crash or an arm that judges no trades shows in minutes, not after the whole run.
CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)


# --------------------------------------------------------------------------- the arms
def study_registry(registry: dict) -> dict:
    """The machine's MEIC arm registry with this study's arms added, each built on `pm-200`. Refuses
    when `pm-200` is no longer the rule the arms are declared on."""
    profiles = dict(registry.get("profiles") or {})
    base = profiles.get(SPEC["base_arm"])
    if not isinstance(base, dict):
        raise SystemExit(f"the MEIC registry has no {SPEC['base_arm']!r} arm to build on")
    live = {k: v for k, v in base.items() if not k.startswith("_")}
    if float(live.get("stop_trigger_ratio", 0)) != 2.0 or not live.get("per_side_stop_management"):
        raise SystemExit(f"{SPEC['base_arm']!r} no longer stops at 2.0x a side: the arms are declared on it")
    if (live.get("overlap_scope") or "none") != "none":
        raise SystemExit(f"{SPEC['base_arm']!r} now blocks overlap: n3 would no longer be three condors")
    for key in SPEC["floors"]:
        if float(live.get(key, 0)) > SPEC["base_floor_max"]:
            raise SystemExit(f"{SPEC['base_arm']!r} now carries {key}: `live` would not be live's rule")
    live.update(
        enabled=True,
        paper_entry_window_start=SPEC["window"][0],
        entry_window_end=SPEC["window"][1],
        stagger_entries=True,
        min_minutes_between_entries=SPEC["spacing_minutes"],
        daily_ic_trade_target=1,
        **SPEC["resting"],
    )
    profiles[LIVE] = live
    profiles["n3"] = {**live, "daily_ic_trade_target": 3}
    profiles["floor"] = {**live, **SPEC["floors"]}
    for _, (wide, width) in FALLBACK.items():
        profiles[wide] = {**live, "wing_width_points": width}
    for name, delta in NEIGHBORS.items():
        profiles[name] = {**live, "short_delta_target": delta}
    return {**registry, "profiles": profiles}


def freeze_registry() -> Path:
    """The study's registry, written once beside its results: every later step replays the same arms."""
    path = common.out_dir(ITEM) / "meic.risk.json"
    if not path.is_file():
        registry = json.loads((home.config_dir() / "meic.risk.json").read_text(encoding="utf-8"))
        write_text_atomic(path, json.dumps(study_registry(registry), indent=1))
    return path


def run_settings() -> dict:
    """The backtest settings for the run: the full set's store, its history from 2020."""
    from cherrypick.backtest import settings as bsettings

    s = copy.deepcopy(bsettings.load(None))
    s["store"]["tag"] = SPEC["store_tag"]
    s["windows"]["design"][0] = SPEC["first_session"]
    return s


# --------------------------------------------------------------------------- the replay
def replay(smoke: bool, rep: core_progress.Reporter) -> dict:
    """One runner run over the window (its first weeks on a smoke): each replayed arm's session rows,
    every entry's ledger row, the sessions the store held and the ones the replay refused."""
    sys.path.insert(0, str(Path(__file__).parent))
    from meic_xsp_item72 import ledger_rows, session_rows

    from cherrypick.backtest import paths, runner

    os.environ["MEIC_RISK_CONFIG"] = str(freeze_registry())
    rep.split("replay", ["SPX"], unit="runs")
    report = runner.run(
        run_settings(),
        list(REPLAYED),
        runner.ALL,
        module="meic",
        cadence=60,
        start=SPEC["first_session"],
        end=SPEC["smoke_through"] if smoke else None,
        log=lambda line: rep.note(str(line)[:200]),
    )
    rep.advance("replay", key="SPX", current="replayed")
    run_id = report["run_id"]
    sessions = session_rows(run_id)
    refused = dict(report.get("refused") or {})
    stored = sorted(set(refused) | {d for rows in sessions.values() for d in rows})
    return {
        "run_id": run_id,
        "store": report.get("store"),
        "data_fingerprint": report.get("data_fingerprint"),
        "sessions": sessions,
        "ledger": ledger_rows(paths.results_dir() / "runs" / run_id),
        "stored": stored,
        "refused": refused,
        "vix_fallback_sessions": report.get("vix_fallback_sessions"),
    }


class RunInputs:
    """What the kit's step holds for a runner study: the run once replayed (`run`; a test sets it,
    and then nothing is replayed) and what the result's `inputs` records of it."""

    def __init__(self, smoke: bool, run: dict | None = None):
        self.smoke = smoke
        self.run = run

    def fingerprint(self, conn=None) -> dict:
        run = self.run or {}
        return {
            "store": run.get("store"),
            "run_id": run.get("run_id"),
            "data_fingerprint": run.get("data_fingerprint"),
            "sessions": len(run.get("stored") or []),
        }


class RunSource:
    """The kit's source for a study the runner reads the store for: nothing planned, and no store
    connection of its own (the step closes the empty one it is handed)."""

    plan = None

    def open(self, results: Path, smoke: bool) -> tuple[RunInputs, sqlite3.Connection]:
        return RunInputs(smoke), sqlite3.connect(":memory:")


# --------------------------------------------------------------------------- sessions to rows
def by_arm_day(ledger: list[dict]) -> dict[str, dict[str, list[dict]]]:
    """Every entry by arm and session, earliest first."""
    out: dict[str, dict[str, list[dict]]] = {}
    for r in ledger:
        out.setdefault(r.get("arm"), {}).setdefault(r.get("trade_date"), []).append(r)
    for days in out.values():
        for held in days.values():
            held.sort(key=lambda r: r.get("entry_time") or "")
    return out


def session_bp(held: list[dict]) -> float:
    """The session's condors' buying power summed, `(width - credit) x 100 x quantity` each (item 73's)."""
    return round(
        sum(
            (float(r.get("wing_width") or 0) - float(r.get("net_credit") or 0))
            * 100
            * int(r.get("quantity") or 1)
            for r in held
        ),
        2,
    )


def row(day: str, session: dict, held: list[dict], rate) -> dict:
    """One observation: a session the arm entered, in the kit's fields."""
    return {
        "date": day,
        "net": float(session.get("net") or 0.0),
        "cost": float(session.get("fees") or 0.0),
        "bp": session_bp(held),
        "days": 1,
        "rate": rate(day),
        "credit": round(
            sum(100.0 * float(r.get("net_credit") or 0) * int(r.get("quantity") or 1) for r in held), 2
        ),
    }


def arm_rows(sessions: dict[str, dict], held: dict[str, list[dict]], rate) -> list[dict]:
    """A replayed arm's observations: each session it entered. A session with no entry holds no
    capital and is not one."""
    return [row(day, sessions.get(day) or {}, held[day], rate) for day in sorted(held) if held[day]]


def took(wide: dict[str, list[dict]], base: dict[str, list[dict]]) -> dict[str, str]:
    """Which width the fallback rule takes each session: "wide" when the wide arm's entry came first
    or at the same tick, "base" when live's came first, by the two entry times alone. Refuses a
    session either arm entered twice: the composition assumes one entry a session."""
    out = {}
    for day in sorted(set(wide) | set(base)):
        w, b = wide.get(day) or [], base.get(day) or []
        if len(w) > 1 or len(b) > 1:
            raise SystemExit(f"an arm entered twice on {day}: the fallback assumes one entry a session")
        w_at = w[0].get("entry_time") if w else None
        b_at = b[0].get("entry_time") if b else None
        if w_at is not None and (b_at is None or w_at <= b_at):
            out[day] = "wide"
        elif b_at is not None:
            out[day] = "base"
    return out


def fallback_rows(run: dict, held: dict, wide_arm: str, rate) -> tuple[list[dict], dict]:
    """A composed arm's observations and how it split."""
    choice = took(held.get(wide_arm, {}), held.get(LIVE, {}))
    rows = []
    for day, which in choice.items():
        arm = wide_arm if which == "wide" else LIVE
        rows.append(row(day, run["sessions"].get(arm, {}).get(day) or {}, held[arm][day], rate))
    split = {
        "took_wide": sum(w == "wide" for w in choice.values()),
        "took_base": sum(w == "base" for w in choice.values()),
        "no_entry": len(run["stored"]) - len(run["refused"]) - len(choice),
    }
    return rows, split


def trades(inputs: RunInputs, conn, rep: core_progress.Reporter) -> common.Fills:
    """Each judged arm's observations from one run, and what is reported beside them."""
    if inputs.run is None:
        inputs.run = replay(inputs.smoke, rep)
    run = inputs.run
    rate = common.rate_reader(SPEC["rate_stale_days"])
    held = by_arm_day(run["ledger"])
    arms: dict[str, list[dict]] = {}
    splits = {}
    names = [*REPLAYED, *FALLBACK]
    rep.split("arms", names, unit="arms")
    for name in REPLAYED:
        arms[name] = arm_rows(run["sessions"].get(name, {}), held.get(name, {}), rate)
        rep.advance("arms", key=name, current=name)
    for name, (wide_arm, _) in FALLBACK.items():
        arms[name], splits[name] = fallback_rows(run, held, wide_arm, rate)
        rep.advance("arms", key=name, current=name)
    eligible = [d for d in run["stored"]]
    skipped = sorted(run["refused"])
    extra = {
        "coverage": {a: {"eligible": eligible, "skipped": skipped} for a in JUDGED},
        "neighbors": {a: arms[a] for a in NEIGHBORS},
        "wing_split": splits,
        "refused": run["refused"],
        "run_id": run["run_id"],
        "vix_fallback_sessions": run.get("vix_fallback_sessions"),
    }
    return common.Fills(model={a: arms[a] for a in JUDGED}, extra=extra)


# --------------------------------------------------------------------------- reported beside
def unread(day: str) -> bool:
    """Whether no earlier study read this session for these arms."""
    lo, hi = SPEC["read_before"]
    return day < lo or day > hi


def part_line(rows: list[dict]) -> dict:
    """One part's line: sessions entered, net, and the mean return over bills with its t."""
    xs = kit_rule.session_excess(rows) if rows else []
    sd = statistics.stdev(xs) if len(xs) > 1 else None
    mean = statistics.fmean(xs) if xs else None
    return {
        "n": len(rows),
        "net": round(sum(r["net"] for r in rows), 2),
        "mean_excess": mean,
        "t": (mean / (sd / len(xs) ** 0.5)) if sd else None,
    }


def fomc_line(rows: list[dict]) -> dict:
    """How many of the arm's worst sessions fall on scheduled FOMC decision days, beside the share of
    all its sessions that do. Sessions in a year whose decision days are not bundled are left out."""
    known = [r for r in rows if cal.fomc_year_known(int(r["date"][:4]))]
    on = [r for r in known if cal.is_fomc_day(date.fromisoformat(r["date"]))]
    worst = sorted(known, key=lambda r: r["net"])[: SPEC["worst_sessions"]]
    return {
        "sessions": len(known),
        "on_decision_days": len(on),
        "worst": len(worst),
        "worst_on_decision_days": sum(1 for r in worst if cal.is_fomc_day(date.fromisoformat(r["date"]))),
    }


def report(rows: list[dict]) -> dict:
    """What is reported beside the verdict for one arm, over the rows its verdict read."""
    bp = [r["bp"] for r in rows]
    return {
        "n": len(rows),
        "net": round(sum(r["net"] for r in rows), 2),
        "median_bp": statistics.median(bp) if bp else None,
        "largest_bp": max(bp) if bp else None,
        "unread_part": part_line([r for r in rows if unread(r["date"])]),
        "read_part": part_line([r for r in rows if not unread(r["date"])]),
        "planned_mde": robustness.planned_mde(kit_rule.session_excess(rows), len(rows), paired=False)
        if len(rows) > 1
        else None,
    }


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The kit's verdict block judged by RULE with each arm's one-line `why`, the shape the queue
    records a verdict from (`cherrypick.core.studyresult`), and what the declaration reports beside."""
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": common.LICENSE, "item": ITEM, **block}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    doc["beside"] = {
        "read_before": list(SPEC["read_before"]),
        "neighbors": {
            a: {
                "reported": "never judged",
                **report(rows),
                "bars": kit_rule.judge_part(RULE, rows, RULE["min_n"]),
            }
            for a, rows in (extra.get("neighbors") or {}).items()
        },
        "fomc": fomc_line(arms[LIVE]) if LIVE in arms else None,
        "wing_split": extra.get("wing_split"),
        "refused": extra.get("refused"),
        "run_id": extra.get("run_id"),
        "vix_fallback_sessions": extra.get("vix_fallback_sessions"),
    }
    return doc


def main(argv: list[str] | None = None) -> int:
    """`study` (`--smoke`, `--out`), run by the kit (`common.step`): the progress file, the rows beside
    the result (`trades.jsonl`) and the result, a smoke marked."""
    args = cli.parse(argv, plan=False, description=__doc__.split("\n\n")[0])
    return common.step(args, ITEM, RunSource(), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
