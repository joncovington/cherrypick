"""pmcc's arms in words (#1798): every setting the config or the code holds is worded or skipped, each
arm reads as the loop resolves it, a setting its lifecycle never reads says so, and each arm's state is
the loop's own roster for the day."""

import copy
import json
from pathlib import Path

import pytest
from cherrypick.core.armwords import unknown_keys

from cherrypick.pmcc import armwords, clock, engine, management, paper_loop, provider

EXAMPLE = json.loads(
    (Path(__file__).resolve().parents[1] / "config.example.json").read_text(encoding="utf-8")
)
TODAY = "2026-10-27"


def _enabled(config=None, **blocks):
    """The example with every arm enabled, then `blocks` laid over the arms they name."""
    config = copy.deepcopy(config or EXAMPLE)
    for arm, block in config["books"].items():
        block["enabled"] = True
        block.update(blocks.get(arm, {}))
    return config


def _doc(config=None, session=TODAY):
    return armwords.settings(copy.deepcopy(config or EXAMPLE), session)


def _arm(doc, name):
    return next(a for a in doc["arms"] if a["name"] == name)


def _rows(doc, name):
    return {r["label"]: r["value"] for r in _arm(doc, name)["rows"]}


def test_every_setting_the_config_or_the_code_holds_is_worded_or_skipped():
    keys = set(EXAMPLE) | set(EXAMPLE["defaults"]) | set(management.PARAM_DEFAULTS)
    keys |= {k for block in EXAMPLE["books"].values() for k in block}
    keys |= {k for rules in engine.ARM_RULES.values() for k in rules}
    keys |= set(armwords.CODE) | set(engine.MODULE_DEFAULTS) | {"wind_down", "quantity", "arms"}
    assert unknown_keys(keys, armwords.TABLE, armwords.SKIP) == []


def test_the_arms_are_the_loop_s_and_the_config_s():
    config = copy.deepcopy(EXAMPLE)
    config["books"]["extra"] = {"enabled": True}
    doc = _doc(config)
    assert [a["name"] for a in doc["arms"]] == [*engine.ARMS, "extra"]
    assert (_arm(doc, "extra")["state"], _arm(doc, "extra")["reason"]) == ("off", "not an arm the loop runs")


@pytest.mark.parametrize(
    ("config", "session"),
    [
        (EXAMPLE, TODAY),
        (_enabled(), "2026-10-25"),
        (_enabled(), "2026-10-26"),
        ({**copy.deepcopy(EXAMPLE), "books": {}}, TODAY),
        (_enabled(control={"enabled": False}, shield={"from": "2026-11-02"}), TODAY),
    ],
)
def test_the_arms_that_run_are_the_loop_s_roster_for_the_day(monkeypatch, config, session):
    monkeypatch.setattr(paper_loop, "_log", lambda _m: None)
    running = [a["name"] for a in _doc(config, session)["arms"] if a["state"] == "running"]
    assert running == paper_loop.session_books(copy.deepcopy(config), session)


def test_why_an_arm_is_off():
    doc = _doc(_enabled(shield={"enabled": False}, shield_guard={"from": "2026-11-02"}))
    reasons = {a["name"]: a["reason"] for a in doc["arms"]}
    assert reasons == {
        "control": None,
        "shield": "not enabled",
        "shield_hold": None,
        "shield_guard": "starts 2026-11-02",
    }


def test_winding_down_puts_every_arm_that_would_run_off_and_says_so():
    config = _enabled(shield={"enabled": False})
    config["defaults"]["wind_down"] = True
    doc = _doc(config)
    assert doc["note"] == armwords.NOTE
    assert {a["name"]: (a["state"], a["reason"]) for a in doc["arms"]} == {
        "control": ("off", "winding down: no arm enters"),
        "shield": ("off", "not enabled"),
        "shield_hold": ("off", "winding down: no arm enters"),
        "shield_guard": ("off", "winding down: no arm enters"),
    }
    assert _doc(_enabled())["note"] is None


