#!/usr/bin/env python3
"""Find functions whose bodies are the same once names and literals are taken out (Type-2 clones).

The working rule (docs/conventions/working-rules.md) says to measure a duplication before folding it,
with the varying identifier normalized out first. Measured by hand, one pass found 6 identical
functions across the calendars and pmcc ledgers where there were 22, because it hashed the table-name
strings with the logic. This does the measurement:

  * every function and method in the Python files given (files or folders, `.py` only) is parsed with
    `ast`, its docstring dropped;
  * the identifiers in its body are renumbered from scratch inside that function (`_0`, `_1`, ... in
    order of first use), its parameters included, so two bodies match only when a one-to-one rename
    maps one onto the other: `a + b` and `x + y` match, `a + a` and `x + y` do not;
  * literals, by `--literals`:
      - `words` (the default): each word inside a string is renumbered the same way, inside that
        function, and numbers become one placeholder. `"SELECT * FROM dc_positions"` and
        `"SELECT * FROM pmcc_positions"` match; a query that selects one more column does not;
      - `placeholder`: every literal becomes one placeholder, so any two queries of the same shape
        in the code around them match, whatever they select;
      - `keep`: literals compared as written. This is the count that hashed the table names with the
        logic;
  * attribute names (`conn.execute`), keyword names in a call (`f(x=1)`) and imported names stay as
    written: those are the API the body calls, not its own naming.

On the two ledger modules as they stood before that fold (`git show 2b63d17b1^:...`), of their 25
shared function names: `keep` matches 6, `words` 24, `placeholder` all 25. The 24 are the 22 that
were folded plus `connect` and `default_db_path`, which differ only by the module's own name (an
environment variable, a folder) and stayed in their modules for that reason. The one `words` keeps
apart, `expiring_open_legs`, selects a column the other does not.

The normalized body is hashed, and each group of two or more is printed with its locations, the
literal words that differ between its copies (so what the normalizing hid is in front of the reader),
and the call sites of each name in it (a call to `name(...)` or `<anything>.name(...)` in the files
scanned). Bodies under `--min-nodes` AST nodes (default 25) are left out, since every one-line getter
matches every other.

It reports only. Whether to fold stays a reading of the call sites, and copies that change for
different reasons stay copied (`_wing_width_multiple` across the earnings strategies is the rule's
example). Exit 0 always; `--json` prints the groups as JSON.

    python tools/find_clones.py packages/calendars/src packages/pmcc/src
    python tools/find_clones.py packages --min-nodes 40 --json
"""

from __future__ import annotations

import argparse
import ast
import copy
import difflib
import hashlib
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build"}
LITERAL = "<lit>"
LITERAL_MODES = ("words", "placeholder", "keep")
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_TOKEN = re.compile(r"\w+|\S")


@dataclass
class Function:
    name: str
    path: str
    line: int
    nodes: int
    digest: str
    literals: list[str]


@dataclass
class Group:
    digest: str
    nodes: int
    functions: list[Function]
    call_sites: dict[str, list[str]] = field(default_factory=dict)
    literal_differences: list[list[str]] = field(default_factory=list)


class _Normalizer(ast.NodeTransformer):
    """Renames every identifier the body binds or reads to its order of first use, and treats literals
    by `literals` (see the module docstring). Imported names are left alone: they are what the body
    calls, not what it named."""

    def __init__(self, literals: str, imported: set[str]):
        self.literals = literals
        self.imported = imported
        self.names: dict[str, str] = {}
        self.words: dict[str, str] = {}

    def _word(self, match: re.Match) -> str:
        word = match.group(0)
        if word not in self.words:
            self.words[word] = f"w{len(self.words)}"
        return self.words[word]

    def _rename(self, name: str) -> str:
        if name in self.imported:
            return name
        if name not in self.names:
            self.names[name] = f"_{len(self.names)}"
        return self.names[name]

    def visit_Name(self, node: ast.Name) -> ast.AST:
        node.id = self._rename(node.id)
        return node

    def visit_arg(self, node: ast.arg) -> ast.AST:
        node.arg = self._rename(node.arg)
        node.annotation = None  # a type hint is not behaviour
        return node

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        if self.literals == "keep" or node.value is None or isinstance(node.value, bool):
            return node  # None, True and False are not values a copy would tune
        if self.literals == "words" and isinstance(node.value, str):
            node.value = _WORD.sub(self._word, node.value)
        else:
            node.value = LITERAL
        return node

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        node.name = self._rename(node.name)  # a nested def is a local name like any other
        node.returns = None
        self.generic_visit(node)
        return node

    visit_AsyncFunctionDef = visit_FunctionDef  # type: ignore[assignment]

    def visit_Global(self, node: ast.Global) -> ast.AST:
        node.names = [self._rename(n) for n in node.names]
        return node

    visit_Nonlocal = visit_Global  # type: ignore[assignment]


def _without_docstring(body: list[ast.stmt]) -> list[ast.stmt]:
    if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant):
        if isinstance(body[0].value.value, str):
            return body[1:]
    return body


