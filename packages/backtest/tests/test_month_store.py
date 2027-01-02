"""Moving an intraday store's closed months to Parquet: every read answers as before, and the store is
untouched whenever a check fails. Invented quotes only."""

from __future__ import annotations

import os
import sqlite3

import pytest
from cherrypick.core import intradaychains as ic

from cherrypick.backtest import __main__ as cli
from cherrypick.backtest import fullset, intradayfetch, leanstore, monthstore, paths, purge, settings, stores
from cherrypick.backtest.vendor import thetadata

STORE, TODAY = "TLT-near-1m.db", "2026-12-15"
DAYS = ("2026-09-29", "2026-09-30", "2026-10-01", "2026-11-02", "2026-12-01")
SYMBOLS = ("ABC", "TLT")


def _rows(bump=0.0, bars=("09:31", "09:30")):
    return [
        {"bar": bar, "strike": k, "right": r, "bid": None if k == 90.0 else k / 7 + bump, "ask": 2.0,
         "delta": 0.1 * i, "iv": None, "underlying": 95.5}
        for bar in bars for i, k in enumerate((100.0, 95.5, 90.0)) for r in ("PUT", "CALL")
    ]  # fmt: skip


def _fetch(s, symbol, day, rows, *, at, exp="2026-12-18", start="09:30", end="16:00"):
    """One answer written as the fetch writes it, logged at `at`."""
    conn = intradayfetch.connect(s, STORE)
    intradayfetch.write_window(conn, (symbol, day, exp, start, end, "1m"), rows)
    with conn:
        conn.execute(
            "UPDATE intraday_chain_requests SET fetched_at = ? WHERE symbol = ? AND session = ? "
            'AND expiration = ? AND start = ? AND "end" = ?',
            (at, symbol, day, exp, start, end),
        )
    conn.close()


@pytest.fixture
def s(tmp_path, monkeypatch):
    cfg = settings.resolve(
        {
            "enabled": True,
            "store": {"dir": str(tmp_path / "vendor")},
            "datasets": [{"symbol": "SPX", "root": "SPXW", "dte": 0, "from": "2022-05-16"}],
        }
    )
    for symbol in SYMBOLS:
        for day in reversed(DAYS):
            _fetch(cfg, symbol, day, _rows(), at=1.0)
            _fetch(cfg, symbol, day, _rows(1.0), at=1.0, exp="2026-12-24")
    monkeypatch.setattr(monthstore, "ProcessPoolExecutor", _InProcess)
    return cfg


class _InProcess:
    """The pool, run here: a worker process would not see what a test patches."""

    def __init__(self, max_workers):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def submit(self, fn, *args):
        from concurrent.futures import Future

        out = Future()
        try:
            out.set_result(fn(*args))
        except Exception as exc:  # noqa: BLE001
            out.set_exception(exc)
        return out

    def shutdown(self, **_):
        pass


def _path(s):
    return intradayfetch.db_path(s, STORE)


def _all(s):
    """Everything the store answers, through its reader, and the whole request log."""
    store = ic.IntradayChains.open(_path(s))
    try:
        return {
            (sym, day, exp): store.quotes(sym, day, exp, None, ic.COLUMNS)
            for sym in SYMBOLS
            for day in store.sessions(sym)
            for exp in store.expirations(sym, day)
        }, store._conn.execute("SELECT * FROM intraday_chain_requests ORDER BY 1, 2, 3, 4").fetchall()
    finally:
        store.close()


def _in_sqlite(s):
    conn = sqlite3.connect(_path(s))
    try:
        return {
            r[0] for r in conn.execute("SELECT DISTINCT substr(session, 1, 7) FROM intraday_chain_quotes")
        }
    finally:
        conn.close()


def _run(s, **kw):
    return monthstore.run(s, STORE, apply=True, today=TODAY, **kw)


def _untouched(s, before):
    assert _all(s) == before and not monthstore._moved(_path(s))
    assert not leanstore._beside(_path(s), ".fat").exists()
    assert not thetadata.session_lock_path().exists()


def test_the_newest_two_months_stay():
    assert monthstore.first_kept("2026-12-15") == "2026-11"
    assert monthstore.first_kept("2027-01-02") == "2026-12"
    assert monthstore.first_kept("2027-02-28") == "2027-01"


