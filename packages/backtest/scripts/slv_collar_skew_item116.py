"""Item 116: does an SLV collar entered only when the call's implied vol is above the put's do better?

The declaration is research/edge-hypotheses-plan.md section 116; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

- `plan`: write the chain-path requests this study needs (`{results}/path_requests.json`).
- `study`: one run over the whole history, judged by the declared RULE (the study kit's three bars,
  cut at its splits), written to `{results}/results.json` as the kit's verdict block.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import random
import sys
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core import bs
from cherrypick.core import progress as core_progress
from cherrypick.core import stats as core_stats
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.inputs import Inputs

_HERE = Path(__file__).resolve().parent


def _load(name: str):
    """A sibling script by name. A name loaded this way is one `orchestrator/studyversion.py` follows,
    so a fix to item 115's replay marks this study's result stale too (a plain import is not seen)."""
    spec = importlib.util.spec_from_file_location(name, _HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, module)
    spec.loader.exec_module(module)
    return module


s115 = _load("slv_collar_item115")

ITEM = 116
SEED = ITEM

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The kit's rule as data, as in item 115: the register reads the declared rule from this literal, and
#: `evaluate` is never called because the arms are compared by return per unit of tail risk.
RULE = {
    "t_bar": 2.0,
    "min_n": 40,
    "holdout_min_n": 40,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 116},
    "delta": False,
    "splits": ["2025-07-01"],
}

#: Item 115's judged rule with a fourth test and the rate the skew is read at (the 40-cycle floor
#: holds for the call-rich cycles and for the other cycles alike, in each window).
JUDGED = {**s115.JUDGED, "tests": [["K", "N"], ["K", "P"], ["K", "C"], ["K", "K_other"]], "rate": 0.04}
TESTS = tuple(map(tuple, JUDGED["tests"]))
ARMS = s115.ARMS
#: The rates the call-rich share is also reported at, never used to choose.
REPORTED_RATES = (0.0, 0.04, 0.05)

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`.
CHAIN = (
    {"step": "plan", "kind": "script", "args": ["plan"], "output": "{results}/path_requests.json"},
    {
        "step": "fetch-sample",
        "kind": "fetch-chain-paths",
        "task_args": {"requests": "{results}/path_requests.json", "limit": 20},
    },
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {
        "step": "fetch-chains",
        "kind": "fetch-chain-paths",
        "task_args": {"requests": "{results}/path_requests.json"},
    },
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)


# ------------------------------------------------------------------------------------------------
# The skew and the cycle.


def rate_key(rate: float) -> str:
    return f"{rate:.2f}"


def skew_at(entry, spot: float, put_k: float, call_k: float, days: int, rate: float) -> float | None:
    """The call's implied vol less the put's at `rate`, each from its entry mid; None when either cannot
    be inverted."""
    years = days / 365.0
    vols = []
    for strike, right in ((call_k, "C"), (put_k, "P")):
        mid = s115.mid(s115.quote_of(entry, right, strike))
        # A mid at or under intrinsic prices no vol: the inverter answers its floor, which is no reading.
        vols.append(
            None
            if mid <= bs.intrinsic(spot, strike, right) + 1e-9
            else bs.implied_vol(spot, strike, years, mid, right, rate)
        )
    call, put = vols
    return None if call is None or put is None else call - put


def cycle(
    expiry: date, sessions: list[date], chain_of, closes: dict[date, float]
) -> tuple[dict | None, str | None]:
    """Item 115's cycle with its skew and group, or (None, why). A cycle whose skew cannot be read at
    the judged rate is dropped as `no_skew`."""
    # Item 115's cycle is left as merged (a change would move its replay stamp), so the entry chain
    # is caught as it reads it and the two strikes are picked again, by the same functions.
    seen: dict[date, object] = {}

    def read(session: date):
        seen[session] = chain_of(session)
        return seen[session]

    out, why = s115.cycle(expiry, sessions, read, closes)
    if out is None:
        return None, why
    entry, spot = seen[date.fromisoformat(out["entry"])], out["spot"]
    put_k, call_k = s115.pick_put(entry.by["P"], spot), s115.pick_call(entry.by["C"], spot)
    skew = {rate_key(r): skew_at(entry, spot, put_k, call_k, out["entry_dte"], r) for r in REPORTED_RATES}
    judged = skew[rate_key(JUDGED["rate"])]
    if judged is None:
        return None, "no_skew"
    return {**out, "skew": skew, "group": "rich" if judged > 0 else "other"}, None


def run_all(
    inputs: Inputs, conn, closes: dict[date, float], rep: core_progress.Reporter
) -> tuple[list[dict], dict]:
    """Every expiry the requests file names, replayed with its skew."""
    expiries = sorted({date.fromisoformat(e) for _, e, _, _ in inputs.keys})
    rep.split("expiries", [s115.SYMBOL] * len(expiries), unit="expiries")
    cycles: list[dict] = []
    drops: dict[str, dict[str, int]] = {"design": {}, "holdout": {}, "outside": {}}
    for exp in expiries:
        iso = exp.isoformat()
        sessions = [date.fromisoformat(s) for s in inputs.sessions(conn, s115.SYMBOL, iso)]
        if sessions:
            t, why = cycle(
                exp, sessions, lambda s, iso=iso: inputs.chain(conn, s115.SYMBOL, s.isoformat(), iso), closes
            )
        else:
            t, why = None, "no_path_sessions"
        rep.advance("expiries", key=s115.SYMBOL, current=iso)
        if t is None:
            bucket = drops[s115.window_of(exp - timedelta(days=s115.ENTRY_DTE)) or "outside"]
            bucket[why] = bucket.get(why, 0) + 1
            continue
        cycles.append(t)
    return cycles, drops


# ------------------------------------------------------------------------------------------------
# The statistics: item 115's, and the one new comparison between two groups.


def groups(cycles: list[dict], window: str) -> tuple[list[dict], list[dict]]:
    """The call-rich cycles and the other cycles entered in `window`."""
    rows = s115.in_window(cycles, window)
    return [c for c in rows if c["group"] == "rich"], [c for c in rows if c["group"] == "other"]


def group_ratio_diff_p(
    xs: list[float], ys: list[float], seed: int, resamples: int = JUDGED["resamples"]
) -> float:
    """The one-sided p that group x's ratio is not above group y's, resampling each group apart (they
    are different cycles): the share of resamples with x not above y, the observed one counted."""
    if len(xs) < 2 or len(ys) < 2:
        return 1.0
    rng = random.Random(seed)
    at_most = 0
    for _ in range(resamples):
        ix = core_stats.stationary_indices(len(xs), JUDGED["block"], rng)
        iy = core_stats.stationary_indices(len(ys), JUDGED["block"], rng)
        if s115.ratio([xs[i] for i in ix]) - s115.ratio([ys[i] for i in iy]) <= 0:
            at_most += 1
    return (at_most + 1) / (resamples + 1)


def compare_groups(rich: list[dict], other: list[dict], *, seed: int) -> dict:
    """K on the call-rich cycles against K on the other cycles, in item 115's reading's keys."""
    xs, ys = [c["arms"]["K"]["bp"] for c in rich], [c["arms"]["K"]["bp"] for c in other]
    sx, sy = [c["arms"]["K"]["stress_bp"] for c in rich], [c["arms"]["K"]["stress_bp"] for c in other]
    kept = sorted(xs)[: -JUDGED["best_removed"]] if len(xs) > JUDGED["best_removed"] else []
    r1, r0 = s115.ratio(xs), s115.ratio(ys)
    return {
        "cycles": len(rich),
        "other_cycles": len(other),
        "ratio_x": r1,
        "ratio_ref": r0,
        "ratio_diff": None if r1 is None or r0 is None else r1 - r0,
        "p": group_ratio_diff_p(xs, ys, seed),
        "stress_ratio_diff": None if not sx or not sy else s115.ratio(sx) - s115.ratio(sy),
        "ratio_diff_without_best_five": None if not kept or r0 is None else s115.ratio(kept) - r0,
        "tail_x": s115.tail(xs),
        "tail_ref": s115.tail(ys),
        "mean_x": s115._mean(xs),
        "mean_ref": s115._mean(ys),
    }


def reading(rich: list[dict], other: list[dict], x: str, ref: str, *, seed: int) -> dict:
    """One test's reading: arms on the call-rich cycles, or the call-rich K against the other K."""
    if ref == "K_other":
        return compare_groups(rich, other, seed=seed)
    return s115.compare(rich, x, ref, seed=seed)


