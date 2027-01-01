"""Which version of a research script's replay produced a result, and whether a correction has
landed since.

A research script (`scripts/*_itemNN.py`) keeps its corrections in a module-level `REPLAY_CORRECTIONS`, a
literal tuple of dicts, oldest first:

    REPLAY_CORRECTIONS = (
        {"on": "2026-11-01", "what": "...", "why": "...", "decided": "user", "before_read": True},
    )

`on` is the date it landed, `what` the change, `why` the reading that prompted it, `decided` who
made the call, `before_read` whether it came before any arm or outcome was read. The script's
version is the number of entries; a script with none is version 0. The log is read by parsing the
file, never by importing it.

When the research queue finishes a script row whose declared output exists, it writes a stamp
beside the output (`results.json` -> `results.version.json`): the script, its version, the commit
it ran from and the corrections as they stood. The studies board compares a result's stamp with the
script's log now. A result is stale when the log has grown since it was written, and a result
written before stamping began counts as version 0.

**The code it ran on** (#1082). The stamp also records `depends`: a hash of each repo file the
script rests on, found by reading it, never by importing it: the script itself; any study script
it loads by name (a string naming a sibling `.py`, as `_load("iwm_condor_item59")` or
`HERE / "x_item59.py"` do), followed through those; and each `cherrypick` module it imports
directly. Direct imports only: following core's own imports would mark every result stale on any
core change. The one exception is the shared study kit (`FOLLOWED`: `study/common.py` and its
shape modules, #2000): a script on it rests on what those modules import directly (the kit's
`rule`, `run`, `rows`, `inputs`, ...), as if the script imported them itself. `state` then marks a
result stale when one of those files differs now, and names it (`changed_files`), so a fix to
shared code shows on every result it touched without a re-run. Files that only find folders or
report progress (`NOT_RESULT_BEARING`) never do. A module that reads its values from a data file
(`DATA_FILES`) brings that file with it. A reproduce run that finds a result `identical`
re-stamps it (`restamp`): it came out the same on the code now.

**What a study can reach** (`reached`) is the wider reading, imports followed to the end: the reproduce
step asks it which packages a study runs on, so a merge elsewhere does not spoil a re-run. A stamp
never records it.

**A package's log** (#1597). Direct imports miss code a study reaches through a package's own
modules: items 97 and 98 import the automations driver, and the half-day rule changed its engine.
A change to a package's shared replay is logged in `cherrypick/<package>/corrections.py`, a
`REPLAY_CORRECTIONS` in the same form (`package_logs`). `state` marks a result stale when a package
any of its `depends` sits in has an entry dated after the stamp's day (`stamp_day`: the later of its
stamping and its last identical reproduce run), and lists them in `package_since`. The reproduce step
reads the same entries to call a move `expected`. A stamp written before `depends` was recorded reads
its script's dependencies as the script stands now (`_stamp_depends`).
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

from .util import CREATE_NO_WINDOW

FIELDS = ("on", "what", "why", "decided", "before_read")


class BadLog(ValueError):
    """A `REPLAY_CORRECTIONS` that is not a literal tuple of complete entries."""


def corrections(script: Path) -> list[dict]:
    """The script's correction log, oldest first; empty when the file has none or is missing."""
    try:
        tree = ast.parse(Path(script).read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "REPLAY_CORRECTIONS" for t in node.targets
        ):
            try:
                log = ast.literal_eval(node.value)
            except ValueError as exc:
                raise BadLog(f"{Path(script).name}: REPLAY_CORRECTIONS must be a literal") from exc
            return check(log, Path(script).name)
    return []


def check(log, name: str = "REPLAY_CORRECTIONS") -> list[dict]:
    """Each entry carries every field, `before_read` a bool, and the dates run oldest first."""
    if not isinstance(log, (tuple, list)):
        raise BadLog(f"{name}: REPLAY_CORRECTIONS must be a tuple of entries")
    out = []
    for i, e in enumerate(log):
        if not isinstance(e, dict) or set(e) != set(FIELDS):
            raise BadLog(f"{name}: correction {i + 1} needs exactly {', '.join(FIELDS)}")
        if not isinstance(e["before_read"], bool):
            raise BadLog(f"{name}: correction {i + 1}'s before_read must be true or false")
        try:
            datetime.strptime(e["on"], "%Y-%m-%d")
        except (TypeError, ValueError) as exc:
            raise BadLog(f"{name}: correction {i + 1}'s date is not YYYY-MM-DD") from exc
        if out and e["on"] < out[-1]["on"]:
            raise BadLog(f"{name}: correction {i + 1} is dated before the one above it")
        out.append(dict(e))
    return out


