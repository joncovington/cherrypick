"""Studies side by side, window by window: the read behind Compare › studies.

A study can be compared once it has a rows file (`study.rows`, `trades.jsonl`) that belongs to its
result: the header's `inputs` equal `results.json`'s, and each arm's verdict-fill rows in a judged part
number the recorded part's `n`. Only those two files are read from a study's folder.

The columns are the picked studies' judged parts that some arm's verdict read and their reported-only
windows, identical spans merged, in start order, then the whole span of the picks. Each study's arm
gets one cell per column, of one kind:

- `verdict`: the column is the study's own judged part, on the fill its verdict was judged on. Its
  `n`, bars and t are the recorded part's, copied from `results.json`, never recomputed.
- `reading`: every trading session of the column lies inside the spans the arm's rows cover (the
  judged parts its verdict read and the reported windows). Its rows there are judged by the study's
  echoed rule with no split and no coverage floor (the rows hold no counts of unpriced entries), Holm
  kept across the arms read together. Bars only: a reading is never a verdict, and carries no word.
- `empty`, with words saying why: `not replayed here`, `replayed for part of this window` (no figure
  for a partial span), `not read by its verdict`, or the fills the study recorded when another is asked.

On the mid fill every cell is a reading at most. A study judged by the yearly rule has no reading
here yet and is listed as not comparable.

An observation (`cherrypick.core.observationresult`: declared and run, never judged) is read the same
way, with no `verdict` cell ever: its result is held to the observation shape, its rows file may name
no verdict fill and no judged window, and each arm's model-fill rows number its `n`. Every cell of it
is a reading by its echoed reading bars. It echoes its `observation`, and each arm that replays another
study's arm echoes `replays`: that study and arm, whether it is `eligible` to stand in that arm's
"not replayed here" cells (the study is a comparable pick with that arm, both recorded the fill read,
and the two reading rules are equal but for the tail's seed) and why not, the replayed study's
`first_split` read from its own result whether picked or not, and the arm's `last` row date over every
fill. The orchestrator places it (`studycompare`); nothing here moves a cell.

Readings run the tail bar's bootstrap, so they are computed in parallel processes, one per study,
column and fill.

Beside the table the reply carries `detail` (`study.detail`): the cumulative net, derived paired
differences, VIX bands, a declared filter's split, years and each arm's whole span, all readings. Each
arm also carries `baseline` (the arm the others are paired against) and `failed` (the bars its last
read part failed, from the record); a study named in `design_only` echoes `cut_before`.
"""

from __future__ import annotations

import json
import os
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path

from cherrypick.core import calendar as core_cal
from cherrypick.core import observationresult

from . import detail as kit_detail
from . import rule as kit_rule
from .rows import FILE as ROWS_FILE

RESULT_FILE = "results.json"
MAX_STUDIES = 6
FILLS = ("model", "mid")
VERDICT, READING, EMPTY = "verdict", "reading", "empty"
NOT_HERE = "not replayed here"
PARTLY = "replayed for part of this window"
UNREAD = "not read by its verdict"
OBS_JUDGED = "an observation judges no window"


class NotComparable(Exception):
    """A study that cannot be set beside others, and why in words."""


# --------------------------------------------------------------------------- the two files
def _read_result(folder: Path) -> dict:
    path = folder / RESULT_FILE
    if not path.is_file():
        raise NotComparable("no result")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise NotComparable("the result does not read") from None
    if doc.get("smoke"):
        raise NotComparable("a smoke only")
    if "observation" in doc:
        found = observationresult.problems(doc, doc.get("rule"), doc.get("observation"))
        if found:
            raise NotComparable(f"not an observation's shape: {found[0]}")
        return doc
    rule = doc.get("rule")
    if not isinstance(rule, dict) or not isinstance(doc.get("arms"), dict):
        raise NotComparable("no verdict block in the result")
    if rule.get("splits") == kit_rule.YEARLY:
        raise NotComparable("a yearly rule")
    return doc


