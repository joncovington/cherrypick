"""Schedule semantics for the supervisor's pure core (jobspec.py).

These pin the behaviors the OS scheduler used to give for free and the ones it never could:
ET/DST-correct fire times, per-job windows and trading-day gates, fire-once daily/monthly stamps,
conservative catchup after sleep/hibernate, and interval jobs that never burst-catch-up.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from cherrypick.orchestrator import jobspec
from cherrypick.orchestrator.jobspec import JobSpec

ET = ZoneInfo("America/New_York")


def et(y, mo, d, h, mi, s=0, fold=0):
    return datetime(y, mo, d, h, mi, s, tzinfo=ET, fold=fold)


def interval_spec(**kw):
    base = dict(id="j", argv=("py", "x"), kind=jobspec.KIND_INTERVAL, interval_seconds=600)
    base.update(kw)
    return JobSpec(**base)


def daily_spec(**kw):
    base = dict(id="j", argv=("py", "x"), kind=jobspec.KIND_DAILY, at_et="15:45", catchup_minutes=30)
    base.update(kw)
    return JobSpec(**base)


# --------------------------------------------------------------------------- interval jobs
def test_interval_fires_immediately_on_first_evaluation():
    fire, reason, patch = jobspec.should_start(interval_spec(), {}, et(2026, 8, 10, 12, 0))
    assert fire and reason == "due"
    assert patch["next_run_epoch"] == pytest.approx(et(2026, 8, 10, 12, 0).timestamp() + 600)


def test_interval_not_due_before_next_run():
    now = et(2026, 8, 10, 12, 0)
    state = {"next_run_epoch": now.timestamp() + 1}
    fire, reason, patch = jobspec.should_start(interval_spec(), state, now)
    assert not fire and reason == "not due" and patch == {}


def test_interval_after_hibernate_fires_once_not_a_burst():
    """A machine asleep through N intervals gets ONE immediate fire; next_run resumes from now."""
    spec = interval_spec()
    slept_past = et(2026, 8, 10, 9, 0).timestamp()  # next_run long gone
    now = et(2026, 8, 10, 14, 0)
    fire, _, patch = jobspec.should_start(spec, {"next_run_epoch": slept_past}, now)
    assert fire
    # the patch schedules from NOW, not from the missed slot — no catch-up burst is possible
    assert patch["next_run_epoch"] == pytest.approx(now.timestamp() + 600)


def test_interval_window_gates_and_reenters():
    spec = interval_spec(window_start="09:00", window_end="16:00")
    fire, reason, _ = jobspec.should_start(spec, {}, et(2026, 8, 10, 8, 59))
    assert not fire and reason == "outside window"
    fire, _, _ = jobspec.should_start(spec, {}, et(2026, 8, 10, 9, 0))
    assert fire  # fires immediately at window entry


def test_interval_window_invert():
    spec = interval_spec(window_start="09:30", window_end="16:00", window_invert=True)
    assert not jobspec.should_start(spec, {}, et(2026, 8, 10, 12, 0))[0]
    assert jobspec.should_start(spec, {}, et(2026, 8, 10, 16, 20))[0]  # settlement time
    assert jobspec.should_start(spec, {}, et(2026, 8, 10, 7, 0))[0]


def test_trading_days_only_blocks_weekend_and_holiday():
    spec = interval_spec(trading_days_only=True)
    sat = et(2026, 8, 8, 12, 0)
    assert not jobspec.should_start(spec, {}, sat)[0]
    holiday = et(2026, 7, 3, 12, 0)  # July 4th observed 2026-07-03 (Friday)
    fire, reason, _ = jobspec.should_start(spec, {}, holiday, holidays={"2026-07-03"})
    assert not fire and reason == "not a trading day"


def test_disabled_spec_never_fires():
    spec = interval_spec(enabled=False, enabled_reason="disabled in config")
    fire, reason, _ = jobspec.should_start(spec, {}, et(2026, 8, 10, 12, 0))
    assert not fire and reason == "disabled in config"


# --------------------------------------------------------------------------- daily jobs
def test_daily_fires_at_time_and_stamps_day():
    now = et(2026, 8, 10, 15, 45)
    fire, _, patch = jobspec.should_start(daily_spec(), {}, now)
    assert fire and patch == {"last_fire_day": "2026-08-10", "missed": None}


def test_daily_before_time_waits():
    fire, reason, _ = jobspec.should_start(daily_spec(), {}, et(2026, 8, 10, 15, 44))
    assert not fire and "before 15:45" in reason


def test_daily_fires_only_once_per_day():
    state = {"last_fire_day": "2026-08-10"}
    assert not jobspec.should_start(daily_spec(), state, et(2026, 8, 10, 15, 50))[0]


def test_daily_late_inside_catchup_fires():
    fire, _, patch = jobspec.should_start(daily_spec(), {}, et(2026, 8, 10, 16, 10))
    assert fire and patch["last_fire_day"] == "2026-08-10"


def test_daily_past_catchup_is_recorded_missed_not_fired():
    """Asleep at 15:45, awake at 17:00 with a 30m catchup: the occurrence is skipped and stamped,
    so it stops being evaluated — a 15:45 earnings entry fired at 17:00 would trade a dead session."""
    now = et(2026, 8, 10, 17, 0)
    fire, reason, patch = jobspec.should_start(daily_spec(), {}, now)
    assert not fire and "missed" in reason
    assert patch["last_fire_day"] == "2026-08-10" and patch["missed"] == now.isoformat()
    # and the stamp prevents re-evaluation for the rest of the day
    assert not jobspec.should_start(daily_spec(), patch, et(2026, 8, 10, 18, 0))[0]


def test_a_job_that_came_on_after_its_catchup_closed_is_not_missed():
    # 15:45 + 30m closed at 16:15; the job came on at 22:48. Its occurrence was never its to run.
    state = {"enabled_since": et(2026, 8, 10, 22, 48).isoformat()}
    fire, reason, patch = jobspec.should_start(daily_spec(), state, et(2026, 8, 10, 22, 50))
    assert not fire and "came on after" in reason
    # Stamped so it stops being evaluated; `missed` left as it was, so an earlier real miss survives.
    assert patch == {"last_fire_day": "2026-08-10"}


def test_a_job_that_was_on_when_its_window_opened_is_still_missed():
    # On at 15:45, off at 15:50, on again at 22:48: the window was its to run, so the miss stands.
    state = {
        "enabled_since": et(2026, 8, 10, 22, 48).isoformat(),
        "off_since": et(2026, 8, 10, 15, 50).isoformat(),
    }
    _, reason, patch = jobspec.should_start(daily_spec(), state, et(2026, 8, 10, 22, 50))
    assert "missed" in reason and patch["missed"]


def test_a_job_off_since_before_its_window_and_on_after_is_not_missed():
    state = {
        "enabled_since": et(2026, 8, 10, 22, 48).isoformat(),
        "off_since": et(2026, 8, 9, 12, 0).isoformat(),
    }
    _, reason, _ = jobspec.should_start(daily_spec(), state, et(2026, 8, 10, 22, 50))
    assert "came on after" in reason


def test_a_job_on_before_its_catchup_closed_is_still_missed():
    # On at 16:00, inside the window, and the window still closed unrun: a real miss.
    state = {"enabled_since": et(2026, 8, 10, 16, 0).isoformat()}
    fire, reason, patch = jobspec.should_start(daily_spec(), state, et(2026, 8, 10, 17, 0))
    assert not fire and "missed" in reason and patch["missed"]


@pytest.mark.parametrize(
    "since",
    [
        "not a time",
        "2026-08-10T22:48:00",  # no zone
        "2026-08-11T09:00:00-04:00",  # later than now: a clock stepped back, or a hand edit
    ],
)
def test_an_unreadable_enabled_since_reads_as_a_miss(since):
    _, _, patch = jobspec.should_start(daily_spec(), {"enabled_since": since}, et(2026, 8, 10, 22, 50))
    assert patch["missed"]


def test_a_slot_that_closed_before_the_job_came_on_is_not_missed():
    spec = daily_spec(
        at_et="07:45", times_et=("07:45", "18:45"), slot_catchup_minutes=(40, 600), catchup_minutes=40
    )
    state = {"enabled_since": et(2026, 8, 10, 9, 0).isoformat()}
    _, reason, patch = jobspec.should_start(spec, state, et(2026, 8, 10, 9, 1))
    assert "came on after" in reason and patch == {"last_fire_day": "2026-08-10@07:45"}


def test_daily_next_day_fires_again():
    state = {"last_fire_day": "2026-08-10"}
    assert jobspec.should_start(daily_spec(), state, et(2026, 8, 11, 15, 45))[0]


def test_daily_dst_fall_back_fires_exactly_once():
    """2026-11-01: 01:00–02:00 ET repeats. A 01:30 job fires on the first occurrence; the repeated
    wall-clock hour cannot double-fire because the stamp is per ET calendar date."""
    spec = daily_spec(at_et="01:30", catchup_minutes=120)
    first = et(2026, 11, 1, 1, 30, fold=0)
    fire, _, patch = jobspec.should_start(spec, {}, first)
    assert fire
    second = et(2026, 11, 1, 1, 30, fold=1)  # same wall clock, one real hour later
    assert not jobspec.should_start(spec, patch, second)[0]


def test_daily_dst_spring_forward_0330_unaffected():
    """2026-03-08: 02:00–03:00 ET does not exist. The suite's earliest job (log-archive 03:30)
    schedules normally on that day."""
    spec = daily_spec(at_et="03:30", catchup_minutes=120)
    assert not jobspec.should_start(spec, {}, et(2026, 3, 8, 3, 29))[0]
    assert jobspec.should_start(spec, {}, et(2026, 3, 8, 3, 30))[0]


# --------------------------------------------------------------------------- monthly jobs
def monthly_spec(**kw):
    base = dict(
        id="j",
        argv=("py", "x"),
        kind=jobspec.KIND_MONTHLY,
        at_et="03:30",
        day_of_month=1,
        catchup_minutes=7 * 24 * 60,
    )
    base.update(kw)
    return JobSpec(**base)


def test_monthly_fires_on_day_and_stamps_month():
    fire, _, patch = jobspec.should_start(monthly_spec(), {}, et(2026, 9, 1, 3, 30))
    assert fire and patch["last_fire_month"] == "2026-09"


def test_monthly_before_day_waits_and_once_per_month():
    assert not jobspec.should_start(monthly_spec(day_of_month=5), {}, et(2026, 9, 4, 12, 0))[0]
    state = {"last_fire_month": "2026-09"}
    assert not jobspec.should_start(monthly_spec(), state, et(2026, 9, 2, 3, 30))[0]


def test_monthly_missed_day_fires_within_week_catchup():
    """Machine off over the 1st: the archive still fires days later (idempotent, finished months
    only), but not weeks later."""
    fire, _, patch = jobspec.should_start(monthly_spec(), {}, et(2026, 9, 4, 12, 0))
    assert fire and patch["last_fire_month"] == "2026-09"
    fire, reason, patch = jobspec.should_start(monthly_spec(), {}, et(2026, 9, 20, 12, 0))
    assert not fire and "missed" in reason and patch["last_fire_month"] == "2026-09"


# --------------------------------------------------------------------------- resident + arm record
def test_resident_should_run_window_and_trading_day():
    spec = JobSpec(
        id="r",
        argv=("py", "x"),
        kind=jobspec.KIND_RESIDENT,
        interval_seconds=15,
        window_start="09:30",
        window_end="16:00",
        trading_days_only=True,
    )
    assert jobspec.resident_should_run(spec, et(2026, 8, 10, 10, 0))[0]
    assert not jobspec.resident_should_run(spec, et(2026, 8, 10, 16, 1))[0]
    assert not jobspec.resident_should_run(spec, et(2026, 8, 8, 10, 0))[0]  # Saturday


def test_arm_record_valid_today_and_expiry():
    live = {"disarm_time": "17:00", "disarm_grace_minutes": 30}
    now = et(2026, 8, 10, 10, 0)
    ok, why = jobspec.arm_record_valid({"date": "2026-08-10"}, live, now)
    assert ok and "armed for 2026-08-10" in why
    assert not jobspec.arm_record_valid(None, live, now)[0]
    assert not jobspec.arm_record_valid({"date": "2026-08-09"}, live, now)[0]
    # past disarm + grace the record no longer enables the job (the watchdog backstop CRITICALs)
    late = et(2026, 8, 10, 17, 30)
    ok, why = jobspec.arm_record_valid({"date": "2026-08-10"}, live, late)
    assert not ok and "past disarm" in why
    # the record's own disarm_time wins over config
    ok, _ = jobspec.arm_record_valid({"date": "2026-08-10", "disarm_time": "18:30"}, live, late)
    assert ok


# --------------------------------------------------------------------------- derivation
def suite_cfg(**overrides):
    cfg = {
        "timezone": "America/New_York",
        "capabilities": {"claude": True, "dolt": True},
        "modules": {
            "meic": {
                "enabled": True,
                "path": "../meic",
                "paper": {
                    "kind": "self_healing",
                    "task_name": "cherrypick-meic-paper-loop",
                    "once_argv": ["-m", "cherrypick.meic.paper_loop", "--once", "--force"],
                    "tick_interval_seconds": 60,
                    "log": "paper_loop.log",
                },
            },
            "flies": {
                "enabled": True,
                "path": "../flies",
                "live": {
                    "task_name": "cherrypick-flies-live-loop",
                    "disarm_time": "17:00",
                    "disarm_grace_minutes": 30,
                },
                "paper": {
                    "kind": "self_healing",
                    "task_name": "cherrypick-flies-paper-loop",
                    "once_argv": ["-m", "cherrypick.flies.paper_loop", "--once"],
                    "tick_interval_seconds": 15,
                    "log": "flies_paper.log",
                },
            },
            "earnings": {
                "enabled": True,
                "path": "../earnings",
                "paper": {
                    "kind": "cherrypick_scheduled",
                    "entry_task_name": "cherrypick-earnings-paper-entry",
                    "exit_task_name": "cherrypick-earnings-paper-exit",
                    "entry_time": "15:45",
                    "exit_time": "09:45",
                    "dolt_service": {"task_name": "cherrypick-earnings-dolt", "interval_minutes": 5},
                },
            },
        },
        "watchdog": {"task_name": "cherrypick-watchdog", "interval_minutes": 10},
        "trade_notify": {"task_name": "cherrypick-trade-notify", "interval_seconds": 30},
    }
    cfg.update(overrides)
    return cfg


def derive(cfg, now=None, arm_records=None, include_retired=True, pipelines=False):
    """The full table by default, a retired feature's switched-off jobs included, so their specs stay
    tested for the day the feature is switched back on."""
    return jobspec.derive_jobs(
        cfg,
        pythonw="pythonw",
        launcher="run.py",
        now=now or et(2026, 8, 10, 12, 0),
        arm_records=arm_records,
        include_retired=include_retired,
        pipelines=pipelines,
    )


def test_a_retired_feature_s_jobs_leave_the_table_while_off_and_come_back_with_their_switch():
    cfg = suite_cfg()
    cfg["modules"]["flies"]["enabled"] = False  # as it has been since 2026-10-19
    full = {j.id for j in derive(cfg)[0]}
    shown = {j.id for j in derive(cfg, include_retired=False)[0]}
    assert jobspec.RETIRED_WHEN_OFF <= full, "every retired job still derives"
    assert not shown & jobspec.RETIRED_WHEN_OFF, "and none is listed while off"
    assert full - shown == jobspec.RETIRED_WHEN_OFF, "nothing else leaves the table"
    off_by_choice = {j.id for j in derive(cfg, include_retired=False)[0] if not j.enabled}
    assert "manage-eval" in off_by_choice, "an ordinary switched-off job is still listed, with its reason"
    cfg["modules"]["flies"]["enabled"] = True
    back = {j.id for j in derive(cfg, include_retired=False)[0]}
    assert {"flies-intraday-agent", "flies-intraday-agent-live"} <= back


def test_derive_full_suite_job_table():
    jobs, errors = derive(suite_cfg())
    assert errors == {}
    by_id = {j.id: j for j in jobs}
    assert set(by_id) == {
        "watchdog",
        "streamer-health",
        "trade-notify",
        "status-digest",
        "status-digest-close",
        "preopen-check",
        "flies-payoff-post",
        "flies-payoff-intraday",
        "flies-intraday-agent",
        "flies-intraday-agent-live",
        "console",
        "account-alerts",
        "meic-paper",
        "flies-paper",
        "flies-paper-offsession",
        "flies-live",
        "earnings-entry",
        "earnings-exit",
        "earnings-dolt",
        "reconcile",
        "log-archive",
        "research-retests",
        "research-auto-queue",
        "library-requeue",
        "fullset-refresh",
        "config-backup",
        "suite-backup",
        "futures-contracts",
        "guard-mutants",
        "earnings-dolt-pull",
        "pmcc-earnings-refresh",
        "report-browser-check",
        "report-edition",
        "report-edition-retry",
        "report-charts",
        "power-watch",
        "broker-status",
        "live-positions",
        "settle-overdue-live",
        "live-fill-alerts",
        "report-session-alert",
        "report-screener-measure",
        "report-screener-greeks",
        "report-screener-greeks-late",
        "report-earnings-strikes",
        "report-income-chains",
        "report-income-refresh",
        "report-skate-quotes",
        "universe-measure",
        "universe-daily",
        "universe-watchlist",
        "market-files",
        "backtest-fetch",
        "backtest-inventory",
        "research-queue-vendor",
        "research-queue-local",
        "research-queue-local-2",
        "reminders",
        "technicals-land",
        "technicals-land-check",
        "technicals-dividends",
        "technicals-index-bars",
        "vol-curve-bars",
        "profile-bars",
        "gold-bars",
        "technicals-iv-rank",
        "technicals-dollar-volume",
        "technicals-earnings-times",
        "technicals-sectors",
        "technicals-revisions",
        "technicals-yahoo-adjusted",
        "technicals-liquidity",
        "technicals-securities",
        "technicals-income-lists",
        "technicals-earnings-calendar",
        "technicals-earnings-history",
        "technicals-screeners",
        "technicals-skate",
        "technicals-report",
        "technicals-stage-lists",
        "technicals-stage-watchlists",
        "technicals-history",
        "technicals-fundamentals",
        "fundamentals-sec",
        "fundamentals-damodaran",
        "fundamentals-land",
        "fundamentals-valuation",
        "technicals-board",
        "technicals-adjust-check",
        "sources-inventory",
        "symbol-events",
        "excursions-meic",
        "attribution-meic",
        "automations-events",
        "automations-replay",
        "earnings-moves",
        "fetch-headlines",
        "review-provisional",
        "review-final",
        "review-narrative",
        "morning-factpack",
        "morning-narrative",
        "manage-eval",
        "manage-eval-sunday",
        "manage-marks",
        "manage-time-spreads",
        "manage-exit-plans",
    }
    assert by_id["watchdog"].interval_seconds == 600
    assert by_id["trade-notify"].interval_seconds == 30
    # streamer-health: whole-session window, trading days, on by default (replaces preopen)
    sh = by_id["streamer-health"]
    assert sh.enabled and sh.interval_seconds == 60
    assert (sh.window_start, sh.window_end, sh.trading_days_only) == ("09:00", "16:00", True)


def test_derive_meic_tick_strips_force():
    """The scheduled tick must never carry --force — it bypasses the RTH AND trading-day gates
    (the Saturday-settlement lesson)."""
    jobs, _ = derive(suite_cfg())
    meic = next(j for j in jobs if j.id == "meic-paper")
    assert "--force" not in meic.argv
    assert meic.argv == ("pythonw", "-m", "cherrypick.meic.paper_loop", "--once")
    assert meic.kind == jobspec.KIND_INTERVAL and meic.interval_seconds == 60


def test_derive_flies_subminute_becomes_resident_plus_offsession():
    jobs, _ = derive(suite_cfg())
    by_id = {j.id: j for j in jobs}
    res = by_id["flies-paper"]
    assert res.kind == jobspec.KIND_RESIDENT
    assert res.argv == ("pythonw", "-m", "cherrypick.flies.paper_loop", "--interval", "15")
    assert (res.window_start, res.window_end, res.trading_days_only) == ("09:30", "16:00", True)
    # Silence is measured against the loop's own heartbeat, never its log. Pointing it at the log
    # made supervision a function of how talkative a module happened to be, and killed the quiet one
    # (calendars) every two minutes for four days. Pinned against the module's OWN resolver, so the
    # writer and the watcher cannot drift apart unnoticed.
    from cherrypick.core import home as _core_home

    from cherrypick.orchestrator import config as cfgmod

    assert res.silence_file == str(cfgmod.resident_heartbeat_path("flies"))
    assert res.silence_file.endswith(_core_home.heartbeat_path("flies").name)
    assert not res.silence_file.endswith(".log")
    off = by_id["flies-paper-offsession"]
    assert off.kind == jobspec.KIND_INTERVAL and off.interval_seconds == 60
    assert off.window_invert and off.argv[-1] == "--once"


def test_derive_flies_live_disabled_without_arm_record():
    jobs, _ = derive(suite_cfg())
    live = next(j for j in jobs if j.id == "flies-live")
    assert not live.enabled and "not armed" in live.enabled_reason
    assert "live" in live.tags


def test_derive_flies_live_enabled_with_todays_arm_record():
    now = et(2026, 8, 10, 10, 0)
    jobs, _ = derive(suite_cfg(), now=now, arm_records={"flies": {"date": "2026-08-10"}})
    live = next(j for j in jobs if j.id == "flies-live")
    assert live.enabled and live.interval_seconds == 60
    assert live.argv == ("pythonw", "-m", "cherrypick.flies.live_loop", "--once", "--live")


def _with_meic_live(cfg):
    cfg["modules"]["meic"]["live"] = {
        "task_name": "cherrypick-meic-live-loop",
        "disarm_time": "17:00",
        "disarm_grace_minutes": 30,
    }
    return cfg


def test_meic_live_runs_unarmed_in_the_session_window_to_manage_what_it_holds():
    """Shown to fail with `enabled=armed` alone: a disarmed MEIC loop left today's open IC unmanaged
    (2026-11-02). Its tick ends without a broker call when the book is flat; the arm gates entries."""
    jobs, _ = derive(_with_meic_live(suite_cfg()), now=et(2026, 8, 10, 10, 0), arm_records={})
    live = next(j for j in jobs if j.id == "meic-live")
    assert live.enabled and "not armed" in live.enabled_reason and "managing" in live.enabled_reason
    assert (live.window_start, live.window_end, live.trading_days_only) == ("09:30", "17:30", True)
    assert live.argv[-2:] == ("--once", "--live")


def test_meic_live_armed_keeps_its_unwindowed_schedule():
    jobs, _ = derive(
        _with_meic_live(suite_cfg()), now=et(2026, 8, 10, 10, 0), arm_records={"meic": {"date": "2026-08-10"}}
    )
    live = next(j for j in jobs if j.id == "meic-live")
    assert live.enabled and live.window_start is None and not live.trading_days_only


def test_only_a_loop_that_manages_unarmed_runs_unarmed():
    # flies' tick still ends at the disarm, so its job stays off without an arm.
    assert jobspec.MANAGES_WHILE_DISARMED == frozenset({"earnings", "meic"})
    jobs, _ = derive(_with_meic_live(suite_cfg()), now=et(2026, 8, 10, 10, 0), arm_records={})
    assert not next(j for j in jobs if j.id == "flies-live").enabled


def test_live_loop_failures_retry_at_the_tick_interval_not_the_crash_ladder():
    """The live tick manages open positions, so a failing one must come back each tick. The crash
    ladder's 10-minute cap held a stopped-out MEIC put side unmanaged for 20 minutes after quotes
    returned (2026-11-02)."""
    cfg = suite_cfg()
    cfg["modules"]["flies"]["live"]["tick_interval_seconds"] = 45
    jobs, _ = derive(cfg, now=et(2026, 8, 10, 10, 0), arm_records={"flies": {"date": "2026-08-10"}})
    live = next(j for j in jobs if j.id == "flies-live")
    assert live.interval_seconds == 45
    assert live.backoff_cap_seconds == 45


_DAEMON = {
    "argv": ["-m", "cherrypick.flies.alert_daemon"],
    "heartbeat": "/x/live_alert_daemon.status.json",
    "silence_seconds": 120,
    "until": "17:00",
}


def test_derive_companion_resident_while_armed():
    """A companion the arm record names is a resident job, up from midnight to its `until` and
    restarted on a silent heartbeat -- what brings the alert daemon back after a reboot."""
    rec = {"flies": {"date": "2026-08-10", "companions": {"alert-daemon": _DAEMON}}}
    jobs, errors = derive(suite_cfg(), now=et(2026, 8, 10, 10, 0), arm_records=rec)
    assert errors == {}
    d = next(j for j in jobs if j.id == "flies-alert-daemon")
    assert d.enabled and d.kind == jobspec.KIND_RESIDENT
    assert d.argv == ("pythonw", "-m", "cherrypick.flies.alert_daemon")
    assert (d.window_start, d.window_end) == ("00:00", "17:00")
    assert d.silence_file == _DAEMON["heartbeat"] and d.silence_seconds == 120
    assert jobspec.resident_should_run(d, et(2026, 8, 10, 3, 30))[0]
    assert not jobspec.resident_should_run(d, et(2026, 8, 10, 17, 1))[0]


def _with_keyring(cfg, module="flies", service="fliesagent"):
    cfg["modules"][module]["keyring_service"] = service
    return cfg


def test_the_account_alert_service_runs_every_session_whether_or_not_anything_is_armed():
    """2026-11-02: one read-only service for the designated account. Shown to fail with it tied to the
    arm: an unarmed day's resting-stop fill or manual order was heard by nobody."""
    jobs, _ = derive(_with_keyring(suite_cfg()), now=et(2026, 8, 10, 10, 0), arm_records={})
    svc = next(j for j in jobs if j.id == "account-alerts")
    assert svc.enabled and svc.kind == jobspec.KIND_RESIDENT
    assert svc.argv[1:] == ("-m", "cherrypick.core.live.account_alerts", "--keyring-service", "fliesagent")
    assert (svc.window_start, svc.window_end, svc.trading_days_only) == ("09:00", "18:00", True)
    assert svc.silence_file.endswith("account-alerts.heartbeat") and svc.silence_seconds == 180
    lfa = next(j for j in jobs if j.id == "live-fill-alerts")
    assert lfa.enabled and lfa.interval_seconds == 15 and lfa.trading_days_only
    assert (lfa.window_start, lfa.window_end) == (svc.window_start, svc.window_end)


