"""Synthetic-fill paper-trading engine for MEICAgent.

Pure functions over an already-fetched market snapshot — this module never calls the
broker. The calling skill (.claude/commands/paper-loop.md) fetches each symbol's chain,
quotes, VIX, and GEX once per iteration (exactly like the live loop's Step 4) and hands
the result to `process_symbol`, which evaluates all four risk profiles from
config.risk.json against that one snapshot, synthesizes fills/exits, and writes to the
paper database (paper_trades.db in the data home, selected via --db or MEIC_DB_PATH).

Design mirrors the live Step 6 hard-stops (docs/agent-loop.md) and the entry/stop math specified
in .claude/commands/execute-entry.md and .claude/commands/stop-management.md, but applies
them deterministically (fixed policy, no agent judgment) so the four profiles are
compared on identical, reproducible criteria. See docs/paper-trading.md.
"""

import argparse
import contextlib
import json
import logging
import math
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

# One ET for the suite — see cherrypick.core.clock.
from cherrypick.core.clock import ET as _ET  # noqa: E402

# The instant a catch-up settlement pass stands at (`pinned_clock`), or None for the wall clock.
_PINNED_NOW: datetime | None = None


def _now_et():
    return _PINNED_NOW if _PINNED_NOW is not None else datetime.now(_ET)


@contextlib.contextmanager
def pinned_clock(instant: datetime):
    """Every timestamp this engine writes reads `instant` for the duration of the block.

    For `paper_loop.settle_overdue`, which settles a session hours (or days) after its close: the
    exit_time of a position that expired at the bell is the bell, not the moment an outage ended.
    That pass is the only caller; the loop's own ticks run on the wall clock."""
    global _PINNED_NOW
    previous = _PINNED_NOW
    _PINNED_NOW = instant
    try:
        yield
    finally:
        _PINNED_NOW = previous


_HERE = os.path.dirname(os.path.abspath(__file__))

from datetime import date as _date  # noqa: E402

from cherrypick.core import calendar as _cal  # noqa: E402
from cherrypick.core import entry as _entry  # noqa: E402
from cherrypick.core import fees as _fees  # noqa: E402
from cherrypick.core import profiles as _profiles  # noqa: E402

from cherrypick.meic import db as _meic_db  # noqa: E402
from cherrypick.meic import paths as _paths  # noqa: E402
from cherrypick.meic import regime as _regime  # noqa: E402
from cherrypick.meic import stabilization_gate as _stabilization_gate  # noqa: E402


def _is_event_day(today, predicate) -> bool:
    """Gate on a 'YYYY-MM-DD' snapshot date string (or None) via a cherrypick.core.calendar predicate."""
    if not today:
        return False
    try:
        d = _date.fromisoformat(today)
    except (ValueError, TypeError):
        return False
    return predicate(d)


ALL_PROFILE_NAMES = ["conservative", "moderate", "aggressive", "very-aggressive"]


def all_profile_names(profiles: dict | None = None) -> list[str]:
    """Every profile the paper engine evaluates, in a stable order: the canonical risk ladder
    first (ALL_PROFILE_NAMES), then any additional experiment / exploratory profiles from
    config.risk.json in file order. Derived from the profile registry so newly-added profiles
    are picked up without editing a hardcoded list — the four-name list was the only place
    (besides the EOD report) that pinned the roster to exactly the ladder."""
    profiles = load_profiles() if profiles is None else profiles
    # Skip underscore-prefixed registry keys (documentation notes, e.g. "_experiment_note"), which
    # are not profiles — mirrors merge_profile's own `_`-comment convention. Also skip any profile
    # explicitly turned off with `enabled: false` (the paper-experiment disable switch); a missing
    # `enabled` defaults to on, so the ladder and any active cell are unaffected.
    names = [n for n in profiles if not n.startswith("_") and profiles[n].get("enabled", True) is not False]
    ordered = [n for n in ALL_PROFILE_NAMES if n in names]
    ordered += [n for n in names if n not in ALL_PROFILE_NAMES]
    return ordered


# ---------------------------------------------------------------------------
# tastytrade fee schedule — one home in cherrypick.core.fees. The schedule, constants, and
# per-symbol broad-based index exchange fee live in the shared module (also used by db.py's live
# fee estimate and, in equity form, by EarningsAgent). These thin wrappers keep MEIC's paper call
# sites + tests stable and pass ndigits=4 so paper fees keep their exact sub-cent precision (2dp
# rounding would break fee linearity across quantity). See cherrypick.core.fees.
# ---------------------------------------------------------------------------


def open_fees(symbol: str, quantity: int = 1) -> float:
    """Fee to open a full 4-leg IC (2 sell legs: short put + short call)."""
    return _fees.ic_open_fee(symbol, quantity, legs=4, sell_legs=2, ndigits=4)


def close_fees_full_ic(symbol: str, quantity: int = 1) -> float:
    """Fee to actively close a full 4-leg IC (2 sell legs: BTC short put + short call)."""
    return _fees.ic_close_fee(symbol, quantity, legs=4, sell_legs=2, ndigits=4)


def close_fees_one_side(symbol: str, quantity: int = 1) -> float:
    """Fee to actively close one side (2 legs: 1 short being bought back = 1 sell-side TAF)."""
    return _fees.ic_close_fee(symbol, quantity, legs=2, sell_legs=1, ndigits=4)


settlement_itm_strikes = _fees.settlement_itm_strikes  # moved to core; meic callers keep this name


def expire_fees(itm_strikes: int = 0) -> float:
    """What cash settlement costs: $5 per ITM strike (`settlement_itm_strikes`), never per contract.

    It charged nothing until 2026-09-24 ("expiration is not a transaction"), which was true for an
    OTM leg and wrong for an ITM one: SPX/XSP cash settlement is an exercise/assignment event the
    broker charges for, and every sibling module (flies, bwb, calendars, curve, pmcc) charged it.
    2,379 ITM settlements in the paper ledger went uncharged, $11,895."""
    return _fees.ic_expire_fee(itm_strikes)


def stop_fees():
    """The fee schedule `stop_policies` charges a derived book: the same four charges the real book
    pays, so a derived net and a real net are the same quantity."""
    from cherrypick.meic import stop_policies as _sp

    def expire_side(row: dict, side: str, underlying) -> float | None:
        n = settlement_itm_strikes(
            row.get("put_strike"),
            row.get("call_strike"),
            row.get("wing_width"),
            underlying,
            put_open=side == "put",
            call_open=side == "call",
            put_wing=row.get("put_wing"),
            call_wing=row.get("call_wing"),
        )
        return None if n is None else expire_fees(n)

    return _sp.Fees(
        open=open_fees,
        one_side=close_fees_one_side,
        full_ic=close_fees_full_ic,
        expire_side=expire_side,
    )


# ---------------------------------------------------------------------------
# Modeled slippage (parity with cherrypick.core.fees / earnings)
#
# MEIC previously priced every paper fill at the worst case -- natural bid to open
# (short legs at bid, longs at ask) and ask/bid * stop_limit to close -- baking ~100%
# of the spread in as implicit slippage. That is far stricter than the earnings model
# (0.125 of the spread from mid). These helpers price a vertical at MID plus/minus a
# `slippage_frac_of_spread` haircut so both suite modules assume the same worked-limit
# fill. Settlement (cash-settled intrinsic value) has no spread and is unaffected.
#
# The fraction IS core's `slippage_frac_of_spread`, structurally -- not a literal kept in
# lockstep by comment. The 2026-07-17 slippage-literature review (see that module's comment)
# places 0.125 at the optimistic edge of the 25-50%-of-the-way-to-the-touch practitioner band.
# ---------------------------------------------------------------------------

DEFAULT_SLIPPAGE_FRAC = _fees.DEFAULT_COSTS["slippage_frac_of_spread"]


def fill_frac(params: dict, symbol: str | None) -> float:
    """The paper fill fraction for `symbol`: the arm's `slippage_frac_of_spread_by_symbol[symbol]`,
    then its flat `slippage_frac_of_spread`, then core's per-symbol entry, then core's flat
    fraction (`fees.slippage_frac`)."""
    return _fees.slippage_frac(symbol, params)


def _quote_usable(q: dict | None) -> bool:
    """A leg quote the exit math can actually price: both sides present and not crossed.
    A crossed quote (bid > ask) is a feed artifact — averaging it would price a stop
    trigger off a fiction, so it counts as unavailable, exactly like a missing quote."""
    if not q:
        return False
    bid, ask = q.get("bid"), q.get("ask")
    if bid is None or ask is None:
        return False
    return bid <= ask


def _leg_mid(q: dict) -> float:
    """Mid of a leg quote, falling back to (bid+ask)/2 when no explicit mid is present."""
    m = q.get("mid")
    return m if m is not None else (q.get("bid", 0.0) + q.get("ask", 0.0)) / 2.0


def _leg_spread(q: dict) -> float:
    return max(q.get("ask", 0.0) - q.get("bid", 0.0), 0.0)


def _open_credit(short_q: dict, long_q: dict, slippage_frac: float) -> float:
    """Credit received opening a vertical (sell short, buy long): mid MINUS the haircut."""
    mid = _leg_mid(short_q) - _leg_mid(long_q)
    return mid - slippage_frac * (_leg_spread(short_q) + _leg_spread(long_q))


def _close_cost(short_q: dict, long_q: dict, slippage_frac: float) -> float:
    """Cost to close a vertical (buy back short, sell long): mid PLUS the same haircut."""
    mid = _leg_mid(short_q) - _leg_mid(long_q)
    return mid + slippage_frac * (_leg_spread(short_q) + _leg_spread(long_q))


# ---------------------------------------------------------------------------
# Risk-profile loading
# ---------------------------------------------------------------------------


def load_profiles() -> dict:
    # The machine's registry, else the shipped control-only example (paths.risk_profiles_path).
    return _profiles.load_profiles(external_path=str(_paths.risk_profiles_path()))


def load_base_config() -> dict:
    """The base config `process_symbol` merges every arm over. `$MEIC_CONFIG` names a snapshot of it
    instead (the quote-history replay and the backtest run from one, beside `$MEIC_RISK_CONFIG`); read
    here only, so nothing that WRITES the config can be pointed elsewhere by it."""
    override = os.environ.get("MEIC_CONFIG")
    path = Path(os.path.expandvars(os.path.expanduser(override))) if override else _paths.config_path()
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _merged_params(base_config: dict, profile: dict) -> dict:
    """Profile keys override base config keys, matching /set-risk-profile's partial-override
    semantics — unspecified keys (force_close_time, max_wing_width, etc.) fall through. Flat overlay
    via cherrypick.core.profiles.

    A profile marked `follows_live: true` is merged onto what live trades (`live_params`) instead
    of onto the top level, so a shadow of live stays live's twin when the `live` block changes.

    A profile with `shadow_of: "<arm>"` is merged onto what live WOULD trade if `live.arm` named that
    arm, so the twin of one arm stays that arm's paper measurement whichever arm live runs today:
    switching `live.arm` moves `follows_live` arms with it, and leaves every `shadow_of` arm where it
    was (the live block's own overrides -- the pinned symbol, caps, widths, window -- still apply)."""
    pinned = profile.get(SHADOW_OF_KEY)
    if pinned:
        base, problem = _live_resolution(base_config, None, arm=str(pinned))
        if problem and problem not in _WARNED:
            _WARNED.add(problem)
            logging.getLogger(__name__).warning("shadow_of arm: %s; using the top level", problem)
        return _profiles.merge_profile(base, profile)
    if profile.get(FOLLOWS_LIVE_KEY):
        base, problem = _live_resolution(base_config, None)
        if problem and problem not in _WARNED:  # merged once per arm per symbol per tick: say it once
            _WARNED.add(problem)
            logging.getLogger(__name__).warning("follows_live arm: %s; using the top level", problem)
        return _profiles.merge_profile(base, profile)
    return _profiles.merge_profile(base_config, profile)


_WARNED: set[str] = set()


# ---------------------------------------------------------------------------
# The live block (2026-10-14)
# ---------------------------------------------------------------------------
#
# Until this date live traded config.json's top level -- which is also the base every paper arm
# inherits -- so a live-only change (a buying-power cap, a narrower width, a later start) could not
# be made without moving every paper arm that left the key unset, `control` included. Flies never
# had the problem: its `live` block names the arm live trades and adds live's own limits over it.
# This is that seam for MEIC. `live.arm` (optional) names a registry arm; absent, live trades the
# top level exactly as before, so a config without the new keys behaves byte-identically. The keys
# below may then be set in the `live` block and apply to live alone. Each can only NARROW what the
# arm allows -- the later start, the earlier end, the smaller cap -- except the width list, which
# replaces the arm's (one list is not "narrower" than another).

LIVE_OVERRIDE_KEYS = (
    "max_open_bp_dollars",
    "wing_widths_by_symbol",
    "entry_window_start",
    "entry_window_end",
)
FOLLOWS_LIVE_KEY = "follows_live"
# A per-arm twin (2026-11-24): `shadow_of: "<arm>"` pins a paper arm to that one registry arm plus the
# live block's overrides, where `follows_live` follows whatever `live.arm` names today.
SHADOW_OF_KEY = "shadow_of"
_META_PROFILE_KEYS = {"enabled", FOLLOWS_LIVE_KEY, SHADOW_OF_KEY}


def live_arm_name(config: dict) -> str | None:
    return str((config.get("live") or {}).get("arm") or "").strip() or None


def _live_resolution(config: dict, registry: dict | None, arm: str | None = None) -> tuple[dict, str | None]:
    """(what live trades, the reason `live.arm` cannot be resolved or None). On a problem the params
    are the top level with the live overrides -- readiness refuses live on the same problem, so the
    fallback only ever reaches a paper shadow, which logs it.

    `arm` resolves as if `live.arm` named it (a `shadow_of` twin's pin); left out, `live.arm` decides."""
    live = config.get("live") or {}
    pinned = arm is not None
    arm = (str(arm).strip() or None) if pinned else live_arm_name(config)
    which = "shadow_of" if pinned else "live.arm"
    profile: dict = {}
    problem = None
    if arm:
        registry = load_profiles() if registry is None else registry
        found = registry.get(arm)
        if not isinstance(found, dict) or arm.startswith("_"):
            problem = f"{which} {arm!r} is not a configured arm"
        elif found.get(FOLLOWS_LIVE_KEY):
            problem = f"{which} {arm!r} follows live itself -- live would trade its own shadow"
        elif found.get(SHADOW_OF_KEY):
            problem = (
                f"{which} {arm!r} is itself a shadow of {found.get(SHADOW_OF_KEY)!r}, not an arm live can run"
            )
        else:
            profile = found
    params = _profiles.merge_profile(config, profile)
    # Live trades its one pinned symbol (2026-10-15). Said here, so a follows_live paper arm trades
    # only that symbol too -- live-shadow on XSP while control stays on SPX -- instead of every symbol
    # the paper loop scans under sizing meant for another instrument.
    symbol = str(live.get("symbol") or "").strip().upper()
    if symbol:
        params["symbols"] = [symbol]
    if live.get("max_open_bp_dollars") is not None:
        cap = params.get("max_open_bp_dollars")
        params["max_open_bp_dollars"] = (
            min(cap, live["max_open_bp_dollars"]) if cap else live["max_open_bp_dollars"]
        )
    if live.get("wing_widths_by_symbol"):
        params["wing_widths_by_symbol"] = live["wing_widths_by_symbol"]
        params.pop("wing_width_points", None)  # the scalar seam outranks the dict; live's list must win
    if live.get("entry_window_start"):
        arm_start = params.get("paper_entry_window_start") or params.get("entry_window_start", "10:00")
        start = max(str(live["entry_window_start"]), str(arm_start))  # zero-padded HH:MM sorts as time
        params["entry_window_start"] = params["paper_entry_window_start"] = start
    if live.get("entry_window_end"):
        params["entry_window_end"] = min(
            str(live["entry_window_end"]), str(params.get("entry_window_end", "14:30"))
        )
    # `equalize_credit` is refused on the live path until it has been tried with real orders
    # (2026-10-20). The engine shares `evaluate_entry`, so a live arm that opts in would order the
    # pair shape through the order path this flag has never exercised -- per-side legs whose widths
    # differ, where every prior live fill was one scalar width. Paper-only for now; a live arm that
    # sets it (or a live block that turns it on) is refused here, the same way a follows_live arm is.
    if problem is None and params.get("equalize_credit"):
        problem = (
            "equalize_credit is paper-only until the pair shape has been tried with live orders; "
            "the live arm must not set it"
        )
    return params, problem


def live_params(config: dict, registry: dict | None = None) -> dict:
    """The params live_loop.run_once trades: `live.arm` merged onto the top level (the top level
    alone when unset), then the live block's own overrides."""
    return _live_resolution(config, registry)[0]


