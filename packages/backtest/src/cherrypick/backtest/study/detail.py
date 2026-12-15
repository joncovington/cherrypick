"""The figures under Compare › studies' table: readings over the picks' rows, never a verdict.

`study.compare` builds the table; this module builds the `detail` block beside it from the same loaded
studies and the same fill. Every figure here is a reading, and none carries a verdict word:

- `cumulative`: each arm's running net, one point per trade in date order, in cents, with the study's
  judged windows for the band above the chart.
- `pairs`: derived, never picked. Each arm against its own study's baseline arm (`hold`, else its
  first; an observation has one per study it replays, `baselines`), and each arm name two picks share
  (the later pick less the earlier). Per column, on the
  sessions both sides traded only: their count, the mean difference and the t on the differences.
- `bands`: each arm's trades in MEIC's VIX bands (`study.bands`) by the prior session's Cboe close, a
  band holding up to and including its top as MEIC's loop bands, plus the trades with no prior close,
  so the groups add up to the arm's trades.
- `filters`: where a picked study declares a picked parent and its filter (`PARENT` in its script, sent
  by the orchestrator), the parent's trades split by that filter: kept, set aside and no prior close,
  with Welch's t (`core.stats.welch`) on the two sides' per-session values. The parent's whole span.
- `years`: each arm's mean net and trades by calendar year.
- `whole`: each arm over its own span: trades, trades a year, net a year, the 99th-percentile yearly
  drawdown and the worst trade. The tail figures are the recorded part's, copied from `results.json`,
  when the span is one judged part on the verdict fill; otherwise a reading by the study's rule with no
  split (`compare.reading_rule`).

A pick named in `design_only` (the orchestrator names each study whose holdout was seen) loses every
row dated on or after its first split before anything here is summed, and its study echoes
`cut_before`.

A study's rows for an arm are its judged rows (cut to the parts the verdict read when written) and its
reported-only rows outside every judged window, so a reported window never puts back a day a judged
window held out.
"""

from __future__ import annotations

import bisect
import math
from datetime import date, timedelta

from cherrypick.core.stats import mean_sd, paired_diffs, session_values
from cherrypick.core.stats.welch import welch_t

from . import rule as kit_rule
from .bands import MEIC_BANDS

NO_PRIOR = "no prior close"
NO_VIX = "no Cboe VIX history in the market files"
PAST = "past its design part"
NOT_HERE = "not replayed here"
NO_SESSIONS = "no sessions"
FILTERED = "filtered out"
FEW = "under two shared sessions"
SAME = "the same difference every shared session: no t"
NONE = "no difference on any shared session"
MEASURES = {"prior_vix_close"}


# --------------------------------------------------------------------------- rows
def baseline_of(arms: list[str]) -> str:
    """The arm every other arm of a study is paired against, and the chart shows by default."""
    return "hold" if "hold" in arms else arms[0]


def baselines(study: dict) -> dict[str, str]:
    """Each arm's baseline: the arm it is paired against. A study has one (`baseline_of`). An
    observation has one per study it replays, the arm replaying that study's `hold` (else the group's
    first), and one for its arms that replay nothing, so a replay is never paired across studies."""
    arms = list(study["doc"]["arms"])
    obs = study["doc"].get("observation")
    if not isinstance(obs, dict):
        base = baseline_of(arms)
        return dict.fromkeys(arms, base)
    replays = obs.get("replays") or {}
    groups: dict[str | None, list[str]] = {}
    for a in arms:
        groups.setdefault((replays.get(a) or {}).get("study"), []).append(a)
    out = {}
    for key, group in groups.items():
        if key is None:
            base = baseline_of(group)
        else:
            base = next((a for a in group if replays[a].get("arm") == "hold"), group[0])
        out.update(dict.fromkeys(group, base))
    return out


def cut_of(study: dict, design_only: set[str]) -> str | None:
    """The first split of a study named in `design_only`, or None."""
    if study["study"] not in design_only:
        return None
    splits = study["doc"]["rule"].get("splits") or []
    return splits[0] if splits else None


def arm_rows(study: dict, arm: str, fill: str, cut: str | None) -> list[dict]:
    """The arm's rows on `fill`, in date order: judged rows, and reported rows outside every judged
    window; none on or after `cut`."""
    windows = {w["key"]: w for w in study["head"]["windows"]}
    judged = [w for w in windows.values() if w.get("judged")]
    out = []
    for r in study["rows"]:
        if r["fill"] != fill or r["arm"] != arm:
            continue
        w = windows.get(r["window"])
        if w is None:
            continue
        if not w.get("judged") and any(j["from"] <= r["date"] <= j["through"] for j in judged):
            continue
        if cut is not None and r["date"] >= cut:
            continue
        out.append(r)
    return sorted(out, key=lambda r: r["date"])


