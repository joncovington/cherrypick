"""Rebuilding an intraday store without a row id: the same contents, and the store untouched whenever a
check fails. Invented quotes only."""

from __future__ import annotations

import os
import sqlite3
import sys

import pytest
from stall_guard import STEP, StallGuard
from test_intradayfetch import ENTRY, FakeWindows

from cherrypick.backtest import __main__ as cli
from cherrypick.backtest import intradayfetch, leanstore, settings, stores
from cherrypick.backtest.vendor import thetadata

STORE = "TLT-near-1m.db"
DAYS = ("2026-12-01", "2026-12-02", "2026-12-03")


@pytest.fixture
def s(tmp_path):
    """A store of two symbols over three sessions, written newest first, so that stored order is not
    key order; some prices are missing."""
    cfg = settings.resolve(
        {
            "enabled": True,
            "store": {"dir": str(tmp_path / "vendor")},
            "datasets": [{"symbol": "SPX", "root": "SPXW", "dte": 0, "from": "2022-05-16"}],
        }
    )
    conn = intradayfetch.connect(cfg, STORE)
    for symbol in ("TLT", "ABC"):
        for day in reversed(DAYS):
            rows = [
                {"bar": bar, "strike": k, "right": r, "bid": None if k == 90.0 else k / 7, "ask": 2.0,
                 "delta": 0.1 * i, "iv": 0.2, "underlying": 95.5}
                for bar in ("09:31", "09:30")
                for i, k in enumerate((100.0, 95.5, 90.0))
                for r in ("PUT", "CALL")
            ]  # fmt: skip
            intradayfetch.write_window(conn, (symbol, day, "2026-12-04", "09:30", "16:00", "1m"), rows)
    conn.close()
    return cfg


def _path(s):
    return intradayfetch.db_path(s, STORE)


def _read(path, order="symbol, session, expiration, bar, strike, right"):
    conn = sqlite3.connect(path)
    try:
        return (
            conn.execute(f"SELECT * FROM intraday_chain_quotes ORDER BY {order}").fetchall(),
            conn.execute("SELECT * FROM intraday_chain_requests ORDER BY 1, 2, 3").fetchall(),
        )
    finally:
        conn.close()


def _layout(path):
    conn = sqlite3.connect(path)
    try:
        ddl = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'intraday_chain_quotes'").fetchone()[0]
        return leanstore.is_lean(ddl), conn.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        conn.close()


def _untouched(s, before):
    assert _layout(_path(s))[0] is False and _read(_path(s)) == before
    assert not leanstore._beside(_path(s), ".fat").exists()
    assert not thetadata.session_lock_path().exists()


def test_a_pass_keeps_every_row_once_and_the_old_file_beside_it(s):
    before = _read(_path(s))
    out = leanstore.run(s, STORE, apply=True)
    assert out["ok"] and out["rows"] == len(before[0]) == 72 and out["kept"] == f"{STORE}.fat"
    assert _layout(_path(s)) == (True, "wal")
    assert _read(_path(s)) == before == _read(_path(s).with_name(out["kept"]))
    assert not leanstore._beside(_path(s), ".lean").exists()
    assert not thetadata.session_lock_path().exists()


def test_a_dry_run_changes_nothing(s):
    before = _read(_path(s))
    out = leanstore.run(s, STORE)
    assert out["ok"] and out["dry_run"] and out["lean"] is False
    assert not leanstore._beside(_path(s), ".lean").exists()
    _untouched(s, before)


def test_the_fetch_goes_on_writing_to_a_rebuilt_store(s):
    leanstore.run(s, STORE, apply=True)
    new, again = ("TLT", "2026-12-04", "2026-12-11", *ENTRY), ("TLT", DAYS[0], "2026-12-04", *ENTRY)
    for refetch in (False, True):
        out = intradayfetch.fetch_windows(
            s, FakeWindows(), [new, again], store=STORE, refetch=refetch, log=str
        )
        assert out["refused"] == 0
    conn = sqlite3.connect(_path(s))
    n = conn.execute("SELECT COUNT(*) FROM intraday_chain_quotes WHERE session = '2026-12-04'").fetchone()[0]
    conn.close()
    assert n == 16 and _layout(_path(s))[0] is True
    assert leanstore.run(s, STORE, apply=True) | {"bytes_before": 0} == {
        "ok": True, "dry_run": False, "store": STORE, "lean": True, "bytes_before": 0,
    }  # fmt: skip


def _spoil(monkeypatch, sql):
    """Change the copy once it is built, before it is compared."""
    build = leanstore._build

    def spoiled(path, new, ddl, rep):
        rows = build(path, new, ddl, rep)
        conn = sqlite3.connect(new)
        assert conn.execute(sql).rowcount == 1
        conn.commit()
        conn.close()
        return rows

    monkeypatch.setattr(leanstore, "_build", spoiled)


