"""The library screen of one scout batch (#1729): one research-queue row per candidate.

**What it queues.** For each candidate the advisor's scout admitted into batch `scout-<stamp>`, one
`script` row (the queue's own allow-listed kind), study `library`, step `<stamp>-<candidate id>`, running
`library_screen.py screen`. That row does the whole screen of the candidate when the queue reaches it:
its window from the automations module's suggestion (a candidate our data does not cover is refused
there and never counted), its plan (the split fixed and every point counted in the library's ledger,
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
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

from cherrypick.core import advisorfiles

from . import declarerow, researchqueue
from .ideaqueue import UNAVAILABLE, Backtest, _backtest, _err

STUDY = "library"
DRIVER = "packages/backtest/scripts/library_screen.py"
#: The scout's batch kind (`advisor.scout.KIND_BATCH`), held to its source by `tests/test_libraryqueue.py`.
KIND_BATCH = "advisor-scout-batch"
STAMP = re.compile(r"\d{10}")
#: A library result's name and one of its points (`backtest.library.RESULT_NAME`; `base` or `axis=value`).
RESULT = re.compile(r"library-\d{10}-c[1-9][0-9]*")
POINT = re.compile(r"base|[a-z_]+=[a-z0-9.]+")


def queue(
    cfg: dict[str, Any], req: dict[str, Any], *, add: Callable[..., dict] = researchqueue.add
) -> dict[str, Any]:
    """Queue the screen of every candidate of scout batch `req["batch"]` (its stamp, YYMMDDHHMM)."""
    stamp = req.get("batch")
    if not (isinstance(stamp, str) and STAMP.fullmatch(stamp)):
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
    candidates = batch.get("candidates") or []
    if not isinstance(candidates, list) or not all(isinstance(c, dict) for c in candidates):
        return _err(f"{path.name} does not hold a list of candidates", "invalid")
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
    """Every library result as a person reads it, never a trade. Reads only."""
    out = backtest(["library", "results"])
    if out is None:
        return _err(UNAVAILABLE, "unavailable")
    for r in out.get("results") or [] if out.get("ok") else []:
        r["items"] = declarerow.numbered("library", str(r.get("name")))
    return out


def declare(cfg: dict[str, Any], req: dict[str, Any], *, backtest: Backtest = _backtest) -> dict[str, Any]:
    """Declare one passing point: the backtest drafts its row into the library result (behind its own
    gate), then the row is written into the register (`declarerow`, #1772). No config write."""
    rid, point = req.get("id"), req.get("point")
    if not (isinstance(rid, str) and RESULT.fullmatch(rid)):
        return _err("library_declare needs a library result's name as 'id'")
    if not (isinstance(point, str) and POINT.fullmatch(point)):
        return _err("library_declare needs one point of that result as 'point'")
    if why := declarerow.mechanism_problem(req, required=False):
        return _err(why)
    out = backtest(["library", "declare", "--id", rid, "--point", point])
    if out is None:
        return _err(UNAVAILABLE, "unavailable")
    out = declarerow.finish(out, req)
    return out if out.get("ok") else _err(str(out.get("error") or "refused"), "invalid")
