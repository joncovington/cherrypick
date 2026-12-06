"""The values the code takes for a setting the config leaves out (#1798), pinned by what the code does
with the key absent, so the console's arm words can read them from the code's own tables rather than
call them "the default"."""

import ast
import importlib
import inspect
import json
import pkgutil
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


@pytest.mark.parametrize("module", [iron_fly, iron_condor, directional_credit_spread, broken_wing_butterfly])
def test_a_band_the_block_sets_wins_over_the_table(module):
    assert module._wing_width_multiple(2.0, {"wing_width_multiple_high": 9.0}) == 9.0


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


def test_an_exit_the_double_calendar_s_block_sets_wins_over_the_table():
    legs = [{"leg_role": "front_call", "symbol": "F"}]
    position = {"entry_credit": -2.0, "expiration": str(NOW.date() + timedelta(days=30))}
    config = {"strategies": {"double_calendar": {"leg_stop_delta_abs": 0.9}}}
    quotes = {"F": {"ask": 0.0, "delta": 0.5}}
    assert double_calendar.evaluate_position(position, legs, quotes, config, now=NOW)["action"] == "hold"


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
    scaled = sizing.compute_position_size(
        order, strategy, {"available_capital_paper_mode": 100000, "risk_pct_multiplier": 0.01}
    )
    assert (absent["risk_budget"], scaled["risk_budget"]) == (50000.0, 500.0)
    assert sizing.compute_position_size(order, strategy, {}) == sizing.compute_position_size(
        order, strategy, {"available_capital_paper_mode": 0.0}
    )


def test_the_entry_scan_s_hours_with_none_set():
    assert paper_loop._entry_minutes({}) == 15 * 60 + 35
    assert paper_loop._entry_deadline_minutes({}) == 15 * 60 + 55
    assert paper_loop._entry_minutes({"entry_window_start": "15:40"}) == 15 * 60 + 40
    assert paper_loop._entry_deadline_minutes({"entry_window_end": "15:50"}) == 15 * 60 + 50
    assert paper_loop._entry_minutes({"entry_scan_at": "not a time"}) == 15 * 60 + 35
    assert paper_loop._entry_deadline_minutes({"entry_window_end": "not a time"}) == 15 * 60 + 55


def test_the_lookback_with_none_set_and_with_one():
    assert scanner.winrate_lookback({}) == 8
    assert scanner.winrate_lookback({"winrate_lookback_quarters": 5}) == 5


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
PACKAGE = Path(scanner.__file__).parent


def _modules():
    for info in pkgutil.walk_packages([str(PACKAGE)], "cherrypick.earnings."):
        yield importlib.import_module(info.name)


# The credit structures' own same-session backstop (240 minutes) is never what runs: management
# hands every `evaluate_position` the policy's value (`management.strategy_config`), and the arm
# words read it from there.
NEVER_RUN = {"exit_after_announcement_minutes"}


def _literal(node):
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        node = node.operand
    return isinstance(node, ast.Constant)


def test_no_setting_in_a_table_is_given_a_literal_value_anywhere_else():
    """A literal beside a key one of the package's `*DEFAULTS` tables holds is a second value the
    table does not show, so the arm words would read one value and the code run another. It checks
    that much only: which table a call site reads is pinned by what the code does, above."""
    keys = {
        key
        for module in _modules()
        for name, table in vars(module).items()
        if name.endswith("DEFAULTS") and isinstance(table, dict)
        for key in table
    } - NEVER_RUN
    found = []
    for path in sorted(PACKAGE.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "get"
                and len(node.args) == 2
                and isinstance(node.args[0], ast.Constant)
                and node.args[0].value in keys
                and _literal(node.args[1])
            ):
                found.append(f"{path.name}:{node.lineno} {node.args[0].value}")
    assert found == []


def test_each_call_reads_the_table_entry_of_its_own_key():
    """`.get("k", TABLE["k"])`: a fallback from another key's entry runs a value the arm words show
    against a different setting."""
    found = []
    for path in sorted(PACKAGE.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "get"
                and len(node.args) == 2
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[1], ast.Subscript)
                and isinstance(node.args[1].slice, ast.Constant)
                and node.args[1].slice.value != node.args[0].value
            ):
                found.append(f"{path.name}:{node.lineno} {node.args[0].value}")
    assert found == []


EXITS = {
    "evaluate_credit_spread_exit": scanner.CREDIT_EXIT_DEFAULTS,
    "evaluate_debit_spread_exit": scanner.DEBIT_EXIT_DEFAULTS,
}


@pytest.mark.parametrize("module", STRATEGIES, ids=lambda m: m.__name__.rsplit(".", 1)[-1])
def test_a_strategy_s_exit_values_are_those_of_the_exit_it_closes_by(module):
    """`EXIT_DEFAULTS` names the shared exit's table, so the arm words need not know which exit a
    strategy calls; read here from the strategy's own `evaluate_position`."""
    source = inspect.getsource(module.evaluate_position)
    called = [name for name in EXITS if f"scanner.{name}(" in source]
    assert module.EXIT_DEFAULTS == (EXITS[called[0]] if called else {})
    assert len(called) <= 1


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
