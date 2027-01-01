"""The shipped rules file is the one source of a default: no Python literal stands in for it."""

import ast
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from cherrypick.core import incomerules

from cherrypick.manage import candidates
from cherrypick.manage import rules as _rules

SRC = Path(_rules.__file__).parent
REPO = Path(__file__).resolve().parents[3]
#: Names a ruleset key shares with a plain reading (a book's theta, a leg's days, a roll's credit).
READINGS = {"theta", "dte", "credit"}


def _leaves(node, path=()):
    for key, value in node.items():
        if isinstance(value, dict) and value:
            yield from _leaves(value, (*path, key))
        else:
            yield (*path, key), value


def _unlike(path, value):
    """A value unlike the shipped one that the merge accepts."""
    if isinstance(value, bool):
        return not value
    if _rules.RISK_BY_SHAPE in path:
        return 0.123
    if isinstance(value, (int, float)):
        return value + 1
    if isinstance(value, list):
        return [*value, "ZZZ"]
    return "changed"


def test_an_override_of_every_leaf_resolves_to_itself():
    over = {}
    for path, value in _leaves(_rules.DEFAULT_RULES):
        if path[0] in ("positions", "trades"):
            continue
        node = over
        for key in path[:-1]:
            node = node.setdefault(key, {})
        node[path[-1]] = _unlike(path, value)
    rules, warnings = _rules.effective(over)
    assert warnings == []
    assert rules == {**over, "positions": {}, "trades": {}}


def test_the_values_carry_no_notes():
    assert all(not key.startswith("_") for path, _ in _leaves(_rules.DEFAULT_RULES) for key in path)


def test_every_grade_is_a_known_kind_of_evidence():
    grades = {v for path, v in _leaves(_rules.DEFAULT_RULES) if path[-1] == "evidence"}
    assert grades <= set(_rules.EVIDENCE_GRADES)


def test_income_values_match_core_incomerules():
    cands = _rules.DEFAULT_RULES["portfolio"]["candidates"]
    assert cands["short_put_delta"] == incomerules.SHORT_PUT_DELTA
    assert cands["covered_call_delta"] == incomerules.COVERED_CALL_DELTA
    assert cands["delta_tolerance"] == incomerules.DELTA_TOLERANCE


@pytest.mark.parametrize("text", [None, "{not json", "[]"])
def test_a_missing_or_broken_file_stops_the_run_and_names_it(tmp_path, text):
    path = tmp_path / "rules.default.json"
    if text is not None:
        path.write_text(text, encoding="utf-8")
    with pytest.raises(_rules.ShippedRulesError, match="rules.default.json"):
        _rules.read_shipped(path)


def test_no_command_runs_without_the_file(tmp_path):
    """A copy of the package with the file gone: every command fails, naming it, and writes nothing."""
    pkg = tmp_path / "src" / "cherrypick" / "manage"
    shutil.copytree(SRC, pkg, ignore=shutil.ignore_patterns("__pycache__", "rules.default.json"))
    home = tmp_path / "home"
    path = os.pathsep.join([str(tmp_path / "src"), str(REPO / "packages" / "core")])
    run = subprocess.run(
        [sys.executable, "-m", "cherrypick.manage", "rules"],
        capture_output=True, text=True, timeout=60,
        env={**os.environ, "PYTHONPATH": path, "CHERRYPICK_HOME": str(home)},
    )  # fmt: skip
    assert run.returncode != 0 and run.stdout == ""
    assert "ShippedRulesError" in run.stderr and "rules.default.json" in run.stderr
    assert not home.exists()


def test_a_key_the_ruleset_lacks_is_an_error_naming_it():
    cfg = {k: v for k, v in _rules.DEFAULT_RULES["portfolio"]["candidates"].items() if k != "delta_tolerance"}
    with pytest.raises(KeyError, match="delta_tolerance"):
        candidates.structures({"spot": 50.0}, [], cfg, 0.0)


def _is_number(node) -> bool:
    node = node.operand if isinstance(node, ast.UnaryOp) else node
    return isinstance(node, ast.Constant) and isinstance(node.value, (bool, int, float))


def _got(node) -> str | None:
    """The key of a `x.get("key", ...)` call."""
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "get"
        and node.args
        and isinstance(node.args[0], ast.Constant)
    ):
        return node.args[0].value
    return None


def _fallbacks(source: str) -> list[str]:
    keys = {key for path, _ in _leaves(_rules.DEFAULT_RULES) for key in path} - READINGS
    found = []
    for node in ast.walk(ast.parse(source)):
        default = len(node.args) == 2 and _is_number(node.args[1]) if _got(node) in keys else False
        either = (
            isinstance(node, ast.BoolOp)
            and isinstance(node.op, ast.Or)
            and _got(node.values[0]) in keys
            and _is_number(node.values[-1])
        )
        if default or either:
            found.append(f"{node.lineno}: {ast.unparse(node)}")
    return found


def test_no_read_of_a_rule_falls_back_to_a_number():
    assert _fallbacks('cfg.get("capture", 0.5)') and _fallbacks('cfg.get("near_share") or 0.8')
    found = {p.name: f for p in sorted(SRC.glob("*.py")) if (f := _fallbacks(p.read_text(encoding="utf-8")))}
    assert found == {}


def test_config_page_pointers_exist():
    meta = (REPO / "packages/console/web/src/pages/Config/fieldMeta.ts").read_text(encoding="utf-8")
    pointers = re.findall(r'target: "manage",\s*pointer: "([^"]+)"', meta)
    assert len(pointers) > 20
    shipped = json.loads(_rules.SHIPPED.read_text(encoding="utf-8"))
    for pointer in pointers:
        node = shipped
        for key in pointer.strip("/").split("/"):
            assert key in node, pointer
            node = node[key]
