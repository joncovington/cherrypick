"""The intraday chain reader: rows by key, in key order, exactly as stored, from either table layout."""

from __future__ import annotations

import json
import sqlite3
import sys

import pytest

from cherrypick.core import intradaychains as ic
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


# --- months kept as Parquet ------------------------------------------------------------------------------

MOVED_AT = 1000.0


def _move(path, symbol, month, file="a.parquet"):
    """Move a symbol's month out of SQLite by hand: what the backtest's mover leaves behind."""
    import polars as pl

    conn = sqlite3.connect(path)
    rows = conn.execute(
        f"SELECT session, expiration, {', '.join(ic.COLUMNS)} FROM intraday_chain_quotes "
        "WHERE symbol = ? AND session LIKE ? ORDER BY session, expiration, bar, strike, right",
        (symbol, f"{month}%"),
    ).fetchall()
    names = ("session", "expiration", *ic.COLUMNS)
    ic.months_dir(path).mkdir(exist_ok=True)
    schema = {c: pl.String if c in ic.TEXT else pl.Float64 for c in names}
    pl.DataFrame(rows, schema=schema, orient="row").write_parquet(ic.months_dir(path) / file)
    held = {}
    for day, exp in sorted({r[:2] for r in rows}):
        held.setdefault(day, []).append(exp)
    conn.execute(ic.MONTHS_SCHEMA)
    conn.execute(
        f"INSERT INTO {ic.MONTHS} VALUES (?, ?, ?, ?, ?, ?)",
        (symbol, month, file, len(rows), json.dumps(held), MOVED_AT),
    )
    conn.execute(
        "DELETE FROM intraday_chain_quotes WHERE symbol = ? AND session LIKE ?", (symbol, f"{month}%")
    )
    conn.commit()
    conn.close()


def _answer(path, key, start, end, status, rows, at):
    """What the fetch does with a window's answer: replace its rows in SQLite, then log it."""
    conn = sqlite3.connect(path)
    conn.execute(
        "DELETE FROM intraday_chain_quotes WHERE symbol = ? AND session = ? AND expiration = ? "
        "AND bar BETWEEN ? AND ?",
        (*key, start, end),
    )
    conn.executemany(
        "INSERT INTO intraday_chain_quotes VALUES (?, ?, ?, ?, ?, ?, ?, 2.0, 0.5, 0.2, 100.5)",
        [(*key, bar, k, r, bid) for bar, k, r, bid in rows],
    )
    conn.execute(
        "INSERT OR REPLACE INTO intraday_chain_requests VALUES (?, ?, ?, ?, ?, '1m', ?, ?, 1, NULL, ?)",
        (*key, start, end, status, len(rows), at),
    )
    conn.commit()
    conn.close()


@pytest.fixture
def moved(store, tmp_path):
    """The same store read before and after ABC's January moved: (reader before, reader after, path)."""
    import shutil

    path = tmp_path / "moved.db"
    shutil.copy(tmp_path / "chains.db", path)
    _move(path, "ABC", "2026-01")
    after = IntradayChains.open(path)
    yield store, after, path
    after.close()


READS = [
    lambda c: c.quotes(*KEY, "09:30", ic.COLUMNS),
    lambda c: c.quotes(*KEY, None, ic.COLUMNS),
    lambda c: c.quotes(*KEY, ["09:31", "09:30", "12:00"], ("bar", "strike"), strikes=[110, 90], right="P"),
    lambda c: c.quotes(*KEY, "09:30", ("strike",), band=(90, 100), right="C"),
    lambda c: c.quotes(*KEY, "09:30", ("strike",), strikes=[]),
    lambda c: c.quotes(*KEY, [], ("strike",)),
    lambda c: c.quotes("ABC", DAY, "2026-02-20", None, ("strike",)),
    lambda c: c.quotes("XYZ", DAY, EXP, None, ic.COLUMNS),
    lambda c: [c.farthest_strike(*KEY, "09:30", r) for r in "CP"],
    lambda c: c.farthest_strike(*KEY, "12:00", "C"),
    lambda c: [c.next_expiration("ABC", DAY, e) for e in (DAY, EXP, "2026-01-16")],
    lambda c: [c.sessions(s) for s in ("ABC", "XYZ", "NONE")],
    lambda c: [c.sessions("ABC", m) for m in ("2026-01", "2026-02")],
    lambda c: [c.expirations("ABC", d) for d in (DAY, "2026-01-06", "2026-01-07")],
]