def test_the_live_notices_are_one_process_watched_for_silence():
    """One resident process a session. Shown to fail while it was a fresh process every 15 s. A slow
    interval must not read as silence."""

    def job(**block):
        cfg = _with_keyring(suite_cfg(live_fill_alerts=block))
        return next(j for j in derive(cfg)[0] if j.id == "live-fill-alerts")

    assert job().kind == jobspec.KIND_RESIDENT and job().argv[-2:] == ("live-fill-alerts", "--loop")
    assert job().silence_file.endswith("live-fill-alerts.heartbeat") and job().silence_seconds == 180
    assert job(interval_seconds=300).silence_seconds == 1200
    assert job(enabled=False).enabled_reason == "disabled in config (live_fill_alerts.enabled)"


def test_no_live_account_means_no_account_alerts():
    jobs, _ = derive(suite_cfg(), now=et(2026, 8, 10, 10, 0))  # no module names a keyring service
    svc = next(j for j in jobs if j.id == "account-alerts")
    assert not svc.enabled and svc.enabled_reason == "no live module"
    lfa = next(j for j in jobs if j.id == "live-fill-alerts")
    assert not lfa.enabled and lfa.enabled_reason == "account alerts off: no live module"
    off = _with_keyring(suite_cfg(account_alerts={"enabled": False}))
    assert not next(j for j in derive(off)[0] if j.id == "account-alerts").enabled
    meic = _with_keyring(suite_cfg(account_alerts={"module": "meic"}), "meic", "meicagent")  # no live loop
    assert "'meic'" in next(j for j in derive(meic)[0] if j.id == "account-alerts").enabled_reason


