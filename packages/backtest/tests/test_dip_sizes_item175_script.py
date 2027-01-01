"""Item 175's script (dip_sizes_item175.py): invented bars only, the store never read."""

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

from cherrypick.backtest.study import common
from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "dip_sizes_item175", Path(__file__).resolve().parents[1] / "scripts" / "dip_sizes_item175.py"
)
m = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = m  # its dataclass looks its module up by name
_spec.loader.exec_module(m)

CHANCE = {"lots": 40, "p": 0.01, "net_at_cost_times": {"1.5": 1.0}}


def B(day, o, h, low, c):
    return m.Bar(f"2024-01-{day:02d}", o, h, low, c)


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    rows = [
        {"date": f"2024-01-{d:02d}", "net": 1.0, "bp": 100.0, "days": 1, "rate": 0.0, "financed": 0.0}
        for d in range(2, 9)
    ]
    doc = json.loads(
        json.dumps(m.result_doc({"arm": rows}, extra={"control": {"arm": CHANCE}, "matrix": {}}), default=str)
    )
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_smokes_then_studies():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


def test_six_funds_at_three_sizes():
    assert set(m.FUNDS) == set(m.MATCHED) == {"TQQQ", "TNA", "NAIL", "KORU", "TSLL", "NVDL"}
    assert all(set(m.sizes(f)) == {"7-4", "4-2", "matched"} for f in m.FUNDS)
    assert m.sizes("TQQQ")["4-2"] == (0.04, 0.02)
    for drop, gain in m.MATCHED.values():
        assert gain == pytest.approx(drop * 4 / 7, abs=0.0006)


def test_a_lot_fills_at_the_level_and_sells_at_its_target_a_later_session():
    # Level 96 and target 97.92. The 3rd's high is over the target, but its lot was bought that session.
    bars = [B(2, 100, 100, 100, 100), B(3, 99, 99, 95, 96.5), B(4, 97, 98, 96.5, 97)]
    book = m.ladder(bars, 0.04, 0.02)
    shares = math.floor(m.TRANCHE / 96.0)
    cost = shares * 96.0 * (1 + m.COST)
    assert book.marks[1] == pytest.approx(-cost + shares * 96.5)
    assert book.marks[2] == pytest.approx(-cost + shares * 97.92 * (1 - m.COST))
    assert (book.bought, book.holds, book.still_open) == (1, [1], 0)


def test_gaps_fill_at_the_open_both_ways():
    bars = [B(2, 100, 100, 100, 100), B(3, 80, 80, 80, 80), B(4, 90, 90, 90, 90)]
    book = m.ladder(bars, 0.07, 0.04)
    shares = math.floor(m.TRANCHE / 80)
    assert book.marks[-1] == pytest.approx(shares * (90 * (1 - m.COST) - 80 * (1 + m.COST)))


def test_the_cap_holds_and_a_freed_slot_opens_the_next_session():
    fall = [B(2, 100, 100, 100, 100), B(3, 90, 90, 90, 90), B(4, 80, 80, 80, 80), B(5, 70, 70, 70, 70)]
    assert m.ladder([*fall, B(6, 60, 60, 60, 60)], 0.07, 0.04).bought == 3
    # The 6th sells the 70 lot at its target and also falls through the level: the slot opens the 7th.
    swing = [*fall, B(6, 70, 73, 60, 60)]
    assert m.ladder(swing, 0.07, 0.04).bought == 3
    assert m.ladder([*swing, B(7, 50, 50, 50, 50)], 0.07, 0.04).bought == 4


def test_a_session_after_a_mistrusted_close_takes_no_lot():
    # The 3rd's close stands still while the 1x fund falls 10%, so the 4th's "dip" is from a false close.
    bars = [B(2, 100, 100, 100, 100), B(3, 100, 100, 100, 100), B(4, 70, 70, 70, 70), B(5, 69, 69, 69, 69)]
    one_x = {"2024-01-02": 50.0, "2024-01-03": 45.0, "2024-01-04": 45.0, "2024-01-05": 44.8}
    barred = m.mistrusted(bars, one_x)
    assert barred == {2, 3}  # the false close, and the catch-up that follows it
    assert m.ladder(bars, 0.07, 0.04).bought == 1
    assert m.ladder(bars, 0.07, 0.04, barred=barred).bought == 0
    assert m.ladder(bars, 0.07, 0.04, barred=barred, drawn={1, 2, 3}).bought == 1
    assert m.mistrusted(bars, {}) == frozenset()


def test_the_control_buys_the_drawn_opens_with_the_arms_target():
    bars = [B(2, 100, 100, 100, 100), B(3, 100, 101, 99, 100), B(4, 101, 103, 101, 102)]
    book = m.ladder(bars, 0.04, 0.02, drawn={1})
    shares = math.floor(m.TRANCHE / 100)
    assert book.marks[-1] == pytest.approx(shares * (102 * (1 - m.COST) - 100 * (1 + m.COST)))
    a = m.control(bars, 0.02, frozenset(), 1, 5, "TQQQ-4-2")
    assert len(a) == 5 and a == m.control(bars, 0.02, frozenset(), 1, 5, "TQQQ-4-2")
    assert m.beaten_by_chance(10.0, [1.0, 10.0, 11.0]) == pytest.approx(3 / 4)


