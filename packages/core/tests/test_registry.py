"""#1579: which arms a module runs now, and that anything else is history, with no prefix check."""

from __future__ import annotations

import json

from cherrypick.core import registry


def _write(d, name, doc):
    (d / name).write_text(json.dumps(doc), encoding="utf-8")


def test_each_module_shape_is_read(tmp_path, monkeypatch):
    monkeypatch.delenv("MEIC_RISK_CONFIG", raising=False)
    _write(tmp_path, "bwb.json", {"books": {"control": {}, "delta": {"enabled": False}, "_note": "why"}})
    _write(tmp_path, "meic.json", {"profiles": {"not-this": {}}})
    _write(tmp_path, "meic.risk.json", {"profiles": {"control": {}, "width-5": {}}})
    _write(tmp_path, "earnings.json", {"strategies": {"iron_fly": {}, "iron_condor": {}}})
    _write(tmp_path, "calendars.json", {"books": {"control": {}, "path": {}}, "dividends": {"SPY": {}}})
    _write(tmp_path, "automations.json", {"automations": {"iron-fly-1000": {}}, "groups": {"g": {}}})
    got = registry.registries(["bwb", "meic", "earnings", "calendars", "automations"], tmp_path)
    # An arm switched off is still in the registry: not history. A `_` note is no arm.
    assert got["bwb"] == {"control", "delta"}
    assert got["meic"] == {"control", "width-5"}  # its registry file, not meic.json
    assert got["earnings"] == {
        "strat_test:iron_fly",
        "strat_test:iron_condor",
        "filtered:iron_fly",
        "filtered:iron_condor",
        "exit:protect-breakeven:iron_condor",
    }
    assert got["calendars"] == {"control", "path", "friday:control", "friday:path"}
    assert got["automations"] == {"iron-fly-1000"}


def test_meic_follows_its_env_var(tmp_path, monkeypatch):
    other = tmp_path / "elsewhere.json"
    other.write_text(json.dumps({"profiles": {"pm-200": {}}}), encoding="utf-8")
    monkeypatch.setenv("MEIC_RISK_CONFIG", str(other))
    assert registry.module_arms("meic", tmp_path) == {"pm-200"}


def test_a_config_that_cannot_say_is_none_and_makes_nothing_history(tmp_path):
    _write(tmp_path, "pmcc.json", {"dividends": {"AMD": {}}})  # names no registry
    _write(tmp_path, "curve.json", {"books": {}})  # an empty registry says nothing either
    (tmp_path / "bwb.json").write_text("{not json", encoding="utf-8")
    got = registry.registries(["pmcc", "curve", "bwb", "flies"], tmp_path)
    assert got == {"pmcc": None, "curve": None, "bwb": None, "flies": None}
    assert not registry.is_history("advised:anything", None)


def test_history_is_an_arm_the_registry_does_not_hold():
    reg = frozenset({"control", "shield"})
    assert registry.is_history("roll", reg)  # deleted from the config
    assert registry.is_history("advised:tv-exit", reg)  # a past advisor book, no prefix needed
    assert not registry.is_history("shield", reg)


def test_the_filtered_arm_is_a_registry_arm_of_its_two_strategies():
    doc = {"strategies": {"iron_fly": {}, "directional_credit_spread": {}}}
    arms = registry.arms_in("earnings", doc)
    assert "filtered:iron_fly" in arms
    assert not registry.is_history("filtered:iron_fly", arms)
    assert "filtered:directional_credit_spread" not in arms
    assert "filtered:iron_condor" not in arms  # its strategy is not configured
    assert registry.is_history("advised:x:iron_fly", arms)


def test_the_exit_arm_is_a_registry_arm_of_the_condor_alone():
    arms = registry.arms_in("earnings", {"strategies": {"iron_condor": {}, "iron_fly": {}}})
    assert "exit:protect-breakeven:iron_condor" in arms
    assert not registry.is_history("exit:protect-breakeven:iron_condor", arms)
    assert not any(a.startswith("exit:") and a.endswith("iron_fly") for a in arms)
    assert not any(
        a.startswith("exit:") for a in registry.arms_in("earnings", {"strategies": {"iron_fly": {}}})
    )
