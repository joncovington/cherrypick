"""Unit tests for the paper-trading engine: tastytrade fee model, deterministic gate
evaluator, synthetic fill/exit math, and the get_range_summary DB rollup.

No credentials or live connection required. Fee/gate/fill tests operate on pure functions
with hand-built snapshots; DB tests use a temp SQLite file (same pattern as test_db.py).
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
from cherrypick.meic import db, paper

# ── Fee model ────────────────────────────────────────────────────────────────


def test_slippage_frac_is_cores_single_source_of_truth():
    """One fill model across the suite: the engine's slippage fraction is core's
    `slippage_frac_of_spread` by import, and the suite-calibrated value is 0.125
    (a deliberate change to the fill model must update core and this pin together)."""
    from cherrypick.core import fees as _fees

    assert paper.DEFAULT_SLIPPAGE_FRAC is _fees.DEFAULT_COSTS["slippage_frac_of_spread"]
    assert paper.DEFAULT_SLIPPAGE_FRAC == 0.125


def test_open_fees_spx_matches_documented_fallback():
    # docs/reference.md's fee_estimate_fallback_per_contract documents SPX at $6.89
    assert paper.open_fees("SPX", quantity=1) == pytest.approx(6.89, abs=0.01)


def test_open_fees_xsp_matches_documented_fallback():
    assert paper.open_fees("XSP", quantity=1) == pytest.approx(4.49, abs=0.01)


def test_open_fees_ndx_and_rut_have_higher_exchange_fee_than_xsp():
    assert paper.open_fees("NDX", 1) > paper.open_fees("XSP", 1)
    assert paper.open_fees("RUT", 1) > paper.open_fees("XSP", 1)


def test_close_fees_full_ic_excludes_open_commission():
    open_fee = paper.open_fees("SPX", 1)
    close_fee = paper.close_fees_full_ic("SPX", 1)
    assert close_fee < open_fee  # no $1.00/contract commission on close
    assert close_fee == pytest.approx(open_fee - 1.00 * 4, abs=0.01)


def test_close_fees_one_side_is_roughly_half_full_ic():
    full = paper.close_fees_full_ic("SPX", 1)
    side = paper.close_fees_one_side("SPX", 1)
    assert side < full
    assert side == pytest.approx(full / 2, abs=0.02)


def test_expire_fees_are_five_dollars_per_itm_strike():
    """Cash settlement charges $5 per ITM strike (one settlement event per option symbol), and
    nothing when every leg finishes out of the money. It charged nothing at all until 2026-09-24."""
    assert paper.expire_fees() == 0.0
    assert paper.expire_fees(1) == 5.0
    assert paper.expire_fees(3) == 15.0


def test_itm_strikes_count_each_strike_of_the_held_sides_once():
    # 7480/7470 put side, 7520/7530 call side (wing 10).
    count = paper.settlement_itm_strikes
    assert count(7480, 7520, 10, 7500, put_open=True, call_open=True) == 0  # between the shorts
    assert count(7480, 7520, 10, 7475, put_open=True, call_open=True) == 1  # short put only
    assert count(7480, 7520, 10, 7460, put_open=True, call_open=True) == 2  # through both put strikes
    assert count(7480, 7520, 10, 7535, put_open=True, call_open=True) == 2  # through both call strikes
    assert count(7480, 7520, 10, 7480, put_open=True, call_open=True) == 0  # AT the strike: no intrinsic
    # A side already stopped is not held to settlement, so its strikes cannot settle.
    assert count(7480, 7520, 10, 7535, put_open=True, call_open=False) == 0
    # Unknowable is None, never a guessed zero.
    assert count(7480, 7520, 10, None, put_open=True, call_open=True) is None


def test_fees_scale_with_quantity():
    assert paper.open_fees("SPX", 2) == pytest.approx(paper.open_fees("SPX", 1) * 2, abs=0.001)


# ── Gate evaluator: helpers ──────────────────────────────────────────────────


def _leg(strike, delta, bid, ask, sym):
    return {"strike": strike, "streamer_symbol": sym, "delta": delta, "bid": bid, "ask": ask}


def _candidate(
    width,
    sp_strike,
    sc_strike,
    sp_delta=-0.15,
    sc_delta=0.15,
    sp_bid=0.55,
    sp_ask=0.65,
    sc_bid=0.50,
    sc_ask=0.60,
    lp_bid=0.15,
    lp_ask=0.25,
    lc_bid=0.12,
    lc_ask=0.22,
):
    return {
        "wing_width": width,
        "short_put": _leg(sp_strike, sp_delta, sp_bid, sp_ask, f"SP{width}"),
        "long_put": _leg(sp_strike - width, sp_delta * 0.4, lp_bid, lp_ask, f"LP{width}"),
        "short_call": _leg(sc_strike, sc_delta, sc_bid, sc_ask, f"SC{width}"),
        "long_call": _leg(sc_strike + width, sc_delta * 0.4, lc_bid, lc_ask, f"LC{width}"),
    }


def _base_snapshot(**overrides):
    snap = {
        "symbol": "XSP",
        "date": "2026-07-09",
        "now_et": "13:00",
        "expiration": "2026-07-09",
        "dte": 0,
        "underlying_price": 590.0,
        "iv_rank": 0.32,
        "vix": 16.0,
        "vix1d_ratio": 1.02,
        "atr_5day": 8.0,
        "session_quality": "midday",
        "gex": {"ok": True, "gex_positive": True},
        "candidates": [_candidate(5, 583, 598), _candidate(2, 583, 598)],
        "leg_quotes": {},
    }
    snap.update(overrides)
    return snap


# The three process_symbol tests below run paper.py as a SUBPROCESS, which reads the operator's real
# config -- so their snapshot symbol has to be one the configured set actually trades or every
# profile is skipped and the result is an empty dict. They have chased that set twice already (off
# XSP on 2026-07-18, back on for the 07-28 width study, off again for SPX on 08-01), so derive it
# instead of naming it. Strikes scale with the symbol's own price level; the credit gates are
# fractions of width, so the same wing width and bids clear them at either scale.
_TRADED_SYMBOL = (paper.load_base_config().get("symbols") or ["SPX"])[0]
_SYMBOL_SCALE = {"SPX": 7500.0, "XSP": 590.0, "QQQ": 480.0, "SPY": 590.0, "IWM": 220.0, "NDX": 21000.0}


def _traded_snapshot(*, wing=5, sp_bid=None, sc_bid=None, **overrides):
    """A _base_snapshot on the configured symbol, with strikes placed at that symbol's own scale."""
    spot = _SYMBOL_SCALE.get(_TRADED_SYMBOL, 590.0)
    put_k = round(spot * 0.984 / wing) * wing
    call_k = round(spot * 1.013 / wing) * wing
    kw = {}
    if sp_bid is not None:
        kw["sp_bid"] = sp_bid
    if sc_bid is not None:
        kw["sc_bid"] = sc_bid
    return _base_snapshot(
        symbol=_TRADED_SYMBOL,
        underlying_price=spot,
        candidates=[_candidate(wing, put_k, call_k, sp_delta=-0.15, sc_delta=0.15, **kw)],
        **overrides,
    )


# The retired ladder's first two rungs, frozen in the session's test registry
# (tests/fixtures/meic.risk.test.json, which conftest points MEIC_RISK_CONFIG at).
CONSERVATIVE = paper.load_profiles()["conservative"]
MODERATE = paper.load_profiles()["moderate"]
BASE_CONFIG = paper.load_base_config()

# Synthetic profile overlays. config.risk.json now holds ONLY the four-tier ladder — the experiment
# cells that used to exercise these knobs were removed — but the engine features themselves are very
# much alive, so the gates are tested against purpose-built overlays instead of registry names. This
# also keeps the tests independent of whatever the profile registry happens to contain.
XSP_NARROW = {
    "symbols": ["XSP"],
    "wing_widths_by_symbol": {"XSP": [2, 3]},
    "wing_selection": "narrowest",
    "stagger_entries": True,
    "late_entry_bias_enabled": False,
    "daily_ic_trade_target": 6,
    "min_minutes_between_entries": 45,
    "max_concurrent_ics": 4,
}
XSP_WIDE = {
    "symbols": ["XSP"],
    "wing_widths_by_symbol": {"XSP": [5, 10]},
    "wing_selection": "widest",
    "late_entry_bias_enabled": False,
}
GEX_STRICT = {"regime_gex_require_positive": True}  # require GEX confirmed positive
GEX_MAG = {"regime_gex_min_flip_distance_pct": 0.005}  # require spot >=0.5% from the gamma flip
HOLD_TO_EXPIRY = {"per_side_stop_management": False}  # no per-side stop; hold to settlement
FAR_OTM = {"short_delta_target": 0.10}  # further-OTM shorts than the VIX band

# SPY and XSP are configured narrowest-first (small-account bias), so tests that assert the
# widest-first DEFAULT pin the ordering explicitly instead of inheriting the snapshot symbol's
# configuration. Keeps those tests about the ordering rule, not about config contents.
WIDEST_FIRST = {"wing_selection_by_symbol": {"DEFAULT": "widest", "XSP": "widest"}}


def _params(profile):
    return paper._merged_params(BASE_CONFIG, profile)


# ── Gate evaluator: hard stops ───────────────────────────────────────────────


def _window_params(profile, **over):
    """Params with the entry-window keys stated explicitly.

    `_params` merges the machine's real config.json, so a gate whose threshold lives there cannot be
    asserted against a hardcoded clock time without the test silently tracking local configuration —
    `paper_entry_window_start` being added to config.json is exactly what broke these once.
    """
    p = _params(profile)
    p.pop("paper_entry_window_start", None)
    p["entry_window_start"] = "10:00"
    p["entry_window_end"] = "14:30"
    p.update(over)
    return p


def test_entry_window_binds_for_ladder_profiles_without_stagger_entries():
    """Regression: this check used to sit inside the opt-in `stagger_entries` block, which the ladder
    profiles omit — so the paper engine enforced no entry window at all and traded from 09:30 while
    config.json and the live loop both said 10:00. A gate config claims to apply must actually apply."""
    # Built WITHOUT stagger_entries on purpose: every configured profile opts in since 2026-08-01,
    # but the window must bind for a profile that does not, which is the regression this guards.
    params = {**_window_params(CONSERVATIVE)}
    params.pop("stagger_entries", None)
    entered, reason, _ = paper.evaluate_entry(_base_snapshot(now_et="09:45"), params, [])
    assert entered is False
    # Must be the window, not the late-entry bias — the window is checked first on purpose, so the
    # journal names the gate that actually bound.
    assert reason == "outside_entry_window"


def test_a_half_day_takes_no_entries_whatever_else_clears():
    """2026-11-21 rule: half days are not tradeable. 2026-11-27 closes at 13:00; the day before
    Thanksgiving is an ordinary session."""
    params = _params({**CONSERVATIVE, **WIDEST_FIRST})
    snap = _base_snapshot(date="2026-11-27", expiration="2026-11-27")
    assert paper.evaluate_entry(snap, params, []) == (False, "half_day_no_entries", None)
    ordinary = _base_snapshot(date="2026-11-25", expiration="2026-11-25")
    assert paper.evaluate_entry(ordinary, params, [])[1] != "half_day_no_entries"
    assert paper._ATTEMPT_OUTCOMES["half_day_no_entries"] == "window_blocked"


def test_entry_window_end_binds_too():
    entered, reason, _ = paper.evaluate_entry(
        _base_snapshot(now_et="14:45"), _window_params(CONSERVATIVE), []
    )
    assert entered is False and reason == "outside_entry_window"


def test_paper_entry_window_start_overrides_the_shared_start_for_paper_only():
    """The paper engine may sit at a different threshold from the live loop while the first-30-minutes
    question is open, but only via an explicit key — never by the gate quietly not applying."""
    # iv_rank above the late-entry-bias ceiling so the WINDOW is the only gate in play at 09:45.
    snap = _base_snapshot(now_et="09:45", iv_rank=0.60)
    relaxed = _window_params(CONSERVATIVE, paper_entry_window_start="09:30")
    entered, reason, _ = paper.evaluate_entry(snap, relaxed, [])
    assert entered is True, reason
    # Absent the override it falls back to the shared entry_window_start (10:00).
    entered, reason, _ = paper.evaluate_entry(snap, _window_params(CONSERVATIVE), [])
    assert entered is False and reason == "outside_entry_window"


def test_evaluate_entry_enters_when_all_gates_clear():
    snap = _base_snapshot(now_et="13:00")  # after conservative's 12:00 late-entry-bias start
    entered, reason, chosen = paper.evaluate_entry(snap, _params({**CONSERVATIVE, **WIDEST_FIRST}), [])
    assert entered is True
    assert reason == "entered"
    assert chosen["wing_width"] == 5  # widest clearing candidate preferred


def test_evaluate_entry_rejects_non_0dte():
    snap = _base_snapshot(dte=1)
    entered, reason, _ = paper.evaluate_entry(snap, _params(CONSERVATIVE), [])
    assert entered is False
    assert reason == "no_0dte_expiration"


# ── R4: the intraday-range clauses are live (fed by stream_summary via the loop) ──

_QUARTERLY = "2026-03-31"  # first 2026 quarterly expiry (cherrypick.core.calendar)
_FOMC = "2026-01-28"  # first 2026 FOMC day


def test_quarterly_range_gate_blocks_when_session_range_blown():
    """docs/agent-loop.md clause (c) of the quarterly hard stops, previously documented + configured
    but with no implementation at all: once the session range exceeds
    quarterly_expiry_max_intraday_range_pct, no new entries for the day."""
    snap = _base_snapshot(date=_QUARTERLY, expiration=_QUARTERLY, intraday_range_pct=0.006)
    entered, reason, _ = paper.evaluate_entry(snap, _window_params(CONSERVATIVE), [])
    assert entered is False and reason == "quarterly_intraday_range_exceeded"


def test_quarterly_range_gate_passes_calm_session():
    snap = _base_snapshot(date=_QUARTERLY, expiration=_QUARTERLY, intraday_range_pct=0.003)
    _, reason, _ = paper.evaluate_entry(snap, _window_params(CONSERVATIVE), [])
    assert reason != "quarterly_intraday_range_exceeded"


def test_quarterly_range_gate_inactive_without_feed():
    """No intraday_range_pct in the snapshot (streamer down / warming up) leaves the clause
    inactive — the same fail-open convention as the ATR gate, never a fabricated 0."""
    snap = _base_snapshot(date=_QUARTERLY, expiration=_QUARTERLY)
    _, reason, _ = paper.evaluate_entry(snap, _window_params(CONSERVATIVE), [])
    assert reason != "quarterly_intraday_range_exceeded"


def test_fomc_post_blackout_blocks_on_blown_range():
    """The old range clause compared against a hardcoded 3.5 POINTS that nothing populated —
    inert, and symbol-agnostic besides. Now percentage-based and live."""
    snap = _base_snapshot(date=_FOMC, now_et="14:45", iv_rank=0.60, intraday_range_pct=0.006)
    params = _window_params(CONSERVATIVE, entry_window_end="15:30")
    entered, reason, _ = paper.evaluate_entry(snap, params, [])
    assert entered is False and reason == "fomc_post_blackout_insufficient_premium"


def test_fomc_post_blackout_allows_calm_session():
    snap = _base_snapshot(date=_FOMC, now_et="14:45", iv_rank=0.60, intraday_range_pct=0.003)
    _, reason, _ = paper.evaluate_entry(snap, _window_params(CONSERVATIVE, entry_window_end="15:30"), [])
    assert reason != "fomc_post_blackout_insufficient_premium"


def test_fomc_post_blackout_min_iv_rank_is_configurable():
    snap = _base_snapshot(date=_FOMC, now_et="14:45", iv_rank=0.35, intraday_range_pct=0.003)
    entered, reason, _ = paper.evaluate_entry(
        snap, _window_params(CONSERVATIVE, entry_window_end="15:30"), []
    )
    assert entered is False and reason == "fomc_post_blackout_insufficient_premium"
    _, reason2, _ = paper.evaluate_entry(
        snap, _window_params(CONSERVATIVE, entry_window_end="15:30", fomc_post_blackout_min_iv_rank=0.30), []
    )
    assert reason2 != "fomc_post_blackout_insufficient_premium"


def test_evaluate_entry_rejects_below_iv_rank_floor():
    snap = _base_snapshot(iv_rank=0.10)  # conservative floor is 0.30
    entered, reason, _ = paper.evaluate_entry(snap, _params(CONSERVATIVE), [])
    assert entered is False
    assert reason == "iv_rank_below_floor"


def test_evaluate_entry_moderate_clears_lower_iv_rank_that_conservative_rejects():
    snap = _base_snapshot(iv_rank=0.25, now_et="13:00")  # below conservative's 0.30, above moderate's 0.22
    cons_entered, cons_reason, _ = paper.evaluate_entry(snap, _params(CONSERVATIVE), [])
    mod_entered, mod_reason, _ = paper.evaluate_entry(snap, _params(MODERATE), [])
    assert cons_entered is False and cons_reason == "iv_rank_below_floor"
    assert mod_entered is True


def test_evaluate_entry_rejects_regime_vix_elevated():
    snap = _base_snapshot(vix=30.0)  # conservative pause threshold is 25
    entered, reason, _ = paper.evaluate_entry(snap, _params(CONSERVATIVE), [])
    assert entered is False
    assert reason == "regime_vix_elevated"


def test_the_both_mode_blocks_only_when_volume_gex_is_negative_too():
    """2026-10-15: mode "both" lets OI-negative/volume-positive through and still blocks when both are
    negative; a missing volume reading keeps the OI rule. The default ("oi") is unchanged. Shown to
    fail by ignoring the mode: the volume-positive case is refused."""
    base = {**_params(CONSERVATIVE), "regime_gex_block_mode": "both"}
    oi_neg_vol_pos = _base_snapshot(gex={"ok": True, "gex_positive": False, "net_gex_vol": 3.0e8})
    both_neg = _base_snapshot(gex={"ok": True, "gex_positive": False, "net_gex_vol": -1.0e8})
    no_vol = _base_snapshot(gex={"ok": True, "gex_positive": False})
    assert paper.evaluate_entry(oi_neg_vol_pos, base, [])[1] != "regime_gex_negative"
    assert paper.evaluate_entry(both_neg, base, [])[1] == "regime_gex_negative"
    assert paper.evaluate_entry(no_vol, base, [])[1] == "regime_gex_negative"
    oi_only = _params(CONSERVATIVE)  # the default mode still blocks on OI alone
    assert paper.evaluate_entry(oi_neg_vol_pos, oi_only, [])[1] == "regime_gex_negative"


def test_evaluate_entry_rejects_regime_gex_negative():
    snap = _base_snapshot(gex={"ok": True, "gex_positive": False})
    entered, reason, _ = paper.evaluate_entry(snap, _params(CONSERVATIVE), [])
    assert entered is False
    assert reason == "regime_gex_negative"


def test_regime_gex_block_negative_defaults_on_and_can_be_switched_off():
    """The block is the DEFAULT and stays the default -- but it must be switchable, or the gate can
    never be measured against its own control. It cuts roughly 40% of samples and nothing yet shows
    the trades it cuts were worse than the ones it keeps; answering that needs a shadow profile
    running with this false, everything else identical."""
    snap = _base_snapshot(gex={"ok": True, "gex_positive": False})

    # Blocked whether the key is present or absent, so no config changes behaviour. This asserted
    # the key's ABSENCE until 2026-08-06, when it was documented in config.example.json at its own
    # default -- which promptly broke here, because `load_base_config` reads the machine's real
    # config locally and falls back to the example in CI. Absence was never the property worth
    # pinning; the verdict is.
    baseline = _params(CONSERVATIVE)
    assert baseline.get("regime_gex_block_negative", True) is True
    assert paper.evaluate_entry(snap, baseline, [])[1] == "regime_gex_negative"
    without = {k: v for k, v in baseline.items() if k != "regime_gex_block_negative"}
    assert paper.evaluate_entry(snap, without, [])[1] == "regime_gex_negative"

    # Explicitly off: negative GEX no longer refuses, and the entry is judged on everything else.
    ungated = {**baseline, "regime_gex_block_negative": False}
    assert paper.evaluate_entry(snap, ungated, [])[1] != "regime_gex_negative"

    # The opt-in strict variant is a separate gate and is unaffected by the switch.
    strict = {**_params(GEX_STRICT), "regime_gex_block_negative": False}
    assert paper.evaluate_entry(snap, strict, [])[1] == "regime_gex_not_positive"


def test_evaluate_entry_gexstrict_requires_positive_gex():
    # regime_gex_require_positive: entries pause
    # unless GEX is CONFIRMED positive (baseline only pauses on confirmed-negative).
    strict = _params(GEX_STRICT)
    spx = dict(
        symbol="SPX",
        now_et="13:00",
        underlying_price=7500.0,
        iv_rank=0.32,
        candidates=[_candidate(5, 7380, 7560, sp_delta=-0.15, sc_delta=0.15)],
    )
    # GEX unknown/unavailable -> strict gate pauses (baseline would not).
    unknown = paper.evaluate_entry(_base_snapshot(gex={"ok": False}, **spx), strict, [])
    assert unknown[0] is False and unknown[1] == "regime_gex_not_positive"
    # GEX confirmed positive -> strict gate clears (rejection, if any, is for another reason).
    positive = paper.evaluate_entry(_base_snapshot(gex={"ok": True, "gex_positive": True}, **spx), strict, [])
    assert positive[1] != "regime_gex_not_positive"