def test_derive_companion_follows_the_arm():
    stale = {"flies": {"date": "2026-08-09", "companions": {"alert-daemon": _DAEMON}}}
    jobs, _ = derive(suite_cfg(), now=et(2026, 8, 10, 10, 0), arm_records=stale)
    d = next(j for j in jobs if j.id == "flies-alert-daemon")
    assert not d.enabled and "not today" in d.enabled_reason
    jobs, _ = derive(suite_cfg(), now=et(2026, 8, 10, 10, 0), arm_records={"flies": {"date": "2026-08-10"}})
    assert not any(j.id == "flies-alert-daemon" for j in jobs)


@pytest.mark.parametrize(
    "argv",
    [
        ["-m", "cherrypick.bwb.live_loop", "--once", "--live"],  # another module's package
        ["-m", "cherrypick.flies"],  # the package itself, not a module in it
        ["-c", "import os"],
        ["C:/evil.exe"],
        "-m cherrypick.flies.alert_daemon",
        None,
    ],
)
def test_derive_companion_refuses_a_command_outside_its_module(argv):
    """The record is a state file; its command must stay inside the module's own package. A refused
    companion is a derivation error for that one job -- it never runs, and nothing else is lost."""
    rec = {"flies": {"date": "2026-08-10", "companions": {"alert-daemon": {**_DAEMON, "argv": argv}}}}
    jobs, errors = derive(suite_cfg(), now=et(2026, 8, 10, 10, 0), arm_records=rec)
    assert "flies-alert-daemon" in errors
    assert not any(j.id == "flies-alert-daemon" for j in jobs)
    assert next(j for j in jobs if j.id == "flies-live").enabled


def test_derive_disabled_optins_included_disabled():
    """Off-by-choice jobs stay visible (doctor's healthy-disabled distinction), never omitted."""
    jobs, _ = derive(suite_cfg())
    recon = next(j for j in jobs if j.id == "reconcile")
    assert not recon.enabled


def test_derive_one_bad_block_disables_one_job_only():
    cfg = suite_cfg()
    cfg["modules"]["earnings"]["paper"]["entry_time"] = None  # breaks earnings-entry derivation
    jobs, errors = derive(cfg)
    ids = {j.id for j in jobs}
    assert "earnings-entry" in errors
    assert "earnings-exit" in ids and "watchdog" in ids and "meic-paper" in ids


def test_derive_legacy_interval_minutes_honored_for_trade_notify():
    cfg = suite_cfg()
    cfg["trade_notify"] = {"task_name": "cherrypick-trade-notify", "interval_minutes": 2}
    jobs, _ = derive(cfg)
    tn = next(j for j in jobs if j.id == "trade-notify")
    assert tn.interval_seconds == 120


# --------------------------------------------------------------------------- console (read surface)
def _built_console(tmp_path):
    """A console checkout that looks built (server/dist/index.js present)."""
    root = tmp_path / "console"
    (root / "server" / "dist").mkdir(parents=True)
    (root / "server" / "dist" / "index.js").write_text("", encoding="utf-8")
    (root / "run.py").write_text("", encoding="utf-8")
    return root


def test_console_is_a_resident_with_no_window_at_all(tmp_path):
    """Every other resident is session-scoped. This one must not be: a read surface you can only open
    during RTH cannot be used to read the session that just ended, or last week's."""
    cfg = suite_cfg(console={"path": str(_built_console(tmp_path))})
    con = next(j for j in derive(cfg)[0] if j.id == "console")
    assert con.kind == jobspec.KIND_RESIDENT
    assert con.window_start is None and con.window_end is None
    assert con.trading_days_only is False
    # Midnight on a Sunday is exactly the case a windowed job would refuse.
    assert jobspec.resident_should_run(con, et(2026, 8, 9, 0, 30)) == (True, "")


def test_console_watches_a_heartbeat_file_not_a_log(tmp_path):
    """Node stays alive with a wedged event loop, so process-liveness would never restart it. The
    server rewrites this file on a timer; a stale mtime is the wedge signal."""
    cfg = suite_cfg(console={"path": str(_built_console(tmp_path))})
    con = next(j for j in derive(cfg)[0] if j.id == "console")
    assert con.silence_file is not None and con.silence_file.endswith("console.heartbeat")
    assert con.silence_seconds == 60


def test_console_runs_through_its_own_launcher_from_its_own_root(tmp_path):
    root = _built_console(tmp_path)
    cfg = suite_cfg(console={"path": str(root)})
    con = next(j for j in derive(cfg)[0] if j.id == "console")
    # run.py locates and execs the Node server, so the supervisor needs no Node-specific handling.
    assert con.argv == ("pythonw", str(root / "run.py"), "dashboard", "--serve")
    assert con.cwd == str(root)


def test_console_unbuilt_is_disabled_with_a_reason_not_a_crash_loop(tmp_path):
    """A checkout that never ran `pnpm build` would otherwise respawn and die on the backoff curve
    forever. Report it the way every other off-by-choice job is reported."""
    empty = tmp_path / "console"
    empty.mkdir()
    cfg = suite_cfg(console={"path": str(empty)})
    con = next(j for j in derive(cfg)[0] if j.id == "console")
    assert not con.enabled and "not built" in con.enabled_reason


def test_console_can_be_turned_off_and_stays_visible(tmp_path):
    cfg = suite_cfg(console={"enabled": False, "path": str(_built_console(tmp_path))})
    con = next(j for j in derive(cfg)[0] if j.id == "console")
    assert not con.enabled and "disabled in config" in con.enabled_reason


def test_console_dev_backoff_seconds_overrides_the_default_cap(tmp_path):
    """Opt-in dev knob: a checkout under active iteration gets restarted by hand far more often than
    the supervisor's normal 10-minute crash-backoff cap was ever sized for."""
    cfg = suite_cfg(console={"path": str(_built_console(tmp_path)), "dev_backoff_seconds": 20})
    con = next(j for j in derive(cfg)[0] if j.id == "console")
    assert con.backoff_cap_seconds == 20


def test_console_backoff_cap_is_unset_by_default(tmp_path):
    """Unset means the supervisor's own default cap -- every other job's behavior, untouched."""
    cfg = suite_cfg(console={"path": str(_built_console(tmp_path))})
    con = next(j for j in derive(cfg)[0] if j.id == "console")
    assert con.backoff_cap_seconds is None


def test_review_runs_two_passes_on_by_default():
    """Two passes because the modules do not finish together: the provisional one captures the 0DTE
    books complete with earnings still carrying overnight, the final one closes that session out the
    next morning. The narrative is only ever written against a final set."""
    by_id = {j.id: j for j in derive(suite_cfg())[0]}
    prov, final = by_id["review-provisional"], by_id["review-final"]
    assert prov.enabled and final.enabled
    assert (prov.at_et, final.at_et) == ("16:30", "10:15")
    assert "--final" in final.argv and "--final" not in prov.argv


def test_review_can_be_turned_off():
    cfg = suite_cfg()
    cfg["review"] = {"enabled": False}
    by_id = {j.id: j for j in derive(cfg)[0]}
    assert not by_id["review-provisional"].enabled
    assert "disabled in config (review)" in by_id["review-provisional"].enabled_reason


def test_the_narrative_is_off_by_default_and_tagged_ai():
    """It shells out to Claude Code, which the suite does not otherwise depend on — so it stays off
    until `claude` is on PATH and someone turns it on."""
    by_id = {j.id: j for j in derive(suite_cfg())[0]}
    job = by_id["review-narrative"]
    assert not job.enabled
    assert "review.narrative" in job.enabled_reason
    assert "ai" in job.tags


def test_morning_factpack_on_by_default_narrative_off_and_tagged_ai():
    """The pack is credential-free and read-only, so it defaults on like the review; the narrative
    shells out to Claude Code (and, unlike the EOD one, does web lookups), so it stays off until
    someone turns it on. Both are pre-open jobs with a deliberately tight catch-up — a morning pack
    caught up at 11:00 describes a market that already opened."""
    by_id = {j.id: j for j in derive(suite_cfg())[0]}
    pack, note = by_id["morning-factpack"], by_id["morning-narrative"]
    assert pack.enabled and pack.trading_days_only
    assert (pack.at_et, note.at_et) == ("08:30", "09:00")
    assert pack.catchup_minutes == 90
    assert not note.enabled
    assert "morning.narrative" in note.enabled_reason
    assert "ai" in note.tags
    assert "morning_narrative.py" in note.argv[1]


def test_morning_can_be_turned_off():
    cfg = suite_cfg()
    cfg["morning"] = {"enabled": False}
    by_id = {j.id: j for j in derive(cfg)[0]}
    assert not by_id["morning-factpack"].enabled
    assert "disabled in config (morning)" in by_id["morning-factpack"].enabled_reason


def test_manage_eval_off_by_default_and_runs_at_ten_on_trading_days_when_on():
    """It reads the real broker account every day, so it waits for the account owner to turn it on."""
    by_id = {j.id: j for j in derive(suite_cfg())[0]}
    assert not by_id["manage-eval"].enabled
    assert "disabled in config (manage)" in by_id["manage-eval"].enabled_reason
    cfg = suite_cfg()
    cfg["manage"] = {"enabled": True}
    job = {j.id: j for j in derive(cfg)[0]}["manage-eval"]
    assert job.enabled and job.trading_days_only
    assert job.at_et == "10:00"
    assert job.argv[-1] == "manage"


def test_manage_runs_once_more_on_sunday_evening_after_the_futures_open():
    """`manage-eval-sunday`: 18:15 ET on Sundays only (not a trading day, so no trading-day gate),
    the same `manage` verb, off with manage and off alone when `sunday_at` is null."""
    off = {j.id: j for j in derive(suite_cfg())[0]}["manage-eval-sunday"]
    assert not off.enabled and "disabled in config (manage)" in off.enabled_reason
    cfg = suite_cfg()
    cfg["manage"] = {"enabled": True}
    job = {j.id: j for j in derive(cfg)[0]}["manage-eval-sunday"]
    assert job.enabled and job.at_et == "18:15" and job.weekdays == (6,) and not job.trading_days_only
    assert job.argv[-1] == "manage" and "Sundays" in job.describe()
    assert jobspec.notifies_own_failure("manage-eval-sunday")
    # 2026-11-22 is a Sunday: due after 18:15, and never on the Saturday or Monday at that time.
    fire, _, patch = jobspec.should_start(job, {}, et(2026, 11, 22, 18, 20))
    assert fire and patch["last_fire_day"] == "2026-11-22"
    for day in (21, 23):
        fire, reason, _ = jobspec.should_start(job, {}, et(2026, 11, day, 18, 20))
        assert not fire and reason == "not one of its days"
    cfg["manage"] = {"enabled": True, "sunday_at": "19:00"}
    assert {j.id: j for j in derive(cfg)[0]}["manage-eval-sunday"].at_et == "19:00"
    cfg["manage"] = {"enabled": True, "sunday_at": None}
    alone = {j.id: j for j in derive(cfg)[0]}["manage-eval-sunday"]
    assert not alone.enabled and "sunday_at" in alone.enabled_reason


def test_weekdays_must_be_real_distinct_days():
    with pytest.raises(ValueError, match="weekdays"):
        jobspec.JobSpec(id="x", argv=("a",), kind=jobspec.KIND_DAILY, at_et="10:00", weekdays=(7,))
    with pytest.raises(ValueError, match="weekdays"):
        jobspec.JobSpec(id="x", argv=("a",), kind=jobspec.KIND_DAILY, at_et="10:00", weekdays=(6, 6))


def test_the_time_spread_scan_follows_manage_and_has_its_own_switch():
    """On whenever manage is, at 10:30 ET on trading days, running the `time-spreads` verb; off with
    manage, and off alone by `manage.time_spreads.enabled`."""
    cfg = suite_cfg()
    cfg["manage"] = {"enabled": False}
    off = {j.id: j for j in derive(cfg)[0]}["manage-time-spreads"]
    assert not off.enabled and "manage.time_spreads" in off.enabled_reason
    cfg["manage"] = {"enabled": True}
    job = {j.id: j for j in derive(cfg)[0]}["manage-time-spreads"]
    assert job.enabled and job.trading_days_only and job.at_et == "10:30"
    assert job.argv[-1] == "time-spreads"
    cfg["manage"] = {"enabled": True, "time_spreads": {"enabled": False, "at": "11:00"}}
    alone = {j.id: j for j in derive(cfg)[0]}["manage-time-spreads"]
    assert not alone.enabled and alone.at_et == "11:00"


