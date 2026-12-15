"""Item 126's script (skate_expiry_retest_item126.py): invented trades only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from collections import namedtuple
from datetime import date, timedelta
from pathlib import Path

import pytest
from cherrypick.core import bs, progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "skate_expiry_retest_item126",
    Path(__file__).resolve().parents[1] / "scripts" / "skate_expiry_retest_item126.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

Bar = namedtuple("Bar", "date high low close price_factor")


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    # The queue records the verdict only from this shape, and holds the smoke to it: a result outside
    # it is a study recorded by hand.
    rows = [
        {"date": f"2024-01-{d:02d}", "net": 1.0, "bp": 100.0, "days": 1, "rate": 0.0, "financed": 0.0}
        for d in range(2, 9)
    ]
    doc = json.loads(json.dumps(m.result_doc({"arm": rows}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


# ------------------------------------------------------------------------------------------------
# The calendar and the screener's picks.


def test_an_expiry_session_is_a_trading_friday_or_the_thursday_before_a_holiday_one():
    assert m.is_expiry_session(date(2025, 3, 21))
    assert m.is_expiry_session(date(2025, 4, 17))  # Good Friday 2025
    assert not m.is_expiry_session(date(2025, 3, 20))
    assert not m.is_expiry_session(date(2025, 4, 18))


def test_the_next_report_is_unknown_without_one_either_side_or_after_a_long_gap():
    reports = ["2025-01-30", "2025-04-30", "2025-10-30"]
    assert m.next_report(reports, "2025-03-07") == "2025-04-30"
    assert m.next_report(reports, "2025-04-30") == "2025-04-30"  # a report on the day is still ahead
    assert m.next_report(reports, "2025-01-10") is None  # nothing before it
    assert m.next_report(reports, "2025-11-07") is None  # nothing after it
    assert m.next_report(reports, "2025-06-06") is None  # 183 days between two reports: one is missing


def test_the_14_day_program_sells_two_weeks_out_and_waits_when_a_report_comes_first():
    friday = date(2025, 3, 7)
    assert m.program_expiry("14d", friday, "2025-06-01") == date(2025, 3, 21)
    assert m.program_expiry("14d", friday, "2025-03-21") is None  # the expiry is the report day
    assert m.program_expiry("14d", date(2025, 4, 17), "2025-06-01") == date(2025, 5, 2)  # 15 days


def test_the_screeners_cycle_is_its_monthly_or_the_last_expiry_before_a_report():
    friday = date(2025, 3, 7)
    # April's monthly (Thursday the 17th, Good Friday) is 41 days out: inside 30-60, the latest there.
    assert m.program_expiry("screener", friday, "2025-06-01") == date(2025, 4, 17)
    assert m.program_expiry("screener", friday, "2025-04-01") == date(2025, 3, 28)


# ------------------------------------------------------------------------------------------------
# The schedule.


def _bars(first: str, count: int, factor_from: str | None = None):
    from cherrypick.core import calendar as cal

    out, d = [], date.fromisoformat(first)
    while len(out) < count:
        if cal.is_trading_day(d):
            pf = 0.5 if factor_from and d.isoformat() < factor_from else 1.0
            c = (100 + len(out) % 7) * pf
            out.append(Bar(d.isoformat(), c + pf, c - pf, c, pf))
        d = date.fromordinal(d.toordinal() + 1)
    return out


REPORTS = ["2024-01-25", "2024-04-25", "2024-07-25", "2024-10-24", "2025-01-30", "2025-04-24", "2025-07-24"]


def _plan(bars, reports=REPORTS, listed=lambda d: True, first="2024-09-06"):
    saved = m.SPEC["first_entry"]
    m.SPEC["first_entry"] = first
    try:
        return m.plan_name("TEST", bars, reports, listed)
    finally:
        m.SPEC["first_entry"] = saved


def test_each_program_sells_again_at_the_close_its_last_position_settles():
    got, _ = _plan(_bars("2024-03-01", 330))
    for p in m.PROGRAMS:
        mine = [e for e in got if e["program"] == p]
        assert len(mine) > 3
        assert all(m.is_expiry_session(date.fromisoformat(e["entry"])) for e in mine)
        pairs = list(zip(mine, mine[1:], strict=False))
        assert all(b["entry"] >= a["expiry"] for a, b in pairs)  # one at a time
        # Back to back except where a report or a half day made it wait.
        assert sum(1 for a, b in pairs if b["entry"] == a["expiry"]) >= len(pairs) // 2


def test_both_programs_run_to_the_same_last_close_and_neither_settles_past_it():
    bars = _bars("2024-03-01", 330)
    got, _ = _plan(bars, reports=[*REPORTS, "2025-10-23", "2026-01-29"])
    last = bars[-1].date
    assert max(e["expiry"] for e in got) <= last
    fourteen = max(e["expiry"] for e in got if e["program"] == "14d")
    assert (date.fromisoformat(last) - date.fromisoformat(fourteen)).days <= 14


def test_each_open_week_is_marked_once_on_its_last_session_in_the_price_it_quoted():
    from cherrypick.core import calendar as cal

    bars = _bars("2024-03-01", 360, factor_from="2025-06-02")  # through July 4th, a Friday
    got, _ = _plan(bars)
    at = {b.date: k for k, b in enumerate(bars)}
    long = [
        e for e in got if e["program"] == "screener" and len(m.weeks_between(e["entry"], e["expiry"])) > 3
    ]
    assert long
    thursday = False
    for e in long:
        weeks = [m.week_of(d) for d, _ in e["marks"]]
        assert weeks == [
            w for w in m.weeks_between(e["entry"], e["expiry"])[1:] if w < m.week_of(e["expiry"])
        ]
        for d, close in e["marks"]:
            k = at[d]
            assert e["entry"] < d < e["expiry"]
            assert m.week_of(bars[k + 1].date) != m.week_of(d)  # the week's last session
            assert close == pytest.approx(bars[k].close / bars[k].price_factor)
            thursday |= date.fromisoformat(d).weekday() == 3 and not cal.is_trading_day(
                date.fromisoformat(d) + timedelta(days=1)
            )
    assert thursday  # a holiday Friday's week is marked on its Thursday


def test_no_position_spans_a_report_and_each_takes_the_screeners_haircut():
    got, _ = _plan(_bars("2024-03-01", 330))
    for e in got:
        assert e["expiry"] < m.next_report(REPORTS, e["entry"])
        assert e["haircut"] == (0.65 if e["days"] <= 14 else 0.75)
        assert e["haircut_fixed"] == 0.75
    assert {e["days"] for e in got if e["program"] == "14d"} <= {14, 15}


def test_a_split_in_the_span_waits_and_prices_are_turned_back_into_the_sessions_own():
    got, why = _plan(_bars("2024-03-01", 330, factor_from="2024-10-01"))
    assert why["14d"].get("split") or why["screener"].get("split")
    for e in got:
        assert not (e["entry"] < "2024-10-01" <= e["expiry"])
    early = [e for e in got if e["entry"] < "2024-10-01"]
    assert early and all(99 < e["close"] < 107 for e in early)  # the session's own price, twice the adjusted


def test_a_year_below_the_quality_floor_is_not_entered():
    got, why = _plan(_bars("2024-03-01", 330), listed=lambda d: d[:4] != "2025")
    assert got and all(e["entry"] < "2025" for e in got)
    assert why["14d"]["quality"] > 0


# ------------------------------------------------------------------------------------------------
# One leg, and the weekly rows.


def _chain(session: str, expiry: str, fwd: float = 100.0, vol: float = 0.3, step: float = 1.0):
    years = max((date.fromisoformat(expiry) - date.fromisoformat(session)).days, 1) / 365.0
    rows = []
    k = 60.0
    while k <= 140.0:
        for right in ("C", "P"):
            px = bs.price(fwd, k, years, vol, right, 0.0)
            rows.append((k, right, round(max(px - 0.02, 0.01), 2), round(px + 0.02, 2)))
        k += step
    return Chain(rows, session, expiry)


def test_a_put_and_a_call_are_struck_at_or_past_the_band_and_settle_at_intrinsic():
    ch = _chain("2025-03-07", "2025-03-21")
    put = m.leg_trade("TEST", ch, "put", 92.5, settle=90.0, close=100.0)
    assert put["strike"] == 92.0 and put["owed"] == pytest.approx(200.0) and put["settlement"] == 5.0
    assert put["delta"] > 0 and put["bp"] == pytest.approx(9200.0)
    call = m.leg_trade("TEST", ch, "call", 107.5, settle=100.0, close=100.0)
    assert call["strike"] == 108.0 and call["owed"] == 0 and call["delta"] < 0
    assert call["bp"] == pytest.approx(10000.0)


def test_a_wide_two_sided_leg_is_sold_and_flagged_and_a_one_sided_one_is_skipped():
    ch = _chain("2025-03-07", "2025-03-21")
    assert m.leg_trade("TEST", ch, "put", 92.5, settle=99.0, close=100.0)["tight"] is True
    q = ch.by["P"][92.0]
    mid = (q["bid"] + q["ask"]) / 2
    q["bid"], q["ask"] = round(mid * 5 / 6, 2), round(mid * 7 / 6, 2)  # a third of its mid wide
    wide = m.leg_trade("TEST", ch, "put", 92.5, settle=99.0, close=100.0)
    assert "skip" not in wide and wide["tight"] is False and wide["strike"] == 92.0
    q["bid"] = 0.0
    assert m.leg_trade("TEST", ch, "put", 92.5, settle=99.0, close=100.0) == {"skip": "one-sided"}


def _pos(program, expiry, net, bp=10000.0, days=14, rate=0.05, delta=10.0, f0=100.0, settle=101.0):
    """A position with no Friday marks: all of its net falls in its expiry week."""
    t = {"credit": net, "owed": 0.0, "fees": 0.0, "slip": 0.0, "slip_q": 0.0, "settlement": 0.0,
         "bp": bp, "delta": delta, "f0": f0, "strike": 90.0, "right": "P", "iv": 0.3}  # fmt: skip
    return {"program": program, "symbol": "A", "entry": "2025-03-07", "expiry": expiry, "days": days,
            "rate": rate, "settle": settle, "close": 100.0, "marks": [], "trade": t}  # fmt: skip


def test_an_unmarked_position_falls_in_its_expiry_week_less_its_bill_and_a_quiet_week_is_zero():
    a = [_pos("14d", "2025-03-21", 50.0), _pos("14d", "2025-03-20", 30.0, days=13)]
    b = [_pos("screener", "2025-04-17", 120.0, days=41)]
    weeks = m.weeks_between("2025-03-07", "2025-04-17")
    rows = {r["date"]: r for r in m.weekly_rows(a, b, weeks)}
    assert list(rows) == weeks and rows["2025-03-07"]["net"] == 0 and rows["2025-03-07"]["entries"] == 0
    bill14 = 10000.0 * 0.05 * 14 / 365.0
    assert rows["2025-03-21"]["net"] == pytest.approx(80.0 - bill14 * 27 / 14, abs=1e-3)
    assert rows["2025-03-21"]["financed"] == pytest.approx(20.0)
    bill41 = 10000.0 * 0.05 * 41 / 365.0
    assert rows["2025-04-18"]["net"] == pytest.approx(
        -(120.0 - bill41), abs=1e-3
    )  # Thursday counts in its week
    assert all(r["rate"] == 0.0 and r["days"] == 7 for r in rows.values())


def test_friday_marks_spread_a_position_over_its_weeks_and_add_up_to_its_settled_excess():
    from cherrypick.core import bs

    credit = 100.0 * bs.price(100.0, 95.0, 21 / 365.0, 0.3, "P", 0.0)
    t = {"credit": credit, "owed": 300.0, "fees": 1.5, "slip": 4.0, "slip_q": 2.0, "settlement": 5.0,
         "bp": 9500.0, "delta": 30.0, "f0": 101.0, "strike": 95.0, "right": "P", "iv": 0.3}  # fmt: skip
    p = {"program": "screener", "symbol": "A", "entry": "2025-03-07", "expiry": "2025-03-28", "days": 21,
         "rate": 0.05, "settle": 92.0, "close": 100.0, "trade": t,
         "marks": [["2025-03-14", 97.0], ["2025-03-21", 94.0]]}  # fmt: skip
    path = m.weekly_path(p)
    weeks = [w for w, *_ in path]
    assert weeks == ["2025-03-07", "2025-03-14", "2025-03-21", "2025-03-28"]
    assert path[0][1] == pytest.approx(-5.5)  # opening costs in the entry week
    assert path[1][1] < 0  # a falling stock costs the short put in the week it fell
    assert sum(x for _, x, _, _ in path) == pytest.approx(m.excess(p), abs=1e-9)
    assert sum(d for _, _, d, _ in path) == pytest.approx(30.0 * (92.0 - 101.0), abs=1e-9)
    assert sum(c for *_, c in path) == pytest.approx(9500.0 * 21)
    with_marks = {r["date"]: r["net"] for r in m.weekly_rows([p], [], weeks)}
    p["marks"] = []
    without = {r["date"]: r["net"] for r in m.weekly_rows([p], [], weeks)}
    assert with_marks["2025-03-14"] != 0 and without["2025-03-14"] == 0
    assert sum(with_marks.values()) == pytest.approx(sum(without.values()), abs=1e-3)


def _entry(program, symbol, entry, expiry):
    days = (date.fromisoformat(expiry) - date.fromisoformat(entry)).days
    return {"program": program, "symbol": symbol, "entry": entry, "expiry": expiry, "days": days,
            "haircut": 0.65, "haircut_fixed": 0.75, "close": 100.0, "settle": 101.0, "range": 10.0,
            "marks": [["2025-03-14", 99.0]]}  # fmt: skip


def test_a_name_year_mostly_unlisted_for_one_program_is_dropped_from_both_and_counted():
    entries = [
        _entry("14d", "A", "2025-03-07", "2025-03-21"),
        _entry("14d", "A", "2025-03-21", "2025-04-04"),
        _entry("screener", "A", "2025-03-07", "2025-04-17"),
        _entry("14d", "B", "2025-03-07", "2025-03-21"),
        _entry("screener", "B", "2025-03-07", "2025-04-17"),
    ]

    def chain_for(e):  # A has no 14-day expiries listed; B has everything
        if e["symbol"] == "A" and e["program"] == "14d":
            return None
        return _chain(e["entry"], e["expiry"])

    got, cover = m.price_positions(entries, chain_for, lambda s: 0.04)
    for s in m.SIDES:
        assert cover[s]["dropped_name_years"] == ["A 2025"]
        assert cover[s]["unlisted"] == {"14d 2025": 2}
        assert {p["symbol"] for ps in got[s].values() for p in ps} == {"B"}
        assert cover[s]["by_program"]["screener eligible"] == 1
        assert got[s]["14d"][0]["marks"] == [["2025-03-14", 99.0]]


def test_the_band_on_a_slice_is_the_screener_band_on_the_whole_series():
    from cherrypick.technicals import skate

    hi = [100 + (k * 7919 % 13) for k in range(80)]
    lo = [h - 1 - (k * 104729 % 5) for k, h in enumerate(hi)]
    n = 10
    full = skate.smoothed_range(hi, lo, n, m.SPEC["smoothing"])
    for i in (n + m.SPEC["smoothing"], 40, 79):
        assert m.band_range(hi, lo, i, n) == pytest.approx(full[i])
    assert m.band_range(hi, lo, n + m.SPEC["smoothing"] - 1, n) is None


def test_the_fixed_haircut_leg_is_reported_only_and_never_drops_a_position():
    e = {"program": "14d", "symbol": "A", "entry": "2025-03-07", "expiry": "2025-03-21", "days": 14,
         "haircut": 0.65, "haircut_fixed": 50.0, "close": 100.0, "settle": 101.0, "range": 10.0,
         "marks": []}  # fmt: skip
    got, cover = m.price_positions([e], lambda e: _chain(e["entry"], e["expiry"]), lambda s: 0.04)
    for s in m.SIDES:
        assert len(got[s]["14d"]) == 1 and got[s]["14d"][0]["alt"] is None
        assert cover[s]["skipped"] == []


# ------------------------------------------------------------------------------------------------
# The whole study on an invented store.

POSITIONS = (
    ("14d", "2025-03-07", "2025-03-21"),
    ("14d", "2025-03-21", "2025-04-04"),
    ("screener", "2025-03-07", "2025-04-17"),
)


def _small_store(tmp_path):
    """Many rows under few sessions, so a scan of the store costs far more than a seek: write them to a
    SQLite file under `tmp_path` and return `(inputs, path_to_the_file)`. Do not open the file here: the
    test opens it under the guard, and a connection opened before the guard counts nothing."""
    db = tmp_path / "eod_chains.db"
    c = sqlite3.connect(db)
    c.execute(
        "CREATE TABLE eod_chain_quotes (symbol TEXT NOT NULL, session TEXT NOT NULL, "
        "expiration TEXT NOT NULL, strike REAL NOT NULL, right TEXT NOT NULL, bid REAL, ask REAL, "
        "close REAL, volume REAL, bid_size REAL, ask_size REAL, "
        "PRIMARY KEY (symbol, session, expiration, strike, right))"
    )
    c.execute(
        "CREATE TABLE eod_chain_paths (symbol TEXT NOT NULL, expiration TEXT NOT NULL, start TEXT NOT NULL, "
        "through TEXT NOT NULL, status TEXT NOT NULL, sessions INTEGER NOT NULL DEFAULT 0, "
        "rows INTEGER NOT NULL DEFAULT 0, detail TEXT, fetched_at REAL NOT NULL, "
        "PRIMARY KEY (symbol, expiration, start, through))"
    )
    entries, reqs = [], []
    for sym in ("AAA", "BBB", "CCC"):
        for program, entry, expiry in POSITIONS:
            days = (date.fromisoformat(expiry) - date.fromisoformat(entry)).days
            entries.append({"program": program, "symbol": sym, "entry": entry, "expiry": expiry, "n": 10,
                            "days": days, "haircut": 0.65 if days <= 14 else 0.75, "haircut_fixed": 0.75,
                            "close": 100.0, "settle": 101.0, "range": 12.0,
                            "marks": [[w, 99.0] for w in m.weeks_between(entry, expiry)[1:]
                                      if w < expiry]})  # fmt: skip
            rows = [
                (sym, entry, expiry, float(k), r, round(max(px - 0.02, 0.01), 2), round(px + 0.02, 2))
                for k in range(60, 141)
                for r in ("C", "P")
                for px in [bs.price(100.0, k, days / 365.0, 0.3, r, 0.0)]
            ]
            # Other expiries on the same session: rows a scan would read and a keyed read skips.
            for x in range(30):
                rows += [(sym, entry, f"2027-{x // 28 + 1:02d}-{x % 28 + 1:02d}", float(k), r, 1.0, 1.1)
                         for k in range(60, 141) for r in ("C", "P")]  # fmt: skip
            c.executemany(
                "INSERT OR IGNORE INTO eod_chain_quotes "
                "(symbol, session, expiration, strike, right, bid, ask) VALUES (?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
            c.execute(
                "INSERT INTO eod_chain_paths VALUES (?, ?, ?, ?, 'complete', 1, 162, NULL, 0)",
                (sym, expiry, entry, entry),
            )
            reqs.append({"symbol": sym, "expiration": expiry, "start": entry, "through": entry})
    c.commit()
    c.close()
    (tmp_path / "path_requests.json").write_text(json.dumps({"requests": reqs}), encoding="utf-8")
    (tmp_path / "plan.json").write_text(json.dumps({"entries": entries}), encoding="utf-8")
    return Inputs(tmp_path / "path_requests.json"), db


def test_the_study_does_not_go_quiet(tmp_path):
    # A study that cannot show it reports as it goes is not done.
    inputs, db = _small_store(tmp_path)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item126-stall") as rep:
                got = m.trades(inputs, conn, rep, lambda s: 0.04)
        finally:
            conn.close()
    guard.assert_quiet()
    for s in m.SIDES:
        assert len(got["got"][s]["14d"]) == 6 and len(got["got"][s]["screener"]) == 3


def test_the_whole_study_writes_a_result_the_queue_can_record_and_reports_each_stretch(tmp_path):
    inputs, db = _small_store(tmp_path)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item126-e2e") as rep:
            arms, doc = m.study_doc(inputs, conn, rep, lambda s: 0.04)
            phases = {p["name"]: p for p in rep.doc["phases"]}
    finally:
        conn.close()
    doc = json.loads(json.dumps(doc, default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert set(doc["arms"]) == set(m.JUDGED)
    assert all(len(arms[a]) == len(m.weeks_between("2025-03-07", "2025-04-17")) for a in m.JUDGED)
    assert phases["positions"]["done"] == phases["positions"]["total"] == 9
    assert phases["bars"]["done"] == phases["bars"]["total"] == 1 + len(m.SIDES)
    assert set(doc["beside"]) == set(m.SIDES) and m.rows_file(arms, doc)
    for s in m.SIDES:  # the store's quotes are tight, so the spread-bar subset is every position
        assert "14d-screener@spread bar" in doc["beside"][s]["bars"]
        assert doc["beside"][s]["spread_bar_share"] == {"14d": 1.0, "screener": 1.0}


def test_a_year_fetched_after_the_plan_is_held_to_the_quality_floor_on_what_was_fetched(tmp_path):
    inputs, db = _small_store(tmp_path)
    plan = json.loads((tmp_path / "plan.json").read_text(encoding="utf-8"))
    for e in plan["entries"]:
        e["unread"] = e["symbol"] in ("AAA", "BBB")  # unread when planned: held to the floor now
    (tmp_path / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    conn = sqlite3.connect(db)
    # AAA's fetched chains are one-sided; CCC's too, but CCC's year was read and passed at plan time.
    conn.execute("UPDATE eod_chain_quotes SET bid = 0 WHERE symbol IN ('AAA', 'CCC')")
    conn.commit()
    try:
        with progress.Reporter("item126-floor") as rep:
            got = m.trades(inputs, conn, rep, lambda s: 0.04)
            phases = {p["name"]: p for p in rep.doc["phases"]}
    finally:
        conn.close()
    assert got["floor"] == {"AAA 2025": ["AAA 2025: two-sided share under 0.6"]}
    assert all(p["symbol"] != "AAA" for s in m.SIDES for ps in got["got"][s].values() for p in ps)
    assert phases["quality floor"]["done"] == phases["quality floor"]["total"] == 6


def test_a_year_is_read_and_met_read_and_short_or_unread():
    years = {"two_sided": 0.9, "strikes_per_chain": 40.0}
    doc = {"quotes": {"AAA": {"2021": years, "2022": {**years, "two_sided": 0.3}}}}
    ok, unread = m.quality_years(doc, "AAA")
    assert ok == {"2021"}
    assert "2022" not in unread and {"2023", "2024"} <= unread


def test_the_report_dates_report_progress_per_name(monkeypatch):
    import sys
    import types

    from cherrypick.technicals import land

    class _Ticker:
        def __init__(self, s):
            pass

        def get_earnings_dates(self, limit):
            raise ValueError("no dates")  # a name Yahoo cannot answer: still counted

    class _Db:
        def cursor(self):
            return types.SimpleNamespace(execute=lambda *a: None, fetchall=lambda: [])

        def close(self):
            pass

    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=_Ticker))
    monkeypatch.setattr(land, "_connect", lambda *a: _Db())
    with progress.Reporter("item126-dates") as rep:
        m.fetch_reports(["AAA", "BBB"], rep)
        dates = {p["name"]: p for p in rep.doc["phases"]}
    assert dates["report dates"]["done"] == 2 and set(dates["report dates"]["by"]) == {"AAA", "BBB"}
