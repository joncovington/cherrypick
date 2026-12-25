"""Re-run finished studies at the current code and say whether each result came out the same (#1088).

A change to shared study code (the kit, a script other scripts load, core) can move a recorded result
without any test noticing: CI has no licensed data. This re-runs each named study by the command its
last finished queue row ran, from the checkout this script sits in, and compares every result file
with the one recorded:

1. the study's result folder is copied aside, to `reproduce/aside/<study>/` under the results
   directory (copied under a `.partial` name and renamed once whole, so a copy cut short is never
   taken for one);
2. the study runs (its script writes where it always writes);
3. each JSON file the study wrote is compared field by field with its recorded copy, run-time fields
   ignored (`VOLATILE`, and a top-level `run_id`, new on every run), and an old validation mark the
   re-run no longer writes (`readout.OLD_MARKS`) left out of the recorded copy, as the readout does;
4. the folder is put back exactly as it was, unless the re-run is one that takes its place
   (`rerecorded`, below), and the re-run's files are kept beside it under `reproduce/<stamp>/<study>/`,
   stamped where the recorded ones are, with what was found about them (`reproduce-entry.json`).

**A run can be stopped anywhere** (a reboot, a power cut, a cancelled queue row) and the next one
loses nothing recorded and redoes only the study it was in:

- a copy left aside is put back before anything else runs (`recover`), so a study's folder never
  stays as a stopped re-run left it, and a later run never copies that as the recorded one; the copy
  is deleted only after its folder is whole again;
- each study's entry is written to `reproduce/progress-<key>.json` as it finishes (the key is the
  list of studies), and a run over the same list carries on from it under the same stamp, so the
  research queue's retry of a row resumes; the file goes once a report with no failed study is
  written. It is keyed on the checkout too, so a PR worktree's run never carries on from the live
  checkout's. Each entry records the commit it ran at and one hash of all the code it could run on
  (`code_fingerprint`: every code, config and data file of each package but the console, and of the
  root `scripts` folder, leaving out tests and docs), taken as it started; it carries on into a
  later start only while that is unchanged, so a merge of docs, tests or the console does not run it
  again, and one that touched code does. A study that `failed` or is `held` is never saved there, so
  it runs again: a shutdown can stop its process first, and that reads as a failure;
- one run at a time (`state/reproduce.lock`), so a second run cannot put back a folder the first is
  still re-running;
- a copy of a study's folder in the temp folder (`reproduce-<study>-` and the eight characters
  `tempfile.mkdtemp` adds) is never put back by itself. One that differs from the folder, or cannot
  be read, or whose folder is gone, may be the recorded result the folder lost: the study is `held`,
  naming the copy, until a person compares the two and deletes it, and the run exits 1 so the queue
  row says so. One identical to the folder but for its `*.version.json` stamps (an `identical` run
  re-stamps the folder), or empty, is left alone and the study runs.

A study is `identical`, `differs` (with the JSON paths that moved, never their values), `expected`
(it differs, and a correction was logged since the recorded run: its script's own log grew, the
stamp saying which version wrote the result, or a package it rests on logged one, below),
`window_grew` (it differs, and each file that moved reads a window from the same start to a later
end: the study reads whatever its store holds, so the two cannot be compared, and its other moves are
not known either; every such file is listed in `window_grew` whatever the status),
`inputs_changed` (it differs, and its own `inputs` fingerprint moved: the paths it declared hold
other data now, so its code is not what changed; the study kit's `Inputs`), `failed` (its run exited
non-zero, with its last line), `held` (an older run's copy of its folder needs a person, below) or
`skipped` (why).

**What becomes of a difference** (`_settle`):

- An `expected` one whose moves are only numbers is recorded by itself (`rerecorded`, exit 0): the
  re-run's files take the folder, and the recorded folder is kept at `reproduce/<stamp>/<study>.recorded`.
  Not when a word, a yes or no, a field or a file moved, an input may have, a file read its store to a
  later day, a finished step after the study reads the result (`later_steps`), the checkout is not
  clean on main, or the code it runs on changed meanwhile; `rerecord_skipped` says which.
- A `differs` or `expected` one with a changed verdict or check is `needs_decision` (exit 1), naming the
  arms that flipped. `accept --study X` records the kept re-run, with the same backup, and sets the
  queue row aside; `queue-dismiss --why` keeps the recorded result, and the same re-run is then `kept`
  (exit 0), not asked about again. The queue takes no new row for the study until one is done.
- Any other `differs` waits to be read. `accept` records it too, once it is.

**The code a study runs on** (`study_code`) is its own scripts and the whole of each package they
reach: imports followed to the end, and the modules a subprocess is started with
(`studyversion.reached`). A merge elsewhere while a study runs does not touch its result. A study whose
reach cannot be read runs on everything. The commit it began at is kept as `started`.

`accept` refuses when the recorded result or the code changed since the re-run. A re-run set down as
"the code changed while the study ran" is read again: it is taken when no step main took since the
commit it began at touched the code it runs on. `accept` never writes the
register, where a recorded study's verdict is written once. While a row asks, it records the re-run
that row asked about, whatever ran since. A declined re-run can still be accepted later.

**A failed study's reason outlives the report.** The report is replaced by the next run's, so each
start that fails a study also writes `reproduce/<stamp>/<study>/failed-<start>.json` (the step, its
exit, its last line and the commit). A reproduce process that is itself killed writes none: its study
only runs again.

**A package's correction log.** A change to shared replay code that moves results (the automations
engine's half-day rule, say) is logged once, in a `REPLAY_CORRECTIONS` in that package's
`corrections.py` (`cherrypick/<package>/corrections.py`), in the same form as a script's log. A
moved file whose stamp depends on any module of that package, and was stamped (or last found
identical) on a day before an entry's date, has that entry to explain it, as the studies board reads
it stale (`studyversion.package_corrections`); when every moved file has one, and no window grew and no
input moved, the study is `expected` and the entries are listed in `corrections`. An entry explains
every later move in the studies it covers, so it is written only for a change whose moves were read
and put down to it, and those studies are re-run after it: a stamp from after the entry's day leaves
the entry nothing to explain. A result recorded with
an older fingerprint method (`Inputs.FINGERPRINT_METHOD`) is compared without that fingerprint (the
whole `inputs` block, or each nested one such as `inputs.paths`) and listed in `older_fingerprint`,
since the two methods count differently. A study found `identical`
has each result file's stamp brought to the code now (`studyversion.restamp`, listed in
`restamped`), so the studies board stops reading it as stale, but only from a clean checkout whose
HEAD is on `origin/main` (a PR's worktree says why in `restamp_skipped`).
The report goes under the backtest results directory, like every result here, and the script exits
1 when any study differs, needs a decision, failed or is held, so a research-queue row notifies.

**Before merging a change to shared code**, run it from the PR's worktree (its packages first on
`PYTHONPATH`), so the studies run on the new code against results the old code wrote. After the merge,
`queue` confirms the live checkout: one research-queue row per study (`reproduce/<study>`, running
`run --studies <study>`), so each study has its own log, verdict and retry. The rows declare one
output, the report, so the queue runs them one at a time. The last line a run prints names each
study's status, which the queue's notice of a finished row carries.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from cherrypick.core import home, looplock
from cherrypick.core import progress as core_progress
from cherrypick.core.jsonio import canonical_sha256, write_json_atomic

REPO = Path(__file__).resolve().parents[3]
SCRIPT_HOMES = ("packages/backtest/scripts", "scripts")
#: The standing sample: every study that runs on shared chain code (59, 63, 64, 74), the kit's user
#: (77), and one of each other shape (57 weekly paths, 70 a yield screen, 76 the ladder). About 20
#: minutes together.
SAMPLE = ("item57", "item59", "item63", "item64", "item70", "item74", "item76", "item77")
#: Fields a run writes from its clock or its own path, never from its data.
VOLATILE = frozenset({"at", "written", "written_at", "generated", "generated_at", "created_at", "ran_at",
                      "run_at", "started_at", "finished_at", "elapsed_s", "seconds",
                      "code_note"})  # fmt: skip
MAX_PATHS = 20
#: A MEIC study's copy of the home arm registry, saved beside its result: an arm added there since is
#: not the result moving, so it is listed in `config_copies` and never compared.
CONFIG_COPY = "meic.risk*.json"


def results_dir() -> Path:
    from cherrypick.backtest import paths

    return paths.results_dir() / "research"


def queue_db() -> Path:
    return home.state_dir() / "research_queue.db"


def lock_path() -> Path:
    return home.state_dir() / "reproduce.lock"


def aside_root() -> Path:
    """Where a study's recorded folder waits while it re-runs: under the results directory, so it
    survives a reboot and sits inside the licensed tree `purge` clears."""
    return results_dir() / "reproduce" / "aside"


def _put_aside(study: str, folder: Path) -> Path:
    """Copy `folder` aside whole: copied under a `.partial` name, then renamed, so a copy that exists
    under the study's own name is always complete. Never over a copy already there (`recover` runs
    first, so one there now is not ours to replace)."""
    root = aside_root()
    root.mkdir(parents=True, exist_ok=True)
    final = root / study
    if final.exists():
        raise FileExistsError(f"a copy of {study}'s folder is already aside at {final}")
    partial = root / f"{study}.partial"
    if partial.exists():
        shutil.rmtree(partial)
    shutil.copytree(folder, partial)
    partial.rename(final)
    return final


def _put_back(aside: Path, folder: Path) -> None:
    """Make `folder` exactly the copy in `aside`, then drop the copy. Each step can be cut short and
    done again: the copy is renamed out of the way only once the folder is whole."""
    if folder.exists():
        shutil.rmtree(folder)
    shutil.copytree(aside, folder)
    gone = aside.with_name(f"{aside.name}.restored")
    if gone.exists():
        shutil.rmtree(gone)
    aside.rename(gone)
    shutil.rmtree(gone, ignore_errors=True)


def recover() -> list[str]:
    """Put back every folder a stopped run left aside, before anything else runs: the studies put
    back. A `.partial` copy (cut short before its study ran) and a `.restored` one (already put back)
    are deleted."""
    root = aside_root()
    if not root.is_dir():
        return []
    put_back = []
    for p in sorted(q for q in root.iterdir() if q.is_dir()):
        if p.name.endswith((".partial", ".restored")):
            shutil.rmtree(p, ignore_errors=True)
        else:
            _put_back(p, results_dir() / p.name)
            put_back.append(p.name)
    return put_back


def temp_dir() -> Path:
    return Path(tempfile.gettempdir())


def legacy_copies(study: str) -> list[Path]:
    """Copies of `study`'s folder in this process's temp folder named as `tempfile.mkdtemp` names
    them: `reproduce-<study>-` and eight characters. The research queue runs every row under one
    account, so the temp folder a stopped row used is the one its retry reads."""
    name = re.compile(rf"reproduce-{re.escape(study)}-[a-z0-9_]{{8}}")
    try:
        return sorted(p for p in temp_dir().iterdir() if name.fullmatch(p.name) and not p.is_file())
    except OSError:
        return []


def _same_tree(a: Path, b: Path) -> bool:
    """`a` and `b` hold the same files with the same bytes, stamps aside (an `identical` run
    re-stamps the folder, which loses nothing). False when either cannot be read."""

    def files(root: Path) -> dict:
        return {
            p.relative_to(root): p
            for p in root.rglob("*")
            if p.is_file() and not p.name.endswith(".version.json")
        }

    try:
        files_a, files_b = files(a), files(b)
        return files_a.keys() == files_b.keys() and all(
            files_a[k].read_bytes() == files_b[k].read_bytes() for k in files_a
        )
    except OSError:
        return False


def legacy_hold(study: str, folder: Path) -> str | None:
    """Why `study` must wait for a person, or None: a copy of its folder in the temp folder that
    differs from it (or cannot be read, or the folder is gone) may be the recorded result the folder
    lost, and is never put back by itself. A copy holding exactly what the folder holds, or nothing
    at all, says nothing is lost, and is left where it is: the run that made it may still be going
    and about to put it back."""
    held = []
    for copy in legacy_copies(study):
        try:
            (copy / "before").stat()  # not is_dir(): from 3.13 that reads a refusal as no folder
            copied = True
        except FileNotFoundError:
            copied = False  # none copied: nothing was lost
        except OSError:
            copied = True  # cannot be read: a person looks
        if copied and not _same_tree(copy / "before", folder):
            held.append(str(copy))
    if not held:
        return None
    return (
        f"a stopped run left a copy of its folder that differs from the folder (or cannot be read) at "
        f"{', '.join(held)}: compare each with the folder, put back the recorded one, then delete them"
    )


#: What a study can run on: every package (the console aside: it serves pages, runs no study) and the
#: root scripts, each file of `CODE_SUFFIXES` outside `NOT_CODE` folders.
CODE_ROOTS = ("packages/*", "scripts")
NOT_CODE_PACKAGES = frozenset({"console"})
NOT_CODE = frozenset({"tests", "docs", "node_modules", "__pycache__", "build", "dist"})
CODE_SUFFIXES = (
    *(".py", ".pyi", ".json", ".jsonl", ".toml", ".ini", ".cfg"),
    *(".csv", ".sql", ".txt", ".yaml", ".yml"),
)


def _is_code(rel: str) -> bool:
    """Whether a repo-relative path is one of the files a study could run on (`CODE_ROOTS`)."""
    *dirs, name = rel.split("/")
    return (
        bool(dirs)
        and (dirs[0] == "scripts" or (dirs[0] == "packages" and len(dirs) > 1))
        and not (dirs[0] == "packages" and dirs[1] in NOT_CODE_PACKAGES)
        and not any(d in NOT_CODE or d.startswith(".") or d.endswith(".egg-info") for d in dirs[1:])
        and Path(name).suffix in CODE_SUFFIXES
    )


def _in_reach(rel: str, reach: list[str] | None) -> bool:
    """Whether a code file is in what a study reaches (`studyversion.reached`): any file of a package it
    reaches, but of the study scripts only the ones it loads. A reach of None is everything."""
    if reach is None or rel in reach:
        return True
    if rel.endswith(".py") and any(rel.startswith(f"{home}/") for home in SCRIPT_HOMES):
        return False
    top = rel.split("/")
    return top[0] != "packages" or any(r.split("/")[:2] == top[:2] for r in reach)


def study_reach(scripts: list[Path]) -> list[str] | None:
    """The repo files a study's scripts reach, or None for everything."""
    try:
        from cherrypick.orchestrator import studyversion
    except ImportError:
        return None
    return studyversion.reached(scripts, REPO)


