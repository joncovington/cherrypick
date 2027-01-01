"""ladder's arms in words (#1798), for the console's Compare › settings tab.

Each declared arm, resolved as the paper loop resolves it (`paper_loop.arm_params`), worded by the
table below through `core.armwords`. The trading hours and the quote age are read once for the
module (`paper_loop.defaults`), never from an arm's block: they are module-wide rows, and an arm
that sets one is told its value is not read.

A fund may size its own lots (`lot_dollars`, `min_shares`, `max_open_lots` under `names`), laid over
every arm alike (`paper_loop.name_params`). Those rows read the arm's value, then each fund's own:
`$1000 · SOXL: $500`. An arm may also set its own drop and gain for a fund (`levels`), worded the same
way: `7% · TQQQ: 4%`. The arm stays the one identity; there is no row per arm and fund. An arm that lists its
own funds (`symbols`) reads those on its symbol row, and no other fund's sizes.

A follower (`follows_live: true`, `paper_loop.follower_params`) reads the live block: its funds,
lot size, caps, dollar ceiling and buy window are live's, with a symbol's own size after them only where
its live ladder sets one.
"""

from __future__ import annotations

from collections.abc import Mapping

from cherrypick.core import config as _cfg
from cherrypick.core.armwords import Setting, arm_settings, automation_row, why, words

from cherrypick.ladder import paper_loop, stream_request

MODULE = "ladder"

# The levels an arm may set for a fund (`paper_loop.LEVEL_KEYS`), worded after the arm's own as the sizes are.
LEVELS = {"drop": "frac", "gain": "frac"}

# How each setting a fund may set for itself (`paper_loop.FUND_KEYS`) is written.
BY_FUND = {"lot_dollars": "usd", "min_shares": "num", "max_open_lots": "num"}

TABLE = (
    Setting("entry", "ENTRY", "Entry rule", "text"),
    Setting("drop", "ENTRY", "Buy under the reference", "text"),
    Setting("session_start", "ENTRY", "Hours from", "time", scope="module"),
    Setting("session_end", "ENTRY", "Hours to", "time", scope="module"),
    Setting("max_quote_age_seconds", "FILTERS", "Oldest quote", "sec", scope="module"),
    Setting("target", "EXITS", "Target rule", "text"),
    Setting("gain", "EXITS", "Sell at a gain of", "text"),
    # Worded here with each fund's own value after the arm's (`_by_fund`), so written as text.
    Setting("lot_dollars", "SIZE", "Dollars a lot", "text"),
    Setting("min_shares", "SIZE", "Fewest shares in a lot", "text"),
    Setting("max_open_lots", "SIZE", "Open lots per fund", "text"),
    Setting("max_open_lots_total", "SIZE", "Open lots across funds"),
    # A follower's own rows: what it follows and the live limits paper has no other arm for.
    Setting("follows", "ENTRY", "Follows the live arm", "text"),
    Setting("buy_start", "ENTRY", "Buys from (live's window)", "time"),
    Setting("buy_end", "ENTRY", "Buys to (live's window)", "time"),
    Setting("max_open_lots_per_group", "SIZE", "Open lots per correlated group"),
    Setting("max_open_dollars", "SIZE", "Dollar ceiling", "usd"),
)

# Not settings: whether the arm runs (its state says so) and its own name, both in its params. The
# live block, the funds and the source are top-level, never in an arm's params; one set on an arm is
# not read, so it shows as that arm's own.
# A follower's marker (`follows_live`, said by its `follows` row), its funds (its `symbol` row) and the
# correlated groups (the live block's own, read on the Config page) are not rows of their own. Each symbol's
# own ladder settings are worded on the size rows, an arm's `levels` on its drop and gain rows, and the funds
# it lists (`symbols`) on its `symbol` row.
SKIP = frozenset(
    {"enabled", "arm", "follows_live", "funds", "correlated_groups", "ladders", "levels", "symbols"}
)


def _by_fund(params: Mapping, funds: Mapping[str, Mapping]) -> dict:
    """`params` with each fund-sized setting worded: the arm's value, then each fund that sets its own."""
    out = dict(params)
    for key, kind in BY_FUND.items():
        if key in params:
            own = [
                f"{sym}: {words(spec[key], kind)}"
                for sym, spec in funds.items()
                if key in spec and paper_loop.buys_fund(params, sym)
            ]
            out[key] = " · ".join([words(params[key], kind), *own])
    for key, kind in LEVELS.items():
        if key in params:
            own = [
                f"{sym}: {words(x[key], kind)}"
                for sym, x in params.get("levels", {}).items()
                if x[key] != params[key]
            ]
            out[key] = " · ".join([words(params[key], kind), *own])
    return out


def shared(funds: Mapping[str, Mapping], params: Mapping) -> tuple[dict, list[dict]]:
    """The settings an automation also has: the trading days in the automation format, and the funds,
    legs, expiry and hours on the automation's own rows. Lots are shares, so no size in contracts:
    the lot's own rows say it."""
    follower = "follows" in params
    symbols = params["funds"] if follower else [f for f in funds if paper_loop.buys_fund(params, f)]
    start, end = (
        (params["buy_start"], params["buy_end"])
        if follower
        else (params["session_start"], params["session_end"])
    )
    rows = [
        automation_row("symbol", ", ".join(symbols) or "none"),
        automation_row("legs", "buy shares of the fund in lots, each lot sold on its own"),
        automation_row("expiry", "none: held until its target"),
        automation_row("when", f"{start} to {end} ET"),
    ]
    return {"weekdays": [0, 1, 2, 3, 4]}, rows


def settings(config: Mapping) -> dict:
    """Every declared arm's settings, each resolved as the paper loop resolves it, and whether it runs
    by the loop's own test (`paper_loop.arm_params`). One arm's block never stops the others being
    read: whatever it raises marks that arm off with why."""
    config = dict(config)
    funds = stream_request.names(config)
    arms, states = [], {}
    for arm, block in _cfg.registry(config, label=MODULE).items():
        if str(arm).startswith("_"):
            continue
        try:
            own = dict(block or {})
            if paper_loop.is_follower(own):
                params = paper_loop.follower_params(config, arm, own)
                params = _by_fund(params, params.get("ladders", {}))  # live's own, never `names`'
            else:
                params = _by_fund(paper_loop.arm_params(config, arm, own), funds)
        except Exception as exc:  # noqa: BLE001 - any shape of block; the arm reads off, the rest read
            own, params = {}, {"arm": arm}  # nothing of its own read; the module's rows still are
            states[arm] = ("off", why(exc))
        else:
            states[arm] = ("running", None)
        # As the loop skips it: a disabled arm is off for that, whatever else its block says.
        if isinstance(block, Mapping) and block.get("enabled", True) is False:
            states[arm] = ("off", "not enabled")
        arms.append((arm, params, own))
    return arm_settings(
        MODULE,
        arms,
        TABLE,
        SKIP,
        lambda p: shared(funds, p),
        base=paper_loop.defaults(config),
        states=states,
    )


def read(path: str | None = None) -> dict:
    from cherrypick.ladder.cli import load_config

    return settings(load_config(path))
