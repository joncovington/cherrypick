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
4. the folder is put back exactly as it was, whatever happened, and the re-run's files are kept beside
   it under `reproduce/<stamp>/<study>/` for a look.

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
1 when any study differs, failed or is held, so a research-queue row notifies.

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


def code_fingerprint() -> str:
    """One hash of all the code a study could run on, path and bytes: each code, config and data
    file (`CODE_SUFFIXES`) of every package but the console, its config examples, tools and launcher
    included, and of the root scripts. A study can reach any of them (a module imports another, the
    runner starts a replay by subprocess, a config falls back to its example), so a finished entry
    carries on into a later start only while this is unchanged: a merge of docs, tests or the
    console leaves it, one that touched code does not. Outside it: the Python and the installed
    libraries, and the data under `~/.cherrypick` (`inputs_changed` reports a study's own inputs)."""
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
        h.update(p.relative_to(REPO).as_posix().encode("utf-8") + b"\0")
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


def diff_paths(a, b, path: str = "") -> list[str]:
    """The JSON paths where `a` and `b` differ, `VOLATILE` keys ignored. Floats compare exactly: the
    same code on the same data writes the same digits."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            if k in VOLATILE:
                continue
            p = f"{path}.{k}" if path else str(k)
            if k not in a or k not in b:
                out.append(p)
            else:
                out += diff_paths(a[k], b[k], p)
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{path}[len]"]
        out = []
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            out += diff_paths(x, y, f"{path}[{i}]")
        return out
    return [] if a == b else [path or "."]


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
    moved: dict[str, list[str]] = {}
    older: list[str] = []
    grew: list[str] = []
    inputs_moved: list[str] = []
    for name, p in written.items():
        old = before / name
        if not old.is_file():
            moved[name] = ["(new file)"]
            continue
        recorded, now = _as_read_now(_load(old), _load(p))
        d = diff_paths(recorded, now)
        stale = _older_fingerprints(recorded, now)
        if stale:
            older.append(name)
            d = [x for x in d if not any(_under(x, prefix) for prefix in stale)]
        if d:
            if any(x.startswith("inputs.") for x in d):
                inputs_moved.append(name)
            moved[name] = d[:MAX_PATHS] + ([f"... {len(d) - MAX_PATHS} more"] if len(d) > MAX_PATHS else [])
            if _window_grew(recorded, now):
                grew.append(name)
    out = {"status": "differs" if moved else "identical", "files": sorted(written), "moved": moved}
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
    each, and an old validation mark (`readout.OLD_MARKS`) left out of the recorded one where the
    re-run no longer writes it. A mark the re-run still writes is compared."""
    if not isinstance(recorded, dict) or not isinstance(now, dict):
        return recorded, now
    try:
        from cherrypick.backtest.readout import OLD_MARKS
    except ImportError:
        OLD_MARKS = ()

    def gone(k):
        return k == "run_id" or (k in OLD_MARKS and k not in now)

    return {k: v for k, v in recorded.items() if not gone(k)}, {k: v for k, v in now.items() if k != "run_id"}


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
    """Re-run one study and compare; its result folder is always restored, and the stamps of an
    identical one brought to the code now."""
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
    out = _rerun(study, rows, scripts, folder, out_root, run, python)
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


def _rerun(study, rows, scripts, folder: Path, out_root: Path, run, python) -> dict:
    keep = _put_aside(study, folder)
    since = datetime.now().timestamp() - 1
    out = {"rows": [r["id"] for r in rows]}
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
        return out
    finally:
        _put_back(keep, folder)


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
    args = ap.parse_args(argv)
    if args.step == "queue":
        return _queue(list(args.studies or SAMPLE))
    if not looplock.acquire(lock_path(), alive=looplock.pid_alive):
        print(f"refused: another reproduce run holds {lock_path()}", file=sys.stderr)
        return 2
    try:
        return _run(args)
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
    print(json.dumps({"written": str(path), "counts": counts, "studies": statuses}))
    return 1 if counts.get("differs") or counts.get("failed") or counts.get("held") else 0


if __name__ == "__main__":
    sys.exit(main())
