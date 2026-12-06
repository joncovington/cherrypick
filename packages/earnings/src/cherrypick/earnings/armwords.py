"""earnings' arms in words (#1798), for the console's Compare › settings tab.

An arm is one registered strategy, booked as `strat_test:<strategy>` (`core.registry`). Its settings
are resolved as the harness resolves them: the code's own value for a key the config leaves out (each
strategy's `DEFAULTS` and the shared exit's `EXIT_DEFAULTS`, `scanner.SCREEN_DEFAULTS`), under
`strategy_defaults`, under the strategy's own block (`scanner.merged_config`), then the management
policy (`management.policy_for`: its defaults, `management`, `management.<strategy>`). A setting the
strategy's code never reads says so ("does not apply"); one it reads with no value to fall back on
says what that leaves.

The entry clock, the sizing capital and the scan-wide screen are read once from the top of the config:
module-wide rows. In "combined" mode (`strat_test_portfolio`) the trades share one book, but each
strategy still runs its own settings, so the arms are listed per strategy either way.
"""

from __future__ import annotations

import importlib
from collections.abc import Mapping
from decimal import Decimal

from cherrypick.core.armwords import Said, Setting, arm_settings, automation_row, why
from cherrypick.core.registry import EARNINGS_BOOK

from cherrypick.earnings import management, paper_loop, scanner, sizing
from cherrypick.earnings import strat_test_harness as harness
from cherrypick.earnings.rank_strategies import STRATEGY_REGISTRY, missing_strategy_blocks

MODULE = "earnings"
NOT_APPLICABLE = Said("does not apply")
# Which strategy a resolved arm is, carried for `shared` (no table row reads it).
STRATEGY = "_strategy"

# Read through scanner's shared gates (`apply_liquidity_gates`, `apply_soft_criteria`) and sizing by
# every strategy alike.
COMMON = (
    "min_price",
    "require_weekly_options",
    "min_combined_open_interest",
    "max_bid_ask_spread_pct",
    "min_avg_volume",
    "near_miss_min_avg_volume",
    "min_iv_rv_ratio",
    "near_miss_min_iv_rv_ratio",
    "min_winrate",
    "near_miss_min_winrate",
    "min_market_cap",
    "near_miss_min_market_cap",
    "min_combined_option_volume",
    "near_miss_min_combined_option_volume",
    "max_risk_per_trade_pct",
)
_CREDIT_WINGS = (
    "wing_width_credit_multiple",
    "wing_width_band_low_max",
    "wing_width_band_mid_max",
    "wing_width_multiple_low",
    "wing_width_multiple_mid",
    "wing_width_multiple_high",
)
_CREDIT_STRUCTURE = (
    "max_front_expiration_days",
    "min_term_structure",
    "max_realized_move_dispersion_pct",
    *_CREDIT_WINGS,
    "profit_target_pct",
    "stop_loss_credit_multiple",
)
# The settings each strategy's own code reads beyond `COMMON`.
OWN = {
    "iron_fly": (*_CREDIT_STRUCTURE, "max_atm_delta_abs", "min_expected_move_dollars"),
    "iron_condor": (*_CREDIT_STRUCTURE, "min_expected_move_pct"),
    "directional_credit_spread": (
        *_CREDIT_STRUCTURE,
        "min_expected_move_pct",
        "min_skew_abs",
        "skew_delta_target",
    ),
    "broken_wing_butterfly": (
        "max_front_expiration_days",
        "min_expected_move_pct",
        "min_skew_abs",
        "skew_delta_target",
        "max_realized_move_dispersion_pct",
        *_CREDIT_WINGS[1:],
        "wide_wing_multiple",
        "leg_stop_delta_abs",
        "profit_target_pct",
        "stop_loss_credit_multiple",
    ),
    "expected_move_butterfly": (
        "max_front_expiration_days",
        "min_expected_move_pct",
        "rr25_put_rich_max",
        "rr25_call_rich_min",
        "skew_delta_target",
        "body_em_multiple",
        "wing_em_multiple",
        "take_profit_width_frac",
    ),
    "atm_calendar": (
        "min_term_structure",
        "max_realized_move_dispersion_pct",
        "back_month_min_days_after",
        "profit_target_pct",
        "stop_loss_pct_of_debit",
        "exit_days_before_front_expiration",
    ),
    "double_calendar": (
        "min_term_structure",
        "min_expected_move_pct",
        "max_realized_move_dispersion_pct",
        "back_month_min_days_after",
        "profit_target_pct",
        "stop_loss_pct_of_debit",
        "leg_stop_delta_abs",
        "exit_days_before_front_expiration",
    ),
}
# A setting a strategy reads only when set: what leaving it out means there.
OPTIONAL = {
    "atm_calendar": {"max_realized_move_dispersion_pct": "no cap"},
    "double_calendar": {"max_realized_move_dispersion_pct": "no cap"},
}
# Policy settings only some strategies' closes read. The rest apply to every strategy.
POLICY_FOR = {
    "hold_winners_max_days": management.OVERNIGHT,
    "close_losers_first_morning": management.OVERNIGHT,
    # The same-session backstop: read by these strategies' own `evaluate_position`.
    "exit_after_announcement_minutes": ("iron_fly", "iron_condor", "directional_credit_spread"),
}
# What a strategy reading a setting with nothing to fall back on is left with.
MISSING = {"max_risk_per_trade_pct": "not set: this arm can't size"}
MISSING_SCREEN = "not set: the screen stops on it"

