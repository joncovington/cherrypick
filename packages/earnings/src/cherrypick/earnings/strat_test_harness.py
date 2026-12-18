"""Forced-sampling paper-trading harness for thoroughly testing every
strategy (see docs/strategy-testing-plan.md). `rank_strategies.py` opens
only the single best strategy per symbol per night -- fine for a one-structure
loop, but candidates are scarce enough that most strategies would starve
under natural selection and never reach a statistically meaningful sample
in weeks. This module instead opens a **separate strat_test paper book**
(the `profile` column in the shared data/paper_trades.db) with a trade for
*every* strategy that clears the screen on *every* viable symbol each night
-- up to one per (symbol, strategy) pair.

The book is split by `strat_test_portfolio` config: "per_strategy" (the
default) tags each trade `strat_test:<strategy>` so every strategy is its
own portfolio with its own P&L/equity curve (and a newly added strategy
automatically gets its own stream); "combined" keeps a single `strat_test`
book (see docs/paper-trading.md and _book_tag).

This is entirely separate from rank_strategies.py's own get_ranked_symbols -- it never
selects a single "best" strategy, never respects max_concurrent_earnings_
positions or the correlation block list (the test book intentionally holds
many overlapping positions at once). Always paper-only.

Sizing basis is config's available_capital_paper_mode (each per-strategy
book draws on the full basis, as independent paper accounts). Fills are
cost-adjusted via costs.py's tastytrade fee model, not mid-price.

Position sizing/P&L convention: `entry_credit`/`exit_debit`/`pnl` in
`trades` are stored **already multiplied by quantity** (not per-contract),
and each leg inside `legs_json` carries its real contract quantity (not
the get_order template's quantity=1) -- so `scanner.compute_generic_exit_
debit` and the existing `pnl = (entry_credit - exit_debit) * 100` formula
both work unchanged, without a second quantity multiplication anywhere.
`entry_cost`/`exit_cost` (from costs.py) are stored separately and kept
OUT of `pnl` itself -- `trades.pnl` stays gross, exactly like every other
caller of save_trade/save_close, so cost-adjusted expectancy is computed
downstream in strategy_metrics.py rather than baked into a column every
other reader of this table has always assumed is gross.

IV crush: `entry_iv`/`exit_iv` are the average live IV (from tastytrade's
option-chain greeks, already fetched alongside bid/ask for cost/exit-debit
purposes -- no extra network round trip) across this order's Sell-to-Open
legs specifically -- the side that's actually sold and later crushes, a
strategy-agnostic proxy that needs no per-strategy special-casing (see
_avg_sold_iv). `iv_crush = entry_iv - exit_iv` is computed downstream in
strategy_metrics.py, same pattern as cost-adjusted expectancy.

Commands:
  run_entries --date MM/DD/YYYY
  run_closes
"""

import argparse
import concurrent.futures as _cf
import json
import sys
import time
from datetime import datetime as _dt

from cherrypick.earnings import (
    costs,
    db_paper,
    exit_arm,
    filtered_arm,
    management,
    rank_strategies,
    scanner,
    session_clock,
    sizing,
    symbol_watch,
    universe,
)
from cherrypick.earnings.bounded import OpTimeout as _OpTimeout
from cherrypick.earnings.bounded import run_bounded as _run_bounded
from cherrypick.earnings.strategies import (
    atm_calendar,
    broken_wing_butterfly,
    directional_credit_spread,
    double_calendar,
    expected_move_butterfly,
    iron_condor,
    iron_fly,
)

TEST_PROFILE = "strat_test"

_ORDER_FNS = {
    "iron_fly": iron_fly.fetch_iron_fly_order,
    "double_calendar": double_calendar.fetch_double_calendar_order,
    "iron_condor": iron_condor.fetch_iron_condor_order,
    "atm_calendar": atm_calendar.fetch_atm_calendar_order,
    "directional_credit_spread": directional_credit_spread.fetch_directional_credit_spread_order,
    "broken_wing_butterfly": broken_wing_butterfly.fetch_broken_wing_butterfly_order,
    "expected_move_butterfly": expected_move_butterfly.fetch_expected_move_butterfly_order,
}

# Multi-day strategies are MANAGED, not force-closed: the 09:45 sweep consults the
# strategy's own evaluate_position (CLAUDE.md Steps 3b/3d) and closes only on its
# verdict -- profit target, stop, leg stop, or its own time_exit backstop ahead of
# front expiration. Force-closing them the morning after entry (the old behavior)
# measured a one-night structure nobody intends to trade. The five overnight
# strategies keep the unconditional sweep: that IS their close-window design
# ("IV crush already happened overnight; no more edge from holding").
_MULTI_DAY = {
    "atm_calendar": atm_calendar,
    "double_calendar": double_calendar,
    # Held to its expiry close or its take-profit, never swept the morning after: in the history
    # study a next-morning close paid a second set of costs on an unmatured fly and lost most.
    "expected_move_butterfly": expected_move_butterfly,
}

# Overnight-hold strategies keep the unconditional close-window backstop --
# unlike _MULTI_DAY, a "hold" verdict here never skips the close. But before falling
# through to that backstop, consult the strategy's own evaluate_position so a
# profit target, stop loss, or backstop that already fired gets its real reason (and
# the config's own thresholds, not just "close_window") recorded instead of masking it.
_OVERNIGHT_MANAGED = {
    "iron_fly": iron_fly,
    "iron_condor": iron_condor,
    "directional_credit_spread": directional_credit_spread,
    "broken_wing_butterfly": broken_wing_butterfly,
}


def _occ_expiration(symbol: str) -> str:
    """Parse YYYY-MM-DD out of a standard OCC option symbol. The date+C/P+
    strike suffix is a fixed 15 characters read from the right, so the
    root symbol's own length/padding (up to 6 chars, space-padded) doesn't
    matter -- avoids needing a second stored column for a calendar
    spread's back-month expiration; each leg's own symbol already encodes
    which expiration it belongs to.
    """
    suffix = symbol[-15:]
    yy, mm, dd = suffix[0:2], suffix[2:4], suffix[4:6]
    return f"20{yy}-{mm}-{dd}"


