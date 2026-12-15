"""Item 125's script (skate_band_formula_item125.py): invented trades only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from collections import namedtuple
from datetime import date
from pathlib import Path

import pytest
from cherrypick.core import bs, progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "skate_band_formula_item125",
    Path(__file__).resolve().parents[1] / "scripts" / "skate_band_formula_item125.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

Bar = namedtuple("Bar", "date high low close price_factor")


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


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


# ------------------------------------------------------------------------------------------------
# The bands.


def _walk(n: int = 120):
    hi, lo, cl = [], [], []
    for i in range(n):
        c = 100 + 10 * ((i * 7) % 13) / 13 + i * 0.1
        cl.append(c)
        hi.append(c + 1 + (i % 3))
        lo.append(c - 1 - (i % 5) * 0.5)
    return hi, lo, cl


def test_the_current_band_is_technicals_skates_own_range():
    from cherrypick.technicals import skate

    hi, lo, cl = _walk()
    for n in (5, 10):
        want = skate.smoothed_range(hi, lo, n, 10)
        for i in (40, 80, 119):
            assert m.current_range(hi, lo, cl, i, n, 10) == pytest.approx(want[i])


def test_the_block_band_averages_back_to_back_true_ranges():
    hi = [10, 11, 12, 13, 14, 15]
    lo = [9, 9, 10, 12, 13, 11]
    cl = [10, 10, 12, 13, 14, 12]
    # n=2, blocks=2 ending at i=5: block (4,5) with prior close cl[3]=13 -> 15-11=4;
    # block (2,3) with prior close cl[1]=10 -> 13-10=3. Mean 3.5.
    assert m.block_range(hi, lo, cl, 5, 2, 2) == pytest.approx(3.5)
    # The prior close widens a block: block (4,5) against a prior close of 20 is 20-11=9.
    assert m.block_range(hi, lo, [*cl[:3], 20, *cl[4:]], 5, 2, 1) == pytest.approx(9)
    assert m.block_range(hi, lo, cl, 3, 2, 2) is None


def test_the_hv_band_is_a_one_sigma_move_over_n_sessions():
    cl = [100.0 * (1.01 if i % 2 else 0.99) ** 1 for i in range(40)]
    got = m.hv_move(cl, 39, 10, 30)
    assert got is not None and got > 0
    assert m.hv_move(cl, 20, 10, 30) is None


def test_band_level_puts_below_calls_above_and_hv_takes_no_haircut():
    assert m.band_level(100, 10, "current", "put", 0.75) == pytest.approx(92.5)
    assert m.band_level(100, 10, "block", "call", 0.75) == pytest.approx(107.5)
    assert m.band_level(100, 10, "hv", "call", 0.75) == pytest.approx(110)


# ------------------------------------------------------------------------------------------------
# The calendar and the entries.


def test_the_expiry_is_the_weekly_12_to_16_days_out():
    assert m.expiry_for(date(2025, 3, 3)) is None  # a Monday: Fridays at 4, 11, 18 days
    assert m.expiry_for(date(2025, 3, 5)) == date(2025, 3, 21)  # a Wednesday: 16 days
    assert m.expiry_for(date(2025, 3, 7)) == date(2025, 3, 21)  # a Friday: 14 days
    # Good Friday 2025-04-18 is a holiday: that week's expiry is the Thursday.
    assert m.expiry_for(date(2025, 4, 3)) == date(2025, 4, 17)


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


def _plan(bars, reports, listed=lambda d, e: True, last="2026-12-31"):
    saved = m.SPEC["first_entry"]
    m.SPEC["first_entry"] = bars[0].date
    try:
        return m.plan_name("TEST", bars, reports, listed, last)
    finally:
        m.SPEC["first_entry"] = saved


def test_one_position_at_a_time_flat_after_each_expiry():
    bars = _bars("2024-01-02", 400)
    reports = ["2023-11-01", "2027-06-01"]  # a gap the rule reads as unknown
    got, why = _plan(bars, reports)
    assert got == [] and why["earnings_unknown"] > 0
    reports = [f"{y}-{mo:02d}-01" for y in (2023, 2024, 2025) for mo in (2, 5, 8, 11)]
    got, _ = _plan(bars, reports)
    assert got
    for a, b in zip(got, got[1:], strict=False):
        assert b["entry"] > a["expiry"]
    assert all(
        12 <= (date.fromisoformat(e["expiry"]) - date.fromisoformat(e["entry"])).days <= 16 for e in got
    )
    assert not any(e["entry"] <= r <= e["expiry"] for e in got for r in reports)


def test_a_split_inside_the_span_is_not_entered_and_prices_are_the_days_own():
    bars = _bars("2024-01-02", 400, factor_from="2024-09-03")
    reports = [f"{y}-{mo:02d}-01" for y in (2023, 2024, 2025) for mo in (2, 5, 8, 11)]
    got, why = _plan(bars, reports)
    assert why["split"] > 0
    first_after = [e for e in got if e["entry"] < "2024-09-03"]
    assert first_after and all(e["expiry"] < "2024-09-03" for e in first_after)
    # Before the split the adjusted close is half the quoted one: the plan stores the quoted price.
    e = first_after[-1]
    bar = next(b for b in bars if b.date == e["entry"])
    assert e["close"] == pytest.approx(bar.close / 0.5)


def test_an_unlisted_expiry_is_not_entered():
    bars = _bars("2024-01-02", 400)
    reports = [f"{y}-{mo:02d}-01" for y in (2023, 2024, 2025) for mo in (2, 5, 8, 11)]
    got, why = _plan(bars, reports, listed=lambda d, e: False)
    assert got == [] and why["not_held"] > 0


# ------------------------------------------------------------------------------------------------
# One leg and the kit's rows.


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


def test_a_put_struck_below_the_band_settles_at_intrinsic_with_the_fee():
    ch = _chain("2025-03-07", "2025-03-21")
    t = m.leg_trade("TEST", ch, "put", 92.5, settle=90.0, close=100.0)
    assert t["strike"] == 92.0
    assert t["owed"] == pytest.approx(200.0)
    assert t["settlement"] == 5.0
    assert t["net"] == pytest.approx(t["credit"] - 200.0 - t["fees"] - t["slip"] - 5.0)
    assert t["delta"] > 0  # a short put is long the stock
    otm = m.leg_trade("TEST", ch, "put", 92.5, settle=99.0, close=100.0)
    assert otm["owed"] == 0 and otm["settlement"] == 0


def test_a_call_struck_above_the_band_holds_the_shares_capital():
    ch = _chain("2025-03-07", "2025-03-21")
    t = m.leg_trade("TEST", ch, "call", 107.3, settle=110.0, close=100.0)
    assert t["strike"] == 108.0
    assert t["owed"] == pytest.approx(200.0)
    assert t["bp"] == pytest.approx(10_000.0)
    assert t["delta"] < 0
    assert m.leg_trade("TEST", None, "call", 107.3, 110.0, 100.0) == {"skip": "no chain"}


def _pair(symbol, entry, expiry, settle, nets):
    legs = {
        b: {"credit": n, "owed": 0.0, "fees": 1.0, "slip": 0.5, "slip_q": 1.0, "settlement": 0.0,
            "delta": 20.0, "f0": 100.0, "bp": 9000.0, "strike": 90.0}
        for b, n in nets.items()
    }  # fmt: skip
    return {
        "symbol": symbol,
        "entry": entry,
        "expiry": expiry,
        "settle": settle,
        "close": 100.0,
        "days": 14,
        **legs,
    }


def test_a_cycle_row_sums_every_names_difference_on_one_expiry():
    rate = lambda s: 0.05  # noqa: E731
    pairs = [
        _pair("AAA", "2025-03-07", "2025-03-21", 101.0, {"current": 30.0, "block": 25.0, "hv": 28.0}),
        _pair("BBB", "2025-03-06", "2025-03-21", 99.0, {"current": 40.0, "block": 50.0, "hv": 41.0}),
        _pair("AAA", "2025-03-24", "2025-04-04", 100.0, {"current": 10.0, "block": 10.0, "hv": 9.0}),
    ]
    rows = m.cycle_rows(pairs, rate, band="block", base="current")
    assert [r["expiry"] for r in rows] == ["2025-03-21", "2025-04-04"]
    first = rows[0]
    assert first["date"] == "2025-03-06" and first["entries"] == 2
    assert first["net"] == pytest.approx((25 - 30) + (50 - 40))
    assert first["rate"] == 0.0
    assert first["financed"] == pytest.approx(0.0)  # same delta, same capital: the bill cancels too
    assert rows[1]["net"] == pytest.approx(0.0)
    own = m.cycle_rows(pairs, rate, band="current", base=None)
    assert own[0]["rate"] == 0.05 and own[0]["net"] == pytest.approx(30 + 40 - 2 * 1.5)
    stressed = m.cycle_rows(pairs, rate, band="block", base="current", mult=1.5)
    assert stressed[0]["net"] == pytest.approx(first["net"])  # equal costs cancel in a difference


def test_coverage_counts_unanswered_paths_skipped_and_empty_ones_unlisted():
    entries = [
        {"symbol": "A", "entry": "2025-03-07", "expiry": "2025-03-21", "settle": 100.0, "close": 100.0,
         "offsets": {"current": 10.0, "block": 10.0, "hv": 8.0}},
        {"symbol": "B", "entry": "2025-03-07", "expiry": "2025-03-21", "settle": 100.0, "close": 100.0,
         "offsets": {"current": 10.0, "block": 10.0, "hv": 8.0}},
        {"symbol": "C", "entry": "2025-03-07", "expiry": "2025-03-21", "settle": 100.0, "close": 100.0,
         "offsets": {"current": 10.0, "block": 10.0, "hv": 8.0}},
    ]  # fmt: skip

    def chain_for(e):
        if e["symbol"] == "A":
            return _chain(e["entry"], e["expiry"])
        if e["symbol"] == "B":
            return None
        raise LookupError("never answered")

    pairs, cover = m.price_pairs(entries, chain_for, 0.75)
    for s in m.SIDES:
        assert [p["symbol"] for p in pairs[s]] == ["A"]
        assert cover[s]["eligible"] == ["2025-03-07", "2025-03-07"]
        assert cover[s]["skipped"] == ["2025-03-07"]


# ------------------------------------------------------------------------------------------------
# The stall guard.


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
        for entry, expiry in (("2025-03-07", "2025-03-21"), ("2025-03-24", "2025-04-04")):
            years = 14 / 365.0
            rows = []
            for k in range(60, 141):
                for right in ("C", "P"):
                    px = bs.price(100.0, k, years, 0.3, right, 0.0)
                    rows.append(
                        (
                            sym,
                            entry,
                            expiry,
                            float(k),
                            right,
                            round(max(px - 0.02, 0.01), 2),
                            round(px + 0.02, 2),
                        )
                    )
            # Other expiries on the same session: rows a scan would read and a keyed read skips.
            for x in range(60):
                rows += [(sym, entry, f"2027-{x // 28 + 1:02d}-{x % 28 + 1:02d}", float(k), r, 1.0, 1.1)
                         for k in range(60, 141) for r in ("C", "P")]  # fmt: skip
            c.executemany(
                "INSERT INTO eod_chain_quotes (symbol, session, expiration, strike, right, bid, ask) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
            c.execute(
                "INSERT INTO eod_chain_paths VALUES (?, ?, ?, ?, 'complete', 1, 162, NULL, 0)",
                (sym, expiry, entry, entry),
            )
            entries.append({"symbol": sym, "entry": entry, "expiry": expiry, "n": 10, "close": 100.0,
                            "settle": 101.0,
                            "offsets": {"current": 9.0, "block": 10.0, "hv": 7.0}})  # fmt: skip
            reqs.append({"symbol": sym, "expiration": expiry, "start": entry, "through": entry})
    c.commit()
    c.close()
    (tmp_path / "path_requests.json").write_text(json.dumps({"requests": reqs}), encoding="utf-8")
    (tmp_path / "plan.json").write_text(json.dumps({"entries": entries}), encoding="utf-8")
    return Inputs(tmp_path / "path_requests.json"), db


def test_the_study_does_not_go_quiet(tmp_path):
    # Fails until `_small_store` is written: a study that cannot show it reports as it goes is not done.
    inputs, db = _small_store(tmp_path)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item125-stall") as rep:
                got = m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()
    assert all(len(got["pairs"][s]) == 6 for s in m.SIDES)


def test_the_hv_band_is_reported_only_and_never_drops_a_judged_pair():
    e = {"symbol": "A", "entry": "2025-03-07", "expiry": "2025-03-21", "settle": 100.0, "close": 100.0,
         "offsets": {"current": 10.0, "block": 10.0, "hv": 500.0}}  # fmt: skip
    pairs, cover = m.price_pairs([e], lambda e: _chain(e["entry"], e["expiry"]), 0.75)
    for s in m.SIDES:
        assert len(pairs[s]) == 1 and pairs[s][0]["hv"] is None
        assert cover[s]["skipped"] == []


def _wide(ch, right: str, below: float):
    """`ch` with every `right` quote under `below` widened to a third of its mid: two-sided, but past
    `core.legbars`' spread bar."""
    for k, q in ch.by[right].items():
        if k < below:
            mid = (q["bid"] + q["ask"]) / 2
            q["bid"], q["ask"] = round(mid * 5 / 6, 2), round(mid * 7 / 6, 2)
    return ch


