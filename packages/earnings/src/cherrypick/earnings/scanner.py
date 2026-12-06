"""Strategy-agnostic earnings-signal engine, shared by every strategy in
src/strategies/. Nothing in this file assumes iron flies specifically --
calendar lookup, average volume, IV/RV ratio, historical winrate, generic
option-chain ATM/wing helpers, and candidate ranking/position selection
are all reusable by any earnings-vol strategy added later.

Strategy-specific screening thresholds, order construction, and tiering
logic live in src/strategies/<strategy_name>.py (see strategies/iron_fly.py
for the first and currently only implementation), which import from this
module rather than duplicating it.


Commands (see docs/reference.md's Tool Reference):
  get_calendar --date MM/DD/YYYY
  get_iv_rv --symbol X
  get_winrate --symbol X [--lookback_quarters N]
"""

import argparse
import json
import sys
import threading
import time
from datetime import date as _date
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from cherrypick.core import calendar as _calendar
from cherrypick.core import clock as _clock
from cherrypick.core import structures
from cherrypick.core.livepositions import parse_occ

from cherrypick.earnings import paths as _paths
from cherrypick.earnings import time_spread as _time_spread

TIMING_AMC = "After market close"
TIMING_BMO = "Before market open"

# What the code takes for a setting the config leaves out, read where the setting is: the top
# level's, then a strategy's screen, then the two shared exits.
MODULE_DEFAULTS = {
    "winrate_lookback_quarters": 8,
    "max_concurrent_earnings_positions": 3,
    "move_tail_multiple": 2.0,
}
SCREEN_DEFAULTS = {"require_weekly_options": True, "skew_delta_target": 0.25}
CREDIT_EXIT_DEFAULTS = {"profit_target_pct": 0.10, "stop_loss_credit_multiple": 2.0}
DEBIT_EXIT_DEFAULTS = {"profit_target_pct": 0.25, "stop_loss_pct_of_debit": 0.40}


def winrate_lookback(config: dict) -> int:
    """How many past quarters the win rate and the move history look back over."""
    return config.get("winrate_lookback_quarters", MODULE_DEFAULTS["winrate_lookback_quarters"])


def _load_config(profile: str | None = None) -> dict:
    """Load config.json, merge strategy_defaults + the symbol_screen levels
    into each strategy's sub-config, and return it.

    Layering for a strategy's sub-config (later wins): strategy_defaults ->
    per-strategy config. The top-level `symbol_screen` block -- the per-soft-
    criterion accept level (see apply_soft_criteria) -- rides along on each
    strategy's sub-config as `_symbol_screen`, so the pure apply_tiering
    functions can read it without a second argument.

    `profile` is accepted but ignored: the named risk-profile ladder
    (conservative/balanced/aggressive) was removed in favor of a single
    configurable accept bar. The parameter is retained only so existing call
    sites keep working.
    """
    with open(_paths.config_path()) as f:
        return merged_config(json.load(f))


def merged_config(config: dict) -> dict:
    """`config` with each strategy's sub-config laid over `strategy_defaults` and carrying the screen
    levels, as `_load_config` reads it (its docstring has the layering). Reads no file: `config` is
    changed in place and returned, as `_load_config` did with the file it read, so pass a copy to keep
    one."""
    defaults = config.get("strategy_defaults", {})
    screen = config.get("symbol_screen", {})
    for strategy_name, strategy_config in config.get("strategies", {}).items():
        merged = {**defaults, **strategy_config}
        merged["_symbol_screen"] = screen
        config["strategies"][strategy_name] = merged
    return config


def fetch_dolthub_calendar(date: str, config: dict) -> list[dict]:
    """Query a locally-running `dolt sql-server` for post-no-preference/earnings.

    Requires `dolt clone post-no-preference/earnings && cd earnings && dolt sql-server`
    running separately (see README's DoltHub setup notes) and
    `pip install mysql-connector-python`.

    Schema verified live against the DoltHub SQL API (2026-07-06):
    earnings_calendar(act_symbol varchar(64), date date, "when" text),
    e.g. `('EPAC', '2026-07-07', 'After market close')`. `when` is a MySQL
    reserved word and must stay backtick-quoted in the query.
    """
    conn = _dolt_connect(config, config.get("dolthub_database", "earnings"))
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            "SELECT act_symbol AS symbol, date, `when` AS timing FROM earnings_calendar WHERE date = %s",
            (date,),
        )
        return cur.fetchall()
    finally:
        conn.close()


def fetch_dolthub_calendar_range(start: _date, end: _date, config: dict) -> list[dict]:
    """Like `fetch_dolthub_calendar`, but every row between `start` and `end` inclusive, across
    every symbol Dolt covers -- for a multi-day forward preview (see `symbol_watch.py`) rather
    than a single scan date. A symbol reporting more than once in the window (practically never)
    yields one row per date; the caller decides how to collapse that."""
    conn = _dolt_connect(config, config.get("dolthub_database", "earnings"))
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            "SELECT act_symbol AS symbol, date, `when` AS timing FROM earnings_calendar "
            "WHERE date BETWEEN %s AND %s",
            (start.isoformat(), end.isoformat()),
        )
        return cur.fetchall()
    finally:
        conn.close()


def fetch_entry_window_calendar(
    config: dict,
    today: _date | None = None,
    *,
    assume_amc_for: set[str] | None = None,
) -> list[dict]:
    """Merges today's After-market-close earnings with the NEXT TRADING DAY's
    Before-market-open earnings into one entry-window candidate list --
    generalizes the merge that previously only existed as CLAUDE.md prose
    (the old "merge two calendar dates" rule, iron_fly-specific) into
    shared, testable code any strategy/orchestrator can call.

    A same-day BMO report already happened this morning and must not be
    re-entered; a report on the next session's morning is still ahead of us
    this afternoon -- same reasoning the earlier entry rules documented,
    just executable now instead of hand-derived each time.

    **Next trading day, not `today + 1`.** A calendar day was silently wrong every
    Friday: the BMO half of the window landed on Saturday, a date the earnings
    calendar has no rows for, so Friday afternoon could never see a Monday-morning
    reporter. Holidays did the same thing less predictably.

    **Missing `when` values (`assume_amc_for`).** The Dolt earnings calendar's
    `when` column is populated by a third-party dataset and its coverage decays:
    it ran ~90% populated through mid-July 2026 and reached 0.4% by 2026-08-12
    (247 of 248 rows NULL), which collapsed the entry universe from ~50 names a
    night to one or two and silently dropped names like CSCO on its own earnings
    day. Requiring an exact timing string therefore stopped meaning "this reports
    tonight" and started meaning "this row happens to be annotated".

    So every row on the scan date whose `when` is missing is admitted and READ AS
    AMC (see below for why AMC is the safe guess). This used to be gated on
    membership in `assume_amc_for` -- the forward scan's measured universe -- and
    that gate produced its own five-session outage on 2026-08-17..24: the
    snapshot came back empty, the gate read that as "admit nothing", and every
    unannotated row -- which was 44% of the calendar even on an ordinary night --
    silently vanished with it. The bound was also asymmetric in a way that had
    no defense: an ANNOTATED row (`when` populated) was never gated by the
    universe at all, so two rows for the same company got different
    admissibility purely on whether a decaying third-party dataset happened to
    annotate one of them, and the stricter rule fell on the class the suite has
    LESS information about.

    The cost the gate was built to control is already controlled: `cmd_run_entries`
    runs the scan through `_parallel_scan`, which enforces `entry_scan_budget_seconds`
    (1500s default) regardless of how many rows are in `calendar` -- an exhausted
    budget degrades every unfinished symbol to `entry_scan_budget_exceeded` rather
    than running past the entry window. A raw calendar's worst case (~250 rows) at
    the measured ~8s/symbol across the deployed 4 workers is minutes, not the
    ~33-minute serial estimate that justified the original gate.

    `assume_amc_for` now orders rather than admits: it still receives the forward
    scan's measured universe, and this function uses it only to put those rows
    first in the returned list, so that if the budget ever DOES bind, the names
    already known to be liquid-enough-to-trade are the ones that finish. An
    empty or stale set degrades to "no reordering", never to "admit nothing" --
    the failure mode this replaces.

    Reading a missing value as AMC rather than BMO is the safe direction, twice
    over. A name that in fact reported BMO this morning is already post-event: its
    front IV has collapsed and its term structure has flipped out of backwardation,
    so the screen's own term-structure and IV/RV gates reject it on live data --
    this assumption never reaches an accept decision unscreened. The opposite
    default would be worse than a miss: an unknown-timing row is only ever
    considered on its own earnings date, so guessing BMO would enter a genuinely
    AMC name a session early and hold it through an exit check that fires before
    the event -- corrupting the sample rather than merely missing it.

    Every returned row carries `timing` normalized to one of the two exact strings
    (`reaction_date`/`select_front_expiration` branch on them, and an unnormalized
    blank there would pick a front expiration that expires before the event's move)
    plus `timing_assumed`, so the review trail records where the timing came from
    rather than presenting a guess as calendar fact.

    `today` is a test hook (real callers omit it and get `et_today()`).
    """
    today = today or et_today()
    next_session = _calendar.next_trading_day(today)

    today_rows = fetch_dolthub_calendar(str(today), config)
    next_rows = fetch_dolthub_calendar(str(next_session), config)

    # Priority set for ORDERING only (see the docstring) -- membership no longer decides
    # whether an unannotated row is admitted, only where it lands if the scan's budget binds.
    priority = {str(s).upper() for s in (assume_amc_for or ())}

    merged = []
    for row in today_rows:
        timing = (row.get("timing") or "").strip()
        if timing == TIMING_AMC:
            merged.append({**row, "timing": TIMING_AMC, "timing_assumed": False})
        elif not timing:
            merged.append({**row, "timing": TIMING_AMC, "timing_assumed": True})
    merged += [
        {**row, "timing": TIMING_BMO, "timing_assumed": False}
        for row in next_rows
        if (row.get("timing") or "").strip() == TIMING_BMO
    ]

    def _band(row: dict) -> int:
        if not row["timing_assumed"]:
            return 0  # calendar-stated timing -- highest confidence, always first
        if str(row.get("symbol") or "").upper() in priority:
            return 1  # assumed AMC, but a name this suite would trade anyway
        return 2  # assumed AMC, outside the priority set -- last to run if the budget binds

    # Stable sort: rows within a band keep their original relative order, so this only ever
    # reshuffles ACROSS bands (list.sort() is guaranteed stable), never within one.
    merged.sort(key=_band)
    return merged


def fetch_iv_rv_ratio(symbol: str, config: dict) -> dict:
    """Query post-no-preference/options's volatility_history for IV/RV.
    Requires a second locally-cloned Dolt repo alongside the earnings one,
    served by the same `dolt sql-server` (run it with `--data-dir` pointing
    at a parent directory containing both `earnings/` and `options/` clones
    -- Dolt serves every repo under that directory as its own database on
    one server).

    Schema verified live against the DoltHub SQL API (2026-07-06):
    volatility_history(date, act_symbol, hv_current, iv_current, ...).
    `iv_current` is sometimes null even when `hv_current` isn't (observed on
    the most recent row for a liquid large-cap) — falls back to the most
    recent non-null iv/hv pair within the last 5 rows rather than failing
    or silently treating the ratio as unavailable.
    """
    conn = _dolt_connect(config, config.get("dolthub_options_database", "options"))
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            "SELECT date, hv_current, iv_current FROM volatility_history "
            "WHERE act_symbol = %s ORDER BY date DESC LIMIT 5",
            (symbol,),
        )
        rows = cur.fetchall()
    finally:
        conn.close()

    for row in rows:
        if row["hv_current"] is not None and row["iv_current"] is not None:
            hv = float(row["hv_current"])
            iv = float(row["iv_current"])
            if hv == 0:
                continue
            return {
                "ok": True,
                "symbol": symbol,
                "as_of_date": str(row["date"]),
                "hv_current": hv,
                "iv_current": iv,
                "iv_rv_ratio": iv / hv,
            }
    return {"ok": False, "symbol": symbol, "error": "no non-null iv/hv pair in the last 5 trading days"}


def cmd_get_iv_rv(args) -> dict:
    config = _load_config()
    return fetch_iv_rv_ratio(args.symbol.strip().upper(), config)


# Bound the Dolt/MySQL connect phase. mysql-connector's connection_timeout caps only the connect, and
# Dolt does NOT honor the server-side max_execution_time SELECT cap (verified against the live server
# 2026-07-22 -- a SELECT SLEEP(4) ran in full under an 800ms cap), so the query phase is bounded by the
# caller instead (strat_test_harness._run_bounded). Without a connect bound, a Dolt that is starting
# up or compacting would block indefinitely -- part of what got the scheduled entry run killed at its
# 30-minute external timeout.
_DOLT_CONNECT_TIMEOUT = 10  # seconds