ONE = "symbol = 'TLT' AND session = '2026-12-02' AND bar = '09:31' AND strike = 90 AND right = 'PUT'"


@pytest.mark.parametrize(
    "sql, said",
    [
        (f"UPDATE intraday_chain_quotes SET ask = 2.0000001 WHERE {ONE}", "12 rows before, 12 after, 11"),
        (f"UPDATE intraday_chain_quotes SET bid = 0 WHERE {ONE}", "12 rows before, 12 after, 11"),
        (f"DELETE FROM intraday_chain_quotes WHERE {ONE}", "12 rows before, 11 after"),
        (
            "INSERT INTO intraday_chain_quotes VALUES ('TLT','2026-12-02','x','09:30',1,'PUT',1,1,1,1,1)",
            "12 rows before, 13 after",
        ),
        ("INSERT INTO intraday_chain_quotes VALUES ('ZZZ','x','x','x',1,'PUT',1,1,1,1,1)", "sessions"),
        (
            "UPDATE intraday_chain_requests SET rows = 9 WHERE symbol = 'ABC' AND session = '2026-12-01'",
            "1 rows of the request log",
        ),
    ],
    ids=["a price", "a missing price", "a lost row", "an extra row", "an extra session", "the request log"],
)
def test_a_copy_that_differs_is_never_swapped_in(s, monkeypatch, sql, said):
    before = _read(_path(s))
    _spoil(monkeypatch, sql)
    out = leanstore.run(s, STORE, apply=True)
    assert not out["ok"] and said in out["error"]
    _untouched(s, before)


def test_a_copy_sqlite_finds_damaged_is_never_swapped_in(s, monkeypatch):
    before = _read(_path(s))
    monkeypatch.setattr(leanstore, "_quick_check", lambda path, rep: "row 3 missing")
    assert "row 3 missing" in leanstore.run(s, STORE, apply=True)["error"]
    _untouched(s, before)


def test_a_store_written_during_the_pass_is_not_swapped(s, monkeypatch):
    check = leanstore._quick_check

    def and_a_write(path, rep):
        conn = sqlite3.connect(_path(s))
        conn.execute(f"DELETE FROM intraday_chain_quotes WHERE {ONE}")
        conn.commit()
        conn.close()
        return check(path, rep)

    monkeypatch.setattr(leanstore, "_quick_check", and_a_write)
    out = leanstore.run(s, STORE, apply=True)
    assert "written during the pass" in out["error"]
    assert len(_read(_path(s))[0]) == 71 and _layout(_path(s))[0] is False


def test_a_swap_that_fails_halfway_gives_the_old_file_its_name_back(s, monkeypatch):
    before, rename = _read(_path(s)), os.rename

    def failing(a, b):
        if str(a).endswith(".lean"):
            raise OSError("no")
        rename(a, b)

    monkeypatch.setattr(leanstore.os, "rename", failing)
    assert "has it back" in leanstore.run(s, STORE, apply=True)["error"]
    _untouched(s, before)
    monkeypatch.setattr(leanstore.os, "rename", rename)
    assert leanstore.run(s, STORE, apply=True)["ok"]  # the half-built file is thrown away


@pytest.mark.skipif(sys.platform != "win32", reason="elsewhere an open file can be renamed")
def test_a_store_someone_has_open_is_left_alone(s, monkeypatch):
    before = _read(_path(s))
    monkeypatch.setattr(leanstore, "SWAP_WAIT_S", 1)
    reader = sqlite3.connect(_path(s))
    reader.execute("SELECT COUNT(*) FROM intraday_chain_quotes").fetchone()
    try:
        assert "stayed open" in leanstore.run(s, STORE, apply=True)["error"]
    finally:
        reader.close()
    _untouched(s, before)


def test_a_running_fetch_is_not_disturbed(s, monkeypatch):
    lock = thetadata.session_lock_path()
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(str(os.getppid()), encoding="utf-8")
    out = leanstore.run(s, STORE, apply=True)
    assert not out["ok"] and "a fetch is running" in out["error"]
    assert lock.exists() and _layout(_path(s))[0] is False
    assert not leanstore._beside(_path(s), ".lean").exists()


