"""Item 147: item 146's weekly super bull held, only after a VIX close above 25, on weeks 146 never read.

The declaration is research/items/item147.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

**A retest, said out loud.** Item 146 had no verdict. Its IV split showed `hold` earning only after a
prior VIX close above 25, so the filter was chosen after seeing those weeks. This study judges only the
weeks item 146 could not read, those entering before `JUDGED_BEFORE` (its first week). The weeks from
then on are replayed and reported beside, never judged.

**The rule** is item 146's `hold` arm unchanged (its script is loaded and called, never copied): the
week's last full session at 15:45, the put spread at the week's low and the call spread ending at its
high, entered only for a credit, held to the cash settlement. One filter is added: the entry session's
prior Cboe VIX close must be above `VIX_ABOVE`. A week at or below it, or with no prior close, is set
aside.

The weeks are every week the stores hold, from the near store's first session. On today's stores that
is 2020, so the judged part is empty and the run is no verdict. The study is run once a ThetaData
Standard fetch has carried the stores back before 2020.

- `study`: one run, written to `{results}/results.json`.
- `study --smoke`: the first `SMOKE_WEEKS` weeks the filter keeps, to `smoke.json`, never a verdict.

Reads what item 146 reads: `SPX-near-1m.db`, `SPX-60s-full.db`, Cboe's VIX closes and the Treasury curve.
"""

from __future__ import annotations

import argparse
import importlib.util
import statistics
import sys
from pathlib import Path

from cherrypick.core import progress as core_progress
from cherrypick.core import robustness, volindex

from cherrypick.backtest.study import rows as kit_rows
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run

_ITEM146 = Path(__file__).resolve().parent / "spx_weekly_super_bull_item146.py"


def _load146():
    spec = importlib.util.spec_from_file_location("spx_weekly_super_bull_item146", _ITEM146)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


base = _load146()

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The kit's three bars on `hold`, over the weeks item 146 never read; one read, no split.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10000, "seed": 147, "max_ratio": 2.0},
    "delta": True,
    "splits": [],
    "coverage": {"max_skipped_share": 0.10},
}

WINDOW = {"symbol": "SPX", "near": base.WINDOW["near"], "zero": base.WINDOW["zero"]}
#: A week is taken only when the entry's prior Cboe VIX close is above this (MEIC's high band's floor).
VIX_ABOVE = 25.0
#: Item 146's first week: every week entering on or after it was read there, and is never judged here.
JUDGED_BEFORE = "2020-01-03"
ARMS = ("hold",)
FILLS = base.FILLS
VERDICT_FILL = base.VERDICT_FILL
SMOKE_WEEKS = 6

CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)


# --------------------------------------------------------------------------- the weeks
def filtered(weeks: list[dict], vix: dict[str, float | None]) -> tuple[list[dict], dict]:
    """The weeks the VIX filter keeps, and each it sets aside with why."""
    keep, aside = [], {}
    for w in weeks:
        v = vix.get(w["entry"])
        if v is None:
            aside[w["week"]] = "no prior VIX close"
        elif v <= VIX_ABOVE:
            aside[w["week"]] = "prior VIX close at or below 25"
        else:
            keep.append(w)
    return keep, aside


def judged(entry: str) -> bool:
    return entry < JUDGED_BEFORE


