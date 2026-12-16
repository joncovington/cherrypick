"""Item 160: MEIC's live rule with no credit floor at 10, 15, 20, 25 and 30 wide, by VIX band and by
premium band, against live.

The declaration is research/items/item160.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

    python packages/backtest/scripts/meic_wing_width_bands_item160.py study --smoke
    python packages/backtest/scripts/meic_wing_width_bands_item160.py study

One run of the backtest's own MEIC replay (`cherrypick.backtest.runner`, MEIC's own engine) over the
full set's 60 s SPX store, every complete session from 2020-01-03. Nothing is planned or fetched.

**The arms, as declared.** `live` is item 149's: the registry's `pm-200` entering 14:00-14:30, one
condor a session, its 2x per-side stop resting at the broker's model, its credit floor and call-delta
ceilings on. `nf10` to `nf30` are `live` with the credit floor off (the low-IV relief floor too) and
`wing_width_points` at 10, 15, 20, 25 and 30. The call-delta ceilings stay on.

**The cells.** Each width is judged in eight cells: every session (`all`), each of MEIC's four VIX
bands by the last VIX close before the session (`core.volindex.MEIC_BANDS`, read through the kit's
`study.bands`), and each tercile of premium, the session's `nf10` entry credit as a share of its
width, cut at the terciles of `nf10`'s own entries over the window. A session is in the same band for
every width. Forty cells.

**The verdict**, per cell, both must hold:

- the kit's (`RULE`): one observation is one session the arm entered in the cell, its net over the
  buying power its condor held, less the bill for a day. Capital with Holm across the forty cells,
  tail, no delta bar. An arm with more than `coverage.max_skipped_share` of the stored sessions
  refused by the replay is no verdict.
- against `live` (`PAIRED_RULE`): over the cell's sessions either entered, a session with no entry
  counting at zero, the mean of the arm's net less `live`'s above zero at a one-sided t of 2 or more,
  and above zero in each half either side of `halves`.

- `study`: the whole window, written to `{results}/results.json` as the kit's verdict block.
- `study --smoke`: the window's first weeks (`SPEC["smoke_through"]`), to `{results}/smoke.json`.
"""

from __future__ import annotations

import copy
import json
import math
import os
import sqlite3
import statistics
import sys
from pathlib import Path

from cherrypick.core import home, volindex
from cherrypick.core import progress as core_progress
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import bands as kit_bands
from cherrypick.backtest.study import checks as ck
from cherrypick.backtest.study import cli, common
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run

ITEM = 160

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, fixed by the declaration before any run. No delta bar: a condor is entered
#: near delta-neutral, so financing its delta is the bill the capital bar already charges.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 160, "max_ratio": 2.0},
    "delta": False,
    "splits": [],
    "holm": {"alpha": 0.05, "bars": ["capital"]},
    "coverage": {"max_skipped_share": 0.05},
}

#: Against live, also needed for a pass. A session either arm entered is one pair; no entry is zero.
PAIRED_RULE = {"t_bar": 2.0, "halves": "2023-07-01", "min_n": 100}

#: The run, as the declaration states it in words.
SPEC = {
    "base_arm": "pm-200",
    "store_tag": "full",
    "first_session": "2020-01-03",
    "smoke_through": "2020-02-14",
    "window": ("14:00", "14:30"),
    #: Live's stop rests at the broker (`live.resting_stop`, limit a tenth above the trigger).
    "resting": {"stop_resting": True, "stop_resting_limit_frac": 0.1},
    #: The credit floor, the only thing the `nf` arms turn off.
    "no_floor": {"min_credit_pct_of_width": 0.0, "low_iv_min_credit_pct_of_width": 0.0},
    #: The ceiling the `nf` arms keep: the script refuses a `pm-200` that no longer carries it.
    "ceilings": ("max_call_delta_entry",),
    "rate_stale_days": 10,
}