def test_rows_add_up_to_the_book_and_carry_holding_as_the_baseline():
    bars = [B(2, 100, 100, 100, 100), B(5, 99, 99, 95, 96.5), B(8, 97, 98, 96.5, 97)]
    book = m.ladder(bars, 0.04, 0.02)
    got = m.rows(bars, book.marks, lambda d: 0.05)
    assert sum(r["net"] for r in got) == pytest.approx(book.marks[-1])
    assert [r["financed"] for r in got] == pytest.approx([m.BUDGET * -0.035, m.BUDGET * (97 / 96.5 - 1)])
    assert [r["days"] for r in got] == [3, 3] and {r["bp"] for r in got} == {m.BUDGET}


def test_the_report_adds_up_and_reads_the_deepest_fall():
    got = m.report([{"net": n, "financed": 2.0} for n in (300.0, -900.0, 300.0)])
    assert (got["sessions"], got["net"], got["held"]) == (3, -300.0, 6.0)
    assert got["drawdown_share_of_budget"] == pytest.approx(900 / m.BUDGET)
    assert got["detectable_per_session"]["mde"] > 0


def test_a_matrix_cell_is_the_same_ladder_in_percent_of_the_budget_a_year():
    bars = [B(2, 100, 100, 100, 100), B(3, 99, 99, 95, 96.5), B(4, 97, 98, 96.5, 97), B(5, 97, 97, 90, 91),
            B(8, 91, 91, 88, 89)]  # fmt: skip
    book = m.ladder(bars, 0.04, 0.02)
    got = m.cell(bars, 0.04, 0.02, frozenset(), 3, "x")
    year = 100 / m.BUDGET * 252
    assert got["net"] == pytest.approx(book.marks[-1] * year / 4, abs=0.01)
    assert got["first_half"] == pytest.approx(book.marks[2] * year / 2, abs=0.01)
    assert got["second_half"] == pytest.approx((book.marks[4] - book.marks[2]) * year / 2, abs=0.01)
    assert got["deepest_fall"] == pytest.approx(
        100 * (max(book.marks) - min(book.marks[3:])) / m.BUDGET, abs=0.06
    )
    assert got["lots"] == pytest.approx(book.bought / 4 * 252, abs=0.1)
    assert m.held_a_year(bars[:2]) == pytest.approx(-3.5 * 252)


def test_the_bill_is_the_last_curve_before_the_session():
    rate = m.bill([("2024-01-02", 5.0), ("2024-01-03", 4.0)])
    assert rate("2024-01-03") == 0.05 and rate("2024-01-04") == 0.04
    with pytest.raises(SystemExit):
        rate("2024-01-02")


@pytest.mark.parametrize(
    "word, lots, p, want",
    [
        ("pass", 40, 0.01, "pass"),
        ("pass", 40, 0.05, "pass"),
        ("pass", 40, 0.06, "fail"),
        ("pass", 29, 0.01, "no verdict"),
        ("fail", 40, 0.01, "fail"),
        ("fail", 29, 0.01, "fail"),
        ("no verdict", 40, 0.01, "no verdict"),
    ],
)
def test_a_pass_needs_the_kit_and_the_random_entries(word, lots, p, want):
    got, why = m.both(word, "kit", {**CHANCE, "lots": lots, "p": p})
    assert got == want and "\n" not in why


def test_an_arm_that_loses_at_the_stressed_cost_fails():
    assert m.both("pass", "kit", {**CHANCE, "net_at_cost_times": {"1.5": 0.0}})[0] == "fail"


def test_the_random_entry_check_reaches_the_recorded_verdict(monkeypatch):
    rows = [{"date": "2024-01-02", "net": 1.0, "bp": 1.0, "days": 1, "rate": 0.0, "financed": 0.0}]
    block = {"arms": {"a": {"n": 1, "verdict": "pass", "why": "kit"}}, "verdict": {"a": "pass"}}
    monkeypatch.setattr(m.common, "result_doc", lambda *a: json.loads(json.dumps(block)))
    for p, want in ((0.01, "pass"), (0.5, "fail")):
        doc = m.result_doc({"a": rows}, extra={"control": {"a": {**CHANCE, "p": p}}, "matrix": {}})
        assert doc["verdict"] == {"a": want} and doc["arms"]["a"]["verdict"] == want
        assert doc["arms"]["a"]["kit_verdict"] == "pass" and "random entries" in doc["arms"]["a"]["why"]


