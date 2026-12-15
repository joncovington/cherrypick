"""tools/study_new.py (#1071): a study's skeleton carries its correction log, an unfilled RULE and its
CHAIN, as literals the suite reads without importing; nothing existing is overwritten."""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import study_new as sn  # noqa: E402


@pytest.fixture
def repo(tmp_path):
    (tmp_path / sn.SCRIPTS).mkdir(parents=True)
    (tmp_path / sn.TESTS).mkdir(parents=True)
    return tmp_path


def _literals(path: Path) -> dict:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            try:
                out[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                pass
    return out


def test_it_writes_a_script_and_a_test_that_parse(repo):
    script, test = sn.write("item78", "dividend_spread", repo=repo)
    assert script.as_posix() == "packages/backtest/scripts/dividend_spread_item78.py"
    assert test.as_posix() == "packages/backtest/tests/test_dividend_spread_item78_script.py"
    ast.parse((repo / script).read_text(encoding="utf-8"))
    ast.parse((repo / test).read_text(encoding="utf-8"))


def test_the_script_declares_its_log_an_unfilled_rule_and_its_chain(repo):
    script, _ = sn.write("item78", "dividend_spread", repo=repo)
    lit = _literals(repo / script)
    assert lit["REPLAY_CORRECTIONS"] == ()
    assert lit["RULE"]["t_bar"] is None and lit["RULE"]["tail"]["seed"] == 78
    # A new study is declared at the tail bar's current multiple; an observation copies its study's bars.
    assert lit["RULE"]["tail"]["max_ratio"] == 2.0
    minute, _ = sn.write("item79", "minute_study", repo=repo, minute=True)
    assert _literals(repo / minute)["RULE"]["tail"]["max_ratio"] == 2.0
    assert [s["step"] for s in lit["CHAIN"]] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]
    assert lit["CHAIN"][1]["task_args"]["limit"] == 20 and lit["CHAIN"][2]["args"] == ["study", "--smoke"]
    assert lit["CHAIN"][3]["task_args"] == {"requests": "{results}/path_requests.json"}


def _function(tree: ast.Module, name: str) -> ast.FunctionDef:
    return next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)


def _handoff(tree: ast.Module) -> ast.Call:
    """The `common.step(args, item, source, ...)` call `main` returns."""
    ret = next(n for n in _function(tree, "main").body if isinstance(n, ast.Return))
    assert isinstance(ret.value, ast.Call) and ast.unparse(ret.value.func) == "common.step", ast.unparse(ret)
    return ret.value


def _parse(tree: ast.Module) -> ast.Call:
    """`main`'s first line: `args = cli.parse(argv, plan=..., description=...)`."""
    first = _function(tree, "main").body[1]  # after the docstring
    assert isinstance(first, ast.Assign) and ast.unparse(first.targets[0]) == "args", ast.unparse(first)
    assert ast.unparse(first.value.func) == "cli.parse" and ast.unparse(first.value.args[0]) == "argv"
    return first.value


def _args(call: ast.Call) -> list[str]:
    return [ast.unparse(a) for a in call.args]


def _kw(call: ast.Call) -> dict[str, str]:
    return {k.arg: ast.unparse(k.value) for k in call.keywords}


GONE = {"out_dir", "chain_store", "cmd_plan", "cmd_study", "rows_file"}


@pytest.mark.parametrize("observation", [False, True])
def test_the_script_keeps_only_what_its_declaration_fills_and_hands_the_steps_to_the_kit(repo, observation):
    # The plumbing lives once in `study.common` (#2000): the script keeps what the declaration decides.
    script, _ = sn.write("item78", "dividend_spread", repo=repo, observation=observation)
    text = (repo / script).read_text(encoding="utf-8")
    tree = ast.parse(text)
    defs = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    assert defs == {"requests", "trades", "report", "result_doc", "main"}
    assert not GONE & defs and "argparse" not in text
    assigns = [t for n in tree.body if isinstance(n, ast.Assign) for t in n.targets]
    names = {t.id for t in assigns if isinstance(t, ast.Name)}
    assert names == ({"REPLAY_CORRECTIONS", "RULE", "CHAIN"} | ({"OBSERVATION"} if observation else set()))
    kit = [ast.unparse(n) for n in tree.body if isinstance(n, ast.ImportFrom) and "backtest" in n.module]
    shape = "chainsource, cli, common, observed" if observation else "chainsource, cli, common"
    assert kit == [f"from cherrypick.backtest.study import {shape}"]
    assert _kw(_parse(tree)) == {"plan": "True", "description": "__doc__.split('\\n\\n')[0]"}
    call = _handoff(tree)
    assert _args(call) == ["args", "78", "chainsource.source(requests)"]
    assert _kw(call) == {
        "trades": "trades",
        "result_doc": "result_doc",
        **({"kind": "observed.OBSERVED"} if observation else {}),
    }


