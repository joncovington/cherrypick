"""pmcc's arms in words (#1798), for the console's Compare › settings tab.

Each arm the loop runs (`engine.ARMS`) and each the config declares, resolved as the loop resolves it
(`paper_loop.arm_params`: the code's `management.PARAM_DEFAULTS`, then `defaults`, the arm's rules in
code, its own block), over the code values the selectors and the clock fall back on (`engine`'s and
`clock`'s tables). A setting the arm's lifecycle never reads says so ("does not apply"): the held-long
rules on a weekly arm, the weekly exit and the 21-day long on a held-long one.

The size, the position cap, the settlement and disposition clocks and the quote ages are read once
from `defaults` for every arm: module-wide rows. The deep window reads per symbol as the provider
resolves it (`provider.deep_window_pct_for`), the arm's map first.

While `defaults.wind_down` is set no arm enters, so each reads off and the module's note says why.
"""

from __future__ import annotations

from collections.abc import Mapping

from cherrypick.core import config as _cfg
from cherrypick.core.armwords import Said, Setting, arm_settings, automation_row, why, words
from cherrypick.core.clock import min_to_hhmm

from cherrypick.pmcc import clock, engine, management, paper_loop, provider

MODULE = "pmcc"
NOT_APPLICABLE = Said("does not apply")
NOTE = (
    "PMCC is winding down, so no arm runs today. Its declared arms can still be compared; each is marked off."
)

TABLE = (
    Setting("lifecycle", "TRADE", "Lifecycle", "text"),
    Setting("short_rule", "TRADE", "Short call picked by", "text"),
    Setting("long_delta_min", "TRADE", "Long call delta at least"),
    Setting("long_delta_max", "TRADE", "Long call delta at most"),
    Setting("allow_extrinsic_fallback", "TRADE", "Fall back on extrinsic", "on"),
    Setting("max_long_extrinsic", "TRADE", "Long call extrinsic at most, a share, with no delta", "usd"),
    Setting("short_delta_target", "TRADE", "Short call delta nearest"),
    Setting("short_delta_min", "TRADE", "Short call delta at least"),
    Setting("short_delta_max", "TRADE", "Short call delta at most"),
    Setting("short_dte_min", "TRADE", "Short call expiry at least, days"),
    Setting("short_dte_max", "TRADE", "Short call expiry at most, days"),
    Setting("long_dte_min", "TRADE", "Long call expiry at least, days"),
    Setting("long_dte_max", "TRADE", "Long call expiry at most, days"),
    Setting("long_dte_target", "TRADE", "Long call expiry nearest, days"),
    Setting("leap_dte_min", "TRADE", "Year-long call expiry at least, days"),
    Setting("leap_dte_max", "TRADE", "Year-long call expiry at most, days"),
    Setting("leap_dte_target", "TRADE", "Year-long call expiry nearest, days"),
    Setting("entry_window_start", "ENTRY", "Weekly short sold from", "time"),
    Setting("entry_window_end", "ENTRY", "Weekly short sold to", "time"),
    Setting("entry_symbols_per_session", "ENTRY", "First entries a session", absent="no cap"),
    Setting("from", "ENTRY", "Starts on", "text", absent="from the start"),
    Setting("max_positions", "ENTRY", "Positions open at most, an arm", scope="module"),
    Setting("max_leg_spread_pct", "FILTERS", "Leg spread at most, of the mid", "frac"),
    Setting("max_leg_spread_abs", "FILTERS", "Leg spread refused only when wider than, a share", "usd"),
    Setting("deep_window_pct", "FILTERS", "Strikes fetched below spot", "frac"),
    Setting("deep_window_pct_by_symbol", "FILTERS", "Strikes fetched below spot, by symbol", "frac"),
    Setting("max_quote_age_seconds", "FILTERS", "Oldest quote", "sec", scope="module"),
    Setting("exec_window_start", "EXITS", "Act on marks from", "time"),
    Setting("tv_managed_exit", "EXITS", "Close early on time value", "on"),
    Setting("tv_close_threshold", "EXITS", "Close at time value under, a share", "usd"),
    Setting("early_roll_decay", "EXITS", "Early roll at time value gone", "frac"),
    Setting("breach_roll", "EXITS", "Roll on a breach", "on"),
    Setting("assignment_roll", "EXITS", "Roll an assignment-exposed short", "on"),
    Setting("stop_loss_frac", "EXITS", "Stop, of the long call's cost", "frac"),
    Setting("long_close_dte", "EXITS", "Close when the long call is at, days"),
    Setting("roll_time_offset", "EXITS", "Roll from, before the close", "min"),
    Setting("roll_deadline_offset", "EXITS", "Buy back by, before the close", "min"),
    Setting("account_policy", "EXITS", "Account policy", "text"),
    Setting("pin_buffer_pct", "EXITS", "Let expire when out of the money by", "frac"),
    Setting("assignment_exposure_tv", "OTHER", "Assignment-exposed under, time value a share", "usd"),
    Setting("settle_time", "OTHER", "Settle at", "time", scope="module"),
    Setting("disposition_time", "OTHER", "Shares covered and longs sold from", "time", scope="module"),
    Setting("settlement_max_age_seconds", "OTHER", "Settlement print at most", "sec", scope="module"),
)

