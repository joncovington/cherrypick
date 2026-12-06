"""weeklyput's arms in words (#1798), for the console's Compare › settings tab.

Each declared arm, resolved as the paper loop resolves it (`paper_loop.merged_params`), worded by
the table below through `core.armwords`. The decision window, the put band, the marks and the
settle alert are read once for the module (`paper_loop.defaults`), never from an arm's block: they
are module-wide rows, and an arm that sets one is told its value is not read.

The short put's delta and the tenor are fixed in code (`engine.TARGET_DELTA`, `clock.TENOR_DAYS`):
they are worded in the legs and expiry rows, never typed again here.
"""

from __future__ import annotations

from collections.abc import Mapping

from cherrypick.core import config as _cfg
from cherrypick.core.armwords import Setting, arm_settings, automation_row, words
from cherrypick.core.clock import RTH_CLOSE_MINUTE, min_to_hhmm

from cherrypick.weeklyput import clock, engine, paper_loop, stream_request

MODULE = "weeklyput"

TABLE = (
    Setting("long_delta", "TRADE", "Long put delta", absent="none: a naked put"),
    Setting("decision_minutes_before_close", "ENTRY", "Window opens before the close", "min", scope="module"),
    Setting("decision_window_minutes", "ENTRY", "Window stays open", "min", scope="module"),
    Setting("max_quote_age_seconds", "FILTERS", "Oldest quote at entry", "sec"),
    Setting("put_band", "OTHER", "Puts subscribed, below spot", "frac", scope="module"),
    Setting("mark_interval_minutes", "OTHER", "Open puts marked every", "min", scope="module"),
    Setting(
        "assignment_extrinsic", "OTHER", "Assignment-exposed under, time value a share", "usd", scope="module"
    ),
    Setting("settle_alert_sessions", "OTHER", "Missing close alerted after, sessions", scope="module"),
)

# Not settings, or said elsewhere: the size goes in the automation fragment, the names in the symbol row.
SKIP = frozenset({"quantity", "names", "enabled", "arm", "source", "stream_cache_db"})


def base_params(config: dict) -> dict:
    """The module's own settings as the loop reads them, its code defaults included."""
    return {
        **clock.WINDOW_DEFAULTS,
        "put_band": list(stream_request.DEFAULT_PUT_BAND),
        **paper_loop.defaults(config),
    }


def shared(symbols: str, params: Mapping) -> tuple[dict, list[dict]]:
    """The settings an automation also has: the size in the automation format, and the names, legs,
    expiry and entry window on the automation's own rows. `params` holds the module's window
    (module-wide, laid over the arm's); a half day is not traded, so it reads off the regular close.
    No weekday: the entry session is the one 7 days before the expiry, a Thursday when a holiday
    moves the expiry, so the when row says so rather than a fixed day."""
    legs = f"sell the put nearest {words(engine.TARGET_DELTA)} delta"
    if params.get("long_delta") is not None:
        legs += f", buy the put nearest {words(params['long_delta'])} delta below it"
    try:
        start = RTH_CLOSE_MINUTE - int(params["decision_minutes_before_close"])
        end = start + int(params["decision_window_minutes"])
        when = f"{min_to_hhmm(start)} to {min_to_hhmm(end)} ET, {clock.TENOR_DAYS} days before the expiry"
    except (KeyError, TypeError, ValueError) as exc:
        when = f"the window does not read: {exc!r}"
    rows = [
        automation_row("symbol", symbols),
        automation_row("legs", legs),
        automation_row("expiry", f"the weekly expiry {clock.TENOR_DAYS} days out, never a monthly week"),
        automation_row("when", when),
    ]
    return {"size": {"contracts": params.get("quantity", 1)}}, rows


def settings(config: Mapping) -> dict:
    """Every declared arm's settings, each resolved as the paper loop resolves it, and whether it
    runs by the loop's own test (`paper_loop.sound_arm`)."""
    config = dict(config)
    arms, states, symbols = [], {}, {}
    for arm, block in _cfg.registry(config, label=MODULE).items():
        own = dict(block or {})
        arms.append((arm, paper_loop.merged_params(config, arm), own))
        try:
            symbols[arm] = ", ".join(paper_loop.sound_arm(config, arm))
            states[arm] = ("running", None) if own.get("enabled", True) else ("off", "not enabled")
        # Wider than the loop's own catch: one arm's block must never stop the others being read.
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            symbols[arm] = f"its names do not read: {exc}"
            states[arm] = ("off", str(exc))
    return arm_settings(
        MODULE,
        arms,
        TABLE,
        SKIP,
        lambda p: shared(symbols[p["arm"]], p),
        base=base_params(config),
        states=states,
    )


def read(path: str | None = None) -> dict:
    from cherrypick.weeklyput.cli import load_config

    return settings(load_config(path))
