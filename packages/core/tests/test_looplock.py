"""The lock's ordering is the thing under test: liveness first, mtime only as a fallback."""

from __future__ import annotations

import gc
import os
import subprocess
import sys
import time

import pytest

from cherrypick.core import looplock


@pytest.fixture
def lock_path(tmp_path):
    return tmp_path / "nested" / "loop.lock"


# --------------------------------------------------------------------------- pid_alive


def test_pid_alive_on_a_live_process(live_pid):
    assert looplock.pid_alive(live_pid) is True


def test_pid_alive_on_a_reaped_process(dead_pid):
    assert looplock.pid_alive(dead_pid) is False


def test_pid_alive_rejects_nonsense():
    assert looplock.pid_alive(0) is False
    assert looplock.pid_alive(-1) is False
    assert looplock.pid_alive(None) is False


def test_pid_alive_survives_a_missing_psutil(monkeypatch):
    """psutil is absent in this suite, so the fallback chain is the real code path."""
    import builtins

    real_import = builtins.__import__

    def no_psutil(name, *a, **kw):
        if name == "psutil":
            raise ImportError("no psutil")
        return real_import(name, *a, **kw)

    monkeypatch.setattr(builtins, "__import__", no_psutil)
    assert looplock.pid_alive(os.getpid()) is True


# --------------------------------------------------------------------------- acquire / release


def test_acquire_creates_missing_parent_directories(lock_path):
    assert looplock.acquire(lock_path) is True
    assert lock_path.exists()
    assert lock_path.read_text().strip() == str(os.getpid())


def test_second_acquire_is_refused_while_the_holder_lives(lock_path):
    assert looplock.acquire(lock_path) is True
    assert looplock.acquire(lock_path) is False


def test_release_lets_the_next_caller_in(lock_path):
    looplock.acquire(lock_path)
    looplock.release(lock_path)
    assert looplock.acquire(lock_path) is True


def test_release_of_an_absent_lock_never_raises(lock_path):
    looplock.release(lock_path)  # must not raise


def test_a_live_holder_is_never_stolen_however_old(lock_path, live_pid):
    """The whole reason this module exists.

    A slow-but-healthy holder keeps its lock regardless of age. The weak mtime-only design steals
    here, which puts two writers on one ledger -- the P&L-corruption failure MEIC recorded.

    The lock is aged well past `stale_seconds` but NOT past the holder's own creation: a file older
    than the process that wrote it is physically impossible for a real holder, and is the recycled-
    PID case tested separately below.
    """
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text(str(live_pid))
    started = looplock.process_start_time(live_pid)
    assert started is not None
    written = started + 0.5
    os.utime(lock_path, (written, written))
    time.sleep(1.5)  # now older than stale_seconds=1, still younger than the holder

    assert looplock.acquire(lock_path, stale_seconds=1) is False
    assert lock_path.read_text().strip() == str(live_pid)


def test_a_recycled_pid_is_not_the_holder(lock_path, live_pid):
    """The 2026-09-13 wedge: after a reboot the supervisor's lock PID came back as an unrelated
    process, `pid_alive` said True, and every restart was refused for the rest of the evening.

    A holder whose process was created AFTER the lock was written cannot have written it. The lock
    is fresh by mtime-age standards (well inside stale_seconds), so only the creation-time check
    can free it -- which is what makes this test fail without that check.
    """
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text(str(live_pid))
    before_the_holder_existed = looplock.process_start_time(live_pid) - 3_600
    os.utime(lock_path, (before_the_holder_existed, before_the_holder_existed))

    assert looplock.pid_reused(live_pid, before_the_holder_existed) is True
    assert looplock.acquire(lock_path, stale_seconds=86_400) is True
    assert lock_path.read_text().strip() == str(os.getpid())


def test_process_start_time_answers_for_live_and_not_for_dead(live_pid, dead_pid):
    started = looplock.process_start_time(live_pid)
    assert started is not None
    assert time.time() - 60 < started <= time.time() + 1  # spawned by this test, moments ago
    assert looplock.process_start_time(dead_pid) is None
    assert looplock.process_start_time(0) is None
    assert looplock.process_start_time(None) is None


