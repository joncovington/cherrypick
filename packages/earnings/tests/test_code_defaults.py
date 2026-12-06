"""The values the code takes for a setting the config leaves out (#1798), pinned by what the code does
with the key absent, so the console's arm words can read them from the code's own tables rather than
call them "the default"."""

import ast
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from cherrypick.earnings import paper_loop, scanner, sizing
from cherrypick.earnings.strategies import (
    atm_calendar,
    broken_wing_butterfly,
    directional_credit_spread,
    double_calendar,
    expected_move_butterfly,
    iron_condor,
    iron_fly,
)

NOW = datetime(2026, 12, 7, 11, 0)
STRATEGIES = (
    iron_fly,
    iron_condor,
    directional_credit_spread,
    broken_wing_butterfly,
    double_calendar,
    atm_calendar,
    expected_move_butterfly,
)


# ------------------------------------------------------------------ the wing bands, keyed by IV/RV
@pytest.mark.parametrize("module", [iron_fly, iron_condor, directional_credit_spread])
@pytest.mark.parametrize(
    ("iv_rv", "multiple"), [(None, 3.0), (1.24, 2.5), (1.25, 3.0), (1.74, 3.0), (1.75, 3.5)]
)
def test_a_credit_structure_s_wings_with_no_band_set(module, iv_rv, multiple):
    assert module._wing_width_multiple(iv_rv, {}) == multiple


@pytest.mark.parametrize(
    ("iv_rv", "multiple"), [(None, 1.25), (1.24, 1.0), (1.25, 1.25), (1.74, 1.25), (1.75, 1.5)]
)
def test_the_broken_wing_s_near_wing_with_no_band_set(iv_rv, multiple):
    assert broken_wing_butterfly._wing_width_multiple(iv_rv, {}) == multiple


# ------------------------------------------------------------------ the dispersion gate
@pytest.mark.parametrize(
    ("module", "most"),
    [(iron_fly, 0.20), (iron_condor, 0.25), (directional_credit_spread, 0.25), (broken_wing_butterfly, 0.20)],
)
def test_the_dispersion_gate_with_no_cap_set(module, most, base_strategy_config, good_criteria):
    config = {k: v for k, v in base_strategy_config.items() if k != "max_realized_move_dispersion_pct"}

    def refused(dispersion):
        reasons = module.apply_tiering({**good_criteria, "realized_move_dispersion_pct": dispersion}, config)
        return "realized_move_too_inconsistent" in reasons["reject_reasons"]

    assert not refused(most) and refused(most + 0.001)


# ------------------------------------------------------------------ the shared exits
def test_a_credit_exit_with_no_target_or_stop_set():
    def exit_(debit):
        return scanner.evaluate_credit_spread_exit(-10.0, debit, {})["action"]

    assert exit_(9.0) == "close_all" and exit_(9.01) == "hold"  # 10% of the credit
    assert exit_(20.0) == "close_all" and exit_(19.99) == "hold"  # twice the credit


def test_a_debit_exit_with_no_target_or_stop_set():
    def exit_(debit):
        return scanner.evaluate_debit_spread_exit(-1.0, debit, {})["action"]

    assert exit_(-1.25) == "close_all" and exit_(-1.24) == "hold"  # 25% of the debit
    assert exit_(-0.60) == "close_all" and exit_(-0.61) == "hold"  # 40% of the debit lost


# ------------------------------------------------------------------ the calendars
def _double(front_ask, back_bid, delta=0.30, days=30):
    legs = [
        {"leg_role": role, "symbol": role} for role in ("front_call", "front_put", "back_call", "back_put")
    ]
    quotes = {
        "front_call": {"ask": front_ask, "delta": delta},
        "front_put": {"ask": front_ask, "delta": -0.30},
        "back_call": {"bid": back_bid},
        "back_put": {"bid": back_bid},
    }
    position = {"entry_credit": -2.0, "expiration": str(NOW.date() + timedelta(days=days))}
    config = {"strategies": {"double_calendar": {}}}
    return double_calendar.evaluate_position(position, legs, quotes, config, now=NOW)


def test_the_double_calendar_s_exits_with_none_set():
    assert _double(0.5, 1.75)["reason"] == "profit_target"  # back 3.50 - front 1.00 = 1.25x the debit
    assert _double(0.5, 1.74)["action"] == "hold"
    assert _double(2.0, 1.0)["reason"] == "stop_loss"  # the whole debit lost
    assert _double(2.0, 1.01)["action"] == "hold"
    assert _double(1.0, 1.0, days=5)["reason"] == "time_exit"
    assert _double(1.0, 1.0, days=6)["action"] == "hold"
    assert _double(1.0, 1.0, delta=0.45)["reason"] == "leg_stop"
    assert _double(1.0, 1.0, delta=0.44)["action"] == "hold"