def live_arm_problem(config: dict, registry: dict | None = None) -> str | None:
    """Why `live` cannot be traded, or None. Reads the registry when an arm is named; with no arm the
    top level is still checked, so a live-only opt-in that needs no arm (a `live` block that turns
    `equalize_credit` on, say) is refused rather than slipping through on the no-arm path."""
    return _live_resolution(config, registry)[1]


def _override_keys(profile: dict) -> list[str]:
    """The keys of a profile that change a setting: everything but the markers and `_` notes."""
    return [k for k in profile if not k.startswith("_") and k not in _META_PROFILE_KEYS]


def twin_for(arm: str, registry: dict) -> str | None:
    """The enabled plain twin of `arm` -- a `shadow_of: arm` profile with no override -- or None. Plain
    means it IS the arm as live would run it; a twin with one override is an experiment beside it."""
    names = sorted(
        n
        for n, p in registry.items()
        if not n.startswith("_")
        and isinstance(p, dict)
        and p.get(SHADOW_OF_KEY) == arm
        and p.get("enabled", True)
        and not _override_keys(p)
    )
    return names[0] if names else None


def shadow_problems(registry: dict) -> list[str]:
    """What is wrong with the registry's per-arm twins, one sentence each. A twin that names no real
    arm, names a follower or another twin, also follows live, or shares its arm with a second plain
    twin is measuring nothing it says it measures."""
    out = []
    plain: dict[str, list[str]] = {}
    for name, p in registry.items():
        if name.startswith("_") or not isinstance(p, dict) or not p.get(SHADOW_OF_KEY):
            continue
        target = str(p[SHADOW_OF_KEY])
        found = registry.get(target)
        if target == name:
            out.append(f"{name}.shadow_of names itself")
        elif not isinstance(found, dict) or target.startswith("_"):
            out.append(f"{name}.shadow_of {target!r} is not a configured arm")
        elif found.get(FOLLOWS_LIVE_KEY) or found.get(SHADOW_OF_KEY):
            out.append(f"{name}.shadow_of {target!r} is a follower or a twin, not an arm live can run")
        if p.get(FOLLOWS_LIVE_KEY):
            out.append(f"{name} has both follows_live and shadow_of: it cannot follow live and be pinned")
        if p.get("enabled", True) and not _override_keys(p):
            plain.setdefault(target, []).append(name)
    for target, names in sorted(plain.items()):
        if len(names) > 1:
            out.append(
                f"{target!r} has {len(names)} plain twins ({', '.join(sorted(names))}): one measurement, counted twice"
            )
    return out


def live_config_warnings(config: dict, registry: dict, example: dict) -> list[str]:
    """What a person should hear about the live seam, every tick, until they fix it. Two cases a
    config file cannot make loud by itself:

    - a live-only key sitting at the TOP level with a value other than the shipped default. It may be
      deliberate, but it moves every paper arm that leaves the key unset (`control` included), which
      is exactly how a live sizing change used to leak into the measurement.
    - a `live` block that changes what live trades while no enabled arm follows live, so nothing on
      paper measures the configuration live would run."""
    out = []
    for key in LIVE_OVERRIDE_KEYS:
        if key in config and config[key] != example.get(key):
            out.append(
                f"top-level {key} = {config[key]!r} (shipped default {example.get(key)!r}) reaches every "
                f"paper arm that does not set it; if it is meant for live alone, move it into the `live` "
                f"block (python -m cherrypick.meic.live_migrate)"
            )
    live = config.get("live") or {}
    shapes_live = live_arm_name(config) or any(live.get(k) is not None for k in LIVE_OVERRIDE_KEYS)
    followers = [
        n
        for n, p in registry.items()
        if not n.startswith("_")
        and isinstance(p, dict)
        and p.get(FOLLOWS_LIVE_KEY)
        and p.get("enabled", True)
    ]
    live_arm = live_arm_name(config)
    twinned = live_arm is not None and twin_for(live_arm, registry) is not None
    if shapes_live and not followers and not twinned:
        out.append("the `live` block shapes what live trades but no enabled arm has follows_live: true")
    # Once any arm has a twin, an arm live runs without one has no paper measurement: its live results
    # would be read against nothing. Said only then, so a registry that has not adopted twins stays quiet.
    has_twins = any(
        isinstance(p, dict) and p.get(SHADOW_OF_KEY) for n, p in registry.items() if not n.startswith("_")
    )
    if live_arm and has_twins and not twinned:
        out.append(
            f"live.arm {live_arm!r} has no enabled twin (a profile with shadow_of: {live_arm!r}): its live results have no paper measurement"
        )
    out.extend(shadow_problems(registry))
    problem = live_arm_problem(config, registry)
    if problem:
        out.append(problem)
    return out


def _profile_widths_for_symbol(params: dict, symbol: str) -> list | None:
    """This profile's wing shortlist for `symbol` (its own `wing_widths_by_symbol[symbol]`,
    falling back to `DEFAULT`), or None when it declares none — in which case the historical
    behavior applies (consider every scanned candidate width).

    `wing_width_points` — a single scalar — wins over the per-symbol dict when present: it pins ONE
    width."""
    wp = params.get("wing_width_points")
    if wp is not None:
        return [int(wp)]
    wbs = params.get("wing_widths_by_symbol") or {}
    lst = wbs.get(symbol) or wbs.get(symbol.upper()) or wbs.get("DEFAULT")
    return list(lst) if lst else None


def _wing_selection_for_symbol(params: dict, symbol: str) -> str:
    """How to order this symbol's candidate widths: `widest` (default), `narrowest`, or `fixed`.

    Resolved most-specific-first: `wing_selection_by_symbol[symbol]`, then the profile-wide
    `wing_selection`, then `wing_selection_by_symbol["DEFAULT"]`, then `widest`. The generic
    DEFAULT deliberately ranks BELOW a profile's explicit `wing_selection` — a profile asking for
    an ordering is a deliberate statement and must not be silently overridden by a base-config
    fallback. Per-symbol because the right bias is a
    property of the instrument, not of the risk tier: widest-first is the fee-drag bias that suits
    the big-notional index products, while a small-account instrument wants the *smallest*
    economically viable position. Making it per-profile only would flip every symbol that profile
    trades at once. Mirrors `wing_widths_by_symbol` / `orb_wing_width_by_symbol`.

    Narrowest-first is safe against fee drag because the fee-adjusted credit floor still applies:
    a narrow wing must clear `gross_credit - fee >= floor * width`, a materially higher
    credit-to-width bar, so this picks the smallest width that is still economically viable rather
    than blindly taking the smallest one."""
    wsbs = params.get("wing_selection_by_symbol") or {}
    return (
        wsbs.get(symbol)
        or wsbs.get(symbol.upper())
        or params.get("wing_selection")
        or wsbs.get("DEFAULT")
        or "widest"
    )


def union_widths_for_symbol(
    symbol: str, base_config: dict | None = None, profiles: dict | None = None
) -> list[int]:
    """The union of every evaluated profile's wing widths for `symbol` (plus the base config's),
    so paper_loop can build one candidate *menu* per symbol from which each profile then picks its
    own allowed subset. Without this, candidates were built from the base widths alone and a
    profile could never enter a width the base list didn't already scan (e.g. a 10-wide XSP)."""
    base_config = base_config or load_base_config()
    profiles = profiles or load_profiles()
    widths: set = set()
    base_wbs = base_config.get("wing_widths_by_symbol", {})
    for w in base_wbs.get(symbol) or base_wbs.get("DEFAULT") or []:
        widths.add(w)
    for _name, pdef in profiles.items():
        if _name.startswith("_"):
            continue  # documentation note, not a profile
        params = _merged_params(base_config, pdef)
        prof_syms = [s.upper() for s in params.get("symbols", [])]
        if prof_syms and symbol.upper() not in prof_syms:
            continue
        for w in _profile_widths_for_symbol(params, symbol) or []:
            widths.add(w)
    return sorted(widths)


def union_short_deltas_for_symbol(
    symbol: str, base_config: dict | None = None, profiles: dict | None = None
) -> list[float]:
    """Distinct `short_delta_target` values any profile requests for `symbol` beyond the loop's
    VIX-banded default, so paper_loop can build candidates at each band. Profiles that declare
    none contribute nothing -- they use the banded-default candidate. Mirrors
    `union_widths_for_symbol`: one shared candidate menu per symbol, each profile picks its band."""
    base_config = base_config or load_base_config()
    profiles = profiles or load_profiles()
    deltas: set = set()
    for _name, pdef in profiles.items():
        if _name.startswith("_"):
            continue  # documentation note, not a profile
        params = _merged_params(base_config, pdef)
        prof_syms = [s.upper() for s in params.get("symbols", [])]
        if prof_syms and symbol.upper() not in prof_syms:
            continue
        d = params.get("short_delta_target")
        if d is not None:
            deltas.add(float(d))
    return sorted(deltas)


# ---------------------------------------------------------------------------
# Deterministic gate evaluator
# ---------------------------------------------------------------------------


# The single expiry token the sign rule keys on. Both sides of the comparison are stamped with it
# rather than each carrying its own: an IC and its candidates are always the same 0DTE expiration
# (`no_0dte_expiration` is the first hard stop), and if the two ever disagreed the legs would land in
# different buckets and the rule would silently permit everything. A gate that fails open and
# silently is worse than no gate, because it still reads as enforced.
_EXPIRY = "0dte"


def side_wing(trade: dict, side: str) -> float | None:
    """One side's wing width: its own `put_wing`/`call_wing` when the row carries one, else the
    scalar `wing_width`.

    An `equalize_credit` pair sizes its two wings independently, so the narrower side's long is NOT
    at the scalar. Tested with `is None`, not truthiness: a recorded 0 is a width (a degenerate
    wing), not a missing value, and `or width` would silently substitute the other side's scalar for
    it. Every pre-migration row is NULL here and takes the scalar, which is what it was written with.
    """
    own = trade.get("put_wing" if side == "put" else "call_wing")
    return own if own is not None else trade.get("wing_width")


def ic_legs(trade: dict) -> list[tuple[str, str, float, int]]:
    """One open IC as individual contracts, in `cherrypick.core.entry`'s ``(expiry, right, strike,
    sign)`` shape: short put, long put, short call, long call.

    **The long strikes are derived, not stored.** `put_strike`/`call_strike` are the SHORT strikes;
    the longs exist in the ledger only inside `long_put_symbol`/`long_call_symbol`, as DXLink
    streamer symbols (`.XSP260917P650` -- the chain's `streamer_symbol`, never OCC).
    They are recoverable exactly -- an IC's wings sit one wing width outside its shorts by
    construction (`put_wing`/`call_wing` when they differ on an `equalize_credit` row, else the
    scalar `wing_width`) -- and deriving them in ONE place is the point of this function: the same
    arithmetic spread across the entry gate, the payoff read, and the console would be three
    chances to disagree about which contracts a trade holds.

    A row missing `wing_width` yields its shorts alone rather than raising. That is deliberately
    permissive in one direction only: the shorts are the legs most likely to collide anyway, and a
    malformed historical row must not take the session down.
    """
    legs: list[tuple[str, str, float, int]] = []
    # Per-side widths on an `equalize_credit` row (each wing sized independently); every other
    # row — including everything written before the columns existed — has them equal to the
    # scalar, so the fallback keeps one arithmetic for the whole book.
    put_wing = side_wing(trade, "put")
    call_wing = side_wing(trade, "call")
    put_strike, call_strike = trade.get("put_strike"), trade.get("call_strike")
    if put_strike is not None:
        legs.append((_EXPIRY, "P", float(put_strike), -1))
        if put_wing is not None:
            legs.append((_EXPIRY, "P", float(put_strike) - float(put_wing), 1))
    if call_strike is not None:
        legs.append((_EXPIRY, "C", float(call_strike), -1))
        if call_wing is not None:
            legs.append((_EXPIRY, "C", float(call_strike) + float(call_wing), 1))
    return legs


def candidate_legs(candidate: dict) -> list[tuple[str, str, float, int]]:
    """A scanned candidate as contracts, matching `ic_legs`' shape -- the proposed side of the rule."""
    return [
        (_EXPIRY, "P", float(candidate["short_put"]["strike"]), -1),
        (_EXPIRY, "P", float(candidate["long_put"]["strike"]), 1),
        (_EXPIRY, "C", float(candidate["short_call"]["strike"]), -1),
        (_EXPIRY, "C", float(candidate["long_call"]["strike"]), 1),
    ]


def _time_to_minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _select_candidates(candidates: list, params: dict, symbol: str) -> list:
    """Restrict the scanned candidate menu to this profile's own wing shortlist for `symbol`
    (if it declares one) and order it per the selection resolved for THAT symbol (see
    `_wing_selection_for_symbol`: per-symbol first, then the profile-wide `wing_selection`).
    Default — no per-profile widths and no selection set — is the historical behavior: every
    candidate, widest-first (the fee-drag bias). `narrowest` reverses it, so a small-account
    instrument takes the smallest economically viable width; `fixed` preserves the profile's own
    width-list order (first listed = preferred)."""
    # Short-delta-band filter (multi-delta menus). A profile with short_delta_target sees only
    # candidates built at that band; a profile without it sees the loop's default (VIX-banded)
    # candidates. Menus with no short_delta tag at all (unit tests, legacy snapshots) pass through
    # untouched, so existing behavior is exactly preserved.
    target = params.get("short_delta_target")
    if target is not None:
        candidates = [
            c
            for c in candidates
            if c.get("short_delta") is not None and abs(c["short_delta"] - target) < 1e-6
        ]
    elif any(c.get("short_delta") is not None for c in candidates):
        candidates = [c for c in candidates if c.get("is_default_delta")]

    # Equalization menu visibility (2026-10-20, `equalize_credit`): pair candidates -- two wing
    # widths on one candidate -- exist only for profiles that opted in. Every other profile sees
    # exactly the menu it saw before pairs existed, which is the comparability guarantee keeping
    # its book's candidate selection byte-identical to its own history.
    if not params.get("equalize_credit"):
        candidates = [c for c in candidates if not c.get("is_pair")]

    allowed = _profile_widths_for_symbol(params, symbol)
    if allowed is not None:

        def _within_shortlist(c):
            # A pair must have BOTH wings inside the profile's shortlist: pairs are built over the
            # union of every profile's widths, so checking only `wing_width` (the wider wing) would
            # admit a pair whose other wing came from some other profile's list.
            if c.get("is_pair"):
                return c["put_wing"] in allowed and c["call_wing"] in allowed
            return c["wing_width"] in allowed

        candidates = [c for c in candidates if _within_shortlist(c)]
    sel = _wing_selection_for_symbol(params, symbol)
    if sel == "narrowest":
        return sorted(candidates, key=lambda c: c["wing_width"])
    if sel == "fixed" and allowed is not None:
        order = {w: i for i, w in enumerate(allowed)}
        return sorted(candidates, key=lambda c: order.get(c["wing_width"], 1 << 30))
    return sorted(candidates, key=lambda c: -c["wing_width"])


def _low_iv_relief_max(params: dict) -> float:
    """The IV-rank ceiling below which the relaxed credit floor applies, expressed RELATIVE to this
    profile's own `min_iv_rank` (`+ low_iv_credit_floor_iv_rank_offset`).

    It used to be an absolute 0.35 shared by every tier — which was conservative's own 0.30 + 0.05,
    never rescaled for the looser rungs. The effect was backwards: conservative got relief over a
    0.05-wide band while very-aggressive (floor 0.15) got it across 0.15–0.35, i.e. most of its
    range. Falls back to the absolute key so any profile still setting it keeps prior behavior."""
    offset = params.get("low_iv_credit_floor_iv_rank_offset")
    if offset is not None:
        return params.get("min_iv_rank", 0.30) + offset
    return params.get("low_iv_credit_floor_iv_rank_max", 0.35)


def _low_iv_relief_floor(params: dict) -> float:
    """The relaxed credit floor itself, as a MULTIPLE of this profile's own credit floor
    (`min_credit_pct_of_width * low_iv_credit_relief_multiple`).

    It used to be a flat 0.10 on every tier, which silently flattened the ladder: whenever IV rank
    sat under the relief ceiling, all four tiers used the same 0.10 floor, so the 0.15/0.12/0.10/0.10
    progression stopped existing. (Measured on the paper book: 100% of SPX and XSP entries were in
    that zone, so conservative was trading them on identical credit terms to very-aggressive.) For
    aggressive/very-aggressive the "relief" even equalled their normal floor, so it did nothing at
    all. Expressing it as a multiple keeps it strictly below each tier's own floor and scales
    automatically. Falls back to the absolute key for profiles that still set it."""
    mult = params.get("low_iv_credit_relief_multiple")
    if mult is not None:
        return params["min_credit_pct_of_width"] * mult
    return params.get("low_iv_min_credit_pct_of_width", 0.10)