def test_manage_also_at_adds_one_time_to_the_one_job():
    """Each further time is a slot of `manage-eval`; one equal to `at` is not doubled, and no
    `manage-eval-HHMM` job exists."""
    cfg = suite_cfg()
    cfg["manage"] = {"enabled": True, "also_at": ["16:35", "12:30", "10:00"]}
    jobs = {j.id: j for j in derive(cfg)[0] if j.id.startswith("manage-eval")}
    assert sorted(jobs) == ["manage-eval", "manage-eval-sunday"]  # Sunday's is its own gate, not a slot
    job = jobs["manage-eval"]
    assert job.times_et == ("10:00", "12:30", "16:35") and job.at_et == "10:00"
    assert job.trading_days_only and job.enabled and job.argv[-1] == "manage"
    # The first run keeps the full-run catch-up, the further ones the refresh's.
    assert job.slot_catchup_minutes == (300, 60, 60)
    assert jobspec.notifies_own_failure("manage-eval")
    assert not jobspec.notifies_own_failure("manage-eval-1230")
    cfg["manage"]["enabled"] = False
    assert not {j.id: j for j in derive(cfg)[0]}["manage-eval"].enabled


def test_a_merged_job_derives_once_with_its_times_and_the_old_ids_are_gone():
    cfg = suite_cfg()
    cfg["manage"] = {"enabled": True, "also_at": ["13:00"]}
    cfg["market_report"] = {"universe": True, "screener_greeks": True}
    by_id = {j.id: j for j in derive(cfg)[0]}
    expected = {
        "manage-eval": ("10:00", "13:00"),
        "report-screener-measure": ("11:30", "14:30"),
        "report-skate-quotes": ("12:00", "15:05"),
        "universe-measure": ("11:00", "14:00"),
        "market-files": ("07:45", "18:45"),
        "technicals-earnings-calendar": ("19:10", "23:40"),
    }
    for job_id, times in expected.items():
        assert by_id[job_id].times_et == times and by_id[job_id].at_et == times[0], job_id
    old = (
        "manage-eval-1300",
        "report-screener-measure-1",
        "report-screener-measure-2",
        "report-skate-quotes-1",
        "report-skate-quotes-2",
        "universe-measure-1",
        "universe-measure-2",
        "market-files-retry",
        "technicals-earnings-calendar-late",
    )
    assert not set(old) & set(by_id)
    # Per-slot catch-up survives the merge: the evening fetch is long, the morning retry short.
    assert by_id["market-files"].slot_catchup_minutes == (40, 600)
    assert by_id["universe-measure"].slot_catchup_minutes == (90, 60)
    assert by_id["technicals-earnings-calendar"].slot_catchup_minutes == (240, 120)


def test_times_are_validated():
    base = dict(id="j", argv=("py",), kind=jobspec.KIND_DAILY)
    with pytest.raises(ValueError):
        JobSpec(**base, times_et=("11:00", "10:00"))
    with pytest.raises(ValueError):
        JobSpec(**base, times_et=("10:00", "10:00"))
    with pytest.raises(ValueError):
        JobSpec(**base, at_et="09:00", times_et=("10:00", "11:00"))
    with pytest.raises(ValueError):
        JobSpec(**base, times_et=("10:00", "11:00"), slot_catchup_minutes=(5,))
    with pytest.raises(ValueError):
        JobSpec(id="j", argv=("py",), kind=jobspec.KIND_INTERVAL, interval_seconds=60, times_et=("10:00",))


# --------------------------------------------------------------------------- a daily job at several times
def slotted(**kw):
    base = dict(
        id="m",
        argv=("py", "x"),
        kind=jobspec.KIND_DAILY,
        times_et=("10:00", "12:30", "16:35"),
        slot_catchup_minutes=(300, 60, 60),
        catchup_minutes=300,
    )
    base.update(kw)
    return JobSpec(**base)


def test_the_slot_that_matters_is_the_latest_time_already_passed():
    spec = slotted()
    assert spec.at_et == "10:00"
    fire, reason, _ = jobspec.should_start(spec, {}, et(2026, 8, 10, 9, 59))
    assert not fire and "before 10:00" in reason
    fire, _, patch = jobspec.should_start(spec, {}, et(2026, 8, 10, 10, 0))
    assert fire and patch["last_fire_day"] == "2026-08-10@10:00"
    # The first slot stamped, nothing more until the next one.
    state = dict(patch)
    assert not jobspec.should_start(spec, state, et(2026, 8, 10, 12, 29))[0]
    fire, _, patch = jobspec.should_start(spec, state, et(2026, 8, 10, 12, 30))
    assert fire and patch["last_fire_day"] == "2026-08-10@12:30"
    # And the next day starts over.
    assert jobspec.should_start(spec, state, et(2026, 8, 11, 10, 0))[0]


def test_each_slot_has_its_own_catch_up():
    spec = slotted()
    # 10:00 keeps 300 minutes -- but it ends at the next slot, 12:30, whichever is sooner.
    assert jobspec.should_start(spec, {}, et(2026, 8, 10, 12, 29))[0]
    # 12:30 + 60: still inside at 13:30, missed at 13:31.
    state = {"last_fire_day": "2026-08-10@10:00"}
    assert jobspec.should_start(spec, state, et(2026, 8, 10, 13, 30))[0]
    fire, reason, _ = jobspec.should_start(spec, state, et(2026, 8, 10, 13, 31))
    assert not fire and "missed (12:30 + 60m" in reason


def test_a_slot_with_a_long_catch_up_still_ends_at_the_next_slot():
    spec = slotted(times_et=("10:00", "10:30"), slot_catchup_minutes=(300, 60))
    # 10:20 is inside 10:00's window, so the late run is the 10:00 one.
    fire, _, patch = jobspec.should_start(spec, {}, et(2026, 8, 10, 10, 20))
    assert fire and patch["last_fire_day"] == "2026-08-10@10:00"


def test_a_newer_slot_overtakes_a_missed_one():
    spec = slotted()
    # The machine wakes at 12:45: 10:00 never ran and is not run late; 12:30 is the slot.
    fire, _, patch = jobspec.should_start(spec, {}, et(2026, 8, 10, 12, 45))
    assert fire and patch["last_fire_day"] == "2026-08-10@12:30" and patch["missed"] is None
    # Past the 12:30 window (14:00) the slot is stamped missed, and 16:35 is still ahead.
    now = et(2026, 8, 10, 14, 0)
    fire, reason, patch = jobspec.should_start(spec, {}, now)
    assert not fire and "missed" in reason
    assert patch == {"last_fire_day": "2026-08-10@12:30", "missed": now.isoformat()}
    assert not jobspec.should_start(spec, patch, et(2026, 8, 10, 15, 0))[0]  # stamped, not re-judged
    fire, _, patch2 = jobspec.should_start(spec, patch, et(2026, 8, 10, 16, 35))
    assert fire and patch2["missed"] is None


def test_a_stamp_from_before_the_job_had_several_times_does_not_run_today_again():
    spec = slotted()
    started = et(2026, 8, 10, 10, 1).astimezone(ZoneInfo("UTC")).isoformat()
    state = {"last_fire_day": "2026-08-10", "last_start": started}
    assert not jobspec.should_start(spec, state, et(2026, 8, 10, 10, 40))[0]
    assert jobspec.should_start(spec, state, et(2026, 8, 10, 12, 30))[0]  # the later slots still come
    assert not jobspec.should_start(spec, {"last_fire_day": "2026-08-10"}, et(2026, 8, 10, 16, 40))[0]


def test_describe_lists_every_time():
    assert slotted().describe() == "daily 10:00, 12:30, 16:35 ET"
    assert daily_spec().describe() == "daily 15:45 ET"


def test_manage_marks_runs_each_minute_in_the_session_with_manage_and_can_be_turned_off_alone():
    """The minute re-mark between full runs: no broker call, so it follows manage's switch."""
    assert not {j.id: j for j in derive(suite_cfg())[0]}["manage-marks"].enabled
    cfg = suite_cfg()
    cfg["manage"] = {"enabled": True}
    job = {j.id: j for j in derive(cfg)[0]}["manage-marks"]
    assert job.enabled and job.trading_days_only and job.kind == jobspec.KIND_INTERVAL
    # From the open (2026-11-04): its first minute takes the day's first snapshot (managerefresh).
    assert (job.interval_seconds, job.window_start, job.window_end) == (60, "09:36", "16:10")
    assert job.argv[-1] == "manage-marks"
    cfg["manage"]["marks"] = {"enabled": False}
    assert not {j.id: j for j in derive(cfg)[0]}["manage-marks"].enabled
    cfg["manage"]["marks"] = {"interval_seconds": 5}
    assert {j.id: j for j in derive(cfg)[0]}["manage-marks"].interval_seconds == 30, "never under 30 s"


def test_every_derived_run_py_job_actually_parses():
    """The guard that was missing: a derived argv the CLI's parser rejects.

    `review-provisional`/`review-final` passed `--final`/`--provisional`, which the parser had never
    been taught, so both jobs exited 2 at argparse every single day and no fact set was built. The
    job table looked perfectly healthy — enabled, on schedule, firing — because nothing checked that
    the command it fires is a command the CLI accepts.
    """
    import contextlib
    import io

    from cherrypick import cli

    cfg = suite_cfg()
    cfg["review"] = {"narrative": True}
    parser = cli.build_parser()

    offenders = []
    for job in derive(cfg)[0]:
        argv = list(job.argv)
        # ONLY this package's own launcher. The console job also runs a `run.py` -- its own, with a
        # completely different command set -- and a module's argv belongs to that module.
        if argv[1:2] != ["run.py"]:
            continue
        with contextlib.redirect_stderr(io.StringIO()):
            try:
                parser.parse_args(argv[2:])
            except SystemExit:
                offenders.append(f"{job.id}: {' '.join(argv[2:])}")
    assert not offenders, f"derived argv the CLI would reject at the parser: {offenders}"


def test_the_scheduled_scripts_resolve_to_files_that_exist():
    """`scripts/` sits at the repo root, two levels above the launcher. A path that points at a
    directory which has never existed spawns nothing and reports success — which is exactly how the
    narrative's broken path went unnoticed."""
    import os

    from cherrypick.orchestrator.jobspec import _morning_narrative_script, _narrative_script

    launcher = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "run.py")
    assert os.path.exists(_narrative_script(launcher))
    assert os.path.exists(_morning_narrative_script(launcher))


def test_the_narrative_runs_after_the_final_pass_never_with_it():
    """It must only ever see a finalised session: a note written against numbers that will still
    move records something that never happened."""
    cfg = suite_cfg()
    cfg["review"] = {"narrative": True}
    by_id = {j.id: j for j in derive(cfg)[0]}
    assert by_id["review-narrative"].enabled
    assert by_id["review-narrative"].at_et > by_id["review-final"].at_et
    assert by_id["review-narrative"].trading_days_only


def test_the_dolt_pull_lands_before_the_forward_scan_reads_it():
    """An ordering invariant, not a scheduling preference.

    The earnings module's 06:30 ET pre-market forward scan reads the Dolt earnings calendar to decide
    which names are even eligible that night, and bounds the entry universe from what it measures. A
    pull that lands at or after 06:30 means the scan walked YESTERDAY's calendar -- the same silent
    staleness this job exists to prevent, one day smaller instead of five weeks. Both sat at 06:30
    for a day, which also had them contending for Dolt while the clones were being rewritten.

    Pinned because nothing else can see it: both jobs succeed, the scan reports a clean pass, and the
    only symptom is a forward scan quietly measuring a stale universe.
    """
    jobs, errors = derive(suite_cfg())
    assert errors == {}
    pull = {j.id: j for j in jobs}["earnings-dolt-pull"]

    # The scan's own time, as the earnings module defaults it (symbol_watch.at, "06:30").
    scan_minutes = 6 * 60 + 30
    hour, minute = (int(x) for x in pull.at_et.split(":"))
    assert hour * 60 + minute < scan_minutes, (
        f"the pull runs at {pull.at_et} ET, at or after the 06:30 forward scan that reads it -- "
        "the scan would walk the previous day's calendar"
    )


# --------------------------------------------------------------------------- regime cuts (2026-09-19)
def _with_regime_cuts(cfg, module, at="16:40"):
    cfg["modules"][module]["paper"]["regime_cuts_at"] = at
    cfg["modules"][module]["paper"]["regime_cuts_argv"] = [
        "-m",
        f"cherrypick.{module}.regime_cuts",
        "--write",
    ]
    return cfg


def test_regime_cuts_job_is_derived_from_the_module_own_declaration():
    """Shown to fail with the declaration removed from the fixture: the job exists only because the
    module's paper block names a time and an argv, so a third module is covered the moment it
    declares them and one without a regime substrate never grows a job."""
    cfg = _with_regime_cuts(_with_regime_cuts(suite_cfg(), "flies"), "meic", at="16:45")
    jobs, errors = derive(cfg)
    assert errors == {}
    by_id = {j.id: j for j in jobs}
    flies = by_id["flies-regime-cuts"]
    assert flies.argv == ("pythonw", "-m", "cherrypick.flies.regime_cuts", "--write")
    assert flies.kind == jobspec.KIND_DAILY and flies.at_et == "16:40" and flies.trading_days_only
    assert flies.catchup_minutes == jobspec.CATCHUP_MINUTES["regime-cuts"]
    assert flies.cwd.endswith("flies")
    assert by_id["meic-regime-cuts"].at_et == "16:45"


