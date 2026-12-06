"""weeklyput's arms in words (#1798): every setting the config can hold is worded or skipped, each arm
resolves as the paper loop resolves it, and a module-wide setting reads the module's value."""

import copy
import json
from pathlib import Path

from cherrypick.core.armwords import unknown_keys

from cherrypick.weeklyput import armwords, clock, paper_loop

EXAMPLE_PATH = Path(__file__).resolve().parents[1] / "config.example.json"
EXAMPLE = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))


def _rows(doc, arm):
    return {r["key"]: r["value"] for r in next(a for a in doc["arms"] if a["name"] == arm)["rows"]}


def test_every_setting_the_config_or_the_code_holds_is_worded_or_skipped():
    keys = set(EXAMPLE["defaults"]) | set(paper_loop.DEFAULTS) | set(clock.WINDOW_DEFAULTS)
    keys |= {k for block in EXAMPLE["arms"].values() for k in block}
    assert unknown_keys(keys, armwords.TABLE, armwords.SKIP) == []


def test_each_declared_arm_resolves_as_the_loop_does():
    config = copy.deepcopy(EXAMPLE)
    config["arms"]["spread-long3"]["enabled"] = True
    doc = armwords.settings(config)
    states = [(a["name"], a["state"]) for a in doc["arms"]]
    assert states == [("unhedged", "running"), ("spread-long3", "running")]
    naked, spread = _rows(doc, "unhedged"), _rows(doc, "spread-long3")
    assert naked["symbol"] == "SPX, SPY, QQQ, IWM" and spread["symbol"] == "SPY, QQQ, IWM"
    assert naked["legs"] == "sell the put nearest 0.1 delta"
    assert spread["legs"] == "sell the put nearest 0.1 delta, buy the put nearest 0.03 delta below it"
    assert naked["weeklyput:long_delta"] == "none: a naked put" and spread["weeklyput:long_delta"] == "0.03"
    assert naked["expiry"] == "the weekly expiry 7 days out, never a monthly week"
    assert naked["when"] == "15:45 to 15:55 ET, 7 days before the expiry"
    assert naked["weeklyput:max_quote_age_seconds"] == "120 s"
    assert naked["weeklyput:put_band"] == "1.5%, 12%"
    arm = doc["arms"][0]
    # No weekday: a holiday moves the entry session off Friday, so the when row says it instead.
    assert arm["spec"] == {"size": {"contracts": 1}}


def test_an_arm_not_enabled_or_not_sound_is_off_and_says_why():
    config = copy.deepcopy(EXAMPLE)
    config["arms"]["unhedged"]["names"] = ["SPX", "DIA"]
    doc = armwords.settings(config)
    states = {a["name"]: (a["state"], a["reason"]) for a in doc["arms"]}
    assert states["spread-long3"] == ("off", "not enabled")
    assert states["unhedged"][0] == "off" and "DIA" in states["unhedged"][1]
    assert _rows(doc, "unhedged")["symbol"].startswith("its names do not read")


def test_a_module_wide_setting_an_arm_sets_reads_the_module_and_says_the_arm_value_is_not_read():
    config = copy.deepcopy(EXAMPLE)
    config["arms"]["unhedged"]["decision_window_minutes"] = 30
    config["arms"]["unhedged"]["decision_minutes_before_close"] = 60
    doc = armwords.settings(config)
    naked, spread = _rows(doc, "unhedged"), _rows(doc, "spread-long3")
    key = "weeklyput:decision_window_minutes"
    assert naked[key] == "10 min" == spread[key]
    assert naked["when"] == "15:45 to 15:55 ET, 7 days before the expiry"
    assert naked["weeklyput:decision_window_minutes:arm"] == "30 min, not read: the module's value runs"
    assert spread["weeklyput:decision_window_minutes:arm"] == "not set"
    scopes = {r["key"]: r.get("scope") for r in doc["arms"][0]["rows"]}
    assert scopes["weeklyput:decision_window_minutes"] == "module" and scopes["weeklyput:long_delta"] is None


def test_the_window_follows_the_module_defaults():
    config = copy.deepcopy(EXAMPLE)
    config["defaults"]["decision_minutes_before_close"] = 30
    config["defaults"]["decision_window_minutes"] = 20
    assert (
        _rows(armwords.settings(config), "unhedged")["when"] == "15:30 to 15:50 ET, 7 days before the expiry"
    )


def test_an_arm_whose_long_delta_the_loop_refuses_is_off_and_says_so():
    config = copy.deepcopy(EXAMPLE)
    config["arms"]["unhedged"]["long_delta"] = 0.5
    arm = next(a for a in armwords.settings(config)["arms"] if a["name"] == "unhedged")
    assert arm["state"] == "off" and "long_delta" in arm["reason"]


def test_the_size_is_the_arm_s_own_and_the_put_band_falls_back_to_the_code():
    config = copy.deepcopy(EXAMPLE)
    config["arms"]["unhedged"]["quantity"] = 2
    del config["defaults"]["put_band"]
    doc = armwords.settings(config)
    assert doc["arms"][0]["spec"]["size"] == {"contracts": 2}
    assert _rows(doc, "unhedged")["weeklyput:put_band"] == "1.5%, 12%"


def test_a_window_that_does_not_read_is_said_so_and_puts_every_arm_off():
    for bad in ("ten", float("inf"), None):
        config = copy.deepcopy(EXAMPLE)
        config["defaults"]["decision_window_minutes"] = bad
        config["arms"]["spread-long3"]["enabled"] = True
        doc = armwords.settings(config)
        why = f"the window does not read: decision_window_minutes is {bad!r}, not a whole number of minutes"
        assert _rows(doc, "unhedged")["when"] == why
        assert [(a["state"], a["reason"]) for a in doc["arms"]] == [("off", why), ("off", why)]


def test_an_arm_whose_block_does_not_read_is_off_and_the_others_still_read():
    config = copy.deepcopy(EXAMPLE)
    config["arms"]["spread-long3"] = ["not", "a", "block"]
    doc = armwords.settings(config)
    states = {a["name"]: (a["state"], a["reason"]) for a in doc["arms"]}
    assert states["unhedged"] == ("running", None)
    assert states["spread-long3"][0] == "off" and states["spread-long3"][1].startswith("ValueError")