@pytest.mark.skipif(os.name != "nt", reason="the Windows process list")
def test_a_process_this_one_may_not_open_still_has_a_start_time(monkeypatch, live_pid, dead_pid):
    """2026-12-02: a dead fetch's ThetaData lock PID came back as a service's svchost, which refuses
    an interactive OpenProcess. Its start time read None, so the reuse was never seen and the next
    fetch waited on a lock nothing held. The system's process list answers without a handle."""
    import ctypes

    class _Refused:
        argtypes = restype = None

        def __call__(self, *args):
            return 0

    kernel32 = type("K32", (), {})()
    for name in ("OpenProcess", "GetProcessTimes", "CloseHandle"):
        setattr(kernel32, name, _Refused())
    opened = looplock.process_start_time(live_pid)
    monkeypatch.setattr(ctypes, "windll", type("Loader", (), {"kernel32": kernel32})())
    monkeypatch.setattr(ctypes, "GetLastError", lambda: 5)  # ERROR_ACCESS_DENIED

    listed = looplock.process_start_time(live_pid)
    assert listed is not None and abs(listed - opened) < 0.01
    assert looplock.process_start_time(dead_pid) is None
    monkeypatch.setattr(ctypes, "GetLastError", lambda: 87)  # no such process: no list scan
    assert looplock.process_start_time(live_pid) is None


def test_an_unknown_creation_time_is_never_grounds_to_steal(monkeypatch):
    """The probe returning None must read as "cannot tell", which keeps the strong never-steal rule."""
    monkeypatch.setattr(looplock, "process_start_time", lambda pid: None)
    assert looplock.pid_reused(os.getpid(), 0.0) is False


def test_a_dead_holder_is_stolen_immediately_not_after_the_timeout(lock_path, dead_pid):
    """Liveness answers first, so a crashed holder does not wedge the loop for stale_seconds."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text(str(dead_pid))
    os.utime(lock_path, None)  # fresh mtime: only the liveness check can free this

    assert looplock.acquire(lock_path, stale_seconds=86_400) is True
    assert lock_path.read_text().strip() == str(os.getpid())


def test_an_unreadable_holder_waits_out_the_mtime(lock_path):
    """A corrupt/truncated write has no PID to probe, so the mtime backstop is what applies."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text("not-a-pid")
    os.utime(lock_path, None)

    assert looplock.acquire(lock_path, stale_seconds=86_400) is False

    ancient = time.time() - 86_400
    os.utime(lock_path, (ancient, ancient))
    assert looplock.acquire(lock_path, stale_seconds=60) is True


def test_an_empty_lock_file_is_treated_as_unreadable(lock_path):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text("")
    os.utime(lock_path, None)
    assert looplock.acquire(lock_path, stale_seconds=86_400) is False


# --------------------------------------------------------------------------- real-process fixtures


@pytest.fixture
def live_pid():
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        yield proc.pid
    finally:
        proc.kill()
        proc.wait()


@pytest.fixture
def dead_pid():
    """A genuinely reaped PID.

    The handle must be released explicitly: while Popen holds it, Windows keeps the PID resolvable
    and OpenProcess still succeeds on the exited process, so a naive fixture reports it as ALIVE.
    """
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    pid = proc.pid
    proc.__exit__(None, None, None)
    del proc
    gc.collect()
    return pid


def test_the_liveness_probe_is_injectable(lock_path):
    """Consumers pass their own `_pid_alive` so module-level monkeypatching still steers the lock.

    Without this the eight consumer copies would fold into core and every test that patches
    `<module>._pid_alive` would keep passing while no longer touching the code it believes it is
    steering -- a test that cannot fail is worse than no test.
    """
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text("4242")
    os.utime(lock_path, None)

    assert looplock.acquire(lock_path, stale_seconds=86_400, alive=lambda _pid: True) is False
    assert looplock.acquire(lock_path, stale_seconds=86_400, alive=lambda _pid: False) is True


def test_macos_lstart_parses_to_local_epoch_and_garbage_is_none():
    # `ps -o lstart=` pads single-digit days; host-local time, whole seconds (2026-10-08 OS audit).
    got = looplock.parse_lstart("Thu Oct  8 09:31:02 2026\n")
    assert got == time.mktime((2026, 10, 8, 9, 31, 2, 0, 0, -1))
    assert looplock.parse_lstart("") is None
    assert looplock.parse_lstart("ps: no such process") is None


def test_macos_start_time_comes_from_ps(monkeypatch):
    monkeypatch.setitem(sys.modules, "psutil", None)
    monkeypatch.setattr(looplock.os, "name", "posix")
    monkeypatch.setattr(looplock.sys, "platform", "darwin")

    class R:
        stdout = "Thu Oct  8 09:31:02 2026\n"

    monkeypatch.setattr(subprocess, "run", lambda argv, **kw: R())
    assert looplock.process_start_time(4242) == looplock.parse_lstart(R.stdout)