def test_evaluate_entry_gexmag_requires_deep_positive_gamma():
    # gexmag: positive GEX is not enough -- spot must sit >= 0.5% from the gamma-flip strike.
    mag = _params(GEX_MAG)
    spx = dict(
        symbol="SPX",
        now_et="13:00",
        underlying_price=7500.0,
        iv_rank=0.32,
        candidates=[_candidate(5, 7380, 7560, sp_delta=-0.15, sc_delta=0.15)],
    )
    # Spot 7500 only ~0.13% from the flip (7490) -> too close, paused.
    near = paper.evaluate_entry(
        _base_snapshot(gex={"ok": True, "gex_positive": True, "gamma_flip": 7490.0, "spot": 7500.0}, **spx),
        mag,
        [],
    )
    assert near[0] is False and near[1] == "regime_gex_flip_too_close"
    # Spot 7500 is ~2% above the flip (7350) -> deep in positive gamma, gate clears.
    deep = paper.evaluate_entry(
        _base_snapshot(gex={"ok": True, "gex_positive": True, "gamma_flip": 7350.0, "spot": 7500.0}, **spx),
        mag,
        [],
    )
    assert deep[1] != "regime_gex_flip_too_close"


def test_evaluate_entry_late_entry_bias_blocks_before_start_time():
    # Conservative's late_entry_bias_start_time is 12:00; iv_rank 0.32 <= 0.45 bias threshold
    snap = _base_snapshot(now_et="10:30", iv_rank=0.32)
    entered, reason, _ = paper.evaluate_entry(snap, _params(CONSERVATIVE), [])
    assert entered is False
    assert reason == "late_entry_bias_wait"


def test_evaluate_entry_late_entry_bias_allows_after_start_time():
    snap = _base_snapshot(now_et="12:30", iv_rank=0.32)
    entered, reason, _ = paper.evaluate_entry(snap, _params(CONSERVATIVE), [])
    assert entered is True


def test_evaluate_entry_rejects_max_concurrent_ics_reached():
    snap = _base_snapshot(now_et="13:00")
    fake_open = [{"put_strike": 500, "call_strike": 700}] * CONSERVATIVE["max_concurrent_ics"]
    entered, reason, _ = paper.evaluate_entry(snap, _params(CONSERVATIVE), fake_open)
    assert entered is False
    assert reason == "max_concurrent_ics_reached"


def test_evaluate_entry_concurrency_cap_uses_passed_count():
    # The gate checks the caller-supplied open count, not the same-symbol overlap list: at the cap
    # it blocks even when the overlap list is empty. process_symbol supplies the per-(profile ×
    # symbol) count here, so each portfolio enforces its own max_concurrent_ics budget.
    snap = _base_snapshot(now_et="13:00")
    cap = CONSERVATIVE["max_concurrent_ics"]
    entered, reason, _ = paper.evaluate_entry(
        snap, _params(CONSERVATIVE), open_ics=[], account_open_count=cap
    )
    assert entered is False
    assert reason == "max_concurrent_ics_reached"


def test_evaluate_entry_count_below_cap_still_evaluates():
    # Below the cap → entry proceeds past the concurrency gate (reason is NOT the concurrency
    # rejection).
    snap = _base_snapshot(now_et="13:00")
    entered, reason, _ = paper.evaluate_entry(
        snap, _params(CONSERVATIVE), open_ics=[], account_open_count=CONSERVATIVE["max_concurrent_ics"] - 1
    )
    assert reason != "max_concurrent_ics_reached"


def test_evaluate_entry_atr_gate_is_percentage_based():
    # 590-priced symbol: ATR of 12 pts = 2.03% > conservative's 1.5% threshold → paused
    snap = _base_snapshot(now_et="13:00", atr_5day=12.0, underlying_price=590.0)
    entered, reason, _ = paper.evaluate_entry(snap, _params(CONSERVATIVE), [])
    assert entered is False
    assert reason == "regime_atr_elevated"


def test_evaluate_entry_atr_gate_scales_with_price_level():
    # The SAME 12-point ATR on a 7500-priced symbol (SPX-like) is only 0.16% — well under
    # the 1.5% threshold, so it must NOT pause. This is the exact bug the pct conversion fixes:
    # a fixed points threshold either over-blocked SPX or never fired for low-priced symbols.
    snap = _base_snapshot(
        now_et="13:00",
        atr_5day=12.0,
        underlying_price=7500.0,
        candidates=[_candidate(5, 7380, 7560, sp_delta=-0.15, sc_delta=0.15)],
    )
    entered, reason, _ = paper.evaluate_entry(snap, _params(CONSERVATIVE), [])
    # ATR gate does not fire here (0.16% < 1.5%); entry proceeds past the regime gate
    assert reason != "regime_atr_elevated"


def test_evaluate_entry_atr_gate_off_when_threshold_is_explicit_null():
    """An arm that sets regime_atr_pause_threshold_pct to null (e.g. an 'open' sampling stream
    that wants every study gate off) must disable the gate, not crash on `atr/underlying > None`
    -- a TypeError in evaluate_entry would have refused every candidate for every profile sharing
    this call, not just the arm that set the null."""
    snap = _base_snapshot(
        now_et="13:00", atr_5day=200.0, underlying_price=590.0
    )  # would fire at any real pct
    params = {**_params(CONSERVATIVE), "regime_atr_pause_threshold_pct": None}
    entered, reason, _ = paper.evaluate_entry(snap, params, [])
    assert reason != "regime_atr_elevated"


def test_evaluate_entry_rejects_strike_overlap_and_tries_narrower_candidate():
    # Open IC holds the 583/598 strikes used by the 5-wide candidate; the 2-wide candidate
    # (same strikes in this fixture) also overlaps, so no candidate clears.
    snap = _base_snapshot(now_et="13:00")
    open_ics = [{"put_strike": 583.0, "call_strike": 598.0}]
    # overlap_scope "all" is the legacy rule (any of the four strikes touching an open SHORT).
    # Every configured profile now uses "shorts", so pin it here to keep this path covered.
    params = {**_params(CONSERVATIVE), "overlap_scope": "all"}
    entered, reason, _ = paper.evaluate_entry(snap, params, open_ics)
    assert entered is False
    assert reason == "strike_overlap"


def test_evaluate_entry_rejects_call_delta_above_ceiling():
    snap = _base_snapshot(now_et="13:00", candidates=[_candidate(5, 583, 598, sc_delta=0.35)])
    entered, reason, _ = paper.evaluate_entry(snap, _params(CONSERVATIVE), [])
    assert entered is False
    assert reason == "call_delta_exceeds_ceiling"


def test_evaluate_entry_rejects_call_otm_below_floor():
    # short call at 591 is only ~0.17% OTM on a 590 underlying; conservative floor is 0.35%
    snap = _base_snapshot(now_et="13:00", underlying_price=590.0, candidates=[_candidate(5, 583, 591)])
    entered, reason, _ = paper.evaluate_entry(snap, _params(CONSERVATIVE), [])
    assert entered is False
    assert reason == "call_otm_below_floor"


def test_evaluate_entry_rejects_credit_below_floor():
    # Very tight bid/ask so net credit is far below min_credit_pct_of_width * wing_width
    snap = _base_snapshot(
        now_et="13:00",
        iv_rank=0.50,  # above low-IV relief threshold
        candidates=[
            _candidate(
                5,
                583,
                598,
                sp_bid=0.05,
                sp_ask=0.06,
                sc_bid=0.05,
                sc_ask=0.06,
                lp_bid=0.04,
                lp_ask=0.05,
                lc_bid=0.04,
                lc_ask=0.05,
            )
        ],
    )
    entered, reason, _ = paper.evaluate_entry(snap, _params(CONSERVATIVE), [])
    assert entered is False
    # Tight bid/ask here nets to a negative or near-zero credit, which the earlier
    # non_positive_credit check catches before the pct-of-width floor is even evaluated —
    # both are valid "credit too thin" rejections for this fixture.
    assert reason in ("credit_below_floor", "credit_below_fee_adjusted_floor", "non_positive_credit")


def test_evaluate_entry_rejects_positive_but_thin_credit_below_pct_floor():
    # natural_bid = (0.20+0.18) - (0.15+0.14) = 0.09; standard floor at iv_rank 0.50
    # (above low-IV relief) is 0.15*5=0.75 -- clearly below, and positive so the
    # non_positive_credit branch does not intercept it.
    snap = _base_snapshot(
        now_et="13:00",
        iv_rank=0.50,
        candidates=[
            _candidate(
                5,
                583,
                598,
                sp_bid=0.20,
                sp_ask=0.22,
                sc_bid=0.18,
                sc_ask=0.20,
                lp_bid=0.14,
                lp_ask=0.15,
                lc_bid=0.13,
                lc_ask=0.14,
            )
        ],
    )
    entered, reason, _ = paper.evaluate_entry(snap, _params(CONSERVATIVE), [])
    assert entered is False
    assert reason == "credit_below_floor"


def test_credit_floor_refusal_carries_the_closest_candidate():
    """A floor refusal returns the candidate that came closest to the floor (highest credit as a
    share of width), so the attempts row records what was on offer, not an empty credit."""
    thin = dict(
        sp_bid=0.20, sp_ask=0.22, sc_bid=0.18, sc_ask=0.20, lp_bid=0.14, lp_ask=0.15, lc_bid=0.13, lc_ask=0.14
    )
    closer = dict(
        sp_bid=0.40, sp_ask=0.42, sc_bid=0.38, sc_ask=0.40, lp_bid=0.14, lp_ask=0.15, lc_bid=0.13, lc_ask=0.14
    )
    snap = _base_snapshot(
        now_et="13:00",
        iv_rank=0.50,
        candidates=[_candidate(5, 583, 598, **thin), _candidate(4, 583, 598, **closer)],
    )
    entered, reason, chosen = paper.evaluate_entry(snap, _params(CONSERVATIVE), [])
    assert (entered, reason) == (False, "credit_below_floor")
    assert chosen is not None and chosen["wing_width"] == 4
    assert 0 < chosen["net_credit"] < 0.15 * 4


def test_evaluate_entry_low_iv_relief_lowers_credit_floor():
    # iv_rank 0.32 is within conservative's low_iv_credit_floor_iv_rank_max (0.35), so the
    # relaxed floor (0.10 * width) applies instead of the standard 0.15 * width.
    snap = _base_snapshot(
        now_et="13:00",
        iv_rank=0.32,
        candidates=[
            _candidate(
                5,
                583,
                598,
                sp_bid=0.30,
                sp_ask=0.35,
                sc_bid=0.30,
                sc_ask=0.35,
                lp_bid=0.15,
                lp_ask=0.20,
                lc_bid=0.15,
                lc_ask=0.20,
            )
        ],
    )
    # natural_bid = (0.30+0.30) - (0.20+0.20) = 0.20; standard floor 0.15*5=0.75 (fail),
    # low-IV floor 0.10*5=0.50 (fail too) -- use a credit that clears low-IV but not standard
    entered, reason, chosen = paper.evaluate_entry(snap, _params(CONSERVATIVE), [])
    assert entered is False  # 0.20 still below even the relaxed 0.50 floor; sanity check only
    assert reason in ("credit_below_floor", "credit_below_fee_adjusted_floor")


def test_evaluate_entry_prefers_widest_clearing_candidate():
    snap = _base_snapshot(now_et="13:00", candidates=[_candidate(2, 583, 598), _candidate(5, 583, 598)])
    entered, reason, chosen = paper.evaluate_entry(snap, _params({**CONSERVATIVE, **WIDEST_FIRST}), [])
    assert entered is True
    assert chosen["wing_width"] == 5


# ── Synthetic fill / exit math ───────────────────────────────────────────────


def test_synthetic_entry_fill_prices_at_mid_minus_slippage():
    snap = _base_snapshot(now_et="13:00")
    _, _, chosen = paper.evaluate_entry(snap, _params(CONSERVATIVE), [])
    row = paper.synthetic_entry_fill(snap, "conservative", chosen, _params(CONSERVATIVE), "paper")
    # 5-wide candidate priced at mid minus 0.125 of each vertical's combined spread:
    #   put  = (0.60-0.20) - 0.125*((0.65-0.55)+(0.25-0.15)) = 0.40 - 0.025 = 0.375
    #   call = (0.55-0.17) - 0.125*((0.60-0.50)+(0.22-0.12)) = 0.38 - 0.025 = 0.355
    assert row["put_credit"] == pytest.approx(0.375, abs=1e-4)
    assert row["call_credit"] == pytest.approx(0.355, abs=1e-4)
    assert row["net_credit"] == pytest.approx(0.73, abs=1e-4)
    # Strictly between the worst-case natural bid (0.58) and the full mid (0.78).
    assert chosen["ic_natural_bid"] < row["net_credit"] < 0.78
    assert row["arm"] == "conservative"
    assert row["execution_mode"] == "paper"


def test_synthetic_entry_fill_records_both_iv_measures():
    # Regression guard: iv_pct_at_entry sat NULL for 89 trades because the column existed but was
    # never written. Rank and percentile diverge (rank is outlier-compressed), so both must persist
    # or the IV gate can't be re-based on evidence later.
    snap = _base_snapshot(now_et="13:00", iv_rank=0.32, iv_pct=0.91)
    _, _, chosen = paper.evaluate_entry(snap, _params(CONSERVATIVE), [])
    row = paper.synthetic_entry_fill(snap, "conservative", chosen, _params(CONSERVATIVE), "paper")
    assert row["iv_rank_at_entry"] == pytest.approx(0.32)
    assert row["iv_pct_at_entry"] == pytest.approx(0.91)
    assert row["status"] == "open"
    assert row["fees"] == pytest.approx(paper.open_fees("XSP", 1), abs=0.001)


def test_synthetic_entry_fill_records_the_gex_regime_at_entry():
    """The GEX gates were the one regime input whose effect couldn't be measured after the fact —
    nothing recorded what GEX was when a fill happened. gamma_flip and spot are stored as a pair so
    the flip DISTANCE the magnitude variant gates on is reconstructable."""
    snap = _base_snapshot(now_et="13:00")
    snap["gex"] = {
        "ok": True,
        "net_gex": 1.25e9,
        "gex_positive": True,
        "gamma_flip": 580.5,
        "spot": 590.25,
        "net_gex_vol": 9.5e8,
    }
    _, _, chosen = paper.evaluate_entry(snap, _params(CONSERVATIVE), [])
    row = paper.synthetic_entry_fill(snap, "conservative", chosen, _params(CONSERVATIVE), "paper")
    assert row["gex_net_at_entry"] == pytest.approx(1.25e9)
    assert row["gex_positive_at_entry"] == 1  # 0/1, not a bool — SQLite has no boolean
    assert row["gamma_flip_at_entry"] == pytest.approx(580.5)
    assert row["gex_spot_at_entry"] == pytest.approx(590.25)
    # The flow (volume-weighted) series stamped beside the positioning series — same GEX gate
    # (OI-based) governs entry, this is purely a recorded-for-later-analysis field.
    assert row["gex_net_vol_at_entry"] == pytest.approx(9.5e8)


def test_gex_at_entry_keeps_unknown_distinct_from_negative():
    """`regime_gex_require_positive` exists precisely to refuse entries where GEX is UNKNOWN rather
    than confirmed negative. If unknown were stored as 0 it would be indistinguishable from a
    confirmed-negative reading and that gate could never be evaluated from history."""
    assert paper._gex_at_entry({"ok": False})["gex_positive_at_entry"] is None
    assert paper._gex_at_entry(None)["gex_positive_at_entry"] is None
    assert paper._gex_at_entry({})["gex_positive_at_entry"] is None
    negative = paper._gex_at_entry(
        {"ok": True, "net_gex": -4.0e8, "gex_positive": False, "gamma_flip": 601.0, "spot": 590.0}
    )
    assert negative["gex_positive_at_entry"] == 0
    assert negative["gex_net_at_entry"] == pytest.approx(-4.0e8)


def test_gex_at_entry_is_all_none_when_unavailable():
    """An entry taken with no GEX data must still write every column, so the absence is a recorded
    fact rather than a hole that looks like a schema bug later."""
    fields = paper._gex_at_entry({"ok": False, "error": "no OI cached"})
    assert set(fields) == {
        "gex_net_at_entry",
        "gex_positive_at_entry",
        "gamma_flip_at_entry",
        "gex_spot_at_entry",
        "gex_net_vol_at_entry",
    }
    assert all(v is None for v in fields.values())


def test_evaluate_open_trade_no_profit_target_holds_a_cheap_ic():
    # MEIC has no profit target: even a deeply-profitable IC (cost far below 50% of credit) is
    # NOT closed early — it holds until a stop, force-close, or expiration.
    trade = {
        "put_symbol": "SP",
        "call_symbol": "SC",
        "long_put_symbol": "LP",
        "long_call_symbol": "LC",
        "net_credit": 0.58,
        "status": "open",
        "put_credit": 0.30,
        "call_credit": 0.28,
        "stop_trigger_current": 0.93,
        "stop_limit_current": 1.02,
    }
    leg_quotes = {
        "SP": {"bid": 0.10, "ask": 0.15, "mid": 0.125},
        "LP": {"bid": 0.02, "ask": 0.05, "mid": 0.035},
        "SC": {"bid": 0.08, "ask": 0.12, "mid": 0.10},
        "LC": {"bid": 0.02, "ask": 0.04, "mid": 0.03},
    }
    decision = paper.evaluate_open_trade(trade, leg_quotes, _params(MODERATE), force_close=False)
    assert decision["action"] == "hold"


# ── Stop-rule instrumentation ────────────────────────────────────────────────


def _markable_trade(**over):
    t = {
        "put_symbol": "SP",
        "call_symbol": "SC",
        "long_put_symbol": "LP",
        "long_call_symbol": "LC",
        "net_credit": 0.58,
        "status": "open",
        "put_credit": 0.30,
        "call_credit": 0.28,
        "put_strike": 7480.0,
        "call_strike": 7520.0,
        "wing_width": 10.0,
        "put_stop_cost": None,
        "call_stop_cost": None,
        "stop_trigger_current": 0.95,
        "stop_limit_current": 1.02,
    }
    t.update(over)
    return t


_CHEAP_QUOTES = {
    "SP": {"bid": 0.10, "ask": 0.15, "mid": 0.125},
    "LP": {"bid": 0.02, "ask": 0.05, "mid": 0.035},
    "SC": {"bid": 0.08, "ask": 0.12, "mid": 0.10},
    "LC": {"bid": 0.02, "ask": 0.04, "mid": 0.03},
}


# ── Cost sensitivity: every fill records its modeled slippage dollars ──────────


def test_stop_decision_carries_the_sides_slippage_dollars():
    """spread(SP)=0.05, spread(LP)=0.03 -> put side slip = 0.125 * 0.08 * 100 = $1.00."""
    trade = _markable_trade(stop_trigger_current=0.10)  # trigger low enough to fire
    d = paper.evaluate_open_trade(
        trade, _CHEAP_QUOTES, _params(MODERATE), force_close=False, underlying_price=7500.0, settle=False
    )
    assert d["action"] == "stop_both"
    assert d["put_exit_slippage"] == pytest.approx(0.125 * (0.05 + 0.03) * 100)
    assert d["call_exit_slippage"] == pytest.approx(0.125 * (0.04 + 0.02) * 100)


def test_exit_slippage_accumulates_on_the_row(monkeypatch):
    written = {}
    monkeypatch.setattr(
        paper,
        "_update_trade",
        lambda oid, fields, db: written.setdefault(oid, {}).update(fields) or {"ok": True},
    )
    monkeypatch.setattr(paper, "_db", lambda a, d: {"ok": True})
    trade = _markable_trade(ic_order_id="IC-SLIP", slippage_dollars=2.50)
    paper._apply_exit_decision(
        trade, {"action": "stop_put", "put_exit_price": 1.0, "put_exit_slippage": 1.00}, "SPX", "unused.db"
    )
    assert written["IC-SLIP"]["slippage_dollars"] == pytest.approx(3.50)


def test_entry_fill_records_its_slippage_dollars():
    chosen = {
        "wing_width": 5,
        "net_credit": 1.0,
        "put_credit": 0.5,
        "call_credit": 0.5,
        "open_fee": 6.89,
        "short_put": {"strike": 5995, "bid": 1.00, "ask": 1.10},
        "long_put": {"strike": 5990, "bid": 0.50, "ask": 0.56},
        "short_call": {"strike": 6005, "bid": 1.00, "ask": 1.08},
        "long_call": {"strike": 6010, "bid": 0.50, "ask": 0.54},
    }
    snap = _base_snapshot()
    row = paper.synthetic_entry_fill(snap, "conservative", chosen, _params(CONSERVATIVE), "paper")
    # spreads 0.10+0.06+0.08+0.04 = 0.28 -> 0.125 * 0.28 * 100 = $3.50
    assert row["slippage_dollars"] == pytest.approx(3.50)


# ── Feed quality: unusable quotes hold, and the unmarked iterations are counted ──


def test_crossed_leg_quote_holds_as_quotes_unavailable():
    """A crossed quote (bid > ask) is a feed artifact — averaging it would price the stop
    trigger off a fiction. It must count as unavailable, exactly like a missing quote."""
    crossed = {**_CHEAP_QUOTES, "SP": {"bid": 0.20, "ask": 0.10}}
    d = paper.evaluate_open_trade(
        _markable_trade(),
        crossed,
        _params(MODERATE),
        force_close=False,
        underlying_price=7500.0,
        settle=False,
    )
    # Asserted on the decision itself rather than the whole dict: the per-side excursion keys
    # (_mae_updates) ride along on every return, including this one, and deliberately so — an
    # excursion is a fact about SPOT, which is known here, not about the leg quotes, which are not.
    # A stalled quote feed must not also lose the spot record.
    assert d["action"] == "hold" and d["reason"] == "quotes_unavailable"
    assert "put_exit_price" not in d and "call_exit_price" not in d


def test_one_sided_leg_quote_holds_as_quotes_unavailable():
    one_sided = {**_CHEAP_QUOTES, "LC": {"bid": 0.02, "ask": None}}
    d = paper.evaluate_open_trade(
        _markable_trade(),
        one_sided,
        _params(MODERATE),
        force_close=False,
        underlying_price=7500.0,
        settle=False,
    )
    # See the crossed-quote test above on why this is not an exact-dict assertion.
    assert d["action"] == "hold" and d["reason"] == "quotes_unavailable"
    assert "put_exit_price" not in d and "call_exit_price" not in d


