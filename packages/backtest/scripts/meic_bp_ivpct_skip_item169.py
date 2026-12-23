"""Item 169: MEIC's bp-10k paper arm skipping sessions that open at a high IV percentile.

The declaration is research/items/item169.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

    python packages/backtest/scripts/meic_bp_ivpct_skip_item169.py study --smoke
    python packages/backtest/scripts/meic_bp_ivpct_skip_item169.py study

One run of the backtest's own MEIC replay (`cherrypick.backtest.runner`, MEIC's own engine) over the
full set's 60 s SPX store, every complete session from 2020-01-03. Nothing is planned or fetched.

**The arms, as declared.** `bp-5k`, `bp-10k` and `bp-25k` are the machine's registry arms as they
stand, refused if they no longer hold to expiry, trade SPX only between 10:00 and 14:30 or carry
their declared buying-power caps. Each condor expires on the day it is entered, so nothing an arm does
on one session reaches the next: an arm that skips a session is the replayed arm with that session
left out, exactly.

**The gate.** A session's IV percentile is the share of the 252 VIX closes before it that sit strictly
below its VIX open (Cboe's daily file; the open, or the close where the open is missing, as MEIC's
replay reads it). A session at or above `GATE["skip_at_or_above"]` is skipped whole. It is known at the
open, before the 10:00 window.

**The verdict** is on `skip-bp-10k` only; both must hold:

- the kit's (`RULE`): one observation is one session the arm entered, its net over the buying power its
  condors held, less the bill for a day. Capital and tail, no delta bar. An arm with more than
  `coverage.max_skipped_share` of the stored sessions refused by the replay is no verdict.
- the gate's (`GATE`): over the sessions `bp-10k` entered and the gate skips, its mean net below zero
  at a one-sided t of `t_bar` or more, and below zero in each half either side of `halves`. Fewer than
  `min_skipped` such sessions, or `min_skipped_per_half` in either half, is no verdict.

`bp-5k` and `bp-25k` are skipped the same way and reported beside it, never judged: the three trade
the same sessions, so they are one observation.

- `study`: the whole window, written to `{results}/results.json` as the kit's verdict block.
- `study --smoke`: the window's first weeks (`SPEC["smoke_through"]`), to `{results}/smoke.json`.
"""

from __future__ import annotations

import copy
import csv
import json
import math
import os
import sqlite3
import statistics
import sys
from datetime import datetime
from pathlib import Path

from cherrypick.core import home, robustness, volindex
from cherrypick.core import progress as core_progress
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import bands as kit_bands
from cherrypick.backtest.study import checks as ck
from cherrypick.backtest.study import cli, common
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run

ITEM = 169

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The kit's bars on the judged arm, one read over the whole window.
RULE = {
    "t_bar": 2.0,
    "min_n": 200,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 169, "max_ratio": 2.0},
    "delta": False,
    "splits": [],
    "coverage": {"max_skipped_share": 0.05},
}

#: The gate's own question, fixed by the declaration before any run.
GATE = {
    "skip_at_or_above": 0.75,
    "lookback": 252,
    "neighbours": [0.65, 0.85],  # reported only
    "t_bar": 2.0,
    "halves": "2023-07-01",  # the halves items 160 and 168 cut this store at
    "min_skipped_per_half": 30,
    "min_skipped": 100,
    "paper_from": "2026-09-29",  # the bp arms' first paper session; the window runs on past it
}

SPEC = {
    "store_tag": "full",
    "first_session": "2020-01-03",
    "smoke_through": "2020-02-14",
    "window": ("10:00", "14:30"),
    "caps": {"bp-5k": 5000, "bp-10k": 10000, "bp-25k": 25000},
    "rate_stale_days": 10,
}

BASES = tuple(SPEC["caps"])
JUDGED = "skip-bp-10k"
JUDGED_BASE = "bp-10k"
REPLAYED = BASES

CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)


def study_registry(registry: dict) -> dict:
    """The machine's MEIC arm registry, refused when a bp arm no longer is the arm this study is
    declared on. The arms are replayed as they stand; nothing is added."""
    profiles = registry.get("profiles") or {}
    for name, cap in SPEC["caps"].items():
        arm = profiles.get(name)
        if not isinstance(arm, dict):
            raise SystemExit(f"the MEIC registry has no {name!r} arm")
        if arm.get("per_side_stop_management"):
            raise SystemExit(f"{name!r} now stops a side: the study is declared on arms held to expiry")
        if float(arm.get("max_open_bp_dollars") or 0) != cap:
            raise SystemExit(f"{name!r} is no longer capped at {cap}")
        if list(arm.get("symbols") or []) != ["SPX"]:
            raise SystemExit(f"{name!r} no longer trades SPX alone")
        window = (arm.get("paper_entry_window_start"), arm.get("entry_window_end"))
        if window != SPEC["window"]:
            raise SystemExit(f"{name!r} enters {window}, not {SPEC['window']}")
    return registry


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