# How each strategy is put on (the automation's Legs row).
LEGS = {
    "iron_fly": "sell the at-the-money straddle, buy wings a multiple of the credit away",
    "iron_condor": "sell a strangle one expected move out, buy wings a multiple of the credit away",
    "directional_credit_spread": "sell one credit spread, on the side the skew favors",
    "broken_wing_butterfly": "sell two at the expected-move strike, buy a narrow wing toward spot and a "
    "wide one beyond",
    "expected_move_butterfly": "buy a 1-2-1 fly one expected move away: calls above or puts below, by the skew",
    "atm_calendar": "sell the front at-the-money call, buy the same strike in a later monthly",
    "double_calendar": "sell a call and a put at the expected-move strikes, buy the same strikes in a later "
    "monthly",
}
CALENDARS = ("atm_calendar", "double_calendar")

TABLE = (
    # The screen.
    Setting("min_price", "FILTERS", "Share price at least", "usd"),
    Setting("max_front_expiration_days", "FILTERS", "Front expiry at most, days"),
    Setting("require_weekly_options", "FILTERS", "Weekly options required", "on"),
    Setting("min_combined_open_interest", "FILTERS", "Open interest at least"),
    Setting("max_bid_ask_spread_pct", "FILTERS", "Bid/ask spread at most", "frac"),
    Setting("max_atm_delta_abs", "FILTERS", "At-the-money delta at most"),
    Setting("min_expected_move_dollars", "FILTERS", "Expected move at least, dollars", "usd"),
    Setting("min_expected_move_pct", "FILTERS", "Expected move at least", "frac"),
    Setting("min_term_structure", "FILTERS", "Term structure at most"),
    Setting("max_realized_move_dispersion_pct", "FILTERS", "Move dispersion at most", "frac"),
    Setting("min_avg_volume", "FILTERS", "Average volume at least"),
    Setting("near_miss_min_avg_volume", "FILTERS", "Average volume at least, near miss"),
    Setting("min_iv_rv_ratio", "FILTERS", "IV/RV at least"),
    Setting("near_miss_min_iv_rv_ratio", "FILTERS", "IV/RV at least, near miss"),
    Setting("min_winrate", "FILTERS", "Win rate at least", "frac"),
    Setting("near_miss_min_winrate", "FILTERS", "Win rate at least, near miss", "frac"),
    Setting("min_market_cap", "FILTERS", "Market cap at least", "usd"),
    Setting("near_miss_min_market_cap", "FILTERS", "Market cap at least, near miss", "usd"),
    Setting("min_combined_option_volume", "FILTERS", "Option volume at least"),
    Setting("near_miss_min_combined_option_volume", "FILTERS", "Option volume at least, near miss"),
    Setting("min_skew_abs", "FILTERS", "Skew at least"),
    Setting("skew_delta_target", "FILTERS", "Skew read at delta"),
    Setting("rr25_put_rich_max", "FILTERS", "Call fly when the 25-delta skew is under"),
    Setting("rr25_call_rich_min", "FILTERS", "Put fly when the 25-delta skew is over"),
    Setting("winrate_lookback_quarters", "FILTERS", "Win rate over, quarters", scope="module"),
    Setting("move_tail_multiple", "FILTERS", "Move tail, a multiple of the mean", "x", scope="module"),
    Setting("symbol_screen", "FILTERS", "Screen levels", "text", scope="module"),
    # The structure.
    Setting("wing_width_credit_multiple", "TRADE", "Wings with no IV/RV read, of the credit", "x"),
    Setting("wing_width_band_low_max", "TRADE", "IV/RV low band under"),
    Setting("wing_width_band_mid_max", "TRADE", "IV/RV middle band under"),
    Setting("wing_width_multiple_low", "TRADE", "Wings in the low band", "x"),
    Setting("wing_width_multiple_mid", "TRADE", "Wings in the middle band", "x"),
    Setting("wing_width_multiple_high", "TRADE", "Wings in the high band", "x"),
    Setting("wide_wing_multiple", "TRADE", "Wide wing", "x"),
    Setting("body_em_multiple", "TRADE", "Body, in expected moves", "x"),
    Setting("wing_em_multiple", "TRADE", "Wings, in expected moves", "x"),
    Setting("back_month_min_days_after", "TRADE", "Back month at least, days after the front"),
    # The entry clock.
    Setting("entry_scan_at", "ENTRY", "Entry scan from", "time", scope="module"),
    Setting("entry_window_end", "ENTRY", "Entry scan starts by", "time", scope="module"),
    # The strategy's own exits, then the management policy's.
    Setting("profit_target_pct", "EXITS", "Take profit, of the credit or debit", "frac"),
    Setting("take_profit_width_frac", "EXITS", "Take profit, of the fly's width", "frac"),
    Setting("stop_loss_credit_multiple", "EXITS", "Stop, a multiple of the credit", "x"),
    Setting("stop_loss_pct_of_debit", "EXITS", "Stop, of the debit", "frac"),
    Setting("leg_stop_delta_abs", "EXITS", "Leg stop at delta"),
    Setting("exit_days_before_front_expiration", "EXITS", "Close, days before the front expiry"),
    Setting("exit_after_announcement_minutes", "EXITS", "Close at the latest after", "min"),
    Setting("hold_winners_max_days", "EXITS", "Hold winners at most, sessions"),
    Setting("close_losers_first_morning", "EXITS", "Close losers the first morning", "on"),
    Setting("exec_window_start", "EXITS", "Manage from", "time"),
    Setting("expiry_close_time", "EXITS", "Close on expiry day from", "time"),
    Setting("max_leg_spread_pct", "EXITS", "Close only with leg spreads at most", "frac"),
    Setting("max_leg_spread_abs", "EXITS", "Or leg spreads at most, dollars", "usd"),
    Setting("max_leg_spread_abs_zero_bid", "EXITS", "Or with a zero bid, at most", "usd"),
    Setting("spread_gate_patience_minutes", "EXITS", "The spread gate waits at most", "min"),
    Setting("assignment_guard", "EXITS", "Assignment guard", "on"),
    Setting("assignment_extrinsic_floor", "EXITS", "Assignment guard, time value under", "usd"),
    Setting("assignment_deep_itm_pct", "EXITS", "Assignment guard, in the money by", "frac"),
    Setting("pin_guard_dollars", "EXITS", "Pin guard, strike within", "usd"),
    Setting("pin_guard_window_minutes", "EXITS", "Pin guard, last minutes", "min"),
    # Size.
    Setting("max_risk_per_trade_pct", "SIZE", "Risk a trade, of capital", "frac"),
    Setting("available_capital_paper_mode", "SIZE", "Capital", "usd", scope="module"),
    Setting("risk_pct_multiplier", "SIZE", "Risk multiplier", "x", scope="module"),
    Setting("max_contracts_per_leg", "SIZE", "Contracts per leg at most", scope="module"),
)