def study_code(scripts: list[Path]) -> str:
    """One hash of the code a study runs on: `code_fingerprint` over what its scripts reach."""
    return code_fingerprint(study_reach(scripts))


def code_fingerprint(reach: list[str] | None = None) -> str:
    """One hash of all the code a study could run on, path and bytes: each code, config and data
    file (`CODE_SUFFIXES`) of every package but the console, its config examples, tools and launcher
    included, and of the root scripts. A study can reach any of them (a module imports another, the
    runner starts a replay by subprocess, a config falls back to its example), so a finished entry
    carries on into a later start only while this is unchanged: a merge of docs, tests or the
    console leaves it, one that touched code does not. Outside it: the Python and the installed
    libraries, and the data under `~/.cherrypick` (`inputs_changed` reports a study's own inputs).
    `reach` narrows it to what one study reaches (`_in_reach`)."""
    h = hashlib.sha256()
    roots = sorted(
        p
        for pattern in CODE_ROOTS
        for p in REPO.glob(pattern)
        if p.is_dir() and not (p.parent.name == "packages" and p.name in NOT_CODE_PACKAGES)
    )
    files = []
    for root in roots:
        for here, dirs, names in os.walk(root):
            dirs[:] = [  # never walked (and os.walk follows no link)
                d for d in dirs if d not in NOT_CODE and not d.startswith(".") and not d.endswith(".egg-info")
            ]
            files += [Path(here) / n for n in names if Path(n).suffix in CODE_SUFFIXES]
    for p in sorted(files):
        rel = p.relative_to(REPO).as_posix()
        if not _in_reach(rel, reach):
            continue
        h.update(rel.encode("utf-8") + b"\0")
        try:
            h.update(hashlib.sha256(p.read_bytes()).digest())
        except OSError:
            h.update(b"unreadable")
    return h.hexdigest()


