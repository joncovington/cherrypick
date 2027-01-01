"""ladder's arms in words (#1798): every setting the config can hold is worded or skipped, each arm
resolves as the paper loop resolves it, a fund's own lot size reads after the arm's, and the hours
read the module's value."""

import copy
import json
from pathlib import Path

from cherrypick.core.armwords import unknown_keys

from cherrypick.ladder import armwords, paper_loop

EXAMPLE_PATH = Path(__file__).resolve().parents[1] / "config.example.json"
EXAMPLE = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))


def _rows(doc, arm):
    return {r["key"]: r["value"] for r in next(a for a in doc["arms"] if a["name"] == arm)["rows"]}


def test_every_setting_the_config_or_the_code_holds_is_worded_or_skipped():
    keys = set(EXAMPLE["defaults"]) | set(paper_loop.DEFAULTS)
    keys |= {k for block in EXAMPLE["arms"].values() for k in block}
    # What the loop itself puts in an arm's params, beyond the config: its name.
    keys |= set(paper_loop.arm_params(EXAMPLE, "chain", EXAMPLE["arms"]["chain"]))
    assert unknown_keys(keys, armwords.TABLE, armwords.SKIP) == []


def test_a_note_beside_the_arms_is_not_an_arm():
    config = copy.deepcopy(EXAMPLE)
    config["arms"]["_note"] = {"entry": "chain", "target": "chain"}
    assert "_note" not in [a["name"] for a in armwords.settings(config)["arms"]]


def test_each_declared_arm_resolves_as_the_loop_does():
    doc = armwords.settings(copy.deepcopy(EXAMPLE))
    assert [(a["name"], a["state"]) for a in doc["arms"]] == [
        ("chain", "running"),
        ("once", "running"),
        ("decay", "running"),
        ("session", "running"),
        ("close-reset", "off"),
        ("live-shadow", "off"),
    ]
    decay = _rows(doc, "decay")
    assert decay["symbol"] == "TQQQ"
    assert decay["legs"] == "buy shares of the fund in lots, each lot sold on its own"
    assert decay["expiry"] == "none: held until its target"
    assert decay["when"] == "08:15 to 20:00 ET"
    assert (decay["ladder:entry"], decay["ladder:target"]) == ("once", "decay")
    assert (decay["ladder:drop"], decay["ladder:gain"]) == ("7%", "4%")
    assert decay["ladder:lot_dollars"] == "$1000" and decay["ladder:min_shares"] == "3"
    assert doc["arms"][0]["spec"] == {"weekdays": [0, 1, 2, 3, 4]}


def test_a_fund_that_sizes_its_own_lots_reads_after_the_arm_s_value_in_every_arm():
    config = copy.deepcopy(EXAMPLE)
    config["names"]["SOXL"] = {"lot_dollars": 500, "max_open_lots": 2}
    config["arms"]["chain"]["lot_dollars"] = 750
    doc = armwords.settings(config)
    chain, once = _rows(doc, "chain"), _rows(doc, "once")
    assert chain["ladder:lot_dollars"] == "$750 · SOXL: $500"
    assert once["ladder:lot_dollars"] == "$1000 · SOXL: $500"
    assert once["ladder:max_open_lots"] == "3 · SOXL: 2"
    assert once["ladder:min_shares"] == "3"
    assert chain["symbol"] == "TQQQ, SOXL"


def test_the_hours_read_the_module_and_an_arm_that_sets_them_is_told_it_is_not_read():
    config = copy.deepcopy(EXAMPLE)
    config["defaults"]["session_start"] = "09:30"
    config["arms"]["chain"]["session_end"] = "16:00"
    doc = armwords.settings(config)
    chain, once = _rows(doc, "chain"), _rows(doc, "once")
    assert chain["when"] == "09:30 to 20:00 ET" == once["when"]
    assert chain["ladder:session_end"] == "20:00 ET"
    assert chain["ladder:session_end:arm"] == "16:00 ET, not read: the module's value runs"
    assert once["ladder:session_end:arm"] == "not set"


def test_an_arm_not_enabled_or_with_a_rule_the_loop_skips_is_off_and_says_why():
    config = copy.deepcopy(EXAMPLE)
    config["arms"]["once"]["enabled"] = False
    config["arms"]["decay"]["target"] = "trail"
    config["arms"]["session"] = ["not", "a", "block"]
    states = {a["name"]: (a["state"], a["reason"]) for a in armwords.settings(config)["arms"]}
    assert states["chain"] == ("running", None)
    assert states["once"] == ("off", "not enabled")
    assert states["decay"][0] == "off" and "'trail'" in states["decay"][1]
    assert states["session"][0] == "off" and states["session"][1].startswith("ValueError")


