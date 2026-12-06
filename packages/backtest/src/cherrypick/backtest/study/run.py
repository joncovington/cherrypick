"""What every study script's `study` step does the same way, so a new one cannot forget it (#1071).

A study keeps its own middle (its rows, its gates, its extra document keys); the head and the tail
are the same everywhere and the queue reads them:

- `reporter`: the progress file of the run, named for the item and for a smoke (`item78-smoke`) or the
  whole study (`item78-study`), so the queue and the console show how far it has got.
- `reported_beside`: what the study reports beside its verdict, each arm's rows cut to the parts that
  verdict read (`reported`), so a holdout the verdict left unread is never in a result file.
- `long_run`: each arm's trades year by year beside the verdict, over the parts it read: the sessions
  traded, net, worst drawdown and the market that year in words (`longrun`, #1770). Never judged.
- `with_reasons`: the kit's block with each arm's `why`, one line saying how it got its word, which
  puts the block in the one shape the queue records a verdict from (`cherrypick.core.studyresult`).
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
from cherrypick.core.jsonio import write_text_atomic

from . import checks as ck
from . import reported as kit_reported
from . import rule as kit_rule
from .longrun import long_run  # noqa: F401 -- the kit's tail, called as `study_run.long_run`


def reporter(item: int | str, smoke: bool) -> core_progress.Reporter:
    """The run's progress file: `item{item}-smoke` on the sample, `item{item}-study` on the whole."""
    return core_progress.Reporter(f"item{item}-{'smoke' if smoke else 'study'}")


def reported_beside(block: dict, arms: dict[str, list[dict]], splits, report: Callable) -> dict:
    """`report` over each arm's rows in the parts that arm's verdict read, nothing from a part it did
    not. `block` is the kit's block (after any gate the study adds), `arms` each arm's trades;
    `splits` the rule's (a yearly rule's word reads the block's own cuts, `rule.cuts_for`)."""
    splits = kit_rule.cuts_for(block, splits)
    parts = kit_reported.read_parts(block)
    return {a: report(kit_reported.only_read(arms[a], parts[a], splits)) for a in arms}


def _unjudged(part: dict) -> str:
    """What left a part without a word: its own reason, else its first unjudged bar's."""
    bars = (part.get("bars") or {}).values()
    return part.get("why") or next(
        (b["why"] for b in bars if b.get("verdict") == ck.NO_VERDICT and b.get("why")), "too little to judge"
    )


def _why_years(arm: dict) -> str:
    """A yearly arm's line: the history's bars first, then its years."""
    hist, bar = arm["history"], arm["years"]
    if hist.get("verdict") == ck.FAIL:
        return f"the history failed on {', '.join(hist.get('failed') or ['the declared bars'])}"
    if hist.get("verdict") != ck.PASS:
        return f"the history: {_unjudged(hist)}"
    if not bar["counted"]:
        return "no year held enough trades to count"
    years = f"beat bills in {bar['beat_bills']} of {bar['counted']} years"
    if bar["hard_half"] is not None:
        years += f" and in {bar['hard_beat']} of its {bar['hard']} hard years"
    return f"the history passed the declared bars and {years}" if arm.get("verdict") == ck.PASS else years


def _why(arm: dict) -> str:
    if "years" in arm:
        return _why_years(arm)
    read = [p for p in arm.get("parts") or [] if p.get("verdict") != kit_rule.NOT_READ]
    if not read:
        return "no part was read"
    last, single = read[-1], len(read) == 1
    word = arm.get("verdict")
    if word == ck.PASS:
        return f"{'the design part' if single else 'every part read'} passed the declared bars"
    where = "the design part" if single else f"the holdout from {last.get('from')}"
    if word == ck.FAIL:
        return f"{where} failed on {', '.join(last.get('failed') or ['the declared bars'])}"
    return f"{where}: {_unjudged(last)}"


def with_reasons(block: dict) -> dict:
    """The kit's block with each arm's `why`: the part that decided its word and what that part found.
    The block handed in is left as it was."""
    return {**block, "arms": {a: {**b, "why": _why(b)} for a, b in block["arms"].items()}}


def write_result(doc: dict, *, smoke: bool, results: Path, out: str | None = None) -> int:
    """Write the study's document and print `{"written", "verdict"}`, the line the queue reads. On a
    smoke the document becomes a look at the sample, never a verdict. `out` overrides the path;
    otherwise it goes beside the study's other results in `results`."""
    if smoke:
        doc = {**doc, "smoke": True, "verdict": "smoke"}
    path = Path(out) if out else results / ("smoke.json" if smoke else "results.json")
    path.parent.mkdir(parents=True, exist_ok=True)  # a long run must not lose its verdict to a missing folder
    write_text_atomic(path, json.dumps(doc, indent=1, default=str))
    print(json.dumps({"written": str(path), "verdict": doc["verdict"]}))
    return 0
