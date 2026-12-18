"""The managed loop: what a tick does, and what it refuses to do.

Driven against a fake clock and a stubbed quote source, so a whole session can be stepped through
without a broker or a streamer. The properties worth pinning are the ones that only show up across
ticks — the entry scan running once, a decision seen early being taken later, a held winner
surviving a session boundary — plus the ones that keep the loop safe to run every 60 seconds.
"""

import argparse
import json
from datetime import datetime

import pytest

from cherrypick.earnings import db_paper, paper_loop
from cherrypick.earnings import strat_test_harness as harness
from cherrypick.earnings import strategy_metrics as metrics

ET = paper_loop.ET

LEGS = [
    {
        "symbol": "AAPL  260821C00190000",
        "streamer_symbol": ".AAPL260821C190",
        "action": "Sell to Open",
        "quantity": 1,
    },
    {
        "symbol": "AAPL  260821P00190000",
        "streamer_symbol": ".AAPL260821P190",
        "action": "Sell to Open",
        "quantity": 1,
    },
]

CONFIG = {
    "strategies": {
        "iron_fly": {"profit_target_pct": 0.25, "stop_loss_credit_multiple": 1.5},
        "iron_condor": {"profit_target_pct": 0.5, "stop_loss_credit_multiple": 1.5},
    },
    "management": {},
    "tastytrade_costs": {},
}


def at(hhmm, day="2026-08-12"):
    hour, minute = (int(x) for x in hhmm.split(":"))
    return datetime.fromisoformat(f"{day}T{hour:02d}:{minute:02d}:00").replace(tzinfo=ET)


def _ns(**kwargs):
    return argparse.Namespace(**kwargs)


@pytest.fixture(autouse=True)
def wired(tmp_path, monkeypatch):
    """An isolated book, state directory, and quote source — no broker, no streamer, no real home.

    strategy_metrics keeps its OWN module-level DB_PATH, so patching db_paper's alone leaves the EOD
    writer reading the developer's real paper book. That passes locally and fails in CI, which is the
    wrong way round: a test that silently reads live data is worse than one that fails.
    """
    book = tmp_path / "paper_trades.db"
    monkeypatch.setattr(db_paper, "DB_PATH", book)
    monkeypatch.setattr(metrics, "DB_PATH", book)
    monkeypatch.setattr(metrics, "PAPER_DB_PATH", book)
    db_paper.cmd_init_db(argparse.Namespace())
    monkeypatch.setattr(paper_loop, "state_file", lambda name: tmp_path / name)
    monkeypatch.setattr(paper_loop, "lock_path", lambda: tmp_path / "loop.lock")
    monkeypatch.setattr(paper_loop.stream_request, "register", lambda *a, **k: None)
    # Costs are exercised by their own suite; here they must simply not reach a broker.
    monkeypatch.setattr(
        paper_loop.costs, "apply_exit_costs", lambda *a, **k: {"total_cost": 1.0, "slippage": 0.1}
    )
    return tmp_path


def open_trade(
    order_id="T1",
    credit=5.00,
    opened_at=None,
    expiration="2026-08-21",
    profile="strat_test:iron_fly",
    advice_params=None,
    strategy="iron_fly",
):
    db_paper.cmd_save_trade(
        _ns(
            data=json.dumps(
                {
                    "order_id": order_id,
                    "symbol": "AAPL",
                    "strategy": strategy,
                    "expiration": expiration,
                    "entry_credit": credit,
                    "legs_json": json.dumps(LEGS),
                    "profile": profile,
                    "quantity": 1,
                    "capital_at_risk": 500.0,
                    "advice_params": json.dumps(advice_params) if advice_params else None,
                    "opened_at": opened_at
                    if opened_at is not None
                    else at("15:45", "2026-08-11").timestamp(),
                }
            )
        )
    )
    return order_id


def quotes_pricing(exit_debit, *, spread=0.05):
    """Every tick prices the structure to exactly `exit_debit`."""

    def stub(trade, **kwargs):
        return {
            "ok": True,
            "source": "stream",
            "spot": 190.0,
            "fresh": 2,
            "stale": 0,
            "max_spread_pct": spread,
            "quotes": {
                LEGS[0]["symbol"]: {"bid": exit_debit, "ask": exit_debit, "mid": max(exit_debit, 0.01)},
                # A wide stub carries a genuinely wide leg (percent AND money); the default stays
                # zero-width so priced closes stay exact. Widening the second short shifts the exit
                # debit, which only the blocked-exit test uses this for -- and there no close prices.
                LEGS[1]["symbol"]: {"bid": 0.0, "ask": spread if spread > 0.25 else 0.0, "mid": 0.01},
            },
        }

    return stub