def stamp_path(output: Path) -> Path:
    """Where a result's stamp lives: beside it, `<stem>.version.json`."""
    output = Path(output)
    return output.with_name(f"{output.stem}.version.json")


def commit(root: Path) -> str | None:
    try:
        r = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return r.stdout.strip() or None


#: A string a study script uses to load a sibling script by name (`iwm_condor_item59`, `x_item59.py`).
SCRIPT_NAME = re.compile(r"^[A-Za-z0-9_]{1,80}(\.py)?$")


def _module_file(module: str, root: Path) -> Path | None:
    """The repo file a `cherrypick.*` module lives in (a package's src layout, or core's)."""
    parts = module.split(".")
    if parts[0] != "cherrypick" or len(parts) < 2:
        return None
    rel = Path(*parts)
    bases = [root / "packages" / "core"] + sorted((root / "packages").glob("*/src"))
    for base in bases:
        for cand in (base / rel.with_suffix(".py"), base / rel / "__init__.py"):
            if cand.is_file():
                return cand
    return None


#: The shared study kit's modules (#2000): a script that imports one also rests on what that module
#: imports directly, as if it imported them itself, and on any of these it imports in turn (followed
#: through each other, never further).
FOLLOWED = frozenset(
    f"packages/backtest/src/cherrypick/backtest/study/{m}.py"
    for m in ("common", "chainsource", "minutesource", "observed")
)


#: The entry point `backtest.runner` replays each module by (a subprocess, so no import names it): a
#: study script that passes `module="<name>"` rests on that entry point and what it imports directly.
RUNNER_REPLAYS = {"meic": "cherrypick.meic.replay", "flies": "cherrypick.flies.cli"}


#: Modules whose values live in a data file beside them: a script that rests on the module rests on the
#: file too, or a changed value would leave its result looking current.
_MANAGE = "packages/manage/src/cherrypick/manage"
DATA_FILES = {f"{_MANAGE}/rules.py": f"{_MANAGE}/rules.default.json"}


def dependencies(script: Path, root: Path) -> list[str]:
    """The repo files `script` rests on, repo-relative and sorted: itself, the study scripts it
    loads by name (followed through), the `cherrypick` modules it imports directly, for one in
    `FOLLOWED` the modules that one imports directly, for a runner module it names
    (`RUNNER_REPLAYS`) that replay's entry point and its direct imports, and the data file of any
    module in `DATA_FILES`."""
    root = Path(root).resolve()
    seen: set[Path] = set()
    read: set[Path] = set()
    followed = {root / rel for rel in FOLLOWED}
    todo = [Path(script).resolve()]
    while todo:
        p = todo.pop()
        if p in read or not p.is_file():
            continue
        read.add(p)
        seen.add(p)
        if root not in p.parents:
            continue
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            continue
        is_script = p.parent.name == "scripts"
        for node in ast.walk(tree):
            found: list[Path] = []
            if isinstance(node, ast.Import):
                found = [f for f in (_module_file(a.name, root) for a in node.names) if f]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                # `from cherrypick.core import bs` rests on bs.py, not on the package's __init__:
                # the package file counts only when no imported name is a submodule of it.
                found = [f for f in (_module_file(f"{node.module}.{a.name}", root) for a in node.names) if f]
                if not found:
                    f = _module_file(node.module, root)
                    found = [f] if f else []
            for f in found:
                f = f.resolve()
                seen.add(f)  # direct imports: recorded, not followed
                if f in followed:
                    todo.append(f)  # a kit module's own imports count; kit modules through each other
            if (
                is_script
                and isinstance(node, ast.keyword)
                and node.arg == "module"
                and isinstance(node.value, ast.Constant)
                and node.value.value in RUNNER_REPLAYS
            ):
                entry = _module_file(RUNNER_REPLAYS[node.value.value], root)
                if entry:
                    todo.append(entry.resolve())  # read once: its direct imports recorded, not followed
            if is_script and isinstance(node, ast.Constant) and isinstance(node.value, str):
                # Only a string shaped like a script's name: a docstring is not a path, and asking the
                # filesystem about one fails outright on Linux (a name too long).
                if not SCRIPT_NAME.match(node.value):
                    continue
                name = node.value if node.value.endswith(".py") else f"{node.value}.py"
                sib = p.parent / name
                try:
                    found = sib.is_file()
                except OSError:
                    found = False
                if found and sib.resolve() != p:
                    todo.append(sib.resolve())
    rels = {q.relative_to(root).as_posix() for q in seen if root in q.parents}
    rels |= {data for module, data in DATA_FILES.items() if module in rels and (root / data).is_file()}
    return sorted(rels)