def split_rows(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """(judged, seen): the rows of weeks item 146 never read, and the rest."""
    return [r for r in rows if judged(r["date"])], [r for r in rows if not judged(r["date"])]


def trades(weeks: list[dict], stores, rep: core_progress.Reporter, rate=None) -> dict:
    """Item 146's replay over the kept weeks; only `hold` and its call-width neighbours are kept."""
    got = base.trades(weeks, stores, rep, rate=rate)
    return {
        "by_fill": {f: ({"hold": rows["hold"]}, skips) for f, (rows, skips) in got["by_fill"].items()},
        "neighbors": {n: {"hold": r["hold"]} for n, r in got["neighbors"].items() if r["hold"]},
        "aside": got["aside"],
        "fingerprint": got["fingerprint"],
    }


# --------------------------------------------------------------------------- reporting
def summary(rows: list[dict]) -> dict:
    out = base.summary(rows)
    out.pop("stopped", None)
    return out


def report(rows: list[dict]) -> dict:
    return summary(rows)


def unpriced(entries: list[str], skips: dict) -> dict:
    return {"hold": {"eligible": list(entries), "skipped": [d for d in entries if d in skips]}}


def result_doc(arms: dict[str, list[dict]], coverage: dict | None = None) -> dict:
    """The kit's verdict block on the judged weeks, with the arm's `why`, and what is reported beside."""
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": "derived from licensed vendor data: never commit or publish", "item": 147, **block}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    return doc


def document(got: dict, weeks: list[dict], vix: dict, *, aside: dict | None = None) -> dict:
    """The whole result: judged on the weeks before `JUDGED_BEFORE`; the rest reported beside. Pure."""
    rows, skips = got["by_fill"][VERDICT_FILL]
    mine, seen = split_rows(rows["hold"])
    aside = {**(aside or {}), **got["aside"]}
    taken = [w["entry"] for w in weeks if w["week"] not in got["aside"] and judged(w["entry"])]
    doc = result_doc({"hold": mine}, coverage=unpriced(taken, {d: s for d, s in skips.items() if judged(d)}))
    doc["window"] = {
        **WINDOW,
        "from": weeks[0]["entry"] if weeks else None,
        "judged_before": JUDGED_BEFORE,
        "through": weeks[-1]["expiry"] if weeks else None,
        "splits": RULE["splits"],
        "weeks": len(weeks),
        "set_aside": {why: sum(1 for w in aside.values() if w == why) for why in sorted(set(aside.values()))},
    }
    years = sorted({r["date"][:4] for r in mine})
    doc["beside"] = {
        "fills": {f: summary(split_rows(got["by_fill"][f][0]["hold"])[0]) for f in FILLS},
        "seen_by_item146": summary(seen),
        "neighbors": {n: summary(split_rows(r["hold"])[0]) for n, r in got["neighbors"].items()},
        "by_year": {y: summary([r for r in mine if r["date"][:4] == y]) for y in years},
        "mean_prior_vix": round(statistics.fmean([vix[r["date"]] for r in mine]), 2) if mine else None,
        "skips": skips,
        "planned_mde": robustness.planned_mde([r["net"] - r["financed"] for r in mine], len(mine)),
    }
    doc["inputs"] = got["fingerprint"]
    return doc


def rows_file(got: dict, doc: dict) -> list[dict]:
    w = doc["window"]
    return kit_rows.lines(
        study="item147",
        block=doc,
        inputs=doc["inputs"],
        by_fill={f: {"hold": split_rows(got["by_fill"][f][0]["hold"])[0]} for f in FILLS},
        verdict_fill=VERDICT_FILL,
        judged={"from": w["from"], "through": JUDGED_BEFORE},
    )


def out_dir() -> Path:
    from cherrypick.backtest import paths

    d = paths.results_dir() / "research" / "item147"
    d.mkdir(parents=True, exist_ok=True)
    return d


def cmd_study(args) -> int:
    import sqlite3

    from cherrypick.backtest import licensing, paths, settings

    s = settings.load(None)
    if not licensing.status(s)["active"]:
        raise SystemExit("the vendor's licence does not allow new work: item 147 reads its stores")
    series = volindex.closes("VIX")
    if not series:
        raise SystemExit("no Cboe VIX history in the market files: item 147 filters on it")
    vendor = paths.vendor_dir(s)
    near = sqlite3.connect(f"file:{vendor / WINDOW['near']}?mode=ro", uri=True)
    zero = sqlite3.connect(f"file:{vendor / WINDOW['zero']}?mode=ro", uri=True)
    try:
        first = near.execute(
            "SELECT MIN(session) FROM intraday_chain_quotes WHERE symbol = ?", (base.ROOT,)
        ).fetchone()[0]
        through = zero.execute("SELECT MAX(trade_date) FROM daily_closes WHERE symbol = 'SPX'").fetchone()[0]
        if first is None or through is None:
            raise SystemExit("the stores hold no SPX sessions")
        weeks, aside = base.plan(first, through)
        vix = base.prior_vix(series, [w["entry"] for w in weeks])
        weeks, vix_aside = filtered(weeks, vix)
        aside |= vix_aside
        if args.smoke:
            weeks = weeks[:SMOKE_WEEKS]
        with study_run.reporter(147, args.smoke) as rep:
            got = trades(weeks, base.Stores(near, zero), rep)
    finally:
        near.close()
        zero.close()
    doc = document(got, weeks, vix, aside=aside)
    done = study_run.write_result(doc, smoke=args.smoke, results=out_dir(), out=args.out)
    kit_rows.write(Path(args.out).parent if args.out else out_dir(), rows_file(got, doc), smoke=args.smoke)
    return done


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    p = sub.add_parser("study")
    p.add_argument("--out", default=None)
    p.add_argument("--smoke", action="store_true", help=f"the first {SMOKE_WEEKS} weeks kept")
    p.set_defaults(fn=cmd_study)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
