#!/usr/bin/env python3
"""Find functions whose bodies are the same once names and literals are taken out (Type-2 clones).

The working rule (docs/conventions/working-rules.md) says to measure a duplication before folding it,
with the varying identifier normalized out first. Measured by hand, one pass found 6 identical
functions across the calendars and pmcc ledgers where there were 22, because it hashed the table-name
strings with the logic. This does the measurement:

  * every function and method in the Python files given (files or folders, `.py` only) is parsed with
    `ast`, its docstring and type hints dropped;
  * the names in it are renumbered from scratch inside that function (`_0`, `_1`, ... in order of
    first use), its parameters and its own name included, so two bodies match only when a one-to-one
    rename maps one onto the other: `a + b` and `x + y` match, `a + a` and `x + y` do not. Builtins
    (`len`, `sorted`) and imported names stay as written, as do attribute names (`conn.execute`) and
    keyword names in a call (`f(x=1)`): those are what the body calls, not what it named;
  * literals, by `--literals`:
      - `words` (the default): each word inside a string is renumbered the same way, inside that
        function, and numbers become one placeholder. `"SELECT * FROM dc_positions"` and
        `"SELECT * FROM pmcc_positions"` match; a query that selects one more column does not;
      - `placeholder`: every literal becomes one placeholder, so any two queries of the same shape
        in the code around them match, whatever they select;
      - `keep`: literals compared as written. This is the count that hashed the table names with the
        logic.

Docstrings (the function's and any nested def's or class's) and type hints do not count.

The normalized body is hashed, and each group of two or more is printed with its locations and, for
each copy after the first, what the renumbering hid: the literal words and the outside names (a
module-level helper or constant the body reads, not one it binds) that differ from the first copy.
Each name in the group is listed with the calls to it in the files scanned, matched by name only
(`name(...)` or `<anything>.name(...)`), so a call there may reach another copy or another function of
that name. Bodies under `--min-nodes` AST nodes (default 25) are left out, since every one-line getter
matches every other. A file reached twice (overlapping paths, a linked folder) is read once, linked
folders are not followed, and a file that cannot be read or parsed is named on stderr, never dropped
unsaid.

It reports only. Whether to fold stays a reading of the call sites, and copies that change for
different reasons stay copied (`_wing_width_multiple` across the earnings strategies is the rule's
example). Exit 0 always; `--json` prints the groups as JSON.

    python tools/find_clones.py packages/calendars/src packages/pmcc/src
    python tools/find_clones.py packages --min-nodes 40 --json
"""

from __future__ import annotations

import argparse
import ast
import builtins
import copy
import dataclasses
import difflib
import hashlib
import io
import json
import os
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build"}
LITERAL = "<lit>"
LITERAL_MODES = ("words", "placeholder", "keep")
BUILTINS = frozenset(dir(builtins))
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_TOKEN = re.compile(r"\w+|\S")


@dataclass
class Function:
    name: str
    path: str
    line: int
    nodes: int
    #: What differs from the group's first copy once renumbered: `old -> new` per literal or name.
    differences: list[str] = field(default_factory=list)


@dataclass
class Group:
    digest: str
    functions: list[Function]
    #: Each name in the group, with the calls to that name in the files scanned (matched by name).
    call_sites: dict[str, list[str]]

    @property
    def nodes(self) -> int:
        return self.functions[0].nodes


def _bound(func: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    """The names the function binds: its parameters, what it assigns or loops over, the defs, classes,
    imports and handlers inside it. Every other bare name it reads comes from outside."""
    bound: set[str] = set()
    for node in ast.walk(func):
        if isinstance(node, ast.arg):
            bound.add(node.arg)
        elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            bound.add(node.id)
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) and node is not func:
            bound.add(node.name)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            bound.add(node.name)
        elif isinstance(node, ast.alias):
            bound.add((node.asname or node.name).split(".")[0])
        elif isinstance(node, ast.MatchAs | ast.MatchStar) and node.name:
            bound.add(node.name)
    return bound