def refusing(reason="missing_leg_quotes"):
    def stub(trade, **kwargs):
        return {"ok": False, "reason": reason}

    return stub


@pytest.fixture
def priced(monkeypatch):
    """Point both the cache and the broker at the same stubbed price."""

    def use(stub):
        monkeypatch.setattr(paper_loop.provider, "snapshot", stub)
        monkeypatch.setattr(paper_loop, "_rest_snapshot", lambda trade: stub(trade))

    return use


# --------------------------------------------------------------------------- phases
def test_a_weekend_tick_does_nothing_and_records_nothing():
    """An out-of-session tick is not a measurement; a row for one would make the iteration table
    mostly noise and hide the stretch that matters."""
    result = paper_loop.run_iteration(CONFIG, at("10:00", "2026-08-15"))
    assert result["phase"] == "off_hours"
    assert db_paper.cmd_get_iterations(_ns(session_date=None, limit=None))["iterations"] == []


def test_a_management_tick_records_its_vital_signs(priced):
    open_trade()
    priced(quotes_pricing(4.50))
    paper_loop.run_iteration(CONFIG, at("10:00"))

    row = db_paper.cmd_get_iterations(_ns(session_date=None, limit=None))["iterations"][0]
    assert row["phase"] == "management" and row["status"] == "ok"
    assert row["open_positions"] == 1 and row["marks_written"] == 1
    assert row["open_capital"] == 500.0


def test_only_strat_test_books_and_the_filtered_arm_are_managed():
    """A past `advised:` twin is history: the loop manages strat_test books and the filtered arm."""
    assert paper_loop.managed_book("strat_test:iron_fly") is True
    assert paper_loop.managed_book("advised:fly-target-early:iron_fly") is False
    assert paper_loop.managed_book("advised:strat_test:iron_fly") is False


# --------------------------------------------------------------------------- marking and gating
def test_the_open_window_marks_but_never_acts(priced):
    """The first ten minutes of an earnings name's options are not priceable. The target is seen,
    recorded, and taken later — not lost, and not acted on now."""
    order_id = open_trade()
    priced(quotes_pricing(3.00))  # well past the 25% target
    paper_loop.run_iteration(CONFIG, at("09:35"))

    assert db_paper.cmd_get_open_positions(_ns())["positions"], "must not have closed"
    event = db_paper.cmd_get_management_events(_ns(order_id=order_id, session_date=None, limit=None))[
        "events"
    ][0]
    assert event["reason"] == "profit_target" and event["executed"] == 0
    assert event["gate"] in ("before_exec_window", "open_window")


def test_a_target_seen_early_is_taken_on_the_first_tick_that_clears(priced):
    """The pair that makes a 09:41 exit on a 09:33 target explicable rather than looking late."""
    order_id = open_trade()
    priced(quotes_pricing(3.00))
    paper_loop.run_iteration(CONFIG, at("09:35"))
    paper_loop.run_iteration(CONFIG, at("09:41"))

    assert db_paper.cmd_get_open_positions(_ns())["positions"] == []
    events = db_paper.cmd_get_management_events(_ns(order_id=order_id, session_date=None, limit=None))[
        "events"
    ]
    assert [e["executed"] for e in events] == [1, 0]  # newest first: taken, then the gated one


def test_a_refused_mark_is_recorded_and_the_position_is_left_alone(priced, monkeypatch):
    order_id = open_trade()
    monkeypatch.setattr(paper_loop.provider, "snapshot", refusing())
    monkeypatch.setattr(
        paper_loop, "_rest_snapshot", lambda trade: {"ok": False, "reason": "missing_leg_quotes"}
    )
    paper_loop.run_iteration(CONFIG, at("10:00"))

    mark = db_paper.cmd_get_marks(_ns(order_id=order_id, session_date=None, limit=None))["marks"][0]
    assert mark["usable"] == 0 and mark["refusal"] == "missing_leg_quotes"
    assert db_paper.cmd_get_open_positions(_ns())["positions"], "an unpriceable position is not closed"


def test_the_cache_is_tried_before_the_broker(monkeypatch):
    """Streamer first: the broker costs a subprocess and a fresh session per call, and this runs
    every minute."""
    open_trade()
    calls = []
    monkeypatch.setattr(
        paper_loop.provider, "snapshot", lambda t, **k: calls.append("cache") or quotes_pricing(4.5)(t)
    )
    monkeypatch.setattr(
        paper_loop, "_rest_snapshot", lambda t: calls.append("rest") or quotes_pricing(4.5)(t)
    )
    paper_loop.run_iteration(CONFIG, at("10:00"))

    assert calls == ["cache"], "a usable cached mark must not reach the broker"


