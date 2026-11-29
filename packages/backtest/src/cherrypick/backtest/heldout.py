"""How often one Builder run's held-out part has been spent, across every tool that reads it (#1548).

The idea search and the settings grid each fix the same split for a run (`ideafiles.plan`), so the
sessions after it are one held-out part, shared. Each result logs its own uses (`held_out_uses`); a
reader of one result must still see the uses every other result on that run made, or a part tested
by ten ideas looks fresh. This counts them, by reading the results that already log them: no ledger
of its own, so nothing to migrate and nothing to drift. Pure over the files.

- **A use** is one entry of a result's `held_out_uses`, with the tool, the result and what was tested.
- **Same run** means the result's `run` names it. Every tool takes the split from the one plan, so a
  run has one held-out part.
"""

from __future__ import annotations

import json
from typing import Any

from . import paths

#: tool -> (the result files' prefix, the key a use names its subject by).
TOOLS: dict[str, tuple[str, str]] = {
    "ideas": ("ideas-", "idea"),
    "grid": ("grid-", "setting"),
}


def uses(run: str) -> list[dict[str, Any]]:
    """Every held-out use made on Builder run `run`, by any tool, oldest first."""
    if not run:
        return []
    out: list[dict[str, Any]] = []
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
                    continue
                if not isinstance(doc, dict) or doc.get("run") != run:
                    continue
                result = doc.get("name")
                for u in doc.get("held_out_uses") or []:
                    if isinstance(u, dict):
                        out.append(
                            {"tool": tool, "result": result, "subject": u.get(subject), "at": u.get("at")}
                        )
    out.sort(key=lambda u: str(u.get("at") or ""))
    return out


def count(run: str) -> dict[str, Any]:
    """The run's held-out uses in all, and by tool."""
    got = uses(run)
    return {"total": len(got), "by_tool": {t: sum(1 for u in got if u["tool"] == t) for t in TOOLS}}