def _dolt_connect(config: dict, database: str):
    import mysql.connector

    return mysql.connector.connect(
        host=config.get("dolthub_host", "127.0.0.1"),
        port=config.get("dolthub_port", 3306),
        user=config.get("dolthub_user", "root"),
        database=database,
        connection_timeout=config.get("dolthub_connect_timeout", _DOLT_CONNECT_TIMEOUT),
    )


def fetch_historical_earnings_dates(symbol: str, before_date: str, limit: int, config: dict) -> list[dict]:
    """Past earnings dates for `symbol`, most recent first, strictly before `before_date`."""
    conn = _dolt_connect(config, config.get("dolthub_database", "earnings"))
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            "SELECT act_symbol AS symbol, date, `when` AS timing FROM earnings_calendar "
            "WHERE act_symbol = %s AND date < %s ORDER BY date DESC LIMIT %s",
            (symbol, before_date, limit),
        )
        return cur.fetchall()
    finally:
        conn.close()


def _nearest_close(symbol: str, date, direction: str, config: dict) -> dict | None:
    """Nearest trading-day close from stocks.ohlcv. direction 'on_or_before' or 'after'.

    Bounded to `ohlcv_nearest_close_window_days` (default 10) either side of `date`, for the same
    reason `fetch_avg_volume` is bounded: ohlcv leads its primary key with `date`, so this walks
    the key away from the anchor until it finds a row for `symbol`, and a name with no data on
    that side walks the entire 28.5M-row table. Measured on a sparse name (FAC, on_or_before
    2026-05-01): 44.6s to return None -- and compute_winrate calls this twice per historical
    quarter, up to `winrate_lookback_quarters` times per symbol.

    The window also makes the answer more honest. This feeds `pre_and_reaction_closes`, whose
    whole job is picking the closes immediately either side of an earnings print; the longest US
    market closure on record is four days, so nothing legitimate sits ten days out. A close
    further away than that was never a pre-earnings close -- returning None drops the quarter
    from the winrate sample (logged, not silently dropped) instead of scoring the print against
    a price from weeks away.
    """
    window = config.get("ohlcv_nearest_close_window_days", 10)
    conn = _dolt_connect(config, config.get("dolthub_stocks_database", "stocks"))
    try:
        cur = conn.cursor(dictionary=True)
        if direction == "on_or_before":
            cur.execute(
                "SELECT date, close FROM ohlcv WHERE act_symbol = %s AND date <= %s AND date >= %s "
                "ORDER BY date DESC LIMIT 1",
                (symbol, date, date - timedelta(days=window)),
            )
        else:
            cur.execute(
                "SELECT date, close FROM ohlcv WHERE act_symbol = %s AND date > %s AND date <= %s "
                "ORDER BY date ASC LIMIT 1",
                (symbol, date, date + timedelta(days=window)),
            )
        return cur.fetchone()
    finally:
        conn.close()


def _close_on(symbol: str, day, config: dict) -> dict | None:
    """The close for `symbol` on exactly `day` from stocks.ohlcv, or None when there is no row.

    An exact-date lookup on the table's key (date leads), so it costs one row, not a walk."""
    conn = _dolt_connect(config, config.get("dolthub_stocks_database", "stocks"))
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT date, close FROM ohlcv WHERE act_symbol = %s AND date = %s", (symbol, day))
        return cur.fetchone()
    finally:
        conn.close()


def pre_and_reaction_closes(
    symbol: str, earnings_date, timing: str, config: dict
) -> tuple[dict, dict] | None:
    """Pick the pre-earnings and post-reaction trading-day closes based on `when`.

    'After market close' -> pre = earnings_date's own close, reaction = the next trading day.
    'Before market open' -> pre = the previous trading day, reaction = earnings_date's own close.
    The two days come from the NYSE calendar and each close must be the row for exactly that day:
    a missing row (a data gap, a halt, a date that is not a session) returns None rather than
    reaching for the nearest close, which used to score a print against a close up to ten days
    from the report. Anything else (unknown/during-market) is deliberately not guessed at here;
    `_compute_winrate_uncached` evaluates such a quarter both ways and keeps it only when the two
    agree.
    """
    if isinstance(earnings_date, str):
        earnings_date = _date.fromisoformat(earnings_date)
    if timing == TIMING_AMC:
        if not _calendar.is_trading_day(earnings_date):
            return None
        pre_day, reaction_day = earnings_date, _calendar.next_trading_day(earnings_date)
    elif timing == TIMING_BMO:
        if not _calendar.is_trading_day(earnings_date):
            return None
        pre_day, reaction_day = _calendar.previous_trading_day(earnings_date), earnings_date
    else:
        return None
    pre = _close_on(symbol, pre_day, config)
    reaction = _close_on(symbol, reaction_day, config)
    if pre is None or reaction is None:
        return None
    return pre, reaction


def fetch_atm_straddle_price(
    symbol: str, as_of_date, reaction_date, underlying_price: float, config: dict
) -> dict | None:
    """ATM straddle mid-price from the option_chain as of `as_of_date`, using the
    nearest expiration on or after `reaction_date`. Returns None (not an exception)
    on any data gap — missing expirations/strikes are a real, expected occurrence
    in older historical data, not a bug to raise on.
    """
    conn = _dolt_connect(config, config.get("dolthub_options_database", "options"))
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            "SELECT MIN(expiration) AS expiration FROM option_chain "
            "WHERE act_symbol = %s AND date = %s AND expiration >= %s",
            (symbol, as_of_date, reaction_date),
        )
        exp_row = cur.fetchone()
        if not exp_row or exp_row["expiration"] is None:
            return None
        expiration = exp_row["expiration"]

        cur.execute(
            "SELECT strike, call_put, bid, ask FROM option_chain "
            "WHERE act_symbol = %s AND date = %s AND expiration = %s "
            "AND bid IS NOT NULL AND ask IS NOT NULL",
            (symbol, as_of_date, expiration),
        )
        rows = cur.fetchall()
    finally:
        conn.close()

    by_strike: dict[float, dict] = {}
    for row in rows:
        strike = float(row["strike"])
        by_strike.setdefault(strike, {})[row["call_put"]] = (float(row["bid"]) + float(row["ask"])) / 2

    complete_strikes = [s for s, legs in by_strike.items() if "Call" in legs and "Put" in legs]
    if not complete_strikes:
        return None
    atm_strike = min(complete_strikes, key=lambda s: abs(s - underlying_price))
    legs = by_strike[atm_strike]
    straddle = legs["Call"] + legs["Put"]
    return {
        "expiration": str(expiration),
        "atm_strike": atm_strike,
        "straddle_mid": straddle,
    }


def compute_winrate(symbol: str, config: dict, lookback_quarters: int = 8) -> dict:
    """Cache-aware wrapper — see `_compute_winrate_uncached` for what is actually computed.

    This runs up to three times per symbol with identical arguments: once in
    `rank_strategies.evaluate_symbol`, then again inside each calendar strategy's
    `realized_move_dispersion`, which derives its spread from the very same quarters. Each run is a
    fresh walk of `lookback_quarters` earnings dates against Dolt, so two of the three were pure
    duplicate work — and the cost grew with the lookback (~+0.4s per call at 12 quarters vs 8).

    Served from the per-symbol cache when one is active, so it is computed once per symbol per scan.
    The cache is the SAME thread-local scope `begin_tt_cache()` opens — a symbol's evaluation is
    handled start to finish on one worker thread, so this needs no lock, and reusing that lifecycle
    means there is no second thing to remember to tear down. With no cache active it computes every
    time: this is never a process-wide cache, because the underlying Dolt history rolls forward.

    Keyed on `_as_of_date` as well as symbol/lookback so the test hook can't collide with production
    entries. The cached dict is shared between callers — treat it as read-only.
    """
    memo = getattr(_tt_cache_tls, "winrate", None)
    key = (symbol, lookback_quarters, config.get("_as_of_date"))
    if memo is not None and key in memo:
        return memo[key]
    result = _compute_winrate_uncached(symbol, config, lookback_quarters)
    if memo is not None:
        memo[key] = result
    return result


def _evaluated_quarter(row_date, pre: dict, reaction: dict, straddle: dict) -> dict:
    """One scored quarter: the realised move against the EXPECTED move implied by the straddle.

    The implied move is the straddle times the suite's straddle-to-expected-move factor
    (`structures.STRADDLE_TO_EM_FACTOR`), the same correction the live expected move takes, because
    the full straddle also prices the tails and so overstates the move a seller is paid for. Scoring
    the full straddle against the realised move (as this did until 2026-11-05) flattered the
    winrate."""
    pre_close = float(pre["close"])
    reaction_close = float(reaction["close"])
    realized_move = abs(reaction_close - pre_close)
    implied_move = structures.expected_move(straddle["straddle_mid"], 0.0)
    return {
        "earnings_date": str(row_date),
        "pre_close": pre_close,
        "reaction_close": reaction_close,
        "realized_move": realized_move,
        "implied_move": implied_move,
        "straddle_mid": straddle["straddle_mid"],
        "win": implied_move > realized_move,
        "expiration_used": straddle["expiration"],
    }


def _unknown_timing_quarter(symbol: str, row_date, config: dict) -> tuple[dict | None, str]:
    """A quarter whose report time is NULL/unknown, scored both ways (as BMO and as AMC).

    Returns `(quarter, "")` only when both readings can be scored and agree on win or loss, taking
    the AMC reading's figures; otherwise `(None, reason)` with reason `gap`, `no_matching_option_chain_data` or
    `timing_unknown` (the two readings disagree). A coin-flip on the timing is never counted."""
    scored = []
    for timing in (TIMING_AMC, TIMING_BMO):
        closes = pre_and_reaction_closes(symbol, row_date, timing, config)
        if closes is None:
            return None, "gap"
        pre, reaction = closes
        straddle = fetch_atm_straddle_price(
            symbol, pre["date"], reaction["date"], float(pre["close"]), config
        )
        if straddle is None:
            return None, "no_matching_option_chain_data"
        scored.append(_evaluated_quarter(row_date, pre, reaction, straddle))
    if scored[0]["win"] != scored[1]["win"]:
        return None, "timing_unknown"
    return {**scored[0], "timing_resolved_both_ways": True}, ""