def _read_rows(folder: Path) -> tuple[dict, list[dict]]:
    path = folder / ROWS_FILE
    if not path.is_file():
        raise NotComparable("no rows file")
    try:
        lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        raise NotComparable("the rows file does not read") from None
    if not lines or "windows" not in lines[0]:
        raise NotComparable("the rows file has no header")
    return lines[0], lines[1:]


def _check_tie(doc: dict, head: dict, rows: list[dict]) -> None:
    """The rows are this result's: the same inputs, and every judged part's verdict-fill count."""
    if head.get("inputs") != doc.get("inputs"):
        raise NotComparable("rows do not match the result")
    if is_observation(doc):
        if "verdict_fill" in head or any(w.get("judged") for w in head["windows"]):
            raise NotComparable(OBS_JUDGED)
        for arm, b in doc["arms"].items():
            if sum(1 for r in rows if (r["fill"], r["arm"]) == ("model", arm)) != b["n"]:
                raise NotComparable("rows do not match the result")
        return
    fill = head.get("verdict_fill")
    for w in head["windows"]:
        if not w.get("judged"):
            continue
        for arm, b in doc["arms"].items():
            parts = b.get("parts") or []
            if w["part"] >= len(parts):
                raise NotComparable("rows do not match the result")
            part = parts[w["part"]]
            want = 0 if part.get("verdict") == kit_rule.NOT_READ else part.get("n")
            have = sum(1 for r in rows if (r["window"], r["fill"], r["arm"]) == (w["key"], fill, arm))
            if have != want:
                raise NotComparable("rows do not match the result")


def is_observation(doc: dict) -> bool:
    """Whether a result is an observation's: it echoes an `observation` block."""
    return "observation" in doc


def load(folder: Path) -> dict:
    """A comparable study's result, header and rows, or NotComparable."""
    doc = _read_result(folder)
    head, rows = _read_rows(folder)
    _check_tie(doc, head, rows)
    head, rows = _on_model(head, rows)
    return {"study": folder.name, "doc": doc, "head": head, "rows": rows}


def _on_model(head: dict, rows: list[dict]) -> tuple[dict, list[dict]]:
    """A study that recorded no model rows, only rows on its own verdict fill under another name
    (items 90, 92, 97, 98 and 127 call it `verdict`), is read on model as that fill. The reply's
    `fills` and `verdict_fill` echo the names the study wrote, so words on another fill name them."""
    name, fills = head.get("verdict_fill"), head.get("fills") or []
    if name is None or name in FILLS or "model" in fills:
        return head, rows
    swap = {name: "model"}
    head = {
        **head,
        "fills": [swap.get(f, f) for f in fills],
        "recorded": {"fills": fills, "verdict_fill": name},
    }
    head["verdict_fill"] = "model"
    return head, [{**r, "fill": swap.get(r["fill"], r["fill"])} for r in rows]


def listing(root: Path) -> list[dict]:
    """Every study folder with a result: whether it can be compared and, if not, why in words."""
    out = []
    for folder in sorted(p for p in Path(root).iterdir() if p.is_dir() and (p / RESULT_FILE).is_file()):
        try:
            load(folder)
            out.append({"study": folder.name, "comparable": True})
        except NotComparable as exc:
            out.append({"study": folder.name, "comparable": False, "why": str(exc)})
    return out


# --------------------------------------------------------------------------- spans
def _sessions(start: str, through: str) -> list[str]:
    d, end, out = date.fromisoformat(start), date.fromisoformat(through), []
    if not core_cal.is_trading_day(d):
        d = core_cal.next_trading_day(d)
    while d <= end:
        out.append(d.isoformat())
        d = core_cal.next_trading_day(d)
    return out


def covers(spans: list[dict], col: dict) -> str:
    """`all` when every trading session of the column lies in one of the spans, `some` when a span
    meets the column, else `none`."""
    meets = [s for s in spans if s["from"] <= col["through"] and s["through"] >= col["from"]]
    if not meets:
        return "none"
    inside = all(
        any(s["from"] <= d <= s["through"] for s in meets) for d in _sessions(col["from"], col["through"])
    )
    return "all" if inside else "some"


