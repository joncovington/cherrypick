"""earnings' arms in words (#1798): every setting the config or the code holds is worded or skipped,
each strategy reads as the harness resolves it, a setting its code never reads says so, and each arm's
state follows the harness's own dates."""

import copy
import importlib
import inspect
import json
from pathlib import Path

import pytest
from cherrypick.core.armwords import unknown_keys
from cherrypick.core.registry import arms_in

from cherrypick.earnings import armwords, management, scanner, sizing
from cherrypick.earnings.rank_strategies import STRATEGY_REGISTRY

EXAMPLE = json.loads(
    (Path(__file__).resolve().parents[1] / "config" / "config.example.json").read_text(encoding="utf-8")
)
NAMES = [entry["name"] for entry in STRATEGY_REGISTRY]
TODAY = "2026-12-07"


def _module(name):
    return importlib.import_module(f"cherrypick.earnings.strategies.{name}")


def _evidence(name):
    """What the example and the code hold for a strategy: its block, its code values, its exit's."""
    block = {k for k in EXAMPLE["strategies"][name] if not k.startswith("_")}
    return block | set(_module(name).DEFAULTS) | set(_module(name).EXIT_DEFAULTS)


def _doc(config=None, session=TODAY):
    return armwords.settings(copy.deepcopy(config or EXAMPLE), session)


def _rows(doc, name):
    arm = next(a for a in doc["arms"] if a["name"] == f"strat_test:{name}")
    return {r["label"]: r["value"] for r in arm["rows"]}


def test_every_setting_the_config_or_the_code_holds_is_worded_or_skipped():
    keys = set(EXAMPLE) | set(EXAMPLE["management"]) | set(management.POLICY_DEFAULTS)
    keys |= {k for block in EXAMPLE["strategies"].values() for k in block}
    keys |= set(scanner.MODULE_DEFAULTS) | set(scanner.SCREEN_DEFAULTS) | set(sizing.DEFAULTS)
    keys |= {k for name in NAMES for k in _evidence(name)}
    assert unknown_keys(keys, armwords.TABLE, armwords.SKIP) == []


@pytest.mark.parametrize("name", NAMES)
def test_each_strategy_reads_what_its_block_and_code_hold_and_no_more(name):
    """Both ways: a key its block or code holds is one it reads, and one it reads is held there or is
    one it reads only when set, so "does not apply" is said only of a setting nothing of the
    strategy's names."""
    reads = set(armwords.COMMON) | set(armwords.OWN[name])
    assert _evidence(name) <= reads
    assert set(armwords.OWN[name]) <= _evidence(name) | set(armwords.OPTIONAL.get(name, {}))


def test_every_registered_strategy_is_worded_and_has_its_legs():
    assert set(armwords.OWN) == set(NAMES) == set(armwords.LEGS)


@pytest.mark.parametrize("name", NAMES)
def test_the_same_session_backstop_applies_where_the_strategy_s_close_reads_it(name):
    reads = "exit_after_announcement_minutes" in inspect.getsource(_module(name).evaluate_position)
    assert (name in armwords.POLICY_FOR["exit_after_announcement_minutes"]) is reads


def test_the_arms_are_the_registry_s_names_for_the_config():
    names = {a["name"] for a in _doc()["arms"]}
    # The filtered arm (#2110) is worded once it opens (PR 2); until then the explainer names the strategy arms.
    strategy_arms = {a for a in arms_in("earnings", EXAMPLE) if a.startswith("strat_test:")}
    assert names == strategy_arms == {f"strat_test:{n}" for n in NAMES}


