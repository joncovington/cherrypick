"""The advisor's variants of one saved automation (#1548): one batch asked for and replayed through the
research queue, its results, and the two writes a person makes from one.

**What "Suggest variants" queues.** Two `script` rows, the queue's own allow-listed kind:

1. `scripts/advisor_variants.py`, the advisor's one model call for variants: it gathers the inputs,
   builds the sealed brief, asks the model with no tools and writes the batch, under the stamp named
   here. The model's name is the advisor's `deep_model` from config and travels on argv.
2. `packages/backtest/scripts/variant_replay.py run`, `after` the first: it replays that batch over the
   automation's newest long enough Builder run, judges it by the settings grid's rules with every
   earlier variant on the run in the count, and writes `variants-<name>-<stamp>.json`. Its argv names
   the brief and the batch by path (`core.advisorfiles`, the advisor's own names), so the replay reads
   nothing of the advisor's but those two files, which it checks are sealed and linked.

Which run and the split come from the backtest's plan (`backtest ideas plan`, by subprocess), as the
idea search and the grid take them, so all three spend one held-out part. A model call needs the
`claude` capability; without it nothing is queued. A second batch while one is live is refused. A
failed model call leaves its replay held, never run: the queue holds a row whose prerequisite failed.

**What it is not.** A variant is a hypothesis. Nothing here changes an automation, a config, a gate or
a register label, or turns anything on. Declare and the held-out test are the backtest package's
(`backtest variants declare|holdout`); neither writes a config, and Declare's drafted row is written
into the register with the mechanism the person typed (`declarerow`, #1772).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from typing import Any

from cherrypick.core import advisorfiles
from cherrypick.core.clock import ET

from . import config as cfgmod
from . import researchqueue, studychain
from .ideaqueue import (
    LIVE,
    Backtest,
    Results,
    _backtest,
    _err,
    _name,
    declare_item,
    item_verb,
    read_result,
    stamp_of,
)

STUDY = "variants"
ASK = "scripts/advisor_variants.py"
REPLAY = "packages/backtest/scripts/variant_replay.py"
ASK_SUFFIX = "-ask"
#: A call in these states never ran to the end, so the replay held behind it never will.
DEAD = researchqueue.DEAD
#: A variant's id in a batch, as the advisor gives it.
VARIANT = re.compile(r"^v[1-9][0-9]*$")


def _ask(name: str, stamp: str) -> str:
    return f"{name}-{stamp}{ASK_SUFFIX}"


def _mine(row: dict[str, Any], name: str) -> bool:
    step = str(row.get("step") or "")
    return re.fullmatch(re.escape(name) + r"-\d{10}(" + re.escape(ASK_SUFFIX) + ")?", step) is not None


def queue(
    cfg: dict[str, Any],
    req: dict[str, Any],
    *,
    backtest: Backtest = _backtest,
    rows: Callable[..., list[dict]] = researchqueue.rows,
    queue_rows: Callable[..., dict] = studychain.queue_rows,
    cancel: Callable[[int], dict] = researchqueue.cancel,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Queue one batch of variants of saved automation `req["name"]`: the model's call, then its replay,
    both or neither (`studychain.queue_rows`, which cancels what it added when a later row is refused).

    A replay still held behind a call that failed or was cancelled can never run, so it is cancelled
    here rather than counted as live: one failed call must not block every later batch."""
    name = _name(req)
    if name is None:
        return _err("automation_variants needs the 'name' of a saved automation")
    if cfgmod.missing_capabilities(cfg, ("claude",)):
        return _err("asking for variants needs the claude capability (run.py capabilities)", "unavailable")
    mine = [r for r in rows(study=STUDY) if _mine(r, name)]
    dead = {r["step"] for r in mine if str(r["step"]).endswith(ASK_SUFFIX) and r.get("status") in DEAD}
    live = []
    for r in mine:
        if r.get("status") not in LIVE:
            continue
        if r.get("status") == "queued" and f"{r['step']}{ASK_SUFFIX}" in dead:
            cancel(int(r["id"]))
            continue
        live.append(r)
    if live:
        return _err(f"variants of {name} are already {live[0]['status']} (task {live[0]['id']})", "conflict")
    plan = backtest(["ideas", "plan", "--name", name])
    if plan is None:
        return _err("the backtest package could not be asked (is it installed?)", "unavailable")
    if not plan.get("ok"):
        return _err(str(plan.get("error") or "no run to replay"), "invalid")
    model = cfgmod.advisor_settings(cfg)["deep_model"]
    if not (isinstance(model, str) and model.strip()):
        return _err("advisor.deep_model must name the model to ask", "invalid")
    stamp = stamp_of(now or datetime.now(ET))
    if any(advisorfiles.variant_path(name, stamp, part).exists() for part in advisorfiles.SUFFIXES):
        return _err(f"a batch of {name} was started this minute already; ask again in a minute", "conflict")
    run, split = str(plan["run"]), str(plan["split"])
    batch_name = f"{STUDY}-{name}-{stamp}"
    ask = {"path": ASK, "args": ["--name", name, "--run", run, "--stamp", stamp, "--model", model]}
    replay = {
        "path": REPLAY,
        "args": [
            "run", "--name", name, "--run", run, "--split", split,
            "--brief", str(advisorfiles.variant_path(name, stamp, "brief")),
            "--batch", str(advisorfiles.variant_path(name, stamp, "batch")),
            "--out", batch_name,
        ],
    }  # fmt: skip
    chain = [
        {"study": STUDY, "step": _ask(name, stamp), "kind": "script", "args": ask, "output": None,
         "after": None, "priority": 0},
        {"study": STUDY, "step": f"{name}-{stamp}", "kind": "script", "args": replay, "output": None,
         "after": f"{STUDY}/{_ask(name, stamp)}", "priority": 0},
    ]  # fmt: skip
    try:
        queued = queue_rows(chain, STUDY)
    except (researchqueue.Refused, ValueError) as exc:
        return _err(str(exc), "invalid")
    return {
        "ok": True,
        "name": name,
        "batch": batch_name,
        "tasks": [t.get("id") for t in queued.get("added") or []],
        "run": run,
        "split": split,
        "licensed": bool(plan.get("licensed")),
    }


