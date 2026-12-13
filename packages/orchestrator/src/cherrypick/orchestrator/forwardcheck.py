"""A passing item's paper arm read against its backtest (#1080).

A pass becomes a paper arm, and nothing compared that arm's paper record with what the backtest
predicted. A register row that passed declares, before any paper is read, its `forward` check:

    "forward": {
        "module": "weeklyput", "schema": "weeklyput_put", "arm": "unhedged",
        "measure": "cycle_mean",          # or "session_sum"
        "field": "net_bp",                # the per-trade field the measure averages or sums
        "since": "2026-11-09",            # the first session read
        "min_obs": 30,                    # cycles or sessions before any state but collecting
        "reference": {"file": "{home}/data/backtest/results/research/item57/results.json",
                      "mean": "arms.unhedged.mean_bp", "t": "arms.unhedged.t", "n": "arms.unhedged.cycles"},
        "kill_z": -2.0, "drift_z": -1.0,
        "beside": ["pm1400-n1"]           # optional arms reported with it, never judged
    }

A row with more than one arm to judge declares a list of such blocks, one per arm. Two optional keys:

- `per`: a per-trade field the measured one is divided by before the measure is taken
  (`"per": "capital"` reads each trade's net over its capital, a return that does not depend on
  the size paper trades at);
- `reference: null` declares that the paper arm is judged on its own record (`paper_alone`) from
  the start: for a study whose result holds no reference in paper's units, or whose reference is
  purged with the licensed data before paper could reach `min_obs`.

The measure turns the arm's closed paper trades (`core.ledgers`) into one value per observation:
`cycle_mean` averages `field` over the trades settling in a session (item 57's equal-weight cycle);
`session_sum` sums it per session (item 73's session net). The reference is the backtest's own
mean per observation, with its spread taken from the study's t and count (sd = mean x sqrt(n) / t),
read from the local result file, which is derived from licensed data and never leaves the machine.

`paired_marked` (item 120) reads open positions as well, for an arm whose closed trades are only its
survivors (a ladder lot sells only at its target): it names a `base` arm run beside it, takes no
`field`, `per` or reference, and is judged on paper alone. Per session from `since` (the session in
progress excluded), the change from the session before in (arm - base) marked value, closed net plus
open lots at their marks (`core.excursions.armmarked`, `by_session`), counted only where the two open
books differ at either close or the change is not zero (`paired_observations`); a session without a
mark on either side, and the one after it, are skipped. `run` reads each side through the injected
`marked_for(module, schema, arm, sessions)` (`marked_sides` over a read-only ledger connection).

The state, from z = (paper mean - reference mean) / (reference sd / sqrt(paper n)):

- `collecting` until `min_obs` observations;
- `kill` at z <= `kill_z`: paper is running clearly below what the backtest predicted;
- `drift` at z <= `drift_z`, or a paper mean at or below zero;
- `confirm` otherwise.

A kill is a recommendation to the user, never a config change. Deterministic; reads only.

**Enrolled rows.** A module that takes a strategy to paper can declare its forward check at enrollment
instead of in the register (`ENROLLING`; the automations' `forward` key). Its paper `--status` lists
them as `forward`: `[{"id", "study", "forward": block}]`. `enrolled` takes them, each only for the
module that published it, and `run` reads them beside the register's, so paper results become
evidence without a separate declaration. An enrolled row whose block is unsound is reported as
`invalid` with its problems, never dropped silently.
"""

from __future__ import annotations

import json
import math
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any

MEASURES = ("cycle_mean", "session_sum", "paired_marked")
PAIRED = "paired_marked"
NEEDED = ("module", "schema", "arm", "measure", "field", "since", "min_obs", "reference", "kill_z", "drift_z")
COLLECTING, KILL, DRIFT, CONFIRM = "collecting", "kill", "drift", "confirm"
INVALID = "invalid"
#: Modules whose paper status may enroll forward checks of their own.
ENROLLING = ("automations",)


def specs(forward: Any) -> list:
    """A row's forward blocks: one object, or a list of them (one per judged arm)."""
    return list(forward) if isinstance(forward, list) else [forward]


