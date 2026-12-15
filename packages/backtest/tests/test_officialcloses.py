"""The store's settlement closes are the official close wherever the suite holds one."""

from __future__ import annotations

import json
import sqlite3

import pytest
from cherrypick.core import volindex

from cherrypick.backtest import __main__ as cli
from cherrypick.backtest import officialcloses, settings, store

LAST = "thetadata:last_underlying"
PRINT = "thetadata:index_eod"


def _conn(rows):
    conn = sqlite3.connect(":memory:")
    for ddl in (*store.RECORDER_DDL, *store.VENDOR_DDL):
        conn.execute(ddl)
    conn.executemany(
        "INSERT INTO daily_closes (symbol, trade_date, close, recorded_at, source) VALUES (?,?,?,?,?)",
        [(sym, d, c, 1.0, src) for sym, d, c, src in rows],
    )
    return conn


def _closes(conn, symbol="SPX"):
    return {
        d: (c, s)
        for d, c, s in conn.execute(
            "SELECT trade_date, close, source FROM daily_closes WHERE symbol = ? ORDER BY trade_date",
            (symbol,),
        )
    }


def test_a_last_print_is_replaced_by_the_official_close_under_its_own_label():
    conn = _conn([("SPX", "2021-03-01", 3899.4, LAST), ("SPX", "2021-03-02", 3871.0, LAST)])
    out = officialcloses.correct(conn, "SPX", {"2021-03-01": 3901.82, "2021-03-02": 3870.29})
    assert out == {"symbol": "SPX", "corrected": 2, "left": 0, "applied": True}
    assert _closes(conn) == {
        "2021-03-01": (3901.82, officialcloses.SOURCE),
        "2021-03-02": (3870.29, officialcloses.SOURCE),
    }


def test_the_vendors_index_print_and_another_symbol_are_never_touched():
    conn = _conn(
        [
            ("SPX", "2024-03-01", 5137.08, PRINT),
            ("SPY", "2021-03-01", 389.5, LAST),
            ("SPX", "2021-03-01", 3899.4, LAST),
        ]
    )
    officialcloses.correct(conn, "SPX", {"2024-03-01": 1.0, "2021-03-01": 3901.82})
    assert _closes(conn)["2024-03-01"] == (5137.08, PRINT)
    assert _closes(conn, "SPY") == {"2021-03-01": (389.5, LAST)}


def test_a_session_the_public_file_does_not_hold_keeps_its_last_print_and_is_counted():
    conn = _conn([("SPX", "2021-03-01", 3899.4, LAST), ("SPX", "2021-03-02", 3871.0, LAST)])
    out = officialcloses.correct(conn, "SPX", {"2021-03-01": 3901.82})
    assert (out["corrected"], out["left"]) == (1, 1)
    assert _closes(conn)["2021-03-02"] == (3871.0, LAST)


def test_a_second_pass_changes_nothing():
    conn = _conn([("SPX", "2021-03-01", 3899.4, LAST)])
    public = {"2021-03-01": 3901.82}
    officialcloses.correct(conn, "SPX", public)
    stamp = conn.execute("SELECT recorded_at FROM daily_closes").fetchone()[0]
    assert officialcloses.correct(conn, "SPX", public)["corrected"] == 0
    assert conn.execute("SELECT recorded_at FROM daily_closes").fetchone()[0] == stamp


def test_a_dry_pass_counts_and_writes_nothing():
    conn = _conn([("SPX", "2021-03-01", 3899.4, LAST)])
    out = officialcloses.correct(conn, "SPX", {"2021-03-01": 3901.82}, apply=False)
    assert (out["corrected"], out["applied"]) == (1, False)
    assert _closes(conn) == {"2021-03-01": (3899.4, LAST)}


def test_a_close_that_is_not_a_positive_number_is_not_written():
    conn = _conn([("SPX", "2021-03-01", 3899.4, LAST)])
    out = officialcloses.correct(conn, "SPX", {"2021-03-01": 0.0})
    assert (out["corrected"], out["left"]) == (0, 1)


