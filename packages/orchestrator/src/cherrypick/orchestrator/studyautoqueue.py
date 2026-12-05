"""A declared study queues itself (#1766).

A study used to wait after its declaration merged until someone ran `queue-chain`. The
`research-auto-queue` job (`run.py queue-auto`) now queues the chain of each register row that:

- is `declared`, from item `AUTO_FROM` on (a row declared before it is listed on the board and left
  for a person: nobody agreed to start it by itself);
- has its whole card (`hypotheses.card_problems`);
- has a first script, committed on `main` in this checkout and unchanged there (`on_main`), that
  declares a `CHAIN`;
- has never had a queue row that was not cancelled.

The chain is queued whole through `studychain.queue_chain`, so every row is checked by the queue's
allow-list as one added by hand is. A row that qualifies but cannot be queued is `held` with the
reason; the job records the list (`save`) and the watchdog's standing list says it (`held`). A study
judged only on paper (`forward`, no scripts) has nothing to run and is not considered.

It places no order, writes no config, and runs nothing itself: it only adds research-queue rows.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path

from cherrypick.core import home as _home
from cherrypick.core.jsonio import write_json_atomic

from . import hypotheses, studychain
from . import researchqueue as rq
from .util import CREATE_NO_WINDOW

AUTO_FROM = hypotheses.CARD_FROM


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        timeout=30,
        creationflags=CREATE_NO_WINDOW,
    )


def on_main(root: Path, rel: str) -> str | None:
    """Why `rel` is not a script committed on main in the checkout at `root`, or None when it is: the
    checkout is on `main`, the file is in its last commit, and it has no change against that commit."""
    try:
        branch = _git(root, "symbolic-ref", "--short", "HEAD")
        if branch.returncode != 0:  # a detached HEAD has no branch to name
            return "the checkout is not on a branch"
        if branch.stdout.strip() != "main":
            return f"the checkout is on branch {branch.stdout.strip()}, not main"
        if _git(root, "cat-file", "-e", f"HEAD:{rel}").returncode != 0:
            return f"{rel} is not committed"
        if _git(root, "diff", "--quiet", "HEAD", "--", rel).returncode != 0:
            return f"{rel} is changed in this checkout"
    except (OSError, subprocess.SubprocessError):
        return "git could not read the checkout"
    return None


def _due(row: dict, studies_queued: set[str]) -> bool:
    rid = row.get("id")
    return (
        row.get("status") == "declared"
        and isinstance(rid, int)
        and rid >= AUTO_FROM
        and bool(row.get("scripts"))
        and row.get("study") not in studies_queued
    )


def _why_not(row: dict, root: Path, check: Callable[[Path, str], str | None]) -> str | None:
    """Why a due row cannot be queued before its chain is tried, or None."""
    if hypotheses.card_problems(row.get("card")):
        return "its card is not whole: `run.py hypotheses` names what is missing"
    rel = row["scripts"][0]
    if not isinstance(rel, str) or not (root / rel).is_file():
        return f"{rel} is not in this checkout"
    return check(root, rel)


def _queue(row: dict, root: Path, path, tracked, results) -> tuple[list[str], str | None]:
    """Queue a row's chain: its step names, or why it was refused."""
    try:
        out = studychain.queue_chain(
            row["scripts"][0], study=row["study"], path=path, root=root, tracked=tracked, results=results
        )
    except studychain.BadChain as exc:
        return [], str(exc)
    except (rq.Refused, OSError, SyntaxError) as exc:
        return [], f"its chain was refused: {exc}"
    return [a["name"].split("/", 1)[1] for a in out["added"]], None


def run(
    reg: dict,
    *,
    path: Path | None = None,
    root: Path | None = None,
    check: Callable[[Path, str], str | None] | None = None,
    tracked=None,
    results: Callable[[str], Path] = studychain.results_for,
    notify: Callable[[str, str, str], object] = lambda *a: None,
) -> dict:
    """Queue every due study's chain: `{queued: [{study, steps}], held: [{study, why}]}`. One study
    that cannot be queued never holds back the next."""
    root = root or rq.repo_root()
    check = check or on_main
    seen = {r["study"] for r in rq.rows(path, limit=1_000_000) if r.get("status") != "cancelled"}
    queued, held = [], []
    for row in reg.get("hypotheses", []):
        if not _due(row, seen):
            continue
        study = row["study"]
        why = _why_not(row, root, check)
        steps, why = ([], why) if why else _queue(row, root, path, tracked, results(study))
        if why is not None:
            held.append({"study": study, "why": why})
            continue
        queued.append({"study": study, "steps": steps})
        about = {"title": row.get("title"), "purpose": (row.get("card") or {}).get("purpose")}
        notify(
            "INFO",
            f"Research study queued: {about['title']} ({study})",
            f"{hypotheses.opening(about)}{len(steps)} steps: {', '.join(steps)}.",
        )
    return {"queued": queued, "held": held}


def state_path() -> Path:
    return _home.state_dir() / "research_auto_queue.json"


def save(out: dict, *, at: str) -> None:
    """Record the last pass's held studies for the watchdog."""
    write_json_atomic(state_path(), {"at": at, "held": out["held"]})


def held() -> list[dict]:
    """The studies the last pass could not queue, `[{study, why}]`; empty when there was no pass or
    its record cannot be read."""
    try:
        rows = json.loads(state_path().read_text(encoding="utf-8")).get("held") or []
    except (OSError, ValueError, AttributeError):
        return []
    return [r for r in rows if isinstance(r, dict) and r.get("study") and r.get("why")]