def test_an_arm_reads_its_block_over_its_rules_over_defaults_over_the_code():
    config = copy.deepcopy(EXAMPLE)
    for key in ("long_delta_min", "short_dte_min", "max_long_extrinsic"):
        del config["defaults"][key]
    config["books"]["shield"]["long_delta_min"] = 0.89
    doc = _doc(config)
    control, shield, guard = _rows(doc, "control"), _rows(doc, "shield"), _rows(doc, "shield_guard")
    assert control["Long call delta at least"] == "0.85"  # the code's
    assert control["Short call expiry at least, days"] == "5"  # the clock's
    assert control["Long call extrinsic at most, a share, with no delta"] == "$0.15"
    assert shield["Long call delta at least"] == "0.89"  # its own block over its rules
    assert guard["Long call delta at least"] == "0.88"  # its rules over defaults
    assert control["Long call delta at most"] == "0.9"  # defaults over the code


def test_what_an_arm_s_lifecycle_never_reads_says_so():
    doc = _doc()
    control, shield = _rows(doc, "control"), _rows(doc, "shield")
    for label in (
        "Early roll at time value gone",
        "Stop, of the long call's cost",
        "First entries a session",
    ):
        assert control[label] == "does not apply"
    assert control["Short call delta nearest"] == "does not apply"
    assert control["Year-long call expiry at least, days"] == "does not apply"
    for label in ("Close early on time value", "Long call expiry at least, days"):
        assert shield[label] == "does not apply"
    assert (shield["Early roll at time value gone"], shield["Stop, of the long call's cost"]) == (
        "85%",
        "30%",
    )
    assert _rows(doc, "shield_hold")["Early roll at time value gone"] == "off"


def test_a_weekly_arm_that_picks_its_short_by_delta_reads_the_delta_and_a_block_s_lifecycle_rules():
    config = copy.deepcopy(EXAMPLE)
    config["books"]["control"]["short_rule"] = "delta"
    control = _rows(_doc(config), "control")
    assert control["Short call delta nearest"] == "0.7"
    assert (
        control["Legs"] == "buy a call at 0.85 to 0.9 delta, sell a weekly call at 0.7 delta above its strike"
    )
    config["books"]["control"]["lifecycle"] = "held_long"
    control = _rows(_doc(config), "control")
    assert control["Close when the long call is at, days"] == "45"
    assert control["Long call expiry at least, days"] == "does not apply"


def test_the_deep_window_reads_per_symbol_as_the_provider_resolves_it_for_the_loop():
    config = copy.deepcopy(EXAMPLE)
    config["books"]["shield"]["deep_window_pct_by_symbol"] = {"XSP": 0.3}
    doc = _doc(config)
    for arm in ("control", "shield"):
        loop = paper_loop.arm_params(copy.deepcopy(config), arm)
        want = " · ".join(
            f"{s}: {provider.deep_window_pct_for(config, s, loop) * 100:g}%" for s in EXAMPLE["symbols"]
        )
        assert _rows(doc, arm)["Strikes fetched below spot, by symbol"] == want
    assert _rows(doc, "shield")["Strikes fetched below spot, by symbol"].startswith("XSP: 30% · QQQ: 20%")


def test_the_module_wide_settings_read_defaults_then_the_code_and_an_arm_s_own_is_told_it_is_not_read():
    config = copy.deepcopy(EXAMPLE)
    del config["defaults"]["max_positions"]
    del config["defaults"]["settle_time"]
    config["books"]["shield"]["max_positions"] = 1
    doc = _doc(config)
    shield, control = _rows(doc, "shield"), _rows(doc, "control")
    assert shield["Positions open at most, an arm"] == control["Positions open at most, an arm"] == "3"
    assert shield["Settle at"] == "16:20 ET"
    assert shield["Positions open at most, an arm, set on this arm"] == "1, not read: the module's value runs"
    assert control["Positions open at most, an arm, set on this arm"] == "not set"


def test_the_shared_rows_and_the_size_the_automation_format_says():
    config = copy.deepcopy(EXAMPLE)
    config["defaults"]["quantity"] = 2
    config["symbol_from"] = {"PLTR": "2026-11-02"}
    doc = _doc(config)
    assert _arm(doc, "control")["spec"] == {"weekdays": [0, 1, 2, 3, 4], "size": {"contracts": 2}}
    control, shield = _rows(doc, "control"), _rows(doc, "shield")
    assert control["Symbol"] == "XSP, QQQ, GLD, IWM, SLV, SMH, AMZN, TSLA, AMD, NVDA"
    assert control["Legs"] == "buy a call at 0.85 to 0.9 delta, sell the call nearest spot"
    assert (
        shield["Legs"]
        == "hold a call at 0.88 to 0.92 delta, sell a weekly call at 0.7 delta above its strike"
    )
    assert control["Expiry"] == "short 5 to 11 days out, long 17 to 25 days out"
    assert shield["Expiry"] == "short 5 to 11 days out, long a standard monthly 240 to 540 days out"
    assert control["When"] == "10:00 to 15:30 ET, any trading day"


