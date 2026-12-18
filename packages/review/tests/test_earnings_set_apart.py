"""Earnings' return is the strategy arms' own (#2110), as the console's earnings figures are: the past
advisor twins (`advised:<strategy>`) and the filtered arm (`filtered:<strategy>`) are set apart, each
on a line of its own, and `results` still holds the whole ledger."""

import sqlite3
from datetime import datetime

import pytest

from cherrypick.review import facts

DAY = "2026-12-04"


def _earnings_db(path, rows):
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE trades (symbol TEXT, profile TEXT, strategy TEXT, pnl REAL, entry_cost REAL,"
        " exit_cost REAL, closed_at REAL, opened_at REAL, capital_at_risk REAL,"
        " entry_slippage REAL, exit_slippage REAL, entry_context TEXT)"
    )
    closed = datetime.fromisoformat(f"{DAY}T15:00:00").timestamp()
    conn.executemany(
        "INSERT INTO trades VALUES (?,?,?,?,0,0,?,?,?,0,0,NULL)",
        [(sym, arm, strat, pnl, closed, closed - 86400, risk) for sym, arm, strat, pnl, risk in rows],
    )
    conn.commit()
    conn.close()


ROWS = [
    ("AAA", "strat_test:iron_condor", "iron_condor", 50.0, 500.0),
    ("BBB", "strat_test:iron_fly", "iron_fly", -20.0, 500.0),
    ("AAA", "filtered:iron_condor", "iron_condor", 50.0, 500.0),
    ("CCC", "advised:iron_condor", "iron_condor", 400.0, 500.0),
    ("AAA", "exit:protect-breakeven:iron_condor", "iron_condor", 70.0, 500.0),
]


@pytest.fixture
def earnings(tmp_path, monkeypatch):
    db = tmp_path / "paper_trades.db"
    _earnings_db(db, ROWS)
    return facts.build_module_facts("earnings", DAY, db_path=db)


def test_earnings_return_on_risk_is_the_strategy_arms_alone(earnings):
    assert earnings["return"]["net"] == 30.0
    assert earnings["return"]["capital_at_risk"] == 1000.0
    assert earnings["pooled"]["closed"] == 2


def test_the_filtered_arm_and_the_twins_each_have_a_line(earnings):
    lines = earnings["set_apart"]
    assert list(lines) == ["advised", "exit", "filtered"]
    assert lines["exit"]["arms"] == ["exit:protect-breakeven:iron_condor"]
    assert lines["filtered"]["arms"] == ["filtered:iron_condor"]
    assert lines["advised"]["arms"] == ["advised:iron_condor"]


def test_results_stay_the_whole_ledger(earnings):
    assert earnings["results"]["closed"] == 5


@pytest.mark.parametrize(
    ("arm", "group"),
    [
        ("strat_test:iron_condor", None),
        ("filtered:iron_fly", "filtered"),
        ("exit:protect-breakeven:iron_condor", "exit"),
        ("EXIT:x", None),
        ("my-exit:x", None),
        ("advised:iron_condor", "advised"),
        ("FILTERED:x", None),
        ("my-filtered:x", None),
        (None, None),
    ],
)
def test_the_rule(arm, group):
    assert facts.earnings_set_apart_group(arm) == group