def _leg_quotes_for_symbols(underlying: str, leg_symbols: list[str], price: float) -> dict | None:
    """Live {symbol: {"bid","ask","iv"}} for every symbol in `leg_symbols`,
    fetched per distinct expiration (a calendar spread's legs span two) and
    merged. Returns None if any leg's quote is missing bid or ask (IV is
    optional -- greeks can be temporarily unavailable without blocking the
    trade itself, so a missing IV degrades only the IV-crush analysis, not
    the fill). `scanner.fetch_quotes_by_symbol` already requests
    --include_greeks, so IV is already in the response; this just surfaces
    it instead of discarding it."""
    expirations = {_occ_expiration(s) for s in leg_symbols}
    quotes: dict = {}
    for exp in expirations:
        quotes.update(scanner.fetch_quotes_by_symbol(underlying, exp, leg_symbols, price))

    result = {}
    for s in leg_symbols:
        q = quotes.get(s)
        if q is None or q.get("bid") is None or q.get("ask") is None:
            return None
        # delta rides along for double_calendar's per-leg stop (evaluate_position treats
        # a missing delta as "skip that check", same optionality as iv).
        #
        # `streamer_symbol` rides along for the same reason and was discarded here until 2026-08-25:
        # the response already carries it, and it
        # is the ONLY way a leg can later be found in the shared stream cache, which is keyed by
        # streamer symbol rather than OCC. Without it every open position fell back to the broker
        # for every mark forever -- and it must be captured from the chain rather than derived from
        # the OCC string, because a symbol this module invented would never match a cached quote and
        # would fail silently instead of loudly.
        result[s] = {
            "bid": q["bid"],
            "ask": q["ask"],
            "iv": q.get("iv"),
            "delta": q.get("delta"),
            "streamer_symbol": q.get("streamer_symbol"),
        }
    return result


def _with_streamer_symbols(legs: list[dict], quotes: dict) -> list[dict]:
    """Stamp each leg with the streamer symbol captured from the chain at entry.

    `provider.snapshot` translates a position's legs to cache keys through this field and refuses the
    whole position (`legs_missing_streamer_symbol`) without it, so a leg that lacks one can only ever
    be priced by the broker.
    """
    return [
        {**leg, "streamer_symbol": (quotes.get(leg.get("symbol")) or {}).get("streamer_symbol")}
        for leg in legs
    ]


def _register_open_legs(order_id: str, legs: list[dict]) -> None:
    """Declare this position's legs to the producer, via the table `stream_request`'s query reads.

    Best-effort on purpose: the position is already saved by the time this runs, and failing the
    trade over a telemetry write would trade a data-quality problem for a missing trade. A position
    whose legs never register is priced by the broker instead -- slower, and exactly what every
    position did before 2026-08-25, when nothing in the entry path ever called this and the table sat
    empty against 64 trades while both ends of the plumbing looked correct.
    """
    symbols = sorted({leg["streamer_symbol"] for leg in legs if leg.get("streamer_symbol")})
    if not symbols:
        return
    try:
        db_paper.cmd_set_open_legs(
            argparse.Namespace(data=json.dumps({"order_id": order_id, "streamer_symbols": symbols}))
        )
    except Exception:  # noqa: BLE001 -- never fail an opened position over its subscription record
        pass


def _avg_sold_iv(legs: list[dict], quotes: dict) -> float | None:
    """Average IV across an order's Sell-to-Open (short) legs -- the side
    that's actually sold and later crushes post-earnings. A strategy-
    agnostic proxy for "the IV that mattered": works unchanged for
    iron_fly's two short legs, a calendar's front-month short leg, a naked
    single short leg, etc., without per-strategy special-casing. Returns
    None if no short leg has an available IV (e.g. greeks momentarily
    missing), not zero -- a missing measurement, not a measured zero."""
    ivs = [
        quotes[leg["symbol"]]["iv"]
        for leg in legs
        if leg.get("action") == "Sell to Open" and quotes.get(leg["symbol"], {}).get("iv") is not None
    ]
    if not ivs:
        return None
    return sum(ivs) / len(ivs)


def _scaled_legs(template_legs: list[dict], quantity: int) -> list[dict]:
    """Scale a get_order leg template to the sized position for legs_json. Each leg's
    stored quantity is its own structure ratio (e.g. broken_wing_butterfly's x2 body;
    1 when the field is absent) times the position quantity. Overwriting with the
    position quantity instead would flatten a 1-2-1 fly to 1-1-1, and the close --
    which prices legs_json via scanner.compute_generic_exit_debit -- would buy the
    body back once while entry_credit had sold it twice: a phantom profit of one
    body price per contract on every ratioed structure."""
    return [{**leg, "quantity": int(leg.get("quantity", 1) or 1) * quantity} for leg in template_legs]


def _per_contract_credit(order: dict) -> float:
    """Per-contract entry credit (positive) or debit (returned negative, so
    the stored sign convention -- positive costs money to close, negative
    nets a credit -- stays consistent for every strategy). Field names vary
    per strategy's get_order result: iron_fly/iron_condor/directional use
    "credit", atm_calendar/double_calendar use "debit", and
    broken_wing_butterfly uses "net_debit". "total_credit" is kept
    in the lookup as a general fallback for any future credit strategy that
    aggregates multiple credit legs."""
    for key in ("credit", "total_credit"):
        if key in order:
            return order[key]
    for key in ("debit", "net_debit"):
        if key in order:
            return -order[key]
    raise KeyError(f"no credit/debit field found on order for strategy {order.get('strategy')!r}")


def _entry_context(criteria: dict, composite_score) -> dict:
    """The conditions this position was opened into, for slicing outcomes by regime later.

    Deliberately wider than it was. The original five keys omitted `bid_ask_spread_pct` entirely --
    0 of 64 trades carried it -- which is the single field the cost analysis most wants, since
    modelled slippage is 91% of cost and slippage is a function of spread. Regime data is the one
    thing that cannot be backfilled: a condition not captured at entry is gone, so the bar for
    including a field here is "might we ever want to slice on it", not "do we have a use today".
    With ~14 independent earnings events on file, that day is a long way off either way.

    Everything here is already in `criteria` at entry -- no extra fetch, no broker call. Costs are
    NOT duplicated in: `entry_cost`, `entry_slippage` and `capital_at_risk` are their own columns
    on `trades`, so cost-to-risk is a query over what is already stored rather than a stored field.
    Market-wide regime is likewise not copied here; `market_context` records VIX per scan_date and
    joins on it.
    """
    return {
        # Signal strength at entry
        "iv_rv_ratio": criteria.get("iv_rv_ratio"),
        "term_structure": criteria.get("term_structure"),
        "expected_move_pct": criteria.get("expected_move_pct"),
        # How the expected move was measured (2026-11-06 boundary), beside both numbers.
        "expected_move_dollars": criteria.get("expected_move_dollars"),
        "expected_move_method": criteria.get("expected_move_method"),
        "expected_move_reason": criteria.get("expected_move_reason"),
        "expected_move_straddle": criteria.get("expected_move_straddle"),
        "expected_move_event": criteria.get("expected_move_event"),
        "iv_rank": criteria.get("iv_rank"),
        "iv_percentile": criteria.get("iv_percentile"),
        # Implied vs this name's own realized history -- the edge these plays actually harvest
        "implied_vs_avg_actual": criteria.get("implied_vs_avg_actual"),
        "dispersion": criteria.get("realized_move_dispersion_pct"),
        "move_tail_veto": criteria.get("move_tail_veto"),
        # Execution quality: what the fill was up against
        "bid_ask_spread_pct": criteria.get("bid_ask_spread_pct"),
        "net_combo_spread_pct": criteria.get("net_combo_spread_pct"),
        "front_expiration_days": criteria.get("front_expiration_days"),
        # Liquidity band
        "market_cap": criteria.get("market_cap"),
        "avg_volume": criteria.get("avg_volume"),
        "combined_open_interest": criteria.get("combined_open_interest"),
        "combined_option_volume": criteria.get("combined_option_volume"),
        # Sample quality -- a winrate means little without the size behind it
        "skew_abs": criteria.get("skew_abs"),
        # The side a directional strategy took and the skew read behind it (expected_move_butterfly)
        "side": criteria.get("side"),
        "rr25": criteria.get("rr25"),
        "winrate": criteria.get("winrate"),
        "winrate_sample_size": criteria.get("winrate_sample_size"),
        "composite_score": composite_score,
    }


