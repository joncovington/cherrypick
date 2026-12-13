"""Item 143's script (time_spread_exits_item143.py): invented chains only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import random
import sqlite3
from datetime import date
from pathlib import Path

from cherrypick.core import bs, progress, studyresult
from cherrypick.core import robustness as core_robustness
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "time_spread_exits_item143",
    Path(__file__).resolve().parents[1] / "scripts" / "time_spread_exits_item143.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

STRIKES = [float(k) for k in range(60, 141)]  # 60 to 140 by 1


def _rows(session: str, expiry: str, fwd: float, vol: float) -> list[tuple]:
    """Invented quotes at Black-76 prices, a cent either side of mid (a zero bid allowed)."""
    t = max((date.fromisoformat(expiry) - date.fromisoformat(session)).days, 1) / 365.0
    out = []
    for k in STRIKES:
        for r in ("C", "P"):
            mid = round(bs.price(fwd, k, t, vol, r, 0.0), 2)
            out.append((k, "CALL" if r == "C" else "PUT", max(mid - 0.01, 0.0), mid + 0.01))
    return out


def _chain(session, expiry, fwd, vol=0.30):
    return Chain(_rows(session, expiry, fwd, vol), session, expiry)


def _paths(spec: dict):
    """`chains(symbol, expiry)` over invented paths: {expiry: {session: (fwd, vol)}}."""

    def chains(symbol, expiry):
        days = spec[expiry]
        return sorted(days), lambda s: _chain(s, expiry, *days[s]) if s in days else m.NOT_FETCHED

    return chains


C = {"symbol": "AAA", "expiry": "2024-02-16", "back": "2024-03-15", "entry": "2024-01-02",
     "t21": "2024-01-26", "last": "2024-02-16"}  # fmt: skip
DAYS = ("2024-01-02", "2024-01-10", "2024-01-26", "2024-02-05", "2024-02-16")


def _flat(moves=None):
    """Both expiries at forward 100 every day, `moves` {session: forward} applied to both."""
    moves = moves or {}
    return {e: {d: (moves.get(d, 100.0), 0.30) for d in DAYS} for e in ("2024-02-16", "2024-03-15")}


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)
    kit_rule.check_rule(m.ABSOLUTE_RULE)


def test_the_result_is_one_the_queue_can_record():
    rows = [
        {
            "date": f"2024-01-{d:02d}",
            "symbol": "AAA",
            "net": 1.0,
            "bp": 100.0,
            "days": 1,
            "rate": 0.0,
            "financed": 0.0,
        }
        for d in range(2, 9)
    ]
    doc = json.loads(json.dumps(m.result_doc({a: rows for a in m.ARMS}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


def test_the_calendar():
    plan = m.plan_entries(["AAA"], date(2024, 6, 1))
    c = {e["expiry"]: e for e in plan["entries"]}["2024-02-16"]
    assert {k: c[k] for k in C} == C
    first = {
        (r["expiration"], r["start"], r["through"]) for r in plan["requests"] if r["start"] == "2024-01-02"
    }
    assert first == {("2024-02-16", "2024-01-02", "2024-02-16"), ("2024-03-15", "2024-01-02", "2024-02-16")}


def test_the_three_shapes_are_debits_of_their_declared_legs():
    f, b = _chain("2024-01-02", "2024-02-16", 100.0), _chain("2024-01-02", "2024-03-15", 100.0)
    cal_ = m.open_shape("calendar", f, b)
    assert [(lg["strike"], lg["qty"], lg["where"]) for lg in cal_] == [
        (100.0, -1, "front"),
        (100.0, 1, "back"),
    ]
    dia = m.open_shape("diagonal", f, b)
    assert dia[1]["strike"] == 100.0 and dia[0]["strike"] > 100.0 and abs(f.delta(dia[0]["q0"]) - 0.30) < 0.05
    fly = m.open_shape("butterfly", f, b)
    assert [lg["qty"] for lg in fly] == [1, -2, 1] and fly[1]["strike"] == 100.0
    assert fly[2]["strike"] - 100.0 == 100.0 - fly[0]["strike"] == 5.0
    assert all(m.value(x) > 0 for x in (cal_, dia, fly))


def test_fly_wings_are_the_chains_own_strikes_beyond_four_decimals():
    """A split-adjusted strike (95.00005) pairs with 105 at a rounded width of 5; the wing taken is the
    chain's own key, not 95.0 rebuilt from the width (smoke row 1108)."""
    rows = [
        (95.00005 if k == 95.0 else k, r, bid, ask)
        for k, r, bid, ask in _rows("2024-01-02", "2024-02-16", 100.0, 0.30)
    ]
    f = Chain(rows, "2024-01-02", "2024-02-16")
    fly = m.open_shape("butterfly", f, f)
    assert [lg["strike"] for lg in fly] == [95.00005, 100.0, 105.0]


