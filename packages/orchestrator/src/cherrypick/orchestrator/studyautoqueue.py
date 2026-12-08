"""A declared study queues itself (#1766).

A study used to wait after its declaration merged until someone ran `queue-chain`. The
`research-auto-queue` job (`run.py queue-auto`) now queues the chain of each register row that:

- is `declared`, from item `AUTO_FROM` on (a row declared before it is listed on the board and left
  for a person: nobody agreed to start it by itself);
- has its whole card (`hypotheses.card_problems`);
- has a first script, committed on `main` in this checkout and unchanged there (`on_main`), that
  declares a `CHAIN`;
- has never had a queue row (a chain someone cancelled stays cancelled).

The chain is queued whole through `studychain.queue_chain`, so every row is checked by the queue's
allow-list as one added by hand is. A row that qualifies but cannot be queued is `held` with the
reason; the job records the list (`save`) and the watchdog's standing list says it (`held`). A
checkout that is not on `main` pauses the whole pass and is said once (`paused`), not per study. A
record older than `STALE` (the job stopped, or was switched off) asks for no one. A study
judged only on paper (`forward`, no scripts) has nothing to run and is not considered.

A forward-only study reads rows that arrive after its declaration, so one read is not its last. Its
script may declare `REREAD_DAYS` (`studychain.read_reread`), and the same pass queues its chain again
(`again`) when the row is still `declared`, has been read before, has no live row, its newest row
finished at least that many days ago, and its newest result says only `no verdict` (a pass or a fail
is a person's to record: a later read could move it). The script's own number is the agreement to read
it again, so this holds below `AUTO_FROM` too; the first read stays a person's there. A newest row that
failed or was cancelled is a person's, and stops it. From `AUTO_FROM` on, where the queue records results
itself, it leaves such a study's `no verdict` unrecorded (`researchqueue.record_verdict`), so the study
stays `declared` and is read again.

It places no order, writes no config, and runs nothing itself: it only adds research-queue rows.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

from cherrypick.core import home as _home
from cherrypick.core.jsonio import write_json_atomic

from . import hypotheses, studychain
from . import researchqueue as rq
from .util import CREATE_NO_WINDOW

#: The first item that may queue itself. Its own number, never derived: lowering it would start
#: studies nobody agreed to run by themselves.
AUTO_FROM = 117
#: A record of a pass older than this says nothing: the job stopped, or was switched off.
STALE = timedelta(hours=6)


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        timeout=30,
        creationflags=CREATE_NO_WINDOW,
    )


def records_itself(study: str) -> bool:
    """Whether `study` is one the queue queues and records by itself: an `itemNN` from `AUTO_FROM` on."""
    m = re.fullmatch(r"item([0-9]+)", study)
    return m is not None and int(m.group(1)) >= AUTO_FROM


def on_branch(root: Path) -> str | None:
    """Why the checkout at `root` is not on `main`, or None when it is."""
    try:
        branch = _git(root, "symbolic-ref", "--short", "HEAD")
    except (OSError, subprocess.SubprocessError):
        return "git could not read the checkout"
    if branch.returncode != 0:  # a detached HEAD has no branch to name
        return "the checkout is not on a branch"
    name = branch.stdout.strip()
    return None if name == "main" else f"the checkout is on branch {name}, not main"


def on_main(root: Path, rel: str) -> str | None:
    """Why `rel` is not committed as it stands in the checkout at `root`, or None: it is in the last
    commit and has no change against it. (`on_branch` says whether that commit is main's.)"""
    try:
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


def _parse_at(at) -> datetime | None:
    try:
        when = datetime.fromisoformat(at)
    except (TypeError, ValueError):
        return None
    return when if when.tzinfo else when.replace(tzinfo=rq.ET)


def _again(row: dict, root: Path, path, studies_queued: set[str], now: datetime) -> str | None:
    """Whether a declared row that was read before is due to be read again: None when it is not, ""
    when it is, or why it cannot be (a REREAD_DAYS the script gets wrong)."""
    first = next(iter(row.get("scripts") or []), None)
    if (
        row.get("status") != "declared"
        or row.get("study") not in studies_queued
        or not isinstance(first, str)
    ):
        return None
    if not (root / first).is_file():
        return None
    try:
        days = studychain.read_reread(root / first)
    except (studychain.BadChain, OSError, SyntaxError) as exc:
        return str(exc)
    if days is None:
        return None
    tasks = rq.rows(path, study=row["study"])
    if not tasks or any(t.get("status") in rq.LIVE for t in tasks) or tasks[0].get("status") != "done":
        return None  # newest first: a failure or a cancel is a person's
    # Its rule judges every row it has, so a read after a pass or a fail could move the verdict: only a
    # study whose newest result says `no verdict` and nothing else is read again.
    study = next(
        (t for t in tasks if t.get("status") == "done" and str(t.get("step")).startswith("study")), None
    )
    words = hypotheses.verdicts(rq.output_doc(study)) if study else None
    if not words or any(w["verdict"] != "no verdict" for w in words):
        return None
    last = max((w for t in tasks if (w := _parse_at(t.get("finished_at")))), default=None)
    return "" if last is not None and now - last >= timedelta(days=days) else None


def _why_not(row: dict, root: Path, check: Callable[[Path, str], str | None]) -> str | None:
    """Why a due row cannot be queued before its chain is tried, or None."""
    if hypotheses.card_problems(row.get("card")):
        return "its card is not whole: `run.py hypotheses` names what is missing"
    rel = row["scripts"][0]
    if not isinstance(rel, str) or not (root / rel).is_file():
        return f"{rel} is not in this checkout"
    return check(root, rel)


def _queue(row: dict, root: Path, path, tracked, results) -> tuple[list[str], str | None]:
    """Queue a row's chain: its step names, or why it was not queued. Never raises: one study that
    breaks costs only itself."""
    try:
        out = studychain.queue_chain(
            row["scripts"][0], study=row["study"], path=path, root=root, tracked=tracked, results=results
        )
    except studychain.BadChain as exc:
        return [], str(exc)
    except (rq.Refused, OSError, SyntaxError) as exc:
        return [], f"its chain was refused: {exc}"
    except Exception as exc:  # noqa: BLE001 - a fault in one study's chain is that study's
        return [], f"its chain could not be queued: {type(exc).__name__}: {exc}"
    return [a["name"].split("/", 1)[1] for a in out["added"]], None


def run(
    reg: dict,
    *,
    path: Path | None = None,
    root: Path | None = None,
    check: Callable[[Path, str], str | None] | None = None,
    branch: Callable[[Path], str | None] | None = None,
    tracked=None,
    results: Callable[[str], Path] = studychain.results_for,
    notify: Callable[[str, str, str], object] = lambda *a: None,
    now: datetime | None = None,
) -> dict:
    """Queue every due study's chain, and again each read-again study's:
    `{queued: [{study, steps[, again]}], held: [{study, why[, again]}]}`, and `paused` with why when
    the checkout is not on main and some study is due."""
    root = root or rq.repo_root()
    check, branch = check or on_main, branch or on_branch
    now = now or datetime.now(rq.ET)
    seen = rq.studies(path)
    rows = reg.get("hypotheses", [])
    due = [(r, False, None) for r in rows if _due(r, seen)]
    for r in rows:
        why = _again(r, root, path, seen, now)
        if why is not None:
            due.append((r, True, why or None))
    queued, held = [], []
    if not due:
        return {"queued": queued, "held": held}
    paused = branch(root)
    if paused:
        return {"queued": queued, "held": held, "paused": paused}
    for row, again, why in due:
        study = row["study"]
        mark = {"again": True} if again else {}
        why = why or (check(root, row["scripts"][0]) if again else _why_not(row, root, check))
        steps, why = ([], why) if why else _queue(row, root, path, tracked, results(study))
        if why is not None:
            held.append({"study": study, "why": why, **mark})
            continue
        queued.append({"study": study, "steps": steps, **mark})
        about = {"title": row.get("title"), "purpose": (row.get("card") or {}).get("purpose")}
        try:
            notify(
                "INFO",
                f"Research study {'read again' if again else 'queued'}: {about['title']} ({study})",
                f"{hypotheses.opening(about)}{len(steps)} steps: {', '.join(steps)}.",
            )
        except Exception:  # noqa: BLE001 - its rows are in; a notice that failed changes nothing
            pass
    return {"queued": queued, "held": held}


def state_path() -> Path:
    return _home.state_dir() / "research_auto_queue.json"


def save(out: dict, *, at: str) -> None:
    """Record the last pass's held studies, and its pause, for the watchdog."""
    write_json_atomic(
        state_path(),
        {"at": at, "held": out["held"], **({"paused": out["paused"]} if out.get("paused") else {})},
    )


def _record() -> dict:
    """The last pass's record, or {} when there is none, it cannot be read, or it is older than `STALE`."""
    try:
        rec = json.loads(state_path().read_text(encoding="utf-8"))
        at = datetime.fromisoformat(rec["at"])
        if at.tzinfo is None:
            at = at.replace(tzinfo=rq.ET)
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return {}
    return rec if datetime.now(rq.ET) - at <= STALE else {}


def held() -> list[dict]:
    """The studies the last pass could not queue and that have no queue row since, `[{study, why}]`."""
    rows = [r for r in _record().get("held") or [] if isinstance(r, dict) and r.get("study") and r.get("why")]
    if not rows:
        return []
    try:
        since = rq.studies()
    except Exception:  # noqa: BLE001 - a queue that cannot be read leaves the record as it was
        since = set()
    # A read-again study has rows by definition: what it was held for stands until the next pass.
    return [r for r in rows if r.get("again") or r["study"] not in since]


def paused() -> str | None:
    """Why the last pass queued nothing at all (the checkout is not on main), or None."""
    why = _record().get("paused")
    return why if isinstance(why, str) and why else None