# --- Per-symbol entry review (the data reviewed for a symbol + the chosen/rejected decision) ---------
# Strategies retired from strat_test, each with the first session it opens nothing (2026-10-12,
# docs/measurement-boundaries.md). Dated in code because the registry has no per-strategy switch and a
# deleted `strategies.<name>` block would raise rather than disable; dated so it can merge before the
# boundary and bind on it. The 20-session review in the config's own note set the rule: fewer than 5
# entries, or losing, retires the calendars. Through 10-12 atm_calendar ran 56 trades at 21% won for
# -$6,349, double_calendar 35 at 14% for -$3,660. broken_wing_butterfly retires at the 2026-10-26
# boundary (results review of 2026-10-23): its costs are about 54% of the premium it collects, against
# 3-9% for every other structure, and it lost net in every era (50 control trades, -$2,334).
STRAT_TEST_RETIRED = {
    "atm_calendar": "2026-10-15",
    "double_calendar": "2026-10-15",
    "broken_wing_butterfly": "2026-10-26",
}


def strategy_retired(strategy_name: str, session: str) -> bool:
    """Is this strategy retired from the harness as of `session` (an ISO date)?"""
    since = STRAT_TEST_RETIRED.get(strategy_name)
    return since is not None and str(session) >= since


# Strategies added to strat_test, each with the first session it may open anything -- the same
# dated-in-code shape as STRAT_TEST_RETIRED. Before that session the screen row is still written and
# the opening is refused as an execution-stage `strategy_not_started` drop. expected_move_butterfly
# starts 2026-10-14, ahead of the 10-19 boundary at the operator's request, under its own
# `strat_test_strategies` break (docs/measurement-boundaries.md).
STRAT_TEST_STARTS = {"expected_move_butterfly": "2026-10-14"}


def strategy_not_started(strategy_name: str, session: str) -> bool:
    """Is `session` (an ISO date) before this strategy's first strat_test session?"""
    since = STRAT_TEST_STARTS.get(strategy_name)
    return since is not None and str(session) < since


def _book_tag(config: dict, strategy_name: str) -> str:
    """The paper-book (profile) tag a strat_test trade is written under. In
    "per_strategy" mode (the default) each strategy gets its own book,
    strat_test:<name>, so its P&L and equity curve stand alone and a newly
    added strategy automatically gets its own stream; "combined" keeps the
    single strat_test book."""
    mode = config.get("strat_test_portfolio", "per_strategy")
    if mode == "per_strategy":
        return f"{TEST_PROFILE}:{strategy_name}"
    return TEST_PROFILE


def _open_filtered_twin(
    scan_date: str, symbol: str, strategy_name: str, save_spec: dict, scaled_legs
) -> dict:
    """Open the filtered arm's twin of a saved control entry, or record why not (#2110).

    Called only after the control's save succeeded. Writes only under the arm's own tag: a skip is an
    execution-stage `filter_skip` drop, a failed save a `save_trade_failed` drop, and nothing here
    touches the control's rows or result lists, nor raises into the control's path."""
    arm = filtered_arm.tag(strategy_name)
    try:
        names = filtered_arm.skips(strategy_name, save_spec)
        if names:
            reason = f"filter_skip: {', '.join(names)}"
            _log_scan_row(
                scan_date, symbol, strategy_name, arm, stage="execution", outcome="dropped", reason=reason
            )
            return {"symbol": symbol, "strategy": strategy_name, "opened": False, "reason": reason}
        twin = filtered_arm.twin_spec(save_spec, strategy_name)
        saved = db_paper.cmd_save_trade(argparse.Namespace(data=json.dumps(twin)))
        if not saved.get("ok"):
            reason = f"save_trade_failed: {saved.get('error')}"
            _log_scan_row(
                scan_date, symbol, strategy_name, arm, stage="execution", outcome="dropped", reason=reason
            )
            return {"symbol": symbol, "strategy": strategy_name, "opened": False, "reason": reason}
        _register_open_legs(twin["order_id"], scaled_legs)
        _log_scan_row(scan_date, symbol, strategy_name, arm, stage="execution", outcome="opened", reason=None)
        return {"symbol": symbol, "strategy": strategy_name, "opened": True, "order_id": twin["order_id"]}
    except Exception as exc:
        return {
            "symbol": symbol,
            "strategy": strategy_name,
            "opened": False,
            "reason": f"unexpected_error: {exc}",
        }


def _open_exit_twin(scan_date: str, symbol: str, strategy_name: str, save_spec: dict, scaled_legs) -> dict:
    """Open the exit arm's twin of a saved control entry, or record why not.

    Called only after the control's save succeeded, every entry, whatever the filtered arm decided.
    Writes only under the arm's own tag: a failed save is a `save_trade_failed` drop, and nothing here
    touches the control's rows or result lists, nor raises into the control's path."""
    arm = exit_arm.tag(strategy_name)
    try:
        twin = exit_arm.twin_spec(save_spec, strategy_name)
        saved = db_paper.cmd_save_trade(argparse.Namespace(data=json.dumps(twin)))
        if not saved.get("ok"):
            reason = f"save_trade_failed: {saved.get('error')}"
            _log_scan_row(
                scan_date, symbol, strategy_name, arm, stage="execution", outcome="dropped", reason=reason
            )
            return {"symbol": symbol, "strategy": strategy_name, "opened": False, "reason": reason}
        _register_open_legs(twin["order_id"], scaled_legs)
        _log_scan_row(scan_date, symbol, strategy_name, arm, stage="execution", outcome="opened", reason=None)
        return {"symbol": symbol, "strategy": strategy_name, "opened": True, "order_id": twin["order_id"]}
    except Exception as exc:
        return {
            "symbol": symbol,
            "strategy": strategy_name,
            "opened": False,
            "reason": f"unexpected_error: {exc}",
        }