LIVE = "live"
WIDTHS = {"nf10": 10, "nf15": 15, "nf20": 20, "nf25": 25, "nf30": 30}
#: The arm whose entry credit bands each session by premium: no floor refuses it, at live's width.
PREMIUM_KEY = "nf10"
PREMIUM_BANDS = ("prem-low", "prem-mid", "prem-high")
VIX_BANDS = tuple(f"vix-{name}" for name, _ in kit_bands.MEIC_BANDS)
CUTS = ("all", *VIX_BANDS, *PREMIUM_BANDS)
#: Every judged cell, `<width arm>.<cut>`, in the order results list them.
JUDGED = tuple(f"{a}.{c}" for a in WIDTHS for c in CUTS)
#: Every arm the runner replays.
REPLAYED = (LIVE, *WIDTHS)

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
    if int(live.get("wing_width_points", 0)) != 10:
        raise SystemExit(f"{SPEC['base_arm']!r} is no longer 10 wide: `live` is declared at 10")
    if float(live.get("min_credit_pct_of_width") or 0) <= 0:
        raise SystemExit(
            f"{SPEC['base_arm']!r} has no credit floor: the `nf` arms would not differ from live"
        )
    for key in SPEC["ceilings"]:
        if float(live.get(key) or 1.0) >= 1.0:
            raise SystemExit(f"{SPEC['base_arm']!r} has no {key}: the ceiling the arms keep is gone")
    live.update(
        enabled=True,
        paper_entry_window_start=SPEC["window"][0],
        entry_window_end=SPEC["window"][1],
        daily_ic_trade_target=1,
        **SPEC["resting"],
    )
    profiles[LIVE] = live
    for name, width in WIDTHS.items():
        profiles[name] = {**live, **SPEC["no_floor"], "wing_width_points": width}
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


# --------------------------------------------------------------------------- the bands
def vix_bands(days: set[str], vix: dict[str, float]) -> dict[str, str]:
    """Each session's VIX band by the last close before it. A session before the series' first close
    is in no band."""
    prior = kit_bands.prior_closes(vix, days)
    return {d: f"vix-{kit_bands.band_of(v)}" for d, v in prior.items() if v is not None}


def premium_share(held: dict[str, list[dict]]) -> dict[str, float]:
    """Each session's premium: the key arm's first entry credit as a share of its width."""
    out = {}
    for day, entries in held.items():
        if entries and float(entries[0].get("wing_width") or 0) > 0:
            out[day] = float(entries[0].get("net_credit") or 0) / float(entries[0]["wing_width"])
    return out


def premium_bands(share: dict[str, float]) -> tuple[dict[str, str], list[float] | None]:
    """Each session's premium band, cut at the terciles of the key arm's own entries over the window
    (`statistics.quantiles`, n=3): at or under the first cut is low, at or under the second mid,
    above it high."""
    if len(share) < 3:
        return {}, None
    lo, hi = statistics.quantiles(list(share.values()), n=3)
    out = {
        d: PREMIUM_BANDS[0] if s <= lo else PREMIUM_BANDS[1] if s <= hi else PREMIUM_BANDS[2]
        for d, s in share.items()
    }
    return out, [lo, hi]


def cell_days(stored: list[str], vix_of: dict[str, str], prem_of: dict[str, str]) -> dict[str, set[str]]:
    """The sessions each cut holds."""
    out: dict[str, set[str]] = {c: set() for c in CUTS}
    out["all"] = set(stored)
    for d, b in (*vix_of.items(), *prem_of.items()):
        out[b].add(d)
    return out


def trades(
    inputs: RunInputs, conn, rep: core_progress.Reporter, vix: dict[str, float] | None = None
) -> common.Fills:
    """Each judged cell's observations from one run, `live`'s beside them, and what is reported."""
    if inputs.run is None:
        inputs.run = replay(inputs.smoke, rep)
    run = inputs.run
    rate = common.rate_reader(SPEC["rate_stale_days"])
    held = by_arm_day(run["ledger"])
    rep.split("arms", list(REPLAYED), unit="arms")
    rows: dict[str, list[dict]] = {}
    for name in REPLAYED:
        rows[name] = arm_rows(run["sessions"].get(name, {}), held.get(name, {}), rate)
        rep.advance("arms", key=name, current=name)
    vix = volindex.closes("VIX") if vix is None else vix
    vix_of = vix_bands(set(run["stored"]), dict(vix))
    prem_of, cuts = premium_bands(premium_share(held.get(PREMIUM_KEY, {})))
    days = cell_days(run["stored"], vix_of, prem_of)
    cells = {f"{a}.{c}": [r for r in rows[a] if r["date"] in days[c]] for a in WIDTHS for c in CUTS}
    eligible, skipped = list(run["stored"]), sorted(run["refused"])
    extra = {
        "coverage": {c: {"eligible": eligible, "skipped": skipped} for c in cells},
        "live": rows[LIVE],
        "cell_days": {c: sorted(d) for c, d in days.items()},
        "premium_cuts": cuts,
        "refused": run["refused"],
        "run_id": run["run_id"],
        "vix_fallback_sessions": run.get("vix_fallback_sessions"),
    }
    return common.Fills(model=cells, extra=extra)