def problems(forward: Any) -> list[str]:
    """What is wrong with a row's `forward` declaration (one block or a list); empty when sound."""
    blocks = specs(forward)
    if not blocks:
        return ["forward must declare at least one block"]
    if len(blocks) == 1:
        return _block_problems(blocks[0])
    out = [f"forward[{i}]: {p}" for i, b in enumerate(blocks) for p in _block_problems(b)]
    arms = [b.get("arm") for b in blocks if isinstance(b, dict)]
    if len(set(arms)) != len(arms):
        out.append("forward: each block judges a different arm")
    return out


def _block_problems(spec: Any) -> list[str]:
    if not isinstance(spec, dict):
        return ["forward must be an object"]
    paired = spec.get("measure") == PAIRED
    out = [f"forward needs {k}" for k in NEEDED if k not in spec and not (paired and k == "field")]
    if paired:
        base = spec.get("base")
        if not isinstance(base, str) or not base or base == spec.get("arm"):
            out.append("forward.base names the arm paired against, not the judged arm")
        if spec.get("reference", ...) is not None:
            out.append("forward.reference is null for paired_marked (the base arm is the reference)")
        if "per" in spec:
            out.append("forward.per does not apply to paired_marked")
    if spec.get("measure") not in MEASURES:
        out.append(f"forward.measure is one of {', '.join(MEASURES)}")
    if not isinstance(spec.get("min_obs"), int) or spec.get("min_obs", 0) < 1:
        out.append("forward.min_obs is a whole number, 1 or more")
    k, d = spec.get("kill_z"), spec.get("drift_z")
    if not (isinstance(k, (int, float)) and isinstance(d, (int, float)) and k < d <= 0):
        out.append("forward.kill_z < drift_z <= 0")
    ref = spec.get("reference")
    if ref is not None and (not isinstance(ref, dict) or not {"file", "mean", "t", "n"} <= set(ref)):
        out.append("forward.reference needs file, mean, t and n, or is null (judged on paper alone)")
    if "per" in spec and not (isinstance(spec["per"], str) and spec["per"]):
        out.append("forward.per names a per-trade field")
    return out


def _at(doc: Any, dotted: str) -> Any:
    for part in dotted.split("."):
        doc = doc[part]
    return doc


def reference(spec: dict, read) -> dict | None:
    """The backtest's mean and spread per observation, or None when the result cannot be read.
    `read(path)` returns the parsed result file (a `{home}/...` path) or None."""
    ref = spec["reference"]
    if ref is None:
        return None
    doc = read(ref["file"])
    if doc is None:
        return None
    try:
        mean, t, n = float(_at(doc, ref["mean"])), float(_at(doc, ref["t"])), int(_at(doc, ref["n"]))
    except (KeyError, TypeError, ValueError):
        return None
    if not t or n < 2:
        return None
    return {"mean": mean, "sd": abs(mean * math.sqrt(n) / t), "n": n}


def observations(trades: list[dict], spec: dict, arm: str | None = None) -> dict[str, float]:
    """One value per session for `arm` (default the spec's) from its closed trades since `since`."""
    arm = arm or spec["arm"]
    per = spec.get("per")
    by: dict[str, list[float]] = defaultdict(list)
    for t in trades:
        v = t.get(spec["field"])
        if t.get("arm") != arm or v is None or (t.get("session") or "") < spec["since"]:
            continue
        if per:
            d = t.get(per)
            if not d:
                continue  # no divisor (a missing or zero capital): the trade cannot be measured
            v = float(v) / float(d)
        by[t["session"]].append(float(v))
    agg = statistics.fmean if spec["measure"] == "cycle_mean" else sum
    return {s: agg(vs) for s, vs in sorted(by.items())}