def _is_strat_test_book(profile: str | None) -> bool:
    """True for any strat_test book tag -- the single combined tag or a
    per-strategy strat_test:<name> tag -- so run_closes sweeps them all."""
    return bool(profile) and (profile == TEST_PROFILE or profile.startswith(TEST_PROFILE + ":"))


def _is_managed_book(profile: str | None) -> bool:
    """A book this module manages: a strat_test book, the filtered arm (#2110) or the exit arm, never
    `advised:`."""
    return _is_strat_test_book(profile) or filtered_arm.is_arm(profile) or exit_arm.is_arm(profile)


def _summarize_skips(reasons: list[str]) -> str:
    """A compact rejection reason from the per-strategy skip reasons for one symbol."""
    heads = [rr.split(":")[0].strip() for rr in reasons if rr]
    if not heads:
        return "no qualifying strategy"
    counts: dict[str, int] = {}
    for h in heads:
        counts[h] = counts.get(h, 0) + 1
    top = max(counts.items(), key=lambda kv: kv[1])[0]
    n = len(reasons)
    return f"{top} ({n} strateg{'y' if n == 1 else 'ies'} evaluated)"


def _save_entry_review(
    scan_date, symbol, timing, results, opened_strategies, skip_reasons, timing_assumed=None
) -> None:
    """Persist one per-symbol review — the reviewed data + the chosen/rejected decision — for the
    orchestrator's per-symbol notification and the EOD analysis. Best-effort; never breaks the scan.
    Delegates the spec shape to scanner.build_entry_review_spec, shared with rank_strategies.py's own
    _save_entry_review so both callers' entry_reviews rows carry the same research-backed screening
    metrics (implied-vs-historical move, spread quality, IV rank, move-tail flag), whichever caller
    ran the scan."""
    crit, strategy, score = scanner.richest_criteria(results)
    selected = bool(opened_strategies)
    reason = (
        ("opened " + ", ".join(sorted(set(opened_strategies))))
        if selected
        else _summarize_skips(skip_reasons)
    )
    spec = scanner.build_entry_review_spec(
        scan_date,
        symbol,
        timing,
        crit,
        strategy,
        selected,
        reason,
        composite_score=score,
        timing_assumed=timing_assumed,
    )
    spec["arm"] = TEST_PROFILE
    try:
        db_paper.cmd_save_entry_review(argparse.Namespace(data=json.dumps(spec, default=str)))
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Deterministic end-of-day paper report
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# EOD analysis report -- conversational, 7-section, still fully deterministic
# ---------------------------------------------------------------------------


def _capture_market_context(day: str) -> None:
    """Best-effort VIX snapshot for the EOD analysis report, keyed on the action date. Never a
    trading input and never fails the pass -- earnings' real volatility signal is per-name IV crush;
    this only colors the market-context section with the overnight index move. The report reads the
    close-session row plus the prior day's row (roughly entry-evening VIX) for the overnight delta."""
    try:
        q = scanner.call_tt(["get_quote", "--symbol", "VIX"])
        vix = q.get("price") if isinstance(q, dict) and q.get("ok") else None
        if vix is None:
            return
        db_paper.cmd_save_market_context(
            argparse.Namespace(
                data=json.dumps(
                    {
                        "context_date": day,
                        "vix": vix,
                        "updated_at": time.time(),
                    }
                )
            )
        )
    except Exception:
        pass


def _parallel_scan(calendar, config, workers, symbol_timeout, budget_seconds):
    """`_scan_stream`, collected and aligned to ``calendar``: a list of ``(entry, results, reason)``
    -- ``reason`` is None on success, else a skip reason (timeout / error /
    entry_scan_budget_exceeded)."""
    index = {id(e): i for i, e in enumerate(calendar)}
    out: list = [None] * len(calendar)
    for entry, results, reason in _scan_stream(calendar, config, workers, symbol_timeout, budget_seconds):
        out[index[id(entry)]] = (entry, results, reason)
    return out


def _scan_stream(calendar, config, workers, symbol_timeout, budget_seconds, skip=frozenset()):
    """Evaluate every calendar symbol's strategies concurrently, bounded two ways: each symbol by
    ``symbol_timeout`` (via _run_bounded) and the whole phase by ``budget_seconds``. Yields
    ``(entry, results, reason)`` as each symbol finishes, then one budget_exceeded row per symbol
    that never did. Symbols are dispatched in ``calendar`` order, so a budget that binds drops the
    tail. ``skip`` names strategies that run no screen (retired ones).

    Yielded, not returned (2026-10-29): the caller opens each symbol's positions while the rest are
    still being scanned. Collected first, the write phase began only when the slowest symbol was done,
    and as the screened universe grew that was after the entry window: 2026-10-28's scan ran to 16:01
    and all 58 accepted candidates were dropped as `entry_window_closed`.

    Broker reads only, no DB writes: evaluate_symbol calls are independent and broker-read heavy, and
    the tt cache is thread-local, so running symbols concurrently is safe and collapses the scan's
    wall clock by roughly the worker count. Order building and every SQLite write stay in the caller's
    thread so the paper DB keeps a single writer.
    """
    # Check the budget BEFORE dispatching anything. Submitting first and relying on as_completed's
    # timeout + cancel_futures does not hold: a worker begins executing the moment it is submitted,
    # and cancel_futures only cancels futures that have not started -- so an already-exhausted budget
    # still fired up to `workers` Dolt-heavy evaluations, decided by a thread race. That is the exact
    # work this backstop exists to prevent.
    if budget_seconds is not None and budget_seconds <= 0:
        for e in calendar:
            yield (e, None, "entry_scan_budget_exceeded")
        return
    done: set = set()
    pool = _cf.ThreadPoolExecutor(max_workers=max(1, workers))
    # Passed only when there is something to skip, so a bare evaluate_symbol stand-in still fits.
    extra = (skip,) if skip else ()
    try:
        fut_to_idx = {
            pool.submit(
                _run_bounded,
                rank_strategies.evaluate_symbol,
                symbol_timeout,
                e["symbol"],
                e["date"],
                e["timing"],
                config,
                *extra,
            ): i
            for i, e in enumerate(calendar)
        }
        try:
            for fut in _cf.as_completed(fut_to_idx, timeout=budget_seconds):
                i = fut_to_idx[fut]
                done.add(i)
                try:
                    row = (calendar[i], fut.result(), None)
                except _OpTimeout:
                    row = (calendar[i], None, f"evaluate_symbol_timeout_{symbol_timeout}s")
                except Exception as exc:
                    row = (calendar[i], None, f"evaluate_symbol_error: {exc}")
                yield row
        except _cf.TimeoutError:
            pass  # overall budget hit -- unfinished symbols fall through to budget_exceeded below
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    for i, e in enumerate(calendar):
        if i not in done:
            yield (e, None, "entry_scan_budget_exceeded")