def _compute_winrate_uncached(symbol: str, config: dict, lookback_quarters: int = 8) -> dict:
    """Historical: over the last `lookback_quarters` earnings dates, what
    fraction had the option-implied EXPECTED move (the ATM straddle price times the shared
    straddle-to-expected-move factor, 0.85) exceed the actual realized move? A high winrate means
    this name's options have historically overpriced its earnings moves -- relevant to any strategy
    that sells that overpriced premium, not just iron flies specifically.

    Known limit of the implied side: the straddle is taken on the first expiry on or after the
    reaction day, as of the pre-report close. That expiry can carry up to nine more days of time
    value than a straddle that expires the day after the report, which inflates the implied move
    for names without a weekly. The data (one chain row set per date) gives no cleaner expiry, so
    the choice stands and `expiration_used` records it for each quarter.

    Quarters with a data gap are skipped and counted, not treated as losses and not left out of the
    skip counts. The pre-close and reaction close must be the exact adjacent sessions around the
    report (AMC: the report day and the next session; BMO: the previous session and the report
    day), else the quarter is a `gap`. A quarter with NULL/unknown report time is scored both ways
    (BMO and AMC) and counted only when the two agree on win or loss; otherwise it is skipped and
    counted as `timing_unknown`. The result carries `sample_size` and `skip_counts` (`gap`,
    `no_matching_option_chain_data`, `timing_unknown`) so a reader can tell a thin sample from a clean one.

    Also returns `realized_move_quarters`, a SEPARATE sample of the same
    earnings dates using only the realized-move side (pre/reaction closes --
    stock OHLCV, no option chain needed). Winrate's own `quarters` requires
    BOTH a realized close AND a matching historical straddle price to keep a
    date at all, so a quarter Dolt's `option_chain` history doesn't reach
    (that table only goes back to roughly late 2024) throws away perfectly
    good realized-move data along with the missing implied side. Every
    consumer of realized-move-only stats (move_stats_from_quarters,
    compute_historical_move_stats, and the calendar/credit-spread strategies'
    own inline dispersion calc) should read `realized_move_quarters` instead
    of `quarters` -- it is typically fuller, sometimes reaching the full
    `lookback_quarters` even when `quarters` (winrate) cannot, purely because
    OHLCV coverage runs deeper than option-chain coverage. A quarter with unknown report time
    contributes to `quarters` only, never here, since its realized move depends on the timing.
    `implied_vs_avg_actual` (today's live implied move, already fetched by the current scan,
    divided by this deeper historical average) benefits directly -- it needs no historical
    option data at all, only this wider realized-move sample.
    """
    today = config.get("_as_of_date")  # test hook; production callers omit this
    before_date = today or "9999-12-31"
    earnings_dates = fetch_historical_earnings_dates(symbol, before_date, lookback_quarters + 4, config)

    results = []
    realized_move_quarters = []
    skipped = []
    skip_counts = {"gap": 0, "no_matching_option_chain_data": 0, "timing_unknown": 0}

    def skip(row_date, reason: str) -> None:
        skipped.append({"date": str(row_date), "reason": reason})
        skip_counts[reason] += 1

    for row in earnings_dates:
        if len(results) >= lookback_quarters and len(realized_move_quarters) >= lookback_quarters:
            break
        timing = row["timing"]
        if timing not in (TIMING_AMC, TIMING_BMO):
            if len(results) < lookback_quarters:
                quarter, reason = _unknown_timing_quarter(symbol, row["date"], config)
                if quarter is None:
                    skip(row["date"], reason)
                else:
                    results.append(quarter)
            continue
        closes = pre_and_reaction_closes(symbol, row["date"], timing, config)
        if closes is None:
            skip(row["date"], "gap")
            continue
        pre, reaction = closes
        pre_close = float(pre["close"])
        reaction_close = float(reaction["close"])
        realized_move = abs(reaction_close - pre_close)

        if len(realized_move_quarters) < lookback_quarters:
            realized_move_quarters.append(
                {
                    "earnings_date": str(row["date"]),
                    "pre_close": pre_close,
                    "reaction_close": reaction_close,
                    "realized_move": realized_move,
                }
            )

        if len(results) < lookback_quarters:
            straddle = fetch_atm_straddle_price(symbol, pre["date"], reaction["date"], pre_close, config)
            if straddle is None:
                skip(row["date"], "no_matching_option_chain_data")
            else:
                results.append(_evaluated_quarter(row["date"], pre, reaction, straddle))

    sample_size = len(results)
    wins = sum(1 for r in results if r["win"])
    return {
        "ok": True,
        "symbol": symbol,
        "sample_size": sample_size,
        "winrate": (wins / sample_size) if sample_size else None,
        "quarters": results,
        "realized_move_quarters": realized_move_quarters,
        "skipped": skipped,
        "skip_counts": skip_counts,
    }


def move_stats_from_quarters(symbol: str, quarters: list[dict], config: dict) -> dict:
    """Mean/dispersion/max of historical realized earnings moves (as a % of pre-earnings
    price), from an already-fetched compute_winrate() quarters list -- pure calculation,
    no I/O. Pass `realized_move_quarters`, NOT `quarters` -- the former is winrate-independent
    and typically fuller (see compute_winrate's own docstring: `quarters` additionally requires
    a matching historical straddle price, which Dolt's option_chain history doesn't cover as far
    back as plain OHLCV does). Callers that already hold a winrate result
    (rank_strategies.evaluate_symbol/reverify_symbol, scanner.run_candidate_scan) should call
    this directly rather than compute_historical_move_stats, which re-fetches; that re-fetch is
    only free when a per-symbol cache is active (see compute_winrate's own docstring) -- outside
    one it is a second, fully redundant Dolt walk.

    max_actual_move_pct and tail_quarters (count of quarters at/above move_tail_multiple x
    the mean) feed the optional move_tail screen (see apply_move_tail_gate) -- a name that
    averages a tame 4% move but once printed 18% is a different risk than one that is
    reliably 3-5%, information the mean alone hides.
    """
    pct_moves = [q["realized_move"] / q["pre_close"] for q in quarters if q.get("pre_close")]
    if len(pct_moves) < 2:
        return {
            "ok": False,
            "symbol": symbol,
            "sample_size": len(pct_moves),
            "error": "insufficient sample for move stats",
        }
    mean = sum(pct_moves) / len(pct_moves)
    variance = sum((m - mean) ** 2 for m in pct_moves) / (len(pct_moves) - 1)
    std_dev = variance**0.5
    max_move = max(pct_moves)
    tail_multiple = config.get("move_tail_multiple", MODULE_DEFAULTS["move_tail_multiple"])
    tail_quarters = sum(1 for m in pct_moves if mean and m >= tail_multiple * mean)
    return {
        "ok": True,
        "symbol": symbol,
        "sample_size": len(pct_moves),
        "avg_actual_move_pct": mean,
        "move_dispersion_pct": std_dev,
        "max_actual_move_pct": max_move,
        "tail_quarters": tail_quarters,
        "move_tail_veto": tail_quarters > 0,
    }


def compute_historical_move_stats(symbol: str, config: dict, lookback_quarters: int = 8) -> dict:
    """Fetching wrapper around move_stats_from_quarters -- calls compute_winrate() itself.
    Free (served from the memo, no second Dolt walk) only when called inside an active
    per-symbol cache scope (see compute_winrate/begin_tt_cache) for the same symbol/lookback/
    as-of-date as an earlier call in that scope; used by atm_calendar.py/double_calendar.py's
    realized_move_dispersion, which have no pre-fetched winrate result to reuse.
    """
    winrate = compute_winrate(symbol, config, lookback_quarters)
    return move_stats_from_quarters(symbol, winrate["realized_move_quarters"], config)


def compute_spread_quality(legs: list[dict]) -> dict:
    """Net combined bid-ask cost of trading a set of already-fetched ATM option legs
    together (each `{bid, ask, mid}`, e.g. front_call/front_put from
    fetch_front_back_atm_entries) -- `sum(ask - bid) / sum(mid)`. Complements
    fetch_liquidity_criteria's existing `bid_ask_spread_pct` (the single worst leg,
    already screened as a hard filter): a strategy trading several legs pays every leg's
    spread on entry, so the combined cost matters more than any one leg once several must
    all fill. Legs missing bid/ask/mid are skipped, not treated as zero-cost. Returns
    `net_combo_spread_pct: None` if no leg has complete quote data.
    """
    total_width = 0.0
    total_mid = 0.0
    complete = False
    for leg in legs:
        bid, ask, mid = leg.get("bid"), leg.get("ask"), leg.get("mid")
        if bid is None or ask is None or not mid:
            continue
        total_width += ask - bid
        total_mid += mid
        complete = True
    if not complete or not total_mid:
        return {"net_combo_spread_pct": None}
    return {"net_combo_spread_pct": total_width / total_mid}


def apply_common_signals(
    criteria: dict,
    avg_volume: float | None,
    dolt_iv_rv_ratio: float | None,
    winrate: float | None,
    winrate_sample_size: int,
    move_stats: dict | None = None,
    winrate_skips: dict | None = None,
) -> None:
    """Merges the shared, non-strategy-specific screening signals into `criteria` (mutated
    in place): avg_volume/winrate as fetched, iv_rv_ratio preferring tastytrade's iv_30d/
    hv_30d ratio (already computed for free by fetch_liquidity_criteria's market-metrics
    call, in `criteria["tastytrade_iv_rv_ratio"]`) over Dolt's volatility_history, and
    historical-move stats compared against whatever expected_move_pct the strategy's own
    broker fetch already populated.

    Must run AFTER `criteria.update(broker["criteria"])` -- tastytrade_iv_rv_ratio and
    expected_move_pct only exist once the strategy's fetch_criteria_fn has populated them.
    Tastytrade-first here does not skip Dolt upstream: the cheap, broker-free pre-gate
    (rank_strategies._dolt_only_hard_fails) still runs on Dolt's iv_rv_ratio alone, since
    that decision must happen before any broker call -- this only changes which source wins
    for the FINAL recorded/tiered ratio, so a symbol that clears the pre-gate despite a
    stale/unreachable Dolt volatility_history still gets a real ratio from the broker.
    Callers: rank_strategies.evaluate_symbol/reverify_symbol, run_candidate_scan.
    """
    criteria["avg_volume"] = avg_volume
    criteria["winrate"] = winrate
    criteria["winrate_sample_size"] = winrate_sample_size
    # What the backtest left out and why (gap / no_matching_option_chain_data / timing_unknown), so a small
    # sample_size can be told from a clean one in criteria_json. None when the caller had no count.
    criteria["winrate_skips"] = winrate_skips

    tastytrade_ratio = criteria.get("tastytrade_iv_rv_ratio")
    if tastytrade_ratio is not None:
        criteria["iv_rv_ratio"] = tastytrade_ratio
        criteria["iv_rv_source"] = "tastytrade"
    elif dolt_iv_rv_ratio is not None:
        criteria["iv_rv_ratio"] = dolt_iv_rv_ratio
        criteria["iv_rv_source"] = "dolt"
    else:
        criteria["iv_rv_ratio"] = None
        criteria["iv_rv_source"] = None

    if move_stats and move_stats.get("ok"):
        criteria["avg_actual_move_pct"] = move_stats["avg_actual_move_pct"]
        criteria["move_dispersion_pct"] = move_stats["move_dispersion_pct"]
        criteria["max_actual_move_pct"] = move_stats["max_actual_move_pct"]
        criteria["move_tail_veto"] = move_stats["move_tail_veto"]
        expected_pct = criteria.get("expected_move_pct")
        if expected_pct is not None and move_stats["avg_actual_move_pct"]:
            criteria["implied_vs_avg_actual"] = expected_pct / move_stats["avg_actual_move_pct"]


def fetch_avg_volume(symbol: str, config: dict, days: int = 30) -> float | None:
    """Average daily volume over the most recent `days` sessions in stocks.ohlcv, looking back at
    most `avg_volume_lookback_days` calendar days. No broker dependency -- this is real trailing
    exchange volume, computable entirely from the DoltHub stocks dataset already used for the
    winrate backtest.

    **The date bound is a performance requirement, not a filter.** `ohlcv` is keyed
    PRIMARY KEY (date, act_symbol) -- date leads -- so a lookup by symbol alone cannot seek; the
    engine walks the key backwards from the newest date and stops once it has `days` matching
    rows. For a name trading every session that is ~`days` days of index. For a sparse name it is
    unbounded: FAC holds 23 rows in the whole table (2026-06-08 to 2026-07-10), can never reach
    30, and so scanned all 28.5M rows -- 95s, which on 2026-08-12 blew the 90s per-symbol ceiling
    and cost the name its entire evaluation. Bounding the range terminates the walk at the window
    edge instead (measured: 90.9s -> 0.2s, same figure). The cost fell hardest on illiquid names,
    which is to say on names this average exists to reject.

    A name whose last `days` sessions all predate the window averages the rows inside it, or
    returns None if it has none -- deliberately, and a change from the old unbounded behavior: a
    months-stale volume figure should not clear a liquidity floor just because it is the most
    recent one on file.
    """
    lookback_days = config.get("avg_volume_lookback_days", 120)
    cutoff = (et_today() - timedelta(days=lookback_days)).isoformat()
    conn = _dolt_connect(config, config.get("dolthub_stocks_database", "stocks"))
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            "SELECT AVG(volume) AS avg_volume FROM ("
            "  SELECT volume FROM ohlcv WHERE act_symbol = %s AND date >= %s "
            "  ORDER BY date DESC LIMIT %s"
            ") recent",
            (symbol, cutoff, days),
        )
        row = cur.fetchone()
    finally:
        conn.close()
    if row is None or row["avg_volume"] is None:
        return None
    return float(row["avg_volume"])


# Wall-clock ceiling for a single tt.py call. tt.py's own DXLink collectors
# already time out (greeks/quotes ~6s + OI/volume ~10s each, summing to ~32s on a
# name whose events never arrive); this outer bound guards against a hung session/
# connection that would otherwise stall the whole scan with no ceiling. On expiry we
# return a normal {"ok": False} so callers reject the criterion (as *_unverified)
# rather than crashing -- same shape tt.py returns for expected failures.
_TT_CALL_TIMEOUT = 45

# Per-symbol read-through cache for call_tt. Every strategy independently re-fetches
# the same option chain for a symbol (~9 identical get_option_chain calls per symbol
# across the 7 strategies); memoizing within one symbol's evaluation collapses those
# to one broker round-trip each. Off by default and scoped explicitly by the caller
# (rank_strategies.evaluate_symbol) because chain data is live -- never a process-wide
# cache. Keyed on the full arg list, so different symbols/expirations never collide.
#
# THREAD-LOCAL, not a module global: symbols are scanned concurrently (the live
# get_ranked_symbols path and the paper harness both run a symbol thread pool), and a
# shared global cache raced -- one thread's begin_tt_cache() wiped another's entries and
# its end_tt_cache() disabled caching mid-evaluation, silently defeating the cache and
# paying every fetch once per strategy. Each thread now scopes its own per-symbol cache.
_tt_cache_tls = threading.local()


