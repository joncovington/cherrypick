"""Item 135's script (soxl_ladder_variants_item135.py): invented trades only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import math
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from cherrypick.core import progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "soxl_ladder_variants_item135",
    Path(__file__).resolve().parents[1] / "scripts" / "soxl_ladder_variants_item135.py",
)
m = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = m  # its dataclasses look their module up by name
_spec.loader.exec_module(m)


def test_the_declared_rule_is_complete():
    # Fails until the declaration fills every value of RULE.
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    # Fails until the declaration fills RULE. The queue records the verdict only from this shape, and
    # holds the smoke to it: a result outside it is a study recorded by hand.
    rows = [
        {"date": f"2024-01-{d:02d}", "net": 1.0, "bp": 100.0, "days": 1, "rate": 0.0, "financed": 0.0}
        for d in range(2, 9)
    ]
    doc = json.loads(json.dumps(m.result_doc({"arm": rows}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_smokes_then_studies():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


def B(day, o, h, low, c):
    return m.Bar(f"2024-01-{day:02d}", o, h, low, c)


def test_a_lot_fills_at_the_level_and_sells_at_its_target_a_later_session():
    bars = [B(2, 100, 100, 100, 100), B(3, 98, 99, 90, 92), B(4, 95, 96.9, 94, 96), B(5, 96, 98, 95, 97)]
    book, bought = m.ladder(bars, "once-3", [None] * 4)
    shares = math.floor(m.TRANCHE / 93.0)  # 7% under 100, the open above it
    cost = shares * 93.0 * (1 + m.COST)
    target = 93.0 * 1.04  # 96.72: reached on the 4th, not sold on the 3rd (bought that session)
    assert bought == 1
    assert book[1] == pytest.approx(-cost + shares * 92)
    assert book[2] == pytest.approx(-cost + shares * target * (1 - m.COST))
    assert book[3] == book[2]


def test_a_gap_through_the_level_fills_at_the_open_one_lot_a_session():
    bars = [B(2, 100, 100, 100, 100), B(3, 80, 82, 70, 75)]
    _, bought = m.ladder(bars, "once-3", [None] * 2)
    assert bought == 1


def test_the_cap_holds_three_lots():
    bars = [B(2, 100, 100, 100, 100)]
    for k in range(1, 7):
        bars.append(B(2 + k, 100 * 0.9**k, 100 * 0.9**k, 100 * 0.85**k, 100 * 0.88**k))
    _, bought = m.ladder(bars, "once-3", [None] * len(bars))
    assert bought == 3


def test_a_slot_freed_by_a_sale_opens_the_next_session_not_the_same_one():
    bars = [B(2, 100, 100, 100, 100), B(3, 98, 98, 92, 92), B(4, 86, 86, 85, 85), B(5, 80, 80, 79, 79),
            B(6, 80, 89.5, 73, 75)]  # fmt: skip
    # Three lots by the 5th; on the 6th two reach their targets and the low reaches the level, but the
    # cap was full at the session's start.
    assert m.ladder(bars[:5], "once-3", [None] * 5)[1] == 3
    assert m.ladder(bars, "once-3", [None] * 6)[1] == 3


def test_the_time_stop_sells_at_the_open_after_120_days():
    bars = [m.Bar("2024-01-02", 100, 100, 100, 100), m.Bar("2024-01-03", 95, 95, 90, 91),
            m.Bar("2024-05-02", 85, 85, 85, 85), m.Bar("2024-05-03", 80, 81, 80, 80)]  # fmt: skip
    plain, _ = m.ladder(bars, "once-3", [None] * 4)
    stopped, _ = m.ladder(bars, "time-120", [None] * 4)
    shares = math.floor(m.TRANCHE / 93.0)
    assert stopped[2] == pytest.approx(plain[2])  # 05-02 is day 120: still held; no level reached after
    assert stopped[3] == pytest.approx(-shares * 93 * (1 + m.COST) + shares * 80 * (1 - m.COST))  # day 121
    assert plain[3] == pytest.approx(-shares * 93 * (1 + m.COST) + shares * 80)  # held, marked


def test_trend_takes_no_lot_under_the_average_or_before_200_closes():
    bars = [m.Bar(f"s{i:04d}", 100, 100, 100, 100) for i in range(201)] + [m.Bar("s9999", 92, 92, 90, 91)]
    rising = [float(i) for i in range(202)]
    falling = [float(300 - i) for i in range(202)]
    assert m.ladder(bars, "trend", rising)[1] == 1
    assert m.ladder(bars, "trend", falling)[1] == 0
    assert m.ladder(bars[-30:], "trend", rising[-30:])[1] == 0  # fewer than 200 closes


def test_atr_spaces_the_level_by_the_average_true_range():
    flat = [m.Bar(f"s{i:03d}", 100, 102, 98, 100) for i in range(22)]  # true range 4
    assert m.atr(flat, 21) == pytest.approx(4.0)
    hit = flat + [m.Bar("s999", 97, 97, 95.9, 96)]  # level 96
    miss = flat + [m.Bar("s999", 97, 97, 96.1, 96.5)]
    assert m.ladder(hit, "atr", [None] * 23)[1] == 1 and m.ladder(miss, "atr", [None] * 23)[1] == 0
    assert m.ladder(flat[:10] + [m.Bar("x", 50, 50, 40, 45)], "atr", [None] * 11)[1] == 0  # under 20


def test_rows_hand_worked_core_is_half_held_plus_a_half_tranche_ladder():
    bars = [B(2, 100, 100, 100, 100), B(3, 98, 99, 90, 92), B(4, 95, 96.9, 94, 96)]
    arms = m.session_rows(bars, [None] * 3, lambda d: 0.05)
    hold = [m.BUDGET * (92 / 100 - 1), m.BUDGET * (96 / 92 - 1)]
    assert [r["net"] for r in arms["hold"]] == pytest.approx(hold)
    half, _ = m.ladder(bars, "once-3", [None] * 3, m.TRANCHE / 2)
    core = [half[1] - half[0] + hold[0] / 2, half[2] - half[1] + hold[1] / 2]
    assert [r["net"] for r in arms["core-50"]] == pytest.approx(core)
    assert all(r["financed"] == pytest.approx(h) for r, h in zip(arms["once-3"], hold, strict=True))
    assert {r["bp"] for rs in arms.values() for r in rs} == {m.BUDGET}
    assert set(arms) == set(m.ARMS) and [r["days"] for r in arms["atr"]] == [1, 1]


def _small_store(tmp_path):
    """Item 28's tables, keyed as its store is: SOXX's invented daily bars, a few sessions a year, among
    many rows of other symbols. `(inputs, path_to_the_file)`."""
    db = tmp_path / "bars.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        """CREATE TABLE bars (symbol TEXT, source TEXT, interval TEXT, start TEXT, open REAL, high REAL,
               low REAL, close REAL, volume REAL, PRIMARY KEY (symbol, source, interval, start));
           CREATE TABLE adjclose (symbol TEXT, date TEXT, adjclose REAL, PRIMARY KEY (symbol, date));"""
    )
    d, px = date(2001, 7, 2), 100.0
    for k in range(4000):
        d += timedelta(days=1 if d.weekday() < 4 else 3)
        px *= 1 + 0.02 * math.sin(k / 7)
        for sym in ("SOXX", "XLK", "QQQ", "SPY", "IWM"):
            if sym == "SOXX" and k % 20:
                continue
            conn.execute("INSERT INTO bars VALUES (?,'yahoo','1d',?,?,?,?,?,0)",
                         (sym, d.isoformat(), px, px * 1.01, px * 0.98, px))  # fmt: skip
            conn.execute("INSERT INTO adjclose VALUES (?,?,?)", (sym, d.isoformat(), px))
    conn.commit()
    conn.close()
    return m.Inputs(smoke=False), db


def test_the_study_does_not_go_quiet(tmp_path):
    # Fails until `_small_store` is written: a study that cannot show it reports as it goes is not done.
    inputs, db = _small_store(tmp_path)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item135-stall") as rep:
                m.trades(inputs, conn, rep, rates=[("2001-01-01", 3.0)])
        finally:
            conn.close()
    guard.assert_quiet()