def test_a_disabled_arm_is_off_for_that_even_with_a_rule_the_loop_does_not_know():
    config = copy.deepcopy(EXAMPLE)
    config["arms"]["decay"].update(enabled=False, target="trail")
    arm = next(a for a in armwords.settings(config)["arms"] if a["name"] == "decay")
    assert (arm["state"], arm["reason"]) == ("off", "not enabled")


def test_every_setting_a_fund_may_set_is_worded_by_fund():
    assert set(armwords.BY_FUND) == set(paper_loop.FUND_KEYS)


def test_the_loop_still_skips_an_arm_whose_rule_it_does_not_know():
    config = copy.deepcopy(EXAMPLE)
    config["arms"]["decay"]["target"] = "trail"
    assert "decay" not in paper_loop.arms(config) and "chain" in paper_loop.arms(config)


def _follower_config():
    config = copy.deepcopy(EXAMPLE)
    config["names"]["SOXL"] = {"lot_dollars": 500}
    config["arms"]["live-shadow"] = {"follows_live": True}
    config["live"].update(
        symbols=["SOXL"],
        lot_dollars=250,
        max_open_lots=2,
        max_open_lots_total=2,
        max_open_dollars=600,
        max_open_lots_per_group=2,
        session_start="09:30",
        disarm_at="16:00",
    )
    return config


def test_a_follower_reads_the_live_settings():
    doc = armwords.settings(_follower_config())
    arm = next(a for a in doc["arms"] if a["name"] == "live-shadow")
    assert arm["state"] == "running"
    rows = _rows(doc, "live-shadow")
    assert rows["symbol"] == "SOXL"
    assert rows["when"] == "09:30 to 16:00 ET"
    assert rows["ladder:follows"] == "session"
    assert (rows["ladder:entry"], rows["ladder:target"]) == ("session", "fixed")
    assert rows["ladder:lot_dollars"] == "$250"  # no fund's own size after it
    assert rows["ladder:max_open_lots"] == "2" and rows["ladder:max_open_lots_total"] == "2"
    assert rows["ladder:max_open_dollars"] == "$600" and rows["ladder:max_open_lots_per_group"] == "2"
    # The rule arms keep their own rows.
    assert _rows(doc, "session")["ladder:lot_dollars"] == "$1000 · SOXL: $500"


def test_an_unresolvable_follower_reads_off_with_why():
    config = _follower_config()
    config["live"]["symbols"] = ["XYZ"]
    arm = next(a for a in armwords.settings(config)["arms"] if a["name"] == "live-shadow")
    assert arm["state"] == "off" and "XYZ" in arm["reason"]
    config = _follower_config()
    config["arms"]["live-shadow"]["lot_dollars"] = 100
    arm = next(a for a in armwords.settings(config)["arms"] if a["name"] == "live-shadow")
    assert arm["state"] == "off" and "lot_dollars" in arm["reason"]


def test_every_setting_a_follower_holds_is_worded_or_skipped():
    keys = set(paper_loop.arms(_follower_config())["live-shadow"]) | set(paper_loop.FOLLOWER_KEYS)
    assert unknown_keys(keys, armwords.TABLE, armwords.SKIP) == []


def test_a_funds_own_levels_read_after_the_arms(tmp_path):
    config = copy.deepcopy(EXAMPLE)
    config["names"]["SOXL"] = {}
    config["arms"]["once"]["levels"] = {"TQQQ": {"drop": 0.04, "gain": 0.02}, "SOXL": {"gain": 0.03}}
    config["arms"]["chain"]["levels"] = {"TQQQ": {"drop": 4}}
    doc = armwords.settings(config)
    once = _rows(doc, "once")
    assert once["ladder:drop"] == "7% · TQQQ: 4%"
    assert once["ladder:gain"] == "4% · TQQQ: 2% · SOXL: 3%"
    assert _rows(doc, "decay")["ladder:drop"] == "7%"
    chain = next(a for a in doc["arms"] if a["name"] == "chain")
    assert chain["state"] == "off" and "levels.TQQQ.drop 4" in json.dumps(chain)


def test_an_arms_own_funds_are_its_symbol_row_and_no_other_funds_size_is_on_it():
    config = copy.deepcopy(EXAMPLE)
    config["names"]["SOXL"] = {"lot_dollars": 500}
    config["arms"]["once"]["symbols"] = ["TQQQ"]
    config["arms"]["chain"]["symbols"] = []
    doc = armwords.settings(config)
    assert _rows(doc, "once")["symbol"] == "TQQQ" and _rows(doc, "decay")["symbol"] == "TQQQ, SOXL"
    assert "SOXL" not in _rows(doc, "once")["ladder:lot_dollars"]
    assert "SOXL: $500" in _rows(doc, "decay")["ladder:lot_dollars"]
    chain = next(a for a in doc["arms"] if a["name"] == "chain")
    assert chain["state"] == "off" and "symbols" in chain["reason"]
    assert unknown_keys({"symbols"}, armwords.TABLE, armwords.SKIP) == []
