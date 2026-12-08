"""Compare › studies: picked studies side by side, window by window (`cherrypick study-compare`).

The figures and bar readings are the backtest's (`read study-compare`, asked by subprocess: nothing is
imported from the backtest package). This adds what the register says about each study: its title, the
card's hypothesis, its status and outcome, whether its verdict is provisional, whether its holdout was
seen, and whether its result is stale; and the words the page's definitions read.

Two rules are kept here, whatever the backtest returned:

- **The results gate.** While it is closed (`is_licensed` given), a pick whose result or result folder
  is licensed is refused as withheld and the backtest is never asked; the list form gives names and
  register words only.
- **A seen holdout stays unseen.** For a register row marked `holdout_seen`, every window from the
  study's first split on and every cell in a column reaching it is dropped, so only its design part
  shows.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

MAX_STUDIES = 6
FILLS = ("model", "mid")
WITHHELD = "withheld: these studies' figures come from the vendor's licensed data"
SEEN_HOLDOUT = "past its design part: its holdout was seen"

#: What the page's definitions say: constant text, never generated.
DEFINITIONS = (
    {"term": "Capital bar",
     "text": "Net return on the buying power held beats the bill rate, by a one-sided t of at least the "
             "study's bar."},
    {"term": "Tail bar",
     "text": "A bad year is earned back within a year: the 99th-percentile yearly drawdown of resampled "
             "years is smaller than a year's mean net."},
    {"term": "Delta bar",
     "text": "The trade earns more than its entry delta financed on the same capital would have: edge "
             "beyond direction."},
    {"term": "Financed delta",
     "text": "What holding the trade's entry delta in the underlying, paid for at the bill rate, would "
             "have made over the same days."},
    {"term": "Model fill",
     "text": "The mid less the suite's slippage, after fees: what the verdict is judged on. The mid fill "
             "is after fees with no slippage, and is a reading only."},
    {"term": "Reading",
     "text": "The study's own rule run over a window it was not judged on, with no split and no coverage "
             "floor. Bars only: never a verdict."},
)  # fmt: skip

Backtest = Callable[[list[str]], "dict[str, Any] | None"]


def register_words(row: dict) -> dict:
    """What the register says about one study, as the page shows it."""
    card = row.get("card") if isinstance(row.get("card"), dict) else {}
    stale = any(
        bool((r.get("version") or {}).get("stale"))
        for r in row.get("results") or []
        if r.get("name") == "results.json"
    )
    return {
        "study": row["study"],
        "id": row.get("id"),
        "title": row.get("title"),
        "hypothesis": card.get("hypothesis"),
        "status": row.get("status"),
        "outcome": row.get("outcome"),
        "provisional": "provisional" in str(row.get("outcome") or "").lower(),
        "holdout_seen": bool(row.get("holdout_seen")),
        "stale": stale,
    }


def drop_seen_holdout(study: dict, columns: list[dict]) -> dict:
    """A `holdout_seen` study with its design part only: no window from its first split on, and no
    cell in a column that reaches it."""
    splits = study.get("splits") or []
    if not splits:
        return study
    first = splits[0]
    past = {c["key"] for c in columns if c["through"] >= first}
    return {
        **study,
        "windows": [w for w in study.get("windows") or [] if w["from"] < first],
        "arms": [
            {**a, "cells": [
                {"column": c["column"], "kind": "empty", "words": SEEN_HOLDOUT} if c["column"] in past else c
                for c in a["cells"]
            ]}
            for a in study.get("arms") or []
        ],
    }  # fmt: skip


def _used_columns(columns: list[dict], studies: list[dict]) -> list[dict]:
    """The columns some kept window still stands behind, and the whole span."""
    spans = {(w["from"], w["through"]) for s in studies for w in s.get("windows") or []}
    return [c for c in columns if c.get("whole") or (c["from"], c["through"]) in spans]


def listing(rows: list[dict], backtest: Backtest | None) -> dict:
    """Every study with a register row: its words, and with the gate open whether it can be compared.
    `backtest` None is the gate closed: names and register words only, the backtest never asked."""
    words = [register_words(r) for r in rows if r.get("study")]
    if backtest is None:
        return {"ok": True, "withheld": True, "studies": [{**w, "comparable": False} for w in words]}
    got = backtest(["read", "study-compare"]) or {}
    seen = {x["study"]: x for x in got.get("studies") or []}
    out = []
    for w in words:
        x = seen.get(w["study"]) or {"comparable": False, "why": "no result"}
        ok = bool(x.get("comparable"))
        out.append({**w, "comparable": ok, **({} if ok else {"why": x.get("why") or "no result"})})
    return {"ok": True, "studies": out}


def compare(
    picks: list[str],
    fill: str,
    rows: list[dict],
    backtest: Backtest,
    *,
    licensed: Callable[[dict], bool] | None = None,
) -> dict:
    """The comparison of `picks` on `fill`. `rows` are the studies board's rows; `licensed(row)` is
    given while the results gate is closed and says whether a study's figures are licensed."""
    if fill not in FILLS:
        return {"ok": False, "error": f"fill is one of {', '.join(FILLS)}"}
    if not picks or len(picks) > MAX_STUDIES or len(set(picks)) != len(picks):
        return {"ok": False, "error": f"pick 1 to {MAX_STUDIES} different studies"}
    by_study = {r["study"]: r for r in rows if r.get("study")}
    missing = [p for p in picks if p not in by_study]
    if missing:
        return {"ok": False, "error": f"no register row for study {', '.join(missing)}"}
    if licensed is not None and any(licensed(by_study[p]) for p in picks):
        return {"ok": False, "error": WITHHELD}
    got = backtest(["read", "study-compare", "--ids", ",".join(picks), "--fill", fill])
    if not got or not got.get("ok"):
        return {"ok": False, "error": (got or {}).get("error") or "the backtest gave no comparison"}
    columns = got.get("columns") or []
    studies = []
    for s in got.get("studies") or []:
        words = register_words(by_study[s["study"]]) if s.get("study") in by_study else {}
        if s.get("comparable") and words.get("holdout_seen"):
            s = drop_seen_holdout(s, columns)
        studies.append({**words, **s})
    studies.sort(key=lambda s: picks.index(s["study"]) if s.get("study") in picks else len(picks))
    kept = _used_columns(columns, [s for s in studies if s.get("comparable")])
    keys = {c["key"] for c in kept}
    studies = [
        {**s, "arms": [{**a, "cells": [c for c in a["cells"] if c["column"] in keys]} for a in s["arms"]]}
        if s.get("comparable") else s
        for s in studies
    ]  # fmt: skip
    return {
        "ok": True,
        "fill": got.get("fill", fill),
        "columns": kept,
        "studies": studies,
        "definitions": list(DEFINITIONS),
    }