def test_a_pass_moves_the_closed_months_and_every_read_answers_as_before(s):
    before = _all(s)
    out = _run(s)
    assert out["ok"], out
    assert (out["months"], out["rows"], out["rows_in_sqlite"]) == (4, 240, 96)
    assert _in_sqlite(s) == {"2026-11", "2026-12"}
    assert _all(s) == before
    assert {(k, len(m.held)) for k, m in monthstore._moved(_path(s)).items()} == {
        (("ABC", "2026-09"), 2), (("TLT", "2026-09"), 2), (("ABC", "2026-10"), 1), (("TLT", "2026-10"), 1),
    }  # fmt: skip
    assert leanstore.is_lean(leanstore._schema(_path(s))[leanstore.QUOTES])
    assert not thetadata.session_lock_path().exists()


def test_it_works_in_processes_of_its_own(s, monkeypatch):
    from concurrent.futures import ProcessPoolExecutor

    monkeypatch.setattr(monthstore, "ProcessPoolExecutor", ProcessPoolExecutor)
    before = _all(s)
    assert _run(s, workers=2)["ok"] and _all(s) == before


def test_a_dry_run_changes_nothing(s):
    before = _all(s)
    out = monthstore.run(s, STORE, today=TODAY)
    assert out["ok"] and out["dry_run"] and out["months"] == 4
    _untouched(s, before)
    assert not ic.months_dir(_path(s)).exists()


def test_a_second_pass_finds_nothing_until_a_month_closes_or_is_answered_again(s):
    assert _run(s)["ok"] and monthstore.drop_old(s, STORE, apply=True)["ok"]
    assert _run(s) == {**_run(s), "ok": True, "months": 0}
    # A refetch of half a moved expiry's day, and one answered empty.
    far = 4e9
    _fetch(s, "TLT", "2026-09-29", _rows(5.0, bars=("09:30",)), at=far, start="09:30", end="09:30")
    _fetch(s, "ABC", "2026-10-01", [], at=far, exp="2026-12-24")
    before = _all(s)
    assert ("ABC", "2026-10-01", "2026-12-24") not in before[0]
    out = monthstore.run(s, STORE, apply=True, today="2027-01-04")  # November has closed by then
    assert out["ok"] and out["months"] == 4, out
    assert _in_sqlite(s) == {"2026-12"}
    assert _all(s) == before
    # The file each of those replaced goes with the old store.
    assert monthstore.drop_old(s, STORE, apply=True)["ok"]
    named = {m.file for m in monthstore._moved(_path(s)).values()}
    assert {f.name for f in ic.months_dir(_path(s)).iterdir()} == named and len(named) == 6
    assert _all(s) == before


def _spoil(monkeypatch, change):
    """Change what each month file holds as it is written."""
    import polars as pl

    real = pl.DataFrame.write_parquet
    monkeypatch.setattr(pl.DataFrame, "write_parquet", lambda df, fh, **kw: real(change(df, pl), fh, **kw))


@pytest.mark.parametrize("change", [
    lambda df, pl: df.with_columns(pl.col("bid") + 1e-9),
    lambda df, pl: df.head(len(df) - 1),
    lambda df, pl: df.with_columns(pl.col("bid").fill_null(0.0)),
    lambda df, pl: df.reverse(),
], ids=["a value", "a row", "a missing price", "the order"])  # fmt: skip
def test_a_month_file_that_differs_stops_the_pass(s, monkeypatch, change):
    before = _all(s)
    _spoil(monkeypatch, change)
    out = _run(s)
    assert not out["ok"] and "nothing was swapped" in out["error"]
    _untouched(s, before)
    monkeypatch.undo()
    monkeypatch.setattr(monthstore, "ProcessPoolExecutor", _InProcess)


def test_kept_rows_and_the_request_log_are_compared_too(s, monkeypatch):
    before, real = _all(s), monthstore._build

    def build(sql):
        def spoiled(path, new, stay, months):
            kept = real(path, new, stay, months)
            conn = sqlite3.connect(new)
            conn.execute(sql)
            conn.commit()
            conn.close()
            return kept

        return spoiled

    for sql, word in (
        ("UPDATE intraday_chain_quotes SET ask = 9 WHERE session = '2026-12-01'", "not the same"),
        ("DELETE FROM intraday_chain_quotes WHERE session = '2026-12-01'", "other sessions"),
        ("UPDATE intraday_chain_requests SET rows = 1 WHERE session = '2026-12-01'", "request log"),
        ("INSERT INTO intraday_chain_quotes SELECT 'NEW', session, expiration, bar, strike, right, bid, ask, "
         "delta, iv, underlying FROM intraday_chain_quotes WHERE symbol = 'TLT'", "other sessions"),
    ):  # fmt: skip
        monkeypatch.setattr(monthstore, "_build", build(sql))
        out = _run(s)
        assert not out["ok"] and word in out["error"], sql
        _untouched(s, before)


