"""A study's trade-analysis report, orchestrator side (`studytradereport`, `study-trade-report`): the
backtest stubbed, invented replies only."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from cherrypick import cli
from cherrypick.orchestrator import ideaqueue, studytradereport

ROWS = [
    {"study": "item7", "results": [{"path": "/own/item7/results.json"}]},
    {"study": "item8", "holdout_seen": True, "results": [{"path": "/r/item8/results.json"}]},
]


def _reply(parts=(0,), cut=None):
    scopes = [
        {"name": f"hold · p{p}", "arm": "hold", "window": f"p{p}", "part": p, "trades": 60} for p in parts
    ]
    out = {"ok": True, "study": "x", "scopes": scopes, "report": {"scope": {"part": parts[0]}}}
    if cut:
        out["cut_before"] = cut
    return out


class Spy:
    def __init__(self, reply=None):
        self.calls, self.reply = [], reply or _reply()

    def __call__(self, argv):
        self.calls.append(argv)
        return self.reply


def test_withheld_while_the_gate_is_closed_never_asks_the_backtest():
    spy = Spy()
    out = studytradereport.report("item8", ROWS, spy, licensed=lambda row: True)
    assert out["error"] == studytradereport.WITHHELD and out["withheld"] and spy.calls == []


def test_a_seen_holdout_asks_for_the_design_part():
    spy = Spy(_reply(cut="2021-01-01"))
    out = studytradereport.report("item8", ROWS, spy, arm="hold")
    assert out["ok"]
    assert spy.calls == [
        ["read", "study-trade-report", "--ids", "item8", "--arm", "hold", "--design-only", "item8"]
    ]


def test_a_reply_past_the_design_part_is_refused():
    out = studytradereport.report("item8", ROWS, Spy(_reply(parts=(0, 1))))
    assert out == {"ok": False, "error": studytradereport.CUT_NOT_KEPT}


def test_otherwise_the_reply_passes_through():
    reply = _reply(parts=(0, 1))
    spy = Spy(reply)
    assert studytradereport.report("item7", ROWS, spy) is reply
    assert "--design-only" not in spy.calls[0]
    assert studytradereport.report("item9", ROWS, spy)["ok"] is False


def test_the_command_withholds_and_passes_through(monkeypatch, capsys, tmp_path):
    from cherrypick.core import home as core_home

    spy = Spy()
    monkeypatch.setattr(core_home, "home", lambda: tmp_path)
    monkeypatch.setattr(cli, "_board", lambda cfg=None: ({"rows": ROWS}, None))
    monkeypatch.setattr(cli, "_licensed_while_closed", lambda: lambda path: path.startswith("/r/"))
    monkeypatch.setattr(ideaqueue, "_backtest", spy)
    with pytest.raises(SystemExit):
        cli.cmd_study_trade_report(SimpleNamespace(study="item8", arm=None, window=None))
    assert json.loads(capsys.readouterr().out)["withheld"] and spy.calls == []
    cli.cmd_study_trade_report(SimpleNamespace(study="item7", arm=None, window="p0"))
    assert json.loads(capsys.readouterr().out)["ok"] and spy.calls[-1][-2:] == ["--window", "p0"]


def test_candidates_reach_no_other_reader():
    """Only this module and the command line name the verb: the report's avoid and improve lists feed
    no study report, register or queue."""
    src = Path(studytradereport.__file__).resolve().parents[1]
    allowed = {"studytradereport.py", "cli.py"}
    naming = sorted(
        p.name for p in src.rglob("*.py") if "study-trade-report" in p.read_text(encoding="utf-8")
    )
    assert set(naming) <= allowed, naming