def test_the_broker_confirms_the_price_before_a_close_is_recorded(monkeypatch):
    """The decision is the cache's; the price on the ledger should be one we could have traded."""
    open_trade()
    monkeypatch.setattr(paper_loop.provider, "snapshot", quotes_pricing(3.00))
    monkeypatch.setattr(paper_loop, "_rest_snapshot", quotes_pricing(3.20))
    paper_loop.run_iteration(CONFIG, at("10:00"))

    closed = db_paper.cmd_get_pnl_summary(_ns(strategy=None, profile=None))["trades"][0]
    assert closed["exit_debit"] == 3.20, "the confirmed price, not the cached one"


def test_wide_quotes_are_marked_but_not_acted_on(priced):
    order_id = open_trade()
    # 2.10 + the wide leg's 0.90 ask prices the close at 3.00 -- past the 25% target, so the
    # decision fires and only the gate stands between it and execution.
    priced(quotes_pricing(2.10, spread=0.90))
    paper_loop.run_iteration(CONFIG, at("10:00"))

    assert db_paper.cmd_get_open_positions(_ns())["positions"]
    event = db_paper.cmd_get_management_events(_ns(order_id=order_id, session_date=None, limit=None))[
        "events"
    ][0]
    assert event["gate"] == "spread_too_wide"


def test_a_close_held_by_the_spread_gate_is_taken_once_its_patience_is_spent(priced):
    """2026-10-27..29: profit targets and stop-losses fired and were refused by the spread gate on
    every tick for days, on wings quoting 200% wide, until only the expiry close was left. From
    2026-10-30 a close held 30 minutes in a session is taken anyway. Shown to fail by never
    returning a wait from `_spread_patience_spent`."""
    order_id = open_trade()
    priced(quotes_pricing(2.10, spread=0.90))
    for hhmm in ("10:00", "10:15", "10:29"):
        paper_loop.run_iteration(CONFIG, at(hhmm))
        assert db_paper.cmd_get_open_positions(_ns())["positions"], f"still waiting at {hhmm}"
    paper_loop.run_iteration(CONFIG, at("10:30"))

    assert db_paper.cmd_get_open_positions(_ns())["positions"] == []
    taken = db_paper.cmd_get_management_events(_ns(order_id=order_id, session_date=None, limit=None))[
        "events"
    ][0]
    assert taken["executed"] == 1 and taken["reason"] == "profit_target"
    assert json.loads(taken["detail_json"])["spread_gate_waited_minutes"] == 30


# --------------------------------------------------------------------------- the lifecycle rules
def test_a_winner_short_of_target_survives_the_first_morning(priced):
    """The change from the old sweep, end to end: this position used to close at 09:45."""
    open_trade()
    priced(quotes_pricing(4.50))
    paper_loop.run_iteration(CONFIG, at("09:45"))

    assert len(db_paper.cmd_get_open_positions(_ns())["positions"]) == 1


def test_a_loser_is_closed_on_the_first_morning(priced):
    open_trade()
    priced(quotes_pricing(6.00))
    paper_loop.run_iteration(CONFIG, at("10:00"))

    closed = db_paper.cmd_get_pnl_summary(_ns(strategy=None, profile=None))["trades"][0]
    assert closed["exit_reason"] == "pead_loser"


def test_a_held_winner_survives_into_the_next_session(priced):
    """The first-check-of-day flag is derived from the marks table, so it resets across a session
    boundary without the loop holding any state between ticks."""
    order_id = open_trade()
    priced(quotes_pricing(4.50))
    paper_loop.run_iteration(CONFIG, at("10:00", "2026-08-12"))
    paper_loop.run_iteration(CONFIG, at("10:00", "2026-08-13"))

    assert db_paper.cmd_get_open_positions(_ns())["positions"]
    sessions = {
        m["session_date"]
        for m in db_paper.cmd_get_marks(_ns(order_id=order_id, session_date=None, limit=None))["marks"]
    }
    assert sessions == {"2026-08-12", "2026-08-13"}


def test_the_session_cap_closes_a_carried_winner(priced):
    open_trade(opened_at=at("15:45", "2026-08-07").timestamp())
    priced(quotes_pricing(4.50))
    paper_loop.run_iteration(CONFIG, at("10:00", "2026-08-12"))

    closed = db_paper.cmd_get_pnl_summary(_ns(strategy=None, profile=None))["trades"][0]
    assert closed["exit_reason"] == "max_hold"
    assert closed["hold_days"] >= 3