class _Normalizer(ast.NodeTransformer):
    """Renumbers the function's names by first use (builtins and imported names left as written), and
    treats literals by `literals` (see the module docstring). Records, in order, the literals as written
    and the outside names it renumbered, for the report of what the renumbering hid."""

    def __init__(self, literals: str, kept: set[str], bound: set[str]):
        self.literals = literals
        self.kept = kept
        self.bound = bound
        self.names: dict[str, str] = {}
        self.words: dict[str, str] = {}
        self.literal_tokens: list[str] = []
        self.outside: list[str] = []

    def _word(self, match: re.Match) -> str:
        return self.words.setdefault(match.group(0), f"w{len(self.words)}")

    def _rename(self, name: str) -> str:
        if name in self.kept and name not in self.bound:  # a local that shadows a builtin is a local
            return name
        if name not in self.names:
            self.names[name] = f"_{len(self.names)}"
            if name not in self.bound:
                self.outside.append(name)
        return self.names[name]

    def visit_Name(self, node: ast.Name) -> ast.AST:
        node.id = self._rename(node.id)
        return node

    def visit_arg(self, node: ast.arg) -> ast.AST:
        node.arg = self._rename(node.arg)
        node.annotation = None  # a type hint is not behaviour
        return node

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        value = node.value
        self.literal_tokens.extend(_TOKEN.findall(value if isinstance(value, str) else repr(value)))
        if self.literals == "keep" or value is None or isinstance(value, bool):
            return node  # None, True and False are not values a copy would tune
        node.value = (
            _WORD.sub(self._word, value) if self.literals == "words" and isinstance(value, str) else LITERAL
        )
        return node

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        node.name = self._rename(node.name)
        node.returns = None
        _drop_docstring(node)
        self.generic_visit(node)
        return node

    visit_AsyncFunctionDef = visit_FunctionDef  # type: ignore[assignment]

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.AST:
        node.name = self._rename(node.name)
        _drop_docstring(node)
        self.generic_visit(node)
        return node

    def visit_AnnAssign(self, node: ast.AnnAssign) -> ast.AST:
        node.annotation = ast.Constant(None)  # a type hint is not behaviour
        self.generic_visit(node)
        return node

    def visit_MatchAs(self, node: ast.MatchAs) -> ast.AST:
        if node.name:
            node.name = self._rename(node.name)
        self.generic_visit(node)
        return node

    def visit_MatchStar(self, node: ast.MatchStar) -> ast.AST:
        if node.name:
            node.name = self._rename(node.name)
        return node

    def visit_MatchMapping(self, node: ast.MatchMapping) -> ast.AST:
        if node.rest:
            node.rest = self._rename(node.rest)
        self.generic_visit(node)
        return node

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> ast.AST:
        if node.name:
            node.name = self._rename(node.name)
        self.generic_visit(node)
        return node

    def visit_Global(self, node: ast.Global) -> ast.AST:
        node.names = [self._rename(n) for n in node.names]
        return node

    visit_Nonlocal = visit_Global  # type: ignore[assignment]


@dataclass
class Normalized:
    text: str
    literal_tokens: list[str]
    outside: list[str]


