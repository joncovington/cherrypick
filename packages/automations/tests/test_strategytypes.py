"""What a structure is for, and the members a signal published on shares becomes (#1919, #1914)."""

from __future__ import annotations

import copy
import io
import json
from datetime import date

import pytest

from cherrypick.automations import cli, drafts, strategies, strategytypes

TODAY = date(2026, 12, 7)
SIGNAL = {
    "symbol": "SPY",
    "entry": {"kind": "time", "at": "15:50", "window": 5},
    "weekdays": [0, 1, 2, 3, 4],
    "exit": {"touch": {"pct": 2}},
    "limits": {"max_open": 1, "per_day": 1},
}
STRUCTURES = {
    "vertical": {"place_by": "delta", "target": 0.5, "width": 5, "dte": 30, "expiries": "all",
                 "size": {"max_risk": 300, "minimum": 0}},
    "butterfly": {"place_by": "delta", "target": 0.3, "width": 5, "dte": 30, "expiries": "all",
                  "size": {"max_risk": 300, "minimum": 0}},
}  # fmt: skip


def test_every_type_names_engine_strategies():
    for name, t in strategytypes.TYPES.items():
        assert t["label"] and t["structures"], name
        for s in t["structures"]:
            assert s["strategy"] in strategies.STRATEGIES, (name, s)
            assert s.get("direction") in (None, "short", "long"), (name, s)
    covered = [s for t in strategytypes.TYPES.values() for s in t["structures"] if s["strategy"] == "covered"]
    assert covered and not strategytypes.buildable(covered[0]), "covered is listed, never built"
    ratios = [s for s in strategytypes.TYPES["directional_debit"]["structures"] if s["strategy"] == "ratio"]
    assert not ratios, "the engine's ratio sells more than it buys: it is not a back-ratio"
    assert strategytypes.SHARE_SIGNAL_TYPE == "directional_debit"
    assert strategytypes.RIGHT == {"long": "call", "short": "put"}


@pytest.mark.parametrize("direction, right", [("long", "call"), ("short", "put")])
def test_members_keep_the_signal_and_take_only_configured_structures(direction, right):
    signal = copy.deepcopy(SIGNAL)
    members, problems = strategytypes.members(signal, direction, STRUCTURES)
    assert problems == [] and signal == SIGNAL, "the signal is read, never changed"
    assert [m["strategy"] for m in members] == ["vertical", "butterfly"]
    for m in members:
        a = m["automation"]
        assert {k: a[k] for k in SIGNAL} == SIGNAL, "the signal's keys as given"
        assert a["size"] == {"max_risk": 300, "minimum": 0}
        assert a["expiry"] == {"kind": "at_least", "days": 30}
        assert {leg["side"] for leg in a["legs"]} == {right}
        assert a["exit"] == SIGNAL["exit"], "no exit added"
        built = strategies.build(
            m["strategy"],
            {
                **{k: v for k, v in STRUCTURES[m["strategy"]].items() if k != "size"},
                "direction": "long",
                "right": right,
            },
        )
        assert a["legs"] == built["legs"], "bought for a debit, on the signal's side"
        out = drafts.draft({}, f"scout-x-{m['strategy']}", a, TODAY)
        assert out["problems"] == [], out["problems"]  # fmt: skip
    vertical = members[0]["automation"]["legs"]
    assert vertical[0]["action"] == "BTO" and vertical[0]["strike"] == {"rule": "delta", "target": 0.5}


def test_a_missing_structure_is_a_problem_not_a_default():
    members, problems = strategytypes.members(SIGNAL, "long", {"vertical": STRUCTURES["vertical"]})
    assert [m["strategy"] for m in members] == ["vertical"]
    assert problems == ["butterfly: no settings in advisor.structures"]
    members, problems = strategytypes.members(SIGNAL, "long", None)
    assert members == [] and problems == [
        "vertical: no settings in advisor.structures", "butterfly: no settings in advisor.structures"
    ]  # fmt: skip
    no_size = {k: v for k, v in STRUCTURES["vertical"].items() if k != "size"}
    sets_side = {**STRUCTURES["vertical"], "right": "put"}
    bad_width = {**STRUCTURES["vertical"], "width": -5}
    for given, problem in [
        (no_size, "vertical: no size"),
        (sets_side, "vertical: right is the signal's, not a setting"),
        (bad_width, "vertical: width: more than 0"),
        ({k: v for k, v in STRUCTURES["vertical"].items() if k != "target"}, "vertical: no target"),
        ({k: v for k, v in STRUCTURES["vertical"].items() if k != "place_by"}, "vertical: no place_by"),
        ({**STRUCTURES["vertical"], "widht": 10}, "vertical: widht: not a setting of vertical"),
    ]:
        members, problems = strategytypes.members(SIGNAL, "long", {"vertical": given, "butterfly": None})
        assert members == [] and problems[0] == problem, problems
    assert strategytypes.members(SIGNAL, "up", STRUCTURES) == ([], ["direction: long or short"])


def test_structure_keys_on_the_signal_are_a_problem():
    members, problems = strategytypes.members({**SIGNAL, "legs": []}, "long", STRUCTURES)
    assert members == [] and problems == ["signal carries legs: its structure is ours"]


def test_the_verb_reads_no_config_and_prints_the_members(monkeypatch, capsys):
    def no_config(*_a, **_k):
        raise AssertionError("scout-structures read this machine's config")

    monkeypatch.setattr(cli.config_mod, "load_config", no_config)
    req = {"automation": SIGNAL, "direction": "long", "structures": STRUCTURES}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(req)))
    assert cli.main(["scout-structures"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and out["strategy_type"] == "directional_debit" and out["problems"] == []
    assert [m["strategy"] for m in out["members"]] == ["vertical", "butterfly"]
    monkeypatch.setattr("sys.stdin", io.StringIO("[]"))
    assert cli.main(["scout-structures"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is False
