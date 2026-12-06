"""The random-entry placebo (#1730): does a signal-entered arm beat the same trade entered at a time
that has nothing to do with the signal? Pure: the caller replays; this plans the placebo and reads it.

- **Which arms take one** (`is_signal`): an entry that waits for something, an opening-range break or
  a trigger that is not a fixed time. A fixed-time arm is its own placebo.
- **The placebo** (`plan`, `arms_for`): every session gets `RULE["draws"]` copies of the arm's
  structure (`placebo_arm`: its legs, gates, size, limits and exit kept, only the entry replaced),
  each entered at a fixed minute drawn from the arm's own entry minutes in the same part. Every
  session draws, never only the ones the signal fired on, so the control knows nothing of the day
  the signal saw. One generator, consumed arm by arm in the caller's order and then session by
  session, so a seed reproduces the draws.
- **The filtered control** (#1792; `filters_of`, `filtered_arm`): for an intraday signal trigger with
  `only_when` filters, the same drawn minutes entered only where every filter holds on the last bar
  completed by the minute (a fixed time kept inside the filters, `core.entrychecks`), so an edge that
  lives in the filters alone (being in an uptrend) beats the plain control and not this one. It is its
  own stream (`<arm>~fNN`), replayed by a step of its own into its own file (`.filtered-placebo.json`,
  `filtered=True` throughout), and answers beside the plain one, never in its place. A daily trigger
  has none.
- **The answer** (`answer`): the arm's trades against its placebo's per-session means (Welch). Yes
  when the arm's mean net is above the placebo's at t >= `t_bar` and above it in each half of the
  run; no otherwise; too few under the floor on trades or sessions. One part only: a held-out part
  is the declared test's to read, never this.

Item 90's control (`packages/backtest/scripts/signal_entries_item90.py`) is the reference:
`tests/test_placebo.py` holds these functions to its own on its own arms. Items 90 and 97 keep their
copies, since editing a finished study's script marks its result stale (`orchestrator.studyversion`).
"""

from __future__ import annotations

import copy
import math
import random
import re
import statistics
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, NamedTuple

from . import exitgrid, splitrule

#: The draws, the seed and the floors, fixed once for every run card and library screen.
RULE = {"draws": 20, "seed": 1730, "t_bar": 2.0, "min_trades": 30, "min_sessions": 20}
#: A placebo arm's name is its arm's, then this, then the draw: `<arm>~p03`; a filtered control's, `~f`.
PLACEBO = "~p"
FILTERED = "~f"
YES, NO, TOO_FEW, NOT_RUN = "yes", "no", "too few", "not run"
QUESTION = "beats a random entry time?"
QUESTION_FILTERED = "beats a random entry time inside its filters?"
#: A placebo's own file, beside the result it reads: `<result>.placebo.json`, written once; a filtered
#: control's, `<result>.filtered-placebo.json`.
KIND = "placebo"
SUFFIX = ".placebo.json"
KIND_FILTERED = "filtered-placebo"
SUFFIX_FILTERED = ".filtered-placebo.json"


class Control(NamedTuple):
    """One random-entry control's names: its stream mark, its file's kind and suffix, its question."""

    mark: str
    kind: str
    suffix: str
    question: str


#: The plain control and the filtered one, by `filtered`.
CONTROLS = {
    False: Control(PLACEBO, KIND, SUFFIX, QUESTION),
    True: Control(FILTERED, KIND_FILTERED, SUFFIX_FILTERED, QUESTION_FILTERED),
}
_MARKED = re.compile("(" + "|".join(re.escape(c.mark) for c in CONTROLS.values()) + r")\d+$")


def is_signal(arm: Mapping[str, Any]) -> bool:
    """Whether `arm` enters on a signal: an opening-range break, or a trigger that is not a fixed time."""
    entry = arm.get("entry") or {}
    if entry.get("kind") == "orb":
        return True
    return entry.get("kind") == "trigger" and "at" not in (entry.get("trigger") or {})


def filters_of(arm: Mapping[str, Any]) -> list[dict] | None:
    """The `only_when` filters an intraday signal trigger keeps, or None: no filters, a daily trigger, or
    an entry that is no signal trigger has no filtered control."""
    entry = arm.get("entry") or {}
    trigger = entry.get("trigger") or {}
    if entry.get("kind") != "trigger" or "signal" not in trigger or trigger.get("daily"):
        return None
    return list(trigger["signal"].get("only_when") or []) or None