def _drop_docstring(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> None:
    if ast.get_docstring(node, clean=False) is not None:
        node.body = node.body[1:] or [ast.Pass()]


def _fresh(func: ast.FunctionDef | ast.AsyncFunctionDef, lines: list[str] | None) -> ast.AST:
    """A copy of the function to rewrite: parsed again from its own source lines when given (the C
    parser is several times faster than a deep copy of the tree), else a deep copy. An indented def is
    parsed inside `if 1:`, so its strings are read exactly as written."""
    if lines is not None:
        start = min([d.lineno for d in func.decorator_list] + [func.lineno])
        text = "".join(lines[start - 1 : func.end_lineno])
        indented = func.col_offset > 0
        try:
            tree = ast.parse("if 1:\n" + text if indented else text)
            node = tree.body[0].body[0] if indented else tree.body[0]
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == func.name:
                return node
        except (SyntaxError, IndexError, AttributeError):  # lines that do not stand alone: copy instead
            pass
    return copy.deepcopy(func)


def normalize(
    func: ast.FunctionDef | ast.AsyncFunctionDef,
    *,
    literals: str = "words",
    imported: set[str] = frozenset(),
    lines: list[str] | None = None,
) -> Normalized:
    """The function as a canonical string (two functions are clones when these are equal), with its
    literals as written and the outside names it reads, both in order, for the report. `lines` is the
    file's source, when the caller has it, for a cheaper copy."""
    clone = _fresh(func, lines)
    normalizer = _Normalizer(literals, BUILTINS | set(imported), _bound(func))
    text = ast.dump(normalizer.visit(clone), annotate_fields=False)
    return Normalized(text, normalizer.literal_tokens, normalizer.outside)


def _linked(path: str) -> bool:
    """A symlink or a Windows junction: another folder's tree, not this one's."""
    return os.path.islink(path) or bool(getattr(os.path, "isjunction", lambda p: False)(path))


def _python_files(paths: list[Path]) -> list[Path]:
    """Every `.py` file under `paths`, each once, skipped and linked folders pruned, never walked."""
    out: list[Path] = []
    seen: set[Path] = set()

    def add(file: Path) -> None:
        real = file.resolve()
        if real not in seen:
            seen.add(real)
            out.append(file)

    for path in paths:
        if path.is_file() and path.suffix == ".py":
            add(path)
        elif path.is_dir():
            for folder, dirs, files in os.walk(path):
                dirs[:] = sorted(
                    d for d in dirs if d not in SKIP_DIRS and not _linked(os.path.join(folder, d))
                )
                for f in sorted(files):
                    if f.endswith(".py"):
                        add(Path(folder) / f)
    return out


def _parse(path: Path) -> tuple[ast.Module, list[str]] | str:
    """The module and its lines split where the parser splits them, or why it could not be read."""
    try:
        source = path.read_text(encoding="utf-8-sig")
        return ast.parse(source, filename=str(path)), io.StringIO(source, newline=None).readlines()
    except (OSError, SyntaxError, UnicodeDecodeError, ValueError) as exc:
        return f"{type(exc).__name__}: {exc}"


def _differences(first: list[str], other: list[str]) -> list[str]:
    """What changes from one token list to another, as `old -> new` (an empty side is `''`)."""
    side = lambda tokens: " ".join(tokens) or "''"  # noqa: E731
    matcher = difflib.SequenceMatcher(None, first, other, autojunk=False)
    return sorted(
        {
            f"{side(first[i1:i2])} -> {side(other[j1:j2])}"
            for op, i1, i2, j1, j2 in matcher.get_opcodes()
            if op != "equal"
        }
    )


def scan(
    paths: list[Path], *, literals: str = "words", min_nodes: int = 25, skipped: list[str] | None = None
) -> list[Group]:
    """Every group of two or more functions under `paths` whose normalized bodies are equal, largest
    body first, each copy with what differs from the first, and each name with its calls by name. A
    file that cannot be read is appended to `skipped` (`path: reason`) when one is given."""
    members: dict[str, list[tuple[Function, Normalized]]] = defaultdict(list)
    calls: dict[str, list[str]] = defaultdict(list)
    for path in _python_files(paths):
        parsed = _parse(path)
        if isinstance(parsed, str):
            if skipped is not None:
                skipped.append(f"{path.as_posix()}: {parsed}")
            continue
        tree, lines = parsed
        shown = path.as_posix()
        imported: set[str] = set()
        defs: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
        for node in ast.walk(tree):  # one walk: the imports, the defs and the calls
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                defs.append(node)
            elif isinstance(node, ast.Call):
                callee = node.func
                name = callee.id if isinstance(callee, ast.Name) else getattr(callee, "attr", None)
                if name:
                    calls[name].append(f"{shown}:{node.lineno}")
            elif isinstance(node, ast.Import | ast.ImportFrom):
                for a in node.names:
                    whole = a.asname or a.name
                    imported.add(whole.split(".")[0] if isinstance(node, ast.Import) else whole)
        for node in defs:
            body = node.body[1:] if ast.get_docstring(node, clean=False) is not None else node.body
            size = sum(1 for stmt in body for _ in ast.walk(stmt))
            if size >= min_nodes:
                norm = normalize(node, literals=literals, imported=imported, lines=lines)
                digest = hashlib.sha256(norm.text.encode("utf-8")).hexdigest()[:12]
                members[digest].append((Function(node.name, shown, node.lineno, size), norm))
    groups = []
    for digest, copies in members.items():
        if len(copies) < 2:
            continue
        _, first = copies[0]
        for fn, norm in copies[1:]:
            fn.differences = _differences(first.literal_tokens, norm.literal_tokens) + [
                f"name {d}" for d in _differences(first.outside, norm.outside)
            ]
        functions = [fn for fn, _ in copies]
        groups.append(
            Group(digest, functions, {n: calls.get(n, []) for n in sorted({f.name for f in functions})})
        )
    return sorted(
        groups,
        key=lambda g: (-g.nodes, -len(g.functions), g.functions[0].path, g.functions[0].line, g.digest),
    )


def _print(groups: list[Group]) -> None:
    if not groups:
        print("no clones found")
        return
    print(f"{len(groups)} group(s), {sum(len(g.functions) for g in groups)} function(s)\n")
    for g in groups:
        print(f"[{g.digest}] {len(g.functions)} copies, {g.nodes} nodes each")
        for fn in g.functions:
            print(
                f"    {fn.path}:{fn.line}  {fn.name}"
                + (f"  differs: {'; '.join(fn.differences)}" if fn.differences else "")
            )
        for name, sites in g.call_sites.items():
            where = ", ".join(sites[:6]) + (f", ... ({len(sites)} in all)" if len(sites) > 6 else "")
            print(f"    calls by name to {name}: {where or 'none in the files scanned'}")
        print()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("paths", nargs="+", type=Path, help="Python files or folders to scan")
    ap.add_argument("--literals", choices=LITERAL_MODES, default="words", help="how literals are compared")
    ap.add_argument(
        "--min-nodes", type=int, default=25, help="leave out bodies smaller than this (AST nodes)"
    )
    ap.add_argument("--json", action="store_true", help="print the groups as JSON")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):  # a cp1252 console must not end the report at an arrow
        sys.stdout.reconfigure(errors="backslashreplace")
    skipped: list[str] = []
    groups = scan(args.paths, literals=args.literals, min_nodes=args.min_nodes, skipped=skipped)
    for line in skipped:
        print(f"not read: {line}", file=sys.stderr)
    if args.json:
        json.dump([{**dataclasses.asdict(g), "nodes": g.nodes} for g in groups], sys.stdout, indent=2)
        print()
    else:
        _print(groups)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
