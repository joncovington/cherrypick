"""The filtered arm's paired read (#2110): classes, the two readings kept apart, the interval and the
verdict, over synthetic ledgers."""

import argparse
import json
import sqlite3
from datetime import datetime

import pytest

from cherrypick.earnings import db_paper, filtered_arm, verdict
from cherrypick.earnings import strategy_metrics as metrics

KEEP = {"dispersion": 0.05}
SKIP = {"dispersion": 0.12}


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


def _trade(book, order_id, arm, symbol, day, ctx, pnl=None, risk=1000.0):
    conn = sqlite3.connect(book)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(trades)")]
    row = {
        "order_id": order_id,
        "strategy": "iron_fly",
        "symbol": symbol,
        "expiration": "2027-01-15",
        "legs_json": "[]",
        "entry_credit": 1.0,
        "arm": arm,
        "quantity": 1,
        "capital_at_risk": risk,
        "entry_cost": 0.0,
        "exit_cost": 0.0,
        "entry_context": json.dumps(ctx),
        "opened_at": _ts(day),
        "status": "closed" if pnl is not None else "open",
        "pnl": pnl,
    }
    row = {k: v for k, v in row.items() if k in cols}
    conn.execute(
        f"INSERT INTO trades ({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values())
    )
    conn.commit()
    conn.close()


def _pair(book, n, symbol, day, ctx, control_pnl, arm_pnl=None):
    _trade(book, f"c{n}", "strat_test:iron_fly", symbol, day, ctx, control_pnl)
    if arm_pnl is not None:
        _trade(book, f"filtered-c{n}", "filtered:iron_fly", symbol, day, ctx, arm_pnl)


def _read(book):
    conn = sqlite3.connect(book)
    conn.row_factory = sqlite3.Row
    try:
        return filtered_arm.read(conn, "iron_fly")
    finally:
        conn.close()


def test_each_control_trade_is_classed_and_an_unpaired_arm_row_is_listed(book):
    _pair(book, 1, "AAA", "2026-12-21", KEEP, 50.0, 50.0)
    _pair(book, 2, "BBB", "2026-12-21", SKIP, -200.0)
    _pair(book, 3, "CCC", "2026-12-22", KEEP, 10.0)  # no twin, no skip: undetermined
    _trade(book, "filtered-gone", "filtered:iron_fly", "DDD", "2026-12-22", KEEP, 5.0)
    out = _read(book)
    assert out["classes"] == {"kept": 1, "skipped": 1, "undetermined": 1}
    assert out["undetermined"] == ["c3"]
    assert out["unpaired"] == ["filtered-gone"]


def test_rows_before_the_start_are_not_read(book):
    _pair(book, 1, "AAA", "2026-12-18", KEEP, 50.0, 50.0)
    out = _read(book)
    assert out["classes"] == {"kept": 0, "skipped": 0, "undetermined": 0} and out["unpaired"] == []


def test_skip_effect_and_pair_drift_are_reported_apart(book):
    _pair(book, 1, "AAA", "2026-12-21", KEEP, 50.0, 40.0)  # drift -10
    _pair(book, 2, "BBB", "2026-12-21", SKIP, -200.0)
    out = _read(book)
    assert out["skip_effect"] == {"trades": 1, "control_net": -200.0}
    assert out["pair_drift"] == {"pairs": 1, "net": -10.0}


def test_the_interval_draws_an_event_whole_and_is_deterministic(book):
    # Two strategies' worth of one event: the kept pair and a skipped trade share AAA on 12-21.
    _pair(book, 1, "AAA", "2026-12-21", KEEP, 50.0, 40.0)
    _pair(book, 2, "AAA", "2026-12-21", SKIP, -200.0)
    _pair(book, 3, "BBB", "2026-12-22", SKIP, -100.0)
    first, second = _read(book), _read(book)
    lo, hi = first["difference_interval"]
    # Event sums: AAA = -10 + 200 = 190, BBB = 100; every draw is two events of those.
    assert 200.0 <= lo <= hi <= 380.0
    assert first["difference_interval"] == second["difference_interval"]
    assert first["bootstrap"]["seed"] == verdict.BOOTSTRAP_SEED


def test_the_verdict_waits_for_its_sample(book):
    _pair(book, 1, "AAA", "2026-12-21", SKIP, -200.0)
    assert _read(book)["verdict"] == {"status": "pending", "events": 1, "needed": 70}


def _season(book, skipped_net, arm_win):
    for i in range(70):
        day = f"2027-01-{(i % 28) + 1:02d}"
        if i < 10:
            _pair(book, i, f"S{i}", day, SKIP, skipped_net)
        else:
            _pair(book, i, f"K{i}", day, KEEP, 20.0, 20.0 + arm_win)


def test_a_pass_needs_a_losing_skip_and_a_better_return(book):
    _season(book, -50.0, 0.0)
    assert _read(book)["verdict"] == {"status": "pass", "events": 70, "deciding": "both"}


def test_a_profitable_skip_fails_on_the_skip_effect(book):
    _season(book, 50.0, 0.0)
    assert _read(book)["verdict"]["deciding"] == "skip_effect"


def test_a_worse_return_fails_on_net_over_capital(book):
    _season(book, -1.0, -30.0)
    assert _read(book)["verdict"] == {"status": "fail", "events": 70, "deciding": "net_over_capital_at_risk"}


def test_the_command_line_reads_without_writing(book, capsys):
    _pair(book, 1, "AAA", "2026-12-21", KEEP, 50.0, 50.0)
    assert filtered_arm.main(["--strategy", "iron_fly", "--db", str(book)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["results"][0]["classes"]["kept"] == 1
    with pytest.raises(sqlite3.OperationalError):
        filtered_arm.main(["--db", str(book.parent / "missing.db")])
    assert not (book.parent / "missing.db").exists()
