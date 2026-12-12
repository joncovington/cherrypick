"""Item 129's script (share_ladder_quotes_item129.py): invented quotes only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import pytest
from cherrypick.core import progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest import stockfetch
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import splits as study_splits

REPO = Path(__file__).resolve().parents[3]
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "share_ladder_quotes_item129.py"
_spec = importlib.util.spec_from_file_location("share_ladder_quotes_item129", SCRIPT)
m = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = m  # dataclasses read their module
_spec.loader.exec_module(m)


@pytest.fixture(autouse=True)
def _no_market(monkeypatch):
    # long_run reads SPY and VIX closes from this machine's stores unless given: none here.
    from cherrypick.backtest.study import longrun

    monkeypatch.setattr(longrun, "market_closes", lambda: {})
    monkeypatch.setattr(longrun.volindex, "closes", lambda _sym: {})


# --------------------------------------------------------------------------- the declaration
def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)
    assert m.RULE["splits"] == "yearly" and "holdout_min_n" not in m.RULE
    assert m.RULE["years"]["baseline"] == m.HOLD and m.RULE["delta"] is True
    section = _section()
    assert f"Declared {m.RULE['years']['declared']}" in section


def _section() -> str:
    plan = (REPO / "research" / "edge-hypotheses-plan.md").read_text(encoding="utf-8")
    start = plan.index("\n### 129. ")
    return plan[start : plan.index("\n### ", start + 5) if "\n### " in plan[start + 5 :] else None]


def test_the_arms_are_papers_six_and_the_baseline():
    assert m.ARMS == {
        "once": ("once", "fixed"),
        "chain": ("chain", "fixed"),
        "session": ("session", "fixed"),
        "decay": ("once", "decay"),
        "session-decay": ("session", "decay"),
        "close-reset": ("close_reset", "fixed"),
    }
    assert m.HOLD == "hold" and m.FUNDS == ("TQQQ", "SOXL")
    assert (m.SPEC["drop"], m.SPEC["gain"]) == (m.rules.DROP, m.rules.GAIN)
    from cherrypick.ladder import paper_loop

    for k, p in (("lot_dollars", "lot_dollars"), ("min_shares", "min_shares"), ("cap", "max_open_lots"),
                 ("cap_total", "max_open_lots_total")):  # fmt: skip
        assert m.SPEC[k] == paper_loop.DEFAULTS[p]
    assert m.SPEC["hours"] == (paper_loop.DEFAULTS["session_start"], paper_loop.DEFAULTS["session_end"])


def test_the_chain_samples_smokes_then_fetches_and_studies():
    researchqueue = pytest.importorskip("cherrypick.orchestrator.researchqueue")  # not in backtest's own CI
    studychain = pytest.importorskip("cherrypick.orchestrator.studychain")

    assert [s["step"] for s in m.CHAIN] == ["fetch-sample", "smoke", "fetch-minutes", "study"]
    chain = studychain.read_chain(SCRIPT)
    for s in chain:
        if s["kind"] == "fetch-stock-minutes":
            args = {k: (v if v != "{last_session}" else "2026-12-08") for k, v in s["task_args"].items()}
            argv = researchqueue.build_argv(s["kind"], args, "python")
            assert "fetch-stock-minutes" in argv and argv[argv.index("--symbols") + 1] == "TQQQ,SOXL"


# --------------------------------------------------------------------------- invented sessions
def _day(session, quotes, prev_close=100.0, close=None, fund="TQQQ", f=1.0, prev_f=1.0):
    """quotes: [(hh:mm, bid, ask)]"""
    ticks = [(f"{session}T{hhmm}:00", b, a) for hhmm, b, a in quotes]
    return m.Day(fund, session, ticks, prev_close, close, f, prev_f)


def _run(days_by_session, arms=None, hours=None, funds=("TQQQ",)):
    seq = [(s, days) for s, days in days_by_session]
    return m.replay(seq, funds=funds, arms=arms, hours=hours)


def _lots(result, arm):
    return [
        (x.day, x.stamp[11:16], x.price, x.shares, x.sold_day, x.sold_stamp and x.sold_stamp[11:16], x.sell)
        for x in result["books"][arm].lots
    ]


ONE = {"session": ("session", "fixed")}


def test_a_crossing_fills_at_the_level_and_a_gap_at_the_ask():
    # Level 93.00 from 100. 10:00 ask 95 then 10:01 ask 92.50: crossed between quotes, fills at 93.
    day = _day("2024-03-04", [("10:00", 94.9, 95.0), ("10:01", 92.4, 92.5)])
    crossed = _run([("2024-03-04", {"TQQQ": day})], arms=ONE)
    assert _lots(crossed, "session")[0][2] == 93.0
    # The session's first in-hours quote is already through: no earlier quote, it fills at the ask.
    day = _day("2024-03-04", [("08:14", 99.0, 99.1), ("08:15", 90.0, 90.1)])
    gapped = _run([("2024-03-04", {"TQQQ": day})], arms=ONE)
    assert _lots(gapped, "session")[0][:3] == ("2024-03-04", "08:15", 90.1)


def test_only_usable_quotes_inside_the_hours_are_read():
    quotes = [("08:00", 90.0, 90.1), ("10:00", 0.0, 92.0), ("10:01", 92.5, 92.0), ("10:02", None, 92.0),
              ("20:00", 90.0, 90.1)]  # fmt: skip
    r = _run([("2024-03-04", {"TQQQ": _day("2024-03-04", quotes)})], arms=ONE)
    assert _lots(r, "session") == []
    r = _run([("2024-03-04", {"TQQQ": _day("2024-03-04", [*quotes, ("19:59", 92.9, 93.0)])})], arms=ONE)
    assert [x[1] for x in _lots(r, "session")] == ["19:59"]


def test_a_lot_sells_on_a_later_quote_at_its_target_or_the_bid():
    quotes = [("10:00", 92.9, 93.0), ("10:01", 96.0, 96.1), ("10:02", 96.9, 97.0)]
    r = _run([("2024-03-04", {"TQQQ": _day("2024-03-04", quotes)})], arms={"once": ("once", "fixed")})
    (lot,) = _lots(r, "once")
    # 96.72 crossed between 10:01's bid and 10:02's: it fills at the target.
    assert lot[1] == "10:00" and lot[5] == "10:02" and lot[6] == 96.72


def test_sells_come_before_buys_at_a_quote():
    # A lot from day 1 is past day 120 on day 2, its target 95% of cost (88.35): 10:00's quote sells
    # it and, with the fund cap at one, buys again only because the sale came first.
    arm = {"decay": ("once", "decay")}
    first = ("2024-01-02", {"TQQQ": _day("2024-01-02", [("10:00", 92.9, 93.0)])})
    late = ("2024-05-02", {"TQQQ": _day("2024-05-02", [("10:00", 92.9, 93.0)])})
    saved = m.SPEC["cap"]
    m.SPEC["cap"] = 1
    try:
        r = _run([first, late], arms=arm)
    finally:
        m.SPEC["cap"] = saved
    got = _lots(r, "decay")
    assert got[0][4:7] == ("2024-05-02", "10:00", 92.9)
    assert got[1][:2] == ("2024-05-02", "10:00")


def test_a_half_day_buys_nothing_and_still_sells():
    first = ("2024-11-27", {"TQQQ": _day("2024-11-27", [("10:00", 92.9, 93.0)])})
    half = ("2024-11-29", {"TQQQ": _day("2024-11-29", [("10:00", 50.0, 50.1), ("11:00", 97.0, 97.1)],
                                         prev_close=95.0)})  # fmt: skip
    r = _run([first, half], arms=ONE)
    lots = _lots(r, "session")
    assert len(lots) == 1 and lots[0][4] == "2024-11-29"  # bought the day before, sold on the half day


def test_close_reset_prices_from_the_session_close_once_it_posts_and_counts_again():
    arm = {"close-reset": ("close_reset", "fixed")}
    # Before 16:00 the level is 93% of the previous close (100): 93. After the first quote at or after
    # 16:00 it is 93% of the session's close (90): 83.70, counted from one again.
    quotes = [("10:00", 92.9, 93.0), ("15:59", 87.0, 87.1), ("16:00", 83.6, 83.7), ("16:05", 83.6, 83.7)]
    r = _run([("2024-03-04", {"TQQQ": _day("2024-03-04", quotes, close=90.0)})], arms=arm)
    lots = r["books"]["close-reset"].lots
    assert [(x.stamp[11:16], x.level, x.window) for x in lots] == [
        ("10:00", 93.0, "2024-03-01"),
        ("16:00", 83.7, "2024-03-04"),
    ]
    # The session arm's levels do not reset at the close: its second level is 86.49.
    r = _run([("2024-03-04", {"TQQQ": _day("2024-03-04", quotes, close=90.0)})], arms=ONE)
    assert [x.level for x in r["books"]["session"].lots] == [93.0, 86.49]


def test_close_reset_counts_a_window_across_the_session_boundary():
    arm = {"close-reset": ("close_reset", "fixed")}
    after = ("2024-03-04", {"TQQQ": _day("2024-03-04", [("17:00", 92.9, 93.0)], close=100.0)})
    # Next morning, still the 03-04 close's window: the next level is the second step, 86.49.
    morning = ("2024-03-05", {"TQQQ": _day("2024-03-05", [("09:00", 92.9, 93.0), ("09:01", 86.4, 86.49)],
                                            prev_close=100.0)})  # fmt: skip
    r = _run([after, morning], arms=arm)
    assert [(x.day, x.level, x.window) for x in r["books"]["close-reset"].lots] == [
        ("2024-03-04", 93.0, "2024-03-04"),
        ("2024-03-05", 86.49, "2024-03-04"),
    ]


def test_session_decay_takes_sessions_levels_and_decays_target_by_age():
    arm = {"session-decay": ("session", "decay")}
    buy = ("2024-01-02", {"TQQQ": _day("2024-01-02", [("10:00", 92.9, 93.0), ("10:01", 86.4, 86.49)])})
    # Day 45: the target is the breakeven after costs, a little over cost, not 104%.
    late = ("2024-02-16", {"TQQQ": _day("2024-02-16", [("10:00", 93.05, 93.1)], prev_close=95.0)})
    r = _run([buy, late], arms=arm)
    lots = r["books"]["session-decay"].lots
    assert [x.level for x in lots] == [93.0, 86.49]
    assert lots[0].sold_day == "2024-02-16" and lots[1].sold_day == "2024-02-16"


def test_the_fund_cap_and_the_arm_cap_both_apply():
    quotes = [("10:00", 92.9, 93.0), ("10:01", 86.4, 86.49), ("10:02", 80.4, 80.43), ("10:03", 74.7, 74.8)]
    r = _run([("2024-03-04", {"TQQQ": _day("2024-03-04", quotes)})], arms=ONE)
    assert len(r["books"]["session"].lots) == 3
    saved = m.SPEC["cap_total"]
    m.SPEC["cap_total"] = 4
    try:
        two = {f: _day("2024-03-04", quotes, fund=f) for f in ("TQQQ", "SOXL")}
        r = _run([("2024-03-04", two)], arms=ONE, funds=("TQQQ", "SOXL"))
    finally:
        m.SPEC["cap_total"] = saved
    lots = r["books"]["session"].lots
    # Minute by minute, TQQQ before SOXL: the arm stops at four, the last SOXL level refused.
    assert [(x.fund, x.stamp[11:16]) for x in lots] == [
        ("TQQQ", "10:00"), ("SOXL", "10:00"), ("TQQQ", "10:01"), ("SOXL", "10:01"),
    ]  # fmt: skip


def test_a_skipped_fund_session_fills_nothing_and_its_lots_wait():
    buy = ("2024-03-04", {"TQQQ": _day("2024-03-04", [("10:00", 92.9, 93.0)])})
    r = _run([buy, ("2024-03-05", {"TQQQ": None})], arms=ONE)
    assert r["books"]["session"].lots[0].sold_day is None
    assert r["parts"]["session"]["2024-03-05"][0] == 0.0


# --------------------------------------------------------------------------- the store, splits
def _store(path: Path, days: dict[tuple[str, str], tuple[list, float]]):
    """days: {(fund, session): ([(hh:mm, bid, ask)], close)}"""
    conn = sqlite3.connect(path)
    for ddl in stockfetch.DDL:
        conn.execute(ddl)
    for (fund, s), (quotes, close) in days.items():
        for hhmm, b, a in quotes:
            ts = datetime.fromisoformat(f"{s}T{hhmm}:00").replace(tzinfo=m.NY).timestamp()
            conn.execute("INSERT INTO stock_quotes VALUES (?,?,?,?,?,?,?)", (fund, s, ts, b, a, 1, 1))
        conn.execute(
            "INSERT INTO stock_days VALUES (?,?,?,?,?,?,?,?)",
            (fund, s, "complete", None, len(quotes), close, 0.1, "x"),
        )
    conn.commit()
    return conn


def _regular(bid, ask, every=1):
    """A full regular session's minutes at one quote."""
    return [(f"{h:02d}:{mm:02d}", bid, ask) for h in range(9, 16) for mm in range(60) if (h, mm) >= (9, 30)][
        ::every
    ]


