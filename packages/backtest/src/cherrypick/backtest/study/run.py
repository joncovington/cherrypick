"""What every study script's `study` step does the same way, so a new one cannot forget it (#1071).

A study keeps its own middle (its rows, its gates, its extra document keys); the head and the tail
are the same everywhere and the queue reads them:

- `reporter`: the progress file of the run, named for the item and for a smoke (`item78-smoke`) or the
  whole study (`item78-study`), so the queue and the console show how far it has got.
- `reported_beside`: what the study reports beside its verdict, each arm's rows cut to the parts that
  verdict read (`reported`), so a holdout the verdict left unread is never in a result file.
- `write_result`: the result file and the line the step prints. A smoke is marked `smoke: true` with
  the verdict `smoke`, which is what makes the queue excuse a warm-up arm and the register skip it as
  a verdict; it goes to `smoke.json`, a whole study to `results.json`.

Plain functions, nothing to subclass (the kit's rule). Old studies keep their own copies.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from cherrypick.core import progress as core_progress

from . import reported as kit_reported


def reporter(item: int | str, smoke: bool) -> core_progress.Reporter:
    """The run's progress file: `item{item}-smoke` on the sample, `item{item}-study` on the whole."""
    return core_progress.Reporter(f"item{item}-{'smoke' if smoke else 'study'}")


def reported_beside(block: dict, arms: dict[str, list[dict]], splits: list[str], report: Callable) -> dict:
    """`report` over each arm's rows in the parts that arm's verdict read, nothing from a part it did
    not. `block` is the kit's block (after any gate the study adds), `arms` each arm's trades."""
    parts = kit_reported.read_parts(block)
    return {a: report(kit_reported.only_read(arms[a], parts[a], splits)) for a in arms}


def write_result(doc: dict, *, smoke: bool, results: Path, out: str | None = None) -> int:
    """Write the study's document and print `{"written", "verdict"}`, the line the queue reads. On a
    smoke the document becomes a look at the sample, never a verdict. `out` overrides the path;
    otherwise it goes beside the study's other results in `results`."""
    if smoke:
        doc = {**doc, "smoke": True, "verdict": "smoke"}
    path = Path(out) if out else results / ("smoke.json" if smoke else "results.json")
    path.parent.mkdir(parents=True, exist_ok=True)  # a long run must not lose its verdict to a missing folder
    path.write_text(json.dumps(doc, indent=1, default=str), encoding="utf-8")
    print(json.dumps({"written": str(path), "verdict": doc["verdict"]}))
    return 0
