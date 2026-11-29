"""How often one Builder run's held-out part has been spent, across every tool that reads it (#1548).

The idea search, the settings grid and the advisor's variants each fix the same split for a run
(`ideafiles.run_split`), so the sessions after it are one held-out part, shared. Each result logs
its own uses (`held_out_uses`); a reader of one result must still see the uses every other result on
that run made, or a part tested by ten ideas looks fresh. This counts them, by reading the results
that already log them: no ledger of its own, so nothing to migrate and nothing to drift. Pure over
the files.

- **A use** is one entry of a result's `held_out_uses`, with the tool, the result and what was tested.
- **Same run** means the result's `run` names it (a run's name carries its automation's). Every tool
  takes the split from the one plan, so a run has one held-out part.
- **An unreadable result** is counted as such, never as zero uses: the count it gives is then a floor.
- **One read per listing.** `index` reads every result once; a listing builds it once and counts each
  of its results from it.
"""

from __future__ import annotations

import json
from typing import Any

from . import paths

#: tool -> (the result files' prefix, the key a use names its subject by).
TOOLS: dict[str, tuple[str, str]] = {
    "ideas": ("ideas-", "idea"),
    "grid": ("grid-", "setting"),
    "variants": ("variants-", "variant"),
}


def index() -> dict[str, Any]:
    """Every held-out use by run (oldest first), and how many result files could not be read."""
    by_run: dict[str, list[dict[str, Any]]] = {}
    unreadable = 0
    seen: set = set()
    for licensed in (False, True):
        d = paths.automations_dir(licensed)
        if not d.is_dir() or d.resolve() in seen:
            continue
        seen.add(d.resolve())
        for tool, (prefix, subject) in TOOLS.items():
            for p in sorted(d.glob(f"{prefix}*.json")):
                try:
                    doc = json.loads(p.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    unreadable += 1
                    continue
                if not isinstance(doc, dict) or not isinstance(doc.get("run"), str):
                    continue
                result = doc.get("name")
                rows = by_run.setdefault(doc["run"], [])
                for u in doc.get("held_out_uses") or []:
                    if isinstance(u, dict):
                        rows.append(
                            {"tool": tool, "result": result, "subject": u.get(subject), "at": u.get("at")}
                        )
    for rows in by_run.values():
        rows.sort(key=lambda u: str(u.get("at") or ""))
    return {"by_run": by_run, "unreadable": unreadable}


def uses(run: str, idx: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Every held-out use made on Builder run `run`, by any tool, oldest first."""
    if not run:
        return []
    return list(((idx if idx is not None else index())["by_run"]).get(run) or [])


def count(run: str, idx: dict[str, Any] | None = None) -> dict[str, Any]:
    """The run's held-out uses in all and by tool, and how many results could not be read."""
    idx = idx if idx is not None else index()
    got = uses(run, idx)
    return {
        "total": len(got),
        "by_tool": {t: sum(1 for u in got if u["tool"] == t) for t in TOOLS},
        "unreadable": idx["unreadable"],
    }
