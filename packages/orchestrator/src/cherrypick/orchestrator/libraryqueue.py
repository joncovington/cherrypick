"""The library screen of one scout batch (#1729): every candidate planned and queued on the research queue.

**What it queues.** For each candidate the advisor's scout admitted into batch `scout-<stamp>`:

1. **Its window**, from the automations module's own Builder check (`cli draft`, as `scout-<name>`,
   which writes nothing): the backtest suggestion's window, and the store that covers its chain. A
   candidate our data does not cover is skipped, with what is missing, and is never a trial.
2. **Its plan**, from the backtest package's driver (`library_screen.py plan`, by subprocess): the
   module's check again, the grid, the split fixed, and every point counted in the library's ledger.
   A candidate planned already is skipped: a plan is write-once, so a batch queued twice adds nothing.
3. **One `script` row** (the queue's own allow-listed kind) running `library_screen.py run --plan`,
   which replays the design part only.

**What it is not.** It never saves an automation, writes a config, a gate or the register, or turns
anything on. The results and Declare are the backtest package's (`backtest library results|declare`).
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from typing import Any

from cherrypick.core import advisorfiles

from . import config as cfgmod
from . import researchqueue
from .automationrun import _chain_source
from .ideaqueue import _err
from .util import CREATE_NO_WINDOW, first_json

STUDY = "library"
DRIVER = "packages/backtest/scripts/library_screen.py"
KIND_BATCH = "advisor-scout-batch"
STAMP = re.compile(r"^\d{10}$")
#: The prefix a candidate is checked under, as the scout checked it (`scripts/advisor_scout.py`).
CHECK_PREFIX = "scout-"
TIMEOUT_S = 300


def _run(argv: list[str], payload: str | None = None, cwd: str | None = None) -> dict[str, Any] | None:
    """One command's JSON answer, `payload` on its stdin: the object, or None when it could not be run."""
    try:
        r = subprocess.run(
            argv, input=payload, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
            timeout=TIMEOUT_S, creationflags=CREATE_NO_WINDOW,
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return None
    return first_json(r.stdout) or None


def module_draft(cfg: dict[str, Any], name: str, automation: dict[str, Any]) -> dict[str, Any] | None:
    """The automations module's Builder check of one automation under `name`: writes nothing."""
    mcfg = (cfg.get("modules") or {}).get("automations") or {}
    return _run(
        [cfgmod.python_exe(), "-m", "cherrypick.automations.cli", "draft"],
        json.dumps({"name": name, "automation": automation}),
        cwd=str(cfgmod.module_root(mcfg, "automations")),
    )


def library_plan(args: list[str]) -> dict[str, Any] | None:
    """The backtest driver's `plan`: the candidate checked, its split fixed and its points counted."""
    root = researchqueue.repo_root()
    return _run([cfgmod.python_exe(), str(root / DRIVER), "plan", *args], cwd=str(root))


Draft = Callable[[dict[str, Any], str, dict[str, Any]], "dict[str, Any] | None"]
Plan = Callable[[list[str]], "dict[str, Any] | None"]


def _window(check: dict[str, Any] | None) -> tuple[list[str] | None, str | None, str | None]:
    """(the window, its chain's store, None), or (None, None, why the candidate is skipped)."""
    if check is None:
        return None, None, "the automations module could not be asked"
    if check.get("problems"):
        return None, None, f"the module's check refuses it: {check['problems'][0]}"
    sug = (check.get("view") or {}).get("suggestion")
    if not sug:
        return None, None, "the module suggests no backtest of it"
    if not sug.get("possible"):
        short = [str(n.get("field")) for n in sug.get("needs") or [] if not n.get("covered")]
        return None, None, f"our data does not cover a backtest of it ({', '.join(short) or 'a need'})"
    return list(sug["window"]), _chain_source(sug.get("needs") or []), None


def queue(
    cfg: dict[str, Any],
    req: dict[str, Any],
    *,
    draft: Draft = module_draft,
    plan: Plan = library_plan,
    add: Callable[..., dict] = researchqueue.add,
) -> dict[str, Any]:
    """Plan and queue every candidate of scout batch `req["batch"]` (its stamp, YYMMDDHHMM)."""
    stamp = req.get("batch")
    if not (isinstance(stamp, str) and STAMP.match(stamp)):
        return _err("library_queue needs the scout batch's stamp, YYMMDDHHMM, as 'batch'")
    path = advisorfiles.scout_path(stamp, "batch")
    try:
        batch = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        return _err(f"no scout batch {path.name}", "not_found")
    except ValueError:
        return _err(f"{path.name} is not readable JSON", "invalid")
    if not isinstance(batch, dict) or batch.get("kind") != KIND_BATCH:
        return _err(f"{path.name} is not a scout batch", "invalid")
    queued, skipped = [], []
    for c in batch.get("candidates") or []:
        cid, name = c.get("id"), c.get("name")
        win, source, why = _window(draft(cfg, f"{CHECK_PREFIX}{name}", c.get("automation") or {}))
        if why:
            skipped.append({"candidate": cid, "name": name, "reason": why})
            continue
        args = ["--batch", str(path), "--candidate", str(cid), "--from", win[0], "--to", win[1]]
        planned = plan(args + (["--source", source] if source else []))
        if planned is None or not planned.get("ok"):
            why = (planned or {}).get("error") or "the backtest package could not be asked"
            skipped.append({"candidate": cid, "name": name, "reason": str(why)})
            continue
        try:
            row = add(STUDY, "script", {"path": DRIVER, "args": ["run", "--plan", str(planned["plan"])]},
                      step=f"{stamp}-{cid}")  # fmt: skip
        except researchqueue.Refused as exc:
            skipped.append({"candidate": cid, "name": name, "reason": f"planned, not queued: {exc}"})
            continue
        queued.append({"candidate": cid, "name": name, "result": planned.get("name"), "task": row.get("id"),
                       "window": win, "points": planned.get("points")})  # fmt: skip
    return {"ok": True, "batch": stamp, "queued": queued, "skipped": skipped}