def _log_scan_row(
    scan_date: str,
    symbol: str,
    strategy: str,
    profile: str,
    *,
    stage: str,
    outcome: str,
    reason: str | None,
    reject_details: list | None = None,
) -> None:
    """Append one scan_log row. Best-effort: telemetry must never fail a scan.

    `stage` separates the halves of a candidate's life -- 'prefilter', 'screen' for the
    accept/reject verdict, 'execution' for what became of an accepted one, 'exit' for a close.
    All are recorded for every (symbol, strategy) that gets that far, so the funnel from calendar
    to open position can be read off this table alone rather than inferred from what is missing.

    Deliberately writes no `tier`. That column only ever restated `outcome`, except for the
    'close_sweep' literal that marked an exit row -- which `stage` now says directly. It stays in
    the schema because the historical rows need it: the retired graded ladder is only identifiable
    by its own tier/outcome vocabulary (see screen_metrics.classify).
    """
    try:
        db_paper.cmd_log_scan(
            argparse.Namespace(
                data=json.dumps(
                    {
                        "scan_date": scan_date,
                        "symbol": symbol,
                        "strategy": strategy,
                        "outcome": outcome,
                        "reason": reason,
                        "stage": stage,
                        "reject_details": reject_details or None,
                        "logged_at": time.time(),
                        "arm": profile,
                    },
                    default=str,
                )
            )
        )
    except Exception:
        pass


def _log_prefilter_skip(scan_date: str, symbol: str, reason: str) -> None:
    """Record a name the morning scan disqualified, so a symbol missing from the evening's candidate
    list is explained rather than simply absent. Best-effort: telemetry must never fail a scan."""
    try:
        _log_scan_row(
            scan_date,
            symbol,
            "_prefilter",
            TEST_PROFILE,
            stage="prefilter",
            outcome="skipped",
            reason=reason,
        )
    except Exception:
        pass


def _now_et():
    """Seam for the entry-window deadline, so its tests do not depend on the wall clock."""
    return _dt.now(management.ET)


def _past_entry_window(config: dict) -> bool:
    """Whether the declared entry window has closed.

    Absent `entry_window_end` means no enforcement: this harness is also driven by tests and by
    fixtures that have no window to respect, and a guard that refuses every entry when a key is
    missing would be worse than the unbounded loop it replaces.
    """
    now = _now_et()
    if session_clock.for_date(now.date()).half_day:
        # The window (15:55) is after a 13:00 close: nothing opens on an early-close day.
        return True
    end = config.get("entry_window_end")
    if not end:
        return False
    try:
        hour, minute = (int(x) for x in str(end).split(":"))
    except (TypeError, ValueError):
        return False
    return (now.hour, now.minute) >= (hour, minute)


