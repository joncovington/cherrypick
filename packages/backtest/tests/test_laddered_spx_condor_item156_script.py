"""Item 156's script (laddered_spx_condor_item156.py): invented chains only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import random
import sqlite3
from datetime import date
from pathlib import Path

from cherrypick.core import bs, progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "laddered_spx_condor_item156",
    Path(__file__).resolve().parents[1] / "scripts" / "laddered_spx_condor_item156.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

STRIKES = [float(k) for k in range(40, 161)]  # 40 to 160 by 1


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


def _paths(days: dict):
    """`chains(expiry)` over one invented path: {session: (fwd, vol)}."""

    def chains(expiry):
        return sorted(days), lambda s: _chain(s, expiry, *days[s]) if s in days else m.NOT_FETCHED

    return chains


ENTRY = {"entry": "2024-01-02", "expiry": "2024-02-16"}


def _arm_rows(seed: int, mean: float) -> list[dict]:
    random.seed(seed)
    return [
        {"date": f"{2020 + i % 6}-{1 + i % 12:02d}-{1 + i % 27:02d}", "symbol": "SPXW",
         "net": random.gauss(mean, 5), "bp": 1500.0, "days": 45, "rate": 0.0, "financed": 0.0}
        for i in range(300)
    ]  # fmt: skip


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    rows = [
        {"date": f"2024-01-{d:02d}", "symbol": "SPXW", "net": 1.0, "bp": 100.0, "days": 1, "rate": 0.0,
         "financed": 0.0}
        for d in range(2, 9)
    ]  # fmt: skip
    doc = json.loads(json.dumps(m.result_doc({"ladder": rows}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


def test_each_tuesday_takes_the_friday_45_days_out_and_holidays_are_counted():
    assert m.expiry_for(date(2024, 1, 2)) == date(2024, 2, 16)
    # Good Friday 2024-03-29: the Tuesday 45 days before expires on the Thursday.
    assert m.expiry_for(date(2024, 2, 13)) == date(2024, 3, 28)
    plan = m.plan_entries(date(2025, 3, 1))
    days = [date.fromisoformat(e["entry"]) for e in plan["entries"]]
    assert days[0] == date(2020, 1, 7) and all(d.weekday() == 1 for d in days)
    assert all(e["expiry"] < "2025-03-01" for e in plan["entries"])
    assert "2024-12-24" not in {e["entry"] for e in plan["entries"]}  # a half day
    assert plan["calendar_skips"].get("half-day Tuesday", 0) >= 1
    assert plan["calendar_skips"].get("holiday Tuesday", 0) >= 1  # 2023-07-04
    assert plan["requests"][0] == {
        "symbol": "SPXW", "expiration": "2020-02-21", "start": "2020-01-07", "through": "2020-02-21",
    }  # fmt: skip


def test_the_shorts_sit_at_the_expected_move_with_a_20_put_and_10_call_width():
    ch = _chain("2024-01-02", "2024-02-16", 100.0)
    got = m.open_entry(ch, "2024-01-02", "2024-02-16")
    em = m.expected_move(ch.forward, m.atm_iv(ch), 45)
    assert abs(got["put"]["strike"] - (ch.forward - em)) <= 0.5
    assert abs(got["call"]["strike"] - (ch.forward + em)) <= 0.5
    assert got["put"]["strike"] - got["long_put"]["strike"] == 20
    assert got["long_call"]["strike"] - got["call"]["strike"] == 10
    assert got["credit"] > 0


def test_a_quiet_path_buys_both_sides_back_at_twenty_cents():
    days = {"2024-01-02": (100.0, 0.30), "2024-01-23": (100.0, 0.05)}
    got = m.run_entry(ENTRY, _paths(days), {"2024-02-16": 100.0})
    lad = got["ladder"]
    assert lad["why"] == "both sides bought back" and lad["exit"] == "2024-01-23"
    assert {b["side"] for b in lad["buybacks"]} == {"P", "C"}
    assert got["half21"]["why"] == "take profit"


def test_a_crash_settles_the_put_spread_at_max_loss():
    days = {"2024-01-02": (100.0, 0.30), "2024-01-30": (70.0, 0.30)}
    got = m.run_entry(ENTRY, _paths(days), {"2024-02-16": 60.0})
    lad = got["ladder"]
    credit = 100.0 * lad["credit"]
    # The call side is bought back for pennies; the put spread settles at its full width.
    assert lad["why"] == "one side bought back, settled" and lad["settled_on"] == "official close"
    assert lad["gross"] < -(2000.0 - credit) + 50
    assert abs(lad["bp"] - (2000.0 - credit)) < 1e-6
    assert lad["cost"] > 0


def test_the_settlement_falls_back_to_the_expiry_forward_and_else_is_unpriced():
    days = {"2024-01-02": (100.0, 0.30), "2024-02-16": (100.0, 0.30)}
    got = m.run_entry(ENTRY, _paths(days), {})
    assert got["ladder"]["settled_on"] == "expiry forward"
    days = {"2024-01-02": (100.0, 0.30)}
    assert m.run_entry(ENTRY, _paths(days), {}) == {"skip": "no settlement price"}


def test_an_unpriced_entry_is_a_skip():
    assert m.run_entry(ENTRY, lambda e: ([], lambda d: m.NOT_FETCHED), {}) == {"skip": m.NOT_FETCHED}


def test_no_more_than_four_open():
    exits = ["2024-02-16", "2024-02-23", "2024-03-01", "2024-03-08"]
    assert m.open_at(exits, "2024-01-30") == 4
    assert m.open_at(exits, "2024-02-16") == 3  # an exit at that close frees its place


def test_the_ladder_is_judged_alone_and_half21_is_reported_beside():
    lad, half = _arm_rows(1, 60.0), _arm_rows(1, 40.0)
    doc = m.result_doc({"ladder": lad}, extra={"half21": half, "vix": {}})
    assert set(doc["verdict"]) == {"ladder"} and doc["verdict"]["ladder"] == "pass"
    assert "half21" in doc["beside"] and doc["ladder_less_half21_return_on_risk"]["mean"] > 0
    assert sum(g["n"] for g in doc["vix_bands"].values()) == len(lad)
    assert m.result_doc({"ladder": _arm_rows(2, -60.0)})["verdict"]["ladder"] == "fail"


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
    plan = m.plan_entries(date(2024, 8, 1))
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
    monkeypatch.setattr(m.volindex, "closes", lambda idx, folder=None: {r["expiration"]: 100.0 for r in reqs}
                        if idx == "SPX" else {})  # fmt: skip
    return Inputs(tmp_path / "path_requests.json"), db


def test_the_study_does_not_go_quiet(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item156-stall") as rep:
                m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()


def test_the_whole_study_writes_a_result_the_queue_can_record(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item156-e2e") as rep:
            got = m.trades(inputs, conn, rep)
            phase = {p["name"]: p for p in rep.doc["phases"]}["entries"]
    finally:
        conn.close()
    doc = json.loads(json.dumps(m.result_doc(got.model, extra=got.extra), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["verdict"] == {"ladder": "no verdict"}
    assert phase["done"] == phase["total"] > 0
    # Flat path, every condor settles at expiry: at most four open at once.
    assert 0 < len(got.model["ladder"]) <= len(got.extra["half21"])
    assert doc["skips"].get("rule: at the open limit", 0) > 0
    assert doc["settled_on"] == {"official close": len(got.model["ladder"])}
