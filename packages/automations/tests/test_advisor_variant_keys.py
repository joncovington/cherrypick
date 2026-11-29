"""The advisor's variants (#1548) may change some of an automation's keys and refuse the rest. It cannot
import this package, so it keeps its own lists; this checks them against `TOP_KEYS` from this side,
so a key added here fails this package's tests until the advisor classifies it. The advisor's own
test checks the same from its side."""

from __future__ import annotations

import ast
from pathlib import Path

from cherrypick.automations import arms

VARIANTS = Path(__file__).resolve().parents[2] / "advisor" / "src" / "cherrypick" / "advisor" / "variants.py"


def _assigned(tree: ast.Module, name: str):
    for n in tree.body:
        if isinstance(n, ast.Assign) and any(getattr(t, "id", None) == name for t in n.targets):
            return ast.literal_eval(n.value)
    raise AssertionError(f"{name} is not a literal in {VARIANTS.name}")


def test_every_key_is_one_the_advisor_may_change_or_refuses():
    tree = ast.parse(VARIANTS.read_text(encoding="utf-8"))
    patchable, protected = set(_assigned(tree, "PATCHABLE")), set(_assigned(tree, "PROTECTED"))
    assert patchable | protected == set(arms.TOP_KEYS), "classify the new key in advisor/variants.py"
    assert not patchable & protected
