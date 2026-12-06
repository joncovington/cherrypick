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


def window_words(base: Mapping) -> tuple[str, str | None]:
    """The entry window as the when row reads it, and why it does not read, or None. A half day is
    not traded, so it reads off the regular close. No weekday: the entry session is the one 7 days
    before the expiry, a Thursday when a holiday moves the expiry, so the row says so."""
    minutes = {}
    for key in ("decision_minutes_before_close", "decision_window_minutes"):
        try:
            minutes[key] = int(base[key])
        except (KeyError, TypeError, ValueError, OverflowError):
            why = f"the window does not read: {key} is {base.get(key)!r}, not a whole number of minutes"
            return why, why
    start = RTH_CLOSE_MINUTE - minutes["decision_minutes_before_close"]
    end = start + minutes["decision_window_minutes"]
    return f"{min_to_hhmm(start)} to {min_to_hhmm(end)} ET, {clock.TENOR_DAYS} days before the expiry", None


def shared(symbols: str, when: str, params: Mapping) -> tuple[dict, list[dict]]:
    """The settings an automation also has: the size in the automation format, and the names, legs,
    expiry and entry window on the automation's own rows."""
    legs = f"sell the put nearest {words(engine.TARGET_DELTA)} delta"
    if params.get("long_delta") is not None:
        legs += f", buy the put nearest {words(params['long_delta'])} delta below it"
    rows = [
        automation_row("symbol", symbols),
        automation_row("legs", legs),
        automation_row("expiry", f"the weekly expiry {clock.TENOR_DAYS} days out, never a monthly week"),
        automation_row("when", when),
    ]
    return {"size": {"contracts": params.get("quantity", 1)}}, rows


def _why(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"


def settings(config: Mapping) -> dict:
    """Every declared arm's settings, each resolved as the paper loop resolves it, and whether it
    runs by the loop's own test (`paper_loop.sound_arm`) and a window that reads. One arm's block
    never stops the others being read: whatever it raises marks that arm off with why."""
    config = dict(config)
    base = base_params(config)
    when, window_problem = window_words(base)
    arms, states, symbols = [], {}, {}
    for arm, block in _cfg.registry(config, label=MODULE).items():
        try:
            own, params = dict(block or {}), paper_loop.merged_params(config, arm)
        except Exception as exc:  # noqa: BLE001 - any shape of block; the arm reads off, the rest read
            own, params = {}, {"arm": arm}
            symbols[arm], states[arm] = f"its block does not read: {_why(exc)}", ("off", _why(exc))
        else:
            try:
                symbols[arm] = ", ".join(paper_loop.sound_arm(config, arm))
            except Exception as exc:  # noqa: BLE001 - as above
                symbols[arm], states[arm] = f"its names do not read: {_why(exc)}", ("off", _why(exc))
            else:
                enabled = own.get("enabled", True)
                states[arm] = ("off", window_problem) if window_problem else ("running", None)
                if not enabled:
                    states[arm] = ("off", "not enabled")
        arms.append((arm, params, own))
    return arm_settings(
        MODULE,
        arms,
        TABLE,
        SKIP,
        lambda p: shared(symbols[p["arm"]], when, p),
        base=base,
        states=states,
    )


def read(path: str | None = None) -> dict:
    from cherrypick.weeklyput.cli import load_config

    return settings(load_config(path))
