"""Declared entry hypotheses, scored forward over the strat_test books.

The season review that proposed these chose each threshold on the same trades it would be judged on,
so those rows are `design` and never reach the pass rule. Only rows opened on or after the declaration
date count, and the verdict stays `pending` until the declared sample is reached.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from cherrypick.earnings import entry_hypotheses as eh

ET = ZoneInfo("America/New_York")
FWD = "2027-01-11"  # after every declaration date
OLD = "2026-11-02"  # before it


def _ts(day: str) -> float:
    return datetime.strptime(f"{day} 15:45", "%Y-%m-%d %H:%M").replace(tzinfo=ET).timestamp()


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute(
        "CREATE TABLE trades (order_id TEXT, symbol TEXT, strategy TEXT, arm TEXT, status TEXT, opened_at REAL,"
        " pnl REAL, entry_cost REAL, exit_cost REAL, settlement_fees REAL, capital_at_risk REAL,"
        " hold_days INTEGER, entry_context TEXT)"
    )
    return c


_n = iter(range(10_000))


def _trade(
    conn, *, strategy="iron_condor", day=FWD, pnl=100.0, risk=1000.0, arm=None, hold=1, symbol=None, **ctx
):
    base = {
        "dispersion": 0.03,
        "iv_rv_ratio": 1.5,
        "implied_vs_avg_actual": 1.0,
        "front_expiration_days": 3,
        "expected_move_method": "event_variance",
    }
    base.update(ctx)
    i = next(_n)
    conn.execute(
        "INSERT INTO trades VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            f"T{i}",
            symbol or f"S{i}",
            strategy,
            arm or f"strat_test:{strategy}",
            "closed",
            _ts(day),
            pnl,
            0.0,
            0.0,
            0.0,
            risk,
            hold,
            json.dumps(base),
        ),
    )


@pytest.mark.parametrize(
    "name, strategy, skip_ctx, keep_ctx",
    [
        ("dispersion_ge_0.10", "iron_condor", {"dispersion": 0.10}, {"dispersion": 0.099}),
        ("dispersion_ge_0.10", "iron_fly", {"dispersion": 0.12}, {"dispersion": 0.05}),
        (
            "cheap_options",
            "iron_condor",
            {"iv_rv_ratio": 1.2, "implied_vs_avg_actual": 0.8},
            {"iv_rv_ratio": 1.2, "implied_vs_avg_actual": 0.95},
        ),
        ("risk_ge_2500", "iron_condor", {"risk": 2500.0}, {"risk": 2499.0}),
        ("risk_lt_500", "iron_condor", {"risk": 499.0}, {"risk": 500.0}),
        ("risk_lt_1500", "iron_fly", {"risk": 1499.0}, {"risk": 1500.0}),
    ],
)
def test_each_hypothesis_skips_exactly_its_band(conn, name, strategy, skip_ctx, keep_ctx):
    _trade(conn, strategy=strategy, **skip_ctx)
    _trade(conn, strategy=strategy, **keep_ctx)
    h = eh.score(conn, strategy)["hypotheses"][name]
    assert h["forward"]["skipped"]["n"] == 1
    assert h["forward"]["kept"]["n"] == 1


def test_a_missing_covariate_is_unscored(conn):
    _trade(conn, implied_vs_avg_actual=None)
    h = eh.score(conn, "iron_condor")["hypotheses"]["cheap_options"]["forward"]
    assert (h["kept"]["n"], h["skipped"]["n"], h["unscored"]["n"]) == (0, 0, 1)


def test_the_three_groups_partition_the_arm(conn):
    _trade(conn, dispersion=0.2)
    _trade(conn, dispersion=0.01)
    _trade(conn, dispersion=None)
    for h in eh.score(conn, "iron_condor")["hypotheses"].values():
        f = h["forward"]
        assert f["kept"]["n"] + f["skipped"]["n"] + f["unscored"]["n"] == 3


def test_design_rows_never_reach_the_pass_rule(conn):
    for _ in range(80):
        _trade(conn, day=OLD, dispersion=0.2, pnl=-500.0)
    h = eh.score(conn, "iron_condor")["hypotheses"]["dispersion_ge_0.10"]
    assert h["design"]["skipped"]["n"] == 80
    assert h["forward"]["skipped"]["n"] == 0
    assert h["verdict"] == {"status": "pending", "events": 0, "needed": eh.SAMPLE_EVENTS}


def test_a_history_book_is_never_scored(conn):
    _trade(conn, arm="advised:pead-gate-off:iron_condor")
    h = eh.score(conn, "iron_condor")["hypotheses"]["dispersion_ge_0.10"]
    assert h["forward"]["kept"]["n"] == 0


def test_results_are_grouped_by_expected_move_method(conn):
    _trade(conn, expected_move_method="straddle_fallback")
    _trade(conn)
    by = eh.score(conn, "iron_condor")["hypotheses"]["dispersion_ge_0.10"]["forward"]["by_method"]
    assert set(by) == {"straddle_fallback", "event_variance"}


def test_the_verdict_is_pending_below_the_sample(conn):
    for _ in range(eh.SAMPLE_EVENTS - 1):
        _trade(conn)
    v = eh.score(conn, "iron_condor")["hypotheses"]["dispersion_ge_0.10"]["verdict"]
    assert v["status"] == "pending"


def test_the_pass_rule_at_the_sample(conn):
    for i in range(eh.SAMPLE_EVENTS):
        if i < 10:
            _trade(conn, dispersion=0.2, pnl=-300.0)
        else:
            _trade(conn, pnl=100.0)
    v = eh.score(conn, "iron_condor")["hypotheses"]["dispersion_ge_0.10"]["verdict"]
    assert v["status"] == "pass"


def test_dte_is_reported_as_a_cross_tab_without_a_verdict(conn):
    _trade(conn, front_expiration_days=2, hold=1)
    tab = eh.score(conn, "iron_condor")["dte_cross_tab"]
    assert tab == [{"front_expiration_days": 2, "weekday": "Mon", "hold_days": 1, "n": 1, "net": 100.0}]
    assert "verdict" not in json.dumps(tab)


def test_the_verb_creates_no_ledger(tmp_path):
    missing = tmp_path / "paper_trades.db"
    with pytest.raises(sqlite3.OperationalError):
        eh.main(["--db", str(missing)])
    assert not missing.exists()