def test_a_wide_two_sided_leg_is_sold_and_flagged_and_a_one_sided_one_is_skipped():
    ch = _wide(_chain("2025-03-07", "2025-03-21"), "P", 95.0)
    wide = m.leg_trade("TEST", ch, "put", 92.5, settle=99.0, close=100.0)
    assert "skip" not in wide and wide["tight"] is False
    assert (
        wide["slip"]
        > m.leg_trade("TEST", _chain("2025-03-07", "2025-03-21"), "put", 92.5, 99.0, 100.0)["slip"]
    )
    assert m.leg_trade("TEST", _chain("2025-03-07", "2025-03-21"), "put", 97.5, 99.0, 100.0)["tight"] is True
    ch.by["P"][92.0]["bid"] = 0.0
    assert m.leg_trade("TEST", ch, "put", 92.5, settle=99.0, close=100.0) == {"skip": "one-sided"}


def test_each_bands_skip_is_counted_on_its_own():
    e = {"symbol": "A", "entry": "2025-03-07", "expiry": "2025-03-21", "settle": 100.0, "close": 100.0,
         "offsets": {"current": 10.0, "block": 12.0, "hv": 10.0}}  # fmt: skip

    def chain_for(e):
        ch = _chain(e["entry"], e["expiry"])
        for right in ("C", "P"):
            for q in ch.by[right].values():
                q["bid"] = 0.0
        return ch

    _, cover = m.price_pairs([e], chain_for, 0.75)
    for s in m.SIDES:
        assert cover[s]["skipped"] == ["2025-03-07"]
        assert cover[s]["why"]["current: one-sided"] == 1 and cover[s]["why"]["block: one-sided"] == 1