# Not arm settings: data sources and their timeouts, the scan's own workers and budget, the forward
# scan, costs, the book layout, the live switches, the blocks the table reads its rows out of, and
# the management loop's own plumbing. `entry_window_start` is read as the scan start only when
# `entry_scan_at` is unset, and the scan-start row says which runs; `close_window_start` is read by
# nothing; the position cap and the correlation groups bound the ranked and candidate commands, never
# the harness's entries, which open every strategy on every name that clears.
SKIP = frozenset(
    {
        "strategies",
        "strategy_defaults",
        "management",
        "tastytrade_costs",
        "strat_test_portfolio",
        "symbol_watch",
        "earnings_calendar_source",
        "dolthub_host",
        "dolthub_port",
        "dolthub_user",
        "dolthub_database",
        "dolthub_options_database",
        "dolthub_stocks_database",
        "dolthub_connect_timeout",
        "dolt_calendar_timeout_seconds",
        "dolt_symbol_timeout_seconds",
        "entry_scan_budget_seconds",
        "entry_scan_workers",
        "finnhub_api_key_env_var",
        "entry_window_start",
        "close_window_start",
        "max_concurrent_earnings_positions",
        "correlation_block_list",
        "live",
        "enable_live_trading",
        "open_capital_warn",
        "max_executions_per_tick",
        "quote_max_age_seconds",
        "spot_max_age_seconds",
    }
)
WORDED = frozenset(s.key for s in TABLE)
# What an arm shows for a setting before its strategy's own are laid over it.
NOT_APPLICABLE_ROWS = {s.key: NOT_APPLICABLE for s in TABLE if s.scope == "arm"}


