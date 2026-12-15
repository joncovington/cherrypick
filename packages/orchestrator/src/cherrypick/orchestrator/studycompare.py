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
  shows. The backtest is asked to cut such a study before its first split (`--design-only`) for the
  figures under the table, which are sums over rows and cannot be cut afterwards; a reply that does not
  echo that cut (`cut_before`) has every figure of that study under the table replaced by words, and
  every pair and filter naming it dropped.

An observation (a study declared and run, never judged; the backtest echoes its `observation`) is placed
here, after the holdout drop:

- **A holdout stays shut to it, seen or not.** An observation with an arm that replays a study with a
  row on or after that study's first split (or no first split to judge by) is withheld whole: not
  comparable, its figures under the table replaced by words, and its name taken out of every column.
  An unread holdout is never spent by a replay.
- **A replay fills only "not replayed here".** An arm the backtest marks `eligible` moves under the arm
  it replays when, in every column where it has a reading, that arm's cell says exactly "not replayed
  here": those cells take the reading with `via` naming the observation, and the arm leaves the
  observation's rows. Otherwise the arm stays whole in its own group; a cell is never shown twice.
- Each column names the observations with a reading in it (`observed`), and the two verdict facts leave
  observations out.

It also sends each pick's declared parent and filter (`PARENT`, a literal in the study's first script,
read by parsing and never imported) so the backtest can split the parent by it, and counts three facts
from the record and the table (`facts`), each with its rule as constant text.
"""

from __future__ import annotations

import ast
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

MAX_STUDIES = 6
FILLS = ("model", "mid")
WITHHELD = "withheld: these studies' figures come from the vendor's licensed data"
SEEN_HOLDOUT = "past its design part: its holdout was seen"
NOT_HERE = "not replayed here"
OBS_WITHHELD = "withheld: it replays a study past that study's design part"
NO_VERDICT_HERE = "no recorded verdict"

#: What the page's definitions say: constant text, never generated.
DEFINITIONS = (
    {"term": "Capital bar",
     "text": "Net return on the buying power held beats the bill rate, by a one-sided t of at least the "
             "study's bar."},
    {"term": "Tail bar",
     "text": "A bad year is earned back within the declared time: the 99th-percentile yearly drawdown of "
             "resampled years is smaller than two years of mean net for a study declared from item 147 on, "
             "and one year for a study declared before it."},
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
    {"term": "Paired difference",
     "text": "One arm's net less another's on the sessions both traded, each session's trades summed; "
             "the mean of those differences and its t. Pairs are derived: each arm against its own "
             "study's hold, and the same arm in two studies."},
    {"term": "Welch t",
     "text": "The difference between two groups' mean session net over its standard error, each group's "
             "spread taken on its own: what a declared filter's kept sessions show against the ones it "
             "set aside."},
    {"term": "VIX band",
     "text": "MEIC's bands on the prior session's Cboe VIX close, each band holding up to and including "
             "its top: low to 18, elevated to 25, high to 35, crisis above."},
    {"term": "p99 yearly drawdown",
     "text": "The 99th-percentile drawdown over a year of trades, from resampling the arm's own trades in "
             "time order: the tail bar's figure, beside a year's net at the same pace."},
)  # fmt: skip

#: The facts above the chart: what is counted, and the rule, as constant text.
FACT_RULES = {
    "passed": ("arms passed on their recorded verdict",
               "recorded verdicts that read pass, over every arm of the comparable picks; observations have "
               "none and are left out"),
    "cleared": ("readings clear all three bars",
                "reading cells in the table where every bar that applies passes and Holm did not refuse, "
                "over every reading cell, observations' cells included"),
    "delta_only": ("verdicts missed on the delta bar alone",
                   "recorded fails whose only failing bar is Δ, over every arm of the comparable picks; "
                   "observations have none and are left out"),
}  # fmt: skip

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


def read_parent(script: Path) -> dict | None:
    """The script's `PARENT` literal (the study it filters, and the filter), checked; None when it
    declares none or it is not a literal of that shape."""
    try:
        tree = ast.parse(Path(script).read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError):
        return None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "PARENT" for t in node.targets
        ):
            try:
                got = ast.literal_eval(node.value)
            except ValueError:
                return None
            f = got.get("filter") if isinstance(got, dict) else None
            if (
                not isinstance(got.get("study"), str)
                or not isinstance(f, dict)
                or not isinstance(f.get("measure"), str)
                or type(f.get("above")) not in (int, float)
                or not isinstance(got.get("words", ""), str)
            ):
                return None
            return {"study": got["study"], "filter": {"measure": f["measure"], "above": f["above"]},
                    "words": got.get("words", "")}  # fmt: skip
    return None


def guard_detail(detail: dict, study: str, words: str = SEEN_HOLDOUT) -> dict:
    """The detail block with every figure of `study` replaced by `words`, and every pair and filter
    naming it dropped: what a seen holdout's study shows when the backtest did not echo its cut, and
    what a withheld observation shows."""

    def mine(x: dict) -> bool:
        return x.get("study") == study

    def blank(x: dict) -> dict:
        return {"study": x["study"], "arm": x["arm"], "words": words}

    bands = detail.get("bands") or {}
    years = detail.get("years") or {}
    return {
        **detail,
        "cumulative": [blank(x) if mine(x) else x for x in detail.get("cumulative") or []],
        "pairs": [p for p in detail.get("pairs") or [] if study not in (p["a"]["study"], p["b"]["study"])],
        "bands": {**bands, "arms": [blank(x) if mine(x) else x for x in bands.get("arms") or []]},
        "filters": [f for f in detail.get("filters") or [] if study not in (f.get("child"), f.get("parent"))],
        "years": {**years, "arms": [blank(x) if mine(x) else x for x in years.get("arms") or []]},
        "whole": [blank(x) if mine(x) else x for x in detail.get("whole") or []],
    }


def is_observation(study: dict) -> bool:
    return isinstance(study.get("observation"), dict)


def facts(studies: list[dict]) -> list[dict]:
    """The three counted facts: each a count, what it is out of, its words and its rule. The two
    verdict facts run over the arms of picks that are not observations; with none, they say so."""
    shown = [a for s in studies if s.get("comparable") for a in s.get("arms") or []]
    readings = [c for a in shown for c in a.get("cells") or [] if c.get("kind") == "reading"]
    judged = [s for s in studies if s.get("comparable") and not is_observation(s)]
    arms = [a for s in judged for a in s.get("arms") or []]

    def cleared(c: dict) -> bool:
        bars = [b for b in (c.get("bars") or {}).values() if b.get("verdict") != "not applicable"]
        return bool(bars) and all(b.get("verdict") == "pass" for b in bars) and c.get("holm_ok") is not False

    counts = {
        "passed": (sum(a.get("verdict") == "pass" for a in arms), len(arms)),
        "cleared": (sum(cleared(c) for c in readings), len(readings)),
        "delta_only": (
            sum(a.get("verdict") == "fail" and a.get("failed") == ["delta"] for a in arms),
            len(arms),
        ),
    }
    out = []
    for k, (n, of) in counts.items():
        none = k != "cleared" and not judged
        out.append(
            {
                "key": k,
                "count": None if none else n,
                "of": None if none else of,
                "words": NO_VERDICT_HERE if none else FACT_RULES[k][0],
                "rule": FACT_RULES[k][1],
            }
        )
    return out


def withholds(study: dict) -> bool:
    """Whether an observation replays a study with a row on or after that study's first split, or with
    no first split to judge by; whether that study's holdout was seen does not matter."""
    for a in study.get("arms") or []:
        r = a.get("replays")
        if not r:
            continue
        first, last = r.get("first_split"), r.get("last")
        if first is None or (last is not None and last >= first):
            return True
    return False