# Not settings, or said elsewhere: the size goes in the automation fragment and the names in the
# symbol row; the declared calendars, roots and settlement styles are data the loop checks against;
# `short_dte_target` is never read (the short is the soonest Friday in its window); `wind_down` is the
# module's state, said in its note.
SKIP = frozenset(
    {
        "quantity",
        "enabled",
        "arm",
        "wind_down",
        "short_dte_target",
        "symbols",
        "symbol_from",
        "occ_roots",
        "settlement_style",
        "earnings",
        "dividends",
        "source",
        "stream_window",
        "skew_samples",
        "tastytrade_costs",
        "books",
        "arms",
        "defaults",
    }
)

# The settings only a held-long arm reads (`management.evaluate_held_long`, `clock.held_long_plan`,
# the paced first entries), and those only the weekly lifecycle reads (`management.evaluate`,
# `clock.expiration_plan`'s long).
HELD_LONG_ONLY = frozenset(
    {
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
        # An arm's own window times only a held-long arm's weekly short; entries read `defaults`' (when).
        "entry_window_start",
        "entry_window_end",
    }
)
WEEKLY_ONLY = frozenset(
    {"long_dte_min", "long_dte_max", "long_dte_target", "tv_managed_exit", "tv_close_threshold"}
)

CODE = {
    **clock.DTE_DEFAULTS,
    **clock.LEAP_DEFAULTS,
    **engine.LONG_DEFAULTS,
    **engine.SHORT_DELTA_DEFAULTS,
    "deep_window_pct": provider.DEFAULT_DEEP_WINDOW_PCT,
}


def base(config: Mapping) -> dict:
    """The module-wide settings as the loop reads them from `defaults`, its code values included."""
    defaults = config.get("defaults") or {}
    if not isinstance(defaults, Mapping):
        raise TypeError("defaults is not a block of settings")
    code = {
        **engine.MODULE_DEFAULTS,
        "max_quote_age_seconds": provider.DEFAULT_MAX_QUOTE_AGE_SECONDS,
        "settle_time": min_to_hhmm(paper_loop.DEFAULT_SETTLE_MIN),
        "entry_window_start": management.PARAM_DEFAULTS["entry_window_start"],
        "entry_window_end": management.PARAM_DEFAULTS["entry_window_end"],
    }
    return {**code, **{k: v for k, v in defaults.items() if k in code}}


def arm_params(config: Mapping, arm: str, symbols: list[str]) -> dict:
    """The arm's settings as the loop reads them, over the code's own values, with what its lifecycle
    never reads saying so and the deep window resolved for each symbol it enters."""
    loop = paper_loop.arm_params(dict(config), arm)
    params = {**CODE, **loop}
    # The params the loop passes, not ours: the code's scalar would stop the lookup before `defaults`' map.
    params["deep_window_pct_by_symbol"] = {
        s: provider.deep_window_pct_for(dict(config), s, loop) for s in symbols
    }
    return {**params, **{k: NOT_APPLICABLE for k in _unread(params)}}


def _unread(params: Mapping) -> frozenset[str]:
    """What the arm's lifecycle never reads. The short's delta is read wherever the short is picked by
    delta: a held-long arm's every short, a weekly arm's by its rule."""
    if management.is_held_long(params):
        return WEEKLY_ONLY
    if params.get("short_rule") == "delta":
        return HELD_LONG_ONLY
    return HELD_LONG_ONLY | frozenset(engine.SHORT_DELTA_DEFAULTS)


