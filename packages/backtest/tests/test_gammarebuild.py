"""The gamma rebuild's dry run: it tells a session solved on the time really left from one on the
vendor's clock, by its own rows; what it would write is what the fetch writes now; and it writes nothing."""

from __future__ import annotations

import hashlib

import pytest
from cherrypick.core import bs, chaindelta
from cherrypick.core import progress as core_progress

from cherrypick.backtest import fetch, gammarebuild, regimes, store

FULL, EARLY = "2026-10-14", "2026-11-27"
STRIKES = [6000.0 + 5 * i for i in range(-12, 13)]
CLOSE = {FULL: (16, 0), EARLY: (13, 0)}


def _chain(day, *, vol=0.3, spot=6001.0):
    """A session every five minutes, priced at `vol` on the true time, its IV on the vendor's clock."""
    close, ts, rows = fetch._at(day, *CLOSE[day]), fetch._at(day, 9, 30), []
    while ts < close:
        left, counted = gammarebuild.clocks(day, ts)
        years = left / chaindelta.YEAR_SECONDS
        for k in STRIKES:
            for right in ("CALL", "PUT"):
                mid = bs.price(spot, k, years, vol, right[0], 0.0)
                rows.append({"strike": k, "right": right, "ts": ts, "bid": max(0.0, mid - 0.01),
                             "ask": mid + 0.01, "delta": 0.5, "iv": vol * (left / counted) ** 0.5,
                             "underlying": spot})  # fmt: skip
        ts += 300
    return rows


def _store(tmp_path, day, *, vendor_clock, monkeypatch, each_side=40):
    """One session in a store: as the fetch writes it, or as it wrote it on the vendor's clock."""
    oi = {(r, k): 100 + int(k) % 7 * 10 for k in STRIKES for r in ("CALL", "PUT")}
    with monkeypatch.context() as m:
        if vendor_clock:
            m.setattr(fetch, "profile_ivs", lambda group, **_kw: [r["iv"] for r in group])
        built = fetch.build_session(_chain(day), oi, day=day, each_side=each_side)
    path = tmp_path / "SPX-60s.db"
    conn = store.open_store(path, *store.RECORDER_DDL, *store.VENDOR_DDL, row_factory=store.sqlite3.Row)
    fetch.write_session(conn, built, symbol="SPX", day=day, vendor="fake", root="SPXW", cadence=60)
    regimes.derive(conn, "SPX", day)
    conn.commit()
    conn.close()
    return path


def _read(path, day):
    conn = gammarebuild._db.connect_ro(path)
    try:
        return gammarebuild.read_session(conn, "SPX", day)
    finally:
        conn.close()


@pytest.mark.parametrize("day", (FULL, EARLY))
def test_a_session_on_the_vendors_clock_is_wrong_and_one_solved_here_is_right(tmp_path, monkeypatch, day):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    wrong = _read(_store(tmp_path / "a", day, vendor_clock=True, monkeypatch=monkeypatch), day)
    right = _read(_store(tmp_path / "b", day, vendor_clock=False, monkeypatch=monkeypatch), day)
    assert wrong["kind"] == gammarebuild.WRONG and wrong["rows"] > 0
    assert right["kind"] == gammarebuild.RIGHT and "rows" not in right


def test_only_the_last_hour_of_a_full_day_and_all_of_an_early_close_are_affected(tmp_path, monkeypatch):
    for sub, day, instants in (("a", FULL, 11), ("b", EARLY, 42)):
        (tmp_path / sub).mkdir()
        got = _read(_store(tmp_path / sub, day, vendor_clock=True, monkeypatch=monkeypatch), day)
        assert (got["instants"], got["half_day"]) == (instants, day == EARLY)


def test_the_rebuilt_rows_are_the_ones_the_fetch_writes_now():
    ts = fetch._at(FULL, 15, 45)
    group = [r for r in _chain(FULL) if r["ts"] == ts]
    left, counted = gammarebuild.clocks(FULL, ts)
    [(_, now)] = fetch.build_session(group, {}, day=FULL, each_side=40)["profiles"]
    stored = [
        {"strike": k, **{f"{s}_{f}": None for s in ("call", "put") for f in ("oi", "gamma")},
         "call_iv": round(group[0]["iv"] * 100, 2), "put_iv": round(group[0]["iv"] * 100, 2)}
        for k in STRIKES
    ]  # fmt: skip
    for row in gammarebuild.rebuilt(stored, group, 6001.0, left, counted):
        for key in ("call_gamma", "put_gamma", "call_iv", "put_iv"):
            assert row[key] == now[row["strike"]][key]