def _imported_names(tree: ast.Module) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update((a.asname or a.name).split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.update(a.asname or a.name for a in node.names)
    return names


def normalize(
    func: ast.FunctionDef | ast.AsyncFunctionDef, *, literals: str = "words", imported: set[str] = frozenset()
) -> str:
    """The function's body as a canonical string: docstring dropped, its parameters and body renamed by
    first use, literals treated by `literals`. Two functions are clones when these strings are equal."""
    clone = copy.deepcopy(func)
    assert isinstance(clone, ast.FunctionDef | ast.AsyncFunctionDef)
    normalizer = _Normalizer(literals, imported)
    args = normalizer.visit(clone.args)
    body = [normalizer.visit(stmt) for stmt in _without_docstring(clone.body)]
    decorators = [normalizer.visit(d) for d in clone.decorator_list]
    return ast.dump(ast.Module(body=[*decorators, args, *body], type_ignores=[]), annotate_fields=False)


def _python_files(paths: list[Path]) -> list[Path]:
    out: list[Path] = []
    for path in paths:
        if path.is_file() and path.suffix == ".py":
            out.append(path)
        elif path.is_dir():
            out.extend(
                p for p in sorted(path.rglob("*.py")) if not SKIP_DIRS.intersection(p.relative_to(path).parts)
            )
    return out


def _parse(path: Path) -> ast.Module | None:
    try:
        return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError, UnicodeDecodeError, ValueError):
        return None


def _literal_tokens(body: list[ast.stmt]) -> list[str]:
    """The body's literals as written, in order, split into words and marks for a readable diff."""
    out: list[str] = []
    for stmt in body:
        for node in ast.walk(stmt):
            if isinstance(node, ast.Constant):
                out.extend(_TOKEN.findall(node.value if isinstance(node.value, str) else repr(node.value)))
    return out


def _differences(first: list[str], other: list[str]) -> list[str]:
    """What changes from one copy's literals to another's, as `old -> new` (an empty side is `''`)."""
    out = []
    matcher = difflib.SequenceMatcher(None, first, other, autojunk=False)
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op != "equal":
            out.append(f"{' '.join(first[i1:i2]) or chr(39) * 2} -> {' '.join(other[j1:j2]) or chr(39) * 2}")
    return sorted(set(out))


def scan(paths: list[Path], *, literals: str = "words", min_nodes: int = 25) -> list[Group]:
    """Every group of two or more functions under `paths` whose normalized bodies are equal, largest
    body first, each with the literal words that differ between its copies and the call sites of its
    names in the same files."""
    functions: list[Function] = []
    calls: dict[str, list[str]] = defaultdict(list)
    for path in _python_files(paths):
        tree = _parse(path)
        if tree is None:
            continue
        imported = _imported_names(tree)
        shown = path.as_posix()
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                body = _without_docstring(node.body)
                size = sum(1 for stmt in body for _ in ast.walk(stmt))
                if size < min_nodes:
                    continue
                text = normalize(node, literals=literals, imported=imported)
                digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
                functions.append(Function(node.name, shown, node.lineno, size, digest, _literal_tokens(body)))
            elif isinstance(node, ast.Call):
                callee = node.func
                name = callee.id if isinstance(callee, ast.Name) else getattr(callee, "attr", None)
                if name:
                    calls[name].append(f"{shown}:{node.lineno}")
    by_digest: dict[str, list[Function]] = defaultdict(list)
    for fn in functions:
        by_digest[fn.digest].append(fn)
    groups = [
        Group(
            digest,
            members[0].nodes,
            members,
            {n: calls.get(n, []) for n in sorted({m.name for m in members})},
            [_differences(members[0].literals, m.literals) for m in members[1:]],
        )
        for digest, members in by_digest.items()
        if len(members) >= 2
    ]
    return sorted(
        groups,
        key=lambda g: (-g.nodes, -len(g.functions), g.functions[0].path, g.functions[0].line, g.digest),
    )


def _print(groups: list[Group]) -> None:
    if not groups:
        print("no clones found")
        return
    copies = sum(len(g.functions) for g in groups)
    print(f"{len(groups)} group(s), {copies} function(s)\n")
    for g in groups:
        print(f"[{g.digest}] {len(g.functions)} copies, {g.nodes} nodes each")
        first = g.functions[0]
        print(f"    {first.path}:{first.line}  {first.name}")
        for fn, diff in zip(g.functions[1:], g.literal_differences, strict=True):
            print(f"    {fn.path}:{fn.line}  {fn.name}" + (f"  literals: {'; '.join(diff)}" if diff else ""))
        for name, sites in g.call_sites.items():
            where = ", ".join(sites[:6]) + (f", ... ({len(sites)} in all)" if len(sites) > 6 else "")
            print(f"    calls to {name}: {where or 'none in the files scanned'}")
        print()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("paths", nargs="+", type=Path, help="Python files or folders to scan")
    ap.add_argument(
        "--literals",
        choices=LITERAL_MODES,
        default="words",
        help="how literals are compared (default: words)",
    )
    ap.add_argument(
        "--min-nodes", type=int, default=25, help="leave out bodies smaller than this (AST nodes)"
    )
    ap.add_argument("--json", action="store_true", help="print the groups as JSON")
    args = ap.parse_args(argv)
    groups = scan(args.paths, literals=args.literals, min_nodes=args.min_nodes)
    if args.json:
        json.dump(
            [
                {
                    "digest": g.digest,
                    "nodes": g.nodes,
                    "functions": [{"name": f.name, "path": f.path, "line": f.line} for f in g.functions],
                    "literal_differences": g.literal_differences,
                    "call_sites": g.call_sites,
                }
                for g in groups
            ],
            sys.stdout,
            indent=2,
        )
        print()
    else:
        _print(groups)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
