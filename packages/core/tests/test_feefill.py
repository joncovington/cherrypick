"""`core.feefill`: the read-only command a console reader runs for fee-less MEIC rows (#1858)."""

import json
import sqlite3

from cherrypick.core import feefill, ledgers


def _db(path, mode):
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE ic_trades (ic_order_id TEXT, symbol TEXT, risk_profile TEXT, pnl REAL, fees REAL,"
        " exit_time TEXT, quantity INTEGER, put_strike REAL, call_strike REAL, wing_width REAL,"
        " settle_underlying REAL, execution_mode TEXT)"
    )
    conn.execute("CREATE TABLE ic_spread_legs (ic_order_id TEXT, side TEXT, status TEXT, exit_time TEXT)")
    for oid, fee in (("A", None), ("B", 4.0), ("C", None)):
        conn.execute(
            "INSERT INTO ic_trades VALUES (?, 'SPX', 'x', 50.0, ?, '2026-12-01 16:00:00', 1, 5900, 6100, 10,"
            " 6000, ?)",
            (oid, fee, mode),
        )
    conn.executemany("INSERT INTO ic_spread_legs VALUES ('A', ?, 'expired', NULL)", [("put",), ("call",)])
    conn.commit()
    conn.close()


def test_it_prints_a_fill_for_each_priceable_fee_less_row_only(tmp_path, capsys):
    db = tmp_path / "meic.db"
    _db(db, "live")
    before = db.read_bytes()
    assert feefill.main(["--db", str(db)]) == 0
    got = json.loads(capsys.readouterr().out)
    want = round(ledgers.core_fees.ic_open_fee("SPX", 1, ndigits=4), 2)
    assert got == {"A": {"fee": want, "estimated": True}}
    assert db.read_bytes() == before


def test_a_paper_fill_is_not_marked(tmp_path, capsys):
    db = tmp_path / "meic.db"
    _db(db, "paper")
    feefill.main(["--db", str(db)])
    assert json.loads(capsys.readouterr().out)["A"]["estimated"] is False


def test_a_missing_ledger_prints_an_empty_object(tmp_path, capsys):
    assert feefill.main(["--db", str(tmp_path / "none.db")]) == 0
    assert json.loads(capsys.readouterr().out) == {}