def _read(conn, sessions, calendar=None):
    counts: dict = {}
    with progress.Reporter("item129-test") as rep:
        days = list(m.read_days(conn, ("TQQQ",), sessions, rep, calendar, counts))
    return days, counts


def test_a_split_restates_the_reference_and_a_held_lots_target_through_the_calendar(tmp_path):
    # A 2:1 on 2024-03-05: the 03-04 close of 100 is 50 on 03-05; a lot bought at 93 on 03-04 targets
    # 96.72 then, 48.36 after the split.
    cal = {"TQQQ": (study_splits.Split("TQQQ", "2024-03-05", 2, 1),)}
    conn = _store(tmp_path / "s.db", {
        ("TQQQ", "2024-03-01"): (_regular(99.0, 99.1), 100.0),
        ("TQQQ", "2024-03-04"): ([("08:20", 92.9, 93.0), *_regular(95.0, 95.1)], 100.0),
        ("TQQQ", "2024-03-05"): ([*_regular(48.0, 48.1), ("16:30", 48.4, 48.5)], 49.0),
    })  # fmt: skip
    days, counts = _read(conn, ["2024-03-04", "2024-03-05"], cal)
    assert days[1][1]["TQQQ"].ref == 50.0
    r = m.replay(days, funds=("TQQQ",), arms=ONE)
    (lot,) = r["books"]["session"].lots
    assert lot.sold_day == "2024-03-05" and lot.sell == pytest.approx(48.36 * 2)
    # The same store read with a wrong ratio moves the result: the calendar is what restates it.
    wrong = {"TQQQ": (study_splits.Split("TQQQ", "2024-03-05", 3, 1),)}
    days, _ = _read(conn, ["2024-03-04", "2024-03-05"], wrong)
    assert days[1][1]["TQQQ"].ref != 50.0
    # No ratio arithmetic of the script's own: factors come from study.splits.
    src = SCRIPT.read_text(encoding="utf-8")
    assert "split_factors" in src and not re.search(r"\.to\b|for_", src)