def _read_parts(doc: dict, arm: str) -> set[int]:
    return {
        i for i, p in enumerate(doc["arms"][arm].get("parts") or []) if p.get("verdict") != kit_rule.NOT_READ
    }


def _arm_spans(study: dict, arm: str) -> list[dict]:
    """The spans an arm's rows cover: the judged parts its verdict read and the reported windows."""
    read = _read_parts(study["doc"], arm)
    return [w for w in study["head"]["windows"] if not w.get("judged") or w["part"] in read]


def columns(studies: list[dict]) -> list[dict]:
    """The picks' read judged parts and reported windows, identical spans merged, in start order, then
    the whole span of the picks (unless it is one of them already)."""
    spans: dict[tuple[str, str], dict] = {}
    for s in studies:
        for w in s["head"]["windows"]:
            if w.get("judged") and not any(w["part"] in _read_parts(s["doc"], a) for a in s["doc"]["arms"]):
                continue
            col = spans.setdefault((w["from"], w["through"]), {"from": w["from"], "through": w["through"],
                                                               "judged": [], "reported": []})  # fmt: skip
            col["judged" if w.get("judged") else "reported"].append(s["study"])
    cols = [spans[k] for k in sorted(spans)]
    if cols:
        whole = (min(c["from"] for c in cols), max(c["through"] for c in cols))
        if whole not in spans:
            cols.append({"from": whole[0], "through": whole[1], "judged": [], "reported": [], "whole": True})
    return [{"key": f"c{i}", "whole": False, **c} for i, c in enumerate(cols)]


# --------------------------------------------------------------------------- cells
def reading_rule(rule: dict) -> dict:
    """The study's rule for a reading: no split, no coverage floor, Holm kept."""
    out = {k: v for k, v in rule.items() if k not in ("coverage", "holdout_min_n")}
    out["splits"] = []
    return out


def _bars(part: dict) -> dict:
    bars = part.get("bars") or {}
    return {
        k: {"verdict": b.get("verdict"), **({"why": b["why"]} if b.get("why") else {})}
        for k, b in bars.items()
    }


def _figures(rows: list[dict]) -> dict:
    nets = [r["net"] for r in rows]
    return {
        "rows": len(rows),
        "mean_net": round(sum(nets) / len(nets), 2) if nets else None,
        "first": min((r["date"] for r in rows), default=None),
        "last": max((r["date"] for r in rows), default=None),
    }


def _t(part: dict, bar: str):
    b = (part.get("bars") or {}).get(bar) or {}
    return b.get("t")


def _verdict_cell(part: dict, rows: list[dict]) -> dict:
    return {
        "kind": VERDICT,
        "verdict": part.get("verdict"),
        "n": part.get("n"),
        "capital_t": _t(part, "capital"),
        "delta_t": _t(part, "delta"),
        "bars": _bars(part),
        **({"failed": part["failed"]} if part.get("failed") else {}),
        **_figures(rows),
    }


def judge_reading(rule: dict, arms: dict[str, list[dict]]) -> dict[str, dict]:
    """Each arm's reading over its rows: the study's rule with no split, as `rule.evaluate` gives it."""
    block = kit_rule.evaluate(reading_rule(rule), arms)
    out = {}
    for arm, b in block["arms"].items():
        part = b["parts"][0]
        out[arm] = {
            "kind": READING,
            "n": part.get("n"),
            "capital_t": _t(part, "capital"),
            "delta_t": _t(part, "delta"),
            "bars": _bars(part),
            **({"holm_ok": b["holm"]["ok"]} if "holm" in b else {}),
            **_figures(arms[arm]),
        }
    return out


def _empty(words: str) -> dict:
    return {"kind": EMPTY, "words": words}


