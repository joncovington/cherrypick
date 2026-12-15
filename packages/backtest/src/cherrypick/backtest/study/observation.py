"""What an observation's `study` step writes: its result and its rows, with no verdict anywhere.

An observation (`cherrypick.core.observationresult`) is declared and run, never judged: its result
echoes its `RULE` (the reading bars a comparison reads it on) and its `OBSERVATION` (the arms it
replays and the sessions already read), and carries each arm's trade count. Its rows file is the kit's
(`study.rows`) with no `verdict_fill` and every window unjudged, so a comparison reads every cell of it
as a reading (`study.compare`).

- `result_doc`: the result, with whatever else the study reports beside it.
- `lines`: the rows file's lines, header first. Windows may not overlap and every row lies in one, so
  each arm's model-fill rows number its `n` and no row is counted twice.
- `write_result`: the result file, `smoke.json` marked `smoke: true` on a smoke, and the line the step
  prints.

The kit's verdict modules (`rule`, `run`, `rows`, `reported`, `checks`) are not touched: a study that
imports them keeps its stamp.
"""

from __future__ import annotations

import json
from pathlib import Path

from cherrypick.core import observationresult
from cherrypick.core.jsonio import write_text_atomic

from .rows import FIELDS


def result_doc(
    *, rule: dict, observation: dict, arms: dict[str, list[dict]], inputs, beside: dict | None = None
) -> dict:
    """The result: `beside` (what the study reports, never a verdict), the echoed literals, the inputs
    and each arm's count of model-fill trades. `ValueError` when `beside` carries a verdict, parts or a
    why, or names a key of the shape."""
    beside = dict(beside or {})
    if where := observationresult.forbidden_keys(beside):
        raise ValueError(f"an observation reports no verdict, parts or why: found at {', '.join(where)}")
    if clash := {"rule", "observation", "inputs", "arms", "smoke"} & set(beside):
        raise ValueError(f"beside names the result's own keys: {', '.join(sorted(clash))}")
    return {
        **beside,
        "rule": rule,
        "observation": observation,
        "inputs": inputs,
        "arms": {a: {"n": len(rows)} for a, rows in arms.items()},
    }


def lines(
    *, study: str, inputs, by_fill: dict[str, dict[str, list[dict]]], windows: list[dict]
) -> list[dict]:
    """The rows file's lines, header first: pure. `windows` are each `key`, `from` and `through`, none
    overlapping; `by_fill` each fill's rows by arm, every row inside one window."""
    spans = sorted(windows, key=lambda w: w["from"])
    for a, b in zip(spans, spans[1:], strict=False):
        if b["from"] <= a["through"]:
            raise ValueError(f"windows {a['key']} and {b['key']} overlap")
    head = {
        "study": study,
        "inputs": inputs,
        "fills": list(by_fill),
        "windows": [
            {"key": w["key"], "from": w["from"], "through": w["through"], "judged": False} for w in windows
        ],
    }
    out = [head]
    for fill, arms in by_fill.items():
        for arm, rows in arms.items():
            for r in rows:
                w = next((w for w in windows if w["from"] <= r["date"] <= w["through"]), None)
                if w is None:
                    raise ValueError(f"{fill} {arm}: a row on {r['date']} lies outside every window")
                out.append({"window": w["key"], "fill": fill, "arm": arm, **{k: r.get(k) for k in FIELDS}})
    return out


def write_result(doc: dict, *, smoke: bool, results: Path, out: str | None = None) -> int:
    """Write the observation's document and print `{"written", "observation": true}`. A smoke is marked
    `smoke: true` and goes to `smoke.json`, a whole run to `results.json`; `out` overrides the path."""
    if smoke:
        doc = {**doc, "smoke": True}
    path = Path(out) if out else Path(results) / ("smoke.json" if smoke else "results.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(path, json.dumps(doc, indent=1, default=str))
    print(json.dumps({"written": str(path), "observation": True}))
    return 0
