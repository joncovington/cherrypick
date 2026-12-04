"""A step of a long job does not go quiet: the Builder run's `load` phase reads a large intraday store
and must not scan it between two progress reports. The guard (`stall_guard.py`) counts SQLite
instructions between reports, so the test is about work, not seconds.

The store here holds many rows under few sessions: a scan reads every row, a seek one per session."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from cherrypick.automations import history
from cherrypick.core import progress
from cherrypick.core import sources as src
from stall_guard import STEP, StallGuard
from test_automation_backtest_script import _arm, ab

from cherrypick.backtest import intradayfetch, paths

SESSIONS = ["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06"]
ROWS_PER_SESSION = 1500
#: What a run may do between two reports: a few seeks, far under a scan of the store's rows.
LIMIT = 5 * STEP
#: How a store's sessions were once listed: every row of the symbol.
SCAN_SQL = "SELECT DISTINCT session FROM intraday_chain_quotes WHERE symbol = ?"


def _store(path: Path) -> None:
    conn = sqlite3.connect(path)
    conn.executescript(intradayfetch.SCHEMA)
    for s in SESSIONS:
        conn.executemany(
            "INSERT INTO intraday_chain_quotes VALUES ('SPXW',?,'2026-11-20',?,?,'CALL',1,2,0,0,NULL)",
            [
                (s, f"{570 + i // 100 // 60:02d}:{i // 100 % 60:02d}", float(i))
                for i in range(ROWS_PER_SESSION)
            ],
        )
    conn.commit()
    conn.close()


def _run(tmp_path, monkeypatch) -> StallGuard:
    """`prepare` for an intraday automation over the fixture store, as the queue runs it."""
    _store(tmp_path / "SPX-near-1m.db")
    monkeypatch.setattr(paths, "vendor_dir", lambda s: tmp_path)
    monkeypatch.setenv(progress.ENV, str(tmp_path / "q1.json"))
    monkeypatch.setattr(ab.licensing, "status", lambda *_a, **_kw: {"active": True})
    monkeypatch.setattr(ab.src_inventory, "load", lambda: {})
    monkeypatch.setattr(ab, "choose_intraday_source", lambda *_a, **_kw: src.by_name("vendor-near-spx"))
    monkeypatch.setattr(ab, "check_volume", lambda *_a, **_kw: None)
    monkeypatch.setattr(ab.volindex, "closes", lambda _s: {})
    monkeypatch.setattr(ab, "store_path", lambda *_a: tmp_path / "SPX-near-1m.db")
    monkeypatch.setattr(ab, "stock_daily", lambda _s: [])
    monkeypatch.setattr(ab, "index_daily", lambda _s: [])
    arm = _arm({"kind": "dte", "days": 2}, {"kind": "time", "at": "10:00", "window": 5})
    assert ab.intraday({"a": arm}), "the fixture must take the intraday path"
    with StallGuard(LIMIT) as guard:
        rep = progress.Reporter("automation_backtest-run")
        _src, _store_path, h, *_ = ab.prepare(
            {"a": arm}, "SPX", SESSIONS[0], SESSIONS[-1], None, {}, min_density=0.95, rep=rep
        )
    assert h.sessions == SESSIONS
    return guard


def test_the_builder_loads_an_intraday_store_without_a_quiet_scan(tmp_path, monkeypatch):
    _run(tmp_path, monkeypatch).assert_quiet()


def test_the_guard_fails_on_the_scan_that_stalled_the_run(tmp_path, monkeypatch):
    """The scan the run once made over a store, put back: the guard must name it (shown to fail)."""

    def by_scan(path, root):
        return history.IntradayChainHistory._query(path, SCAN_SQL, (root,))

    monkeypatch.setattr(history.IntradayChainHistory, "_sessions", staticmethod(by_scan))
    guard = _run(tmp_path, monkeypatch)
    with pytest.raises(AssertionError, match="no progress report after"):
        guard.assert_quiet()


def test_a_guard_that_fails_to_open_leaves_nothing_patched(monkeypatch):
    import stall_guard

    real_connect, real_advance = sqlite3.connect, progress.Reporter.advance
    monkeypatch.setattr(stall_guard, "REPORTS", ("advance", "no_such_method"))
    with pytest.raises(AttributeError), StallGuard(1):
        pass
    assert sqlite3.connect is real_connect and progress.Reporter.advance is real_advance
