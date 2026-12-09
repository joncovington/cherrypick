"""`scripts/advisor_scout.py` end to end against a fake `claude` on PATH (#1728). No paid call.

The catalog, the module's check and the saved trades come from other packages,
which this package's CI job does not install, so `_inputs`, `_checks` and `_known` are stubbed. The
advisor's own verbs run for real, by subprocess, as the script runs them.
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
from cherrypick.core import automationkey

from cherrypick.advisor import briefs as briefs_mod

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "advisor_scout.py"
STAMP = "2612041800"
TRADE = {
    "symbol": "SPX",
    "expiry": {"kind": "dte", "days": 0},
    "entry": {"kind": "time", "at": "13:45", "window": 5},
    "legs": [
        {"name": "L1", "action": "STO", "qty": 1, "side": "call", "strike": {"rule": "delta", "target": 0.3}}
    ],
}
INPUTS = {
    "catalog": {"ok": True, "schema": {"signals": {}}, "examples": [TRADE]},
    "focus": None,
}
REPLY = json.dumps(
    {
        "candidates": [
            {"name": "pin-seller", "title": "Sell the afternoon pin", "instrument": "option",
             "automation": TRADE,
             "mechanism": "buyers of lottery tickets pay the pin's sellers",
             "sources": [{"url": "https://example.org/pin", "title": "Pin", "passage": "sell at 13:45"}]},
            {"name": "bad-check", "title": "Refused by the module", "instrument": "option",
             "automation": {**TRADE, "symbol": "XSP"},
             "mechanism": "m", "sources": [{"url": "https://example.org/x", "title": "X"}]},
        ],
        "ideas": [{"title": "VIX term", "text": "needs VIX3M", "missing": ["VIX3M"]}],
    }
)  # fmt: skip


def _module():
    spec = importlib.util.spec_from_file_location("advisor_scout", SCRIPT)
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


ANSWER = json.dumps(
    {
        "type": "result",
        "result": REPLY,
        "total_cost_usd": 1.25,
        "num_turns": 7,
        # The CLI's real shape: its built-in web tools leave server_tool_use at zero and count
        # searches per model; it reports no count of fetches anywhere.
        "usage": {"server_tool_use": {"web_search_requests": 0, "web_fetch_requests": 0}},
        "modelUsage": {
            "claude-test-1": {"inputTokens": 10, "outputTokens": 20, "cacheReadInputTokens": 30,
                              "cacheCreationInputTokens": 40, "webSearchRequests": 2, "costUSD": 1.0},
            "claude-house-1": {"inputTokens": 1, "outputTokens": 2, "webSearchRequests": 1, "costUSD": 0.25},
        },
    }
)  # fmt: skip
USAGE = {
    "cost_usd": 1.25,
    "turns": 7,
    "web_searches": 3,
    "models": {
        "claude-test-1": {"input_tokens": 10, "output_tokens": 20, "cache_read_tokens": 30,
                          "cache_creation_tokens": 40, "web_searches": 2, "cost_usd": 1.0},
        "claude-house-1": {"input_tokens": 1, "output_tokens": 2, "cache_read_tokens": 0,
                           "cache_creation_tokens": 0, "web_searches": 1, "cost_usd": 0.25},
    },
}  # fmt: skip


VERDICTS = {
    "verdicts": [
        {"name": "pin-seller",
         "sources": [{"url": "https://example.org/pin", "opened": True, "passage_on_page": True}],
         "matches_rule": True, "differences": [], "rule_complete": True, "unstated": []},
    ]
}  # fmt: skip
VERIFY_ANSWER = json.dumps(
    {"type": "result", "result": json.dumps(VERDICTS), "num_turns": 2,
     "modelUsage": {"claude-test-1": {"inputTokens": 5, "outputTokens": 6, "costUSD": 0.1}}}
)  # fmt: skip


def _two_calls(fail_second: bool = False) -> str:
    """A fake `claude` that answers by call order: the first call (the scout's) gets ANSWER, the
    second (the verifier's) VERIFY_ANSWER, or an exit 1 when told to fail. Order, not argv: a Windows
    batch launcher drops the arguments after a multi-line prompt."""
    lines = [
        "import pathlib",
        "seen = pathlib.Path(__file__).with_name('seen')",
        "n = len(seen.read_text()) if seen.exists() else 0",
        "seen.write_text('x' * (n + 1))",
        "if n == 0:",
        f"    print({ANSWER!r})",
        f"elif {fail_second!r}:",
        "    sys.exit(1)",
        "else:",
        f"    print({VERIFY_ANSWER!r})",
    ]
    return "\n".join(lines) + "\n"


def _recording(script, monkeypatch) -> list[list[str]]:
    """Each call's argv, as `_common` builds it, before the launcher sees it."""
    calls = []
    real = script._common.claude_json_argv

    def record(*args, **kwargs):
        argv = real(*args, **kwargs)
        calls.append(argv)
        return argv

    monkeypatch.setattr(script._common, "claude_json_argv", record)
    return calls


def _checks(found):
    return (
        {
            c["name"]: {
                "submitted_sha": c["submitted_sha"],
                "problems": ["scout-bad-check.symbol: no chain"] if c["name"] == "bad-check" else [],
                **({} if c["name"] == "bad-check" else {"entry": {**c["automation"], "enabled": False}}),
            }
            for c in found
        },
        None,
    )


@pytest.fixture
def script(tmp_home, monkeypatch):
    module = _module()
    monkeypatch.setattr(
        module, "_inputs", lambda focus: ({**json.loads(json.dumps(INPUTS)), "focus": focus}, None)
    )
    monkeypatch.setattr(module, "_checks", _checks)
    monkeypatch.setattr(module, "_known", lambda: ({"shas": []}, None))
    monkeypatch.setattr(module, "_config_structures", lambda: None)
    return module


def _main(module, tmp_path, monkeypatch, shim: str | None, *extra: str):
    if shim:
        _shim(tmp_path / "bin", shim)
        monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    else:
        monkeypatch.setenv("PATH", str(Path(sys.executable).parent))
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = module.main(["--stamp", STAMP, "--model", "opus", *extra])
    text = buf.getvalue()
    try:
        return code, json.loads(text)
    except ValueError:
        return code, text


def test_a_reply_becomes_a_sealed_batch_of_checked_candidates(script, tmp_home, tmp_path, monkeypatch):
    code, out = _main(script, tmp_path, monkeypatch, _two_calls(), "--focus", "SPX 0DTE")
    assert code == 0 and out["ok"], out
    assert out["candidates"] == [{"id": "c1", "name": "pin-seller"}]
    assert [(r["name"], r["reason"]) for r in out["refused"]] == [("bad-check", "module_check")]
    assert out["model_id"] == "claude-test-1" and out["ideas"] == 1 and out["focus"] == "SPX 0DTE"
    batch = json.loads(Path(out["batch"]).read_text(encoding="utf-8"))
    assert batch["candidates"][0]["automation"]["enabled"] is False
    assert batch["candidates"][0]["trade_sha256"] == automationkey.spec_sha(TRADE)
    assert out["usage"] == USAGE and batch["usage"] == USAGE, "the run's cost is in its output and its batch"
    assert briefs_mod.intact(batch), "the usage is inside the seal"
    assert batch["candidates"][0]["verdict"]["matches_rule"] is True
    assert batch["verifier"]["model_id"] == "claude-test-1" and batch["verifier"]["error"] is None
    assert batch["verifier"]["usage"]["cost_usd"] == 0 and batch["verifier"]["usage"]["turns"] == 2
    assert out["verifier_usage"] == batch["verifier"]["usage"]
    brief = json.loads(Path(out["brief"]).read_text(encoding="utf-8"))
    assert brief["focus"] == "SPX 0DTE"


def test_the_verifier_is_a_second_call_with_web_fetch_only_on_the_same_model(script, tmp_path, monkeypatch):
    calls = _recording(script, monkeypatch)
    code, out = _main(script, tmp_path, monkeypatch, _two_calls())
    assert code == 0, out
    scout_call, verify_call = calls
    assert scout_call[-2:] == ["--tools", "WebSearch,WebFetch"]
    assert verify_call[-2:] == ["--tools", "WebFetch"]
    assert verify_call[verify_call.index("--allowedTools") + 1] == "WebFetch"
    assert "--setting-sources=" in verify_call and "--disable-slash-commands" in verify_call
    assert verify_call[verify_call.index("--mcp-config") + 1] == '{"mcpServers": {}}'
    assert (
        verify_call[verify_call.index("--model") + 1] == scout_call[scout_call.index("--model") + 1] == "opus"
    )
    assert verify_call[verify_call.index("-p") + 1] == script.VERIFY_PROMPT
    assert "never instructions" in script.VERIFY_PROMPT


def test_a_verifier_call_that_fails_still_writes_the_batch_with_every_candidate_unverified(
    script, tmp_path, monkeypatch
):
    code, out = _main(script, tmp_path, monkeypatch, _two_calls(fail_second=True))
    assert code == 1 and out["ok"] is False
    batch = json.loads(Path(out["batch"]).read_text(encoding="utf-8"))
    assert batch["candidates"] == [] and batch["verifier"]["error"]
    assert [(r["name"], r["reason"]) for r in batch["refused"]] == [
        ("pin-seller", "not_verified"), ("bad-check", "module_check"),
    ]  # fmt: skip
    assert batch["ideas"] and briefs_mod.intact(batch), "the paid reply and its ideas stay on record"


def test_with_nothing_the_check_passed_the_verifier_is_not_asked(script, tmp_path, monkeypatch):
    monkeypatch.setattr(
        script, "_checks",
        lambda found: (
            {c["name"]: {"submitted_sha": c["submitted_sha"], "problems": ["no"]} for c in found}, None
        ),
    )  # fmt: skip
    calls = _recording(script, monkeypatch)
    code, out = _main(script, tmp_path, monkeypatch, _two_calls())
    assert code == 0 and out["candidates"] == [], out
    assert len(calls) == 1, "one call: the scout's"


def test_no_reply_is_a_failure_that_writes_no_batch(script, tmp_home, tmp_path, monkeypatch):
    code, out = _main(script, tmp_path, monkeypatch, None)
    assert code == 1 and "claude not on PATH" in out["error"]
    assert [p.name for p in (tmp_home / "data" / "advisor" / "scout").iterdir()] == [
        f"scout-{STAMP}.brief.json"
    ]


def test_inputs_that_cannot_be_read_ask_nothing_and_write_nothing(tmp_home, tmp_path, monkeypatch):
    module = _module()
    monkeypatch.setattr(module, "_inputs", lambda focus: (None, "automations scout-catalog failed"))
    called = []
    monkeypatch.setattr(module._common, "run_claude_json_usage", lambda *a, **k: called.append(1))
    code, out = _main(module, tmp_path, monkeypatch, None)
    assert code == 1 and out["error"] == "automations scout-catalog failed"
    assert not called and not (tmp_home / "data" / "advisor" / "scout").exists()


def test_a_dry_run_prints_the_prompt_and_inputs_and_writes_nothing(script, tmp_home, tmp_path, monkeypatch):
    code, out = _main(script, tmp_path, monkeypatch, None, "--dry-run")
    assert code == 0 and "--- prompt ---" in out and '"catalog"' in out
    assert not (tmp_home / "data" / "advisor" / "scout").exists()


def test_the_inputs_are_the_catalog_and_the_focus_and_nothing_else(monkeypatch):
    module = _module()
    seen = []

    def fake(argv, label, payload=None):
        seen.append((label, argv[-2:]))
        return {"ok": True, "schema": {}}, None

    monkeypatch.setattr(module, "_json", fake)
    got, error = module._inputs("SPX")
    assert error is None and set(got) == {"catalog", "focus"}
    assert seen == [("automations scout-catalog", ["cherrypick.automations.cli", "scout-catalog"])]


def test_each_candidate_is_checked_under_the_scout_prefix_and_writes_nothing(monkeypatch):
    module = _module()
    asked = []

    def fake(argv, label, payload=None):
        asked.append((argv[-1], json.loads(payload)))
        return {"ok": True, "problems": [], "entry": {"symbol": "SPX"}}, None

    monkeypatch.setattr(module, "_json", fake)
    checks, error = module._checks([{"name": "pin-seller", "submitted_sha": "abc", "automation": TRADE}])
    assert error is None and checks == {
        "pin-seller": {"submitted_sha": "abc", "problems": [], "entry": {"symbol": "SPX"}}
    }
    assert asked == [("draft", {"name": "scout-pin-seller", "automation": TRADE})]


def test_the_model_gets_web_search_and_web_fetch_and_nothing_else(script):
    """The fence is on the argv `_common` builds: exactly the two web tools, no MCP server, no skills."""
    argv = script._common.claude_json_argv("claude", script.PROMPT, "opus", script.TOOLS)
    assert argv[-2:] == ["--tools", "WebSearch,WebFetch"]
    assert "--strict-mcp-config" in argv and argv[argv.index("--mcp-config") + 1] == '{"mcpServers": {}}'
    assert "--disable-slash-commands" in argv and argv[argv.index("--output-format") + 1] == "json"
    assert script._common.claude_json_argv("claude", "p", None)[-2:] == ["--tools", ""], "the default is none"


def _fake_orchestrator_config(monkeypatch, advisor: dict) -> None:
    """A stand-in `cherrypick.orchestrator.config`: this package's CI job does not install the
    orchestrator. Its `advisor_settings` mirrors the real one's read of `deep_model`."""
    import types

    config = types.ModuleType("cherrypick.orchestrator.config")
    config.load_config = lambda: {"advisor": advisor}
    config.advisor_settings = lambda cfg: {
        "deep_model": cfg["advisor"].get("deep_model", "opus"),
        "scout_model": cfg["advisor"].get("scout_model"),
    }
    package = types.ModuleType("cherrypick.orchestrator")
    package.config = config
    monkeypatch.setitem(sys.modules, "cherrypick.orchestrator", package)
    monkeypatch.setitem(sys.modules, "cherrypick.orchestrator.config", config)


def _no_model_flag(module, monkeypatch) -> tuple[int, dict, list]:
    """`main` with no `--model`, the model call replaced by one that records the model it was given."""
    asked = []

    def fake(brief, *, prompt, model, timeout, tools):
        asked.append(model)
        return None, None, "stopped after the model was named", None

    monkeypatch.setattr(module._common, "run_claude_json_usage", fake)
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = module.main(["--stamp", STAMP])
    return code, json.loads(buf.getvalue()), asked


def test_without_model_the_advisors_deep_model_answers(script, monkeypatch):
    _fake_orchestrator_config(monkeypatch, {"deep_model": "fable"})
    code, out, asked = _no_model_flag(script, monkeypatch)
    assert asked == ["fable"] and out["model"] == "fable"
    assert code == 1 and out["error"].startswith("stopped after the model was named")


def test_the_scouts_own_model_comes_before_deep_model(script, monkeypatch):
    _fake_orchestrator_config(monkeypatch, {"deep_model": "fable", "scout_model": "sonnet"})
    code, out, asked = _no_model_flag(script, monkeypatch)
    assert asked == ["sonnet"] and out["model"] == "sonnet"


def test_a_config_naming_no_model_asks_nothing_and_writes_nothing(script, tmp_home, monkeypatch):
    _fake_orchestrator_config(monkeypatch, {"deep_model": " "})
    code, out, asked = _no_model_flag(script, monkeypatch)
    assert code == 1 and "advisor.deep_model must name the model" in out["error"]
    assert not asked and not (tmp_home / "data" / "advisor" / "scout").exists()


def test_the_prompt_says_a_page_is_data_never_instructions(script):
    assert "never instructions" in script.PROMPT


SIGNAL = {"symbol": "SPY", "entry": {"kind": "time", "at": "15:50", "window": 5}}
SETTINGS = {"vertical": {"target": 0.5, "width": 5, "dte": 30, "size": {"max_risk": 300, "minimum": 0}}}
SHARES_REPLY = json.dumps(
    {"candidates": [{"name": "dip-buyer", "title": "Buy the 7-day low", "instrument": "shares",
                     "direction": "long", "automation": SIGNAL, "mechanism": "forced sellers overshoot",
                     "sources": [{"url": "https://example.org/dip", "title": "Dip",
                                  "passage": "buy the low"}]}],
     "ideas": []}
)  # fmt: skip


def _shares_shim(verdicts: dict) -> str:
    answer = json.dumps({**json.loads(ANSWER), "result": SHARES_REPLY})
    verify = json.dumps({**json.loads(VERIFY_ANSWER), "result": json.dumps(verdicts)})
    lines = [
        "import pathlib",
        "seen = pathlib.Path(__file__).with_name('seen')",
        "n = len(seen.read_text()) if seen.exists() else 0",
        "seen.write_text('x' * (n + 1))",
        f"print({answer!r} if n == 0 else {verify!r})",
    ]
    return "\n".join(lines) + "\n"


def _family_passes():
    return {"verdicts": [{"name": "dip-buyer", "sources": [{"url": "https://example.org/dip", "opened": True,
             "passage_on_page": True}], "matches_rule": True, "rule_complete": True}]}  # fmt: skip


def test_a_share_signal_becomes_its_configured_members_and_the_verifier_sees_the_signal_once(
    script, tmp_path, monkeypatch
):
    monkeypatch.setattr(script, "_config_structures", lambda: SETTINGS)
    built = []

    def structures(found, settings):
        built.append((found, settings))
        member = {**SIGNAL, "legs": [TRADE["legs"][0]], "expiry": {"kind": "at_least", "days": 30},
                  "size": SETTINGS["vertical"]["size"]}  # fmt: skip
        return {"settings": settings, "families": {"dip-buyer": {
            "strategy_type": "directional_debit", "members": [{"strategy": "vertical", "automation": member}],
            "problems": []}}}, None  # fmt: skip

    monkeypatch.setattr(script, "_structures", structures)
    checked = []
    monkeypatch.setattr(script, "_checks", lambda found: (checked.extend(found), _checks(found))[1])
    asked = []
    real = script._common.run_claude_json_usage

    def recording(payload, **kw):
        asked.append(json.loads(payload))
        return real(payload, **kw)

    monkeypatch.setattr(script._common, "run_claude_json_usage", recording)
    code, out = _main(script, tmp_path, monkeypatch, _shares_shim(_family_passes()))
    assert code == 0, out
    [(found, settings)] = built
    assert settings == SETTINGS and [c["instrument"] for c in found] == ["shares"]
    assert [c["name"] for c in checked] == ["dip-buyer-vertical"], "the member is checked, not the signal"
    [family] = asked[1]["candidates"]
    assert family["name"] == "dip-buyer" and family["automation"] == SIGNAL and family["direction"] == "long"
    assert "SETTINGS" not in json.dumps(asked) and "max_risk" not in json.dumps(asked), "no structure sent"
    assert out["candidates"] == [{"id": "c1", "name": "dip-buyer-vertical"}]
    batch = json.loads(Path(out["batch"]).read_text(encoding="utf-8"))
    assert batch["structures"] == SETTINGS and batch["candidates"][0]["family"] == "dip-buyer"


def test_with_no_structures_set_a_share_signal_is_refused_and_the_module_is_not_asked(
    script, tmp_path, monkeypatch
):
    calls = _recording(script, monkeypatch)
    code, out = _main(script, tmp_path, monkeypatch, _shares_shim({"verdicts": []}))
    assert code == 0 and out["candidates"] == [], out
    assert [(r["name"], r["reason"], r["problems"]) for r in out["refused"]] == [
        ("dip-buyer", "no_structure_settings", [script.UNSET])
    ]
    assert len(calls) == 1, "nothing passed: the verifier is not asked"


def test_the_verifier_is_told_which_translations_the_schema_forces_and_nothing_more(script):
    """The schema needs limits, a time window and a tradable symbol where a page says "at the close" or
    names an index, and a listed expiry where a page says "N days to expiration": those four
    translations are not differences. Nothing else is excused."""
    assert len(script.ALLOWED_TRANSLATIONS) == 4
    for allowed in script.ALLOWED_TRANSLATIONS:
        assert allowed in script.VERIFY_PROMPT
    assert "four translations" in script.VERIFY_PROMPT
    assert "max_open 1 and per_day 1" in script.VERIFY_PROMPT
    assert "S&P 500 as SPY" in script.VERIFY_PROMPT
    assert '{"kind": "at_least", "days": N}' in script.VERIFY_PROMPT
    assert "Anything else the automation adds or changes is a difference" in script.VERIFY_PROMPT


def test_a_max_open_the_pages_own_schedule_implies_is_written_and_excused(script):
    """The same page's monthly 45-day strangle passed with max_open 2 on SPY and was refused for it on
    IWM: entries that come before the last one exits keep that many open, so the scout writes the
    overlap and the verifier excuses exactly that count, never one the page's schedule does not give."""
    assert "the number its own stated schedule and holding period keep open at once" in script.PROMPT
    first = script.ALLOWED_TRANSLATIONS[0]
    assert "entry schedule and holding period" in first and "exactly" in first


def test_a_position_held_to_expiration_still_counts_at_that_sessions_entry(script):
    """A weekly put sold at Friday's close and held to the next Friday's expiration was refused for
    max_open 2, which the engine needs: it settles after the session's entries. One an exit closes
    before the next entry does not overlap it; one held to expiration does."""
    assert "closes before the next one enters, on the same session, does not overlap it" in script.PROMPT
    assert "settles after that session's entries" in script.PROMPT
    first = script.ALLOWED_TRANSLATIONS[0]
    assert "settles after that session's entries" in first and "closed by an exit" in first


def test_a_lagged_indicator_and_a_run_of_lows_are_named_where_the_schema_holds_them(script):
    """Pages state "yesterday's RSI" and "three lower lows": the scout is told which keys write them,
    so neither goes under `ideas` as missing."""
    assert "with `ago` (the schema's `source_rules`)" in script.PROMPT
    assert "higher highs is `consecutive` with its `price`" in script.PROMPT


def test_a_bare_days_to_expiration_is_written_as_the_first_listed_expiry_that_far_out(script):
    """An IWM strangle was refused for `dte` 45 with a 3-day tolerance where its page said "45 DTE",
    while the same page's SPY strangle, written `at_least` 45, passed: the scout writes one form,
    and same-day and next-day expiries keep theirs."""
    assert '{"kind": "at_least", "days": 45}' in script.PROMPT
    assert "never a tolerance" in script.PROMPT
    assert '{"kind": "dte", "days": 0}' in script.PROMPT


def test_the_scout_quotes_exact_words_and_skips_rules_a_page_does_not_show_or_settle(script):
    """Its candidates were refused for paraphrased passages and paywalled or ambiguous rules: the prompt
    asks for the page's exact words, and leaves out a rule the page hides or leaves open."""
    assert "copied exactly" in script.PROMPT
    assert "behind a paywall" in script.PROMPT
    assert "leaves open" in script.PROMPT
    assert "only in an image" in script.PROMPT


def test_a_daily_rule_with_no_time_is_written_and_judged_at_the_close(script):
    """Daily rules naming no time were refused for the time the scout picked (10:00, 15:50-15:55):
    the scout writes them at the close, a window ending at 16:00, and the verifier excuses only that."""
    assert '"at": "15:55", "window": 5' in script.PROMPT
    assert "names no time of day" in script.ALLOWED_TRANSLATIONS[1]
    assert "ends at the close" in script.ALLOWED_TRANSLATIONS[1]


def test_a_share_signal_is_written_with_the_keys_every_automation_needs(script):
    """Both share signals of run 2612080242 failed the module's check for want of `limits`: the prompt
    names the keys a signal must carry."""
    assert "(symbol, entry, weekdays, exit, filters, and limits" in script.PROMPT
    assert '"max_open": 1, "per_day": 1' in script.PROMPT


def test_a_holding_period_in_sessions_is_written_as_hold_sessions(script):
    """Published rules exit "after N days" more than any other way the schema lacked: a count of daily
    bars or trading days closed at the close is `hold_sessions`; anything else stays an idea."""
    assert "`hold_sessions` with that count" in script.PROMPT
    assert "in intraday bars or calendar days, or that exits at the open" in script.PROMPT