def _judged_part(study: dict, col: dict) -> dict | None:
    for w in study["head"]["windows"]:
        if w.get("judged") and (w["from"], w["through"]) == (col["from"], col["through"]):
            return w
    return None


def plan(study: dict, cols: list[dict], fill: str) -> tuple[dict, list[tuple]]:
    """A study's cells with every reading left as a job: (cells by arm then column, jobs). A job is
    (arm list, column key, rows by arm); the reading fills its arms' cells."""
    doc, head, rows = study["doc"], study["head"], study["rows"]
    arms = list(doc["arms"])
    cells: dict[str, dict[str, dict]] = {a: {} for a in arms}
    jobs = []
    if (words := kit_detail.fill_only(head, fill)) is not None:
        return {a: {c["key"]: _empty(words) for c in cols} for a in arms}, []
    by_arm = {a: [r for r in rows if r["fill"] == fill and r["arm"] == a] for a in arms}
    for col in cols:
        reads: dict[str, list[dict]] = {}
        for arm in arms:
            in_col = [r for r in by_arm[arm] if col["from"] <= r["date"] <= col["through"]]
            own = _judged_part(study, col)
            if own is not None and fill == head.get("verdict_fill"):
                if own["part"] in _read_parts(doc, arm):
                    cells[arm][col["key"]] = _verdict_cell(doc["arms"][arm]["parts"][own["part"]], in_col)
                else:
                    cells[arm][col["key"]] = _empty(UNREAD)
                continue
            cover = covers(_arm_spans(study, arm), col)
            if cover == "all":
                reads[arm] = in_col
            else:
                cells[arm][col["key"]] = _empty(PARTLY if cover == "some" else NOT_HERE)
        if reads:
            jobs.append((col["key"], reads))
    return cells, jobs


def _run_job(kind: str, rule: dict, reads: dict[str, list[dict]]) -> dict[str, dict]:
    return judge_reading(rule, reads) if kind == "cell" else kit_detail.reading_tails(rule, reads)


def _bars_key(rule: dict) -> dict:
    """A rule as a reading reads it, the tail's seed left out: what a replay's bars must equal."""
    out = reading_rule(rule)
    if isinstance(out.get("tail"), dict):
        out["tail"] = {k: v for k, v in out["tail"].items() if k != "seed"}
    return out


def _first_split(root: Path, study: str) -> str | None:
    """The first split of `study`'s own result, picked or not; None when it has none or cannot be read."""
    try:
        doc = json.loads((Path(root) / study / RESULT_FILE).read_text(encoding="utf-8"))
        splits = (doc.get("rule") or {}).get("splits")
    except (OSError, ValueError, AttributeError):
        return None
    return splits[0] if isinstance(splits, list) and splits and isinstance(splits[0], str) else None


def replays_of(root: Path, study: dict, loaded: dict[str, dict], fill: str) -> dict[str, dict]:
    """Each replaying arm's echo: the arm it replays, whether it may stand in that arm's cells and why
    not, the replayed study's first split and the arm's last row date over every fill."""
    doc, head = study["doc"], study["head"]
    out = {}
    for arm, r in (doc["observation"].get("replays") or {}).items():
        target = loaded.get(r["study"])
        why = None
        if target is None:
            why = f"{r['study']} is not a comparable pick"
        elif r["arm"] not in target["doc"]["arms"]:
            why = f"{r['study']} has no arm {r['arm']}"
        elif fill not in (head.get("fills") or []):
            why = f"this observation did not record the {fill} fill"
        elif fill not in (target["head"].get("fills") or []):
            why = f"{r['study']} did not record the {fill} fill"
        elif _bars_key(doc["rule"]) != _bars_key(target["doc"]["rule"]):
            why = f"its reading bars are not {r['study']}'s"
        out[arm] = {
            "study": r["study"],
            "arm": r["arm"],
            "eligible": why is None,
            "why": why,
            "first_split": _first_split(root, r["study"]),
            "last": max((x["date"] for x in study["rows"] if x["arm"] == arm), default=None),
        }
    return out


