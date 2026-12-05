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
import statistics
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from . import exitgrid

#: The draws, the seed and the floors, fixed once for every run card and library screen.
RULE = {"draws": 20, "seed": 1730, "t_bar": 2.0, "min_trades": 30, "min_sessions": 20}
#: A placebo arm's name is its arm's, then this, then the draw: `<arm>~p03`.
PLACEBO = "~p"
YES, NO, TOO_FEW, NOT_RUN = "yes", "no", "too few", "not run"
QUESTION = "beats a random entry time?"
#: A placebo's own file, beside the result it reads: `<result>.placebo.json`, written once.
KIND = "placebo"
SUFFIX = ".placebo.json"


def is_signal(arm: Mapping[str, Any]) -> bool:
    """Whether `arm` enters on a signal: an opening-range break, or a trigger that is not a fixed time."""
    entry = arm.get("entry") or {}
    if entry.get("kind") == "orb":
        return True
    return entry.get("kind") == "trigger" and "at" not in (entry.get("trigger") or {})


def hhmm(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def placebo_arm(arm: Mapping[str, Any], draw: int, minute: int) -> dict[str, Any]:
    """`arm`'s structure entered at a fixed `minute`: its legs, gates, size, limits and exit kept, its
    trigger replaced by a one-minute time entry. Named `<arm>~pNN`, the same name every session."""
    p = copy.deepcopy(dict(arm))
    p["name"] = f"{arm['name']}{PLACEBO}{draw:02d}"
    p["entry"] = {"kind": "time", "at": hhmm(minute), "window": 1}
    return p


def base_arm(name: str) -> str:
    return name.split(PLACEBO, 1)[0]


def part_of(day: str, split: str | None) -> str:
    return "design" if split is None or day < split else "holdout"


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
            pool.setdefault(part_of(t["session"], split), []).append(t["entry_minute"])
        out[name] = draw_minutes(sessions, {k: sorted(v) for k, v in pool.items()}, split, draws, rng)
    return out


def arms_for(
    session: str, arms: Mapping[str, Mapping[str, Any]], drawn: Mapping[str, Mapping[str, list[int]]]
) -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
    """The placebo arms to replay on `session`, by name, and how many draws each stands for. A minute
    drawn twice is replayed once: the replay is deterministic, so its trade counts for every draw. Each
    is named for its session too (`<arm>~p03@<session>`), so a structure held overnight is never
    confused with the next session's draw of the same number."""
    todays: dict[str, dict[str, Any]] = {}
    weights: dict[str, int] = {}
    for name, arm in arms.items():
        first: dict[int, str] = {}
        for i, minute in enumerate((drawn.get(name) or {}).get(session) or []):
            if minute not in first:
                p = placebo_arm(arm, i + 1, minute)
                p["name"] = f"{p['name']}@{session}"
                todays[p["name"]] = p
                first[minute] = p["name"]
            weights[first[minute]] = weights.get(first[minute], 0) + 1
    return todays, weights


def held(
    todays: Mapping[str, dict[str, Any]], made: Mapping[str, dict[str, Any]], open_arms: Iterable[str]
) -> dict[str, dict[str, Any]]:
    """`todays` with the arm of every placebo position still open (`open_arms`, from `made`: every
    placebo arm replayed so far) added, entering on no weekday: the driver manages a position only
    through its arm, so a structure held overnight keeps it until it closes."""
    out = dict(todays)
    for name in open_arms:
        if name not in out and name in made:
            out[name] = {**made[name], "weekdays": []}
    return out


def rows(
    trades: Iterable[Mapping[str, Any]], weights: Mapping[tuple[str, str], int] | None = None
) -> list[dict[str, Any]]:
    """Each trade as the answer reads it: its entry session, its net after fees and slippage, and how
    many draws it stands for (`weights`, by session and arm name; one when not given)."""
    out = []
    for t in trades:
        day = str(t["session"])[:10]
        out.append(
            {"date": day, "net": exitgrid._net(t), "weight": (weights or {}).get((day, t.get("arm")), 1)}
        )
    return out


def per_session_means(rows: list[dict]) -> list[dict]:
    """Placebo rows pooled per session: one row a session, its draws' mean net."""
    by: dict[str, list[float]] = {}
    for r in rows:
        w = r.get("weight", 1)
        acc = by.setdefault(r["date"], [0.0, 0])
        acc[0] += r["net"] * w
        acc[1] += w
    return [{"date": d, "net": total / n} for d, (total, n) in sorted(by.items())]


def welch(a: list[float], b: list[float]) -> dict:
    """Mean of `a` less mean of `b`, with Welch's t and its one-sided p (normal tail)."""
    if len(a) < 2 or len(b) < 2:
        return {"n": len(a), "n_control": len(b), "diff": None, "t": None, "p": None}
    ma, mb = statistics.fmean(a), statistics.fmean(b)
    se = math.sqrt(statistics.variance(a) / len(a) + statistics.variance(b) / len(b))
    t = (ma - mb) / se if se > 0 else None
    p = 0.5 * math.erfc(t / math.sqrt(2)) if t is not None else None
    return {"n": len(a), "n_control": len(b), "mean": ma, "control_mean": mb, "diff": ma - mb, "t": t, "p": p}


def answer(arm_rows: list[dict], placebo_rows: list[dict], rule: Mapping[str, Any] = RULE) -> dict:
    """The arm's trades (`rows`) against its placebo's trades: the whole run, each half of its
    sessions, and the plain answer (`YES`, `NO` or `TOO_FEW`) with why."""
    means = per_session_means(placebo_rows)
    whole = welch([r["net"] for r in arm_rows], [r["net"] for r in means])
    days = sorted({r["date"] for r in arm_rows} | {r["date"] for r in means})
    cut = days[len(days) // 2] if days else ""

    def half(lo: bool) -> dict:
        return welch(
            [r["net"] for r in arm_rows if (r["date"] < cut) == lo],
            [r["net"] for r in means if (r["date"] < cut) == lo],
        )

    out = {"question": QUESTION, "whole": whole, "halves": {"first": half(True), "second": half(False)}}
    sessions = len({r["date"] for r in arm_rows})
    floor = f"{rule['min_trades']} trades over {rule['min_sessions']} sessions"
    if whole["n"] < rule["min_trades"] or sessions < rule["min_sessions"]:
        return {
            **out,
            "answer": TOO_FEW,
            "why": f"{whole['n']} trades over {sessions} sessions, under {floor}",
        }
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


def file_for(result: Path) -> Path:
    """A result's placebo file, beside it."""
    return result.with_name(f"{result.stem}{SUFFIX}")


def document(
    run: str,
    sessions: list[str],
    trades: Mapping[str, list[Mapping[str, Any]]],
    placebo_trades: Iterable[Mapping[str, Any]],
    weights: Mapping[tuple[str, str], int],
    *,
    now: str,
) -> dict[str, Any]:
    """The placebo file of run `run`: each arm's trades (`trades`) against its placebo's replayed trades,
    each counted for the draws it stands for (`weights`)."""
    by_arm: dict[str, list[Mapping[str, Any]]] = {n: [] for n in trades}
    for t in placebo_trades:
        by_arm[base_arm(t["arm"])].append(t)
    arms = {}
    for n, ts in trades.items():
        prow = rows(by_arm[n], weights)
        arms[n] = {**answer(rows(ts), prow), "placebo_draws_filled": sum(r["weight"] for r in prow)}
    return {
        "kind": KIND,
        "run": run,
        "rule": RULE,
        "sessions": [sessions[0], sessions[-1]] if sessions else None,
        "arms": arms,
        "generated_at": now,
    }


def of(arm: Mapping[str, Any] | None, doc: Mapping[str, Any] | None, name: str) -> dict | None:
    """What a card shows for arm `name`: None when it does not enter on a signal; `NOT_RUN` while its
    placebo file (`doc`) is missing or has no answer for it; else that answer."""
    if not arm or not is_signal(arm):
        return None
    got = ((doc or {}).get("arms") or {}).get(name) if (doc or {}).get("kind") == KIND else None
    return got or {"question": QUESTION, "answer": NOT_RUN}
