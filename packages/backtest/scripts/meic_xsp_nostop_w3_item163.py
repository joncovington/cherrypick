"""Item 163: MEIC's live window on XSP with no stop and 3-point wings, held to the close, from 2020.

The declaration is research/items/item163.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

    python packages/backtest/scripts/meic_xsp_nostop_w3_item163.py study --smoke
    python packages/backtest/scripts/meic_xsp_nostop_w3_item163.py study

One run of the backtest's own MEIC replay (`cherrypick.backtest.runner`, MEIC's own engine) over XSP's
wide 60 s store, every session it holds from 2020-01-03. Nothing is planned or fetched.

**The arms, as declared.** Each is the registry's `pm-200` (16 delta, its credit floor and call-delta
ceilings) entering 14:00-14:30, one condor a session, on XSP:

- `none-w3`, **judged**: 3-point wings, no stop (`per_side_stop_management` off), held to the close.
- `none-w4`, reported: the same at 4 points, item 72's one holdout passer.
- `s20-w1`, reported: item 72's reference, live's rule on XSP (1 point, 2x stop resting at the broker).
- `control`, which the runner requires, pointed at XSP; never read.

**The verdict** is the kit's (`RULE`) on `none-w3`: one observation is one session the arm entered, its
net over the buying power its condor held, less the bill for a day. Capital and tail bars, no delta
bar, one read. An arm with more than `coverage.max_skipped_share` of the stored sessions refused by
the replay is no verdict. The script refuses to run if the judged width could lose more than the
owner's per-trade cap.

- `study`: the whole window, written to `{results}/results.json` as the kit's verdict block.
- `study --smoke`: the store's first `SPEC["smoke_days"]` calendar days from its first complete
  session in the window, to `{results}/smoke.json`.
"""

from __future__ import annotations

import copy
import datetime as dt
import json
import os
import sqlite3
import statistics
import sys
from pathlib import Path

from cherrypick.core import home
from cherrypick.core import progress as core_progress
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import cli, common
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run

ITEM = 163

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, fixed by the declaration before any run. No delta bar: a condor is entered
#: near delta-neutral, so financing its delta is the bill the capital bar already charges. One judged
#: arm, so no Holm step.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 163, "max_ratio": 2.0},
    "delta": False,
    "splits": [],
    "coverage": {"max_skipped_share": 0.05},
}

#: The run, as the declaration states it in words.
SPEC = {
    "base_arm": "pm-200",
    "symbol": "XSP",
    "store_tag": "wide",
    "first_session": "2020-01-03",
    "smoke_days": 42,
    "window": ("14:00", "14:30"),
    #: The owner's per-trade loss cap for a credit spread (dollars, one condor at one contract).
    "max_loss_cap": 350.0,
    #: Live's stop rests at the broker (`live.resting_stop`, limit a tenth above the trigger).
    "resting": {"stop_resting": True, "stop_resting_limit_frac": 0.1},
    "rate_stale_days": 10,
}

