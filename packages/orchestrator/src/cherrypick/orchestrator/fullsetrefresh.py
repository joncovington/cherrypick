"""The full set kept current (#1769): each trading morning the set's chain is queued again through the
last finished session, so a store a new study reads is never more than a session behind.

**`run`** (the `fullset-refresh` job, `run.py fullset-refresh`) plans the set's request files again
through one `through` (`fetch_full_set.py plan --through`, by subprocess; each addition from its own
first session) and queues, whole, in study `STUDY` at `PRIORITY`: the set's `CHAIN` without its probe,
then each addition's `ADD_CHAIN`. Every fetch is resumable, so a row whose store already holds what it
asks for finishes at once, done. A fetch runs once a night (its `repeat` is dropped): the next night
retries what one could not get.

It queues nothing, and says why, when:
- new work may not use the vendor (`backtestgate.backtest_feature`, read when it runs). When the key
  is what is missing, the skip is written to `state/fullset-refresh.json` as `no_key`, the date, beside
  the last session queued, and the store-freshness finding names it; the next run that finds the key
  clears it. The job alone reads the keyring; the watchdog's tick reads only that file;
- no set has been planned on this machine (no `paths.json` in its folder): it extends a set, never
  starts one;
- a row of the set's own study, queued by hand or by the Builder's addition, is queued or running:
  planning again would rewrite the files it reads;
- a refresh row is running, or queued and not held;
- the refresh through that session is already queued (`state/fullset-refresh.json`).

A refresh row held behind one that failed, stopped or was cancelled can never run, so the night's
queued rows are cancelled and the refresh queued again.

Its rows are quiet (`researchqueue.QUIET_STUDIES`): one that finishes is logged, never announced. A
failed or held one is on the watchdog's `research.queue` list, and how far each store has got is the
store-freshness finding's. It places no order and writes no config: the set's request files, queue
rows and its own state file.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from cherrypick.core import calendar as cal
from cherrypick.core import clock, jsonio
from cherrypick.core import home as _home

from . import backtestgate, fullsetadd, researchqueue, studychain

STUDY = "fullset-refresh"
#: The state file's field for the date a night was skipped for want of the vendor key.
KEY_SKIP = "no_key"
#: The set's own rows' priority: ahead of every other row (the user's rule of 2026-11-17, kept for the
#: nightly rows on 2026-12-05).
PRIORITY = 10
#: Rows read back per study: a night is about 23 rows and 5 an addition, so this reaches every row a
#: live one can wait on, where the queue's default 200 soon would not.
HISTORY = 5000
#: The set's probe has passed by the time there is a set to extend. The long part's probe stays: a
#: night may be the long fetch's first run, and once its requests are complete (or settled) it passes.
SKIP_STEPS = frozenset({"probe"})


def state_path() -> Path:
    return _home.state_dir() / "fullset-refresh.json"


def _read_state(state: Path) -> dict[str, Any]:
    """The state file's fields; empty when there is none, or it is unreadable."""
    try:
        doc = json.loads(state.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _queued_through(state: Path) -> str | None:
    """The session the last refresh was queued through; None when none was, or the file is unreadable."""
    return _read_state(state).get("through")


def _once(chain: list[dict]) -> list[dict]:
    return [
        {**{k: v for k, v in s.items() if k != "repeat"}, "priority": PRIORITY}
        for s in chain
        if s["step"] not in SKIP_STEPS
    ]


def plan_rows(through: str, additions: dict[str, str], *, root: Path, results: Path) -> list[dict]:
    """The night's rows, in order: the set's chain (no probe), then each addition's, each fetch once,
    every row at `PRIORITY`. `additions` is each added symbol's first session."""
    script = root / fullsetadd.SCRIPT
    chain = _once(studychain.read_chain(script))
    for sym, start in sorted(additions.items()):
        subs = {"symbol": sym, "sym": sym.lower().replace(".", "-"), "from": start}
        chain += _once(studychain.read_chain(script, "ADD_CHAIN", subs))
    return studychain.plan_rows(chain, STUDY, fullsetadd.SCRIPT, results, last_session=through)


def held(rows: list[dict]) -> bool:
    """Whether a queued refresh row waits on one that failed, stopped or was cancelled (the newest row
    by that name, as the queue reads it), and so can never run."""
    newest: dict[str, dict] = {}
    for r in rows:
        key = f"{r['study']}/{r['step']}"
        if key not in newest or r["id"] > newest[key]["id"]:
            newest[key] = r
    return any(
        r["status"] == "queued"
        and r.get("after") in newest
        and newest[r["after"]]["status"] in researchqueue.DEAD
        for r in rows
    )


def _skip(why: str, **extra: Any) -> dict[str, Any]:
    return {"ok": True, "queued": [], "skipped": why, **extra}


def run(
    *,
    today: date | None = None,
    plan: Callable[[list[str]], dict | None] = fullsetadd.run_script,
    feature: Callable[[], dict] = backtestgate.backtest_feature,
    rows: Callable[..., list[dict]] = researchqueue.rows,
    queue_rows: Callable[..., dict] = studychain.queue_rows,
    cancel: Callable[[int], dict] = researchqueue.cancel,
    state: Path | None = None,
    results: Path | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Queue the night's refresh of the full set, or say why not."""
    state = state or state_path()
    gate = feature()
    reasons = gate.get("reasons") or []
    if not gate.get("available"):
        if backtestgate.NO_KEY in reasons:
            day = (today or clock.now_et().date()).isoformat()
            jsonio.write_json_atomic(state, {**_read_state(state), KEY_SKIP: day})
        return _skip("new work may not use the vendor: " + "; ".join(reasons))
    if KEY_SKIP in (doc := _read_state(state)):
        jsonio.write_json_atomic(state, {k: v for k, v in doc.items() if k != KEY_SKIP})
    results = results or studychain.results_for(fullsetadd.STUDY)
    if not (results / "paths.json").exists():
        return _skip("no full set has been planned on this machine to extend")
    busy = next(
        (r for r in rows(study=fullsetadd.STUDY, limit=HISTORY) if r["status"] in researchqueue.LIVE), None
    )
    if busy:
        return _skip(
            f"{fullsetadd.STUDY}/{busy['step']} is {busy['status']}; its files are not planned again"
        )
    mine = rows(study=STUDY, limit=HISTORY)
    live = [r for r in mine if r["status"] in researchqueue.LIVE]
    running = next((r for r in live if r["status"] == "running"), None)
    if running or (live and not held(mine)):
        r = running or live[0]
        return _skip(f"the last refresh is still {r['status']} ({STUDY}/{r['step']})")
    cancelled = [int(r["id"]) for r in live]
    refused = [c for c in (cancel(task) for task in cancelled) if not c.get("ok")]
    if refused:
        # One started between the read and the cancel: that night runs on, and the next refresh decides.
        return _skip(f"a held refresh row could not be cancelled: {refused[0].get('error')}")
    # The last finished session on the morning it runs: the trading day before.
    through = cal.previous_trading_day(today or clock.now_et().date()).isoformat()
    if not cancelled and _queued_through(state) == through:
        return _skip(f"the refresh through {through} is already queued")
    planned = plan(["plan", "--through", through])
    if not planned or planned.get("through") != through:
        return {"ok": False, "error": "the full set's request files could not be planned", "through": through}
    additions = dict(planned.get("additions") or {})
    planned_rows = plan_rows(through, additions, root=root or researchqueue.repo_root(), results=results)
    try:
        queued = queue_rows(planned_rows, STUDY)
    except (researchqueue.Refused, studychain.BadChain, ValueError) as exc:
        return {"ok": False, "error": str(exc), "through": through}
    jsonio.write_json_atomic(state, {"through": through})
    return {
        "ok": True,
        "through": through,
        "additions": sorted(additions),
        "queued": [a.get("id") for a in queued.get("added") or []],
        "cancelled": cancelled,
    }
