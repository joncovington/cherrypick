"""The snapshot's copy of the live loops' ledger positions (v22) and the entry closes. Synthetic ledgers."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from cherrypick.orchestrator import managesnap

REPO = Path(__file__).resolve().parents[3]


def _db(path: Path, *statements: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    for s in statements:
        con.execute(s)
    con.commit()
    con.close()


def _ledgers(tmp_path: Path) -> None:
    meic_cols = ", ".join(f"{c} TEXT" for c in managesnap.MEIC_ORDER_ID_ROLES)
    _db(
        tmp_path / "meic" / "meic_trades.db",
        f"CREATE TABLE ic_trades (id INTEGER, arm TEXT, trade_date TEXT, is_paper INTEGER, {meic_cols})",
        "INSERT INTO ic_trades (id, arm, trade_date, is_paper, ic_order_id,"
        " put_stop_order_id) VALUES (1, 'live', '2026-03-02', 0, '11', '12')",
        "INSERT INTO ic_trades (id, arm, trade_date, is_paper, ic_order_id) VALUES (2, 'live',"
        " '2026-03-02', 1, '99')",
    )
    _db(
        tmp_path / "meic" / "other" / "meic_trades.db",
        "CREATE TABLE ic_trades (id INTEGER, trade_date TEXT, ic_order_id TEXT)",
        "INSERT INTO ic_trades VALUES (5, '2026-03-03', '51')",
    )
    _db(
        tmp_path / "flies" / "live_trades.db",
        "CREATE TABLE fly_positions (id INTEGER, position_id TEXT, arm TEXT, trade_date TEXT,"
        " entry_order_id TEXT, completion_order_id TEXT, close_order_id TEXT)",
        "CREATE TABLE fly_live_orders (order_id TEXT, position_id TEXT, leg TEXT)",
        "INSERT INTO fly_positions VALUES (1, 'F1', 'gex', '2026-03-02', '21', '22', NULL)",
        "INSERT INTO fly_live_orders VALUES ('23', 'F1', 'close')",
    )
    _db(
        tmp_path / "bwb" / "live_trades.db",
        "CREATE TABLE bwb_positions (id INTEGER, position_id TEXT, arm TEXT,"
        " entry_session TEXT, entry_order_id TEXT, addon_order_id TEXT)",
        "INSERT INTO bwb_positions VALUES (1, 'B1', 'a', '2026-03-02', '31', '32')",
    )
    _db(
        tmp_path / "ladder" / "live_trades.db",
        "CREATE TABLE ladder_positions (id INTEGER, position_id TEXT, arm TEXT,"
        " buy_session TEXT, buy_order_id TEXT, sell_order_id TEXT)",
        "CREATE TABLE ladder_orders (id INTEGER, order_id TEXT, side TEXT, lot_id TEXT, placed_session TEXT)",
        "INSERT INTO ladder_positions VALUES (1, 'L1', 'session', '2026-03-02', '41', NULL)",
        "INSERT INTO ladder_orders VALUES (1, '41', 'buy', 'L1', '2026-03-02')",
        "INSERT INTO ladder_orders VALUES (2, '42', 'sell', 'L1', '2026-03-04')",
    )
    _db(
        tmp_path / "earnings" / "earnings_trades.db",
        "CREATE TABLE trades (order_id TEXT, arm TEXT, opened_at TEXT)",
        "INSERT INTO trades VALUES ('61', 'x', '2026-03-02T15:00:00')",
    )


def _ids(block):
    return {(p["key"], o["order_id"], o["role"]) for p in block["positions"] for o in p["orders"]}


def test_every_loops_positions_and_order_ids_are_copied(tmp_path):
    _ledgers(tmp_path)
    out, error = managesnap.live_ledger_positions(lambda name: tmp_path / name)
    assert error is None
    assert _ids(out["meic"]) == {("1", "11", "entry"), ("1", "12", "stop")}  # the paper row is not
    assert _ids(out["meic.other"]) == {("5", "51", "entry")}
    assert _ids(out["flies"]) == {("F1", "21", "entry"), ("F1", "22", "completion"), ("F1", "23", "close")}
    assert _ids(out["bwb"]) == {("B1", "31", "entry"), ("B1", "32", "addon")}
    assert _ids(out["ladder"]) == {("L1", "41", "entry"), ("L1", "42", "close")}
    assert _ids(out["earnings"]) == {("61", "61", "entry")}
    assert "****" not in repr(out) and not any(re.search(r"\d{8}", k) for k in out)


_EARNINGS_LIVE = (
    "CREATE TABLE trades (order_id TEXT, arm TEXT, opened_at REAL, entry_order_id TEXT, exit_order_id TEXT)",
    "CREATE TABLE live_orders (client_id TEXT, broker_order_id TEXT, trade_id TEXT, side TEXT)",
    # 2027-01-15 01:00 UTC is the evening of the 14th in New York
    "INSERT INTO trades VALUES ('E1', 'live:iron_condor', 1799974800.0, '71', NULL)",
    "INSERT INTO live_orders VALUES ('ern.a', '71', 'E1', 'entry')",
    "INSERT INTO live_orders VALUES ('ern.b', '72', 'E1', 'close')",
    "INSERT INTO live_orders VALUES ('ern.c', '73', NULL, 'entry')",
)


def test_the_earnings_live_ledger_is_read_beside_its_historic_one(tmp_path):
    _ledgers(tmp_path)
    _db(tmp_path / "earnings" / "live_trades.db", *_EARNINGS_LIVE)
    out, error = managesnap.live_ledger_positions(lambda name: tmp_path / name)
    assert error is None and out["earnings"]["error"] is None
    assert _ids(out["earnings"]) == {("61", "61", "entry"), ("E1", "71", "entry"), ("E1", "72", "close")}
    live = next(p for p in out["earnings"]["positions"] if p["key"] == "E1")
    assert (live["session"], live["arm"]) == ("2027-01-14", "live:iron_condor")


def test_an_unreadable_earnings_live_ledger_is_an_error_beside_the_history(tmp_path):
    _ledgers(tmp_path)
    (tmp_path / "earnings" / "live_trades.db").write_text("not a database")
    out, _ = managesnap.live_ledger_positions(lambda name: tmp_path / name)
    assert "unreadable" in out["earnings"]["error"]
    assert _ids(out["earnings"]) == {("61", "61", "entry")}


def test_the_earnings_live_columns_exist_in_the_loops_own_ledger():
    source = (REPO / "packages/earnings/src/cherrypick/earnings/live_db.py").read_text(encoding="utf-8")
    orders = source[source.index("CREATE TABLE IF NOT EXISTS live_orders") :].split(");")[0]
    assert all(re.search(rf"\b{c}\b", orders) for c in ("broker_order_id", "trade_id", "side"))
    added = source[source.index("_LIVE_COLUMNS = {") :].split("}")[0]
    assert '"entry_order_id"' in added and '"exit_order_id"' in added


def test_a_missing_ledger_is_none_and_an_unreadable_one_is_its_own_error(tmp_path):
    _ledgers(tmp_path)
    (tmp_path / "bwb" / "live_trades.db").unlink()
    (tmp_path / "flies" / "live_trades.db").write_text("not a database")
    out, error = managesnap.live_ledger_positions(lambda name: tmp_path / name)
    assert error is None
    assert out["bwb"] == {"positions": [], "error": None}
    assert out["flies"]["positions"] == [] and "unreadable" in out["flies"]["error"]
    assert _ids(out["meic"]) and out["meic"]["error"] is None


def test_the_meic_columns_match_the_loops_own_list():
    source = (REPO / "packages/meic/src/cherrypick/meic/live_loop.py").read_text(encoding="utf-8")
    block = source[source.index("_ORDER_ID_COLUMNS = (") :]
    block = block[: block.index(")\n") + 1]
    loop_cols = set(re.findall(r'"(\w+_order_id)"', block))
    assert loop_cols == set(managesnap.MEIC_ORDER_ID_ROLES) - {"ic_order_id"}


def test_entry_closes_reads_each_short_put_days_close(tmp_path):
    store = tmp_path / "history.db"
    _db(
        store,
        "CREATE TABLE bars (symbol TEXT, date TEXT, close REAL)",
        "INSERT INTO bars VALUES ('AAA', '2026-03-02', 101.5)",
        "INSERT INTO bars VALUES ('AAA', '2026-03-03', 99.0)",
    )
    rows = [
        {
            "symbol": "AAA   260320P00100000",
            "underlying_symbol": "AAA",
            "action": "Sell to Open",
            "executed_at": "2026-03-02T15:00:00Z",
        },
        {
            "symbol": "AAA   260320C00110000",
            "underlying_symbol": "AAA",
            "action": "Sell to Open",
            "executed_at": "2026-03-03T15:00:00Z",
        },
    ]
    closes, error = managesnap.entry_closes([rows], db=store)
    assert error is None and closes == {"AAA": {"2026-03-02": 101.5}}