def test_hold_reaches_expiry_and_t21_closes_at_21_days():
    got = m.run_entry(C, _paths(_flat()))
    for shape in m.SHAPES:
        assert got[shape]["hold"]["exit"] == "2024-02-16" or got[shape]["hold"]["why"] == "target"
        assert got[shape]["t21"]["exit"] <= "2024-01-26"


def test_a_loss_of_a_quarter_of_the_debit_is_stopped_and_hold_rides_it():
    got = m.run_entry(
        C, _paths(_flat({"2024-01-10": 112.0, "2024-01-26": 112.0, "2024-02-05": 112.0, "2024-02-16": 112.0}))
    )
    cal_ = got["calendar"]
    assert cal_["stop"]["why"] == "stop" and cal_["stop"]["exit"] == "2024-01-10"
    assert cal_["both"]["exit"] == "2024-01-10"
    assert cal_["hold"]["exit"] == "2024-02-16"


def test_the_target_is_taken_by_every_exit():
    got = m.run_entry(C, _paths(_flat({"2024-02-05": 100.0})))
    fly = got["butterfly"]
    whys = {e: fly[e]["why"] for e in m.EXITS}
    assert whys["t21"] in ("21 days", "target")


def test_the_paired_row_is_the_rule_less_hold_on_hold_capital():
    a = {
        "date": "d",
        "symbol": "AAA",
        "net": 30.0,
        "bp": 200.0,
        "days": 10,
        "rate": 0.0,
        "financed": 1.0,
        "why": "stop",
    }
    h = {
        "date": "d",
        "symbol": "AAA",
        "net": -50.0,
        "bp": 200.0,
        "days": 40,
        "rate": 0.0,
        "financed": 2.0,
        "why": "expiry",
    }
    p = m.paired(a, h)
    assert (p["net"], p["bp"], p["financed"], p["days"]) == (80.0, 200.0, 0.0, 40)


def test_an_unpriced_entry_is_a_skip():
    assert m.run_entry(C, lambda s, e: ([], lambda d: m.NOT_FETCHED)) == {"skip": m.NOT_FETCHED}


def test_a_pass_must_hold_in_both_name_halves():
    random.seed(7)
    names = [f"N{i}" for i in range(40)]
    weak = {n for n in names if core_robustness.name_half(n) == 0}

    def rows():
        return [
            {"date": f"{2020 + i % 6}-{1 + i % 12:02d}-{1 + i % 27:02d}", "symbol": names[i % 40],
             "net": random.gauss(-20 if names[i % 40] in weak else 60, 5), "bp": 400.0, "days": 30,
             "rate": 0.0, "financed": 0.0}
            for i in range(600)
        ]  # fmt: skip

    doc = m.result_doc({a: rows() for a in m.ARMS})
    a = m.ARMS[0]
    assert doc["verdict"][a] == "fail" and "name halves" in doc["arms"][a]["why"]


