"""`run.py register-rows --setup NAME` (#1548): the register rows an automation's declarations made, cut
to what the advisor's brief may show. Read only."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from cherrypick import cli

REGISTER = {
    "hypotheses": [
        {"id": 120, "setup": "fly", "title": "fly: a stop at 3x", "status": "failed", "side": "exit",
         "structure": "exit or width setting", "mechanism": "wider stops ride out the pin",
         "outcome": "held-out mean change -41.20", "sample": "one replay over 2025", "expected": "positive"},
        {"id": 121, "setup": "condor", "title": "condor: skip CPI", "status": "declared"},
        {"id": 122, "setup": "fly", "title": "fly: later-entry", "status": "declared", "side": "variant"},
    ],
    "rule_changes": [],
}  # fmt: skip


def _rows(monkeypatch, capsys, setup):
    monkeypatch.setattr(cli.hypotheses, "load", lambda: json.loads(json.dumps(REGISTER)))
    cli.cmd_register_rows(SimpleNamespace(setup=setup))
    return json.loads(capsys.readouterr().out)


def test_only_the_automations_rows_and_only_the_five_fields(monkeypatch, capsys):
    out = _rows(monkeypatch, capsys, "fly")
    assert out["ok"] and [r["title"] for r in out["rows"]] == ["fly: a stop at 3x", "fly: later-entry"]
    assert all(set(r) == set(cli.REGISTER_ROW_KEYS) for r in out["rows"])
    text = json.dumps(out)
    assert "41.20" not in text and "outcome" not in text and "sample" not in text, "no outcome or figure"


def test_no_setup_is_refused(monkeypatch, capsys):
    with pytest.raises(SystemExit) as exc:
        _rows(monkeypatch, capsys, None)
    assert exc.value.code == 2
