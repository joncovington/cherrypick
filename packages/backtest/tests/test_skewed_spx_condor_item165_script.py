"""Item 165's script (skewed_spx_condor_item165.py): invented chains only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core import bs, progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "skewed_spx_condor_item165",
    Path(__file__).resolve().parents[1] / "scripts" / "skewed_spx_condor_item165.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

STRIKES = [float(k) for k in range(500, 1501, 10)]  # 500 to 1500 by 10, around a forward of 1000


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
         "net": random.gauss(mean, 5), "bp": 500.0, "days": 24, "rate": 0.0, "financed": 0.0}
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
    doc = json.loads(json.dumps(m.result_doc({"skewed": rows}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


def test_each_tuesday_takes_the_friday_45_days_out_and_is_read_to_its_expiry():
    assert m.expiry_for(date(2024, 1, 2)) == date(2024, 2, 16)
    assert m.close_session("2024-02-16") == "2024-01-26"
    plan = m.plan_entries(date(2025, 3, 1))
    days = [date.fromisoformat(e["entry"]) for e in plan["entries"]]
    assert days[0] == date(2020, 1, 7) and all(d.weekday() == 1 for d in days)
    assert all(e["expiry"] < "2025-03-01" for e in plan["entries"])
    assert "2024-12-24" not in {e["entry"] for e in plan["entries"]}  # a half day
    assert plan["requests"][0] == {
        "symbol": "SPXW", "expiration": "2020-02-21", "start": "2020-01-07", "through": "2020-02-21",
    }  # fmt: skip


def test_the_vix_gate_ranks_the_prior_close_among_the_252_before_it():
    start = date(2023, 1, 2)
    vix = {(start + timedelta(days=i)).isoformat(): float(i % 100) for i in range(260)}
    entry = (start + timedelta(days=260)).isoformat()
    # The prior close is 59 (day 259); of the 252 before it (days 7 to 258), those below 59 rank it.
    window = [float(i % 100) for i in range(7, 259)]
    assert m.vix_rank(vix, entry) == sum(1 for v in window if v < 59.0) / 252
    assert m.vix_rank(vix, (start + timedelta(days=100)).isoformat()) is None


def test_the_shorts_sit_at_30_and_25_delta_ten_wide():
    ch = _chain("2024-01-02", "2024-02-16", 1000.0)
    got = m.open_entry(ch)
    sp, lp = got["put"]
    sc, lc = got["call"]
    assert abs(abs(ch.delta(sp["q0"])) - 0.30) < 0.02 and abs(ch.delta(sc["q0"]) - 0.25) < 0.02
    assert sp["strike"] - lp["strike"] == 10 and lc["strike"] - sc["strike"] == 10
    assert got["credit"] >= 5.0


def test_a_credit_under_the_floor_is_a_rule_skip(monkeypatch):
    ch = _chain("2024-01-02", "2024-02-16", 1000.0)
    assert m.open_entry(ch)["credit"] < 6.0
    monkeypatch.setitem(m.SPEC, "min_credit_share", 0.6)
    assert m.open_entry(ch) == {"rule_skip": "credit under half the width"}


def test_a_quiet_path_takes_a_quarter_of_the_risk():
    days = {"2024-01-02": (1000.0, 0.30), "2024-01-16": (1000.0, 0.10)}
    got = m.run_entry(ENTRY, _paths(days))
    for a in ("skewed", "noroll"):
        h = got[a]
        assert h["why"] == "take profit" and h["exit"] == "2024-01-16"
        assert h["gross"] >= 0.25 * h["bp"]


def test_an_untaken_condor_closes_at_21_days():
    days = {"2024-01-02": (1000.0, 0.30), "2024-01-26": (1000.0, 0.30)}
    got = m.run_entry(ENTRY, _paths(days))
    assert got["skewed"]["why"] == "21 days" and got["skewed"]["exit"] == "2024-01-26"
    assert got["skewed"]["cost"] > 0


def test_a_rally_through_the_short_call_rolls_the_put_up_once_and_only_in_skewed():
    days = {
        "2024-01-02": (1000.0, 0.30),
        "2024-01-09": (1080.0, 0.30),
        "2024-01-10": (1100.0, 0.30),
        "2024-01-26": (1100.0, 0.30),
    }
    got = m.run_entry(ENTRY, _paths(days))
    sk, no = got["skewed"], got["noroll"]
    assert sk["rolled"] == {"date": "2024-01-09", "done": True}
    assert no["rolled"] is None
    assert sk["gross"] > no["gross"]  # the rolled put spread collects more on the rally
    assert sk["cost"] > no["cost"]


def test_a_roll_with_no_two_sided_legs_is_counted_and_not_made(monkeypatch):
    real = m.vertical_legs
    monkeypatch.setattr(
        m, "vertical_legs", lambda ch, r, t: real(ch, r, t) if ch.session == "2024-01-02" else None
    )
    days = {"2024-01-02": (1000.0, 0.30), "2024-01-09": (1080.0, 0.30), "2024-01-26": (1080.0, 0.30)}
    sk = m.run_entry(ENTRY, _paths(days))["skewed"]
    assert sk["rolled"] == {"date": "2024-01-09", "done": False}
    row = m.row(ENTRY, sk, 0.0)
    assert row["rolled"] is False


def test_hold_settles_the_crash_at_the_official_close_and_falls_back_to_the_forward():
    days = {
        "2024-01-02": (1000.0, 0.30),
        "2024-01-12": (850.0, 0.30),
        "2024-01-26": (850.0, 0.30),
        "2024-02-16": (840.0, 0.30),
    }
    got = m.run_entry(ENTRY, _paths(days), {"2024-02-16": 800.0})
    h = got["hold"]
    assert h["why"] == "settled" and h["exit"] == "2024-02-16" and h["settled_on"] == "official close"
    assert abs(h["gross"] - (100.0 * h["credit"] - 1000.0)) < 1e-6  # the put spread at its full width
    assert got["skewed"]["why"] == "21 days"
    assert m.run_entry(ENTRY, _paths(days), {})["hold"]["settled_on"] == "expiry forward"
    del days["2024-02-16"]
    assert "hold" not in m.run_entry(ENTRY, _paths(days), {})


def test_a_crash_is_held_without_defense_to_21_days():
    days = {"2024-01-02": (1000.0, 0.30), "2024-01-12": (850.0, 0.30), "2024-01-26": (850.0, 0.30)}
    got = m.run_entry(ENTRY, _paths(days))
    sk = got["skewed"]
    assert sk["rolled"] is None and sk["why"] == "21 days"
    assert sk["gross"] < -0.8 * sk["bp"]


def test_a_roll_paid_for_out_of_the_credit_raises_the_risk():
    legs = [
        {"right": "P", "strike": 110.0, "qty": -1}, {"right": "P", "strike": 100.0, "qty": 1},
        {"right": "C", "strike": 105.0, "qty": -1}, {"right": "C", "strike": 115.0, "qty": 1},
    ]  # fmt: skip
    assert m.max_loss(legs, 500.0) == 1000.0 - 500.0
    assert m.max_loss(legs, -200.0) == 1000.0 + 200.0  # the roll cost more than the credit


def test_an_unpriced_entry_is_a_skip():
    assert m.run_entry(ENTRY, lambda e: ([], lambda d: m.NOT_FETCHED)) == {"skip": m.NOT_FETCHED}


def test_skewed_is_judged_alone_and_the_others_reported_beside():
    sk, no, un = _arm_rows(1, 60.0), _arm_rows(1, 40.0), _arm_rows(3, 20.0)
    doc = m.result_doc({"skewed": sk}, extra={"noroll": no, "below_gate": un, "vix": {}})
    assert set(doc["verdict"]) == {"skewed"} and doc["verdict"]["skewed"] == "pass"
    assert {"noroll", "below_gate"} <= set(doc["beside"])
    assert "skewed_less_below_gate_return_on_risk" not in doc  # other entries: never paired
    assert doc["skewed_less_noroll_return_on_risk"]["mean"] > 0
    assert sum(g["n"] for g in doc["vix_bands"].values()) == len(sk)
    assert m.result_doc({"skewed": _arm_rows(2, -60.0)})["verdict"]["skewed"] == "fail"


def _small_store(tmp_path, monkeypatch, vix_level):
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
                for k, rt, b, a in _rows(s, r["expiration"], 1000.0, 0.3)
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
    start = date(2022, 6, 1)
    vix = {(start + timedelta(days=i)).isoformat(): vix_level(i) for i in range(800)}
    return Inputs(tmp_path / "path_requests.json"), db, vix


def test_the_study_does_not_go_quiet(tmp_path, monkeypatch):
    inputs, db, vix = _small_store(tmp_path, monkeypatch, lambda i: float(i))
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item165-stall") as rep:
                m.trades(inputs, conn, rep, vix=vix, settlement={})
        finally:
            conn.close()
    guard.assert_quiet()


def test_the_whole_study_writes_a_result_the_queue_can_record(tmp_path, monkeypatch):
    # A rising VIX opens the gate on every entry; a falling one shuts it, leaving only `below_gate`.
    for name, level, gated in (("up", lambda i: float(i), True), ("down", lambda i: 1000.0 - i, False)):
        sub = tmp_path / name
        sub.mkdir()
        inputs, db, vix = _small_store(sub, monkeypatch, level)
        settle = {
            r["expiration"]: 1000.0 for r in json.loads((sub / "path_requests.json").read_text())["requests"]
        }
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter(f"item165-e2e-{name}") as rep:
                got = m.trades(inputs, conn, rep, vix=vix, settlement=settle)
                phase = {p["name"]: p for p in rep.doc["phases"]}["entries"]
        finally:
            conn.close()
        doc = json.loads(json.dumps(m.result_doc(got.model, extra=got.extra), default=str))
        rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
        assert studyresult.problems(doc, rule) == []
        assert doc["verdict"] == {"skewed": "no verdict"}
        assert phase["done"] == phase["total"] > 0
        if gated:
            assert len(got.model["skewed"]) == len(got.extra["noroll"]) == len(got.extra["hold"]) > 0
            assert doc["exits"]["hold: settled on the official close"] > 0
            assert got.extra["below_gate"] == []
        else:
            assert got.model["skewed"] == [] and len(got.extra["below_gate"]) > 0
            assert doc["skips"]["rule: VIX rank under the 50th percentile"] > 0