def _module(strategy: str):
    return importlib.import_module(f"cherrypick.earnings.strategies.{strategy}")


def base(config: Mapping) -> dict:
    """The module-wide settings as the scan and sizing read them, the code's own value under each."""
    out = {
        **scanner.MODULE_DEFAULTS,
        **sizing.DEFAULTS,
        **{k: v for k, v in config.items() if k in WORDED},
        "entry_scan_at": config.get("entry_scan_at")
        or config.get("entry_window_start")
        or paper_loop.ENTRY_SCAN_AT,
        "entry_window_end": config.get("entry_window_end", paper_loop.ENTRY_WINDOW_END),
    }
    levels = scanner._screen_levels({"_symbol_screen": config.get("symbol_screen")})
    # The move-tail gate's own level, off unless set (`scanner.apply_move_tail_gate`).
    out["symbol_screen"] = {**levels, "move_tail": levels.get("move_tail", "off")}
    return out


def arm_params(strategy: str, config: Mapping, merged: Mapping) -> tuple[dict, dict]:
    """(the strategy's settings as its code reads them, the arm's own overrides): the code's values,
    `strategy_defaults`, its own block (`merged`, the config as `scanner.merged_config` gives it), then
    the policy, with a setting its code never reads saying so and one it reads with nothing to fall
    back on saying what that leaves."""
    module = _module(strategy)
    block = dict((merged.get("strategies") or {}).get(strategy) or {})
    own_blocks = (
        (config.get("strategies") or {}).get(strategy) or {},
        (config.get("management") or {}).get(strategy) or {},
    )
    own = {k: v for b in own_blocks for k, v in dict(b).items() if not str(k).startswith("_")}
    reads = set(COMMON) | set(OWN[strategy])
    code = {**module.EXIT_DEFAULTS, **module.DEFAULTS, **scanner.SCREEN_DEFAULTS}
    resolved = {k: v for k, v in {**code, **block}.items() if k in reads}
    for key in reads - set(resolved):
        resolved[key] = Said(OPTIONAL.get(strategy, {}).get(key) or MISSING.get(key, MISSING_SCREEN))
    policy = management.policy_for(strategy, dict(config))
    for key in management.POLICY_DEFAULTS:
        if key in WORDED:
            applies = strategy in POLICY_FOR.get(key, (strategy,))
            resolved[key] = policy[key] if applies else NOT_APPLICABLE
    return {**NOT_APPLICABLE_ROWS, **resolved, STRATEGY: strategy}, own


def _expiry(strategy: str, params: Mapping) -> str:
    first = "the first expiry on or after the reaction day"
    days = params["back_month_min_days_after" if strategy in CALENDARS else "max_front_expiration_days"]
    if isinstance(days, Said):  # a limit not set: said beside the expiry, not as a number of days
        return f"{first}; its limit in days: {days}"
    if strategy in CALENDARS:
        return f"{first}, against a monthly at least {days} days later"
    return f"{first}, at most {days} days out"


