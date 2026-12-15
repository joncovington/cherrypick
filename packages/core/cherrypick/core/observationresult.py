"""The one result shape an observation writes: a study declared and run, never judged.

An observation is a register study with the status `observation`. It sets a structure beside studies
that were judged (a replay of their arms over sessions they did not run, or a structure no study
judged) and is read only: every figure of it is a reading. Its script declares two literals:

- `RULE`: its reading bars, the study kit's keys with `splits: []`, no `coverage` and no `years`, so a
  comparison reads its rows on the same bars as the studies beside it;
- `OBSERVATION`: `replays`, each of its own arms that replays another study's arm, as
  `{"study": "itemNN", "arm": "<arm>"}` (empty for a new structure), and `already_read`, one line of
  words saying which of its sessions another study already judged or replayed (empty when none).

Its result file carries, beside whatever else it reports:

    {
      "rule": {...},                   # RULE, echoed
      "observation": {...},            # OBSERVATION, echoed
      "arms": {"<arm>": {"n": 40}, ...},
    }

and no `verdict`, `parts` or `why` at any depth. A smoke is marked `smoke: true` and nothing else.

`problems(doc, rule, observation)` lists what keeps a result from that shape against the declared
literals; `declared(source)` reads both from a script's source by parsing, never running it, as they
are written to JSON. The research queue holds an observation's smoke to the shape, the register records
a finished one by it, and the scaffold's test holds a new script to it: all call these functions.
"""

from __future__ import annotations

import ast
import re

from .studyresult import Unrecordable, as_written

NAME = "OBSERVATION"
RULE_NAME = "RULE"
FORBIDDEN = ("verdict", "parts", "why")
STUDY = re.compile(r"^item\d+$")
FIGURE = re.compile(r"\d\.\d|\$")

__all__ = ["NAME", "Unrecordable", "declared", "declares_observation", "forbidden_keys", "problems"]


def _literals(source: str) -> dict:
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise Unrecordable(f"the script does not parse: {exc.msg}") from None
    found = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets = [node.target]
        else:
            continue
        for t in targets:
            if isinstance(t, ast.Name) and t.id in (NAME, RULE_NAME):
                found[t.id] = node.value
    return found


def declares_observation(source: str) -> bool:
    """Whether the script declares an `OBSERVATION` at module level (a script that does not parse does
    not)."""
    try:
        return NAME in _literals(source)
    except Unrecordable:
        return False


def declared(source: str) -> tuple:
    """The script's `RULE` and `OBSERVATION` literals, as written to JSON. `Unrecordable` when it does not
    parse, lacks either, or either is not a literal."""
    found = _literals(source)
    if NAME not in found:
        raise Unrecordable("the script declares no OBSERVATION")
    if RULE_NAME not in found:
        raise Unrecordable("the script declares no RULE")
    out = []
    for name in (RULE_NAME, NAME):
        try:
            out.append(as_written(ast.literal_eval(found[name])))
        except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
            raise Unrecordable(f"{name} is not a literal") from None
    return out[0], out[1]


def forbidden_keys(value, path: str = "") -> list[str]:
    """Where a `verdict`, `parts` or `why` key sits in `value`, at any depth."""
    out = []
    if isinstance(value, dict):
        for k, v in value.items():
            where = f"{path}.{k}" if path else str(k)
            if k in FORBIDDEN:
                out.append(where)
            out += forbidden_keys(v, where)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            out += forbidden_keys(v, f"{path}[{i}]")
    return out


def _rule_problems(rule) -> list[str]:
    if not isinstance(rule, dict):
        return ["the reading rule is not an object"]
    out = []
    if rule.get("splits") != []:
        out.append("the reading rule has a split: an observation is read whole")
    for k in ("coverage", "years"):
        if k in rule:
            out.append(f"the reading rule sets {k}: an observation reads no {k}")
    return out


def _observation_problems(obs) -> list[str]:
    if not isinstance(obs, dict) or set(obs) != {"replays", "already_read"}:
        return ["the observation is not {replays, already_read}"]
    out = []
    replays = obs["replays"]
    if not isinstance(replays, dict):
        out.append("replays is not a map of arms")
    else:
        for arm, r in replays.items():
            if (
                not isinstance(r, dict)
                or set(r) != {"study", "arm"}
                or not isinstance(r["study"], str)
                or not STUDY.match(r["study"])
                or not isinstance(r["arm"], str)
                or not r["arm"]
            ):
                out.append(f"replays {arm}: not a study slug like item90 and an arm")
    line = obs["already_read"]
    if not isinstance(line, str) or "\n" in line:
        out.append("already_read is not one line")
    elif FIGURE.search(line):
        out.append("already_read is words only: no figures")
    return out


def problems(doc, rule, observation) -> list[str]:
    """What keeps `doc` from the observation shape, judged against the declared `rule` and
    `observation`; empty when it is in it."""
    if not isinstance(doc, dict):
        return ["the result is not a JSON object"]
    out = _rule_problems(rule) + _observation_problems(observation)
    if "rule" not in doc:
        out.append("the result does not echo the declared rule")
    elif doc["rule"] != as_written(rule):
        out.append("the result's rule is not the declared rule")
    if "observation" not in doc:
        out.append("the result does not echo the declared observation")
    elif doc["observation"] != as_written(observation):
        out.append("the result's observation is not the declared observation")
    if where := forbidden_keys(doc):
        out.append(f"an observation carries no verdict, parts or why: found at {', '.join(where)}")
    arms = doc.get("arms")
    if not isinstance(arms, dict) or not arms:
        return [*out, "the result names no arms"]
    for a, b in arms.items():
        n = b.get("n") if isinstance(b, dict) else None
        if type(n) is not int or n < 0:
            out.append(f"arm {a}: its n is not a count of trades")
    replays = (observation or {}).get("replays") if isinstance(observation, dict) else None
    for arm in replays or {}:
        if arm not in arms:
            out.append(f"replays names {arm}, not an arm of the result")
    return out