def test_an_arm_block_that_does_not_read_puts_that_arm_off_and_defaults_that_do_not_read_put_all_off():
    config = _enabled()
    config["books"]["shield"] = ["not", "a", "block"]
    by_name = {a["name"]: a for a in _doc(config)["arms"]}
    assert by_name["shield"]["state"] == "off" and by_name["shield"]["reason"].startswith("TypeError")
    assert by_name["shield_hold"]["state"] == "running"
    config = _enabled()
    config["defaults"] = "not a block"
    doc = _doc(config)
    assert {a["state"] for a in doc["arms"]} == {"off"}
    assert all(a["reason"].startswith("TypeError: defaults") for a in doc["arms"])


def test_the_config_is_left_as_it_was():
    config = _enabled()
    before = copy.deepcopy(config)
    armwords.settings(config, TODAY)
    assert config == before


def test_the_code_values_are_the_clock_s_and_the_selectors():
    assert {k: armwords.CODE[k] for k in clock.DTE_DEFAULTS} == clock.DTE_DEFAULTS
    assert {k: armwords.CODE[k] for k in engine.SHORT_DELTA_DEFAULTS} == engine.SHORT_DELTA_DEFAULTS


def test_with_no_scalar_in_defaults_a_symbol_the_arm_s_map_leaves_out_reads_the_defaults_map():
    """The loop's params hold no code scalar, so the lookup reaches `defaults`' map before the code."""
    config = copy.deepcopy(EXAMPLE)
    del config["defaults"]["deep_window_pct"]
    config["books"]["shield"]["deep_window_pct_by_symbol"] = {"XSP": 0.3}
    assert _rows(_doc(config), "shield")["Strikes fetched below spot, by symbol"].startswith(
        "XSP: 30% · QQQ: 10%"
    )


LABELS = {s.key: s.label for s in armwords.TABLE}


# What each lifecycle alone reads, listed here from the readers (`management.evaluate_held_long`,
# `clock.held_long_plan`, the paced entries; `management.evaluate`, `clock.expiration_plan`).
HELD_LONG_READS = (
    "early_roll_decay",
    "breach_roll",
    "assignment_roll",
    "stop_loss_frac",
    "long_close_dte",
    "roll_time_offset",
    "roll_deadline_offset",
    "account_policy",
    "pin_buffer_pct",
    "leap_dte_min",
    "leap_dte_max",
    "leap_dte_target",
    "entry_symbols_per_session",
    "entry_window_start",
    "entry_window_end",
)
WEEKLY_READS = ("long_dte_min", "long_dte_max", "long_dte_target", "tv_managed_exit", "tv_close_threshold")


@pytest.mark.parametrize(("arm", "unread"), [("control", HELD_LONG_READS), ("shield", WEEKLY_READS)])
def test_every_setting_the_other_lifecycle_alone_reads_does_not_apply(arm, unread):
    rows = _rows(_doc(), arm)
    assert {LABELS[k]: rows[LABELS[k]] for k in unread} == {LABELS[k]: "does not apply" for k in unread}


def test_with_no_scalar_in_defaults_the_window_reads_the_code_s():
    config = copy.deepcopy(EXAMPLE)
    del config["defaults"]["deep_window_pct"]
    assert _rows(_doc(config), "control")["Strikes fetched below spot"] == "20%"


def test_read_shows_today_in_eastern_when_no_session_is_given(monkeypatch, tmp_path):
    from datetime import datetime

    config = _enabled()
    path = tmp_path / "pmcc.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setattr(clock, "now_et", lambda: datetime(2026, 10, 25, 12, 0, tzinfo=clock.ET))
    reasons = {a["name"]: a["reason"] for a in armwords.read(str(path))["arms"]}
    assert reasons["shield_guard"] == "starts 2026-10-26"
