"""A study's per-trade rows on disk, beside its result: what a comparison across studies reads.

`write` puts `trades.jsonl` in the study's result folder after the result itself. Its first line is a
header: the study, the result's `inputs` fingerprint (so a reader can tell the rows are this result's),
the fills the rows hold, the fill the verdict was judged on, and the study's windows. Each window is a
`key`, `from` and `through` and whether it is judged:

- a judged window is the run the verdict read, written as one window per part the rule cuts it into
  (`part` is that part's index in the result's block), so a reader can match a span to a recorded part;
- a reported-only window is a span the study replays and reports beside its verdict but never judges.

Then one line per arm, fill and trade: its window's `key`, `fill`, `arm` and the kit row's fields.
Rows in a judged window pass through `reported.only_read` with the parts each arm's verdict read, in
every fill, so a holdout a failed design left unread is never written. A smoke writes no rows file.

A comparison reads only this file and `results.json` (`cherrypick.backtest.study.compare`); the file
is derived from licensed data like the result, so it stays in the results folder and never in the repo.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core.jsonio import write_text_atomic

from . import reported as kit_reported
from . import rule as kit_rule

FILE = "trades.jsonl"
#: The kit row's fields a comparison reads: what `rule.evaluate` needs, and what the page shows.
FIELDS = ("date", "net", "cost", "bp", "days", "rate", "financed", "credit", "how")


def _day_before(day: str) -> str:
    return (date.fromisoformat(day) - timedelta(days=1)).isoformat()


def judged_parts(window: dict, splits: list[str], key: str = "judged") -> list[dict]:
    """A judged window cut at the rule's splits: one header window per part, each with its dates and
    its index in the block's `parts`. With no split the window is one part, keyed `key`."""
    bounds = [window["from"], *splits, None]
    out = []
    for i in range(len(splits) + 1):
        start = max(bounds[i], window["from"])
        through = (
            window["through"] if bounds[i + 1] is None else min(_day_before(bounds[i + 1]), window["through"])
        )
        name = key if not splits else ("design" if i == 0 else f"holdout{i}")
        out.append({"key": name, "from": start, "through": through, "judged": True, "part": i})
    return out


def _in(day: str, w: dict) -> bool:
    return w["from"] <= day <= w["through"]


def lines(
    *,
    study: str,
    block: dict,
    inputs,
    by_fill: dict[str, dict[str, list[dict]]],
    verdict_fill: str,
    judged: dict,
    reported: Iterable[dict] = (),
) -> list[dict]:
    """The file's lines, header first: pure. `block` is the result's verdict block; `by_fill` each fill's
    rows by arm; `judged` the judged window's `from` and `through`; `reported` each reported-only
    window's `key`, `from` and `through`."""
    splits = kit_rule.cuts_for(block, block["rule"]["splits"])
    parts = kit_reported.read_parts(block)
    windows = judged_parts(judged, splits) + [
        {"key": w["key"], "from": w["from"], "through": w["through"], "judged": False} for w in reported
    ]
    head = {
        "study": study,
        "inputs": inputs,
        "fills": list(by_fill),
        "verdict_fill": verdict_fill,
        "windows": windows,
    }
    out = [head]
    for fill, arms in by_fill.items():
        for arm, rows in arms.items():
            judged_rows = kit_reported.only_read(
                [r for r in rows if _in(r["date"], judged)], parts.get(arm, set()), splits
            )
            for w in windows:
                pool = judged_rows if w["judged"] else rows
                for r in pool:
                    if _in(r["date"], w):
                        out.append(
                            {"window": w["key"], "fill": fill, "arm": arm, **{k: r.get(k) for k in FIELDS}}
                        )
    return out


def write(folder: Path, file_lines: list[dict], *, smoke: bool) -> Path | None:
    """`trades.jsonl` in `folder`, or nothing on a smoke."""
    if smoke:
        return None
    path = Path(folder) / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(path, "".join(json.dumps(x, default=str) + "\n" for x in file_lines))
    return path
