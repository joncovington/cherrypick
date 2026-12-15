"""Item 144's script (pmcc_diagonal_vs_condor_item144.py): invented chains only, the store never read."""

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
    "pmcc_diagonal_vs_condor_item144",
    Path(__file__).resolve().parents[1] / "scripts" / "pmcc_diagonal_vs_condor_item144.py",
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


C = {
    "symbol": "AAA", "front": "2024-02-16", "next": "2024-03-15", "long": "2024-04-19",
    "entry": "2024-01-17", "roll": "2024-02-15", "close": "2024-03-14",
    "condor_entry": "2024-01-02", "condor_close": "2024-01-26",
}  # fmt: skip


def _flat(fwd=100.0):
    days = {"2024-01-02", "2024-01-17", "2024-01-26", "2024-02-15", "2024-03-14"}
    return {e: {d: (fwd, 0.30) for d in days} for e in ("2024-02-16", "2024-03-15", "2024-04-19")}


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    rows = [
        {"date": f"2024-01-{d:02d}", "symbol": "AAA", "cycle": "2024-02-16", "net": 1.0, "bp": 100.0,
         "days": 1, "rate": 0.0, "financed": 0.0}
        for d in range(2, 9)
    ]  # fmt: skip
    doc = json.loads(json.dumps(m.result_doc({a: rows for a in m.ARMS}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


def test_the_calendar():
    cs = {c["front"]: c for c in m.cycles(date(2024, 6, 1))}
    c = cs["2024-02-16"]
    assert (c["next"], c["long"], c["entry"], c["roll"], c["close"]) == (
        "2024-03-15",
        "2024-04-19",
        "2024-01-17",
        "2024-02-15",
        "2024-03-14",
    )
    assert (c["condor_entry"], c["condor_close"]) == ("2024-01-02", "2024-01-26")
    assert all(x["close"] < "2024-06-01" for x in cs.values())


def test_the_diagonal_is_long_70_delta_short_30_delta_and_rolls_once():
    got = m.run_diagonal(C, _paths(_flat()))
    assert got["why"] == "rolled, closed" and got["bp"] > 0 and got["delta"] > 0
    ch = _chain("2024-01-17", "2024-04-19", 100.0)
    lq = m.call_at_delta(ch, 0.70)
    assert abs(ch.delta(lq) - 0.70) < 0.04 and lq["strike"] < 100
    assert got["long_strike"] == lq["strike"]
    sq = _chain("2024-01-17", "2024-02-16", 100.0).nearest("C", 0.30)
    assert got["short_strike"] == sq["strike"]


def test_the_otm_diagonals_take_their_deltas_and_the_75_percent_cap():
    for arm, (ld, sd) in {"otm_35_15": (0.35, 0.15), "otm_40_10": (0.40, 0.10)}.items():
        got = m.run_otm(C, _paths(_flat()), arm)
        n0, f0 = _chain("2024-01-17", "2024-03-15", 100.0), _chain("2024-01-17", "2024-02-16", 100.0)
        assert abs(n0.delta(n0.by["C"][got["long_strike"]]) - ld) < 0.05
        assert abs(f0.delta(f0.by["C"][got["short_strike"]]) - sd) < 0.05
        assert 0 < got["bp"] <= 0.75 * 100 * got["width"]
        assert got["exit"] == C["roll"]


def test_an_otm_diagonal_over_the_cap_or_outside_its_bands_is_a_rule_skip(monkeypatch):
    monkeypatch.setitem(m.SPEC, "otm", {**m.SPEC["otm"], "max_debit_of_width": 0.01})
    assert m.run_otm(C, _paths(_flat()), "otm_35_15") == {"rule_skip": "debit over 75% of the width"}
    monkeypatch.setitem(m.SPEC, "otm", {**m.SPEC["otm"], "long_band": [0.9, 1.0]})
    assert m.run_otm(C, _paths(_flat()), "otm_40_10") == {"rule_skip": "a leg outside its delta band"}


def test_a_missing_next_chain_refuses_the_roll_and_closes_the_long():
    p = _flat()
    del p["2024-03-15"]["2024-02-15"]
    got = m.run_diagonal(C, _paths(p))
    assert got["why"] == "roll refused, closed"


def test_the_condor_takes_half_its_credit_or_closes_at_21_days():
    p = _flat()
    got = m.run_condor(C, _paths(p))
    assert got["why"] == "21 days" and got["bp"] <= 350
    p["2024-02-16"]["2024-01-17"] = (100.0, 0.10)
    assert m.run_condor(C, _paths(p))["why"] == "take profit"


def test_an_unpriced_cycle_is_a_skip():
    nothing = lambda s, e: ([], lambda d: m.NOT_FETCHED)  # noqa: E731
    assert m.run_diagonal(C, nothing) == {"skip": m.NOT_FETCHED}
    assert m.run_condor(C, nothing) == {"skip": m.NOT_FETCHED}


def test_a_pass_must_hold_in_both_name_halves():
    random.seed(7)
    names = [f"N{i}" for i in range(40)]
    weak = {n for n in names if core_robustness.name_half(n) == 0}

    def rows():
        return [
            {"date": f"{2020 + i % 6}-{1 + i % 12:02d}-{1 + i % 27:02d}", "symbol": names[i % 40],
             "cycle": str(i), "net": random.gauss(-20 if names[i % 40] in weak else 60, 5), "bp": 400.0,
             "days": 30, "rate": 0.0, "financed": 0.0}
            for i in range(600)
        ]  # fmt: skip

    doc = m.result_doc({a: rows() for a in m.ARMS})
    assert doc["verdict"]["diagonal"] == "fail" and "name halves" in doc["arms"]["diagonal"]["why"]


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
    plan = m.plan_entries(["AAA", "BBB"], date(2024, 8, 1))
    entries = [e for e in plan["entries"] if e["condor_entry"] >= "2024-01-01"]
    keep = {(e["symbol"], x) for e in entries for x in (e["front"], e["next"], e["long"])}
    reqs = [r for r in plan["requests"] if (r["symbol"], r["expiration"]) in keep]
    for r in reqs:
        for s in (r["start"], r["through"]):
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
            with progress.Reporter("item144-stall") as rep:
                m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()


def test_the_whole_study_writes_a_result_the_queue_can_record(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item144-e2e") as rep:
            got = m.trades(inputs, conn, rep)
            phase = {p["name"]: p for p in rep.doc["phases"]}["cycles"]
    finally:
        conn.close()
    doc = json.loads(json.dumps(m.result_doc(got.model, extra=got.extra), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["verdict"] == {a: "no verdict" for a in m.ARMS}
    assert phase["done"] == phase["total"] > 0
    assert len(got.model["diagonal"]) >= 6 and {r["symbol"] for r in got.model["diagonal"]} == {"AAA", "BBB"}
    assert set(doc["beside"]) == {f"{a}@{s}" for a in m.ARMS for s, _ in m.STRESSES}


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
