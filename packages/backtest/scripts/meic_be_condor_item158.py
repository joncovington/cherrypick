"""Item 158: item 42's break-even condor `be` alone, read once from 2020 on the three bars.

The declaration is research/items/item158.md; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

    python packages/backtest/scripts/meic_be_condor_item158.py study --smoke
    python packages/backtest/scripts/meic_be_condor_item158.py study

One run of the backtest's own MEIC replay (`cherrypick.backtest.runner`, MEIC's own engine) over the
full set's 60 s SPX store (`SPX-60s-full.db`, 40 strikes each side, kept current), every complete
session from `SPEC["first_session"]` to its last. Nothing is planned or fetched.

**The arm, as declared.** `be` is item 42's: `be-hourly-1x` as research/breakeven-condor.md gives it,
item 41's `be10` with the 25-40-point wing search and credit equalized (`BE`, built from item 41's
script, one definition). No gate, no placebo, no `be10` beside it: item 42 judged those.

**The verdict.** The kit's bars (`RULE`) on `be`'s sessions, one observation a session it entered: its
net after fees, the capital its condors held that session summed (`(width - credit) x 100 x quantity`
each, as items 73 and 154 count it), the bill on that capital for a day. No delta bar: a condor is
entered near delta-neutral. A session the replay refused is skipped and counted: more than
`coverage.max_skipped_share` of the store's sessions is no verdict.

- `study`: the whole window, written to `{results}/results.json` as the kit's verdict block.
- `study --smoke`: the window's first weeks (`SPEC["smoke_through"]`), to `{results}/smoke.json`.
"""

from __future__ import annotations

import copy
import importlib.util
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

ITEM = 158

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, fixed by the declaration before any run. No delta bar: a condor is entered
#: near delta-neutral, so financing its delta is the bill the capital bar already charges.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 158, "max_ratio": 2.0},
    "delta": False,
    "splits": [],
    "coverage": {"max_skipped_share": 0.05},
}

#: The run, as the declaration states it in words.
SPEC = {
    "store_tag": "full",
    "first_session": "2020-01-03",
    "smoke_through": "2020-02-14",
    "rate_stale_days": 10,
}

ARM = "be"
#: Item 42's first session: the sessions before it are the part it never read, reported apart.
ITEM42_FROM = "2022-05-16"
JUDGED = (ARM,)

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`: the smoke first, so a
#: crash or an arm that judges no trades shows in minutes, not after the whole run.
CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------------------- the arm
def be_arm(be10: dict) -> dict:
    """Item 42's `be`: item 41's `be10` at the documented 25-40-point wings, credit equalized."""
    return {**be10, "wing_widths_by_symbol": {"SPX": [25, 30, 35, 40]}, "equalize_credit": True}


def study_registry(registry: dict, be10: dict) -> dict:
    """The machine's MEIC arm registry with `be` added. Refuses a `be10` that is not ungated, since
    the arm is declared without the stabilization gate."""
    if be10.get("stabilization_entry"):
        raise SystemExit("item 41's be10 now carries the stabilization gate: `be` is declared without it")
    profiles = dict(registry.get("profiles") or {})
    profiles[ARM] = be_arm(be10)
    return {**registry, "profiles": profiles}


def freeze_registry() -> Path:
    """The study's registry, written once beside its results: every later step replays the same arm."""
    path = common.out_dir(ITEM) / "meic.risk.json"
    if not path.is_file():
        registry = json.loads((home.config_dir() / "meic.risk.json").read_text(encoding="utf-8"))
        be10 = _load("meic_stabilization_item41").BE10
        write_text_atomic(path, json.dumps(study_registry(registry, be10), indent=1))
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
    """One runner run over the window (its first weeks on a smoke): `be`'s session rows, every entry's
    ledger row, and the sessions the store held and the ones the replay refused."""
    i72 = _load("meic_xsp_item72")

    from cherrypick.backtest import paths, runner

    os.environ["MEIC_RISK_CONFIG"] = str(freeze_registry())
    rep.split("replay", ["SPX"], unit="runs")
    report = runner.run(
        run_settings(),
        list(JUDGED),
        runner.ALL,
        module="meic",
        cadence=60,
        start=SPEC["first_session"],
        end=SPEC["smoke_through"] if smoke else None,
        log=lambda line: rep.note(str(line)[:200]),
    )
    rep.advance("replay", key="SPX", current="replayed")
    run_id = report["run_id"]
    sessions = i72.session_rows(run_id)
    refused = dict(report.get("refused") or {})
    stored = sorted(set(refused) | {d for rows in sessions.values() for d in rows})
    return {
        "run_id": run_id,
        "store": report.get("store"),
        "data_fingerprint": report.get("data_fingerprint"),
        "sessions": sessions,
        "ledger": i72.ledger_rows(paths.results_dir() / "runs" / run_id),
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


# --------------------------------------------------------------------------- the rows
def by_day(ledger: list[dict], arm: str = ARM) -> dict[str, list[dict]]:
    """`arm`'s entries by session, earliest first."""
    out: dict[str, list[dict]] = {}
    for r in ledger:
        if r.get("arm") == arm:
            out.setdefault(r.get("trade_date"), []).append(r)
    for held in out.values():
        held.sort(key=lambda r: r.get("entry_time") or "")
    return out


def session_bp(held: list[dict]) -> float:
    """The session's condors' buying power summed, `(width - credit) x 100 x quantity` each."""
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
        "condors": len(held),
        "credit": round(
            sum(100.0 * float(r.get("net_credit") or 0) * int(r.get("quantity") or 1) for r in held), 2
        ),
    }


def arm_rows(sessions: dict[str, dict], held: dict[str, list[dict]], rate) -> list[dict]:
    """The arm's observations: each session it entered. A session with no entry holds no capital and
    is not one."""
    return [row(day, sessions.get(day) or {}, held[day], rate) for day in sorted(held)]


def trades(inputs: RunInputs, conn, rep: core_progress.Reporter) -> common.Fills:
    """`be`'s observations from one run, and what is reported beside them."""
    if inputs.run is None:
        inputs.run = replay(inputs.smoke, rep)
    run = inputs.run
    rate = common.rate_reader(SPEC["rate_stale_days"])
    rows = arm_rows(run["sessions"].get(ARM, {}), by_day(run["ledger"]), rate)
    extra = {
        "coverage": {ARM: {"eligible": list(run["stored"]), "skipped": sorted(run["refused"])}},
        "refused": run["refused"],
        "run_id": run["run_id"],
        "vix_fallback_sessions": run.get("vix_fallback_sessions"),
    }
    return common.Fills(model={ARM: rows}, extra=extra)


def report(rows: list[dict]) -> dict:
    """What is reported beside the verdict, over the rows the verdict read."""
    bp = [r["bp"] for r in rows]
    return {
        "n": len(rows),
        "net": round(sum(r["net"] for r in rows), 2),
        "fees": round(sum(r.get("cost", 0.0) for r in rows), 2),
        "median_bp": statistics.median(bp) if bp else None,
        "condors": sum(r.get("condors", 0) for r in rows),
        "worst_session": min((r["net"] for r in rows), default=None),
    }


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The kit's verdict block on RULE with the arm's one-line `why`, the shape the queue records a
    verdict from (`cherrypick.core.studyresult`), and what is reported beside."""
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": common.LICENSE, "item": ITEM, **block}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    rows = arms.get(ARM) or []
    doc["beside"] = {
        "item42_unread": report([r for r in rows if r["date"] < ITEM42_FROM]),
        "item42_read": report([r for r in rows if r["date"] >= ITEM42_FROM]),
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
