"""`run.py exit-plans`: makes the plans when the day's lists are newer, and only then."""

import json
from types import SimpleNamespace

import pytest

from cherrypick import cli


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("TECHNICALS_DATA_DIR", str(tmp_path / "technicals"))
    monkeypatch.setenv("MANAGE_DATA_DIR", str(tmp_path / "manage"))
    monkeypatch.setattr(cli, "_append_log", lambda *a, **k: None)
    calls = []

    def spawn(argv, **kw):
        calls.append(argv)
        return SimpleNamespace(returncode=0, stdout='{"ok": true, "plans": 3}', stderr="")

    monkeypatch.setattr(cli.subprocess, "run", spawn)

    def go():
        cli._run_exit_plans({})
        return json.loads(capsys.readouterr().out), calls

    return go


def write(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding="utf-8")


def test_it_runs_once_per_build_of_the_lists(run, tmp_path):
    from cherrypick.orchestrator import timeutil

    today = timeutil.now_et("America/New_York").date().isoformat()
    lists = tmp_path / "technicals" / "income-lists" / f"{today}.json"
    plans = tmp_path / "manage" / f"exit-plans-{today}.json"
    out, calls = run()
    assert out["skipped"] == "no income lists today" and calls == []
    write(lists, {"built_at": "a"})
    out, calls = run()
    assert out["plans"] == 3 and calls[0][-2:] == ["--lists", str(lists)]
    write(plans, {"lists_built_at": "a"})
    out, calls = run()
    assert out["skipped"] == "the plans are current" and len(calls) == 1
    write(lists, {"built_at": "b"})
    assert len(run()[1]) == 2


def test_a_failed_run_says_so(run, tmp_path, monkeypatch):
    from cherrypick.orchestrator import timeutil

    today = timeutil.now_et("America/New_York").date().isoformat()
    write(tmp_path / "technicals" / "income-lists" / f"{today}.json", {"built_at": "a"})
    monkeypatch.setattr(
        cli.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1, stdout="", stderr="boom")
    )
    with pytest.raises(SystemExit):
        run()
