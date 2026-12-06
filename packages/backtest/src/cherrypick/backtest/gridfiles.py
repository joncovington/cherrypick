"""The settings grid's files (#1294): its results, and the two writes a person makes from one, Declare
and the one held-out test. Which run a grid replays, and its split, are the idea search's plan
(`ideafiles.plan`): the newest Builder run long enough, the split two thirds through its span.

- **Results** (`grid-<automation>-<YYMMDDHHMM>.json`) sit beside the run they replayed
  (`paths.automations_dir`): licensed when that run or its store was. They hold every setting's trades
  over the whole span; a read here serves the rows and never the trades.
- **Declare** (`declare`) drafts a surviving, testable setting's register row into its result, the split
  already fixed. The orchestrator writes the row into the register with the mechanism the person typed.
- **The held-out test** (`holdout`) reads the stored trades of the base and one declared setting on the
  sessions from the split, once: a second test of the same setting is refused, and every use is logged
  on the result (`held_out_uses`). The part is the run's, shared with the idea search and every other
  grid on it, so a read says how often it has been spent in all (`held_out_used`, by `heldout.count`)
  as well as here (`held_out_used_here`).

A licensed result is read for new work only while the licence allows it (`licensing.status`).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from cherrypick.core import jsonio
from cherrypick.core.clock import ET

from . import exitgrid, heldout, ideafiles, licensing

NAME = ideafiles.NAME
PREFIX = "grid-"


def _err(message: str) -> dict[str, Any]:
    return {"ok": False, "error": message}


def _results(name: str) -> list[tuple[Path, dict, bool]]:
    return ideafiles.named_results(PREFIX, name)


def _find(name: str, rid: str) -> tuple[Path, dict, bool] | None:
    if not NAME.match(name or ""):
        return None
    return next((r for r in _results(name) if r[1].get("name") == rid), None)


BRIEF = (
    "name", "automation", "run", "symbol", "source", "sessions", "split", "base", "tried", "survivors",
    "holm_survivors", "bh_survivors", "base_matches_run", "base_mismatch", "generated_at",
)  # fmt: skip
FULL = ("draws", "null_max_median", "rules", "grid", "refused")
#: What a result is called in a refusal, by the key its items are named under.
NOUNS = {"setting": "settings grid", "variant": "variant batch"}


def view(
    doc: dict, licensed: bool, *, key: str, brief: tuple, full: tuple, rows: bool, idx: dict | None = None
) -> dict[str, Any]:
    """A grid's or a variant batch's read, its items named under `key`: the `brief` fields, what is
    declared and how the run's held-out part was spent; with `rows`, the `full` fields and each row with
    its declaration and held-out read. Never the trades."""
    declared = {d.get(key): d for d in doc.get("declared") or []}
    uses = doc.get("held_out_uses") or []
    out: dict[str, Any] = {k: doc.get(k) for k in brief}
    run_uses = heldout.count(str(doc.get("run") or ""), idx)
    out.update(
        licensed=licensed,
        declared=list(declared),
        held_out_used=run_uses["total"],
        held_out_used_here=len(uses),
        held_out_by_tool=run_uses["by_tool"],
        held_out_unreadable=run_uses["unreadable"],
    )
    if rows:
        by_item = {u.get(key): u for u in uses}
        out.update({k: doc.get(k) for k in full})
        out["rows"] = [
            {
                **r,
                "declaration": (declared.get(r["id"]) or {}).get("row"),
                "held_out_read": by_item.get(r["id"]),
            }
            for r in doc.get("rows") or []
        ]
        out["held_out_uses"] = uses
    return out


def _view(doc: dict, licensed: bool, *, rows: bool, idx: dict | None = None) -> dict[str, Any]:
    return view(doc, licensed, key="setting", brief=BRIEF, full=FULL, rows=rows, idx=idx)


def grids(name: str) -> dict[str, Any]:
    """Every settings grid of automation `name`, newest first, in brief (no rows)."""
    if not NAME.match(name or ""):
        return _err("name must be an automation's name")
    idx = heldout.index()
    return {
        "ok": True,
        "name": name,
        "grids": [_view(d, lic, rows=False, idx=idx) for _, d, lic in reversed(_results(name))],
    }


def grid_result(name: str, rid: str) -> dict[str, Any]:
    """One grid's rows, what has been declared and how the held-out part was spent. Never its trades."""
    found = _find(name, rid)
    if found is None:
        return _err(f"no settings grid {rid!r} for {name}")
    _, doc, licensed = found
    return {"ok": True, **_view(doc, licensed, rows=True)}