def _late_entry_bias_max(params: dict) -> float:
    """IV-rank ceiling under which the late-entry bias applies, relative to this profile's own
    `min_iv_rank` (`+ late_entry_bias_iv_rank_offset`). Same rescaling argument as
    `_low_iv_relief_max`: a flat 0.45 put very-aggressive under the bias across nearly its whole
    range while barely touching conservative."""
    offset = params.get("late_entry_bias_iv_rank_offset")
    if offset is not None:
        return params.get("min_iv_rank", 0.30) + offset
    return params.get("late_entry_bias_iv_rank_max", 0.45)


def _gex_at_entry(gex: dict | None) -> dict:
    """The four GEX-regime fields persisted on an accepted entry, or all-None when GEX was unavailable.

    All-None is a meaningful reading, not a gap: it means the entry was taken with no GEX data, which
    is precisely the case `regime_gex_require_positive` would have refused. Distinguishing "GEX was
    positive" from "GEX was unknown" is the whole point of recording this, so the two must not collapse
    into the same stored value. `gex_positive` is stored as 0/1 rather than a bool because SQLite has
    no boolean type and the orchestrator's readers expect the column to compare numerically.
    """
    gex = gex or {}
    if not gex.get("ok"):
        return {
            "gex_net_at_entry": None,
            "gex_positive_at_entry": None,
            "gamma_flip_at_entry": None,
            "gex_spot_at_entry": None,
            "gex_net_vol_at_entry": None,
        }
    positive = gex.get("gex_positive")
    return {
        "gex_net_at_entry": gex.get("net_gex"),
        "gex_positive_at_entry": None if positive is None else int(bool(positive)),
        "gamma_flip_at_entry": gex.get("gamma_flip"),
        "gex_spot_at_entry": gex.get("spot"),
        # The flow series (volume-weighted) beside the positioning series above; flip DISTANCE is
        # derivable from gamma_flip_at_entry + gex_spot_at_entry, so it is not stored separately.
        "gex_net_vol_at_entry": gex.get("net_gex_vol"),
    }


def session_drift(snapshot: dict) -> float | None:
    """How far the session has travelled from its own open, in points, or None without coverage.

    `day_open` comes off the streamer's exchange-official `stream_summary` day row (see
    `paper_loop._fetch_session`), the same source flies reads. None whenever that row is absent, and
    never replaced with prev_day_close -- drift within a session and the gap across one are
    different questions.
    """
    spot = snapshot.get("underlying_price")
    day_open = snapshot.get("day_open")
    if spot is None or day_open is None:
        return None
    return spot - day_open


def drift_skewed_otm_floors(
    snapshot: dict, params: dict, otm_floor_call: float, otm_floor_put: float
) -> tuple[float, float, float | None]:
    """Widen the OTM floor on the side a committed session drift is heading toward.

    Returns ``(call_floor, put_floor, drift)`` -- unchanged floors and the drift when the arm has not
    opted in, when coverage is missing, or when the day has not committed.

    THE MECHANISM. An iron condor's tested side is whichever way the market moves, so on a committed
    trend the threatened short is the one the drift is walking into. Unlike flies this is not a
    reason to refuse the entry: the untested side is simultaneously earning, and standing aside
    throws that away. So the response is to demand MORE distance on the threatened side and leave
    the other alone -- the condor is still entered, just skewed away from the move.

    WHY THIS IS WORTH TRYING, and the honest size of the evidence. Stop cost as a share of the
    expiring side's income ran 48% (2026-08-07) and 38% (08-10) on flat days, then **96%** on 08-11,
    the one committed-drift session -- 384 put-side stops against 46 call-side on a -30.5 point
    slide. The stops consumed essentially all the income the expiring side generated, leaving
    nothing for a fixed fee stack to come out of, and that is what turned a +$12.9k and +$37.6k era
    into a -$4.3k day. But that is **ONE committed session**: the other two drifted +6.2 and +0.6
    points, nowhere near any band, so they make no prediction and are not confirmations. This arm is
    deliberately running AHEAD of its evidence, on a paper book, to collect the sessions that would
    settle it.

    Note the direction test is near-tautological for an IC -- the tested side must be the one the
    market moves toward -- so what this arm actually measures is whether ACTING on that helps, which
    is not tautological at all: a wider threatened side collects less credit, and less credit against
    a fixed fee is the drag this module already knows dominates.
    """
    multiple = params.get("drift_skew_otm_multiple")
    drift = session_drift(snapshot)
    if not multiple or drift is None:
        return otm_floor_call, otm_floor_put, drift
    band = params.get("drift_band_points", 20.0)
    if abs(drift) <= band:
        return otm_floor_call, otm_floor_put, drift
    if drift < 0:
        # Falling: the short PUT is the one being walked into.
        return otm_floor_call, otm_floor_put * multiple, drift
    return otm_floor_call * multiple, otm_floor_put, drift


def ic_buying_power(ic: dict) -> float:
    """What one iron condor ties up: (width - net credit) x100 x quantity -- only one side can
    finish in the money, so the widest single-side loss net of the whole credit is the requirement.
    Counted at full size while the condor holds a leg (`holds_a_leg`), one side stopped or not: the
    cap sizes worst case, and a half-closed condor's remaining side still carries its own."""
    width, credit = ic.get("wing_width"), ic.get("net_credit")
    if width is None or credit is None:
        return 0.0
    return max(0.0, (float(width) - float(credit)) * 100 * float(ic.get("quantity") or 1))


def holds_a_leg(ic: dict) -> bool:
    """Whether a condor from the open list still holds either side: what an entry check counts.

    With both sides stopped it holds nothing, as at the broker, so its buying power, its slot and its
    strikes are free, although it stays on the open list until the close stamps it. A side is held
    until its stop cost is recorded, and in live while its close is still working: the cost is written
    on the broker's fill, just before the side is marked filled."""
    return any(
        ic.get(f"{side}_stop_cost") is None or ic.get(f"{side}_stop_fill_status") == "pending"
        for side in ("put", "call")
    )