def _size(params: Mapping) -> dict:
    """The automation format's percent size, as `sizing.compute_position_size` sizes: the risk share
    of capital, scaled by the multiplier, in whole contracts up to the cap; none when it can't size."""
    pct, capital = params.get("max_risk_per_trade_pct"), params.get("available_capital_paper_mode")
    if isinstance(pct, Said) or not pct or not capital:
        return {}
    try:
        share = Decimal(repr(pct)) * Decimal(repr(params["risk_pct_multiplier"])) * 100
    except ArithmeticError:  # a value that is not a number: its row shows it as written
        return {}
    return {
        "size": {
            "allocation_pct": float(share),
            "allocation": capital,
            "max_contracts": params["max_contracts_per_leg"],
        }
    }


def shared(strategy: str, params: Mapping) -> tuple[dict, list[dict]]:
    """The settings an automation also has: the trading days and size in the automation format, and
    the symbols, legs, expiry and hours on the automation's own rows."""
    rows = [
        automation_row("symbol", "each name that clears the screen that day"),
        automation_row("legs", LEGS[strategy]),
        automation_row("expiry", _expiry(strategy, params)),
        automation_row(
            "when",
            f"{params['entry_scan_at']} to {params['entry_window_end']} ET, at the close before the "
            "announcement",
        ),
    ]
    return {"weekdays": [0, 1, 2, 3, 4], **_size(params)}, rows


def _state(strategy: str, session: str, missing: list[str], stopped: str | None) -> tuple[str, str | None]:
    """A retired strategy never runs, whatever stopped it; otherwise the first reason it can't."""
    if harness.strategy_retired(strategy, session):
        return "retired", f"retired from {harness.STRAT_TEST_RETIRED[strategy]}"
    if strategy not in OWN:
        return "off", "not a strategy the harness runs"
    if stopped:
        return "off", stopped
    if missing:
        return "off", f"no entry runs: the config has no block for {', '.join(missing)}"
    if harness.strategy_not_started(strategy, session):
        return "off", f"starts {harness.STRAT_TEST_STARTS[strategy]}"
    return "running", None


def _load(config: Mapping) -> tuple[dict, dict, str | None]:
    """(the config as the harness merges it on loading, the module-wide values, None), or why the
    harness could not load it at all: then no strategy runs, whichever its block."""
    try:
        if not isinstance(config.get("strategies") or {}, Mapping):
            raise TypeError("strategies is not a block of strategies")
        return scanner.merged_config(config), base(config), None
    except Exception as exc:  # noqa: BLE001 - any shape of config; every arm reads off with why
        return {}, {}, why(exc)


def settings(config: Mapping, session: str) -> dict:
    """Every registered strategy's settings as an arm, and whether it runs on `session` (an ISO date):
    retired, not yet started, or stopped because the config lacks a strategy's block or does not load,
    as the harness decides. A strategy the config declares that the harness does not know is listed
    off. A management block that does not read puts that arm off with why; a strategy block that does
    not merge stops every arm, as it stops the harness's load."""
    config = dict(config)
    merged, module_base, unreadable = _load(config)
    names = [entry["name"] for entry in STRATEGY_REGISTRY]
    if unreadable is None:
        names += [s for s in config.get("strategies") or {} if s not in names and not str(s).startswith("_")]
    missing = [] if unreadable else missing_strategy_blocks(config)
    arms, states = [], {}
    for strategy in names:
        arm = EARNINGS_BOOK + strategy
        params, own, stopped = dict(NOT_APPLICABLE_ROWS), {}, None
        if unreadable:
            stopped = f"no entry runs: the config does not load: {unreadable}"
        elif strategy in OWN:
            try:
                params, own = arm_params(strategy, config, merged)
            except Exception as exc:  # noqa: BLE001 - any shape of block; the arm reads off, the rest read
                stopped = why(exc)
        states[arm] = _state(strategy, session, missing, stopped)
        arms.append((arm, params, own))
    return arm_settings(
        MODULE,
        arms,
        TABLE,
        SKIP,
        lambda p: shared(p[STRATEGY], p) if STRATEGY in p else ({}, []),
        base=module_base,
        states=states,
    )


def read(path: str | None = None, session: str | None = None) -> dict:
    from cherrypick.earnings.cli import load_config

    return settings(load_config(path), session or str(scanner.et_today()))
