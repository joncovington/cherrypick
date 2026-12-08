"""`scripts/advisor_variants.py` end to end against a fake `claude` on PATH (#1548). No paid call.

The backtest's inputs and the register's rows come from other packages, which this package's CI job
does not install, so `_inputs` is stubbed with the shared fixture's inputs document
(`packages/backtest/tests/fixtures/advisor_variants/`). The advisor's own verbs run for real, by
subprocess, as the script runs them.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "advisor_variants.py"
SHARED = ROOT / "packages" / "backtest" / "tests" / "fixtures" / "advisor_variants"
INPUTS = json.loads((SHARED / "inputs.json").read_text(encoding="utf-8"))
REPLY = (SHARED / "reply.txt").read_text(encoding="utf-8")
STAMP = "2611291400"


def _module():
    spec = importlib.util.spec_from_file_location("advisor_variants", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _shim(directory: Path, body: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    payload = directory / "claude_impl.py"
    payload.write_text("import sys\nsys.stdin.read()\n" + body, encoding="utf-8")
    if sys.platform == "win32":
        (directory / "claude.bat").write_text(
            f'@echo off\r\n"{sys.executable}" "{payload}" %*\r\n', encoding="utf-8"
        )
    else:
        launcher = directory / "claude"
        launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{payload}" "$@"\n', encoding="utf-8")
        launcher.chmod(0o755)


ANSWER = json.dumps({"type": "result", "result": REPLY, "modelUsage": {"claude-test-1": {"costUSD": 1.0}}})
BODIES = {
    "good": f"print({ANSWER!r})",
    "garbage": "print('I could not think of anything.')",
    "angry": "sys.stderr.write('rate limited')\nsys.exit(1)",
}


@pytest.fixture
def script(tmp_home, tmp_path, monkeypatch):
    module = _module()
    monkeypatch.setattr(module, "_inputs", lambda name, run: (json.loads(json.dumps(INPUTS)), None))
    return module


def _main(module, tmp_path, monkeypatch, shim: str | None = "good", *extra: str) -> tuple[int, dict | str]:
    if shim:
        _shim(tmp_path / "bin", BODIES[shim])
        monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    else:
        monkeypatch.setenv("PATH", str(Path(sys.executable).parent))
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = module.main(
            ["--name", "fly", "--run", INPUTS["run"], "--stamp", STAMP, "--model", "opus", *extra]
        )
    text = buf.getvalue()
    try:
        return code, json.loads(text)
    except ValueError:
        return code, text


def _variants_dir(home: Path) -> Path:
    return home / "data" / "advisor" / "variants"


def test_a_reply_becomes_a_sealed_batch_beside_its_brief(script, tmp_home, tmp_path, monkeypatch):
    code, out = _main(script, tmp_path, monkeypatch)
    assert code == 0 and out["ok"], out
    assert [p["name"] for p in out["proposals"]] == ["later-entry", "take-forty", "wider-wings", "grid-stop"]
    assert [r["reason"] for r in out["refused"]] == ["protected_key:size"]
    assert out["model_id"] == "claude-test-1" and out["ideas"] == 1
    batch = json.loads(Path(out["batch"]).read_text(encoding="utf-8"))
    assert batch["model"] == "opus" and batch["model_id"] == "claude-test-1"
    assert batch["run"] == INPUTS["run"] and batch["split"] == INPUTS["split"]
    assert sorted(p.name for p in _variants_dir(tmp_home).iterdir()) == [
        f"variants-fly-{STAMP}.brief.json", f"variants-fly-{STAMP}.json", f"variants-fly-{STAMP}.raw.txt",
    ]  # fmt: skip


@pytest.mark.parametrize("shim,why", [("angry", "rate limited"), (None, "claude not on PATH")])
def test_no_reply_is_a_failure_that_writes_no_batch(script, tmp_home, tmp_path, monkeypatch, shim, why):
    code, out = _main(script, tmp_path, monkeypatch, shim)
    assert code == 1 and out["ok"] is False and why in out["error"]
    assert [p.name for p in _variants_dir(tmp_home).iterdir()] == [f"variants-fly-{STAMP}.brief.json"]


def test_an_unreadable_reply_is_kept_with_its_error_and_fails_the_row(
    script, tmp_home, tmp_path, monkeypatch
):
    code, out = _main(script, tmp_path, monkeypatch, "garbage")
    assert code == 1 and out["ok"] is False and out["error"].startswith("no readable reply")
    assert json.loads(Path(out["batch"]).read_text(encoding="utf-8"))["proposals"] == []


def test_inputs_that_cannot_be_read_ask_nothing_and_write_nothing(tmp_home, tmp_path, monkeypatch):
    module = _module()
    monkeypatch.setattr(module, "_inputs", lambda name, run: (None, "no Builder run 'x' of fly"))
    called = []
    monkeypatch.setattr(module._common, "run_claude_json", lambda *a, **k: called.append(1))
    code, out = _main(module, tmp_path, monkeypatch, None)
    assert code == 1 and out["error"] == "no Builder run 'x' of fly"
    assert not called and not _variants_dir(tmp_home).exists()


def test_a_dry_run_prints_the_prompt_and_inputs_and_writes_nothing(script, tmp_home, tmp_path, monkeypatch):
    code, out = _main(script, tmp_path, monkeypatch, None, "--dry-run")
    assert code == 0 and "--- prompt ---" in out and '"automation": "fly"' in out
    assert not _variants_dir(tmp_home).exists()


def test_the_inputs_join_the_register_rows_and_a_register_that_cannot_be_read_stops_it(monkeypatch):
    module = _module()
    answers = {
        "variant_replay inputs": ({k: v for k, v in INPUTS.items() if k != "register"}, None),
        "register-rows": ({"ok": True, "rows": [{"title": "fly: a stop at 3x", "status": "failed"}]}, None),
    }
    seen = []

    def fake(argv, *, label, timeout):
        seen.append((label, argv[1:]))
        return answers[label]

    monkeypatch.setattr(module._common, "run_json", fake)
    got, error = module._inputs("fly", INPUTS["run"])
    assert error is None and got["register"] == [{"title": "fly: a stop at 3x", "status": "failed"}]
    assert seen[0][1][-4:] == ["--name", "fly", "--run", INPUTS["run"]]
    assert seen[1][1][-3:] == ["register-rows", "--setup", "fly"]
    answers["register-rows"] = (None, "register-rows timed out after 300s")
    assert module._inputs("fly", INPUTS["run"]) == (None, "register-rows timed out after 300s")
    answers["variant_replay inputs"] = ({"ok": False, "error": "the licence does not allow new work"}, None)
    assert module._inputs("fly", INPUTS["run"]) == (None, "the licence does not allow new work")
    answers["variant_replay inputs"] = ({}, None)
    assert module._inputs("fly", INPUTS["run"]) == (
        None,
        "variant_replay inputs gave no inputs for this automation and run",
    ), "an empty answer is not inputs"


def test_a_command_that_dies_saying_nothing_is_a_failure_not_an_empty_answer():
    common = _module()._common
    argv = [sys.executable, "-c", "import sys; sys.stderr.write('boom'); sys.exit(3)"]
    doc, error = common.run_json(argv, label="x", timeout=60)
    assert doc is None and error.startswith("x exited 3") and "boom" in error
    refused = [
        sys.executable,
        "-c",
        "import json, sys; print(json.dumps({'ok': False, 'error': 'no'})); sys.exit(1)",
    ]
    assert common.run_json(refused, label="x", timeout=60) == ({"ok": False, "error": "no"}, None)


def test_the_model_gets_the_brief_and_no_tools(script, tmp_home, tmp_path, monkeypatch):
    """The brief is everything the model has, so the fence is on the argv `_common` builds, and
    asserted there: a deny-list of a few tools would leave Read, Grep and every configured MCP server
    reachable, every module's ledger included. Asserted on the argv rather than on what a shim
    received, because a Windows .bat launcher truncates a multi-line prompt at its first newline."""
    argv = script._common.claude_json_argv("claude", script.PROMPT, "opus")
    assert argv[argv.index("--tools") + 1] == "", "every built-in tool must be disabled"
    assert "--strict-mcp-config" in argv
    assert argv[argv.index("--mcp-config") + 1] == '{"mcpServers": {}}'
    assert "--disable-slash-commands" in argv
    assert argv[argv.index("--output-format") + 1] == "json"
    assert argv[argv.index("--model") + 1] == "opus"
    assert "--disallowed-tools" not in argv
    assert argv[-2:] == ["--tools", ""], "the empty argument stays last so nothing can be swallowed"
    calls = []

    def fake(payload, *, prompt, model, timeout):
        calls.append((json.loads(payload), prompt, model))
        return REPLY, "claude-test-1", None

    monkeypatch.setattr(script._common, "run_claude_json", fake)
    code, _out = _main(script, tmp_path, monkeypatch, None)
    assert code == 0
    payload, prompt, model = calls[0]
    assert payload["kind"] == "advisor-variants-brief" and payload["automation"] == "fly"
    assert prompt == script.PROMPT and model == "opus"


def test_the_model_id_is_the_answering_model_not_the_cli_housekeeping(script):
    # the CLI's real shape on a short reply: Haiku's housekeeping out-produced the answer in tokens
    out = {
        "result": "{}",
        "modelUsage": {
            "claude-haiku-4-5-20251001": {"outputTokens": 11, "costUSD": 0.00058},
            "claude-fable-5": {"outputTokens": 4, "costUSD": 0.47495},
        },
    }
    assert script._common.parse_claude_json(json.dumps(out)) == ("{}", "claude-fable-5")


def test_the_model_id_is_the_model_asked_even_when_another_cost_more(script):
    """A tool's own model (the advisor's, on a machine whose settings name one) can cost more than the
    answer. The id is the entry the asked-for name picks out: an alias inside the id, or the id itself;
    with no name, or none that matches, the most expensive entry, as before."""
    out = json.dumps(
        {
            "result": "{}",
            "modelUsage": {
                "claude-haiku-5-5": {"costUSD": 0.07},
                "claude-sonnet-5-5": {"costUSD": 0.31},
                "claude-fable-5-1": {"costUSD": 1.47},
            },
        }
    )
    parse = script._common.parse_claude_json
    assert parse(out, model="sonnet") == ("{}", "claude-sonnet-5-5")
    assert parse(out, model="claude-sonnet-5-5") == ("{}", "claude-sonnet-5-5")
    assert parse(out, model="opus") == ("{}", "claude-fable-5-1")
    assert parse(out) == ("{}", "claude-fable-5-1")