def sessions_for(spec: dict, today: str) -> list[str]:
    """The trading sessions a paired read walks: the one before `since`, then each from `since` up to
    but not including `today` (the session in progress is never an observation)."""
    from datetime import date, timedelta

    from cherrypick.core.calendar import is_trading_day

    first, end = date.fromisoformat(spec["since"]), date.fromisoformat(today)
    prev = first - timedelta(days=1)
    while not is_trading_day(prev):
        prev -= timedelta(days=1)
    out, d = [prev.isoformat()], first
    while d < end:
        if is_trading_day(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def paired_observations(spec: dict, arm: dict, base: dict, today: str) -> dict[str, float]:
    """`paired_marked`: for each session S from `since`, before `today`, the change in (arm - base)
    marked value from the session before. Each side is `{"series": {session: marked value},
    "books": {session: the open lots at its close}}`. Taken only where both arms have a value at S
    and at the session before (a gap is skipped, never bridged), and counted only where the two
    books differ at either close or the change is not zero: while the books match, the arms are the
    same position and their difference says nothing. Positive means the arm gained on its base."""
    sa, sb = arm.get("series") or {}, base.get("series") or {}
    ba, bb = arm.get("books") or {}, base.get("books") or {}
    days = sessions_for(spec, today)
    out: dict[str, float] = {}
    for prev, day in zip(days, days[1:], strict=False):
        if not all(d in s for d in (prev, day) for s in (sa, sb)):
            continue
        change = round((sa[day] - sb[day]) - (sa[prev] - sb[prev]), 2)
        apart = any(_book(ba, d) != _book(bb, d) for d in (prev, day))
        if apart or change != 0:
            out[day] = change
    return out


def marked_sides(conn, schema: str, arm: str, sessions: list[str]) -> dict:
    """One arm's side for `paired_observations`, from an open read-only ledger connection: its marked
    value per session (`core.excursions.armmarked`, gross at the bid, over all its sold lots) and its
    open book at each session's close (`core.ledgers.OPEN_AS_OF_READERS`: fund, buy session,
    capital). Empty for a schema that does not mark its arms whole."""
    from cherrypick.core import ledgers
    from cherrypick.core.excursions import armmarked

    if schema not in armmarked.ARM_MARKED or schema not in ledgers.OPEN_AS_OF_READERS:
        return {"series": {}, "books": {}}
    closed = [r for r in ledgers.READERS[schema](conn) if r.get("arm") == arm]
    m = armmarked.arm_marked(conn, schema, arm, closed, by_session=True)
    held = ledgers.OPEN_AS_OF_READERS[schema]
    books = {
        day: [(r["symbol"], r["session"], r["capital"]) for r in held(conn, day) if r.get("arm") == arm]
        for day in sessions
    }
    return {"series": (m or {}).get("by_session") or {}, "books": books}


def _book(books: dict, day: str) -> list:
    return sorted(books.get(day) or ())


def judge(spec: dict, obs: dict[str, float], ref: dict | None, *, licence_ended: bool = False) -> dict:
    n = len(obs)
    out: dict[str, Any] = {"n": n, "min_obs": spec["min_obs"]}
    declared_alone = spec.get("reference", ...) is None
    if ref is None and not licence_ended and not declared_alone:
        return {**out, "state": COLLECTING, "why": "the backtest reference cannot be read here"}
    if n < spec["min_obs"]:
        return {**out, "state": COLLECTING}
    if ref is None:
        alone = paper_alone(spec, obs)
        if declared_alone:
            alone["basis"] = "paper alone: declared, no backtest reference in paper's units"
        return {**out, **alone}
    mean = statistics.fmean(obs.values())
    z = (mean - ref["mean"]) / (ref["sd"] / math.sqrt(n)) if ref["sd"] else 0.0
    if z <= spec["kill_z"]:
        state = KILL
    elif z <= spec["drift_z"] or mean <= 0:
        state = DRIFT
    else:
        state = CONFIRM
    return {**out, "state": state, "paper_mean": mean, "reference_mean": ref["mean"], "z": round(z, 2)}


def paper_alone(spec: dict, obs: dict[str, float]) -> dict:
    """Once the licence has ended and the backtest reference was purged with its data (#1091), the
    paper arm is judged on its own record: its mean in its own standard errors (t), `kill` at t at
    or under `kill_z`, `drift` at a mean at or under zero, `confirm` otherwise. Said so (`basis`)."""
    values = list(obs.values())
    mean = statistics.fmean(values)
    sd = statistics.stdev(values) if len(values) > 1 else 0.0
    t = mean / (sd / math.sqrt(len(values))) if sd else 0.0
    if t <= spec["kill_z"]:
        state = KILL
    elif mean <= 0:
        state = DRIFT
    else:
        state = CONFIRM
    return {
        "state": state,
        "paper_mean": mean,
        "t": round(t, 2),
        "basis": "paper alone: the reference was purged",
    }


def sample_count(trades: list[dict], sample: dict) -> dict:
    """A declared sample's count (`studychain.read_sample`): the sessions in which `sample`'s arm
    closed a trade, from `since` on. A count, never a judgement."""
    n = len(
        {
            t["session"]
            for t in trades
            if t.get("arm") == sample["arm"] and (t.get("session") or "") >= sample["since"]
        }
    )
    return {"n": n, "needed": sample["needed"], "unit": sample["unit"]}


def check(
    row: dict,
    trades: list[dict],
    read,
    *,
    licence_ended: bool = False,
    spec: dict | None = None,
    paired: tuple[dict, dict] | None = None,
    today: str | None = None,
) -> dict:
    """One forward block's check (the row's only block by default): its state, and any arms
    reported beside it. A `paired_marked` block reads `paired`, the (arm, base) sides
    `paired_observations` takes, and is judged on paper alone."""
    spec = spec if spec is not None else specs(row["forward"])[0]
    if spec["measure"] == PAIRED:
        head = {"id": row["id"], "study": row["study"], "module": spec["module"], "arm": spec["arm"],
                "base": spec["base"], "since": spec["since"]}  # fmt: skip
        if paired is None:
            why = "no paired reader for this module's marked values"
            return {
                **head,
                "n": 0,
                "min_obs": spec["min_obs"],
                "state": COLLECTING,
                "why": why,
                "beside_obs": {},
            }
        obs = paired_observations(spec, paired[0], paired[1], today or _today())
        return {**head, **judge(spec, obs, None), "beside_obs": {}}
    out = judge(spec, observations(trades, spec), reference(spec, read), licence_ended=licence_ended)
    beside = {a: len(observations(trades, spec, a)) for a in spec.get("beside", [])}
    return {"id": row["id"], "study": row["study"], "module": spec["module"], "arm": spec["arm"],
            "since": spec["since"], **out, "beside_obs": beside}  # fmt: skip


def enrolled(statuses: dict[str, dict | None]) -> list[dict]:
    """The rows each module's status enrolled, keeping only blocks that name that module (a module
    judges its own paper record, never another's)."""
    out = []
    for module, st in sorted(statuses.items()):
        for row in (st or {}).get("forward") or []:
            if not isinstance(row, dict) or not isinstance(row.get("forward"), dict):
                continue
            if row["forward"].get("module") != module or not str(row.get("id", "")).strip():
                continue
            study = str(row.get("study") or row["id"])
            out.append({"id": str(row["id"]), "study": study, "forward": row["forward"],
                        "enrolled": module})  # fmt: skip
    return out


def run(
    reg: dict,
    trades_for,
    read,
    *,
    licence_ended: bool = False,
    enrolled_rows: list[dict] = (),
    marked_for=None,
    today: str | None = None,
) -> list[dict]:
    """Every row that declares a forward check, bar a retired one. `trades_for(module, schema)` returns that
    module's closed paper trades (`core.ledgers`), or [] when it cannot be read. With `licence_ended`, a
    check whose reference is gone judges the paper arm alone (`paper_alone`). A `paired_marked` block
    reads `marked_for(module, schema, arm, sessions)` for its arm and its base: `{"series", "books"}` over
    those sessions (`paired_observations`); without one it is collecting and says why. `today` (ET, ISO)
    defaults to now."""
    today = today or _today()
    out = []
    for row in enrolled_rows:
        bad = problems(row["forward"])
        if bad:
            out.append({"id": row["id"], "study": row["study"], "module": row.get("enrolled"),
                        "arm": row["forward"].get("arm"), "state": INVALID, "problems": bad})  # fmt: skip
    rows = list(reg.get("hypotheses", [])) + [r for r in enrolled_rows if not problems(r["forward"])]
    for row in rows:
        # A retired row is closed, often replaced by a later item (`superseded_by`): never read forward.
        if not row.get("forward") or row.get("status") == "retired" or problems(row["forward"]):
            continue
        for spec in specs(row["forward"]):
            if spec["measure"] == PAIRED:
                paired = None
                if marked_for is not None:
                    days = sessions_for(spec, today)
                    paired = tuple(
                        marked_for(spec["module"], spec["schema"], a, days)
                        for a in (spec["arm"], spec["base"])
                    )
                out.append(check(row, [], read, spec=spec, paired=paired, today=today))
                continue
            trades = trades_for(spec["module"], spec["schema"])
            out.append(check(row, trades, read, licence_ended=licence_ended, spec=spec))
    return out


def _today() -> str:
    from datetime import datetime

    from cherrypick.core.clock import ET

    return datetime.now(ET).date().isoformat()


def read_result(home: Path):
    """A `read` for `run`: a `{home}/...` result file parsed, or None."""

    def read(p: str):
        try:
            return json.loads((home / p.removeprefix("{home}/")).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    return read