def begin_tt_cache() -> None:
    """Open the per-symbol cache for the current symbol on THIS thread. Resets any prior cache.

    Scope is one symbol's evaluation, not tt calls specifically: it memoizes `call_tt` reads AND
    `compute_winrate` (which every calendar strategy recomputes identically for its dispersion gate).
    Both are per-symbol and both are torn down together, so there is one lifecycle to reason about
    rather than two that could fall out of step.
    """
    _tt_cache_tls.cache = {}
    _tt_cache_tls.winrate = {}


def end_tt_cache() -> None:
    """Close the per-symbol cache and drop this thread's cached reads (call in a finally)."""
    _tt_cache_tls.cache = None
    _tt_cache_tls.winrate = None


def call_tt(args_list: list[str]) -> dict:
    """Shell out to tt.py, matching this project's documented CLI-tool
    architecture (see docs/reference.md's Tool Reference) rather than importing it,
    so this engine stays decoupled from tt.py's broker/credential setup.
    Raises RuntimeError on a non-zero exit (a real crash, not a normal
    {"ok": false} response, which tt.py returns for expected failures like
    missing credentials -- callers must check the returned dict's "ok" key
    themselves rather than rely on this raising for every failure mode.

    Bounded by `_TT_CALL_TIMEOUT`; on expiry returns {"ok": False,
    "error": "tt_timeout"}. When a per-symbol cache is active (see
    `begin_tt_cache`), identical calls (including a timeout result) are served
    from the cache so one hung/slow fetch isn't paid once per strategy.
    """
    import subprocess

    cache = getattr(_tt_cache_tls, "cache", None)
    key = tuple(args_list) if cache is not None else None
    if key is not None and key in cache:
        return cache[key]

    # `-m` rather than a __file__-relative script path: the module is importable as
    # cherrypick.earnings.tt from the installed package, so this no longer depends on this file's
    # depth on disk or on the child's working directory.
    try:
        result = subprocess.run(
            [sys.executable, "-m", "cherrypick.earnings.tt", *args_list],
            capture_output=True,
            text=True,
            timeout=_TT_CALL_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        data = {"ok": False, "error": "tt_timeout"}
        if key is not None:
            cache[key] = data
        return data
    if result.returncode != 0:
        raise RuntimeError(
            f"tt.py {' '.join(args_list)} failed: {result.stderr.strip().splitlines()[-1] if result.stderr else 'unknown error'}"
        )
    data = json.loads(result.stdout)
    if key is not None:
        cache[key] = data
    return data


def has_weekly_options(expirations: list) -> bool:
    """True if `expirations` (need not be sorted) shows at least one gap of
    <=10 days between consecutive dates -- a name with only monthly cycles
    can still incidentally have its nearest monthly expiration fall inside
    a strategy's front-expiration-window filter some weeks (by luck of the
    calendar), which would otherwise pass a generic expiration-window check
    without actually being a liquid, weekly-optioned name. Shared by every
    strategy that wants a genuine weekly-cadence requirement, not just
    "some expiration happens to be close."
    """
    exps = sorted(expirations)
    return any((exps[i + 1] - exps[i]).days <= 10 for i in range(len(exps) - 1))


def reaction_date(earnings_date, earnings_timing: str):
    """The day the market can actually trade on an earnings print: the next
    trading day for an "After market close" report, the report day itself
    for "Before market open". NOT "nearest expiration to today" -- a
    same-day 0DTE expiration having nothing to do with a multi-day-out
    earnings event was a real bug caught live during iron_fly.py's testing.
    """
    return earnings_date + timedelta(days=1) if earnings_timing == "After market close" else earnings_date


def select_front_expiration(expirations: list, earnings_date, earnings_timing: str):
    """Nearest expiration on or after the earnings reaction date. Returns
    (front_expiration, None) on success or (None, error_message) so callers
    can return {"ok": False, "error": ...} without re-deriving the message.
    """
    rd = reaction_date(earnings_date, earnings_timing)
    eligible = [e for e in expirations if e >= rd]
    if not eligible:
        return None, f"no expiration on/after reaction date {rd}"
    return min(eligible), None


def select_back_expiration(expirations: list, front_expiration, min_days_after: int):
    """Nearest genuine monthly-cycle expiration at least `min_days_after`
    days after `front_expiration` (documented convention for real
    term-structure separation, not just "some later date"); falls back to
    the nearest expiration at least that many days out if this name has no
    monthly listing in the fetched window, rather than failing outright.
    """
    back_exp = nearest_expiration_at_least_days_after(
        expirations, front_expiration, min_days_after, monthly_only=True
    )
    if back_exp is None:
        back_exp = nearest_expiration_at_least_days_after(
            expirations, front_expiration, min_days_after, monthly_only=False
        )
    return back_exp


def fetch_quote_and_expirations(symbol: str) -> dict:
    """Live underlying price + this symbol's full set of listed expirations,
    via tt.py. The shared preamble every strategy's scan-side and
    order-builder functions need before picking a front/back expiration.
    Returns {"ok": False, "error": ...} on any missing data rather than
    raising.
    """
    quote = call_tt(["get_quote", "--symbol", symbol])
    if not quote.get("ok"):
        return {"ok": False, "error": quote.get("error", "get_quote failed")}
    price = quote.get("price")
    if price is None:
        return {"ok": False, "error": "get_quote returned no price"}

    chain_all = call_tt(["get_option_chain", "--symbol", symbol])
    if not chain_all.get("ok"):
        return {"ok": False, "error": chain_all.get("error", "get_option_chain failed")}
    expirations = sorted(_date.fromisoformat(e) for e in chain_all["chain"].keys())
    if not expirations:
        return {"ok": False, "error": "no expirations in chain"}

    return {"ok": True, "price": price, "expirations": expirations}


def fetch_front_back_atm_entries(symbol: str, front_expiration, back_expiration, price: float) -> dict:
    """Narrow (+/-3 strike) front/back-month chain fetch + ATM call/put/call
    lookups needed for a term-structure/expected-move calculation. Shared by
    every strategy that computes expected move off a front-month ATM
    straddle and compares it against a back-month IV. Returns
    {"ok": True, "front_call": ..., "front_put": ..., "back_call": ...} or
    an error dict.
    """
    front_chain = call_tt(
        [
            "get_option_chain",
            "--symbol",
            symbol,
            "--expiration",
            str(front_expiration),
            "--include_greeks",
            "--include_quotes",
            "--strike_count",
            "3",
            "--around_price",
            str(price),
        ]
    )
    back_chain = call_tt(
        [
            "get_option_chain",
            "--symbol",
            symbol,
            "--expiration",
            str(back_expiration),
            "--include_greeks",
            "--strike_count",
            "3",
            "--around_price",
            str(price),
        ]
    )
    if not front_chain.get("ok") or not back_chain.get("ok"):
        return {"ok": False, "error": "front/back chain fetch failed"}

    front_entries = front_chain["chain"][str(front_expiration)]
    back_entries = back_chain["chain"][str(back_expiration)]
    front_call = atm_entry(front_entries, "call", price)
    front_put = atm_entry(front_entries, "put", price)
    back_call = atm_entry(back_entries, "call", price)
    if front_call is None or front_put is None or back_call is None:
        return {"ok": False, "error": "incomplete ATM strikes in front/back chain"}
    if front_call.get("mid") is None or front_put.get("mid") is None:
        return {"ok": False, "error": "no quote data for front-month ATM strikes"}
    if front_call.get("iv") is None or back_call.get("iv") is None:
        return {"ok": False, "error": "no greeks/iv data for front/back ATM strikes"}

    return {"ok": True, "front_call": front_call, "front_put": front_put, "back_call": back_call}


TERM_INPUT_KEYS = (
    "front_iv",
    "back_iv",
    "front_dte",
    "back_dte",
    "front_expiration",
    "back_expiration",
)


def term_inputs(ts: dict) -> dict:
    """The recorded term-structure inputs of a `compute_expected_move_and_term_structure` result,
    for a strategy to spread into its criteria dict (`criteria_json` and the `entry_reviews`
    columns). A key the result does not carry comes back None, never zero."""
    return {k: ts.get(k) for k in TERM_INPUT_KEYS}


# How the expected move is measured (declared boundary, 2026-11-06). `event_variance` reads the
# report's own variance out of two expiries that both follow it; `straddle` is the earlier
# definition, 0.85 x the front ATM straddle. The config key `expected_move_method` (top level)
# chooses; the default is the event method. A study that must keep the old definition sets
# `straddle` explicitly -- packages/backtest/scripts/earnings_item31.py does.
EXPECTED_MOVE_METHODS = ("event_variance", "straddle")
DEFAULT_EXPECTED_MOVE_METHOD = "event_variance"

# What was used, as recorded on criteria_json, entry_reviews and entry_context. `expected_move_method`
# is the method that PRODUCED `expected_move_dollars`: `event_variance`, or `straddle_fallback` with
# `expected_move_reason` saying why the event split could not be made. The straddle number and the
# event number ride beside it so the two can be read side by side whichever was used.
EXPECTED_MOVE_KEYS = (
    "expected_move_method",
    "expected_move_reason",
    "expected_move_straddle",
    "expected_move_event",
    "event_move_sd_dollars",
    "event_base_vol",
)

# A straddle on a normal move is worth sqrt(2/pi) of one standard deviation (the mean absolute
# value of a normal), so an event of one-SD size E straddles at sqrt(2/pi) * E * spot. The suite's
# expected move is `structures.STRADDLE_TO_EM_FACTOR` times a straddle, so the event move takes the
# SAME factor on the event's straddle-equivalent. That keeps the number in the units every consumer
# was calibrated on (floors, strike placement) and changes only what it measures: the report's move,
# without the ordinary time value the front straddle also carries. The 1-SD dollars ride separately
# as `event_move_sd_dollars`.
EVENT_STRADDLE_PER_SD = (2.0 / 3.141592653589793) ** 0.5


def expected_move_method(config) -> str:
    """The configured method (top-level `expected_move_method`), default `event_variance`.
    Anything else raises: a typo must not silently pick a definition."""
    method = (config or {}).get("expected_move_method", DEFAULT_EXPECTED_MOVE_METHOD)
    if method not in EXPECTED_MOVE_METHODS:
        raise ValueError(f"expected_move_method must be one of {EXPECTED_MOVE_METHODS}, got {method!r}")
    return method


def move_inputs(em: dict) -> dict:
    """The recorded `EXPECTED_MOVE_KEYS` of a `resolve_expected_move` (or compute_...) result, for a
    strategy to spread into its criteria dict. A key the result lacks comes back None."""
    return {k: em.get(k) for k in EXPECTED_MOVE_KEYS}


def resolve_expected_move(
    front_call_mid: float,
    front_put_mid: float,
    front_iv,
    back_iv,
    underlying_price: float,
    front_dte,
    back_dte,
    method: str = DEFAULT_EXPECTED_MOVE_METHOD,
) -> dict:
    """The expected move in dollars and how it was made. Pure.

    Event method: with front vol sf at T_f years and back vol sb at T_b years (T = calendar days /
    365, the same convention as `time_spread.event_variance`, which does the arithmetic), the
    ex-event variance rate is sx^2 = (sb^2 T_b - sf^2 T_f) / (T_b - T_f) and the event variance is
    E^2 = sf^2 T_f - sx^2 T_f. E is the event's one-SD move as a share of spot. The result is
    `STRADDLE_TO_EM_FACTOR * sqrt(2/pi) * E * spot` (see EVENT_STRADDLE_PER_SD).

    Both expiries must follow the report: the front is the first expiry on or after the reaction
    day and the back lies at least 21 days past it, so the pair holds the event once.

    Fallback to `STRADDLE_TO_EM_FACTOR * front straddle` when an input is missing (`missing_inputs`)
    or the split is invalid: `bad_inputs` (T_b not above T_f, a non-positive vol),
    `back_variance_not_above_front` (sx^2 <= 0), `no_event_premium` (E^2 <= 0). `method="straddle"`
    returns the old definition outright (`expected_move_reason` is `method_straddle_configured`).
    Either way the straddle number and the event number (None when not computed) are returned."""
    straddle_move = structures.expected_move(front_call_mid, front_put_mid)
    out = {
        "expected_move_dollars": straddle_move,
        "expected_move_method": "straddle_fallback",
        "expected_move_reason": None,
        "expected_move_straddle": straddle_move,
        "expected_move_event": None,
        "event_move_sd_dollars": None,
        "event_base_vol": None,
    }
    if method == "straddle":
        out["expected_move_reason"] = "method_straddle_configured"
        return out
    if method != "event_variance":
        raise ValueError(f"unknown expected-move method {method!r}")
    if front_iv is None or back_iv is None or front_dte is None or back_dte is None:
        out["expected_move_reason"] = "missing_inputs"
        return out
    split = _time_spread.event_variance(front_iv, front_dte, back_iv, back_dte)
    if not split.get("ok"):
        out["expected_move_reason"] = split["reason"]
        return out
    sd_dollars = split["event_move"] * underlying_price
    event_move = structures.STRADDLE_TO_EM_FACTOR * EVENT_STRADDLE_PER_SD * sd_dollars
    out.update(
        expected_move_dollars=event_move,
        expected_move_method="event_variance",
        expected_move_event=event_move,
        event_move_sd_dollars=sd_dollars,
        event_base_vol=split["base_vol"],
    )
    return out


def fetch_order_expected_move(
    symbol: str, front_exp, expirations: list, price: float, config: dict, min_days_after: int = 21
) -> dict:
    """What an order builder needs of the expected move: the front ATM call/put entries and the
    `resolve_expected_move` result for them, as {"ok": True, "front_call", "front_put", "em"}.

    Under the `straddle` method this is exactly the old read (one narrow chain fetch, the front
    expiry standing as its own back). Under the event method it reads the same back expiry the
    screen uses (`select_back_expiration`, >= 21 days after the front) and, when that cannot be
    had, takes the front-only read and the straddle fallback with the reason recorded."""
    method = expected_move_method(config)

    def probe(reason: str | None) -> dict:
        atm = fetch_front_back_atm_entries(symbol, front_exp, front_exp, price)
        if not atm.get("ok"):
            return atm
        em = resolve_expected_move(
            atm["front_call"]["mid"], atm["front_put"]["mid"], None, None, price, None, None, method
        )
        if reason is not None and method != "straddle":
            em["expected_move_reason"] = reason
        return {"ok": True, "front_call": atm["front_call"], "front_put": atm["front_put"], "em": em}

    if method == "straddle":
        return probe(None)
    back_exp = select_back_expiration(expirations, front_exp, min_days_after)
    if back_exp is None:
        return probe("no_back_expiration")
    atm = fetch_front_back_atm_entries(symbol, front_exp, back_exp, price)
    if not atm.get("ok"):
        return probe("back_chain_unavailable")
    today = et_today()
    em = resolve_expected_move(
        atm["front_call"]["mid"],
        atm["front_put"]["mid"],
        atm["front_call"]["iv"],
        atm["back_call"]["iv"],
        price,
        (front_exp - today).days,
        (back_exp - today).days,
        method,
    )
    return {"ok": True, "front_call": atm["front_call"], "front_put": atm["front_put"], "em": em}


def compute_expected_move_and_term_structure(
    front_call_mid: float,
    front_put_mid: float,
    front_iv: float,
    back_iv: float,
    underlying_price: float,
    front_expiration=None,
    back_expiration=None,
    today=None,
    method: str = DEFAULT_EXPECTED_MOVE_METHOD,
) -> dict:
    """Pure calculation, no I/O. Term structure mirrors EarningsEdgeDetection's
    convention: negative values mean the front-month is richer than the
    back-month (the earnings-event IV premium the trade is designed to
    capture) -- (back_iv - front_iv) / back_iv, NOT (front - back) / back,
    which is backwards from docs/screening-criteria.md's -0.004 threshold
    (caught live during iron_fly.py's testing: the naive formula would have
    rejected a real earnings candidate whose front IV was ~64% richer than
    back). This is a RATIO of the IV gap to the back IV. The -0.004 threshold
    comes from a per-day-slope definition, (back_iv - front_iv) / (back_dte -
    front_dte), so on this ratio it binds far less than that source implies;
    the inputs are returned (and recorded) so a replay can compute the slope.
    expected_move is the report's move, not the straddle's: from 2026-11-06 it comes from the two
    expiries' variances (`resolve_expected_move`), in the same units as the old 0.85x straddle
    (e.g. AAPL $14.00 straddle -> $11.90), and falls back to that straddle number, recording why,
    when the inputs are missing or the split is invalid. `method="straddle"` keeps the old
    definition. This feeds the screening thresholds; each strategy's order-builder resolves its
    own move from freshly-fetched prices (`fetch_order_expected_move`).
    """
    term_structure = (back_iv - front_iv) / back_iv
    today = today or _date.today()
    front_dte = (front_expiration - today).days if front_expiration is not None else None
    back_dte = (back_expiration - today).days if back_expiration is not None else None
    em = resolve_expected_move(
        front_call_mid, front_put_mid, front_iv, back_iv, underlying_price, front_dte, back_dte, method
    )
    expected_move = em["expected_move_dollars"]
    return {
        **move_inputs(em),
        "term_structure": term_structure,
        "expected_move_dollars": expected_move,
        "expected_move_pct": expected_move / underlying_price,
        "front_iv": front_iv,
        "back_iv": back_iv,
        "front_dte": (front_expiration - today).days if front_expiration is not None else None,
        "back_dte": (back_expiration - today).days if back_expiration is not None else None,
        "front_expiration": str(front_expiration) if front_expiration is not None else None,
        "back_expiration": str(back_expiration) if back_expiration is not None else None,
    }


def with_entry_quotes(legs: list[dict], quotes: dict, source: str | None) -> list[dict]:
    """`legs` with the quote each was priced from at entry stamped on: `entry_bid`, `entry_ask`,
    `entry_quote_source` (`rest` for a broker chain read, `stream` for the cache) and
    `entry_quote_age_seconds` (None when the source does not say). A leg with no quote in `quotes`
    gets None for each, never a zero. Recorded for a later slippage study; nothing reads them to
    trade, and the exit pricer ignores the extra keys."""
    out = []
    for leg in legs:
        q = quotes.get(leg.get("symbol")) or {}
        out.append(
            {
                **leg,
                "entry_bid": q.get("bid"),
                "entry_ask": q.get("ask"),
                "entry_quote_source": source if q else None,
                "entry_quote_age_seconds": q.get("age_seconds"),
            }
        )
    return out


def exit_quote_record(
    legs: list[dict], quotes: dict, source: str | None, *, skip: set[str] | frozenset[str] = frozenset()
) -> list[dict]:
    """The quote each leg's exit was priced from, for `trades.exit_legs_json`: one `{symbol, bid,
    ask, source, age_seconds}` per leg that has a quote. A leg in `skip` (one that settled at
    intrinsic rather than trading out) or without a quote is left out, so the list never holds a
    market nobody saw."""
    out = []
    for leg in legs:
        symbol = leg.get("symbol")
        q = quotes.get(symbol)
        if symbol in skip or not q:
            continue
        out.append(
            {
                "symbol": symbol,
                "bid": q.get("bid"),
                "ask": q.get("ask"),
                "source": source,
                "age_seconds": q.get("age_seconds"),
            }
        )
    return out


def fetch_liquid_symbols() -> set[str] | None:
    """Membership of tastytrade's own public "Liquid Symbols" watchlist (via `tt.py
    get_liquid_symbols`) -- one broker call regardless of how many symbols get checked against
    it, not a per-symbol cost. `None` means the fetch failed or returned nothing (a broker
    hiccup, or the watchlist genuinely came back empty) -- callers must treat that as "couldn't
    determine liquidity", never as "no symbol is liquid", the same discipline
    the console's screening surfaces use for the identical watchlist. Not cached here:
    `symbol_watch.py` calls this once per scan pass and reuses the result, so a second layer of
    caching would only add staleness with no round-trip savings."""
    result = call_tt(["get_liquid_symbols"])
    if not result.get("ok"):
        return None
    symbols = result.get("symbols")
    return set(symbols) if symbols else None


def fetch_watch_universe() -> set[str] | None:
    """The forward-preview scan's target universe (via `tt.py get_watch_universe`): the union of
    tastytrade's public "Liquid Symbols", "High Options Volume", and "tasty Earnings" watchlists
    -- one broker call regardless of symbol count. `None` means the fetch failed or came back
    genuinely empty; same "couldn't determine" discipline as `fetch_liquid_symbols` -- a caller
    must degrade to scanning everyone, never to scanning no one."""
    result = call_tt(["get_watch_universe"])
    if not result.get("ok"):
        return None
    symbols = result.get("symbols")
    return set(symbols) if symbols else None


def fetch_liquidity_criteria(
    symbol: str, front_expiration, expirations: list, front_call: dict, front_put: dict
) -> dict:
    """Shared liquidity signals every earnings strategy should screen on:
    bid/ask spread width at the front-month ATM strikes, weekly-vs-monthly
    expiration cadence, market cap, and front-month chain-wide combined
    open interest + combined daily option volume. One network round trip
    (OI + volume together) instead of each strategy fetching its own OI-only
    chain separately -- previously duplicated per strategy. Any individual
    signal that can't be fetched/computed comes back None (never guessed),
    matching this project's existing "unverified is a hard-fail, not a
    silent pass" discipline -- enforced by the caller's apply_liquidity_gates,
    not here.
    """
    spread_pct = None
    if (
        all(front_call.get(k) is not None for k in ("bid", "ask", "mid"))
        and front_call["mid"]
        and all(front_put.get(k) is not None for k in ("bid", "ask", "mid"))
        and front_put["mid"]
    ):
        spread_pct = max(
            (front_call["ask"] - front_call["bid"]) / front_call["mid"],
            (front_put["ask"] - front_put["bid"]) / front_put["mid"],
        )

    market_cap = None
    iv_rank = None
    iv_percentile = None
    tastytrade_iv_rv_ratio = None
    mc = call_tt(["get_market_metrics", "--symbol", symbol])
    if mc.get("ok"):
        market_cap = mc.get("market_cap")
        iv_rank = mc.get("iv_rank")
        iv_percentile = mc.get("iv_percentile")
        iv_30d, hv_30d = mc.get("iv_30d"), mc.get("hv_30d")
        if iv_30d is not None and hv_30d:
            tastytrade_iv_rv_ratio = iv_30d / hv_30d

    combined_open_interest = None
    combined_option_volume = None
    chain = call_tt(
        [
            "get_option_chain",
            "--symbol",
            symbol,
            "--expiration",
            str(front_expiration),
            "--include_oi",
            "--include_volume",
            "--strike_count",
            "999",
        ]
    )
    if chain.get("ok"):
        entries = chain["chain"].get(str(front_expiration), [])
        ois = [e["open_interest"] for e in entries if e.get("open_interest") is not None]
        vols = [e["day_volume"] for e in entries if e.get("day_volume") is not None]
        if ois:
            combined_open_interest = sum(ois)
        if vols:
            combined_option_volume = sum(vols)

    return {
        "bid_ask_spread_pct": spread_pct,
        "net_combo_spread_pct": compute_spread_quality([front_call, front_put])["net_combo_spread_pct"],
        "has_weekly_options": has_weekly_options(expirations),
        "market_cap": market_cap,
        "combined_open_interest": combined_open_interest,
        "combined_option_volume": combined_option_volume,
        "iv_rank": iv_rank,
        "iv_percentile": iv_percentile,
        "tastytrade_iv_rv_ratio": tastytrade_iv_rv_ratio,
    }


# The five configurable soft criteria (docs/screening-criteria.md). Each is screened at the level
# chosen in the top-level `symbol_screen` block: "pass" (the strict min_* threshold), "near_miss"
# (the looser near_miss_min_* threshold), or "off" (not screened). Everything else is a hard filter.
_SOFT_CRITERIA = ("avg_volume", "winrate", "iv_rv_ratio", "market_cap", "combined_option_volume")


def _screen_levels(config: dict) -> dict:
    """Per-soft-criterion accept level, read from the top-level symbol_screen
    block that `_load_config` injects into each strategy's sub-config as
    `_symbol_screen`. Defaults every criterion to "pass" (the strict bar).
    """
    levels = {c: "pass" for c in _SOFT_CRITERIA}
    levels.update(config.get("_symbol_screen") or {})
    return levels


def _soft_gate(value, min_pass, min_near_miss, level: str, name: str, hard_fail: list) -> None:
    """A soft screening criterion reduced to a single accept/reject gate.
    `level` selects the bar this run requires: "pass" (min_pass), "near_miss"
    (the looser min_near_miss), or "off" (skip entirely). A missing value is
    an unverified rejection unless the criterion is off -- keeping the
    winrate/IV-RV precedent of never defaulting an unknown to a pass. Mutates
    `hard_fail` in place.
    """
    if level == "off":
        return
    threshold = min_near_miss if level == "near_miss" else min_pass
    if value is None:
        hard_fail.append(f"{name}_unverified")
        return
    if value < threshold:
        hard_fail.append(f"{name}_below_minimum")


def apply_soft_criteria(criteria: dict, config: dict, hard_fail: list) -> None:
    """The five configurable soft criteria, each screened at its symbol_screen
    level. `config` is the calling strategy's own sub-config (its own min_* /
    near_miss_min_* thresholds); the screen levels ride along on
    config["_symbol_screen"]. Mutates `hard_fail` in place.
    """
    levels = _screen_levels(config)
    _soft_gate(
        criteria.get("avg_volume"),
        config["min_avg_volume"],
        config["near_miss_min_avg_volume"],
        levels["avg_volume"],
        "avg_volume",
        hard_fail,
    )
    _soft_gate(
        criteria.get("winrate"),
        config["min_winrate"],
        config["near_miss_min_winrate"],
        levels["winrate"],
        "winrate",
        hard_fail,
    )
    _soft_gate(
        criteria.get("iv_rv_ratio"),
        config["min_iv_rv_ratio"],
        config["near_miss_min_iv_rv_ratio"],
        levels["iv_rv_ratio"],
        "iv_rv_ratio",
        hard_fail,
    )
    _soft_gate(
        criteria.get("market_cap"),
        config["min_market_cap"],
        config["near_miss_min_market_cap"],
        levels["market_cap"],
        "market_cap",
        hard_fail,
    )
    _soft_gate(
        criteria.get("combined_option_volume"),
        config["min_combined_option_volume"],
        config["near_miss_min_combined_option_volume"],
        levels["combined_option_volume"],
        "combined_option_volume",
        hard_fail,
    )


def apply_liquidity_gates(criteria: dict, config: dict, hard_fail: list) -> None:
    """Shared liquidity HARD filters (open interest, bid/ask spread, weekly
    cadence), applied identically by every earnings strategy's apply_tiering.
    Market cap and option volume are configurable soft criteria -- see
    apply_soft_criteria. `config` is the calling strategy's own sub-config.
    Mutates `hard_fail` in place.
    """
    if criteria.get("combined_open_interest") is None:
        hard_fail.append("combined_open_interest_unverified")
    elif criteria["combined_open_interest"] < config["min_combined_open_interest"]:
        hard_fail.append("combined_open_interest_below_minimum")

    if criteria.get("bid_ask_spread_pct") is None:
        hard_fail.append("bid_ask_spread_pct_unverified")
    elif criteria["bid_ask_spread_pct"] > config["max_bid_ask_spread_pct"]:
        hard_fail.append("bid_ask_spread_too_wide")

    if config.get("require_weekly_options", SCREEN_DEFAULTS["require_weekly_options"]):
        if criteria.get("has_weekly_options") is None:
            hard_fail.append("has_weekly_options_unverified")
        elif not criteria["has_weekly_options"]:
            hard_fail.append("no_weekly_options")


# Which measurement each reject reason is about: reason -> (criteria key, threshold, comparator).
#
# `threshold` is a key in the calling strategy's own sub-config, or a (strict, near_miss) pair for
# the five soft criteria -- which bar actually applied depends on that criterion's symbol_screen
# level, resolved per call in `explain_reject_reasons`. `comparator` reads as "measured {cmp}
# threshold was required": "<" a floor the value fell under, ">" a ceiling it went over, "flag" a
# boolean with no numeric bar.
#
# Deliberately a lookup table rather than plumbing the numbers out of every gate: the gates live
# across scanner.py and six strategy files and mutate a plain list of strings, so threading a
# structured accumulator through all of them would touch every screening path at once. This is
# derived at logging time instead, and `test_reject_reason_map_covers_every_gate` sweeps every
# strategy's apply_tiering to fail if a gate ever emits a reason that is missing here. A reason not
# in the map still records -- as a name with no measurement -- rather than being dropped.
_SOFT_REJECT_CRITERIA = ("avg_volume", "winrate", "iv_rv_ratio", "market_cap", "combined_option_volume")

_REJECT_REASON_MAP: dict[str, tuple[str, object, str]] = {
    "price_below_minimum": ("price", "min_price", "<"),
    "term_structure_insufficient": ("term_structure", "min_term_structure", ">"),
    "expected_move_below_minimum": ("expected_move_dollars", "min_expected_move_dollars", "<"),
    "expected_move_pct_below_minimum": ("expected_move_pct", "min_expected_move_pct", "<"),
    "atm_delta_abs_above_maximum": ("atm_delta_abs", "max_atm_delta_abs", ">"),
    "front_expiration_days_too_far_out": ("front_expiration_days", "max_front_expiration_days", ">"),
    "combined_open_interest_below_minimum": (
        "combined_open_interest",
        "min_combined_open_interest",
        "<",
    ),
    "bid_ask_spread_too_wide": ("bid_ask_spread_pct", "max_bid_ask_spread_pct", ">"),
    "no_weekly_options": ("has_weekly_options", None, "flag"),
    "insufficient_skew_signal": ("skew_abs", "min_skew_abs", "<"),
    "realized_move_too_inconsistent": (
        "realized_move_dispersion_pct",
        "max_realized_move_dispersion_pct",
        ">",
    ),
    "move_tail_veto": ("move_tail_veto", "move_tail_multiple", "flag"),
    "chain_complete_unverified": ("chain_complete", None, "flag"),
    # expected_move_butterfly: the skew read sits between its two cuts, so no side is called.
    "direction_signal_neutral": ("rr25", None, "flag"),
    **{
        f"{name}_below_minimum": (name, (f"min_{name}", f"near_miss_min_{name}"), "<")
        for name in _SOFT_REJECT_CRITERIA
    },
    # Every gate's "we could not measure this" branch. The criterion is what was missing; there is
    # no threshold, because nothing was compared to one. Listed as (reason prefix, criteria key)
    # because the two are not always the same word -- iron_fly reports `expected_move_unverified`
    # for a missing `expected_move_dollars`.
    **{
        f"{prefix}_unverified": (criterion, None, "unverified")
        for prefix, criterion in (
            *((name, name) for name in _SOFT_REJECT_CRITERIA),
            ("price", "price"),
            ("term_structure", "term_structure"),
            ("expected_move", "expected_move_dollars"),
            ("expected_move_pct", "expected_move_pct"),
            ("atm_delta_abs", "atm_delta_abs"),
            ("front_expiration_days", "front_expiration_days"),
            ("combined_open_interest", "combined_open_interest"),
            ("bid_ask_spread_pct", "bid_ask_spread_pct"),
            ("has_weekly_options", "has_weekly_options"),
            ("skew_abs", "skew_abs"),
            ("rr25", "rr25"),
        )
    },
}


# Reasons that carry no measurement BY DESIGN, not by omission. `no_listed_options` is the whole
# reason there is no criteria dict to measure -- the name has no option chain, so every chain-derived
# criterion is absent rather than out of range. Listed explicitly so the drift test can tell a
# deliberate blank from a gate someone forgot to map.
UNMEASURABLE_REJECT_REASONS = frozenset({"no_listed_options"})


def explain_reject_reasons(reasons: list[str], criteria: dict, strategy_config: dict) -> list[dict]:
    """Attach the measured value and the threshold it missed to each reason in `reasons`.

    A reason name says which gate fired. It cannot say whether the name was a hair under the bar or
    two orders of magnitude under it -- and that distance is the only thing that tells you a
    threshold is mistuned rather than doing its job. Recording it at scan time also pins the
    threshold as it stood that night, so a later analysis is not silently re-deriving today's config
    against last month's decisions.

    Returns one dict per reason: `{reason, criterion, measured, threshold, comparator}`, with
    `criterion`/`threshold` absent for a reason the map doesn't know (retired names live on in the
    ledger -- `avg_volume_below_near_miss` has 1,036 rows and no producer in the source any more).
    """
    levels = _screen_levels(strategy_config)
    out: list[dict] = []
    for reason in reasons:
        spec = _REJECT_REASON_MAP.get(reason)
        if spec is None:
            out.append({"reason": reason})
            continue
        criterion, threshold_key, comparator = spec
        if isinstance(threshold_key, tuple):
            strict, near_miss = threshold_key
            threshold_key = near_miss if levels.get(criterion) == "near_miss" else strict
        out.append(
            {
                "reason": reason,
                "criterion": criterion,
                "measured": criteria.get(criterion),
                "threshold": strategy_config.get(threshold_key) if threshold_key else None,
                "comparator": comparator,
            }
        )
    return out


def apply_move_tail_gate(criteria: dict, config: dict, hard_fail: list) -> None:
    """Optional reject for a name whose historical earnings moves include a blowout quarter
    (see compute_historical_move_stats' move_tail_veto: at least one of the last
    winrate_lookback_quarters moves was >= move_tail_multiple x the mean). Off by default
    (`symbol_screen.move_tail: "off"`) -- this is a record-only signal until the recorded
    entry_reviews data supports calibrating move_tail_multiple; set to "veto" to enforce it.
    A missing (never-computed) value never gates, unlike the other soft criteria -- move
    stats require winrate's own Dolt history, so a genuinely undecidable case here should
    fall through to whatever the other criteria decide, not add a second unverified reject.
    """
    level = _screen_levels(config).get("move_tail", "off")
    if level != "veto":
        return
    if criteria.get("move_tail_veto"):
        hard_fail.append("move_tail_veto")


def is_monthly_expiration(d) -> bool:
    """True if `d` is a standard monthly options expiration (the third
    Friday of its month). Used to distinguish "true" monthly cycles from
    weekly expirations that happen to be some number of days out --
    relevant wherever a strategy specifically wants term-structure
    separation from a genuine monthly cycle, not just any later date.
    """
    if d.weekday() != 4:  # Friday
        return False
    return 15 <= d.day <= 21


def nearest_expiration_at_least_days_after(
    expirations: list, after: object, min_days: int, monthly_only: bool = False
):
    """Nearest expiration that is at least `min_days` after `after`, optionally
    restricted to true monthly cycles (see is_monthly_expiration). Returns
    None if no candidate qualifies. `expirations` need not be pre-sorted.
    """
    candidates = [e for e in expirations if (e - after).days >= min_days]
    if monthly_only:
        candidates = [e for e in candidates if is_monthly_expiration(e)]
    if not candidates:
        return None
    return min(candidates)


def atm_entry(entries: list[dict], option_type: str, underlying_price: float) -> dict | None:
    """Closest-to-ATM entry of the given type ('call' or 'put') from a
    tt.py get_option_chain 'chain' list for one expiration. tt.py's
    entries come from the tastytrade SDK's serialized Option model, whose
    `option_type` field is typically 'C'/'P' (or 'Call'/'Put' depending on
    SDK version) -- matched case-insensitively on the first letter to be
    resilient to either form, mirroring MEICAgent's own _is_call/_is_put.
    """
    want = option_type[0].lower()
    matches = [e for e in entries if str(e.get("option_type", "")).strip().lower().startswith(want)]
    if not matches:
        return None
    return min(matches, key=lambda e: abs(float(e["strike_price"]) - underlying_price))


def et_today() -> _date:
    """Today's session date in Eastern, never the host's local date: a host east of ET is already
    on tomorrow's date for the last hours of the entry window, and would file the scan, the front
    expiration's days-out and the carried-position count under the wrong session."""
    return _clock.now_et().date()


def iron_structure_error(
    short_call: float, short_put: float, long_call: float, long_put: float, net_credit: float
) -> str | None:
    """Why an iron fly / iron condor's strikes and credit make a malformed order, or None.

    `nearest_strike_entry` picks the listed strike nearest a target and knows nothing of direction,
    so on a sparse or irregular grid a wing can land at or inside its own short strike. Each wing
    must be strictly beyond its short (call wing above the short call, put wing below the short
    put), and the order must take in a credit: a structure that pays to open is not the trade this
    module is measuring, and its limit price would route as a debit.
    """
    if long_call <= short_call:
        return f"call wing {long_call:g} not above short call {short_call:g}"
    if long_put >= short_put:
        return f"put wing {long_put:g} not below short put {short_put:g}"
    if round(net_credit, 2) <= 0:
        return f"net credit {net_credit:.2f} is not positive"
    return None


def nearest_strike_entry(
    entries: list[dict], option_type: str, target_strike: float, exclude_strike: float
) -> dict | None:
    """Like atm_entry, but targets an arbitrary strike (for wing/spread
    selection) and excludes a given strike so a degenerate zero-width
    spread can't be picked when strikes are sparse.
    """
    want = option_type[0].lower()
    matches = [
        e
        for e in entries
        if str(e.get("option_type", "")).strip().lower().startswith(want)
        and float(e["strike_price"]) != exclude_strike
    ]
    if not matches:
        return None
    return min(matches, key=lambda e: abs(float(e["strike_price"]) - target_strike))


def _shrunk_winrate(winrate: float | None, sample_size: int, target_sample: int = 8) -> float:
    """Shrink winrate toward a neutral 0.5 prior when sample_size is small,
    so an 8-quarter 85% winrate doesn't lose to a 1-quarter 100% winrate --
    the latter carries far less information despite the higher raw number.
    """
    if winrate is None or not sample_size:
        return 0.5
    shrink = min(sample_size / target_sample, 1.0)
    return 0.5 + shrink * (winrate - 0.5)


def compute_composite_score(criteria: dict, winrate_sample_size: int = 0) -> float | None:
    """Composite ranking score for an accepted candidate, built from signals
    common to any earnings-vol-selling strategy: term structure (or, absent
    that, skew_abs -- broken_wing_butterfly has no back-month/term-structure
    signal, only a call/put skew reading, and needs a comparable score so it
    isn't silently unrankable next to the strategies that do have
    term_structure; expected_move_butterfly carries neither and is never
    ranked), IV/RV ratio, winrate. No new
    data, just combining what a strategy's tiering already required to be
    present.

    Returns None if neither term_structure nor skew_abs is present; a
    candidate can't be ranked without one of them. IV/RV ratio and winrate
    are secondary confirmations of the same "is IV overpriced" question as
    the core edge signal, not independent signals, so they're applied as
    multiplicative adjustments rather than summed as separate scores --
    summing would let a strong core signal and a merely-neutral IV/RV ratio
    look identical to two moderate signals combined, which isn't the intent
    (a strong core signal should still rank higher than two average ones).
    """
    edge = criteria.get("term_structure")
    if edge is None:
        edge = criteria.get("skew_abs")
        if edge is None:
            return None
    iv_rv = criteria.get("iv_rv_ratio") or 1.0
    wr = _shrunk_winrate(criteria.get("winrate"), winrate_sample_size)
    return abs(edge) * iv_rv * wr


def richest_criteria(results: list[dict]) -> tuple[dict, str | None, float | None]:
    """The fullest criteria dict across a symbol's per-strategy results (they share the
    symbol-level fields; some strategies add extras, so take the largest), which strategy
    it came from, and that result's own composite_score (kept alongside criteria rather
    than inside it, matching evaluate_symbol's own result shape). Shared by
    rank_strategies.py's single-best-per-symbol path and strat_test_harness.py's
    forced-sampling harness so both callers' entry_reviews rows are built from the same
    rule, whichever strategy happened to fetch the richest data for a symbol that day.
    """
    best: dict = {}
    best_name = None
    best_score = None
    for r in results:
        c = r.get("criteria") or {}
        if len(c) > len(best):
            best = c
            best_name = r.get("name")
            best_score = r.get("composite_score")
    return best, best_name, best_score


def build_entry_review_spec(
    scan_date: str,
    symbol: str,
    timing: str | None,
    criteria: dict,
    strategy: str | None,
    selected: bool,
    reason: str | None,
    composite_score: float | None = None,
    logged_at: float | None = None,
    timing_assumed: bool | None = None,
) -> dict:
    """Assembles one entry_reviews row (db.py/db_paper.py's save_entry_review payload) from
    a symbol's richest per-strategy criteria dict -- the data reviewed during an entry scan
    plus the accept/reject decision, recorded whether the symbol was ultimately selected or
    not. Shared by rank_strategies.py (agent-driven live/paper path) and
    strat_test_harness.py (the automated forced-sampling paper harness) so a screened
    symbol's full metric vector is recorded identically regardless of which caller ran the
    scan. `criteria_json` keeps the full dict verbatim for fields not promoted to their own
    column (e.g. per-strategy skew_abs, chain_complete).

    `timing_assumed` records whether `timing` came from the earnings calendar or from
    `fetch_entry_window_calendar`'s missing-`when` fallback -- the screening trail should never
    read as though the calendar stated a timing it did not.
    """
    return {
        "scan_date": scan_date,
        "symbol": symbol,
        "timing": timing,
        "timing_assumed": timing_assumed,
        "strategy": strategy,
        "price": criteria.get("price"),
        "volume": criteria.get("avg_volume"),
        "winrate": criteria.get("winrate"),
        "winrate_sample": criteria.get("winrate_sample_size"),
        "iv_rv_ratio": criteria.get("iv_rv_ratio"),
        "iv_rv_source": criteria.get("iv_rv_source"),
        "term_structure": criteria.get("term_structure"),
        "front_iv": criteria.get("front_iv"),
        "back_iv": criteria.get("back_iv"),
        "front_dte": criteria.get("front_dte"),
        "back_dte": criteria.get("back_dte"),
        "front_expiration": criteria.get("front_expiration"),
        "back_expiration": criteria.get("back_expiration"),
        "market_cap": criteria.get("market_cap"),
        "expected_move": criteria.get("expected_move_dollars") or criteria.get("expected_move"),
        "expected_move_pct": criteria.get("expected_move_pct"),
        "expected_move_method": criteria.get("expected_move_method"),
        "expected_move_reason": criteria.get("expected_move_reason"),
        "expected_move_straddle": criteria.get("expected_move_straddle"),
        "expected_move_event": criteria.get("expected_move_event"),
        "combined_open_interest": criteria.get("combined_open_interest"),
        "combined_option_volume": criteria.get("combined_option_volume"),
        "bid_ask_spread_pct": criteria.get("bid_ask_spread_pct"),
        "net_combo_spread_pct": criteria.get("net_combo_spread_pct"),
        "avg_actual_move_pct": criteria.get("avg_actual_move_pct"),
        "move_dispersion_pct": criteria.get("move_dispersion_pct")
        or criteria.get("realized_move_dispersion_pct"),
        "max_actual_move_pct": criteria.get("max_actual_move_pct"),
        "implied_vs_avg_actual": criteria.get("implied_vs_avg_actual"),
        "move_tail_veto": criteria.get("move_tail_veto"),
        "iv_rank": criteria.get("iv_rank"),
        "iv_percentile": criteria.get("iv_percentile"),
        "composite_score": composite_score,
        "selected": selected,
        "reason": reason,
        "criteria_json": criteria,
        "logged_at": logged_at if logged_at is not None else time.time(),
    }


def fetch_quotes_by_symbol(underlying_symbol: str, expiration, option_symbols: list, price: float) -> dict:
    """Live quotes for a specific set of already-known option symbols (e.g.
    a stored position's entry legs, parsed from `trades.legs_json`), keyed
    by exact symbol -- not a nearest-strike lookup, since the legs are
    already known precisely from when the position was opened. Shared by
    every single-expiration strategy's close mechanism (see
    compute_generic_exit_debit) so no strategy re-implements its own
    quote-fetch-and-match logic for closing.
    """
    chain = call_tt(
        [
            "get_option_chain",
            "--symbol",
            underlying_symbol,
            "--expiration",
            str(expiration),
            "--include_quotes",
            "--include_greeks",
            "--strike_count",
            "999",
            "--around_price",
            str(price),
        ]
    )
    if not chain.get("ok"):
        return {}
    entries = chain["chain"].get(str(expiration), [])
    wanted = set(option_symbols)
    return {e["symbol"]: e for e in entries if e["symbol"] in wanted}


# Exits are priced at mid for positions ENTERED on or after this session (the 2026-10-26
# `exit_fill_basis` break), the same basis as entries, with the slippage haircut charged as a cost
# on both sides. Older positions run off on the natural side they were opened under, so no trade
# is measured half under one fill model and half under the other.
MID_EXIT_FROM = "2026-10-26"

_ET = ZoneInfo("America/New_York")


def exit_basis(trade: dict) -> str:
    """ "mid" for a position entered on/after MID_EXIT_FROM, else "natural" (a row with no entry
    stamp is an old one)."""
    opened = trade.get("opened_at")
    if opened is None:
        return "natural"
    if isinstance(opened, str):
        session = opened[:10]
    else:
        session = datetime.fromtimestamp(float(opened), _ET).date().isoformat()
    return "mid" if session >= MID_EXIT_FROM else "natural"


def exit_debit_bounds(legs: list[dict]) -> tuple[float, float] | None:
    """The range a single-expiration structure's exit debit can take, from its payoff at expiry:
    `(-max value, -min value)` per share, in exit_debit's sign convention. None for a structure
    spanning expirations (a calendar) or with unbounded payoff, where no clamp is defined.

    The payoff is piecewise linear in the underlying with kinks only at strikes, so its extremes
    lie at 0, at a strike, or at infinity -- and only a non-zero slope past the top strike makes
    it unbounded."""
    parsed = []
    for leg in legs:
        p = parse_occ(leg["symbol"])
        if p is None:
            return None
        sign = 1 if leg["action"] == "Buy to Open" else -1
        parsed.append((p[1], p[2], p[3], sign * leg.get("quantity", 1)))
    if len({p[0] for p in parsed}) != 1:
        return None
    top_slope = sum(q for _, right, _, q in parsed if right == "C")
    if top_slope != 0:
        return None

    def value(s: float) -> float:
        return sum(q * (max(s - k, 0.0) if right == "C" else max(k - s, 0.0)) for _, right, k, q in parsed)

    values = [value(0.0)] + [value(k) for _, _, k, _ in parsed]
    return -max(values), -min(values)


def compute_generic_exit_debit(legs: list[dict], quotes: dict, basis: str = "natural") -> float | None:
    """Signed exit debit for closing an arbitrary multi-leg single-expiration
    position, given its original entry legs (`{symbol, action, quantity}`,
    e.g. parsed from `trades.legs_json`) and live quotes keyed by exact
    option symbol (see fetch_quotes_by_symbol), generalized to any leg
    count/shape (iron_condor's two distinct short strikes,
    expected_move_butterfly's asymmetric strikes with a x2 short quantity)
    instead of duplicated per strategy.

    `basis` (`exit_basis(trade)`) picks the fill:
      - "natural": entry-`"Sell to Open"` legs are bought back at ask, entry-`"Buy to Open"` legs
        sold at bid, conceding the spread inside the price (costs.natural_exit_costs then charges
        no haircut).
      - "mid": every leg at its mid, as entries are priced, with the haircut charged as a cost;
        clamped to the structure's payoff range (`exit_debit_bounds`), because a mark off a wide
        or one-sided book can otherwise price a spread above its width.

    Same sign convention as entry_credit: positive means it costs money to
    close, negative means closing nets a credit -- `pnl = (entry_credit -
    exit_debit) * 100` works unchanged for both credit and debit strategies.

    Returns None if any leg's required quote side is missing -- callers
    should retry next tick rather than close on incomplete data, same
    discipline as iron_fly's existing close logic.
    """
    total = 0.0
    for leg in legs:
        q = quotes.get(leg["symbol"])
        if q is None:
            return None
        qty = leg.get("quantity", 1)
        if basis == "mid":
            if q.get("bid") is None or q.get("ask") is None:
                return None
            mid = (q["bid"] + q["ask"]) / 2.0
            total += qty * mid if leg["action"] == "Sell to Open" else -qty * mid
        elif leg["action"] == "Sell to Open":
            if q.get("ask") is None:
                return None
            total += qty * q["ask"]
        elif leg["action"] == "Buy to Open":
            if q.get("bid") is None:
                return None
            total -= qty * q["bid"]
    if basis == "mid":
        bounds = exit_debit_bounds(legs)
        if bounds is not None:
            total = min(max(total, bounds[0]), bounds[1])
    return total


def evaluate_debit_spread_exit(entry_credit: float, exit_debit: float, config: dict) -> dict:
    """Shared profit-target/stop-loss check for simple debit-spread
    strategies that close as a single unit (expected_move_butterfly today;
    reusable by any future single-unit debit strategy). `entry_credit` is
    stored negative (debit paid); `exit_debit` follows the same sign
    convention (negative = nets a credit on close).

    Calibrated against debit-butterfly-specific research: 25-50% of max
    profit as a target, a stop around a 25-50% loss of the debit paid --
    deliberately tighter than double_calendar's calendar-spread-calibrated
    stop_loss_pct_of_debit (1.0), since this is a structurally different,
    faster-resolving overnight position, not a multi-week calendar. Not
    backtested for this project specifically.
    """
    entry_debit = abs(entry_credit)
    value_received_on_close = -exit_debit
    profit = value_received_on_close - entry_debit
    profit_target_pct = config.get("profit_target_pct", DEBIT_EXIT_DEFAULTS["profit_target_pct"])
    stop_loss_pct_of_debit = config.get(
        "stop_loss_pct_of_debit", DEBIT_EXIT_DEFAULTS["stop_loss_pct_of_debit"]
    )
    if profit >= entry_debit * profit_target_pct:
        return {"action": "close_all", "reason": "profit_target"}
    if (entry_debit - value_received_on_close) >= entry_debit * stop_loss_pct_of_debit:
        return {"action": "close_all", "reason": "stop_loss"}
    return {"action": "hold"}


def evaluate_credit_spread_exit(entry_credit: float, exit_debit: float, config: dict) -> dict:
    """Shared profit-target/stop-loss check for credit-spread strategies
    that enter for a net credit and close as a single unit (broken_wing_butterfly).

    Calibrated against earnings trading conventions: profit targets of 10% of
    credit collected, stop losses at 2.0-2.6x credit received. Unlike
    evaluate_debit_spread_exit which is for positions that PAY upfront,
    this is for positions that COLLECT upfront (credit butterflies, iron spreads
    that net credit).

    `entry_credit`: credit received upfront (stored negative per convention, e.g., -2.00)
    `exit_debit`: cost to close position (positive = costs money to close)

    The key insight: a credit-receiving position has built-in loss protection
    equal to the credit collected. Max loss = (far_strike - near_strike) - credit.
    """
    credit_received = abs(entry_credit)  # Convert from stored negative to positive
    profit = credit_received - exit_debit
    profit_target_pct = config.get("profit_target_pct", CREDIT_EXIT_DEFAULTS["profit_target_pct"])
    stop_loss_credit_multiple = config.get(
        "stop_loss_credit_multiple", CREDIT_EXIT_DEFAULTS["stop_loss_credit_multiple"]
    )

    if profit >= credit_received * profit_target_pct:
        return {"action": "close_all", "reason": "profit_target"}
    if exit_debit >= credit_received * stop_loss_credit_multiple:
        return {"action": "close_all", "reason": "stop_loss"}
    return {"action": "hold"}


def select_side(symbol: str, front_expiration, price: float, config: dict) -> dict:
    """25-delta risk reversal (call IV - put IV at matched |delta|, the
    industry-standard skew measure) to pick which side to sell. Used by
    directional_credit_spread to choose call or put side via skew analysis.

    25-delta matched comparison avoids the structural put skew distortion
    that would appear if comparing raw IV at dollar-distance strikes (price
    +/- expected_move) with unequal deltas.
    """
    chain = call_tt(
        [
            "get_option_chain",
            "--symbol",
            symbol,
            "--expiration",
            str(front_expiration),
            "--include_greeks",
            "--strike_count",
            "40",
            "--around_price",
            str(price),
        ]
    )
    if not chain.get("ok"):
        return {"ok": False, "error": chain.get("error", "get_option_chain failed")}
    entries = chain["chain"].get(str(front_expiration), [])

    target_delta = config.get("skew_delta_target", SCREEN_DEFAULTS["skew_delta_target"])
    calls = [
        e
        for e in entries
        if str(e.get("option_type", "")).strip().lower().startswith("c") and e.get("delta") is not None
    ]
    puts = [
        e
        for e in entries
        if str(e.get("option_type", "")).strip().lower().startswith("p") and e.get("delta") is not None
    ]
    if not calls or not puts:
        return {"ok": False, "error": "no greeks/delta data for skew measurement"}

    call_ref = min(calls, key=lambda e: abs(abs(e["delta"]) - target_delta))
    put_ref = min(puts, key=lambda e: abs(abs(e["delta"]) - target_delta))
    if call_ref.get("iv") is None or put_ref.get("iv") is None:
        return {"ok": False, "error": "no iv data for risk-reversal candidates"}

    call_iv, put_iv = call_ref["iv"], put_ref["iv"]
    side = "call" if call_iv >= put_iv else "put"
    return {"ok": True, "side": side, "call_iv": call_iv, "put_iv": put_iv, "skew": call_iv - put_iv}


def rank_candidates(candidates: list[dict], config: dict) -> list[dict]:
    """Rank accepted candidates from a strategy's get_candidates output by
    compute_composite_score, descending. Rejected candidates are excluded
    entirely -- ranking a name that failed the screen would imply it's
    viable with enough of a score, which it isn't.
    """
    scored = []
    for c in candidates:
        if not c.get("accepted"):
            continue
        score = compute_composite_score(c["criteria"], c.get("winrate_sample_size", 0))
        if score is None:
            continue
        scored.append({**c, "composite_score": score})
    scored.sort(key=lambda c: c["composite_score"], reverse=True)
    return scored


def select_positions(ranked: list[dict], config: dict) -> dict:
    """Walk a ranked candidate list applying max_concurrent_earnings_positions
    and correlation_block_list, selecting the top-scoring candidates that
    don't collide. Diversifies across names rather than concentrating in
    whichever single candidate scores highest -- earnings-move risk is
    idiosyncratic per name, so spreading a limited position budget across
    several qualifying names is sounder than betting it all on the top
    score, whose precision doesn't warrant that much confidence.
    """
    max_positions = config.get(
        "max_concurrent_earnings_positions", MODULE_DEFAULTS["max_concurrent_earnings_positions"]
    )
    block_list = config.get("correlation_block_list", [])

    def _group_of(symbol: str) -> int | None:
        for i, group in enumerate(block_list):
            if symbol in group:
                return i
        return None

    selected: list[dict] = []
    skipped: list[dict] = []
    used_groups: set[int] = set()

    for c in ranked:
        if len(selected) >= max_positions:
            skipped.append({"symbol": c["symbol"], "reason": "max_positions_reached"})
            continue
        group = _group_of(c["symbol"])
        if group is not None and group in used_groups:
            skipped.append({"symbol": c["symbol"], "reason": "correlation_block"})
            continue
        selected.append(c)
        if group is not None:
            used_groups.add(group)

    return {"selected": selected, "skipped": skipped}


def run_candidate_scan(
    args_date: str,
    config: dict,
    fetch_criteria_fn,
    apply_tiering_fn,
    strategy_config: dict,
    extra_criteria_fn=None,
) -> dict:
    """Shared cmd_get_candidates body: calendar fetch, per-symbol criteria
    (strategy-specific fetch_criteria_fn plus the common avg_volume/
    iv_rv_ratio/winrate signals), tiering, ranking, and position selection.
    Every earnings strategy's cmd_get_candidates is a thin wrapper around
    this -- only the strategy-specific fetch/tiering functions differ.

    `extra_criteria_fn(symbol, config, lookback, criteria)`, if given, is
    called after the common signals are populated and may mutate `criteria`
    in place (e.g. double_calendar's realized_move_dispersion step) --
    the one genuine per-strategy addition inside an otherwise identical loop.
    """
    iso_date = datetime.strptime(args_date, "%m/%d/%Y").strftime("%Y-%m-%d")
    calendar = fetch_dolthub_calendar(iso_date, config)
    lookback = winrate_lookback(config)

    candidates = []
    for entry in calendar:
        symbol = entry["symbol"]
        criteria: dict = {}

        broker = fetch_criteria_fn(symbol, entry["date"], entry["timing"], config)
        if broker.get("ok"):
            criteria.update(broker["criteria"])
        broker_error = None if broker.get("ok") else broker.get("error")

        avg_volume = fetch_avg_volume(symbol, config)
        ivrv = fetch_iv_rv_ratio(symbol, config)
        winrate = compute_winrate(symbol, config, lookback)
        winrate_sample_size = winrate["sample_size"]
        move_stats = move_stats_from_quarters(symbol, winrate["quarters"], config)

        apply_common_signals(
            criteria,
            avg_volume,
            ivrv["iv_rv_ratio"] if ivrv.get("ok") else None,
            winrate["winrate"],
            winrate_sample_size,
            move_stats,
            winrate.get("skip_counts"),
        )

        if extra_criteria_fn is not None:
            extra_criteria_fn(symbol, config, lookback, criteria)

        tiering = apply_tiering_fn(criteria, strategy_config)

        candidates.append(
            {
                "symbol": symbol,
                "earnings_timing": entry["timing"],
                "accepted": tiering["accepted"],
                "reject_reasons": tiering["reject_reasons"],
                "criteria": criteria,
                "winrate_sample_size": winrate_sample_size,
                "broker_data_error": broker_error,
            }
        )

    candidates.sort(key=lambda c: 0 if c["accepted"] else 1)

    ranked = rank_candidates(candidates, config)
    selection = select_positions(ranked, config)

    return {
        "ok": True,
        "date": args_date,
        "candidates": candidates,
        "ranked": ranked,
        "selected": selection["selected"],
        "skipped_for_selection": selection["skipped"],
    }


def run_strategy_main(cmd_get_candidates_fn, fetch_order_fn) -> None:
    """Shared main()/argparse/dispatch scaffolding, byte-identical across
    every strategy file before this consolidation. `fetch_order_fn` is the
    strategy's own order-builder (e.g. fetch_iron_fly_order), called
    directly here instead of each file keeping its own three-line
    cmd_get_order wrapper.
    """
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)

    p_cand = sub.add_parser("get_candidates")
    p_cand.add_argument("--date", required=True)

    p_order = sub.add_parser("get_order")
    p_order.add_argument("--symbol", required=True)
    p_order.add_argument("--earnings_date", required=True)
    p_order.add_argument("--earnings_timing", required=True)

    args = parser.parse_args()
    if args.command == "get_candidates":
        result = cmd_get_candidates_fn(args)
    else:
        config = _load_config()
        result = fetch_order_fn(
            args.symbol.strip().upper(),
            _date.fromisoformat(args.earnings_date),
            args.earnings_timing,
            config,
        )
    json.dump(result, sys.stdout, default=str)