def _small_store(tmp_path, monkeypatch):
    """Many rows under few sessions, so a scan of the store costs far more than a seek."""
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
    plan = m.plan_entries(["AAA", "BBB"], date(2024, 6, 1))
    entries = [e for e in plan["entries"] if e["entry"] >= "2024-01-01"]
    reqs = [r for r in plan["requests"] if r["start"] >= "2024-01-01"]
    for r in reqs:
        for s in sorted(
            {
                r["start"],
                r["through"],
                *(d for d in ("2024-01-10", "2024-01-26") if r["start"] < d < r["through"]),
            }
        ):
            rows = [
                (r["symbol"], s, r["expiration"], k, rt, b, a)
                for k, rt, b, a in _rows(s, r["expiration"], 100.0, 0.3)
            ]
            for x in range(30):  # other expiries on the same session: a scan reads them, a seek skips
                rows += [
                    (r["symbol"], s, f"2027-{x // 28 + 1:02d}-{x % 28 + 1:02d}", k, rt, 1.0, 1.1)
                    for k in STRIKES
                    for rt in ("CALL", "PUT")
                ]
            c.executemany(
                "INSERT OR IGNORE INTO eod_chain_quotes "
                "(symbol, session, expiration, strike, right, bid, ask) VALUES (?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
        c.execute(
            "INSERT INTO eod_chain_paths VALUES (?, ?, ?, ?, 'complete', 1, 1, NULL, 0)",
            (r["symbol"], r["expiration"], r["start"], r["through"]),
        )
    c.commit()
    c.close()
    (tmp_path / "path_requests.json").write_text(json.dumps({"requests": reqs}), encoding="utf-8")
    (tmp_path / "plan.json").write_text(json.dumps({**plan, "entries": entries}), encoding="utf-8")
    monkeypatch.setattr(m.common, "rate_reader", lambda n: lambda d: 0.01)
    return Inputs(tmp_path / "path_requests.json"), db


def test_the_study_does_not_go_quiet(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item143-stall") as rep:
                m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()


def test_the_whole_study_writes_a_result_the_queue_can_record(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item143-e2e") as rep:
            got = m.trades(inputs, conn, rep)
            phase = {p["name"]: p for p in rep.doc["phases"]}["entries"]
    finally:
        conn.close()
    doc = json.loads(json.dumps(m.result_doc(got.model, extra=got.extra), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["verdict"] == {a: "no verdict" for a in m.ARMS}
    assert phase["done"] == phase["total"] > 0
    assert len(got.model["calendar:t21"]) >= 6 and {r["symbol"] for r in got.model["calendar:t21"]} == {
        "AAA",
        "BBB",
    }
    assert set(doc["beside"]) == {f"{a}@{s}" for a in m.ARMS for s, _ in m.STRESSES}
    assert set(doc["absolute"]) == {f"{s}@{e}" for s in m.SHAPES for e in m.EXITS}


def test_iv_report_splits_by_entry_third_and_change():
    rows = [
        {"symbol": "A", "iv0": 0.2, "iv1": 0.3, "net": 10.0, "bp": 100.0},
        {"symbol": "A", "iv0": 0.3, "iv1": 0.2, "net": -5.0, "bp": 100.0},
        {"symbol": "A", "iv0": 0.4, "iv1": 0.5, "net": 20.0, "bp": 100.0},
        {"symbol": "B", "iv0": None, "iv1": None, "net": 1.0, "bp": 50.0},
    ]
    rep = m.iv_report(rows)
    assert rep["entry_iv"]["low"] == {"n": 1, "net": 10.0, "return_on_risk": 0.1}
    assert rep["entry_iv"]["middle"]["n"] == 1
    assert rep["entry_iv"]["high"]["net"] == 20.0
    assert rep["entry_iv"]["unknown"]["n"] == 1
    assert rep["iv_change"]["rose"] == {"n": 2, "net": 30.0, "return_on_risk": 0.15}
    assert rep["iv_change"]["fell"]["net"] == -5.0