def test_a_strike_with_no_stored_quote_is_rescaled_beyond_the_quotes_and_blank_inside_them():
    ts = fetch._at(FULL, 15, 45)
    group = [r for r in _chain(FULL) if r["ts"] == ts and 5980.0 <= r["strike"] <= 6020.0]
    group = [r for r in group if (r["strike"], r["right"]) != (6000.0, "CALL")]
    left, counted = gammarebuild.clocks(FULL, ts)
    stored = [{"strike": k, "call_iv": 15.0, "put_iv": 15.0} for k in STRIKES]
    rows = {r["strike"]: r for r in gammarebuild.rebuilt(stored, group, 6001.0, left, counted)}
    assert rows[6040.0]["call_iv"] == 30.0  # a quarter of the hour left: twice the stored IV
    assert (rows[6000.0]["call_iv"], rows[6000.0]["call_gamma"]) == (None, None)
    assert rows[6000.0]["put_iv"] == pytest.approx(30.0, abs=0.5)


def test_a_session_nothing_can_be_read_from_is_unclear():
    assert gammarebuild.judge([None, None]) == gammarebuild.UNCLEAR
    assert gammarebuild.judge([0.5]) == gammarebuild.UNCLEAR


def test_the_report_counts_by_store_and_leaves_every_store_as_it_was(tmp_path, monkeypatch):
    monkeypatch.setattr(core_progress, "progress_dir", lambda: tmp_path / "progress")
    path = _store(tmp_path, FULL, vendor_clock=True, monkeypatch=monkeypatch)
    store.open_store(tmp_path / "chains.db", "CREATE TABLE t (x)", row_factory=None).close()
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    out = gammarebuild.report(tmp_path, workers=1, log=lambda _m: None)
    [line] = out["stores"]
    assert (line["store"], line["sessions"], line["wrong"], line["right"]) == ("SPX-60s.db", 1, 1, 0)
    assert line["first"] == line["last"] == FULL
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


PROFILE = (
    "SELECT ts, strike, call_oi, put_oi, call_gamma, put_gamma, call_iv, put_iv FROM gex_profile_history"
)
TABLES = {
    "profile": f"{PROFILE} ORDER BY ts, strike",
    "regimes": "SELECT ts, spot, net_gex, zero_gamma, call_wall, put_wall FROM gex_regime_history "
    "ORDER BY ts",
    "quotes": "SELECT * FROM gex_quotes ORDER BY sample_id, side, strike",
    "sessions": "SELECT symbol, trade_date, status, samples, quotes, profiles FROM vendor_sessions",
}


def _open(path):
    return store.open_store(path, *store.RECORDER_DDL, *store.VENDOR_DDL, row_factory=store.sqlite3.Row)


def _rows(path, *names):
    conn = gammarebuild._db.connect_ro(path)
    try:
        return {n: [tuple(r) for r in conn.execute(TABLES[n])] for n in names or TABLES}
    finally:
        conn.close()


def _pair(tmp_path, day, monkeypatch):
    """The same session as an older fetch stored it, and as the fetch stores it now."""
    for sub in ("old", "new"):
        (tmp_path / sub).mkdir()
    return (
        _store(tmp_path / "old", day, vendor_clock=True, monkeypatch=monkeypatch),
        _store(tmp_path / "new", day, vendor_clock=False, monkeypatch=monkeypatch),
    )


def _act(path, act, day):
    conn = _open(path)
    try:
        return act(conn, "SPX", day)
    finally:
        conn.close()


@pytest.mark.parametrize("day", (FULL, EARLY))
def test_a_rebuilt_session_is_the_one_the_fetch_stores_now(tmp_path, monkeypatch, day):
    old, new = _pair(tmp_path, day, monkeypatch)
    before = _rows(old)
    assert before["profile"] != _rows(new)["profile"] and before["regimes"]
    assert _act(old, gammarebuild.rebuild_session, day) == gammarebuild.REBUILT
    assert _rows(old) == _rows(new)
    assert _rows(old, "quotes", "sessions") == {k: before[k] for k in ("quotes", "sessions")}


