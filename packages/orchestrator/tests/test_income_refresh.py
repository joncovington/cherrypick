"""`run.py income-refresh`: the chains read again during the day, then the lists, only from a whole read."""

import json
from types import SimpleNamespace

import pytest

from cherrypick import cli


@pytest.fixture
def run(monkeypatch, capsys):
    """Run the verb with the two children's answers (code, stdout, stderr): (exit code, what it printed,
    the argv of each child, stderr)."""

    def go(*answers):
        calls, left = [], list(answers)

        def spawn(argv, **_kw):
            calls.append([str(a) for a in argv[1:]])
            answer = left.pop(0)
            if isinstance(answer, Exception):
                raise answer
            code, out, err = answer
            return SimpleNamespace(returncode=code, stdout=out, stderr=err)

        monkeypatch.setattr(cli.subprocess, "run", spawn)
        code = 0
        try:
            cli._run_income_refresh()
        except SystemExit as exc:
            code = exc.code
        printed = capsys.readouterr()
        return code, json.loads(printed.out), calls, printed.err

    return go


FETCHED = (0, json.dumps({"ok": True, "names": 500, "quoted": 9000}, indent=1), "")
BUILT = (0, json.dumps({"ok": True, "rows": {"short-puts": 40}}, indent=1), "")


def test_it_reads_the_chains_then_builds_the_lists(run):
    code, out, calls, _ = run(FETCHED, BUILT)
    assert code == 0 and out["ok"] is True
    assert out["fetch"]["names"] == 500 and out["lists"]["rows"] == {"short-puts": 40}
    fetch, lists = calls
    assert fetch[0].endswith("fetch_screener_greeks.py") and fetch[1:] == ["income", "--intraday"]
    assert lists == ["-m", "cherrypick.technicals", "income-lists", "--intraday"]


@pytest.mark.parametrize(
    "answer, said",
    [
        ((1, json.dumps({"ok": False, "problem": "chain listings stopped: 429"}), ""), "stopped: 429"),
        ((1, json.dumps({"ok": False, "reason": "credentials_missing"}), ""), "credentials_missing"),
        ((1, "", "Traceback: boom"), "boom"),
        (TimeoutError("25 minutes"), "25 minutes"),
    ],
)
def test_a_read_that_is_not_whole_builds_nothing(run, answer, said):
    code, out, calls, err = run(answer)
    assert code == 1 and len(calls) == 1
    assert out["ok"] is False and said in out["error"] and said in err


def test_a_failed_build_fails_the_run(run):
    code, out, calls, err = run(FETCHED, (1, json.dumps({"ok": False, "reason": "no refreshed"}), ""))
    assert code == 1 and len(calls) == 2 and out["error"] == "lists: no refreshed" and "lists:" in err


def test_outside_the_window_nothing_is_built_and_nothing_failed(run):
    """An early close: the 12:45 and 13:45 refreshes come after the window ends at 12:30."""
    said = "12:45 ET is outside the measuring window"
    code, out, calls, err = run((81, json.dumps({"ok": False, "skipped": said}), "outcome: {}"))
    assert code == 0 and out["ok"] is True and out["skipped"] == said
    assert len(calls) == 1 and err == ""


def test_the_verb_is_wired(monkeypatch):
    ran = []
    monkeypatch.setattr(cli, "_run_income_refresh", lambda: ran.append(1))
    monkeypatch.setattr(cli.cfgmod, "load_config", lambda *_a, **_k: {})
    monkeypatch.setattr(cli.sys, "argv", ["run.py", "income-refresh"])
    cli.main()
    assert ran == [1]
