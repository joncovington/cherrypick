"""The advisor's variants of one saved automation (#1548), judged by the settings grid's rules. Pure.

The advisor package proposes up to five variants of an automation as a sealed batch, each a change
its schema expresses, from a brief that holds no figure from any run. The driver
(`scripts/variant_replay.py`) replays the automation and every admitted variant beside it, in one
pass over the Builder run's span, as the grid does; this module holds the rules it applies.

- **The batch is checked before anything is replayed** (`problems`): the brief and the batch are each
  as they were sealed (`core.jsonio.canonical_sha256`), the batch was made from that brief, both name
  this automation, this run and the run's own split, and the brief showed the model the automation
  as this run stored it (every key it shows is the stored value, every patchable key the run holds
  is shown, and the base hash matches). A batch already replayed on this run is refused, so its
  variants are never counted twice.
- **A variant's automation** (`arm_of`) is the stored automation with its patchable keys replaced by
  the proposal's: everything else (its size, caps, group, budget) is the run's, whatever the batch
  says. The driver then runs the module's own check and reads the legs in the engine's spelling.
- **Nothing is replayed twice under a new name** (`fingerprint`): a variant equal to the base, to a
  setting of the grid or to a variant already replayed on this run is refused before the replay,
  compared with its name, its budget and the gates that name it set aside.
- **Scored by the grid's own code** (`exitgrid.score`): the per-session change against the base over
  the design sessions, the sign-flip placebo with Holm and BH, both halves and the folds, 1.5x costs
  and the held-out part's power. **Every variant already replayed on this run is in the count**
  (`family`): its change joins the placebo and Holm, so each later batch must beat every earlier try,
  and a stream of batches cannot fish for a lucky one.
- **The plateau** (`neighbors`): a variant that changes one number, or one `HH:MM` time, is
  replayed again a step either side (`step`, fixed here before any batch ran), and must not be a lone
  peak among them, the base at 0 among them where its value is on the same scale. Neighbors are
  robustness checks, never candidates or trials. Any other variant has no neighbors and reads
  `no_neighbours`, as an `off` setting does in the grid.
"""

from __future__ import annotations

import copy
import json
import re
import statistics
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from cherrypick.core import jsonio, robustness

from . import exitgrid, splitrule

KIND_BRIEF = "advisor-variants-brief"
KIND_BATCH = "advisor-variants-batch"
AXIS = "variant"
#: The time step for an `HH:MM` value, in minutes.
TIME_STEP = 15
#: A number's step: this share of the larger of its value and its change, at least 1 for a whole number.
STEP_SHARE = 0.25
LOWER, UPPER = "-", "+"
#: The advisor's own rules for a batch (`advisor.variants.PATCHABLE`, `BATCH_SIZE`), held to its source
#: by `tests/test_variantgrid.py`: a sealed batch proves it was not edited, not that the advisor made it.
PATCHABLE = ("expiry", "far_expiry", "entry", "weekdays", "skip_events", "legs", "gates", "exit")
BATCH_SIZE = 5
#: A proposal's id as the advisor gives it (`v1`..): never a neighbor's (`v1-`, `v1+`).
PROPOSAL_ID = re.compile(r"^v[1-9][0-9]*$")


def sealed(doc: Mapping[str, Any]) -> str:
    """A brief's or a batch's hash over everything but its own `sha256`, as the advisor seals one."""
    return jsonio.canonical_sha256({k: v for k, v in doc.items() if k != "sha256"})


