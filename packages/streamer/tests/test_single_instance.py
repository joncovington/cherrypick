"""One streamer per cache, and a refused login ends the daemon with a code and a record.

On 2026-12-23 six margin streamers ran at once: each restart started a copy while the old one,
refused at login and never connected, kept running. They fought over the cache
(`database is locked`), and the newest overwrote the pid file, so nothing could see the others.
"""

from __future__ import annotations

import json
import os

from cherrypick.core.auth import EXIT_AUTH_DEAD

from cherrypick.streamer import config as _config
from cherrypick.streamer import daemon


def _cfg(tmp_path):
    return {"source": {"stream_cache_db": str(tmp_path / "stream_cache.db")}}


class _FakeEngine:
    def __init__(self, auth_dead=None):
        self.auth_dead = auth_dead
        self.symbols = ["SPX"]
        self.window_strike_count = 30
        self.ran = False

    def run(self):
        self.ran = True


def _patch(monkeypatch, engine):
    monkeypatch.setattr(daemon, "_setup_logging", lambda cfg: None)
    monkeypatch.setattr(daemon, "build_streamer", lambda cfg, symbols=None: engine)


def test_a_second_copy_refuses_and_leaves_the_holders_files(tmp_path, monkeypatch, caplog):
    cfg = _cfg(tmp_path)
    pid_file, stop_file = _config.pid_path(cfg), _config.stop_path(cfg)
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    pid_file.write_text("4242")
    stop_file.write_text("{}")
    monkeypatch.setattr(daemon, "_pid_alive", lambda pid: pid in (4242, os.getpid()))
    monkeypatch.setattr(daemon.looplock, "pid_reused", lambda pid, mtime: False)
    engine = _FakeEngine()
    _patch(monkeypatch, engine)

    with caplog.at_level("ERROR"):
        rc = daemon.run_daemon(cfg)

    assert rc == 1
    assert not engine.ran
    assert pid_file.read_text() == "4242", "the running copy's pid file is never overwritten"
    assert stop_file.exists(), "nor its stop request taken away"
    assert any("already running" in r.getMessage() and "4242" in r.getMessage() for r in caplog.records)


def test_a_dead_holders_file_is_taken_over(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    pid_file = _config.pid_path(cfg)
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    pid_file.write_text("4242")
    monkeypatch.setattr(daemon, "_pid_alive", lambda pid: pid == os.getpid())
    engine = _FakeEngine()
    _patch(monkeypatch, engine)

    assert daemon.run_daemon(cfg) == 0
    assert engine.ran
    assert not pid_file.exists(), "its own file is removed on exit"


def test_an_exiting_copy_leaves_another_copys_pid_file(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    pid_file = _config.pid_path(cfg)
    engine = _FakeEngine()

    def run():
        pid_file.write_text("9999")  # someone else holds it by the time this copy exits

    engine.run = run
    _patch(monkeypatch, engine)

    daemon.run_daemon(cfg)

    assert pid_file.read_text() == "9999"


def test_a_refused_login_exits_78_and_leaves_a_record(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    engine = _FakeEngine(auth_dead="{'error_code': 'invalid_grant', 'error_description': 'Grant revoked'}")
    _patch(monkeypatch, engine)

    assert daemon.run_daemon(cfg) == EXIT_AUTH_DEAD

    record = json.loads(daemon.last_exit_path(cfg).read_text(encoding="utf-8"))
    assert record["reason"] == "invalid_grant"
    assert "Grant revoked" in record["error"] and record["pid"] == os.getpid() and record["at"]
    status = daemon.status(cfg)
    assert status["running"] is False and status["auth_dead"] is True


def test_a_start_clears_the_record(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    rec = daemon.last_exit_path(cfg)
    rec.parent.mkdir(parents=True, exist_ok=True)
    rec.write_text(json.dumps({"reason": "invalid_grant"}))
    _patch(monkeypatch, _FakeEngine())

    assert daemon.run_daemon(cfg) == 0
    assert not rec.exists()
    assert daemon.status(cfg)["auth_dead"] is False