def _legs(params: Mapping, held: bool) -> str:
    long_band = f"{words(params['long_delta_min'])} to {words(params['long_delta_max'])} delta"
    by_delta = f"a weekly call at {words(params['short_delta_target'])} delta above its strike"
    if held:
        return f"hold a call at {long_band}, sell {by_delta}"
    short = by_delta if params.get("short_rule") == "delta" else "the call nearest spot"
    return f"buy a call at {long_band}, sell {short}"


def _expiry(params: Mapping, held: bool) -> str:
    short = f"short {params['short_dte_min']} to {params['short_dte_max']} days out"
    if held:
        return (
            f"{short}, long a standard monthly {params['leap_dte_min']} to {params['leap_dte_max']} days out"
        )
    return f"{short}, long {params['long_dte_min']} to {params['long_dte_max']} days out"


def shared(symbols: list[str], module: Mapping, params: Mapping) -> tuple[dict, list[dict]]:
    """The settings an automation also has: the trading days and size in the automation format, and
    the symbols, legs, expiry and entry window on the automation's own rows."""
    held = management.is_held_long(params)
    rows = [
        automation_row("symbol", ", ".join(symbols) or "none"),
        automation_row("legs", _legs(params, held)),
        automation_row("expiry", _expiry(params, held)),
        automation_row(
            "when", f"{module['entry_window_start']} to {module['entry_window_end']} ET, any trading day"
        ),
    ]
    return {"weekdays": [0, 1, 2, 3, 4], "size": {"contracts": module["quantity"]}}, rows


def _state(block: Mapping, arm: str, session: str) -> tuple[str, str | None]:
    if arm not in engine.ARMS:
        return "off", "not an arm the loop runs"
    if engine.arm_on(dict(block), arm, session):
        return "running", None
    if not block.get("enabled", engine.DEFAULT_ENABLED.get(arm, False)):
        return "off", "not enabled"
    return "off", f"starts {block.get('from')}"


def _one(config: Mapping, arm: str, block, symbols: list[str], session: str) -> tuple[dict, dict, tuple]:
    """(the arm's params, its own block, its state), or the arm off with why when its block does not read."""
    try:
        if not isinstance(block, Mapping):
            raise TypeError(f"the {arm} block is not a block of settings")
        own = dict(block)  # its notes (`_`) are no setting: core leaves them out
        return arm_params(config, arm, symbols), own, _state(block, arm, session)
    except Exception as exc:  # noqa: BLE001 - any shape of block; the arm reads off, the rest read
        return {"arm": arm}, {}, ("off", why(exc))


def settings(config: Mapping, session: str) -> dict:
    """Every arm the loop runs and every arm the config declares, and whether it would enter on
    `session` (an ISO date) by the loop's own test (`engine.arm_on`). While the module winds down none
    does. One arm's block that does not read puts that arm off with why; `defaults` that do not read
    put every arm off."""
    config = dict(config)
    try:
        module = base(config)
        declared = _cfg.registry(config, label=MODULE)
        symbols = engine.entry_symbols(config, session)
    except Exception as exc:  # noqa: BLE001 - any shape of config; every arm reads off with why
        stopped, module, declared, symbols = why(exc), {}, {}, []
    else:
        stopped = None
    winding_down = not stopped and bool((config.get("defaults") or {}).get(management.WIND_DOWN))
    names = list(engine.ARMS) + [a for a in declared if a not in engine.ARMS and not str(a).startswith("_")]
    arms, states = [], {}
    for arm in names:
        if stopped:
            params, own, states[arm] = {"arm": arm}, {}, ("off", stopped)
        else:
            params, own, states[arm] = _one(config, arm, declared.get(arm) or {}, symbols, session)
        if winding_down and states[arm][0] == "running":
            states[arm] = ("off", "winding down: no arm enters")
        arms.append((arm, params, own))
    return arm_settings(
        MODULE,
        arms,
        TABLE,
        SKIP,
        lambda p: shared(symbols, module, p) if module and "lifecycle" in p else ({}, []),
        base=module,
        states=states,
        note=NOTE if winding_down else None,
    )


def read(path: str | None = None, session: str | None = None) -> dict:
    from cherrypick.pmcc.cli import load_config

    return settings(load_config(path), session or clock.now_et().date().isoformat())