# --------------------------------------------------------------------------- the batch and the run
def problems(
    brief: Mapping[str, Any],
    batch: Mapping[str, Any],
    stored: Mapping[str, Any],
    *,
    automation: str,
    run: str,
    split: str,
    replayed: set[str],
) -> list[str]:
    """Why this batch may not be replayed over this run, or nothing. `stored` is the automation as the
    run stored it; `replayed` the batch hashes already replayed on the run."""
    out = []
    if brief.get("kind") != KIND_BRIEF or batch.get("kind") != KIND_BATCH:
        return ["not an advisor brief and batch"]
    if brief.get("sha256") != sealed(brief):
        out.append("the brief was changed after it was sealed")
    if batch.get("sha256") != sealed(batch):
        out.append("the batch was changed after it was sealed")
    if batch.get("brief_sha256") != jsonio.canonical_sha256(brief):
        out.append("the batch was not made from this brief")
    for key, want in (("automation", automation), ("run", run), ("split", split)):
        if brief.get(key) != want or batch.get(key) != want:
            out.append(f"the batch's {key} is not {want}")
    patchable = brief.get("patchable")
    if not (isinstance(patchable, list) and patchable and set(patchable) <= set(PATCHABLE)):
        out.append("the brief's patchable keys are not the advisor's")
    proposals = batch.get("proposals")
    if batch.get("error") or not proposals:
        out.append("the batch holds no proposals")
    elif not isinstance(proposals, list) or len(proposals) > BATCH_SIZE:
        out.append(f"the batch must hold at most {BATCH_SIZE} proposals")
    else:
        ids = [p.get("id") if isinstance(p, Mapping) else None for p in proposals]
        if not all(isinstance(i, str) and PROPOSAL_ID.match(i) for i in ids) or len(set(ids)) != len(ids):
            out.append("each proposal needs its own id")
        if not all(isinstance(p, Mapping) and isinstance(p.get("arm"), Mapping) for p in proposals):
            out.append("each proposal needs the automation it makes")
    shown = brief.get("arm")
    if not isinstance(shown, Mapping):
        return [*out, "the brief shows no automation"]
    if batch.get("base_sha256") != jsonio.canonical_sha256(shown):
        out.append("the batch's base is not the brief's automation")
    for k, v in shown.items():
        if stored.get(k) != v:
            out.append(f"the brief's {k} is not the run's")
    for k in brief.get("patchable") or []:
        if k in stored and k not in shown:
            out.append(f"the brief hid the run's {k}")
    if batch.get("sha256") in replayed:
        out.append("this batch has been replayed on this run already")
    return out


def arm_of(stored: Mapping[str, Any], patchable: Sequence[str], proposal: Mapping[str, Any]) -> dict:
    """The automation a proposal replays: the run's, its patchable keys the proposal's."""
    out = {k: copy.deepcopy(v) for k, v in stored.items() if k not in patchable}
    out.update({k: copy.deepcopy(proposal[k]) for k in patchable if k in proposal})
    return out


def fingerprint(arm: Mapping[str, Any], own: str) -> str:
    """What decides an automation's trades: its name, switch and budget set aside, and the gates that
    name it naming no one, so two copies under different names compare equal."""
    a = exitgrid._own(dict(arm), "", own)
    for k in ("name", "enabled", "budget"):
        a.pop(k, None)
    return jsonio.canonical_json(a)


# --------------------------------------------------------------------------- neighbors
def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _minutes(v: Any) -> int | None:
    if not (isinstance(v, str) and len(v) == 5 and v[2] == ":" and (v[:2] + v[3:]).isdigit()):
        return None
    h, m = int(v[:2]), int(v[3:])
    return h * 60 + m if h < 24 and m < 60 else None


def _hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def _leaves(a: Any, b: Any, path: tuple) -> list[tuple[tuple, Any, Any]]:
    if isinstance(a, Mapping) and isinstance(b, Mapping):
        out = []
        for k in sorted(set(a) | set(b), key=str):
            out += _leaves(a.get(k), b.get(k), (*path, k))
        return out
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        out = []
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            out += _leaves(x, y, (*path, i))
        return out
    return [] if a == b else [(path, a, b)]


def changed_leaf(base: Mapping[str, Any], arm: Mapping[str, Any]) -> tuple[tuple, Any, Any] | None:
    """The one value a variant changes, as (path, base value, its value), where it changes one number
    or one time and nothing else; None otherwise."""
    leaves = _leaves(
        {k: v for k, v in base.items() if k != "name"}, {k: v for k, v in arm.items() if k != "name"}, ()
    )
    if len(leaves) != 1:
        return None
    path, a, b = leaves[0]
    if _number(b) and (a is None or _number(a)):
        return path, a, b
    if _minutes(b) is not None and (a is None or _minutes(a) is not None):
        return path, a, b
    return None


