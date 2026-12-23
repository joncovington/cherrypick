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
