"""Item 148's script (otm_call_diagonal_item148.py): invented chains only, the store never read."""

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

from cherrypick.backtest.study import checks
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "otm_call_diagonal_item148",
    Path(__file__).resolve().parents[1] / "scripts" / "otm_call_diagonal_item148.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

STRIKES = [float(k) for k in range(60, 141)]  # 60 to 140 by 1
NL, NO = "not listed", "no options"


def _rows(session: str, expiry: str, fwd: float, vol: float) -> list[tuple]:
    """Invented quotes at Black-76 prices, a cent either side of mid (a zero bid allowed)."""
    t = max((date.fromisoformat(expiry) - date.fromisoformat(session)).days, 1) / 365.0
    out = []
    for k in STRIKES:
        for r in ("C", "P"):
            mid = round(bs.price(fwd, k, t, vol, r, 0.0), 2)
            out.append((k, "CALL" if r == "C" else "PUT", max(mid - 0.01, 0.0), mid + 0.01))
    return out


def _chain(session, expiry, fwd=100.0, vol=0.30):
    return Chain(_rows(session, expiry, fwd, vol), session, expiry)


def _paths(spec: dict):
    """`chains(symbol, expiry)` over invented paths: {expiry: {session: (fwd, vol) or NL}}; a session not
    named is not fetched."""

    def chains(symbol, expiry):
        days = spec[expiry]

        def on(s):
            if s not in days:
                return m.NOT_FETCHED
            if days[s] in (NL, NO):
                return m.NOT_LISTED if days[s] == NL else m.NO_OPTIONS
            return _chain(s, expiry, *days[s])

        return sorted(days), on

    return chains


C = {
    "symbol": "AAA",
    "front": "2024-02-16",
    "next": "2024-03-15",
    "entry": "2024-01-17",
    "close": "2024-02-15",
}
WEEK = ["2024-01-17", "2024-01-18", "2024-01-19", "2024-01-22", "2024-01-23", "2024-01-24", "2024-01-25"]


