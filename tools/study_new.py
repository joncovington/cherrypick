"""Write a new research study's skeleton: its script and its test file (#1071).

    python tools/study_new.py item78 dividend_spread

writes `packages/backtest/scripts/dividend_spread_item78.py` and
`packages/backtest/tests/test_dividend_spread_item78_script.py`, and refuses if either exists. The
script carries everything the process now asks of a study, empty where the declaration decides:

- `REPLAY_CORRECTIONS = ()`, the correction log (`orchestrator/studyversion.py`);
- `RULE`, the pass rule as data (`cherrypick.backtest.study.rule`), every value `None` until the
  declaration fills it, so the study refuses to judge anything before then;
- `CHAIN`, the queue steps (plan, fetch the paths it requests, study), queued with
  `run.py queue-chain --script <path>`;
- `requests`, `trades` and `report`, for the declaration to write, and a `result_doc` handing to
  `study.common.result_doc`: the kit's verdict block (one run, cut at the rule's splits) with each
  arm's one-line `why` (the shape the queue records a verdict from, `cherrypick.core.studyresult`,
  which the test file holds it to) beside the licence note, a `reported` block whose every figure is
  computed from the rows in a part that arm's verdict read, so a holdout the verdict left unread is
  never in a result file, and a `long_run` block cut the same way (reported, never judged);
- a `main` parsing its command line with `study.cli` and handing the `plan` and `study` steps to
  `study.common.step` on `chainsource.source(requests)`, which writes the requests file,
  opens the progress file and hands it to `trades` (which counts its sessions overall and per symbol,
  so the queue shows how far a long run has got, its rate and ETA), and writes the rows beside the
  result and the result (a smoke marked `smoke: true`), so a new study cannot leave any of them out.
  The stamp counts `common`'s own imports as the script's (`orchestrator/studyversion.py`).
- a stall test that fails until the declaration fills `_small_store`: `trades` runs on a small invented
  store under the stall guard (`packages/backtest/tests/stall_guard.py`), so a step that scans between
  two reports fails.

`--observation` writes an observation's script and test instead, and `--minute` a study on a minute
store: a `MINUTE` window (store, first and last session, the smoke's sessions) in place of `requests`,
and a chain of the smoke then the study, since nothing is fetched.

It writes code only, then prints the plan section's `register-row` block with the study's script and
test filled in (`register_block`). The declaration fills the block's fields and the plan section, by
hand, in one PR; the register on the machine that runs the study imports the row from that block. This
tool touches neither, and never reads licensed data.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = Path("packages/backtest/scripts")
TESTS = Path("packages/backtest/tests")
ITEM = re.compile(r"^item(\d+)$")
NAME = re.compile(r"^[a-z][a-z0-9_]*[a-z0-9]$")

SCRIPT = '''"""Item {n}: TITLE (one line, as the plan's heading).

The declaration is research/edge-hypotheses-plan.md section {n}; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

- `plan`: write the chain-path requests this study needs (`{{results}}/path_requests.json`).
- `study`: one run over the whole history, judged by the declared RULE (the study kit's three bars,
  cut at its splits), written to `{{results}}/results.json` as the kit's verdict block.
"""

from __future__ import annotations

import sys

from cherrypick.backtest.study import chainsource, cli, common

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, filled by the declaration before any run. Every None must become a value:
#: the kit refuses a rule with one, so nothing is judged until the declaration says how.
RULE = {{
    "t_bar": None,
    "min_n": None,
    "holdout_min_n": None,
    "tail": {{"per_year": None, "resamples": None, "seed": {n}}},
    "delta": None,
    "splits": [],
}}

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`.
#: A sample of the paths is fetched first and the study runs on it (`smoke`), so a crash or an arm that
#: judges no trades shows in minutes, not after the whole fetch (#1072); the queue's study-first
#: rule runs the smoke as soon as the sample is in.
CHAIN = (
    {{"step": "plan", "kind": "script", "args": ["plan"], "output": "{{results}}/path_requests.json"}},
    {{
        "step": "fetch-sample",
        "kind": "fetch-chain-paths",
        "task_args": {{"requests": "{{results}}/path_requests.json", "limit": 20}},
    }},
    {{"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{{results}}/smoke.json"}},
    {{
        "step": "fetch-chains",
        "kind": "fetch-chain-paths",
        "task_args": {{"requests": "{{results}}/path_requests.json"}},
    }},
    {{"step": "study", "kind": "script", "args": ["study"], "output": "{{results}}/results.json"}},
)


def requests() -> list[dict]:
    """The chain paths the study reads: one request per expiry path (see `fetch-chain-paths`)."""
    raise NotImplementedError("item {n}: list the paths the declaration needs")


def trades(inputs: chainsource.Inputs, conn, rep) -> dict[str, list[dict]]:
    """Each arm's trades from one run over the whole history, each with its entry `date`, `net`,
    `bp`, `days`, `rate` and, when the delta bar applies, `financed` (see the kit's `rule`). Read
    the store only through `inputs` (`inputs.sessions`, `inputs.chain`): the paths this study asked
    for, never another study's.

    Report as it goes, overall and per symbol: `rep.split("sessions", [symbol for each (symbol,
    session) to replay], unit="days")` before the loop and `rep.advance("sessions", key=symbol,
    current=day)` after each one (open an inner phase for any loop that repeats per session, such as
    placebo draws), so the queue can tell a slow run from a stuck one, and which symbol it is on.

    Where every trade also has a price at mid, return `common.Fills(model=arms, mid=mid_arms)`: the
    verdict reads `model` only, and the rows file carries `mid` beside it for Compare › studies."""
    raise NotImplementedError("item {n}: replay the declared rule")


def report(rows: list[dict]) -> dict:
    """What the study reports beside the verdict for one arm. `common.result_doc` hands it only the
    rows in a part that arm's verdict read, so no figure here shows a holdout the verdict left unread.
    Counts only, until the declaration names what else is reported."""
    return {{"n": len(rows)}}


def result_doc(arms: dict[str, list[dict]]) -> dict:
    """The result: the kit's verdict block judged by RULE with each arm's one-line `why`, the shape the
    queue records a verdict from (`cherrypick.core.studyresult`), and what is reported beside it, cut
    to the parts each arm's verdict read (`common.result_doc`). A study's own keys go here."""
    return common.result_doc({n}, RULE, arms, report)


def main(argv: list[str] | None = None) -> int:
    """`plan` and `study` (`--smoke`, `--out`), run by the kit (`common.step`): the requests file, the
    progress file, the rows beside the result (`trades.jsonl`) and the result, a smoke marked."""
    args = cli.parse(argv, plan=True, description=__doc__.split("\\n\\n")[0])
    return common.step(args, {n}, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
'''

TEST = '''"""Item {n}'s script ({stem}.py): invented trades only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest
from cherrypick.core import progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "{stem}", Path(__file__).resolve().parents[1] / "scripts" / "{stem}.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def test_the_declared_rule_is_complete():
    # Fails until the declaration fills every value of RULE.
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    # Fails until the declaration fills RULE. The queue records the verdict only from this shape, and
    # holds the smoke to it: a result outside it is a study recorded by hand.
    rows = [
        {{"date": f"2024-01-{{d:02d}}", "net": 1.0, "bp": 100.0, "days": 1, "rate": 0.0, "financed": 0.0}}
        for d in range(2, 9)
    ]
    doc = json.loads(json.dumps(m.result_doc({{"arm": rows}}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


@pytest.mark.skip(reason="item {n}: write the replay's tests on invented trades")
def test_the_replay():
    raise AssertionError


def _small_store(tmp_path):
    """Many rows under few sessions, so a scan of the store costs far more than a seek: write them to a
    SQLite file under `tmp_path` and return `(inputs, path_to_the_file)`. Do not open the file here: the
    test opens it under the guard, and a connection opened before the guard counts nothing."""
    raise NotImplementedError("item {n}: build the small invented store the stall test runs `trades` on")


def test_the_study_does_not_go_quiet(tmp_path):
    # Fails until `_small_store` is written: a study that cannot show it reports as it goes is not done.
    inputs, db = _small_store(tmp_path)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item{n}-stall") as rep:
                m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()
'''

MINUTE_SCRIPT = '''"""Item {n}: TITLE (one line, as the plan's heading).

The declaration is research/edge-hypotheses-plan.md section {n}; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

A minute-store study: it reads the full sessions of MINUTE's window from one store the suite keeps
current, so nothing is planned or fetched.

- `study`: one run over the window, judged by the declared RULE (the study kit's three bars, cut at its
  splits), written to `{{results}}/results.json` as the kit's verdict block.
- `study --smoke`: the window's first `smoke_sessions` sessions, to `{{results}}/smoke.json`.
"""

from __future__ import annotations

import sys

from cherrypick.backtest.study import cli, common, minutesource

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, filled by the declaration before any run. Every None must become a value:
#: the kit refuses a rule with one, so nothing is judged until the declaration says how.
RULE = {{
    "t_bar": None,
    "min_n": None,
    "holdout_min_n": None,
    "tail": {{"per_year": None, "resamples": None, "seed": {n}}},
    "delta": None,
    "splits": [],
}}

#: What the study reads, filled by the declaration: the store's file under the vendor folder (one the
#: suite keeps current, `stores.REFRESHED`), the first and last session of its window, and how many
#: sessions the smoke reads.
MINUTE = {{"store": None, "from": None, "through": None, "smoke_sessions": 10}}

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`: the smoke first, so a
#: crash or an arm that judges no trades shows in minutes, not after the whole run.
CHAIN = (
    {{"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{{results}}/smoke.json"}},
    {{"step": "study", "kind": "script", "args": ["study"], "output": "{{results}}/results.json"}},
)


def trades(inputs: minutesource.MinuteInputs, conn, rep) -> dict[str, list[dict]]:
    """Each arm's trades from one run over `inputs.sessions`, each with its entry `date`, `net`,
    `bp`, `days`, `rate` and, when the delta bar applies, `financed` (see the kit's `rule`). Read
    `conn` (the store, read-only) one session at a time, and hand what was read of each session to
    `inputs.saw(...)`, by value and in order, so the result's `inputs` moves when the data does.

    Report as it goes, overall and per symbol: `rep.split("sessions", [symbol for each (symbol,
    session) to replay], unit="days")` before the loop and `rep.advance("sessions", key=symbol,
    current=day)` after each one (open an inner phase for any loop that repeats per session, such as
    the minutes of one), so the queue can tell a slow run from a stuck one, and which symbol it is on.

    Where every trade also has a price at mid, return `common.Fills(model=arms, mid=mid_arms)`: the
    verdict reads `model` only, and the rows file carries `mid` beside it for Compare › studies."""
    raise NotImplementedError("item {n}: replay the declared rule")


def report(rows: list[dict]) -> dict:
    """What the study reports beside the verdict for one arm. `common.result_doc` hands it only the
    rows in a part that arm's verdict read, so no figure here shows a holdout the verdict left unread.
    Counts only, until the declaration names what else is reported."""
    return {{"n": len(rows)}}


def result_doc(arms: dict[str, list[dict]]) -> dict:
    """The result: the kit's verdict block judged by RULE with each arm's one-line `why`, the shape the
    queue records a verdict from (`cherrypick.core.studyresult`), and what is reported beside it, cut
    to the parts each arm's verdict read (`common.result_doc`). A study's own keys go here."""
    return common.result_doc({n}, RULE, arms, report)


def main(argv: list[str] | None = None) -> int:
    """`study` (`--smoke`, `--out`), run by the kit (`common.step`): the store opened read-only, the
    progress file, the rows beside the result (`trades.jsonl`) and the result, a smoke marked."""
    args = cli.parse(argv, plan=False, description=__doc__.split("\\n\\n")[0])
    return common.step(args, {n}, minutesource.source(MINUTE), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
'''

#: A minute-store study's test file: the same nodes, its chain a smoke then the study.
MINUTE_TEST = TEST.replace(
    """def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]""",
    """def test_the_chain_smokes_then_studies():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]""",
)
assert MINUTE_TEST != TEST

OBSERVATION_SCRIPT = '''"""Item {n}: TITLE (one line, as the plan's heading).

An observation: declared and run, never judged.

The declaration is research/edge-hypotheses-plan.md section {n}; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

- `plan`: write the chain-path requests this study needs (`{{results}}/path_requests.json`).
- `study`: one run over its sessions, written to `{{results}}/results.json` in the observation shape
  (`cherrypick.core.observationresult`): each arm's trades and no verdict. Compare › studies reads it
  on RULE's bars beside the studies it is set against; nothing judges it.
"""

from __future__ import annotations

import sys

from cherrypick.backtest.study import chainsource, cli, common, observed

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The reading bars a comparison reads this observation on, filled by the declaration: the study kit's
#: keys with no split, as the studies it sits beside declare them. A reading rule, never a pass rule.
RULE = {{
    "t_bar": None,
    "min_n": None,
    "tail": {{"per_year": None, "resamples": None, "seed": {n}}},
    "delta": None,
    "splits": [],
}}

#: What it replays and what was read before, filled by the declaration: each arm that replays another
#: study's arm as {{"study": "itemNN", "arm": "<arm>"}}, and one line of words naming the sessions another
#: study already judged or replayed ("" when none). No figures.
OBSERVATION = {{"replays": {{}}, "already_read": ""}}

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`.
#: A sample of the paths is fetched first and the study runs on it (`smoke`), so a crash or an arm that
#: trades nothing shows in minutes, not after the whole fetch (#1072).
CHAIN = (
    {{"step": "plan", "kind": "script", "args": ["plan"], "output": "{{results}}/path_requests.json"}},
    {{
        "step": "fetch-sample",
        "kind": "fetch-chain-paths",
        "task_args": {{"requests": "{{results}}/path_requests.json", "limit": 20}},
    }},
    {{"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{{results}}/smoke.json"}},
    {{
        "step": "fetch-chains",
        "kind": "fetch-chain-paths",
        "task_args": {{"requests": "{{results}}/path_requests.json"}},
    }},
    {{"step": "study", "kind": "script", "args": ["study"], "output": "{{results}}/results.json"}},
)


def requests() -> list[dict]:
    """The chain paths the study reads: one request per expiry path (see `fetch-chain-paths`)."""
    raise NotImplementedError("item {n}: list the paths the declaration needs")


def trades(inputs: chainsource.Inputs, conn, rep) -> dict[str, list[dict]]:
    """Each arm's trades from one run over its sessions, each with its entry `date`, `net`, `bp`,
    `days`, `rate` and, when the delta bar applies, `financed` (the kit's row fields). An arm that
    replays another study's arm (OBSERVATION's `replays`) trades as that arm does. Read the store only
    through `inputs` (`inputs.sessions`, `inputs.chain`): the paths this study asked for.

    Report as it goes, overall and per symbol: `rep.split("sessions", [symbol for each (symbol,
    session) to replay], unit="days")` before the loop and `rep.advance("sessions", key=symbol,
    current=day)` after each one, so the queue can tell a slow run from a stuck one. Where every trade
    also has a price at mid, return `common.Fills(model=arms, mid=mid_arms)`: its count and what is
    reported are `model`'s, and the rows file carries `mid` beside it."""
    raise NotImplementedError("item {n}: replay the declared structure")


def report(rows: list[dict]) -> dict:
    """What the study reports beside its trades for one arm: counts only, until the declaration names
    what else is reported. Never a verdict, parts or a why."""
    return {{"n": len(rows)}}


def result_doc(arms: dict[str, list[dict]], inputs=None) -> dict:
    """The result in the observation shape (`cherrypick.core.observationresult`): RULE and OBSERVATION
    echoed, each arm's count and what is reported beside it (`observed.observation_doc`). No verdict: an
    observation is never judged."""
    return observed.observation_doc({n}, RULE, OBSERVATION, arms, report, inputs)


def main(argv: list[str] | None = None) -> int:
    """`plan` and `study` (`--smoke`, `--out`), run by the kit (`common.step`): the requests file, the
    progress file, the rows beside the result (`trades.jsonl`, one unjudged window) and the result, a
    smoke marked."""
    args = cli.parse(argv, plan=True, description=__doc__.split("\\n\\n")[0])
    return common.step(
        args, {n}, chainsource.source(requests), trades=trades, result_doc=result_doc, kind=observed.OBSERVED
    )


if __name__ == "__main__":
    sys.exit(main())
'''

OBSERVATION_TEST = '''"""Item {n}'s observation ({stem}.py): invented trades only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest
from cherrypick.core import observationresult, progress
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "{stem}", Path(__file__).resolve().parents[1] / "scripts" / "{stem}.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def test_the_reading_bars_are_complete():
    # Fails until the declaration fills every value of RULE.
    kit_rule.check_rule(m.RULE)


def test_the_result_is_an_observation():
    # The queue records an observation only from this shape, and holds the smoke to it.
    rows = [
        {{"date": f"2024-01-{{d:02d}}", "net": 1.0, "bp": 100.0, "days": 1, "rate": 0.0, "financed": 0.0}}
        for d in range(2, 9)
    ]
    doc = json.loads(json.dumps(m.result_doc({{"arm": rows}}, "inputs"), default=str))
    rule, observation = observationresult.declared(Path(m.__file__).read_text(encoding="utf-8"))
    assert observationresult.problems(doc, rule, observation) == []


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


@pytest.mark.skip(reason="item {n}: write the replay's tests on invented trades")
def test_the_replay():
    raise AssertionError


def _small_store(tmp_path):
    """Many rows under few sessions, so a scan of the store costs far more than a seek: write them to a
    SQLite file under `tmp_path` and return `(inputs, path_to_the_file)`. Do not open the file here: the
    test opens it under the guard, and a connection opened before the guard counts nothing."""
    raise NotImplementedError("item {n}: build the small invented store the stall test runs `trades` on")


def test_the_study_does_not_go_quiet(tmp_path):
    # Fails until `_small_store` is written: a study that cannot show it reports as it goes is not done.
    inputs, db = _small_store(tmp_path)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item{n}-stall") as rep:
                m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()
'''


def paths_for(item: str, name: str) -> tuple[Path, Path]:
    stem = f"{name}_{item}"
    return SCRIPTS / f"{stem}.py", TESTS / f"test_{stem}_script.py"


def write(
    item: str, name: str, *, repo: Path = REPO, observation: bool = False, minute: bool = False
) -> list[Path]:
    m = ITEM.match(item)
    if not m:
        raise SystemExit(f"{item!r}: the study is itemNN")
    if not NAME.match(name) or name.endswith(f"_{item}"):
        raise SystemExit(f"{name!r}: a lowercase snake_case name, without the item number")
    if observation and minute:
        raise SystemExit("--minute writes a judged study; an observation reads chains (--observation)")
    script, test = paths_for(item, name)
    existing = [p for p in (script, test) if (repo / p).exists()]
    if existing:
        raise SystemExit(f"already there: {', '.join(str(p) for p in existing)}")
    n, stem = m.group(1), script.stem
    if observation:
        script_text, test_text = OBSERVATION_SCRIPT, OBSERVATION_TEST
    elif minute:
        script_text, test_text = MINUTE_SCRIPT, MINUTE_TEST
    else:
        script_text, test_text = SCRIPT, TEST
    (repo / script).write_text(script_text.format(n=n), encoding="utf-8")
    (repo / test).write_text(test_text.format(n=n, stem=stem), encoding="utf-8")
    return [script, test]


def register_block(paths: list[Path]) -> str:
    """The plan section's `register-row` block for the study, its scripts and tests filled and every
    declared field empty: the declaration fills them. The register on the machine that runs the
    study imports it (`hypotheses.plan_rows`)."""
    row = {
        "title": "",
        "legacy": False,
        "setup": "",
        "side": "",
        "structure": "",
        "window": "",
        "measure": "",
        "expected": "",
        "sample": "",
        "rule": "",
        "mechanism": "",
        "card": {"purpose": "", "hypothesis": "", "hope": "", "if_pass": "", "if_fail": ""},
        "rivals": [{"explanation": "", "check": ""}],
        "scripts": [paths[0].as_posix()],
        "tests": [paths[1].as_posix()],
        "results": [],
    }
    return "```register-row\n" + json.dumps(row, indent=2) + "\n```"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("item", help="the study, itemNN (take NN from `cherrypick hypotheses`' next_id)")
    ap.add_argument("name", help="what it studies, snake_case (dividend_spread)")
    ap.add_argument(
        "--observation",
        action="store_true",
        help="an observation: declared and run, never judged (cherrypick.core.observationresult)",
    )
    ap.add_argument(
        "--minute",
        action="store_true",
        help="a study on a minute store (MINUTE's window, read-only): no plan, no fetch",
    )
    args = ap.parse_args(argv)
    paths = write(args.item, args.name, observation=args.observation, minute=args.minute)
    for p in paths:
        print(p.as_posix())
    print("\nThe plan section's register row, to fill and put in the section:\n")
    print(register_block(paths))
    return 0


if __name__ == "__main__":
    sys.exit(main())
