"""The live ledger: its own file, paper's tables, no account number, one selection a session."""

import json
import sqlite3

import pytest
from cherrypick.core import home

from cherrypick.earnings import live_db, paths


@pytest.fixture
def conn(tmp_path):
    c = live_db.connect(str(tmp_path / "live_trades.db"))
    yield c
    c.close()


def test_the_file_is_its_own_and_follows_no_paper_override(tmp_path, monkeypatch):
    path = live_db.ledger_path()
    assert path.endswith("live_trades.db") and path.startswith(str(home.home()))
    assert path not in (str(paths.paper_db_path()), str(paths.live_db_path()))
    monkeypatch.setenv("EARNINGS_DATA_DIR", str(tmp_path / "elsewhere"))
    assert live_db.ledger_path() == path


def test_a_read_only_open_creates_nothing(tmp_path):
    missing = tmp_path / "none.db"
    with pytest.raises((sqlite3.OperationalError, FileNotFoundError)):
        live_db.connect_ro(str(missing)).execute("SELECT 1 FROM trades")
    assert not missing.exists()


def test_it_carries_papers_position_tables_and_opens_twice(tmp_path):
    from cherrypick.earnings import db_paper

    path = str(tmp_path / "live_trades.db")
    live_db.connect(path).close()
    c = live_db.connect(path)
    paper = sqlite3.connect(":memory:")
    paper.executescript(db_paper._DDL)
    for table in ("trades", "position_marks", "management_events", "open_leg_symbols"):
        want = {r[1] for r in paper.execute(f"PRAGMA table_info({table})")}
        assert want and want <= {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
    c.close()


TRADE = {"order_id": "T1", "strategy": "iron_condor", "symbol": "AAA", "expiration": "2027-01-15"}


def test_a_trade_is_saved_then_updated_under_the_live_arm(conn):
    live_db.save_trade(conn, {**TRADE, "arm": "strat_test:iron_condor", "opened_at": 1.0})
    live_db.save_trade(conn, {"order_id": "T1", "entry_credit": 3.0})
    [t] = live_db.open_trades(conn)
    assert (t["arm"], t["entry_credit"], t["symbol"]) == ("live:iron_condor", 3.0, "AAA")
    live_db.save_trade(conn, {"order_id": "T1", "status": "closed", "closed_at": 2.0})
    assert live_db.open_trades(conn) == []


def test_a_position_marked_stranded_is_still_open(conn):
    live_db.save_trade(conn, {**TRADE, "opened_at": 1.0, "status": "stranded"})
    assert len(live_db.open_trades(conn)) == 1


ORDER = {
    "client_id": "ern.e.AAA.20270114.0.300",
    "side": "entry",
    "symbol": "AAA",
    "session_date": "2027-01-14",
    "limit_price": 3.0,
    "state": "working",
}


def test_no_account_number_is_ever_stored(conn):
    live_db.save_order(conn, {**ORDER, "account": "XY000001234"})
    live_db.save_trade(conn, {**TRADE, "account": "XY000001234"})
    secret = {"account_number": "XY000001234"}
    live_db.save_order(conn, {"client_id": ORDER["client_id"], "spec_json": json.dumps(secret)})
    live_db.record_decision(conn, session="2027-01-14", mode="dry_run", action="x", detail=secret)
    live_db.latch_selection(conn, "2027-01-14", secret)
    live_db.save_order(conn, {"client_id": ORDER["client_id"], "account": "XY000001234"})
    assert "XY00000" not in "\n".join(conn.iterdump())
    assert live_db.working_orders(conn)[0]["account"] == "****1234"


def test_working_orders_are_those_the_broker_has_not_ended(conn):
    live_db.save_order(conn, {**ORDER, "broker_order_id": "9"})
    live_db.save_order(conn, {**ORDER, "client_id": "ern.x.AAA.20270114.0.100", "side": "close"})
    assert [o["side"] for o in live_db.working_orders(conn, "entry")] == ["entry"]
    live_db.save_order(conn, {"client_id": ORDER["client_id"], "state": "filled", "final": 1})
    assert [o["side"] for o in live_db.working_orders(conn)] == ["close"]
    assert live_db.known_order_ids(conn) == ["9"]


def test_a_client_id_never_changes_its_broker_order(conn):
    live_db.save_order(conn, {**ORDER, "broker_order_id": "9"})
    live_db.save_order(conn, {"client_id": ORDER["client_id"], "broker_order_id": 9, "state": "filled"})
    with pytest.raises(ValueError, match="another broker order"):
        live_db.save_order(conn, {**ORDER, "broker_order_id": "10"})
    assert live_db.known_order_ids(conn) == ["9"]


def test_the_first_selection_of_a_session_stands(conn):
    assert live_db.selection(conn, "2027-01-14") is None
    assert live_db.latch_selection(conn, "2027-01-14", {"selected": ["AAA"]}) is True
    assert live_db.latch_selection(conn, "2027-01-14", {"selected": ["BBB"]}) is False
    assert live_db.selection(conn, "2027-01-14") == {"selected": ["AAA"]}


def test_a_decision_is_journaled_with_its_reason(conn):
    live_db.record_decision(
        conn,
        session="2027-01-14",
        mode="dry_run",
        action="refused",
        symbol="AAA",
        reason="trade_cap",
        detail={"worst_case": 730.0},
    )
    [d] = conn.execute("SELECT * FROM live_decisions").fetchall()
    assert (d["action"], d["reason"], d["detail_json"]) == ("refused", "trade_cap", '{"worst_case": 730.0}')