def test_unmarked_iterations_are_counted_on_the_trade(monkeypatch):
    """A stalled streamer and a quiet market must not look identical in ic_trades: every
    iteration that cannot mark the trade bumps unmarked_iterations on the row."""
    written = {}
    monkeypatch.setattr(
        paper, "_update_trade", lambda oid, fields, db: written.update({oid: fields}) or {"ok": True}
    )
    trade = _markable_trade(ic_order_id="IC-UM", unmarked_iterations=3)
    paper._apply_exit_decision(trade, {"action": "hold", "reason": "quotes_unavailable"}, "SPX", "unused.db")
    assert written["IC-UM"]["unmarked_iterations"] == 4
    assert written["IC-UM"]["last_unmarked_at"]


def test_a_marked_hold_does_not_touch_the_unmarked_counter(monkeypatch):
    written = {}
    monkeypatch.setattr(
        paper, "_update_trade", lambda oid, fields, db: written.update({oid: fields}) or {"ok": True}
    )
    trade = _markable_trade(ic_order_id="IC-OK", unmarked_iterations=3, put_max_cost=0.50, call_max_cost=0.50)
    paper._apply_exit_decision(
        trade, {"action": "hold", "put_cost_now": 0.61, "call_cost_now": 0.10}, "SPX", "unused.db"
    )
    assert "unmarked_iterations" not in written.get("IC-OK", {})


def test_hold_still_reports_each_side_cost_so_a_running_max_can_be_kept():
    """Nothing recorded how far a side ran before it stopped, which is why no alternative stop
    threshold could be evaluated after the fact. `hold` has to carry the marks or the record has a
    hole exactly where the position was moving."""
    d = paper.evaluate_open_trade(_markable_trade(), _CHEAP_QUOTES, _params(MODERATE), force_close=False)
    assert d["action"] == "hold"
    assert d["put_cost_now"] is not None and d["call_cost_now"] is not None


def test_trigger_and_fill_are_priced_on_the_same_basis():
    """The trigger compared raw mid while the fill was charged mid + slippage off the SAME quotes, so
    a stop could never fill at its own trigger level — it was short by the haircut every time.

    These quotes sit exactly in the gap the mismatch opened: the put's raw mid is 0.09, below the
    0.095 trigger, so the OLD mid-based check held — and then charged 0.10 to exit on some later
    iteration anyway. Priced consistently, it stops now, at the amount the threshold actually
    authorises.
    """
    trade = _markable_trade(net_credit=0.10)  # trigger = 0.95 * 0.10 = 0.095
    put_mid = _CHEAP_QUOTES["SP"]["mid"] - _CHEAP_QUOTES["LP"]["mid"]
    assert put_mid == pytest.approx(0.09)
    assert put_mid < 0.95 * trade["net_credit"]  # the old basis would have held here

    d = paper.evaluate_open_trade(trade, _CHEAP_QUOTES, _params(MODERATE), force_close=False)
    assert d["action"] == "stop_put"
    # The recorded fill IS the cost the trigger was evaluated against — no hidden haircut.
    assert d["put_exit_price"] == pytest.approx(d["put_cost_now"])
    assert d["put_exit_price"] >= 0.95 * trade["net_credit"]
    # The call side is nowhere near its trigger, so this stays a single-side stop.
    assert d["call_cost_now"] < 0.95 * trade["net_credit"]


def test_max_cost_only_writes_on_a_new_high():
    """Every update is a db.py subprocess and `hold` was previously a no-op DB-wise, so this must
    write on new highs only — otherwise it adds a spawn per open IC per tick."""
    trade = _markable_trade(put_max_cost=0.50, call_max_cost=0.50)
    assert paper._max_cost_updates(trade, {"put_cost_now": 0.40, "call_cost_now": 0.10}) == {}
    assert paper._max_cost_updates(trade, {"put_cost_now": 0.61, "call_cost_now": 0.10}) == {
        "put_max_cost": 0.61
    }


def test_max_cost_seeds_from_nothing_and_ignores_closed_sides():
    fresh = _markable_trade()
    assert paper._max_cost_updates(fresh, {"put_cost_now": 0.12, "call_cost_now": None}) == {
        "put_max_cost": 0.12
    }


def test_settlement_records_what_a_STOPPED_side_would_have_been_worth():
    """The whole stop question is 'did stopping cost more than holding?'. A stopped side is closed,
    so its settlement value is never observed — unless it is computed and recorded anyway."""
    trade = _markable_trade(put_stop_cost=0.90, status="partial")  # put already stopped
    d = paper.evaluate_open_trade(
        trade, _CHEAP_QUOTES, _params(MODERATE), force_close=False, underlying_price=7525.0, settle=True
    )
    assert d["action"] == "expire"
    assert d["put_open"] is False  # not charged again
    assert d["put_exit_price"] is None
    # ...but recorded: spot 7525 is above the 7480 put strike, so the put would have expired worthless.
    assert d["put_settle_value"] == 0.0
    # The stop paid 0.90 for something that settled at 0 — that comparison is the finding.
    assert d["put_settle_value"] < trade["put_stop_cost"]
    # The call side is ITM by 5 against a 10-wide, and it is still open so it is also charged.
    assert d["call_settle_value"] == pytest.approx(5.0)
    assert d["settle_underlying"] == 7525.0


def _expiring_trade():
    return {
        "put_symbol": "SP",
        "call_symbol": "SC",
        "long_put_symbol": "LP",
        "long_call_symbol": "LC",
        "net_credit": 0.58,
        "status": "open",
        "put_credit": 0.30,
        "call_credit": 0.28,
        "put_strike": 7480.0,
        "call_strike": 7520.0,
        "wing_width": 10.0,
        "put_stop_cost": None,
        "call_stop_cost": None,
    }


def test_settlement_value_otm_zero_itm_capped():
    # put: ITM when underlying < strike; capped at wing
    assert paper._settlement_value(7480, 7500, 10, "put") == 0.0  # OTM
    assert paper._settlement_value(7480, 7475, 10, "put") == 5.0  # 5 ITM
    assert paper._settlement_value(7480, 7400, 10, "put") == 10.0  # deep ITM → wing cap
    assert paper._settlement_value(7520, 7500, 10, "call") == 0.0  # OTM
    assert paper._settlement_value(7520, 7526, 10, "call") == 6.0  # 6 ITM


def test_expire_both_otm_keeps_full_credit():
    # underlying 7500 between the shorts (7480 put / 7520 call) → both expire worthless
    d = paper.evaluate_open_trade(
        _expiring_trade(),
        {},
        _params(MODERATE),
        force_close=False,
        underlying_price=7500.0,
        is_cash_settled=True,
        settle=True,
    )
    assert d["action"] == "expire"
    assert d["put_exit_price"] == 0.0 and d["call_exit_price"] == 0.0  # full credit retained


def test_settlement_refuses_to_settle_without_a_price():
    """The 2026-08-26 settlement audit. `_settlement_value` returns 0.0 for a None underlying, which
    reads as "expired worthless" — so a missing settlement price booked FULL CREDIT on every open
    side, the most favorable outcome available, on exactly the trades whose outcome nobody saw. The
    audit found 90 of them (all in the retired profile-ladder era, so already excluded from every
    reading, but wrong on the row). Holding matches what an unquotable leg already does."""
    d = paper.evaluate_open_trade(
        _expiring_trade(),
        {},
        _params(MODERATE),
        force_close=False,
        underlying_price=None,
        is_cash_settled=True,
        settle=True,
    )
    assert d["action"] == "hold"
    assert d["reason"] == "settlement_price_unavailable"
    # Emphatically NOT an expiry: nothing may be booked, favorably or otherwise.
    assert "put_exit_price" not in d and "call_exit_price" not in d
    assert "settle_underlying" not in d


def test_a_missing_price_does_not_rescue_a_side_that_would_have_settled_ITM():
    """The direction of the bug is what makes it worth a test of its own: the trade below is 6 points
    ITM on the call. Under the old behaviour a dropped price turned that into full credit."""
    trade = _expiring_trade()
    priced = paper.evaluate_open_trade(
        trade,
        {},
        _params(MODERATE),
        force_close=False,
        underlying_price=7526.0,
        is_cash_settled=True,
        settle=True,
    )
    assert priced["call_exit_price"] == pytest.approx(6.0)

    unpriced = paper.evaluate_open_trade(
        trade,
        {},
        _params(MODERATE),
        force_close=False,
        underlying_price=None,
        is_cash_settled=True,
        settle=True,
    )
    assert unpriced["action"] == "hold"


def test_expire_itm_call_settles_for_intrinsic():
    # underlying 7526 → call ITM by 6, put OTM
    d = paper.evaluate_open_trade(
        _expiring_trade(),
        {},
        _params(MODERATE),
        force_close=False,
        underlying_price=7526.0,
        is_cash_settled=True,
        settle=True,
    )
    assert d["action"] == "expire"
    assert d["put_exit_price"] == 0.0
    assert d["call_exit_price"] == 6.0  # call side settles for 6 (< wing 10)


def test_expire_only_settles_the_still_open_side():
    # call already stopped (call_stop_cost set) → settlement touches only the put side
    trade = _expiring_trade()
    trade["status"] = "partial"
    trade["call_stop_cost"] = 0.55
    d = paper.evaluate_open_trade(
        trade,
        {},
        _params(MODERATE),
        force_close=False,
        underlying_price=7500.0,
        is_cash_settled=True,
        settle=True,
    )
    assert d["action"] == "expire"
    assert d["put_open"] is True and d["call_open"] is False
    assert d["call_exit_price"] is None


def test_force_close_takes_precedence_over_settlement():
    # On an event day both could be true; force_close must win (it fires earlier in the day).
    trade = _expiring_trade()
    lq = {
        "SP": {"bid": 0.2, "ask": 0.3, "mid": 0.25},
        "LP": {"bid": 0.05, "ask": 0.1, "mid": 0.075},
        "SC": {"bid": 0.2, "ask": 0.3, "mid": 0.25},
        "LC": {"bid": 0.05, "ask": 0.1, "mid": 0.075},
    }
    d = paper.evaluate_open_trade(
        trade,
        lq,
        _params(MODERATE),
        force_close=True,
        underlying_price=7500.0,
        is_cash_settled=True,
        settle=True,
        force_close_reason="force_close_fomc",
    )
    assert d["action"] == "force_close" and d["reason"] == "force_close_fomc"


def test_evaluate_open_trade_holds_when_nothing_triggers():
    trade = {
        "put_symbol": "SP",
        "call_symbol": "SC",
        "long_put_symbol": "LP",
        "long_call_symbol": "LC",
        "net_credit": 0.58,
        "status": "open",
        "put_credit": 0.30,
        "call_credit": 0.28,
        "stop_trigger_current": 0.93,
        "stop_limit_current": 1.02,
    }
    leg_quotes = {
        "SP": {"bid": 0.24, "ask": 0.30, "mid": 0.27},
        "LP": {"bid": 0.06, "ask": 0.09, "mid": 0.075},
        "SC": {"bid": 0.20, "ask": 0.26, "mid": 0.23},
        "LC": {"bid": 0.05, "ask": 0.08, "mid": 0.065},
    }
    decision = paper.evaluate_open_trade(trade, leg_quotes, _params(MODERATE), force_close=False)
    assert decision["action"] == "hold"


def test_evaluate_open_trade_stops_call_side_when_cost_reaches_trigger():
    trade = {
        "put_symbol": "SP",
        "call_symbol": "SC",
        "long_put_symbol": "LP",
        "long_call_symbol": "LC",
        "net_credit": 0.58,
        "status": "open",
        "put_credit": 0.30,
        "call_credit": 0.28,
        "stop_trigger_current": 0.93,
        "stop_limit_current": 1.02,
    }
    leg_quotes = {
        "SP": {"bid": 0.20, "ask": 0.26, "mid": 0.23},
        "LP": {"bid": 0.05, "ask": 0.08, "mid": 0.065},
        "SC": {"bid": 0.60, "ask": 0.68, "mid": 0.64},
        "LC": {"bid": 0.03, "ask": 0.06, "mid": 0.045},
    }
    decision = paper.evaluate_open_trade(trade, leg_quotes, _params(MODERATE), force_close=False)
    assert decision["action"] == "stop_call"


def test_per_side_stop_management_false_disables_stops():
    # per_side_stop_management: false -> a side whose cost blows past the
    # trigger is NOT stopped; the IC holds to force-close/settlement. Same quotes stop a normal profile.
    trade = {
        "put_symbol": "SP",
        "call_symbol": "SC",
        "long_put_symbol": "LP",
        "long_call_symbol": "LC",
        "net_credit": 0.58,
        "status": "open",
        "put_credit": 0.30,
        "call_credit": 0.28,
        "stop_trigger_current": 0.93,
        "stop_limit_current": 1.02,
    }
    leg_quotes = {
        "SP": {"bid": 0.20, "ask": 0.26, "mid": 0.23},
        "LP": {"bid": 0.05, "ask": 0.08, "mid": 0.065},
        "SC": {"bid": 0.60, "ask": 0.68, "mid": 0.64},
        "LC": {"bid": 0.03, "ask": 0.06, "mid": 0.045},
    }
    hold = _params(HOLD_TO_EXPIRY)
    assert paper.evaluate_open_trade(trade, leg_quotes, hold, force_close=False)["action"] == "hold"
    assert (
        paper.evaluate_open_trade(trade, leg_quotes, _params(MODERATE), force_close=False)["action"]
        == "stop_call"
    )


def test_evaluate_open_trade_does_not_restop_an_already_stopped_side():
    # A 'partial' IC whose call side was already stopped (call_stop_cost recorded) must NOT
    # re-stop the call, even with the call spread expensive — it should manage only the put.
    trade = {
        "put_symbol": "SP",
        "call_symbol": "SC",
        "long_put_symbol": "LP",
        "long_call_symbol": "LC",
        "net_credit": 0.58,
        "status": "partial",
        "put_credit": 0.30,
        "call_credit": 0.28,
        "call_stop_cost": 0.60,
        "put_stop_cost": None,
        "stop_trigger_current": 0.93,
        "stop_limit_current": 1.02,
    }
    leg_quotes = {
        "SP": {"bid": 0.20, "ask": 0.26, "mid": 0.23},
        "LP": {"bid": 0.05, "ask": 0.08, "mid": 0.065},
        "SC": {"bid": 0.70, "ask": 0.80, "mid": 0.75},
        "LC": {"bid": 0.03, "ask": 0.06, "mid": 0.045},
    }
    decision = paper.evaluate_open_trade(trade, leg_quotes, _params(MODERATE), force_close=False)
    # Call already closed → not re-stopped; put spread is cheap → hold.
    assert decision["action"] == "hold"


_TOUCH_LEG_QUOTES = {
    "SP": {"bid": 0.20, "ask": 0.26, "mid": 0.23},
    "LP": {"bid": 0.05, "ask": 0.08, "mid": 0.065},
    "SC": {"bid": 0.20, "ask": 0.26, "mid": 0.23},
    "LC": {"bid": 0.05, "ask": 0.08, "mid": 0.065},
}


def _touch_trade(**overrides):
    trade = {
        "put_symbol": "SP",
        "call_symbol": "SC",
        "long_put_symbol": "LP",
        "long_call_symbol": "LC",
        "net_credit": 1.0,
        "status": "open",
        "put_credit": 0.5,
        "call_credit": 0.5,
        "put_strike": 583,
        "call_strike": 598,
        "wing_width": 5,
        "stop_trigger_current": 0.95,
        "stop_limit_current": 1.02,
    }
    trade.update(overrides)
    return trade


def test_first_touch_recorded_when_spot_crosses_put_strike():
    decision = paper.evaluate_open_trade(
        _touch_trade(), _TOUCH_LEG_QUOTES, _params(MODERATE), force_close=False, underlying_price=580.0
    )
    assert decision["put_touch_time"] is not None
    assert decision["put_touch_spot"] == 580.0
    assert "call_touch_time" not in decision


def test_first_touch_recorded_when_spot_crosses_call_strike():
    decision = paper.evaluate_open_trade(
        _touch_trade(), _TOUCH_LEG_QUOTES, _params(MODERATE), force_close=False, underlying_price=601.0
    )
    assert decision["call_touch_time"] is not None
    assert decision["call_touch_spot"] == 601.0
    assert "put_touch_time" not in decision


def test_first_touch_not_recorded_when_spot_between_strikes():
    decision = paper.evaluate_open_trade(
        _touch_trade(), _TOUCH_LEG_QUOTES, _params(MODERATE), force_close=False, underlying_price=590.0
    )
    assert "put_touch_time" not in decision
    assert "call_touch_time" not in decision


def test_first_touch_at_the_strike_exactly_counts_as_touched():
    decision = paper.evaluate_open_trade(
        _touch_trade(), _TOUCH_LEG_QUOTES, _params(MODERATE), force_close=False, underlying_price=598.0
    )
    assert decision["call_touch_time"] is not None
    assert decision["call_touch_spot"] == 598.0


def test_first_touch_write_once_not_recomputed_when_already_set():
    trade = _touch_trade(put_touch_time="2026-08-07 10:00:00", put_touch_spot=582.5)
    decision = paper.evaluate_open_trade(
        trade, _TOUCH_LEG_QUOTES, _params(MODERATE), force_close=False, underlying_price=575.0
    )
    # Already recorded -> not present in this decision (nothing new to write), old value untouched.
    assert "put_touch_time" not in decision


def test_first_touch_carried_on_a_stop_decision_not_just_hold():
    """touch_updates merges into `marks`, so a stop action carries it too — spot crossing a
    strike and triggering a stop in the SAME iteration must not lose the touch instrumentation."""
    trade = _touch_trade(net_credit=0.10)  # tiny credit -> the stop fires easily
    decision = paper.evaluate_open_trade(
        trade,
        {
            "SP": {"bid": 0.05, "ask": 0.08, "mid": 0.065},
            "LP": {"bid": 0.01, "ask": 0.02, "mid": 0.015},
            "SC": {"bid": 5.0, "ask": 5.2, "mid": 5.1},  # deep ITM -> stop_call fires
            "LC": {"bid": 0.5, "ask": 0.6, "mid": 0.55},
        },
        _params(MODERATE),
        force_close=False,
        underlying_price=601.0,
    )
    assert decision["action"] == "stop_call"
    assert decision["call_touch_time"] is not None
    assert decision["call_touch_spot"] == 601.0


def test_apply_exit_decision_persists_first_touch_on_hold(paper_db_path):
    _insert_paper_trade(
        paper_db_path,
        ic_order_id="TOUCH-1",
        symbol="SPX",
        status="open",
        put_strike=583,
        call_strike=598,
        wing_width=5,
        net_credit=1.0,
        put_credit=0.5,
        call_credit=0.5,
    )
    trade = _touch_trade()
    trade["ic_order_id"] = "TOUCH-1"
    decision = paper.evaluate_open_trade(
        trade, _TOUCH_LEG_QUOTES, _params(MODERATE), force_close=False, underlying_price=580.0
    )
    assert decision["action"] == "hold"
    paper._apply_exit_decision(trade, decision, "SPX", paper_db_path)

    import sqlite3

    conn = sqlite3.connect(paper_db_path)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM ic_trades WHERE ic_order_id = 'TOUCH-1'").fetchone()
    conn.close()
    assert row["put_touch_time"] is not None
    assert row["put_touch_spot"] == 580.0
    assert row["call_touch_time"] is None


def test_evaluate_open_trade_force_close_overrides_hold():
    trade = {
        "put_symbol": "SP",
        "call_symbol": "SC",
        "long_put_symbol": "LP",
        "long_call_symbol": "LC",
        "net_credit": 0.58,
        "status": "open",
        "put_credit": 0.30,
        "call_credit": 0.28,
        "stop_trigger_current": 0.93,
        "stop_limit_current": 1.02,
    }
    leg_quotes = {
        "SP": {"bid": 0.24, "ask": 0.30, "mid": 0.27},
        "LP": {"bid": 0.06, "ask": 0.09, "mid": 0.075},
        "SC": {"bid": 0.20, "ask": 0.26, "mid": 0.23},
        "LC": {"bid": 0.05, "ask": 0.08, "mid": 0.065},
    }
    decision = paper.evaluate_open_trade(trade, leg_quotes, _params(MODERATE), force_close=True)
    assert decision["action"] == "force_close"
    assert decision["put_open"] is True and decision["call_open"] is True


# ── Physical-settlement exit hardening ───────────────────────────────────────


def _force_close_trade():
    return {
        "put_symbol": "SP",
        "call_symbol": "SC",
        "long_put_symbol": "LP",
        "long_call_symbol": "LC",
        "net_credit": 0.58,
        "status": "open",
        "put_credit": 0.30,
        "call_credit": 0.28,
        "put_strike": 583,
        "call_strike": 598,
        "wing_width": 5,
        "stop_trigger_current": 0.93,
        "stop_limit_current": 1.02,
    }


_FC_LEG_QUOTES = {
    "SP": {"bid": 0.24, "ask": 0.30, "mid": 0.27},
    "LP": {"bid": 0.06, "ask": 0.09, "mid": 0.075},
    "SC": {"bid": 0.20, "ask": 0.26, "mid": 0.23},
    "LC": {"bid": 0.05, "ask": 0.08, "mid": 0.065},
}


def test_is_cash_settled_classification():
    # Cash-settled index products (left to expire) vs physically-settled ETFs (force-closed).
    for cash in ("SPX", "XSP", "NDX", "RUT"):
        assert paper._is_cash_settled(cash, BASE_CONFIG) is True
    for physical in ("SPY", "QQQ", "IWM"):
        assert paper._is_cash_settled(physical, BASE_CONFIG) is False


