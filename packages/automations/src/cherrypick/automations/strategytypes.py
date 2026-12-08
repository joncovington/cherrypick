"""What a structure is for, and the members a signal published on shares becomes (#1919, #1914). Pure.

`TYPES` groups the Builder's strategies (`strategies.STRATEGIES`) by what a structure is for, not its
shape. A strategy listed with a `direction` is that strategy bought (`long`) or sold (`short`); one
listed without takes no direction or either.

A rule a source published on shares has no option structure of its own. The scout never chooses one:
the signal becomes one member per structure of `SHARE_SIGNAL_TYPE`, on calls for a `long` signal and
puts for a `short` one (`RIGHT`), each with the settings a person fixed in advance
(`advisor.structures`: per strategy, every Builder setting it takes plus a `size`). A strategy with no
settings there, one missing a setting or naming one it does not take, or settings that name the
signal's own `direction` or `right`, is a problem: no setting is ever filled from a default.
Each member keeps the signal's keys as given and adds only legs, expiry and size: no exit.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Any

from . import strategies

TYPES: dict[str, dict] = {
    "neutral_credit": {
        "label": "Neutral credit in high IV",
        "structures": [
            {"strategy": "strangle", "direction": "short"},
            {"strategy": "straddle", "direction": "short"},
            {"strategy": "iron_condor", "direction": "short"},
            {"strategy": "iron_fly", "direction": "short"},
            {"strategy": "jade_lizard"},
            {"strategy": "option", "direction": "short"},
            {"strategy": "vertical", "direction": "short"},
        ],
    },
    # A back-ratio (more bought than sold) belongs here; the engine has none yet.
    "directional_debit": {
        "label": "Directional debit",
        "structures": [
            {"strategy": "vertical", "direction": "long"},
            {"strategy": "butterfly", "direction": "long"},
        ],
    },
    "two_expiries": {
        "label": "Low IV across two expiries",
        "structures": [{"strategy": "calendar"}, {"strategy": "diagonal"}],
    },
    "ratio_broken_wing": {
        "label": "Omnidirectional ratio and broken wing",
        "structures": [{"strategy": "ratio"}, {"strategy": "broken_wing", "direction": "long"}],
    },
    "stock_backed": {"label": "Stock-backed", "structures": [{"strategy": "covered"}]},
}

#: The type a signal published on shares becomes, and the side each direction of it trades.
SHARE_SIGNAL_TYPE = "directional_debit"
RIGHT = {"long": "call", "short": "put"}
#: The keys a member's structure writes: a signal from the scout carries none of them.
STRUCTURE_KEYS = ("legs", "expiry", "far_expiry", "size")
#: What a member takes from the signal, never from its settings.
SIGNALS_OWN = ("direction", "right")


def buildable(structure: Mapping[str, Any]) -> bool:
    return strategies.STRATEGIES[structure["strategy"]].get("available", True)


def _member(signal: dict, structure: Mapping, right: str, given: Any) -> dict:
    name = structure["strategy"]
    if not isinstance(given, Mapping):
        raise strategies.Refused("no settings in advisor.structures")
    if "size" not in given:
        raise strategies.Refused("no size")
    for key in SIGNALS_OWN:
        if key in given:
            raise strategies.Refused(f"{key} is the signal's, not a setting")
    takes = strategies.STRATEGIES[name]["settings"]
    for key in given:
        if key != "size" and key not in takes:
            raise strategies.Refused(f"{key}: not a setting of {name}")
    for key in takes:
        if key not in SIGNALS_OWN and key not in given:
            raise strategies.Refused(f"no {key}")
    settings = {k: v for k, v in given.items() if k != "size"}
    if "direction" in takes and structure.get("direction"):
        settings["direction"] = structure["direction"]
    if "right" in takes:
        settings["right"] = right
    built = strategies.build(name, settings)
    automation = {**copy.deepcopy(signal), "legs": built["legs"], "expiry": built["expiry"]}
    if "far_expiry" in built:
        automation["far_expiry"] = built["far_expiry"]
    automation["size"] = copy.deepcopy(given["size"])
    return {"strategy": name, "automation": automation}


def members(signal: Mapping[str, Any], direction: str, structures: Mapping[str, Any] | None):
    """([{"strategy", "automation"}], [problem]) for a signal published on shares: one member per
    buildable structure of `SHARE_SIGNAL_TYPE` with settings in `structures`."""
    if direction not in RIGHT:
        return [], ["direction: long or short"]
    carried = [k for k in STRUCTURE_KEYS if k in signal]
    if carried:
        return [], [f"signal carries {', '.join(carried)}: its structure is ours"]
    out, problems = [], []
    for structure in TYPES[SHARE_SIGNAL_TYPE]["structures"]:
        if not buildable(structure):
            continue
        name = structure["strategy"]
        try:
            out.append(_member(dict(signal), structure, RIGHT[direction], (structures or {}).get(name)))
        except strategies.Refused as why:
            problems.append(f"{name}: {why}")
    return out, problems


def answer(req: Any) -> dict[str, Any]:
    """`cli scout-structures`: the request's members, or why there are none."""
    if not (isinstance(req, Mapping) and isinstance(req.get("automation"), Mapping)):
        return {"ok": False, "error": "request: an object with automation, direction and structures"}
    given = req.get("structures")
    if given is not None and not isinstance(given, Mapping):
        return {"ok": False, "error": "structures: an object by strategy"}
    found, problems = members(req["automation"], req.get("direction"), given)
    return {"ok": True, "strategy_type": SHARE_SIGNAL_TYPE, "members": found, "problems": problems}