def analyze(cycles: list[dict]) -> dict:
    """The design window: every test, Holm across them, and each arm's own numbers."""
    rich, other = groups(cycles, "design")
    n = min(len(rich), len(other))
    readings = {f"{x}|{ref}": reading(rich, other, x, ref, seed=SEED + i) for i, (x, ref) in enumerate(TESTS)}
    p = {k: v["p"] for k, v in readings.items()}
    reject, adjusted = core_stats.holm(p, JUDGED["alpha"]), core_stats.holm_adjusted(p)
    tests = {
        key: {**cmp, "holm_p": adjusted[key], **s115.design_decision(cmp, reject[key], n)}
        for key, cmp in readings.items()
    }
    return {
        "cycles": {"rich": len(rich), "other": len(other)},
        "tests": tests,
        "arms": {a: s115.arm_summary(rich, a) for a in ARMS},
        "arms_other": {"K": s115.arm_summary(other, "K")},
    }


def analyze_holdout(cycles: list[dict], design_tests: dict) -> dict:
    """The holdout, read only for the tests the design passed; nothing else of it is reported."""
    rich, other = groups(cycles, "holdout")
    n = min(len(rich), len(other))
    tests = {}
    for i, (x, ref) in enumerate(TESTS):
        key = f"{x}|{ref}"
        if design_tests[key].get("decision") != "pass":
            tests[key] = {"decision": "not judged", "why": "no design pass"}
            continue
        cmp = reading(rich, other, x, ref, seed=SEED + i)
        tests[key] = {**cmp, **s115.holdout_decision(design_tests[key], cmp, n)}
    judged = {a for key, t in tests.items() if t["decision"] != "not judged" for a in key.split("|")}
    return {
        "cycles": {"rich": len(rich), "other": len(other)},
        "tests": tests,
        "arms": {a: s115.arm_summary(rich, a) for a in ARMS if a in judged},
        "arms_other": {"K": s115.arm_summary(other, "K")} if "K_other" in judged else {},
    }