def test_trade_report_job_is_derived_from_the_module_own_declaration():
    """The nightly trade-analysis report (meic first): a job only where the paper block names a time and
    an argv. Shown to fail before the jobspec change."""
    cfg = suite_cfg()
    cfg["modules"]["meic"]["paper"]["trade_report_at"] = "16:50"
    cfg["modules"]["meic"]["paper"]["trade_report_argv"] = [
        "-m",
        "cherrypick.meic.trade_report",
        "--write",
        "--both",
    ]
    jobs, errors = derive(cfg)
    assert errors == {}
    job = {j.id: j for j in jobs}["meic-trade-report"]
    assert job.argv == ("pythonw", "-m", "cherrypick.meic.trade_report", "--write", "--both")
    assert job.kind == jobspec.KIND_DAILY and job.at_et == "16:50" and job.trading_days_only
    assert job.catchup_minutes == jobspec.CATCHUP_MINUTES["trade-report"]
    assert not [j.id for j in derive(suite_cfg())[0] if j.id.endswith("-trade-report")]


def test_the_shipped_example_derives_the_earnings_trade_report_job():
    """The shipped example declares earnings' trade-analysis report; the generic derivation builds it."""
    import json
    from pathlib import Path

    example = json.loads(
        (Path(__file__).resolve().parents[1] / "config.example.json").read_text(encoding="utf-8")
    )
    cfg = suite_cfg()
    paper = example["modules"]["earnings"]["paper"]
    for key in ("trade_report_at", "trade_report_argv"):
        cfg["modules"]["earnings"]["paper"][key] = paper[key]
    jobs, errors = derive(cfg)
    assert errors == {}
    job = {j.id: j for j in jobs}["earnings-trade-report"]
    assert job.argv == ("pythonw", "-m", "cherrypick.earnings.trade_report", "--write")
    assert job.at_et == "16:50" and job.trading_days_only


def test_regime_cuts_job_is_absent_when_a_module_does_not_declare_it():
    jobs, _ = derive(suite_cfg())
    assert not [j.id for j in jobs if j.id.endswith("-regime-cuts")]
    # a time without an argv is not a declaration either
    cfg = suite_cfg()
    cfg["modules"]["flies"]["paper"]["regime_cuts_at"] = "16:40"
    jobs, _ = derive(cfg)
    assert "flies-regime-cuts" not in {j.id for j in jobs}


def _with_selector_fit(cfg, module="flies", at="16:45"):
    cfg["modules"][module]["paper"]["selector_fit_at"] = at
    cfg["modules"][module]["paper"]["selector_fit_argv"] = [
        "-m",
        "cherrypick.flies.cli",
        "selector-fit",
        "--write",
    ]
    return cfg


def test_selector_fit_job_is_derived_from_the_module_own_declaration():
    """The job exists only because flies' paper block names a time and an argv -- shown to fail
    with the declaration removed. Trading days only, after the 16:40 cuts, and it catches up no
    later than midnight, because past it the scheduler would read a new day's job."""
    jobs, errors = derive(_with_selector_fit(suite_cfg()))
    assert errors == {}
    job = {j.id: j for j in jobs}["flies-selector-fit"]
    assert job.argv == ("pythonw", "-m", "cherrypick.flies.cli", "selector-fit", "--write")
    assert job.kind == jobspec.KIND_DAILY and job.at_et == "16:45" and job.trading_days_only
    assert job.cwd.endswith("flies")
    h, m = (int(x) for x in job.at_et.split(":"))
    assert h * 60 + m + job.catchup_minutes <= 24 * 60, "a catch-up past midnight is a different day's job"


def test_selector_fit_job_is_absent_without_both_keys():
    assert "flies-selector-fit" not in {j.id for j in derive(suite_cfg())[0]}
    cfg = suite_cfg()
    cfg["modules"]["flies"]["paper"]["selector_fit_at"] = "16:45"
    assert "flies-selector-fit" not in {j.id for j in derive(cfg)[0]}


def _with_fee_reconcile(cfg, module="flies", at="09:15"):
    cfg["modules"][module]["paper"]["fee_reconcile_at"] = at
    cfg["modules"][module]["paper"]["fee_reconcile_argv"] = [
        "-m",
        f"cherrypick.{module}.fee_reconcile",
        "--symbol",
        "SPX",
    ]
    return cfg


def test_fee_reconcile_job_runs_whether_or_not_live_trading_is_armed():
    """The reason this job exists at all. Reconciliation used to ride the live tick, which only ran
    under `--live`, sat behind the dead-man's switch, and stopped entirely once the loop disarmed --
    so a session traded on Tuesday was never confirmed against broker cash if Wednesday was never
    armed. Shown to fail before the job existed. Note there is no `enabled`/arming condition here,
    unlike the `flies-live` job derived above; that absence IS the fix."""
    cfg = _with_fee_reconcile(suite_cfg())
    jobs, errors = derive(cfg)
    assert errors == {}
    job = {j.id: j for j in jobs}["flies-fee-reconcile"]
    assert job.argv == ("pythonw", "-m", "cherrypick.flies.fee_reconcile", "--symbol", "SPX")
    assert job.kind == jobspec.KIND_DAILY and job.at_et == "09:15" and job.trading_days_only
    assert job.catchup_minutes == jobspec.CATCHUP_MINUTES["fee-reconcile"]
    assert job.enabled is True, "never gated on arming -- that was the defect"
    assert job.cwd.endswith("flies")


def test_fee_reconcile_is_declared_per_module_not_hardcoded_for_flies():
    """Config-driven rather than a flies special case, which is how bwb -- which carried the
    identical defect -- gets the identical fix by declaring two keys and nothing else."""
    cfg = _with_fee_reconcile(_with_fee_reconcile(suite_cfg()), "meic", at="09:20")
    jobs, errors = derive(cfg)
    assert errors == {}
    by_id = {j.id: j for j in jobs}
    assert by_id["meic-fee-reconcile"].at_et == "09:20"
    assert by_id["meic-fee-reconcile"].argv[1:3] == ("-m", "cherrypick.meic.fee_reconcile")
    assert by_id["flies-fee-reconcile"].at_et == "09:15"
    assert all(by_id[k].enabled is True for k in ("meic-fee-reconcile", "flies-fee-reconcile"))


def _shipped_ladder(**live):
    import json
    from pathlib import Path

    example = json.loads(
        (Path(__file__).resolve().parents[1] / "config.example.json").read_text(encoding="utf-8")
    )
    ladder = {**example["modules"]["ladder"], "enabled": True}
    ladder["live"] = {**ladder["live"], **live}
    cfg = suite_cfg()
    cfg["modules"]["ladder"] = ladder
    return cfg


def _ladder_live(cfg, now, armed):
    records = {"ladder": {"date": now.strftime("%Y-%m-%d")}} if armed else {}
    jobs, errors = derive(cfg, now=now, arm_records=records)
    assert errors == {}
    return {j.id: j for j in jobs}.get("ladder-live")


def test_the_shipped_ladder_config_derives_a_live_job_that_runs_only_while_armed():
    """#1495: the shipped example had no `live.task_name`, so someone who armed the ladder on a default
    config got an arm that succeeded and a loop that never ran. The job is derived, off until armed,
    and valid through the ladder's own 20:00 disarm pass (its default 17:00 would have dropped it
    first, leaving the resting buys uncancelled)."""
    cfg = _shipped_ladder()
    off = _ladder_live(cfg, et(2026, 11, 20, 10, 0), armed=False)
    assert off is not None and off.enabled is False and "not armed" in off.enabled_reason
    on = _ladder_live(cfg, et(2026, 11, 20, 10, 0), armed=True)
    assert on.enabled is True and on.kind == jobspec.KIND_INTERVAL and on.interval_seconds == 60
    assert on.argv == ("pythonw", "-m", "cherrypick.ladder.live_loop", "--once")
    assert _ladder_live(cfg, et(2026, 11, 20, 20, 0), armed=True).enabled is True  # the 20:00 pass
    assert _ladder_live(cfg, et(2026, 11, 20, 20, 31), armed=True).enabled is False  # past the grace


def test_the_two_shipped_ladder_examples_agree_on_the_disarm_time():
    """The job stays valid until the suite config's `disarm_time` plus its grace, and the ladder's own
    20:00 pass is `live.disarm_at` in its config: two files holding one time. If the job's ended
    first, the pass that cancels the resting buys would never run."""
    import json
    from pathlib import Path

    packages = Path(__file__).resolve().parents[2]
    suite = json.loads((packages / "orchestrator" / "config.example.json").read_text(encoding="utf-8"))
    ladder = json.loads((packages / "ladder" / "config.example.json").read_text(encoding="utf-8"))
    assert suite["modules"]["ladder"]["live"]["disarm_time"] == ladder["live"]["disarm_at"] == "20:00"


def test_a_ladder_live_block_without_a_task_name_derives_no_job():
    cfg = _shipped_ladder()
    del cfg["modules"]["ladder"]["live"]["task_name"]
    assert _ladder_live(cfg, et(2026, 11, 20, 10, 0), armed=True) is None


def test_every_module_with_a_live_ledger_declares_the_reconcile_job():
    """Driven off the shipped example rather than a hand-kept list: every module that declares a
    `live` block places live orders, and reconciliation must not depend on it being armed -- a
    live path whose cash is never confirmed against the broker is the defect this guards. It read
    a hand-kept ("flies", "bwb") until 2026-10-15, which is how meic's live loop shipped without
    the job; shown to fail on meic with its keys removed from the example."""
    import json
    from pathlib import Path

    example = json.loads(
        (Path(__file__).resolve().parents[1] / "config.example.json").read_text(encoding="utf-8")
    )
    # A live block with no `task_name` derives no live job and is notification wiring only: no loop
    # for a reconcile to follow. The ladder has a `task_name` but is the one module whose live tick
    # refines fees itself (its live ledger takes the broker's fee rows), so it declares no reconcile.
    live_modules = sorted(
        name
        for name, mod in example["modules"].items()
        if (mod.get("live") or {}).get("task_name") and name not in ("earnings", "ladder")
    )
    # Earnings is excused only while it sends no order, so it has no cash to confirm.
    tick = Path(__file__).resolve().parents[2] / "earnings/src/cherrypick/earnings/live_tick.py"
    assert "live_gates=lambda: [SENDS_NOTHING]" in tick.read_text(encoding="utf-8")
    assert {"flies", "bwb", "meic"} <= set(live_modules), live_modules
    for module in live_modules:
        paper = example["modules"][module]["paper"]
        assert paper.get("fee_reconcile_at"), f"{module} declares no fee_reconcile_at"
        argv = paper.get("fee_reconcile_argv") or []
        assert argv[:2] == ["-m", f"cherrypick.{module}.fee_reconcile"], argv
    cfg = suite_cfg()
    cfg["modules"]["meic"]["paper"].update(
        {k: example["modules"]["meic"]["paper"][k] for k in ("fee_reconcile_at", "fee_reconcile_argv")}
    )
    job = {j.id: j for j in derive(cfg)[0]}["meic-fee-reconcile"]
    assert job.argv == ("pythonw", "-m", "cherrypick.meic.fee_reconcile", "--apply")
    assert job.enabled is True and job.trading_days_only


def test_fee_reconcile_job_is_absent_when_a_module_does_not_declare_it():
    jobs, _ = derive(suite_cfg())
    assert not [j.id for j in jobs if j.id.endswith("-fee-reconcile")]
    cfg = suite_cfg()
    cfg["modules"]["flies"]["paper"]["fee_reconcile_at"] = "09:15"
    jobs, _ = derive(cfg)
    assert "flies-fee-reconcile" not in {j.id for j in jobs}


# --------------------------------------------------------------------------- vendor collector (2026-09-27)
def test_vendor_collector_jobs_are_off_until_a_login_is_stored():
    """Each job signs in to a third-party site; on by default they would fail every morning on a
    fresh box and notify about a login nobody has stored."""
    jobs, _ = derive(suite_cfg())
    by_id = {j.id: j for j in jobs}
    for job_id in ("report-edition", "report-edition-retry", "report-charts", "report-session-alert"):
        assert not by_id[job_id].enabled
        assert "market_report.collector" in by_id[job_id].enabled_reason


def test_vendor_collector_runs_after_publication_and_after_the_close():
    """The edition is published ~06:00-06:20 ET; a fetch before 06:30 finds yesterday's at the top
    and saves nothing. The chart data runs 20 minutes behind, so a capture before 16:20 files the
    previous session under today's panel."""
    cfg = suite_cfg()
    cfg["market_report"] = {
        "collector": True,
        "vendor_dashboard_url": "https://example.invalid/dashboard",
        "vendor_edition_title": "Example Report",
    }
    jobs, errors = derive(cfg)
    assert errors == {}
    by_id = {j.id: j for j in jobs}

    def minutes(job_id):
        h, m = (int(x) for x in by_id[job_id].at_et.split(":"))
        return h * 60 + m

    assert all(by_id[j].enabled and by_id[j].trading_days_only for j in ("report-edition", "report-charts"))
    assert minutes("report-edition") >= 6 * 60 + 30
    assert minutes("report-edition-retry") > minutes("report-edition")
    assert minutes("report-charts") >= 16 * 60 + 20
    assert by_id["report-edition"].argv[-1] == "edition"
    assert by_id["report-charts"].argv[-1] == "charts"
    alert = by_id["report-session-alert"]
    assert alert.enabled and alert.argv[-1] == "session-alert"
    assert not alert.trading_days_only  # an outage that starts Friday evening still reminds on Saturday
    assert alert.interval_seconds <= 15 * 60  # it bounds how late an hourly reminder can be


def test_the_collector_never_runs_without_its_generic_vendor_keys():
    """Nothing that names the vendor is in the code, so switched on without its address or its
    report's title the collector has nothing to run against: no job fires, and the reason says
    which key is missing."""
    for missing in ("vendor_dashboard_url", "vendor_edition_title"):
        cfg = suite_cfg()
        cfg["market_report"] = {
            "collector": True,
            "vendor_dashboard_url": "https://example.invalid/dashboard",
            "vendor_edition_title": "Example Report",
        }
        cfg["market_report"][missing] = "  "
        by_id = {j.id: j for j in derive(cfg)[0]}
        for job_id in ("report-edition", "report-edition-retry", "report-charts"):
            assert by_id[job_id].enabled is False, job_id
            assert missing in by_id[job_id].enabled_reason


