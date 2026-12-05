"""MEIC's arms in words (#1798), for the console's Compare › settings tab: each running arm resolved
the way the paper loop resolves it (`paper._merged_params`, so `follows_live` and `shadow_of` arms read
what they trade), then worded through `core.armwords`. Reads config only; writes nothing.

`python -m cherrypick.meic.cli arm-settings` prints it.
"""

from __future__ import annotations

from collections.abc import Mapping

from cherrypick.core.armwords import Setting, arm_settings

S = Setting

TABLE: tuple[Setting, ...] = (
    # ---- trade
    S("delta_target", "TRADE", "Short delta, VIX unread"),
    S("delta_target_vix_low", "TRADE", "Short delta, VIX in the low band"),
    S("delta_target_vix_elevated", "TRADE", "Short delta, VIX elevated"),
    S("delta_target_vix_high", "TRADE", "Short delta, VIX high"),
    S("delta_target_vix_crisis", "TRADE", "Short delta, VIX above the high band"),
    S("vix_band_low_max", "TRADE", "VIX low band, up to"),
    S("vix_band_elevated_max", "TRADE", "VIX elevated band, up to"),
    S("vix_band_high_max", "TRADE", "VIX high band, up to"),
    S("short_delta_target", "TRADE", "Short delta, the arm's own"),
    S("max_wing_width", "TRADE", "Widest wing", "pts"),
    S("wing_widths_by_symbol", "TRADE", "Wing widths by symbol (points)"),
    S("wing_width_points", "TRADE", "Wing width (points)"),
    S("wing_selection_by_symbol", "TRADE", "Wing pick by symbol", "text"),
    S("wing_selection", "TRADE", "Wing pick", "text"),
    S("equalize_credit", "TRADE", "Balance the two sides' credit", "on"),
    S("equalize_max_imbalance_pct", "TRADE", "Most side imbalance, of the credit", "frac"),
    S("drift_band_points", "TRADE", "Drift band", "pts"),
    S("drift_skew_otm_multiple", "TRADE", "Drift skew, OTM multiple", "x"),
    S("cash_settled_symbols", "TRADE", "Cash-settled symbols", "text"),
    S("separate_spread_entry", "TRADE", "Order as two spreads"),
    # ---- entry
    S("loop_interval_minutes", "ENTRY", "Loop every", "min"),
    S("stagger_entries", "ENTRY", "Stagger entries", "on"),
    S("min_minutes_between_entries", "ENTRY", "Least time between entries", "min"),
    S("min_seconds_between_entries", "ENTRY", "Least seconds between entries", "sec"),
    S("overlap_scope", "ENTRY", "Overlap with open condors", "text"),
    S("late_entry_bias_enabled", "ENTRY", "Late-entry bias", "on"),
    S("late_entry_bias_start_time", "ENTRY", "Late-entry bias from", "time"),
    S("late_entry_bias_iv_rank_max", "ENTRY", "Late-entry bias, IV rank up to", "frac"),
    S("late_entry_bias_iv_rank_offset", "ENTRY", "Late-entry bias, IV rank offset", "frac"),
    S("stabilization_entry", "ENTRY", "Enter only when stable", "on"),
    S("stabilization_oracle", "ENTRY", "Stability read", "text"),
    S("stabilization_threshold_mode", "ENTRY", "Stability threshold", "text"),
    S("stabilization_bars", "ENTRY", "Flat 5-minute bars needed"),
    S("stabilization_placebo_rate", "ENTRY", "Placebo refusal rate", "frac"),
    S("stabilization_placebo_seed", "ENTRY", "Placebo seed"),
    S("orb_enabled", "ENTRY", "Opening-range breakout", "on"),
    S("orb_range_minutes", "ENTRY", "Opening range", "min"),
    S("orb_breakout_threshold_pct", "ENTRY", "Breakout past the range", "frac"),
    S("orb_wing_width_by_symbol", "ENTRY", "Breakout wing by symbol (points)"),
    S("orb_entry_window_end", "ENTRY", "Breakout entries until", "time"),
    S("entry_price_strategy", "ENTRY", "Order price", "text"),
    S("max_credit", "ENTRY", "Most credit", "usd"),
    S("mid_improve_wait_seconds", "ENTRY", "Wait at mid", "sec"),
    S("mid_spread_gate", "ENTRY", "Mid only under a leg spread of", "usd"),
    S("ioc_step_increments", "ENTRY", "IOC steps", "usd"),
    S("ioc_step_wait_seconds", "ENTRY", "IOC step wait", "sec"),
    S("day_improve_amount", "ENTRY", "Day-limit improvement", "usd"),
    S("day_improve_wait_seconds", "ENTRY", "Day-limit wait", "sec"),
    S("pre_submit_requote_threshold", "ENTRY", "Requote before sending past", "usd"),
    # ---- filters
    S("min_iv_rank", "FILTERS", "Least IV rank", "frac"),
    S("min_credit_pct_of_width", "FILTERS", "Least credit, of the width", "frac"),
    S("low_iv_credit_floor_iv_rank_max", "FILTERS", "Low-IV credit floor, IV rank up to", "frac"),
    S("low_iv_min_credit_pct_of_width", "FILTERS", "Low-IV least credit, of the width", "frac"),
    S("low_iv_credit_relief_multiple", "FILTERS", "Low-IV credit relief", "x"),
    S("low_iv_credit_floor_iv_rank_offset", "FILTERS", "Low-IV floor, IV rank offset", "frac"),
    S("over_target_credit_multiple", "FILTERS", "Credit past the day's target", "x"),
    S("max_call_delta_entry", "FILTERS", "Most call delta"),
    S("max_call_delta_entry_open_volatile", "FILTERS", "Most call delta, volatile open"),
    S("max_call_delta_entry_late", "FILTERS", "Most call delta, late"),
    S("min_call_otm_pct", "FILTERS", "Least call distance OTM", "frac"),
    S("min_put_otm_pct", "FILTERS", "Least put distance OTM", "frac"),
    S("regime_vix_pause_threshold", "FILTERS", "Pause above VIX"),
    S("regime_vix1d_ratio_pause_threshold", "FILTERS", "Pause above VIX1D / VIX"),
    S("regime_vix1d_compression_max", "FILTERS", "VIX1D compression up to"),
    S("regime_atr_lookback_days", "FILTERS", "ATR lookback (days)"),
    S("regime_atr_pause_threshold_pct", "FILTERS", "Pause above ATR", "frac"),
    S("regime_atr_low_pct", "FILTERS", "ATR low cut", "frac"),
    S("regime_gex_block_negative", "FILTERS", "Block on negative GEX", "on"),
    S("regime_gex_require_positive", "FILTERS", "Require positive GEX", "on"),
    S("regime_gex_block_mode", "FILTERS", "GEX block reads", "text"),
    S("regime_gex_min_flip_distance_pct", "FILTERS", "Least distance from the gamma flip", "frac"),
    S("regime_ivr_high", "FILTERS", "IV rank high cut", "frac"),
    S("regime_ivr_low", "FILTERS", "IV rank low cut", "frac"),
    S("regime_range_high_pct", "FILTERS", "Range high cut", "frac"),
    S("regime_range_low_pct", "FILTERS", "Range low cut", "frac"),
    S("regime_trend_pct", "FILTERS", "Trend cut", "frac"),
    S("regime_center_offset_pct", "FILTERS", "Center offset cut", "frac"),
    S("regime_skew_threshold_pct", "FILTERS", "Skew cut", "frac"),
    S("quarterly_expiry_skip_open_volatile", "FILTERS", "Quarterly expiry: skip the volatile open", "on"),
    S("quarterly_expiry_min_call_otm_pct", "FILTERS", "Quarterly expiry: least call distance OTM", "frac"),
    S("quarterly_expiry_max_intraday_range_pct", "FILTERS", "Quarterly expiry: most intraday range", "frac"),
    S("fomc_blackout_start", "FILTERS", "FOMC: no entries from", "time"),
    S("fomc_blackout_end", "FILTERS", "FOMC: no entries until", "time"),
    S("fomc_post_blackout_min_iv_rank", "FILTERS", "After FOMC: least IV rank", "frac"),
    S("fomc_post_blackout_max_intraday_range_pct", "FILTERS", "After FOMC: most intraday range", "frac"),
    # ---- exits
    S("stop_type", "EXITS", "Stop on", "text"),
    S("per_side_stop_management", "EXITS", "Stop each side", "on"),
    S("stop_trigger_ratio", "EXITS", "Stop at, of the credit", "x"),
    S("stop_limit_ratio", "EXITS", "Stop limit, of the credit", "x"),
    S("max_stop_adjustments_per_ic", "EXITS", "Most stop adjustments"),
    S("stop_resting", "EXITS", "Resting stop", "on"),
    S("stop_resting_fill", "EXITS", "Resting stop fills at", "text"),
    S("stop_resting_limit_frac", "EXITS", "Resting stop limit above its trigger", "frac"),
    S("force_close_time", "EXITS", "Force close", "time"),
    S("physical_settlement_force_close_time", "EXITS", "Physically settled: close at", "time"),
    S("expiration_settlement_time", "EXITS", "Settles at", "time"),
    S("orb_profit_target_pct", "EXITS", "Breakout profit target", "frac"),
    S("orb_stop_loss_pct", "EXITS", "Breakout stop", "frac"),
    S("orb_close_time", "EXITS", "Breakout close", "time"),
    S("pin_risk_threshold_pct", "EXITS", "Pin risk within", "frac"),
    S("pin_risk_penalty_pct_of_width", "EXITS", "Pin risk cost, of the width", "frac"),
    # ---- size
    S("daily_ic_trade_target", "SIZE", "Condors a day, target"),
    S("max_concurrent_ics", "SIZE", "Most open at once"),
    S("max_open_bp_dollars", "SIZE", "Most buying power open", "usd"),
    S("account_deploy_limit_pct", "SIZE", "Account deploy cap, live (0 is off)", "pct"),
    # ---- other: how paper prices it, and whose twin it is
    S("follows_live", "OTHER", "Follows what live trades", "on"),
    S("shadow_of", "OTHER", "Twin of the arm", "text"),
    S("slippage_frac_of_spread", "OTHER", "Paper slippage, of the spread", "frac"),
    S("physical_settlement_exit_friction", "OTHER", "Exit friction, physically settled", "usd"),
    S("fee_estimate_lookback_trades", "OTHER", "Fee estimate, trades read"),
    S("fee_estimate_min_sample_size", "OTHER", "Fee estimate, least trades"),
)