#: A `cherrypick` module named in a string: what a subprocess is started with (`-m cherrypick.meic.db`).
MODULE_NAME = re.compile(r"^cherrypick(\.\w+)+$")
#: The start of one built as the code runs, and the package it is in when that much is written out.
BUILT_NAME = re.compile(r"^cherrypick\.(?:(\w+)\.(?:\w+\.)*)?$")


def reached(scripts: list[Path], root: Path) -> list[str] | None:
    """Every repo file `scripts` can reach, repo-relative and sorted: their `dependencies`, and from
    each of those every import followed to the end, every `cherrypick` module and study script a string
    names, and every package a file that builds paths under `packages` names. None when a file builds a
    module's name as it runs, so what it reaches cannot be read: take it as everything.

    For the reproduce step, which asks which packages a study runs on (`reproduce_studies.py`). A
    stamp's `depends` stays the direct imports, or every core change would mark every result stale."""
    root = Path(root).resolve()
    packages = {p.name for p in (root / "packages").glob("*") if p.is_dir()}
    # Listed once: asking the disk about every string of every file takes minutes.
    named: dict[str, list[Path]] = {}
    for f in [*(root / "packages").glob("*/scripts/*.py"), *(root / "scripts").glob("*.py")]:
        named.setdefault(f.stem, []).append(f)
    bases = [root / "packages/core", *(root / "packages").glob("*/src")]
    modules: dict[str, Path | None] = {}

    def module(name: str) -> Path | None:
        if name not in modules:
            modules[name] = _module_file(name, root)
        return modules[name]

    def script(name: str) -> list[Path]:
        return named.get(name.removesuffix(".py"), [])

    seen: set[Path] = set()
    todo = [root / rel for s in scripts for rel in dependencies(s, root)]
    while todo:
        p = todo.pop().resolve()
        if p in seen or root not in p.parents:
            continue
        seen.add(p)
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            continue
        words: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    todo += [f for f in [module(a.name)] if f] + script(a.name)
            elif isinstance(node, ast.ImportFrom) and node.level:
                base = p.parents[node.level - 1].joinpath(*(node.module or "").split("."))
                for c in (base, *(base / a.name for a in node.names)):
                    todo += [f for f in (c.with_suffix(".py"), c / "__init__.py") if f.is_file()]
            elif isinstance(node, ast.ImportFrom):
                names = (node.module, *(f"{node.module}.{a.name}" for a in node.names))
                todo += [f for f in map(module, names) if f] + script(node.module)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                words.add(node.value)
        for w in words:
            if MODULE_NAME.match(w):
                todo += [f for f in [module(w)] if f]
            # `f"cherrypick.earnings.strategies.{x}"` can be any module of earnings; `"cherrypick." + x`
            # any of all.
            if built := BUILT_NAME.match(w):
                if not built[1]:
                    return None
                todo += (f for b in bases for f in (b / "cherrypick" / built[1]).rglob("*.py"))
            # A bare name is a script only in a script, as `dependencies` reads it: a package's module
            # says `idea_search` for a progress label. One written `x.py` is a script anywhere.
            if p.parent.name == "scripts" or w.endswith(".py"):
                todo += script(w.rsplit("/", 1)[-1])
        pieces = {piece for w in words if len(w) < 200 and not re.search(r"\s", w) for piece in w.split("/")}
        if "packages" in pieces:
            todo += [f for n in pieces & packages for f in (root / "packages" / n).glob("pyproject.toml")]
    return sorted(q.relative_to(root).as_posix() for q in seen)