@pytest.mark.parametrize(("days", "closes"), [(5, True), (6, False)])
def test_the_atm_calendar_s_time_exit_with_none_set(days, closes):
    position = {
        "entry_credit": -1.0,
        "expiration": str(NOW.date() + timedelta(days=days)),
        "legs_json": "[]",
    }
    config = {"strategies": {"atm_calendar": {}}}
    result = atm_calendar.evaluate_position(position, {}, config, now=NOW)
    assert (result.get("reason") == "time_exit") is closes


@pytest.mark.parametrize(("delta", "closes"), [(0.60, True), (0.59, False)])
def test_the_broken_wing_s_leg_stop_with_none_set(delta, closes):
    leg = {"symbol": "S", "action": "Sell to Open"}
    position = {"entry_credit": -1.0, "legs_json": json.dumps([leg])}
    config = {"strategies": {"broken_wing_butterfly": {}}}
    result = broken_wing_butterfly.evaluate_position(position, {"S": {"delta": delta}}, config)
    assert (result.get("reason") == "leg_stop_delta") is closes


# ------------------------------------------------------------------ module-wide
def test_sizing_with_no_capital_multiplier_or_cap_set():
    order = {"strategy": "atm_calendar", "debit": 1.00}
    strategy = {"max_risk_per_trade_pct": 0.5}
    absent = sizing.compute_position_size(order, strategy, {"available_capital_paper_mode": 100000})
    assert absent == sizing.compute_position_size(
        order,
        strategy,
        {"available_capital_paper_mode": 100000, "risk_pct_multiplier": 1.0, "max_contracts_per_leg": 1},
    )
    assert absent != sizing.compute_position_size(
        order, strategy, {"available_capital_paper_mode": 100000, "max_contracts_per_leg": 2}
    )
    assert sizing.compute_position_size(order, strategy, {}) == sizing.compute_position_size(
        order, strategy, {"available_capital_paper_mode": 0.0}
    )


def test_the_entry_scan_s_hours_with_none_set():
    assert paper_loop._entry_minutes({}) == 15 * 60 + 35
    assert paper_loop._entry_deadline_minutes({}) == 15 * 60 + 55


def test_at_most_three_positions_with_no_cap_set():
    ranked = [{"symbol": s} for s in ("A", "B", "C", "D")]
    selected = scanner.select_positions(ranked, {})["selected"]
    assert [c["symbol"] for c in selected] == ["A", "B", "C"]


def test_weekly_options_are_required_with_nothing_set(base_strategy_config, good_criteria):
    config = {k: v for k, v in base_strategy_config.items() if k != "require_weekly_options"}
    hard_fail: list = []
    scanner.apply_liquidity_gates({**good_criteria, "has_weekly_options": False}, config, hard_fail)
    assert hard_fail == ["no_weekly_options"]


# ------------------------------------------------------------------ read from the tables, nowhere else
TABLES = {
    "scanner.MODULE_DEFAULTS": scanner.MODULE_DEFAULTS,
    "scanner.SCREEN_DEFAULTS": scanner.SCREEN_DEFAULTS,
    "scanner.CREDIT_EXIT_DEFAULTS": scanner.CREDIT_EXIT_DEFAULTS,
    "scanner.DEBIT_EXIT_DEFAULTS": scanner.DEBIT_EXIT_DEFAULTS,
    "sizing.DEFAULTS": sizing.DEFAULTS,
    **{f"{m.__name__}.DEFAULTS": m.DEFAULTS for m in STRATEGIES},
}


def test_no_setting_in_a_table_is_given_a_literal_value_anywhere_else():
    """A literal beside a table's key is a second value the table does not show, so the arm words
    would read one value and the code run another."""
    keys = {k for table in TABLES.values() for k in table}
    root = Path(scanner.__file__).parent
    found = []
    for path in sorted(root.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "get"
                and len(node.args) == 2
                and isinstance(node.args[0], ast.Constant)
                and node.args[0].value in keys
                and isinstance(node.args[1], ast.Constant)
            ):
                found.append(f"{path.name}:{node.lineno} {node.args[0].value}")
    assert found == []


def test_the_values_only_a_live_chain_would_show():
    """Read where a chain is fetched, so pinned here by value rather than by what the code does."""
    assert atm_calendar.DEFAULTS["back_month_min_days_after"] == 21
    assert double_calendar.DEFAULTS["back_month_min_days_after"] == 21
    assert broken_wing_butterfly.DEFAULTS["wide_wing_multiple"] == 2.5
    assert expected_move_butterfly.DEFAULTS == {
        "take_profit_width_frac": 0.5,
        "body_em_multiple": 1.0,
        "wing_em_multiple": 0.85,
    }
    assert scanner.SCREEN_DEFAULTS["skew_delta_target"] == 0.25
    assert scanner.MODULE_DEFAULTS["winrate_lookback_quarters"] == 8
    assert scanner.MODULE_DEFAULTS["move_tail_multiple"] == 2.0