def evaluate_entry(
    snapshot: dict,
    params: dict,
    open_ics: list,
    account_open_count: int | None = None,
    todays_entry_count: int = 0,
    last_entry_min: int | None = None,
) -> tuple:
    """Encode the Step-6 hard-stops from docs/agent-loop.md against one profile's thresholds.

    snapshot: one pre-fetched market snapshot for a symbol/session (see paper-loop.md for
        exact shape) including a `candidates` list — one entry per scanned wing width.
    params: this profile's merged config (base config.json + config.risk.json overrides).
    open_ics: this profile's currently-open paper ICs **on this symbol** — used for the
        strike-overlap hard stop (strikes are only ever compared within the same symbol).
    account_open_count: the open-IC count the max_concurrent_ics cap is checked against. In the
        paper engine each (profile × symbol) portfolio has its own concurrency budget, so
        process_symbol passes this profile's open ICs **on this symbol** — a busy symbol can't
        starve a quiet one of slots. Defaults to len(open_ics) when omitted (which is already
        this-symbol-scoped for single-symbol callers / tests).
    todays_entry_count / last_entry_min: this profile's entries *so far today on this symbol* and
        the minute-of-day of its most recent one. `todays_entry_count` drives the
        daily_ic_trade_target cap (applied to every profile); `last_entry_min` feeds the spacing
        gate only when the profile opts into `stagger_entries`. process_symbol supplies them
        per-symbol from the paper DB; they default to a fresh day for pure callers / tests.

    Returns (enter: bool, reason: str, chosen_candidate: dict | None).
    """
    symbol = snapshot["symbol"]
    if account_open_count is None:
        account_open_count = len(open_ics)

    # 0DTE hard stop
    if snapshot.get("dte", 0) != 0:
        return False, "no_0dte_expiration", None

    # Half days (2026-11-27): no new entries on an NYSE early close. The market closes at 13:00 and
    # none of MEIC's own times (the entry window, the closes, settlement) move for it, so a session
    # cut three hours short is not traded at all. Paper and live alike: live calls this function.
    if _is_event_day(snapshot.get("date"), _cal.is_early_close):
        return False, "half_day_no_entries", None

    # IV rank floor
    iv_rank = snapshot.get("iv_rank")
    if iv_rank is None or iv_rank < params["min_iv_rank"]:
        return False, "iv_rank_below_floor", None

    # Regime gate (VIX / VIX1D ratio / ATR / GEX)
    vix = snapshot.get("vix")
    if vix is not None and vix > params["regime_vix_pause_threshold"]:
        return False, "regime_vix_elevated", None
    vix1d_ratio = snapshot.get("vix1d_ratio")
    if vix1d_ratio is not None and vix1d_ratio > params.get("regime_vix1d_ratio_pause_threshold", 1.30):
        return False, "regime_vix1d_ratio_elevated", None
    atr = snapshot.get("atr_5day")
    atr_underlying = snapshot.get("underlying_price")
    # ATR gate is percentage-based (5-day ATR as a fraction of spot) so one threshold means
    # the same "elevated realized vol" across symbols spanning ~297 (IWM) to ~7500 (SPX) — a
    # fixed points threshold silently over-blocked SPX and never fired for QQQ/IWM.
    #
    # `regime_atr_pause_threshold_pct` explicit `is not None` (mirroring the flip-distance gate
    # below) rather than a bare truthiness/params[...] lookup — an arm that sets this key to
    # `null` to turn the gate off entirely (e.g. an 'open' sampling stream) must not crash on
    # `atr/underlying > None`, which TypeErrors in Python 3.
    atr_threshold = params.get("regime_atr_pause_threshold_pct")
    if (
        atr is not None
        and atr_underlying
        and atr_threshold is not None
        and (atr / atr_underlying) > atr_threshold
    ):
        return False, "regime_atr_elevated", None
    gex = snapshot.get("gex") or {}
    # The baseline GEX block: refuse when net GEX is confirmed negative. Configurable since
    # 2026-08-01 (default true — unchanged behaviour) purely so it can be turned OFF in a shadow
    # profile and the gate measured against its own control. It refuses roughly 40% of samples
    # (SPX net-GEX sign runs ~61% positive, and swings hard by day: 2.3% positive on 2026-07-29,
    # 98.3% on 2026-07-31), and nothing yet establishes that the trades it cuts were worse than the
    # ones it keeps. That question is only answerable by running both, which requires this switch.
    #
    # `regime_gex_block_mode` (2026-10-15): "oi" (the default, unchanged) blocks on open-interest GEX
    # alone; "both" blocks only when the VOLUME-weighted reading (`net_gex_vol`, today's flow) is
    # negative too. Open interest is yesterday's book and misses every 0DTE position opened today.
    # Over control's advisor era (held to expiry, 12:00-14:30) OI-negative/volume-positive sessions
    # won 14 of 17, while the worst session sat where both were negative. A missing volume reading
    # falls back to the OI rule rather than waving the entry through.
    if params.get("regime_gex_block_negative", True) and gex.get("ok") and gex.get("gex_positive") is False:
        vol = gex.get("net_gex_vol")
        if not (params.get("regime_gex_block_mode", "oi") == "both" and vol is not None and vol > 0):
            return False, "regime_gex_negative", None
    # Strict variant (opt-in per profile): require GEX to be explicitly positive, so entries
    # also pause when GEX is unknown/unavailable -- not just when it is confirmed negative. Used
    # opt-in per profile to isolate the effect of the GEX gate.
    if params.get("regime_gex_require_positive", False) and not (
        gex.get("ok") and gex.get("gex_positive") is True
    ):
        return False, "regime_gex_not_positive", None
    # Magnitude variant (opt-in): require positive GEX AND spot at least this fraction from the
    # gamma-flip strike -- deep enough inside positive-gamma territory that pinning dominates, not
    # hovering near the flip where the regime is fragile.
    min_flip_dist = params.get("regime_gex_min_flip_distance_pct")
    if min_flip_dist is not None:
        flip, spot = gex.get("gamma_flip"), gex.get("spot")
        deep_positive = (
            gex.get("ok")
            and gex.get("gex_positive") is True
            and flip
            and spot
            and abs(spot - flip) / spot >= min_flip_dist
        )
        if not deep_positive:
            return False, "regime_gex_flip_too_close", None

    now_min = _time_to_minutes(snapshot["now_et"])

    # Daily target is GUIDANCE, not a hard cap (matching docs/agent-loop.md): once a portfolio has reached
    # its daily_ic_trade_target on this symbol it may still trade, but only a higher-conviction
    # setup qualifies — the credit floor is scaled by `over_target_credit_multiple` in the candidate
    # loop below. Favorable conditions (richer premium) therefore allow more entries, while marginal
    # ones don't. Counted per (profile × symbol), so a busy symbol never spends a quiet one's budget.
    # The hard stops (max_concurrent_ics, regime gates, delta/OTM floors) still bind normally.
    target = params.get("daily_ic_trade_target", 0)
    over_target = bool(target) and todays_entry_count >= target

    # Entry window — applies to EVERY profile, not just staggered ones.
    #
    # This check used to live inside the `stagger_entries` block below, and the ladder profiles omit
    # that key, so in practice the paper engine enforced no entry window at all: it could open a fresh
    # 0DTE IC from the opening bell to the force-close while `config.json` said 10:00–14:30 and the
    # live loop honoured it. Measured on 2026-07-27, the earliest paper entry in the book was 09:30 ET
    # and 112 of 199 in-session entries landed before 10:00 — so paper and live had silently diverged
    # on entry timing for the whole dataset, and every conclusion drawn from this book inherits that.
    # A gate that config claims to apply must actually apply; making it opt-in per profile was the bug.
    #
    # `paper_entry_window_start` overrides the start for the paper engine ONLY (see config.json for why
    # it currently sits at 09:30). The end is shared: no entry has ever been taken at/after 14:30 ET, so
    # enforcing it changes nothing historically and just stops the window drifting open again.
    ews = _time_to_minutes(
        params.get("paper_entry_window_start") or params.get("entry_window_start", "10:00")
    )
    ewe = _time_to_minutes(params.get("entry_window_end", "14:30"))
    if now_min < ews or now_min >= ewe:
        return False, "outside_entry_window", None

    # ENTRY CADENCE — applies to EVERY profile (2026-08-11), unlike the opt-in staggering below.
    #
    # Each profile is its own portfolio with unbounded capital, so nothing else paces it: with the
    # concurrency cap raised to effectively-uncapped and no buying-power limit, an arm would
    # otherwise take every candidate that cleared the gates on every tick and the session's sample
    # count would be set by tick frequency rather than by anything meaningful.
    #
    # Keyed on the last FILL, not the last attempt: an entry that evaluated green and did not fill
    # never used the slot. `last_entry_min` comes from `_profile_day_stats`, which reads the ledger
    # (non-cancelled rows), so it is fills by construction.
    #
    # Deliberately separate from `min_minutes_between_entries` below rather than reusing it. That key
    # rides inside `stagger_entries`, where opting in ALSO makes the daily target a hard cap -- so a
    # profile could not take universal cadence without also taking a throttle it was never meant to
    # have. Two names, two behaviours, no silent coupling.
    spacing_seconds = params.get("min_seconds_between_entries", 0) or 0
    if spacing_seconds > 0 and last_entry_min is not None and now_min is not None:
        if (now_min - last_entry_min) * 60 < spacing_seconds:
            return False, "entry_cadence_wait", None

    # Staggered-entry controls (opt-in per profile via `stagger_entries`) — spread the daily target
    # across the session instead of filling every slot in the first passing iterations, giving
    # time-of-day coverage of when a condor is opened. Here the daily target IS a hard cap: staggering
    # exists to spread a fixed number of entries, so opting in means opting into the throttle. Ladder
    # profiles omit `stagger_entries` and keep the soft-guidance behavior above.
    if params.get("stagger_entries"):
        if over_target:
            return False, "daily_target_reached", None
        spacing = params.get("min_minutes_between_entries", 0)
        if spacing and last_entry_min is not None and (now_min - last_entry_min) < spacing:
            return False, "entry_spacing_wait", None

    # Late-entry bias
    if params.get("late_entry_bias_enabled") and iv_rank <= _late_entry_bias_max(params):
        if now_min < _time_to_minutes(params["late_entry_bias_start_time"]):
            return False, "late_entry_bias_wait", None

    # Concurrent IC cap — account-wide for this profile (across every symbol), matching the
    # live loop's account-wide max_concurrent_ics; each profile is its own virtual account.
    if account_open_count >= params["max_concurrent_ics"]:
        return False, "max_concurrent_ics_reached", None

    # Quarterly / triple-witching hard stops. intraday_range_pct is the session's
    # (high - low) / price so far, exchange-official via the streamer's Summary rows;
    # None (feed not yet warm / streamer down) leaves the range clauses inactive, the
    # same fail-open convention as the ATR gate above.
    today = snapshot.get("date")
    intraday_range_pct = snapshot.get("intraday_range_pct")
    is_quarterly = _is_event_day(today, _cal.is_quarterly_expiry)
    is_witching = _is_event_day(today, _cal.is_triple_witching)
    if is_quarterly or is_witching:
        if snapshot.get("session_quality") == "open_volatile":
            return False, "quarterly_open_volatile_skip", None
        if is_witching and now_min > _time_to_minutes("12:30"):
            return False, "triple_witching_no_new_entries", None
        if (
            is_quarterly
            and intraday_range_pct is not None
            and intraday_range_pct > params.get("quarterly_expiry_max_intraday_range_pct", 0.005)
        ):
            return False, "quarterly_intraday_range_exceeded", None

    # FOMC blackout. Post-blackout entries need normalized volatility: IV rank still
    # holding, and the session range not already blown out. The range clause is
    # percentage-based (the old literal was 3.5 POINTS — symbol-agnostic in exactly the
    # way the ATR gate was already fixed for, and inert besides: nothing populated it).
    if _is_event_day(today, _cal.is_fomc_day):
        blackout_start = _time_to_minutes(params.get("fomc_blackout_start", "13:30"))
        blackout_end = _time_to_minutes(params.get("fomc_blackout_end", "14:30"))
        if now_min >= blackout_start and now_min < blackout_end:
            return False, "fomc_blackout", None
        if now_min >= blackout_end:
            range_blown = intraday_range_pct is not None and intraday_range_pct > params.get(
                "fomc_post_blackout_max_intraday_range_pct", 0.005
            )
            if iv_rank < params.get("fomc_post_blackout_min_iv_rank", 0.40) or range_blown:
                return False, "fomc_post_blackout_insufficient_premium", None

    # Stabilization entry gate (2026-10-31, `stabilization_entry`): opt-in per profile, default
    # OFF -- every arm without this key evaluates exactly as before. On, entry additionally
    # requires the completed-bar stabilization oracle named by `stabilization_oracle`
    # ("multi" (default): the cross-session Wilder roll -- what a chart of the indicator shows;
    # "perday": today's bars only, the colder read) to read STABLE this tick, per
    # `cherrypick.meic.stabilization_gate`: the last two consecutive COMPLETED 5-min bars'
    # total range within the threshold AND Wilder ATR(5) at or below its 20-bar average -- the
    # Thinkorswim "Universal Adaptive Market Stabilization Indicator" rule, the strategy's
    # "wait until I see two or three flat five-minute candles" made deterministic
    # (research/breakeven-condor.md). The verdicts ride the snapshot under
    # `stabilization_verdicts`, computed BEFORE entries by the paper loop, the live loop
    # (run_once) and the replay, so a live arm, its paper twin and its history read the same rule.
    # The refusal is a WAIT, not a rejection: the next tick re-reads. A missing or unverified
    # verdict (trail not warm, stale bars, feed failure) FAILS CLOSED for a trigger arm: it must
    # not fire entries on a read it does not have. It sits after the window, cadence, cap and
    # event gates so a tick those refuse keeps their reason in entry_attempts, and before the
    # candidate scan. Open-position management never reads the verdicts; they gate ENTRIES only.
    if params.get("stabilization_entry"):
        oracle = str(params.get("stabilization_oracle", "multi")).lower()
        mode = str(params.get("stabilization_threshold_mode", "atr")).lower()
        bars = params.get("stabilization_bars", 2)
        # One shared verdict dict holds every mode and bar count (`all_verdicts`); the arm reads
        # the key its own oracle, mode and `stabilization_bars` (2 or 3) compose. An unknown
        # value composes a key nobody writes: the same fail-closed wait as a missing verdict --
        # never a rule the arm did not choose.
        key = _stabilization_gate.verdict_key(oracle, mode, bars)
        verdicts = snapshot.get("stabilization_verdicts")
        if not (isinstance(verdicts, dict) and verdicts.get(key) is True):
            return False, "stabilization_wait", None

    # The stabilization gate's random-skip control (`stabilization_placebo_rate`, default off):
    # refuses a fixed share of ticks chosen by a hash of the session and minute, never by the
    # market, so an arm can be read against the gate at the gate's own refusal rate. It answers
    # "fewer, later entries" against "better-timed entries". A measurement control, not a rule.
    placebo_rate = params.get("stabilization_placebo_rate")
    if placebo_rate and _stabilization_gate.placebo_skips(
        str(snapshot.get("date")),
        str(snapshot["now_et"]),
        float(placebo_rate),
        int(params.get("stabilization_placebo_seed", 0)),
    ):
        return False, "stabilization_placebo_wait", None

    # `put_strike`/`call_strike` are the SHORT strikes; the longs live in the *_symbol columns.
    open_strikes = set()
    open_short_pairs = set()
    for ic in open_ics:
        for k in ("put_strike", "call_strike"):
            if ic.get(k) is not None:
                open_strikes.add(float(ic[k]))
        if ic.get("put_strike") is not None and ic.get("call_strike") is not None:
            open_short_pairs.add((float(ic["put_strike"]), float(ic["call_strike"])))
    # How much of an open IC blocks a new one (2026-08-01):
    #   "all"    — legacy. Any of the candidate's four strikes touching an open SHORT blocks it,
    #              which forces successive shorts at least two strikes apart and is the main
    #              structural brake on samples per session.
    #   "shorts" — only an exact SHORT-PAIR repeat blocks. The short pair IS the profit zone, the
    #              way a butterfly's centre is (flies enforces exactly this, one structure per
    #              centre, for the same reason: a second structure on the same zone doubles the bet
    #              without adding a zone). Longs may overlap, so adjacent zones can share
    #              protection and far more independent samples fit in a session.
    #   "sign"   — the leg-sign rule (2026-08-11, and the mode the per-arm portfolio design uses).
    #              A candidate leg is refused only when it would sit OPPOSITE an open leg on the
    #              same contract: long-on-short or short-on-long at one (expiry, right, strike).
    #              Same-sign stacking is fine, so a condor nests inside an open one freely and two
    #              structures may share a wing. What it forbids is the pair that NETS OUT -- because
    #              two legs summing to zero mean the ledger's recorded risk is not the risk actually
    #              on, and every number derived from it (floor, MAE, settlement) then describes a
    #              position nobody holds. Note this is strictly weaker than "all" (which blocks any
    #              strike touch, including long-on-long) and strictly stronger than "none".
    #              Unlike the other three it reads the LONG strikes too, via `ic_legs`.
    #   "none"   — no overlap check at all (2026-08-07): every tick is evaluated independently of
    #              any other open position on this symbol+profile, which is what turns entry
    #              cadence into a genuine "what would entering right now have produced" sample
    #              rather than one paced by how far the market has drifted since the last fill.
    #              Paper-only by construction of how it is used — see live_loop.py, which never
    #              reads this key from a profile at all and stays on its own hardcoded strike
    #              overlap check regardless of what any profile's config says.
    overlap_scope = params.get("overlap_scope", "all")
    # Built once per evaluation rather than per candidate: the open book does not change while the
    # candidate list is walked, and rebuilding it inside the loop would re-derive every wing for
    # every width scanned.
    open_legs = [leg for ic in open_ics for leg in ic_legs(ic)] if overlap_scope == "sign" else []

    # Restrict to this profile's own wing shortlist for this symbol and order it per its
    # `wing_selection` (default: widest-first, the fee-drag bias). Taking the first candidate
    # that clears every gate then yields the profile's preferred width automatically.
    candidates = _select_candidates(snapshot.get("candidates", []), params, symbol)
    otm_floor_call = params["min_call_otm_pct"]
    otm_floor_put = params["min_put_otm_pct"]
    if is_quarterly:
        otm_floor_call = max(otm_floor_call, params.get("quarterly_expiry_min_call_otm_pct", otm_floor_call))

    # Drift skew (opt-in per profile via `drift_skew_otm_multiple`; off when unset). Applied AFTER
    # the quarterly floor so the two compose rather than one overwriting the other -- a committed
    # drift on a quarterly expiry should widen the already-widened side, not replace its floor.
    otm_floor_call, otm_floor_put, _drift = drift_skewed_otm_floors(
        snapshot, params, otm_floor_call, otm_floor_put
    )

    session = snapshot.get("session_quality")
    delta_ceiling = params["max_call_delta_entry"]
    if session == "open_volatile":
        delta_ceiling = params.get("max_call_delta_entry_open_volatile", delta_ceiling)
    elif session == "late":
        delta_ceiling = params.get("max_call_delta_entry_late", delta_ceiling)

    underlying = snapshot["underlying_price"]
    last_reason = "no_candidate_cleared_all_gates"
    # The floor refusal that came closest (highest credit as a share of width), so a floor-blocked
    # attempt row records the credit on offer rather than an empty one. Telemetry only.
    floor_declined, floor_declined_ratio = None, -1.0

    # Buying-power cap (2026-09-28, the bp-* arms; off when unset). The open ICs' requirement plus
    # the candidate's own must fit. Checked PER CANDIDATE like every hard stop in this loop, so a
    # 10-wide that does not fit falls through to a 5-wide that does -- what an account at its limit
    # would do. Sized on the same (width - credit) x100 the flies live pilot caps.
    bp_cap = params.get("max_open_bp_dollars")
    open_bp = sum(ic_buying_power(ic) for ic in open_ics) if bp_cap else 0.0

    # `equalize_credit` (2026-10-20): scan the WHOLE clearing menu and enter the most
    # credit-balanced candidate -- the two side credits matched by sizing each wing independently
    # -- instead of taking the first (widest-first) candidate that clears every gate. Every hard
    # stop above still runs per candidate; only the acceptance rule changes. Ties keep the wider
    # candidate: the scan runs widest-first and only a strictly smaller imbalance replaces the
    # incumbent.
    equalize = bool(params.get("equalize_credit"))
    best_balanced = None
    declined = None
    declined_share = None
    # `equalize_max_imbalance_pct` is read and validated ONCE, before the scan, not per
    # candidate: a malformed or negative value would otherwise log its WARNING once per
    # candidate on every tick and waste a float() per loop turn.
    cap_pct = None
    cap_pct_raw = params.get("equalize_max_imbalance_pct")
    if cap_pct_raw is not None:
        try:
            cap_pct = float(cap_pct_raw)
        except (TypeError, ValueError):
            cap_pct = None  # a string like "0.5%" would raise on every tick otherwise
            logging.getLogger(__name__).warning(
                "equalize_max_imbalance_pct is present but not a number; the cap is OFF"
            )
        if cap_pct is not None and not math.isfinite(cap_pct):
            # float() accepts "nan" and "inf". A NaN cap fails every comparison, so it would pass
            # every candidate while the operator believes a cap is on; an infinite one is a cap
            # that can never bind. Either is OFF, loudly, like a negative value.
            logging.getLogger(__name__).warning(
                "equalize_max_imbalance_pct is not finite (%r); the cap is OFF", cap_pct
            )
            cap_pct = None
        if cap_pct is not None and cap_pct < 0:
            # Negative shares have no meaning, and the naive comparison would read a
            # negative cap as declining everything (imbalance >= 0 > cap * net). Silent
            # refusal-everything is the worst failure shape this key has, so it is OFF
            # instead, loudly.
            logging.getLogger(__name__).warning(
                "equalize_max_imbalance_pct is negative (%r), which declines every tick; the cap is OFF",
                cap_pct,
            )
            cap_pct = None

    for cand in candidates:
        sp, lp, sc, lc = cand["short_put"], cand["long_put"], cand["short_call"], cand["long_call"]
        wing_width = cand["wing_width"]

        # Overlap hard stop (this profile's own open ICs on this symbol) -- see `overlap_scope`.
        if overlap_scope == "none":
            pass
        elif overlap_scope == "sign":
            if _entry.sign_conflict(open_legs, candidate_legs(cand)) is not None:
                last_reason = "sign_rule_conflict"
                continue
        elif overlap_scope == "shorts":
            if (float(sp["strike"]), float(sc["strike"])) in open_short_pairs:
                last_reason = "short_pair_occupied"
                continue
        else:
            cand_strikes = {sp["strike"], lp["strike"], sc["strike"], lc["strike"]}
            if cand_strikes & open_strikes:
                last_reason = "strike_overlap"
                continue

        # Call delta hard stop
        if sc.get("delta") is None or abs(sc["delta"]) > delta_ceiling:
            last_reason = "call_delta_exceeds_ceiling"
            continue

        # OTM distance hard stops
        call_otm_pct = (sc["strike"] - underlying) / underlying
        put_otm_pct = (underlying - sp["strike"]) / underlying
        if call_otm_pct < otm_floor_call:
            last_reason = "call_otm_below_floor"
            continue
        if put_otm_pct < otm_floor_put:
            last_reason = "put_otm_below_floor"
            continue

        # Credit floor (with low-IV relief) + fee-adjusted floor. Priced at mid minus the
        # slippage haircut (see _open_credit) so the gate screens on the credit we model
        # actually receiving -- consistent with the recorded fill and with the earnings model.
        slippage_frac = fill_frac(params, symbol)
        put_credit = _open_credit(sp, lp, slippage_frac)
        call_credit = _open_credit(sc, lc, slippage_frac)
        net_credit = put_credit + call_credit
        if net_credit <= 0:
            last_reason = "non_positive_credit"
            continue
        low_iv_relief = iv_rank <= _low_iv_relief_max(params)
        pct_floor = _low_iv_relief_floor(params) if low_iv_relief else params["min_credit_pct_of_width"]
        # Past the daily target the bar rises: only a richer-than-usual credit earns an extra entry
        # (the daily target is guidance, so favorable conditions allow more — see `over_target`).
        if over_target:
            pct_floor *= params.get("over_target_credit_multiple", 1.5)
        multiplier = 100
        fee = open_fees(symbol, quantity=1)
        below_floor = net_credit < pct_floor * wing_width
        if below_floor or net_credit * multiplier - fee < pct_floor * wing_width * multiplier:
            if below_floor:
                last_reason = "over_target_credit_below_floor" if over_target else "credit_below_floor"
            else:
                last_reason = (
                    "over_target_credit_below_floor" if over_target else "credit_below_fee_adjusted_floor"
                )
            ratio = net_credit / wing_width if wing_width else 0.0
            if ratio > floor_declined_ratio:
                floor_declined_ratio = ratio
                floor_declined = {
                    **cand,
                    "net_credit": round(net_credit, 4),
                    "put_credit": round(put_credit, 4),
                    "call_credit": round(call_credit, 4),
                }
            continue

        if (
            bp_cap
            and open_bp + ic_buying_power({"wing_width": wing_width, "net_credit": net_credit}) > bp_cap
        ):
            last_reason = "max_open_bp_reached"
            continue

        chosen = dict(cand)
        chosen["net_credit"] = round(net_credit, 4)
        chosen["put_credit"] = round(put_credit, 4)
        chosen["call_credit"] = round(call_credit, 4)
        # Worst-case natural bid retained for reference/back-compat (dashboards, diagnostics).
        chosen["ic_natural_bid"] = round((sp["bid"] + sc["bid"]) - (lp["ask"] + lc["ask"]), 4)
        chosen["open_fee"] = fee
        if not equalize:
            return True, "entered", chosen
        imbalance = abs(put_credit - call_credit)
        # `equalize_max_imbalance_pct` (2026-10-20): optional ceiling on the residual side
        # imbalance, as a fraction of the net credit. Judged per candidate HERE rather than
        # once against the winner after the scan: the scan keeps the smallest ABSOLUTE gap,
        # so a small gap on a thin candidate can lose to a larger gap on a richer one that is
        # better balanced as a share. Filtering here asks "is anything on the menu balanced
        # enough" instead of "is the smallest-absolute-gap pick balanced enough". Absent
        # (the default) keeps best-available behavior. A candidate over the cap stays tracked
        # -- the best-balanced one among them -- so a decline can still record what it declined
        # (see below). The value itself was read and validated once, before the scan.
        if cap_pct is not None and imbalance > cap_pct * chosen["net_credit"] + 1e-9:
            # Over the cap. Track the best-balanced REFUSAL, not the last one scanned: the
            # attempt row should describe the strongest trade this arm turned away, and a
            # replay of the refusals judges that one. First over-cap candidate on a thin
            # menu is the common case and is kept as-is.
            share = imbalance / chosen["net_credit"]
            if declined is None or share < declined_share:
                declined, declined_share = (imbalance, chosen), share
            continue
        if best_balanced is None or imbalance < best_balanced[0] - 1e-9:
            best_balanced = (imbalance, chosen)

    if best_balanced is not None:
        return True, "entered", best_balanced[1]

    # Every clearing candidate sat over the cap (the scan still found one -- it just refused
    # it), or nothing cleared. Distinguish the two: an over-cap refusal keeps the best-balanced
    # refused candidate on the attempts row, so the refused legs and credit are re-runnable
    # from the ledger rather than only from a description.
    if declined is not None:
        return False, "equalize_imbalance", declined[1]

    if floor_declined is not None and last_reason in _FLOOR_REASONS:
        return False, last_reason, floor_declined
    return False, last_reason, None