def test_the_spread_bar_subset_is_reported_beside_and_never_drops_a_judged_pair():
    entries = [
        {
            "symbol": s,
            "entry": "2025-03-07",
            "expiry": "2025-03-21",
            "settle": 100.0,
            "close": 100.0,
            "offsets": {"current": 10.0, "block": 10.0, "hv": 10.0},
        }  # fmt: skip
        for s in ("A", "B")
    ]

    def chain_for(e):
        ch = _chain(e["entry"], e["expiry"])
        return _wide(_wide(ch, "P", 95.0), "C", 200.0) if e["symbol"] == "B" else ch

    pairs, cover = m.price_pairs(entries, chain_for, 0.75)
    for s in m.SIDES:
        assert [p["symbol"] for p in pairs[s]] == ["A", "B"] and cover[s]["skipped"] == []
    assert [p["symbol"] for p in pairs["put"] if p["block"]["tight"] and p["current"]["tight"]] == ["A"]


def test_the_whole_study_writes_a_result_the_queue_can_record(tmp_path):
    inputs, db = _small_store(tmp_path)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item125-e2e") as rep:
            arms, doc = m.study_doc(inputs, conn, rep, lambda s: 0.04)
    finally:
        conn.close()
    doc = json.loads(json.dumps(doc, default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert set(doc["arms"]) == set(m.JUDGED)
    assert all(len(arms[a]) == 2 for a in m.JUDGED)  # two expiries, three names each
    assert set(doc["skips"]) == set(m.SIDES)
    assert m.rows_file(arms, doc)
    for s in m.SIDES:  # the store's quotes are tight, so the spread-bar subset is every pair
        assert "block-current@spread bar" in doc["beside"][s]["bars"]
        assert doc["beside"][s]["spread_bar_share"] == 1.0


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
        with progress.Reporter("item125-floor") as rep:
            got = m.trades(inputs, conn, rep)
    finally:
        conn.close()
    assert {e["symbol"] for e in got["entries"]} == {"BBB", "CCC"}
    assert got["floor"] == {"AAA 2025": ["AAA 2025: two-sided share under 0.6"]}
    for s in m.SIDES:
        assert "2025-03-07" in got["coverage"][s]["eligible"]
        assert all(p["symbol"] != "AAA" for p in got["pairs"][s])


def test_a_year_is_read_and_met_read_and_short_or_unread():
    years = {"two_sided": 0.9, "strikes_per_chain": 40.0}
    doc = {"quotes": {"AAA": {"2021": years, "2022": {**years, "two_sided": 0.3}}}}
    ok, unread = m.quality_years(doc, "AAA")
    assert ok == {"2021"}
    assert "2022" not in unread and {"2023", "2024"} <= unread


def test_the_report_dates_floor_and_bars_each_report_progress(tmp_path, monkeypatch):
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
    with progress.Reporter("item125-dates") as rep:
        m.fetch_reports(["AAA", "BBB"], rep)
        dates = {p["name"]: p for p in rep.doc["phases"]}
    assert dates["report dates"]["done"] == 2 and set(dates["report dates"]["by"]) == {"AAA", "BBB"}

    inputs, db = _small_store(tmp_path)
    plan = json.loads((tmp_path / "plan.json").read_text(encoding="utf-8"))
    for e in plan["entries"]:
        e["unread"] = True
    (tmp_path / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item125-phases") as rep:
            m.study_doc(inputs, conn, rep, lambda s: 0.04)
            phases = {p["name"]: p for p in rep.doc["phases"]}
    finally:
        conn.close()
    assert phases["quality floor"]["done"] == phases["quality floor"]["total"] == 6
    assert phases["bars"]["done"] == phases["bars"]["total"] == 1 + len(m.SIDES)