def test_a_restored_session_is_as_it_was_and_can_be_rebuilt_again(tmp_path, monkeypatch):
    old, _new = _pair(tmp_path, FULL, monkeypatch)
    before = _rows(old)
    assert _act(old, gammarebuild.restore_session, FULL) == gammarebuild.NOT_REBUILT
    _act(old, gammarebuild.rebuild_session, FULL)
    assert _act(old, gammarebuild.restore_session, FULL) == gammarebuild.RESTORED
    assert _rows(old) == before
    assert _act(old, gammarebuild.rebuild_session, FULL) == gammarebuild.REBUILT


@pytest.mark.parametrize("floor", (1800.0, 7200.0))
def test_a_restore_that_would_miss_a_kept_row_refuses_and_keeps_them(tmp_path, monkeypatch, floor):
    old, _new = _pair(tmp_path, FULL, monkeypatch)
    before = _rows(old)
    _act(old, gammarebuild.rebuild_session, FULL)
    once = _rows(old)
    with monkeypatch.context() as m:
        m.setattr(fetch, "VENDOR_IV_FLOOR_SECONDS", floor)
        assert _act(old, gammarebuild.restore_session, FULL) == gammarebuild.REFUSED
    assert _rows(old) == once
    assert _act(old, gammarebuild.restore_session, FULL) == gammarebuild.RESTORED
    assert _rows(old) == before


def test_a_right_session_and_one_already_rebuilt_are_left_alone(tmp_path, monkeypatch):
    old, new = _pair(tmp_path, FULL, monkeypatch)
    before = _rows(new)
    assert _act(new, gammarebuild.rebuild_session, FULL) == gammarebuild.RIGHT
    assert _rows(new) == before
    _act(old, gammarebuild.rebuild_session, FULL)
    once = _rows(old)
    assert _act(old, gammarebuild.rebuild_session, FULL) == gammarebuild.DONE
    assert _rows(old) == once


def test_a_session_nothing_can_judge_is_left_alone(tmp_path, monkeypatch):
    old, _new = _pair(tmp_path, FULL, monkeypatch)
    conn = _open(old)
    conn.execute("DELETE FROM gex_quotes")
    conn.commit()
    conn.close()
    before = _rows(old)
    assert _act(old, gammarebuild.rebuild_session, FULL) == gammarebuild.UNCLEAR
    assert _rows(old) == before


@pytest.mark.parametrize("fault", ("dies", "reads wrong"))
def test_a_rebuild_that_dies_or_does_not_read_right_writes_nothing(tmp_path, monkeypatch, fault):
    old, _new = _pair(tmp_path, FULL, monkeypatch)
    before = _rows(old)
    if fault == "dies":
        monkeypatch.setattr(gammarebuild, "write_row", lambda *_a: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            _act(old, gammarebuild.rebuild_session, FULL)
    else:
        monkeypatch.setattr(gammarebuild, "rebuilt", lambda profile, *_a: profile)
        assert _act(old, gammarebuild.rebuild_session, FULL) == gammarebuild.REFUSED
    assert _rows(old) == before
    conn = gammarebuild._db.connect_ro(old)
    assert conn.execute("SELECT COUNT(*) FROM gamma_before_rebuild").fetchone()[0] == 0
    conn.close()


def test_a_refetch_drops_the_kept_values_with_the_session(tmp_path, monkeypatch):
    old, _new = _pair(tmp_path, FULL, monkeypatch)
    _act(old, gammarebuild.rebuild_session, FULL)
    conn = _open(old)
    store.clear_session(conn, "SPX", FULL)
    left = [
        conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        for t in ("gamma_rebuilds", "gamma_before_rebuild")
    ]
    conn.close()
    assert left == [0, 0]


def test_apply_rebuilds_every_store_and_restore_puts_them_back(tmp_path, monkeypatch):
    monkeypatch.setattr(core_progress, "progress_dir", lambda: tmp_path / "progress")
    path = _store(tmp_path, FULL, vendor_clock=True, monkeypatch=monkeypatch)
    before = _rows(path)
    quiet = {"workers": 1, "log": lambda _m: None}
    assert gammarebuild.apply(tmp_path, **quiet)["stores"] == {"SPX-60s.db": {"rebuilt": 1}}
    assert gammarebuild.report(tmp_path, **quiet)["stores"][0]["wrong"] == 0
    assert gammarebuild.apply(tmp_path, **quiet)["stores"] == {"SPX-60s.db": {"done": 1}}
    assert gammarebuild.apply(tmp_path, restore=True, **quiet)["stores"] == {"SPX-60s.db": {"restored": 1}}
    assert _rows(path) == before