def _flat(fwd=100.0):
    days = {C["entry"], C["close"], *WEEK}
    return {e: {d: (fwd, 0.30) for d in days} for e in (C["front"], C["next"])}


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    rows = [
        {"date": f"2024-01-{d:02d}", "cycle": f"2024-02-{d:02d}", "names": 3, "net": 1.0, "bp": 100.0,
         "days": 1, "rate": 0.0, "financed": 0.0}
        for d in range(2, 9)
    ]  # fmt: skip
    doc = json.loads(json.dumps(m.result_doc({a: rows for a in m.ARMS}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


def test_the_calendar_and_the_requests():
    cs = {c["front"]: c for c in m.cycles(date(2024, 6, 1))}
    c = cs["2024-02-16"]
    assert (c["next"], c["entry"], c["close"]) == ("2024-03-15", "2024-01-17", "2024-02-15")
    assert all(x["close"] < "2024-06-01" for x in cs.values())
    plan = m.plan_entries(["AAA"], date(2024, 6, 1))
    mine = [r for r in plan["requests"] if r["start"] == "2024-01-17"]
    assert {(r["expiration"], r["through"]) for r in mine} == {
        ("2024-02-16", "2024-02-15"),
        ("2024-03-15", "2024-02-15"),
    }


def test_each_arm_takes_its_deltas_and_the_75_percent_cap_on_the_declared_entry():
    for arm, (ld, sd) in {"otm_35_15": (0.35, 0.15), "otm_40_10": (0.40, 0.10)}.items():
        got = m.run_otm(C, _paths(_flat()), arm)
        n0, f0 = _chain(C["entry"], C["next"]), _chain(C["entry"], C["front"])
        lq = m.call_at_delta(n0, ld)
        assert abs(n0.delta(lq) - ld) < 0.05 and abs(f0.delta(f0.nearest("C", sd)) - sd) < 0.05
        assert 0 < got["bp"] <= 0.75 * 100 * got["width"]
        assert (got["date"], got["waited"]) == (C["entry"], 0)


def test_the_entry_waits_for_the_next_monthly_to_be_listed():
    p = _flat()
    for d in WEEK[:2]:
        p[C["next"]][d] = NL
    got = m.run_otm(C, _paths(p), "otm_35_15")
    assert (got["date"], got["waited"]) == (WEEK[2], 2)


def test_a_monthly_not_listed_within_the_wait_is_a_rule_skip_and_a_missing_chain_unpriced():
    p = _flat()
    for d in WEEK:
        p[C["front"]][d] = NL
    assert m.run_otm(C, _paths(p), "otm_40_10") == {"rule_skip": "not listed within 5 sessions"}
    p = _flat()
    p[C["next"]][WEEK[0]] = NL
    del p[C["next"]][WEEK[1]]
    assert m.run_otm(C, _paths(p), "otm_40_10") == {"skip": m.NOT_FETCHED}


def test_an_arm_over_the_cap_or_outside_its_bands_is_a_rule_skip(monkeypatch):
    monkeypatch.setitem(m.SPEC, "max_debit_of_width", 0.01)
    assert m.run_otm(C, _paths(_flat()), "otm_35_15") == {"rule_skip": "debit over 75% of the width"}
    monkeypatch.setitem(m.SPEC, "max_debit_of_width", 0.75)
    monkeypatch.setitem(m.SPEC, "long_band", [0.9, 1.0])
    assert m.run_otm(C, _paths(_flat()), "otm_40_10") == {"rule_skip": "a leg outside its delta band"}


def test_a_month_row_sums_its_trades_and_charges_the_same_bill():
    rows = [
        {"cycle": "2024-02-16", "entry": "2024-01-17", "net": 30.0, "bp": 200.0, "days": 29, "rate": 0.05,
         "financed": 4.0},
        {"cycle": "2024-02-16", "entry": "2024-01-17", "net": -10.0, "bp": 600.0, "days": 27, "rate": 0.04,
         "financed": 2.0},
        {"cycle": "2024-03-15", "entry": "2024-02-14", "net": 5.0, "bp": 100.0, "days": 30, "rate": 0.05,
         "financed": 1.0},
    ]  # fmt: skip
    got = m.month_rows(rows)
    assert [(r["cycle"], r["names"], r["net"], r["bp"], r["financed"]) for r in got] == [
        ("2024-02-16", 2, 20.0, 800.0, 6.0),
        ("2024-03-15", 1, 5.0, 100.0, 1.0),
    ]
    bills = sum(checks.bill_on(r["bp"], r["rate"], r["days"]) for r in rows[:2])
    assert abs(checks.bill_on(got[0]["bp"], got[0]["rate"], got[0]["days"]) - bills) < 0.02


def test_a_pass_must_hold_in_both_name_halves():
    random.seed(7)
    names = [f"N{i}" for i in range(40)]
    weak = {n for n in names if core_robustness.name_half(n) == 0}
    per_name = []
    for month in range(84):
        y, mo = 2020 + month // 12, 1 + month % 12
        for n in names:
            per_name.append({
                "date": f"{y}-{mo:02d}-15", "entry": f"{y}-{mo:02d}-15", "cycle": f"{y}-{mo:02d}-20",
                "symbol": n, "net": random.gauss(-30 if n in weak else 60, 5), "bp": 400.0, "days": 30,
                "rate": 0.0, "financed": 0.0,
            })  # fmt: skip
    arms = {a: m.month_rows(per_name) for a in m.ARMS}
    doc = m.result_doc(arms, extra={"per_name": {a: per_name for a in m.ARMS}})
    assert doc["verdict"]["otm_35_15"] == "fail" and "name halves" in doc["arms"]["otm_35_15"]["why"]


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
    c.execute(
        "CREATE TABLE eod_chain_days (symbol TEXT NOT NULL, session TEXT NOT NULL, status TEXT NOT NULL, "
        "expirations TEXT, rows INTEGER NOT NULL DEFAULT 0, detail TEXT, fetched_at REAL NOT NULL, "
        "PRIMARY KEY (symbol, session))"
    )
    plan = m.plan_entries(["AAA", "BBB"], date(2024, 8, 1))
    entries = [e for e in plan["entries"] if e["entry"] >= "2024-01-01"]
    keep = {(e["symbol"], x) for e in entries for x in (e["front"], e["next"])}
    reqs = [r for r in plan["requests"] if (r["symbol"], r["expiration"]) in keep]
    listed: dict[tuple, set] = {}
    for r in reqs:
        for s in (r["start"], r["through"]):
            listed.setdefault((r["symbol"], s), set()).add(r["expiration"])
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
    for (sym, s), ex in listed.items():
        c.execute(
            "INSERT INTO eod_chain_days VALUES (?, ?, 'complete', ?, 1, NULL, 0)",
            (sym, s, json.dumps(sorted(ex))),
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
            with progress.Reporter("item148-stall") as rep:
                m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()


def test_the_whole_study_writes_a_result_the_queue_can_record(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item148-e2e") as rep:
            got = m.trades(inputs, conn, rep)
            phase = {p["name"]: p for p in rep.doc["phases"]}["cycles"]
    finally:
        conn.close()
    doc = json.loads(json.dumps(m.result_doc(got.model, extra=got.extra), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["verdict"] == {a: "no verdict" for a in m.ARMS}
    assert phase["done"] == phase["total"] > 0
    months = got.model["otm_35_15"]
    assert len(months) >= 5 and all(r["names"] == 2 for r in months)
    assert set(doc["beside"]) == {f"{a}@{s}" for a in m.ARMS for s, _ in m.STRESSES}
    assert set(doc["per_trade"]) == set(m.ARMS)


def _steady(n_months=84, names=20, net=50.0, crash=None):
    random.seed(3)
    out = []
    for month in range(n_months):
        y, mo = 2020 + month // 12, 1 + month % 12
        for i in range(names):
            x = random.gauss(net, 5)
            if crash and month in crash:
                x = -40 * net
            d = f"{y}-{mo:02d}-15"
            out.append({"date": d, "entry": d, "cycle": f"{y}-{mo:02d}-20", "symbol": f"N{i}", "net": x,
                        "bp": 400.0, "days": 30, "rate": 0.0, "financed": 0.0})  # fmt: skip
    return out


def test_the_tail_bar_is_not_judged_and_the_coverage_floor_still_holds():
    good = _steady()
    cov = {a: {"eligible": [r["date"] for r in good], "skipped": []} for a in m.ARMS}
    got = m.judge({a: m.month_rows(good) for a in m.ARMS}, cov)
    part = got["arms"]["otm_35_15"]["parts"][0]
    assert part["bars"]["tail"]["verdict"] == "not applicable"
    assert got["verdict"]["otm_35_15"] == "pass"
    bad = _steady(crash={30, 31, 32, 33})  # a tail the kit's bar would fail, if it were judged
    got = m.judge({a: m.month_rows(bad) for a in m.ARMS}, cov)
    assert "tail" not in got["arms"]["otm_35_15"]["parts"][0]["failed"]
    thin = {a: {"eligible": cov[a]["eligible"], "skipped": cov[a]["eligible"][:400]} for a in m.ARMS}
    got = m.judge({a: m.month_rows(good) for a in m.ARMS}, thin)
    assert got["verdict"]["otm_35_15"] == "no verdict"


def test_no_options_and_a_chain_below_the_floor_are_rule_skips(monkeypatch):
    p = _flat()
    p[C["next"]][C["entry"]] = NO
    assert m.run_otm(C, _paths(p), "otm_35_15") == {"rule_skip": "no options"}
    monkeypatch.setitem(m.SPEC, "floor", {"min_two_sided": 0.60, "min_strikes": 500})
    assert m.run_otm(C, _paths(_flat()), "otm_35_15") == {"rule_skip": "below floor"}


def test_a_chain_missing_on_a_session_reads_the_declared_paths_record(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    conn = sqlite3.connect(db)
    sym, exp, start, through = inputs.keys[0]
    conn.execute(
        "DELETE FROM eod_chain_quotes WHERE symbol = ? AND expiration = ? AND session = ?", (sym, exp, start)
    )
    for st, want in (("complete", m.NOT_LISTED), ("empty", m.NO_OPTIONS), ("refused", m.NOT_FETCHED)):
        conn.execute(
            "UPDATE eod_chain_paths SET status = ? WHERE symbol = ? AND expiration = ? AND start = ? "
            "AND through = ?",
            (st, sym, exp, start, through),
        )
        _, on = m.chain_reader(inputs, conn)(sym, exp)
        assert on(start) == want
    conn.close()