_FLOOR_REASONS = frozenset(
    {"credit_below_floor", "credit_below_fee_adjusted_floor", "over_target_credit_below_floor"}
)


# ---------------------------------------------------------------------------
# Synthetic fill / mark / exit engine
# ---------------------------------------------------------------------------


def synthetic_entry_fill(
    snapshot: dict,
    profile_name: str,
    chosen: dict,
    params: dict,
    execution_mode: str,
    *,
    quantity: int = 1,
) -> dict:
    """Build the ic_trades row for a synthetic fill priced at mid minus the slippage haircut.

    `quantity` is the contracts the row holds -- 1 for every paper arm; the live loop passes the
    quantity its order carried (2026-10-12: it always wrote 1, so a live order at `quantity: 2`
    would have recorded half its position, fees and slippage). Open fees and the modelled
    slippage dollars follow it; prices stay per share."""
    quantity = int(quantity)
    if quantity < 1:
        raise ValueError(f"quantity must be at least 1, got {quantity!r}")
    now = str(_now_et())
    today = snapshot["date"]
    sp, lp, sc, lc = chosen["short_put"], chosen["long_put"], chosen["short_call"], chosen["long_call"]
    order_id = f"PAPER-{profile_name}-{snapshot['symbol']}-{_now_et().strftime('%Y%m%d%H%M%S%f')}"
    return {
        "ic_order_id": order_id,
        "trade_date": today,
        "entry_time": now,
        "expiration": snapshot.get("expiration", today),
        "symbol": snapshot["symbol"],
        "put_strike": sp["strike"],
        "call_strike": sc["strike"],
        "wing_width": chosen["wing_width"],
        # Per-side wing widths (additive 2026-10-20): equal to `wing_width` on every single-width
        # trade, differing only on an `equalize_credit` pair, where each wing was sized
        # independently. Rows from before this column pair read `wing_width` as always; readers
        # that need one side's own width go through `paper.side_wing`, which falls back on NULL.
        "put_wing": float(side_wing(chosen, "put")),
        "call_wing": float(side_wing(chosen, "call")),
        "put_symbol": sp.get("streamer_symbol"),
        "call_symbol": sc.get("streamer_symbol"),
        "long_put_symbol": lp.get("streamer_symbol"),
        "long_call_symbol": lc.get("streamer_symbol"),
        "put_credit": chosen["put_credit"],
        "call_credit": chosen["call_credit"],
        "net_credit": chosen["net_credit"],
        # Modeled slippage dollars conceded opening the four legs (frac x spread sum x100).
        # Exits accumulate onto this; net at a stressed 2x slippage = net - slippage_dollars.
        "slippage_dollars": round(
            fill_frac(params, snapshot["symbol"])
            * (_leg_spread(sp) + _leg_spread(lp) + _leg_spread(sc) + _leg_spread(lc))
            * 100
            * quantity,
            4,
        ),
        "quantity": quantity,
        "put_delta_at_entry": sp.get("delta"),
        "call_delta_at_entry": sc.get("delta"),
        "long_put_delta_at_entry": lp.get("delta"),
        "long_call_delta_at_entry": lc.get("delta"),
        "underlying_price_entry": snapshot["underlying_price"],
        "iv_rank_at_entry": snapshot.get("iv_rank"),
        # Captured alongside rank because the two diverge (rank is outlier-compressed, percentile is
        # not) and the entry gate may be re-based on percentile — see paper_loop._fetch_overview.
        "iv_pct_at_entry": snapshot.get("iv_pct"),
        "session_quality": snapshot.get("session_quality"),
        "iv_skew_signal": snapshot.get("iv_skew_signal"),
        "price_action_signal": snapshot.get("price_action_signal"),
        # GEX regime at the moment this entry was accepted. `gex_positive` is what the live gate above
        # keys on, and the two opt-in variants (regime_gex_require_positive, and the flip-distance
        # variant that reads gamma_flip vs spot) are otherwise impossible to evaluate after the fact —
        # nothing here recorded what GEX was when a fill happened, so their effect could only ever be
        # argued, never measured. `spot` is the price tt.py's get_gex computed the profile against, so
        # the flip DISTANCE is reconstructable; it can differ slightly from underlying_price_entry
        # because the two come from separate calls, which is exactly why it is stored separately.
        **_gex_at_entry(snapshot.get("gex")),
        # Regime tags (bucket + the float it was cut from, per dimension) — descriptive only,
        # nothing here gates the decision that was already made above. See regime.classify_regime.
        **_regime.regime_columns(
            "entry",
            snapshot,
            params,
            put_strike=sp["strike"],
            call_strike=sc["strike"],
            put_quote=sp,
            call_quote=sc,
        ),
        # Float-only covariates alongside the regime tags — not re-cuttable buckets, just derived
        # trade-economics the analysis needs (see regime.py's module docstring on why these are
        # separate from the 8 bucket+float dimensions above).
        "credit_richness": _regime.credit_richness(chosen["net_credit"], chosen["wing_width"]),
        "put_credit_fraction": _regime.put_credit_fraction(chosen["put_credit"], chosen["net_credit"]),
        "minutes_to_close": _regime.minutes_to_close(snapshot.get("now_et")),
        "ai_entry_reasoning": f"paper/{execution_mode}/{profile_name}: deterministic entry, "
        + (
            f"most credit-balanced clearing candidate ({chosen['put_wing']}/{chosen['call_wing']}-wide)"
            if chosen.get("is_pair")
            else f"widest clearing candidate ({chosen['wing_width']}-wide)"
        ),
        "stop_trigger_original": params["stop_trigger_ratio"],
        "stop_limit_original": params.get("stop_limit_ratio", 1.02),
        "stop_trigger_current": params["stop_trigger_ratio"],
        "stop_limit_current": params.get("stop_limit_ratio", 1.02),
        "status": "open",
        "fill_confirmed_at": now,
        # `open_fee` is `evaluate_entry`'s one-contract fee; any other quantity is priced by the
        # schedule itself (its per-leg commission cap makes it not simply N x one contract).
        "fees": chosen["open_fee"] if quantity == 1 else open_fees(snapshot["symbol"], quantity),
        "arm": profile_name,
        "execution_mode": execution_mode,
        "iv_rank_source": snapshot.get("iv_rank_source", "native"),
        "created_at": now,
        "updated_at": now,
    }


# ---------------------------------------------------------------------------
# Physical-settlement exit hardening
# ---------------------------------------------------------------------------
# SPX/XSP are cash-settled European-style — a force-close that misses just settles to
# cash. QQQ/IWM (and any other symbol NOT in cash_settled_symbols) are physically-settled
# American-style: a short leg left open into expiration risks assignment into shares, and a
# strike pinned at-the-money at the bell has an ambiguous ITM/OTM outcome. The live loop
# closes these earlier (physical_settlement_force_close_time) and escalates a failed close
# to CRITICAL; here in paper we mirror the earlier close AND add modeled friction so paper
# P&L for physically-settled symbols isn't misleadingly cleaner than live. See
# docs/paper-trading.md. Friction figures are deliberately conservative, config-tunable, and
# meant to be calibrated against a tiny-live run later (same philosophy as the 20-40% discount).


def _is_cash_settled(symbol: str, base_config: dict) -> bool:
    listed = [s.upper() for s in base_config.get("cash_settled_symbols", [])]
    return symbol.upper() in listed


def _pin_penalty(strike, underlying, wing_width, params: dict) -> float:
    """Extra force-close cost when a short strike is pinned ~ATM at the close — the outcome
    (assigned vs. expires worthless) is a coin flip there, so the modeled cost jumps toward a
    fraction of the wing width. Zero when the strike is comfortably away from spot."""
    if strike is None or not underlying:
        return 0.0
    threshold = params.get("pin_risk_threshold_pct", 0.002)
    if abs(strike - underlying) / underlying < threshold:
        return params.get("pin_risk_penalty_pct_of_width", 0.25) * (wing_width or 0)
    return 0.0


# force_close_active's reasons close enough to the actual close to serve as a settlement
# counterfactual proxy — used by process_symbol's virtual un-stopped path (_settle_stopped_trades)
# to decide when a force-close is a meaningful "what was this worth when it closed" reading vs. an
# early-session event close (FOMC/expiry) hours before expiration, where the answer would not mean
# what it looks like it means.
_EOD_ADJACENT_FORCE_CLOSE_REASONS = ("force_close_physical_settlement", "force_close_eod")


def force_close_active(snapshot: dict, base_config: dict, is_cash_settled: bool) -> tuple:
    """Return (active: bool, reason: str|None) for whether this symbol's open positions must
    be force-closed at the snapshot's time. Mirrors the live loop's force-close cascade
    (stop-management.md Step 7) which paper previously only partially implemented — it had
    just the 15:45 EOD close, missing the FOMC/expiry event closes and the earlier
    physically-settled close entirely."""
    now_min = _time_to_minutes(snapshot["now_et"])
    today = snapshot.get("date")

    # FOMC blackout — all symbols, earliest trigger of the day
    if _is_event_day(today, _cal.is_fomc_day) and now_min >= _time_to_minutes(
        base_config.get("fomc_blackout_start", "13:30")
    ):
        return True, "force_close_fomc"
    # Triple-witching / quarterly expiry — all symbols, 14:00 ET
    if (
        _is_event_day(today, _cal.is_triple_witching) or _is_event_day(today, _cal.is_quarterly_expiry)
    ) and now_min >= _time_to_minutes("14:00"):
        return True, "force_close_expiry_event"
    # Non-cash-settled symbols (QQQ/IWM/equities/futures) are closed before the bell to avoid
    # physical assignment — first at the earlier physical deadline, then a 15:45 backstop.
    # Cash-settled symbols are NOT force-closed here: they are left to expire and settled at
    # the close (see settlement_active). This is the core of the corrected MEIC exit model.
    if not is_cash_settled:
        if now_min >= _time_to_minutes(base_config.get("physical_settlement_force_close_time", "15:30")):
            return True, "force_close_physical_settlement"
        if now_min >= _time_to_minutes(base_config.get("force_close_time", "15:45")):
            return True, "force_close_eod"
    return False, None


def settlement_active(snapshot: dict, base_config: dict, is_cash_settled: bool) -> bool:
    """True when a cash-settled position should be settled at expiration (0DTE PM settlement
    at the close). This is the 'left to expire' exit path — the position is not bought back;
    its P&L is the credit minus any ITM intrinsic at the settlement price (capped at the wing
    width). Non-cash-settled symbols never reach here — they are force-closed before the bell."""
    if not is_cash_settled:
        return False
    now_min = _time_to_minutes(snapshot["now_et"])
    return now_min >= _time_to_minutes(base_config.get("expiration_settlement_time", "16:00"))


def _first_touch_updates(trade: dict, underlying_price: float | None) -> dict:
    """First-touch instrumentation: the earliest time and spot level at which the underlying
    reached (crossed toward ITM) each short strike, write-once per side. This is what makes a
    strike-touch stop policy computable after the fact — 'stop only when spot touches the short
    strike' needs the crossing MOMENT, not just the eventual settlement outcome, and nothing
    recorded that before.

    A short PUT touches when spot drops to/below its strike; a short CALL touches when spot rises
    to/above its strike. Guarded on the trade not already carrying a touch time for that side, so
    this only ever fills a still-empty column — it never re-derives or overwrites a value already
    recorded, including for a side that has since closed (whatever it closed at, the first-touch
    moment already happened and stays what it was).
    """
    updates = {}
    if underlying_price is None:
        return updates
    put_strike = trade.get("put_strike")
    if trade.get("put_touch_time") is None and put_strike is not None and underlying_price <= put_strike:
        updates["put_touch_time"] = str(_now_et())
        updates["put_touch_spot"] = underlying_price
    call_strike = trade.get("call_strike")
    if trade.get("call_touch_time") is None and call_strike is not None and underlying_price >= call_strike:
        updates["call_touch_time"] = str(_now_et())
        updates["call_touch_spot"] = underlying_price
    return updates


def _mae_updates(trade: dict, underlying_price: float | None) -> dict:
    """Maximum adverse excursion per side: the worst spot level reached against each short strike,
    and when. A short PUT gets worse as spot FALLS, a short CALL as spot RISES, so each side keeps
    its own running extreme in its own direction.

    This generalizes _first_touch_updates above rather than duplicating it. First-touch is
    write-once at the crossing and therefore answers exactly one stop policy — 'stop when spot
    touches the short strike'. It says nothing about a position that came within a point of the
    strike and turned (no touch, no record) or one that blew 40 points through it (touch recorded
    identically to a 1-point breach). The running extreme answers any stop distance, because the
    strike and wing width are already on the row.

    Monotone, same shape as _max_cost_updates: returns an empty dict on any tick that did not
    worsen the excursion, so it only ever rides along on a write the tick was already making.
    Recorded, never acted on.
    """
    updates = {}
    if underlying_price is None:
        return updates
    # Seeded on the first marked tick regardless of direction: the excursion is measured against
    # the strike, so the entry-day best case ('never went adverse at all') has to be a real
    # recorded level rather than a NULL indistinguishable from a trade that was never marked.
    put_strike = trade.get("put_strike")
    if put_strike is not None:
        prior = trade.get("put_mae_spot")
        if prior is None or underlying_price < prior:
            updates["put_mae_spot"] = underlying_price
            updates["put_mae_time"] = str(_now_et())
    call_strike = trade.get("call_strike")
    if call_strike is not None:
        prior = trade.get("call_mae_spot")
        if prior is None or underlying_price > prior:
            updates["call_mae_spot"] = underlying_price
            updates["call_mae_time"] = str(_now_et())
    return updates


def _settlement_value(strike, underlying, wing_width, side) -> float:
    """The value a defined-risk spread settles for at expiration: the short strike's intrinsic
    value, floored at 0 (expires worthless) and capped at the wing width (fully-ITM = max
    loss). Used for the cash-settled 'left to expire' path.

    The None guard returns 0.0 and CALLERS MUST NOT rely on it to mean "expired worthless" — 0.0 is
    the most favorable outcome a short side can have. `evaluate_open_trade` refuses to settle at all
    without an underlying price; this stays permissive only so the recorded-but-not-charged
    `*_settle_value` telemetry cannot raise."""
    if strike is None or underlying is None:
        return 0.0
    intrinsic = (strike - underlying) if side == "put" else (underlying - strike)
    return round(min(max(intrinsic, 0.0), wing_width or 0.0), 4)


def _at_most_wing(cost: float, wing: float | None) -> float:
    """A vertical's cost to close, held to its wing: the most a defined-risk spread can be worth.
    A minute whose quotes put a side above its wing (a stale long bid, a wide short ask) is a feed
    artifact, and charging it booked a loss larger than the spread's max loss. No wing on record
    leaves the cost as quoted. Live books the broker's own fill, and its resting stop's limit is
    capped at the wing the same way (`live_orders.resting_stop_spec`)."""
    if not wing:  # the same test as the resting stop's limit cap
        return cost
    return min(cost, float(wing))


#: A blown-out quote (#2170). A leg is blown out when its spread is at least `stop_blowout_multiple`
#: times its spread on the last priced tick, and wider by at least `BLOWOUT_FLOOR_FRAC` of the
#: condor's net credit. A side whose stop would fire with one of its legs blown out is held that
#: tick. The reference is the row's `stop_quote_ref`, valid for `BLOWOUT_REF_MAX_AGE_S` on the
#: engine's clock; a tick that held a stop is never followed by another held one.
BLOWOUT_MULTIPLE_DEFAULT = 3.0
BLOWOUT_FLOOR_FRAC = 0.10
BLOWOUT_REF_MAX_AGE_S = 90


def _blowout_multiple(params: dict) -> float | None:
    """The arm's `stop_blowout_multiple` (default `BLOWOUT_MULTIPLE_DEFAULT`); None when it is
    null or 0, which is the rule off."""
    m = params.get("stop_blowout_multiple", BLOWOUT_MULTIPLE_DEFAULT)
    return float(m) if m else None


def _blowout_reference(trade: dict, now_s: float) -> dict | None:
    """The row's reference, when it is fresh enough to hold a stop against and the last priced tick
    held none: None otherwise (no reference, a stale one, unreadable, or the cap)."""
    try:
        ref = json.loads(trade.get("stop_quote_ref") or "null")
    except (TypeError, ValueError):
        return None
    if not isinstance(ref, dict) or ref.get("skipped"):
        return None
    age = now_s - float(ref.get("t") or 0)
    return ref if 0 < age <= BLOWOUT_REF_MAX_AGE_S else None


def _leg_blown(spread: float, ref_spread, multiple: float, floor: float) -> bool:
    if ref_spread is None:
        return False
    return spread >= multiple * ref_spread and spread - ref_spread >= floor


#: A resting stop's limit above its trigger, as a fraction of the trigger (live's default too:
#: `live_loop.RESTING_STOP_DEFAULT_OFFSET_FRAC`).
RESTING_STOP_LIMIT_FRAC = 0.10


