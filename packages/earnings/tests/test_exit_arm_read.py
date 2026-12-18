"""The exit arm's paired read: pairs, the exit's effect and execution drift apart, the interval and
the verdict, over synthetic ledgers."""

import argparse
import json
import sqlite3
from datetime import datetime

import pytest

from cherrypick.earnings import db_paper, exit_arm, verdict
from cherrypick.earnings import strategy_metrics as metrics

ARM = "exit:protect-breakeven:iron_condor"
CONTROL = "strat_test:iron_condor"


@pytest.fixture
def book(tmp_path, monkeypatch):
    path = tmp_path / "paper_trades.db"
    monkeypatch.setattr(db_paper, "DB_PATH", path)
    monkeypatch.setattr(metrics, "DB_PATH", path)
    monkeypatch.setattr(metrics, "PAPER_DB_PATH", path)
    db_paper.cmd_init_db(argparse.Namespace())
    return path


def _ts(day):
    return datetime.fromisoformat(f"{day}T15:40:00").replace(tzinfo=verdict.ET).timestamp()


def _trade(book, order_id, arm, symbol, day, pnl=None, reason=None, risk=1000.0):
    conn = sqlite3.connect(book)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(trades)")]
    row = {
        "order_id": order_id,
        "strategy": "iron_condor",
        "symbol": symbol,
        "expiration": "2027-01-15",
        "legs_json": "[]",
        "entry_credit": 1.0,
        "arm": arm,
        "quantity": 1,
        "capital_at_risk": risk,
        "entry_cost": 0.0,
        "exit_cost": 0.0,
        "opened_at": _ts(day),
        "status": "closed" if pnl is not None else "open",
        "pnl": pnl,
        "exit_reason": reason,
    }
    row = {k: v for k, v in row.items() if k in cols}
    conn.execute(
        f"INSERT INTO trades ({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values())
    )
    conn.commit()
    conn.close()


def _pair(book, n, symbol, day, control_pnl, arm_pnl=None, arm_reason="profit_target"):
    _trade(book, f"c{n}", CONTROL, symbol, day, control_pnl, "profit_target")
    if arm_pnl is not None:
        _trade(book, f"exit-protect-breakeven-c{n}", ARM, symbol, day, arm_pnl, arm_reason)


def _read(book):
    conn = sqlite3.connect(book)
    conn.row_factory = sqlite3.Row
    try:
        return exit_arm.read(conn)
    finally:
        conn.close()


def test_each_control_trade_is_paired_or_undetermined_and_an_unpaired_arm_row_is_listed(book):
    _pair(book, 1, "AAA", "2026-12-21", 50.0, 50.0)
    _pair(book, 2, "BBB", "2026-12-21", 30.0)  # no twin
    _trade(book, "exit-protect-breakeven-zz", ARM, "CCC", "2026-12-22", 10.0)
    out = _read(book)
    assert out["classes"] == {"paired": 1, "undetermined": 1}
    assert out["undetermined"] == ["c2"]
    assert out["unpaired"] == ["exit-protect-breakeven-zz"]


def test_rows_before_the_start_are_not_read(book):
    _pair(book, 1, "AAA", "2026-12-18", 50.0, 50.0)
    out = _read(book)
    assert out["classes"] == {"paired": 0, "undetermined": 0} and out["control"]["closed"] == 0


def test_the_exit_s_effect_and_execution_drift_are_reported_apart(book):
    _pair(book, 1, "AAA", "2026-12-21", -300.0, 0.0, "protect_breakeven")  # the exit saved 300
    _pair(book, 2, "BBB", "2026-12-21", 50.0, 48.0)  # same exit, 2 of drift
    out = _read(book)
    assert out["changed"] == {"pairs": 1, "net_difference": 300.0}
    assert out["same_exit"] == {"pairs": 1, "net_difference": -2.0}


def test_the_interval_draws_an_event_whole_and_is_deterministic(book):
    _pair(book, 1, "AAA", "2026-12-21", -300.0, 0.0, "protect_breakeven")
    _pair(book, 2, "BBB", "2026-12-22", 50.0, 40.0)
    first, second = _read(book), _read(book)
    lo, hi = first["difference_interval"]
    assert -20.0 <= lo <= hi <= 600.0
    assert first["difference_interval"] == second["difference_interval"]
    assert first["bootstrap"]["seed"] == verdict.BOOTSTRAP_SEED


def test_the_verdict_waits_for_its_sample(book):
    _pair(book, 1, "AAA", "2026-12-21", 50.0, 50.0)
    assert _read(book)["verdict"] == {"status": "pending", "events": 1, "needed": 70}


def _season(book, saved, drift):
    for i in range(70):
        day = f"2027-01-{(i % 28) + 1:02d}"
        if i < 10:
            _pair(book, i, f"S{i}", day, -100.0, -100.0 + saved, "protect_breakeven")
        else:
            _pair(book, i, f"K{i}", day, 20.0, 20.0 + drift)


def test_a_pass_needs_the_exit_to_help_and_a_better_return(book):
    _season(book, 80.0, 0.0)
    assert _read(book)["verdict"] == {"status": "pass", "events": 70, "deciding": "both"}


def test_an_exit_that_cost_money_fails_on_its_effect(book):
    _season(book, -20.0, 0.0)
    assert _read(book)["verdict"]["deciding"] == "exit_effect"


def test_a_worse_return_fails_on_net_over_capital(book):
    _season(book, 10.0, -30.0)
    assert _read(book)["verdict"] == {"status": "fail", "events": 70, "deciding": "net_over_capital_at_risk"}


def test_the_command_line_reads_without_writing(book, capsys):
    _pair(book, 1, "AAA", "2026-12-21", 50.0, 50.0)
    assert exit_arm.main(["--db", str(book)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["result"]["classes"]["paired"] == 1
    with pytest.raises(sqlite3.OperationalError):
        exit_arm.main(["--db", str(book.parent / "missing.db")])
    assert not (book.parent / "missing.db").exists()