def cmd_get_winrate(args) -> dict:
    config = _load_config()
    return compute_winrate(args.symbol.strip().upper(), config, args.lookback_quarters)


def cmd_get_calendar(args) -> dict:
    config = _load_config()
    source = config.get("earnings_calendar_source", "dolthub")
    if source != "dolthub":
        raise NotImplementedError(f"calendar source '{source}' not implemented — only 'dolthub' is wired up")
    iso_date = datetime.strptime(args.date, "%m/%d/%Y").strftime("%Y-%m-%d")
    rows = fetch_dolthub_calendar(iso_date, config)
    for row in rows:
        row["date"] = str(row["date"])
    return {"ok": True, "date": args.date, "source": source, "tickers": rows}


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)

    p_cal = sub.add_parser("get_calendar")
    p_cal.add_argument("--date", required=True)

    p_ivrv = sub.add_parser("get_iv_rv")
    p_ivrv.add_argument("--symbol", required=True)

    p_winrate = sub.add_parser("get_winrate")
    p_winrate.add_argument("--symbol", required=True)
    p_winrate.add_argument("--lookback_quarters", type=int, default=8)

    args = parser.parse_args()
    dispatch = {
        "get_calendar": cmd_get_calendar,
        "get_iv_rv": cmd_get_iv_rv,
        "get_winrate": cmd_get_winrate,
    }
    result = dispatch[args.command](args)
    json.dump(result, sys.stdout, default=str)