def test_a_strategy_reads_its_block_over_the_shared_defaults_over_the_code():
    config = copy.deepcopy(EXAMPLE)
    config["strategy_defaults"] = {"min_price": 20.0, "wing_width_multiple_low": 2.0}
    del config["strategies"]["iron_fly"]["min_price"]
    del config["strategies"]["iron_condor"]["wing_width_multiple_low"]
    del config["strategies"]["iron_condor"]["min_price"]
    del config["strategies"]["directional_credit_spread"]["wing_width_multiple_low"]
    config["strategy_defaults"].pop("wing_width_multiple_low")
    doc = _doc(config)
    assert _rows(doc, "iron_fly")["Share price at least"] == "$20"  # the shared defaults
    assert _rows(doc, "iron_condor")["Share price at least"] == "$20"
    assert _rows(doc, "iron_condor")["Wings in the low band"] == "2.5×"  # the code's own
    assert _rows(doc, "double_calendar")["Share price at least"] == "$10"  # its own block


def test_a_strategy_s_own_value_wins_over_the_code_s():
    config = copy.deepcopy(EXAMPLE)
    config["strategies"]["iron_fly"]["wing_width_multiple_low"] = 2.2
    assert _rows(_doc(config), "iron_fly")["Wings in the low band"] == "2.2×"


def test_the_policy_reads_its_defaults_then_management_then_the_strategy_s_own():
    config = copy.deepcopy(EXAMPLE)
    config["management"]["iron_fly"] = {"hold_winners_max_days": 1}
    doc = _doc(config)
    assert _rows(doc, "iron_fly")["Hold winners at most, sessions"] == "1"
    assert _rows(doc, "iron_condor")["Hold winners at most, sessions"] == "3"
    assert _rows(doc, "iron_fly")["The spread gate waits at most"] == "30 min"  # the policy's default
    assert _rows(doc, "iron_fly")["Close at the latest after"] == "14400 min"  # never the top-level 240


def test_what_a_strategy_cannot_use_or_run_without_says_so():
    config = copy.deepcopy(EXAMPLE)
    del config["strategies"]["iron_fly"]["min_combined_open_interest"]
    doc = _doc(config)
    fly, calendar, fly_em = (
        _rows(doc, "iron_fly"),
        _rows(doc, "atm_calendar"),
        _rows(doc, "expected_move_butterfly"),
    )
    assert fly["Open interest at least"] == "not set: the screen stops on it"
    assert _rows(doc, "iron_condor")["Risk a trade, of capital"] == "not set: this arm can't size"
    assert calendar["Move dispersion at most"] == "no cap"
    assert calendar["Hold winners at most, sessions"] == "does not apply"
    assert (fly["Stop, of the debit"], fly_em["Stop, a multiple of the credit"]) == ("does not apply",) * 2
    assert fly_em["Take profit, of the fly's width"] == "50%"


def test_the_shared_rows_and_the_size_the_automation_format_says():
    doc = _doc()
    fly = next(a for a in doc["arms"] if a["name"] == "strat_test:iron_fly")
    assert fly["spec"] == {
        "weekdays": [0, 1, 2, 3, 4],
        "size": {"allocation_pct": 2.0, "allocation": 10000, "max_contracts": 1},
    }
    rows = _rows(doc, "iron_fly")
    assert rows["When"] == "15:35 to 15:55 ET, at the close before the announcement"
    assert rows["Expiry"] == "the first expiry on or after the reaction day, at most 9 days out"
    assert _rows(doc, "double_calendar")["Expiry"].endswith("against a monthly at least 21 days later")
    condor = next(a for a in doc["arms"] if a["name"] == "strat_test:iron_condor")
    assert "size" not in condor["spec"]


def test_the_scan_clock_and_capital_read_the_module_and_an_arm_that_sets_one_is_told_it_is_not_read():
    config = copy.deepcopy(EXAMPLE)
    del config["entry_scan_at"]
    config["entry_window_start"] = "15:40"
    config["strategies"]["iron_fly"]["available_capital_paper_mode"] = 1
    doc = _doc(config)
    fly, condor = _rows(doc, "iron_fly"), _rows(doc, "iron_condor")
    assert fly["Entry scan from"] == condor["Entry scan from"] == "15:40 ET"
    assert fly["Capital"] == "$10000"
    assert fly["Capital, set on this arm"] == "$1, not read: the module's value runs"
    assert condor["Capital, set on this arm"] == "not set"


