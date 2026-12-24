"""Only `liveops.set_halt` deletes the suite halt flag.

Arming never clears a halt: a person clears it as its own typed step, and that step ends in
`liveops.set_halt`. If any other code deleted the file, an arm route (or anything else) could undo a
halt nobody had read. So the source is scanned rather than trusted: every Python file the suite ships
and the console's server.

A deletion is a delete call (`unlink`, `os.remove`, `os.unlink`, `shutil.rmtree`) on an expression that
is the flag's path, or on a name bound from it in the same function. Creating the flag (the watchdog's
backstop, MEIC's unsaved-entry stop) is not a deletion, and a file that names the flag and unlinks
some other file is not an offender.

Shown to fail: plant `Path(halt_flag_path()).unlink()` in any module's `install_task`, or take
`liveops.py` out of `ALLOWED`.
"""

import ast
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[3]
PACKAGES = REPO / "packages"
ALLOWED = {"packages/orchestrator/src/cherrypick/orchestrator/liveops.py"}
FLAG_LITERAL = "halt-live.flag"
FLAG_NAMES = {"halt_flag_path", "HALT_FLAG_NAME"}
DELETE_ATTRS = {"unlink", "remove", "rmtree"}


def _python_files() -> list[Path]:
    roots = [*PACKAGES.glob("*/src"), PACKAGES / "core" / "cherrypick", REPO / "scripts", REPO / "tools"]
    return sorted(
        p for root in roots if root.is_dir() for p in root.rglob("*.py") if "node_modules" not in p.parts
    )


def _names_the_flag(node: ast.AST, tainted: set[str]) -> bool:
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name) and (sub.id in FLAG_NAMES or sub.id in tainted):
            return True
        if isinstance(sub, ast.Attribute) and sub.attr in FLAG_NAMES:
            return True
        if isinstance(sub, ast.Constant) and isinstance(sub.value, str) and FLAG_LITERAL in sub.value:
            return True
    return False


def _scopes(tree: ast.AST):
    """The module body and each function, each scanned with its own bound names."""
    yield tree
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            yield node


def _own_nodes(scope: ast.AST):
    """A scope's nodes, without those of the functions nested in it."""
    stack = list(ast.iter_child_nodes(scope))
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            stack.extend(ast.iter_child_nodes(node))


def deletions(source: str) -> list[int]:
    """Line numbers of delete calls on the halt flag's path."""
    found = []
    for scope in _scopes(ast.parse(source)):
        nodes = list(_own_nodes(scope))
        tainted: set[str] = set()
        grew = True
        while grew:  # a name bound from a name bound from the path
            grew = False
            for node in nodes:
                targets, value = [], None
                if isinstance(node, ast.Assign):
                    targets, value = node.targets, node.value
                elif isinstance(node, ast.AnnAssign | ast.NamedExpr) and node.value is not None:
                    targets, value = [node.target], node.value
                if value is None or not _names_the_flag(value, tainted):
                    continue
                for target in targets:
                    if isinstance(target, ast.Name) and target.id not in tainted:
                        tainted.add(target.id)
                        grew = True
        for node in nodes:
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if node.func.attr not in DELETE_ATTRS:
                continue
            # `path.unlink()` deletes its receiver; `os.remove(path)` and `rmtree(path)` their argument.
            operands = [node.func.value, *node.args]
            if any(_names_the_flag(op, tainted) for op in operands):
                found.append(node.lineno)
    return sorted(set(found))


def test_only_liveops_deletes_the_halt_flag():
    files = _python_files()
    assert len(files) > 100, f"the scan found only {len(files)} Python files under {REPO}"
    offenders, seen_allowed = [], False
    for py in files:
        rel = py.relative_to(REPO).as_posix()
        lines = deletions(py.read_text(encoding="utf-8"))
        if rel in ALLOWED:
            seen_allowed = seen_allowed or bool(lines)
            continue
        offenders += [f"{rel}:{n}" for n in lines]
    assert seen_allowed, "the scan no longer finds liveops.set_halt's own deletion: it would find no other"
    assert not offenders, (
        "the halt flag is deleted outside liveops.set_halt. Arming never clears a halt; clearing is a "
        f"person's own typed step: {offenders}"
    )


def test_the_scan_sees_each_way_of_deleting_it():
    """The shapes a planted deletion could take, and the ones that are not deletions."""
    assert deletions("def f():\n    Path(halt_flag_path()).unlink()\n")
    assert deletions("def f():\n    p = _home.halt_flag_path()\n    q = p\n    os.remove(q)\n")
    assert deletions("import os\nos.unlink(STATE / 'halt-live.flag')\n")
    assert deletions("def f():\n    shutil.rmtree(state_dir() / HALT_FLAG_NAME)\n")
    assert not deletions("def f():\n    halt_flag_path().touch()\n    other.unlink()\n")
    assert not deletions("def f():\n    p = halt_flag_path()\n\ndef g():\n    p = lock()\n    p.unlink()\n")


def test_the_console_server_never_deletes_it():
    src = PACKAGES / "console" / "server" / "src"
    files = sorted(src.rglob("*.ts"))
    assert files, f"no TypeScript found under {src}"
    names = re.compile(r"halt-live|set_halt")
    deletes = re.compile(r"\bunlink(Sync)?\b|\brmSync\b|\brm\(")
    naming = [f for f in files if names.search(f.read_text(encoding="utf-8"))]
    assert naming, "no console server file names the halt flag: the scan is looking in the wrong place"
    offenders = [
        f.relative_to(REPO).as_posix() for f in naming if deletes.search(f.read_text(encoding="utf-8"))
    ]
    assert not offenders, f"a console server file that reaches the halt flag also deletes files: {offenders}"
