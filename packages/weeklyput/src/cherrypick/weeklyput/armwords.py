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

from cherrypick.weeklyput import clock, engine, paper_loop, stream_request

MODULE = "weeklyput"
REGULAR_CLOSE_MIN = 16 * 60  # a half day is not traded, so the window always reads off the 16:00 close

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


def base_params(config: Mapping) -> dict:
    """The module's own settings as the loop reads them, its code defaults included."""
    return {
        **clock.WINDOW_DEFAULTS,
        "put_band": list(stream_request.DEFAULT_PUT_BAND),
        **paper_loop.defaults(dict(config)),
    }


def _hhmm(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def shared(config: Mapping, base: Mapping, params: Mapping) -> tuple[dict, list[dict]]:
    """The settings an automation also has: the entry weekday and size in the automation format, and
    the names, legs, expiry and entry window on the automation's own rows."""
    try:
        symbols = ", ".join(paper_loop.arm_names(dict(config), str(params["arm"])))
    except (ValueError, TypeError) as exc:
        symbols = f"its names do not read: {exc}"
    legs = f"sell the put nearest {words(engine.TARGET_DELTA)} delta"
    if params.get("long_delta") is not None:
        legs += f", buy the put nearest {words(params['long_delta'])} delta below it"
    start = REGULAR_CLOSE_MIN - int(base["decision_minutes_before_close"])
    end = start + int(base["decision_window_minutes"])
    rows = [
        automation_row("symbol", symbols),
        automation_row("legs", legs),
        automation_row("expiry", f"the weekly expiry {clock.TENOR_DAYS} days out, never a monthly week"),
        automation_row("when", f"{_hhmm(start)} to {_hhmm(end)} ET on the entry session"),
    ]
    return {"weekdays": [4], "size": {"contracts": params.get("quantity", 1)}}, rows


def _state(config: dict, arm: str, block: Mapping) -> tuple[str, str | None]:
    """running, or off with why: not enabled, or a block the loop refuses (as `sound_arms` does)."""
    if not (block or {}).get("enabled", True):
        return "off", "not enabled"
    try:
        paper_loop.long_delta(paper_loop.merged_params(config, arm))
        paper_loop.arm_names(config, arm)
    except (ValueError, TypeError) as exc:
        return "off", str(exc)
    return "running", None


def settings(config: Mapping) -> dict:
    """Every declared arm's settings, each resolved as the paper loop resolves it."""
    config = dict(config)
    declared = _cfg.registry(config, label=MODULE)
    base = base_params(config)
    arms = [(a, paper_loop.merged_params(config, a), dict(block or {})) for a, block in declared.items()]
    states = {a: _state(config, a, block) for a, block in declared.items()}
    return arm_settings(
        MODULE, arms, TABLE, SKIP, lambda p: shared(config, base, p), base=base, states=states
    )


def read(path: str | None = None) -> dict:
    from cherrypick.weeklyput.cli import load_config

    return settings(load_config(path))