def test_the_broker_bar_gives_way_to_yahoo_when_they_disagree(tmp_path):
    _, db = _small_store(tmp_path, sessions=4)
    conn = sqlite3.connect(db)
    days = [r[0] for r in conn.execute("SELECT start FROM bars WHERE symbol='TQQQ' ORDER BY start")]
    close = dict(conn.execute("SELECT start, close FROM bars WHERE symbol='TQQQ'"))
    for d, k in ((days[0], 1.005), (days[1], 1.5)):
        px = close[d] * k
        conn.execute("INSERT INTO bars VALUES ('TQQQ','broker','1d',?,?,?,?,?,0)", (d, px, px, px, px))
    got = m.daily(conn, "TQQQ")
    conn.close()
    assert [b.c for b in got] == pytest.approx([close[days[0]] * 1.005, *(close[d] for d in days[1:])])


def test_a_broker_bar_half_restated_for_a_split_gives_way_to_yahoo(tmp_path):
    _, db = _small_store(tmp_path, sessions=3)
    conn = sqlite3.connect(db)
    day, px = conn.execute("SELECT start, close FROM bars WHERE symbol='NVDL' ORDER BY start").fetchall()[1]
    third = (day, px / 3, px / 3, px / 3.1, px)  # the close is right, the rest a third of it
    conn.execute("INSERT INTO bars VALUES ('NVDL','broker','1d',?,?,?,?,?,0)", third)
    got = {b.day: b for b in m.daily(conn, "NVDL")}
    conn.execute("DELETE FROM bars WHERE symbol='NVDL' AND source='yahoo' AND start=?", (day,))
    alone = {b.day for b in m.daily(conn, "NVDL")}
    conn.close()
    assert got[day].l == pytest.approx(px * 0.98)
    assert day not in alone and len(alone) == 2  # no other bar for it: the session is left out


def _small_store(tmp_path, sessions=400, start=date(2023, 1, 2), step=0.06):
    """Item 26's table with invented daily bars for every symbol read, and another symbol beside them."""
    db = tmp_path / "bars.db"
    conn = sqlite3.connect(db)
    conn.execute(
        """CREATE TABLE bars (symbol TEXT, source TEXT, interval TEXT, start TEXT, open REAL, high REAL,
               low REAL, close REAL, volume REAL, PRIMARY KEY (symbol, source, interval, start))"""
    )
    for sym in (*m.MATRIX_FUNDS, *m.ONE_X.values(), "GDX"):
        d, px = start, 100.0
        move = step / 3 if sym in m.ONE_X.values() else step
        for k in range(sessions):
            d += timedelta(days=1 if d.weekday() < 4 else 3)
            px *= 1 + move * math.sin(k / 2)
            conn.execute("INSERT INTO bars VALUES (?,'yahoo','1d',?,?,?,?,?,0)",
                         (sym, d.isoformat(), px, px * 1.01, px * 0.98, px))  # fmt: skip
    conn.commit()
    conn.close()
    return m.Inputs(smoke=False), db


def test_the_study_runs_whole_and_does_not_go_quiet(tmp_path, monkeypatch):
    monkeypatch.setitem(m.CONTROL_RULE, "draws", 50)
    monkeypatch.setattr(m, "MATRIX_DRAWS", 2)
    inputs, db = _small_store(tmp_path)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item175-stall") as rep:
                got = m.trades(inputs, conn, rep, rates=[("2001-01-01", 3.0)])
        finally:
            conn.close()
    guard.assert_quiet()
    assert len(got.model) == 18 and set(got.model) == set(got.extra["control"])
    assert all(x["lots"] for x in got.extra["control"].values())
    assert inputs.fingerprint()["sessions"] == 11 * 399
    # The whole result and its rows file, as the queue and the console read them.
    doc = m.result_doc(got.model, extra=got.extra)
    doc["inputs"] = inputs.fingerprint()
    grid = doc["matrix"]["funds"]
    assert set(grid) == set(m.MATRIX_FUNDS) and {len(x["cells"]) for x in grid.values()} == {42}
    assert not {a for a in doc["verdict"] if a.startswith("SOXL")}  # the matrix's own funds are not judged
    lines = common.rows_file(175, got.model, doc)
    json.dumps(lines)
    read = json.loads(json.dumps(doc, default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(read, rule) == []
    assert set(read["verdict"]) == {f"{f}-{s}" for f in m.FUNDS for s in ("7-4", "4-2", "matched")}


def _read(tmp_path, **store):
    _, db = _small_store(tmp_path, **store)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item175-edges") as rep:
            return m.trades(m.Inputs(smoke=True), conn, rep, rates=[("2001-01-01", 3.0)])
    finally:
        conn.close()


def test_nail_starts_in_2017_and_the_others_at_their_first_bar(tmp_path):
    got = _read(tmp_path, sessions=200, start=date(2016, 9, 1)).model
    assert got["NAIL-4-2"][0]["date"] == "2017-01-04"  # the second bar read: a row needs a close before it
    assert got["KORU-4-2"][0]["date"] < "2016-09-10"


def test_no_session_after_the_declared_end_is_read(tmp_path):
    got = _read(tmp_path, sessions=200, start=date(2026, 6, 1)).model
    assert {rows[-1]["date"] for rows in got.values()} == {m.THROUGH}


def test_a_run_that_buys_nothing_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="no arm bought a lot"):
        _read(tmp_path, sessions=60, step=0.0001)
