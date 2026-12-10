"""The plumbing every study script carried its own copy of (#2000), for new and rebuilt studies.

- `out_dir`, `rate_reader`, `chain_store`, `two_sided` and `LICENSE`: each copied from a recorded
  script and pinned to it by `tests/test_study_common.py`.
- `cli`: a script's `plan` and `study` steps. `plan` writes `path_requests.json` from the script's
  `requests()`. `study` opens the run's progress file, hands the script's `trades(inputs, conn, rep)`
  its own requested paths, writes their fingerprint into the result as `inputs`, the rows beside it
  (`trades.jsonl`, none on a smoke) and the result (`smoke.json` marked on a smoke, else
  `results.json`).
- `result_doc` and `rows_file` (a judged study), `observation_doc` and `observation_rows_file` (an
  observation, never judged): the defaults a script's own `result_doc` calls and `cli` writes the
  rows with. A script replaces either by passing its own.

No finished script imports this module. The stamp (`orchestrator/studyversion.py`) counts this
module's own direct imports as an importer's, so an edit here, or to any module imported below
(the kit's `rule`, `run`, `rows`, `inputs` and `observation`; core's `treasury` and `jsonio`; the
backtest's `settings`), marks each importer's recorded result stale.
`orchestrator/tests/test_study_common_importers.py` holds the finished scripts off it; a rebuild
that moves one here names it there. The kit modules are imported absolutely: the stamp reads no
relative import.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections.abc import Callable
from datetime import date
from pathlib import Path

from cherrypick.core import treasury
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest import paths, settings
from cherrypick.backtest.study import observation as kit_obs
from cherrypick.backtest.study import rows as kit_rows
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run
from cherrypick.backtest.study.inputs import Inputs

Arms = dict[str, list[dict]]

#: The licence note a result carries (the wording 41 recorded scripts use).
LICENSE = "derived from licensed vendor data: never commit or publish"


def out_dir(item: int) -> Path:
    """The item's results folder, made if missing (item 122's)."""
    d = paths.results_dir() / "research" / f"item{item}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def rate_reader(stale_days: int) -> Callable[[str], float]:
    """The Treasury 3-month yield before a session, as a fraction, read once per session (item 92's).
    A yield more than `stale_days` before the session, or none, stops the run."""
    seen: dict[str, float] = {}

    def rate(session: str) -> float:
        if session not in seen:
            got = treasury.yield_before(session, "3m")
            if got is None or (date.fromisoformat(session) - got[0]).days > stale_days:
                raise SystemExit(f"no Treasury 3-month yield within {stale_days} days before {session}")
            seen[session] = got[1] / 100.0
        return seen[session]

    return rate


def chain_store() -> sqlite3.Connection:
    """The end-of-day chain store, opened read-only (item 127's)."""
    db = paths.vendor_dir(settings.load()) / "eod_chains.db"
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True)


def two_sided(q: dict | None) -> bool:
    """Quoted on both sides, a zero bid allowed (item 122's: a far long put can bid nothing). The
    positive-bid form is `core.legbars.two_sided`."""
    return bool(
        q and q["bid"] is not None and q["ask"] is not None and q["ask"] >= q["bid"] >= 0 and q["ask"] > 0
    )


# --------------------------------------------------------------------------- the result and its rows
def result_doc(item: int, rule: dict, arms: Arms, report: Callable[[list[dict]], dict]) -> dict:
    """A judged study's result: the kit's verdict block judged by `rule` with each arm's one-line
    `why` (the shape the queue records a verdict from, `cherrypick.core.studyresult`), beside the
    licence note, `report` over each arm's rows in the parts its verdict read, and the long run over
    the same parts (reported, never judged)."""
    block = study_run.with_reasons(kit_rule.evaluate(rule, arms))
    doc = {"licence": LICENSE, "item": item, **block}
    doc["reported"] = study_run.reported_beside(block, arms, rule["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, rule["splits"])
    return doc


def rows_file(item: int, arms: Arms, doc: dict) -> list[dict]:
    """A judged study's rows: each arm's trades over the run, cut to the parts its verdict read,
    under the one fill `model`."""
    days = sorted(r["date"] for rows in arms.values() for r in rows)
    span = {"from": days[0], "through": days[-1]} if days else {"from": "", "through": ""}
    return kit_rows.lines(
        study=f"item{item}", block=doc, inputs=doc["inputs"], by_fill={"model": arms}, verdict_fill="model",
        judged=span,
    )  # fmt: skip


def observation_doc(
    item: int, rule: dict, observation: dict, arms: Arms, report: Callable[[list[dict]], dict], inputs=None
) -> dict:
    """An observation's result (`cherrypick.core.observationresult`): `rule` and `observation` echoed,
    each arm's count and `report` over its rows, beside the licence note. No verdict."""
    beside = {"licence": LICENSE, "item": item, "reported": {a: report(rows) for a, rows in arms.items()}}
    return kit_obs.result_doc(rule=rule, observation=observation, arms=arms, inputs=inputs, beside=beside)


def observation_rows_file(item: int, arms: Arms, doc: dict) -> list[dict]:
    """An observation's rows: each arm's trades under the one fill `model`, in one unjudged window over
    the run."""
    days = sorted(r["date"] for rows in arms.values() for r in rows)
    windows = [{"key": "read", "from": days[0], "through": days[-1]}] if days else []
    return kit_obs.lines(study=f"item{item}", inputs=doc["inputs"], by_fill={"model": arms}, windows=windows)


# --------------------------------------------------------------------------- the steps
def _default_rows(item: int, observation: bool) -> Callable[[Arms, dict], list[dict]]:
    build = observation_rows_file if observation else rows_file
    return lambda arms, doc: build(item, arms, doc)


def cli(
    item: int,
    *,
    requests: Callable[[], list[dict]],
    trades: Callable[[Inputs, sqlite3.Connection, object], Arms],
    result_doc: Callable[[Arms], dict],
    rows_file: Callable[[Arms, dict], list[dict]] | None = None,
    observation: bool = False,
    description: str | None = None,
    argv: list[str] | None = None,
) -> int:
    """Run a study script's `plan` or `study` step from its command line. `result_doc(arms)` is the
    script's; `cli` puts the paths' fingerprint into it as `inputs`. `rows_file(arms, doc)` defaults
    to this module's `rows_file`, or `observation_rows_file` for an observation."""
    ap = argparse.ArgumentParser(description=description)
    sub = ap.add_subparsers(dest="step", required=True)
    sub.add_parser("plan").add_argument("--out", default=None)
    st = sub.add_parser("study")
    st.add_argument("--out", default=None)
    st.add_argument("--smoke", action="store_true", help="run on the sample fetched so far")
    args = ap.parse_args(argv)

    if args.step == "plan":
        path = Path(args.out) if args.out else out_dir(item) / "path_requests.json"
        write_text_atomic(path, json.dumps({"requests": requests()}, indent=1))
        print(json.dumps({"written": str(path)}))
        return 0

    results = out_dir(item)
    inputs = Inputs(results / "path_requests.json")
    conn = chain_store()
    try:
        with study_run.reporter(item, args.smoke) as rep:
            arms = trades(inputs, conn, rep)
            read = inputs.fingerprint(conn)
    finally:
        conn.close()
    doc = result_doc(arms)
    doc["inputs"] = read
    lines = (rows_file or _default_rows(item, observation))(arms, doc)
    kit_rows.write(Path(args.out).parent if args.out else results, lines, smoke=args.smoke)
    write = kit_obs.write_result if observation else study_run.write_result
    return write(doc, smoke=args.smoke, results=results, out=args.out)
