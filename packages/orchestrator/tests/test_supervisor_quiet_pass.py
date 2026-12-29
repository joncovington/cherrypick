"""What a supervisor pass skips when nothing changed, and that nothing it must notice is late: the job
table, the job registry file and the run and restart request files (supervisor.py)."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta

import pytest
from cherrypick.core import home
from test_supervisor import ET, base_cfg, spawned  # noqa: F401  (a fixture)

from cherrypick.orchestrator import config as cfgmod
from cherrypick.orchestrator import supervisor

NOON = datetime(2026, 8, 10, 12, 0, 5, tzinfo=ET)  # a trading day


@pytest.fixture
def daemon(spawned, isolated_home, monkeypatch, tmp_path):  # noqa: F811
    """A supervisor reading its config from a file, as the real one does, with one live module."""
    path = isolated_home / "config.json"
    cfg = base_cfg(
        modules={
            "flies": {
                "enabled": True,
                "path": str(tmp_path),
                "live": {"task_name": "flies-live", "argv": ["-m", "x"], "disarm_time": "15:00"},
            }
        }
    )
    path.write_text(json.dumps(cfg), encoding="utf-8")
    monkeypatch.setattr(cfgmod, "CONFIG_PATH", path)
    built = []
    real = supervisor.jobspec.derive_jobs
    monkeypatch.setattr(
        supervisor.jobspec, "derive_jobs", lambda cfg, **kw: built.append(kw["now"]) or real(cfg, **kw)
    )
    sup = supervisor.Supervisor()
    sup.built, sup.config_file = built, path
    return sup


def _touch_later(path):
    """A later mtime whatever the file system's clock resolution."""
    st = path.stat()
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))


def _arm(date="2026-08-10"):
    supervisor.atomic_write_json(supervisor.arm_record_path("flies"), {"date": date})


def test_the_table_is_built_once_a_minute_while_nothing_changes(daemon):
    for second in range(0, 50, 10):
        daemon.pass_once(now=NOON + timedelta(seconds=second))
    assert len(daemon.built) == 1
    daemon.pass_once(now=NOON + timedelta(seconds=60))
    assert len(daemon.built) == 2


def test_an_arm_record_switches_the_live_job_at_the_next_pass_both_ways(daemon):
    daemon.pass_once(now=NOON)
    assert daemon._state["flies-live"]["enabled"] is False
    _arm()
    daemon.pass_once(now=NOON + timedelta(seconds=1))
    assert daemon._state["flies-live"]["enabled"] is True
    supervisor.arm_record_path("flies").unlink()
    daemon.pass_once(now=NOON + timedelta(seconds=2))
    assert daemon._state["flies-live"]["enabled"] is False


def test_an_arm_ends_on_its_cutoff_not_up_to_a_minute_after(daemon):
    _arm()
    cutoff = NOON.replace(hour=15, minute=30, second=0)  # 15:00 and the 30 minutes' grace
    daemon.pass_once(now=cutoff - timedelta(seconds=1))
    assert daemon._state["flies-live"]["enabled"] is True
    daemon.pass_once(now=cutoff)
    assert daemon._state["flies-live"]["enabled"] is False


def test_a_config_change_shows_at_the_next_pass(daemon):
    daemon.pass_once(now=NOON)
    cfg = json.loads(daemon.config_file.read_text(encoding="utf-8"))
    cfg["watchdog"]["interval_minutes"] = 7
    daemon.config_file.write_text(json.dumps(cfg), encoding="utf-8")
    _touch_later(daemon.config_file)
    daemon.pass_once(now=NOON + timedelta(seconds=1))
    assert daemon._state["watchdog"]["interval_seconds"] == 420


def test_a_module_s_own_config_change_builds_the_table_again(daemon):
    daemon.pass_once(now=NOON)
    own = home.config_path("flies")
    own.parent.mkdir(parents=True, exist_ok=True)
    own.write_text("{}", encoding="utf-8")
    daemon.pass_once(now=NOON + timedelta(seconds=1))
    assert len(daemon.built) == 2


def test_a_job_that_failed_to_derive_is_tried_again_each_pass(daemon, monkeypatch):
    calls = []
    monkeypatch.setattr(
        supervisor.jobspec, "derive_jobs", lambda cfg, **kw: calls.append(1) or ([], {"x": "bad block"})
    )
    daemon.pass_once(now=NOON)
    daemon.pass_once(now=NOON + timedelta(seconds=1))
    assert len(calls) == 2


def test_the_registry_is_written_on_a_change_at_once_and_otherwise_now_and_then(daemon, monkeypatch):
    clock = [1_000_000.0]
    monkeypatch.setattr(supervisor.time, "time", lambda: clock[0])
    writes, real = [], supervisor.atomic_write_json
    refuse = []

    def write(path, *a, **k):
        if path == supervisor.jobs_path():
            if refuse:
                raise PermissionError(refuse.pop())
            writes.append(clock[0])
        return real(path, *a, **k)

    monkeypatch.setattr(supervisor, "atomic_write_json", write)
    daemon.pass_once(now=NOON)
    settled = len(writes)
    assert settled == 1
    daemon.pass_once(now=NOON)
    assert len(writes) == settled  # nothing changed
    daemon._state["watchdog"]["last_exit_code"] = 3
    refuse.append("held")
    daemon.pass_once(now=NOON)  # refused: not counted as written
    assert len(writes) == settled
    daemon.pass_once(now=NOON)
    assert len(writes) == settled + 1
    on_disk = json.loads(supervisor.jobs_path().read_text(encoding="utf-8"))
    assert on_disk["jobs"]["watchdog"]["last_exit_code"] == 3
    clock[0] += supervisor.REGISTRY_REFRESH_SECONDS
    daemon.pass_once(now=NOON)
    assert len(writes) >= settled + 2


def test_request_files_are_opened_only_for_the_job_that_has_one(daemon, spawned, monkeypatch):  # noqa: F811
    daemon.pass_once(now=NOON)
    next(p for p in spawned if "watchdog" in p.argv).exit(0)
    daemon.pass_once(now=NOON)  # records the exit, which looks for that job's own request
    opened, real = [], supervisor.read_json
    monkeypatch.setattr(
        supervisor, "read_json", lambda p, *a, **k: opened.append(os.path.basename(p)) or real(p, *a, **k)
    )
    daemon.pass_once(now=NOON)
    assert not [n for n in opened if "requested" in n]
    supervisor.request_restart("watchdog", by="test")
    assert "watchdog" in daemon.pass_once(now=NOON)["started"]
    assert {n for n in opened if "requested" in n} == {"restart-requested.watchdog.json"}


def test_a_state_dir_that_cannot_be_listed_asks_every_job(daemon, spawned, monkeypatch):  # noqa: F811
    daemon.pass_once(now=NOON)
    next(p for p in spawned if "watchdog" in p.argv).exit(0)
    daemon.pass_once(now=NOON)
    monkeypatch.setattr(supervisor, "pending_requests", lambda: None)
    supervisor.request_run("watchdog", by="test")
    assert "watchdog" in daemon.pass_once(now=NOON)["started"]