@pytest.mark.parametrize(
    ("session", "states"),
    [
        ("2026-10-13", {"atm_calendar": "running", "expected_move_butterfly": "off"}),
        ("2026-10-14", {"atm_calendar": "running", "expected_move_butterfly": "running"}),
        ("2026-10-15", {"atm_calendar": "retired", "broken_wing_butterfly": "running"}),
        ("2026-10-26", {"broken_wing_butterfly": "retired", "double_calendar": "retired"}),
    ],
)
def test_each_arm_s_state_follows_the_harness_s_dates(session, states):
    doc = _doc(session=session)
    got = {a["name"].split(":")[1]: a["state"] for a in doc["arms"]}
    assert {k: got[k] for k in states} == states


def test_why_an_arm_is_off_or_retired():
    doc = _doc(session="2026-10-13")
    reasons = {a["name"].split(":")[1]: a["reason"] for a in doc["arms"]}
    assert reasons["expected_move_butterfly"] == "starts 2026-10-14"
    assert reasons["iron_fly"] is None
    assert _doc()["arms"][1]["reason"] == "retired from 2026-10-15"


def test_a_missing_block_stops_every_entry_and_an_unknown_strategy_is_listed_off():
    config = copy.deepcopy(EXAMPLE)
    del config["strategies"]["iron_condor"]
    config["strategies"]["strangle"] = {"min_price": 5}
    doc = _doc(config)
    by_name = {a["name"].split(":")[1]: (a["state"], a["reason"]) for a in doc["arms"]}
    assert by_name["iron_fly"] == ("off", "no entry runs: the config has no block for iron_condor")
    assert by_name["atm_calendar"][0] == "retired"
    assert by_name["strangle"] == ("off", "not a strategy the harness runs")
    assert _rows(doc, "strangle")["Share price at least"] == "does not apply"


def test_the_shared_defaults_are_no_arm_s_own_and_the_config_is_left_as_it_was():
    config = copy.deepcopy(EXAMPLE)
    config["strategy_defaults"] = {"available_capital_paper_mode": 1, "a_key_of_its_own": 1}
    before = copy.deepcopy(config)
    doc = armwords.settings(config, TODAY)
    assert config == before
    labels = {r["label"] for a in doc["arms"] for r in a["rows"]}
    assert "Capital, set on this arm" not in labels and "a_key_of_its_own" not in labels


def test_a_management_block_that_does_not_read_puts_that_arm_off_and_the_rest_still_read():
    config = copy.deepcopy(EXAMPLE)
    config["management"]["iron_condor"] = 5
    by_name = {a["name"].split(":")[1]: a for a in _doc(config)["arms"]}
    assert by_name["iron_condor"]["state"] == "off"
    assert by_name["iron_condor"]["reason"].startswith("TypeError")
    assert by_name["directional_credit_spread"]["state"] == "running"


def test_a_strategy_block_that_does_not_read_stops_every_entry_as_the_harness_would():
    """The harness merges every block on loading, so one that does not merge stops them all."""
    config = copy.deepcopy(EXAMPLE)
    config["strategies"]["iron_fly"] = "not a block"
    by_name = {a["name"].split(":")[1]: a for a in _doc(config)["arms"]}
    assert by_name["iron_condor"]["state"] == "off"
    assert by_name["iron_condor"]["reason"].startswith("no entry runs: the config does not load: TypeError")
    assert by_name["atm_calendar"]["state"] == "retired"


def test_the_size_share_is_the_decimal_one_and_a_share_that_is_no_number_gives_no_size():
    config = copy.deepcopy(EXAMPLE)
    config["strategies"]["iron_fly"]["max_risk_per_trade_pct"] = 0.07
    config["strategies"]["expected_move_butterfly"]["max_risk_per_trade_pct"] = "lots"
    by_name = {a["name"].split(":")[1]: a for a in _doc(config)["arms"]}
    assert by_name["iron_fly"]["spec"]["size"]["allocation_pct"] == 7.0
    assert "size" not in by_name["expected_move_butterfly"]["spec"]
    assert _rows(_doc(config), "expected_move_butterfly")["Risk a trade, of capital"] == "lots"