def test_the_security_list_runs_after_its_files_and_before_its_first_reader():
    """It reads the symbol directory the market-files run lands; the IV-rank fetch, the screener
    greeks plan and the earnings calendar read the list it names current."""
    by_id = {j.id: j for j in derive(suite_cfg())[0]}

    def minutes(at):
        h, m = (int(x) for x in at.split(":"))
        return h * 60 + m

    job = by_id["technicals-securities"]
    assert job.argv[-1] == "securities" and job.trading_days_only
    assert minutes(job.at_et) > minutes(by_id["market-files"].at_et)
    for reader in ("technicals-iv-rank", "report-screener-greeks", "technicals-earnings-calendar"):
        assert minutes(job.at_et) < minutes(by_id[reader].at_et), reader


def test_the_stage_lists_follow_the_landing_and_only_an_opted_in_job_writes_them_to_the_broker():
    """They read the close the morning landing adds; mirroring them to tastytrade runs on a schedule
    only when `technicals.stage_watchlists` is on, so by default no enabled job runs the sync script."""
    jobs = derive(suite_cfg())[0]
    by_id = {j.id: j for j in jobs}

    def minutes(at):
        h, m = (int(x) for x in at.split(":"))
        return h * 60 + m

    job = by_id["technicals-stage-lists"]
    assert job.argv[-1] == "stage-lists" and job.trading_days_only
    assert minutes(job.at_et) > minutes(by_id["technicals-land"].at_et)
    assert not any(j.enabled and "sync_stage_watchlists" in " ".join(map(str, j.argv)) for j in jobs)


def test_the_liquidity_verdict_runs_after_its_inputs_and_before_its_readers():
    """It judges from tonight's IV-rank fetch (weekly expiries), and the 19:00 screener greeks run
    skips by it; out of that order, every reader would act on yesterday's verdict."""
    cfg = suite_cfg()
    by_id = {j.id: j for j in derive(cfg)[0]}

    def minutes(at):
        h, m = (int(x) for x in at.split(":"))
        return h * 60 + m

    job = by_id["technicals-liquidity"]
    assert job.argv[-1] == "liquidity" and job.trading_days_only
    assert minutes(job.at_et) > minutes(by_id["technicals-iv-rank"].at_et)
    assert minutes(job.at_et) < minutes(by_id["report-screener-greeks"].at_et)


def test_screener_greeks_is_its_own_switch_and_runs_after_the_chart_capture():
    """It reads the shared broker credential, so it is off until switched on, even with the
    collector on; and it records the lists the chart capture saves, so it runs after it."""
    cfg = suite_cfg()
    cfg["market_report"] = {
        "collector": True,
        "vendor_dashboard_url": "https://example.invalid/dashboard",
        "vendor_edition_title": "Example Report",
    }
    by_id = {j.id: j for j in derive(cfg)[0]}
    assert not by_id["report-screener-greeks"].enabled
    assert "market_report.screener_greeks" in by_id["report-screener-greeks"].enabled_reason
    cfg["market_report"]["screener_greeks"] = True
    by_id = {j.id: j for j in derive(cfg)[0]}
    job = by_id["report-screener-greeks"]
    assert job.enabled and job.trading_days_only
    assert job.argv[-1].endswith("fetch_screener_greeks.py")

    def minutes(at):
        h, m = (int(x) for x in at.split(":"))
        return h * 60 + m

    assert minutes(job.at_et) >= minutes(by_id["report-charts"].at_et) + 60
    # The spread readings: regular hours, inside the measuring window, never on top of the
    # universe builder's own readings.
    m = by_id["report-screener-measure"]
    assert m.enabled and m.trading_days_only and m.argv[-1] == "measure"
    for at in m.times_et:
        assert 10 * 60 <= minutes(at) <= 15 * 60 + 30
        assert at not in by_id["universe-measure"].times_et
    # The late slot: after the evening one, with --final, and its catch-up ends before midnight ET,
    # when the script's 'today' would become tomorrow.
    late = by_id["report-screener-greeks-late"]
    assert late.enabled and late.trading_days_only and late.argv[-1] == "--final"
    assert minutes(late.at_et) > minutes(job.at_et)
    assert minutes(late.at_et) + late.catchup_minutes < 24 * 60
    assert "report-screener-greeks-late" not in jobspec.RETRY_ON_FAILURE


def test_screener_rows_runs_follow_the_collector():
    """With the collector off no vendor list is saved, so the two runs over its rows stop (the late
    one would fail every night); the modes over our own lists keep running."""
    cfg = suite_cfg()
    cfg["market_report"] = {"collector": False, "screener_greeks": True}
    by_id = {j.id: j for j in derive(cfg)[0]}
    for job_id in ("report-screener-greeks", "report-screener-greeks-late"):
        assert not by_id[job_id].enabled
        assert "market_report.collector" in by_id[job_id].enabled_reason
    for job_id in ("report-screener-measure", "report-earnings-strikes", "report-income-chains"):
        assert by_id[job_id].enabled


def test_scoring_the_vendor_screens_follows_the_collector():
    """score-screeners reads only the vendor's saved lists and the chain recorded around them, so
    with the collector off it never has a new session (none after 2026-10-23); the jobs over our
    own lists and stages keep running."""
    cfg = suite_cfg()
    cfg["market_report"] = {"collector": False, "screener_greeks": True}
    by_id = {j.id: j for j in derive(cfg)[0]}
    job = by_id["technicals-screeners"]
    assert not job.enabled and "market_report.collector" in job.enabled_reason
    for job_id in (
        "technicals-stage-lists",
        "technicals-securities",
        "technicals-income-lists",
        "technicals-report",
    ):
        assert by_id[job_id].enabled, job_id
    cfg["market_report"] = {
        "collector": True,
        "vendor_dashboard_url": "https://example.invalid/dashboard",
        "vendor_edition_title": "Example Report",
    }
    assert {j.id: j for j in derive(cfg)[0]}["technicals-screeners"].enabled


# --------------------------------------------------------------------------- stock universe (2026-09-27)
UNIVERSE_JOBS = ("universe-measure", "universe-daily")


def test_universe_jobs_are_off_until_switched_on():
    jobs, _ = derive(suite_cfg())
    by_id = {j.id: j for j in jobs}
    for job_id in UNIVERSE_JOBS:
        assert not by_id[job_id].enabled
        assert "market_report.universe" in by_id[job_id].enabled_reason


def test_universe_measurements_sit_inside_regular_hours_and_the_harvest_after_the_charts():
    """A measurement outside 10:00-15:30 ET is refused by the script, so a slot out there is a job
    that runs every day and records nothing. The harvest reads the day's editions and feed, so it
    runs after the vendor's evening chart capture."""
    cfg = suite_cfg()
    cfg["market_report"] = {"universe": True}
    jobs, errors = derive(cfg)
    assert errors == {}
    by_id = {j.id: j for j in jobs}

    def minutes(job_id):
        h, m = (int(x) for x in by_id[job_id].at_et.split(":"))
        return h * 60 + m

    assert all(by_id[j].enabled and by_id[j].trading_days_only for j in UNIVERSE_JOBS)
    measure = by_id["universe-measure"]
    assert measure.argv[-1] == "measure" and len(measure.times_et) == 2
    for at, catchup in zip(measure.times_et, measure.slot_catchup_minutes, strict=True):
        h, m = (int(x) for x in at.split(":"))
        assert 10 * 60 <= h * 60 + m and h * 60 + m + catchup <= 15 * 60 + 30
    assert minutes("universe-daily") > minutes("report-charts")
    assert by_id["universe-daily"].argv[-1] == "daily"


def test_the_watchlist_sync_needs_its_own_switch():
    """The one scheduled write to the broker account: switching the universe on must not also
    switch this on."""
    cfg = suite_cfg()
    cfg["market_report"] = {"universe": True}
    by_id = {j.id: j for j in derive(cfg)[0]}
    assert not by_id["universe-watchlist"].enabled
    assert "market_report.universe_watchlist" in by_id["universe-watchlist"].enabled_reason

    cfg["market_report"] = {"universe_watchlist": True}
    assert not {j.id: j for j in derive(cfg)[0]}["universe-watchlist"].enabled


def test_the_watchlist_sync_runs_after_the_rebuild_and_applies():
    cfg = suite_cfg()
    cfg["market_report"] = {"universe": True, "universe_watchlist": True}
    by_id = {j.id: j for j in derive(cfg)[0]}
    job = by_id["universe-watchlist"]
    assert job.enabled and job.argv[-2:] == ("watchlist", "--apply")
    assert job.at_et > by_id["universe-daily"].at_et


# --------------------------------------------------------------------------- market files (2026-09-27)
def test_market_files_are_fetched_after_treasury_posts_and_retried_before_the_pack():
    """Treasury posts its curve by ~18:00 ET, so an evening fetch before that reads yesterday's; the
    retry exists to land a missed fetch before the 08:30 pack, so it must run before the pack and
    stop catching up once the pack has been built."""
    by_id = {j.id: j for j in derive(suite_cfg())[0]}

    def minutes(at):
        h, m = (int(x) for x in at.split(":"))
        return h * 60 + m

    files, pack = by_id["market-files"], by_id["morning-factpack"]
    assert files.enabled, "credential-free: on with the pack"
    retry_at, evening_at = files.times_et
    retry_catchup, evening_catchup = files.slot_catchup_minutes
    assert minutes(evening_at) >= 18 * 60 and evening_catchup == jobspec.CATCHUP_MINUTES["market-files"]
    assert minutes(retry_at) + retry_catchup <= minutes(pack.at_et)
    assert files.argv[-1] == "fetch" and files.trading_days_only


def test_market_files_follow_the_morning_switch():
    cfg = suite_cfg()
    cfg["morning"] = {"enabled": False}
    by_id = {j.id: j for j in derive(cfg)[0]}
    assert not by_id["market-files"].enabled


# --------------------------------------------------------------------------- technicals (2026-09-27)
def test_the_technicals_landing_follows_the_dolt_pull_and_needs_the_dolt_server():
    """It reads the local dolt sql-server, and the clones it reads are pulled at 05:30 -- a landing
    before the pull lands yesterday's data. Without Dolt set up it is off."""
    by_id = {j.id: j for j in derive(suite_cfg())[0]}
    land, pull = by_id["technicals-land"], by_id["earnings-dolt-pull"]

    def minutes(at):
        h, m = (int(x) for x in at.split(":"))
        return h * 60 + m

    assert minutes(land.at_et) > minutes(pull.at_et)
    assert land.argv[1:] == ("-m", "cherrypick.technicals", "land")
    cfg = suite_cfg()
    cfg["capabilities"]["dolt"] = False
    off = {j.id: j for j in derive(cfg)[0]}["technicals-land"]
    assert not off.enabled and "dolt" in off.enabled_reason


def test_technicals_keeps_the_dolt_server_with_the_earnings_module_off():
    """Until 2026-10-19 only an enabled module's `dolt_service` kept the server up, so switching
    earnings off took the server, the pull and every technicals job with it. Now technicals keeps
    the same server by earnings' declared service, with the same job id."""
    from cherrypick.orchestrator import config as cfgmod
    from cherrypick.orchestrator import proc

    cfg = suite_cfg()
    cfg["modules"]["earnings"]["enabled"] = False
    by_id = {j.id: j for j in derive(cfg)[0]}
    assert "earnings-entry" not in by_id
    for job_id in ("earnings-dolt", "earnings-dolt-pull", "technicals-land", "technicals-earnings-calendar"):
        assert by_id[job_id].enabled, job_id
    assert set(cfgmod.dolt_hosts(cfg)) == {"earnings"} and proc.DOLT_DAEMON in proc.daemons(cfg)
    # With technicals off as well, nothing reads Dolt: no server, no pull.
    cfg["technicals"] = {"enabled": False}
    by_id = {j.id: j for j in derive(cfg)[0]}
    assert "earnings-dolt" not in by_id and not by_id["earnings-dolt-pull"].enabled
    assert cfgmod.dolt_hosts(cfg) == {} and proc.DOLT_DAEMON not in proc.daemons(cfg)


def test_the_income_lists_inputs_run_without_dolt():
    """The security list, the liquidity verdict, the IV-rank fetch and the dollar volume read no
    Dolt, so a machine without the clones still builds the lists' universe; the jobs that read Dolt
    are off there."""
    cfg = suite_cfg()
    cfg["capabilities"]["dolt"] = False
    by_id = {j.id: j for j in derive(cfg)[0]}
    for job_id in (
        "technicals-dollar-volume",
        "technicals-securities",
        "technicals-iv-rank",
        "technicals-liquidity",
    ):
        assert by_id[job_id].enabled, job_id
    for job_id in ("technicals-land", "technicals-earnings-calendar", "technicals-board"):
        assert not by_id[job_id].enabled, job_id
    assert "earnings-dolt" not in by_id and not by_id["earnings-dolt-pull"].enabled
    cfg["technicals"] = {"enabled": False}
    by_id = {j.id: j for j in derive(cfg)[0]}
    assert not by_id["technicals-securities"].enabled and not by_id["technicals-liquidity"].enabled