def test_a_fund_session_short_of_its_quotes_or_reference_is_skipped_and_counted(tmp_path):
    conn = _store(tmp_path / "s.db", {
        ("TQQQ", "2024-03-01"): (_regular(99.0, 99.1), 100.0),
        ("TQQQ", "2024-03-04"): (_regular(95.0, 95.1, every=2), 100.0),
        ("TQQQ", "2024-03-06"): (_regular(95.0, 95.1), 100.0),
    })  # fmt: skip
    days, counts = _read(conn, ["2024-03-04", "2024-03-05", "2024-03-06"])
    assert [d["TQQQ"] is None for _, d in days] == [True, True, True]
    assert counts["reasons"] == {
        "too few regular-hours quotes": 1,
        "day not complete": 1,
        "no reference close": 1,
    }
    assert len(counts["eligible"]) == 3 and len(counts["skipped"]) == 3


# --------------------------------------------------------------------------- rows
def test_the_rows_hand_worked_over_two_sessions():
    # 03-04: buys 10 at 93 (lot 1000), marked at 95 (+20). 03-05: sells at the target 96.72: realized
    # net is the money's, the mark's 20 leaves the book.
    a = ("2024-03-04", {"TQQQ": _day("2024-03-04", [("10:00", 92.9, 93.0), ("15:00", 95.0, 95.1)])})
    b = ("2024-03-05", {"TQQQ": _day("2024-03-05", [("10:00", 96.8, 96.9), ("15:00", 97.0, 97.1)],
                                      prev_close=99.0)})  # fmt: skip
    r = m.replay([a, b], funds=("TQQQ",), arms=ONE)
    saved = m.FUNDS
    m.FUNDS = ("TQQQ",)
    try:
        rows = m.session_rows(r, ["2024-03-04", "2024-03-05"], lambda s: 0.05)
    finally:
        m.FUNDS = saved
    money = m.rules.money(10, 93.0, 96.8)  # gapped through the target: fills at the bid
    first, second = rows["session"]
    assert first == {
        "date": "2024-03-04",
        "net": 20.0,
        "bp": 3000.0,
        "days": 3,
        "rate": 0.05,
        "financed": 0.0,
    }
    assert second["net"] == round(money["net_pnl"] - 20.0, 2) and second["days"] == 1
    # hold: 3000 at constant dollars from 03-04's last bid (95) to 03-05's (97).
    assert [x["net"] for x in rows["hold"]] == [0.0, round(3000 * (97 / 95 - 1), 2)]
    assert second["financed"] == rows["hold"][1]["net"] == rows["hold"][1]["financed"]
    assert sum(x["net"] for x in rows["session"]) == pytest.approx(money["net_pnl"])


