"""Item 125: the skate band's range, back-to-back blocks of true range against the rolling high-low, on the 14-day put and call.

The declaration is research/edge-hypotheses-plan.md section 125; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

- `plan`: write the chain-path requests this study needs (`{results}/path_requests.json`).
- `study`: one run over the whole history, judged by the declared RULE (the study kit's three bars,
  cut at its splits), written to `{results}/results.json` as the kit's verdict block.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import rows as kit_rows
from cherrypick.backtest.study import run as study_run
from cherrypick.backtest.study.inputs import Inputs
from cherrypick.core.jsonio import write_text_atomic

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, filled by the declaration before any run. Every None must become a value:
#: the kit refuses a rule with one, so nothing is judged until the declaration says how.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "holdout_min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 125},
    "delta": True,
    "splits": ["2020-01-01"],
    "holm": {"alpha": 0.05, "bars": ["capital", "delta"]},
    "coverage": {"max_skipped_share": 0.10},
}

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`.
#: A sample of the paths is fetched first and the study runs on it (`smoke`), so a crash or an arm that
#: judges no trades shows in minutes, not after the whole fetch (#1072); the queue's study-first
#: rule runs the smoke as soon as the sample is in.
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


def out_dir() -> Path:
    from cherrypick.backtest import paths

    d = paths.results_dir() / "research" / "item125"
    d.mkdir(parents=True, exist_ok=True)
    return d


def requests() -> list[dict]:
    """The chain paths the study reads: one request per expiry path (see `fetch-chain-paths`)."""
    raise NotImplementedError("item 125: list the paths the declaration needs")


def chain_store():
    import sqlite3

    from cherrypick.backtest import paths, settings

    db = paths.vendor_dir(settings.load()) / "eod_chains.db"
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True)


def trades(inputs: Inputs, conn, rep) -> dict[str, list[dict]]:
    """Each arm's trades from one run over the whole history, each with its entry `date`, `net`,
    `bp`, `days`, `rate` and, when the delta bar applies, `financed` (see the kit's `rule`). Read
    the store only through `inputs` (`inputs.sessions`, `inputs.chain`): the paths this study asked
    for, never another study's.

    Report as it goes, overall and per symbol: `rep.split("sessions", [symbol for each (symbol,
    session) to replay], unit="days")` before the loop and `rep.advance("sessions", key=symbol,
    current=day)` after each one (open an inner phase for any loop that repeats per session, such as
    placebo draws), so the queue can tell a slow run from a stuck one, and which symbol it is on."""
    raise NotImplementedError("item 125: replay the declared rule")


def report(rows: list[dict]) -> dict:
    """What the study reports beside the verdict for one arm. `cmd_study` hands it only the rows in a
    part that arm's verdict read (`study_run.reported_beside`), so no figure here shows a holdout the
    verdict left unread. Counts only, until the declaration names what else is reported."""
    return {"n": len(rows)}


def cmd_plan(args) -> int:
    path = Path(args.out) if args.out else out_dir() / "path_requests.json"
    write_text_atomic(path, json.dumps({"requests": requests()}, indent=1))
    print(json.dumps({"written": str(path)}))
    return 0


def result_doc(arms: dict[str, list[dict]]) -> dict:
    """The result: the kit's verdict block judged by RULE with each arm's one-line `why`, the shape the
    queue records a verdict from (`cherrypick.core.studyresult`), and what is reported beside it."""
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms))
    doc = {"licence": "derived from licensed vendor data: never commit or publish", "item": 125, **block}
    # Everything reported beside the verdict covers only the parts each arm's verdict read.
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    # Year by year over the same parts, with the market each year: reported, never judged (#1770).
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    return doc


def rows_file(arms: dict[str, list[dict]], doc: dict) -> list[dict]:
    """The rows file beside the result (`study.rows`): each arm's trades over the run, cut to the parts
    its verdict read, under the one fill `model`, so the study can be compared with others."""
    days = sorted(r["date"] for rows in arms.values() for r in rows)
    span = {"from": days[0], "through": days[-1]} if days else {"from": "", "through": ""}
    return kit_rows.lines(
        study="item125", block=doc, inputs=doc["inputs"], by_fill={"model": arms}, verdict_fill="model",
        judged=span,
    )  # fmt: skip


def cmd_study(args) -> int:
    results = out_dir()
    inputs = Inputs(results / "path_requests.json")
    conn = chain_store()
    try:
        with study_run.reporter(125, args.smoke) as rep:
            arms = trades(inputs, conn, rep)
            read = inputs.fingerprint(conn)
    finally:
        conn.close()
    doc = result_doc(arms)
    doc["inputs"] = read
    kit_rows.write(Path(args.out).parent if args.out else results, rows_file(arms, doc), smoke=args.smoke)
    return study_run.write_result(doc, smoke=args.smoke, results=results, out=args.out)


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
