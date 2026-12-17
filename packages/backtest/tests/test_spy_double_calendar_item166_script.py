"""Item 166's script (spy_double_calendar_item166.py): invented trades only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import date
from pathlib import Path

import pytest
from cherrypick.core import bs, progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "spy_double_calendar_item166",
    Path(__file__).resolve().parents[1] / "scripts" / "spy_double_calendar_item166.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def _rows(
    session: str, expiry: str, fwd: float, iv: float = 0.20, *, center: float | None = None
) -> list[tuple]:
    """A whole two-sided chain priced Black-76 at r = 0 around `fwd`, $1 strikes, 40 a side."""
    years = max((date.fromisoformat(expiry) - date.fromisoformat(session)).days, 1) / 365.0
    out = []
    for i in range(-40, 41):
        k = round(center if center is not None else fwd) + i
        for r in ("C", "P"):
            p = max(bs.price(fwd, k, years, iv, r, 0.0), 0.05)
            out.append((float(k), "CALL" if r == "C" else "PUT", round(p - 0.02, 2), round(p + 0.02, 2)))
    return out


def _chain(session: str, expiry: str, fwd: float, iv: float = 0.20, center: float | None = None) -> Chain:
    return Chain(_rows(session, expiry, fwd, iv, center=center), session, expiry)


WEEK = {"entry": "2021-03-01", "expiry": "2021-03-05", "back": "2021-04-16"}


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)
    assert m.RULE["tail"]["max_ratio"] == 2.0 and m.RULE["delta"] is False and m.RULE["splits"] == []


def test_the_result_is_one_the_queue_can_record():
    rows = [
        {"date": f"2024-01-{d:02d}", "net": 1.0, "bp": 100.0, "days": 1, "rate": 0.0, "financed": 0.0}
        for d in range(2, 9)
    ]
    doc = json.loads(json.dumps(m.result_doc({"contango": rows}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


# --------------------------------------------------------------------------- the schedule and filter


def test_a_week_enters_on_its_first_full_session_with_a_back_monthly_every_week():
    weeks = m.schedule(date(2020, 1, 2), date(2022, 12, 30))
    assert weeks[0] == {"entry": "2020-01-06", "expiry": "2020-01-10", "back": "2020-02-21"}
    assert len(weeks) >= 150
    for w in weeks:
        assert 21 <= (date.fromisoformat(w["back"]) - date.fromisoformat(w["entry"])).days <= 56
    assert m.schedule(date(2021, 3, 29), date(2021, 4, 2))[0]["expiry"] == "2021-04-01"  # Good Friday
    assert m.schedule(date(2023, 7, 3), date(2023, 7, 7))[0]["entry"] == "2023-07-05"  # early close


def test_contango_reads_the_session_before_entry():
    vix = {"2021-02-26": 20.0, "2021-03-01": 40.0}
    vix3m = {"2021-02-26": 22.0, "2021-03-01": 30.0}
    assert m.contango("2021-03-01", vix, vix3m) is True
    assert m.contango("2021-03-01", {**vix, "2021-02-26": 23.0}, vix3m) is False
    assert m.contango("2021-03-01", {"2021-03-01": 40.0}, vix3m) is None


def test_two_paths_a_week_from_entry_through_expiry(monkeypatch, tmp_path):
    monkeypatch.setattr(m.common, "out_dir", lambda item: tmp_path)
    reqs = m.requests()
    weeks = json.loads((tmp_path / "schedule.json").read_text(encoding="utf-8"))["weeks"]
    assert len(reqs) == 2 * len(weeks)
    assert [r["expiration"] for r in reqs[:2]] == [weeks[0]["expiry"], weeks[0]["back"]]
    assert reqs[0]["start"] == weeks[0]["entry"] and reqs[1]["through"] == weeks[0]["expiry"]


# --------------------------------------------------------------------------- the trade


def test_the_strikes_sit_one_expected_move_either_side():
    ch = _chain("2021-03-01", "2021-03-05", 400.0)
    ks = m.strikes_of(ch)
    atm = ch.by["C"][400.0], ch.by["P"][400.0]
    em = m._mid(atm[0]) + m._mid(atm[1])
    assert ks["em"] == pytest.approx(em)
    assert ks["put"] == round(ch.forward - em) and ks["call"] == round(ch.forward + em)


def test_a_chain_below_the_floor_or_without_a_straddle_opens_nothing():
    rows = [r for r in _rows("2021-03-01", "2021-03-05", 400.0) if abs(r[0] - 400) <= 5]
    assert m.strikes_of(Chain(rows, "2021-03-01", "2021-03-05")) == {"skip": "below the coverage floor"}
    rows = [
        (k, r, None if k == 400.0 and r == "PUT" else b, a)
        for k, r, b, a in _rows("2021-03-01", "2021-03-05", 400.0)
    ]
    assert m.strikes_of(Chain(rows, "2021-03-01", "2021-03-05")) == {"skip": "no straddle"}


def test_a_quiet_week_ending_at_the_money_earns_and_a_breakout_loses():
    front = _chain("2021-03-01", "2021-03-05", 400.0)
    back_in = _chain("2021-03-01", "2021-04-16", 400.0)
    quiet = m.week_trade(WEEK, front, back_in, _chain("2021-03-05", "2021-04-16", 400.0), 400.0)
    out = m.week_trade(WEEK, front, back_in, _chain("2021-03-05", "2021-04-16", 370.0, center=400.0), 370.0)
    assert quiet["net"] > 0 > out["net"]
    assert quiet["debit"] > 0


def test_the_front_legs_settle_at_intrinsic():
    assert m.intrinsic("P", 395.0, 390.0) == 5.0 and m.intrinsic("P", 395.0, 400.0) == 0.0
    assert m.intrinsic("C", 405.0, 410.0) == 5.0 and m.intrinsic("C", 405.0, 400.0) == 0.0


def test_a_back_leg_one_sided_at_exit_is_skipped():
    front = _chain("2021-03-01", "2021-03-05", 400.0)
    back_in = _chain("2021-03-01", "2021-04-16", 400.0)
    ks = m.strikes_of(front)
    rows = [
        (k, r, None if (k, r) == (ks["call"], "CALL") else b, a)
        for k, r, b, a in _rows("2021-03-05", "2021-04-16", 400.0)
    ]
    got = m.week_trade(WEEK, front, back_in, Chain(rows, "2021-03-05", "2021-04-16"), 400.0)
    assert got == {"skip": "no exit quote"}


def test_the_stress_costs_scale():
    q = [{"bid": 1.0, "ask": 1.2}, {"bid": 0.5, "ask": 0.7}]
    assert m.costs(q, opening=True, sell_legs=1, mult=2.0) == pytest.approx(
        2 * m.costs(q, opening=True, sell_legs=1)
    )


# --------------------------------------------------------------------------- the whole study


WEEKS = [
    {"entry": "2021-03-01", "expiry": "2021-03-05", "back": "2021-04-16"},
    {"entry": "2021-03-08", "expiry": "2021-03-12", "back": "2021-04-16"},
    {"entry": "2021-03-15", "expiry": "2021-03-19", "back": "2021-04-16"},
]


def _small_store(tmp_path, monkeypatch):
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
    reqs = []
    for w in WEEKS:
        for s in (w["entry"], w["expiry"]):
            rows = []
            for x in (w["expiry"], w["back"]):
                rows += [("SPY", s, x, k, r, b, a) for k, r, b, a in _rows(s, x, 400.0)]
            for x in range(30):  # other expiries on the same session: a scan reads them, a seek skips
                rows += [("SPY", s, f"2027-{x // 28 + 1:02d}-{x % 28 + 1:02d}", float(k), r, 1.0, 1.1)
                         for k in range(350, 450) for r in ("CALL", "PUT")]  # fmt: skip
            c.executemany("INSERT OR IGNORE INTO eod_chain_quotes (symbol, session, expiration, strike, right, bid, ask) "  # noqa: E501
                          "VALUES (?, ?, ?, ?, ?, ?, ?)", rows)  # fmt: skip
        for x in (w["expiry"], w["back"]):
            reqs.append({"symbol": "SPY", "expiration": x, "start": w["entry"], "through": w["expiry"]})
    c.commit()
    c.close()
    (tmp_path / "path_requests.json").write_text(json.dumps({"requests": reqs}), encoding="utf-8")
    (tmp_path / "schedule.json").write_text(json.dumps({"weeks": WEEKS}), encoding="utf-8")
    monkeypatch.setattr(m.common, "rate_reader", lambda stale: lambda s: 0.01)
    closes = {"VIX": {"2021-02-26": 20.0, "2021-03-05": 30.0, "2021-03-12": 20.0},
              "VIX3M": {"2021-02-26": 22.0, "2021-03-05": 25.0, "2021-03-12": 22.0}}  # fmt: skip
    monkeypatch.setattr(m.volindex, "closes", lambda s: closes[s])
    inputs = Inputs(tmp_path / "path_requests.json")
    inputs.smoke = False
    return inputs, db


def test_the_study_does_not_go_quiet(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item166-stall") as rep:
                got = m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()
    assert [r["date"] for r in got.model["contango"]] == ["2021-03-01", "2021-03-15"]  # week 2 backwardated
    assert len(got.extra["beside"]["always"]) == 3 and not got.extra["skipped"]
    assert got.extra["readings"] == {"contango": 2, "backwardation": 1, "no reading": 0}


def test_the_whole_study_writes_a_result_the_queue_can_record(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item166-e2e") as rep:
            got = m.trades(inputs, conn, rep)
    finally:
        conn.close()
    doc = json.loads(json.dumps(m.result_doc(got.model, extra=got.extra), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["verdict"]["contango"] == "no verdict"  # two invented weeks
    assert doc["beside"]["always"]["reported"] == "never judged"
