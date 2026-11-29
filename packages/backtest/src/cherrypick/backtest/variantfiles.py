"""The advisor's variant results (#1548): their reads, and the two writes a person makes from one, Declare
and the one held-out test, as the settings grid's (`gridfiles`).

- **Results** (`variants-<automation>-<YYMMDDHHMM>.json`, `scripts/variant_replay.py`) sit beside the
  run they replayed (`paths.automations_dir`): licensed when that run or its store was. They hold every
  replay's trades over the whole span; a read here serves the rows, each variant's name, change and
  hypothesis, and never the trades.
- **Declare** (`declare`) drafts a surviving, testable variant's register row into its result, the split
  already fixed (`variantgrid.declaration`). The row is added to the register on this machine by hand,
  with its mechanism.
- **The held-out test** (`holdout`) reads the stored trades of the base and one declared variant on the
  sessions from the split, once, by the grid's own rule (`exitgrid.holdout`): a second test of the same
  variant is refused, and every use is logged on the result (`held_out_uses`). The part is the run's,
  shared with every idea search, grid and variant batch on it (`heldout.count`).

A held-out pass is a reason to try the variant in paper, saved as an automation and switched off,
never a verdict. A licensed result is read for new work only while the licence allows it.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from . import gridfiles, heldout, ideafiles, variantgrid

NAME = ideafiles.NAME
PREFIX = "variants-"
#: What a person may read of a variant: never its arm or trades, which a read does not serve.
VARIANT_KEYS = ("name", "diff", "hypothesis")


def _err(message: str) -> dict[str, Any]:
    return {"ok": False, "error": message}


def _results(name: str) -> list[tuple[Path, dict, bool]]:
    return ideafiles.named_results(PREFIX, name)


def _find(name: str, rid: str) -> tuple[Path, dict, bool] | None:
    if not NAME.match(name or ""):
        return None
    return next((r for r in _results(name) if r[1].get("name") == rid), None)


BRIEF = (
    "name", "automation", "run", "symbol", "source", "sessions", "split", "base", "tried", "family",
    "survivors", "holm_survivors", "bh_survivors", "base_matches_run", "generated_at",
)  # fmt: skip
FULL = ("draws", "null_max_median", "rules", "neighbors", "ideas")


def _view(doc: dict, licensed: bool, *, rows: bool, idx: dict | None = None) -> dict[str, Any]:
    declared = {d.get("variant"): d for d in doc.get("declared") or []}
    uses = doc.get("held_out_uses") or []
    out: dict[str, Any] = {k: doc.get(k) for k in BRIEF}
    run_uses = heldout.count(str(doc.get("run") or ""), idx)
    batch = doc.get("batch") or {}
    out.update(
        licensed=licensed,
        model_id=batch.get("model_id"),
        proposed_at=batch.get("created_at"),
        refused=len(doc.get("refused") or {}),
        declared=list(declared),
        held_out_used=run_uses["total"],
        held_out_used_here=len(uses),
        held_out_by_tool=run_uses["by_tool"],
        held_out_unreadable=run_uses["unreadable"],
    )
    if rows:
        by_variant = {u.get("variant"): u for u in uses}
        variants = doc.get("variants") or {}
        out.update({k: doc.get(k) for k in FULL})
        out["refused"] = [
            {"id": vid, **{k: r.get(k) for k in VARIANT_KEYS}, "reason": r.get("reason")}
            for vid, r in (doc.get("refused") or {}).items()
        ]
        out["rows"] = [
            {
                **r,
                **{k: (variants.get(r["id"]) or {}).get(k) for k in VARIANT_KEYS},
                "declaration": (declared.get(r["id"]) or {}).get("row"),
                "held_out_read": by_variant.get(r["id"]),
            }
            for r in doc.get("rows") or []
        ]
        out["held_out_uses"] = uses
    return out


def batches(name: str) -> dict[str, Any]:
    """Every variant batch replayed for automation `name`, newest first, in brief (no rows)."""
    if not NAME.match(name or ""):
        return _err("name must be an automation's name")
    idx = heldout.index()
    return {
        "ok": True,
        "name": name,
        "batches": [_view(d, lic, rows=False, idx=idx) for _, d, lic in reversed(_results(name))],
    }


def batch_result(name: str, rid: str) -> dict[str, Any]:
    """One batch's rows, its refusals and ideas, what has been declared and how the held-out part was
    spent. Never its trades or its variants' automations."""
    found = _find(name, rid)
    if found is None:
        return _err(f"no variant batch {rid!r} for {name}")
    _, doc, licensed = found
    return {"ok": True, **_view(doc, licensed, rows=True)}


def declare(name: str, rid: str, variant: str, *, now: datetime | None = None) -> dict[str, Any]:
    """Draft the register row of one surviving variant that the held-out part can test, into its result."""
    return gridfiles.declare_item(
        _find(name, rid), name, rid, variant, key="variant", noun="variant batch",
        draft=variantgrid.declaration, now=now,
    )  # fmt: skip


def holdout(
    name: str, rid: str, variant: str, settings: dict, *, now: datetime | None = None
) -> dict[str, Any]:
    """The one held-out test of a declared variant, logged on its result. Refused a second time."""
    return gridfiles.holdout_item(
        _find(name, rid), name, rid, variant, settings, key="variant", noun="variant batch", now=now
    )