def test_corrected_rows_are_what_a_run_stamp_reads():
    conn = _conn([("SPX", "2021-03-01", 3899.4, LAST), ("SPX", "2021-03-02", 3871.0, LAST)])
    assert officialcloses.corrected(conn, "SPX", ["2021-03-01", "2021-03-02"]) == []
    officialcloses.correct(conn, "SPX", {"2021-03-01": 3901.82})
    assert officialcloses.corrected(conn, "SPX", ["2021-03-01", "2021-03-02"]) == [("2021-03-01", 3901.82)]
    assert officialcloses.corrected(conn, "SPX", ["2021-03-02"]) == []
    assert officialcloses.corrected(conn, "SPX", []) == []


def test_the_label_names_no_vendor():
    assert officialcloses.SOURCE == "cboe:index_close"


@pytest.mark.parametrize("tag", [None, "wide"])
def test_the_verb_counts_first_and_writes_only_when_told_to(tag, capsys):
    """The store it opens is the tagged one, and the closes are the home's public file."""
    s = store.tagged(settings.load(None), tag)
    conn = store.connect(s, "SPX")
    conn.execute(
        "INSERT INTO daily_closes (symbol, trade_date, close, recorded_at, source) VALUES (?,?,?,?,?)",
        ("SPX", "2021-03-01", 3899.4, 1.0, LAST),
    )
    conn.commit()
    conn.close()
    file = volindex.path("SPX")
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("DATE,OPEN,HIGH,LOW,CLOSE\n03/01/2021,3842.5,3914.5,3842.5,3901.82\n", encoding="utf-8")
    args = ["official-closes", *(["--store-tag", tag] if tag else [])]

    def stored():
        c = sqlite3.connect(store.db_path(s, "SPX"))
        try:
            return c.execute("SELECT close, source FROM daily_closes").fetchall()
        finally:
            c.close()

    assert cli.main(args) == 0
    assert json.loads(capsys.readouterr().out)["corrected"] == 1
    assert stored() == [(3899.4, LAST)]
    assert cli.main([*args, "--apply"]) == 0
    assert json.loads(capsys.readouterr().out)["applied"] is True
    assert stored() == [(3901.82, officialcloses.SOURCE)]


def test_the_verb_on_a_store_that_does_not_exist_reports_nothing_and_makes_no_file(capsys):
    assert cli.main(["official-closes", "--dataset", "XSP"]) == 0
    assert json.loads(capsys.readouterr().out)["corrected"] == 0
    assert not store.db_path(settings.load(None), "XSP").exists()


def test_xsp_settles_on_a_tenth_of_spx_to_the_cent_and_other_symbols_read_their_own_file():
    files = {
        "SPX": {"2021-03-01": 3901.82, "2021-03-02": 3870.29, "2021-03-03": 0.0},
        "VIX": {"2021-03-01": 23.35},
    }
    read = lambda s: files.get(s, {})  # noqa: E731
    assert officialcloses.public_for("xsp", read) == {"2021-03-01": 390.18, "2021-03-02": 387.03}
    assert officialcloses.public_for("SPX", read) == files["SPX"]
    assert officialcloses.public_for("SPY", read) == {}


def test_the_verb_corrects_an_xsp_store_from_the_spx_file(capsys):
    s = settings.load(None)
    conn = store.connect(s, "XSP")
    conn.execute(
        "INSERT INTO daily_closes (symbol, trade_date, close, recorded_at, source) VALUES (?,?,?,?,?)",
        ("XSP", "2021-03-01", 389.9, 1.0, LAST),
    )
    conn.commit()
    conn.close()
    file = volindex.path("SPX")
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("DATE,OPEN,HIGH,LOW,CLOSE\n03/01/2021,3842.5,3914.5,3842.5,3901.82\n", encoding="utf-8")
    assert cli.main(["official-closes", "--dataset", "XSP", "--apply"]) == 0
    assert json.loads(capsys.readouterr().out)["corrected"] == 1
    c = sqlite3.connect(store.db_path(s, "XSP"))
    assert c.execute("SELECT close, source FROM daily_closes").fetchall() == [(390.18, officialcloses.SOURCE)]
    c.close()