def declare_item(
    found: tuple[Path, dict, bool] | None,
    name: str,
    rid: str,
    item: str,
    *,
    key: str,
    draft,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Draft the register row of one surviving item the held-out part can test, into its result: a
    grid's setting or a batch's variant, named under `key` (`draft(doc, item, result_path=...)`)."""
    if found is None:
        return _err(f"no {NOUNS[key]} {rid!r} for {name}")
    path, doc, _licensed = found
    row = next((r for r in doc.get("rows") or [] if r.get("id") == item), None)
    if row is None:
        return _err(f"no {key} {item!r} in {rid}")
    if not row.get("survives"):
        return _err(f"only a {key} that survived every check can be declared")
    if not (row.get("held_out") or {}).get("testable"):
        return _err(f"the held-out part cannot detect this {key}'s effect: not testable on our history")
    declared = doc.setdefault("declared", [])
    if before := next((d for d in declared if d.get(key) == item), None):
        # The stored draft comes back with the refusal, so a register write that failed after this
        # file was written can be made from it (#1772).
        return {**_err(f"this {key} is declared already"), "row": before.get("row")}
    try:
        row_draft = draft(doc, item, result_path=ideafiles.home_path(path))
    except ValueError as exc:
        return _err(str(exc))
    stamp = (now or datetime.now(ET)).isoformat(timespec="seconds")
    declared.append({key: item, "at": stamp, "row": row_draft})
    jsonio.write_json_atomic(path, doc)
    return {"ok": True, "name": name, "id": rid, key: item, "declared_at": stamp, "row": row_draft}


def holdout_item(
    found: tuple[Path, dict, bool] | None,
    name: str,
    rid: str,
    item: str,
    settings: dict,
    *,
    key: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """The one held-out test of a declared item (`exitgrid.holdout`), logged on its result. Refused a
    second time."""
    if found is None:
        return _err(f"no {NOUNS[key]} {rid!r} for {name}")
    path, doc, licensed = found
    if not any(d.get(key) == item for d in doc.get("declared") or []):
        return _err(f"declare the {key} before its held-out test")
    uses = doc.setdefault("held_out_uses", [])
    if any(u.get(key) == item for u in uses):
        return _err(f"this {key} has had its one held-out test")
    if licensed and not licensing.status(settings)["active"]:
        return _err("the licence does not allow new work on this licensed result")
    trades = doc.get("trades") or {}
    if item not in trades or "base" not in trades:
        return _err(f"the result holds no trades for {item!r}")
    read = exitgrid.holdout(trades["base"], trades[item], doc.get("replayed_sessions") or [], doc["split"])
    stamp = (now or datetime.now(ET)).isoformat(timespec="seconds")
    uses.append({key: item, "at": stamp, "use": len(uses) + 1, **read})
    jsonio.write_json_atomic(path, doc)
    return {
        "ok": True,
        "name": name,
        "id": rid,
        key: item,
        "tested_at": stamp,
        "uses": len(uses),
        "run_uses": heldout.count(str(doc.get("run") or ""))["total"],
        **read,
    }


def declare(name: str, rid: str, setting: str, *, now: datetime | None = None) -> dict[str, Any]:
    """Draft the register row of one surviving setting that the held-out part can test, into its result."""
    return declare_item(
        _find(name, rid), name, rid, setting, key="setting", draft=exitgrid.declaration,
        now=now,
    )  # fmt: skip


def holdout(
    name: str, rid: str, setting: str, settings: dict, *, now: datetime | None = None
) -> dict[str, Any]:
    """The one held-out test of a declared setting, logged on its result. Refused a second time."""
    return holdout_item(_find(name, rid), name, rid, setting, settings, key="setting", now=now)
