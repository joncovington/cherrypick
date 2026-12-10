"""Item 128's script (skate_call_haircut_item128.py): invented trades only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from collections import namedtuple
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core import bs, progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "skate_call_haircut_item128",
    Path(__file__).resolve().parents[1] / "scripts" / "skate_call_haircut_item128.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

Bar = namedtuple("Bar", "date high low close price_factor")


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)
    assert m.RULE["splits"] == [] and m.RULE["min_n"] == 100
    assert m.RULE["holm"]["bars"] == ["capital", "delta"]
    assert m.JUDGED == ("call:0.75-0.65", "call:0.75-screener")


def test_the_result_is_one_the_queue_can_record():
    rows = [
        {"date": f"2024-01-{d:02d}", "net": 1.0, "bp": 100.0, "days": 1, "rate": 0.0, "financed": 0.0}
        for d in range(2, 9)
    ]
    doc = json.loads(json.dumps(m.result_doc({"arm": rows}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_samples_smokes_then_fetches_and_studies_and_is_read_again_weekly():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]
    assert m.REREAD_DAYS == 7


def test_the_programs_are_item_126s():
    assert m.P.__name__ == "skate_expiry_retest_item126"
    assert m.P.PROGRAMS == ("14d", "screener")


# ------------------------------------------------------------------------------------------------
# The windows.


def test_a_windows_judged_weeks_end_the_screeners_longest_expiry_before_its_last_close():
    assert m.judged_through("2021-03-05") == "2021-01-01"
    weeks = m.window_weeks("2020-01-01", "2021-03-05")
    assert weeks[0] == "2020-01-03" and weeks[-1] == "2021-01-01" and len(weeks) == 53
    assert m.window_weeks("2026-12-11", "2027-02-11") == []  # not run long enough yet
    assert m.window_weeks("2026-12-11", "2027-02-12") == ["2026-12-11"]


def _bars(first: str, count: int):
    out, d = [], date.fromisoformat(first)
    from cherrypick.core import calendar as cal

    while len(out) < count:
        if cal.is_trading_day(d):
            c = 100 + len(out) % 7
            out.append(Bar(d.isoformat(), c + 1.0, c - 1.0, float(c), 1.0))
        d += timedelta(days=1)
    return out


REPORTS = ["2019-10-24", "2020-01-30", "2020-04-30", "2020-07-30", "2020-10-29", "2021-01-28", "2021-04-29"]


def test_a_window_is_planned_from_its_first_entry_on_bars_cut_at_its_end():
    bars = _bars("2019-03-01", 600)
    w = m.SPEC["windows"][0]
    got, _ = m.plan_window("TEST", bars, REPORTS, lambda d: True, w)
    assert got and {e["window"] for e in got} == {"2020"}
    assert min(e["entry"] for e in got) >= "2020-01-01"
    assert max(e["entry"] for e in got) <= m.judged_through(w["bars_through"])
    assert max(e["expiry"] for e in got) <= w["bars_through"]
    assert {e["program"] for e in got} == {"14d", "screener"}
    assert m.P.SPEC["first_entry"] == "2021-01-04"  # item 126's own spec is left as it was


def test_the_quality_floor_is_read_from_2020():
    years = {"two_sided": 0.9, "strikes_per_chain": 40.0}
    doc = {"quotes": {"AAA": {"2020": years, "2021": {**years, "two_sided": 0.3}}}}
    ok, unread = m.quality_years(doc, "AAA")
    assert "2020" in ok and "2021" not in ok and "2022" in unread
    assert m.P.SPEC["first_entry"] == "2021-01-04"


def test_a_later_read_keeps_the_first_reads_names_and_its_report_dates_before_the_cut():
    prior = {"universe": {"names": ["AAA"], "label": "first"},
             "reports": {"source": "s", "dates": {"AAA": ["2020-01-30", "2026-12-10"]}}}  # fmt: skip
    now = {"source": "s", "dates": {"AAA": ["2020-02-06", "2027-01-28"], "BBB": ["2027-01-01"]}}
    uni, rep = m.frozen(prior, {"names": ["AAA", "BBB"]}, now)
    assert uni["names"] == ["AAA"]
    assert rep["dates"] == {"AAA": ["2020-01-30", "2027-01-28"]}
    assert m.frozen(None, {"names": ["BBB"]}, now) == ({"names": ["BBB"]}, now)


# ------------------------------------------------------------------------------------------------
# Pricing.


def _chain(session: str, expiry: str, fwd: float = 100.0, vol: float = 0.3):
    years = max((date.fromisoformat(expiry) - date.fromisoformat(session)).days, 1) / 365.0
    rows = []
    for k in range(60, 141):
        for right in ("C", "P"):
            px = bs.price(fwd, float(k), years, vol, right, 0.0)
            rows.append((float(k), right, round(max(px - 0.02, 0.01), 2), round(px + 0.02, 2)))
    return Chain(rows, session, expiry)


def _entry(program, symbol, entry, expiry):
    days = (date.fromisoformat(expiry) - date.fromisoformat(entry)).days
    return {"program": program, "symbol": symbol, "entry": entry, "expiry": expiry, "days": days,
            "haircut": 0.65 if days <= 14 else 0.75, "close": 100.0, "settle": 101.0, "range": 12.0,
            "window": "2020", "marks": []}  # fmt: skip


def test_a_14_day_position_carries_both_haircuts_legs_and_the_screener_its_own():
    entries = [
        _entry("14d", "A", "2020-03-06", "2020-03-20"),
        _entry("screener", "A", "2020-03-06", "2020-04-17"),
    ]
    got, cover = m.price_positions(entries, lambda e: _chain(e["entry"], e["expiry"]), lambda s: 0.01)
    p = got["call"]["14d"][0]
    assert p["trade"]["strike"] == 109.0 and p["base"]["strike"] == 108.0  # 100 + 0.75 x 12, + 0.65 x 12
    assert got["put"]["14d"][0]["trade"]["strike"] == 91.0 and got["put"]["14d"][0]["base"]["strike"] == 92.0
    assert "base" not in got["call"]["screener"][0] and got["call"]["screener"][0]["trade"]["strike"] == 109.0
    assert cover["call"]["0.75-0.65"]["eligible"] == ["2020-03-06"]
    assert cover["call"]["0.75-screener"]["eligible"] == ["2020-03-06", "2020-03-06"]


def test_a_14_day_position_whose_base_leg_cannot_be_priced_is_skipped_on_both_differences():
    def chain_for(e):
        ch = _chain(e["entry"], e["expiry"])
        ch.by["C"][108.0]["bid"] = 0.0
        return ch

    got, cover = m.price_positions(
        [_entry("14d", "A", "2020-03-06", "2020-03-20")], chain_for, lambda s: 0.01
    )
    assert got["call"]["14d"] == [] and len(got["put"]["14d"]) == 1
    for d in m.DIFFS:
        assert cover["call"][d]["skipped"] == ["2020-03-06"]
    assert cover["call"]["why"] == {"14d: one-sided": 1}


def test_a_name_year_mostly_unlisted_for_one_program_is_dropped_from_both():
    entries = [
        _entry("14d", "A", "2020-03-06", "2020-03-20"),
        _entry("14d", "A", "2020-03-20", "2020-04-03"),
        _entry("screener", "A", "2020-03-06", "2020-04-17"),
        _entry("14d", "B", "2020-03-06", "2020-03-20"),
    ]

    def chain_for(e):
        return None if (e["symbol"], e["program"]) == ("A", "14d") else _chain(e["entry"], e["expiry"])

    got, cover = m.price_positions(entries, chain_for, lambda s: 0.01)
    assert cover["call"]["dropped_name_years"] == ["A 2020"] and cover["call"]["unlisted"] == {"14d 2020": 2}
    assert {p["symbol"] for ps in got["call"].values() for p in ps} == {"B"}


def test_the_haircut_difference_is_zero_where_both_legs_are_one_strike():
    entries = [_entry("14d", "A", "2020-03-06", "2020-03-20")]
    got, _ = m.price_positions(entries, lambda e: _chain(e["entry"], e["expiry"]), lambda s: 0.01)
    weeks = m.P.weeks_between("2020-03-06", "2020-03-20")
    rows = m.diff_rows(got, "call", "0.75-0.65", weeks)
    assert any(r["net"] != 0 for r in rows)  # 109 against 108
    same = {
        s: {p: [{**q, "base": q["trade"]} for q in ps] for p, ps in sides.items()} for s, sides in got.items()
    }
    assert all(r["net"] == 0 and r["financed"] == 0 for r in m.diff_rows(same, "call", "0.75-0.65", weeks))


def test_a_piece_outside_the_judged_weeks_is_not_counted():
    entries = [_entry("14d", "A", "2020-12-24", "2021-01-08")]
    got, _ = m.price_positions(entries, lambda e: _chain(e["entry"], e["expiry"]), lambda s: 0.01)
    inside = m.diff_rows(got, "call", "0.75-screener", ["2020-12-25", "2021-01-01"])
    assert [r["date"] for r in inside] == ["2020-12-25", "2021-01-01"]
    assert all(r["entries"] == 0 for r in inside)  # it settles in a week the window does not judge


# ------------------------------------------------------------------------------------------------
# The whole study on an invented store.

POSITIONS = (
    ("14d", "2020-03-06", "2020-03-20"),
    ("14d", "2020-03-20", "2020-04-03"),
    ("screener", "2020-03-06", "2020-04-17"),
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
            e = _entry(program, sym, entry, expiry)
            e["marks"] = [[w, 99.0] for w in m.P.weeks_between(entry, expiry)[1:] if w < expiry]
            entries.append(e)
            days = e["days"]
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
    weeks = {"2020": m.P.weeks_between("2020-03-06", "2020-04-17"), "forward": []}
    (tmp_path / "path_requests.json").write_text(json.dumps({"requests": reqs}), encoding="utf-8")
    (tmp_path / "plan.json").write_text(json.dumps({"entries": entries, "weeks": weeks}), encoding="utf-8")
    return Inputs(tmp_path / "path_requests.json"), db


def test_the_study_does_not_go_quiet(tmp_path):
    # A study that cannot show it reports as it goes is not done.
    inputs, db = _small_store(tmp_path)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item128-stall") as rep:
                got = m.trades(inputs, conn, rep, lambda s: 0.01)
        finally:
            conn.close()
    guard.assert_quiet()
    for s in m.SIDES:
        assert len(got["got"][s]["14d"]) == 6 and len(got["got"][s]["screener"]) == 3


def test_the_whole_study_writes_a_result_the_queue_can_record_and_reports_each_stretch(tmp_path):
    inputs, db = _small_store(tmp_path)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item128-e2e") as rep:
            arms, doc = m.study_doc(inputs, conn, rep, lambda s: 0.01)
            phases = {p["name"]: p for p in rep.doc["phases"]}
    finally:
        conn.close()
    doc = json.loads(json.dumps(doc, default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert set(doc["arms"]) == set(m.JUDGED)
    assert all(len(arms[a]) == 7 for a in m.JUDGED)  # 2020-03-06 to 2020-04-17
    assert doc["verdict"] == {a: "no verdict" for a in m.JUDGED}  # under 100 weeks
    assert doc["weeks_by_window"] == {"2020": 7, "forward": 0}
    assert phases["positions"]["done"] == phases["positions"]["total"] == 9
    assert phases["bars"]["done"] == phases["bars"]["total"] == 1 + len(m.SIDES)
    assert m.rows_file(arms, doc)
    for s in m.SIDES:
        assert "0.75-0.65@2020 only" in doc["beside"][s]["bars"]
        assert "0.75-screener@spread bar" in doc["beside"][s]["bars"]
        assert doc["beside"][s]["spread_bar_share"] == {"14d": 1.0, "screener": 1.0}
