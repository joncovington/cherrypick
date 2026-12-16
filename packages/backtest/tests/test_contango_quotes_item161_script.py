"""Item 161's script (contango_quotes_item161.py): invented quotes and closes only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import datetime
from pathlib import Path

import pytest
from cherrypick.core import progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest import stockfetch
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import splits as study_splits

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "contango_quotes_item161.py"
_spec = importlib.util.spec_from_file_location("contango_quotes_item161", SCRIPT)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

pytest.importorskip("cherrypick.contango")


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def _rows(days, net):
    return [{"date": d, "net": net, "bp": 100.0, "days": 1, "rate": 0.0, "financed": 0.2} for d in days]


def test_the_result_is_one_the_queue_can_record():
    days = [f"{y}-{mo:02d}-{d:02d}" for y in (2024, 2025) for mo in range(1, 13) for d in (3, 10, 17, 24, 28)]
    days += [f"2026-12-{d:02d}" for d in (15, 16, 17)]
    arms = {a: _rows(days, 1.0) for a in m.ARMS}
    doc = json.loads(json.dumps(m.result_doc(arms, sessions=days), default=str))
    rule = studyresult.declared_rule(SCRIPT.read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert set(doc["arms"]) == set(m.ARMS)


def test_the_chain_smokes_then_studies():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


# --------------------------------------------------------------------------- the replay
Q = {m.RISK: (10.0, 10.1), m.CASH: (100.0, 100.02)}


def _day(s, prior, q=None, div=0.0, half=False):
    return (s, prior, dict(Q if q is None else q), div, half)


def _days(n, **over):
    out = []
    for i in range(n):
        s, prior = f"2024-01-{i + 2:02d}", f"2024-01-{i + 1:02d}"
        out.append(_day(s, prior, **over.get(s, {})))
    return out


def test_a_switch_sells_at_the_bid_and_buys_at_the_ask_and_marks_at_the_bid():
    sig = {"control": {"2024-01-01": 0.9, "2024-01-02": 1.1}}
    got = m.replay(_days(2), sig)
    b = got["books"]["control"]
    # Day 1: 10,000 buys SVXY at 10.1 and is marked at 10.0.
    assert got["rows"]["control"][0]["net"] == pytest.approx(10_000 / 10.1 * 10.0 - 10_000)
    # Day 2: sells at 10.0, buys SHV at 100.02, marks at 100.0.
    value = 10_000 / 10.1 * 10.0
    assert b["mark"] == pytest.approx(value / 100.02 * 100.0)
    assert b["held"] == m.CASH and b["switches"] == [0, 1]


def test_the_session_reads_its_prior_close_never_its_own():
    # Only the session's OWN close says risk: the judged run must not see it.
    sig = {"control": {"2024-01-01": 1.2, "2024-01-02": 0.5}}
    got = m.replay(_days(1), sig)
    assert got["books"]["control"]["held"] == m.CASH
    beside = m.replay(_days(1), sig, same_day=True)
    assert beside["books"]["control"]["held"] == m.RISK


def test_flipexit_holds_through_the_band_and_control_does_not():
    sig = {a: {"2024-01-01": 0.9, "2024-01-02": 0.98} for a in ("control", "flipexit")}
    got = m.replay(_days(2), sig)
    assert got["books"]["control"]["held"] == m.CASH
    assert got["books"]["flipexit"]["held"] == m.RISK


def test_a_half_day_takes_no_switch():
    sig = {"control": {"2024-01-01": 0.9, "2024-01-02": 1.1}}
    got = m.replay(_days(2, **{"2024-01-03": {"half": True}}), sig)
    assert got["books"]["control"]["held"] == m.RISK and got["books"]["control"]["switches"] == [0]


def test_a_session_with_no_signal_or_no_quote_holds_and_is_counted_skipped():
    sig = {"control": {"2024-01-01": 0.9, "2024-01-03": 1.1}}
    days = _days(3, **{"2024-01-04": {"q": {m.RISK: (10.0, 10.1), m.CASH: None}}})
    got = m.replay(days, sig)
    assert got["skipped"]["control"] == ["2024-01-03", "2024-01-04"]
    assert got["books"]["control"]["held"] == m.RISK and len(got["rows"]["control"]) == 3


def test_financed_is_holding_svxy_on_the_same_capital():
    sig = {"control": {"2024-01-01": 1.2, "2024-01-02": 1.2}}
    days = _days(2, **{"2024-01-03": {"q": {m.RISK: (11.0, 11.1), m.CASH: (100.0, 100.02)}}})
    rows = m.replay(days, sig)["rows"]["control"]
    assert rows[1]["financed"] == pytest.approx(rows[1]["bp"] * (11.0 / 10.0 - 1.0))
    assert rows[0]["financed"] == pytest.approx(rows[0]["bp"] * (10.0 / 10.1 - 1.0))


def test_shv_distributions_are_credited_on_the_ex_date():
    sig = {"control": {"2024-01-01": 1.2, "2024-01-02": 1.2}}
    plain = m.replay(_days(2), sig)["books"]["control"]["mark"]
    paid = m.replay(_days(2, **{"2024-01-03": {"div": 0.5}}), sig)["books"]["control"]["mark"]
    assert paid == pytest.approx(plain * 1.005)


def test_the_gates_send_the_arm_to_shv():
    inputs = {
        "vix": {"2024-01-02": 20.0, "2024-01-03": 20.0},
        "vix3m": {"2024-01-02": 22.0, "2024-01-03": 22.0},
        "vix9d": {"2024-01-02": 19.0, "2024-01-03": 21.0},
        "spx": {},
    }
    got = m.signals("vix9d", inputs)
    assert got["2024-01-02"] == pytest.approx(20 / 22) and got["2024-01-03"] == m.OFF
    assert m.signals("rv", inputs) == {}  # no SPX closes, no signal
    calm = {f"2023-12-{d:02d}": 100.0 + (d % 2) * 0.01 for d in range(18, 30)}
    wild = {f"2023-12-{d:02d}": 100.0 + (d % 2) * 10.0 for d in range(18, 30)}
    for spx, want in ((calm, 20 / 22), (wild, m.OFF)):
        rv_inputs = {**inputs, "vix": {"2023-12-29": 20.0}, "vix3m": {"2023-12-29": 22.0}, "spx": spx}
        assert m.signals("rv", rv_inputs)["2023-12-29"] == pytest.approx(want)
    assert set(m.signals(None, inputs)) == {"2024-01-02", "2024-01-03"}


def test_realised_volatility_reads_the_closes_through_the_day_only():
    spx = {f"2024-02-{d:02d}": 100.0 + (d % 2) for d in range(1, 20)}
    rv = m.realised_series(spx, 10)
    late = dict(spx, **{"2024-02-19": 500.0})
    assert m.realised_series(late, 10)["2024-02-18"] == rv["2024-02-18"]


def test_whipsaws_count_switches_undone_within_five_sessions():
    assert m.whipsaws([0, 3, 20, 26], 5) == 1


# --------------------------------------------------------------------------- the store
def _store(path, days):
    """days: {(fund, session): [(hh:mm, bid, ask)]}"""
    conn = sqlite3.connect(path)
    for ddl in stockfetch.DDL:
        conn.execute(ddl)
    for (fund, s), quotes in days.items():
        for hhmm, b, a in quotes:
            ts = datetime.fromisoformat(f"{s}T{hhmm}:00").replace(tzinfo=m.NY).timestamp()
            conn.execute("INSERT INTO stock_quotes VALUES (?,?,?,?,?,?,?)", (fund, s, ts, b, a, 1, 1))
        conn.execute(
            "INSERT INTO stock_days VALUES (?,?,?,?,?,?,?,?)",
            (fund, s, "complete", None, len(quotes), 1.0, 0.1, "x"),
        )
    conn.commit()
    return conn


def test_the_window_quote_is_the_first_minute_both_funds_quote(tmp_path):
    s = "2024-03-05"
    conn = _store(
        tmp_path / "s.db",
        {
            (m.RISK, s): [
                ("15:49", 9.0, 9.1),
                ("15:50", 0.0, 9.1),
                ("15:51", 9.2, 9.3),
                ("15:57", 1.0, 1.1),
                ("15:58", 2.0, 2.1),
            ],
            (m.CASH, s): [("15:50", 100.0, 100.1), ("15:51", 101.0, 101.1), ("15:57", 102.0, 102.1)],
        },
    )
    got = m.both_at(conn, s, *m.window(s), {m.RISK: 1.0, m.CASH: 1.0})
    assert got == {m.RISK: (9.2, 9.3), m.CASH: (101.0, 101.1)}
    assert m.window(s) == ("15:50", "15:58") and m.window("2024-11-29") == ("12:50", "12:58")


def test_svxy_is_split_adjusted_across_its_2024_split(tmp_path):
    sessions = ["2024-04-10", "2024-04-11"]
    f = study_splits.split_factors(sessions, study_splits.splits_for("SVXY"))
    assert f == [0.5, 1.0]
    conn = _store(
        tmp_path / "s.db",
        {(fund, s): [("15:50", p, p + 0.1)] for s, p in zip(sessions, (100.0, 50.0), strict=True)
         for fund in m.FUNDS},
    )  # fmt: skip
    rep = progress.Reporter("item161-split")
    with rep:
        window_days, _ = m.read_days(conn, sessions, rep, {})
    assert window_days[0][2][m.RISK][0] == pytest.approx(50.0)
    assert window_days[1][2][m.RISK][0] == pytest.approx(50.0)


def _small_store(tmp_path):
    """The two funds' days hold a few quotes; other symbols' days hold many, so a read that scans
    rather than seeks by (symbol, session, ts) costs far more."""
    path = tmp_path / "stock_minutes.db"
    days = {}
    for s in ("2024-03-01", "2024-03-04", "2024-03-05", "2024-03-06"):
        for fund in m.FUNDS:
            days[(fund, s)] = [(f"{h:02d}:{mm:02d}", 95.0, 95.1) for h in range(9, 20) for mm in (0, 30, 50)]
        for k in range(40):
            days[(f"X{k:02d}", s)] = [
                (f"{h:02d}:{mm:02d}", 9.0, 9.1) for h in range(4, 20) for mm in range(60)
            ]
    _store(path, days).close()
    return path


def test_the_study_does_not_go_quiet(tmp_path):
    db = _small_store(tmp_path)
    inputs = {k: {} for k in ("vix", "vix3m", "vix9d", "spx")}
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item161-stall") as rep:
                m.trades(conn, rep, through="2024-03-06", rate=lambda s: 0.0, inputs=inputs, dividends={},
                         first="2024-03-01")  # fmt: skip
        finally:
            conn.close()
    guard.assert_quiet()