def cmd_run_entries(args) -> dict:
    if not rank_strategies._ensure_dolt_running():
        return {"ok": False, "error": "dolt sql-server not available"}
    if not rank_strategies._verify_tastytrade_connection():
        return {"ok": False, "error": "tastytrade connection failed"}

    config = scanner._load_config()
    # Refuse the run rather than let every symbol fail in the scan (rank_strategies.
    # missing_strategy_blocks). Checked here, not in _load_config: closes and status load the same
    # config, and a strategy added upstream must not stop an install's open positions being managed.
    missing = rank_strategies.missing_strategy_blocks(config)
    if missing:
        return {
            "ok": False,
            "error": f"config has no block for strategies {', '.join(missing)}: "
            "copy each from packages/earnings/config/config.example.json",
        }

    scan_date = str(scanner.et_today())
    calendar_timeout = config.get("dolt_calendar_timeout_seconds", 30)
    # This morning's forward scan no longer GATES which unannotated calendar rows are admissible
    # as AMC -- every unannotated row is admitted now (see scanner.fetch_entry_window_calendar for
    # why an empty snapshot used to silently drop them all). It still ORDERS the scan, so a budget
    # that binds finishes the names this suite would trade anyway first.
    assume_amc_for = symbol_watch.covered_symbols(session=scan_date)
    try:
        calendar = _run_bounded(
            scanner.fetch_entry_window_calendar,
            calendar_timeout,
            config,
            assume_amc_for=assume_amc_for,
        )
    except _OpTimeout:
        # Dolt could not return the entry calendar in time -- fail fast with a clear cause rather than
        # letting the scheduled task hang to its 30-minute kill (which logs only an opaque timeout).
        return {"ok": False, "error": f"dolt calendar fetch exceeded {calendar_timeout}s"}
    _capture_market_context(scan_date)  # entry-evening VIX for the next close session's analysis

    # Narrow the list using this morning's forward scan before paying for a live chain per name.
    # Stable criteria only (winrate, average volume, market cap) and against the loosest floor, so a
    # dropped name is one that could not have passed under any setting -- every survivor is still
    # screened entirely on live data below. Measured cost is ~8s per symbol, so on a heavy night this
    # is the difference between finishing inside the entry window and running past it.
    calendar, prefiltered = symbol_watch.prefilter_symbols(calendar, config, session=scan_date)
    if prefiltered:
        for symbol, reason in prefiltered.items():
            _log_prefilter_skip(scan_date, symbol, reason)

    opened: list[dict] = []
    skipped: list[dict] = []
    filtered: list[dict] = []  # the filtered arm's own outcomes, apart from the control's lists
    exit_twins: list[dict] = []  # the exit arm's own outcomes, likewise

    verdict = universe.load()  # read once: every refusal this run names the same file

    workers = config.get("entry_scan_workers", 4)
    symbol_timeout = config.get("dolt_symbol_timeout_seconds", 90)
    budget = config.get("entry_scan_budget_seconds", 1500)

    # Scan (parallel, broker reads only): every symbol's strategies evaluated concurrently, each
    # yielded as it finishes. Write (this thread, below): order building + every paper-DB write, so
    # SQLite has one writer -- interleaved with the scan rather than after it (2026-10-29).
    #
    # Order (2026-11-06 boundary): names the liquidity verdict calls tradable first, in the calendar's
    # own order, then the refused ones, which are screened only with whatever budget is left and
    # recorded exactly as before when they are. The pool takes names in this order, so a binding
    # budget can only drop refused names while any tradable name is still waiting. A missing or stale
    # verdict refuses everything, which leaves the order unchanged. Retired strategies run no screen.
    refused_names = [e for e in calendar if universe.refusal(e["symbol"], scan_date, verdict)]
    refused_ids = {id(e) for e in refused_names}
    calendar = [e for e in calendar if id(e) not in refused_ids] + refused_names
    retired = frozenset(n for n in STRAT_TEST_RETIRED if strategy_retired(n, scan_date))
    scanned = _scan_stream(calendar, config, workers, symbol_timeout, budget, retired)

    for entry, results, scan_reason in scanned:
        symbol, earnings_date, timing = entry["symbol"], entry["date"], entry["timing"]
        timing_assumed = entry.get("timing_assumed")
        if scan_reason is not None:
            # Timed out, errored, or past the overall budget -- skip cleanly, keep everything else.
            skipped.append({"symbol": symbol, "strategy": None, "reason": scan_reason})
            _save_entry_review(scan_date, symbol, timing, [], [], [scan_reason], timing_assumed)
            continue

        op0, sk0 = len(opened), len(skipped)  # this symbol's slice of the run-wide result lists
        for r in results:
            strategy_name = r["name"]
            reasons = r["reject_reasons"]
            decision = "accepted" if r["accepted"] else "rejected"
            book = _book_tag(config, strategy_name)
            _log_scan_row(
                scan_date,
                symbol,
                strategy_name,
                book,
                stage="screen",
                outcome=decision,
                reason="; ".join(reasons) if reasons else None,
                reject_details=scanner.explain_reject_reasons(
                    reasons, r["criteria"], config["strategies"].get(strategy_name, {})
                ),
            )

            if not r["accepted"]:
                # The actual gates, not the word "screen_rejected" -- they are right here in scope,
                # and this is what the per-symbol review summarises for the EOD table.
                skipped.append(
                    {"symbol": symbol, "strategy": strategy_name, "reason": "; ".join(reasons) or "rejected"}
                )
                continue

            # From here the candidate has passed the screen, so every remaining exit is an EXECUTION
            # outcome. Those went unrecorded until now -- a candidate that cleared the screen and then
            # failed order building, sizing, the risk cap or quote availability left no trace at all.
            # Defaults bind this iteration's symbol/strategy/book -- `drop` is only ever called
            # within the iteration that defines it, but binding makes that independent of where a
            # future edit moves the call.
            def drop(reason: str, _sym=symbol, _s=strategy_name, _b=book) -> None:
                skipped.append({"symbol": _sym, "strategy": _s, "reason": reason})
                _log_scan_row(scan_date, _sym, _s, _b, stage="execution", outcome="dropped", reason=reason)

            # The write phase is unbounded by construction -- one live chain fetch per accepted
            # (symbol, strategy) pair -- which was harmless while the screen admitted about one name
            # a night and is not once the control book widened it (2026-08-25). A position opened
            # after the close is priced against a market that is not there, and a bad number cannot
            # be un-recorded, so the declared window is enforced rather than trusted to be met.
            #
            # The SCREEN row above is still written for every candidate, deliberately: the entry
            # replay wants every verdict whether or not the clock allowed the trade, and only the
            # position OPENING has to respect the window. The refusal is recorded like any other
            # execution-stage drop, so "the window closed" never reads as "nothing qualified".
            if _past_entry_window(config):
                drop("entry_window_closed")
                continue

            # A strategy retired from the harness opens nothing from its retirement session on; its
            # screen row above is still written, and its open positions run off under the ordinary
            # close path (cmd_run_closes reads the ledger, not this table).
            if strategy_retired(strategy_name, scan_date):
                drop("strategy_retired")
                continue
            if strategy_not_started(strategy_name, scan_date):
                drop("strategy_not_started")
                continue
            # From 2026-10-28 only a name the suite's liquidity verdict calls tradable opens
            # (universe.py; docs/measurement-boundaries.md).
            refused = universe.refusal(symbol, scan_date, verdict)
            if refused:
                drop(refused)
                continue

            try:
                order = _ORDER_FNS[strategy_name](symbol, earnings_date, timing, config)
                if not order.get("ok"):
                    drop(f"order_build_failed: {order.get('error')}")
                    continue

                strategy_config = config["strategies"][strategy_name]
                size = sizing.compute_position_size(order, strategy_config, config)
                if not size["ok"]:
                    drop(size["reason"])
                    continue
                quantity = size["quantity"]

                template_legs = order["order"]["legs"]
                leg_symbols = [leg["symbol"] for leg in template_legs]
                price = order.get("underlying_price", 0.0)
                leg_quotes = _leg_quotes_for_symbols(symbol, leg_symbols, price)
                if leg_quotes is None:
                    drop("leg_quotes_unavailable")
                    continue

                entry_costs = costs.apply_entry_costs(
                    order,
                    [leg_quotes[s] for s in leg_symbols],
                    quantity,
                    config,
                )
                entry_iv = _avg_sold_iv(template_legs, leg_quotes)

                scaled_legs = scanner.with_entry_quotes(
                    _with_streamer_symbols(_scaled_legs(template_legs, quantity), leg_quotes),
                    leg_quotes,
                    "rest",
                )
                per_contract = _per_contract_credit(order)
                entry_credit = per_contract * quantity

                order_id = f"{TEST_PROFILE}-{strategy_name}-{symbol}-{scan_date}-{int(time.time() * 1000)}"
                save_spec = {
                    "order_id": order_id,
                    "strategy": strategy_name,
                    "symbol": symbol,
                    "expiration": order.get("expiration") or order.get("front_expiration"),
                    "legs_json": json.dumps(scaled_legs),
                    "entry_credit": entry_credit,
                    "arm": book,
                    "quantity": quantity,
                    "capital_at_risk": size["capital_at_risk"],
                    "entry_cost": entry_costs["total_cost"],
                    "entry_slippage": entry_costs["slippage"],
                    "entry_iv": entry_iv,
                    "entry_context": _entry_context(r["criteria"], r["composite_score"]),
                }
                # Strategies with role-labeled legs (double_calendar today) get trade_legs
                # rows, so the close sweep's evaluate_position can run its per-leg checks.
                label_fn = getattr(_MULTI_DAY.get(strategy_name), "label_order_legs", None)
                if label_fn is not None:
                    save_spec["legs"] = [
                        {**leg, "quantity": int(leg.get("quantity", 1) or 1) * quantity}
                        for leg in label_fn(order)
                    ]
                save_result = db_paper.cmd_save_trade(argparse.Namespace(data=json.dumps(save_spec)))
                if not save_result.get("ok"):
                    drop(f"save_trade_failed: {save_result.get('error')}")
                    continue
                _register_open_legs(order_id, scaled_legs)

                _log_scan_row(
                    scan_date,
                    symbol,
                    strategy_name,
                    book,
                    stage="execution",
                    outcome="opened",
                    reason=None,
                )
                opened.append(
                    {
                        "order_id": order_id,
                        "symbol": symbol,
                        "strategy": strategy_name,
                        "quantity": quantity,
                        "capital_at_risk": size["capital_at_risk"],
                        "entry_cost": entry_costs["total_cost"],
                    }
                )
                if filtered_arm.applies(strategy_name, scan_date):
                    filtered.append(
                        _open_filtered_twin(scan_date, symbol, strategy_name, save_spec, scaled_legs)
                    )
                if exit_arm.applies(strategy_name, scan_date):
                    exit_twins.append(
                        _open_exit_twin(scan_date, symbol, strategy_name, save_spec, scaled_legs)
                    )
            except Exception as exc:
                # One candidate's unexpected failure (e.g. an order-building edge case)
                # must not lose every other candidate's already-accumulated results for
                # the night -- log and move on, same discipline as the evaluate_symbol
                # try/except above.
                drop(f"unexpected_error: {exc}")

        # After all of this symbol's strategies: record the per-symbol review (data reviewed + the
        # chosen/rejected decision) for the notifier and the EOD analysis.
        _save_entry_review(
            scan_date,
            symbol,
            timing,
            results,
            [o["strategy"] for o in opened[op0:]],
            [s.get("reason", "") for s in skipped[sk0:]],
            timing_assumed,
        )

    # Regenerate today's EOD report to fold in the positions just opened. The morning close pass
    # wrote this file ~6 hours ago with the "Opened this session" section empty (entries had not
    # happened yet); this rewrite fills it in and corrects the overnight-risk metric, which would
    # otherwise read "no risk carried" on a day that just opened positions. Unconditional overwrite,
    # not the close pass's file-exists guard -- the whole point is to update the existing file. The
    # closed-trades sections are recomputed from the same DB rows, so they come out identical.
    # Best-effort: a report failure must never fail the entry result the scheduled task depends on.
    _log_empty_scan(scan_date, calendar, prefiltered, scanned)

    portfolio_mode = config.get("strat_test_portfolio", "per_strategy")
    return {
        "ok": True,
        "date": scan_date,
        "portfolio_mode": portfolio_mode,
        "opened": opened,
        "skipped": skipped,
        "filtered": filtered,
        "exit_arm": exit_twins,
        # The verdict this run gated on (universe.py): its date, or why it could not gate.
        "universe": {
            "updated_on": verdict.get("updated_on"),
            "unavailable": universe.unavailable(verdict, scan_date),
            "gated": scan_date >= universe.ENTRY_UNIVERSE_FROM,
        },
    }