def test_the_merge_carries_the_screen_into_each_block_and_leaves_a_config_without_strategies_alone():
    merged = scanner.merged_config(EXAMPLE)
    assert all(b["_symbol_screen"] == EXAMPLE["symbol_screen"] for b in merged["strategies"].values())
    assert scanner.merged_config({"symbol_screen": {}}) == {"symbol_screen": {}}


def test_a_code_default_the_strategy_never_reads_does_not_apply():
    rows = _rows(_doc(), "iron_fly")
    assert rows["Skew read at delta"] == "does not apply"


@pytest.mark.parametrize(
    "name", ["iron_fly", "iron_condor", "directional_credit_spread", "broken_wing_butterfly"]
)
def test_the_overnight_policy_applies_to_each_strategy_held_overnight(name):
    rows = _rows(_doc(), name)
    assert rows["Hold winners at most, sessions"] != "does not apply"
    assert rows["Close losers the first morning"] != "does not apply"


def test_the_size_caps_the_contracts_the_module_sets():
    config = copy.deepcopy(EXAMPLE)
    config["max_contracts_per_leg"] = 3
    fly = next(a for a in _doc(config)["arms"] if a["name"] == "strat_test:iron_fly")
    assert fly["spec"]["size"]["max_contracts"] == 3


def test_the_shared_defaults_and_the_live_block_are_skipped_not_worded():
    assert unknown_keys({"strategy_defaults", "live"}, armwords.TABLE, armwords.SKIP) == []


def test_every_setting_every_strategy_reads_is_held_by_the_example_or_the_code():
    held = set(EXAMPLE.get("strategy_defaults", {}))
    held |= set(scanner.SCREEN_DEFAULTS) | set(sizing.DEFAULTS)
    held |= {k for block in EXAMPLE["strategies"].values() for k in block}
    held |= {k for name in NAMES for k in _evidence(name)}
    assert set(armwords.COMMON) <= held


def test_a_strategies_entry_that_is_no_block_of_strategies_says_so():
    config = copy.deepcopy(EXAMPLE)
    config["strategies"] = ["iron_fly"]
    doc = _doc(config)
    assert {a["name"] for a in doc["arms"]} == {f"strat_test:{n}" for n in NAMES}
    fly = next(a for a in doc["arms"] if a["name"] == "strat_test:iron_fly")
    assert "strategies is not a block of strategies" in fly["reason"]


def test_a_module_wide_value_set_in_the_strategy_s_management_block_is_told_it_is_not_read():
    config = copy.deepcopy(EXAMPLE)
    config["management"]["iron_fly"] = {"available_capital_paper_mode": 1}
    assert (
        _rows(_doc(config), "iron_fly")["Capital, set on this arm"] == "$1, not read: the module's value runs"
    )


def test_a_block_that_does_not_read_is_the_reason_given_even_when_another_block_is_missing():
    config = copy.deepcopy(EXAMPLE)
    config["management"]["iron_condor"] = 5
    del config["strategies"]["iron_fly"]
    by_name = {a["name"].split(":")[1]: a for a in _doc(config)["arms"]}
    assert by_name["iron_condor"]["reason"].startswith("TypeError")
    assert (
        by_name["directional_credit_spread"]["reason"]
        == "no entry runs: the config has no block for iron_fly"
    )


def test_an_expiry_limit_that_is_not_set_is_said_beside_the_expiry_not_spliced_into_it():
    config = copy.deepcopy(EXAMPLE)
    del config["strategies"]["iron_fly"]["max_front_expiration_days"]
    config.setdefault("strategy_defaults", {}).pop("max_front_expiration_days", None)
    expiry = _rows(_doc(config), "iron_fly")["Expiry"]
    assert (
        expiry
        == "the first expiry on or after the reaction day; its limit in days: not set: the screen stops on it"
    )
