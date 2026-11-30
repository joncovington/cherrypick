"""A script that takes a name from a sibling script (`from _common import tool_fence`,
`_common.run_json`) finds it there.

Scripts are not packages and most have no test that imports them, so moving a helper between two of
them broke a third silently once: `flies_intraday_agent.py` imported `CREATE_NO_WINDOW` from the
advisor's old checkpoint script after it had moved to `_common.py` (#1548). Read from source, so nothing runs.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DIRS = (ROOT / "scripts", ROOT / "packages" / "backtest" / "scripts")


def _defined(tree: ast.Module) -> set[str]:
    out: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            out.add(node.name)
        elif isinstance(node, ast.Assign):
            out |= {t.id for t in node.targets if isinstance(t, ast.Name)}
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            out.add(node.target.id)
        elif isinstance(node, ast.Import | ast.ImportFrom):
            out |= {(a.asname or a.name).split(".")[0] for a in node.names}
    return out


def missing(directory: Path) -> list[str]:
    """Each `script: name` that a script takes from a sibling in `directory` which does not define it."""
    trees = {p.stem: ast.parse(p.read_text(encoding="utf-8")) for p in sorted(directory.glob("*.py"))}
    defined = {stem: _defined(tree) for stem, tree in trees.items()}
    out = []
    for stem, tree in trees.items():
        aliases = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module in trees and node.level == 0:
                out += [
                    f"{stem}: {node.module}.{a.name}"
                    for a in node.names
                    if a.name not in defined[node.module]
                ]
            elif isinstance(node, ast.Import):
                aliases.update({a.asname or a.name: a.name for a in node.names if a.name in trees})
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id in aliases
            ):
                sibling = aliases[node.value.id]
                if node.attr not in defined[sibling]:
                    out.append(f"{stem}: {sibling}.{node.attr}")
    return sorted(set(out))


def test_every_name_a_script_takes_from_a_sibling_is_defined_there():
    for directory in DIRS:
        assert missing(directory) == [], directory.name


def test_the_check_names_a_name_the_sibling_lost(tmp_path):
    (tmp_path / "helper.py").write_text("KEPT = 1\n", encoding="utf-8")
    (tmp_path / "user.py").write_text(
        "from helper import KEPT, GONE\nimport helper\nhelper.KEPT\nhelper.ALSO_GONE\n", encoding="utf-8"
    )
    assert missing(tmp_path) == ["user: helper.ALSO_GONE", "user: helper.GONE"]