def _mean(rows: list[dict]) -> float | None:
    return round(sum(r["net"] for r in rows) / len(rows), 2) if rows else None


def _spans(study: dict, cut: str | None) -> list[dict]:
    """The study's windows, each ending before `cut`; a window starting on or after it is gone."""
    out = []
    for w in study["head"]["windows"]:
        if cut is not None and w["from"] >= cut:
            continue
        through = w["through"] if cut is None or w["through"] < cut else _day_before(cut)
        out.append({"from": w["from"], "through": through, "judged": bool(w.get("judged"))})
    return out


def _day_before(day: str) -> str:
    return (date.fromisoformat(day) - timedelta(days=1)).isoformat()


def fill_only(head: dict, fill: str) -> str | None:
    """The words for a study that recorded no rows on `fill`, or None when it recorded them."""
    if fill in head.get("fills", []):
        return None
    fills = head.get("recorded", head).get("fills") or ["no"]
    return f"this study recorded the {' and '.join(fills)} fill only"


def _empty_words(study: dict, cut: str | None, start: str, end: str, fill: str) -> str:
    """Why a study has no rows from `start` through `end` on `fill`. A span reaching `cut` is past
    the design part, as the table blanks every column reaching a seen holdout's first split."""
    if (words := fill_only(study["head"], fill)) is not None:
        return words
    if cut is not None and end >= cut:
        return PAST
    if not any(w["from"] <= end and w["through"] >= start for w in study["head"]["windows"]):
        return NOT_HERE
    return NO_SESSIONS


# --------------------------------------------------------------------------- VIX
def prior_closes(series: dict[str, float], sessions: set[str]) -> dict[str, float | None]:
    """Each session's last VIX close strictly before it (`volindex.before(series, s, 1)`), by bisection
    over the sorted dates: what was known at an entry that day."""
    days = sorted(series)
    out: dict[str, float | None] = {}
    for s in sessions:
        i = bisect.bisect_left(days, s)
        out[s] = series[days[i - 1]] if i > 0 else None
    return out


def band_of(v: float) -> str:
    for name, top in MEIC_BANDS:
        if v <= top:
            return name
    return MEIC_BANDS[-1][0]


def _excluded_bands(parent: dict | None) -> set[str]:
    """Bands a study's own filter keeps none of: every band whose top is at or below `above`."""
    f = (parent or {}).get("filter") or {}
    if f.get("measure") != "prior_vix_close" or not isinstance(f.get("above"), (int, float)):
        return set()
    return {name for name, top in MEIC_BANDS if top <= f["above"]}


# --------------------------------------------------------------------------- figures
def pair_cell(rows_a: list[dict], rows_b: list[dict]) -> dict:
    """`a` less `b` on the sessions both traded: count, mean difference and t, or words."""
    shared, diffs = paired_diffs(
        session_values(rows_a, session_key="date", value_key="net"),
        session_values(rows_b, session_key="date", value_key="net"),
        fill=None,
    )
    if len(shared) < 2:
        return {"sessions": len(shared), "words": FEW}
    mean, sd = mean_sd(diffs)
    if all(d == 0 for d in diffs):
        return {"sessions": len(shared), "words": NONE}
    if not sd:
        return {"sessions": len(shared), "mean_diff": round(mean, 2), "words": SAME}
    return {
        "sessions": len(shared),
        "mean_diff": round(mean, 2),
        "t": round(mean / (sd / math.sqrt(len(diffs))), 2),
    }


def filter_split(rows: list[dict], prior: dict[str, float | None], above: float) -> dict:
    """The parent's rows split by a prior-close filter: kept above `above`, set aside at or below, and
    the rows with no prior close counted in neither. Welch's t on the sides' per-session values."""
    kept = [r for r in rows if prior.get(r["date"]) is not None and prior[r["date"]] > above]
    aside = [r for r in rows if prior.get(r["date"]) is not None and prior[r["date"]] <= above]
    none = [r for r in rows if prior.get(r["date"]) is None]
    w = welch_t(
        list(session_values(kept, session_key="date", value_key="net").values()),
        list(session_values(aside, session_key="date", value_key="net").values()),
    )
    mk, ma = _mean(kept), _mean(aside)
    return {
        "kept": {"n": len(kept), "mean_net": mk},
        "set_aside": {"n": len(aside), "mean_net": ma},
        "no_prior": {"n": len(none)},
        "diff": round(mk - ma, 2) if mk is not None and ma is not None else None,
        "t": round(w["t"], 2) if w["t"] is not None else None,
        "df": round(w["df"], 1) if w["df"] is not None else None,
    }