def test_the_study_reports_its_progress(repo):
    # A queued study runs for hours; without a progress file the queue cannot tell slow from stuck.
    # Read as source: this job installs only pytest, so the script cannot be imported here. The run's
    # progress file is `common.step`'s, which hands it to `trades` (`test_study_common.py`).
    script, _ = sn.write("item78", "dividend_spread", repo=repo)
    tree = ast.parse((repo / script).read_text(encoding="utf-8"))
    assert [a.arg for a in _function(tree, "trades").args.args] == ["inputs", "conn", "rep"]
    assert _kw(_handoff(tree))["trades"] == "trades"
    doc = ast.get_docstring(_function(tree, "trades")) or ""
    assert "rep.split(" in doc and "key=symbol" in doc, "trades says to count overall and per symbol"


def _returned(tree: ast.Module, name: str) -> str:
    ret = next(n for n in _function(tree, name).body if isinstance(n, ast.Return))
    return ast.unparse(ret.value)


def test_what_the_study_reports_is_cut_to_the_parts_its_verdict_read(repo):
    # A figure over every row beside a verdict that left the holdout unread shows that holdout. The
    # cut is `common.result_doc`'s, tested on invented trades in `test_study_common.py`.
    script, _ = sn.write("item78", "dividend_spread", repo=repo)
    tree = ast.parse((repo / script).read_text(encoding="utf-8"))
    assert _returned(tree, "result_doc") == "common.result_doc(78, RULE, arms, report)"


def test_every_result_carries_the_long_run_over_the_parts_its_verdict_read(repo):
    # The year-by-year table beside the verdict (#1770) is `common.result_doc`'s, cut like `reported`.
    script, _ = sn.write("item78", "dividend_spread", repo=repo)
    tree = ast.parse((repo / script).read_text(encoding="utf-8"))
    assert "common.result_doc(" in _returned(tree, "result_doc")
    assert "long_run" not in ast.unparse(_function(tree, "result_doc"))
    # The VIX band split and the tail reference ride in that table: a scaffolded study writes neither.
    said = (repo / script).read_text(encoding="utf-8")
    assert "band_rows" not in said and "tail_reference" not in said


def test_the_result_is_one_the_queue_can_record_and_the_generated_test_holds_it_there(repo):
    # The queue records a verdict only from `core.studyresult`'s shape: the kit's block with each arm's
    # `why`. The generated test runs the same check on invented trades, so a declaration that breaks
    # the shape fails in CI, not after the study has run.
    script, test = sn.write("item78", "dividend_spread", repo=repo)
    tree = ast.parse((repo / script).read_text(encoding="utf-8"))
    assert _returned(tree, "result_doc") == "common.result_doc(78, RULE, arms, report)"
    assert _kw(_handoff(tree))["result_doc"] == "result_doc"
    check = _function(
        ast.parse((repo / test).read_text(encoding="utf-8")), "test_the_result_is_one_the_queue_can_record"
    )
    said = ast.unparse(check)
    assert "studyresult.declared_rule(" in said and "m.result_doc(" in said
    asserts = [ast.unparse(n) for n in ast.walk(check) if isinstance(n, ast.Assert)]
    assert asserts == ["assert studyresult.problems(doc, rule) == []"]


def test_the_result_is_written_by_the_kit_so_a_smoke_is_always_marked(repo):
    # The queue excuses a warm-up arm only on `"smoke": true`; `common.step` writes it through the kit's
    # one writer (`common.JUDGED`: `study_run.write_result`), and the script writes no result of its own.
    script, _ = sn.write("item78", "dividend_spread", repo=repo)
    text = (repo / script).read_text(encoding="utf-8")
    assert "kind" not in _kw(_handoff(ast.parse(text)))
    assert "write_result" not in text and "write_text" not in text


def test_it_prints_the_plan_sections_register_row_with_its_files(repo):
    paths = sn.write("item78", "dividend_spread", repo=repo)
    block = sn.register_block(paths)
    assert block.startswith("```register-row\n") and block.endswith("\n```")
    row = json.loads(block.removeprefix("```register-row\n").removesuffix("\n```"))
    assert row["scripts"] == ["packages/backtest/scripts/dividend_spread_item78.py"]
    assert row["tests"] == ["packages/backtest/tests/test_dividend_spread_item78_script.py"]
    # Only declaration fields: what the machine records (status, outcome) is never in the block.
    assert not {"status", "outcome", "recorded_at", "id", "study"} & set(row)


