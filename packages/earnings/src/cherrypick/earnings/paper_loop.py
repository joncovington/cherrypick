"""The managed paper loop: one short-lived tick, fired every 60 seconds by the supervisor.

Replaces the two daily one-shots (`run_entries` at 15:45, `run_closes` at 09:45) with a loop that
watches positions through their whole life. Those verbs remain, as manual and backfill commands.

Spawn-per-tick rather than a resident process, the same shape MEIC settled on: each run is a process
that starts, does one bounded piece of work, and exits, so a hung tick cannot take the loop with it.
The phase is derived from the clock rather than held in memory, which is what makes that safe — a
tick knows what to do from the time and the database alone.

    off_hours     nothing, and no row: an out-of-session tick is not a measurement
    forward_scan  ~06:30, once daily: the slow, stable half of screening, pre-market
    pre_open      09:00-09:30, refresh the producer's subscription request
    open_window   09:30 to the execution window, MARK but never act
    management    the execution window to 15:40, mark, decide, and act
    entry         `entry_scan_at` (15:35 by default), the forced-sampling entry scan, once per day
                  (a failed scan that opened nothing is retried on the next tick); it takes
                  precedence over management and may start until `entry_window_end` (15:55)
    eod           16:00-16:30, write the session's reports

The open window is a phase of its own because the first ten minutes of an earnings name's options
are not priceable: spreads can exceed the edge being managed. Marks are still recorded through it, so
the morning's path survives; decisions reached there are recorded with the gate that held them, and
taken on the first tick that clears.

**The entry scan holds the lock for up to twenty-five minutes**, so positions go unmarked roughly
15:35-16:00. That is accepted: the morning is where management matters, the EOD write still lands
before the digest deadline, and the alternative -- a second writer against the same SQLite book --
trades a documented gap for a class of bug that is much harder to see.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from datetime import date as _date
from datetime import datetime, timezone
from pathlib import Path

from cherrypick.core import calendar as _calendar
from cherrypick.core import home as _home
from cherrypick.core import jsonio as _jsonio
from cherrypick.core import looplock as _looplock

from cherrypick.earnings import (
    advice,
    costs,
    db_paper,
    dividends,
    management,
    provider,
    scanner,
    session_clock,
    settlement,
    stream_request,
    symbol_watch,
)
from cherrypick.earnings import strat_test_harness as harness

ET = management.ET

# A tick that cannot get the lock exits OK with a "busy" status. It must never look like a failure:
# the entry scan legitimately holds it for many ticks, and a supervisor logging twenty-five minutes
# of errors for expected behaviour teaches everyone to ignore the log. The age only governs a lock
# whose holder cannot be read (`core.looplock`): a live holder is never stolen, a dead one at once.
LOCK_STALE_SECONDS = 1800

PHASE_OFF_HOURS = "off_hours"
PHASE_FORWARD_SCAN = "forward_scan"
PHASE_PRE_OPEN = "pre_open"
PHASE_OPEN_WINDOW = "open_window"
PHASE_MANAGEMENT = "management"
PHASE_ENTRY = "entry"
PHASE_EOD = "eod"

_MARKET_OPEN = 9 * 60 + 30
_PRE_OPEN = 9 * 60
PHASE_REASON_HALF_DAY = "half_day_no_entries"


def state_file(name: str) -> Path:
    return _home.ensure(_home.state_dir()) / name


def lock_path() -> Path:
    return state_file("earnings_paper_loop.lock")


def _minutes(now: datetime) -> int:
    return now.hour * 60 + now.minute


def _clock_minutes(value, default: int) -> int:
    try:
        hour, minute = (int(x) for x in str(value).split(":"))
    except (TypeError, ValueError):
        return default
    return hour * 60 + minute


def _entry_minutes(config: dict) -> int:
    """When the automated entry scan STARTS.

    Its own key rather than `entry_window_start`, which means something different: that bounds when
    entries may be placed at all and is read by the agent-driven loop too. The scan is one bounded
    job inside that window and needs to begin early enough to finish inside it.
    """
    return _clock_minutes(
        config.get("entry_scan_at") or config.get("entry_window_start", "15:35"), 15 * 60 + 35
    )


def _forward_scan_settings(config: dict) -> tuple[bool, int, int]:
    """`(enabled, minute-of-day, trading days)` for the pre-market forward scan."""
    sw = config.get("symbol_watch") or {}
    return (
        sw.get("enabled", True) is not False,
        _clock_minutes(sw.get("at", "06:30"), 6 * 60 + 30),
        int(sw.get("days", 10) or 10),
    )


def _entry_deadline_minutes(config: dict) -> int:
    """The last minute an entry scan may START.

    Bounded by the configured entry window, not left open: without this a tick at any later hour
    that found no entry heartbeat would run the scan -- opening positions well after the close, on
    a chain nobody can trade, and reporting them as that day's entries. The scan may RUN past this
    (it takes up to twenty-five minutes); it may not begin past it. A day whose scan never started
    is a missed entry, which the watchdog's SLA check already reports as one.
    """
    return _clock_minutes(config.get("entry_window_end", "15:55"), 15 * 60 + 55)


def phase_for(now: datetime, config: dict, *, entry_done: bool, forward_scan_done: bool = True) -> str:
    """What this tick is for. Derived from the clock and two facts from the database, so a tick can
    be reasoned about without knowing anything about the tick before it."""
    if not _calendar.is_trading_day(now.date()):
        return PHASE_OFF_HOURS
    minute = _minutes(now)
    entry_at = _entry_minutes(config)
    scan_enabled, scan_at, _ = _forward_scan_settings(config)
    clock = session_clock.for_date(now.date())

    # The forward scan runs pre-market on purpose. It is the slow, stable half of screening --
    # calendar, winrate, IV/RV, market cap, historical moves -- none of which needs a live session,
    # and all of which the entry scan would otherwise pay for at 15:35 while the clock runs.
    if scan_enabled and scan_at <= minute < _PRE_OPEN and not forward_scan_done:
        return PHASE_FORWARD_SCAN
    if minute < _PRE_OPEN:
        return PHASE_OFF_HOURS
    if minute < _MARKET_OPEN:
        return PHASE_PRE_OPEN
    # No entry scan on an early-close day: its 15:35 start and 15:55 deadline are after the close.
    if not clock.half_day and entry_at <= minute <= _entry_deadline_minutes(config) and not entry_done:
        return PHASE_ENTRY
    if minute < _exec_window_minutes(config):
        return PHASE_OPEN_WINDOW
    if minute < clock.management_end:
        return PHASE_MANAGEMENT
    if clock.eod_start <= minute < clock.eod_end:
        return PHASE_EOD
    return PHASE_OFF_HOURS


def _exec_window_minutes(config: dict) -> int:
    policy = management.policy_for("", config)
    try:
        hour, minute = (int(x) for x in str(policy["exec_window_start"]).split(":"))
    except (TypeError, ValueError):
        return 9 * 60 + 40
    return hour * 60 + minute


def config_steps(config: dict) -> None:
    """Every read of the config `phase_for` makes, run at once, so `check` can say ahead of the open
    whether a tick would stop on it: `phase_for` reaches each only at its own minute. Kept here, beside
    it: a config read added to the phase belongs here too."""
    _entry_minutes(config)
    _entry_deadline_minutes(config)
    _forward_scan_settings(config)
    _exec_window_minutes(config)  # reads the `management` policy


# --------------------------------------------------------------------------- the single-writer lock
@dataclass
class Lock:
    path: Path
    acquired: bool


def acquire_lock() -> Lock:
    """One writer at a time, through `core.looplock`: an atomic create, a LIVE holder never stolen
    whatever its age (the entry scan holds this for ~25 minutes), a dead or recycled-PID holder
    reclaimed at once, and LOCK_STALE_SECONDS only for a holder whose PID cannot be read.

    Until 2026-10-01 this was its own lock: mtime-only, so a scan running past 30 minutes handed the
    ledger to a second writer -- the weaker design `core.looplock` warns about -- and
    check-then-write, so two ticks starting together could both take it. Every other loop in the
    suite was already on the shared one."""
    path = lock_path()
    return Lock(path, _looplock.acquire(path, LOCK_STALE_SECONDS))


def release_lock(lock: Lock) -> None:
    if lock.acquired:
        _looplock.release(lock.path)


# --------------------------------------------------------------------------- heartbeats
def write_heartbeat(phase: str, record: dict) -> None:
    """The SLA heartbeats the watchdog and the dashboard already read.

    Written by the loop now rather than by the orchestrator's wrapper verb, so the entry SLA check
    and the dashboard cards survive the cutover untouched -- the file and its shape are the contract,
    not who writes it.
    """
    name = "earnings_entry.last.json" if phase == "entry" else "earnings_exit.last.json"
    try:
        _jsonio.write_json_atomic(state_file(name), record)
    except OSError:
        pass


def append_run_log(record: dict) -> None:
    """Append one JSONL line per completed entry/exit phase to `logs/earnings_paper.log`.

    The heartbeats are a LATEST, deliberately: each is overwritten every run, so they answer "is it
    alive" and nothing else. The run trail was the scheduled verbs' job, and when entry and exit moved
    into this loop at the 2026-08-12 cutover nothing took it over -- the log simply stopped on
    2026-08-11, and "did earnings run today, and what did it decide" became unanswerable from the logs
    even though the loop was running fine. Same file and same one-object-per-line shape the verbs
    wrote, so anything already reading it keeps working.

    Best-effort by construction: a session that cannot write its log still trades.
    """
    try:
        path = _home.logs_dir() / "earnings_paper.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            print(json.dumps(record, default=str), file=fh)
    except OSError:
        pass


# --------------------------------------------------------------------------- marking and managing
def _ns(**kwargs):
    return argparse.Namespace(**kwargs)


def managed_book(profile: str | None) -> bool:
    """Whether this loop manages the book -- a strat_test book, or an advised twin of one.

    The twin has to be in, and reading `_is_strat_test_book` alone left it out. That predicate
    answers "is this a strat_test book", which is the right question for `run_closes` and the wrong
    one here: `advised:strat_test:iron_condor` is a different book, so it answered no, and the loop
    never saw a single twin. They were opened, and then never marked, never evaluated, never closed
    -- 13 of them over six days against 4,953 marks on the control beside them.

    The failure was invisible from the design, which is why it lasted: `management.effective_config`
    really is the one choke point restating a twin's frozen params, and it really is called from
    `management.evaluate`. But `evaluate` only ever sees what this function returns, so a filter two
    steps upstream silently decided the advised experiment recorded nothing at all.

    A twin is `advised:<experiment name>:<strategy>` since 2026-09-17 (one per experiment), or the
    legacy `advised:strat_test:<strategy>` before it; both shadow a strat_test entry, and both are
    this loop's to manage. The strategy is the tag's last segment either way (`advice.strategy_of`).
    """
    base = profile or ""
    if not base.startswith(advice.ADVISED_PREFIX):
        return harness._is_strat_test_book(base)
    # Every advised row this module writes is a twin of a strat_test entry (advice.twin_spec is
    # the only writer), so an advised tag that names a strategy is ours to manage in either shape.
    return advice.strategy_of(base) is not None


def open_positions() -> list[dict]:
    rows = db_paper.cmd_get_open_positions(_ns())["positions"]
    return [r for r in rows if managed_book(r.get("arm"))]


def refresh_stream_request(positions: list[dict]) -> None:
    """Declare the underlyings of everything currently open.

    **Only safe to GROW this set outside the session**, which is why the entry phase does not call
    it and `pre_open` does. A producer binds its underlyings once, at startup, so the watchdog
    recycles it when the union grows — and a recycle costs a settling window during which NOTHING is
    streaming. Growing the set at the entry scan would therefore blind the 0DTE modules trading into their
    own close, to make symbols available fourteen hours before this module needs them. Shrinking is
    always safe: an over-subscribed producer serves everyone correctly and never triggers a recycle.
    """
    stream_request.register(sorted({p["symbol"] for p in positions if p.get("symbol")}))


def _first_check_of_day(trade: dict, config: dict, now: datetime) -> bool:
    """Whether the position is still owed its first check of the session -- see
    `management.first_check_pending`. Read from the events table, so it survives a restart."""
    policy = management.policy_for(trade.get("strategy") or "", management.effective_config(trade, config))
    events = db_paper.cmd_get_management_events(
        _ns(order_id=trade["order_id"], session_date=now.date().isoformat(), limit=5000)
    )["events"]
    return management.first_check_pending(events, policy, now)


def _rest_snapshot(trade: dict) -> dict:
    """The broker path, used to confirm a close and as the fallback when the cache cannot serve one.

    Deliberately not the per-tick path: it costs a subprocess and a fresh DXLink session per call.
    """
    legs = provider.legs_from_trade(trade)
    if not legs:
        return {"ok": False, "reason": "no_legs_recorded"}
    quote = scanner.fetch_quote_and_expirations(trade["symbol"])
    price = quote.get("price", 0.0) if quote.get("ok") else 0.0
    symbols = [leg["symbol"] for leg in legs]
    entries = scanner.fetch_quotes_by_symbol(trade["symbol"], trade["expiration"], symbols, price)
    if any(s not in entries for s in symbols):
        return {"ok": False, "reason": "missing_leg_quotes", "source": "rest"}
    quotes = {
        s: {
            "bid": entries[s].get("bid"),
            "ask": entries[s].get("ask"),
            "mid": entries[s].get("mid"),
            "iv": entries[s].get("iv"),
            "delta": entries[s].get("delta"),
        }
        for s in symbols
    }
    if any(q["bid"] is None or q["ask"] is None for q in quotes.values()):
        return {"ok": False, "reason": "missing_leg_quotes", "source": "rest"}
    # The stream path refuses a crossed or empty book; the broker path must too, and it is the one
    # that prices a close. The payload carries no quote time, so staleness cannot be judged here:
    # a stale-but-sane book passes, which is why the close is still confirmed against this fetch
    # taken moments earlier rather than against anything cached.
    unusable = [s for s, q in quotes.items() if not provider.sane_book(q["bid"], q["ask"])]
    if unusable:
        return {"ok": False, "reason": "unusable_leg_quotes", "source": "rest", "unusable": unusable}
    widest = max((provider.spread_pct(q) or 0.0) for q in quotes.values())
    return {
        "ok": True,
        "source": "rest",
        "quotes": quotes,
        "spot": price or None,
        "fresh": len(quotes),
        "stale": 0,
        "max_spread_pct": widest,
    }


def mark_position(trade: dict, config: dict, now: datetime) -> tuple[dict, int | None]:
    """Price one position and record the mark, usable or not. Returns `(snapshot, mark_id)`."""
    policy = management.policy_for(trade.get("strategy") or "", config)
    snap = provider.snapshot(
        trade,
        max_quote_age_seconds=policy.get("quote_max_age_seconds"),
        max_spot_age_seconds=policy.get("spot_max_age_seconds"),
    )
    if not snap.get("ok") and snap.get("reason") != "legs_expired":
        # One REST attempt before giving up on the tick: the cache not having a leg is common early
        # in a name's life, and the broker can always price it. An expired leg is the exception --
        # the broker cannot price it either, so retrying costs a subprocess and a DXLink session per
        # position per tick to be told the same thing, and replaces the honest refusal with a
        # misleading one. It reads as a quote problem; it is a settlement problem.
        snap = _rest_snapshot(trade)

    session = now.date().isoformat()
    spec = {
        "order_id": trade["order_id"],
        "session_date": session,
        "marked_at": now.timestamp(),
        "source": snap.get("source"),
        "usable": bool(snap.get("ok")),
        "refusal": None if snap.get("ok") else snap.get("reason"),
        "quotes_fresh": snap.get("fresh"),
        "quotes_stale": snap.get("stale"),
        "max_leg_spread_pct": snap.get("max_spread_pct"),
        "spot": snap.get("spot"),
    }
    if snap.get("ok"):
        legs = provider.legs_from_trade(trade)
        exit_debit = scanner.compute_generic_exit_debit(legs, snap["quotes"], scanner.exit_basis(trade))
        if exit_debit is not None:
            spec["exit_debit"] = exit_debit
            spec["unrealized_pnl"] = management.unrealized_pnl(trade, exit_debit)
    result = db_paper.cmd_record_mark(_ns(data=json.dumps(spec)))
    return snap, result.get("mark_id")


def close_position(trade: dict, snap: dict, reason: str, config: dict, now: datetime) -> dict:
    """Record a close at the confirmed price, and stop the producer holding its legs."""
    legs = provider.legs_from_trade(trade)
    exit_debit = scanner.compute_generic_exit_debit(legs, snap["quotes"], scanner.exit_basis(trade))
    if exit_debit is None:
        return {"ok": False, "error": "exit_debit_unavailable"}

    quantity = trade.get("quantity") or 1
    # A settlement closes its expired legs by exercise, not by trade: $5 per ITM strike and nothing
    # for a worthless one (`settlement.settlement_fee`). Only the legs still listed -- a calendar's
    # back month -- are traded out, so only they take the closing-cost stack.
    settled = set(snap.get("settled_legs") or [])
    traded = [leg for leg in legs if leg["symbol"] not in settled]
    leg_quotes = [snap["quotes"][leg["symbol"]] for leg in traded]
    exit_costs = (
        costs.exit_costs(
            scanner.exit_basis(trade),
            {"order": {"legs": traded}},
            leg_quotes,
            quantity,
            config,
            symbol=trade.get("symbol"),
        )
        if traded
        else {"total_cost": 0.0, "slippage": 0.0}
    )
    settlement_fee = settlement.settlement_fee(settled, snap["quotes"]) if settled else 0.0
    if settled:
        exit_costs = {
            **exit_costs,
            "total_cost": round(exit_costs["total_cost"] + settlement_fee, 2),
        }
    result = db_paper.cmd_save_close(
        _ns(
            data=json.dumps(
                {
                    "order_id": trade["order_id"],
                    "exit_debit": exit_debit,
                    "pnl": management.unrealized_pnl(trade, exit_debit),
                    "exit_cost": exit_costs["total_cost"],
                    "exit_slippage": exit_costs["slippage"],
                    # The settlement part of exit_cost, recorded beside it (0 when nothing settled).
                    "settlement_fees": round(settlement_fee, 2),
                    "exit_iv": harness._avg_sold_iv(legs, snap["quotes"]),
                    "exit_reason": reason,
                    "closed_at": now.timestamp(),
                    # The quotes the exit was priced from, for the slippage study. A settled leg
                    # was never traded, so it carries none.
                    "exit_legs_json": scanner.exit_quote_record(
                        legs, snap["quotes"], snap.get("source"), skip=settled
                    ),
                }
            )
        )
    )
    if result.get("ok"):
        db_paper.cmd_clear_open_legs(_ns(order_id=trade["order_id"]))
    return result


def manage(config: dict, now: datetime, *, phase: str, execute: bool) -> dict:
    """Mark every open position, decide, and act on what the gates allow."""
    positions = open_positions()
    policy = management.policy_for("", config)
    max_executions = int(policy.get("max_executions_per_tick", 3) or 3)

    marked = actions = fresh = stale = 0
    open_capital = 0.0
    closed: list[dict] = []

    for trade in positions:
        open_capital += trade.get("capital_at_risk") or 0.0
        first_check = _first_check_of_day(trade, config, now)
        snap, mark_id = mark_position(trade, config, now)
        marked += 1
        fresh += snap.get("fresh") or 0
        stale += snap.get("stale") or 0

        sessions_held = db_paper.session_span(trade.get("opened_at"), now.timestamp())
        open_legs = []
        if trade.get("strategy") == "double_calendar":
            open_legs = db_paper.cmd_get_open_legs(_ns(order_id=trade["order_id"])).get("legs", [])

        # A position whose legs have expired cannot be traded out, only settled -- so this runs
        # AHEAD of the unusable-mark refusal below rather than behind it. Settlement needs no quote,
        # and the mark it would have waited for is exactly the one that no longer exists. Left
        # behind that refusal, these positions hold forever: the ledger fills with close decisions
        # blocked on a spread that cannot narrow, and the trade never records a result at all.
        settle_reason = settlement.due(trade, now)
        if settle_reason is not None:
            settled = settlement.resolve(
                trade,
                config,
                now,
                max_quote_age_seconds=management.policy_for(trade.get("strategy") or "", config).get(
                    "quote_max_age_seconds"
                ),
                rest_snapshot=_rest_snapshot,
            )
            gate = None if settled.get("ok") else (settled.get("reason") or "unsettleable")
            if not gate and not execute:
                gate = "open_window"
            if gate:
                _record_event(
                    trade,
                    "settle",
                    settle_reason,
                    now,
                    phase,
                    executed=False,
                    gate=gate,
                    mark_id=mark_id,
                )
                continue
            # No execution cap and no exec window: settling is bookkeeping about something that has
            # already happened, not an order competing for the broker's attention. It is also a
            # FAILED exit for any leg that reached its expiration: `management._expiry_close_due`
            # trades every position out from 15:20 on expiration day, so a settlement means that
            # close never happened (no quotes, or the loop was down). The event says so.
            result = close_position(trade, settled, settle_reason, config, now)
            if not result.get("ok"):
                _record_event(
                    trade,
                    "settle",
                    settle_reason,
                    now,
                    phase,
                    executed=False,
                    gate=result.get("error") or "close_failed",
                    mark_id=mark_id,
                )
                continue
            actions += 1
            closed.append({"order_id": trade["order_id"], "symbol": trade["symbol"], "reason": settle_reason})
            _record_event(
                trade,
                "settle",
                settle_reason,
                now,
                phase,
                executed=True,
                detail={
                    "source": "settlement",
                    "settled_legs": settled.get("settled_legs"),
                    "failed_exit": settle_reason == "expired",
                },
                mark_id=mark_id,
            )
            continue

        if not snap.get("ok"):
            _record_event(
                trade,
                "hold",
                snap.get("reason") or "unpriceable",
                now,
                phase,
                executed=False,
                gate="unusable_mark",
                mark_id=mark_id,
            )
            continue

        decision = management.evaluate(
            trade,
            snap,
            config,
            now=now,
            sessions_held=sessions_held,
            is_first_check_of_day=first_check,
            open_legs=open_legs,
            dividend_lookup=dividends.lookup_for(config),
        )
        urgent = bool(decision.detail.get("urgent"))
        gate = (
            None
            if not decision.closes
            else management.execution_gate(
                snap, config, trade.get("strategy") or "", now=now, reason=decision.reason, urgent=urgent
            )
        )
        patience = None
        if gate == "spread_too_wide":
            patience = _spread_patience_spent(trade, config, now)
            if patience is not None:
                gate = None
        if decision.closes and not execute:
            gate = gate or "open_window"
        # The per-tick cap spreads discretionary exits across ticks; an expiry close is not
        # discretionary, and a book with many positions expiring the same day must not queue
        # past the bell behind it.
        if (
            decision.closes
            and actions >= max_executions
            and decision.reason not in management.MUST_EXIT
            and not urgent
        ):
            gate = gate or "tick_execution_cap"

        if not decision.closes or gate:
            _record_event(
                trade,
                decision.action,
                decision.reason,
                now,
                phase,
                executed=False,
                gate=gate,
                detail=decision.detail,
                mark_id=mark_id,
            )
            continue

        # Confirm on the broker's own price before recording a close decided on cached quotes: the
        # decision is the cache's, the price on the ledger should be the one we could have traded.
        confirmed = _rest_snapshot(trade)
        priced = confirmed if confirmed.get("ok") else snap
        result = close_position(trade, priced, decision.reason, config, now)
        if not result.get("ok"):
            db_paper.cmd_record_close_failure(
                _ns(data=json.dumps({"order_id": trade["order_id"], "reason": result.get("error")}))
            )
            _record_event(
                trade,
                decision.action,
                decision.reason,
                now,
                phase,
                executed=False,
                gate="close_failed",
                detail=decision.detail,
                mark_id=mark_id,
            )
            continue

        actions += 1
        closed.append({"order_id": trade["order_id"], "symbol": trade["symbol"], "reason": decision.reason})
        _record_event(
            trade,
            decision.action,
            decision.reason,
            now,
            phase,
            executed=True,
            detail={
                **decision.detail,
                "source": priced.get("source"),
                **({"spread_gate_waited_minutes": patience} if patience is not None else {}),
            },
            mark_id=mark_id,
        )

    if closed:
        refresh_stream_request(open_positions())

    return {
        "open_positions": len(positions),
        "marks_written": marked,
        "actions_taken": actions,
        "quotes_fresh": fresh,
        "quotes_stale": stale,
        "open_capital": round(open_capital, 2),
        "closed": closed,
        "open_capital_warn": open_capital > float(policy.get("open_capital_warn") or float("inf")),
    }


def _spread_patience_spent(trade: dict, config: dict, now: datetime) -> int | None:
    """Minutes this position's close has been held by the spread gate today, once that reaches the
    policy's `spread_gate_patience_minutes`; None while it is still inside it (or never was held).

    Counted from the first `spread_too_wide` event of the session, from the events table, so a tick
    needs no memory of the one before it. Per session: a new morning waits again, because the
    overnight book is a different market. The close then prices at the position's own basis, as
    the expiry close does through the same gate."""
    policy = management.policy_for(trade.get("strategy") or "", management.effective_config(trade, config))
    limit = policy.get("spread_gate_patience_minutes")
    if limit is None:
        return None
    events = db_paper.cmd_get_management_events(
        _ns(order_id=trade["order_id"], session_date=now.date().isoformat(), limit=5000)
    )["events"]
    held = [e["occurred_at"] for e in events if e.get("gate") == "spread_too_wide" and e.get("occurred_at")]
    if not held:
        return None
    waited = int((now.timestamp() - min(held)) // 60)
    return waited if waited >= int(limit) else None


def _record_event(trade, action, reason, now, phase, *, executed, gate=None, detail=None, mark_id=None):
    db_paper.cmd_record_management_event(
        _ns(
            data=json.dumps(
                {
                    "order_id": trade["order_id"],
                    "occurred_at": now.timestamp(),
                    "session_date": now.date().isoformat(),
                    "phase": phase,
                    "action": action,
                    "reason": reason,
                    "executed": executed,
                    "gate": gate,
                    "detail": detail or {},
                    "mark_id": mark_id,
                    # The book the verdict is for -- an advised twin runs different exit params
                    # than its control, and this stamp is what makes "did the advised target
                    # fire" answerable from the table (advisor spec, 2026-09-01).
                    "arm": trade.get("arm"),
                }
            )
        )
    )


# --------------------------------------------------------------------------- the tick
def forward_scan_already_ran(session: str) -> bool:
    """Whether today's pre-market forward scan has happened.

    Read from `loop_iterations` rather than a marker file: the row is written by the tick that did
    the work, so the two cannot disagree about whether it ran.
    """
    rows = db_paper.cmd_get_iterations(_ns(session_date=session, limit=200))["iterations"]
    return any(r.get("phase") == PHASE_FORWARD_SCAN and r.get("status") == "ok" for r in rows)


def entry_already_ran(session: str) -> bool:
    """Whether today's entry scan is done. A scan that failed before opening anything is not: the
    next tick inside the window tries again (2026-10-29: a 10-second broker-connection timeout at
    15:35 skipped the whole night, as it had on four earlier sessions, because the failed
    attempt's heartbeat read as the day's scan)."""
    try:
        record = json.loads(state_file("earnings_entry.last.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if record.get("date") != session:
        return False
    return record.get("ok") is not False or bool(record.get("opened"))


def run_iteration(config: dict | None = None, now: datetime | None = None) -> dict:
    """One tick. Returns what it did; the caller prints it."""
    now = now or datetime.now(ET)
    config = config if config is not None else scanner._load_config()
    session = now.date().isoformat()
    started = time.time()

    phase = phase_for(
        now,
        config,
        entry_done=entry_already_ran(session),
        forward_scan_done=forward_scan_already_ran(session),
    )
    if phase == PHASE_OFF_HOURS:
        return {"ok": True, "phase": phase, "session": session, "skipped": "outside session"}

    record: dict = {"ok": True, "phase": phase, "session": session}

    if phase == PHASE_FORWARD_SCAN:
        # The slow, stable half of screening, done while nothing is trading: the earnings calendar
        # and every Dolt-derived metric for the next N trading days. The entry scan reads this to
        # narrow its candidate list, and the console's Upcoming surface reads the same snapshot.
        _, _, days = _forward_scan_settings(config)
        result = symbol_watch.refresh_symbol_watch(days=days, config=config)
        # `refresh_symbol_watch` returns {"ok", "total", "done", "skipped"}. It has never returned
        # `entries` or `symbols`, so the old `len(result.get("entries") or result.get("symbols")
        # or [])` read 0 on EVERY session from the day this counter was added -- including sessions
        # that went on to screen 198 candidates. The comment below says the count exists to separate
        # "the scan found nothing" from "the scan is broken"; hardcoded to zero it did the opposite,
        # and it made the 2026-08-17..24 block look like a dead scanner when the snapshot was fine.
        found = int(result.get("done") or 0)
        record["forward_scan"] = {
            "days": days,
            "symbols": found,
            "total": int(result.get("total") or 0),
            "skipped": result.get("skipped"),
            "ok": result.get("ok", True),
        }
        record["ok"] = bool(result.get("ok", True))
        # The run trail gets this phase too, which it did not until 2026-08-25.
        #
        # This is the TOP of the funnel — it bounds the entry universe, so a scan that finds nothing
        # guarantees an empty entry scan hours later. It was the only phase that logged nothing, and
        # that is exactly how eleven starved sessions stayed invisible: the calendar had aged out, so
        # this returned `symbols: 0` every morning, and the only trace anywhere was the entry phase's
        # `opened: []` — which reads identically to "candidates were screened and none cleared".
        #
        # `symbols: 0` beside a healthy calendar means something else entirely (the liquid-universe
        # filter, or the watchlist fetch), so recording the count is what separates the two.
        #
        # `total` and `skipped` ride along for the same reason one level down: a pass that measured
        # 18 of 22 names reads exactly like one that measured all 22 if only the completed count is
        # kept, and `refresh_symbol_watch` already goes to the trouble of naming that difference.
        hb = {
            "date": session,
            "phase": PHASE_FORWARD_SCAN,
            "ok": record["ok"],
            "symbols": found,
            "total": record["forward_scan"]["total"],
            "skipped": record["forward_scan"]["skipped"],
            "days": days,
        }
        append_run_log({"ts": datetime.now(timezone.utc).isoformat(), **hb})

    elif phase == PHASE_PRE_OPEN:
        refresh_stream_request(open_positions())
        record["stream_request"] = "refreshed"

    elif phase in (PHASE_OPEN_WINDOW, PHASE_MANAGEMENT):
        outcome = manage(config, now, phase=phase, execute=(phase == PHASE_MANAGEMENT))
        record.update(outcome)
        hb = {"date": session, "phase": "exit", "ok": True, **outcome}
        write_heartbeat("exit", hb)
        append_run_log({"ts": datetime.now(timezone.utc).isoformat(), **hb})

    elif phase == PHASE_ENTRY:
        entry = harness.cmd_run_entries(_ns(date=now.strftime("%m/%d/%Y")))
        record["entry"] = entry
        record["ok"] = bool(entry.get("ok", True))
        hb = {
            "date": session,
            "phase": "entry",
            "ok": record["ok"],
            "error": entry.get("error"),
            "opened": entry.get("opened"),
        }
        write_heartbeat("entry", hb)
        # The heartbeat stays terse -- it is a liveness file. The log carries the whole result,
        # which is where the per-symbol accept/reject detail lives.
        append_run_log({"ts": datetime.now(timezone.utc).isoformat(), **hb, "result": entry})
        # Declaring tonight's underlyings HERE became safe on 2026-08-25, and the reason it was
        # forbidden is worth keeping because it was correct at the time.
        #
        # It used to grow the `symbols` union, which a producer binds once at startup -- so the
        # watchdog recycled it, and a recycle costs a settling window during which NOTHING streams.
        # Doing that at the entry scan would have blinded the 0DTE modules trading into their own close, to
        # make symbols available fourteen hours before this module marked anything. Plainly a bad
        # trade, so `pre_open` picked them up the next morning instead.
        #
        # They are declared as quote-only `legs` now (see stream_request.write), and legs are re-read
        # every subscription poll rather than bound at startup. This module can no longer force a
        # recycle at all, so the hazard that shaped the old rule does not exist and the cost of
        # waiting is real: a position opened tonight has no underlying spot until tomorrow's
        # pre-open, which silently disables the pin guard (`management._pin_risk` returns False on a
        # null spot) for every mark in between.
        refresh_stream_request(open_positions())

    elif phase == PHASE_EOD:
        # The per-module EOD reports were retired 2026-08-13: the suite review (packages/review)
        # builds one fact set across every module and renders from that, so a module writing its
        # own prose was a second, unreconciled account of the same session. The phase is kept --
        # it still bounds the session and records an iteration -- it simply writes nothing now.
        record["eod"] = "superseded by packages/review"
        if session_clock.for_date(now.date()).half_day and not entry_already_ran(session):
            # An early-close day opens nothing. Say so once, in the entry heartbeat and the run
            # trail, so a quiet night reads differently from a scan that never ran (the SLA check
            # reads this heartbeat too).
            entry = {"ok": True, "opened": [], "reason": PHASE_REASON_HALF_DAY}
            record["entry"] = entry
            hb = {"date": session, "phase": "entry", **entry}
            write_heartbeat("entry", hb)
            append_run_log({"ts": datetime.now(timezone.utc).isoformat(), **hb})

    duration_ms = int((time.time() - started) * 1000)
    db_paper.cmd_record_iteration(
        _ns(
            data=json.dumps(
                {
                    "ran_at": now.timestamp(),
                    "session_date": session,
                    "phase": phase,
                    "status": "ok" if record.get("ok", True) else "error",
                    "open_positions": record.get("open_positions"),
                    "marks_written": record.get("marks_written"),
                    "actions_taken": record.get("actions_taken"),
                    "quotes_fresh": record.get("quotes_fresh"),
                    "quotes_stale": record.get("quotes_stale"),
                    "open_capital": record.get("open_capital"),
                    "duration_ms": duration_ms,
                    "note": "open capital above watermark" if record.get("open_capital_warn") else None,
                }
            )
        )
    )
    record["duration_ms"] = duration_ms
    return record


def cmd_once(args) -> dict:
    lock = acquire_lock()
    if not lock.acquired:
        # OK, not an error: the entry scan holds this for many ticks by design.
        return {"ok": True, "status": "busy", "detail": "another tick holds the loop lock"}
    try:
        return run_iteration()
    finally:
        release_lock(lock)


def cmd_check(args) -> dict:
    """Would a tick stop on the config? The tick's own config steps, ahead of the open: the load that
    merges `strategy_defaults` and the screen levels into each strategy, and `config_steps`. Writes
    nothing (`core.configcheck`); the answer is the verdict."""
    from cherrypick.core import configcheck

    from cherrypick.earnings import paths as _paths

    return configcheck.check(_paths.config_path(), scanner._load_config, [config_steps])


def cmd_status(args) -> dict:
    session = datetime.now(ET).date().isoformat()
    iterations = db_paper.cmd_get_iterations(_ns(session_date=session, limit=1))["iterations"]
    positions = open_positions()
    return {
        "ok": True,
        "session": session,
        "phase": phase_for(
            datetime.now(ET),
            scanner._load_config(),
            entry_done=entry_already_ran(session),
            forward_scan_done=forward_scan_already_ran(session),
        ),
        "last_iteration": iterations[0] if iterations else None,
        "open_positions": len(positions),
        "lock_held": lock_path().exists(),
    }


def cmd_record_break(args) -> dict:
    return db_paper.cmd_record_measurement_break(
        _ns(
            data=json.dumps(
                {
                    "break_date": args.date or _date.today().isoformat(),
                    "key": args.key,
                    "old_value": args.old,
                    "new_value": args.new,
                    "note": args.note,
                }
            )
        )
    )


def cmd_settle_expired(args) -> dict:
    """Settle every open position whose legs have already expired. Dry by default.

    A backfill verb, in the same family as `run_closes`: the loop settles at expiry by itself now,
    so this exists for the backlog that accumulated BEFORE it could -- positions stranded because
    the only exit the module had was to trade out of a contract that no longer existed. It is
    deliberately a separate, human-run verb rather than something a tick does silently, because it
    resolves trades that have been open for days and every one of them lands in the measurement.
    """
    config = scanner._load_config()
    now = datetime.now(ET)
    settled, refused = [], []
    for trade in open_positions():
        reason = settlement.due(trade, now)
        if reason is None:
            continue
        snap = settlement.resolve(
            trade,
            config,
            now,
            max_quote_age_seconds=management.policy_for(trade.get("strategy") or "", config).get(
                "quote_max_age_seconds"
            ),
            rest_snapshot=_rest_snapshot,
        )
        legs = provider.legs_from_trade(trade)
        debit = (
            scanner.compute_generic_exit_debit(legs, snap["quotes"], scanner.exit_basis(trade))
            if snap.get("ok")
            else None
        )
        if debit is None:
            refused.append(
                {
                    "order_id": trade["order_id"],
                    "symbol": trade["symbol"],
                    "strategy": trade["strategy"],
                    "reason": snap.get("reason") or "exit_debit_unavailable",
                }
            )
            continue
        row = {
            "order_id": trade["order_id"],
            "symbol": trade["symbol"],
            "strategy": trade["strategy"],
            "settled_as": reason,
            "exit_debit": round(debit, 2),
            "gross_pnl": round(management.unrealized_pnl(trade, debit), 2),
        }
        if not args.apply:
            settled.append(row)
            continue
        result = close_position(trade, snap, reason, config, now)
        if not result.get("ok"):
            refused.append({**row, "reason": result.get("error") or "close_failed"})
            continue
        _record_event(
            trade,
            "settle",
            reason,
            now,
            "backfill",
            executed=True,
            detail={"source": "settlement", "settled_legs": snap.get("settled_legs")},
        )
        settled.append(row)
    if args.apply and settled:
        refresh_stream_request(open_positions())
    return {
        "applied": bool(args.apply),
        "settled": len(settled),
        "refused": len(refused),
        "gross_pnl": round(sum(r["gross_pnl"] for r in settled), 2),
        "positions": settled,
        "not_settled": refused,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Managed earnings paper loop")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("once")
    sub.add_parser("status")
    sub.add_parser("check")

    p_break = sub.add_parser("record-break")
    p_break.add_argument("--key", required=True)
    p_break.add_argument("--date", default=None)
    p_break.add_argument("--old", default=None)
    p_break.add_argument("--new", default=None)
    p_break.add_argument("--note", default=None)

    p_settle = sub.add_parser("settle-expired")
    p_settle.add_argument("--apply", action="store_true", help="write the closes (default is a dry run)")

    p_hold = sub.add_parser("backfill-hold-days")
    p_hold.add_argument(
        "--apply", action="store_true", help="write the derived hold_days (default is a dry run)"
    )

    parser.add_argument("--once", action="store_true", help="run one tick (the default)")
    args = parser.parse_args()

    dispatch = {
        "once": cmd_once,
        "status": cmd_status,
        "check": cmd_check,
        "record-break": cmd_record_break,
        "settle-expired": cmd_settle_expired,
        "backfill-hold-days": db_paper.cmd_backfill_hold_days,
    }
    result = dispatch.get(args.command or "once", cmd_once)(args)
    if sys.stdout is not None:
        json.dump(result, sys.stdout, indent=2, default=str)
        print()


if __name__ == "__main__":
    main()