def hhmm(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def placebo_arm(arm: Mapping[str, Any], draw: int, minute: int) -> dict[str, Any]:
    """`arm`'s structure entered at a fixed `minute`: its legs, gates, size, limits and exit kept, its
    trigger replaced by a one-minute time entry. Named `<arm>~pNN`, the same name every session."""
    p = copy.deepcopy(dict(arm))
    p["name"] = f"{arm['name']}{PLACEBO}{draw:02d}"
    p["entry"] = {"kind": "time", "at": hhmm(minute), "window": 1}
    return p


def filtered_arm(arm: Mapping[str, Any], draw: int, minute: int) -> dict[str, Any]:
    """`arm`'s structure entered at a fixed `minute` only where its trigger's filters hold: a fixed time
    kept inside them, on the arm's own bar width (and volume). Named `<arm>~fNN`, the same every session."""
    p = copy.deepcopy(dict(arm))
    p["name"] = f"{arm['name']}{FILTERED}{draw:02d}"
    entry = p["entry"]
    p["entry"] = {
        "kind": "trigger",
        "trigger": {"at": hhmm(minute), "within": 1, "only_when": filters_of(p)},
        **{k: entry[k] for k in ("bar_minutes", "volume") if k in entry},
    }
    return p


def base_arm(name: str) -> str:
    """The arm a control's stream (`<arm>~pNN`, `<arm>~fNN`) stands for; any other name is its own."""
    return _MARKED.sub("", name)


def part_of(day: str, split: str | None) -> str:
    """The part `day` falls in (`splitrule.is_design`): "design" before the split, or with none."""
    return "design" if splitrule.is_design(day, split) else "holdout"


def draw_minutes(
    sessions: list[str],
    minutes_by_part: dict[str, list[int]],
    split: str | None,
    draws: int,
    rng: random.Random,
) -> dict[str, list[int]]:
    """Each session's `draws` entry minutes, drawn with replacement from its part's arm entry minutes.
    A part where the arm never entered draws nothing."""
    out: dict[str, list[int]] = {}
    for s in sessions:
        pool = minutes_by_part.get(part_of(s, split)) or []
        out[s] = [rng.choice(pool) for _ in range(draws)] if pool else []
    return out


def plan(
    trades: Mapping[str, list[Mapping[str, Any]]],
    sessions: list[str],
    *,
    draws: int = RULE["draws"],
    seed: int = RULE["seed"],
    split: str | None = None,
) -> dict[str, dict[str, list[int]]]:
    """Each arm's draws by session (`{arm: {session: [minute, ...]}}`), from its own trades' entry
    minutes in each part. `trades` is in the order the draws are made: the caller's arm order."""
    rng = random.Random(seed)
    out: dict[str, dict[str, list[int]]] = {}
    for name, ts in trades.items():
        pool: dict[str, list[int]] = {}
        for t in ts:
            if t.get("entry_minute") is not None:  # a trade written before the minute was kept draws nothing
                pool.setdefault(part_of(t["session"], split), []).append(t["entry_minute"])
        out[name] = draw_minutes(sessions, {k: sorted(v) for k, v in pool.items()}, split, draws, rng)
    return out


def arms_for(
    session: str,
    arms: Mapping[str, Mapping[str, Any]],
    drawn: Mapping[str, Mapping[str, list[int]]],
    *,
    filtered: bool = False,
) -> dict[str, dict[str, Any]]:
    """The placebo arms to replay on `session`, by name: each arm's draws for it. Draw N of an arm is
    one stream, `<arm>~pNN` every session, so the arm's own limits (`max_open`, `every_days`) carry
    from session to session as they do for the arm, and a structure held overnight keeps its arm. With
    `filtered`, the filtered control's streams (`<arm>~fNN`) on the same draws, for the arms with filters."""
    make = filtered_arm if filtered else placebo_arm
    todays: dict[str, dict[str, Any]] = {}
    for name, arm in arms.items():
        if filtered and filters_of(arm) is None:
            continue
        for i, minute in enumerate((drawn.get(name) or {}).get(session) or []):
            p = make(arm, i + 1, minute)
            todays[p["name"]] = p
    return todays


def rows(trades: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Each trade as the answer reads it: its entry session, its net after fees and slippage, and its
    stream (the arm's name; a placebo draw's own)."""
    return [{"date": str(t["session"])[:10], "net": exitgrid._net(t), "stream": t.get("arm")} for t in trades]


def per_session(rows: list[dict]) -> list[dict]:
    """The arm's rows pooled per session: one row a session, its trades' net added up."""
    by: dict[str, float] = {}
    for r in rows:
        by[r["date"]] = by.get(r["date"], 0.0) + r["net"]
    return [{"date": d, "net": v} for d, v in sorted(by.items())]


def per_session_means(rows: list[dict]) -> list[dict]:
    """Placebo rows pooled per session: each stream's net that session added up, then the mean over
    the streams that traded. A row without a stream is one of its own, as item 90 reads its draws."""
    by: dict[str, dict[Any, float]] = {}
    for i, r in enumerate(rows):
        streams = by.setdefault(r["date"], {})
        key = r.get("stream", i)
        streams[key] = streams.get(key, 0.0) + r["net"]
    return [{"date": d, "net": statistics.fmean(v.values())} for d, v in sorted(by.items())]


def welch(a: list[float], b: list[float]) -> dict:
    """Mean of `a` less mean of `b`, with Welch's t and its one-sided p (normal tail)."""
    if len(a) < 2 or len(b) < 2:
        return {"n": len(a), "n_control": len(b), "diff": None, "t": None, "p": None}
    ma, mb = statistics.fmean(a), statistics.fmean(b)
    se = math.sqrt(statistics.variance(a) / len(a) + statistics.variance(b) / len(b))
    t = (ma - mb) / se if se > 0 else None
    p = 0.5 * math.erfc(t / math.sqrt(2)) if t is not None else None
    return {"n": len(a), "n_control": len(b), "mean": ma, "control_mean": mb, "diff": ma - mb, "t": t, "p": p}


def answer(
    arm_rows: list[dict], placebo_rows: list[dict], rule: Mapping[str, Any] = RULE, question: str = QUESTION
) -> dict:
    """The arm's trades (`rows`) against its placebo's trades, both pooled per session: the whole run,
    each half of its sessions, and the plain answer (`YES`, `NO` or `TOO_FEW`) with why. The floor
    counts the arm's trades and its sessions."""
    trades = len(arm_rows)
    arm_rows = per_session(arm_rows)
    means = per_session_means(placebo_rows)
    whole = welch([r["net"] for r in arm_rows], [r["net"] for r in means])
    days = sorted({r["date"] for r in arm_rows} | {r["date"] for r in means})
    cut = days[len(days) // 2] if days else ""

    def half(lo: bool) -> dict:
        return welch(
            [r["net"] for r in arm_rows if (r["date"] < cut) == lo],
            [r["net"] for r in means if (r["date"] < cut) == lo],
        )

    out = {"question": question, "whole": whole, "halves": {"first": half(True), "second": half(False)}}
    sessions = len(arm_rows)
    floor = f"{rule['min_trades']} trades over {rule['min_sessions']} sessions"
    if trades < rule["min_trades"] or sessions < rule["min_sessions"]:
        return {**out, "answer": TOO_FEW, "why": f"{trades} trades over {sessions} sessions, under {floor}"}
    if len(means) < rule["min_sessions"]:
        return {
            **out,
            "answer": TOO_FEW,
            "why": f"the placebo filled on {len(means)} sessions, under {rule['min_sessions']}",
        }
    if any(h["diff"] is None for h in out["halves"].values()):
        return {**out, "answer": TOO_FEW, "why": "a half of the run has too few trades on one side to read"}
    ok = (
        whole["t"] is not None
        and whole["diff"] > 0
        and whole["t"] >= rule["t_bar"]
        and all(h["diff"] > 0 for h in out["halves"].values())
    )
    return {**out, "answer": YES if ok else NO}


def file_for(result: Path, *, filtered: bool = False) -> Path:
    """A result's placebo file, beside it; with `filtered`, its filtered control's."""
    return result.with_name(f"{result.stem}{CONTROLS[filtered].suffix}")


def document(
    run: str,
    sessions: list[str],
    trades: Mapping[str, list[Mapping[str, Any]]],
    placebo_trades: Iterable[Mapping[str, Any]],
    *,
    now: str,
    filtered: bool = False,
) -> dict[str, Any]:
    """The placebo file of run `run`: each arm's trades (`trades`) against its placebo's; with
    `filtered`, against its filtered control's."""
    control = CONTROLS[filtered]
    by_arm: dict[str, list[Mapping[str, Any]]] = {n: [] for n in trades}
    for t in placebo_trades:
        by_arm[base_arm(t["arm"])].append(t)
    return {
        "kind": control.kind,
        "run": run,
        "rule": RULE,
        "sessions": [sessions[0], sessions[-1]] if sessions else None,
        "arms": {
            n: {
                **answer(rows(ts), rows(by_arm[n]), question=control.question),
                "placebo_trades": len(by_arm[n]),
            }
            for n, ts in trades.items()
        },
        "generated_at": now,
    }


def of(
    arm: Mapping[str, Any] | None, doc: Mapping[str, Any] | None, name: str, *, filtered: bool = False
) -> dict | None:
    """What a card shows for arm `name`: None when it does not enter on a signal (with `filtered`, when
    it has no filtered control); `NOT_RUN` while its placebo file (`doc`) is missing or has no answer for
    it; else that answer."""
    if not arm or not is_signal(arm) or (filtered and filters_of(arm) is None):
        return None
    control = CONTROLS[filtered]
    got = ((doc or {}).get("arms") or {}).get(name) if (doc or {}).get("kind") == control.kind else None
    return got or {"question": control.question, "answer": NOT_RUN}
