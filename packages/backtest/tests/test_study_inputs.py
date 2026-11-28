"""#1117: a study reads only the chain paths it declared, and fingerprints what it read. A synthetic
store built from the fetch's own DDL; no vendor data."""

from __future__ import annotations

import json
import sqlite3

import pytest

from cherrypick.backtest import chainfetch
from cherrypick.backtest.study.inputs import Inputs, Undeclared


@pytest.fixture
def store():
    conn = sqlite3.connect(":memory:")
    conn.executescript(chainfetch.SCHEMA)
    held = {"AAA": ("2024-02-01", "2024-02-02", "2024-03-01"), "BBB": ("2024-02-01",)}
    exp = "2024-03-15"
    for sym, sessions in held.items():
        for s in sessions:
            conn.executemany(
                "INSERT INTO eod_chain_quotes (symbol, session, expiration, strike, right, bid, ask) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                [(sym, s, exp, 100.0, "CALL", 2.0, 2.2), (sym, s, exp, 100.0, "PUT", 2.0, 2.2)],
            )
    conn.execute(
        "INSERT INTO eod_chain_paths VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 0)",
        ("AAA", exp, "2024-02-01", "2024-02-29", "complete", 2, 4),
    )
    return conn


@pytest.fixture
def inputs(tmp_path):
    p = tmp_path / "path_requests.json"
    req = {"symbol": "aaa", "expiration": "2024-03-15", "start": "2024-02-01", "through": "2024-02-29"}
    p.write_text(json.dumps({"requests": [req]}), encoding="utf-8")
    return Inputs(p)


def test_only_the_declared_path_and_its_dates_are_read(store, inputs):
    # The store also holds 2024-03-01 for AAA (another study's fetch) and BBB: neither is read.
    assert inputs.sessions(store, "AAA", "2024-03-15") == ["2024-02-01", "2024-02-02"]
    assert inputs.chain(store, "AAA", "2024-02-01", "2024-03-15").forward == 100.0
    with pytest.raises(Undeclared):
        inputs.sessions(store, "BBB", "2024-03-15")
    with pytest.raises(Undeclared):
        inputs.chain(store, "AAA", "2024-03-01", "2024-03-15")


def test_a_stored_weekend_or_holiday_is_not_a_session(store, inputs):
    # The vendor stores a row for a day it has no market for (a Saturday; Presidents' Day).
    for day in ("2024-02-03", "2024-02-19"):
        store.execute(
            "INSERT INTO eod_chain_quotes (symbol, session, expiration, strike, right, bid, ask) "
            "VALUES ('AAA', ?, '2024-03-15', 100.0, 'CALL', 0.05, 99.0)",
            (day,),
        )
    assert inputs.sessions(store, "AAA", "2024-03-15") == ["2024-02-01", "2024-02-02"]


def test_a_stored_non_trading_day_reads_as_no_chain(store, inputs):
    store.execute(
        "INSERT INTO eod_chain_quotes (symbol, session, expiration, strike, right, bid, ask) "
        "VALUES ('AAA', '2024-02-03', '2024-03-15', 100.0, 'CALL', 0.05, 99.0)"
    )
    assert inputs.chain(store, "AAA", "2024-02-03", "2024-03-15") is None
    assert inputs.chain(store, "AAA", "2024-02-02", "2024-03-15") is not None


def test_a_half_day_and_a_closure_are_told_apart_and_a_malformed_session_is_kept(tmp_path):
    # 2024-11-29 is a half day (a session); 2025-01-09 was a closure (the market shut for a funeral).
    conn = sqlite3.connect(":memory:")
    conn.executescript(chainfetch.SCHEMA)
    for day in ("2024-11-29", "2025-01-09", "2024-12-xx"):
        conn.execute(
            "INSERT INTO eod_chain_quotes (symbol, session, expiration, strike, right, bid, ask) "
            "VALUES ('AAA', ?, '2025-02-21', 100.0, 'CALL', 2.0, 2.2)",
            (day,),
        )
    p = tmp_path / "r.json"
    req = {"symbol": "AAA", "expiration": "2025-02-21", "start": "2024-11-01", "through": "2025-02-21"}
    p.write_text(json.dumps({"requests": [req]}), encoding="utf-8")
    # The closure drops; the half day stays; a row that is not a date is kept for the study to meet.
    assert Inputs(p).sessions(conn, "AAA", "2025-02-21") == ["2024-11-29", "2024-12-xx"]


def test_a_declared_session_the_store_lacks_is_none(store, inputs):
    assert inputs.chain(store, "AAA", "2024-02-05", "2024-03-15") is None


def _quote(conn, sym, session, strike=100.0, exp="2024-03-15"):
    conn.execute(
        "INSERT INTO eod_chain_quotes (symbol, session, expiration, strike, right, bid, ask) "
        "VALUES (?, ?, ?, ?, 'CALL', 2.0, 2.2)",
        (sym, session, exp, strike),
    )


def test_the_fingerprint_counts_what_the_study_can_read(store, inputs):
    fp = inputs.fingerprint(store)
    assert fp == {**fp, "paths": 1, "complete": 1, "sessions": 2, "rows": 4, "requests": "path_requests.json"}
    # Outside the declared dates, another name, a stored weekend: none is read, none moves it.
    _quote(store, "AAA", "2024-03-01", strike=110.0)
    _quote(store, "BBB", "2024-02-02")
    _quote(store, "AAA", "2024-02-03")
    assert inputs.fingerprint(store) == fp
    # A strike more on a declared session is a row the study reads.
    _quote(store, "AAA", "2024-02-02", strike=105.0)
    moved = inputs.fingerprint(store)
    assert moved["rows"] == 5 and moved["sha256"] != fp["sha256"]


def test_another_studys_fetch_inside_the_declared_dates_moves_it(store, inputs):
    # The path record still says 2 sessions; a fetch of an overlapping path under another key wrote a
    # third session inside this study's dates, which the study now reads.
    fp = inputs.fingerprint(store)
    store.execute(
        "INSERT INTO eod_chain_paths VALUES (?, ?, ?, ?, 'complete', 1, 1, NULL, 0)",
        ("AAA", "2024-03-15", "2024-02-05", "2024-03-15"),
    )
    _quote(store, "AAA", "2024-02-05")
    assert inputs.sessions(store, "AAA", "2024-03-15") == ["2024-02-01", "2024-02-02", "2024-02-05"]
    moved = inputs.fingerprint(store)
    assert moved["sessions"] == 3 and moved["sha256"] != fp["sha256"]


def test_a_path_never_fetched_reads_missing_and_counts_what_others_stored(tmp_path, store):
    p = tmp_path / "r.json"
    req = {"symbol": "CCC", "expiration": "2024-03-15", "start": "2024-02-01", "through": "2024-02-29"}
    p.write_text(json.dumps({"requests": [req]}), encoding="utf-8")
    fp = Inputs(p).fingerprint(store)
    assert fp["complete"] == 0 and fp["sessions"] == 0
    _quote(store, "CCC", "2024-02-01")
    moved = Inputs(p).fingerprint(store)
    assert (moved["complete"], moved["sessions"], moved["rows"]) == (0, 1, 1)
    assert moved["sha256"] != fp["sha256"]
