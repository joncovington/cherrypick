"""The Builder's idea search of one saved automation (#1294): one search queued on the research queue,
its results, and the two writes a person makes from one.

**What "Find ideas" queues.** One `script` row (the queue's own allow-listed kind) running the idea
search driver, `packages/backtest/scripts/idea_search.py run`, over the automation's newest Builder run
long enough to search. Which run, and the split, come from the backtest package's own plan (`backtest
ideas plan`, by subprocess), so the split is fixed in the queued command before the search reads
anything. A second search while one is live is refused, as is an automation with no long enough run.

**What it is not.** The search hands back hypotheses. It never changes an automation, a config, a gate
or a register label, and it never turns anything on. Its result goes beside the run it read, licensed
when that run was; the driver checks the licence again before it reads a licensed run.

**Declare and the held-out test** are the backtest package's (`backtest ideas declare|holdout`): a
surviving, testable idea's register row is drafted into its result, and a declared idea's one held-out
test is read and logged there. Neither writes a config. The drafted row is then written into the
register on this machine with the mechanism the person typed (`declarerow`, #1772), and a result read
carries the item number of each item declared from it (`items`).
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from cherrypick.core.clock import ET

from . import declarerow, researchqueue
from .util import CREATE_NO_WINDOW, first_json

STUDY = "ideas"
DRIVER = "packages/backtest/scripts/idea_search.py"
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,47}$")
#: An idea's id in a result: one or two conditions, `dim:kind:index`, joined by `&`.
IDEA = re.compile(r"^[a-z_A-Z:-]+:(bin|below|above):\d(&[a-z_A-Z:-]+:(bin|below|above):\d)?$")
LIVE = ("queued", "running")
TIMEOUT_S = 60


#: What a request answers when the backtest package could not be asked.
UNAVAILABLE = "the backtest package could not be asked (is it installed?)"


def _err(message: str, code: str = "bad_request", **extra: Any) -> dict[str, Any]:
    return {"ok": False, "error": message, "code": code, **extra}


def _backtest(argv: list[str]) -> dict[str, Any] | None:
    try:
        r = subprocess.run(
            [sys.executable, "-m", "cherrypick.backtest", *argv],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=TIMEOUT_S,
            creationflags=CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return first_json(r.stdout) or None


Backtest = Callable[[list[str]], "dict[str, Any] | None"]


def stamp_of(now: datetime) -> str:
    """A result's stamp, YYMMDDHHMM Eastern: the idea search's, the grid's and the variants'."""
    return f"{now.astimezone(ET):%y%m%d%H%M}"


def result_name(name: str, now: datetime) -> str:
    return f"{STUDY}-{name}-{stamp_of(now)}"


def _step(row: dict[str, Any], name: str) -> bool:
    return re.fullmatch(re.escape(name) + r"-\d{10}", str(row.get("step") or "")) is not None


def _name(req: dict[str, Any]) -> str | None:
    name = req.get("name")
    return name if isinstance(name, str) and NAME.match(name) and "--" not in name else None


def queue(
    cfg: dict[str, Any],
    req: dict[str, Any],
    *,
    backtest: Backtest = _backtest,
    add: Callable[..., dict] = researchqueue.add,
    rows: Callable[..., list[dict]] = researchqueue.rows,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Queue one idea search of saved automation `req["name"]` over its newest long enough run."""
    name = _name(req)
    if name is None:
        return _err("automation_ideas needs the 'name' of a saved automation")
    plan = backtest(["ideas", "plan", "--name", name])
    if plan is None:
        return _err(UNAVAILABLE, "unavailable")
    if not plan.get("ok"):
        return _err(str(plan.get("error") or "no run to search"), "invalid")
    live = [r for r in rows(study=STUDY) if _step(r, name) and r.get("status") in LIVE]
    if live:
        return _err(
            f"an idea search of {name} is already {live[0]['status']} (task {live[0]['id']})", "conflict"
        )
    out = result_name(name, now or datetime.now(ET))
    args = ["run", "--name", name, "--run", str(plan["run"]), "--split", str(plan["split"]), "--out", out]
    try:
        row = add(STUDY, "script", {"path": DRIVER, "args": args}, step=out.removeprefix(f"{STUDY}-"))
    except researchqueue.Refused as exc:
        return _err(str(exc), "invalid")
    return {
        "ok": True,
        "name": name,
        "search": out,
        "task": row.get("id"),
        "run": plan["run"],
        "split": plan["split"],
        "licensed": bool(plan.get("licensed")),
    }