def _resting_stop_fill(
    short_q: dict, long_q: dict, model_cost: float, trigger: float, wing: float | None, params: dict
) -> float | None:
    """What one side's stop-limit resting at the broker pays this tick, or None if it has not fired.

    The live order (`live_loop._place_resting_stops`, 2026-11-02) triggers off the spread's NBBO
    ask -- short ask less long bid, above the mid-plus-haircut the loop's own stop reads -- and then
    works as a limit `stop_resting_limit_frac` of the trigger above it, capped at the wing. The
    loop's own stop stays on as the backup, so a side whose model cost reaches the trigger fires too.

    A minute's quotes cannot say where inside the minute the ask crossed, so the fill is declared,
    per arm, as one of two bounds (`stop_resting_fill`): "trigger" fills at the trigger, the order
    working as it should through a continuous move; "tick" (the default, the conservative bound)
    fills at the tick's ask. An ask already past the limit is a stop the market ran through: it
    pays that ask, which is what the loop chasing it with its own close would pay."""
    natural = float(short_q["ask"]) - float(long_q["bid"])
    if natural < trigger and model_cost < trigger:
        return None
    limit = trigger + max(
        0.05, float(params.get("stop_resting_limit_frac", RESTING_STOP_LIMIT_FRAC)) * trigger
    )
    if wing:
        limit = min(limit, float(wing))
    if natural > limit:
        return _at_most_wing(natural, wing)
    if params.get("stop_resting_fill", "tick") == "trigger":
        return trigger
    return max(natural, trigger)


def evaluate_open_trade(
    trade: dict,
    leg_quotes: dict,
    params: dict,
    force_close: bool,
    underlying_price: float | None = None,
    is_cash_settled: bool = True,
    force_close_reason: str = "force_close_eod",
    settle: bool = False,
) -> dict:
    """Mark-to-market one open paper IC and decide its exit (MEIC has no profit target).

    leg_quotes: {streamer_symbol: {"bid":.., "ask":.., "mid":..}} for this trade's 4 legs,
    taken from the snapshot's per-symbol quote set.
    force_close / settle: set by process_symbol from force_close_active / settlement_active.

    Returns a dict describing the action: {"action": "hold"|"stop_put"|"stop_call"|"stop_both"|
    "force_close"|"expire", ...pricing...}. The caller (process_symbol) applies it to the DB.
    """
    # A side is still open only if it hasn't already been closed. In paper, a closed side is
    # marked by its recorded stop cost (put_stop_cost / call_stop_cost) — the live-only
    # *_stop_order_id fields are never set here, so keying off them would re-stop an
    # already-stopped side on every subsequent iteration and double-count its P&L.
    put_open = trade["status"] in ("open", "partial") and trade.get("put_stop_cost") is None
    call_open = trade["status"] in ("open", "partial") and trade.get("call_stop_cost") is None

    # Computed once, up front, and merged into every return below (see _first_touch_updates) --
    # spot can cross a strike on ANY iteration regardless of which action this one ends up taking.
    touch_updates = {
        **_first_touch_updates(trade, underlying_price),
        **_mae_updates(trade, underlying_price),
    }

    # Expiration settlement ('left to expire', cash-settled) needs only the strikes and the
    # settlement price — not live leg quotes — so handle it before the quote-availability gate
    # so a missing quote at the close can't strand an expiring position. force_close (events /
    # non-cash) takes precedence since it fires earlier in the day.
    if settle and not force_close:
        # No settlement price, no settlement. `_settlement_value` returns 0.0 for a None underlying,
        # which reads as "expired worthless" — so a missing price silently booked FULL CREDIT on
        # every side still open, the most favorable outcome available, on exactly the trades whose
        # outcome nobody could see. The 2026-08-26 settlement audit found 90 such trades (13 booked
        # at full credit outright, 77 with one side already stopped), all in the retired profile-
        # ladder era and so already excluded by `analytics.CURRENT_ERA` — historical, not harmless.
        #
        # Holding matches what an unquotable leg already does two blocks below, and for the same
        # reason: a paper ledger may be incomplete, and must never be confidently wrong. The next
        # iteration settles it when a price arrives.
        if underlying_price is None:
            return {"action": "hold", "reason": "settlement_price_unavailable", **touch_updates}
        # `*_exit_price` stays gated on the side still being open — it drives P&L, and a side that
        # already stopped was paid for at its stop.
        #
        # `*_settle_value` is computed for BOTH sides regardless, and is recorded, not charged. It is
        # what the side WOULD have been worth had it been held to settlement, which is the only way to
        # answer the question the whole stop debate turns on: did stopping cost more than holding?
        # For a stopped side, `settle_value < stop_cost` means the stop paid more than the position
        # ultimately owed. Nothing recorded this before, so "would these have recovered?" could only
        # ever be argued. Cash-settled only — this branch is the 'left to expire' path.
        put_settle = _settlement_value(
            trade.get("put_strike"),
            underlying_price,
            side_wing(trade, "put"),
            "put",
        )
        call_settle = _settlement_value(
            trade.get("call_strike"),
            underlying_price,
            side_wing(trade, "call"),
            "call",
        )
        return {
            "action": "expire",
            "put_open": put_open,
            "call_open": call_open,
            "put_exit_price": put_settle if put_open else None,
            "call_exit_price": call_settle if call_open else None,
            "put_settle_value": put_settle,
            "call_settle_value": call_settle,
            "settle_underlying": underlying_price,
            **touch_updates,
        }

    sq = leg_quotes.get(trade["put_symbol"])
    cq = leg_quotes.get(trade["call_symbol"])
    lpq = leg_quotes.get(trade["long_put_symbol"])
    lcq = leg_quotes.get(trade["long_call_symbol"])
    if not all(_quote_usable(q) for q in (sq, cq, lpq, lcq)):
        return {"action": "hold", "reason": "quotes_unavailable", **touch_updates}

    net_credit = trade["net_credit"]
    slippage_frac = fill_frac(params, trade.get("symbol"))
    # MEIC has no profit target: an iron condor is only ever closed by a per-side stop, a
    # (non-cash-settled) time-based force-close, or an event force-close. See docs/strategy.md.
    # Modeled slippage DOLLARS per side-close (frac x that side's two leg spreads x100),
    # carried on every priced exit so the row accumulates its total slippage cost.
    # Because slippage is linear in the fraction, net P&L at a stressed 2x fraction is
    # exactly net - slippage_dollars: the cost-sensitivity column reads straight off it.
    put_slip = round(slippage_frac * (_leg_spread(sq) + _leg_spread(lpq)) * 100, 4)
    call_slip = round(slippage_frac * (_leg_spread(cq) + _leg_spread(lcq)) * 100, 4)

    if force_close:
        put_exit = (
            max(_at_most_wing(_close_cost(sq, lpq, slippage_frac), side_wing(trade, "put")), 0)
            if put_open
            else None
        )
        call_exit = (
            max(_at_most_wing(_close_cost(cq, lcq, slippage_frac), side_wing(trade, "call")), 0)
            if call_open
            else None
        )
        friction_applied = False
        pin_applied = False
        if not is_cash_settled:
            # Physically-settled symbols pay a modeled friction on the force-close (wider
            # spreads near the bell + assignment/pin risk) so paper doesn't overstate their
            # safety vs. cash-settled index products. Added to the cost-to-close, so P&L
            # (credit − exit_price) moves the right (worse) direction. They go on top of the
            # wing-held cost on purpose: assignment and pin risk are what a physically settled
            # side can lose beyond the spread's own value.
            friction = params.get("physical_settlement_exit_friction", 0.05)
            if put_open:
                put_pin = _pin_penalty(
                    trade.get("put_strike"),
                    underlying_price,
                    side_wing(trade, "put"),
                    params,
                )
                put_exit = round(put_exit + friction + put_pin, 4)
                friction_applied = True
                pin_applied = pin_applied or put_pin > 0
            if call_open:
                call_pin = _pin_penalty(
                    trade.get("call_strike"),
                    underlying_price,
                    side_wing(trade, "call"),
                    params,
                )
                call_exit = round(call_exit + friction + call_pin, 4)
                friction_applied = True
                pin_applied = pin_applied or call_pin > 0
        # The same stop-vs-hold counterfactual the settle branch below records, extended to
        # force-closes (previously ONLY the cash-settled 'left to expire' path computed this, so
        # a force-closed IC -- FOMC/expiry-event, or ANY non-cash-settled symbol, which is
        # force-closed rather than settled -- never got one). Computed for BOTH sides regardless
        # of open/closed, same as the settle branch: for an already-stopped side, settle_value <
        # its stop cost means the stop paid more than holding to THIS moment would have. Using
        # the current underlying_price as the settlement proxy is exact for an EOD-adjacent close
        # (force_close_physical_settlement / force_close_eod, near the real close) and an
        # approximation for an early-session event close (FOMC/expiry, hours before expiration) --
        # still the best available reading of "what was this worth when the position closed".
        put_settle = _settlement_value(
            trade.get("put_strike"),
            underlying_price,
            side_wing(trade, "put"),
            "put",
        )
        call_settle = _settlement_value(
            trade.get("call_strike"),
            underlying_price,
            side_wing(trade, "call"),
            "call",
        )
        return {
            "action": "force_close",
            "put_open": put_open,
            "call_open": call_open,
            "put_exit_price": put_exit,
            "call_exit_price": call_exit,
            "put_exit_slippage": put_slip if put_open else None,
            "call_exit_slippage": call_slip if call_open else None,
            "reason": force_close_reason,
            "physical_friction_applied": friction_applied,
            # The pin penalty is a MODELED cost that scales with wing width, so the width study
            # must be able to see the model's hand per trade -- recorded distinctly from the flat
            # friction (which every physical force-close pays).
            "pin_risk_applied": pin_applied,
            "put_settle_value": put_settle,
            "call_settle_value": call_settle,
            "settle_underlying": underlying_price,
            **touch_updates,
        }

    stop_trigger = trade.get("stop_trigger_current") or params["stop_trigger_ratio"]

    # Trigger and fill are priced on the SAME basis: the cost to actually close the vertical
    # (mid + slippage haircut), not the raw mid.
    #
    # These used to differ — the trigger compared `mid` against the threshold while the fill was
    # charged `_close_cost` = mid + slippage_frac * (short_spread + long_spread), off the SAME quotes
    # in the SAME iteration. So a stop could never fill at its own trigger level: it was short by the
    # haircut every time, by construction, and the threshold the config states was never the amount
    # actually risked. It is a small bias (~1.4% of the trigger on a typical SPX IC at
    # slippage_frac 0.125) next to the ~9% total overshoot measured over 07-10..07-27 — but it is a
    # CONSTANT bias, and leaving it in means the recorded overshoot mixes a model artifact with the
    # real quantity of interest, which is how far the mid jumps between 2-minute evaluations. With
    # the bases matched, overshoot measures loop cadence alone.
    call_cost = _close_cost(cq, lcq, slippage_frac)
    put_cost = _close_cost(sq, lpq, slippage_frac)
    call_wing, put_wing = side_wing(trade, "call"), side_wing(trade, "put")

    # per_side_stop_management: false disables per-side stops entirely (a hold-to-expiry
    # cell), so the IC is only ever closed by a force-close or settlement -- held to expiry.
    # The trigger reads the cost as quoted; only what a close is charged, and the mark, are held
    # to the wing, so when a stop fires is unchanged.
    stops_on = params.get("per_side_stop_management", True)
    call_trigger = stops_on and call_open and call_cost >= stop_trigger * net_credit
    put_trigger = stops_on and put_open and put_cost >= stop_trigger * net_credit
    call_exit, put_exit = _at_most_wing(call_cost, call_wing), _at_most_wing(put_cost, put_wing)
    if stops_on and params.get("stop_resting"):
        # A stop-limit resting at the broker instead (`stop_resting`, 2026-11-02): see
        # `_resting_stop_fill`. Opt-in per arm; an arm without it is priced exactly as before.
        level = stop_trigger * net_credit
        call_fill = _resting_stop_fill(cq, lcq, call_cost, level, call_wing, params) if call_open else None
        put_fill = _resting_stop_fill(sq, lpq, put_cost, level, put_wing, params) if put_open else None
        call_trigger, put_trigger = call_fill is not None, put_fill is not None
        call_exit = call_fill if call_fill is not None else call_exit
        put_exit = put_fill if put_fill is not None else put_exit

    # A blown-out quote holds the loop's own stop for one tick (#2170): a minute whose quotes blow
    # out across the chain while the underlying barely moves stops sides the next minute's quotes
    # would not. Never a resting stop: an order at the broker fires whatever the loop decides.
    skipped: list[str] = []
    blowout = {}
    multiple = _blowout_multiple(params)
    if multiple and not params.get("stop_resting"):
        now_s = _now_et().timestamp()
        spreads = {
            "put": [round(_leg_spread(sq), 4), round(_leg_spread(lpq), 4)],
            "call": [round(_leg_spread(cq), 4), round(_leg_spread(lcq), 4)],
        }
        ref = _blowout_reference(trade, now_s)
        if ref is not None:
            floor = BLOWOUT_FLOOR_FRAC * net_credit
            for side, fired in (("put", put_trigger), ("call", call_trigger)):
                was = ref.get(side) or [None, None]
                if fired and any(
                    _leg_blown(sp, was[i] if i < len(was) else None, multiple, floor)
                    for i, sp in enumerate(spreads[side])
                ):
                    skipped.append(side)
            put_trigger = put_trigger and "put" not in skipped
            call_trigger = call_trigger and "call" not in skipped
        blowout = {
            "stop_quote_ref": json.dumps({"t": now_s, **spreads, "skipped": bool(skipped)}),
            "stop_skipped": skipped,
        }

    # Every return carries the per-side cost-to-close observed this iteration, including "hold", so
    # the caller can keep a running maximum. Without it nothing records how far a side ran, and no
    # alternative stop threshold can ever be evaluated after the fact — the same instrumentation gap
    # that made the GEX gates unmeasurable.
    # A held side writes no mark: a running maximum past its trigger with no stop would read, to
    # the stop derivation, as a stop the rule missed.
    marks = {
        "put_cost_now": round(_at_most_wing(put_cost, put_wing), 4)
        if put_open and "put" not in skipped
        else None,
        "call_cost_now": round(_at_most_wing(call_cost, call_wing), 4)
        if call_open and "call" not in skipped
        else None,
        **touch_updates,
        **blowout,
    }

    if call_trigger and put_trigger:
        return {
            "action": "stop_both",
            "put_exit_price": round(put_exit, 4),
            "call_exit_price": round(call_exit, 4),
            "put_exit_slippage": put_slip,
            "call_exit_slippage": call_slip,
            **marks,
        }
    if call_trigger:
        return {
            "action": "stop_call",
            "call_exit_price": round(call_exit, 4),
            "call_exit_slippage": call_slip,
            **marks,
        }
    if put_trigger:
        return {
            "action": "stop_put",
            "put_exit_price": round(put_exit, 4),
            "put_exit_slippage": put_slip,
            **marks,
        }

    return {"action": "hold", **marks}


# ---------------------------------------------------------------------------
# DB I/O -- in-process dispatch into db.py (was a `python -m cherrypick.meic.db` subprocess per
# call; ~0.11s of interpreter startup EACH). At the position counts the multi-stream paper loop
# now runs, that spawn cost dominated iteration wall-clock and turned paper_loop's 180s stale-lock
# steal (once heuristic; now PID-liveness-checked, see _acquire_once_lock) into a real correctness
# risk at the 16:00 settlement pass, not just a throughput one. args_list keeps its historical
# CLI-token shape (["command", "--key", "value", ...]) so every call site below is unchanged.
# ---------------------------------------------------------------------------


def _db(args_list: list, db_path: str) -> dict:
    command, kwargs = args_list[0], {}
    i = 1
    while i < len(args_list):
        key = args_list[i]
        kwargs[key[2:]] = args_list[i + 1] if i + 1 < len(args_list) else None
        i += 2
    return _meic_db.call(command, db_path, **kwargs)


def _save_trade(row: dict, db_path: str) -> dict:
    return _db(["save_trade", "--data", json.dumps(row)], db_path)


def _update_trade(ic_order_id: str, fields: dict, db_path: str) -> dict:
    """Fields are passed to db.py as CLI flags, so a None must be DROPPED, not stringified — db.py
    skips arguments that are None, but `str(None)` is the literal text "None", which would land in a
    REAL column and read back as a string. Nothing passed None before the settlement counterfactual
    made it possible for a field to be legitimately absent."""
    args_list = ["update_trade", "--ic_order_id", ic_order_id]
    for k, v in fields.items():
        if v is None:
            continue
        args_list += [f"--{k}", str(v)]
    return _db(args_list, db_path)


