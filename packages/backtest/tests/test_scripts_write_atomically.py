"""Every study script under packages/backtest/scripts, the backtest package they run on and the
scaffold that writes new ones (tools/study_new.py) write their JSON through `core.jsonio`'s atomic
writers, never `Path.write_text(json.dumps(...))`: a kill mid-write would leave a truncated result
that breaks the studies board, the register reader and `reproduce_studies.py` (#1637). Read from the
source, never run.
"""

from __future__ import annotations

import ast
import importlib.util
import json
from pathlib import Path

from cherrypick.core.jsonio import write_text_atomic

REPO = Path(__file__).resolve().parents[3]
BACKTEST = REPO / "packages" / "backtest"
SOURCES = [
    *sorted((BACKTEST / "scripts").glob("*.py")),
    *sorted((BACKTEST / "src").rglob("*.py")),
]


def _dumps_text(node: ast.AST) -> bool:
    """A `json.dumps(...)` call, or one with text added after it (`json.dumps(x) + "\\n"`)."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _dumps_text(node.left)
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "dumps"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "json"
    )


def plain_json_writes(source: str) -> list[int]:
    """Line numbers of `<path>.write_text(json.dumps(...))` calls in `source`."""
    return [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "write_text"
        and node.args
        and _dumps_text(node.args[0])
    ]


def test_no_script_writes_json_with_a_plain_write_text():
    offenders = {
        path.relative_to(REPO).as_posix(): lines
        for path in SOURCES
        if (lines := plain_json_writes(path.read_text(encoding="utf-8")))
    }
    assert offenders == {}, f"use core.jsonio.write_text_atomic (or write_json_atomic): {offenders}"


def test_a_scaffolded_study_script_writes_atomically():
    # A scaffolded script writes nothing itself: `study.common.step` writes its files, and the kit is
    # among the sources the test above reads.
    spec = importlib.util.spec_from_file_location("study_new", REPO / "tools" / "study_new.py")
    study_new = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(study_new)
    for template in (study_new.SCRIPT, study_new.OBSERVATION_SCRIPT, study_new.MINUTE_SCRIPT):
        script = template.format(n=999)
        assert "common.step(" in script and "write_text" not in script
        assert plain_json_writes(script) == []
    assert BACKTEST / "src" / "cherrypick" / "backtest" / "study" / "common.py" in SOURCES


def test_the_reader_sees_a_plain_write_in_its_one_line_and_its_wrapped_forms():
    source = (
        "path.write_text(json.dumps(doc, indent=1), encoding='utf-8')\n"
        "(d / 'x.json').write_text(\n    json.dumps(doc) + '\\n',\n    encoding='utf-8',\n)\n"
        "write_text_atomic(path, json.dumps(doc))\n"
        "path.write_text('plain text', encoding='utf-8')\n"
    )
    assert plain_json_writes(source) == [1, 2]


def test_the_atomic_write_leaves_the_same_bytes_and_no_tmp(tmp_path):
    doc = {"net": -12.5, "name": "café", "when": "2026-12-06", "rows": [1, 2, {"a": None}]}
    # json.dumps escapes "café", so the last text is raw: a downloaded history is written as it came.
    for text in (json.dumps(doc, indent=1), json.dumps(doc), json.dumps(doc, indent=0) + "\n", "café — ü\n"):
        plain, atomic = tmp_path / "plain.json", tmp_path / "atomic.json"
        plain.write_text(text, encoding="utf-8")
        write_text_atomic(atomic, text)
        assert atomic.read_bytes() == plain.read_bytes()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["atomic.json", "plain.json"]
