"""The supervisor's job for a paper pair, and what the watchdog makes of it."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

import pytest

from cherrypick.orchestrator import config as cfgmod
from cherrypick.orchestrator import jobspec, supervisor, watchdog

pytestmark = pytest.mark.unit

PAIR = "alpaca.paper"
JOB = f"meic-live.{PAIR}"
NOW = datetime(2026, 11, 11, 15, 0, tzinfo=timezone.utc)
SUITE = {
    "broker": {"accounts": {PAIR: {}}},
    "modules": {
        "meic": {
            "enabled": True,
            "path": ".",
            "live": {"task_name": "t", "status_argv": ["-m", "x", "--status"], "disarm_time": "17:00"},
            "paper": {"fee_reconcile_at": "17:15", "fee_reconcile_argv": ["-m", "fees"]},
        }
    },
}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path))
    monkeypatch.setattr(cfgmod, "STATE_DIR", tmp_path / "state")
    (tmp_path / "config").mkdir()
    (tmp_path / "state").mkdir()
    return tmp_path


def _entry(home, entry, name=PAIR):
    doc = {"live_accounts": {name: entry}}
    (home / "config" / "meic.json").write_text(json.dumps(doc), encoding="utf-8")


def _jobs(suite=SUITE):
    jobs, errors = jobspec.derive_jobs(
        suite, pythonw="pythonw", launcher="run.py", now=NOW, arm_records={}, pipelines=False
    )
    assert not {k: v for k, v in errors.items() if "meic" in k}, errors
    return {j.id: j for j in jobs}


def test_a_paper_pair_job(home):
    _entry(home, {"enabled": True})
    jobs = _jobs()
    job = jobs[JOB]
    assert job.argv == ("pythonw", "-m", "cherrypick.meic.live_loop", "--once", "--live", "--login", PAIR)
    assert (job.kind, job.interval_seconds, job.backoff_cap_seconds) == (jobspec.KIND_INTERVAL, 60, 60)
    assert (job.window_start, job.window_end, job.trading_days_only) == ("09:30", "17:30", True)
    assert job.enabled and job.tags == ()
    assert [i for i in jobs if PAIR in i] == [JOB]  # no fee reconcile, no companion


@pytest.mark.parametrize("stage", ["", "trial", "dry_run"])
def test_a_pair_switched_off_keeps_its_job_while_any_ledger_has_traded(home, stage):
    _entry(home, {"enabled": False})
    assert JOB not in _jobs()
    folder = home / "data" / "meic" / PAIR / stage
    folder.mkdir(parents=True)
    with sqlite3.connect(folder / "meic_trades.db") as con:
        con.execute("CREATE TABLE ic_trades (id INTEGER)")
        assert JOB not in _jobs()
        con.execute("INSERT INTO ic_trades VALUES (1)")
    assert JOB in _jobs()


def test_a_pair_needs_a_defined_name_and_the_module(home):
    _entry(home, {"enabled": True})
    assert JOB not in _jobs({**SUITE, "broker": {}})
    off = {"meic": {**SUITE["modules"]["meic"], "enabled": False}}
    assert JOB not in _jobs({**SUITE, "modules": off})
    _entry(home, {"enabled": True}, name="tastytrade.ira")
    assert not [i for i in _jobs() if "tastytrade" in i]


def test_no_live_finding_is_raised_for_it(home, monkeypatch):
    _entry(home, {"enabled": True})
    assert cfgmod.live_accounts(SUITE, "meic") == []  # what the watchdog's live checks walk
    assert supervisor.read_arm_records(SUITE).keys() == set()


@pytest.mark.parametrize(("job", "severity"), [(JOB, watchdog.WARN), ("meic-live", watchdog.CRITICAL)])
def test_a_second_copy_is_critical_only_where_the_money_is_real(home, monkeypatch, job, severity):
    _entry(home, {"enabled": True})
    monkeypatch.setattr(watchdog, "_list_processes", lambda: [])
    monkeypatch.setattr(watchdog, "_duplicate_groups", lambda *a: {job: [11, 12]})
    found = watchdog._check_duplicate_processes(SUITE)
    assert [f.status for f in found] == [severity]