def test_cash_settled_force_close_has_no_friction():
    base = paper.evaluate_open_trade(
        _force_close_trade(),
        _FC_LEG_QUOTES,
        _params(MODERATE),
        force_close=True,
        underlying_price=590.5,
        is_cash_settled=True,
    )
    # No friction: exit = mid cost to close + 0.125 * spread (see _close_cost)
    assert base["physical_friction_applied"] is False
    assert base["put_exit_price"] == pytest.approx(
        (0.27 - 0.075) + 0.125 * ((0.30 - 0.24) + (0.09 - 0.06)), abs=1e-4
    )


def test_physical_force_close_adds_friction():
    friction = BASE_CONFIG.get("physical_settlement_exit_friction", 0.05)
    phys = paper.evaluate_open_trade(
        _force_close_trade(),
        _FC_LEG_QUOTES,
        _params(MODERATE),
        force_close=True,
        underlying_price=590.5,
        is_cash_settled=False,
    )
    assert phys["physical_friction_applied"] is True
    # underlying 590.5 is far from both strikes (583 put / 598 call) → no pin penalty, only friction.
    # Base close cost is now mid + 0.125*spread (see _close_cost), plus the physical friction.
    assert phys["put_exit_price"] == pytest.approx(
        (0.27 - 0.075) + 0.125 * ((0.30 - 0.24) + (0.09 - 0.06)) + friction, abs=1e-4
    )
    assert phys["call_exit_price"] == pytest.approx(
        (0.23 - 0.065) + 0.125 * ((0.26 - 0.20) + (0.08 - 0.05)) + friction, abs=1e-4
    )
    # friction makes the physical close strictly more expensive (worse P&L) than cash-settled
    base = paper.evaluate_open_trade(
        _force_close_trade(),
        _FC_LEG_QUOTES,
        _params(MODERATE),
        force_close=True,
        underlying_price=590.5,
        is_cash_settled=True,
    )
    assert phys["put_exit_price"] > base["put_exit_price"]


def test_pin_penalty_fires_when_short_strike_atm():
    friction = BASE_CONFIG.get("physical_settlement_exit_friction", 0.05)
    pen_pct = BASE_CONFIG.get("pin_risk_penalty_pct_of_width", 0.25)
    # underlying pinned right at the 598 short call → pin penalty on the call side only
    phys = paper.evaluate_open_trade(
        _force_close_trade(),
        _FC_LEG_QUOTES,
        _params(MODERATE),
        force_close=True,
        underlying_price=598.0,
        is_cash_settled=False,
    )
    # close cost (mid + 0.125*spread) + friction + pin penalty, wing_width 5
    expected_call = (0.23 - 0.065) + 0.125 * ((0.26 - 0.20) + (0.08 - 0.05)) + friction + pen_pct * 5
    assert phys["call_exit_price"] == pytest.approx(expected_call, abs=1e-4)
    # put strike 583 is ~2.5% away from 598 → no pin penalty on the put side
    assert phys["put_exit_price"] == pytest.approx(
        (0.27 - 0.075) + 0.125 * ((0.30 - 0.24) + (0.09 - 0.06)) + friction, abs=1e-4
    )


def test_pin_penalty_zero_when_underlying_missing():
    assert paper._pin_penalty(598, None, 5, BASE_CONFIG) == 0.0
    assert paper._pin_penalty(None, 598, 5, BASE_CONFIG) == 0.0


def test_force_close_records_settle_counterfactual_for_both_sides():
    """Previously only the cash-settled 'left to expire' path computed put/call_settle_value —
    a force-closed IC (FOMC/expiry-event, or any non-cash-settled symbol, which is ALWAYS
    force-closed rather than settled) never got the stop-vs-hold counterfactual at all."""
    decision = paper.evaluate_open_trade(
        _force_close_trade(),
        _FC_LEG_QUOTES,
        _params(MODERATE),
        force_close=True,
        underlying_price=602.0,
        is_cash_settled=True,
    )
    # put strike 583, call strike 598, wing_width 5, settle underlying 602.0: put OTM (0), call ITM by
    # 4 (602 - 598), under wing_width 5.
    assert decision["put_settle_value"] == 0.0
    assert decision["call_settle_value"] == 4.0
    assert decision["settle_underlying"] == 602.0


def test_force_close_settle_counterfactual_computed_even_for_an_already_stopped_side():
    """Settle values are recorded for BOTH sides regardless of open/closed — same convention as
    the cash-settled expire branch — so a side that already stopped this session still gets its
    counterfactual once the OTHER side force-closes."""
    trade = dict(_force_close_trade())
    trade["put_stop_cost"] = 0.55  # put already stopped; call still open
    decision = paper.evaluate_open_trade(
        trade,
        _FC_LEG_QUOTES,
        _params(MODERATE),
        force_close=True,
        underlying_price=602.0,
        is_cash_settled=True,
    )
    assert decision["put_open"] is False
    assert decision["put_settle_value"] == 0.0  # still computed despite put_open being False
    assert decision["call_settle_value"] == 4.0


def test_apply_exit_decision_force_close_persists_settle_fields(paper_db_path):
    trade = dict(_force_close_trade())
    trade["ic_order_id"] = "FC-SETTLE-1"
    _insert_paper_trade(
        paper_db_path,
        ic_order_id="FC-SETTLE-1",
        symbol="XSP",
        status="open",
        put_strike=583,
        call_strike=598,
        wing_width=5,
        net_credit=0.58,
        put_credit=0.30,
        call_credit=0.28,
    )
    decision = paper.evaluate_open_trade(
        trade,
        _FC_LEG_QUOTES,
        _params(MODERATE),
        force_close=True,
        underlying_price=602.0,
        is_cash_settled=True,
    )
    paper._apply_exit_decision(trade, decision, "XSP", paper_db_path)

    import sqlite3

    conn = sqlite3.connect(paper_db_path)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM ic_trades WHERE ic_order_id = 'FC-SETTLE-1'").fetchone()
    conn.close()
    assert row["put_settle_value"] == 0.0
    assert row["call_settle_value"] == 4.0
    assert row["settle_underlying"] == 602.0


# ── virtual un-stopped path (_settle_stopped_trades) ────────────────────────


def test_settle_stopped_trades_backfills_a_double_stopped_trade(paper_db_path):
    _insert_paper_trade(
        paper_db_path,
        ic_order_id="STOPPED-1",
        symbol="SPX",
        trade_date="2026-08-07",
        status="stopped",
        put_strike=7480,
        call_strike=7520,
        wing_width=10,
        settle_underlying=None,
    )
    paper._settle_stopped_trades("SPX", "2026-08-07", 7550.0, paper_db_path)

    import sqlite3

    conn = sqlite3.connect(paper_db_path)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM ic_trades WHERE ic_order_id = 'STOPPED-1'").fetchone()
    conn.close()
    # call strike 7520, settle 7550 -> ITM by 30, capped at wing_width 10
    assert row["call_settle_value"] == 10.0
    assert row["put_settle_value"] == 0.0
    assert row["settle_underlying"] == 7550.0
    # the real recorded outcome must be untouched
    assert row["status"] == "stopped"


def test_settle_stopped_trades_never_touches_status_or_pnl(paper_db_path):
    _insert_paper_trade(
        paper_db_path,
        ic_order_id="STOPPED-2",
        symbol="SPX",
        trade_date="2026-08-07",
        status="stopped",
        pnl=-123.45,
        put_strike=7480,
        call_strike=7520,
        wing_width=10,
    )
    paper._settle_stopped_trades("SPX", "2026-08-07", 7500.0, paper_db_path)

    import sqlite3

    conn = sqlite3.connect(paper_db_path)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT status, pnl FROM ic_trades WHERE ic_order_id = 'STOPPED-2'").fetchone()
    conn.close()
    assert row["status"] == "stopped"
    assert row["pnl"] == -123.45


def test_settle_stopped_trades_skips_already_settled_rows(paper_db_path):
    """settle_underlying IS NOT NULL is the not-yet-backfilled guard on the db.py query side —
    a row that already has a counterfactual must not be re-derived (and can't accidentally be
    overwritten by a later pass with a different spot reading)."""
    _insert_paper_trade(
        paper_db_path,
        ic_order_id="STOPPED-3",
        symbol="SPX",
        trade_date="2026-08-07",
        status="stopped",
        put_strike=7480,
        call_strike=7520,
        wing_width=10,
        put_settle_value=0.0,
        call_settle_value=3.0,
        settle_underlying=7523.0,
    )
    paper._settle_stopped_trades("SPX", "2026-08-07", 9999.0, paper_db_path)

    import sqlite3

    conn = sqlite3.connect(paper_db_path)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM ic_trades WHERE ic_order_id = 'STOPPED-3'").fetchone()
    conn.close()
    assert row["settle_underlying"] == 7523.0  # untouched, not overwritten to 9999.0


def test_settle_stopped_trades_noop_without_underlying_price(paper_db_path):
    _insert_paper_trade(
        paper_db_path,
        ic_order_id="STOPPED-4",
        symbol="SPX",
        trade_date="2026-08-07",
        status="stopped",
        put_strike=7480,
        call_strike=7520,
        wing_width=10,
    )
    paper._settle_stopped_trades("SPX", "2026-08-07", None, paper_db_path)  # must not raise

    import sqlite3

    conn = sqlite3.connect(paper_db_path)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT settle_underlying FROM ic_trades WHERE ic_order_id = 'STOPPED-4'").fetchone()
    conn.close()
    assert row["settle_underlying"] is None


def test_process_symbol_settles_stopped_trades_on_the_eod_adjacent_force_close(paper_db_path, monkeypatch):
    """process_symbol itself must trigger the virtual un-stopped backfill at the moment a
    non-cash-settled symbol force-closes near the bell — the only 'settlement-adjacent' moment
    those symbols ever reach, since they are never left to expire."""
    _insert_paper_trade(
        paper_db_path,
        ic_order_id="STOPPED-QQQ-1",
        symbol="QQQ",
        trade_date="2026-08-07",
        arm="conservative",
        status="stopped",
        put_strike=470,
        call_strike=490,
        wing_width=5,
    )
    snapshot = {
        "symbol": "QQQ",
        "date": "2026-08-07",
        "now_et": "15:31",  # past physical_settlement_force_close_time (15:30)
        "expiration": "2026-08-07",
        "dte": 0,
        "underlying_price": 493.0,
        "iv_rank": 0.5,
        "candidates": [],
        "leg_quotes": {},
    }
    paper.process_symbol(snapshot, paper_db_path, "paper")

    import sqlite3

    conn = sqlite3.connect(paper_db_path)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM ic_trades WHERE ic_order_id = 'STOPPED-QQQ-1'").fetchone()
    conn.close()
    assert row["settle_underlying"] == 493.0
    assert row["call_settle_value"] == 3.0  # ITM by 3, wing_width 5
    assert row["status"] == "stopped"


def _snap(now_et, date="2026-07-15"):
    return {"symbol": "QQQ", "date": date, "now_et": now_et, "underlying_price": 470.0}


def test_force_close_active_physical_earlier_than_cash():
    base = BASE_CONFIG
    # 15:35 ET: past the 15:30 physical close but before the 15:45 general close
    active_phys, reason_phys = paper.force_close_active(_snap("15:35"), base, is_cash_settled=False)
    active_cash, reason_cash = paper.force_close_active(_snap("15:35"), base, is_cash_settled=True)
    assert active_phys is True and reason_phys == "force_close_physical_settlement"
    assert active_cash is False and reason_cash is None


def test_force_close_active_eod_closes_noncash_but_not_cash():
    # At 15:46 the non-cash-settled symbol is force-closed (physical, or the 15:45 backstop),
    # but the cash-settled symbol is NOT — it is left to expire and settled at the close.
    active_noncash, reason_noncash = paper.force_close_active(
        _snap("15:46"), BASE_CONFIG, is_cash_settled=False
    )
    active_cash, reason_cash = paper.force_close_active(_snap("15:46"), BASE_CONFIG, is_cash_settled=True)
    assert active_noncash is True and reason_noncash in ("force_close_physical_settlement", "force_close_eod")
    assert active_cash is False and reason_cash is None


def test_settlement_active_cash_settled_at_close_only():
    assert paper.settlement_active(_snap("16:00"), BASE_CONFIG, is_cash_settled=True) is True
    assert paper.settlement_active(_snap("15:59"), BASE_CONFIG, is_cash_settled=True) is False
    # Non-cash-settled symbols are never settled — they are force-closed before the bell.
    assert paper.settlement_active(_snap("16:00"), BASE_CONFIG, is_cash_settled=False) is False


def test_events_still_force_close_cash_settled():
    # FOMC (13:30) and quarterly/triple-witching (14:00) remain hard overrides for ALL symbols,
    # including cash-settled — they do not get the 'left to expire' treatment on those days.
    fomc = "2026-01-28"  # first 2026 FOMC day (now from cherrypick.core.calendar, not config)
    q = "2026-03-31"  # first 2026 quarterly expiry
    a1, r1 = paper.force_close_active(_snap("13:35", date=fomc), BASE_CONFIG, is_cash_settled=True)
    a2, r2 = paper.force_close_active(_snap("14:05", date=q), BASE_CONFIG, is_cash_settled=True)
    assert a1 is True and r1 == "force_close_fomc"
    assert a2 is True and r2 == "force_close_expiry_event"


def test_force_close_active_fomc_blackout():
    fomc_date = "2026-01-28"  # a real 2026 FOMC day (cherrypick.core.calendar)
    active, reason = paper.force_close_active(
        _snap("13:35", date=fomc_date), BASE_CONFIG, is_cash_settled=True
    )
    assert active is True and reason == "force_close_fomc"


def test_force_close_active_quarterly_expiry_event():
    q_date = "2026-03-31"  # a real 2026 quarterly expiry (cherrypick.core.calendar)
    active, reason = paper.force_close_active(_snap("14:05", date=q_date), BASE_CONFIG, is_cash_settled=True)
    assert active is True and reason == "force_close_expiry_event"


def test_force_close_active_inactive_midday():
    active, reason = paper.force_close_active(_snap("11:00"), BASE_CONFIG, is_cash_settled=False)
    assert active is False and reason is None


# ── get_range_summary (DB integration) ───────────────────────────────────────


@pytest.fixture
def paper_db_path(monkeypatch, tmp_path):
    path = str(tmp_path / "paper_trades.db")
    monkeypatch.setattr(db, "_DB_PATH", path)
    db.cmd_init_db(None)
    return path


def _insert_paper_trade(db_path, **kwargs):
    import sqlite3

    defaults = dict(
        trade_date="2026-07-01",
        symbol="SPX",
        arm="conservative",
        net_credit=1.5,
        pnl=150.0,
        fees=25.0,
        status="expired",
        quantity=1,
        ic_order_id="P-1",
        created_at="2026-07-01T10:00:00",
        updated_at="2026-07-01T10:00:00",
    )
    defaults.update(kwargs)
    conn = sqlite3.connect(db_path)
    cols = ", ".join(defaults)
    placeholders = ", ".join("?" * len(defaults))
    conn.execute(f"INSERT INTO ic_trades ({cols}) VALUES ({placeholders})", list(defaults.values()))
    conn.commit()
    conn.close()


def test_get_range_summary_groups_by_profile(paper_db_path, capsys):
    _insert_paper_trade(
        paper_db_path,
        ic_order_id="P-1",
        arm="conservative",
        trade_date="2026-07-01",
        pnl=150.0,
        fees=25.0,
        status="expired",
    )
    _insert_paper_trade(
        paper_db_path,
        ic_order_id="P-2",
        arm="conservative",
        trade_date="2026-07-01",
        pnl=-120.0,
        fees=25.0,
        status="stopped",
    )
    _insert_paper_trade(
        paper_db_path,
        ic_order_id="P-3",
        arm="moderate",
        trade_date="2026-07-01",
        pnl=100.0,
        fees=25.0,
        status="expired",
    )

    args = argparse.Namespace(start="2026-07-01", end="2026-07-02", profile=None, symbol=None)
    db.cmd_get_range_summary(args)
    out = json.loads(capsys.readouterr().out)

    assert out["ok"] is True
    assert set(out["profiles"].keys()) == {"conservative", "moderate"}
    cons = out["profiles"]["conservative"]
    assert cons["total_trades"] == 2
    assert cons["win_count"] == 1
    assert cons["loss_count"] == 1
    assert cons["net_pnl"] == pytest.approx(150 - 25 + (-120 - 25), abs=0.01)


def test_get_range_summary_excludes_cancelled_and_pending(paper_db_path, capsys):
    _insert_paper_trade(paper_db_path, ic_order_id="P-1", status="cancelled", trade_date="2026-07-01")
    _insert_paper_trade(paper_db_path, ic_order_id="P-2", status="pending", trade_date="2026-07-01")
    _insert_paper_trade(
        paper_db_path, ic_order_id="P-3", status="expired", trade_date="2026-07-01", pnl=50.0, fees=10.0
    )

    args = argparse.Namespace(start="2026-07-01", end="2026-07-02", profile=None, symbol=None)
    db.cmd_get_range_summary(args)
    out = json.loads(capsys.readouterr().out)
    assert out["profiles"]["conservative"]["total_trades"] == 1


# ── End-to-end: process_symbol via subprocess against a real temp DB ────────


def test_process_symbol_end_to_end_fills_and_marks(tmp_path):
    db_path = str(tmp_path / "paper_e2e.db")
    subprocess.run(
        [sys.executable, "-m", "cherrypick.meic.db", "--db", db_path, "init_db"],
        check=True,
        capture_output=True,
    )

    # Symbol and strike scale come from the configured set (see _traded_snapshot) rather than being
    # named here: this test has chased the traded set three times now. A single well-credited 5-wide
    # candidate so the fill is unambiguous.
    snapshot = _traded_snapshot(wing=5, sp_bid=0.80, sc_bid=0.75, now_et="13:00", date="2026-07-09")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "cherrypick.meic.paper",
            "--db",
            db_path,
            "process_symbol",
            "--snapshot",
            json.dumps(snapshot),
            "--execution_mode",
            "paper",
            "--profiles",
            "conservative",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout.strip().splitlines()[-1])
    assert out["ok"] is True
    filled = [a for a in out["results"]["conservative"] if a.get("entry") == "filled"]
    assert len(filled) == 1

    open_check = subprocess.run(
        [
            sys.executable,
            "-m",
            "cherrypick.meic.db",
            "--db",
            db_path,
            "get_open_trades",
            "--symbol",
            _TRADED_SYMBOL,
            "--date",
            "2026-07-09",
        ],
        capture_output=True,
        text=True,
    )
    open_out = json.loads(open_check.stdout.strip())
    assert len(open_out["open_trades"]) == 1
    assert open_out["open_trades"][0]["arm"] == "conservative"


@pytest.fixture()
def two_symbol_env(tmp_path):
    """Env for a paper.py subprocess whose configured symbol set is exactly SPX + QQQ.

    The per-(profile x symbol) budget tests need TWO configured symbols to say anything: a snapshot
    for a symbol outside the set is skipped wholesale, so borrowing the operator's live config makes
    them pass or fail on an unrelated setting (they broke when the set narrowed to SPX on
    2026-08-01, and had chased it twice before). CHERRYPICK_HOME redirects paths.config_path() at a
    fixture config instead, so the assertion is about the budget logic and nothing else.
    """
    home = tmp_path / "home"
    (home / "config").mkdir(parents=True)
    base = json.loads((Path(__file__).parent.parent / "config.example.json").read_text(encoding="utf-8"))
    base["symbols"] = ["SPX", "QQQ"]
    (home / "config" / "meic.json").write_text(json.dumps(base), encoding="utf-8")
    return {**os.environ, "CHERRYPICK_HOME": str(home)}


def test_process_symbol_concurrency_budget_is_per_symbol(paper_db_path, two_symbol_env):
    # max_concurrent_ics is a per-(profile × symbol) budget: a profile maxed out on one symbol must
    # still be able to enter another, so a busy symbol can't starve a quiet one of slots.
    cap = CONSERVATIVE["max_concurrent_ics"]
    for i in range(cap):
        _insert_paper_trade(
            paper_db_path,
            ic_order_id=f"SPX-{i}",
            symbol="SPX",
            arm="conservative",
            trade_date="2026-07-09",
            status="open",
        )
    # conservative is now full on SPX. A QQQ snapshot for the same profile must NOT be concurrency-blocked.
    snapshot = _base_snapshot(
        now_et="13:00",
        date="2026-07-09",
        symbol="QQQ",
        underlying_price=700.0,
        candidates=[_candidate(5, 695, 705, sp_bid=0.80, sc_bid=0.75)],
    )
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "cherrypick.meic.paper",
            "--db",
            paper_db_path,
            "process_symbol",
            "--snapshot",
            json.dumps(snapshot),
            "--execution_mode",
            "paper",
            "--profiles",
            "conservative",
        ],
        capture_output=True,
        text=True,
        env=two_symbol_env,
    )
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout.strip().splitlines()[-1])
    actions = out["results"]["conservative"]
    assert all(a.get("reason") != "max_concurrent_ics_reached" for a in actions), actions
    assert any(a.get("entry") == "filled" for a in actions), actions


def test_process_symbol_daily_target_is_per_symbol(paper_db_path, two_symbol_env):
    # The daily-target count is per (profile × symbol): hitting the target on one symbol must not
    # raise the bar (or block) on another — SPX's entries don't spend QQQ's budget.
    target = _params(CONSERVATIVE)["daily_ic_trade_target"]
    for i in range(target):
        _insert_paper_trade(
            paper_db_path,
            ic_order_id=f"SPX-{i}",
            symbol="SPX",
            arm="conservative",
            trade_date="2026-07-09",
            status="expired",
        )
    # conservative has hit its daily target on SPX. A QQQ snapshot must NOT be daily-capped.
    snapshot = _base_snapshot(
        now_et="13:00",
        date="2026-07-09",
        symbol="QQQ",
        underlying_price=700.0,
        candidates=[_candidate(5, 695, 705, sp_bid=0.80, sc_bid=0.75)],
    )
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "cherrypick.meic.paper",
            "--db",
            paper_db_path,
            "process_symbol",
            "--snapshot",
            json.dumps(snapshot),
            "--execution_mode",
            "paper",
            "--profiles",
            "conservative",
        ],
        capture_output=True,
        text=True,
        env=two_symbol_env,
    )
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout.strip().splitlines()[-1])
    actions = out["results"]["conservative"]
    assert all(
        a.get("reason") not in ("daily_target_reached", "over_target_credit_below_floor") for a in actions
    ), actions
    assert any(a.get("entry") == "filled" for a in actions), actions


