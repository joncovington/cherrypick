"""A run into the holdout needs a design pass on record (`refusal`).

A study whose declaration reads its holdout "only after a design pass" used to guard it with a flag
alone (`--allow-holdout`): any run past the design window's end read the holdout, whatever the design
showed. `refusal` reads the study's own design-window result, at the path the script writes it, and
refuses unless that file is the declared design window's and names a passing verdict. A holdout read
the declaration does not allow is a reviewed change to the script, never a flag.

The verdict is read in the shapes these scripts write: one word (`"verdict": "fail"`), a word per
arm (`"verdict": {"a": "pass"}`), an arm's block with its word (`{"a": {"verdict": "pass"}}`), or
the same under `verdicts`.
"""

from __future__ import annotations

import json
from pathlib import Path

PASS = "pass"


def words(doc: dict) -> list[str]:
    """Every verdict word a design result names, lower-cased."""
    out = []
    for key in ("verdict", "verdicts"):
        v = doc.get(key)
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, dict):
            for x in v.values():
                if isinstance(x, str):
                    out.append(x)
                elif isinstance(x, dict) and isinstance(x.get("verdict"), str):
                    out.append(x["verdict"])
    return [w.strip().lower() for w in out]


def refusal(design_result: Path, design: tuple[str, str]) -> str | None:
    """Why a run into the holdout is refused, or None when the design passed. `design_result` is the
    study's own design-window result file and `design` the declared design window."""
    try:
        doc = json.loads(Path(design_result).read_text(encoding="utf-8"))
    except OSError:
        return f"no design result at {design_result}: run the design window first"
    except ValueError:
        return f"the design result {design_result} cannot be read"
    if not isinstance(doc, dict) or list(doc.get("window") or []) != list(design):
        return f"{design_result} is not the declared design window {design[0]} to {design[1]}"
    said = words(doc)
    if PASS in said:
        return None
    found = ", ".join(sorted(set(said))) or "none"
    return (
        f"the design did not pass (its verdict: {found}), and the declaration reads the holdout only"
        " after a design pass"
    )