def place_replays(studies: list[dict]) -> list[dict]:
    """Each eligible replaying arm under the arm it replays, where every column it reads is that arm's
    "not replayed here"; its cells carry `via`. Otherwise the arm stays whole in its observation's rows."""
    out = [
        dict(s, arms=[dict(a, cells=list(a.get("cells") or [])) for a in s.get("arms") or []])
        if s.get("comparable")
        else s
        for s in studies
    ]
    targets = {
        (s["study"], a["arm"]): a
        for s in out
        if s.get("comparable") and not is_observation(s)
        for a in s["arms"]
    }
    for s in out:
        if not (s.get("comparable") and is_observation(s)):
            continue
        keep = []
        for a in s["arms"]:
            r = a.get("replays") or {}
            target = targets.get((r.get("study"), r.get("arm"))) if r.get("eligible") else None
            reads = [c for c in a["cells"] if c.get("kind") == "reading"]
            if target is None or not reads:
                keep.append(a)
                continue
            theirs = {c["column"]: c for c in target["cells"]}
            if not all(
                (t := theirs.get(c["column"])) and t.get("kind") == "empty" and t.get("words") == NOT_HERE
                for c in reads
            ):
                keep.append(a)
                continue
            mine = {c["column"]: c for c in reads}
            target["cells"] = [
                {**mine[c["column"]], "via": s["study"]} if c["column"] in mine else c
                for c in target["cells"]
            ]
        s["arms"] = keep
    return out