#: Folders a rename moved, old repo-relative prefix -> new. A stamp written before the move names the
#: old path; the file is read where it lives now, so a move alone never marks a result stale.
MOVED = {"packages/ensemble/src/cherrypick/ensemble/": "packages/automations/src/cherrypick/automations/"}


#: Files a study imports that cannot move its result: they find the home folder and the results
#: directory, and report progress. A change to one is recorded in the stamp but never makes a result
#: stale; a module whose values a study reads (`backtest/settings.py`'s defaults, the fees) still does.
NOT_RESULT_BEARING = frozenset(
    {
        "packages/core/cherrypick/core/home.py",
        "packages/backtest/src/cherrypick/backtest/paths.py",
        "packages/core/cherrypick/core/progress/__init__.py",
        # A study script's command line (#2000): argument parsing only, importing no cherrypick module.
        "packages/backtest/src/cherrypick/backtest/study/cli.py",
    }
)


def moved_path(rel: str) -> str:
    """Where a repo-relative path stamped before a rename lives now (itself when nothing moved it)."""
    for old, new in MOVED.items():
        if rel.startswith(old):
            return new + rel[len(old) :]
    return rel


def file_hashes(paths: list[str], root: Path) -> dict[str, str | None]:
    """A sha256 of each repo-relative file's bytes now, None for one that is gone. A path a rename
    moved (`MOVED`) is read at its new place when the old one is gone."""
    out: dict[str, str | None] = {}
    for rel in paths:
        here = Path(root) / rel
        if not here.exists():
            here = Path(root) / moved_path(rel)
        try:
            out[rel] = hashlib.sha256(here.read_bytes()).hexdigest()
        except OSError:
            out[rel] = None
    return out


def stamp(output: Path, script: Path, root: Path, *, now: str, sha: str | None = None) -> dict:
    """Write the stamp beside `output` and return it."""
    log = corrections(script)
    deps = dependencies(script, root)
    doc = {
        "script": Path(script).resolve().relative_to(Path(root).resolve()).as_posix(),
        "version": len(log),
        "commit": sha if sha is not None else commit(root),
        "stamped_at": now,
        "corrections": log,
        "depends": file_hashes(deps, root),
    }
    stamp_path(output).write_text(json.dumps(doc, indent=1), encoding="utf-8")
    return doc


def restamp(output: Path, script: Path, root: Path, *, now: str, sha: str | None = None) -> dict | None:
    """After a reproduce run found `output` identical on the code now: its stamp's version, log and
    `depends` brought to the code now, the commit it was written from kept, and `reproduced` saying
    when and at which commit. None when it has no stamp to bring forward."""
    doc = read_stamp(output)
    if doc is None:
        return None
    log = corrections(script)
    doc.update(
        version=len(log),
        corrections=log,
        depends=file_hashes(dependencies(script, root), root),
        reproduced={"at": now, "commit": sha if sha is not None else commit(root)},
    )
    # Written beside and swapped in, so a failed write leaves the old stamp whole.
    path = stamp_path(output)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    tmp.replace(path)
    return doc


