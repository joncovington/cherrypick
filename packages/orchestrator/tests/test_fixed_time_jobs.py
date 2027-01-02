"""Daily and monthly jobs that failed or never ran (item 5 of the 2026-10-08 audit). The supervisor
recorded both and told no one; the watchdog now says so, once per kind."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from cherrypick.orchestrator import watchdog as wd

NOW = datetime(2026, 10, 8, 23, 30, tzinfo=timezone.utc)
ET = ZoneInfo("America/New_York")
HOUR_AGO = (NOW - timedelta(hours=1)).isoformat()
TWO_DAYS_AGO = (NOW - timedelta(days=2)).isoformat()


@pytest.fixture
def managed_state(tmp_path, monkeypatch):
    monkeypatch.setattr(wd, "_STATE_FILE", tmp_path / "watchdog_state.json")


def warnings(jobs):
    return [f for f in wd._fixed_time_job_findings(jobs, NOW) if f.status != wd.OK]


def job(**kw):
    return {"kind": "daily", "enabled": True, "last_fire_day": "2026-10-08", **kw}


def test_a_failed_job_with_no_retry_left_is_reported_with_its_error():
    jobs = {
        "technicals-land": job(last_exit_code=1, last_exit_at=HOUR_AGO, last_error="x\nDoltError: no clone")
    }
    (f,) = warnings(jobs)
    assert f.key == "jobs.failed" and f.status == wd.WARN
    assert "technicals-land (exit 1: DoltError: no clone)" in f.message


def test_what_is_not_a_failure_worth_a_message():
    jobs = {
        "retrying": job(last_exit_code=1, last_exit_at=HOUR_AGO, last_fire_day=None),  # retry pending
        "suite-backup": job(last_exit_code=1, last_exit_at=HOUR_AGO),  # alerts on its own
        "stopped": job(last_exit_code=-15, last_exit_at=HOUR_AGO, last_exit_requested=True),
        "old": job(last_exit_code=1, last_exit_at=TWO_DAYS_AGO),
        "running": job(last_exit_code=1, last_exit_at=HOUR_AGO, running_pid=123),
        "ticker": {"kind": "interval", "enabled": True, "last_exit_code": 1, "last_exit_at": HOUR_AGO},
        "off": job(enabled=False, last_exit_code=1, last_exit_at=HOUR_AGO),
        "fine": job(last_exit_code=0, last_exit_at=HOUR_AGO),
    }
    assert warnings(jobs) == []
    # an empty list is an OK finding per kind, so the end of a warning is announced once
    assert {(f.key, f.status) for f in wd._fixed_time_job_findings(jobs, NOW)} == {
        ("jobs.failed", wd.OK),
        ("jobs.missed", wd.OK),
    }


def test_missed_jobs_are_one_finding_even_for_a_job_that_alerts_on_its_own_failure():
    jobs = {
        "review-final": job(missed=HOUR_AGO),
        "morning-factpack": job(missed=HOUR_AGO),
        "log-archive": {"kind": "monthly", "enabled": True, "last_fire_month": "2026-10", "missed": HOUR_AGO},
        "stale": job(missed=TWO_DAYS_AGO),
    }
    (f,) = warnings(jobs)
    assert f.key == "jobs.missed" and f.title.startswith("3 ")
    assert "log-archive, morning-factpack, review-final" in f.message


def _pipe(*failed, **kw):
    steps = [{"id": i, "status": "failed", "exit_code": c, "class": w} for i, c, w in failed]
    return job(
        last_exit_code=kw.pop("code", 1), last_exit_at=HOUR_AGO,
        steps={"result": "failed", "failed_step": failed[0][0], "steps": steps}, **kw,
    )  # fmt: skip


def test_lost_data_is_not_a_failed_job():
    jobs = {"x": job(last_exit_code=81, last_exit_class="lost", last_exit_at=HOUR_AGO)}
    assert warnings(jobs) == []
    # The number alone says nothing for a job whose codes are not read.
    assert len(warnings({"x": job(last_exit_code=81, last_exit_at=HOUR_AGO)})) == 1


def test_a_failure_names_its_class_and_a_plain_one_only_its_code():
    jobs = {
        "a": job(last_exit_code=65, last_exit_class="data disagrees", last_exit_at=HOUR_AGO),
        "b": job(last_exit_code=1, last_exit_class="failed", last_exit_at=HOUR_AGO),
        "c": _pipe(("check", 65, "data disagrees"), code=65, last_exit_class="data disagrees"),
    }
    (f,) = warnings(jobs)
    assert "a (exit 65, data disagrees)" in f.message and "b (exit 1)" in f.message
    assert "c step check (exit 65, data disagrees)" in f.message


def test_a_pipeline_whose_failed_steps_all_send_their_own_alert_is_not_repeated():
    assert warnings({"evening-data": _pipe(("market-files", 1, None))}) == []
    (f,) = warnings({"evening-data": _pipe(("market-files", 1, None), ("technicals-land", 1, None))})
    assert "step technicals-land" in f.message  # the one nobody else has announced
    # One that never started could not send its own, and a pipeline with no failed step still says so.
    assert len(warnings({"evening-data": _pipe(("market-files", 127, None))})) == 1
    assert len(warnings({"evening-data": job(last_exit_code=1, last_exit_at=HOUR_AGO, steps=None)})) == 1


def test_every_watchdog_check_is_called_somewhere():
    # A check that is defined and tested but never wired into the pass is coverage that cannot fire
    # (removing `_check_fixed_time_jobs(now)` from run() passed every other test, 2026-10-08).
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(wd))
    defined = {n.name for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith("_check_")}
    called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert defined - called == set()


def _ticks(seq, start=NOW):
    """Run the notifier over a sequence of job tables, ten minutes apart; what was sent."""
    sent = []

    class Rec:
        def notify(self, level, key, title, message):
            sent.append((level, key, title))
            return None  # a double that returns nothing counts as delivered

    for i, jobs in enumerate(seq):
        wd._process_notifications(
            wd._fixed_time_job_findings(jobs, start), Rec(), 60, start + timedelta(minutes=10 * i)
        )
    return sent


def test_a_shrinking_list_is_not_reposted_and_its_end_is_announced_once(managed_state):
    """2026-10-09: after an outage, the missed list shrank 19 -> 17 -> 8 -> 7 through the day and each
    hour reposted it. Now: one post, silence while it shrinks (even past the hour), one all-clear."""
    three = {n: job(missed=HOUR_AGO) for n in ("a", "b", "c")}
    two = {n: job(missed=HOUR_AGO) for n in ("a", "b")}
    sent = _ticks([three, three, two, *([two] * 8), {}])
    assert [s for s in sent if s[1] == "jobs.missed"] == [
        ("WARN", "jobs.missed", "3 scheduled job(s) did not run"),
        ("INFO", "jobs.missed", "Recovered: Missed scheduled jobs"),
    ]


def test_a_new_incident_is_posted_even_when_the_job_is_already_listed(managed_state):
    first = {"pull": job(last_exit_code=1, last_exit_at=HOUR_AGO)}
    again = {"pull": job(last_exit_code=1, last_exit_at=(NOW - timedelta(minutes=5)).isoformat())}
    other = {**first, "post": job(last_exit_code=1, last_exit_at=HOUR_AGO)}
    sent = [s for s in _ticks([first, first, again, other]) if s[1] == "jobs.failed"]
    assert [s[2] for s in sent] == [
        "1 scheduled job(s) failed",
        "1 scheduled job(s) failed",  # the same job, a new failure
        "2 scheduled job(s) failed",  # a new job joined
    ]


def test_a_list_announced_before_members_existed_is_not_reposted_on_upgrade(managed_state):
    wd._save_state(
        {"jobs.missed": {"status": "WARN", "first_seen": NOW.isoformat(), "last_notified": NOW.isoformat()}}
    )
    three = {n: job(missed=HOUR_AGO) for n in ("a", "b", "c")}
    four = {**three, "d": job(missed=HOUR_AGO)}
    sent = [s[2] for s in _ticks([three, three, four]) if s[1] == "jobs.missed"]
    assert sent == ["4 scheduled job(s) did not run"]  # quiet on upgrade, but a newcomer still posts


# ------------------------------------------------------------------- the income lists' refresh
REFRESH = {"market_report": {"income_refresh_at": ["10:45", "11:45", "12:45", "13:45"]}}
THURSDAY = "2026-10-29"


def _et(hhmm, day=THURSDAY):
    return datetime.fromisoformat(f"{day}T{hhmm}:00").replace(tzinfo=ET)


@pytest.fixture
def refresh(tmp_path, monkeypatch):
    """The findings at a time of a day, with the quotes of the day's refreshed list taken at `taken` (ET),
    or no list; `on` is when the supervisor saw the job switched on."""
    monkeypatch.setenv("TECHNICALS_DATA_DIR", str(tmp_path))

    def at(hhmm, taken=None, *, day=THURSDAY, cfg=REFRESH, complete=True, on=None):
        path = tmp_path / "income-lists" / "intraday" / f"{day}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        if taken:
            stamp = _et(taken, day).astimezone(timezone.utc).isoformat()
            path.write_text(json.dumps({"chain_taken_at": stamp, "chain_complete": complete}), "utf-8")
        row = {"enabled_since": _et(on, day).isoformat()} if on else None
        monkeypatch.setattr(wd, "_supervisor_job", lambda _id: row)
        found = wd._check_income_refresh(cfg, _et(hhmm, day))
        assert all(f.key == "screeners.refresh" for f in found) and len(found) <= 1
        return found

    return at


def _status(found):
    return found[0].status if found else None


def test_one_missed_refresh_never_warns(refresh):
    assert _status(refresh("11:20")) is None  # 10:45 is over, and it was the only one due
    assert _status(refresh("12:14")) is None  # 11:45 can still start
    assert _status(refresh("12:20", "10:45")) == wd.OK  # 11:45 missed, 10:45 was good
    assert _status(refresh("13:20", "11:46")) == wd.OK  # 12:45 missed


def test_two_missed_refreshes_warn_until_one_lands(refresh):
    assert _status(refresh("12:15")) == wd.WARN
    assert _status(refresh("13:20", "10:46")) == wd.WARN  # 11:45 and 12:45
    assert _status(refresh("12:50", "12:46")) == wd.OK  # the next one landed
    assert _status(refresh("12:15", "11:46", complete=False)) == wd.WARN


def test_the_refresh_check_is_quiet_when_nothing_is_due(refresh):
    assert _status(refresh("14:20")) == wd.WARN  # the last two are over, the recorded run not due yet
    assert refresh("14:45") == []  # from here the day's recorded list takes over
    assert refresh("15:20", "13:46") == []
    assert refresh("09:30") == []
    assert refresh("12:20", day="2026-10-31") == []  # a Saturday
    assert refresh("12:20", day="2026-11-26") == []  # a holiday
    assert refresh("12:20", cfg={}) == []  # off
    assert refresh("12:20", cfg={"market_report": {**REFRESH["market_report"], "income": False}}) == []


def test_on_an_early_close_the_refreshes_after_the_window_are_not_missed(refresh):
    """The window ends at 12:30, half an hour before the 13:00 close."""
    assert _status(refresh("12:20", day="2026-11-27")) == wd.WARN  # 10:45 and 11:45 were inside it
    assert refresh("13:20", "11:46", day="2026-11-27") == []
    assert refresh("14:20", day="2026-11-27") == []


def test_a_refresh_from_before_the_job_was_switched_on_is_not_counted(refresh):
    assert refresh("12:40", on="12:30") == []
    assert refresh("13:20", on="12:30") == []  # 12:45 alone
    assert _status(refresh("14:20", on="12:30")) == wd.WARN  # 12:45 and 13:45
    assert _status(refresh("12:20", on="11:10")) == wd.WARN  # 10:45 could still have run


def test_the_warning_says_what_the_page_still_shows(refresh):
    (f,) = refresh("13:20", "10:46")
    assert "the 11:45 and 12:45 ET refreshes" in f.message and "quotes from 10:46 ET" in f.message
    (f,) = refresh("13:20")
    assert "the last recorded list" in f.message


def test_a_stale_day_is_posted_once_and_recovers_only_when_a_refresh_lands(refresh, managed_state):
    sent = []

    class Rec:
        def notify(self, level, key, title, message):
            sent.append((level, title))
            return None  # a double that returns nothing counts as delivered

    def tick(hhmm, taken=None, day=THURSDAY):
        wd._process_notifications(refresh(hhmm, taken, day=day), Rec(), 60, _et(hhmm, day))

    for hhmm in ("12:20", "12:30", "13:25", "14:30", "14:50", "18:00"):
        tick(hhmm)
    assert sent == [("WARN", "Income list refresh")]  # not hourly, and no all-clear for a day that ended
    friday = "2026-10-30"
    tick("10:20", day=friday)
    tick("11:20", day=friday)
    assert len(sent) == 1
    tick("12:20", day=friday)
    assert sent[1:] == [("WARN", "Income list refresh")]  # a second bad day is news
    tick("12:50", "12:46", day=friday)
    assert sent[2:] == [("INFO", "Recovered: Income list refresh")]


def test_a_failed_or_missed_refresh_is_in_no_other_finding():
    jobs = {"report-income-refresh": job(last_exit_code=1, last_exit_at=HOUR_AGO)}
    assert warnings(jobs) == []
    jobs = {"report-income-refresh": job(missed=HOUR_AGO), "morning-factpack": job(missed=HOUR_AGO)}
    (f,) = warnings(jobs)
    assert f.title.startswith("1 ") and "report-income-refresh" not in f.message
