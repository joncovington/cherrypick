"""Item 145's script (condor_decision_roll_item145.py): invented chains only, the store never read."""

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
    "condor_decision_roll_item145",
    Path(__file__).resolve().parents[1] / "scripts" / "condor_decision_roll_item145.py",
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


ENTRY = {"symbol": "AAA", "entry": "2024-01-02", "expiry": "2024-02-16", "close": "2024-01-26"}


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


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
    doc = json.loads(json.dumps(m.result_doc({"condor": rows, "roll": rows}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


def test_the_calendar():
    c = m.schedule("2024-02-16")
    assert c == {"expiry": "2024-02-16", "entry": "2024-01-02", "close": "2024-01-26"}
    plan = m.plan_entries(["AAA", "BBB"], date(2024, 4, 1))
    assert {e["symbol"] for e in plan["entries"]} == {"AAA", "BBB"}
    assert all(e["close"] < "2024-04-01" and e["entry"] >= "2020-01-02" for e in plan["entries"])
    assert plan["requests"][0] == {
        "symbol": plan["entries"][0]["symbol"], "expiration": plan["entries"][0]["expiry"],
        "start": plan["entries"][0]["entry"], "through": plan["entries"][0]["close"],
    }  # fmt: skip


def test_the_shorts_are_near_16_delta_and_the_condor_risks_350_or_less():
    ch = _chain("2024-01-02", "2024-02-16", 100.0)
    got = m.open_entry(ch)
    p, c = got["put"], got["call"]
    assert abs(abs(ch.delta(p)) - 0.16) < 0.04 and abs(ch.delta(c) - 0.16) < 0.04
    credit = m._mid(p) + m._mid(c) - m._mid(got["long_put"]) - m._mid(got["long_call"])
    assert 100 * (got["width"] - credit) <= 350


def test_the_decision_points_sit_halfway_to_each_short():
    pts = m.decision_points(100.0, 90.0, 112.0)
    assert pts == {"P": 95.0, "C": 106.0}
    assert m.tested(95.0, pts, set()) == "P" and m.tested(95.5, pts, set()) is None
    assert m.tested(106.0, pts, set()) == "C" and m.tested(94.0, pts, {"P"}) is None


def test_a_flat_path_is_the_same_trade_in_both_arms():
    paths = {"2024-02-16": {"2024-01-02": (100.0, 0.30), "2024-01-10": (100.0, 0.10)}}
    got = m.run_entry(ENTRY, _paths(paths))
    assert got["condor"]["why"] == got["roll"]["why"] == "take profit"
    assert got["condor"]["gross"] == got["roll"]["gross"] and got["roll"]["rolls"] == []


def test_a_drop_past_the_put_decision_point_rolls_the_puts_out_only():
    paths = {
        "2024-02-16": {"2024-01-02": (100.0, 0.30), "2024-01-08": (90.0, 0.30), "2024-01-26": (90.0, 0.30)}
    }
    got = m.run_entry(ENTRY, _paths(paths))
    assert got["condor"]["rolls"] == []
    assert [(r["side"], r["rolled"]) for r in got["roll"]["rolls"]] == [("P", True)]
    assert got["roll"]["cost"] > got["condor"]["cost"]  # the roll paid two legs out, two in
    assert got["roll"]["bp"] >= got["condor"]["bp"]  # the debit is risk


def test_the_roll_short_is_further_from_the_money():
    ch0 = _chain("2024-01-02", "2024-02-16", 100.0)
    e = m.open_entry(ch0)
    legs = [m.leg(e["put"], -1), m.leg(e["long_put"], 1), m.leg(e["call"], -1), m.leg(e["long_call"], 1)]
    new = m.roll_legs(_chain("2024-01-08", "2024-02-16", 90.0), legs, "P", e["width"])
    assert new[0]["strike"] < e["put"]["strike"] and new[0]["strike"] - new[1]["strike"] == e["width"]


def test_the_roll_passes_only_if_it_beats_the_condor_paired():
    random.seed(3)
    names = [f"N{i}" for i in range(40)]
    base = [
        {"date": f"{2020 + i % 6}-{1 + i % 12:02d}-{1 + i % 27:02d}", "symbol": names[i % 40],
         "net": random.gauss(60, 5), "bp": 400.0, "days": 30, "rate": 0.0, "financed": 0.0}
        for i in range(600)
    ]  # fmt: skip
    worse = [{**r, "net": r["net"] - 5} for r in base]
    doc = m.result_doc({"condor": base, "roll": worse})
    assert doc["verdict"]["condor"] == "pass" and doc["verdict"]["roll"] == "fail"
    assert "paired" in doc["arms"]["roll"]["why"]
    better = [{**r, "net": r["net"] + random.gauss(5, 1)} for r in base]
    assert m.result_doc({"condor": base, "roll": better})["verdict"]["roll"] == "pass"


def test_the_iv_split_cuts_each_arm_and_the_paired_difference():
    rows = [
        {"date": f"2024-01-{d:02d}", "symbol": "AAA", "net": 1.0, "bp": 100.0, "iv0": 0.1 * d, "iv1": 0.5}
        for d in range(2, 11)
    ]
    keys = m.iv_keys(rows)
    assert {k["entry_iv"] for k in keys.values()} == {"low", "middle", "high"}
    rep = m.iv_report(rows, keys)
    assert sum(g["n"] for g in rep["entry_iv"].values()) == len(rows)
    assert set(rep["iv_change"]) == {"rose", "fell"}
    got = m.paired({"condor": rows, "roll": rows}, keys)
    assert set(got["by_iv"]["entry_iv"]) == {"low", "middle", "high"}


def test_an_unpriced_entry_is_a_skip():
    assert m.run_entry(ENTRY, lambda s, e: ([], lambda d: m.NOT_FETCHED)) == {"skip": m.NOT_FETCHED}


def test_a_pass_must_hold_in_both_name_halves():
    random.seed(7)
    names = [f"N{i}" for i in range(40)]
    weak = {n for n in names if core_robustness.name_half(n) == 0}

    def rows():
        out = []
        for i in range(600):
            s = names[i % len(names)]
            out.append({
                "date": f"{2020 + i % 6}-{1 + i % 12:02d}-{1 + i % 27:02d}", "symbol": s,
                "net": random.gauss(-20 if s in weak else 60, 5), "bp": 400.0, "days": 30, "rate": 0.0,
                "financed": 0.0,
            })  # fmt: skip
        return out

    arms = {"condor": rows(), "roll": rows()}
    whole = kit_rule.evaluate(m._reported_rule(), arms)
    assert whole["verdict"]["condor"] == "pass"
    doc = m.result_doc(arms)
    assert doc["verdict"]["condor"] == "fail" and "name halves" in doc["arms"]["condor"]["why"]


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
            with progress.Reporter("item145-stall") as rep:
                m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()


def test_the_whole_study_writes_a_result_the_queue_can_record(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item145-e2e") as rep:
            got = m.trades(inputs, conn, rep)
            phase = {p["name"]: p for p in rep.doc["phases"]}["entries"]
    finally:
        conn.close()
    doc = json.loads(json.dumps(m.result_doc(got.model, extra=got.extra), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["verdict"] == {a: "no verdict" for a in m.ARMS}
    assert phase["done"] == phase["total"] > 0
    assert len(got.model["condor"]) >= 6 and {r["symbol"] for r in got.model["condor"]} == {"AAA", "BBB"}
    assert set(doc["beside"]) == {f"{a}@{s}" for a in m.ARMS for s, _ in m.STRESSES}
