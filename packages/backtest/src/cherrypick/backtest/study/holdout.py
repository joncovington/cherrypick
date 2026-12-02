"""A run into the holdout needs a design pass on record, for every arm it reports (`refusal`).

A study whose declaration reads its holdout "only after a design pass" used to guard it with a flag
alone (`--allow-holdout`): any run past the design window's end read the holdout, whatever the design
showed. `refusal` reads the study's own design-window result, at the path the script writes it, and
refuses unless that file is the declared design window's and every verdict it names is a pass.

Every, not any: these scripts' holdout runs write every arm's figures, so one arm's pass would show
the holdout of the arms that failed. Where a declaration reads each arm's holdout after that arm's
own pass (items 64 and 74 say so), reading only the passed arms is a reviewed change to the script
that runs them alone, never a flag. The file is trusted as written: this guards against a slip, not
against a hand-edited result.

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
    """Why a run into the holdout is refused, or None when every arm's design passed.
    `design_result` is the study's own design-window result file and `design` the declared window."""
    try:
        doc = json.loads(Path(design_result).read_text(encoding="utf-8"))
    except OSError:
        return f"no design result at {design_result}: run the design window first"
    except ValueError:
        return f"the design result {design_result} cannot be read"
    if not isinstance(doc, dict) or list(doc.get("window") or []) != list(design):
        return f"{design_result} is not the declared design window {design[0]} to {design[1]}"
    said = words(doc)
    if said and all(w == PASS for w in said):
        return None
    found = ", ".join(sorted(set(said))) or "none"
    if PASS in said:
        return (
            f"only some arms passed the design (its verdicts: {found}), and this run would write every"
            " arm's holdout: reading the passed arms alone needs a change to the script"
        )
    return (
        f"the design did not pass (its verdict: {found}), and the declaration reads the holdout only"
        " after a design pass"
    )