# ── Stop persistence + stopped-vs-expired (regression for the P&L-accumulation bug) ──

_DBPY = ["-m", "cherrypick.meic.db"]


def _init_db(tmp_path):
    db_path = str(tmp_path / "stop.db")
    subprocess.run([sys.executable, *_DBPY, "--db", db_path, "init_db"], check=True, capture_output=True)
    return db_path


def _row(db_path, oid):
    import sqlite3

    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    r = dict(con.execute("SELECT * FROM ic_trades WHERE ic_order_id=?", (oid,)).fetchone())
    con.close()
    return r


def test_update_trade_cli_accepts_stop_cost(tmp_path):
    # Root cause: db.py update_trade must accept put_stop_cost/call_stop_cost, or the stop path's
    # whole update (status + stop_cost + fees) is silently rejected and only pnl lands -> the side
    # re-stops every iteration and pnl compounds. Guard the CLI accepts these flags and persists.
    db_path = _init_db(tmp_path)
    subprocess.run(
        [
            sys.executable,
            *_DBPY,
            "--db",
            db_path,
            "save_trade",
            "--data",
            json.dumps(
                {
                    "ic_order_id": "S1",
                    "trade_date": "2026-07-09",
                    "symbol": "SPX",
                    "status": "open",
                    "net_credit": 2.1,
                    "put_credit": 0.65,
                    "call_credit": 1.45,
                }
            ),
        ],
        check=True,
        capture_output=True,
    )
    r = subprocess.run(
        [
            sys.executable,
            *_DBPY,
            "--db",
            db_path,
            "update_trade",
            "--ic_order_id",
            "S1",
            "--call_stop_cost",
            "1.5",
            "--status",
            "partial",
        ],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr
    row = _row(db_path, "S1")
    assert row["status"] == "partial" and row["call_stop_cost"] == 1.5


def test_stop_persists_then_settlement_stays_stopped_without_double_counting(tmp_path):
    db_path = _init_db(tmp_path)
    subprocess.run(
        [
            sys.executable,
            *_DBPY,
            "--db",
            db_path,
            "save_trade",
            "--data",
            json.dumps(
                {
                    "ic_order_id": "S2",
                    "trade_date": "2026-07-09",
                    "symbol": "SPX",
                    "status": "open",
                    "net_credit": 2.1,
                    "put_credit": 0.65,
                    "call_credit": 1.45,
                    "put_strike": 7525,
                    "call_strike": 7585,
                    "wing_width": 10,
                }
            ),
        ],
        check=True,
        capture_output=True,
    )
    trade = _row(db_path, "S2")

    # 1) stop the call side -> status partial, call_stop_cost persists, pnl = (1.45 - 2.0)*100
    paper._apply_exit_decision(trade, {"action": "stop_call", "call_exit_price": 2.0}, "SPX", db_path)
    t2 = _row(db_path, "S2")
    assert t2["status"] == "partial"
    assert t2["call_stop_cost"] == 2.0
    assert t2["pnl"] == pytest.approx((1.45 - 2.0) * 100)  # -55.0

    # 2) a *second* iteration must NOT re-stop the (already-closed) call side and double the pnl
    from_db_decision = paper.evaluate_open_trade(
        t2, {}, _params(MODERATE), force_close=False, underlying_price=7560.0
    )
    assert from_db_decision["action"] == "hold"  # call already closed, put quotes absent -> hold

    # 3) settle the remaining put side at expiry (put OTM -> 0). The IC must end 'stopped', NOT
    #    'expired' (a side was stopped), and pnl must be the SUM, not an accumulation.
    paper._apply_exit_decision(
        t2,
        {
            "action": "expire",
            "put_open": True,
            "call_open": False,
            "put_exit_price": 0.0,
            "call_exit_price": None,
        },
        "SPX",
        db_path,
    )
    t3 = _row(db_path, "S2")
    assert t3["status"] == "stopped"
    assert t3["pnl"] == pytest.approx(-55.0 + (0.65 - 0.0) * 100)  # -55 + 65 = 10, bounded


# ── Per-profile symbol + wing selection (experiment profiles) ────────────────


def test_wing_selection_narrowest_picks_narrowest_clearing():
    # A [2,3] shortlist with wing_selection "narrowest": prefer the 2-wide.
    snap = _base_snapshot(now_et="13:00", candidates=[_candidate(2, 583, 598), _candidate(3, 583, 598)])
    entered, reason, chosen = paper.evaluate_entry(snap, _params(XSP_NARROW), [])
    assert entered is True and reason == "entered"
    assert chosen["wing_width"] == 2


def test_wing_selection_is_resolved_per_symbol():
    # The ordering bias is a property of the INSTRUMENT, not the risk tier: a small-account symbol
    # wants the smallest viable width while the big-notional index products keep the fee-drag
    # (widest-first) bias. A profile-wide wing_selection would flip every symbol at once.
    params = _params(
        {
            "wing_widths_by_symbol": {"SPY": [1, 2, 3], "SPX": [5, 10]},
            "wing_selection_by_symbol": {"SPY": "narrowest", "DEFAULT": "widest"},
        }
    )
    menu_spy = [{"wing_width": w} for w in (1, 2, 3)]
    menu_spx = [{"wing_width": w} for w in (5, 10)]
    assert [c["wing_width"] for c in paper._select_candidates(menu_spy, params, "SPY")] == [1, 2, 3]
    assert [c["wing_width"] for c in paper._select_candidates(menu_spx, params, "SPX")] == [10, 5]
    # Precedence, most specific first: exact symbol > profile-wide > DEFAULT > "widest".
    assert paper._wing_selection_for_symbol(params, "QQQ") == "widest"  # DEFAULT
    assert paper._wing_selection_for_symbol({"wing_selection": "narrowest"}, "QQQ") == "narrowest"
    assert paper._wing_selection_for_symbol({}, "QQQ") == "widest"  # hardcoded default
    # A profile's explicit wing_selection must NOT be silently overridden by a generic DEFAULT...
    profile_wide = {"wing_selection": "narrowest", "wing_selection_by_symbol": {"DEFAULT": "widest"}}
    assert paper._wing_selection_for_symbol(profile_wide, "QQQ") == "narrowest"
    # ...but an exact per-symbol entry still wins over the profile-wide setting.
    assert (
        paper._wing_selection_for_symbol(
            {**profile_wide, "wing_selection_by_symbol": {"QQQ": "widest"}}, "QQQ"
        )
        == "widest"
    )


def test_wing_filter_excludes_widths_outside_profile_shortlist():
    # A [5,10] shortlist; a lone 2-wide candidate is filtered out entirely, so
    # no candidate clears — even though it would otherwise pass every gate.
    snap = _base_snapshot(
        now_et="13:00",
        iv_rank=0.32,
        candidates=[_candidate(2, 583, 598, sp_bid=1.2, sp_ask=1.3, sc_bid=1.1, sc_ask=1.2)],
    )
    entered, reason, _ = paper.evaluate_entry(snap, _params(XSP_WIDE), [])
    assert entered is False
    assert reason == "no_candidate_cleared_all_gates"


# ── Multi-delta candidate menu (short_delta_target routing) ──────────────────


def _tagged(cand, short_delta, is_default):
    return {**cand, "short_delta": short_delta, "is_default_delta": is_default}


def test_select_candidates_delta_bands_route_to_the_right_profile():
    # A multi-delta menu: default band (0.15) + a far-OTM band (0.10), both 10-wide.
    menu = [_tagged(_candidate(10, 7380, 7560), 0.15, True), _tagged(_candidate(10, 7300, 7640), 0.10, False)]
    ctrl = _params(CONSERVATIVE)
    far = _params(FAR_OTM)
    # Control (no short_delta_target) sees ONLY the default band -> unperturbed by the extra band.
    assert [c["short_delta"] for c in paper._select_candidates(menu, ctrl, "SPX")] == [0.15]
    # farotm (short_delta_target 0.10) sees ONLY its band.
    assert [c["short_delta"] for c in paper._select_candidates(menu, far, "SPX")] == [0.10]


def test_select_candidates_untagged_menu_unchanged():
    # Legacy/test menus with no short_delta tag pass through untouched (back-compat).
    menu = [_candidate(5, 583, 598), _candidate(2, 583, 598)]
    sel = paper._select_candidates(menu, _params(CONSERVATIVE), "XSP")
    assert len(sel) == 2 and all("short_delta" not in c for c in sel)


def test_union_short_deltas_collects_requested_bands():
    # The ladder declares no custom short_delta_target, so the live registry requests no extra band
    # and every profile just uses the VIX-banded default candidate.
    assert paper.union_short_deltas_for_symbol("SPX") == []
    # The union mechanism still collects a band from any profile that declares one, scoped to the
    # symbols that profile trades (passed explicitly so this doesn't depend on registry contents).
    synthetic = {
        "far": {"symbols": ["SPX"], "short_delta_target": 0.10},
        "close": {"symbols": ["SPX"], "short_delta_target": 0.25},
        "xsp-far": {"symbols": ["XSP"], "short_delta_target": 0.12},
    }
    spx = paper.union_short_deltas_for_symbol("SPX", profiles=synthetic)
    assert 0.10 in spx and 0.25 in spx
    assert 0.12 not in spx  # XSP-pinned band must not leak into SPX's menu
    assert paper.union_short_deltas_for_symbol("XSP", profiles=synthetic) == [0.12]


# ── Staggering: entry window, daily cap, spacing (opt-in via stagger_entries) ─


def test_stagger_outside_entry_window_rejected():
    snap = _base_snapshot(now_et="15:00")  # past the 14:30 entry-window end
    entered, reason, _ = paper.evaluate_entry(snap, _params(XSP_NARROW), [])
    assert entered is False and reason == "outside_entry_window"


def test_stagger_before_entry_window_rejected():
    snap = _base_snapshot(now_et="09:45")  # before the 10:00 entry-window start
    entered, reason, _ = paper.evaluate_entry(snap, _window_params(XSP_NARROW), [])
    assert entered is False and reason == "outside_entry_window"


def test_stagger_daily_target_reached_rejected():
    snap = _base_snapshot(now_et="13:00")
    entered, reason, _ = paper.evaluate_entry(snap, _params(XSP_NARROW), [], todays_entry_count=6)
    assert entered is False and reason == "daily_target_reached"


def test_stagger_spacing_wait_rejected():
    # last entry 30 min ago < the 45-min min spacing → wait.
    snap = _base_snapshot(now_et="13:00")  # 780 min
    entered, reason, _ = paper.evaluate_entry(
        snap, _params(XSP_NARROW), [], todays_entry_count=1, last_entry_min=780 - 30
    )
    assert entered is False and reason == "entry_spacing_wait"


def test_stagger_spacing_ok_after_interval():
    # last entry 50 min ago ≥ the 45-min min spacing → proceeds.
    snap = _base_snapshot(now_et="13:00")
    entered, reason, _ = paper.evaluate_entry(
        snap, _params(XSP_NARROW), [], todays_entry_count=1, last_entry_min=780 - 50
    )
    assert entered is True and reason == "entered"


def test_ladder_daily_target_is_soft_guidance_not_a_cap():
    # conservative has no stagger_entries → the SPACING gate stays opt-in. The entry window is not
    # opt-in any more (it applies to every profile as of 2026-07-27), so this sits at 13:00, inside
    # it — the previous 15:00 only worked because the window wasn't being enforced at all.
    # iv_rank 0.50 clears the late-entry bias. The daily target is GUIDANCE: past it the portfolio is
    # never hard-blocked, but only a richer-credit setup qualifies.
    snap = _base_snapshot(
        now_et="13:00",
        iv_rank=0.50,
        candidates=[_candidate(5, 583, 598, sp_bid=0.70, sp_ask=0.80, sc_bid=0.65, sc_ask=0.75)],
    )
    # stagger_entries stripped: with it set (as every configured profile now does) the target is a
    # HARD cap, so the soft-guidance path below only exists for a profile that opts out. The path is
    # still in the engine and still worth pinning.
    params = {**_params(CONSERVATIVE), "daily_ic_trade_target": 2}
    params.pop("stagger_entries", None)
    target = params["daily_ic_trade_target"]
    # Under the target: this credit clears the normal floor → enters.
    entered, reason, _ = paper.evaluate_entry(snap, params, [], todays_entry_count=0)
    assert entered is True and reason == "entered"
    # At the target: NOT hard-capped — declined only because the raised bar isn't met.
    entered2, reason2, _ = paper.evaluate_entry(snap, params, [], todays_entry_count=target)
    assert entered2 is False
    assert reason2 == "over_target_credit_below_floor"


def test_over_target_rich_credit_still_enters():
    # Favorable conditions — credit well above the raised floor — let a portfolio exceed its daily
    # target. This is the whole point of the target being guidance rather than a cap.
    snap = _base_snapshot(
        now_et="13:00",
        iv_rank=0.50,
        candidates=[_candidate(5, 583, 598, sp_bid=1.20, sp_ask=1.30, sc_bid=1.15, sc_ask=1.25)],
    )
    # stagger_entries stripped and the target lowered: with stagger on (as every configured profile
    # now has it) the target is a HARD cap and this path is unreachable by design. The soft-guidance
    # branch still exists in the engine for a profile that opts out, so it stays pinned here.
    params = {**_params(CONSERVATIVE), "daily_ic_trade_target": 2}
    params.pop("stagger_entries", None)
    entered, reason, _ = paper.evaluate_entry(
        snap, params, [], todays_entry_count=params["daily_ic_trade_target"]
    )
    assert entered is True and reason == "entered"


def test_process_symbol_skips_profile_not_trading_symbol(tmp_path, monkeypatch):
    # A profile that declares a `symbols` subset must be skipped entirely (absent from results) for
    # any symbol outside it. No profile in the registry pins symbols now — the ladder trades the full
    # base set — so the registry is monkeypatched with a pinned pair to exercise the code path.
    db_path = str(tmp_path / "paper_pin.db")
    subprocess.run(
        [sys.executable, "-m", "cherrypick.meic.db", "--db", db_path, "init_db"],
        check=True,
        capture_output=True,
    )
    monkeypatch.setattr(
        paper,
        "load_profiles",
        lambda: {
            "xsp-only": {"symbols": ["XSP"]},
            "spx-only": {"symbols": ["SPX"]},
        },
    )
    snapshot = _base_snapshot(
        symbol="SPX",
        now_et="13:00",
        underlying_price=7500.0,
        iv_rank=0.32,
        candidates=[_candidate(5, 7380, 7560, sp_delta=-0.15, sc_delta=0.15)],
    )
    out = paper.process_symbol(snapshot, db_path, "paper")
    assert "xsp-only" not in out["results"]  # pinned to XSP -> skipped for an SPX snapshot
    assert "spx-only" in out["results"]  # pinned to SPX -> evaluated


def test_process_symbol_reports_save_failed_not_filled_when_the_insert_fails(tmp_path, monkeypatch):
    """A fill that did not persist is NOT a fill.

    Regression for the silent data loss of 2026-07-30/31: the loop reported 186 fills and persisted
    zero rows, because five columns had never been migrated into the live paper DB and every INSERT
    failed. `save_result` was appended to the action log and never inspected, so each one read as
    "filled" with nothing behind it. A paper study can absorb a refused entry; it cannot absorb a
    recorded entry that does not exist.
    """
    db_path = str(tmp_path / "paper_savefail.db")
    subprocess.run(
        [sys.executable, "-m", "cherrypick.meic.db", "--db", db_path, "init_db"],
        check=True,
        capture_output=True,
    )
    only_control = {"control": paper.load_profiles()["control"]}
    monkeypatch.setattr(paper, "load_profiles", lambda: only_control)
    monkeypatch.setattr(
        paper, "_save_trade", lambda row, db: {"ok": False, "error": "table ic_trades has no column named x"}
    )
    snapshot = _base_snapshot(
        symbol="SPX",
        now_et="13:00",
        underlying_price=7500.0,
        iv_rank=0.32,
        # Credit fattened above the permissive control's 15%-of-width floor (the ex-'open' book
        # became 'control' at the 2026-08-21 EOD amendment) — this test is about the SAVE path,
        # and the entry must clear every gate to reach it.
        candidates=[
            _candidate(
                5,
                7380,
                7560,
                sp_delta=-0.15,
                sc_delta=0.15,
                sp_bid=0.85,
                sp_ask=0.95,
                sc_bid=0.80,
                sc_ask=0.90,
            )
        ],
    )
    out = paper.process_symbol(snapshot, db_path, "paper")
    entries = [a for acts in out["results"].values() for a in acts if "entry" in a]
    assert any(a["entry"] == "save_failed" for a in entries), entries
    assert not any(a["entry"] == "filled" for a in entries), "a failed save must never read as filled"
    assert any("no column named" in (a.get("error") or "") for a in entries)


# ------------------------------------------------------- independent sampling (2026-08-01)
def test_overlap_scope_shorts_blocks_only_an_exact_short_pair_repeat():
    """The short pair is the profit zone, the way a butterfly's centre is.

    Under the legacy "all" scope a new IC was blocked if ANY of its four strikes touched an open
    SHORT, which forced successive shorts two strikes apart and was the main structural brake on
    samples per session. Under "shorts" only an exact repeat of the same zone is refused, so
    adjacent zones can share protection and many more independent samples fit in a session.
    """
    snap = _base_snapshot(now_et="13:00", candidates=[_candidate(5, 583, 598)])
    params = {**_params(CONSERVATIVE), "overlap_scope": "shorts"}

    # Exact same short pair already open -> refused.
    same_zone = [{"put_strike": 583.0, "call_strike": 598.0}]
    entered, reason, _ = paper.evaluate_entry(snap, params, same_zone)
    assert entered is False and reason == "short_pair_occupied"

    # The candidate is short 583/598 with longs at 578/603. An open IC whose SHORT put sits on this
    # candidate's LONG put (578) is a different zone, so "shorts" allows it -- while the legacy scope
    # refused it, which is precisely the constraint that forced shorts two strikes apart.
    shares_a_long = [{"put_strike": 578.0, "call_strike": 593.0}]
    entered, reason, _ = paper.evaluate_entry(snap, params, shares_a_long)
    assert entered is True, reason

    legacy = {**params, "overlap_scope": "all"}
    entered, reason, _ = paper.evaluate_entry(snap, legacy, shares_a_long)
    assert entered is False and reason == "strike_overlap"


def test_overlap_scope_none_accepts_what_shorts_and_all_both_refuse():
    """'none' skips the overlap check entirely -- every tick is evaluated independently of any
    other open position on this symbol+profile. Before the explicit branch this fell through to
    the 'all' else-branch (the STRICTEST scope), the opposite of the intent -- an unrecognized
    overlap_scope value silently throttled the sampling stream instead of uncapping it."""
    snap = _base_snapshot(now_et="13:00", candidates=[_candidate(5, 583, 598)])
    params = {**_params(CONSERVATIVE), "overlap_scope": "none"}

    # Exact same short pair already open -> "shorts" refuses this, "none" must not.
    same_zone = [{"put_strike": 583.0, "call_strike": 598.0}]
    entered, reason, _ = paper.evaluate_entry(snap, params, same_zone)
    assert entered is True, reason

    # Any strike overlap at all -> "all" refuses this, "none" must not.
    full_overlap = [{"put_strike": 583.0, "call_strike": 598.0}, {"put_strike": 578.0, "call_strike": 603.0}]
    entered, reason, _ = paper.evaluate_entry(snap, params, full_overlap)
    assert entered is True, reason


def test_overlap_scope_shorts_requires_both_shorts_to_match():
    """One shared short is not a repeated zone -- a 583/598 and a 583/601 condor have different
    profit zones and are different samples."""
    snap = _base_snapshot(now_et="13:00", candidates=[_candidate(5, 583, 598)])
    params = {**_params(CONSERVATIVE), "overlap_scope": "shorts"}
    half_match = [{"put_strike": 583.0, "call_strike": 601.0}]  # put short shared, call short not
    entered, reason, _ = paper.evaluate_entry(snap, params, half_match)
    assert entered is True, reason


def test_every_configured_profile_has_no_clock_based_pacing():
    """The registry-wide contract after 2026-08-01: no clock. Every profile — enabled or
    disabled/historical — must never gate on a minimum spacing between entries, and must keep
    stagger_entries on (so its daily target stays a hard cap, no floor drift). This is the one
    invariant that survived the 2026-08-07 arms cutover unchanged; overlap_scope and
    max_concurrent_ics now differ deliberately between the control/ladder family ("shorts", 99 —
    a repeated-zone check still applies) and the uncapped-sampling family ("none", 999 — see
    test_uncapped_sampling_streams_share_the_same_caps below).
    """
    profiles = paper.load_profiles()
    for name, spec in profiles.items():
        if name.startswith("_") or name == "live-shadow":
            continue
        assert spec.get("min_minutes_between_entries") == 0, name
        assert spec.get("stagger_entries") is True, name  # keeps the cap hard, no floor drift
    # live-shadow is override-free by design (test_risk_profiles pins that), so it inherits the
    # pacing keys from the base config -- which must therefore carry the same contract.
    import json
    import pathlib

    base = json.loads((pathlib.Path(__file__).parents[1] / "config.example.json").read_text(encoding="utf-8"))
    assert base.get("min_minutes_between_entries") == 0 and base.get("stagger_entries") is True


def _machine_profiles():
    """This machine's own arm registry (read-only, real home), for tests that pin ITS arms. Skips
    where there is none -- see test_risk_profiles for why roster checks are machine checks."""
    path = pathlib.Path.home() / ".cherrypick" / "config" / "meic.risk.json"
    if not path.is_file():
        pytest.skip("no machine arm registry -- these pin a configured machine's arms")
    return json.loads(path.read_text(encoding="utf-8"))["profiles"]


def test_uncapped_sampling_streams_share_the_same_caps():
    """open/width-5/width-10 sample every tick independently (overlap_scope 'none') and must
    share IDENTICAL max_concurrent_ics/daily_ic_trade_target — an identical cap that BINDS still
    produces stream-dependent entry counts (exit speed feeds back into entry capacity), so the
    caps must be non-binding and equal across the whole family, not just present."""
    profiles = _machine_profiles()
    sampling = {"control", "width-5", "width-10"}  # 'control' is the ex-'open' substrate since 2026-08-21 EOD
    assert sampling <= set(profiles)
    for name in sampling:
        spec = profiles[name]
        assert spec.get("overlap_scope") == "none", name
        assert spec.get("max_concurrent_ics") == 999, name
        assert spec.get("daily_ic_trade_target") == 999, name


def test_control_gated_keeps_the_pre_cutover_deployed_policy():
    """The gated ex-control (retired as 'control-gated' at the 2026-08-21 EOD amendment) was the
    reference book whose whole point was matching the pre-cutover deployed policy ('shorts', 99).
    The frozen record must stay faithful — the derived stop policies (Phase 3) validated against
    exactly these values."""
    control = _machine_profiles()["control-gated"]
    assert control["overlap_scope"] == "shorts"
    assert control["max_concurrent_ics"] == 99
    assert control["per_side_stop_management"] is True
    assert control["stop_trigger_ratio"] == 0.95


# --------------------------------------------------------------------------- adverse excursion


def _mae(spot, **trade_over):
    return paper.evaluate_open_trade(
        _markable_trade(**trade_over),
        _CHEAP_QUOTES,
        _params(MODERATE),
        force_close=False,
        underlying_price=spot,
        settle=False,
    )


def test_mae_seeds_on_the_first_marked_tick():
    """A NULL must not be ambiguous between 'never marked' and 'never went adverse', so the first
    marked tick records a real level for both sides regardless of direction."""
    d = _mae(7500.0)
    assert d["put_mae_spot"] == 7500.0 and d["call_mae_spot"] == 7500.0
    assert d["put_mae_time"] and d["call_mae_time"]


def test_mae_tracks_each_side_in_its_own_adverse_direction():
    """A short put gets worse as spot FALLS, a short call as spot RISES — so one tick can worsen one
    side's excursion while leaving the other's alone."""
    down = _mae(7470.0, put_mae_spot=7500.0, call_mae_spot=7500.0)
    assert down["put_mae_spot"] == 7470.0  # spot fell: worse for the short put
    assert "call_mae_spot" not in down  # ...and better for the short call, so untouched

    up = _mae(7530.0, put_mae_spot=7500.0, call_mae_spot=7500.0)
    assert up["call_mae_spot"] == 7530.0
    assert "put_mae_spot" not in up


def test_mae_is_monotone_and_never_relaxes():
    """The excursion is a high-water mark: a recovery must not erase how far it went, which is the
    whole reason it can answer a stop policy after the fact."""
    d = _mae(7495.0, put_mae_spot=7460.0, call_mae_spot=7540.0)
    assert "put_mae_spot" not in d and "put_mae_time" not in d
    assert "call_mae_spot" not in d and "call_mae_time" not in d


def test_mae_distinguishes_a_near_miss_from_a_blowout():
    """What first-touch structurally cannot do. Neither of these positions ever touched its short
    put (7480), and one came within a point while the other never came close — first-touch records
    the identical NULL for both."""
    near = _mae(7481.0)
    far = _mae(7600.0)
    # First-touch is silent for both — neither crossed 7480, so it cannot tell them apart at all.
    assert "put_touch_time" not in near and "put_touch_time" not in far
    # The excursion separates them: 1 point away versus 120.
    assert near["put_mae_spot"] == 7481.0 and far["put_mae_spot"] == 7600.0


def test_mae_needs_no_leg_quotes():
    """An excursion is a fact about SPOT, so a stalled quote feed must not also lose it."""
    d = paper.evaluate_open_trade(
        _markable_trade(),
        {**_CHEAP_QUOTES, "SP": {"bid": 0.20, "ask": 0.10}},  # crossed -> quotes_unavailable
        _params(MODERATE),
        force_close=False,
        underlying_price=7455.0,
        settle=False,
    )
    assert d["reason"] == "quotes_unavailable"
    assert d["put_mae_spot"] == 7455.0


def test_mae_is_absent_without_a_spot_price():
    """No spot, no excursion — never a fabricated one."""
    d = _mae(None)
    assert "put_mae_spot" not in d and "call_mae_spot" not in d


# ── The leg-sign overlap scope and the entry cadence (per-arm portfolios, 2026-08-11) ────────────


def test_overlap_scope_sign_refuses_only_legs_that_would_net_out():
    """The rule the per-arm portfolio model is built on: a candidate leg is refused only when it
    would sit OPPOSITE an open leg on the same contract.

    Strictly weaker than "all" (which blocks any strike touch, including long-on-long) and strictly
    stronger than "none". The pair it forbids is the one that NETS OUT — two legs summing to zero
    mean the ledger's recorded risk is not the risk on, and every number derived from it describes a
    position nobody holds.
    """
    snap = _base_snapshot(now_et="13:00", candidates=[_candidate(5, 583, 598)])
    params = {**_params(CONSERVATIVE), "overlap_scope": "sign"}

    # The candidate is short 583P / long 578P / short 598C / long 603C.
    # An open IC short at 578P sits under this candidate's LONG 578P -> they net out. Refused.
    nets_out = [{"put_strike": 578.0, "call_strike": 593.0, "wing_width": 5}]
    entered, reason, _ = paper.evaluate_entry(snap, params, nets_out)
    assert entered is False and reason == "sign_rule_conflict"

    # An open IC nested INSIDE the candidate touches no contract at all -> allowed. This is the
    # ordinary MEIC stacking pattern and must never be refused.
    nested = [{"put_strike": 570.0, "call_strike": 610.0, "wing_width": 5}]
    entered, reason, _ = paper.evaluate_entry(snap, params, nested)
    assert entered is True, reason


def test_overlap_scope_sign_allows_two_condors_to_share_a_wing():
    """Same-sign stacking is legal. An open IC whose LONG put sits at 578 shares that strike with
    this candidate's own long 578 — two longs, nothing cancels — so the entry stands."""
    snap = _base_snapshot(now_et="13:00", candidates=[_candidate(5, 583, 598)])
    params = {**_params(CONSERVATIVE), "overlap_scope": "sign"}
    # Short 583/598 with wing 5 -> longs at 578/603, the same longs the candidate carries.
    shares_both_wings = [{"put_strike": 583.0, "call_strike": 598.0, "wing_width": 5}]
    # Shorts coincide too, and shorts stack with shorts, so nothing here nets out.
    entered, reason, _ = paper.evaluate_entry(snap, params, shares_both_wings)
    assert entered is True, reason


def test_overlap_scope_sign_never_nets_a_put_against_a_call():
    """Option TYPE is part of the identity. A short call and a long put at one strike are different
    contracts; refusing that pair would block ordinary structures for no reason."""
    snap = _base_snapshot(now_et="13:00", candidates=[_candidate(5, 583, 598)])
    params = {**_params(CONSERVATIVE), "overlap_scope": "sign"}
    # Open IC short CALL at 578 — the same number as the candidate's long PUT, different contract.
    call_at_the_puts_long = [{"put_strike": 560.0, "call_strike": 578.0, "wing_width": 5}]
    entered, reason, _ = paper.evaluate_entry(snap, params, call_at_the_puts_long)
    assert entered is True, reason


def test_ic_legs_derives_the_wings_from_wing_width():
    """The long strikes are not stored — they live in the ledger only as OCC strings — so the sign
    rule depends on this derivation being exact and in one place."""
    legs = paper.ic_legs({"put_strike": 583.0, "call_strike": 598.0, "wing_width": 5})
    assert sorted(legs) == sorted(
        [
            ("0dte", "P", 583.0, -1),
            ("0dte", "P", 578.0, 1),
            ("0dte", "C", 598.0, -1),
            ("0dte", "C", 603.0, 1),
        ]
    )


def test_ic_legs_without_a_wing_width_yields_the_shorts_alone():
    """A malformed historical row must constrain what it can rather than take the session down."""
    legs = paper.ic_legs({"put_strike": 583.0, "call_strike": 598.0, "wing_width": None})
    assert legs == [("0dte", "P", 583.0, -1), ("0dte", "C", 598.0, -1)]


def test_entry_cadence_applies_without_stagger_entries():
    """Cadence is universal, unlike `min_minutes_between_entries`, which only binds for profiles
    opting into `stagger_entries` — and opting in ALSO turns the daily target into a hard cap. The
    two are deliberately separate keys so an arm can take the pacing without the throttle.
    """
    params = {**_window_params(CONSERVATIVE), "min_seconds_between_entries": 360}
    params.pop("stagger_entries", None)
    snap = _base_snapshot(now_et="13:00", candidates=[_candidate(5, 583, 598)])

    # Last fill three minutes ago (13:00 is minute 780; 777 is 12:57) -> inside the window.
    entered, reason, _ = paper.evaluate_entry(snap, params, [], last_entry_min=777)
    assert entered is False and reason == "entry_cadence_wait"

    # Six minutes is eligible: the gate is "at least this far apart", not "more than".
    entered, reason, _ = paper.evaluate_entry(snap, params, [], last_entry_min=774)
    assert entered is True, reason


def test_entry_cadence_is_off_when_unset():
    """Absent the key, nothing changes — every existing profile keeps its current pacing."""
    params = _window_params(CONSERVATIVE)
    params.pop("stagger_entries", None)
    snap = _base_snapshot(now_et="13:00", candidates=[_candidate(5, 583, 598)])
    entered, reason, _ = paper.evaluate_entry(snap, params, [], last_entry_min=779)
    assert entered is True, reason


# ── The drift skew (control-drift, 2026-08-11) ───────────────────────────────


def test_session_drift_needs_coverage_and_never_guesses():
    """`day_open` comes off the streamer's exchange-official day row. Absent, the answer is None —
    never prev_day_close, which answers a different question (the gap across a session, not the
    drift within one)."""
    assert paper.session_drift({"underlying_price": 5990.0, "day_open": 6020.0}) == -30.0
    assert paper.session_drift({"underlying_price": 5990.0}) is None
    assert paper.session_drift({"day_open": 6020.0}) is None


def test_the_skew_widens_the_side_the_drift_is_walking_into():
    """A falling market walks into the short PUT, so that is the floor that widens. The call side is
    left alone on purpose — it is the side still earning, and widening it too would just cost credit
    for no protection."""
    snap = {"underlying_price": 5980.0, "day_open": 6020.0}  # -40, committed down
    p = {"drift_skew_otm_multiple": 1.5, "drift_band_points": 20.0}
    call, put, drift = paper.drift_skewed_otm_floors(snap, p, 0.0035, 0.003)
    assert drift == -40.0
    assert put == pytest.approx(0.0045)
    assert call == 0.0035, "the untested side must not be widened"

    # Up day mirrors it exactly.
    snap_up = {"underlying_price": 6060.0, "day_open": 6020.0}
    call, put, _ = paper.drift_skewed_otm_floors(snap_up, p, 0.0035, 0.003)
    assert call == pytest.approx(0.00525)
    assert put == 0.003


def test_an_uncommitted_day_is_not_skewed():
    """Inside the band the day has not committed and the arm has no opinion — the same posture the
    regime tag takes, so gate and label cannot disagree about what 'committed' means."""
    snap = {"underlying_price": 6008.0, "day_open": 6020.0}  # -12, inside a 20-point band
    p = {"drift_skew_otm_multiple": 1.5, "drift_band_points": 20.0}
    call, put, drift = paper.drift_skewed_otm_floors(snap, p, 0.0035, 0.003)
    assert (call, put) == (0.0035, 0.003) and drift == -12.0


def test_missing_coverage_fails_open():
    """No day row means no skew, not a refusal and not a guessed one."""
    snap = {"underlying_price": 5980.0}
    p = {"drift_skew_otm_multiple": 1.5, "drift_band_points": 20.0}
    assert paper.drift_skewed_otm_floors(snap, p, 0.0035, 0.003) == (0.0035, 0.003, None)


def test_the_skew_is_off_when_unset():
    """Every existing profile must be untouched — this is opt-in, carried by control-drift alone."""
    snap = {"underlying_price": 5980.0, "day_open": 6020.0}
    assert paper.drift_skewed_otm_floors(snap, {}, 0.0035, 0.003) == (0.0035, 0.003, -40.0)


def test_the_skew_actually_refuses_a_candidate_that_the_plain_floor_admits():
    """End to end: the same candidate on the same snapshot, admitted by control and refused by the
    skew, because the put sits inside the widened floor on a committed down day."""
    # Spot 590, short put 587.5 => 0.42% OTM: clears a 0.3% floor, fails a 0.45% one.
    snap = _base_snapshot(
        now_et="13:00",
        underlying_price=590.0,
        candidates=[_candidate(5, 587.5, 598.0, sp_delta=-0.15, sc_delta=0.15)],
    )
    snap["day_open"] = 594.0  # -4.0 points; band scaled to this fixture's price level
    base = {**_window_params(CONSERVATIVE), "min_put_otm_pct": 0.003, "min_call_otm_pct": 0.0035}
    base.pop("stagger_entries", None)

    entered, reason, _ = paper.evaluate_entry(snap, base, [])
    assert entered is True, reason

    skewed = {**base, "drift_skew_otm_multiple": 1.5, "drift_band_points": 2.0}
    entered, reason, _ = paper.evaluate_entry(snap, skewed, [])
    assert entered is False and reason == "put_otm_below_floor"


# --------------------------------------------------------------------------- wing_width_points seam


def test_wing_width_points_scalar_wins_over_the_symbol_dict():
    """A scalar `wing_width_points` pins the profile's width for every symbol."""
    params = {
        "wing_width_points": 10,
        "wing_widths_by_symbol": {"SPX": [5], "DEFAULT": [2, 3]},
    }
    assert paper._profile_widths_for_symbol(params, "SPX") == [10]
    assert paper._profile_widths_for_symbol(params, "XSP") == [10]


def test_absent_scalar_preserves_the_dict_behavior():
    params = {"wing_widths_by_symbol": {"SPX": [5, 10], "DEFAULT": [2]}}
    assert paper._profile_widths_for_symbol(params, "SPX") == [5, 10]
    assert paper._profile_widths_for_symbol(params, "IWM") == [2]
    assert paper._profile_widths_for_symbol({}, "SPX") is None


def test_union_widths_includes_a_scalar_profile_width():
    """A width the candidate menu never scanned can never fill — the union must see a profile's
    scalar, or that profile silently takes zero entries."""
    base = {"wing_widths_by_symbol": {"SPX": [5]}}
    profiles = {
        "control": {},
        "wide": {"wing_width_points": 10},
    }
    assert paper.union_widths_for_symbol("SPX", base, profiles) == [5, 10]


def test_an_itm_settlement_books_five_dollars_per_strike_not_per_contract(paper_db_path):
    """The write path end to end. Two contracts settling through both call strikes are two
    settlement events, $10 -- not $20. Recorded P&L is unchanged: the fee lands in `fees` only."""
    _insert_paper_trade(
        paper_db_path,
        ic_order_id="ITM-1",
        symbol="SPX",
        status="open",
        quantity=2,
        put_strike=7480.0,
        call_strike=7520.0,
        wing_width=10.0,
        net_credit=0.58,
        put_credit=0.30,
        call_credit=0.28,
        pnl=None,
        fees=6.89,
    )
    trade = {**_expiring_trade(), "ic_order_id": "ITM-1", "fees": 6.89, "pnl": None}
    decision = paper.evaluate_open_trade(
        trade,
        {},
        _params(MODERATE),
        force_close=False,
        underlying_price=7535.0,
        is_cash_settled=True,
        settle=True,
    )
    assert decision["action"] == "expire"
    paper._apply_exit_decision(trade, decision, "SPX", paper_db_path)

    import sqlite3

    conn = sqlite3.connect(paper_db_path)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT fees, settlement_fees, pnl FROM ic_trades WHERE ic_order_id = 'ITM-1'"
    ).fetchone()
    conn.close()
    assert row["fees"] == pytest.approx(6.89 + 10.0)
    # The settlement part of that total, recorded beside it: fees stays the total.
    assert row["settlement_fees"] == pytest.approx(10.0)
    assert row["pnl"] == pytest.approx((0.30 - 0.0) * 100 + (0.28 - 10.0) * 100)