def step(a: Any, b: Any) -> float:
    """One coarse step for a value `b` changed from `a`: `TIME_STEP` minutes for a time, else
    `STEP_SHARE` of the larger of the value and its change, at least 1 for a whole number."""
    if isinstance(b, str):
        return TIME_STEP
    size = max(abs(b), abs(b - (a or 0)))
    if isinstance(b, int):
        return max(1, round(STEP_SHARE * size))
    return round(STEP_SHARE * size, 4) or 0.01


def _scale(v: Any) -> float:
    return float(_minutes(v)) if isinstance(v, str) else float(v)


def _set(doc: Any, path: tuple, v: Any) -> Any:
    out = copy.deepcopy(doc)
    at = out
    for k in path[:-1]:
        at = at[k]
    at[path[-1]] = v
    return out


def neighbors(base: Mapping[str, Any], arm: Mapping[str, Any]) -> dict[str, dict]:
    """The variant a step either side on the one value it changes: {side: {"value", "arm"}}, each side
    left out where it lands on the base's own value (the base is that point) or the step has no room.
    Empty for a variant that changes anything else."""
    leaf = changed_leaf(base, arm)
    if leaf is None:
        return {}
    path, a, b = leaf
    d = step(a, b)
    out = {}
    for side, sign in ((LOWER, -1), (UPPER, 1)):
        if isinstance(b, str):
            m = _minutes(b) + sign * d
            if not 0 <= m < 24 * 60:
                continue
            v: Any = _hhmm(m)
        else:
            v = b + sign * d
            v = round(v, 4) if isinstance(v, float) else v
        if a is not None and _scale(v) == _scale(a):
            continue
        out[side] = {"value": v, "arm": _set(arm, path, v)}
    return out


def neighbor_id(vid: str, side: str) -> str:
    return f"{vid}{side}"


# --------------------------------------------------------------------------- admission
def admit(
    brief: Mapping[str, Any],
    batch: Mapping[str, Any],
    stored: Mapping[str, Any],
    name: str,
    earlier: Sequence[Mapping[str, Any]],
    *,
    read_legs: Callable[[dict], list],
    check: Callable[[dict], str | None],
) -> dict[str, dict]:
    """What the replay takes from a batch that passed `problems`. `read_legs` gives an automation's legs
    in the engine's spelling, and `check` why the module would refuse one or why it needs other
    history than the run read (both the automations module's knowledge, so the driver hands them in).

    Answers {"variants": {id: {name, diff, hypothesis, arm}}, "refused": {id: {..., reason}},
    "leaves": {id: {path, base, value, sides}}, "chosen": {arm name: automation}, the base and every
    replay switched on, and "names": {trades key: arm name}, every replay but the base's}."""
    base = {**stored, "legs": read_legs(dict(stored))}
    seen = {fingerprint(base, name): "the automation itself"}
    for vid, row in exitgrid.variants(base).items():
        seen.setdefault(fingerprint(row["arm"], row["arm"]["name"]), f"the grid's {vid}")
    for doc in earlier:
        for vid, v in (doc.get("variants") or {}).items():
            seen.setdefault(fingerprint(v["arm"], v["arm"]["name"]), f"{doc.get('name')}'s {vid}")
    out: dict[str, dict] = {"variants": {}, "refused": {}, "leaves": {}, "names": {}}
    out["chosen"] = {name: {**stored, "enabled": True}}

    def take(key: str, arm: dict) -> dict:
        own = exitgrid._own(arm, exitgrid.variant_name(name, key), name)
        out["chosen"][own["name"]] = {**own, "enabled": True}
        out["names"][key] = own["name"]
        return own

    admitted: list[tuple[str, dict]] = []
    for p in batch.get("proposals") or []:
        vid = p["id"]
        about = {"name": p.get("name"), "diff": p.get("diff"), "hypothesis": p.get("hypothesis")}
        arm = arm_of(stored, brief["patchable"], p.get("arm") or {})
        try:
            arm["legs"] = read_legs(arm)
            why = check(arm)
            fp = None if why else fingerprint(arm, name)
        except (TypeError, AttributeError, KeyError, ValueError) as exc:
            why, fp = f"the automation it makes cannot be read ({type(exc).__name__})", None
        if why is None and fp in seen:
            why = f"the same as {seen[fp]}"
        if why is not None:
            out["refused"][vid] = {**about, "reason": why}
            continue
        seen[fp] = f"this batch's {vid}"
        out["variants"][vid] = {**about, "arm": take(vid, arm)}
        admitted.append((vid, arm))
    # Neighbors once every variant is in. One that is another variant of this batch (or a neighbor
    # already taken) reads that replay rather than running the same automation twice under two names.
    replayed_as = {fingerprint(arm, name): out["names"][vid] for vid, arm in admitted}
    for vid, arm in admitted:
        sides = {}
        for side, nb in neighbors(base, arm).items():
            if check(nb["arm"]) is not None:
                continue
            nid, nfp = neighbor_id(vid, side), fingerprint(nb["arm"], name)
            if nfp in replayed_as:
                out["names"][nid] = replayed_as[nfp]
            else:
                replayed_as[nfp] = take(nid, nb["arm"])["name"]
            sides[side] = nb["value"]
        leaf = changed_leaf(base, arm)
        if leaf is not None:
            out["leaves"][vid] = {"path": list(leaf[0]), "base": leaf[1], "value": leaf[2], "sides": sides}
    return out


