"""The performance tab's four views (#996 part 3), computed in core so the page only draws them: the
rolling window restarting at each era, the CVaR's own tail, net by the market's trend, and each
position's MAE beside its net."""

import argparse
import io
import json
import sqlite3

import pytest

from cherrypick.core import ledgers, metrics
from cherrypick.core.analysis import windows
from cherrypick.core.metrics import __main__ as cli


def _days(n, start=1, month=9, net=lambda i: 10.0 + (i % 3) - 1):
    return [(f"2026-{month:02d}-{i + start:02d}", net(i)) for i in range(n)]


# --------------------------------------------------------------------------- era starts
BREAKS = [
    {"break_date": "2026-09-05", "scope": "*", "kind": "config_changed", "reason": "book-wide"},
    {"break_date": "2026-09-10", "scope": "*", "kind": "partial_session", "reason": "an outage: a caveat"},
    {"break_date": "2026-09-12", "scope": "fast", "kind": "gate_changed", "reason": "fast's own"},
    {"break_date": "2026-09-14", "scope": "slow", "kind": "gate_changed", "reason": "another arm's"},
    {"break_date": "2026-12-01", "scope": "*", "kind": "config_changed", "reason": "declared ahead"},
]


def test_era_starts_are_the_book_wide_and_the_arms_own_bounding_breaks():
    """A caveat never starts an era, another arm's break is not this arm's, a break dated ahead does
    not bind yet, and the floor is the suite window's own start."""
    assert windows.era_starts(BREAKS, "scoped", "fast", "2026-09-30", None) == ["2026-09-05", "2026-09-12"]
    assert windows.era_starts(BREAKS, "scoped", "control", "2026-09-30", None) == ["2026-09-05"]
    assert windows.era_starts(BREAKS, "scoped", "fast", "2026-09-30", "2026-09-05") == ["2026-09-12"]
    # A keyed ledger cannot say which break is the arm's: one era, as arm_windows reads it.
    assert windows.era_starts(BREAKS, "keyed", "fast", "2026-09-30", None) == []


# --------------------------------------------------------------------------- rolling eras
def test_the_rolling_window_restarts_at_each_era_and_never_crosses_one():
    first, second = _days(25), _days(8, start=1, month=10)
    eras = metrics.rolling_eras(first + second, ["2026-10-01"], window=20)
    assert [(e["start"], e["sessions"]) for e in eras] == [("2026-09-01", 25), ("2026-10-01", 8)]
    # The first era draws from its 20th session; its windows hold only its own sessions.
    assert eras[0]["points"][0][0] == "2026-09-20"
    assert len(eras[0]["points"]) == 6
    # An era shorter than the window draws nothing, however long the era before it was.
    assert eras[1]["points"] == []


def test_a_window_reads_only_its_own_twenty_sessions():
    nets = [(f"2026-09-{i + 1:02d}", float(i)) for i in range(20)]
    (era,) = metrics.rolling_eras(nets, [], window=20)
    (point,) = era["points"]
    assert point[1] == pytest.approx(9.5)  # mean of 0..19
    assert point[2] == pytest.approx(9.5 / 5.9161, abs=1e-3)


# --------------------------------------------------------------------------- the tail
def test_the_tail_is_exactly_the_sessions_cvar_averages():
    values = [float(v) for v in range(-30, 37)]  # 67 sessions
    tail = metrics.cvar_tail(values)
    assert tail["count"] == 6 and tail["of"] == 67  # int(67 * 0.10), as cvar takes it
    worst = sorted(values)[: tail["count"]]
    assert metrics.cvar(values) == pytest.approx(sum(worst) / len(worst))
    assert tail["cut"] == worst[-1]
    assert metrics.cvar_tail(values[:19]) is None  # refused where cvar is


# --------------------------------------------------------------------------- net by label
def test_net_by_label_keeps_an_unlabelled_session_apart():
    nets = [("2026-09-01", 10.0), ("2026-09-02", -4.0), ("2026-09-03", 6.0)]
    out = metrics.net_by_label(nets, {"2026-09-01": "uptrend", "2026-09-02": "downtrend"})
    assert out["uptrend"] == {"sessions": 1, "net": 10.0, "mean": 10.0}
    assert out["unmeasured"]["sessions"] == 1
    assert "uptrend" in out and out["uptrend"]["net"] == 10.0  # 09-03 never folded into a label


# --------------------------------------------------------------------------- MAE quartiles
def test_mae_quartiles_take_the_worst_and_best_quarter_by_mae():
    pairs = [
        (-400.0, -300.0),
        (-300.0, 50.0),
        (-200.0, -10.0),
        (-100.0, 20.0),
        (-50.0, 30.0),
        (-20.0, 40.0),
        (0.0, 60.0),
        (0.0, -5.0),
    ]
    q = metrics.mae_quartiles(pairs)
    assert q["worst"] == {"positions": 2, "closed_above": 1, "mae_at_most": -300.0}
    assert q["best"] == {"positions": 2, "closed_above": 1, "mae_at_least": 0.0}
    assert metrics.mae_quartiles(pairs[:3]) is None