@pytest.mark.parametrize("read", READS)
def test_a_moved_month_answers_every_read_as_it_did_before(moved, read):
    before, after, path = moved
    left = sqlite3.connect(path)
    assert left.execute("SELECT DISTINCT symbol FROM intraday_chain_quotes").fetchall() == [("XYZ",)]
    left.close()
    assert read(after) == read(before)


def test_a_window_answered_since_the_month_moved_replaces_its_bars_only(moved):
    _, after, path = moved
    untouched = after.quotes(*KEY, "09:31", ic.COLUMNS)
    _answer(path, KEY, "09:30", "09:30", "complete", [("09:30", 95.0, "CALL", 7.0)], MOVED_AT + 1)
    with_late = IntradayChains.open(path)
    assert with_late.quotes(*KEY, "09:30", ("strike", "right", "bid")) == [(95.0, "CALL", 7.0)]
    assert with_late.quotes(*KEY, "09:31", ic.COLUMNS) == untouched != []
    assert [r[0] for r in with_late.quotes(*KEY, None, ("bar",))] == ["09:30"] + ["09:31"] * 6
    with_late.close()


def test_an_expiry_first_answered_since_the_month_moved_is_held(moved):
    _, _, path = moved
    _answer(path, ("ABC", "2026-01-07", EXP), "09:30", "16:00", "complete",
            [("09:30", 95.0, "CALL", 7.0)], MOVED_AT + 1)  # fmt: skip
    late = IntradayChains.open(path)
    assert late.sessions("ABC") == [DAY, "2026-01-06", "2026-01-07"]
    assert late.expirations("ABC", "2026-01-07") == [EXP]
    assert late.quotes("ABC", "2026-01-07", EXP, None, ("strike", "bid")) == [(95.0, 7.0)]
    late.close()


@pytest.mark.parametrize(("status", "at", "held"), [
    ("empty", MOVED_AT + 1, False),  # asked again and the vendor holds nothing now
    ("refused", MOVED_AT + 1, True),  # no answer, so nothing was written
    ("complete", MOVED_AT - 1, True),  # answered before the move: the file has it
])  # fmt: skip
def test_only_an_answer_since_the_move_takes_an_expiry_away(moved, status, at, held):
    _, _, path = moved
    _answer(path, ("ABC", "2026-01-06", EXP), "09:30", "16:00", status, [], at)
    late = IntradayChains.open(path)
    assert bool(late.quotes("ABC", "2026-01-06", EXP, None, ("strike",))) is held
    assert late.expirations("ABC", "2026-01-06") == ([EXP] if held else [])
    assert ("2026-01-06" in late.sessions("ABC")) is held
    late.close()


def test_a_named_file_that_is_gone_raises_rather_than_reading_as_no_rows(moved):
    _, after, path = moved
    (ic.months_dir(path) / "a.parquet").unlink()
    with pytest.raises(ic.MonthMissing, match="2026-01"):
        after.quotes(*KEY, "09:30", ("strike",))


def test_a_file_the_store_does_not_name_is_never_read(store, tmp_path):
    ic.months_dir(tmp_path / "chains.db").mkdir()
    (ic.months_dir(tmp_path / "chains.db") / "ABC-2026-01.1.parquet").write_bytes(b"half written")
    assert len(store.quotes(*KEY, None, ("strike",))) == 12


def test_only_a_moved_month_needs_polars(moved, monkeypatch):
    before, after, _ = moved
    monkeypatch.setitem(sys.modules, "polars", None)
    assert before.quotes(*KEY, "09:30", ("strike",)) and after.quotes("XYZ", DAY, EXP, None, ("strike",))
    with pytest.raises(ic.MonthMissing, match="polars"):
        after.quotes(*KEY, "09:30", ("strike",))


def test_the_memory_of_read_expiries_stays_bounded(moved):
    _, after, _ = moved
    for i in range(ic.KEEP + 5):
        after.quotes("ABC", DAY, f"2027-01-{i + 1:02d}", None, ("strike",))
    assert len(after._kept) == ic.KEEP