# --------------------------------------------------------------------------- scoring
def _mean_change(base: Sequence[Mapping], trades: Sequence[Mapping], design: Sequence[str]) -> float | None:
    d = exitgrid.changes(base, trades, design)
    return statistics.fmean(d.values()) if d else None


def plateau_reader(
    base: Sequence[Mapping],
    settings: Mapping[str, Sequence[Mapping]],
    leaves: Mapping[str, dict],
    design: Sequence[str],
):
    """`exitgrid.score`'s plateau for variants: a variant with neighbors is read among them (their
    own mean changes, from their replays; the base at 0 where it sets the value), any other reads
    `no_neighbours`. `leaves[vid]` is {"base", "value", "sides": {side: value}}."""

    def read(vid: str, means: Mapping[str, float | None]) -> dict:
        leaf = leaves.get(vid)
        if not leaf or not leaf["sides"]:
            return {"verdict": "no_neighbours", "rows": []}
        if means.get(vid) is None:
            return {"verdict": "unmeasured", "rows": []}
        points = {_scale(leaf["value"]): means[vid]}
        for side, v in leaf["sides"].items():
            points[_scale(v)] = _mean_change(base, settings.get(neighbor_id(vid, side)) or [], design)
        if leaf["base"] is not None:
            points.setdefault(_scale(leaf["base"]), 0.0)
        got = robustness.neighbourhood(points, _scale(leaf["value"]))
        return {"verdict": got["verdict"], "rows": got["rows"]}

    return read


def family(earlier: Sequence[Mapping[str, Any]], run: str, split: str) -> dict[str, dict[str, float]]:
    """Every variant replayed on `run` by an earlier result, as its change against its own base per
    session before `split`, keyed `<result>/<id>`."""
    out = {}
    for doc in earlier:
        if doc.get("run") != run or doc.get("split") != split:
            continue
        trades = doc.get("trades") or {}
        design = splitrule.design_days(doc.get("replayed_sessions") or [], split)
        for vid in doc.get("variants") or {}:
            out[f"{doc.get('name')}/{vid}"] = exitgrid.changes(
                trades.get("base") or [], trades.get(vid) or [], design
            )
    return out


def rules() -> dict:
    """The fixed rules a result was read under, stored with it."""
    grid = {k: v for k, v in exitgrid.rules().items() if k != "axes"}
    return {**grid, "menu": "advisor variants", "time_step_min": TIME_STEP, "step_share": STEP_SHARE}


def search(
    base: Sequence[Mapping],
    settings: Mapping[str, Sequence[Mapping]],
    variants: Mapping[str, Mapping],
    leaves: Mapping[str, dict],
    sessions: Sequence[str],
    split: str,
    *,
    earlier: Mapping[str, Mapping[str, float]],
    draws: int = exitgrid.DRAWS,
    tick=None,
) -> dict:
    """The batch read over its design sessions with every earlier variant on the run in the count.
    `variants` is `admit`'s; `settings` holds each variant's trades and its neighbors'."""
    design = splitrule.design_days(sessions, split)
    return exitgrid.score(
        base,
        settings,
        {vid: {"axis": AXIS, "words": v.get("name")} for vid, v in variants.items()},
        sessions,
        split,
        plateau_of=plateau_reader(base, settings, leaves, design),
        rules_doc=rules(),
        family=earlier,
        draws=draws,
        tick=tick,
    )