# Every evaluate_entry reason maps to exactly one attempts bucket. Anything unrecognized falls to
# `gate_blocked` with the raw reason preserved in `block_detail`, so a reason added later degrades to
# "some gate refused it" rather than vanishing from the read side.
_ATTEMPT_OUTCOMES = {
    "stabilization_wait": "gate_blocked",
    "stabilization_placebo_wait": "gate_blocked",
    "entry_cadence_wait": "cadence_blocked",
    "entry_spacing_wait": "cadence_blocked",
    "sign_rule_conflict": "sign_rule_blocked",
    "strike_overlap": "sign_rule_blocked",
    "short_pair_occupied": "sign_rule_blocked",
    "outside_entry_window": "window_blocked",
    "late_entry_bias_wait": "window_blocked",
    "fomc_blackout": "window_blocked",
    "half_day_no_entries": "window_blocked",
    "daily_target_reached": "window_blocked",
    "max_concurrent_ics_reached": "window_blocked",
    "max_open_bp_reached": "window_blocked",
    "no_candidate_cleared_all_gates": "no_candidate",
    "no_0dte_expiration": "no_candidate",
    "equalize_imbalance": "no_candidate",
}


def _record_entry_attempt(
    db_path: str,
    *,
    snapshot: dict,
    profile: str,
    symbol: str,
    reason: str,
    entered: bool,
    chosen: dict | None = None,
    ic_order_id: str | None = None,
    seconds_until_cadence_clear: float | None = None,
) -> None:
    """Append one evaluated entry opportunity to `entry_attempts`. Best effort, never fatal.

    A direct sqlite INSERT rather than a `_db` dispatch, following `_profile_day_stats`' precedent
    in this file: this fires once per (profile x symbol) per tick and the roster is large, so the
    dispatch layer's per-call overhead is the thing to avoid. It is also strictly append-only with
    no read-modify-write, which is what makes a bare INSERT safe alongside the loop's other writers.

    Swallows every exception on purpose. This runs AFTER the entry decision is made and the fill (if
    any) is already persisted, so a failure here costs a row of telemetry; letting it propagate would
    cost the tick. Refusals are ordinary and frequent in this module -- losing the record of one is a
    gap in the data, never a reason to stop trading.
    """
    gex = snapshot.get("gex") or {}
    try:
        conn = _meic_db.tune_scratch(sqlite3.connect(db_path, timeout=5))
        conn.execute(
            "INSERT INTO entry_attempts (ts, trade_date, arm, symbol, expiration, outcome, "
            "block_detail, proposed_legs, put_strike, call_strike, wing_width, underlying_price, "
            "iv_rank, iv_pct, gex_net, gex_positive, session_quality, would_be_credit, ic_order_id, "
            "seconds_until_cadence_clear) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(snapshot.get("now_et") or ""),
                snapshot.get("date"),
                profile,
                symbol.upper(),
                snapshot.get("expiration"),
                "filled" if entered else _ATTEMPT_OUTCOMES.get(reason, "gate_blocked"),
                None if entered else reason,
                json.dumps(
                    [
                        {"expiry": e, "right": r, "strike": k, "sign": s}
                        for e, r, k, s in candidate_legs(chosen)
                    ]
                )
                if chosen
                else None,
                (chosen or {}).get("short_put", {}).get("strike"),
                (chosen or {}).get("short_call", {}).get("strike"),
                (chosen or {}).get("wing_width"),
                snapshot.get("underlying_price"),
                snapshot.get("iv_rank"),
                snapshot.get("iv_pct"),
                gex.get("net_gex"),
                None if gex.get("gex_positive") is None else int(bool(gex.get("gex_positive"))),
                snapshot.get("session_quality"),
                (chosen or {}).get("net_credit"),
                ic_order_id,
                seconds_until_cadence_clear,
            ),
        )
        conn.commit()
        conn.close()
    except Exception:  # noqa: BLE001 - telemetry must never break the loop
        pass


def _get_open_trades_all(symbol: str, trade_date: str, db_path: str) -> list:
    """Every open trade for this symbol+date, across every arm — one query.
    db.py's get_open_trades already returns them unfiltered (it has no --profile flag); the
    filtering to one profile happens in Python. Callers processing every profile for a symbol in
    one pass (`process_symbol`) should call this ONCE and filter the returned list locally rather
    than calling `_get_open_trades` once per profile, which re-runs the identical SQL query once
    per arm sharing that symbol+date — the read half of the load `process_symbol` was paying
    N times over for one symbol's data."""
    # --date pins the query to the snapshot's own trade_date rather than the real system
    # clock, which is required for replay mode (see db.py's cmd_get_open_trades docstring).
    result = _db(["get_open_trades", "--symbol", symbol, "--date", trade_date], db_path)
    return result.get("open_trades", []) if result.get("ok") else []


def _settle_stopped_trades(
    symbol: str, trade_date: str, underlying_price: float | None, db_path: str
) -> None:
    """The virtual un-stopped path: a trade whose BOTH sides already stopped for real
    (status='stopped') drops out of the open-trades query entirely, so evaluate_open_trade's
    settle branch never runs for it again and its settle counterfactual — "would this have
    recovered?" — is permanently unanswerable, for exactly the trades a double-stop analysis
    needs most. This backfills it once, from db.get_unsettled_stopped_trades, WITHOUT touching
    status/pnl/exit_price — the real recorded outcome is untouched; only the settle_* fields
    (recorded, never charged) are written.

    Called from process_symbol at the same moments evaluate_open_trade's own settle/force_close
    branches fire, using the SAME underlying_price reading, so a double-stopped trade's
    counterfactual is captured at the same fidelity as a still-open trade's."""
    if underlying_price is None:
        return
    result = _db(["get_unsettled_stopped_trades", "--symbol", symbol, "--date", trade_date], db_path)
    if not result.get("ok"):
        return
    for trade in result.get("open_trades", []):
        put_settle = _settlement_value(
            trade.get("put_strike"),
            underlying_price,
            side_wing(trade, "put"),
            "put",
        )
        call_settle = _settlement_value(
            trade.get("call_strike"),
            underlying_price,
            side_wing(trade, "call"),
            "call",
        )
        _update_trade(
            trade["ic_order_id"],
            {
                "put_settle_value": put_settle,
                "call_settle_value": call_settle,
                "settle_underlying": underlying_price,
            },
            db_path,
        )


def _get_open_trades(symbol: str, profile: str, trade_date: str, db_path: str) -> list:
    """One arm's open trades for this symbol+date, filtered in the query (2026-11-06). Reading every
    arm's and keeping one, once per arm per tick, was 65% of a replayed session."""
    result = _db(["get_open_trades", "--symbol", symbol, "--date", trade_date, "--arm", profile], db_path)
    return result.get("open_trades", []) if result.get("ok") else []


def _minutes_of_day(iso_str) -> int | None:
    """Minute-of-day (0–1439) from a recorded entry_time. entry_time is `str(_now_et())`, an
    ISO datetime; fall back to splitting a bare 'HH:MM:SS'. Returns None if unparseable."""
    try:
        dt = datetime.fromisoformat(str(iso_str))
        return dt.hour * 60 + dt.minute
    except (ValueError, TypeError):
        try:
            hh, mm = str(iso_str).strip().split(" ")[-1].split(":")[:2]
            return int(hh) * 60 + int(mm)
        except (ValueError, IndexError):
            return None


def _profile_day_stats(profile: str, trade_date: str, db_path: str, symbol: str | None = None) -> tuple:
    """(entry_count, last_entry_min) for this profile's non-cancelled entries on `trade_date`.
    When `symbol` is given the count is scoped to that symbol — the per-(profile × symbol) daily-cap
    + spacing inputs, so each portfolio's daily_ic_trade_target is its own budget. Read-only direct
    query (cheap; avoids adding subprocess spawns per profile per iteration once the roster is large)."""
    try:
        con = _meic_db.tune_scratch(sqlite3.connect(db_path))
        con.row_factory = sqlite3.Row
        q = "SELECT entry_time FROM ic_trades WHERE trade_date=? AND arm=? AND status NOT IN ('cancelled')"
        params = [trade_date, profile]
        if symbol:
            q += " AND symbol=?"
            params.append(symbol.upper())
        rows = con.execute(q, params).fetchall()
        con.close()
    except sqlite3.Error:
        return 0, None
    last = None
    for r in rows:
        m = _minutes_of_day(r["entry_time"])
        if m is not None and (last is None or m > last):
            last = m
    return len(rows), last


def process_symbol(
    snapshot: dict,
    db_path: str,
    execution_mode: str,
    profiles_filter=None,
    evaluate_entries: bool = True,
) -> dict:
    """Run all four profiles' mark-to-market/exit + entry evaluation for one symbol against
    one already-fetched snapshot. Returns a per-profile action summary for logging.

    `evaluate_entries=False` runs the exit half only: no entry is evaluated and no entry_attempts
    row is written. For `paper_loop.settle_overdue`, a settlement pass after the session, whose
    snapshot carries a closing print and nothing else -- an entry evaluation against it would
    record a refusal per arm ("iv_rank_below_floor") for a tick that never happened."""
    base_config = load_base_config()
    all_profiles = load_profiles()
    names = profiles_filter or all_profile_names(all_profiles)
    symbol = snapshot["symbol"]
    is_cash = _is_cash_settled(symbol, base_config)
    force_close, force_close_reason = force_close_active(snapshot, base_config, is_cash)
    settle = settlement_active(snapshot, base_config, is_cash)
    underlying_price = snapshot.get("underlying_price")
    leg_quotes = snapshot.get("leg_quotes", {})

    # Virtual un-stopped path: backfill the settle counterfactual for any already-double-stopped
    # trade on this symbol at the same EOD-adjacent moments evaluate_open_trade's own settle/
    # force_close branches compute it for still-open trades — real settlement (cash-settled) or a
    # force-close reason close enough to the actual close to serve as a settlement proxy (an
    # early-session event close like FOMC/expiry is skipped; the session isn't over yet).
    if settle or (force_close and force_close_reason in _EOD_ADJACENT_FORCE_CLOSE_REASONS):
        _settle_stopped_trades(symbol, snapshot["date"], underlying_price, db_path)

    # One query for every profile/arm's open trades on this symbol+date, filtered locally per
    # profile below instead of re-querying per profile — the query itself was already unfiltered
    # by profile (db.py's get_open_trades has no --profile flag), so calling it once per name in
    # the loop re-ran the identical SQL N times for N profiles sharing one symbol.
    open_by_profile: dict[str, list] = {}
    for t in _get_open_trades_all(symbol, snapshot["date"], db_path):
        open_by_profile.setdefault(t.get("arm"), []).append(t)

    results = {}
    for name in names:
        params = _merged_params(base_config, all_profiles[name])
        # Per-profile symbol restriction: a profile only trades the symbols it declares (default:
        # all base symbols). A profile pinned to XSP is skipped entirely for an SPX snapshot — it
        # never opened positions there, so there is nothing to mark or exit either.
        prof_syms = [s.upper() for s in params.get("symbols", [])]
        if prof_syms and symbol.upper() not in prof_syms:
            continue
        open_ics = open_by_profile.get(name, [])
        actions = []

        for trade in open_ics:
            decision = evaluate_open_trade(
                trade,
                leg_quotes,
                params,
                force_close,
                underlying_price=underlying_price,
                is_cash_settled=is_cash,
                force_close_reason=force_close_reason,
                settle=settle,
            )
            actions.append({"ic_order_id": trade["ic_order_id"], "decision": decision})
            _apply_exit_decision(trade, decision, symbol, db_path)

        if not evaluate_entries:
            results[name] = actions
            continue

        still_open = [t for t in _get_open_trades(symbol, name, snapshot["date"], db_path) if holds_a_leg(t)]
        # max_concurrent_ics is a per-(profile × symbol) cap: each portfolio (this profile on this
        # symbol) gets its own concurrency budget, so a busy symbol can't starve a quiet one of
        # slots. `still_open` is already scoped to this symbol + profile, so its length is the count.
        symbol_open = len(still_open)
        if symbol_open < params["max_concurrent_ics"]:
            # Per-(profile × symbol) day stats: entry_count feeds the daily_ic_trade_target cap that
            # applies to every profile; last_entry_min additionally feeds the opt-in staggering
            # spacing gate. Scoped to this symbol so each portfolio has its own daily budget.
            todays_entries, last_entry_min = _profile_day_stats(
                name, snapshot["date"], db_path, symbol=symbol
            )
            entered, reason, chosen = evaluate_entry(
                snapshot,
                params,
                still_open,
                account_open_count=symbol_open,
                todays_entry_count=todays_entries,
                last_entry_min=last_entry_min,
            )
            if entered:
                row = synthetic_entry_fill(snapshot, name, chosen, params, execution_mode)
                save_result = _save_trade(row, db_path)
                # A fill that did not persist is NOT a fill. This check exists because its absence
                # cost two full sessions: on 2026-07-30/31 the loop logged 186 fills while the
                # INSERT was failing on five columns the live paper DB had never been migrated to
                # have (the migration only runs from `db.py init_db`, which nothing calls
                # automatically). `save_result` was recorded into the log and never inspected, so
                # every one of those reads as "filled" in the iteration log with no row behind it.
                # Silent data loss is the one failure mode a paper study cannot absorb.
                if save_result.get("ok") is False:
                    actions.append(
                        {
                            "entry": "save_failed",
                            "ic_order_id": row["ic_order_id"],
                            "net_credit": row["net_credit"],
                            "error": save_result.get("error"),
                        }
                    )
                else:
                    actions.append(
                        {
                            "entry": "filled",
                            "ic_order_id": row["ic_order_id"],
                            "net_credit": row["net_credit"],
                            "save_result": save_result,
                        }
                    )
                # Recorded only on the persisted path: a fill that did not save is not a fill, and
                # the attempts ledger must not claim one the trade ledger has no row for.
                _record_entry_attempt(
                    db_path,
                    snapshot=snapshot,
                    profile=name,
                    symbol=symbol,
                    reason=reason,
                    entered=save_result.get("ok") is not False,
                    chosen=chosen,
                    ic_order_id=row["ic_order_id"],
                )
            else:
                actions.append({"entry": "skipped", "reason": reason})
                # The cadence gate returns a bare reason, so the seconds still to wait are
                # reconstructed here where both the clock and the last fill are in hand. Recorded
                # because the DISTRIBUTION of that wait is the measured cost of the current
                # spacing -- the only honest input to changing it -- and because the console's
                # arm rail counts down from it rather than from a config value it cannot see.
                waiting = None
                if reason == "entry_cadence_wait" and last_entry_min is not None:
                    now_min = _time_to_minutes(snapshot["now_et"])
                    if now_min is not None:
                        spacing = params.get("min_seconds_between_entries", 0) or 0
                        waiting = max(spacing - (now_min - last_entry_min) * 60, 0)
                _record_entry_attempt(
                    db_path,
                    snapshot=snapshot,
                    profile=name,
                    symbol=symbol,
                    reason=reason,
                    entered=False,
                    chosen=chosen,
                    seconds_until_cadence_clear=waiting,
                )
        else:
            actions.append({"entry": "skipped", "reason": "max_concurrent_ics_reached"})
            _record_entry_attempt(
                db_path,
                snapshot=snapshot,
                profile=name,
                symbol=symbol,
                reason="max_concurrent_ics_reached",
                entered=False,
            )

        results[name] = actions

    if evaluate_entries:
        _log_arm_divergence(snapshot, results, db_path)
    return {"ok": True, "symbol": symbol, "results": results}


# Profile-name prefixes whose arms form a controlled study, and whose divergence is therefore
# worth recording. Generalized from a bare "width-" literal on 2026-08-01 when the GEX study was
# added -- an arm family with no divergence log loses the study's most informative datum, because a
# refused entry is an OUTCOME, not missing data, and the iteration log condenses skipped profiles.
# "width-" came back out on 2026-08-05 when the wing-width study was retired; add a prefix here when
# a new arm family is introduced, or its divergences go unrecorded.
STUDY_ARM_PREFIXES = ("gex-",)


def _log_arm_divergence(snapshot: dict, results: dict, db_path: str) -> None:
    """A study's counterfactual: when one arm entered this tick and a sibling arm
    did not, record WHO sat out and WHY (floor / overlap / spacing ...). The iteration log condenses
    skipped profiles, so without this the divergence -- the study's most informative datum, per the
    flies fly_decisions lesson -- would be unrecoverable. Only divergent ticks are written (a tick
    where every arm entered, or every arm skipped, records nothing), so volume stays small.
    Best-effort: a logging hiccup must never disturb the engine.

    The row's `action` stays the literal 'width_arm_divergence' even though the wing-width study is
    retired and these rows now come from the GEX arms. It was never width-specific in practice (the
    GEX arms have written under it since 2026-08-01), and renaming it would split one series across
    two action names -- making the existing rows harder to query for no gain."""
    arms = {n: a for n, a in results.items() if n.startswith(STUDY_ARM_PREFIXES)}
    if not arms:
        return
    entered = [n for n, acts in arms.items() if any(x.get("entry") == "filled" for x in acts)]
    skipped = {
        n: next((x.get("reason") for x in acts if x.get("entry") == "skipped"), "unknown")
        for n, acts in arms.items()
        if not any(x.get("entry") == "filled" for x in acts)
    }
    if not entered or not skipped:
        return
    try:
        import sqlite3 as _sq

        now = str(_now_et())
        conn = _meic_db.tune_scratch(_sq.connect(db_path))
        for arm, reason in sorted(skipped.items()):
            conn.execute(
                "INSERT INTO loop_log (loop_time, loop_date, symbol, action, reasoning, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    now,
                    snapshot["date"],
                    snapshot["symbol"],
                    "width_arm_divergence",
                    f"{arm} skipped ({reason}) while {','.join(sorted(entered))} entered",
                    now,
                ),
            )
        conn.commit()
        conn.close()
    except Exception:
        pass