def test_nothing_is_overwritten(repo):
    sn.write("item78", "dividend_spread", repo=repo)
    with pytest.raises(SystemExit, match="already there"):
        sn.write("item78", "dividend_spread", repo=repo)


@pytest.mark.parametrize(
    "item, name", [("78", "x_y"), ("item78", "Bad-Name"), ("item78", "x_item78"), ("item78", "_x")]
)
def test_a_bad_item_or_name_is_refused(repo, item, name):
    with pytest.raises(SystemExit):
        sn.write(item, name, repo=repo)


def test_the_generated_test_carries_a_stall_test_that_fails_until_the_store_is_written(repo):
    # Not skipped: a study that supplies no store fails its generated test rather than shipping green.
    _, test = sn.write("item78", "dividend_spread", repo=repo)
    text = (repo / test).read_text(encoding="utf-8")
    tree = ast.parse(text)
    fn = _function(tree, "test_the_study_does_not_go_quiet")
    assert not fn.decorator_list
    store = _function(tree, "_small_store")
    assert any(isinstance(n, ast.Raise) for n in ast.walk(store)), "the store stub raises until filled"
    assert "_small_store(tmp_path)" in ast.unparse(fn)
    # The connection opens inside the guard: one opened before it counts nothing.
    guard = next(
        w for w in ast.walk(fn) if isinstance(w, ast.With) and "StallGuard" in ast.unparse(w.items[0])
    )
    assert "sqlite3.connect(" in ast.unparse(guard) and "m.trades(inputs, conn, rep)" in ast.unparse(guard)
    assert "guard.assert_quiet()" in ast.unparse(fn)


def test_the_study_writes_its_rows_file_beside_the_result(repo):
    # A study without a rows file cannot be compared with others (Compare › studies). The rows are
    # `common.step`'s default, `common.rows_file`; a script that needs its own passes `rows_file=`.
    script, _ = sn.write("item78", "dividend_spread", repo=repo)
    tree = ast.parse((repo / script).read_text(encoding="utf-8"))
    assert "rows_file" not in _kw(_handoff(tree))
    assert "kit_rows" not in (repo / script).read_text(encoding="utf-8")


@pytest.mark.parametrize("observation", [False, True])
def test_the_chain_writes_the_result_files_the_kit_writes(repo, observation):
    # The queue reads each step's `output`: the files `common.step` writes (`results.json`, `smoke.json`).
    script, _ = sn.write("item78", "dividend_spread", repo=repo, observation=observation)
    steps = {s["step"]: s for s in _literals(repo / script)["CHAIN"]}
    assert steps["study"]["output"] == "{results}/results.json"
    assert steps["smoke"]["output"] == "{results}/smoke.json"


# --------------------------------------------------------------------------- an observation (--observation)
def test_an_observation_declares_reading_bars_and_its_observation_unfilled(repo):
    script, test = sn.write("item78", "condor_beside", repo=repo, observation=True)
    ast.parse((repo / test).read_text(encoding="utf-8"))
    lit = _literals(repo / script)
    assert lit["REPLAY_CORRECTIONS"] == ()
    assert lit["RULE"] == {
        "t_bar": None,
        "min_n": None,
        "tail": {"per_year": None, "resamples": None, "seed": 78},
        "delta": None,
        "splits": [],
    }
    assert lit["OBSERVATION"] == {"replays": {}, "already_read": ""}
    assert [s["step"] for s in lit["CHAIN"]] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


def test_an_observation_writes_its_shape_its_rows_and_never_a_verdict(repo):
    script, _ = sn.write("item78", "condor_beside", repo=repo, observation=True)
    text = (repo / script).read_text(encoding="utf-8")
    tree = ast.parse(text)
    said = _returned(tree, "result_doc")
    assert said == "observed.observation_doc(78, RULE, OBSERVATION, arms, report, inputs)"
    assert "kit_rule" not in text and "with_reasons" not in text and "verdict_fill" not in text
    call = _kw(_handoff(tree))
    assert call["kind"] == "observed.OBSERVED" and "rows_file" not in call


