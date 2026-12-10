"""No finished study script rests on the shared study kit (#2000): `study/common.py`, its shape
modules (`studyversion.FOLLOWED`) and its command line, `study/cli.py`.

`studyversion.dependencies` stamps each script with the modules it imports directly, so a finished
script that came to import a kit module would have every later edit to it mark the script's
recorded result stale. `FINISHED` is every script under `packages/backtest/scripts/` when the module
landed; a rebuild that moves one onto the module names it in `REBUILT` in the same pull request.
New scripts are not listed and may import the module freely."""

from __future__ import annotations

from pathlib import Path

import pytest

from cherrypick.orchestrator import studyversion as sv

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / "packages" / "backtest" / "scripts"
KIT = sorted(sv.FOLLOWED | {"packages/backtest/src/cherrypick/backtest/study/cli.py"})

FINISHED = (
    "afternoon_0dte_items60_62.py",
    "automation_backtest.py",
    "backspread_bwb_item64.py",
    "book_caps_item109.py",
    "box_touch_history.py",
    "breakdown_call_spread_item97.py",
    "bullish_structures_bars_item79.py",
    "bwb_item35.py",
    "calendars_item38.py",
    "close_fly_item58.py",
    "convex_stack_item20.py",
    "credit_spread_item17.py",
    "credit_spread_plan.py",
    "curve_item37.py",
    "dividend_put_item70.py",
    "earnings_calendar_bias_item87.py",
    "earnings_calendar_item86.py",
    "earnings_diagonal_item52.py",
    "earnings_double_calendar_item99.py",
    "earnings_item31.py",
    "earnings_paper_screen_item67.py",
    "earnings_span_item108.py",
    "earnings_straddle_item66.py",
    "earnings_strangle_item47.py",
    "em_put_spread_item122.py",
    "ema_vwap_cross_item83.py",
    "engulf_item88.py",
    "ensemble_bars_item85.py",
    "ensemble_item75.py",
    "eps_revision_item119.py",
    "event_history_item75.py",
    "exit_grid.py",
    "fetch_addon_weeklies.py",
    "fetch_full_set.py",
    "fetch_spx_convex_stack.py",
    "fetch_spx_time_warp.py",
    "fetch_spy_monthly_1545.py",
    "filtered_condor_item98.py",
    "first_hour_width_item81.py",
    "flies_entry_limit_item21.py",
    "flies_item40.py",
    "flow_fetch_plan.py",
    "flow_signal_item32.py",
    "flyagonal_item118.py",
    "futures_oi_bottom_item105.py",
    "futures_oi_pace_item106.py",
    "futures_oi_week_item107.py",
    "gap_fill_item100.py",
    "gex_strategy_item45.py",
    "gex_walls_item30.py",
    "idea_search.py",
    "index_collar_item55.py",
    "index_put_spread_item78.py",
    "index_put_tail_item77.py",
    "index_put_weekly_item57.py",
    "intraday_premium_map_item65.py",
    "ivan_tqqq_item49.py",
    "ivr_single_names_item127.py",
    "iwm_condor_item59.py",
    "iwm_condor_timestop_item63.py",
    "ladder_repair_item102.py",
    "leaps_diagonal_item103.py",
    "leaps_leverage_item71.py",
    "library_screen.py",
    "meic_1400_stack_item73.py",
    "meic_be_condor_item42.py",
    "meic_call_side_item51.py",
    "meic_center_offset_item114.py",
    "meic_delta_grid_item23.py",
    "meic_entry_slot_item24.py",
    "meic_fomc_item33.py",
    "meic_gate_oracle.py",
    "meic_otm_floor_item111.py",
    "meic_sizing_search.py",
    "meic_stabilization_item41.py",
    "meic_stack_bars_item84.py",
    "meic_stop_grid_item48.py",
    "meic_stop_overshoot.py",
    "meic_symbols_item68.py",
    "meic_wide_first_hour_item82.py",
    "meic_wing_fallback_item56.py",
    "meic_wing_width_gated_item50.py",
    "meic_wing_width_item43.py",
    "meic_wing_width_item44.py",
    "meic_xsp_item72.py",
    "open_vs_prior_value_item80.py",
    "option_stock_ratio_item34.py",
    "overnight_condor_item22.py",
    "pm_put_spread_stop_item123.py",
    "pm_put_spread_vix_item124.py",
    "pmcc_item36.py",
    "premium_filters_item92.py",
    "profile_entry_readings_item93.py",
    "reproduce_studies.py",
    "reversion_put_item94.py",
    "share_ladder_item29.py",
    "share_ladder_item76.py",
    "share_ladder_item95.py",
    "share_ladder_item96.py",
    "short_leg_buyback_item113.py",
    "signal_entries_item90.py",
    "signal_study.py",
    "skate_band_formula_item125.py",
    "skate_call_haircut_item128.py",
    "skate_expiry_item25.py",
    "skate_expiry_retest_item126.py",
    "slv_collar_item115.py",
    "slv_collar_skew_item116.py",
    "soxl_turbo_item104.py",
    "spy_call_calendar_item91.py",
    "store_contract.py",
    "store_quality.py",
    "super_bull_item74.py",
    "time_exit_entry_dte_item53.py",
    "time_spread_ratio_item54.py",
    "time_warp_item19.py",
    "trend_indicators_item89.py",
    "variance_premium_item46.py",
    "variant_replay.py",
    "weekend_put_spread_item110.py",
    "wheel_context_item101.py",
    "wheel_cycle_item101.py",
)

#: Finished scripts a rebuild moved onto the shared module, each named by the PR that moved it.
REBUILT: tuple[str, ...] = ()


@pytest.mark.parametrize("name", [n for n in FINISHED if n not in REBUILT])
def test_a_finished_script_does_not_rest_on_the_shared_kit(name):
    assert not set(KIT) & set(sv.dependencies(SCRIPTS / name, ROOT))


def test_every_kit_module_is_there():
    assert [k for k in KIT if not (ROOT / k).is_file()] == []


def test_every_finished_script_is_still_there():
    gone = [n for n in FINISHED if not (SCRIPTS / n).is_file()]
    assert gone == [], f"FINISHED names scripts that are gone: {gone}"
    assert set(REBUILT) <= set(FINISHED)