def batches(
    cfg: dict[str, Any],
    req: dict[str, Any],
    *,
    backtest: Backtest = _backtest,
    rows: Callable[..., list[dict]] = researchqueue.rows,
) -> dict[str, Any]:
    """Automation `req["name"]`'s variant batches: its queue rows, newest first, and its results in brief."""
    name = _name(req)
    if name is None:
        return _err("automation_variant_batches needs an automation's 'name'")
    tasks = []
    for r in rows(study=STUDY):
        if not _mine(r, name):
            continue
        step = str(r["step"])
        tasks.append(
            {
                "id": r.get("id"),
                "batch": f"{STUDY}-{step.removesuffix(ASK_SUFFIX)}",
                "part": "ask" if step.endswith(ASK_SUFFIX) else "replay",
                "status": r.get("status"),
                "queued_at": r.get("created_at"),
                "finished_at": r.get("finished_at"),
                "note": r.get("note"),
            }
        )
    read = backtest(["read", "variant-batches", "--name", name])
    return {
        "ok": True,
        "name": name,
        "tasks": tasks,
        "batches": (read or {}).get("batches") or [],
        "results_unavailable": read is None or not read.get("ok"),
    }


RESULTS = Results(STUDY, "variant batches", "batch", "variant-batch", "variants", "variant", VARIANT)


def batch(cfg: dict[str, Any], req: dict[str, Any], *, backtest: Backtest = _backtest) -> dict[str, Any]:
    """One batch's rows, refusals and ideas (never its trades or its variants' automations)."""
    return read_result(RESULTS, req, backtest)


def declare(cfg: dict[str, Any], req: dict[str, Any], *, backtest: Backtest = _backtest) -> dict[str, Any]:
    """Declare one surviving variant: its row drafted into its result, the split already fixed, then
    written into the register with the mechanism the person typed."""
    return declare_item(RESULTS, req, backtest)


def holdout(cfg: dict[str, Any], req: dict[str, Any], *, backtest: Backtest = _backtest) -> dict[str, Any]:
    """A declared variant's one held-out test, logged on its result."""
    return item_verb(RESULTS, "holdout", req, backtest)