def _max_cost_updates(trade: dict, decision: dict) -> dict:
    """Running maximum cost-to-close per side, as {column: value} — empty when nothing set a new high.

    Written only on a NEW high on purpose: every `_update_trade` is a db.py subprocess, and `hold` was
    previously a no-op DB-wise, so writing each iteration would add a spawn per open IC per tick. The
    maximum is monotone, so writes taper off once a side peaks.

    This is what makes an alternative stop threshold answerable later: it records how far each side
    actually ran, which no stored field captured before.
    """
    out = {}
    for side in ("put", "call"):
        cost_now = decision.get(f"{side}_cost_now")
        if cost_now is None:
            continue
        prior = trade.get(f"{side}_max_cost")
        if prior is None or cost_now > prior:
            out[f"{side}_max_cost"] = cost_now
    return out


def _touch_updates(decision: dict) -> dict:
    """Extract the per-side excursion instrumentation (evaluate_open_trade's _first_touch_updates
    and _mae_updates) from a decision dict for folding into whichever DB write this iteration
    makes. First-touch is present only on the tick a side first crosses its strike (write-once);
    the MAE keys are present on any tick that worsened the excursion. Empty on every other tick,
    same monotone-write shape as _max_cost_updates above."""
    keys = (
        "put_touch_time",
        "put_touch_spot",
        "call_touch_time",
        "call_touch_spot",
        "put_mae_spot",
        "put_mae_time",
        "call_mae_spot",
        "call_mae_time",
    )
    return {k: decision[k] for k in keys if k in decision}


def _blowout_updates(trade: dict, decision: dict, now: str, db_path: str) -> dict:
    """The blown-out quote's reference for the row, and the count of stops it held (#2170), with one
    `loop_log` row per held side (best effort, like `_log_arm_divergence`). Empty with the rule off."""
    out = {}
    if decision.get("stop_quote_ref"):
        out["stop_quote_ref"] = decision["stop_quote_ref"]
    held = decision.get("stop_skipped") or []
    if not held:
        return out
    out["stop_skips"] = int(trade.get("stop_skips") or 0) + 1
    out["last_stop_skip_at"] = now
    try:
        import sqlite3 as _sq

        conn = _meic_db.tune_scratch(_sq.connect(db_path))
        for side in held:
            conn.execute(
                "INSERT INTO loop_log (loop_time, loop_date, symbol, action, reasoning, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    now,
                    trade.get("trade_date"),
                    trade.get("symbol"),
                    "stop_skipped_quote_blowout",
                    f"{trade['ic_order_id']} {side} stop held: a leg's quote blew out",
                    now,
                ),
            )
        conn.commit()
        conn.close()
    except Exception:
        pass
    return out


def _row_quantity(trade: dict) -> int:
    """The contracts a row holds (`quantity`; 1 when unset, as on rows from before it was read)."""
    try:
        return max(1, int(trade.get("quantity") or 1))
    except (TypeError, ValueError):
        return 1


def _exit_slippage_update(trade: dict, decision: dict) -> dict:
    """Accumulate this exit's modeled slippage dollars onto the row's running total.
    Empty when the decision priced nothing (hold/expire — settlement crosses no spread)."""
    add = (decision.get("put_exit_slippage") or 0) + (decision.get("call_exit_slippage") or 0)
    add *= _row_quantity(trade)  # the decision prices one contract; the row holds `quantity`
    if add <= 0:
        return {}
    return {"slippage_dollars": round(float(trade.get("slippage_dollars") or 0) + add, 4)}


def _apply_exit_decision(trade: dict, decision: dict, symbol: str, db_path: str) -> None:
    action = decision["action"]
    now = str(_now_et())
    ic_order_id = trade["ic_order_id"]
    # Whole-position dollars: x100 per contract, x the row's quantity (2026-10-12). Every paper row
    # is quantity 1, so this is the x100 it always was there; a live row records the quantity its
    # order carried, and its P&L and close fees follow it.
    qty = _row_quantity(trade)
    mult = 100 * qty

    # Folded together and spread into every branch below: the running per-side cost-to-close
    # high-water mark, and any first-touch instrumentation this iteration set (see
    # _first_touch_updates) — both are "carried on whatever write this tick already makes" data,
    # never their own separate _update_trade call.
    carryover_updates = {
        **_max_cost_updates(trade, decision),
        **_touch_updates(decision),
        **_blowout_updates(trade, decision, now, db_path),
    }

    if action == "hold":
        updates = dict(carryover_updates)
        if decision.get("reason") == "quotes_unavailable":
            # Feed-quality accounting: count the iterations this trade went unmarked so a
            # stalled streamer is distinguishable from a quiet market in ic_trades itself
            # (the flies fly_snapshots lesson, applied to the open-trade path).
            #
            # Written every tick on purpose, not tapered like _max_cost_updates: paper_loop is
            # stateless between --once invocations, so a write skipped here is a tick silently
            # lost from the count, not merely a deferred write -- the audit signal this exists
            # for would be the thing paying for the taper. This was worth tapering when each
            # write was a `python -m cherrypick.meic.db` subprocess (~0.11s); since _db() moved
            # to the in-process dispatch (db.call(), ~1.5ms/write), the cost this was guarding
            # against is gone, so the taper isn't -- see docs/paper-experiments.md.
            updates["unmarked_iterations"] = int(trade.get("unmarked_iterations") or 0) + 1
            updates["last_unmarked_at"] = now
        if updates:
            _update_trade(ic_order_id, updates, db_path)
        return

    if action == "expire":
        # Cash-settled 'left to expire': settle each still-open side at its intrinsic value
        # (already capped at the wing width), and pay $5 per ITM strike among the sides still held
        # -- see `expire_fees`. A price-less decision (a hand-built one) charges nothing rather than
        # guessing; `evaluate_open_trade` never settles without a price.
        existing_pnl = trade.get("pnl") or 0
        itm_strikes = settlement_itm_strikes(
            trade.get("put_strike"),
            trade.get("call_strike"),
            trade.get("wing_width"),
            decision.get("settle_underlying"),
            put_open=bool(decision["put_open"]),
            call_open=bool(decision["call_open"]),
            put_wing=trade.get("put_wing"),
            call_wing=trade.get("call_wing"),
        )
        settlement_fee = expire_fees(itm_strikes or 0)
        delta_pnl = 0
        if decision["put_open"]:
            put_pnl = round((trade["put_credit"] - decision["put_exit_price"]) * mult, 2)
            delta_pnl += put_pnl
            _db(
                [
                    "record_leg_exit",
                    "--ic_order_id",
                    ic_order_id,
                    "--side",
                    "put",
                    "--status",
                    "expired",
                    "--exit_time",
                    now,
                    "--exit_reason",
                    "expired_settlement",
                    "--exit_price",
                    str(decision["put_exit_price"]),
                    "--pnl",
                    str(put_pnl),
                ],
                db_path,
            )
        if decision["call_open"]:
            call_pnl = round((trade["call_credit"] - decision["call_exit_price"]) * mult, 2)
            delta_pnl += call_pnl
            _db(
                [
                    "record_leg_exit",
                    "--ic_order_id",
                    ic_order_id,
                    "--side",
                    "call",
                    "--status",
                    "expired",
                    "--exit_time",
                    now,
                    "--exit_reason",
                    "expired_settlement",
                    "--exit_price",
                    str(decision["call_exit_price"]),
                    "--pnl",
                    str(call_pnl),
                ],
                db_path,
            )
        # If a side was already stopped intraday, the IC ends as 'stopped' (not 'expired') so stop
        # vs. expiry stays distinguishable at the IC level; a clean both-sides-expire is 'expired'.
        was_stopped = trade.get("put_stop_cost") is not None or trade.get("call_stop_cost") is not None
        _update_trade(
            ic_order_id,
            {
                "status": "stopped" if was_stopped else "expired",
                "exit_time": now,
                "exit_reason": "stopped+expired_settlement" if was_stopped else "expired_settlement",
                "pnl": existing_pnl + delta_pnl,
                "fees": (trade.get("fees") or 0) + settlement_fee,
                # The part of `fees` that is settlement, beside the total. Unknown (dropped, so NULL)
                # when there was no price to count ITM strikes against -- not a charged zero.
                "settlement_fees": None if itm_strikes is None else settlement_fee,
                # Recorded for BOTH sides, including any already stopped — this is the counterfactual.
                # For a stopped side, settle_value < its stop cost means the stop paid more than holding
                # would have, which is the question the stop-rule debate actually turns on.
                # `.get` because callers may hand-build an exit decision (tests, and any future caller
                # that isn't evaluate_open_trade); a decision without these records NULL rather than
                # failing the settlement that carries the actual P&L.
                "put_settle_value": decision.get("put_settle_value"),
                "call_settle_value": decision.get("call_settle_value"),
                "settle_underlying": decision.get("settle_underlying"),
                **carryover_updates,
            },
            db_path,
        )
        return

    if action in ("stop_call", "stop_put", "stop_both"):
        fee = close_fees_one_side(symbol, qty) if action != "stop_both" else close_fees_full_ic(symbol, qty)
        # `carryover_updates` folded in here so the peak isn't lost on the iteration that exits — the stop
        # cost IS the running max at that moment, and it's the datum the counterfactual compares against.
        updates = {
            "fees": (trade.get("fees") or 0) + fee,
            **carryover_updates,
            **_exit_slippage_update(trade, decision),
        }
        if action in ("stop_call", "stop_both"):
            call_pnl = round((trade["call_credit"] - decision["call_exit_price"]) * mult, 2)
            updates["call_stop_cost"] = decision["call_exit_price"]
            _db(
                [
                    "record_leg_exit",
                    "--ic_order_id",
                    ic_order_id,
                    "--side",
                    "call",
                    "--status",
                    "stopped",
                    "--exit_time",
                    now,
                    "--exit_reason",
                    "per_side_stop",
                    "--exit_price",
                    str(decision["call_exit_price"]),
                    "--pnl",
                    str(call_pnl),
                ],
                db_path,
            )
        if action in ("stop_put", "stop_both"):
            put_pnl = round((trade["put_credit"] - decision["put_exit_price"]) * mult, 2)
            updates["put_stop_cost"] = decision["put_exit_price"]
            _db(
                [
                    "record_leg_exit",
                    "--ic_order_id",
                    ic_order_id,
                    "--side",
                    "put",
                    "--status",
                    "stopped",
                    "--exit_time",
                    now,
                    "--exit_reason",
                    "per_side_stop",
                    "--exit_price",
                    str(decision["put_exit_price"]),
                    "--pnl",
                    str(put_pnl),
                ],
                db_path,
            )
        updates["status"] = "stopped" if action == "stop_both" else "partial"
        if action == "stop_both":
            # Both sides closed in this tick, so the condor is done now: it leaves the open-trades query
            # and never reaches the settlement that stamps a sequential double stop's exit. Without its
            # exit time every closed-trade reader drops it, and its whole loss reads as zero.
            updates.update(exit_time=now, exit_reason="per_side_stop")
        _update_trade(ic_order_id, updates, db_path)
        # Accumulate realized pnl for stopped legs; final pnl reconciled when the other
        # side (if any) later resolves via force_close or a subsequent stop.
        existing_pnl = trade.get("pnl") or 0
        delta_pnl = 0
        if action in ("stop_call", "stop_both"):
            delta_pnl += round((trade["call_credit"] - decision["call_exit_price"]) * mult, 2)
        if action in ("stop_put", "stop_both"):
            delta_pnl += round((trade["put_credit"] - decision["put_exit_price"]) * mult, 2)
        _update_trade(ic_order_id, {"pnl": existing_pnl + delta_pnl}, db_path)
        return

    if action == "force_close":
        fee = (
            close_fees_full_ic(symbol, qty)
            if (decision["put_open"] and decision["call_open"])
            else close_fees_one_side(symbol, qty)
        )
        reason = decision.get("reason") or "force_close_eod"
        existing_pnl = trade.get("pnl") or 0
        delta_pnl = 0
        if decision["put_open"]:
            put_pnl = round((trade["put_credit"] - decision["put_exit_price"]) * mult, 2)
            delta_pnl += put_pnl
            _db(
                [
                    "record_leg_exit",
                    "--ic_order_id",
                    ic_order_id,
                    "--side",
                    "put",
                    "--status",
                    "force_closed",
                    "--exit_time",
                    now,
                    "--exit_reason",
                    reason,
                    "--exit_price",
                    str(decision["put_exit_price"]),
                    "--pnl",
                    str(put_pnl),
                ],
                db_path,
            )
        if decision["call_open"]:
            call_pnl = round((trade["call_credit"] - decision["call_exit_price"]) * mult, 2)
            delta_pnl += call_pnl
            _db(
                [
                    "record_leg_exit",
                    "--ic_order_id",
                    ic_order_id,
                    "--side",
                    "call",
                    "--status",
                    "force_closed",
                    "--exit_time",
                    now,
                    "--exit_reason",
                    reason,
                    "--exit_price",
                    str(decision["call_exit_price"]),
                    "--pnl",
                    str(call_pnl),
                ],
                db_path,
            )
        # Preserve a prior per-side stop in the IC-level status (stop vs. force-close stays legible).
        was_stopped = trade.get("put_stop_cost") is not None or trade.get("call_stop_cost") is not None
        pin = decision.get("pin_risk_applied")
        _update_trade(
            ic_order_id,
            {
                "status": "stopped" if was_stopped else "force_closed",
                "exit_time": now,
                "exit_reason": (reason + "+prior_stop") if was_stopped else reason,
                "pnl": existing_pnl + delta_pnl,
                "fees": (trade.get("fees") or 0) + fee,
                # NULL when the decision predates the flag or the close wasn't physical -- a missing
                # measurement, never a measured "no pin".
                "pin_risk_applied": None if pin is None else int(bool(pin)),
                # Recorded for BOTH sides, including any already stopped — see evaluate_open_trade's
                # force_close branch for why this is now computed here too, not only on expiry.
                "put_settle_value": decision.get("put_settle_value"),
                "call_settle_value": decision.get("call_settle_value"),
                "settle_underlying": decision.get("settle_underlying"),
                **carryover_updates,
                **_exit_slippage_update(trade, decision),
            },
            db_path,
        )
        return


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(description="MEICAgent paper-trading engine")
    parser.add_argument("--db", default=str(_paths.paper_db_path()))
    sub = parser.add_subparsers(dest="command")

    p_proc = sub.add_parser(
        "process_symbol",
        help="Evaluate all four profiles' exits + entries for one symbol "
        "against a pre-fetched market snapshot",
    )
    p_proc.add_argument("--snapshot", required=True, help="Snapshot JSON (or @path to a file)")
    p_proc.add_argument("--execution_mode", default="paper", choices=["paper", "replay"])
    p_proc.add_argument(
        "--profiles", default=None, help="Comma-separated subset of profiles; omit for all four"
    )

    p_fees = sub.add_parser("fees", help="Compute the tastytrade fee stack for one action")
    p_fees.add_argument("--symbol", required=True)
    p_fees.add_argument("--action", required=True, choices=["open", "close_full", "close_side", "expire"])
    p_fees.add_argument("--quantity", type=int, default=1)

    args = parser.parse_args()

    if args.command == "process_symbol":
        raw = args.snapshot
        if raw.startswith("@"):
            with open(raw[1:]) as f:
                raw = f.read()
        snapshot = json.loads(raw)
        profiles_filter = args.profiles.split(",") if args.profiles else None
        result = process_symbol(snapshot, args.db, args.execution_mode, profiles_filter)
        print(json.dumps(result, default=str))
    elif args.command == "fees":
        fn = {
            "open": open_fees,
            "close_full": close_fees_full_ic,
            "close_side": close_fees_one_side,
            "expire": lambda s, q: expire_fees(),  # per ITM strike: `settlement_itm_strikes`
        }[args.action]
        fee = fn(args.symbol, args.quantity)
        print(json.dumps({"ok": True, "symbol": args.symbol, "action": args.action, "fee": fee}))
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
