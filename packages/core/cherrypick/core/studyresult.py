"""The one result shape a study script judges itself in, so the queue can record its verdict (#1766).

A study's result file carries, beside whatever else it reports:

    {
      "rule": {...},                       # the script's declared RULE (or FORECAST_RULE), echoed
      "arms": {"<arm>": {"n": 40, "verdict": "fail", "why": "one line"}, ...},
      "verdict": {"<arm>": "fail", ...},   # each arm's word again; "smoke" on a smoke
    }

`problems(doc, rule)` lists what keeps a result from that shape, against the rule the script declares;
`verdicts` gives each arm's word or refuses with every problem. `declared_rule(source)` reads the rule
from a script's source as a literal, never running it, as it is written to JSON (a tuple becomes a
list), so it compares with the rule a result echoes.

The research queue holds a smoke to the shape, so a study that could not be recorded fails in
minutes, the register records a finished study by it, and the study scaffold's test holds a new
script to it: all three call these functions, so none is looser than another. The words are only
`pass`, `fail` and `no verdict`; a reason may carry figures, since it is written only on this machine.
"""

from __future__ import annotations

import ast
import json

WORDS = ("pass", "fail", "no verdict")
RULE_NAMES = ("RULE", "FORECAST_RULE")


class Unrecordable(ValueError):
    """A result, or a script's rule, the queue cannot record a verdict from."""


def as_written(value):
    """`value` as a result file holds it once written to JSON and read back."""
    return json.loads(json.dumps(value, default=str))


def declared_rule(source: str):
    """The script's module-level RULE or FORECAST_RULE literal, as written to JSON. `Unrecordable`
    when it does not parse, declares neither or both, or the one it declares is not a literal."""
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
            if isinstance(t, ast.Name) and t.id in RULE_NAMES:
                found[t.id] = node.value
    if not found:
        raise Unrecordable("the script declares neither RULE nor FORECAST_RULE")
    if len(found) > 1:
        raise Unrecordable("the script declares both RULE and FORECAST_RULE")
    name, value = found.popitem()
    try:
        return as_written(ast.literal_eval(value))
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        raise Unrecordable(f"{name} is not a literal") from None


def problems(doc, rule) -> list[str]:
    """What keeps `doc` from the shape, judged against the declared `rule`; empty when it is in it."""
    if not isinstance(doc, dict):
        return ["the result is not a JSON object"]
    out = []
    if "rule" not in doc:
        out.append("the result does not echo the declared rule")
    elif doc["rule"] != as_written(rule):
        out.append("the result's rule is not the declared rule")
    arms = doc.get("arms")
    if not isinstance(arms, dict) or not arms:
        return [*out, "the result names no arms"]
    words = {}
    for a, b in arms.items():
        if not isinstance(b, dict):
            out.append(f"arm {a} is not an object")
            continue
        n = b.get("n")
        if type(n) is not int or n < 0:
            out.append(f"arm {a}: its n is not a count of trades")
        if b.get("verdict") not in WORDS:
            out.append(f"arm {a}: its verdict is not one of {', '.join(WORDS)}")
        why = b.get("why")
        if not isinstance(why, str) or not why.strip() or "\n" in why:
            out.append(f"arm {a}: its why is not one line")
        words[a] = b.get("verdict")
    if not (doc.get("smoke") is True and doc.get("verdict") == "smoke") and doc.get("verdict") != words:
        out.append("the result's verdict does not name each arm's word")
    return out


def verdicts(doc, rule) -> dict[str, str]:
    """Each arm's word from a result in the shape; `Unrecordable` with every problem otherwise."""
    found = problems(doc, rule)
    if found:
        raise Unrecordable("; ".join(found))
    return {a: b["verdict"] for a, b in doc["arms"].items()}