# --------------------------------------------------------------------------- against live
def paired(
    arm: list[dict], base: list[dict], days: set[str], lo: str | None = None, hi: str | None = None
) -> dict:
    """The arm's net less `live`'s over the sessions in `days` either entered, in [lo, hi), a session
    with no entry at zero: count, mean, t."""
    mine = {r["date"]: r["net"] for r in arm}
    theirs = {r["date"]: r["net"] for r in base}
    held = (set(mine) | set(theirs)) & days
    both = sorted(d for d in held if (lo is None or d >= lo) and (hi is None or d < hi))
    diffs = [mine.get(d, 0.0) - theirs.get(d, 0.0) for d in both]
    if len(diffs) < 2:
        return {"n": len(diffs), "mean": statistics.fmean(diffs) if diffs else None, "t": None}
    mean, sd = statistics.fmean(diffs), statistics.stdev(diffs)
    return {"n": len(diffs), "mean": mean, "t": mean / (sd / math.sqrt(len(diffs))) if sd > 0 else None}


def judge_paired(arm: list[dict], base: list[dict], days: set[str], rule: dict) -> dict:
    """The cell against `live`: the mean difference above zero at t >= t_bar over the window, and
    above zero in each half either side of `halves`. The floor counts paired sessions."""
    whole = paired(arm, base, days)
    first = paired(arm, base, days, hi=rule["halves"])
    second = paired(arm, base, days, lo=rule["halves"])
    out = {"window": whole, "halves": {"first": first, "second": second}}
    if whole["n"] < rule["min_n"]:
        return {
            **out,
            "verdict": ck.NO_VERDICT,
            "why": f"{whole['n']} paired sessions, under {rule['min_n']}",
        }
    ok = (
        whole["t"] is not None
        and whole["mean"] > 0
        and whole["t"] >= rule["t_bar"]
        and all(h["mean"] is not None and h["mean"] > 0 for h in (first, second))
    )
    return {**out, "verdict": ck.PASS if ok else ck.FAIL}


def combine(bars: str, pair: str) -> str:
    """A pass needs both; a failure of either fails it."""
    if ck.FAIL in (bars, pair):
        return ck.FAIL
    return ck.PASS if bars == pair == ck.PASS else ck.NO_VERDICT


def explain(kit_why: str, bars: str, pair: dict) -> str:
    """One line on how the cell got its combined word: the kit's own line when the bars decided it,
    else the paired rule's."""
    if bars == ck.FAIL or (bars == ck.NO_VERDICT and pair["verdict"] != ck.FAIL):
        return kit_why
    lead = "the bars passed" if bars == ck.PASS else "the bars gave no verdict"
    if pair["verdict"] == ck.FAIL:
        return f"{lead}; it did not beat live session by session by the declared t in both halves"
    if pair["verdict"] == ck.NO_VERDICT:
        return f"{lead}; against live: {pair.get('why') or 'too little to judge'}"
    return "the bars passed and it beat live in both halves"


# --------------------------------------------------------------------------- the result
def report(rows: list[dict]) -> dict:
    """What is reported beside the verdict for one cell, over the rows its verdict read."""
    bp = [r["bp"] for r in rows]
    net = sum(r["net"] for r in rows)
    return {
        "n": len(rows),
        "net": round(net, 2),
        "median_bp": statistics.median(bp) if bp else None,
        "net_over_bp": round(net / sum(bp), 5) if bp and sum(bp) > 0 else None,
    }


def best_width(arms: dict[str, list[dict]]) -> dict:
    """Per cut, the width with the most net over buying power: reported, never judged."""
    out = {}
    for c in CUTS:
        ranked = [(report(arms.get(f"{a}.{c}", [])).get("net_over_bp"), a) for a in WIDTHS]
        ranked = [x for x in ranked if x[0] is not None]
        out[c] = max(ranked)[1] if ranked else None
    return out


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The kit's verdict block judged by RULE and PAIRED_RULE with each cell's one-line `why`, the
    shape the queue records a verdict from (`cherrypick.core.studyresult`), and what is reported."""
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    live = extra.get("live")
    cut_days = {c: set(d) for c, d in (extra.get("cell_days") or {}).items()}
    pairs = {}
    for name, rows in arms.items():
        cut = name.split(".", 1)[1] if "." in name else "all"
        if live is None:
            pairs[name] = {"verdict": ck.NO_VERDICT, "why": "no live rows to pair with"}
        else:
            days = cut_days.get(cut, {r["date"] for r in (*rows, *live)})
            pairs[name] = judge_paired(rows, live, days, PAIRED_RULE)
        bars = block["verdict"][name]
        block["verdict"][name] = combine(bars, pairs[name]["verdict"])
        block["arms"][name]["why"] = explain(block["arms"][name]["why"], bars, pairs[name])
    doc = {"licence": common.LICENSE, "item": ITEM, **block, "paired_rule": PAIRED_RULE, "paired": pairs}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    doc["beside"] = {
        "live": {"reported": "the base, never judged here (item 149 judged it)", **report(live)}
        if live
        else None,
        "best_width_by_cut": best_width(arms),
        "premium_cuts": extra.get("premium_cuts"),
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
