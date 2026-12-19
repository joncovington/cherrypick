"""Tests for the unified cross-module paper P&L report (orchestrator.report).

Read-only lane: builds tiny temp paper DBs in each of the two wired schemas and asserts the report
computes net-of-cost P&L, win rates, and the per-profile breakdown, and that a missing/unknown DB is
reported rather than fatal.
"""

import sqlite3

import pytest

from cherrypick.orchestrator import report

pytestmark = pytest.mark.unit


def _meic_db(path, rows):
    """rows: (symbol, risk_profile, pnl, fees, exit_time)."""
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE ic_trades (id INTEGER PRIMARY KEY, symbol TEXT, risk_profile TEXT, "
        "pnl REAL, fees REAL, exit_time TEXT)"
    )
    conn.executemany(
        "INSERT INTO ic_trades (symbol, risk_profile, pnl, fees, exit_time) VALUES (?, ?, ?, ?, ?)", rows
    )
    conn.commit()
    conn.close()


def _earnings_db(path, rows, open_rows=None):
    """rows: (symbol, profile, strategy, pnl, entry_cost, exit_cost, closed_at) — closed trades.
    open_rows: (symbol, profile, strategy, capital_at_risk, opened_at) — still-open positions
    (closed_at stays NULL). The table carries capital_at_risk/opened_at to match the real schema so
    the open-position reader can be exercised."""
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE trades (order_id INTEGER PRIMARY KEY, symbol TEXT, profile TEXT, strategy TEXT, "
        "pnl REAL, entry_cost REAL, exit_cost REAL, closed_at REAL, capital_at_risk REAL, opened_at REAL)"
    )
    conn.executemany(
        "INSERT INTO trades (symbol, profile, strategy, pnl, entry_cost, exit_cost, closed_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    if open_rows:
        conn.executemany(
            "INSERT INTO trades (symbol, profile, strategy, capital_at_risk, opened_at) "
            "VALUES (?, ?, ?, ?, ?)",
            open_rows,
        )
    conn.commit()
    conn.close()


def _cfg(tmp_path, meic_db="paper.db", earnings_db="paper.db", meic_dir="meic", earnings_dir="earn"):
    (tmp_path / meic_dir).mkdir(exist_ok=True)
    (tmp_path / earnings_dir).mkdir(exist_ok=True)
    return {
        "capabilities": {"claude": True, "dolt": True},
        "modules": {
            "meic": {
                "enabled": True,
                "path": str(tmp_path / meic_dir),
                "paper": {"paper_db": meic_db, "trade_schema": "meic_ic"},
            },
            "earnings": {
                "enabled": True,
                "path": str(tmp_path / earnings_dir),
                "paper": {"paper_db": earnings_db, "trade_schema": "earnings"},
            },
        },
    }


def test_report_unifies_pnl_net_of_costs_across_modules(tmp_path):
    cfg = _cfg(tmp_path)
    # MEIC: net = pnl - fees. Two closed trades: +100-5=95 (win), -40-5=-45 (loss). One open (skipped).
    _meic_db(
        tmp_path / "meic" / "paper.db",
        [
            ("SPX", "conservative", 100.0, 5.0, "2026-07-10T15:45"),
            ("SPX", "aggressive", -40.0, 5.0, "2026-07-10T15:46"),
            ("SPX", "conservative", 999.0, 5.0, None),  # open -> excluded
        ],
    )
    # Earnings: net = pnl - entry_cost - exit_cost. One closed: 60-4-3=53 (win). One open (skipped).
    _earnings_db(
        tmp_path / "earn" / "paper.db",
        [
            ("AAPL", "balanced", "iron_fly", 60.0, 4.0, 3.0, 1_700_000_000.0),
            ("MSFT", "balanced", "iron_fly", 20.0, 2.0, None, None),  # open -> excluded
        ],
    )

    out = report.run(cfg)
    assert out["ok"] is True

    meic = out["modules"]["meic"]
    assert meic["ok"] and meic["trades"] == 2
    assert meic["net_pnl"] == 50.0  # 95 + (-45)
    assert meic["wins"] == 1 and meic["losses"] == 1
    assert meic["by_profile"]["conservative"]["net_pnl"] == 95.0
    assert meic["by_profile"]["aggressive"]["net_pnl"] == -45.0

    earn = out["modules"]["earnings"]
    assert earn["ok"] and earn["trades"] == 1
    assert earn["net_pnl"] == 53.0
    assert earn["by_profile"]["balanced"]["trades"] == 1

    # Suite total spans both modules: 50 + 53 = 103 over 3 trades.
    assert out["suite"]["trades"] == 3
    assert out["suite"]["net_pnl"] == 103.0


def test_report_untagged_rows_group_under_module_sentinel(tmp_path):
    cfg = _cfg(tmp_path)
    _meic_db(tmp_path / "meic" / "paper.db", [("SPX", None, 10.0, 1.0, "t")])  # NULL -> unassigned
    _earnings_db(tmp_path / "earn" / "paper.db", [("AAPL", None, "x", 5.0, 0.0, 0.0, 1.0)])  # -> default
    out = report.run(cfg)
    assert "unassigned" in out["modules"]["meic"]["by_profile"]
    assert "default" in out["modules"]["earnings"]["by_profile"]


def test_report_missing_db_is_reported_not_fatal(tmp_path):
    cfg = _cfg(tmp_path)
    _meic_db(tmp_path / "meic" / "paper.db", [("SPX", "conservative", 10.0, 1.0, "t")])
    # earnings DB never created
    out = report.run(cfg)
    assert out["ok"] is True
    assert out["modules"]["meic"]["ok"] is True
    assert out["modules"]["earnings"]["ok"] is False
    assert "not found" in out["modules"]["earnings"]["reason"]
    # suite still reflects the module that could be read
    assert out["suite"]["trades"] == 1


def test_report_empty_db_read_failure_is_not_fatal(tmp_path):
    cfg = _cfg(tmp_path)
    # A DB file with no ic_trades table -> reader raises sqlite3.Error -> reported, not fatal.
    (tmp_path / "meic" / "paper.db").write_bytes(b"")
    _earnings_db(tmp_path / "earn" / "paper.db", [("AAPL", "balanced", "x", 5.0, 0.0, 0.0, 1.0)])
    out = report.run(cfg)
    assert out["ok"] is True
    assert out["modules"]["meic"]["ok"] is False
    assert out["modules"]["earnings"]["ok"] is True


def test_report_unknown_schema_reported(tmp_path):
    cfg = _cfg(tmp_path)
    cfg["modules"]["meic"]["paper"]["trade_schema"] = "mystery"
    out = report.run(cfg)
    assert out["modules"]["meic"]["ok"] is False
    assert "unknown schema" in out["modules"]["meic"]["reason"]


def test_report_session_filter_restricts_to_one_day(tmp_path):
    cfg = _cfg(tmp_path)
    _meic_db(
        tmp_path / "meic" / "paper.db",
        [
            ("SPX", "conservative", 100.0, 0.0, "2026-07-10T15:45"),  # session 2026-07-10
            ("SPX", "conservative", -30.0, 0.0, "2026-07-11T15:45"),  # session 2026-07-11
        ],
    )
    # Earnings epoch's local session comes from the same helper the reader uses, so the assertion
    # is tz-independent (1.7e9 is 2023-11-14, distinct from either MEIC day above).
    ep = 1_700_000_000.0
    earnings_session = report._session_from_epoch(ep)
    _earnings_db(tmp_path / "earn" / "paper.db", [("AAPL", "balanced", "iron_fly", 60.0, 0.0, 0.0, ep)])

    # No filter -> all-time, all three closed trades.
    assert report.run(cfg)["suite"]["trades"] == 3

    # Filter to the MEIC 07-10 session only.
    day = report.run(cfg, session="2026-07-10")
    assert day["session"] == "2026-07-10"
    assert day["modules"]["meic"]["trades"] == 1
    assert day["modules"]["meic"]["net_pnl"] == 100.0
    assert day["modules"]["earnings"]["trades"] == 0
    assert day["suite"]["trades"] == 1

    # Filter to the earnings session -> only the earnings trade.
    eday = report.run(cfg, session=earnings_session)
    assert eday["modules"]["earnings"]["trades"] == 1
    assert eday["modules"]["meic"]["trades"] == 0


def test_report_surfaces_open_positions_carried_overnight(tmp_path):
    """Earnings opens are reported as capital-at-risk, scoped by OPEN session, separate from P&L."""
    cfg = _cfg(tmp_path)
    _meic_db(tmp_path / "meic" / "paper.db", [])
    open_ep = 1_700_000_000.0
    open_session = report._session_from_epoch(open_ep)
    # One closed trade (settled elsewhere) plus two still-open positions opened this session.
    _earnings_db(
        tmp_path / "earn" / "paper.db",
        rows=[("AAPL", "strat_test", "iron_fly", 40.0, 3.0, 3.0, 1_699_000_000.0)],
        open_rows=[
            ("DHI", "strat_test", "iron_fly", 1480.0, open_ep),
            ("DHI", "strat_test", "iron_condor", 565.0, open_ep),
        ],
    )

    day = report.run(cfg, session=open_session)
    eopen = day["modules"]["earnings"]["open"]
    assert eopen["positions"] == 2
    assert eopen["capital_at_risk"] == 2045.0
    assert eopen["by_symbol"] == {"DHI": 2}
    # The closed trade settled on a different session, so this day shows P&L zero but risk carried.
    assert day["modules"]["earnings"]["trades"] == 0
    assert day["suite"]["open"]["positions"] == 2
    # 0DTE modules never carry overnight, even with an (anomalous) unsettled row — empty by design.
    assert day["modules"]["meic"]["open"]["positions"] == 0


def test_an_open_position_of_unknown_capital_is_counted_not_folded_in_as_zero(tmp_path):
    """`None` never means zero (core.ledgers). Until 2026-09-24 the open readers wrote 0.0 for a
    position whose capital was never recorded, so the total quietly claimed a riskless position.
    Now the total is what is known, and the unknown ones are counted beside it."""
    cfg = _cfg(tmp_path)
    _meic_db(tmp_path / "meic" / "paper.db", [])
    open_ep = 1_700_000_000.0
    _earnings_db(
        tmp_path / "earn" / "paper.db",
        rows=[],
        open_rows=[
            ("DHI", "strat_test", "iron_fly", 1480.0, open_ep),
            ("KBH", "strat_test", "iron_fly", None, open_ep),  # capital never recorded
        ],
    )
    eopen = report.run(cfg, session=report._session_from_epoch(open_ep))["modules"]["earnings"]["open"]
    assert eopen["positions"] == 2
    assert eopen["capital_at_risk"] == 1480.0
    assert eopen["capital_unknown"] == 1


def test_report_open_positions_degrade_on_legacy_schema(tmp_path):
    """A pre-migration earnings DB without capital_at_risk/opened_at must still report P&L; the
    overnight view just comes back empty rather than failing the module."""
    cfg = _cfg(tmp_path)
    _meic_db(tmp_path / "meic" / "paper.db", [])
    conn = sqlite3.connect(tmp_path / "earn" / "paper.db")
    conn.execute(
        "CREATE TABLE trades (order_id INTEGER PRIMARY KEY, symbol TEXT, profile TEXT, "
        "strategy TEXT, pnl REAL, entry_cost REAL, exit_cost REAL, closed_at REAL)"
    )
    conn.execute(
        "INSERT INTO trades (symbol, profile, strategy, pnl, entry_cost, exit_cost, closed_at) "
        "VALUES ('AAPL','strat_test','iron_fly',40.0,3.0,3.0,1699000000.0)"
    )
    conn.commit()
    conn.close()

    out = report.run(cfg)
    assert out["modules"]["earnings"]["ok"] is True
    assert out["modules"]["earnings"]["trades"] == 1  # P&L still read
    assert out["modules"]["earnings"]["open"]["positions"] == 0  # overnight view degraded to empty


def _flies_live_db(path, rows):
    """rows: (symbol, arm, entry_mode, gross_pnl, fees, trade_date) — settled live positions."""
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE fly_positions (id INTEGER PRIMARY KEY, symbol TEXT, arm TEXT, entry_mode TEXT, "
        "gross_pnl REAL, fees REAL, trade_date TEXT, status TEXT)"
    )
    conn.executemany(
        "INSERT INTO fly_positions (symbol, arm, entry_mode, gross_pnl, fees, trade_date, status) "
        "VALUES (?, ?, ?, ?, ?, ?, 'settled')",
        rows,
    )
    conn.commit()
    conn.close()


def test_report_sets_the_earnings_twin_arms_apart_from_the_module_and_suite_totals(tmp_path):
    """#2152: the advised, filtered and exit arms trade the same events again, so the earnings
    total and the suite total are the strategy arms' alone; each group is reported on its own."""
    cfg = _cfg(tmp_path)
    _meic_db(tmp_path / "meic" / "paper.db", [])
    ep = 1_700_000_000.0
    _earnings_db(
        tmp_path / "earn" / "paper.db",
        rows=[
            ("ZM", "strat_test:iron_condor", "iron_condor", 50.0, 1.0, 1.0, ep),
            ("ZM", "filtered:iron_condor", "iron_condor", 50.0, 1.0, 1.0, ep),
            ("ZM", "exit:protect-breakeven:iron_condor", "iron_condor", 30.0, 1.0, 1.0, ep),
            ("ZM", "advised:x:iron_fly", "iron_fly", -300.0, 1.0, 1.0, ep),
        ],
        open_rows=[
            ("DHI", "strat_test:iron_condor", "iron_condor", 500.0, ep),
            ("DHI", "exit:protect-breakeven:iron_condor", "iron_condor", 500.0, ep),
        ],
    )
    out = report.run(cfg)
    earn = out["modules"]["earnings"]
    assert earn["trades"] == 1
    assert earn["net_pnl"] == 48.0
    assert set(earn["by_profile"]) == {"strat_test:iron_condor"}
    assert earn["open"]["positions"] == 1
    assert earn["open"]["capital_at_risk"] == 500.0
    assert out["suite"]["trades"] == 1
    assert out["suite"]["open"]["positions"] == 1
    apart = earn["set_apart"]
    assert {g: (v["trades"], v["net_pnl"]) for g, v in apart.items()} == {
        "advised": (1, -302.0),
        "exit": (1, 28.0),
        "filtered": (1, 48.0),
    }