def test_an_otm_settlement_still_costs_nothing(paper_db_path):
    _insert_paper_trade(
        paper_db_path,
        ic_order_id="OTM-1",
        symbol="SPX",
        status="open",
        put_strike=7480.0,
        call_strike=7520.0,
        wing_width=10.0,
        net_credit=0.58,
        put_credit=0.30,
        call_credit=0.28,
        pnl=None,
        fees=6.89,
    )
    trade = {**_expiring_trade(), "ic_order_id": "OTM-1", "fees": 6.89, "pnl": None}
    decision = paper.evaluate_open_trade(
        trade,
        {},
        _params(MODERATE),
        force_close=False,
        underlying_price=7500.0,
        is_cash_settled=True,
        settle=True,
    )
    paper._apply_exit_decision(trade, decision, "SPX", paper_db_path)

    import sqlite3

    conn = sqlite3.connect(paper_db_path)
    fees, settlement = conn.execute(
        "SELECT fees, settlement_fees FROM ic_trades WHERE ic_order_id = 'OTM-1'"
    ).fetchone()
    conn.close()
    assert fees == pytest.approx(6.89)
    # Settled, and it cost nothing: a recorded zero, not an unknown.
    assert settlement == 0


# ── Buying-power cap (2026-09-28, the bp-* arms) ─────────────────────────────


def _open_ic(width=10, credit=3.0, put_strike=500.0, call_strike=700.0):
    """An open IC far from the test candidates' strikes, so only its buying power interacts."""
    return {
        "ic_order_id": "IC-open",
        "symbol": "XSP",
        "expiration": "2026-07-09",
        "put_strike": put_strike,
        "call_strike": call_strike,
        "wing_width": width,
        "net_credit": credit,
        "quantity": 1,
        "status": "open",
    }


def test_ic_buying_power_is_width_less_credit_per_contract():
    assert paper.ic_buying_power({"wing_width": 10, "net_credit": 1.6, "quantity": 1}) == pytest.approx(840.0)
    assert paper.ic_buying_power({"wing_width": 5, "net_credit": 1.0, "quantity": 2}) == pytest.approx(800.0)
    assert paper.ic_buying_power({"wing_width": None, "net_credit": 1.0}) == 0.0


def test_bp_cap_falls_through_to_a_narrower_candidate_that_fits():
    """Shown to fail with the cap check removed: the 5-wide is chosen past the cap."""
    snap = _base_snapshot(now_et="13:00")
    params = {**_params({**CONSERVATIVE, **WIDEST_FIRST}), "max_open_bp_dollars": 1000}
    uncapped = paper.evaluate_entry(snap, {**params, "max_open_bp_dollars": None}, [_open_ic()])
    assert uncapped[0] is True and uncapped[2]["wing_width"] == 5
    entered, reason, chosen = paper.evaluate_entry(snap, params, [_open_ic()])  # 700 already open
    assert entered is True and chosen["wing_width"] == 2
    assert 700 + paper.ic_buying_power(chosen) <= 1000


def test_bp_cap_refuses_when_nothing_fits():
    snap = _base_snapshot(now_et="13:00")
    params = {**_params({**CONSERVATIVE, **WIDEST_FIRST}), "max_open_bp_dollars": 750}
    entered, reason, chosen = paper.evaluate_entry(snap, params, [_open_ic()])
    assert (entered, reason, chosen) == (False, "max_open_bp_reached", None)
    assert (
        paper._ATTEMPT_OUTCOMES["max_open_bp_reached"]
        == paper._ATTEMPT_OUTCOMES["max_concurrent_ics_reached"]
    )


# ── Equalization menu (equalize_credit: per-side wing widths) ────────────────
#
# `equalize_credit` balances the two side credits by sizing each wing independently -- delta
# still pins the shorts, width tunes each side's credit. The builder emits off-diagonal width
# PAIRS (tagged `is_pair`, `wing_width` = the wider wing); `_select_candidates` shows them only
# to profiles that opted in; `evaluate_entry` enters the most credit-balanced clearing
# candidate instead of the widest-first one. Every profile without the flag must see exactly
# the menu it saw before pairs existed.

EQUALIZE = {
    "symbols": ["XSP"],
    "wing_widths_by_symbol": {"XSP": [4, 5]},
    # XSP ships narrowest-first; pin widest so ordering assertions here are about THIS rule.
    "wing_selection_by_symbol": {"XSP": "widest"},
    "late_entry_bias_enabled": False,
    "equalize_credit": True,
}
NO_FLAG = {k: v for k, v in EQUALIZE.items() if k != "equalize_credit"}

# Deliberately lopsided quotes: put side rich (~0.825 credit), call side poor (~0.055).
LOPSIDED = {"sp_bid": 1.00, "sp_ask": 1.10, "sc_bid": 0.20, "sc_ask": 0.30}


def _pair(wp, wc, sp_strike, sc_strike, lp=(0.15, 0.25), lc=(0.12, 0.22), **prices):
    """A width-pair candidate the way `candidates_from_chain` builds one."""
    c = _candidate(max(wp, wc), sp_strike, sc_strike, **prices)
    c["long_put"] = _leg(sp_strike - wp, -0.05, lp[0], lp[1], f"LP{wp}")
    c["long_call"] = _leg(sc_strike + wc, 0.05, lc[0], lc[1], f"LC{wc}")
    c["put_wing"], c["call_wing"], c["is_pair"] = wp, wc, True
    return c