def searches(
    cfg: dict[str, Any],
    req: dict[str, Any],
    *,
    backtest: Backtest = _backtest,
    rows: Callable[..., list[dict]] = researchqueue.rows,
) -> dict[str, Any]:
    """Automation `req["name"]`'s idea searches: its queue rows, newest first, and its results in brief."""
    name = _name(req)
    if name is None:
        return _err("automation_idea_searches needs an automation's 'name'")
    tasks = [
        {
            "id": r.get("id"),
            "search": f"{STUDY}-{r['step']}",
            "status": r.get("status"),
            "queued_at": r.get("created_at"),
            "finished_at": r.get("finished_at"),
            "note": r.get("note"),
        }
        for r in rows(study=STUDY)
        if _step(r, name)
    ]
    read = backtest(["read", "idea-searches", "--name", name])
    return {
        "ok": True,
        "name": name,
        "tasks": tasks,
        "searches": (read or {}).get("searches") or [],
        "results_unavailable": read is None or not read.get("ok"),
    }


@dataclass(frozen=True)
class Results:
    """One Builder tool's results, as its reads and two writes name them: the queue study (and the
    results' prefix), what the results are called (`searches`, one `search`), the backtest's read of
    one, its verb group, and the key, pattern and flag of one item in a result."""

    study: str
    plural: str
    one: str
    read: str
    group: str
    key: str
    item: re.Pattern


def one_result(tool: Results, req: dict[str, Any]) -> tuple[str, str] | dict[str, Any]:
    """(automation, result id) from a request, or the refusal."""
    name = _name(req)
    rid = req.get("id")
    if name is None:
        return _err("needs an automation's 'name'")
    if not isinstance(rid, str) or not re.fullmatch(re.escape(f"{tool.study}-{name}-") + r"\d{10}", rid):
        return _err(f"needs one of its {tool.plural} as 'id'")
    return name, rid


def read_result(tool: Results, req: dict[str, Any], backtest: Backtest) -> dict[str, Any]:
    """One result read through the backtest package."""
    one = one_result(tool, req)
    if isinstance(one, dict):
        return one
    out = backtest(["read", tool.read, "--name", one[0], "--id", one[1]])
    if out is None:
        return _err(UNAVAILABLE, "unavailable")
    if not out.get("ok"):
        return _err(str(out.get("error") or f"no such {tool.one}"), "not_found")
    return {**out, "items": declarerow.numbered(declarerow.key_of(tool.group)).get(one[1], {})}


def answer(out: dict[str, Any] | None) -> dict[str, Any]:
    """A write's reply as the console takes it: the backtest's answer, unavailable when it could not
    be asked, a refusal under its own code (`invalid` when it gives none)."""
    if out is None:
        return _err(UNAVAILABLE, "unavailable")
    return (
        out if out.get("ok") else _err(str(out.get("error") or "refused"), str(out.get("code") or "invalid"))
    )


def item_argv(tool: Results, verb: str, req: dict[str, Any]) -> list[str] | dict[str, Any]:
    """The backtest command for `verb` on one item of a result, or the refusal of a request that does
    not name one by shape."""
    one = one_result(tool, req)
    if isinstance(one, dict):
        return one
    item = req.get(tool.key)
    if not isinstance(item, str) or not tool.item.match(item):
        return _err(f"needs one {tool.key} of that {tool.one} as '{tool.key}'")
    return [tool.group, verb, "--name", one[0], "--id", one[1], f"--{tool.key}", item]


def item_verb(tool: Results, verb: str, req: dict[str, Any], backtest: Backtest) -> dict[str, Any]:
    """The held-out test of one item of a result, by the backtest package's own verb."""
    argv = item_argv(tool, verb, req)
    return argv if isinstance(argv, dict) else answer(backtest(argv))


def declare_item(tool: Results, req: dict[str, Any], backtest: Backtest) -> dict[str, Any]:
    """Declare one item of a result: the backtest drafts its row, then the register is written
    (`declarerow.declare`), with the mechanism the person typed."""
    argv = item_argv(tool, "declare", req)
    if isinstance(argv, dict):
        return argv
    return answer(declarerow.declare(lambda: backtest(argv), req, required=True))


RESULTS = Results(STUDY, "idea searches", "search", "idea-search", "ideas", "idea", IDEA)


def search(cfg: dict[str, Any], req: dict[str, Any], *, backtest: Backtest = _backtest) -> dict[str, Any]:
    """One idea search's whole result."""
    return read_result(RESULTS, req, backtest)


def declare(cfg: dict[str, Any], req: dict[str, Any], *, backtest: Backtest = _backtest) -> dict[str, Any]:
    """Declare one surviving idea: its row drafted into its result, the split already fixed, then
    written into the register with the mechanism the person typed."""
    return declare_item(RESULTS, req, backtest)


def holdout(cfg: dict[str, Any], req: dict[str, Any], *, backtest: Backtest = _backtest) -> dict[str, Any]:
    """A declared idea's one held-out test, logged on its result."""
    return item_verb(RESULTS, "holdout", req, backtest)