def observed(columns: list[dict], studies: list[dict]) -> list[dict]:
    """Each column with `observed`: the picked observations with a reading in it, in pick order."""
    names = [s["study"] for s in studies if s.get("comparable") and is_observation(s)]
    seen: dict[str, set[str]] = {c["key"]: set() for c in columns}
    for s in studies:
        for a in s.get("arms") or []:
            for c in a.get("cells") or []:
                if c.get("kind") != "reading" or c["column"] not in seen:
                    continue
                if c.get("via"):
                    seen[c["column"]].add(c["via"])
                elif s["study"] in names:
                    seen[c["column"]].add(s["study"])
    return [{**c, "observed": [n for n in names if n in seen[c["key"]]]} for c in columns]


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
    parent_of: Callable[[dict], dict | None] | None = None,
) -> dict:
    """The comparison of `picks` on `fill`. `rows` are the studies board's rows; `licensed(row)` is
    given while the results gate is closed and says whether a study's figures are licensed;
    `parent_of(row)` gives a study's declared parent and filter, or None."""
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
    argv = ["read", "study-compare", "--ids", ",".join(picks), "--fill", fill]
    seen = [p for p in picks if by_study[p].get("holdout_seen")]
    if seen:
        argv += ["--design-only", ",".join(seen)]
    parents = {p: d for p in picks if parent_of is not None and (d := parent_of(by_study[p])) is not None}
    if parents:
        argv += ["--parents", json.dumps(parents, sort_keys=True)]
    got = backtest(argv)
    if not got or not got.get("ok"):
        return {"ok": False, "error": (got or {}).get("error") or "the backtest gave no comparison"}
    columns = got.get("columns") or []
    detail = got.get("detail") or {}
    studies = []
    for s in got.get("studies") or []:
        words = register_words(by_study[s["study"]]) if s.get("study") in by_study else {}
        if s.get("comparable") and words.get("holdout_seen"):
            first = (s.get("splits") or [None])[0]
            if s.get("cut_before") != first:
                detail = guard_detail(detail, s["study"])
            s = drop_seen_holdout(s, columns)
        if s.get("comparable") and is_observation(s) and withholds(s):
            detail = guard_detail(detail, s["study"], OBS_WITHHELD)
            gone = s["study"]
            columns = [{**c, "reported": [x for x in c.get("reported") or [] if x != gone]} for c in columns]
            s = {"study": gone, "comparable": False, "why": OBS_WITHHELD}
        studies.append({**words, **s})
    studies.sort(key=lambda s: picks.index(s["study"]) if s.get("study") in picks else len(picks))
    studies = place_replays(studies)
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
        "columns": observed(kept, studies),
        "studies": studies,
        "facts": facts(studies),
        "detail": detail,
        "definitions": list(DEFINITIONS),
    }