def tail_figures(part: dict) -> dict:
    """The tail bar's trades a year, net a year and p99 yearly drawdown, or its words."""
    tail = (part.get("bars") or {}).get("tail") or {}
    if tail.get("year_net") is None:
        return {"words": tail.get("why") or "no tail figure"}
    return {
        "per_year": tail.get("per_year"),
        "year_net": round(tail["year_net"], 2),
        "drawdown_p99_year": round(tail["drawdown_p99_year"], 2),
    }


def reading_tails(rule: dict, arms: dict[str, list[dict]]) -> dict[str, dict]:
    """Each arm's tail figures read over its rows by the study's rule with no split: a process job."""
    from .compare import reading_rule

    block = kit_rule.evaluate(reading_rule(rule), arms)
    return {arm: tail_figures(b["parts"][0]) for arm, b in block["arms"].items()}


def _recorded_part(study: dict, rows: list[dict], fill: str) -> dict | None:
    """The recorded part an arm's rows are wholly, on the verdict fill, or None."""
    if not rows or fill != study["head"].get("verdict_fill"):
        return None
    for w in study["head"]["windows"]:
        if w.get("judged") and all(r["window"] == w["key"] for r in rows):
            return w
    return None


# --------------------------------------------------------------------------- the block
def plan(
    studies: list[dict],
    cols: list[dict],
    fill: str,
    *,
    design_only: set[str],
    parents: dict[str, dict],
    vix: dict[str, float] | None,
) -> tuple[dict, list[tuple]]:
    """The detail block with each whole-span reading left as a job: (block, jobs). A job is
    (study index, rule, rows by arm); its tails fill `whole`'s rows for those arms."""
    loaded = {s["study"]: s for s in studies}
    cuts = {s["study"]: cut_of(s, design_only) for s in studies}
    rows = {
        (s["study"], a): arm_rows(s, a, fill, cuts[s["study"]]) if fill in s["head"].get("fills", []) else []
        for s in studies
        for a in s["doc"]["arms"]
    }
    every = [r for rs in rows.values() for r in rs]
    prior = prior_closes(vix, {r["date"] for r in every}) if vix else {}

    cumulative = []
    for s in studies:
        spans = [w for w in _spans(s, cuts[s["study"]]) if w["judged"]]
        for a in s["doc"]["arms"]:
            run, points = 0, []
            for r in rows[(s["study"], a)]:
                run += round(r["net"] * 100)
                points.append([r["date"], run])
            entry = {"study": s["study"], "arm": a, "points": points, "judged": spans}
            if (words := fill_only(s["head"], fill)) is not None:
                entry["words"] = words
            cumulative.append(entry)

    def pair(a_key: tuple[str, str], b_key: tuple[str, str], kind: str) -> dict:
        cells = []
        for c in cols:
            ra = [r for r in rows[a_key] if c["from"] <= r["date"] <= c["through"]]
            rb = [r for r in rows[b_key] if c["from"] <= r["date"] <= c["through"]]
            reach = [k for k in (a_key, b_key) if (cut := cuts[k[0]]) is not None and c["through"] >= cut]
            gone = [k for k, rs in ((a_key, ra), (b_key, rb)) if not rs]
            if reach or gone:
                s = loaded[(reach or gone)[0][0]]
                words = _empty_words(s, cuts[s["study"]], c["from"], c["through"], fill)
                cells.append({"column": c["key"], "words": words})
                continue
            cells.append({"column": c["key"], **pair_cell(ra, rb)})
        a, b = {"study": a_key[0], "arm": a_key[1]}, {"study": b_key[0], "arm": b_key[1]}
        return {"kind": kind, "a": a, "b": b, "cells": cells}

    pairs = []
    for s in studies:
        bases = baselines(s)
        pairs += [pair((s["study"], a), (s["study"], b), "within") for a, b in bases.items() if a != b]
    for i, early in enumerate(studies):
        for late in studies[i + 1 :]:
            for a in late["doc"]["arms"]:
                if a in early["doc"]["arms"]:
                    pairs.append(pair((late["study"], a), (early["study"], a), "across"))

    bands = {"bands": [{"name": n, "top": None if math.isinf(t) else t} for n, t in MEIC_BANDS], "arms": []}
    if not vix:
        bands["words"] = NO_VIX
    else:
        for s in studies:
            out_of = _excluded_bands(parents.get(s["study"]))
            only = fill_only(s["head"], fill)
            for a in s["doc"]["arms"]:
                rs = rows[(s["study"], a)]
                groups = []
                for name, _top in [*MEIC_BANDS, (NO_PRIOR, None)]:
                    if name == NO_PRIOR:
                        got = [r for r in rs if prior.get(r["date"]) is None]
                    else:
                        got = [
                            r
                            for r in rs
                            if prior.get(r["date"]) is not None and band_of(prior[r["date"]]) == name
                        ]
                    if got:
                        groups.append({"band": name, "n": len(got), "mean_net": _mean(got)})
                    else:
                        why = only or (FILTERED if name in out_of else NO_SESSIONS)
                        groups.append({"band": name, "n": 0, "words": why})
                bands["arms"].append({"study": s["study"], "arm": a, "groups": groups})

    filters = []
    for child, decl in parents.items():
        parent = decl.get("study")
        if child not in loaded or parent not in loaded:
            continue
        f = decl.get("filter") or {}
        entry = {"child": child, "parent": parent, "words": decl.get("words") or "", "arms": []}
        if f.get("measure") not in MEASURES or not isinstance(f.get("above"), (int, float)):
            entry["note"] = "a filter this page cannot split by"
        elif (words := fill_only(loaded[parent]["head"], fill)) is not None:
            entry["note"] = words
        elif not vix:
            entry["note"] = NO_VIX
        else:
            for a in loaded[parent]["doc"]["arms"]:
                entry["arms"].append({"arm": a, **filter_split(rows[(parent, a)], prior, float(f["above"]))})
        filters.append(entry)

    first = min((r["date"] for r in every), default=None)
    last = max((r["date"] for r in every), default=None)
    year_list = list(range(int(first[:4]), int(last[:4]) + 1)) if first else []
    years = {"years": year_list, "arms": []}
    for s in studies:
        for a in s["doc"]["arms"]:
            cells = []
            for y in year_list:
                got = [r for r in rows[(s["study"], a)] if r["date"][:4] == str(y)]
                if got:
                    cells.append({"year": y, "n": len(got), "mean_net": _mean(got)})
                else:
                    why = _empty_words(s, cuts[s["study"]], f"{y}-01-01", f"{y}-12-31", fill)
                    cells.append({"year": y, "words": why})
            years["arms"].append({"study": s["study"], "arm": a, "cells": cells})

    whole, jobs = [], []
    for i, s in enumerate(studies):
        reads = {}
        for a in s["doc"]["arms"]:
            rs = rows[(s["study"], a)]
            row = {"study": s["study"], "arm": a, "trades": len(rs)}
            if not rs:
                whole.append({**row, "words": fill_only(s["head"], fill) or NOT_HERE})
                continue
            row.update(
                {
                    "from": rs[0]["date"],
                    "through": rs[-1]["date"],
                    "worst": round(min(r["net"] for r in rs), 2),
                }
            )
            own = _recorded_part(s, rs, fill)
            if own is not None and own["part"] in {
                j
                for j, p in enumerate(s["doc"]["arms"][a].get("parts") or [])
                if p.get("verdict") != kit_rule.NOT_READ
            }:
                row.update({"source": "record", **tail_figures(s["doc"]["arms"][a]["parts"][own["part"]])})
            else:
                row["source"] = "reading"
                reads[a] = rs
            whole.append(row)
        if reads:
            jobs.append((i, s["doc"]["rule"], reads))

    block = {"cumulative": cumulative, "pairs": pairs, "bands": bands, "filters": filters, "years": years,
             "whole": whole}  # fmt: skip
    return block, jobs


def fill_whole(block: dict, studies: list[dict], jobs: list[tuple], done: list[dict]) -> None:
    """Each whole-span reading's tails into its rows."""
    for (i, _rule, _reads), tails in zip(jobs, done, strict=True):
        name = studies[i]["study"]
        for row in block["whole"]:
            if row["study"] == name and row["arm"] in tails:
                row.update(tails[row["arm"]])