def progress_path(studies: list[str]) -> Path:
    """Keyed on the studies and the checkout, so a PR worktree's run never carries on from the live
    checkout's (its entries ran other code)."""
    return results_dir() / "reproduce" / f"progress-{canonical_sha256([str(REPO), studies])[:12]}.json"


def _head(run=subprocess.run) -> str | None:
    """The commit a study ran at, for the reader of the report: a long run can span a merge."""
    done = run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True)
    if done.returncode != 0:
        return None
    return done.stdout.strip() or None


def last_study_rows(study: str, db: Path) -> list[dict]:
    """The command of each `study*` step's newest finished row: a study with design and holdout
    steps re-runs both, in the order they were queued."""
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT id, step, args FROM tasks WHERE study = ? AND kind = 'script' AND status = 'done' "
            "AND step LIKE 'study%' ORDER BY id",
            (study,),
        ).fetchall()
    finally:
        conn.close()
    newest: dict[str, dict] = {}
    for r in rows:
        newest[r["step"]] = {"id": r["id"], "step": r["step"], **json.loads(r["args"])}
    return sorted(newest.values(), key=lambda r: r["id"])


def script_path(rel: str, repo: Path | None = None) -> Path | None:
    """The script a row named, found where it lives now (studies moved to packages/backtest/scripts
    on 2026-11-08, after older rows were queued)."""
    repo = repo or REPO
    p = repo / rel
    if p.is_file():
        return p
    for d in SCRIPT_HOMES:
        q = repo / d / Path(rel).name
        if q.is_file():
            return q
    return None


_GONE = object()  # a key only one side has


def _moves(a, b, path: str = ""):
    """Each place `a` and `b` differ, `VOLATILE` keys ignored, as (JSON path, recorded, now). Floats
    compare exactly: the same code on the same data writes the same digits."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k in VOLATILE:
                continue
            p = f"{path}.{k}" if path else str(k)
            if k not in a or k not in b:
                yield p, a.get(k, _GONE), b.get(k, _GONE)
            else:
                yield from _moves(a[k], b[k], p)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            yield f"{path}[len]", a, b
        else:
            for i, (x, y) in enumerate(zip(a, b, strict=True)):
                yield from _moves(x, y, f"{path}[{i}]")
    elif a != b:
        yield path or ".", a, b


def diff_paths(a, b) -> list[str]:
    """The JSON paths where `a` and `b` differ (`_moves`), never their values."""
    return [p for p, _, _ in _moves(a, b)]


#: The words a study judges an arm by, and the blocks it writes them in.
VERDICT_WORDS = frozenset({"pass", "fail", "history pass", "no verdict", "not read"})
JUDGED_KEYS = frozenset({"verdict", "verdicts", "checks"})


def _old_marks() -> tuple[str, ...]:
    try:
        from cherrypick.backtest.readout import OLD_MARKS
    except ImportError:
        return ()
    return OLD_MARKS


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _judged(path: str, was, now) -> bool:
    """Whether a move changes what the study concluded: a verdict word, a yes or no, or anything but a
    number in a block that holds them. An old validation mark says nothing of an arm."""
    if (_number(was) and _number(now)) or path in _old_marks():
        return False
    return (
        any(isinstance(v, bool) or (isinstance(v, str) and v in VERDICT_WORDS) for v in (was, now))
        or not JUDGED_KEYS.isdisjoint(re.split(r"[.\[\]]+", path))
    )  # fmt: skip


def _arm_verdicts(doc) -> dict[str, str]:
    """Each arm's verdict word, from the top-level `verdict` block or each arm's own."""
    if not isinstance(doc, dict):
        return {}
    top = doc.get("verdict")
    if isinstance(top, dict) and top and all(isinstance(w, str) for w in top.values()):
        return dict(top)
    arms = doc.get("arms")
    if not isinstance(arms, dict):
        return {}
    return {
        a: v["verdict"] for a, v in arms.items() if isinstance(v, dict) and isinstance(v.get("verdict"), str)
    }


def _flips(recorded, now) -> dict[str, list[str]]:
    """Each arm whose verdict word moved, as [recorded, now]; an arm only one side has reads `none`."""
    a, b = _arm_verdicts(recorded), _arm_verdicts(now)
    return {k: [a.get(k, "none"), b.get(k, "none")] for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)}


def _still(doc):
    """`doc` without its run-time fields, for a digest that two equal runs share."""
    if isinstance(doc, dict):
        return {k: _still(v) for k, v in doc.items() if k not in VOLATILE}
    return [_still(v) for v in doc] if isinstance(doc, list) else doc


def _json_files(d: Path) -> dict[str, Path]:
    return {
        str(p.relative_to(d)): p
        for p in d.rglob("*.json")
        if not p.name.endswith(".version.json") and "reproduce" not in p.parts
    }


def _load(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _fingerprints(node, path: str = "inputs") -> dict[str, dict]:
    """Each fingerprint in an `inputs` block by its JSON path: the block itself when it holds a
    `sha256`, else every dict under it that does (a study with several inputs nests one per input,
    as `inputs.paths` and `inputs.listing`). A fingerprint's own fields are not searched further."""
    if not isinstance(node, dict):
        return {}
    if "sha256" in node:
        return {path: node}
    out: dict[str, dict] = {}
    for k, v in node.items():
        out.update(_fingerprints(v, f"{path}.{k}"))
    return out


