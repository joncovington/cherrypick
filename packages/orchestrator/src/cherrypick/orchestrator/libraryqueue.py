"""The library screen of one scout batch (#1729): one research-queue row per candidate.

**What it queues.** For each candidate the advisor's scout admitted into batch `scout-<stamp>`, one
`script` row (the queue's own allow-listed kind), study `library`, step `<stamp>-<candidate id>`, running
`library_screen.py screen`. That row does the whole screen of the candidate when the queue reaches it:
its window, the earliest start a store kept current covers or else the automations module's
suggestion (a candidate our data does not cover is refused there and never counted), its plan (the
split fixed and every point counted in the library's ledger,
before anything is replayed), and the replay of the design part only. A row already live for a
candidate is skipped by the queue's own refusal, and a candidate already screened finishes at once
(`screen` answers with its result), so queuing a batch again only retries the candidates with no result.

**What it is not.** It reads the batch only to name its candidates. It never saves an automation,
writes a config or a gate, or turns anything on, and it asks no module on the request path. Its one
register write is Declare's row.

**Results and Declare** (`results`, `declare`, #1733) are the backtest package's own verbs (`backtest
library results|declare`), asked by subprocess: every result's rows as a person reads them, with the
register's item number of each declared point (`items`), and one passing point's register row drafted
into its result. A result's name and a point are checked by shape before either reaches a command line;
the backtest decides whether the point may be declared, and the row it drafts is then written into the
register (`declarerow`, #1772), the scout's mechanism unless the person typed one.

**Candidates our data does not cover** (`uncovered`, `requeue`). A screen refused because our data does
not cover a backtest of the candidate counts nothing, so it can simply run again once the data is there.
`uncovered` (configcli `library_uncovered`, `run.py library-uncovered`, the library tab's Not covered)
lists each candidate whose newest row failed with that refusal (`NOT_COVERED_WORDS`, held to the script
by test) and that no later run resolved or is retrying. It asks the screen script's `coverage` verb by
subprocess, once per batch and a few batches at a time, how each stands now: still not covered, with
each uncovered need and its fixes (a full-set addition with `fullset_plan`'s request estimate), or
covered now. It queues nothing, fetches nothing and writes no config. `requeue` (the
`library-requeue` job, `run.py library-requeue`) retries the failed row of each candidate `uncovered`
reads as covered now (`researchqueue.retry`: same name, arguments and priority), so a requeue already
queued or running is never queued twice, and a row that failed for any other reason is never requeued.

**Re-screens** (`rescreen`, configcli `library_rescreen`, `run.py library-rescreen`, run by hand). A
candidate first screened on the suggestion's twelve months, of whose result no point had enough trades
to be read, may be screened once more on its long window, as a second result named with `RESCREEN`
after it. `rescreen` takes each result that has no re-screen from `backtest library results`, asks the
screen script's `rescreens` verb (once per batch, writing nothing) which may be, and with `apply` queues
one `script` row each, step `<stamp>-<id>w`, running `screen --rescreen`; without it, it lists what it
would queue. The script decides who is eligible and refuses again when the row runs. A candidate whose
re-screen exists is never asked about, and a row already live is skipped by the queue's own refusal,
so a second run queues nothing new. The review and the requeue above never read a re-screen's step.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from cherrypick.core import advisorfiles

from . import declarerow, fullsetadd, researchqueue
from .ideaqueue import UNAVAILABLE, Backtest, _backtest, _err, answer
from .util import CREATE_NO_WINDOW, first_json

STUDY = "library"
DRIVER = "packages/backtest/scripts/library_screen.py"
#: The scout's batch kind (`advisor.scout.KIND_BATCH`), held to its source by `tests/test_libraryqueue.py`.
KIND_BATCH = "advisor-scout-batch"
STAMP = re.compile(r"\d{10}")
#: A library result's name and one of its points (`backtest.library.RESULT_NAME`; `base` or `axis=value`).
RESULT = re.compile(r"library-\d{10}-c[1-9][0-9]*(?:a[1-9][0-9]*)?w?")
#: A re-screen's mark after its result's name and its step (`backtest.library.RESCREEN`), held to it
#: by `tests/test_libraryqueue.py`, and a first result's name: its batch's stamp and its candidate.
RESCREEN = "w"
FIRST_RESULT = re.compile(r"library-(\d{10})-(c[1-9][0-9]*(?:a[1-9][0-9]*)?)")
#: The `rescreens` states (`library_screen.py`) a re-screen is queued for: allowed now, or planned by
#: a row that died before its result.
RESCREENED = ("eligible", "planned")
#: An adapted copy's id (`backtest.library.COPY_ID`): its parent's id and `a<n>`, `c4a1`.
COPY = re.compile(r"c[1-9][0-9]*a[1-9][0-9]*")
POINT = re.compile(r"base|[a-z_]+=[a-z0-9.]+")
#: The screen script's coverage refusal (`library_screen.NOT_COVERED_WORDS`), held to it by
#: `tests/test_libraryqueue.py`: a failed row whose note carries it was refused for coverage only.
NOT_COVERED_WORDS = "our data does not cover a backtest of it"
#: A scout candidate's own screen step, `<stamp>-c<n>`; a placebo's step and an adapted copy's
#: (`<stamp>-c<n>a<m>`) never match, so the review and the requeue read scout candidates only.
CANDIDATE_STEP = re.compile(r"(\d{10})-(c[1-9][0-9]*)")
#: The failure states a review lists: still needing someone, or set aside without a later run.
REVIEWED = ("open", "dismissed")
#: The `coverage` states (`library_screen.py`): only `covered` is queued again.
COVERED = "covered"
NOT_COVERED = "not_covered"
#: One `coverage` call drafts each named candidate's suggestion, which reads the store inventory.
COVERAGE_TIMEOUT_S = 600
#: How many batches, or then estimates, are asked at once: each is a process, and the list waits on all.
COVERAGE_AT_ONCE = 4


def queue(
    cfg: dict[str, Any], req: dict[str, Any], *, add: Callable[..., dict] = researchqueue.add
) -> dict[str, Any]:
    """Queue the screen of every candidate of scout batch `req["batch"]` (its stamp, YYMMDDHHMM), or,
    with `req["candidate"]`, of that one adapted copy of a candidate in it (`c4a1`, written by the
    screen script's `adapt`), which the screen checks against its parent."""
    stamp = req.get("batch")
    if not (isinstance(stamp, str) and STAMP.fullmatch(stamp)):
        return _err("library_queue needs the scout batch's stamp, YYMMDDHHMM, as 'batch'")
    only = req.get("candidate")
    if only is not None and not (isinstance(only, str) and COPY.fullmatch(only)):
        return _err("library_queue's 'candidate' is an adapted copy's id, c1a1, ..")
    path = advisorfiles.scout_path(stamp, "batch")
    try:
        batch = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        return _err(f"no scout batch {path.name}", "not_found")
    except ValueError:
        return _err(f"{path.name} is not readable JSON", "invalid")
    if not isinstance(batch, dict) or batch.get("kind") != KIND_BATCH:
        return _err(f"{path.name} is not a scout batch", "invalid")
    candidates = batch.get("candidates") or []
    if not isinstance(candidates, list) or not all(isinstance(c, dict) for c in candidates):
        return _err(f"{path.name} does not hold a list of candidates", "invalid")
    if only is not None:
        candidates = [{"id": only, "name": None}]
    queued, skipped = [], []
    for c in candidates:
        cid = str(c.get("id"))
        args = ["screen", "--batch", str(path), "--candidate", cid]
        try:
            row = add(STUDY, "script", {"path": DRIVER, "args": args}, step=f"{stamp}-{cid}")
        except researchqueue.Refused as exc:
            skipped.append({"candidate": cid, "name": c.get("name"), "reason": str(exc)})
            continue
        queued.append({"candidate": cid, "name": c.get("name"), "task": row.get("id")})
    return {"ok": True, "batch": stamp, "queued": queued, "skipped": skipped}


def results(cfg: dict[str, Any], req: dict[str, Any], *, backtest: Backtest = _backtest) -> dict[str, Any]:
    """Every library result as a person reads it, never a trade. Writes nothing here; the backtest keeps
    its own summary of each result beside it."""
    out = backtest(["library", "results"])
    if out is None:
        return _err(UNAVAILABLE, "unavailable")
    by_result = declarerow.numbered("library")
    for r in out.get("results") or [] if out.get("ok") else []:
        r["items"] = by_result.get(str(r.get("name")), {})
    return out


def declare(cfg: dict[str, Any], req: dict[str, Any], *, backtest: Backtest = _backtest) -> dict[str, Any]:
    """Declare one passing point: the backtest drafts its row into the library result (behind its own
    gate), then the row is written into the register (`declarerow`, #1772). No config write."""
    rid, point = req.get("id"), req.get("point")
    if not (isinstance(rid, str) and RESULT.fullmatch(rid)):
        return _err("library_declare needs a library result's name as 'id'")
    if not (isinstance(point, str) and POINT.fullmatch(point)):
        return _err("library_declare needs one point of that result as 'point'")
    argv = ["library", "declare", "--id", rid, "--point", point]
    return answer(declarerow.declare(lambda: backtest(argv), req, required=False))


def run_screen(args: list[str]) -> dict[str, Any] | None:
    """The screen script's JSON answer, or None when it could not be asked."""
    root = researchqueue.repo_root()
    try:
        r = subprocess.run(
            [sys.executable, str(root / DRIVER), *args],
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=COVERAGE_TIMEOUT_S,
            creationflags=CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return first_json(r.stdout) or None


def refused_for_coverage(table: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each candidate whose newest screen row failed with the coverage refusal and that no later run
    resolved or is retrying, oldest batch first: its batch, its id and the failed row."""
    newest: dict[str, dict[str, Any]] = {}
    for row in table:
        step = str(row.get("step") or "")
        if row.get("study") == STUDY and CANDIDATE_STEP.fullmatch(step):
            if step not in newest or row["id"] > newest[step]["id"]:
                newest[step] = row
    out = []
    for step, row in sorted(newest.items(), key=lambda kv: kv[1]["id"]):
        if row.get("status") != "failed" or NOT_COVERED_WORDS not in str(row.get("note") or ""):
            continue
        state = researchqueue.failure_state(row, table)
        if state is None or state["state"] not in REVIEWED:
            continue
        stamp, cid = CANDIDATE_STEP.fullmatch(step).groups()
        out.append({"batch": stamp, "candidate": cid, "task": row["id"], "failure": state["state"],
                    "note": row.get("note")})  # fmt: skip
    return out


def _all_rows() -> list[dict[str, Any]]:
    # Every library row, past `rows`' default 200: a refusal stays reviewable however many rows follow.
    return researchqueue.rows(study=STUDY, limit=-1)


def uncovered(
    cfg: dict[str, Any],
    req: dict[str, Any],
    *,
    table: Callable[[], list[dict[str, Any]]] = _all_rows,
    run: Callable[[list[str]], dict[str, Any] | None] = run_screen,
    plan: Callable[..., dict[str, Any]] | None = fullsetadd.plan,
) -> dict[str, Any]:
    """Each candidate refused for coverage, as it stands now (`coverage`), with its fixes; with `plan`,
    each fix that adds an underlying to the full set carries that plan's request estimate. Reads only:
    it queues nothing, fetches nothing and writes no config."""
    found = refused_for_coverage(table())
    by_batch: dict[str, list[dict[str, Any]]] = {}
    for c in found:
        by_batch.setdefault(c["batch"], []).append(c)

    def ask(stamp: str) -> dict[str, Any] | None:
        args = ["coverage", "--batch", str(advisorfiles.scout_path(stamp, "batch"))]
        for c in by_batch[stamp]:
            args += ["--candidate", c["candidate"]]
        return run(args)

    with ThreadPoolExecutor(max_workers=COVERAGE_AT_ONCE) as pool:
        answers = list(pool.map(ask, by_batch))
    errors = []
    for (stamp, cands), got in zip(by_batch.items(), answers, strict=True):
        if not got or not got.get("ok"):
            why = UNAVAILABLE if not got else str(got.get("error") or "refused")
            errors.append({"batch": stamp, "error": why})
            for c in cands:
                c["state"] = None
            continue
        for c in cands:
            c.update((got.get("candidates") or {}).get(c["candidate"]) or {"state": None})
    if plan is not None:
        _estimates(cfg, found, plan)
    return {"ok": True, "candidates": found, "errors": errors}


def _estimates(cfg: dict[str, Any], found: list[dict[str, Any]], plan: Callable[..., dict[str, Any]]) -> None:
    """Each `add_to_full_set` fix with the full set's own estimate, asked once per symbol; a fix whose
    estimate could not be had is listed without one."""
    by_symbol: dict[str, list[dict[str, Any]]] = {}
    for c in found:
        for need in c.get("needs") or []:
            for fix in need.get("fixes") or []:
                if fix.get("kind") == "add_to_full_set":
                    by_symbol.setdefault(str(fix.get("symbol") or ""), []).append(fix)
    with ThreadPoolExecutor(max_workers=COVERAGE_AT_ONCE) as pool:
        plans = list(pool.map(lambda sym: plan(cfg, {"symbol": sym}), by_symbol))
    for fixes, got in zip(by_symbol.values(), plans, strict=True):
        if got.get("ok"):
            for fix in fixes:
                fix["estimate"] = {k: got.get(k) for k in ("from", "requests", "cap_sessions", "within_cap")}


def requeue(
    cfg: dict[str, Any],
    req: dict[str, Any],
    *,
    review: Callable[..., dict[str, Any]] = uncovered,
    retry: Callable[[int], dict[str, Any]] = researchqueue.retry,
) -> dict[str, Any]:
    """Queue the screen again for each refused candidate our data covers now, by retrying its failed
    row; leave every other one. Queues nothing when the screen script could not be asked."""
    seen = review(cfg, req, plan=None)
    queued, left = [], []
    for c in seen.get("candidates") or []:
        name = f"{c['batch']}-{c['candidate']}"
        if c.get("state") != COVERED:
            left.append({"candidate": name, "state": c.get("state")})
            continue
        got = retry(c["task"])
        if got.get("ok"):
            queued.append({"candidate": name, "task": got.get("id"), "retry_of": c["task"]})
        else:
            left.append({"candidate": name, "state": c.get("state"), "error": got.get("error")})
    return {"ok": True, "queued": queued, "left": left, "errors": seen.get("errors") or []}


def rescreen(
    cfg: dict[str, Any],
    req: dict[str, Any],
    *,
    backtest: Backtest = _backtest,
    run: Callable[[list[str]], dict[str, Any] | None] = run_screen,
    add: Callable[..., dict] = researchqueue.add,
) -> dict[str, Any]:
    """Queue the second screen, on its long window, of each candidate whose first result nobody could
    read and that has no re-screen yet, as the screen script's `rescreens` says which may be. A dry run
    unless `req["apply"]` is true: it then lists what it would queue and adds no row."""
    out = backtest(["library", "results"])
    if out is None or not out.get("ok"):
        return _err(UNAVAILABLE, "unavailable")
    names = {str(r.get("name")) for r in out.get("results") or []}
    by_batch: dict[str, list[str]] = {}
    for name in sorted(names):
        m = FIRST_RESULT.fullmatch(name)
        if m and f"{name}{RESCREEN}" not in names:
            by_batch.setdefault(m.group(1), []).append(m.group(2))
    apply = req.get("apply") is True
    would, queued, left, errors = [], [], [], []
    for stamp, cids in by_batch.items():
        path = advisorfiles.scout_path(stamp, "batch")
        ask = ["rescreens", "--batch", str(path)]
        for cid in cids:
            ask += ["--candidate", cid]
        got = run(ask)
        if not got or not got.get("ok"):
            errors.append(
                {"batch": stamp, "error": UNAVAILABLE if not got else str(got.get("error") or "refused")}
            )
            continue
        for cid in cids:
            state = (got.get("candidates") or {}).get(cid) or {}
            name = f"{stamp}-{cid}"
            if state.get("state") not in RESCREENED:
                left.append({"candidate": name, "state": state.get("state"), "why": state.get("why")})
                continue
            entry = {"candidate": name, "step": f"{name}{RESCREEN}", "window": state.get("window")}
            if not apply:
                would.append(entry)
                continue
            args = ["screen", "--batch", str(path), "--candidate", cid, "--rescreen"]
            try:
                row = add(STUDY, "script", {"path": DRIVER, "args": args}, step=entry["step"])
            except researchqueue.Refused as exc:
                left.append({"candidate": name, "state": "not_queued", "why": str(exc)})
                continue
            queued.append({**entry, "task": row.get("id")})
    return {
        "ok": True,
        "apply": apply,
        "would_queue": would,
        "queued": queued,
        "left": left,
        "errors": errors,
    }