def test_the_dollar_volume_fetch_needs_no_dolt_and_runs_before_its_readers():
    """It reads the broker's candles, not Dolt, so it runs on a machine without the clones (the
    technicals jobs that read Dolt are off there); the security list and the liquidity verdict
    rank by the file it writes, so it runs before both."""
    by_id = {j.id: j for j in derive(suite_cfg())[0]}

    def minutes(at):
        h, m = (int(x) for x in at.split(":"))
        return h * 60 + m

    job = by_id["technicals-dollar-volume"]
    assert job.enabled and job.trading_days_only and job.argv[-1].endswith("fetch_dollar_volume.py")
    for reader in ("technicals-securities", "technicals-liquidity"):
        assert minutes(job.at_et) < minutes(by_id[reader].at_et), reader
    no_dolt = suite_cfg()
    no_dolt["capabilities"]["dolt"] = False
    off = {j.id: j for j in derive(no_dolt)[0]}
    assert off["technicals-dollar-volume"].enabled and not off["technicals-land"].enabled
    switched = suite_cfg(technicals={"dollar_volume": False})
    assert not {j.id: j for j in derive(switched)[0]}["technicals-dollar-volume"].enabled


def test_the_income_chains_are_their_own_switch_on_by_default():
    """Our own income lists and manage's candidates read them, and they need no vendor list, so they
    no longer wait on `screener_greeks` (off): on by default, off by `market_report.income`."""
    by_id = {j.id: j for j in derive(suite_cfg())[0]}
    assert by_id["report-income-chains"].enabled and not by_id["report-screener-greeks"].enabled
    off = {j.id: j for j in derive(suite_cfg(market_report={"income": False}))[0]}
    assert not off["report-income-chains"].enabled
    assert "market_report.income" in off["report-income-chains"].enabled_reason


def _refresh_job(**mr):
    return {j.id: j for j in derive(suite_cfg(market_report=mr))[0]}["report-income-refresh"]


def test_the_income_refresh_ships_off_and_runs_at_each_time_set():
    off = _refresh_job()
    assert not off.enabled and "income_refresh_at" in off.enabled_reason
    job = _refresh_job(income_refresh_at=["12:45", "10:45", "11:45", "13:45"])
    assert job.enabled and job.trading_days_only and job.argv[-1] == "income-refresh"
    assert job.times_et == ("10:45", "11:45", "12:45", "13:45")
    assert job.slot_catchup_minutes == (30, 30, 30, 30)
    assert jobspec.needs_network(job)
    one = _refresh_job(income_refresh_at=["11:45"])
    assert one.enabled and one.at_et == "11:45" and one.catchup_minutes == 30
    no_lists = _refresh_job(income=False, income_refresh_at=["11:45"])
    assert not no_lists.enabled and "market_report.income)" in no_lists.enabled_reason


def test_a_refresh_too_near_the_recorded_run_is_dropped():
    """It would put a newer list on the page than the recorded one, or run beside it."""
    times = ["09:59", "10:00", "14:14", "14:15", "14:45", "15:20"]
    assert _refresh_job(income_refresh_at=times).times_et == ("10:00", "14:14")
    assert _refresh_job(income_refresh_at=times, income_chains_at="12:00").at_et == "10:00"
    assert not _refresh_job(income_refresh_at=["14:30"]).enabled


def test_the_refresh_changes_neither_recorded_job():
    def recorded(**mr):
        by_id = {j.id: j for j in derive(suite_cfg(market_report=mr))[0]}
        return by_id["report-income-chains"], by_id["technicals-income-lists"]

    assert recorded() == recorded(income_refresh_at=["10:45", "13:45"])
    assert recorded()[0].at_et == "14:45" and recorded()[1].at_et == "15:10"


def test_our_income_lists_follow_the_chains_and_need_no_dolt():
    """They read the 14:45 income chains, so they run after them, where they run, Dolt or not."""
    by_id = {j.id: j for j in derive(suite_cfg())[0]}

    def minutes(at):
        h, m = (int(x) for x in at.split(":"))
        return h * 60 + m

    job = by_id["technicals-income-lists"]
    assert job.enabled and job.argv[-1] == "income-lists" and job.trading_days_only
    assert minutes(job.at_et) > minutes(by_id["report-income-chains"].at_et)
    no_dolt = suite_cfg()
    no_dolt["capabilities"]["dolt"] = False
    assert {j.id: j for j in derive(no_dolt)[0]}["technicals-income-lists"].enabled
    no_chains = {j.id: j for j in derive(suite_cfg(market_report={"income": False}))[0]}
    assert not no_chains["technicals-income-lists"].enabled
    # Their exit plans are looked for from the same minute, and go off with them.
    plans = by_id["manage-exit-plans"]
    assert plans.enabled and plans.argv[-1] == "exit-plans" and plans.window_start == job.at_et
    assert not no_chains["manage-exit-plans"].enabled


def test_the_dividend_fetch_is_a_script_on_by_default():
    by_id = {j.id: j for j in derive(suite_cfg())[0]}
    job = by_id["technicals-dividends"]
    assert job.enabled and job.argv[-1].endswith("fetch_dividends.py")
    cfg = suite_cfg()
    cfg["technicals"] = {"dividends": False}
    assert not {j.id: j for j in derive(cfg)[0]}["technicals-dividends"].enabled


def test_the_index_bar_fetch_runs_before_the_landing_that_reads_it():
    by_id = {j.id: j for j in derive(suite_cfg())[0]}
    job = by_id["technicals-index-bars"]
    assert job.enabled and job.argv[-1].endswith("fetch_index_bars.py")
    assert job.at_et < by_id["technicals-land"].at_et, "the landing must find the previous session's bar"
    cfg = suite_cfg()
    cfg["technicals"] = {"index_bars": False}
    assert not {j.id: j for j in derive(cfg)[0]}["technicals-index-bars"].enabled


def test_the_vol_curve_bar_fetch_runs_after_the_indexes_final_prints_without_dolt():
    by_id = {j.id: j for j in derive(suite_cfg())[0]}
    job = by_id["vol-curve-bars"]
    assert job.enabled and job.argv[-1].endswith("fetch_vol_curve_bars.py")
    assert job.at_et >= "16:15" and job.trading_days_only
    no_dolt = suite_cfg()
    no_dolt["capabilities"]["dolt"] = False
    assert {j.id: j for j in derive(no_dolt)[0]}["vol-curve-bars"].enabled
    cfg = suite_cfg()
    cfg["technicals"] = {"vol_curve_bars": False}
    assert not {j.id: j for j in derive(cfg)[0]}["vol-curve-bars"].enabled


def test_the_profile_bar_fetch_runs_after_the_futures_close_without_dolt():
    by_id = {j.id: j for j in derive(suite_cfg())[0]}
    job = by_id["profile-bars"]
    assert job.enabled and job.argv[-1].endswith("fetch_profile_bars.py")
    # /ES and /NQ trade to 17:00 ET: earlier, the day's last futures bars would still be forming
    assert job.at_et >= "17:00" and job.trading_days_only
    assert job.at_et > by_id["futures-contracts"].at_et, "the contract map must be today's"
    no_dolt = suite_cfg()
    no_dolt["capabilities"]["dolt"] = False
    assert {j.id: j for j in derive(no_dolt)[0]}["profile-bars"].enabled
    cfg = suite_cfg()
    cfg["technicals"] = {"profile_bars": False}
    assert not {j.id: j for j in derive(cfg)[0]}["profile-bars"].enabled


def test_the_gold_bar_fetch_runs_after_glds_extended_hours_without_dolt():
    by_id = {j.id: j for j in derive(suite_cfg())[0]}
    job = by_id["gold-bars"]
    assert job.enabled and job.argv[-1].endswith("fetch_gold_bars.py")
    # GLD's extended hours run to 20:00 ET: earlier, the day's last hourly bars would still be forming
    assert job.at_et >= "20:00" and job.trading_days_only
    assert job.at_et > by_id["futures-contracts"].at_et, "the contract map must be today's"
    no_dolt = suite_cfg()
    no_dolt["capabilities"]["dolt"] = False
    assert {j.id: j for j in derive(no_dolt)[0]}["gold-bars"].enabled
    cfg = suite_cfg()
    cfg["technicals"] = {"gold_bars": False}
    assert not {j.id: j for j in derive(cfg)[0]}["gold-bars"].enabled


def test_earnings_moves_are_priced_after_the_close_and_before_the_pack():
    by_id = {j.id: j for j in derive(suite_cfg())[0]}
    job, pack = by_id["earnings-moves"], by_id["morning-factpack"]

    def minutes(at):
        h, m = (int(x) for x in at.split(":"))
        return h * 60 + m

    assert job.enabled and job.trading_days_only and minutes(job.at_et) >= 16 * 60 + 15
    assert job.argv[-1].endswith("fetch_earnings_moves.py")
    assert minutes(pack.at_et) < minutes(job.at_et), "an evening job the next morning's pack reads"


def test_the_technicals_report_follows_the_landing():
    by_id = {j.id: j for j in derive(suite_cfg())[0]}
    land, rep = by_id["technicals-land"], by_id["technicals-report"]
    assert rep.argv[1:] == ("-m", "cherrypick.technicals", "report")
    assert rep.at_et > land.at_et and rep.enabled == land.enabled


def test_headlines_are_fetched_before_the_narrative_reads_them():
    by_id = {j.id: j for j in derive(suite_cfg())[0]}
    job, note = by_id["fetch-headlines"], by_id["morning-narrative"]
    assert job.enabled and job.trading_days_only
    assert job.argv[-1].endswith("fetch_headlines.py")
    assert job.at_et < note.at_et, "the narrative must find this morning's file"


def test_flies_payoff_intraday_is_its_own_job_off_by_default():
    by_id = {j.id: j for j in derive(suite_cfg())[0]}
    job = by_id["flies-payoff-intraday"]
    assert not job.enabled
    assert job.enabled_reason == "disabled in config (flies_payoff_post.intraday)"
    assert "--intraday" in job.argv
    assert (job.window_start, job.window_end, job.interval_seconds) == ("10:01", "15:30", 3600)
    # The after-bell post never carries the flag.
    assert "--intraday" not in by_id["flies-payoff-post"].argv


def test_flies_payoff_intraday_runs_without_the_settled_post():
    cfg = suite_cfg(flies_payoff_post={"enabled": False, "modes": ["paper"], "intraday": {"enabled": True}})
    by_id = {j.id: j for j in derive(cfg)[0]}
    assert by_id["flies-payoff-intraday"].enabled
    assert not by_id["flies-payoff-post"].enabled
    assert by_id["flies-payoff-intraday"].argv[-2:] == ("--mode", "paper")


def test_each_browser_collector_is_checked_shortly_before_its_first_run():
    # 2026-10-09: a local `smoke` (the browser starts, the session is signed in) ahead of the run it
    # protects, so an expired sign-in is warned while there is still time to sign in.
    by_id = {j.id: j for j in derive(suite_cfg())[0]}
    for check, run, gap in (("report-browser-check", "report-edition", 20),):
        c, r = by_id[check], by_id[run]
        assert c.argv[-1] == "smoke" and c.argv[1] == r.argv[1]
        assert c.enabled == r.enabled and c.trading_days_only
        ch, cm = (int(x) for x in c.at_et.split(":"))
        rh, rm = (int(x) for x in r.at_et.split(":"))
        assert (rh * 60 + rm) - (ch * 60 + cm) == gap


def test_the_backtest_fetch_is_off_by_default_and_fetches_the_recent_sessions_when_on():
    """packages/backtest's nightly vendor fetch: off until backtest.fetch, trading days only, the
    store's cadence and the last few sessions (complete ones are skipped by the verb itself)."""
    off = {j.id: j for j in derive(suite_cfg())[0]}["backtest-fetch"]
    assert not off.enabled and "backtest.fetch" in off.enabled_reason
    cfg = suite_cfg()
    cfg["backtest"] = {"fetch": True, "fetch_recent_sessions": 3}
    on = {j.id: j for j in derive(cfg)[0]}["backtest-fetch"]
    assert on.enabled and on.trading_days_only and on.at_et == "18:45"
    assert on.argv[1:] == ("-m", "cherrypick.backtest", "fetch", "--cadence", "60", "--recent", "3")


def test_the_backtest_inventory_follows_the_fetch_unless_set():
    """The Data tab's store count runs where the fetch does, every 10 minutes by default; its own
    `backtest.inventory` overrides that either way."""
    off = {j.id: j for j in derive(suite_cfg())[0]}["backtest-inventory"]
    assert not off.enabled and "backtest.inventory" in off.enabled_reason
    cfg = suite_cfg()
    cfg["backtest"] = {"fetch": True}
    on = {j.id: j for j in derive(cfg)[0]}["backtest-inventory"]
    assert on.enabled and on.interval_seconds == 600
    assert on.argv[1:] == ("-m", "cherrypick.backtest", "inventory")
    cfg["backtest"] = {"fetch": True, "inventory": False}
    assert not {j.id: j for j in derive(cfg)[0]}["backtest-inventory"].enabled
    cfg["backtest"] = {"inventory": True, "inventory_interval_minutes": 5}
    alone = {j.id: j for j in derive(cfg)[0]}["backtest-inventory"]
    assert alone.enabled and alone.interval_seconds == 300


def test_the_automations_replay_runs_after_the_close_only_with_the_module_on():
    cfg = suite_cfg()
    cfg["modules"]["automations"] = {
        **cfg["modules"].get("automations", {}),
        "enabled": True,
        "path": "../automations",
    }
    job = {j.id: j for j in derive(cfg)[0]}["automations-replay"]
    assert job.enabled and job.at_et == "17:30" and job.trading_days_only
    assert job.argv[1:] == ("-m", "cherrypick.automations.cli", "replay-day")
    assert job.cwd and job.cwd.replace("\\", "/").endswith("automations")
    cfg["modules"]["automations"]["enabled"] = False
    off = {j.id: j for j in derive(cfg)[0]}["automations-replay"]
    assert not off.enabled and off.enabled_reason == "automations module disabled"


