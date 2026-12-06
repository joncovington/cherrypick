"""The code's own defaults (#1798): each one a constant the arm words read, pinned at today's value by
what it does, and never written again as a literal beside its key."""

import ast
from pathlib import Path

import pytest

from cherrypick.pmcc import engine, management, paper_loop, provider

SRC = Path(engine.__file__).resolve().parent
SPOT = 100.0


def _entry(strike):
    return {"strike_price": float(strike), "streamer_symbol": f"s{strike:g}", "option_type": "call"}


def _pick_long(delta=None, extrinsic=0.10):
    strike = 80.0
    mid = SPOT - strike + extrinsic
    quotes = {"s80": {"bid": mid - 0.01, "ask": mid + 0.01, "mid": mid}}
    greeks = {} if delta is None else {"s80": {"delta": delta}}
    return engine.select_long([_entry(strike)], quotes, greeks, SPOT, {})


def _pick_short(delta):
    quotes = {"s105": {"bid": 0.99, "ask": 1.01, "mid": 1.0}}
    return engine.select_short_by_delta([_entry(105)], quotes, {"s105": {"delta": delta}}, SPOT, {})


@pytest.mark.parametrize(("delta", "ok"), [(0.8499, False), (0.85, True), (0.90, True), (0.9001, False)])
def test_the_long_s_delta_band_is_0_85_to_0_90(delta, ok):
    assert _pick_long(delta)["ok"] is ok


@pytest.mark.parametrize(("extrinsic", "ok"), [(0.15, True), (0.1501, False)])
def test_a_long_with_no_delta_falls_back_to_at_most_0_15_of_extrinsic(extrinsic, ok):
    assert _pick_long(None, extrinsic)["ok"] is ok


@pytest.mark.parametrize(("delta", "ok"), [(0.6499, False), (0.65, True), (0.78, True), (0.7801, False)])
def test_the_held_long_short_s_delta_band_is_0_65_to_0_78(delta, ok):
    assert _pick_short(delta)["ok"] is ok


def test_the_held_long_short_takes_the_delta_nearest_0_70():
    quotes = {f"s{k}": {"bid": 0.99, "ask": 1.01, "mid": 1.0} for k in (104, 106)}
    greeks = {"s104": {"delta": 0.705}, "s106": {"delta": 0.66}}
    pick = engine.select_short_by_delta([_entry(104), _entry(106)], quotes, greeks, SPOT, {})
    assert pick["strike"] == 104.0


def test_the_module_wide_values_the_code_runs_without_a_config():
    assert engine.MODULE_DEFAULTS == {
        "quantity": 1,
        "max_positions": 3,
        "settlement_max_age_seconds": 300,
        "disposition_time": "09:45",
    }
    assert provider.DEFAULT_MAX_QUOTE_AGE_SECONDS == 300 and paper_loop.DEFAULT_SETTLE_MIN == 16 * 60 + 20
    windows = {
        k: management.PARAM_DEFAULTS[k]
        for k in ("entry_window_start", "entry_window_end", "exec_window_start")
    }
    assert windows == {
        "entry_window_start": "10:00",
        "entry_window_end": "15:30",
        "exec_window_start": "09:40",
    }


def _lifted():
    return {
        *engine.LONG_DEFAULTS,
        *engine.SHORT_DELTA_DEFAULTS,
        *engine.MODULE_DEFAULTS,
        "max_quote_age_seconds",
        "entry_window_start",
        "entry_window_end",
        "exec_window_start",
    }


def _literal_defaults():
    """Each `.get("<lifted key>", <literal>)` in the package, and each `hhmm_to_min(x.get("<key>"),
    <arithmetic>)`: a default written again beside its key instead of read from its constant."""
    lifted, found = _lifted(), []
    for path in sorted(SRC.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and func.attr == "get"
                and len(node.args) == 2
                and isinstance(node.args[0], ast.Constant)
                and node.args[0].value in lifted
                and isinstance(node.args[1], (ast.Constant, ast.BinOp, ast.UnaryOp))
            ):
                found.append(f"{path.name}:{node.lineno} {node.args[0].value}")
            if (
                isinstance(func, ast.Attribute)
                and func.attr == "hhmm_to_min"
                and len(node.args) == 2
                and isinstance(node.args[0], ast.Call)
                and node.args[0].args
                and isinstance(node.args[0].args[0], ast.Constant)
                and node.args[0].args[0].value in lifted
                and isinstance(node.args[1], (ast.Constant, ast.BinOp))
            ):
                found.append(f"{path.name}:{node.lineno} {node.args[0].args[0].value}")
    return found


def test_no_lifted_default_is_written_again_as_a_literal():
    assert _literal_defaults() == []
