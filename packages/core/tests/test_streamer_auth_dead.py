"""A dead login stops the reconnect loop; an outage or a rate cut keeps it.

On 2026-12-23 a forced credential reset left every stored refresh token refused (`invalid_grant`).
The streamers retried every 60 seconds for hours, holding the dead token, and each restart left
the old copy behind. A refused login does not heal by retrying.
"""

from __future__ import annotations

import asyncio
import logging

from cherrypick.core.streamer import ChainStreamer

DEAD = RuntimeError(
    "Couldn't parse response: {'error_code': 'invalid_grant', 'error_description': 'Grant revoked'}"
)
OUTAGE = ValueError("Couldn't parse response: <HTML><HEAD><TITLE>Error</TITLE></HEAD>")
CUT = RuntimeError("Fatal streamer error: Your subscription rate is too high")


def _run(tmp_path, monkeypatch, errors, logger=None):
    """Drive `run_async`: each connection attempt raises the next error; None stops cleanly."""
    eng = ChainStreamer(
        session_factory=lambda: None, db_path=tmp_path / "c.db", symbols=["SPX"], logger=logger
    )
    attempts, waits = [], []
    steps = list(errors)

    async def fake_run_stream(state):
        attempts.append(1)
        err = steps.pop(0)
        if err is None:
            state.stop_event.set()
            return
        raise err

    async def fake_sleep(delay):
        waits.append(delay)

    monkeypatch.setattr(eng, "_run_stream", fake_run_stream)
    monkeypatch.setattr("cherrypick.core.streamer.asyncio.sleep", fake_sleep)
    asyncio.run(eng.run_async())
    return eng, attempts, waits


def test_a_dead_login_makes_one_attempt_and_no_wait(tmp_path, monkeypatch, caplog):
    log = logging.getLogger("authdead-test")
    with caplog.at_level(logging.INFO, logger="authdead-test"):
        eng, attempts, waits = _run(tmp_path, monkeypatch, [DEAD, None], logger=log)
    assert len(attempts) == 1
    assert waits == []
    assert eng.auth_dead is not None and "invalid_grant" in eng.auth_dead
    assert any("login refused" in r.getMessage() for r in caplog.records)


def test_a_dead_login_inside_a_task_group_is_seen(tmp_path, monkeypatch):
    group = ExceptionGroup("unhandled errors in a TaskGroup", [DEAD])  # noqa: F821
    eng, attempts, waits = _run(tmp_path, monkeypatch, [group, None])
    assert len(attempts) == 1 and waits == []
    assert eng.auth_dead is not None


def test_an_outage_and_a_rate_cut_still_retry(tmp_path, monkeypatch):
    eng, attempts, waits = _run(tmp_path, monkeypatch, [OUTAGE, CUT, None])
    assert len(attempts) == 3
    assert waits == [2.0, 4.0]
    assert eng.auth_dead is None


def test_a_clean_stop_is_not_dead(tmp_path, monkeypatch):
    eng, _, _ = _run(tmp_path, monkeypatch, [None])
    assert eng.auth_dead is None


# ------------------------------------------------------------- failure record (#2186 items 8, 10)
import sqlite3  # noqa: E402

from cherrypick.core import streamcache  # noqa: E402


def _status(tmp_path):
    conn = streamcache.connect(tmp_path / "c.db")
    row = conn.execute("SELECT * FROM stream_status WHERE id = 1").fetchone()
    conn.close()
    return dict(row) if row else {}


def test_each_failed_connection_is_recorded_with_its_class(tmp_path, monkeypatch):
    _run(tmp_path, monkeypatch, [OUTAGE, CUT, OUTAGE, None])
    st = _status(tmp_path)
    assert st["consecutive_failures"] == 3
    assert st["last_error_class"] == "outage"
    assert "<HTML>" in st["last_error"] and len(st["last_error"]) <= 300
    assert st["failing_since"]


def test_the_count_carries_across_processes_and_keeps_its_first_failure(tmp_path, monkeypatch):
    _run(tmp_path, monkeypatch, [OUTAGE, OUTAGE, None])
    first = _status(tmp_path)["failing_since"]
    _run(tmp_path, monkeypatch, [CUT, None])
    st = _status(tmp_path)
    assert st["consecutive_failures"] == 3
    assert st["failing_since"] == first
    assert st["last_error_class"] == "other"


def test_a_connection_clears_the_record(tmp_path, monkeypatch):
    eng = ChainStreamer(session_factory=lambda: None, db_path=tmp_path / "c.db", symbols=["SPX"])
    steps = [OUTAGE, OUTAGE, "connect"]

    async def fake_run_stream(state):
        step = steps.pop(0) if steps else None
        if step is None:  # a missing hook fails the assertions below instead of looping
            state.stop_event.set()
            return
        if step == "connect":
            eng._note_connected(state)
            state.stop_event.set()
            return
        raise step

    async def fake_sleep(delay):
        pass

    monkeypatch.setattr(eng, "_run_stream", fake_run_stream)
    monkeypatch.setattr("cherrypick.core.streamer.asyncio.sleep", fake_sleep)
    asyncio.run(eng.run_async())
    st = _status(tmp_path)
    assert st["consecutive_failures"] == 0
    assert st["failing_since"] is None and st["last_error_class"] is None and st["last_error"] is None


def test_a_status_write_that_fails_never_ends_the_loop(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr("cherrypick.core.streamer.streamcache.upsert_status", boom)
    _, attempts, waits = _run(tmp_path, monkeypatch, [OUTAGE, OUTAGE, None])
    assert len(attempts) == 3 and len(waits) == 2


def test_an_old_cache_gains_the_columns(tmp_path):
    p = tmp_path / "old.db"
    raw = sqlite3.connect(p)
    raw.execute(
        "CREATE TABLE stream_status (id INTEGER PRIMARY KEY CHECK (id = 1), pid INTEGER,"
        " connected_since TEXT, last_event_at TEXT, subscribed_symbols INTEGER DEFAULT 0,"
        " reconnect_count INTEGER DEFAULT 0)"
    )
    raw.commit()
    raw.close()
    conn = streamcache.connect(p)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(stream_status)")}
    conn.close()
    assert {"consecutive_failures", "failing_since", "last_error_class", "last_error"} <= cols
