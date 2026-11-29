"""The advisor's variants of one saved automation (#1548): one batch asked for and replayed through the
research queue, its results, and the two writes a person makes from one.

**What "Suggest variants" queues.** Two `script` rows, the queue's own allow-listed kind:

1. `scripts/advisor_variants.py`, the advisor's one model call for variants: it gathers the inputs,
   builds the sealed brief, asks the model with no tools and writes the batch, under the stamp named
   here. The model's name is the advisor's `deep_model` from config and travels on argv.
2. `packages/backtest/scripts/variant_replay.py run`, `after` the first: it replays that batch over the
   automation's newest long enough Builder run, judges it by the settings grid's rules with every
   earlier variant on the run in the count, and writes `variants-<name>-<stamp>.json`. Its argv names
   the brief and the batch by path (`core.home.data_dir`, the advisor's own rule), so the replay reads
   nothing of the advisor's but those two files, which it checks are sealed and linked.

Which run and the split come from the backtest's plan (`backtest ideas plan`, by subprocess), as the
idea search and the grid take them, so all three spend one held-out part. A model call needs the
`claude` capability; without it nothing is queued. A second batch while one is live is refused. A
failed model call leaves its replay held, never run: the queue holds a row whose prerequisite failed.

**What it is not.** A variant is a hypothesis. Nothing here changes an automation, a config, a gate or
a register label, or turns anything on. Declare and the held-out test are the backtest package's
(`backtest variants declare|holdout`); neither writes a config or the register.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from cherrypick.core import home as core_home
from cherrypick.core.clock import ET

from . import config as cfgmod
from . import researchqueue
from .ideaqueue import LIVE, Backtest, _backtest, _err, _name

STUDY = "variants"
ASK = "scripts/advisor_variants.py"
REPLAY = "packages/backtest/scripts/variant_replay.py"
ASK_SUFFIX = "-ask"
#: A variant's id in a batch, as the advisor gives it.
VARIANT = re.compile(r"^v[1-9][0-9]*$")


def stamp_of(now: datetime) -> str:
    return f"{now.astimezone(ET):%y%m%d%H%M}"


def advisor_file(name: str, stamp: str, part: str) -> Path:
    """Where the advisor writes a batch's brief or the batch (`advisor.paths.variant_path`): its data
    folder by the same `core.home` rule, `ADVISOR_DATA_DIR` included."""
    suffix = {"brief": ".brief.json", "batch": ".json"}[part]
    return (
        core_home.data_dir("advisor", env="ADVISOR_DATA_DIR")
        / "variants"
        / f"variants-{name}-{stamp}{suffix}"
    )


def _mine(row: dict[str, Any], name: str) -> bool:
    step = str(row.get("step") or "")
    return re.fullmatch(re.escape(name) + r"-\d{10}(" + re.escape(ASK_SUFFIX) + ")?", step) is not None


def queue(
    cfg: dict[str, Any],
    req: dict[str, Any],
    *,
    backtest: Backtest = _backtest,
    add: Callable[..., dict] = researchqueue.add,
    rows: Callable[..., list[dict]] = researchqueue.rows,
    cancel: Callable[[int], dict] = researchqueue.cancel,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Queue one batch of variants of saved automation `req["name"]`: the model's call, then its replay.
    A replay the queue refuses cancels the call queued before it, so no paid call runs for nothing."""
    name = _name(req)
    if name is None:
        return _err("automation_variants needs the 'name' of a saved automation")
    if cfgmod.missing_capabilities(cfg, ("claude",)):
        return _err("asking for variants needs the claude capability (run.py capabilities)", "unavailable")
    plan = backtest(["ideas", "plan", "--name", name])
    if plan is None:
        return _err("the backtest package could not be asked (is it installed?)", "unavailable")
    if not plan.get("ok"):
        return _err(str(plan.get("error") or "no run to replay"), "invalid")
    live = [r for r in rows(study=STUDY) if _mine(r, name) and r.get("status") in LIVE]
    if live:
        return _err(f"variants of {name} are already {live[0]['status']} (task {live[0]['id']})", "conflict")
    stamp = stamp_of(now or datetime.now(ET))
    run, split = str(plan["run"]), str(plan["split"])
    model = cfgmod.advisor_settings(cfg)["deep_model"]
    ask_step, out = f"{name}-{stamp}{ASK_SUFFIX}", f"{STUDY}-{name}-{stamp}"
    ask_args = ["--name", name, "--run", run, "--stamp", stamp, "--model", str(model)]
    replay_args = [
        "run", "--name", name, "--run", run, "--split", split,
        "--brief", str(advisor_file(name, stamp, "brief")),
        "--batch", str(advisor_file(name, stamp, "batch")),
        "--out", out,
    ]  # fmt: skip
    try:
        ask = add(STUDY, "script", {"path": ASK, "args": ask_args}, step=ask_step)
    except researchqueue.Refused as exc:
        return _err(str(exc), "invalid")
    try:
        replay = add(
            STUDY, "script", {"path": REPLAY, "args": replay_args}, step=f"{name}-{stamp}",
            after=f"{STUDY}/{ask_step}",
        )  # fmt: skip
    except researchqueue.Refused as exc:
        cancel(int(ask["id"]))
        return _err(f"{exc} (the model call queued for it was cancelled)", "invalid")
    return {
        "ok": True,
        "name": name,
        "batch": out,
        "tasks": [ask.get("id"), replay.get("id")],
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
    tasks = [
        {
            "id": r.get("id"),
            "batch": f"{STUDY}-{str(r['step']).removesuffix(ASK_SUFFIX)}",
            "part": "ask" if str(r["step"]).endswith(ASK_SUFFIX) else "replay",
            "status": r.get("status"),
            "queued_at": r.get("created_at"),
            "finished_at": r.get("finished_at"),
            "note": r.get("note"),
        }
        for r in rows(study=STUDY)
        if _mine(r, name)
    ]
    read = backtest(["read", "variant-batches", "--name", name])
    return {
        "ok": True,
        "name": name,
        "tasks": tasks,
        "batches": (read or {}).get("batches") or [],
        "results_unavailable": read is None or not read.get("ok"),
    }


def _one(req: dict[str, Any]) -> tuple[str, str] | dict[str, Any]:
    name = _name(req)
    rid = req.get("id")
    if name is None:
        return _err("needs an automation's 'name'")
    if not isinstance(rid, str) or not re.fullmatch(re.escape(f"{STUDY}-{name}-") + r"\d{10}", rid):
        return _err("needs one of its variant batches as 'id'")
    return name, rid


def batch(cfg: dict[str, Any], req: dict[str, Any], *, backtest: Backtest = _backtest) -> dict[str, Any]:
    """One batch's rows, refusals and ideas (never its trades or its variants' automations)."""
    one = _one(req)
    if isinstance(one, dict):
        return one
    out = backtest(["read", "variant-batch", "--name", one[0], "--id", one[1]])
    if out is None:
        return _err("the backtest package could not be asked (is it installed?)", "unavailable")
    return out if out.get("ok") else _err(str(out.get("error") or "no such batch"), "not_found")


def _verb(verb: str, req: dict[str, Any], backtest: Backtest) -> dict[str, Any]:
    one = _one(req)
    if isinstance(one, dict):
        return one
    variant = req.get("variant")
    if not isinstance(variant, str) or not VARIANT.match(variant):
        return _err("needs one variant of that batch as 'variant'")
    out = backtest(["variants", verb, "--name", one[0], "--id", one[1], "--variant", variant])
    if out is None:
        return _err("the backtest package could not be asked (is it installed?)", "unavailable")
    return out if out.get("ok") else _err(str(out.get("error") or "refused"), "invalid")


def declare(cfg: dict[str, Any], req: dict[str, Any], *, backtest: Backtest = _backtest) -> dict[str, Any]:
    """Draft one surviving variant's register row into its result, the split already fixed."""
    return _verb("declare", req, backtest)


def holdout(cfg: dict[str, Any], req: dict[str, Any], *, backtest: Backtest = _backtest) -> dict[str, Any]:
    """A declared variant's one held-out test, logged on its result."""
    return _verb("holdout", req, backtest)