def _log_empty_scan(scan_date: str, calendar, prefiltered, scanned) -> None:
    """Record that the scan RAN on a session where it reached no symbol.

    Every other row in `scan_log` is written per (symbol, strategy), so a session whose calendar was
    empty -- or whose every name was prefiltered away -- produced no row at all. That is the one
    outcome the table cannot express, and the absence is unreadable: "the scan ran and found
    nothing" and "the scan never ran" look identical, and the second is a real failure mode this
    module has had (the 2026-08-17..24 block). Reading it wrong costs real time; it already has,
    once, from a person reading this same table.

    `curve_regime` settled this question for the suite: a refusal is a ROW, with its reason, not a
    gap. Same shape here, at session scope -- `stage='session'`, and a reason that says which of the
    three ways to reach zero actually happened, because they point at different code.

    Best-effort like every other write in this file: telemetry never fails a scan.
    """
    if scanned:
        return  # symbols were reached; their own rows are the record
    if calendar:
        reason = f"every candidate prefiltered ({len(prefiltered)} symbol(s))"
    elif prefiltered:
        reason = f"calendar empty after prefilter ({len(prefiltered)} symbol(s) dropped)"
    else:
        reason = "no earnings candidates on the calendar for this session"
    _log_scan_row(
        scan_date,
        # The row is about the session, not a symbol, but `symbol` is NOT NULL. A sentinel that
        # cannot collide with a ticker says so without inventing one.
        "-",
        "-",
        "session",
        stage="session",
        outcome="no_candidates",
        reason=reason,
    )


def _log_close_decision(trade: dict, outcome: str, reason: str | None) -> None:
    """Journal the close sweep's per-position verdict (hold / closed + reason) to
    scan_log -- the same audit trail the entry scan writes, so "why is this calendar
    still open" and "what closed this" are answerable from the DB. Best-effort: a
    journal failure must never affect the close itself."""
    try:
        db_paper.cmd_log_scan(
            argparse.Namespace(
                data=json.dumps(
                    {
                        "scan_date": scanner.et_today().isoformat(),
                        "strategy": trade.get("strategy"),
                        "symbol": trade.get("symbol"),
                        # A close is not a screening decision. It used to be marked by
                        # tier='close_sweep', which is why `tier` survived at all; `stage` says it
                        # properly now, and screen_metrics still reads the old marker for history.
                        "stage": "exit",
                        "outcome": outcome,
                        "reason": reason,
                        "logged_at": time.time(),
                        "arm": trade.get("arm"),
                    }
                )
            )
        )
    except Exception:
        pass