def test_the_excursion_is_recorded_across_ticks(priced, monkeypatch):
    order_id = open_trade()
    for debit in (4.50, 5.50, 4.80):
        monkeypatch.setattr(paper_loop.provider, "snapshot", quotes_pricing(debit))
        monkeypatch.setattr(paper_loop, "_rest_snapshot", quotes_pricing(debit))
        paper_loop.run_iteration(CONFIG, at("11:00"))

    row = [p for p in db_paper.cmd_get_open_positions(_ns())["positions"] if p["order_id"] == order_id][0]
    assert row["max_unrealized_pnl"] == pytest.approx(50.0)
    assert row["min_unrealized_pnl"] == pytest.approx(-50.0)


def test_the_tick_execution_cap_defers_the_rest_to_the_next_tick(priced):
    """A first-morning burst of closes each costs a broker round trip; capping keeps one tick
    bounded, and the deferred position is closed a minute later rather than dropped."""
    for i in range(5):
        open_trade(order_id=f"T{i}")
    priced(quotes_pricing(3.00))
    paper_loop.run_iteration(CONFIG, at("10:00"))

    assert len(db_paper.cmd_get_open_positions(_ns())["positions"]) == 2
    paper_loop.run_iteration(CONFIG, at("10:01"))
    assert db_paper.cmd_get_open_positions(_ns())["positions"] == []


def test_the_filtered_arm_closes_on_its_own_cap_and_leaves_the_control_s_unchanged(priced):
    """Three control and three filtered positions all due to close: the cap is 3 a tick, each family
    its own (#2110), so the control closes exactly the three it would without the arm."""
    for i in range(3):
        open_trade(order_id=f"C{i}")
        open_trade(order_id=f"F{i}", profile="filtered:iron_fly")
    priced(quotes_pricing(3.00))
    paper_loop.run_iteration(CONFIG, at("10:00"))
    assert db_paper.cmd_get_open_positions(_ns())["positions"] == []


# --------------------------------------------------------------------------- entry, EOD, locking
def test_the_entry_scan_runs_once_a_day(monkeypatch):
    calls = []
    monkeypatch.setattr(
        harness, "cmd_run_entries", lambda args: calls.append(args.date) or {"ok": True, "opened": 2}
    )

    first = paper_loop.run_iteration(CONFIG, at("15:45"))
    second = paper_loop.run_iteration(CONFIG, at("15:50"))

    assert first["phase"] == "entry" and len(calls) == 1
    assert second["phase"] != "entry", "the heartbeat's date is what makes the scan idempotent"


@pytest.mark.parametrize(
    "result, retried",
    [
        ({"ok": False, "error": "tastytrade connection failed"}, True),
        ({"ok": False, "error": "late", "opened": [{"symbol": "X"}]}, False),
    ],
)
def test_a_failed_entry_scan_is_retried_unless_it_opened_something(monkeypatch, result, retried):
    """2026-10-29: a 10-second broker-connection timeout at 15:35 cost the whole night, because the
    failed attempt's heartbeat read as the day's scan. A failure that opened nothing is retried on the
    next tick in the window; one that opened positions is not run twice. Shown to fail by restoring
    the date-only check in `entry_already_ran`."""
    calls = []
    monkeypatch.setattr(harness, "cmd_run_entries", lambda args: calls.append(args.date) or result)

    paper_loop.run_iteration(CONFIG, at("15:36"))
    second = paper_loop.run_iteration(CONFIG, at("15:37"))

    assert (second["phase"] == "entry") is retried
    assert len(calls) == (2 if retried else 1)


def test_the_entry_scan_writes_the_sla_heartbeat_the_watchdog_reads(monkeypatch, wired):
    monkeypatch.setattr(harness, "cmd_run_entries", lambda args: {"ok": True, "opened": 2})
    paper_loop.run_iteration(CONFIG, at("15:45"))

    record = json.loads((wired / "earnings_entry.last.json").read_text(encoding="utf-8"))
    assert record["date"] == "2026-08-12" and record["ok"] is True


def test_a_busy_tick_reports_ok_rather_than_failing(wired):
    """The entry scan holds the lock for up to twenty-five minutes. A supervisor logging that as
    failure for twenty-five ticks teaches everyone to ignore the log."""
    held = paper_loop.acquire_lock()
    try:
        result = paper_loop.cmd_once(_ns())
        assert result["ok"] is True and result["status"] == "busy"
    finally:
        paper_loop.release_lock(held)


