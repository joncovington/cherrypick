"""The intraday chain reader: rows by key, in key order, exactly as stored, from either table layout."""

from __future__ import annotations

import sqlite3

import pytest

from cherrypick.core.intradaychains import IntradayChains

QUOTES = """CREATE TABLE intraday_chain_quotes (
    symbol TEXT NOT NULL, session TEXT NOT NULL, expiration TEXT NOT NULL, bar TEXT NOT NULL,
    strike REAL NOT NULL, right TEXT NOT NULL,
    bid REAL, ask REAL, delta REAL, iv REAL, underlying REAL,
    PRIMARY KEY (symbol, session, expiration, bar, strike, right))"""
REQUESTS = """CREATE TABLE intraday_chain_requests (
    symbol TEXT NOT NULL, session TEXT NOT NULL, expiration TEXT NOT NULL,
    start TEXT NOT NULL, "end" TEXT NOT NULL, interval TEXT NOT NULL,
    status TEXT NOT NULL, rows INTEGER NOT NULL DEFAULT 0, bars INTEGER NOT NULL DEFAULT 0,
    detail TEXT, fetched_at REAL NOT NULL,
    PRIMARY KEY (symbol, session, expiration, start, "end", interval))"""
DAY, EXP = "2026-01-05", "2026-01-09"
KEY = ("ABC", DAY, EXP)


@pytest.fixture(params=["", " WITHOUT ROWID"], ids=["with-rowid", "without-rowid"])
def store(request, tmp_path):
    """Two bars of three strikes, written backwards so that stored order is not key order, beside
    another symbol, session and expiration that no read below may return."""
    path = tmp_path / "chains.db"
    conn = sqlite3.connect(path)
    conn.execute(QUOTES + request.param)
    conn.execute(REQUESTS)
    rows = [
        (*KEY, bar, strike, right, strike / 100, None if strike == 90 else 2.0, 0.5, 0.2, 100.5)
        for bar in ("09:31", "09:30")
        for strike in (110.0, 100.0, 90.0)
        for right in ("PUT", "CALL")
    ]
    others = [("XYZ", DAY, EXP), ("ABC", "2026-01-06", EXP), ("ABC", DAY, "2026-01-16")]
    rows += [(*key, "09:30", 500.0, "CALL", 9.0, 9.0, 0.9, 0.9, 9.0) for key in others]
    conn.executemany(f"INSERT INTO intraday_chain_quotes VALUES ({','.join('?' * 11)})", rows)
    log = [
        ("ABC", day, EXP, "09:30", "16:00", "1m", status, n, n, None, 0.0)
        for day, status, n in (
            (DAY, "complete", 12),
            ("2026-01-06", "empty", 0),
            ("2025-12-31", "complete", 1),
        )
    ]
    conn.executemany(f"INSERT INTO intraday_chain_requests VALUES ({','.join('?' * 11)})", log)
    conn.commit()
    conn.close()
    chains = IntradayChains.open(path)
    yield chains
    chains.close()


def test_rows_come_back_as_stored_in_key_order(store):
    got = store.quotes(*KEY, "09:30", ("strike", "right", "bid", "ask"))
    assert got == [
        (90.0, "CALL", 0.9, None), (90.0, "PUT", 0.9, None),
        (100.0, "CALL", 1.0, 2.0), (100.0, "PUT", 1.0, 2.0),
        (110.0, "CALL", 1.1, 2.0), (110.0, "PUT", 1.1, 2.0),
    ]  # fmt: skip


def test_several_bars_come_back_bar_by_bar_whatever_order_they_are_asked_in(store):
    got = store.quotes(*KEY, ["09:31", "09:30", "12:00"], ("bar", "strike"), strikes=[110, 90], right="P")
    assert got == [("09:30", 90.0), ("09:30", 110.0), ("09:31", 90.0), ("09:31", 110.0)]


def test_a_band_keeps_both_its_ends_and_no_strikes_means_no_rows(store):
    assert store.quotes(*KEY, "09:30", ("strike",), band=(90, 100), right="C") == [(90.0,), (100.0,)]
    assert store.quotes(*KEY, "09:30", ("strike",), strikes=[]) == []
    assert store.quotes(*KEY, [], ("strike",)) == []


def test_a_column_the_store_does_not_hold_is_refused(store):
    with pytest.raises(ValueError, match="gamma"):
        store.quotes(*KEY, "09:30", ("strike", "gamma"))


def test_the_farthest_strike_is_the_highest_call_and_the_lowest_put(store):
    assert store.farthest_strike(*KEY, "09:30", "C") == 110.0
    assert store.farthest_strike(*KEY, "09:30", "P") == 90.0
    assert store.farthest_strike(*KEY, "12:00", "P") is None


def test_the_next_expiration_is_past_the_day_asked(store):
    assert store.next_expiration("ABC", DAY, after=DAY) == EXP
    assert store.next_expiration("ABC", DAY, after=EXP) == "2026-01-16"
    assert store.next_expiration("ABC", DAY, after="2026-01-16") is None


def test_the_request_log_answers_what_was_asked_for(store):
    assert store.requested_sessions("ABC", since="2026-01-01") == [DAY, "2026-01-06"]
    assert store.request(*KEY, "09:30", "16:00", "1m") == ("complete", 12, 12)
    assert store.request(*KEY, "09:30", "16:00", "5m") is None


def test_a_missing_store_is_an_error_and_is_not_created(tmp_path):
    with pytest.raises(sqlite3.OperationalError):
        IntradayChains.open(tmp_path / "none.db").requested_sessions("ABC", since="2026-01-01")
    assert not (tmp_path / "none.db").exists()