def _failed(doc: dict, arm: str) -> list[str]:
    """The bars the last part an arm's verdict read failed, from the record."""
    read = [p for p in doc["arms"][arm].get("parts") or [] if p.get("verdict") != kit_rule.NOT_READ]
    return list(read[-1].get("failed") or []) if read else []


def compare(
    root: Path,
    picks: list[str],
    fill: str = "model",
    *,
    workers: int | None = None,
    design_only: list[str] | None = None,
    parents: dict[str, dict] | None = None,
    vix: dict[str, float] | None = None,
) -> dict:
    """The comparison of `picks` (study folder names under `root`) on `fill`. `design_only` names picks
    read only before their first split; `parents` each picked child's declared parent and filter;
    `vix` Cboe's VIX closes by session (none: the bands and the filter say so)."""
    if fill not in FILLS:
        return {"ok": False, "error": f"fill is one of {', '.join(FILLS)}"}
    if not picks or len(picks) > MAX_STUDIES:
        return {"ok": False, "error": f"pick 1 to {MAX_STUDIES} studies"}
    studies, refused = [], []
    for name in picks:
        folder = Path(root) / name
        if not folder.is_dir():
            refused.append({"study": name, "comparable": False, "why": "no result"})
            continue
        try:
            studies.append(load(folder))
        except NotComparable as exc:
            refused.append({"study": name, "comparable": False, "why": str(exc)})
    cols = columns(studies)
    planned = [plan(s, cols, fill) for s in studies]
    jobs = [
        (i, key, s["doc"]["rule"], reads)
        for i, (s, (_, js)) in enumerate(zip(studies, planned, strict=True))
        for key, reads in js
    ]
    only = set(design_only or ())
    block, tail_jobs = kit_detail.plan(studies, cols, fill, design_only=only, parents=parents or {}, vix=vix)
    every = [("cell", j[2], j[3]) for j in jobs] + [("tail", j[1], j[2]) for j in tail_jobs]
    n = workers if workers is not None else min(len(every), os.cpu_count() or 1)
    if n > 1 and len(every) > 1:
        with ProcessPoolExecutor(max_workers=n) as pool:
            done = list(pool.map(_run_job, *zip(*every, strict=True)))
    else:
        done = [_run_job(*j) for j in every]
    for (i, key, _rule, _reads), got in zip(jobs, done[: len(jobs)], strict=True):
        for arm, cell in got.items():
            planned[i][0][arm][key] = cell
    kit_detail.fill_whole(block, studies, tail_jobs, done[len(jobs) :])
    out_studies = []
    loaded = {s["study"]: s for s in studies}
    for s, (cells, _) in zip(studies, planned, strict=True):
        doc, head = s["doc"], s["head"]
        replays = replays_of(root, s, loaded, fill) if is_observation(doc) else {}
        bases = kit_detail.baselines(s)
        out_studies.append({
            "study": s["study"],
            "comparable": True,
            "verdict_fill": head.get("recorded", head).get("verdict_fill"),
            "fills": head.get("recorded", head).get("fills"),
            "windows": head["windows"],
            "splits": doc["rule"].get("splits") or [],
            **({"cut_before": cut} if (cut := kit_detail.cut_of(s, only)) else {}),
            **({"observation": doc["observation"]} if is_observation(doc) else {}),
            "arms": [
                {
                    "arm": arm,
                    "verdict": doc["arms"][arm].get("verdict"),
                    "why": doc["arms"][arm].get("why"),
                    "baseline": bases[arm] == arm,
                    "failed": _failed(doc, arm),
                    **({"replays": replays[arm]} if arm in replays else {}),
                    "cells": [{"column": c["key"], **cells[arm][c["key"]]} for c in cols],
                }
                for arm in doc["arms"]
            ],
        })  # fmt: skip
    return {"ok": True, "fill": fill, "columns": cols, "studies": out_studies + refused, "detail": block}