# ------------------------------------------------------------------------------------------------
# The result file.


def reported(rows: list[dict]) -> dict:
    """Reported beside the verdict, over the rows its parts read: the call-rich share (at each rate),
    and the collar's credit on each group. Counts and means, never judged."""
    share = {}
    for r in REPORTED_RATES:
        read = [c["skew"][rate_key(r)] for c in rows if c["skew"][rate_key(r)] is not None]
        share[rate_key(r)] = s115._mean(1.0 if s > 0 else 0.0 for s in read)
    return {
        "call_rich_share": share,
        "collar_credit_mean": {
            g: s115._mean(c["collar_credit"] for c in rows if c["group"] == g) for g in ("rich", "other")
        },
    }


def results_doc(cycles: list[dict], drops: dict, read: dict, closes_read: dict, *, smoke: bool) -> dict:
    """The result file's body. Only what the verdict read is reported: the design always, the holdout
    only for a test whose design passed."""
    doc: dict = {
        "licence": "derived from licensed vendor data: never commit or publish",
        "item": ITEM,
        "rule": JUDGED,
        "drops": {"design": drops["design"]},
        "inputs": {**read, "closes": closes_read},
    }
    design_rows = s115.in_window(cycles, "design")
    if smoke:
        rich, other = groups(cycles, "design")
        doc.update({
            "smoke": True,
            "verdict": "smoke",
            "arms": {a: {"n": len(rich)} for a in ARMS},
            "groups": {"rich": len(rich), "other": len(other)},
            "reported": reported(design_rows),
        })  # fmt: skip
        return doc
    doc["design"] = analyze(cycles)
    tests = doc["design"]["tests"]
    if any(t.get("decision") == "pass" for t in tests.values()):
        doc["holdout"] = analyze_holdout(cycles, tests)
        doc["drops"]["holdout"] = drops["holdout"]
        word = s115.verdict_word(tests, doc["holdout"]["tests"])
        read_rows = cycles
    else:
        doc["holdout"] = {"verdict": kit_rule.NOT_READ, "why": "no design pass"}
        word = s115.verdict_word(tests, None)
        read_rows = design_rows
    doc["verdict"] = {"K": word}
    doc["confirmed"] = sorted(
        k for k, t in doc["holdout"].get("tests", {}).items() if t.get("decision") == "pass"
    )
    doc["arms"] = {a: {"n": len([c for c in read_rows if c["group"] == "rich"])} for a in ARMS}
    doc["reported"] = reported(read_rows)
    return doc


# ------------------------------------------------------------------------------------------------
# The steps.


def out_dir() -> Path:
    from cherrypick.backtest import paths

    d = paths.results_dir() / "research" / "item116"
    d.mkdir(parents=True, exist_ok=True)
    return d


def cmd_plan(args) -> int:
    path = Path(args.out) if args.out else out_dir() / "path_requests.json"
    reqs = s115.requests()
    write_text_atomic(path, json.dumps({"requests": reqs}, indent=1))
    print(json.dumps({"written": str(path), "paths": len(reqs)}))
    return 0


def cmd_study(args) -> int:
    inputs = Inputs(out_dir() / "path_requests.json")
    closes = s115.load_closes()
    s115.require_closes(closes)
    conn = s115.chain_store()
    job = "item116-smoke" if args.smoke else "item116-study"
    try:
        with core_progress.Reporter(job) as rep:
            cycles, drops = run_all(inputs, conn, closes, rep)
            read = inputs.fingerprint(conn)
    finally:
        conn.close()
    doc = results_doc(cycles, drops, read, s115.closes_fingerprint(closes), smoke=args.smoke)
    name = "smoke.json" if args.smoke else "results.json"
    path = Path(args.out) if args.out else out_dir() / name
    write_text_atomic(path, json.dumps(s115.finite(doc), indent=1, default=str, allow_nan=False))
    print(json.dumps({"written": str(path), "verdict": doc["verdict"]}))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    for name, fn in (("plan", cmd_plan), ("study", cmd_study)):
        p = sub.add_parser(name)
        p.add_argument("--out", default=None)
        if name == "study":
            p.add_argument("--smoke", action="store_true", help="run on the sample fetched so far")
        p.set_defaults(fn=fn)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