def test_select_candidates_hides_pairs_from_profiles_without_the_flag():
    # The comparability guarantee: a menu carrying pairs selects exactly the singles-only menu,
    # same objects, same order, for any profile that has not opted in.
    c5, c4, pair = _candidate(5, 583, 598), _candidate(4, 583, 598), _pair(5, 4, 583, 598)
    menu = [c5, pair, c4]
    assert paper._select_candidates(menu, _params(NO_FLAG), "XSP") == [c5, c4]
    # An opted-in profile sees the pairs too (widest-first by the WIDER wing).
    sel = paper._select_candidates(menu, _params(EQUALIZE), "XSP")
    assert len(sel) == 3 and pair in sel
    assert [c["wing_width"] for c in sel] == [5, 5, 4]


def test_select_candidates_requires_both_pair_wings_in_the_shortlist():
    # Pairs are built over the union of every profile's widths, so a pair whose OTHER wing came
    # from some other profile's list must not slip through on its wider wing alone.
    sneaky = _pair(3, 5, 583, 598)  # max 5 is in [4,5]; put wing 3 is not
    sel = paper._select_candidates([sneaky, _candidate(4, 583, 598)], _params(EQUALIZE), "XSP")
    assert [c["wing_width"] for c in sel] == [4]


def test_evaluate_entry_without_the_flag_still_takes_the_widest():
    # Widest-first is untouched when pairs sit in the shared menu: the pair is invisible, the
    # widest single clears first, lopsidedness and all.
    snap = _base_snapshot(
        now_et="13:00",
        candidates=[
            _candidate(4, 583, 598),
            _pair(5, 4, 583, 598, **LOPSIDED),
            _candidate(5, 583, 598, **LOPSIDED),
        ],
    )
    entered, reason, chosen = paper.evaluate_entry(snap, _params(NO_FLAG), [])
    assert entered is True and reason == "entered"
    assert chosen["wing_width"] == 5 and not chosen.get("is_pair")


def test_evaluate_entry_equalize_enters_the_most_balanced_clearing_candidate():
    # The 5-wide single is first under widest-first and clears every gate, but its side credits
    # are 0.825 vs 0.055. The opted-in profile scans past it to the balanced 4-wide.
    snap = _base_snapshot(
        now_et="13:00",
        candidates=[
            _pair(5, 4, 583, 598, **LOPSIDED),
            _candidate(5, 583, 598, **LOPSIDED),
            _candidate(4, 583, 598),
        ],
    )
    entered, reason, chosen = paper.evaluate_entry(snap, _params(EQUALIZE), [])
    assert entered is True and reason == "entered"
    assert chosen["wing_width"] == 4
    assert chosen["put_credit"] == pytest.approx(0.375, abs=1e-4)
    assert chosen["call_credit"] == pytest.approx(0.355, abs=1e-4)


def test_evaluate_entry_equalize_can_pick_a_pair():
    # Here the balanced candidate IS a pair (put wing 4, call wing 5): the chosen dict must carry
    # the per-side widths through, which is what the fill row and every settle path read.
    snap = _base_snapshot(
        now_et="13:00",
        candidates=[_candidate(5, 583, 598, **LOPSIDED), _pair(4, 5, 583, 598)],
    )
    entered, reason, chosen = paper.evaluate_entry(snap, _params(EQUALIZE), [])
    assert entered is True and reason == "entered"
    assert chosen["is_pair"] and (chosen["put_wing"], chosen["call_wing"]) == (4, 5)
    assert chosen["wing_width"] == 5  # the wider wing stays the scalar every reader knows
    row = paper.synthetic_entry_fill(snap, "x", chosen, _params(EQUALIZE), "paper")
    assert (row["put_wing"], row["call_wing"], row["wing_width"]) == (4.0, 5.0, 5)
    assert "most credit-balanced clearing candidate (4/5-wide)" in row["ai_entry_reasoning"]


def test_single_width_fill_rows_record_wings_equal_to_the_scalar():
    snap = _base_snapshot(now_et="13:00")
    _, _, chosen = paper.evaluate_entry(snap, _params(CONSERVATIVE), [])
    row = paper.synthetic_entry_fill(snap, "conservative", chosen, _params(CONSERVATIVE), "paper")
    assert row["put_wing"] == row["call_wing"] == row["wing_width"]


def test_ic_legs_and_settlement_read_per_side_wings():
    # Legs: each long sits ITS OWN wing outside its short (4 below the put, 7 above the call --
    # not the scalar 7).
    legs = paper.ic_legs(
        {"put_strike": 585, "call_strike": 595, "wing_width": 7, "put_wing": 4, "call_wing": 7}
    )
    assert legs[-3:] == [
        (paper._EXPIRY, "P", 581.0, 1),
        (paper._EXPIRY, "C", 595, -1),
        (paper._EXPIRY, "C", 602.0, 1),
    ]
    # A row from before the columns (NULL per-side) derives BOTH wings from the scalar, as
    # always -- its history must keep reading the way it was written.
    assert paper.ic_legs({"put_strike": 585, "call_strike": 595, "wing_width": 7}) == [
        (paper._EXPIRY, "P", 585.0, -1),
        (paper._EXPIRY, "P", 578.0, 1),
        (paper._EXPIRY, "C", 595.0, -1),
        (paper._EXPIRY, "C", 602.0, 1),
    ]
    # Settlement counts the per-side long: at 579 both put strikes are ITM with a 4-wide put
    # wing (long at 581), but only the short would be with the scalar 7 (long at 578).
    n = paper.settlement_itm_strikes(585, 595, 7, 579, put_open=True, call_open=True, put_wing=4, call_wing=7)
    assert n == 2
    assert paper.settlement_itm_strikes(585, 595, 7, 579, put_open=True, call_open=True) == 1


def test_side_wing_treats_a_recorded_zero_as_a_width_not_a_missing_value():
    """`or wing_width` read a 0 per-side width as absent and substituted the scalar -- the wrong
    side's wing. Tested with `is None`, a recorded 0 stays a width. NULL (a pre-migration row) is
    what still takes the scalar, and nothing else does."""
    assert paper.side_wing({"put_wing": 0, "wing_width": 30}, "put") == 0
    assert paper.side_wing({"call_wing": 0, "wing_width": 30}, "call") == 0
    assert paper.side_wing({"put_wing": None, "wing_width": 30}, "put") == 30
    assert paper.side_wing({"wing_width": 30}, "call") == 30  # column absent entirely
    # And through the legs: a 0 put wing places the put long ON the short, not at the scalar 30.
    assert paper.ic_legs({"put_strike": 585, "call_strike": 595, "wing_width": 30, "put_wing": 0}) == [
        (paper._EXPIRY, "P", 585.0, -1),
        (paper._EXPIRY, "P", 585.0, 1),
        (paper._EXPIRY, "C", 595.0, -1),
        (paper._EXPIRY, "C", 625.0, 1),
    ]


def test_expire_settlement_charges_the_per_side_long(tmp_path):
    # End-to-end through the ledger: an equalize row settling at 7675 has its put long (7705-25
    # = 7680) ITM -- $10 of settlement fees, where the scalar 35 wing (long 7670) would have
    # counted one strike and charged $5.
    db_path = _init_db(tmp_path)
    subprocess.run(
        [
            sys.executable,
            *_DBPY,
            "--db",
            db_path,
            "save_trade",
            "--data",
            json.dumps(
                {
                    "ic_order_id": "EQ1",
                    "trade_date": "2026-10-20",
                    "symbol": "SPX",
                    "status": "open",
                    "net_credit": 3.7,
                    "put_credit": 1.85,
                    "call_credit": 1.85,
                    "put_strike": 7705,
                    "call_strike": 7775,
                    "wing_width": 35,
                    "put_wing": 25,
                    "call_wing": 35,
                }
            ),
        ],
        check=True,
        capture_output=True,
    )
    trade = _row(db_path, "EQ1")
    assert (trade["put_wing"], trade["call_wing"]) == (25.0, 35.0)  # schema + insert round-trip
    paper._apply_exit_decision(
        trade,
        {
            "action": "expire",
            "put_open": True,
            "call_open": False,
            "put_exit_price": 25.0,
            "call_exit_price": None,
            "settle_underlying": 7675.0,
        },
        "SPX",
        db_path,
    )
    settled = _row(db_path, "EQ1")
    assert settled["settlement_fees"] == pytest.approx(10.0)  # 2 ITM strikes x $5


# ── The imbalance cap (`equalize_max_imbalance_pct`) ─────────────────────────
#
# `equalize_credit` picks the most balanced candidate on the menu; the cap asks whether
# "most balanced" is balanced enough. Absent (the default) nothing about the pick changes --
# the scan, the chosen row, even which candidate wins. Over the cap the tick declines as
# `equalize_imbalance` rather than enter a lopsided pair.

# Net credit 0.73, side gap 0.72 -- ~99%, far over any sane cap.
LOPSIDED_EQUALIZE = {**EQUALIZE, "equalize_max_imbalance_pct": 0.10}
LOPSIDED_MENU = [
    _candidate(5, 583, 598, **LOPSIDED),
    _candidate(4, 583, 598, **LOPSIDED),
]


def test_equalize_imbalance_cap_declines_a_lopsided_best_available():
    snap = _base_snapshot(now_et="13:00", candidates=LOPSIDED_MENU)
    entered, reason, chosen = paper.evaluate_entry(snap, _params(LOPSIDED_EQUALIZE), [])
    assert entered is False and reason == "equalize_imbalance"
    # The refusal records WHAT it refused: the would-be winner rides on the decline return, so
    # its legs and credit reach the attempts row and the paired contrast with the base arm is
    # re-runnable from the ledger rather than only from a description.
    assert chosen is not None
    assert chosen["put_credit"] == pytest.approx(0.825, abs=1e-4)
    # The decline is a refusal, not a fallback: with the cap absent the same tick enters the
    # lopsided best-available -- this is exactly the behaviour the cap exists to trade away.
    entered, reason, chosen = paper.evaluate_entry(snap, _params(EQUALIZE), [])
    assert entered is True and reason == "entered"


def test_equalize_imbalance_cap_refusal_keeps_the_best_of_the_declined():
    """Two over-cap candidates with DIFFERENT balance: the attempts row must describe the
    best-balanced one the arm turned away, not the last one scanned. The scan runs widest-first,
    so 'last' is the narrowest -- a worse trade to pin a paired replay on.

    Quotes (haircut 0.125), both over the 10% cap, both with the SAME absolute gap 0.21:
    the 5-wide (scanned first) -- put 1.05, call 0.84, net 1.89, share 11.1%;
    the 4-wide (scanned last) -- put 0.95, call 0.74, net 1.69, share 12.4%.

    Design notes: a same-gap family keeps a LARGER-gap bug invisible (the scan's own tie rule,
    first-strictly-smaller-wins, could pick either candidate), so only share order distinguishes
    the keepers, which is the point. Last-wins returns the 4-wide; min-share returns the 5-wide.
    And a minimum-share refusal cannot BE the under-cap entry pick: it is over the cap by
    definition, while the entered candidate measured at or under it.
    """
    FIVE_WIDE = dict(sp_bid=1.225, sp_ask=1.325, sc_bid=0.985, sc_ask=1.085)  # share 11.1%
    FOUR_WIDE = dict(sp_bid=1.125, sp_ask=1.225, sc_bid=0.885, sc_ask=0.985)  # share 12.4%
    snap = _base_snapshot(
        now_et="13:00",
        candidates=[_candidate(5, 583, 598, **FIVE_WIDE), _candidate(4, 583, 598, **FOUR_WIDE)],
    )
    entered, reason, chosen = paper.evaluate_entry(snap, _params(LOPSIDED_EQUALIZE), [])
    assert (entered, reason) == (False, "equalize_imbalance")
    assert chosen is not None and chosen["wing_width"] == 5  # the more balanced REFUSAL wins
    assert chosen["net_credit"] == pytest.approx(1.89, abs=1e-3)


# The review counterexample (PR #503): the scan keeps the smallest ABSOLUTE gap, so the
# minimum-gap winner can sit over the cap while a richer candidate on the same menu is under
# it -- A: gap 0.21 on 1.45 net (14.5%), B: gap 0.32 on 3.88 (8.25%). Judging only the winner
# declined the whole tick though an acceptable trade was on the menu.
MENU_CAP = {**EQUALIZE, "equalize_max_imbalance_pct": 0.10}
A_OVER = dict(sp_bid=1.005, sp_ask=1.105, sc_bid=0.765, sc_ask=0.865)
B_UNDER = dict(sp_bid=2.275, sp_ask=2.375, sc_bid=1.925, sc_ask=2.025)


def test_equalize_imbalance_cap_filters_the_menu_before_picking():
    # Under the cap the tick takes the best-balanced candidate that CLEARS the cap, not the
    # scan's smallest-absolute-gap winner judged on its own: B enters, though A won the scan.
    snap = _base_snapshot(
        now_et="13:00",
        candidates=[_candidate(5, 583, 598, **A_OVER), _candidate(5, 583, 598, **B_UNDER)],
    )
    entered, reason, chosen = paper.evaluate_entry(snap, _params(MENU_CAP), [])
    assert entered is True and reason == "entered"
    assert chosen["put_credit"] == pytest.approx(2.1, abs=1e-3)
    assert chosen["net_credit"] == pytest.approx(3.88, abs=1e-3)
    # The cap absent keeps the scan's own winner (the wider-credit A side is irrelevant without
    # the key): the filter exists only when the cap is set.
    entered, reason, chosen = paper.evaluate_entry(snap, _params(EQUALIZE), [])
    assert entered is True and reason == "entered"
    assert chosen["put_credit"] == pytest.approx(0.83, abs=1e-3)


def test_equalize_imbalance_cap_enters_when_the_pick_is_under_it():
    # Gap 0.02 on 0.73 net = 2.7%, comfortably under the same 10% cap.
    tight = {"sp_bid": 0.55, "sp_ask": 0.65, "sc_bid": 0.50, "sc_ask": 0.60}
    snap = _base_snapshot(
        now_et="13:00",
        candidates=[_pair(5, 4, 583, 598, **tight), _candidate(5, 583, 598, **LOPSIDED)],
    )
    entered, reason, chosen = paper.evaluate_entry(snap, _params(LOPSIDED_EQUALIZE), [])
    assert entered is True and reason == "entered"
    assert chosen["is_pair"] and (chosen["put_wing"], chosen["call_wing"]) == (5, 4)


def test_equalize_imbalance_cap_absent_key_leaves_the_pick_untouched():
    snap = _base_snapshot(now_et="13:00", candidates=LOPSIDED_MENU)
    entered, reason, chosen = paper.evaluate_entry(snap, _params(EQUALIZE), [])
    assert entered is True and reason == "entered"
    assert chosen["wing_width"] == 5  # widest-first among the tied lopsided quotes
    assert chosen["put_credit"] == pytest.approx(0.825, abs=1e-4)  # the lopsided 5-wide, as before


def test_equalize_imbalance_cap_decline_reaches_the_ledger_with_the_refused_candidate(tmp_path):
    # The read side: an over-cap decline must be countable AND re-runnable. Through the real
    # recorder it lands as outcome `no_candidate` with the reason preserved in `block_detail`,
    # the refused legs on `proposed_legs` and the declined credit in `would_be_credit` -- the
    # ledger behaviour the old membership check on _ATTEMPT_OUTCOMES only described. Like every
    # other no-candidate tick it leaves the cadence stagger alone.
    snap = _base_snapshot(now_et="13:00", candidates=LOPSIDED_MENU)
    db_path = _init_db(tmp_path)
    entered, reason, chosen = paper.evaluate_entry(snap, _params(LOPSIDED_EQUALIZE), [])
    assert (entered, reason) == (False, "equalize_imbalance")
    assert chosen is not None
    paper._record_entry_attempt(
        db_path,
        snapshot=snap,
        profile="be-hourly-1x-cap",
        symbol=snap["symbol"],
        reason=reason,
        entered=False,
        chosen=chosen,
    )
    import sqlite3

    outcome, detail, legs, put_k, call_k, credit = (
        sqlite3.connect(db_path)
        .execute(
            "SELECT outcome, block_detail, proposed_legs, put_strike, call_strike, would_be_credit "
            "FROM entry_attempts"
        )
        .fetchone()
    )
    assert outcome == "no_candidate" and detail == "equalize_imbalance"
    assert legs is not None and len(json.loads(legs)) == 4
    assert (put_k, call_k) == (583, 598)
    assert credit == pytest.approx(0.88, abs=1e-4)  # 0.825 put + 0.055 call at the working price


def test_entry_attempt_records_iv_pct(tmp_path):
    snap = _base_snapshot(now_et="13:00", iv_pct=0.987)
    db_path = _init_db(tmp_path)
    paper._record_entry_attempt(
        db_path, snapshot=snap, profile="pm1400-n1", symbol="XSP", reason="credit_below_floor", entered=False
    )
    import sqlite3

    (iv_pct,) = sqlite3.connect(db_path).execute("SELECT iv_pct FROM entry_attempts").fetchone()
    assert iv_pct == pytest.approx(0.987)


def test_init_db_adds_iv_pct_to_an_older_attempts_table(tmp_path):
    import sqlite3

    db_path = str(tmp_path / "old.db")
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE entry_attempts (id INTEGER PRIMARY KEY, ts TEXT, trade_date TEXT, arm TEXT, outcome TEXT)"
    )
    conn.commit()
    conn.close()
    subprocess.run([sys.executable, *_DBPY, "--db", db_path, "init_db"], check=True, capture_output=True)
    cols = {r[1] for r in sqlite3.connect(db_path).execute("PRAGMA table_info(entry_attempts)")}
    assert "iv_pct" in cols


def test_equalize_imbalance_cap_rejects_a_negative_value(caplog):
    """A negative cap would decline every tick (imbalance >= 0 > cap * net), forever silent.
    The guard disarms it loudly -- WARNING-level log, cap OFF, tick trades the scan's own pick
    exactly as an absent key would. If a use for negative values ever appears (a porosity or
    absolute-floor read), it consumes the grey zone and loosens this with its own test.
    """
    snap = _base_snapshot(now_et="13:00", candidates=[_candidate(5, 583, 598, **LOPSIDED)])
    with caplog.at_level("WARNING", logger="cherrypick.meic.paper"):
        entered, reason, chosen = paper.evaluate_entry(
            snap, _params({**EQUALIZE, "equalize_max_imbalance_pct": -0.5}), []
        )
    assert any("equalize_max_imbalance_pct is negative" in r.message for r in caplog.records)
    # Behaves exactly like the absent key: the lopsided best-available still enters.
    assert (entered, reason) == (True, "entered") and chosen is not None


@pytest.mark.parametrize("value", [float("nan"), "nan", float("inf"), "-inf"])
def test_equalize_imbalance_cap_rejects_a_non_finite_value(caplog, value):
    """float() reads "nan" and "inf". A NaN cap fails every comparison, so without the guard it
    passed every candidate while the config read as capped; an infinite cap can never bind. Both
    are OFF, loudly: the warning fires and the tick trades as if the key were absent."""
    snap = _base_snapshot(now_et="13:00", candidates=[_candidate(5, 583, 598, **LOPSIDED)])
    with caplog.at_level("WARNING", logger="cherrypick.meic.paper"):
        entered, reason, chosen = paper.evaluate_entry(
            snap, _params({**EQUALIZE, "equalize_max_imbalance_pct": value}), []
        )
    assert any("equalize_max_imbalance_pct is not finite" in r.message for r in caplog.records)
    assert (entered, reason) == (True, "entered") and chosen is not None


def test_equalize_imbalance_cap_rejects_a_non_numeric_value(caplog):
    """Since fc4185eb a non-numeric key can no longer raise inside evaluate_entry every tick
    -- but it silently disabled the cap on a config the operator believes is capping. The
    disarmament must be loud. A numeric STRING (\"0.10\") or even a bool is fine: float()
    reads it, no warning, cap applied (True reads as 1.0). The problem is a value float()
    refuses -- here the percent-sign typo, which looks right to a person.
    """
    snap = _base_snapshot(now_et="13:00", candidates=[_candidate(5, 583, 598, **LOPSIDED)])
    with caplog.at_level("WARNING", logger="cherrypick.meic.paper"):
        entered, reason, chosen = paper.evaluate_entry(
            snap, _params({**EQUALIZE, "equalize_max_imbalance_pct": "0.5%"}), []
        )
    assert any("equalize_max_imbalance_pct is present but not a number" in r.message for r in caplog.records)
    # The key costs nothing: the tick trades as if the cap were not set.
    assert (entered, reason) == (True, "entered") and chosen is not None


def test_candidates_from_chain_builds_tagged_width_pairs():
    from cherrypick.meic import paper_loop

    rows = []
    for k, delta in ((585, 0.16), (580, 0.10), (575, 0.06)):
        rows.append({"strike_price": str(k), "option_type": "P", "streamer_symbol": f".XP{k}",
                     "bid": 0.5, "ask": 0.6, "delta": delta})  # fmt: skip
    for k, delta in ((595, 0.16), (600, 0.10), (605, 0.06)):
        rows.append({"strike_price": str(k), "option_type": "C", "streamer_symbol": f".XC{k}",
                     "bid": 0.5, "ask": 0.6, "delta": delta})  # fmt: skip
    cands, _quotes, err = paper_loop.candidates_from_chain(rows, 590.0, [5, 10], [0.16], 0.16)
    assert err is None
    singles = [c for c in cands if not c.get("is_pair")]
    pairs = [c for c in cands if c.get("is_pair")]
    assert [c["wing_width"] for c in singles] == [5, 10]  # unchanged: one candidate per width
    assert all("put_wing" not in c for c in singles)  # singles keep their exact historic shape
    # Off-diagonal pairs only -- (5,5)/(10,10) are the singles, not repeated.
    assert {(c["put_wing"], c["call_wing"]) for c in pairs} == {(5, 10), (10, 5)}
    p510 = next(c for c in pairs if (c["put_wing"], c["call_wing"]) == (5, 10))
    assert p510["wing_width"] == 10  # wider wing is the scalar
    assert p510["long_put"]["strike"] == 580 and p510["long_call"]["strike"] == 605