def change_words(diff: Mapping[str, Any] | None) -> str:
    """A variant's change in words, key by key, as the merge patch applies it: an object merges key by key,
    null removes a key, and a list (`legs`) is replaced whole. The Builder prints it as it is."""
    if not diff:
        return "no change recorded"

    def value(v: Any) -> str:
        return "removed" if v is None else json.dumps(v)

    parts = []
    for key, v in diff.items():
        if v is None:
            parts.append(f"{key}: removed")
        elif isinstance(v, list):
            noun = ("leg" if len(v) == 1 else "legs") if key == "legs" else "items"
            parts.append(f"{key}: {len(v)} {noun}, replaced whole")
        elif isinstance(v, Mapping):
            inner = ", ".join(f"{k} {value(x)}" for k, x in v.items())
            parts.append(f"{key}: {inner or 'no change'}")
        else:
            parts.append(f"{key}: {value(v)}")
    return "; ".join(parts)


def verdict(result: Mapping[str, Any], vid: str) -> str:
    """A variant's design-part word, the only thing of a result a later brief may carry."""
    if vid in (result.get("refused") or {}):
        return "refused"
    row = next((r for r in result.get("rows") or [] if r.get("id") == vid), None)
    if row is None or not row.get("scored"):
        return "untested"
    return "survived" if row.get("survives") else "failed"


def declaration(result: Mapping[str, Any], vid: str, *, result_path: str) -> dict:
    """A register row drafted from one surviving variant, its split already fixed. No figures: the id,
    the study and the mechanism are the declarer's to write. The model's hypothesis is kept as what was
    proposed, never as the mechanism, which a person writes after reading why it might hold."""
    row = next((r for r in result.get("rows") or [] if r.get("id") == vid), None)
    variant = (result.get("variants") or {}).get(vid)
    if row is None or variant is None:
        raise ValueError(f"no variant {vid!r} in this result")
    span = result.get("sessions") or [None, None]
    automation = result.get("automation")
    batch = result.get("batch") or {}
    plateau = (row.get("plateau") or {}).get("verdict")
    rivals = [
        {
            "explanation": "chance: the best of every variant tried on this run",
            "check": f"beat the best random change of {result.get('tried')} variants tried on this run in "
            "the design part, every earlier batch's included, and the held-out sessions were never read "
            "by the search",
        },
        {
            "explanation": "hindsight: the model knew how such trades went",
            "check": "the brief held the automation's rules and no figure from any run, and the variant was "
            "sealed before the replay",
        },
    ]
    if plateau == "plateau":
        rivals.append(
            {
                "explanation": "a lone peak at the value it chose",
                "check": "the replays a step either side agreed (plateau) in the design part",
            }
        )
    return {
        "id": None,
        "study": None,
        "title": f"{automation}: {variant.get('name')}",
        "status": "declared",
        "legacy": False,
        "setup": automation,
        "side": "variant",
        "structure": "advisor variant of the automation",
        "window": "held-out sessions of one replay of the automation and its variants",
        "measure": f"per session, the net with {variant.get('name')} less the automation's own, every "
        "session replayed",
        "expected": "positive: the variant raises the net",
        "sample": (
            f"one replay of {automation} and its variants over {span[0]}..{span[-1]}, split fixed at "
            f"{result.get('split')} when the Builder run was planned; the search read only sessions before it"
        ),
        "rule": exitgrid.held_out_rule(result.get("split")),
        "mechanism": None,
        "rivals": rivals,
        "advisor_variant": {
            "result": result_path,
            "variant": vid,
            "split": result.get("split"),
            "change": copy.deepcopy(variant.get("diff")),
            "proposed": variant.get("hypothesis"),
            "model_id": batch.get("model_id"),
        },
    }