def test_a_full_disk_an_old_copy_or_another_store_is_refused(s, monkeypatch):
    fat = leanstore._beside(_path(s), ".fat")
    fat.write_bytes(b"")
    assert "earlier pass" in leanstore.run(s, STORE, apply=True)["error"]
    fat.unlink()
    usage = leanstore.shutil.disk_usage(_path(s).parent)
    monkeypatch.setattr(leanstore.shutil, "disk_usage", lambda p: usage._replace(free=10))
    assert "not enough free disk" in leanstore.run(s, STORE, apply=True)["error"]
    assert "not an intraday chain store" in leanstore.run(s, "eod_chains.db", apply=True)["error"]
    assert "not on disk" in leanstore.run(s, "GLD-near-1m.db", apply=True)["error"]


def test_the_old_file_goes_only_once_the_store_is_rebuilt(s):
    fat = leanstore._beside(_path(s), ".fat")
    fat.write_bytes(b"the only copy")
    assert "the only copy" in leanstore.drop_old(s, STORE, apply=True)["error"] and fat.exists()
    fat.unlink()
    assert "no old file" in leanstore.drop_old(s, STORE, apply=True)["error"]
    leanstore.run(s, STORE, apply=True)
    assert leanstore.drop_old(s, STORE)["ok"] and fat.exists()
    assert leanstore.drop_old(s, STORE, apply=True)["ok"] and not fat.exists()
    assert len(_read(_path(s))[0]) == 72


def test_neither_extra_file_is_listed_as_a_store(s):
    leanstore.run(s, STORE, apply=True)
    assert stores.inventory(s)["undeclared"] == []


def test_a_pass_does_not_go_quiet(tmp_path, s):
    """A session's rows are read by key between two reports, however many the store holds."""
    conn = sqlite3.connect(_path(s))
    conn.executemany(
        "INSERT INTO intraday_chain_quotes VALUES ('ZZZ',?,'e','09:30',?,'PUT',1,1,1,1,1)",
        [(f"day-{n % 300:03d}", float(n)) for n in range(15_000)],
    )
    conn.commit()
    conn.close()
    with StallGuard(limit=30 * STEP) as guard:
        assert leanstore.run(s, STORE, apply=True)["ok"]
    guard.assert_quiet()


def test_the_command_reports_and_fails_on_a_refusal(s, monkeypatch, capsys):
    monkeypatch.setattr(settings, "load", lambda path=None: s)
    assert cli.main(["lean-store", "--store", STORE, "--apply"]) == 0
    assert cli.main(["lean-store", "--store", STORE, "--drop-old", "--apply"]) == 0
    assert cli.main(["lean-store", "--store", "GLD-near-1m.db"]) == 1
    assert '"kept"' in capsys.readouterr().out


def _second(s):
    """A second, smaller store beside the first."""
    conn = intradayfetch.connect(s, "GLD-near-1m.db")
    row = {"bar": "09:30", "strike": 1.0, "right": "PUT"}
    intradayfetch.write_window(conn, ("GLD", DAYS[0], "2026-12-04", "09:30", "16:00", "1m"), [row])
    conn.close()
    conn = sqlite3.connect(_path(s))
    conn.executemany(
        "INSERT INTO intraday_chain_quotes VALUES ('ZZZ','d','e','09:30',?,'PUT',1,1,1,1,1)",
        [(float(n),) for n in range(2_000)],
    )
    conn.commit()
    conn.close()
    return intradayfetch.db_path(s, "GLD-near-1m.db")


@pytest.mark.parametrize("drop", [True, False])
def test_every_store_is_rebuilt_the_smallest_first_and_again_finds_nothing_to_do(s, drop):
    gld = _second(s)
    out = leanstore.run_all(s, apply=True, drop=drop)
    assert out["ok"] and [d["store"] for d in out["stores"]] == ["GLD-near-1m.db", STORE]
    for p in (gld, _path(s)):
        assert _layout(p)[0] is True and leanstore._beside(p, ".fat").exists() is not drop
    again = leanstore.run_all(s, apply=True, drop=True)  # asked to later, it deletes what was kept
    assert again["ok"] and not any("rows" in d for d in again["stores"])
    assert not leanstore._beside(gld, ".fat").exists()


def test_the_first_store_that_fails_ends_the_run_and_keeps_its_old_file(s, monkeypatch):
    gld = _second(s)
    monkeypatch.setattr(leanstore, "compare", lambda old, new, rep: ["a row"])
    out = leanstore.run_all(s, apply=True, drop=True)
    assert not out["ok"] and len(out["stores"]) == 1 and "a row" in out["stores"][0]["error"]
    assert _layout(gld)[0] is False and _layout(_path(s))[0] is False


def test_a_dry_run_over_every_store_changes_none(s):
    gld = _second(s)
    out = leanstore.run_all(s, drop=True)
    assert out["ok"] and [d["lean"] for d in out["stores"]] == [False, False]
    assert _layout(gld)[0] is False and _layout(_path(s))[0] is False