def test_a_stale_lock_does_not_wedge_the_loop(wired, monkeypatch):
    lock = paper_loop.lock_path()
    lock.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(paper_loop, "LOCK_STALE_SECONDS", -1)
    assert paper_loop.acquire_lock().acquired is True


def test_a_live_holder_is_never_stolen_however_old_its_lock(wired, monkeypatch):
    """The entry scan holds the lock for ~25 minutes. The old mtime-only lock handed it to the next
    tick once it was LOCK_STALE_SECONDS old, whoever was still running -- two writers on one ledger."""
    import os

    from cherrypick.core import looplock

    lock = paper_loop.lock_path()
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(str(os.getpid()), encoding="utf-8")  # a live holder: this process
    # Written just after the holder started -- the real order. (A lock dated BEFORE its holder
    # existed reads, correctly, as a recycled PID.) Then make the timeout shorter than its age.
    started = looplock.process_start_time(os.getpid()) or (__import__("time").time() - 10)
    os.utime(lock, (started + 1, started + 1))
    monkeypatch.setattr(paper_loop, "LOCK_STALE_SECONDS", 0)
    assert paper_loop.acquire_lock().acquired is False


def test_a_dead_holder_is_reclaimed_at_once(wired):
    """A tick killed mid-run must not wedge the loop for half an hour."""
    lock = paper_loop.lock_path()
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text("999999999", encoding="utf-8")  # no such process
    assert paper_loop.acquire_lock().acquired is True


def test_the_harness_command_line_refuses_while_the_loop_holds_the_lock(wired, monkeypatch, capsys):
    """`run-earnings-entry` runs the harness directly; it used to write beside the loop's own scan."""
    called = []
    monkeypatch.setattr(harness, "cmd_run_entries", lambda args: called.append(1) or {"ok": True})
    monkeypatch.setattr("sys.argv", ["strat_test_harness", "run_entries", "--date", "08/12/2026"])
    held = paper_loop.acquire_lock()
    try:
        with pytest.raises(SystemExit) as exit_:
            harness.main()
    finally:
        paper_loop.release_lock(held)
    assert exit_.value.code == 1 and called == []
    assert json.loads(capsys.readouterr().out)["status"] == "busy"


def test_the_harness_command_line_runs_and_releases_when_the_lock_is_free(wired, monkeypatch, capsys):
    monkeypatch.setattr(harness, "cmd_run_entries", lambda args: {"ok": True, "opened": 0})
    monkeypatch.setattr("sys.argv", ["strat_test_harness", "run_entries", "--date", "08/12/2026"])
    harness.main()
    assert json.loads(capsys.readouterr().out)["ok"] is True
    assert not paper_loop.lock_path().exists()