def test_an_observations_generated_test_holds_it_to_the_observation_shape(repo):
    _, test = sn.write("item78", "condor_beside", repo=repo, observation=True)
    tree = ast.parse((repo / test).read_text(encoding="utf-8"))
    check = _function(tree, "test_the_result_is_an_observation")
    said = ast.unparse(check)
    assert "observationresult.declared(" in said and "m.result_doc(" in said
    asserts = [ast.unparse(n) for n in ast.walk(check) if isinstance(n, ast.Assert)]
    assert asserts == ["assert observationresult.problems(doc, rule, observation) == []"]
    assert not _function(tree, "test_the_study_does_not_go_quiet").decorator_list


def test_without_the_flag_the_files_are_the_studys_own(repo, tmp_path_factory):
    plain = sn.write("item78", "dividend_spread", repo=repo)
    other = tmp_path_factory.mktemp("other")
    (other / sn.SCRIPTS).mkdir(parents=True)
    (other / sn.TESTS).mkdir(parents=True)
    flagged = sn.write("item78", "dividend_spread", repo=other, observation=False)
    for a, b in zip(plain, flagged, strict=True):
        assert (repo / a).read_bytes() == (other / b).read_bytes()
    assert (repo / plain[0]).read_text(encoding="utf-8") == sn.SCRIPT.format(n="78")


def test_the_cli_takes_the_flag(repo, monkeypatch, capsys):
    monkeypatch.setattr(sn, "REPO", repo)
    monkeypatch.setattr(
        sn,
        "write",
        lambda item, name, observation=False, minute=False: (
            seen.append((observation, minute)) or [sn.SCRIPTS / "a.py", sn.TESTS / "b.py"]
        ),
    )
    seen: list[tuple[bool, bool]] = []
    sn.main(["item78", "condor_beside", "--observation"])
    sn.main(["item78", "dividend_spread"])
    sn.main(["item78", "pm_spread", "--minute"])
    assert seen == [(True, False), (False, False), (False, True)]


# --------------------------------------------------------------------------- a minute-store study (--minute)
def test_a_minute_study_declares_its_window_and_a_chain_with_no_fetch(repo):
    script, test = sn.write("item78", "pm_spread", repo=repo, minute=True)
    ast.parse((repo / test).read_text(encoding="utf-8"))
    lit = _literals(repo / script)
    assert lit["MINUTE"] == {"store": None, "from": None, "through": None, "smoke_sessions": 10}
    assert lit["RULE"]["t_bar"] is None and lit["RULE"]["tail"]["seed"] == 78
    assert lit["CHAIN"] == (
        {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
        {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
    )


def test_a_minute_study_hands_its_steps_to_the_kit_with_its_window(repo):
    script, _ = sn.write("item78", "pm_spread", repo=repo, minute=True)
    text = (repo / script).read_text(encoding="utf-8")
    tree = ast.parse(text)
    defs = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    assert defs == {"trades", "report", "result_doc", "main"}  # no requests: nothing is fetched
    kit = [ast.unparse(n) for n in tree.body if isinstance(n, ast.ImportFrom) and "backtest" in n.module]
    assert kit == ["from cherrypick.backtest.study import cli, common, minutesource"]
    assert _kw(_parse(tree))["plan"] == "False"  # nothing to plan: a minute study has `study` alone
    call = _handoff(tree)
    assert _args(call) == ["args", "78", "minutesource.source(MINUTE)"] and "kind" not in _kw(call)
    assert _returned(tree, "result_doc") == "common.result_doc(78, RULE, arms, report)"
    assert [a.arg for a in _function(tree, "trades").args.args] == ["inputs", "conn", "rep"]
    doc = ast.get_docstring(_function(tree, "trades")) or ""
    assert "inputs.saw(" in doc and "rep.split(" in doc and "key=symbol" in doc
    assert "argparse" not in text and "write_text" not in text


def test_a_minute_studys_generated_test_holds_its_shape_and_its_chain(repo):
    _, test = sn.write("item78", "pm_spread", repo=repo, minute=True)
    tree = ast.parse((repo / test).read_text(encoding="utf-8"))
    said = ast.unparse(_function(tree, "test_the_result_is_one_the_queue_can_record"))
    assert "studyresult.problems(doc, rule) == []" in said
    chain = ast.unparse(_function(tree, "test_the_chain_smokes_then_studies"))
    assert "['smoke', 'study']" in chain
    assert not _function(tree, "test_the_study_does_not_go_quiet").decorator_list


def test_a_minute_observation_is_refused(repo):
    with pytest.raises(SystemExit, match="minute"):
        sn.write("item78", "pm_spread", repo=repo, minute=True, observation=True)
