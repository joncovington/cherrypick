"""`run.py register-rows --setup NAME` (#1548): the register rows an automation's declarations made, cut
to what the advisor's brief may show. Read only."""

from __future__ import annotations

import ast
import json
from pathlib import Path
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


def _rows(monkeypatch, capsys, setup, every=False):
    monkeypatch.setattr(cli.hypotheses, "load", lambda: json.loads(json.dumps(REGISTER)))
    cli.cmd_register_rows(SimpleNamespace(setup=setup, all=every))
    return json.loads(capsys.readouterr().out)


def test_only_the_automations_rows_and_only_the_five_fields(monkeypatch, capsys):
    out = _rows(monkeypatch, capsys, "fly")
    assert out["ok"] and [r["title"] for r in out["rows"]] == ["fly: a stop at 3x", "fly: later-entry"]
    assert all(set(r) == set(cli.hypotheses.REGISTER_ROW_KEYS) for r in out["rows"])
    text = json.dumps(out)
    assert "41.20" not in text and "outcome" not in text and "sample" not in text, "no outcome or figure"


def test_all_gives_every_row_cut_the_same_way(monkeypatch, capsys):
    """#1728: the scout's brief lists everything already tried, whatever automation it was on."""
    out = _rows(monkeypatch, capsys, None, every=True)
    assert out["ok"] and len(out["rows"]) == 3
    assert all(set(r) == set(cli.hypotheses.REGISTER_ROW_KEYS) for r in out["rows"])
    assert "41.20" not in json.dumps(out), "no outcome or figure"


def test_no_setup_is_refused(monkeypatch, capsys):
    with pytest.raises(SystemExit) as exc:
        _rows(monkeypatch, capsys, None)
    assert exc.value.code == 2


ADVISOR = Path(__file__).resolve().parents[2] / "advisor" / "src" / "cherrypick" / "advisor" / "variants.py"


def test_the_fields_served_are_the_ones_the_advisors_brief_keeps():
    """Read from the advisor's source: this package's CI job does not install the advisor."""
    tree = ast.parse(ADVISOR.read_text(encoding="utf-8"))
    keys = next(
        ast.literal_eval(n.value)
        for n in tree.body
        if isinstance(n, ast.Assign) and any(getattr(t, "id", None) == "REGISTER_KEYS" for t in n.targets)
    )
    assert cli.hypotheses.REGISTER_ROW_KEYS == keys