def read_stamp(output: Path) -> dict | None:
    try:
        doc = json.loads(stamp_path(output).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and isinstance(doc.get("version"), int) else None


def package_logs(depends) -> list[str]:
    """The correction log of each package a stamp's `depends` names, repo-relative:
    `cherrypick/<package>/corrections.py`, beside the package's modules. A study script (no
    `cherrypick` folder) has none."""
    logs = set()
    for rel in depends:
        parts = Path(rel).parts
        if "cherrypick" in parts and parts.index("cherrypick") + 2 < len(parts):
            i = parts.index("cherrypick")
            logs.add(Path(*parts[: i + 2], "corrections.py").as_posix())
    return sorted(logs)


def stamp_day(stamped: dict | None) -> str | None:
    """The day a result was last shown to come out as it reads: the later of when it was stamped and
    when a reproduce run last found it identical (`reproduced.at`). None when the stamp has neither."""
    if not isinstance(stamped, dict):
        return None
    reproduced = stamped.get("reproduced")
    days = [
        str(stamped.get("stamped_at") or "")[:10],
        str((reproduced if isinstance(reproduced, dict) else {}).get("at") or "")[:10],
    ]
    days = [d for d in days if d]
    return max(days) if days else None


#: Each package log as last parsed, by path, with the file's mtime then: one board build reads the
#: same few logs for every result, so each is parsed once until it changes.
_PACKAGE_LOGS: dict[Path, tuple[int | None, list[dict]]] = {}


def _package_log(path: Path) -> list[dict]:
    try:
        mtime: int | None = path.stat().st_mtime_ns
    except OSError:
        mtime = None
    hit = _PACKAGE_LOGS.get(path)
    if hit is not None and hit[0] == mtime:
        return hit[1]
    log = corrections(path) if mtime is not None else []
    _PACKAGE_LOGS[path] = (mtime, log)
    return log


def _stamp_depends(stamped: dict | None, root: Path):
    """The files a stamp rests on: its own `depends`, or, for a stamp written before `depends` was
    recorded, its script's `dependencies` as the script stands now (none when the script is gone),
    so a correction logged in a package it uses still explains its moves."""
    depends = (stamped or {}).get("depends")
    if depends:
        return depends
    script = (stamped or {}).get("script")
    if not script or not (Path(root) / script).is_file():
        return []
    return dependencies(Path(root) / script, root)


def package_corrections(stamped: dict | None, root: Path) -> list[dict]:
    """Each entry of a package log (`package_logs`) the result's stamp depends on (`_stamp_depends`),
    dated after its `stamp_day`, oldest first, with the log it is in. Empty for a stamp with no day.
    A malformed log raises `BadLog`."""
    day = stamp_day(stamped)
    if day is None:
        return []
    out = []
    for log in package_logs(_stamp_depends(stamped, root)):
        for e in _package_log(Path(root) / log):
            if e["on"] > day:
                out.append({"log": log, **{k: e[k] for k in ("on", "what", "before_read")}})
    return sorted(out, key=lambda e: (e["on"], e["log"]))


def state(stamped: dict | None, now_log: list[dict] | None, root: Path | None = None) -> dict | None:
    """A result's version against its script's log now. None when neither is known. `since` lists
    the corrections the result predates, so a stale reading says what changed. Given the repo
    `root`, a stamp's `depends` is compared with the files now: `changed_files` names each that
    differs (or is gone), and any makes the result stale too, except those in `NOT_RESULT_BEARING`,
    which are listed apart in `changed_ignored`. Given `root`, a correction logged since in a package
    the stamp depends on (`package_corrections`) is listed in `package_since` and makes it stale; a
    malformed package log is named in `error`."""
    if stamped is None and now_log is None:
        return None
    version = stamped["version"] if stamped else None
    current = len(now_log) if now_log is not None else None
    since = (now_log or [])[version or 0 :]
    depends = (stamped or {}).get("depends") or {}
    changed, ignored = [], []
    if root is not None and depends:
        now = file_hashes(sorted(depends), root)
        moved = sorted(p for p, h in depends.items() if now.get(p) != h)
        changed = [p for p in moved if p not in NOT_RESULT_BEARING]
        ignored = [p for p in moved if p in NOT_RESULT_BEARING]
    package_since, error = [], None
    if root is not None:
        try:
            package_since = package_corrections(stamped, root)
        except BadLog as exc:
            error = str(exc)
    out = {
        "version": version,
        "current": current,
        "commit": (stamped or {}).get("commit"),
        "script": (stamped or {}).get("script"),
        "stale": (current is not None and current > (version or 0)) or bool(changed) or bool(package_since),
        "since": [{k: c[k] for k in ("on", "what", "before_read")} for c in since],
        "changed_files": changed,
        "changed_ignored": ignored,
        "package_since": package_since,
    }
    if error:
        out["error"] = error
    return out
