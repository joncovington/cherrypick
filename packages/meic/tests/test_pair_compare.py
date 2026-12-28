"""`pair-compare`: a paper pair's condors beside paper's `live-shadow` and the main live account's."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing

import pytest
from test_live_account import mem_keyring, restore  # noqa: F401 -- fixtures
from test_live_pairs import SUITE

from cherrypick.meic import cli, paper, paths

PAIR = "alpaca.paper"


def _ledger(path, arm, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    assert paper._db(["init_db"], str(path)).get("ok") is not False
    with closing(sqlite3.connect(path)) as con, con:
        names = [r[1] for r in con.execute("PRAGMA table_info(ic_trades)")]
        arm_column = "arm" if "arm" in names else "risk_profile"
        for i, row in enumerate(rows):
            full = {
                "ic_order_id": f"{arm}-{i}", arm_column: arm, "symbol": "SPX", "wing_width": 5, "quantity": 1,
                "entry_time": f"{row['trade_date']} 14:0{i}:00", "net_credit": 1.0, "status": "expired",
                "expiration": row["trade_date"], "created_at": "x", "updated_at": "x", "put_strike": 5800, "call_strike": 5900,
                **row,
            }  # fmt: skip
            full = {k: v for k, v in full.items() if k in names}
            con.execute(
                f"INSERT INTO ic_trades ({', '.join(full)}) VALUES ({', '.join('?' * len(full))})",
                list(full.values()),
            )


@pytest.fixture
def books(restore, mem_keyring, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path))
    monkeypatch.setenv("MEIC_DATA_DIR", str(tmp_path / "data" / "meic"))
    (tmp_path / "config").mkdir()
    (tmp_path / "config.json").write_text(json.dumps(SUITE), encoding="utf-8")
    block = {"symbol": "SPX", "arm": "pm-200", "max_open_bp_dollars": 900, "stage": "on"}
    doc = {
        "live": {"symbol": "SPX", "arm": "pm-200", "max_open_bp_dollars": 500, "dry_run": True},
        "live_accounts": {PAIR: {**block, "enabled": True, "start_date": "2026-07-02"}},
    }
    (tmp_path / "config" / "meic.json").write_text(json.dumps(doc), encoding="utf-8")
    data = tmp_path / "data" / "meic"
    fee = {"pnl": 100, "fees": 4.5, "fees_source": "modeled_alpaca"}
    _ledger(
        data / PAIR / "meic_trades.db",
        "live",
        [
            {"trade_date": "2026-07-01", **fee},  # before start_date
            {"trade_date": "2026-07-02", **fee},
            {"trade_date": "2026-07-03", **fee, "put_stop_cost": 2.0, "status": "stopped", "pnl": -150},
            {"trade_date": "2026-07-06", **fee},
            {"trade_date": "2026-07-07", "status": "open", "pnl": None, "fees": 1.0},
            {"trade_date": "2026-07-08", "status": "cancelled", "pnl": 0, "fees": 0},
        ],
    )
    _ledger(
        data / PAIR / "trial" / "meic_trades.db",
        "live",
        [{"trade_date": "2026-07-02", "pnl": 9999, "fees": 0}],
    )
    _ledger(
        paths.paper_db_path(),
        "live-shadow",
        [
            {"trade_date": "2026-07-02", "pnl": 90, "fees": 6},
            {"trade_date": "2026-07-03", "pnl": 80, "fees": 6, "put_strike": 5790},
            {"trade_date": "2026-07-07", "pnl": 10, "fees": 6},
            {"trade_date": "2026-07-08", "pnl": 10, "fees": 6},
        ],
    )
    _ledger(data / "meic_trades.db", "live", [{"trade_date": "2026-07-02", "pnl": 95, "fees": 7}])
    return tmp_path


def _digest(root):
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob("*.db")}


def _run(capsys, *argv):
    capsys.readouterr()
    rc = cli.main(["pair-compare", *argv])
    return rc, json.loads(capsys.readouterr().out)


def test_the_three_venues_side_by_side(books, capsys):
    before = _digest(books)
    rc, said = _run(capsys, "--login", PAIR)
    assert rc == 0 and _digest(books) == before
    assert {s["session"]: s["verdict"] for s in said["sessions"]} == {
        "2026-07-02": "same_strikes",
        "2026-07-03": "different_strikes",
        "2026-07-06": "only_pair",
        "2026-07-07": "same_strikes",
        "2026-07-08": "only_paper",
    }
    stopped = said["sessions"][1]["pair"][0]
    assert (stopped["put_side"], stopped["call_side"]) == ("stopped", "expired")
    assert (stopped["fees"], stopped["fees_source"], stopped["net_pnl"]) == (4.5, "modeled_alpaca", -154.5)
    # The sessions both traded: 2, 3 and 7 July. The one still open is counted, not scored.
    assert said["totals"] == {
        "sessions": 3,
        "pair": {"condors": 3, "unfinished": 1, "net_pnl": -59.0},
        "paper": {"condors": 3, "unfinished": 0, "net_pnl": 162.0},
        "main": {"condors": 1, "unfinished": 0, "net_pnl": 88.0},
    }
    assert said["block_differs"] == {"max_open_bp_dollars": {"pair": 900, "live": 500}}


def test_since_narrows_and_never_widens(books, capsys):
    assert _run(capsys, "--login", PAIR, "--since", "2026-07-06")[1]["totals"]["sessions"] == 1
    assert _run(capsys, "--login", PAIR, "--since", "2026-01-01")[1]["since"] == "2026-07-02"


def test_a_real_account_is_refused(books, capsys):
    rc, said = _run(capsys, "--login", "margin")
    assert rc == 0 and said["ok"] is False and "not a paper pair" in said["error"]
