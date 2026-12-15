"""The ledger's floor_settled column: additive and nullable, so a ledger written before it opens and its rows
read as measured, and the arm's totals set the floor-settled trades beside the whole net. Invented rows."""

from __future__ import annotations

import sqlite3

import pytest
from cherrypick.core import floortotals

from cherrypick.automations import analytics, db

OLD_COLUMNS = (
    "position_id TEXT, arm TEXT, symbol TEXT, entry_session TEXT, expiration TEXT, entry_value REAL, "
    "entry_json TEXT, exit_session TEXT, status TEXT, "
    "net_pnl REAL, gross_pnl REAL, fees REAL, settlement REAL, slippage REAL, net_stress REAL, net_mid REAL"
)


def _insert(conn, pid, net, *, floor=None, with_column=True):
    cols = "position_id, arm, symbol, entry_session, expiration, entry_value, entry_json, exit_session, "
    cols += "status, net_pnl, gross_pnl, fees, settlement, slippage, net_stress, net_mid"
    vals = [pid, "cal", "SPX", "2026-01-02", "2026-01-16", 0.0, "{}", "2026-02-02", "closed"]
    vals += [net, net, 0.0, 0.0, 0.0, net, net]
    if with_column:
        cols += ", floor_settled"
        vals.append(floor)
    conn.execute(f"INSERT INTO automations_positions ({cols}) VALUES ({','.join('?' * len(vals))})", vals)
    conn.commit()


def _old_ledger():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(f"CREATE TABLE automations_positions ({OLD_COLUMNS})")
    return conn


def test_a_ledger_from_before_the_column_reads_every_row_as_measured():
    conn = _old_ledger()
    _insert(conn, "a", 10.0, with_column=False)
    _insert(conn, "b", -4.0, with_column=False)
    line = analytics.summary(conn)["combined"]
    assert (line["net"], line["floor_settled"], line["net_priced"]) == (6.0, 0, 6.0)


def test_opening_an_old_ledger_adds_the_nullable_column_and_changes_no_row(tmp_path):
    path = str(tmp_path / "old.db")
    old = sqlite3.connect(path)
    old.execute(f"CREATE TABLE automations_positions ({OLD_COLUMNS})")
    old.execute("INSERT INTO automations_positions (position_id, arm, net_pnl) VALUES ('a', 'cal', 5.0)")
    old.commit()
    old.close()
    conn = db.connect(path)
    row = conn.execute("SELECT * FROM automations_positions").fetchone()
    assert "floor_settled" in row.keys() and row["floor_settled"] is None and row["net_pnl"] == 5.0
    assert db.stale_writer_columns(conn) == []


def test_the_arm_line_sets_floor_settled_trades_beside_the_whole_net(tmp_path):
    conn = db.connect(str(tmp_path / "paper.db"))
    _insert(conn, "a", 100.0)
    _insert(conn, "b", -400.0, floor=1)
    _insert(conn, "c", -20.0, floor=None)
    line = analytics.summary(conn)["arms"]["cal"]
    assert (line["trades"], line["net"], line["floor_settled"], line["net_priced"]) == (3, -320.0, 1, 80.0)
    assert line["net"] == pytest.approx(line["net_priced"] + -400.0)


def test_the_arm_line_counts_each_modeled_kind_and_only_the_floor_leaves_net_priced(tmp_path):
    """A close on a stand-in quote or beyond the band is counted under `modeled` and stays inside
    `net_priced`; a line with no modeled close has no `modeled` key."""
    conn = db.connect(str(tmp_path / "paper.db"))
    _insert(conn, "a", 100.0)
    assert "modeled" not in analytics.summary(conn)["arms"]["cal"]
    _insert(conn, "b", -400.0, floor=1)
    _insert(conn, "c", -20.0)
    conn.execute("UPDATE automations_positions SET estimated = 1, bounded = 1 WHERE position_id = 'c'")
    conn.execute("UPDATE automations_positions SET estimated = 1 WHERE position_id = 'a'")
    conn.commit()
    line = analytics.summary(conn)["arms"]["cal"]
    assert line["modeled"] == {"floor_settled": 1, "estimated": 2, "bounded": 1}
    assert (line["net"], line["floor_settled"], line["net_priced"]) == (-320.0, 1, 80.0)


def test_the_helper_is_the_only_place_the_ledger_line_decides(monkeypatch, tmp_path):
    conn = db.connect(str(tmp_path / "paper.db"))
    _insert(conn, "a", 100.0)
    assert analytics.summary(conn)["combined"]["floor_settled"] == 0
    monkeypatch.setattr(floortotals, "is_floor", lambda row: True)
    line = analytics.summary(conn)["combined"]
    assert line["floor_settled"] == 1 and line["net_priced"] is None


def _trade(**marks):
    return {
        "exit_kind": "stop", "exit_session": "2026-02-02", "exit_minute": 700, "exit_mid": -1.0,
        "gross": 10.0, "fees": 1.0, "settlement": 0.0,
        "slippage": {"verdict": 1.0, "stress": 2.0}, "net": {"verdict": 8.0, "stress": 7.0, "mid": 9.0},
        **marks,
    }  # fmt: skip


def _fields(trade):
    from datetime import datetime

    from cherrypick.automations import paper_loop

    return paper_loop._close_fields(
        {"entry_value": 0.0}, trade, spot=6000.0, when=datetime(2026, 2, 2, 11, 40), source="test"
    )


def test_the_paper_ledger_keeps_every_modeled_kind_the_trade_carries():
    f = _fields(_trade(floor_settled=True, estimated=True, bounded=True))
    assert (f["floor_settled"], f["estimated"], f["bounded"]) == (1, 1, 1)
    only = _fields(_trade(bounded=True))
    assert (only["floor_settled"], only["estimated"], only["bounded"]) == (None, None, 1)
    plain = _fields(_trade())
    assert (plain["floor_settled"], plain["estimated"], plain["bounded"]) == (None, None, None)


def test_a_replay_only_kind_has_no_ledger_column():
    """Paper settles only on a posted close, so `no_official_close` never reaches the ledger."""
    f = _fields(_trade(no_official_close=True))
    assert "no_official_close" not in f


def test_opening_an_old_ledger_adds_the_estimated_and_bounded_columns_null(tmp_path):
    path = str(tmp_path / "old.db")
    old = sqlite3.connect(path)
    old.execute(f"CREATE TABLE automations_positions ({OLD_COLUMNS})")
    old.execute("INSERT INTO automations_positions (position_id, arm, net_pnl) VALUES ('a', 'cal', 5.0)")
    old.commit()
    old.close()
    conn = db.connect(path)
    row = conn.execute("SELECT * FROM automations_positions").fetchone()
    assert row["estimated"] is None and row["bounded"] is None and row["net_pnl"] == 5.0
    assert db.stale_writer_columns(conn) == []