def test_the_source_inventory_runs_daily_on_its_own_and_reads_dolt_only_where_it_is_set_up():
    """The registry's spans (`cherrypick.core.sources`): a job of its own, so a machine with every data
    job off still keeps the cache, after the morning landings and before the open; Dolt read only where
    the suite reads it."""
    jobs = {j.id: j for j in derive(suite_cfg())[0]}
    inv = jobs["sources-inventory"]
    assert inv.enabled and inv.at_et == "09:00" and not inv.trading_days_only
    assert inv.argv[1:] == ("-m", "cherrypick.core.sources", "inventory")
    assert not any("sources-inventory" in str(j.argv) for j in jobs.values() if j.id != "sources-inventory")
    cfg = suite_cfg()
    cfg["capabilities"]["dolt"] = False
    no_dolt = {j.id: j for j in derive(cfg)[0]}["sources-inventory"]
    assert no_dolt.enabled and no_dolt.argv[-1] == "--no-dolt"


def test_meic_excursions_are_priced_nightly_from_both_its_ledgers_and_only_where_meic_runs():
    """core's excursions store, which MEIC's performance page reads: after both sessions settle,
    MEIC's paper ledger and its live one, and no job where MEIC is not enabled."""

    def dbs(job):
        return [job.argv[i + 1] for i, a in enumerate(job.argv) if a == "--db"]

    cfg = suite_cfg()
    mcfg = cfg["modules"]["meic"]
    paper = str(jobspec.cfgmod.paper_db_path(mcfg, "meic"))
    only_paper = {j.id: j for j in derive(cfg)[0]}["excursions-meic"]
    assert only_paper.enabled and only_paper.at_et == "18:30" and only_paper.trading_days_only
    assert only_paper.argv[1:6] == ("-m", "cherrypick.core.excursions", "price", "--schema", "meic_ic")
    assert dbs(only_paper) == [paper]
    mcfg["live_db"] = "data/meic_trades.db"
    both = {j.id: j for j in derive(cfg)[0]}["excursions-meic"]
    assert dbs(both) == [paper, str(jobspec.cfgmod.live_db_path(mcfg, "meic"))]
    mcfg["enabled"] = False
    assert "excursions-meic" not in {j.id for j in derive(cfg)[0]}
    # The schema it prices is one core answers from the store, or the page would never read it.
    from cherrypick.core.excursions import store

    assert only_paper.argv[only_paper.argv.index("--schema") + 1] in store.STORED_SCHEMAS


def test_meic_attribution_is_priced_nightly_in_a_budget_after_excursions_and_only_where_meic_runs():
    """core's attribution store, which the console reads: after the excursions job, a time budget per
    run so a first backfill never holds the night, live ledger first, no job where MEIC is not enabled."""

    def dbs(job):
        return [job.argv[i + 1] for i, a in enumerate(job.argv) if a == "--db"]

    cfg = suite_cfg()
    mcfg = cfg["modules"]["meic"]
    paper = str(jobspec.cfgmod.paper_db_path(mcfg, "meic"))
    jobs = {j.id: j for j in derive(cfg)[0]}
    job = jobs["attribution-meic"]
    assert job.enabled and job.trading_days_only and job.at_et > jobs["excursions-meic"].at_et
    assert job.argv[1:6] == ("-m", "cherrypick.core.attribution", "price", "--schema", "meic_ic")
    assert job.argv[job.argv.index("--budget-seconds") + 1] == str(jobspec.ATTRIBUTION_BUDGET_SECONDS)
    assert 0 < jobspec.ATTRIBUTION_BUDGET_SECONDS <= 3600 and dbs(job) == [paper]
    mcfg["live_db"] = "data/meic_trades.db"
    both = {j.id: j for j in derive(cfg)[0]}["attribution-meic"]
    assert dbs(both) == [str(jobspec.cfgmod.live_db_path(mcfg, "meic")), paper]
    mcfg["enabled"] = False
    assert "attribution-meic" not in {j.id for j in derive(cfg)[0]}
    # The schema it prices is one core answers from the store, or the page would never read it.
    from cherrypick.core.attribution import store

    assert job.argv[job.argv.index("--schema") + 1] in store.STORED_SCHEMAS


def test_symbol_events_run_daily_before_the_inventory_and_read_dolt_only_where_it_is_set_up():
    jobs = {j.id: j for j in derive(suite_cfg())[0]}
    ev = jobs["symbol-events"]
    assert ev.enabled and ev.at_et == "08:50" and not ev.trading_days_only
    assert ev.argv[1:] == ("-m", "cherrypick.core.symbolevents", "write", "--all")
    cfg = suite_cfg()
    cfg["capabilities"]["dolt"] = False
    no_dolt = {j.id: j for j in derive(cfg)[0]}["symbol-events"]
    assert no_dolt.enabled and no_dolt.argv[-1] == "--no-dolt"


def test_automations_events_are_rebuilt_daily_between_the_fred_fetch_and_the_entry_windows():
    """scripts/fetch_market_files.py writes FRED's history; the event file is folded from it, and its
    Sentiment coverage ends on the build day."""
    cfg = suite_cfg()
    cfg["modules"]["automations"] = {"enabled": True, "path": "C:/repo/packages/automations"}
    launcher = str(Path(__file__).resolve().parents[1] / "run.py")  # a real one, to find the script
    now = datetime(2026, 11, 18, 8, 0, tzinfo=ZoneInfo("America/New_York"))
    derived, errors = jobspec.derive_jobs(cfg, pythonw="pythonw", launcher=launcher, now=now, pipelines=False)
    assert errors == {}
    jobs = {j.id: j for j in derived}
    job = jobs["automations-events"]
    assert job.enabled and job.kind == jobspec.KIND_DAILY and not job.trading_days_only
    assert Path(job.argv[1]).parts[-4:] == ("packages", "backtest", "scripts", "event_history_item75.py")
    assert Path(job.argv[1]).is_file() and len(job.argv) == 2
    assert jobs["market-files"].at_et < job.at_et < "09:30"  # the morning FRED fetch, then the windows
    assert jobspec.RETRY_ON_FAILURE["automations-events"] == 1
    off = {j.id: j for j in derive(suite_cfg())[0]}["automations-events"]
    assert not off.enabled and off.enabled_reason == "automations module disabled"


def test_income_chains_keeps_its_stdout():
    by_id = {j.id: j for j in derive(suite_cfg())[0]}
    assert by_id["report-income-chains"].keep_stdout


# --------------------------------------------------------------------------- ladder's standing arm
STANDING = {"date": "2026-11-18", "persists": True, "dry_run": False}


def _ladder_live_with(cfg, now, record):
    jobs, errors = derive(cfg, now=now, arm_records={"ladder": record})
    assert errors == {}
    return {j.id: j for j in jobs}.get("ladder-live")


def test_record_stands_needs_the_stamp_and_a_persisting_module():
    assert jobspec.ARM_PERSISTS == frozenset({"earnings", "ladder"})
    assert jobspec.record_stands("ladder", STANDING) and jobspec.record_stands("earnings", STANDING)
    assert not jobspec.record_stands("ladder", {"date": "2026-11-18"})
    assert not jobspec.record_stands("ladder", {**STANDING, "persists": "true"})
    assert not jobspec.record_stands("meic", STANDING)
    assert not jobspec.record_stands("ladder", None)


def test_a_standing_ladder_arm_derives_the_job_on_later_trading_days_until_the_cutoff():
    cfg = _shipped_ladder()
    later = _ladder_live_with(cfg, et(2026, 11, 20, 10, 0), STANDING)  # two days after the arm
    assert later.enabled and "standing" in later.enabled_reason
    assert (later.window_start, later.window_end, later.trading_days_only) == ("08:00", "20:30", True)
    assert jobspec.should_start(later, {}, et(2026, 11, 20, 10, 0))[0]
    assert not jobspec.should_start(later, {}, et(2026, 11, 20, 7, 30))[0]
    assert not _ladder_live_with(cfg, et(2026, 11, 20, 20, 31), STANDING).enabled
    saturday = _ladder_live_with(cfg, et(2026, 11, 21, 10, 0), STANDING)
    assert not jobspec.should_start(saturday, {}, et(2026, 11, 21, 10, 0))[0]
    per_day = _ladder_live_with(cfg, et(2026, 11, 20, 10, 0), {"date": "2026-11-18"})
    assert not per_day.enabled


def test_a_persists_stamp_on_another_modules_record_is_ignored():
    jobs, _ = derive(
        _with_meic_live(suite_cfg()),
        now=et(2026, 8, 10, 18, 0),
        arm_records={"meic": {**STANDING, "date": "2026-08-07"}},
    )
    live = next(j for j in jobs if j.id == "meic-live")
    assert "managing" in live.enabled_reason  # unarmed: MEIC's own unarmed schedule, not a standing arm
    assert not jobspec.arm_record_valid(
        {**STANDING, "date": "2026-08-07"}, {}, et(2026, 8, 10, 10, 0), module="meic"
    )[0]
    assert jobspec.arm_record_valid(STANDING, {}, et(2026, 11, 20, 10, 0), module="ladder")[0]


def test_the_stage_watchlist_sync_is_off_until_asked_and_follows_the_lists():
    off = {j.id: j for j in derive(suite_cfg())[0]}["technicals-stage-watchlists"]
    assert not off.enabled
    cfg = suite_cfg()
    cfg["technicals"] = {"stage_watchlists": True}
    on = {j.id: j for j in derive(cfg)[0]}["technicals-stage-watchlists"]
    assert on.enabled and on.trading_days_only
    assert on.argv[-3:] == (on.argv[-3], "--apply", "--built-today")
    assert on.argv[-3].endswith("sync_stage_watchlists.py")
    steps = [s[0] for s in jobspec.PIPELINES[jobspec.MORNING_PIPELINE]]
    assert steps.index("technicals-stage-watchlists") == steps.index("technicals-stage-lists") + 1


def test_the_preopen_login_check_is_a_daily_trading_day_job_before_the_open():
    job = next(j for j in derive(suite_cfg())[0] if j.id == "preopen-check")
    assert job.kind == jobspec.KIND_DAILY and job.trading_days_only and job.enabled
    assert job.at_et == "08:30" and "network" in job.tags
    assert job.argv[-1] == "preopen-check"
    h, m = (int(x) for x in job.at_et.split(":"))
    assert h * 60 + m + job.catchup_minutes < 9 * 60 + 30, "its catch-up ends before the open"
    cfg = suite_cfg(watchdog={"login_check": {"enabled": False, "at": "08:00"}})
    off = next(j for j in derive(cfg)[0] if j.id == "preopen-check")
    assert not off.enabled and off.at_et == "08:00"


# --------------------------------------------------------------------------- earnings' live job
_EXAMPLE = Path(__file__).resolve().parents[1] / "config.example.json"


def _example() -> dict:
    """The shipped config with Dolt on: earnings counts as enabled only with it."""
    cfg = json.loads(_EXAMPLE.read_text(encoding="utf-8"))
    cfg["capabilities"] = {**(cfg.get("capabilities") or {}), "dolt": True}
    assert "earnings" in jobspec.cfgmod.enabled_modules(cfg)
    return cfg


def test_the_shipped_earnings_live_job_manages_unarmed_from_the_open_to_the_cutoff():
    jobs, errors = derive(_example(), now=et(2026, 8, 10, 10, 0), arm_records={})
    live = next(j for j in jobs if j.id == "earnings-live")
    assert "earnings-live" not in errors
    assert live.enabled and "not armed" in live.enabled_reason and "managing" in live.enabled_reason
    assert (live.window_start, live.window_end, live.trading_days_only) == ("09:30", "16:30", True)
    assert live.argv[1:] == ("-m", "cherrypick.earnings.live_loop", "--once")
    assert live.interval_seconds == 60


def test_the_shipped_earnings_live_job_runs_while_armed():
    armed = {"earnings": {"date": "2026-08-10"}}
    jobs, _ = derive(_example(), now=et(2026, 8, 10, 10, 0), arm_records=armed)
    live = next(j for j in jobs if j.id == "earnings-live")
    assert live.enabled and live.enabled_reason == "armed for 2026-08-10" and live.window_start is None


def test_the_suite_block_ends_when_the_loop_disarms():
    """The job and the watchdog's backstop read the suite's `disarm_time`, the loop its own `disarm_at`."""
    module = _EXAMPLE.parents[1] / "earnings" / "config" / "config.example.json"
    own = json.loads(module.read_text(encoding="utf-8"))["live"]["disarm_at"]
    assert _example()["modules"]["earnings"]["live"]["disarm_time"] == own


def test_an_earnings_live_block_does_not_move_the_account_alerts():
    """Shown to fail while the pick was the first module by name: earnings sorts before flies and meic."""
    cfg = _example()
    with_block = jobspec.account_alerts_settings(cfg)
    del cfg["modules"]["earnings"]["live"]
    assert with_block == jobspec.account_alerts_settings(cfg)
    assert with_block["module"] == "meic"


def test_alerts_named_on_earnings_watch_the_shared_account_and_it_is_never_the_default():
    from cherrypick.core.auth import SHARED_SERVICE

    cfg = _example()
    cfg["modules"] = {"earnings": cfg["modules"]["earnings"]}
    cfg["account_alerts"] = {}
    assert jobspec.account_alerts_settings(cfg)["reason"] == "no live module"
    cfg["account_alerts"] = {"module": "earnings"}
    named = jobspec.account_alerts_settings(cfg)
    assert named["enabled"] and named["keyring_service"] == SHARED_SERVICE