# --------------------------------------------------------------------------- the gate's input
def vix_opens(folder: Path | None = None) -> dict[str, float]:
    """VIX's opens by ISO session from Cboe's daily file (`volindex.path`), the close where the open is
    missing or zero, as MEIC's replay reads them. Empty when the file is absent."""
    p = volindex.path("VIX", folder)
    if not p.exists():
        return {}
    out: dict[str, float] = {}
    with p.open(newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            try:
                day = datetime.strptime(row["DATE"].strip(), "%m/%d/%Y").date().isoformat()
                close = float(row.get("CLOSE") or 0)
                opened = float(row.get("OPEN") or 0) or close
            except (KeyError, ValueError):
                continue
            if opened > 0:
                out[day] = opened
    return dict(sorted(out.items()))


def iv_pct(day: str, opens: dict[str, float], closes: dict[str, float], lookback: int) -> float | None:
    """The share of the `lookback` closes before `day` strictly below its open. None without the open
    or with fewer closes than `lookback`."""
    value = opens.get(day)
    prior = volindex.before(closes, day, lookback)
    if value is None or len(prior) < lookback:
        return None
    return sum(1 for c in prior if c < value) / len(prior)


def skipped_days(pct: dict[str, float | None], at_or_above: float) -> set[str]:
    """The sessions the gate skips. A session without a percentile is kept."""
    return {d for d, p in pct.items() if p is not None and p >= at_or_above}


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


def trades(
    inputs: RunInputs,
    conn,
    rep: core_progress.Reporter,
    vix: dict[str, float] | None = None,
    opens: dict[str, float] | None = None,
) -> common.Fills:
    """The judged arm's observations from one run, and what is reported beside them."""
    if inputs.run is None:
        inputs.run = replay(inputs.smoke, rep)
    run = inputs.run
    rate = common.rate_reader(SPEC["rate_stale_days"])
    held = by_arm_day(run["ledger"])
    closes = volindex.closes("VIX") if vix is None else dict(vix)
    opens = vix_opens() if opens is None else dict(opens)
    rep.split("sessions", ["SPX"], unit="days")
    pct = {}
    for d in run["stored"]:
        pct[d] = iv_pct(d, opens, closes, GATE["lookback"])
        rep.advance("sessions", key="SPX", current=d)
    skip = skipped_days(pct, GATE["skip_at_or_above"])
    rep.split("arms", list(BASES), unit="arms")
    base_rows: dict[str, list[dict]] = {}
    for name in BASES:
        base_rows[name] = arm_rows(run["sessions"].get(name, {}), held.get(name, {}), rate)
        rep.advance("arms", key=name, current=name)
    gated = {f"skip-{a}": [r for r in rows if r["date"] not in skip] for a, rows in base_rows.items()}
    eligible, refused = list(run["stored"]), sorted(run["refused"])
    extra = {
        "coverage": {JUDGED: {"eligible": eligible, "skipped": refused}},
        "base": base_rows,
        "gated_beside": {a: rows for a, rows in gated.items() if a != JUDGED},
        "iv_pct": pct,
        "vix_prior": kit_bands.prior_closes(closes, set(run["stored"])),
        "refused": run["refused"],
        "run_id": run["run_id"],
        "vix_fallback_sessions": run.get("vix_fallback_sessions"),
    }
    return common.Fills(model={JUDGED: gated[JUDGED]}, extra=extra)


# --------------------------------------------------------------------------- the gate's question
def mean_t(values: list[float]) -> dict:
    """Count, mean and t of `values` against zero."""
    if len(values) < 2:
        return {"n": len(values), "mean": statistics.fmean(values) if values else None, "t": None}
    mean, sd = statistics.fmean(values), statistics.stdev(values)
    return {"n": len(values), "mean": mean, "t": mean / (sd / math.sqrt(len(values))) if sd > 0 else None}


def skipped_nets(base: list[dict], skip: set[str], lo: str | None = None, hi: str | None = None) -> dict:
    """The base arm's session nets over the sessions it entered that the gate skips, in [lo, hi)."""
    return mean_t(
        [
            r["net"]
            for r in base
            if r["date"] in skip and (lo is None or r["date"] >= lo) and (hi is None or r["date"] < hi)
        ]
    )


def judge_gate(base: list[dict], skip: set[str], rule: dict) -> dict:
    """The skipped sessions lose: mean below zero at t <= -t_bar over the window, and below zero in
    each half either side of `halves`. Under `min_skipped` such sessions, or `min_skipped_per_half` in
    either half, is no verdict."""
    whole = skipped_nets(base, skip)
    first = skipped_nets(base, skip, hi=rule["halves"])
    second = skipped_nets(base, skip, lo=rule["halves"])
    out = {"window": whole, "halves": {"first": first, "second": second}}
    if whole["n"] < rule["min_skipped"]:
        return {
            **out,
            "verdict": ck.NO_VERDICT,
            "why": f"{whole['n']} skipped sessions, under {rule['min_skipped']}",
        }
    thin = min(first["n"], second["n"])
    if thin < rule["min_skipped_per_half"]:
        return {
            **out,
            "verdict": ck.NO_VERDICT,
            "why": f"{thin} skipped sessions in a half, under {rule['min_skipped_per_half']}",
        }
    ok = (
        whole["t"] is not None
        and whole["mean"] < 0
        and whole["t"] <= -rule["t_bar"]
        and all(h["mean"] is not None and h["mean"] < 0 for h in (first, second))
    )
    return {**out, "verdict": ck.PASS if ok else ck.FAIL}


def combine(bars: str, gate: str) -> str:
    """A pass needs both; a failure of either fails it."""
    if ck.FAIL in (bars, gate):
        return ck.FAIL
    return ck.PASS if bars == gate == ck.PASS else ck.NO_VERDICT


def explain(kit_why: str, bars: str, gate: dict) -> str:
    """One line on how the arm got its combined word: the kit's own line when the bars decided it,
    else the gate's."""
    if bars == ck.FAIL or (bars == ck.NO_VERDICT and gate["verdict"] != ck.FAIL):
        return kit_why
    lead = "the bars passed" if bars == ck.PASS else "the bars gave no verdict"
    if gate["verdict"] == ck.FAIL:
        return f"{lead}; the skipped sessions did not lose by the declared t in both halves"
    if gate["verdict"] == ck.NO_VERDICT:
        return f"{lead}; the gate: {gate.get('why') or 'too little to judge'}"
    return "the bars passed and the skipped sessions lost in both halves"


# --------------------------------------------------------------------------- the result
def report(rows: list[dict]) -> dict:
    """What is reported beside the verdict for one arm, over the rows its verdict read."""
    bp = [r["bp"] for r in rows]
    net = sum(r["net"] for r in rows)
    return {
        "n": len(rows),
        "net": round(net, 2),
        "median_bp": statistics.median(bp) if bp else None,
        "net_over_bp": round(net / sum(bp), 5) if bp and sum(bp) > 0 else None,
    }


def by_band(base: list[dict], skip: set[str], prior: dict[str, float | None]) -> dict:
    """The skipped sessions' nets by MEIC's VIX band at the prior close: reported, never judged."""
    out: dict[str, list[float]] = {}
    for r in base:
        v = prior.get(r["date"])
        if r["date"] in skip and v is not None:
            out.setdefault(kit_bands.band_of(v), []).append(r["net"])
    return {b: mean_t(v) for b, v in out.items()}


def _mde(base: list[dict] | None, skip: set[str]) -> dict | None:
    """The smallest mean loss on the skipped sessions their spread lets the gate's t bar detect."""
    nets = [r["net"] for r in base or [] if r["date"] in skip]
    return robustness.planned_mde(nets, len(nets), paired=True) if len(nets) > 1 else None


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The kit's verdict block judged by RULE and GATE with the arm's one-line `why`, the shape the
    queue records a verdict from (`cherrypick.core.studyresult`), and what is reported."""
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    base = (extra.get("base") or {}).get(JUDGED_BASE)
    pct = extra.get("iv_pct") or {}
    skip = skipped_days(pct, GATE["skip_at_or_above"])
    gates = {}
    for name in arms:
        if base is None:
            gates[name] = {"verdict": ck.NO_VERDICT, "why": "no base rows to read the skipped sessions from"}
        else:
            gates[name] = judge_gate(base, skip, GATE)
        bars = block["verdict"][name]
        block["verdict"][name] = combine(bars, gates[name]["verdict"])
        block["arms"][name]["why"] = explain(block["arms"][name]["why"], bars, gates[name])
    doc = {"licence": common.LICENSE, "item": ITEM, **block, "gate_rule": GATE, "gate": gates}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    bases = extra.get("base") or {}
    doc["beside"] = {
        "bases": {a: report(rows) for a, rows in bases.items()},
        "gated": {a: report(rows) for a, rows in (extra.get("gated_beside") or {}).items()},
        "skipped_by_arm": {a: skipped_nets(rows, skip) for a, rows in bases.items()},
        "neighbours": {
            str(x): skipped_nets(base, skipped_days(pct, x)) if base else None for x in GATE["neighbours"]
        },
        "planned_mde": _mde(base, skip),
        "skipped_before_paper": skipped_nets(base, skip, hi=GATE["paper_from"]) if base else None,
        "skipped_by_vix_band": by_band(base, skip, extra.get("vix_prior") or {}) if base else None,
        "sessions_skipped": len(skip),
        "sessions_without_percentile": sum(1 for p in pct.values() if p is None),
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