def test_the_rows_are_fixed_once_written():
    seq = [
        ("2024-03-04", {"TQQQ": _day("2024-03-04", [("10:00", 92.9, 93.0), ("15:00", 95.0, 95.1)])}),
        ("2024-03-05", {"TQQQ": _day("2024-03-05", [("10:00", 90.0, 90.1), ("15:00", 91.0, 91.1)])}),
        ("2024-03-06", {"TQQQ": _day("2024-03-06", [("10:00", 97.0, 97.1)], prev_close=91.0)}),
    ]
    short = m.session_rows(m.replay(seq[:2], funds=("TQQQ",)), ["2024-03-04", "2024-03-05"], lambda s: 0.0)
    long = m.session_rows(m.replay(seq, funds=("TQQQ",)), ["2024-03-04", "2024-03-05", "2024-03-06"],
                          lambda s: 0.0)  # fmt: skip
    for arm in short:
        assert long[arm][:2] == short[arm], arm


# --------------------------------------------------------------------------- the result
def _rows(days, net):
    return [{"date": d, "net": net, "bp": 6000.0, "days": 1, "rate": 0.0, "financed": 0.5} for d in days]


def test_the_result_is_one_the_queue_can_record():
    days = [f"{y}-{mo:02d}-{d:02d}" for y in (2024, 2025) for mo in range(1, 13) for d in (3, 10, 17, 24, 28)]
    days += [f"2026-12-{d:02d}" for d in (9, 10, 11)]
    arms = {a: _rows(days, 1.0) for a in m.ARMS}
    arms["hold"] = [{**r, "net": 0.5, "financed": 0.5} for r in _rows(days, 0.5)]
    doc = json.loads(json.dumps(m.result_doc(arms, sessions=days), default=str))
    rule = studyresult.declared_rule(SCRIPT.read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["splits"] and "bills" in json.dumps(doc["long_run"])
    for arm in [*m.ARMS, "hold"]:
        a = doc["arms"][arm]
        assert {"history", "years", "reference"} <= set(a) and a["parts"][-1]["stored"] == 3
    cards = m.scorecards(arms, {}, m.RULE["years"]["declared"])
    assert set(cards) == set(arms) and all("stats" in c for c in cards.values())


def test_hold_cannot_pass_and_six_failing_arms_fail_the_item():
    verdictdraft = pytest.importorskip("cherrypick.orchestrator.verdictdraft")  # not in backtest's own CI

    days = [
        f"{y}-{mo:02d}-{d:02d}" for y in (2023, 2024, 2025) for mo in range(1, 13) for d in range(1, 29, 3)
    ]
    arms = {a: _rows(days, -1.0) for a in m.ARMS}
    # hold earns well over bills every session: it still fails, on the delta bar, by construction.
    arms["hold"] = [{**r, "net": 5.0, "financed": 5.0} for r in _rows(days, 5.0)]
    doc = m.result_doc(arms, sessions=days)
    assert doc["verdict"]["hold"] == "fail" and "delta" in doc["arms"]["hold"]["history"]["failed"]
    assert verdictdraft.study_word(doc) == "fail"


def _stub_store(monkeypatch, tmp_path, days):
    db = tmp_path / "stock_minutes.db"
    _store(db, days).close()
    monkeypatch.setattr(m, "store_conn", lambda: sqlite3.connect(f"file:{db}?mode=ro", uri=True))
    monkeypatch.setattr(m, "bill_reader", lambda: lambda s: 0.01)
    monkeypatch.setattr(m.common, "out_dir", lambda _item: tmp_path)
    # The tail bar's bootstrap at the declared 10,000 resamples is most of a run's time: fewer here.
    tail = kit_rule.ck.tail_check
    monkeypatch.setattr(kit_rule.ck, "tail_check", lambda *a, **k: tail(*a, **{**k, "resamples": 200}))


def test_the_study_step_runs_whole_on_an_invented_store(tmp_path, monkeypatch, capsys):
    # A dip in January 2021 for the smoke, and sessions on both sides of the declared date.
    days = {("TQQQ", "2021-01-04"): (_regular(99.0, 99.1), 100.0),
            ("TQQQ", "2021-01-05"): ([("08:30", 92.9, 93.0), *_regular(95.0, 95.1)], 95.0),
            ("TQQQ", "2021-01-06"): (_regular(97.0, 97.1), 97.0)}  # fmt: skip
    for s, px in (("2026-12-07", 100.0), ("2026-12-08", 101.0), ("2026-12-09", 99.0), ("2026-12-10", 98.0)):
        days[("TQQQ", s)] = (_regular(px, px + 0.1), px)
    _stub_store(monkeypatch, tmp_path, days)
    assert m.main(["study", "--smoke"]) == 0
    smoke = json.loads((tmp_path / "smoke.json").read_text(encoding="utf-8"))
    assert smoke["smoke"] is True and smoke["lots"]["session"]["TQQQ"]["lots"] == 1
    assert m.main(["study"]) == 0
    doc = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    rule = studyresult.declared_rule(SCRIPT.read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["arms"]["session"]["parts"][-1]["stored"] == 2  # 12-09 and 12-10
    assert set(doc["planned_mde"]) == {*m.ARMS, "hold"} and "scorecard" in doc["arms"]["session"]
    rows = (tmp_path / "trades.jsonl").read_text(encoding="utf-8").splitlines()
    assert rows and all("2026-12-09" not in line and "2026-12-10" not in line for line in rows[1:])
    before = (tmp_path / "trades.jsonl").read_bytes()
    assert m.main(["study", "--out", str(tmp_path / "forward-2027-01.json")]) == 0
    assert (tmp_path / "forward-2027-01.json").exists() and (tmp_path / "trades.jsonl").read_bytes() == before
    capsys.readouterr()


def test_a_forward_read_hands_back_the_history_rows_unchanged(tmp_path, monkeypatch, capsys):
    days = {("TQQQ", "2021-01-04"): (_regular(99.0, 99.1), 100.0),
            ("TQQQ", "2021-01-05"): ([("08:30", 92.9, 93.0), *_regular(95.0, 95.1)], 95.0)}  # fmt: skip
    _stub_store(monkeypatch, tmp_path, days)
    (tmp_path / "trades.jsonl").write_text('{"kept": true}\n', encoding="utf-8")
    assert m.main(["study", "--out", str(tmp_path / "forward-2027-01.json")]) == 0
    assert (tmp_path / "trades.jsonl").read_text(encoding="utf-8") == '{"kept": true}\n'
    capsys.readouterr()


def test_the_smoke_refuses_when_no_arm_bought(tmp_path, monkeypatch):
    days = {("TQQQ", "2021-01-04"): (_regular(99.0, 99.1), 100.0),
            ("TQQQ", "2021-01-05"): (_regular(99.0, 99.1), 99.0)}  # fmt: skip
    _stub_store(monkeypatch, tmp_path, days)
    with pytest.raises(SystemExit, match="no ladder arm bought"):
        m.main(["study", "--smoke"])


# --------------------------------------------------------------------------- the paper ledger
PAPER = Path(os.path.expanduser("~/.cherrypick/data/ladder/paper_trades.db"))


@pytest.mark.skipif(not PAPER.exists(), reason="no paper ledger on this machine")
def test_the_replay_gives_the_lots_paper_recorded():
    """The paper ledger's own ticks through `replay`: the same lots, prices, sizes and sales as the
    paper loop recorded, for the rule arms paper ran from its first tick here."""
    conn = sqlite3.connect(f"file:{PAPER}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    ticks = conn.execute(
        "SELECT symbol, trade_date, ts, bid, ask, ref_close FROM ladder_snapshots "
        "WHERE kind = 'tick' AND status = 'ok' ORDER BY id"
    ).fetchall()
    arms = [r[0] for r in conn.execute("SELECT DISTINCT arm FROM ladder_positions") if r[0] in m.ARMS]
    funds = tuple(f for f in m.FUNDS if any(t["symbol"] == f for t in ticks))
    by: dict[str, dict[str, list]] = {}
    for t in ticks:
        by.setdefault(t["trade_date"], {}).setdefault(t["symbol"], []).append(t)
    seq = []
    for s in sorted(by):
        days = {}
        for fund, ts in by[s].items():
            ref = next((t["ref_close"] for t in ts if t["ref_close"]), None)
            if ref is not None:
                days[fund] = m.Day(fund, s, [(t["ts"][:19], t["bid"], t["ask"]) for t in ts], ref, None)
        seq.append((s, days))
    starts = dict(conn.execute("SELECT arm, MIN(trade_date) FROM ladder_decisions GROUP BY arm").fetchall())
    arms = [a for a in arms if a != "close-reset"]  # its latches start with the arm, mid-ledger
    for arm in arms:
        # Each arm from its own first tick: an arm added later starts with nothing held.
        r = m.replay([x for x in seq if x[0] >= starts[arm]], funds=funds, arms={arm: m.ARMS[arm]})
        want = [
            (x["symbol"], x["buy_time"][:16], x["buy_price"], x["quantity"],
             (x["sell_time"] or "")[:16] or None, x["sell_price"])
            for x in conn.execute(
                "SELECT * FROM ladder_positions WHERE arm = ? ORDER BY buy_time, id", (arm,)
            )
        ]  # fmt: skip
        got = [(x.fund, x.stamp[:16], x.price, x.shares, x.sold_stamp[:16] if x.sold_stamp else None, x.sell)
               for x in sorted(r["books"][arm].lots, key=lambda x: x.stamp)]  # fmt: skip
        assert got == want, arm
    conn.close()


# --------------------------------------------------------------------------- progress
def _small_store(tmp_path):
    """Many rows under few sessions: the two funds' days hold a few quotes each, other symbols' days
    hold many, so a read that scans rather than seeks by (symbol, session) costs far more."""
    path = tmp_path / "stock_minutes.db"
    days = {}
    sessions = ("2024-03-01", "2024-03-04", "2024-03-05", "2024-03-06")
    for s in sessions:
        for fund in m.FUNDS:
            days[(fund, s)] = (
                [(f"{h:02d}:{mm:02d}", 95.0, 95.1) for h in range(9, 16) for mm in (0, 30)],
                100.0,
            )
        for k in range(40):
            quotes = [(f"{h:02d}:{mm:02d}", 9.0, 9.1) for h in range(4, 20) for mm in range(60)]
            days[(f"X{k:02d}", s)] = (quotes, 9.0)
    _store(path, days).close()
    return path


def test_the_study_does_not_go_quiet(tmp_path):
    db = _small_store(tmp_path)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item129-stall") as rep:
                m.trades(conn, rep, through="2024-03-06", rate=lambda s: 0.0)
        finally:
            conn.close()
    guard.assert_quiet()