JUDGED = "none-w3"
#: Every study arm the runner replays: (wing points, stop as a multiple of the whole credit, or None).
ARMS: dict[str, tuple[int, float | None]] = {
    JUDGED: (3, None),
    "none-w4": (4, None),
    "s20-w1": (1, 2.0),
}
REPORTED = tuple(a for a in ARMS if a != JUDGED)

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`: the smoke first, so a
#: crash or an arm that judges no trades shows in minutes, not after the whole run.
CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)


# --------------------------------------------------------------------------- the arms
def check_cap(arms: dict[str, tuple[int, float | None]] = ARMS) -> None:
    """Refuse when the judged arm's wing could lose more than the owner's cap: held to the close with
    no stop, its worst case is the whole width (the credit it takes in is not counted on)."""
    width = arms[JUDGED][0]
    if width * 100 > SPEC["max_loss_cap"]:
        raise SystemExit(f"{JUDGED} at {width} points can lose ${width * 100}, over the declared cap")


def arm_params(live: dict, width: int, stop: float | None) -> dict:
    """One arm: live's rule at `width` points with `stop`'s rule (None: held to the close)."""
    p = {**live, "wing_width_points": width}
    for k in SPEC["resting"]:
        p.pop(k, None)
    if stop is None:
        p["per_side_stop_management"] = False
    else:
        p.update(per_side_stop_management=True, stop_trigger_ratio=stop, **SPEC["resting"])
    return p


def study_registry(registry: dict) -> dict:
    """The machine's MEIC arm registry with this study's arms added, each built on `pm-200` and pointed
    at XSP, and `control` pointed at XSP so the runner's paired arm can trade it. Refuses when
    `pm-200` is no longer the rule the arms are declared on."""
    check_cap()
    profiles = dict(registry.get("profiles") or {})
    base = profiles.get(SPEC["base_arm"])
    if not isinstance(base, dict):
        raise SystemExit(f"the MEIC registry has no {SPEC['base_arm']!r} arm to build on")
    live = {k: v for k, v in base.items() if not k.startswith("_")}
    if float(live.get("stop_trigger_ratio", 0)) != 2.0 or not live.get("per_side_stop_management"):
        raise SystemExit(f"{SPEC['base_arm']!r} no longer stops at 2.0x a side: the arms are declared on it")
    if float(live.get("min_credit_pct_of_width") or 0) <= 0:
        raise SystemExit(f"{SPEC['base_arm']!r} has no credit floor: the arms are declared with it on")
    live.update(
        enabled=True,
        paper_entry_window_start=SPEC["window"][0],
        entry_window_end=SPEC["window"][1],
        daily_ic_trade_target=1,
        symbols=[SPEC["symbol"]],
    )
    for name, (width, stop) in ARMS.items():
        profiles[name] = arm_params(live, width, stop)
    control = profiles.get("control")
    if isinstance(control, dict):
        profiles["control"] = {**control, "symbols": [SPEC["symbol"]]}
    return {**registry, "profiles": profiles}


def freeze_registry() -> Path:
    """The study's registry, written once beside its results: every later step replays the same arms."""
    path = common.out_dir(ITEM) / "meic.risk.json"
    if not path.is_file():
        registry = json.loads((home.config_dir() / "meic.risk.json").read_text(encoding="utf-8"))
        write_text_atomic(path, json.dumps(study_registry(registry), indent=1))
    return path


def run_settings() -> dict:
    """The backtest settings for the run: XSP's wide store, its history from 2020."""
    from cherrypick.backtest import settings as bsettings
    from cherrypick.backtest import store

    s = store.tagged(copy.deepcopy(bsettings.load(None)), SPEC["store_tag"])
    s["windows"]["design"][0] = SPEC["first_session"]
    return s


def smoke_end(first_complete: str | None) -> str | None:
    """The smoke's last day: `smoke_days` calendar days from the store's first complete session in the
    window. XSP's same-day expiries begin after 2020, so a span fixed from 2020-01-03 could hold none."""
    if first_complete is None:
        return None
    start = max(first_complete, SPEC["first_session"])
    return (dt.date.fromisoformat(start) + dt.timedelta(days=SPEC["smoke_days"])).isoformat()


# --------------------------------------------------------------------------- the replay
def first_complete_session(settings: dict) -> str | None:
    from cherrypick.backtest import store

    conn = store.connect(settings, SPEC["symbol"])
    try:
        span = store.coverage(conn, SPEC["symbol"]).get("span")
    finally:
        conn.close()
    return span[0] if span else None


def replay(smoke: bool, rep: core_progress.Reporter) -> dict:
    """One runner run over the window (its first weeks on a smoke): each replayed arm's session rows,
    every entry's ledger row, the sessions the store held and the ones the replay refused."""
    sys.path.insert(0, str(Path(__file__).parent))
    from meic_xsp_item72 import ledger_rows, session_rows

    from cherrypick.backtest import paths, runner

    os.environ["MEIC_RISK_CONFIG"] = str(freeze_registry())
    settings = run_settings()
    symbol = SPEC["symbol"]
    rep.split("replay", [symbol], unit="runs")
    report = runner.run(
        settings,
        list(ARMS),
        runner.ALL,
        module="meic",
        symbol=symbol,
        cadence=60,
        start=SPEC["first_session"],
        end=smoke_end(first_complete_session(settings)) if smoke else None,
        log=lambda line: rep.note(str(line)[:200]),
    )
    rep.advance("replay", key=symbol, current="replayed")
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


def row(day: str, session: dict, held: list[dict], rate) -> dict:
    """One observation: a session the arm entered, in the kit's fields."""
    bp = sum(
        (float(r.get("wing_width") or 0) - float(r.get("net_credit") or 0))
        * 100
        * int(r.get("quantity") or 1)
        for r in held
    )
    return {
        "date": day,
        "net": float(session.get("net") or 0.0),
        "cost": float(session.get("fees") or 0.0),
        "bp": round(bp, 2),
        "days": 1,
        "rate": rate(day),
    }


def arm_rows(sessions: dict[str, dict], held: dict[str, list[dict]], rate) -> list[dict]:
    """A replayed arm's observations: each session it entered. A session with no entry holds no
    capital and is not one."""
    return [row(day, sessions.get(day) or {}, held[day], rate) for day in sorted(held) if held[day]]


def trades(inputs: RunInputs, conn, rep: core_progress.Reporter) -> common.Fills:
    """The judged arm's observations from one run, the reported arms beside them."""
    if inputs.run is None:
        inputs.run = replay(inputs.smoke, rep)
    run = inputs.run
    rate = common.rate_reader(SPEC["rate_stale_days"])
    held = by_arm_day(run["ledger"])
    rep.split("arms", list(ARMS), unit="arms")
    rows: dict[str, list[dict]] = {}
    for name in ARMS:
        rows[name] = arm_rows(run["sessions"].get(name, {}), held.get(name, {}), rate)
        rep.advance("arms", key=name, current=name)
    extra = {
        "coverage": {JUDGED: {"eligible": list(run["stored"]), "skipped": sorted(run["refused"])}},
        "beside": {a: rows[a] for a in REPORTED},
        "refused": run["refused"],
        "run_id": run["run_id"],
        "vix_fallback_sessions": run.get("vix_fallback_sessions"),
    }
    return common.Fills(model={JUDGED: rows[JUDGED]}, extra=extra)


# --------------------------------------------------------------------------- the result
def report(rows: list[dict]) -> dict:
    """What is reported beside the verdict for one arm, over the rows its verdict read."""
    bp = [r["bp"] for r in rows]
    nets = [r["net"] for r in rows]
    net = sum(nets)
    return {
        "n": len(rows),
        "net": round(net, 2),
        "worst_session": min(nets) if nets else None,
        "median_bp": statistics.median(bp) if bp else None,
        "max_bp": max(bp) if bp else None,
        "net_over_bp": round(net / sum(bp), 5) if bp and sum(bp) > 0 else None,
        "fees": round(sum(r.get("cost", 0.0) for r in rows), 2),
    }


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The kit's verdict block judged by RULE with the arm's one-line `why`, the shape the queue
    records a verdict from (`cherrypick.core.studyresult`), and what is reported beside it."""
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": common.LICENSE, "item": ITEM, **block}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    beside = {
        a: {"reported": "never judged", **report(rows)} for a, rows in (extra.get("beside") or {}).items()
    }
    doc["beside"] = {
        **beside,
        "max_loss_cap": SPEC["max_loss_cap"],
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