if __name__ == "__main__":
    main()


def realized_move_dispersion(symbol: str, config: dict, lookback_quarters: int = 8) -> dict:
    """Standard deviation of historical realized earnings moves, as a % of pre-earnings price.

    A thin wrapper over `compute_historical_move_stats` that renames the fields to
    `mean_realized_move_pct` / `realized_move_dispersion_pct`. Those names are load-bearing: the
    calendar strategies' `apply_tiering` reads them, so the rename travels with the function.

    Low dispersion means the name's earnings-move behaviour is consistent; high dispersion means
    occasional blowout quarters that undermine a calendar spread's assumptions.

    Lives here rather than in a strategy because two strategies had byte-identical copies and both
    docstrings already said "shared for consistency" -- it is a SCREENING metric, not order-shaping
    code, so the one-order-builder-per-file convention does not apply to it.
    """
    stats = compute_historical_move_stats(symbol, config, lookback_quarters)
    if not stats.get("ok"):
        return {
            "ok": False,
            "symbol": symbol,
            "sample_size": stats.get("sample_size", 0),
            "error": stats.get("error", "insufficient sample for dispersion"),
        }
    return {
        "ok": True,
        "symbol": symbol,
        "sample_size": stats["sample_size"],
        "mean_realized_move_pct": stats["avg_actual_move_pct"],
        "realized_move_dispersion_pct": stats["move_dispersion_pct"],
    }


def candidates_command(args, fetch_price_and_term_structure, apply_tiering, strategy_config) -> dict:
    """The `get_candidates` CLI verb, which three strategies implemented identically.

    Wiring only -- it loads the config and hands `run_candidate_scan` its four arguments in the
    right order. That ORDER is the thing worth single-sourcing: it is positional, and a strategy
    that transposed two of them would scan happily against the wrong screen.

    Strategies whose verb does more than this keep their own (atm_calendar, double_calendar and
    broken_wing_butterfly all do), and no order-shaping code moves here.
    """
    config = _load_config()
    return run_candidate_scan(
        args.date, config, fetch_price_and_term_structure, apply_tiering, strategy_config(config)
    )