def _older_fingerprints(recorded, now) -> list[str]:
    """The JSON paths to leave out of the comparison: each recorded fingerprint taken by an older
    method (no `method` is the oldest) where the re-run fingerprints the same input by the current one.
    The two cannot be compared, so neither says whether those inputs moved. Where the re-run's
    fingerprint sits at the same path, that path; where it has since been split per input under it,
    the old fingerprint's own fields and the re-run's fingerprints there, so a sibling such as
    `inputs.window` is still compared. Empty when no fingerprint is older."""
    from cherrypick.backtest.study.inputs import FINGERPRINT_METHOD

    def inputs(doc):
        return doc.get("inputs") if isinstance(doc, dict) else None

    current = [q for q, fp in _fingerprints(inputs(now)).items() if fp.get("method") == FINGERPRINT_METHOD]
    out: set[str] = set()
    for path, fp in _fingerprints(inputs(recorded)).items():
        if fp.get("method") == FINGERPRINT_METHOD:
            continue
        if path in current:
            out.add(path)
        elif split := [q for q in current if _under(q, path)]:
            out.update([f"{path}.{k}" for k in fp] + split)
    return sorted(out)


def _under(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith((f"{prefix}.", f"{prefix}["))


def compare_folders(before: Path, after: Path, since: float) -> dict:
    """Compare the JSON files the run wrote (modified at or after `since`) with their recorded copies.
    A file whose recorded fingerprint is an older method has that fingerprint left out, the rest of
    its `inputs` still compared, and is listed in `older_fingerprint`. A file whose `inputs` moved is
    listed in `inputs_moved`, read from all its moved paths, since `moved` keeps only the first."""
    written = {k: p for k, p in _json_files(after).items() if p.stat().st_mtime >= since}
    copies = sorted(k for k in written if Path(k).match(CONFIG_COPY))
    written = {k: p for k, p in written.items() if k not in copies}
    if not written:
        return {"status": "skipped", "why": "the run wrote no JSON file"}
    judged: list[str] = []
    flips: dict[str, dict] = {}
    only_numbers = True
    was_docs, now_docs = {}, {}
    moved: dict[str, list[str]] = {}
    older: list[str] = []
    grew: list[str] = []
    inputs_moved: list[str] = []
    for name, p in written.items():
        old = before / name
        if not old.is_file():
            moved[name] = ["(new file)"]
            only_numbers = False
            now_docs[name] = _still(_load(p))
            continue
        recorded, now = _as_read_now(_load(old), _load(p))
        was_docs[name], now_docs[name] = _still(recorded), _still(now)
        full = list(_moves(recorded, now))
        stale = _older_fingerprints(recorded, now)
        if stale:
            older.append(name)
            full = [x for x in full if not any(_under(x[0], prefix) for prefix in stale)]
        # Read off every move, before the list below is cut to MAX_PATHS.
        only_numbers = only_numbers and all(_number(a) and _number(b) for _, a, b in full)
        if any(_judged(*x) for x in full):
            judged.append(name)
            if f := _flips(recorded, now):
                flips[name] = f
        d = [x[0] for x in full]
        if d:
            if any(x.startswith("inputs.") for x in d):
                inputs_moved.append(name)
            moved[name] = d[:MAX_PATHS] + ([f"... {len(d) - MAX_PATHS} more"] if len(d) > MAX_PATHS else [])
            if _window_grew(recorded, now):
                grew.append(name)
    out = {"status": "differs" if moved else "identical", "files": sorted(written), "moved": moved}
    if moved:
        # What a re-record or the owner's decision rests on (`_settle`).
        out.update(only_numbers=only_numbers, judged=judged, flips=flips)
        out["recorded_sha"] = canonical_sha256(was_docs)
        out["digest"] = canonical_sha256([was_docs, now_docs])
    if older:
        out["older_fingerprint"] = sorted(older)
    if grew:
        out["window_grew"] = sorted(grew)
    if inputs_moved:
        out["inputs_moved"] = sorted(inputs_moved)
    if copies:
        out["config_copies"] = copies
    return out


def _as_read_now(recorded, now):
    """Both results as a reader takes them now: a top-level `run_id` (new on every run) left out of
    each, with any top-level `*_run_id` that repeats it on both sides (item 50's `live_1400_run_id`
    names the run itself; one that names another run is compared), and an old validation mark
    (`readout.OLD_MARKS`) left out of the recorded one where the re-run no longer writes it. A mark the
    re-run still writes is compared."""
    if not isinstance(recorded, dict) or not isinstance(now, dict):
        return recorded, now
    marks = _old_marks()

    def own_id(doc, k):
        return doc.get("run_id") is not None and doc.get(k) == doc["run_id"]

    ids = {k for k in recorded if k.endswith("_run_id") and own_id(recorded, k) and own_id(now, k)}
    ids.add("run_id")

    def gone(k):
        return k in ids or (k in marks and k not in now)

    return {k: v for k, v in recorded.items() if not gone(k)}, {k: v for k, v in now.items() if k not in ids}


def _window(doc) -> tuple[str, str] | None:
    """A result's top-level window as (first, last) day: `[from, to]` or `{"from", "through"}`."""
    w = doc.get("window") if isinstance(doc, dict) else None
    if isinstance(w, list) and len(w) == 2 and all(isinstance(x, str) for x in w):
        return w[0], w[1]
    if isinstance(w, dict) and isinstance(w.get("from"), str) and isinstance(w.get("through"), str):
        return w["from"], w["through"]
    return None


def _window_grew(recorded, now) -> bool:
    """The re-run read from the same first day to a later last one."""
    a, b = _window(recorded), _window(now)
    return bool(a and b and a[0] == b[0] and b[1] > a[1])


def _package_corrections(before: Path, moved: list[str], repo: Path) -> list[dict] | None:
    """The package log entries that explain every moved file, or None when one has none: an entry
    of a package its stamp depends on, dated after the stamp's day, as the studies board reads it
    (`studyversion.package_corrections`). A file with no stamp, a stamp with no day, or a malformed
    log (the board names it) explains nothing."""
    try:
        from cherrypick.orchestrator import studyversion
    except ImportError:
        return None
    found: dict[tuple, dict] = {}
    for name in moved:
        try:
            entries = studyversion.package_corrections(_load(studyversion.stamp_path(before / name)), repo)
        except studyversion.BadLog:
            return None
        if not entries:
            return None
        for e in entries:
            entry = {"log": e["log"], "on": e["on"], "what": e["what"]}
            found[tuple(entry.values())] = entry
    return sorted(found.values(), key=lambda e: (e["on"], e["log"]))


def _corrections(script: Path) -> int | None:
    try:
        from cherrypick.orchestrator import studyversion
    except ImportError:
        return None
    try:
        return len(studyversion.corrections(script))
    except Exception:  # noqa: BLE001 -- a malformed log is reported elsewhere; here it only reads "unknown"
        return None


def _recorded_version(folder: Path) -> int | None:
    versions = []
    for p in folder.glob("*.version.json"):
        v = (_load(p) or {}).get("version")
        if isinstance(v, int):
            versions.append(v)
    return min(versions) if versions else None


def _last_line(text: str) -> str | None:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return lines[-1][:300] if lines else None


def reproduce(
    study: str, *, db: Path, out_root: Path, run=subprocess.run, python: str = sys.executable
) -> dict:
    """Re-run one study and compare. Its result folder is restored, unless the re-run is one that may
    take its place (`_settle`); the stamps of an identical one are brought to the code now."""
    folder = results_dir() / study
    if why := legacy_hold(study, folder):  # first: a stopped run may have taken the folder with it
        return {"status": "held", "why": why}
    rows = last_study_rows(study, db)
    if not rows:
        return {"status": "skipped", "why": "no finished study row in the queue"}
    if not folder.is_dir():
        return {"status": "skipped", "why": f"no result folder {folder}"}
    scripts = [script_path(r["path"]) for r in rows]
    if any(s is None for s in scripts):
        return {"status": "skipped", "why": "a script its rows ran is no longer in the repo"}
    out = _rerun(study, rows, scripts, folder, out_root, run, python, db)
    if out.get("status") == "identical":
        why_not = restamp_refusal()
        if why_not:
            out["restamp_skipped"] = why_not
        else:
            out["restamped"], failed = restamp(folder, out.get("files", []), scripts[-1])
            if failed:
                out["restamp_failed"] = failed
    return out


def restamp_refusal(repo: Path | None = None, run=subprocess.run) -> str | None:
    """Why this checkout may not re-stamp, or None: only a clean checkout whose HEAD is already on
    `origin/main`, so a stamp never hashes code that does not ship (a PR's worktree, a local edit)."""
    repo = repo or REPO

    def git(*a):
        return run(["git", "-C", str(repo), *a], capture_output=True, text=True)

    if git("merge-base", "--is-ancestor", "HEAD", "origin/main").returncode != 0:
        return "this checkout's HEAD is not on origin/main"
    dirty = git("status", "--porcelain", "--untracked-files=no")
    if dirty.returncode != 0 or dirty.stdout.strip():
        return "this checkout has uncommitted changes"
    return None


def restamp(folder: Path, names: list[str], fallback: Path) -> tuple[list[str], dict[str, str]]:
    """Bring the stamp of each identical result file in `folder` to the code now
    (`studyversion.restamp`), the script its stamp names (or `fallback`): the names re-stamped, and
    each that could not be written with why (a failed write never stops the sweep)."""
    try:
        from cherrypick.orchestrator import studyversion
    except ImportError:
        return [], {}
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    done, failed = [], {}
    for name in names:
        output = folder / name
        recorded = studyversion.read_stamp(output)
        if recorded is None:
            continue
        script = script_path(str(recorded.get("script") or "")) if recorded.get("script") else None
        try:
            if studyversion.restamp(output, script or fallback, REPO, now=now) is not None:
                done.append(name)
        except OSError as exc:
            failed[name] = f"{type(exc).__name__}: {exc}"
    return done, failed


def _rerun(study, rows, scripts, folder: Path, out_root: Path, run, python, db: Path) -> dict:
    code, started = study_code(scripts), _head()
    keep = _put_aside(study, folder)
    since = datetime.now().timestamp() - 1
    out = {"rows": [r["id"] for r in rows], "started": started}
    try:
        for r, script in zip(rows, scripts, strict=True):
            argv = [python, str(script), *r.get("args", [])]
            done = run(argv, cwd=str(REPO), capture_output=True, text=True, env=dict(os.environ))
            if done.returncode != 0:
                said = _last_line(done.stderr) or _last_line(done.stdout)
                return {**out, "status": "failed", "step": r["step"], "exit": done.returncode, "said": said}
        out.update(compare_folders(keep, folder, since))
        if out["status"] == "differs":
            now, recorded = _corrections(scripts[-1]), _recorded_version(keep)
            # Most specific first. A grown window compared nothing, so no log explains it; a package's
            # log is the broadest explanation, so it is read last and never over a moved input.
            if out.get("window_grew") == sorted(out["moved"]):
                out.update(
                    status="window_grew",
                    why="it read its store to a later day than the recorded run: the two can't be compared",
                )
            elif now is not None and recorded is not None and now > recorded:
                out.update(status="expected", why=f"its correction log grew from version {recorded} to {now}")
            elif out.get("inputs_moved"):
                # The study's own `inputs` fingerprint (the kit's `Inputs`) moved: its declared paths
                # hold more or other data than when it ran, so the code is not what changed.
                out.update(status="inputs_changed", why="the inputs it declared hold different data now")
            elif not out.get("window_grew") and (
                logged := _package_corrections(keep, sorted(out["moved"]), REPO)
            ):
                names = sorted({Path(e["log"]).parent.name for e in logged})
                out.update(
                    status="expected",
                    why=f"code it rests on logged a correction since it was recorded ({', '.join(names)})",
                    corrections=logged,
                )
        if out.get("older_fingerprint") and not out.get("why"):
            out["why"] = (
                "its recorded inputs fingerprint is an older method, so whether its inputs moved is not "
                "known until a run records the current one"
            )
        dest = out_root / study
        dest.mkdir(parents=True, exist_ok=True)
        for name in out.get("files", []):
            (dest / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(folder / name, dest / name)
        if out.get("moved"):
            # `accept` puts back all the run wrote, not only the JSON compared (a report, a registry copy).
            out["written"] = _written(folder, since)
            for name in set(out["written"]) - set(out["files"]):
                (dest / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(folder / name, dest / name)
            _settle(out, study, scripts, folder, keep, dest, code, db)
        return out
    finally:
        if keep.exists():  # gone once the re-run took the folder's place (`_settle`)
            _put_back(keep, folder)


def _written(folder: Path, since: float) -> list[str]:
    """Every file the run wrote in the study's folder, stamps aside."""
    return sorted(
        str(p.relative_to(folder))
        for p in folder.rglob("*")
        if p.is_file() and not p.name.endswith(".version.json") and p.stat().st_mtime >= since
    )


#: A kept re-run's own record, beside its files: what `accept` reads.
ENTRY = "reproduce-entry.json"


def later_steps(study: str, db: Path) -> list[str]:
    """The study's finished script steps queued after its newest `study*` one (item 72's `kill`): they
    read the recorded result, and a reproduce run does not run them."""
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT step FROM tasks WHERE study = ? AND kind = 'script' AND status = 'done' "
            "AND step NOT LIKE 'study%' AND id > (SELECT MAX(id) FROM tasks WHERE study = ? "
            "AND kind = 'script' AND status = 'done' AND step LIKE 'study%') ORDER BY id",
            (study, study),
        ).fetchall()
    finally:
        conn.close()
    return list(dict.fromkeys(r[0] for r in rows))


def declined(study: str, db: Path) -> set[str]:
    """The digest of each re-run the owner turned down: a `reproduce/<study>` row that asked for a
    decision and was dismissed."""
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT result FROM tasks WHERE study = 'reproduce' AND step = ? AND dismissed_at IS NOT NULL",
            (study,),
        ).fetchall()
    finally:
        conn.close()
    found = (((json.loads(r[0]) if r[0] else {}).get("decision") or {}).get(study) or {} for r in rows)
    return {d["digest"] for d in found if d.get("digest")}


def _said(flips: dict[str, dict]) -> str:
    """The arms that flipped, in words: `s15-w3 fail to pass`, by file when more than one moved."""
    parts = []
    for name, arms in sorted(flips.items()):
        words = ", ".join(f"{a} {was} to {now}" for a, (was, now) in arms.items())
        parts.append(f"{Path(name).stem}: {words}" if len(flips) > 1 else words)
    return "; ".join(parts) or "a check changed, no arm's verdict did"


#: Why a re-run was not stamped when the code it runs on moved under it. `accept` reads it again.
CODE_CHANGED = "the code changed while the study ran"


def _settle(out, study, scripts: list, folder: Path, keep: Path, dest: Path, code: str, db: Path) -> None:
    """Say what becomes of a re-run that came out different, and keep its record beside its files.

    A verdict or check that changed is the owner's: `needs_decision`, or `kept` when the owner already
    turned down this same re-run. It is asked of a `differs` or an `expected` only: a grown window or a
    moved input is other data, not another answer on the same data. An `expected` whose moves are only
    numbers takes the recorded folder's place (`rerecorded`)."""
    asks = out["status"] in ("differs", "expected") and out["judged"]
    if asks and out["digest"] in declined(study, db):
        out.update(status="kept", why="the owner kept the recorded result over this same re-run")
    elif asks:
        out.update(was=out["status"], status="needs_decision", decision=_said(out["flips"]))
    refusal = restamp_refusal()
    if refusal is None and study_code(scripts) != code:
        refusal = CODE_CHANGED
    if refusal:
        out["unstamped"] = refusal
    else:
        try:
            _stamp_rerun(dest, folder, out["files"], scripts[-1])
        except Exception as exc:  # noqa: BLE001 -- a malformed log or a full disk: say so, keep the report
            refusal = out["unstamped"] = f"its files could not be stamped ({type(exc).__name__}: {exc})"
    out["later_steps"] = later_steps(study, db)
    out["not_rewritten"] = sorted(
        n for p in keep.rglob("*")
        if p.is_file() and not p.name.endswith(".version.json")
        and (n := str(p.relative_to(keep))) not in out["written"]
    )  # fmt: skip
    if out["status"] == "expected":
        why = refusal or _not_only_numbers(out)
        if why:
            out["rerecord_skipped"] = why
        else:
            backup = dest.with_name(f"{study}.recorded")
            _take_place(dest, folder, keep, backup, out["written"])
            out.update(status="rerecorded", backup=str(backup))
    write_json_atomic(dest / ENTRY, {"study": study, "commit": _head(), **out}, indent=1)


def _not_only_numbers(out: dict) -> str | None:
    """Why an explained difference may not be recorded by itself, or None."""
    if not out["only_numbers"]:
        return "more than numbers moved"
    if out.get("inputs_moved") or out.get("older_fingerprint"):
        return "whether its inputs moved is not known, or they did"
    if out.get("window_grew"):
        return "a file read its store to a later day"
    if out["later_steps"]:
        return f"step(s) {', '.join(out['later_steps'])} read the recorded result and would need a re-run"
    return None


def _stamp_rerun(dest: Path, folder: Path, names: list[str], fallback: Path) -> None:
    """Stamp each kept file whose recorded copy has a stamp, on the code the re-run ran on."""
    from cherrypick.orchestrator import studyversion

    now = datetime.now().astimezone().isoformat(timespec="seconds")
    for name in names:
        old = studyversion.read_stamp(folder / name)
        if old is not None:
            script = script_path(str(old["script"])) if old.get("script") else None
            studyversion.stamp(dest / name, script or fallback, REPO, now=now)


def _take_place(dest: Path, folder: Path, keep: Path, backup: Path, names: list[str]) -> None:
    """Put a kept re-run's files and stamps in the study's folder and keep the recorded folder as
    `backup`. `keep` is the whole recorded folder, aside; renaming it is the one step that commits, so
    a stop before it leaves a copy the next run puts back, and one after it leaves the new result."""
    from cherrypick.orchestrator import studyversion

    for name in names:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(dest / name, folder / name)
        stamp = studyversion.stamp_path(dest / name)
        if stamp.is_file():
            shutil.copy2(stamp, studyversion.stamp_path(folder / name))
    keep.rename(backup)


#: What a kept re-run may be for the owner to record it.
ACCEPTABLE = ("differs", "expected", "needs_decision", "kept")


def _study_scripts(study: str) -> list[Path]:
    """The scripts a re-run of the study runs, where they live now; empty when one is gone."""
    found = [script_path(r["path"]) for r in last_study_rows(study, queue_db())]
    return [] if None in found else found


def _untouched_since_start(study: str, entry: dict, dest: Path) -> bool:
    """Whether a re-run set down as `CODE_CHANGED` ran on one version of its own code after all: no step
    main took from the commit it began at to the one here touched a file it reaches. Each step is read,
    not the two ends, so a change put back since still counts. False whenever that cannot be told."""
    started = entry.get("started")
    if not started:  # kept before `started` was: the report of that run says it, until the next one
        report = _load(results_dir() / "reproduce" / "latest.json") or {}
        if report.get("at") == dest.parent.name:
            started = (report.get("studies", {}).get(study) or {}).get("commit")
    scripts = _study_scripts(study)
    if entry.get("unstamped") != CODE_CHANGED or not started or not scripts:
        return False

    def git(*a):
        return subprocess.run(["git", "-C", str(REPO), *a], capture_output=True, text=True, encoding="utf-8")

    if git("merge-base", "--is-ancestor", started, "HEAD").returncode != 0:
        return False
    steps = git(
        "-c", "core.quotePath=false", "log", "--first-parent", "-m", "--no-renames", "--name-only",
        "--format=", f"{started}..HEAD",
    )  # fmt: skip
    if steps.returncode != 0:
        return False
    reach = study_reach(scripts)
    return not any(_is_code(f) and _in_reach(f, reach) for f in steps.stdout.splitlines() if f)


def _accept_refusal(study: str, entry: dict | None, dest: Path | None, folder: Path) -> str | None:
    """Why a kept re-run cannot be recorded now, or None."""
    from cherrypick.orchestrator import studyversion

    if entry is None or entry.get("status") not in ACCEPTABLE:
        return f"its re-run is {entry['status'] if entry else 'not kept'}: nothing to record"
    again = f"set its row aside (`queue-dismiss`) and queue it again (`queue --studies {study}`)"
    if entry.get("unstamped") and not _untouched_since_start(study, entry, dest):
        return f"that re-run cannot be stamped ({entry['unstamped']}): {again}"
    if why := restamp_refusal():
        return why
    if gone := [n for n in entry["written"] if not (dest / n).is_file()]:
        return f"that re-run's copy is not whole ({', '.join(gone)} is gone): {again}"
    recorded = {}
    for name in entry["files"]:
        was, now = _load(folder / name), _load(dest / name)
        if was is not None:
            recorded[name] = _still(_as_read_now(was, now)[0])
        stamped = studyversion.read_stamp(dest / name)
        if stamped and (studyversion.state(stamped, None, REPO) or {}).get("changed_files"):
            return f"code it rests on changed since that re-run: {again}"
    if canonical_sha256(recorded) != entry["recorded_sha"]:
        return f"the recorded result changed since that re-run: {again}"
    return None


def _accept(study: str) -> int:
    """Record a study's kept re-run over its recorded result, on the owner's word, and set its queue
    row aside. The re-run is the one the open row asks about, by its digest: a later one, from a PR's
    worktree or another day's code, may say something else. With no row asking, it is the newest that
    can be recorded. The register is not touched: a recorded study's verdict there is written once."""
    recover()
    folder = results_dir() / study
    row, digest = _open_row(study)
    paths = sorted((results_dir() / "reproduce").glob(f"*/{study}/{ENTRY}"), key=lambda p: p.parts[-3])
    kept = [(p, e) for p in reversed(paths) if (e := _load(p)) and digest in (None, e.get("digest"))]
    refusals = [_accept_refusal(study, e, p.parent, folder) for p, e in kept]
    if None not in refusals:
        why = refusals[0] if refusals else _accept_refusal(study, None, None, folder)
        print(json.dumps({"ok": False, "study": study, "error": why}))
        return 1
    path, entry = kept[refusals.index(None)]
    dest = path.parent
    if entry.pop("unstamped", None):  # its own code never moved (`_untouched_since_start`)
        _stamp_rerun(dest, folder, entry["files"], _study_scripts(study)[-1])
    backup = dest.with_name(f"{study}.recorded")
    keep = _put_aside(study, folder)
    try:
        _take_place(dest, folder, keep, backup, entry["written"])
    finally:
        if keep.exists():
            _put_back(keep, folder)
    write_json_atomic(path, {**entry, "status": "accepted", "backup": str(backup)}, indent=1)
    out = {"ok": True, "study": study, "rerun": dest.parent.name, "backup": str(backup)}
    out.update(rerun_steps=entry["later_steps"], not_rewritten=entry["not_rewritten"])
    if entry["flips"]:
        out["flips"] = _said(entry["flips"])
        out["register"] = f"still reads {_register_status(study)}: its row and Result are edited by hand"
    if row is not None:
        why = f"accepted: recorded from the re-run of {dest.parent.name}"
        done = subprocess.run(
            [sys.executable, str(REPO / "packages" / "orchestrator" / "run.py"), "queue-dismiss",
             "--task-id", str(row), "--why", why],
            cwd=str(REPO), capture_output=True, text=True,
        )  # fmt: skip
        out["row" if done.returncode == 0 else "row_not_dismissed"] = row
    print(json.dumps(out))
    return 0


def _register_status(study: str) -> str:
    """The verdict the register records for a study, or why it is not known."""
    from cherrypick.orchestrator import hypotheses

    try:
        rows = hypotheses.load().get("hypotheses", [])
    except (OSError, ValueError):
        return "unknown (it could not be read)"
    return next((str(h.get("status")) for h in rows if h.get("study") == study), "nothing (no row)")


def _open_row(study: str) -> tuple[int | None, str | None]:
    """The newest `reproduce/<study>` row, when it failed and is not set aside, and the digest of the
    re-run it asks about."""
    conn = sqlite3.connect(f"file:{queue_db()}?mode=ro", uri=True)
    try:
        row = conn.execute(
            "SELECT id, status, dismissed_at, result FROM tasks WHERE study = 'reproduce' AND step = ? "
            "AND status != 'cancelled' ORDER BY id DESC LIMIT 1",
            (study,),
        ).fetchone()
    finally:
        conn.close()
    if row is None or row[1] != "failed" or row[2]:
        return None, None
    asked = (json.loads(row[3] or "{}") or {}).get("decision") or {}
    return row[0], (asked.get(study) or {}).get("digest")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    p = sub.add_parser("run")
    p.add_argument(
        "--studies", nargs="*", default=None, help=f"default: the standing sample {', '.join(SAMPLE)}"
    )
    p.add_argument("--out", default=None)
    q = sub.add_parser("queue", help="one research-queue row per study, run from the live checkout")
    q.add_argument(
        "--studies", nargs="*", default=None, help=f"default: the standing sample {', '.join(SAMPLE)}"
    )
    a = sub.add_parser("accept", help="record a study's newest kept re-run, on the owner's word")
    a.add_argument("--study", required=True)
    args = ap.parse_args(argv)
    if args.step == "queue":
        return _queue(list(args.studies or SAMPLE))
    if not looplock.acquire(lock_path(), alive=looplock.pid_alive):
        print(f"refused: another reproduce run holds {lock_path()}", file=sys.stderr)
        return 2
    try:
        return _accept(args.study) if args.step == "accept" else _run(args)
    finally:
        looplock.release(lock_path())


def _queue(studies: list[str]) -> int:
    """Add one research-queue row per study, `reproduce/<study>`, each re-running that study alone, so
    each has its own log, verdict, failure and retry, and one slow or held study holds up no other.
    Every row declares the one report file as its output, which the queue reads as two rows writing
    the same file: they run one after another, never into each other's lock. The rows run from the
    live checkout, whatever checkout this is."""
    queued, refused = [], {}
    for s in studies:
        task = {"path": "packages/backtest/scripts/reproduce_studies.py", "args": ["run", "--studies", s]}
        done = subprocess.run(
            [sys.executable, str(REPO / "packages" / "orchestrator" / "run.py"), "queue-add",
             "--study", "reproduce", "--step", s, "--task", "script", "--task-args", json.dumps(task),
             "--output", str(results_dir() / "reproduce" / "latest.json")],
            cwd=str(REPO), capture_output=True, text=True,
        )  # fmt: skip
        try:
            said = json.loads(done.stdout)
        except ValueError:
            said = {}
        if done.returncode == 0 and said.get("ok"):
            queued.append(s)
        else:
            refused[s] = said.get("error") or _last_line(done.stderr) or _last_line(done.stdout)
    print(json.dumps({"queued": queued, "refused": refused}))
    return 1 if refused else 0


def _resume(studies: list[str]) -> dict | None:
    """The progress of an earlier run over the same studies that stopped before its report, or None.
    Only entries that ran on the code there is now carry on (`code_fingerprint`): after a merge that
    touched code, an entry says nothing about this code, so its study runs again."""
    doc = _load(progress_path(studies))
    if (
        isinstance(doc, dict)
        and doc.get("studies") == studies
        and isinstance(doc.get("done"), dict)
        and isinstance(doc.get("starts"), int)
    ):
        now = code_fingerprint()
        doc["done"] = {s: e for s, e in doc["done"].items() if isinstance(e, dict) and e.get("code") == now}
        return doc
    return None


def _keep_failure(dest: Path, start: int, entry: dict) -> None:
    """Keep a failed study's reason beside the run, one file per start (`failed-<start>.json`), so the
    next run's report, which replaces this one's, does not take it away. Only the step, its exit, its
    last line and the commit: the whole stderr stays in the queue row's own log."""
    dest.mkdir(parents=True, exist_ok=True)
    keep = {k: entry.get(k) for k in ("step", "exit", "said", "commit")}
    write_json_atomic(dest / f"failed-{start}.json", keep, indent=1)


def _run(args) -> int:
    for s in recover():
        print(f"{s}: put back the folder a stopped run left aside", file=sys.stderr)
    studies = list(args.studies or SAMPLE)
    state = _resume(studies) or {
        "at": datetime.now().strftime("%Y%m%d-%H%M%S"),
        "studies": studies,
        "done": {},
        "starts": 0,
    }
    state["starts"] += 1
    out_root = results_dir() / "reproduce" / state["at"]
    out_root.mkdir(parents=True, exist_ok=True)
    progress = progress_path(studies)
    write_json_atomic(progress, state)
    reporter = core_progress.Reporter("reproduce_studies-run")
    reporter.split("studies", studies, unit="studies", done=list(state["done"]))
    failures: dict[str, dict] = {}
    try:
        for s in studies:
            if s in state["done"]:
                # `split` already counted it as skipped.
                print(f"{s}: {state['done'][s]['status']} (from an earlier start)", file=sys.stderr)
                continue
            print(f"{s}: running", file=sys.stderr)
            reporter.at("studies", s)
            code, commit = code_fingerprint(), _head()  # the code it runs on, read before it starts
            entry = reproduce(s, db=queue_db(), out_root=out_root)
            entry["commit"], entry["code"] = commit, code
            if entry["status"] in ("failed", "held"):
                # Never saved, so a retry runs it again: a shutdown can stop the study's own process
                # before this one, which then reads the kill as the study's failure, and a held
                # study is checked again once a person has read its copy.
                failures[s] = entry
                if entry["status"] == "failed":
                    _keep_failure(out_root / s, state["starts"], entry)
            else:
                state["done"][s] = entry
                write_json_atomic(progress, state)
            print(f"{s}: {entry['status']}", file=sys.stderr)
            reporter.advance("studies", key=s, current=s)
    except BaseException:
        reporter.finish("failed")
        raise
    reporter.finish("done")
    done = {s: state["done"].get(s) or failures[s] for s in studies}  # in the order asked
    report = {"at": state["at"], "repo": str(REPO), "starts": state["starts"], "studies": done}
    counts: dict[str, int] = {}
    for r in report["studies"].values():
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    report["counts"] = counts
    path = Path(args.out) if args.out else results_dir() / "reproduce" / "latest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(path, report, indent=1)
    if not failures:  # kept otherwise, so a retry runs only the studies that failed
        progress.unlink(missing_ok=True)
    statuses = {s: r["status"] for s, r in report["studies"].items()}
    said = {"written": str(path), "counts": counts, "studies": statuses}
    asked = {s: r for s, r in report["studies"].items() if r["status"] == "needs_decision"}
    if asked:
        # The queue keeps `decision` in the row's result and `error` as its note (`researchqueue`).
        said["decision"] = {s: {"said": r["decision"], "digest": r["digest"]} for s, r in asked.items()}
        said["error"] = "needs your decision: " + "; ".join(f"{s}: {r['decision']}" for s, r in asked.items())
    print(json.dumps(said))
    return 1 if any(counts.get(s) for s in ("differs", "failed", "held", "needs_decision")) else 0


if __name__ == "__main__":
    sys.exit(main())