def test_the_lock_is_released_even_when_a_tick_raises(wired, monkeypatch):
    monkeypatch.setattr(paper_loop, "run_iteration", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(RuntimeError):
        paper_loop.cmd_once(_ns())
    assert not paper_loop.lock_path().exists()


def test_status_reports_the_phase_without_touching_a_broker(monkeypatch):
    monkeypatch.setattr(paper_loop.scanner, "_load_config", lambda *a, **k: CONFIG)
    result = paper_loop.cmd_status(_ns())
    assert result["ok"] and "phase" in result and result["open_positions"] == 0


def test_the_same_session_backstop_cannot_close_a_held_winner(priced):
    """End-to-end guard on the interaction that would have silently defeated multi-day holds: the
    strategies' 240-minute backstop, left in force, fires on every position the first morning."""
    open_trade(opened_at=at("15:45", "2026-08-11").timestamp())
    priced(quotes_pricing(4.50))
    paper_loop.run_iteration(CONFIG, at("10:00", "2026-08-12"))

    assert db_paper.cmd_get_open_positions(_ns())["positions"], "18 hours old, and still working"


def test_the_entry_scan_never_starts_after_the_entry_window(monkeypatch):
    """Without a deadline, any later tick that found no entry heartbeat would run the scan — opening
    positions after the close, on a chain nobody can trade, and reporting them as that day's
    entries. A missed scan is a missed entry, which the SLA check already reports as one."""
    calls = []
    monkeypatch.setattr(harness, "cmd_run_entries", lambda args: calls.append(args.date) or {"ok": True})

    assert paper_loop.run_iteration(CONFIG, at("16:05"))["phase"] != "entry"
    assert paper_loop.run_iteration(CONFIG, at("21:00"))["phase"] == "off_hours"
    assert calls == []


def test_the_entry_scan_still_runs_inside_the_window(monkeypatch):
    monkeypatch.setattr(harness, "cmd_run_entries", lambda args: {"ok": True, "opened": 1})
    assert paper_loop.run_iteration(CONFIG, at("15:54"))["phase"] == "entry"


def test_the_entry_scan_declares_what_it_just_opened(monkeypatch):
    """Changed 2026-08-25, and the rule it replaces was right for its time.

    Declaring here used to grow the `symbols` union, which a producer binds once at startup -- so
    the watchdog recycled it, and a recycle costs a settling window in which nothing streams at all.
    At 15:45 that blinded the 0DTE modules trading into their own close, to make symbols available
    fourteen hours before this module marked anything, so `pre_open` picked them up instead.

    They are quote-only `legs` now, re-read every subscription poll rather than bound at startup, so
    this module cannot force a recycle at all. The cost of waiting is what remains: a position
    opened tonight has no underlying spot until the next pre-open, which silently disables the pin
    guard for every mark in between.
    """
    registered = []
    monkeypatch.setattr(paper_loop.stream_request, "register", lambda syms: registered.append(syms))
    monkeypatch.setattr(harness, "cmd_run_entries", lambda args: {"ok": True, "opened": 3})
    open_trade()

    paper_loop.run_iteration(CONFIG, at("15:45"))
    assert registered == [["AAPL"]], "the entry declares its own underlyings now"

    paper_loop.run_iteration(CONFIG, at("09:05"))
    assert registered[-1] == ["AAPL"], "pre_open still declares, so a restart cannot lose them"


def test_closing_a_position_still_refreshes_the_request(priced, monkeypatch):
    """Shrinking is always safe: an over-subscribed producer serves everyone correctly and the
    growth-only staleness check never recycles for it."""
    registered = []
    monkeypatch.setattr(paper_loop.stream_request, "register", lambda syms: registered.append(syms))
    open_trade()
    priced(quotes_pricing(3.00))
    paper_loop.run_iteration(CONFIG, at("10:00"))

    assert registered == [[]], "the position closed, so its underlying is no longer needed"


def test_append_run_log_restores_the_per_run_trail(tmp_path, monkeypatch):
    """The heartbeats are a LATEST -- overwritten every run, so they answer "is it alive" and
    nothing else. When entry and exit moved into this loop at the 2026-08-12 cutover, nothing took
    over the run trail: logs/earnings_paper.log simply stopped, and "did earnings run today, and
    what did it decide" stopped being answerable from the logs while the loop ran fine.
    """
    import json as _json

    from cherrypick.core import home as _home

    from cherrypick.earnings import paper_loop as pl

    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path))
    monkeypatch.setattr(_home, "logs_dir", lambda: tmp_path / "logs")

    pl.append_run_log(
        {"ts": "2026-08-13T19:37:56+00:00", "date": "2026-08-13", "phase": "entry", "opened": []}
    )
    pl.append_run_log(
        {"ts": "2026-08-13T19:38:56+00:00", "date": "2026-08-13", "phase": "exit", "closed": []}
    )

    lines = (tmp_path / "logs" / "earnings_paper.log").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2, "one object per line, appended -- not overwritten like the heartbeat"
    assert [_json.loads(x)["phase"] for x in lines] == ["entry", "exit"]


def test_append_run_log_never_breaks_a_session(tmp_path, monkeypatch):
    """A session that cannot write its log still trades."""
    from cherrypick.core import home as _home

    from cherrypick.earnings import paper_loop as pl

    monkeypatch.setattr(_home, "logs_dir", lambda: tmp_path / "nope" / "deeper")
    (tmp_path / "nope").write_text("not a directory", encoding="utf-8")
    pl.append_run_log({"phase": "entry"})  # must not raise


# --------------------------------------------------------------------------- the PEAD gate across ticks
def _events(order_id):
    return db_paper.cmd_get_management_events(_ns(order_id=order_id, session_date=None, limit=None))["events"]


def _closed_reasons():
    return [
        t["exit_reason"] for t in db_paper.cmd_get_pnl_summary(_ns(strategy=None, profile=None))["trades"]
    ]


def test_a_loser_marked_in_the_open_window_is_closed_at_the_first_executable_tick(priced):
    """The gate never fired (0 executed `pead_loser` closes, 137 refused, from 2026-10-17): the loop
    marks every position from the 09:30 open, the old "first check" meant "no mark yet", and the first
    tick that could act was 09:40. Shown to fail by restoring that definition."""
    order_id = open_trade()
    priced(quotes_pricing(6.00))
    paper_loop.run_iteration(CONFIG, at("09:30"))
    assert db_paper.cmd_get_open_positions(_ns())["positions"], "09:30 cannot act"
    paper_loop.run_iteration(CONFIG, at("09:40"))

    assert db_paper.cmd_get_open_positions(_ns())["positions"] == []
    assert _closed_reasons() == ["pead_loser"]
    assert _events(order_id)[0]["executed"] == 1