def cmd_run_closes(args) -> dict:
    if not rank_strategies._verify_tastytrade_connection():
        return {"ok": False, "error": "tastytrade connection failed"}

    config = scanner._load_config()
    _capture_market_context(scanner.et_today().isoformat())  # close-session morning VIX for the analysis
    positions = db_paper.cmd_get_open_positions(argparse.Namespace())["positions"]
    positions = [p for p in positions if _is_managed_book(p.get("arm"))]

    closed: list[dict] = []
    skipped: list[dict] = []
    stranded: list[dict] = []
    held: list[dict] = []
    # A skipped close must never be silent: bump the position's close_attempts, carry
    # the count on the skip record, and surface any position that has now missed more
    # than one daily sweep as "stranded" so the orchestrator's exit heartbeat can warn.
    retries = int(config.get("close_quote_retries", 1))
    retry_pause = float(config.get("close_quote_retry_seconds", 30))

    def _skip(trade: dict, reason: str) -> None:
        entry = {"order_id": trade["order_id"], "symbol": trade["symbol"], "reason": reason}
        try:
            rec = db_paper.cmd_record_close_failure(
                argparse.Namespace(
                    data=json.dumps(
                        {
                            "order_id": trade["order_id"],
                            "reason": reason,
                        }
                    )
                )
            )
            attempts = rec.get("close_attempts") if rec.get("ok") else None
        except Exception:
            attempts = None
        entry["close_attempts"] = attempts
        skipped.append(entry)
        if attempts is not None and attempts >= 2:
            stranded.append(entry)

    for trade in positions:
        order_id = trade["order_id"]
        symbol = trade["symbol"]
        try:
            quantity = trade["quantity"] or 1
            legs = json.loads(trade["legs_json"])
            leg_symbols = [leg["symbol"] for leg in legs]

            quote = scanner.fetch_quote_and_expirations(symbol)
            price = quote.get("price", 0.0) if quote.get("ok") else 0.0

            # Missing quotes get a short in-run retry window before the position is
            # skipped for the day -- a slow open is recoverable, a halt is not.
            leg_quotes = _leg_quotes_for_symbols(symbol, leg_symbols, price)
            for _ in range(retries):
                if leg_quotes is not None:
                    break
                time.sleep(retry_pause)
                leg_quotes = _leg_quotes_for_symbols(symbol, leg_symbols, price)
            if leg_quotes is None:
                _skip(trade, "leg_quotes_unavailable")
                continue

            full_quotes = {s: leg_quotes[s] for s in leg_symbols}

            # Multi-day strategies: the strategy's own management logic decides. hold is a
            # DECISION (the position keeps working), not a close failure. close_side (a
            # double-calendar leg stop) closes the whole position here: the paper book is
            # single-row/single-close accounting, and a front short past its delta stop
            # means the structure is broken -- the harness exits rather than trims. The
            # reason keeps the _close_all suffix so the two are distinguishable in the log.
            strategy_name = trade.get("strategy") or ""
            exit_reason = "close_window"
            trade_config = config
            manager = _MULTI_DAY.get(strategy_name)
            if manager is not None:
                if strategy_name == "double_calendar":
                    open_legs = db_paper.cmd_get_open_legs(argparse.Namespace(order_id=order_id)).get(
                        "legs", []
                    )
                    decision = manager.evaluate_position(
                        dict(trade), open_legs, full_quotes, trade_config, is_first_check_of_day=True
                    )
                else:
                    decision = manager.evaluate_position(
                        dict(trade), full_quotes, trade_config, is_first_check_of_day=True
                    )
                action = decision.get("action")
                if action == "hold":
                    held.append({"order_id": order_id, "symbol": symbol, "strategy": strategy_name})
                    _log_close_decision(trade, "hold", None)
                    continue
                exit_reason = decision.get("reason") or action
                if action == "close_side":
                    exit_reason = f"{exit_reason}_close_all"
            else:
                overnight_manager = _OVERNIGHT_MANAGED.get(strategy_name)
                if overnight_manager is not None:
                    if strategy_name == "broken_wing_butterfly":
                        decision = overnight_manager.evaluate_position(
                            dict(trade), full_quotes, trade_config, is_first_check_of_day=True
                        )
                    else:
                        decision = overnight_manager.evaluate_position(dict(trade), full_quotes, trade_config)
                    if decision.get("action") == "close_all":
                        exit_reason = decision.get("reason") or "close_all"

            exit_debit = scanner.compute_generic_exit_debit(legs, full_quotes, scanner.exit_basis(trade))
            if exit_debit is None:
                _skip(trade, "exit_debit_unavailable")
                continue

            exit_costs = costs.exit_costs(
                scanner.exit_basis(trade),
                {"order": {"legs": legs}},
                [leg_quotes[s] for s in leg_symbols],
                quantity,
                config,
                symbol=trade.get("symbol"),
            )
            # Same legs list (action labels preserved from entry) -> this is the
            # same specific short contract(s)' IV, now, for a clean entry-vs-exit
            # crush comparison -- not a different strike/expiration's IV.
            exit_iv = _avg_sold_iv(legs, full_quotes)

            pnl = (trade["entry_credit"] - exit_debit) * 100

            close_result = db_paper.cmd_save_close(
                argparse.Namespace(
                    data=json.dumps(
                        {
                            "order_id": order_id,
                            "exit_debit": exit_debit,
                            "pnl": pnl,
                            "exit_cost": exit_costs["total_cost"],
                            "exit_slippage": exit_costs["slippage"],
                            "exit_iv": exit_iv,
                            "exit_legs_json": scanner.exit_quote_record(legs, full_quotes, "rest"),
                        }
                    )
                )
            )
            if not close_result.get("ok"):
                _skip(trade, f"save_close_failed: {close_result.get('error')}")
                continue

            _log_close_decision(trade, "closed", exit_reason)
            closed.append(
                {
                    "order_id": order_id,
                    "symbol": symbol,
                    "pnl": round(pnl, 2),
                    "exit_cost": exit_costs["total_cost"],
                    "reason": exit_reason,
                }
            )
        except Exception as exc:
            # Same discipline as cmd_run_entries: one position's unexpected failure
            # must not lose every other open position's already-accumulated closes.
            _skip(trade, f"unexpected_error: {exc}")

    # Once-per-day EOD report, written on the settlement (close) pass -- mirrors the MEIC paper
    # loop. Best-effort with a file-exists guard: a report failure must never fail the close
    # result the scheduled exit task depends on, and a manual re-run of run_closes won't clobber
    return {"ok": True, "closed": closed, "skipped": skipped, "stranded": stranded, "held": held}


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)

    p_entries = sub.add_parser("run_entries")
    p_entries.add_argument("--date", required=True)

    sub.add_parser("run_closes")

    args = parser.parse_args()
    dispatch = {
        "run_entries": cmd_run_entries,
        "run_closes": cmd_run_closes,
    }
    # The command line takes the paper loop's own lock: `run-earnings-entry/-exit` and the older
    # entry/exit jobs call this directly, and until 2026-10-01 nothing stopped one running beside the
    # loop's own entry scan, two writers on one ledger. Here and not in the cmd_* functions, because
    # the loop calls those in-process while it already holds the lock. Imported here because
    # paper_loop imports this module.
    from cherrypick.earnings import paper_loop as _paper_loop

    lock = _paper_loop.acquire_lock()
    if not lock.acquired:
        # Not ok: a run asked for by name that did nothing must say so, unlike the loop's own
        # every-minute tick, for which "busy" is the expected answer.
        json.dump(
            {
                "ok": False,
                "status": "busy",
                "detail": "the earnings loop lock is held; another run is writing",
            },
            sys.stdout,
        )
        sys.exit(1)
    try:
        result = dispatch[args.command](args)
    finally:
        _paper_loop.release_lock(lock)
    json.dump(result, sys.stdout, default=str)


if __name__ == "__main__":
    main()