# Worded by `shared` below (symbol, window, size), or not a setting of an arm: the live switch, the
# live block and the live accounts are never printed.
SKIP = frozenset(
    {
        "symbols",
        "symbol",
        "quantity",
        "entry_window_start",
        "entry_window_end",
        "paper_entry_window_start",
        "enabled",
        "enable_live_trading",
        "live",
        "live_accounts",
        "active_profile",
    }
)


def shared(params: Mapping) -> tuple[dict, list[dict]]:
    """The settings an automation also has: weekdays and size in the automation format, and the
    symbol, legs, expiry and entry window on the automation's own rows."""
    symbols = params.get("symbols") or ([params["symbol"]] if params.get("symbol") else [])
    start = params.get("paper_entry_window_start") or params.get("entry_window_start", "10:00")
    end = params.get("entry_window_end", "14:30")
    rows = [
        {
            "section": "TRADE",
            "key": "symbol",
            "label": "Symbol",
            "value": ", ".join(str(s).upper() for s in symbols),
        },
        {
            "section": "TRADE",
            "key": "legs",
            "label": "Legs",
            "value": "sell an iron condor, its short strikes by delta and its wings by width",
        },
        {"section": "TRADE", "key": "expiry", "label": "Expiry", "value": "expiring the same day"},
        {"section": "ENTRY", "key": "when", "label": "When", "value": f"any time from {start} to {end} ET"},
    ]
    spec = {"weekdays": [0, 1, 2, 3, 4], "size": {"contracts": params.get("quantity", 1)}}
    return spec, rows


def settings(base: Mapping, profiles: Mapping, names: list[str], merge) -> dict:
    """Every running arm's settings, `merge(base, profile)` resolving each as the paper loop does."""
    arms = [(n, merge(base, profiles[n]), profiles[n]) for n in names]
    return arm_settings("meic", arms, TABLE, SKIP, shared)


def read() -> dict:
    from cherrypick.meic import paper

    profiles = paper.load_profiles()
    return settings(
        paper.load_base_config(), profiles, paper.all_profile_names(profiles), paper._merged_params
    )