# --------------------------------------------------------------------------- the CLI
@pytest.fixture
def meic_db(tmp_path):
    path = tmp_path / "meic_paper.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE ic_trades (ic_order_id TEXT, symbol TEXT, risk_profile TEXT, pnl REAL, fees REAL, "
        "exit_time TEXT, slippage_dollars REAL, wing_width REAL, net_credit REAL, quantity INTEGER, "
        "dollar_multiplier REAL)"
    )
    rows = [
        (
            f"o{i + 1}",
            "SPX",
            "control",
            30.0 if i % 3 else -20.0,
            2.0,
            f"2026-09-{i + 1:02d}T15:45:00",
            1.0,
            10.0,
            3.0,
            1,
            100.0,
        )
        for i in range(25)
    ]
    conn.executemany("INSERT INTO ic_trades VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
    conn.execute("CREATE TABLE measurement_breaks (break_date TEXT, scope TEXT, kind TEXT, reason TEXT)")
    conn.execute("INSERT INTO measurement_breaks VALUES ('2026-09-21', '*', 'config_changed', 'r')")
    conn.commit()
    conn.close()
    return str(path)


def _args(**kw):
    defaults = {"start": None, "end": None, "era": None, "regime": True}
    defaults.update(kw)
    return argparse.Namespace(**defaults)


def test_read_carries_each_groups_views_and_the_session_regime(meic_db, monkeypatch):
    monkeypatch.setattr(
        cli, "_regime_labels", lambda through: {"ok": True, "labels": {"2026-09-01": "uptrend"}}
    )
    out = cli.cmd_read(_args(db=meic_db, schema="meic_ic"))
    g = out["groups"]["control"]
    # The 09-21 break starts a second era: 20 sessions then 5, so one point, and none after it.
    assert [(e["start"], e["sessions"], len(e["points"])) for e in g["rolling"]] == [
        ("2026-09-01", 20, 1),
        ("2026-09-21", 5, 0),
    ]
    assert g["tail"]["count"] == 2  # int(25 * 0.10)
    assert g["by_regime"]["uptrend"]["sessions"] == 1
    assert g["by_regime"]["unmeasured"]["sessions"] == 24
    assert out["regime"]["labels"] == {"2026-09-01": "uptrend"}


def test_read_reads_no_regime_unless_asked(meic_db, monkeypatch):
    def refuse(through):
        raise AssertionError("a plain read must not open the stream cache")

    monkeypatch.setattr(cli, "_regime_labels", refuse)
    out = cli.cmd_read(_args(db=meic_db, schema="meic_ic", regime=False))
    assert out["ok"] is True and "regime" not in out
    assert all("by_regime" not in g for g in out["groups"].values())


def test_mae_net_pairs_on_the_position_id_and_counts_what_it_cannot(meic_db, monkeypatch):
    positions = [
        {"id": "o1", "tag": "control", "mae": -50.0},
        {"id": "o2", "tag": "control", "mae": -5.0},
        {"id": "o999", "tag": "control", "mae": -9.0},
    ]
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"positions": positions})))
    records, _ = cli._records(_args(db=meic_db, schema="meic_ic"))
    records.sort(key=lambda r: str(r.get("position_id")))
    out = cli.cmd_mae_net(_args(db=meic_db, schema="meic_ic"))
    assert out["ok"] is True
    assert len(out["pairs"]) == 2
    assert out["unmatched"] == 1  # 999 has no trade: counted, never given a net
    assert out["pairs"][0]["net"] == round(records[0]["net_pnl"], 2)


def test_mae_net_says_whether_the_arms_hold_the_same_lots(meic_db, monkeypatch):
    """#1740: the card reads per arm from mae-net's own answer, so a failed excursions read cannot
    bring back quarters pooled across arms that hold the same lots."""
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"positions": []})))
    assert cli.cmd_mae_net(_args(db=meic_db, schema="meic_ic"))["arms_share_lots"] is False
    monkeypatch.setattr(ledgers, "ARMS_SHARE_LOTS", frozenset({"meic_ic"}))
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"positions": []})))
    assert cli.cmd_mae_net(_args(db=meic_db, schema="meic_ic"))["arms_share_lots"] is True


def test_mae_net_pairs_a_position_once_however_often_it_is_handed_over(meic_db, monkeypatch):
    positions = [{"id": "o1", "tag": "control", "mae": -50.0}, {"id": "o1", "tag": "control", "mae": -50.0}]
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"positions": positions})))
    out = cli.cmd_mae_net(_args(db=meic_db, schema="meic_ic"))
    assert len(out["pairs"]) == 1
    assert out["unmatched"] == 1