def test_a_winner_marked_at_the_open_is_carried_and_a_later_dip_is_not_gated(priced):
    """Carrying the winner is what the gate is for; once the first executable tick has judged it, a
    later dip below breakeven the same morning is not a second first check."""
    open_trade()
    priced(quotes_pricing(4.50))
    paper_loop.run_iteration(CONFIG, at("09:30"))
    paper_loop.run_iteration(CONFIG, at("09:40"))
    priced(quotes_pricing(6.00))  # now a loser, still short of the stop
    paper_loop.run_iteration(CONFIG, at("09:50"))
    paper_loop.run_iteration(CONFIG, at("10:30"))

    assert len(db_paper.cmd_get_open_positions(_ns())["positions"]) == 1


def test_a_loser_held_by_the_spread_gate_is_decided_again_on_the_next_tick(priced):
    """The first check is not spent by a verdict the gate refused: a loser the spread gate held at
    09:40 is closed by `pead_loser` when the market narrows at 09:50, not carried because 09:40 went by."""
    order_id = open_trade()
    priced(quotes_pricing(5.10, spread=0.90))  # wide leg: prices the close at 6.00, a loser
    paper_loop.run_iteration(CONFIG, at("09:30"))
    paper_loop.run_iteration(CONFIG, at("09:40"))
    held = _events(order_id)[0]
    assert held["reason"] == "pead_loser" and held["gate"] == "spread_too_wide"
    assert db_paper.cmd_get_open_positions(_ns())["positions"]

    priced(quotes_pricing(6.00))
    paper_loop.run_iteration(CONFIG, at("09:50"))
    assert _closed_reasons() == ["pead_loser"]


def test_a_loser_with_no_usable_mark_at_the_first_executable_tick_is_checked_when_one_arrives(priced):
    open_trade()
    priced(refusing())
    paper_loop.run_iteration(CONFIG, at("09:40"))
    priced(quotes_pricing(6.00))
    paper_loop.run_iteration(CONFIG, at("09:45"))

    assert _closed_reasons() == ["pead_loser"]


def test_the_first_check_is_read_from_the_ledger_not_from_memory(priced):
    """A restart between 09:40 and 09:50 changes nothing: the answer comes from the events table."""
    open_trade()
    priced(quotes_pricing(4.50))
    paper_loop.run_iteration(CONFIG, at("09:40"))
    trade = db_paper.cmd_get_open_positions(_ns())["positions"][0]
    assert paper_loop._first_check_of_day(trade, CONFIG, at("09:50")) is False
    assert paper_loop._first_check_of_day(trade, CONFIG, at("09:40", "2026-08-13")) is True


def test_a_first_morning_winner_that_is_a_loser_on_its_second_morning_is_not_pead_closed(priced):
    """The evidence behind the gate covers the first morning only. A position carried as a winner and
    underwater on day 2 (short of its stop) runs on; it is not a `pead_loser`."""
    open_trade()
    priced(quotes_pricing(4.50))
    paper_loop.run_iteration(CONFIG, at("09:30"))
    paper_loop.run_iteration(CONFIG, at("09:40"))
    priced(quotes_pricing(6.00))
    for hhmm in ("09:30", "09:40", "09:50"):
        paper_loop.run_iteration(CONFIG, at(hhmm, "2026-08-13"))

    assert len(db_paper.cmd_get_open_positions(_ns())["positions"]) == 1
    assert _closed_reasons() == []


def test_a_carried_winner_is_not_gated_again_before_the_session_cap(priced):
    """Day 1 and day 2 each judge the position once at 09:40; day 3 belongs to the session cap."""
    open_trade()
    priced(quotes_pricing(4.50))
    for day in ("2026-08-12", "2026-08-13"):
        paper_loop.run_iteration(CONFIG, at("09:30", day))
        paper_loop.run_iteration(CONFIG, at("09:40", day))
        assert db_paper.cmd_get_open_positions(_ns())["positions"], day
    paper_loop.run_iteration(CONFIG, at("09:30", "2026-08-14"))
    paper_loop.run_iteration(CONFIG, at("09:40", "2026-08-14"))

    assert _closed_reasons() == ["max_hold"]


def test_an_old_advice_stamp_does_not_carry_a_first_morning_loser(priced):
    """A row's `advice_params` no longer reaches management: with the gate's stamp off, the loser is
    still closed on the first morning."""
    open_trade("T1", advice_params={"close_losers_first_morning": False})
    priced(quotes_pricing(6.00))
    paper_loop.run_iteration(CONFIG, at("09:30"))
    paper_loop.run_iteration(CONFIG, at("09:40"))

    assert not db_paper.cmd_get_open_positions(_ns())["positions"]
    assert _closed_reasons() == ["pead_loser"]


