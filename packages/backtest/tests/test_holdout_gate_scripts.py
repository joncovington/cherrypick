"""The five scripts whose holdout is still unread refuse a run into it without a design pass on record,
even with --allow-holdout (`study.holdout`). Invented design results in a temp folder; no store read."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"

#: (script, the function naming its design result, the design window, argv into the holdout)
CASES = [
    (
        "iwm_condor_item59",
        "design_result",
        ("2016-01-01", "2021-12-31"),
        ["--end", "2023-06-30", "--allow-holdout"],
    ),
    (
        "iwm_condor_timestop_item63",
        "design_result",
        ("2016-01-01", "2021-12-31"),
        ["--end", "2023-06-30", "--allow-holdout"],
    ),
    (
        "backspread_bwb_item64",
        "design_result",
        ("2016-01-01", "2021-12-31"),
        ["study", "--end", "2023-06-30", "--allow-holdout"],
    ),
    (
        "super_bull_item74",
        "design_result",
        ("2016-01-01", "2021-12-31"),
        ["study", "--end", "2023-06-30", "--allow-holdout"],
    ),
    (
        "afternoon_0dte_items60_62",
        "fade_design_result",
        ("2022-05-16", "2024-12-31"),
        ["fade", "--end", "2025-06-30", "--allow-holdout"],
    ),
]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Opened(Exception):
    """Raised where the run would open the stores: the gate let it through."""


def _point(monkeypatch, m, fn, path):
    monkeypatch.setattr(m, fn, lambda: path)

    def stores(*a, **k):
        raise Opened

    monkeypatch.setattr(m._settings, "load", stores)


@pytest.mark.parametrize("name, fn, design, argv", CASES)
def test_a_failed_or_missing_design_refuses_the_holdout_even_with_the_flag(
    name, fn, design, argv, tmp_path, monkeypatch, capsys
):
    m = _load(name)
    result = tmp_path / "design.json"
    _point(monkeypatch, m, fn, result)
    assert m.main(argv) == 2
    assert "run the design window first" in capsys.readouterr().err
    result.write_text(json.dumps({"window": list(design), "verdict": "fail"}), encoding="utf-8")
    assert m.main(argv) == 2
    assert "did not pass" in capsys.readouterr().err


@pytest.mark.parametrize("name, fn, design, argv", CASES)
def test_a_design_pass_on_record_lets_the_holdout_run(name, fn, design, argv, tmp_path, monkeypatch):
    m = _load(name)
    result = tmp_path / "design.json"
    result.write_text(json.dumps({"window": list(design), "verdicts": {"a": "pass"}}), encoding="utf-8")
    _point(monkeypatch, m, fn, result)
    with pytest.raises(Opened):
        m.main(argv)


@pytest.mark.parametrize("name, fn, design, argv", CASES)
def test_the_design_window_itself_never_reads_the_gate(name, fn, design, argv, tmp_path, monkeypatch):
    m = _load(name)
    _point(monkeypatch, m, fn, tmp_path / "absent.json")
    design_only = [a for a in argv if a not in ("--allow-holdout",)]
    i = design_only.index("--end")
    design_only[i + 1] = design[1]
    with pytest.raises(Opened):
        m.main(design_only)