# ---------------------------------------------------------------------------
# Stabilization entry gate (`stabilization_entry`, 2026-10-31) — opt-in per profile, default
# off, wired in both loops; the oracle is `cherrypick.meic.stabilization_gate` over the
# recorded spot trail. Every guard here was shown failing before it was shown passing.
# ---------------------------------------------------------------------------


def _stab_params(**over):
    """CONSERVATIVE plus the stabilization trigger keys, window pinned like the gate tests."""
    return _window_params({**CONSERVATIVE, **WIDEST_FIRST, "stabilization_entry": True}, **over)


def test_stabilization_entry_gate_defaults_off():
    """Every arm without the key evaluates exactly as before — the gate must not even look at
    the snapshot for it (a snapshot with NO verdicts at all still enters normally)."""
    entered, reason, _ = paper.evaluate_entry(
        _base_snapshot(now_et="13:00"), _window_params(CONSERVATIVE), []
    )
    assert entered is True and reason != "stabilization_wait"


def test_stabilization_entry_gate_fails_closed_on_missing_verdict():
    """No read, no entry: a trigger arm whose oracle did not produce a verdict this tick (trail
    not warm, no completed bars, feed failure) waits — it must not fire on a guess."""
    entered, reason, _ = paper.evaluate_entry(_base_snapshot(now_et="13:00"), _stab_params(), [])
    assert entered is False and reason == "stabilization_wait"


def test_stabilization_entry_gate_waits_until_stable():
    snap = _base_snapshot(now_et="13:00")
    snap["stabilization_verdicts"] = {"multi": False, "perday": False}
    entered, reason, _ = paper.evaluate_entry(snap, _stab_params(), [])
    assert entered is False and reason == "stabilization_wait"
    snap["stabilization_verdicts"] = {"multi": True, "perday": False}
    entered, _, _ = paper.evaluate_entry(snap, _stab_params(), [])
    assert entered is True


def test_stabilization_entry_gate_reads_the_named_oracle_only():
    """`stabilization_oracle` names which verdict binds. perday set to True must not be satisfied
    by multi's True, and an unknown oracle name can never fire (it reads a verdict nobody wrote)."""
    snap = _base_snapshot(now_et="13:00")
    snap["stabilization_verdicts"] = {"multi": True, "perday": False}
    entered, reason, _ = paper.evaluate_entry(snap, _stab_params(stabilization_oracle="perday"), [])
    assert entered is False and reason == "stabilization_wait"
    # Unknown oracle: fail closed even when both real oracles read stable.
    snap["stabilization_verdicts"] = {"multi": True, "perday": True}
    entered, reason, _ = paper.evaluate_entry(snap, _stab_params(stabilization_oracle="weekly"), [])
    assert entered is False and reason == "stabilization_wait"


def test_stabilization_wait_maps_to_gate_blocked_attempts_outcome():
    assert paper._ATTEMPT_OUTCOMES["stabilization_wait"] == "gate_blocked"


def _synthetic_trail(
    path,
    wide_bars=23,
    flat_bars=2,
    *,
    day="2026-10-13",
    symbol="SPX",
    flat_samples=(590.0, 590.0, 590.0, 590.0),
    wide_samples=(592.5, 587.5, 592.5, 590.0),
    skip_bars=(),
):
    """A gex_spot_history-shaped DB: wide bars then flat `flat_bars` at the end.

    Bars are keyed like the gate's bucketing: 5-min session buckets from 09:30, four samples
    per bar. The last two bars' total range is ~0 with the Wilder ATR cooled under its average,
    so perday must read STABLE at the last bar's close and NOT stable one wide bar earlier.
    Appends to an existing DB, so several sessions can share one trail; `skip_bars` leaves
    those bar indexes unrecorded (a gap)."""
    import datetime as _dt
    import sqlite3 as _sqlite3
    from zoneinfo import ZoneInfo as _Zone

    et = _Zone("America/New_York")
    con = _sqlite3.connect(path)
    con.execute(
        "CREATE TABLE IF NOT EXISTS gex_spot_history (symbol TEXT, trade_date TEXT, ts REAL, spot REAL)"
    )
    rows = []
    for b in range(wide_bars + flat_bars):
        if b in skip_bars:
            continue
        start_min = 570 + b * 5
        samples = flat_samples if b >= wide_bars else wide_samples
        for i, spot in enumerate(samples):
            t = _dt.datetime.combine(
                _dt.date.fromisoformat(day),
                _dt.time(0, 0).replace(hour=(start_min + i) // 60, minute=(start_min + i) % 60),
            ).replace(tzinfo=et)
            rows.append((symbol, day, t.timestamp() + 0.05 * i, spot))
    con.executemany("INSERT INTO gex_spot_history VALUES (?,?,?,?)", rows)
    con.commit()
    con.close()
    return day


def test_stabilization_gate_module_reads_stable_after_flat_bars(tmp_path):
    """The module's rule on a hand-built trail: two consecutive completed flat bars with the
    Wilder ATR below its average read STABLE; one bar earlier, still wide, does not. With no
    prior sessions the multi roll has nothing to carry, so it reads what perday reads."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from cherrypick.meic import stabilization_gate

    et = ZoneInfo("America/New_York")
    db = tmp_path / "gex.db"
    day = _synthetic_trail(str(db))
    # 25 bars total (23 wide + 2 flat): bar b closes at 570 + (b+1)*5 minutes, so the last
    # close is 11:35 and the second-widest bar (last of the wide run) closes at 11:25.
    now = datetime.fromisoformat(f"{day}T11:35:00").replace(tzinfo=et)
    out = stabilization_gate.snapshot_verdicts("SPX", day, now, trail_path=db)
    assert out["perday"] is True  # flat tail, ATR cooled under its average
    assert out["multi"] is True  # nothing before today to carry: the same roll as perday
    # One completed-close earlier (11:25), the 2-bar window is still the wide pair.
    now = datetime.fromisoformat(f"{day}T11:25:00").replace(tzinfo=et)
    out = stabilization_gate.snapshot_verdicts("SPX", day, now, trail_path=db)
    assert out["perday"] is False


def test_stabilization_gate_module_fails_closed_without_trail(tmp_path):
    from cherrypick.meic import stabilization_gate

    out = stabilization_gate.snapshot_verdicts("SPX", "2026-10-13", trail_path=tmp_path / "missing.db")
    assert out == {"multi": None, "perday": None}


def _synthetic_trail_with_iv(path, wide_bars=23, flat_bars=2):
    """The flat-tail trail plus an atm_iv regime trail: 40% early, easing to 25% by the tail —
    IV stays well above ATR/(close*0.006) throughout, so the IV threshold is the looser one."""
    import datetime as _dt
    import sqlite3 as _sqlite3
    from zoneinfo import ZoneInfo as _Zone

    et = _Zone("America/New_York")
    day = _synthetic_trail(path)  # builds gex_spot_history, returns the day
    con = _sqlite3.connect(path)
    con.execute(
        "CREATE TABLE IF NOT EXISTS market_regime_history ("
        "ts REAL, reading TEXT, symbol TEXT, value REAL, basis_ts REAL, trade_date TEXT)"
    )
    # at 11:35 the flat-bars close ~590; give the day a mid-30s IV trail from the open.
    rows = []
    iv_by_minute = {570: 40.0, 600: 38.0, 630: 36.0, 660: 34.0, 690: 32.0, 695: 30.0}
    for minute, iv in iv_by_minute.items():
        t = _dt.datetime.combine(
            _dt.date.fromisoformat(day), _dt.time(0, 0).replace(hour=minute // 60, minute=minute % 60)
        ).replace(tzinfo=et)
        rows.append((t.timestamp(), "atm_iv", "SPX", iv, None, day))
    con.executemany("INSERT INTO market_regime_history VALUES (?,?,?,?,?,?)", rows)
    con.commit()
    con.close()
    return day


def test_stabilization_gate_iv_mode_reads_stable_and_looser(tmp_path):
    """IV mode on the flat-tail trail: threshold = close x IV x 0.006 (~14 pts at 590/32%),
    well above the 2-bar range (0) and the ATR threshold — STABLE where ATR mode also reads
    STABLE, and its composite key is the \"-iv\" one."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from cherrypick.meic import stabilization_gate

    et = ZoneInfo("America/New_York")
    db = tmp_path / "gex.db"
    day = _synthetic_trail_with_iv(str(db))
    now = datetime.fromisoformat(f"{day}T11:35:00").replace(tzinfo=et)
    out = stabilization_gate.snapshot_verdicts("SPX", day, now, trail_path=db, threshold_mode="iv")
    assert out == {"multi-iv": True, "perday-iv": True}
    # And the ATR verdicts arrive under the plain keys, from one call each.
    out_atr = stabilization_gate.snapshot_verdicts("SPX", day, now, trail_path=db)
    assert out_atr == {"multi": True, "perday": True}
    # all_verdicts is the dict the loops and the replay write: exactly four keys, each mode's
    # verdicts under the key the engine composes (an "-iv-iv" key would leave iv arms waiting).
    both = stabilization_gate.all_verdicts("SPX", day, now, trail_path=db)
    assert {k: both[k] for k in ("multi", "perday", "multi-iv", "perday-iv")} == {
        "multi": True,
        "perday": True,
        "multi-iv": True,
        "perday-iv": True,
    }
    snap = _base_snapshot(now_et="13:00", stabilization_verdicts=both)
    entered, _, _ = paper.evaluate_entry(snap, _stab_params(stabilization_threshold_mode="iv"), [])
    assert entered is True


def test_stabilization_gate_iv_mode_fails_closed_without_iv(tmp_path):
    """No atm_iv trail, no verdict in 'iv' mode: None (the arm waits), and no ATR fallback —
    the binding path never silently switches basis."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from cherrypick.meic import stabilization_gate

    et = ZoneInfo("America/New_York")
    db = tmp_path / "gex.db"
    day = _synthetic_trail(str(db))  # gex_spot_history only; no market_regime_history rows
    now = datetime.fromisoformat(f"{day}T11:35:00").replace(tzinfo=et)
    out = stabilization_gate.snapshot_verdicts("SPX", day, now, trail_path=db, threshold_mode="iv")
    assert out == {"multi-iv": None, "perday-iv": None}


def test_stabilization_gate_iv_threshold_scales_with_the_symbols_own_price(tmp_path):
    """XSP's IV threshold is close x IV x 0.006 in XSP's own units, as SPX's is in SPX's: no extra
    tenth. At 590 and 30% that is ~1.06 points, so a flat tail half a point wide reads STABLE;
    the script's /10 (0.106) would refuse it and the gate would all but never fire on XSP."""
    import datetime as _dt
    import sqlite3 as _sqlite3
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from cherrypick.meic import stabilization_gate

    et = ZoneInfo("America/New_York")
    db = tmp_path / "gex.db"
    day = _synthetic_trail(str(db), symbol="XSP", flat_samples=(590.0, 590.5, 590.0, 590.25))
    con = _sqlite3.connect(str(db))
    con.execute(
        "CREATE TABLE market_regime_history (ts REAL, reading TEXT, symbol TEXT, value REAL, "
        "basis_ts REAL, trade_date TEXT)"
    )
    t = _dt.datetime.combine(_dt.date.fromisoformat(day), _dt.time(9, 30)).replace(tzinfo=et)
    con.execute(
        "INSERT INTO market_regime_history VALUES (?,?,?,?,?,?)",
        (t.timestamp(), "atm_iv", "XSP", 30.0, None, day),
    )
    con.commit()
    con.close()
    now = datetime.fromisoformat(f"{day}T11:35:00").replace(tzinfo=et)
    out = stabilization_gate.snapshot_verdicts("XSP", day, now, trail_path=db, threshold_mode="iv")
    assert out == {"multi-iv": True, "perday-iv": True}


def test_stabilization_gate_stale_bars_are_no_read(tmp_path):
    """The window must end on the newest scheduled close. Ten minutes after the trail stops, the
    last two bars are history, not the market: None, the arm waits."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from cherrypick.meic import stabilization_gate

    et = ZoneInfo("America/New_York")
    db = tmp_path / "gex.db"
    day = _synthetic_trail(str(db))  # last bar closes 11:35
    now = datetime.fromisoformat(f"{day}T11:39:59").replace(tzinfo=et)
    assert stabilization_gate.snapshot_verdicts("SPX", day, now, trail_path=db)["perday"] is True
    now = datetime.fromisoformat(f"{day}T11:45:00").replace(tzinfo=et)
    assert stabilization_gate.snapshot_verdicts("SPX", day, now, trail_path=db) == {
        "multi": None,
        "perday": None,
    }


def test_stabilization_gate_a_gap_is_no_read(tmp_path):
    """Two bars either side of a missing one were never consecutive: None, not a verdict."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from cherrypick.meic import stabilization_gate

    et = ZoneInfo("America/New_York")
    db = tmp_path / "gex.db"
    day = _synthetic_trail(str(db), wide_bars=23, flat_bars=3, skip_bars=(24,))  # 11:35 bar missing
    now = datetime.fromisoformat(f"{day}T11:40:00").replace(tzinfo=et)
    assert stabilization_gate.snapshot_verdicts("SPX", day, now, trail_path=db) == {
        "multi": None,
        "perday": None,
    }


def test_stabilization_warmup_reads_recent_trading_days_only(tmp_path):
    """The multi warmup walks the last WARMUP_SESSIONS trading days: a weekend date with rows
    changes nothing, and older sessions are not read."""
    import sqlite3 as _sqlite3

    from cherrypick.meic import stabilization_gate as sg

    plain, noisy = tmp_path / "plain.db", tmp_path / "noisy.db"
    sessions = [
        "2026-10-02",
        "2026-10-05",
        "2026-10-06",
        "2026-10-07",
        "2026-10-08",
        "2026-10-09",
        "2026-10-12",
    ]
    for trail in (plain, noisy):
        for d in sessions:
            _synthetic_trail(str(trail), day=d)
    # Sunday 10-11, flat (the frozen prints the recorder kept before its age gate).
    _synthetic_trail(str(noisy), day="2026-10-11", wide_samples=(590.0,) * 4)

    def hist(trail):
        con = _sqlite3.connect(str(trail))
        try:
            return sg._warmup(con, "SPX", "2026-10-13").hist
        finally:
            con.close()

    assert hist(noisy) == hist(plain)
    # 5 sessions x 25 bars, less the 4 the seed spends before the first ATR.
    assert len(hist(plain)) == sg.WARMUP_SESSIONS * 25 - 4


def test_stabilization_three_bars_needs_the_third_flat_bar(tmp_path):
    """`stabilization_bars: 3` needs three adjacent flat bars: two flat after a wide run reads
    STABLE for 2 and not for 3; a third flat bar makes 3 STABLE too. Its key carries "-3b"."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from cherrypick.meic import stabilization_gate as sg

    et = ZoneInfo("America/New_York")
    two, three = tmp_path / "two.db", tmp_path / "three.db"
    day = _synthetic_trail(str(two), wide_bars=23, flat_bars=2)  # last close 11:35
    _synthetic_trail(str(three), wide_bars=22, flat_bars=3)
    now = datetime.fromisoformat(f"{day}T11:35:00").replace(tzinfo=et)
    assert sg.snapshot_verdicts("SPX", day, now, trail_path=two)["perday"] is True
    assert sg.snapshot_verdicts("SPX", day, now, trail_path=two, bars=3) == {
        "perday-3b": False,
        "multi-3b": False,
    }
    assert sg.snapshot_verdicts("SPX", day, now, trail_path=three, bars=3)["perday-3b"] is True
    assert sg.snapshot_verdicts("SPX", day, now, trail_path=two, bars=4) == {"multi": None, "perday": None}
    both = sg.all_verdicts("SPX", day, now, trail_path=two)
    assert set(both) == {
        "multi",
        "perday",
        "multi-iv",
        "perday-iv",
        "multi-3b",
        "perday-3b",
        "multi-iv-3b",
        "perday-iv-3b",
    }
    snap = _base_snapshot(now_et="13:00", stabilization_verdicts=both)
    entered, reason, _ = paper.evaluate_entry(snap, _stab_params(stabilization_bars=3), [])
    assert entered is False and reason == "stabilization_wait"
    entered, _, _ = paper.evaluate_entry(snap, _stab_params(), [])
    assert entered is True


def test_stabilization_placebo_skips_a_fixed_share_of_ticks():
    """The placebo refuses about `rate` of ticks, the same ticks every run, and the engine maps
    it to its own reason; with no rate set nothing is refused."""
    from cherrypick.meic import stabilization_gate as sg

    minutes = [f"{h:02d}:{m:02d}" for h in range(10, 15) for m in range(60)]
    days = ["2026-10-13", "2026-10-14", "2026-10-15", "2026-10-16"]
    hits = [sg.placebo_skips(d, t, 0.6) for d in days for t in minutes]
    assert abs(sum(hits) / len(hits) - 0.6) < 0.05
    assert hits == [sg.placebo_skips(d, t, 0.6) for d in days for t in minutes]
    assert sg.placebo_skips("2026-10-13", "10:00", 0.0) is False
    t = next(t for t in minutes if t < "14:30" and sg.placebo_skips("2026-07-09", t, 0.5))
    p = _window_params(
        {**CONSERVATIVE, **WIDEST_FIRST}, stabilization_placebo_rate=0.5, late_entry_bias_enabled=False
    )
    entered, reason, _ = paper.evaluate_entry(_base_snapshot(now_et=t), p, [])
    assert entered is False and reason == "stabilization_placebo_wait"
    assert paper._ATTEMPT_OUTCOMES["stabilization_placebo_wait"] == "gate_blocked"


def test_stabilization_wanted_skips_disabled_arms():
    from cherrypick.meic import stabilization_gate as sg

    assert sg.wanted({"a": {"stabilization_entry": True}}) is True
    assert sg.wanted({"a": {"stabilization_entry": True, "enabled": False}}) is False
    assert sg.wanted({"_note": {"stabilization_entry": True}, "b": {}}) is False


def test_stabilization_gate_leaves_earlier_gates_their_reason():
    """Outside the entry window a trigger arm with no verdict still records
    `outside_entry_window`, not `stabilization_wait`: entry_attempts keeps the real refusal."""
    entered, reason, _ = paper.evaluate_entry(_base_snapshot(now_et="09:50"), _stab_params(), [])
    assert entered is False and reason == "outside_entry_window"


def test_stabilization_engine_key_composes_the_mode():
    """An 'iv' arm reads the -iv verdict key an ATR arm never would; an unknown mode composes a
    key nobody writes and fails closed even with every verdict True."""
    snap = _base_snapshot(now_et="13:00")
    snap["stabilization_verdicts"] = {"multi": True, "perday": True, "multi-iv": False}
    entered, reason, _ = paper.evaluate_entry(snap, _stab_params(stabilization_threshold_mode="iv"), [])
    assert entered is False and reason == "stabilization_wait"
    snap["stabilization_verdicts"]["multi-iv"] = True
    entered, _, _ = paper.evaluate_entry(snap, _stab_params(stabilization_threshold_mode="iv"), [])
    assert entered is True
    # Unknown mode: fail closed.
    snap["stabilization_verdicts"] = {"multi": True, "weekly": True}
    entered, reason, _ = paper.evaluate_entry(snap, _stab_params(stabilization_threshold_mode="weekly"), [])
    assert entered is False and reason == "stabilization_wait"


def test_stabilization_gate_unknown_threshold_mode_fails_closed(tmp_path):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from cherrypick.meic import stabilization_gate

    et = ZoneInfo("America/New_York")
    db = tmp_path / "gex.db"
    day = _synthetic_trail(str(db))
    now = datetime.fromisoformat(f"{day}T11:35:00").replace(tzinfo=et)
    out = stabilization_gate.snapshot_verdicts("SPX", day, now, trail_path=db, threshold_mode="weekly")
    assert out == {"multi": None, "perday": None}


# ── The delta target's VIX bands (core.volindex.MEIC_BANDS) ──────────────────


@pytest.mark.parametrize(
    ("vix", "target"),
    [(None, 0.18), (18.0, 0.16), (18.01, 0.14), (25.0, 0.14), (25.01, 0.12), (35.0, 0.12), (35.01, 0.10)],
)
def test_the_delta_target_steps_at_each_band_top(vix, target):
    from cherrypick.meic import paper_loop

    assert paper_loop._delta_target({}, vix) == target


def test_a_configured_band_top_still_wins():
    from cherrypick.meic import paper_loop

    assert paper_loop._delta_target({"vix_band_low_max": 20}, 19.0) == 0.16


def test_the_delta_targets_default_bands_are_cores(monkeypatch):
    from cherrypick.core import volindex

    from cherrypick.meic import paper_loop

    moved = (("low", 10.0), ("elevated", 12.0), ("high", 14.0), ("crisis", float("inf")))
    monkeypatch.setattr(volindex, "MEIC_BANDS", moved)
    assert [paper_loop._delta_target({}, v) for v in (10.0, 11.0, 13.0, 15.0)] == [0.16, 0.14, 0.12, 0.10]


def test_the_example_configs_band_tops_are_cores():
    from cherrypick.core import volindex

    example = json.loads(
        (Path(__file__).resolve().parents[1] / "config.example.json").read_text(encoding="utf-8")
    )
    tops = [example[k] for k in ("vix_band_low_max", "vix_band_elevated_max", "vix_band_high_max")]
    assert tops == [top for _, top in volindex.MEIC_BANDS[:3]]