def test_a_write_during_the_pass_stops_it(s, monkeypatch):
    real = leanstore._quick_check

    def check(path, rep):
        _fetch(s, "TLT", "2026-12-02", _rows(), at=2.0)
        return real(path, rep)

    monkeypatch.setattr(leanstore, "_quick_check", check)
    out = _run(s)
    assert not out["ok"] and "written during the pass" in out["error"]
    assert not monthstore._moved(_path(s))


def test_a_stopped_pass_leaves_files_nothing_reads_and_the_next_one_clears_them(s, monkeypatch):
    before = _all(s)
    with monkeypatch.context() as m:
        m.setattr(monthstore, "_build", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
        assert _run(s)["error"] == "disk full"
    _untouched(s, before)
    strays = {f.name for f in ic.months_dir(_path(s)).iterdir()}
    assert len(strays) == 4
    assert _run(s)["ok"] and _all(s) == before
    assert not strays & {f.name for f in ic.months_dir(_path(s)).iterdir()}


def test_a_running_fetch_keeps_the_pass_out(s):
    lock = thetadata.session_lock_path()
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(str(os.getppid()), encoding="utf-8")
    assert "a fetch is running" in _run(s)["error"]
    assert not monthstore._moved(_path(s)) and lock.exists()


def test_the_shared_store_that_scripts_query_directly_is_never_moved(s):
    assert intradayfetch.DB_NAME not in fullset.INTRADAY_STORES
    intradayfetch.connect(s).close()
    out = monthstore.run(s, intradayfetch.DB_NAME, apply=True, today=TODAY)
    assert not out["ok"] and "not one of the full set's" in out["error"]
    assert [d["store"] for d in monthstore.run_all(s)["stores"]] == [STORE]


def test_the_old_file_stays_while_a_month_file_is_missing(s):
    assert _run(s)["ok"]
    gone = next(ic.months_dir(_path(s)).iterdir())
    kept = gone.read_bytes()
    gone.unlink()
    out = monthstore.drop_old(s, STORE, apply=True)
    assert not out["ok"] and "not there" in out["error"]
    assert leanstore._beside(_path(s), ".fat").exists()
    gone.write_bytes(kept)
    assert monthstore.drop_old(s, STORE, apply=True)["ok"]
    assert not leanstore._beside(_path(s), ".fat").exists()


def test_the_inventory_counts_the_moved_months(s, tmp_path):
    def row():
        out = stores.inventory(s, cache_path=tmp_path / "inventory.json", additions={})
        assert not out["undeclared"]
        return next(r for r in out["stores"] if r["file"] == STORE)

    before = row()
    assert _run(s)["ok"] and monthstore.drop_old(s, STORE, apply=True)["ok"]
    after = row()
    assert after["tables"] == before["tables"]
    assert after["tables"]["intraday_chain_quotes"]["span"] == [DAYS[0], DAYS[-1]]
    assert after["bytes"] == monthstore._size(_path(s)) > _path(s).stat().st_size


def test_purge_removes_the_month_files_with_the_rest(s):
    assert _run(s)["ok"]
    assert ic.months_dir(_path(s)).is_relative_to(paths.vendor_dir(s))
    assert any(f["path"].endswith(".parquet") for f in purge.plan(s)["listing"])
    purge.apply(s)
    assert not ic.months_dir(_path(s)).exists()


def test_a_moved_store_reads_as_lean_and_still_takes_a_fetch(s):
    assert _run(s)["ok"] and monthstore.drop_old(s, STORE, apply=True)["ok"]
    assert leanstore.run(s, STORE)["lean"]
    _fetch(s, "TLT", "2026-12-02", _rows(), at=2.0)
    assert len(_all(s)[0]["TLT", "2026-12-02", "2026-12-18"]) == 12


def test_the_command_runs_every_store_and_drops_the_old_files(s, monkeypatch, capsys):
    monkeypatch.setattr(cli.settings, "load", lambda _c: s)
    before = _all(s)
    assert cli.main(["month-store", "--all"]) == 0
    assert not monthstore._moved(_path(s))
    assert cli.main(["month-store", "--all", "--drop-old", "--apply"]) == 0
    assert monthstore._moved(_path(s)) and _all(s) == before
    assert not leanstore._beside(_path(s), ".fat").exists()
    assert cli.main(["month-store", "--store", "nothing.db"]) == 1