# --------------------------------------------------------------------------- the exit arm
EXIT_ARM = "exit:protect-breakeven:iron_condor"


def _exit_twin(order_id="X1"):
    return open_trade(order_id=order_id, profile=EXIT_ARM, strategy="iron_condor")


def test_the_exit_arm_closes_on_its_trail_and_records_the_reason(priced):
    """Credit 5.00, condor target 0.5: 3.60 (share 0.28) arms at 09:40, 5.00 (breakeven) closes."""
    order_id = _exit_twin()
    priced(quotes_pricing(3.60))
    paper_loop.run_iteration(CONFIG, at("09:40"))
    assert db_paper.cmd_get_open_positions(_ns())["positions"]
    priced(quotes_pricing(5.00))
    paper_loop.run_iteration(CONFIG, at("10:00"))
    assert db_paper.cmd_get_open_positions(_ns())["positions"] == []
    assert _closed_reasons() == ["protect_breakeven"]
    closed = [e for e in _events(order_id) if e["executed"]]
    assert closed[0]["reason"] == "protect_breakeven" and closed[0]["arm"] == EXIT_ARM


def test_the_control_holds_where_the_exit_arm_closes(priced):
    open_trade(order_id="C1", strategy="iron_condor", profile="strat_test:iron_condor")
    priced(quotes_pricing(3.60))
    paper_loop.run_iteration(CONFIG, at("09:40"))
    priced(quotes_pricing(5.00))
    paper_loop.run_iteration(CONFIG, at("10:00"))
    assert len(db_paper.cmd_get_open_positions(_ns())["positions"]) == 1


def test_the_arming_is_read_from_every_recorded_mark_not_memory(priced):
    """Armed at 09:40; 600 marks follow; the dip still closes: the arming is derived from the ledger
    each tick, past any newest-first read's limit."""
    order_id = _exit_twin()
    priced(quotes_pricing(3.60))
    paper_loop.run_iteration(CONFIG, at("09:40"))
    conn = db_paper._conn()
    base = at("09:41").timestamp()
    conn.executemany(
        "INSERT INTO position_marks (order_id, marked_at, session_date, exit_debit, unrealized_pnl, usable)"
        " VALUES (?,?,?,?,?,1)",
        [(order_id, base + i, "2026-08-12", 4.5, 50.0) for i in range(600)],
    )
    conn.commit()
    conn.close()
    priced(quotes_pricing(5.00))
    paper_loop.run_iteration(CONFIG, at("10:00"))
    assert _closed_reasons() == ["protect_breakeven"]


def test_a_trail_held_by_the_spread_gate_is_decided_again_on_each_tick(priced):
    order_id = _exit_twin()
    priced(quotes_pricing(3.60))
    paper_loop.run_iteration(CONFIG, at("09:40"))
    priced(quotes_pricing(4.20, spread=0.90))  # wide: prices the close at 5.10, below breakeven
    paper_loop.run_iteration(CONFIG, at("10:00"))
    held = [e for e in _events(order_id) if e["reason"] == "protect_breakeven"]
    assert held and held[0]["gate"] == "spread_too_wide" and held[0]["executed"] == 0
    priced(quotes_pricing(4.00))  # back above breakeven: a hold, not a latched close
    paper_loop.run_iteration(CONFIG, at("10:01"))
    assert db_paper.cmd_get_open_positions(_ns())["positions"]
    priced(quotes_pricing(5.00))
    paper_loop.run_iteration(CONFIG, at("10:02"))
    assert _closed_reasons() == ["protect_breakeven"]


def test_the_exit_arm_closes_on_its_own_cap_and_leaves_the_control_s_unchanged(priced):
    for i in range(3):
        open_trade(order_id=f"C{i}")
        open_trade(order_id=f"F{i}", profile="filtered:iron_fly")
        open_trade(order_id=f"X{i}", profile=EXIT_ARM, strategy="iron_condor")
    priced(quotes_pricing(2.00))  # every one at its target
    paper_loop.run_iteration(CONFIG, at("10:00"))
    assert db_paper.cmd_get_open_positions(_ns())["positions"] == []


def test_the_exit_arm_is_managed_and_an_unknown_exit_is_not():
    assert paper_loop.managed_book(EXIT_ARM) is True
    assert paper_loop.managed_book("exit:protect-half:iron_condor") is False
