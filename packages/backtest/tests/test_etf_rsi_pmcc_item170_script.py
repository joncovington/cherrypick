"""Item 170's script (etf_rsi_pmcc_item170.py): invented chains and closes only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core import bs, progress, studyresult
from cherrypick.core import calendar as cal
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "etf_rsi_pmcc_item170", Path(__file__).resolve().parents[1] / "scripts" / "etf_rsi_pmcc_item170.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

STRIKES = [float(k) for k in range(60, 141)]
ENTRY = "2024-01-17"


def _rows(session: str, expiry: str, fwd: float, vol: float) -> list[tuple]:
    """Invented quotes at Black-76 prices, a cent either side of mid."""
    t = max((date.fromisoformat(expiry) - date.fromisoformat(session)).days, 1) / 365.0
    out = []
    for k in STRIKES:
        for r in ("C", "P"):
            mid = round(bs.price(fwd, k, t, vol, r, 0.0), 2)
            out.append((k, "CALL" if r == "C" else "PUT", max(mid - 0.01, 0.0), mid + 0.01))
    return out


def _chains(fwd_on):
    """`chain_for(expiry)` with every session quoted at `fwd_on(session)`, vol 30%."""

    def chain_for(sym, expiry):
        return lambda s: Chain(_rows(s, expiry, fwd_on(s), 0.30), s, expiry)

    return chain_for


def _closes(values: list[float], first: str = "2023-06-01") -> dict[str, float]:
    out, d = {}, date.fromisoformat(first)
    for v in values:
        while not cal.is_trading_day(d):
            d += timedelta(days=1)
        out[d.isoformat()] = v
        d += timedelta(days=1)
    return out


def _row(d, net, bp=100.0, days=30, sym="XLF"):
    return {
        "date": d,
        "symbol": sym,
        "exit": d,
        "net": net,
        "bp": bp,
        "days": days,
        "rate": 0.0,
        "financed": 0.0,
    }


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    rows = [_row(f"2024-01-{d:02d}", 1.0) for d in range(2, 9)]
    doc = json.loads(json.dumps(m.result_doc({"rsi_pmcc": rows}, extra={"monthly_pmcc": rows}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


def test_rsi_enters_on_the_cross_below_30_and_rearms_only_above_40(monkeypatch):
    # A cross (35 -> 28), a bounce that stays under 40 and a second dip (no entry), a close above 40,
    # then a cross again (enters), and a session already under 30 that never crossed (no entry).
    series = [None, 35.0, 28.0, 38.0, 25.0, 45.0, 31.0, 29.0, 27.0, 50.0]
    monkeypatch.setattr(m.indicators, "rsi", lambda closes, n: series[: len(closes)])
    closes = _closes([1.0] * len(series), "2024-01-02")
    days = sorted(closes)
    assert m.rsi_entries(closes) == [days[2], days[7]]


def test_monthly_entries_are_45_days_or_fewer_before_each_monthly():
    got = m.monthly_entries("2024-01-01", "2024-06-30")
    assert got and all(any(0 < m.dte(e, x) <= 45 for x in m.monthlies()) for e in got)
    assert len(got) == len(set(got))


def test_the_long_is_150_to_210_days_out_and_the_short_21_to_45():
    long_e = m.pick_expiry(ENTRY, m.SPEC["long_dte"], m.SPEC["long_target_dte"])
    short_e = m.pick_expiry(ENTRY, m.SPEC["short_dte"], before=long_e)
    assert 150 <= m.dte(ENTRY, long_e) <= 210
    assert 21 <= m.dte(ENTRY, short_e) <= 45


def test_requests_cover_the_long_to_its_horizon_and_each_short_month():
    reqs = m.position_requests("XLF", ENTRY)
    long_e = m.pick_expiry(ENTRY, m.SPEC["long_dte"], m.SPEC["long_target_dte"])
    assert reqs[0] == {"symbol": "XLF", "expiration": long_e, "start": ENTRY, "through": m.horizon(long_e)}
    assert all(r["expiration"] < long_e and r["start"] <= r["through"] for r in reqs[1:])
    assert len(reqs) >= 4


def test_a_flat_market_rolls_the_short_and_closes_at_the_horizon():
    got = m.run_position("XLF", ENTRY, _chains(lambda s: 100.0), "2026-12-31")
    assert got["why"] == "long 60 days out"
    assert got["rolls"] >= 2
    assert got["bp"] > 0 and got["delta"] > 0


def test_a_rally_takes_profit_at_half_the_debit():
    got = m.run_position("XLF", ENTRY, _chains(lambda s: 100.0 if s <= ENTRY else 125.0), "2026-12-31")
    assert got["why"] == "take profit"
    assert got["gross"] >= m.SPEC["take_profit"] * got["bp"]


def test_a_position_open_at_the_last_session_pays_no_close():
    got = m.run_position("XLF", ENTRY, _chains(lambda s: 100.0), "2024-02-01")
    assert got["why"] == "last stored session" and got["exit"] <= "2024-02-01"


def test_no_more_than_three_open_at_once():
    rs = [{"date": f"2024-01-0{d}", "exit": "2024-03-01", "symbol": "XLF"} for d in range(2, 7)]
    rs.append({"date": "2024-03-04", "exit": "2024-04-01", "symbol": "XLF"})
    rs.append({"date": "2024-01-05", "exit": "2024-03-01", "symbol": "XLE"})
    kept, turned = m.cap_open(rs)
    assert [(k["date"], k["symbol"]) for k in kept] == [
        ("2024-01-02", "XLF"), ("2024-01-03", "XLF"), ("2024-01-04", "XLF"), ("2024-01-05", "XLE"),
        ("2024-03-04", "XLF"),
    ]  # fmt: skip
    assert turned == 2


def _passing(n=120):
    return [_row((date(2014, 1, 1) + timedelta(days=30 * i)).isoformat(), 10.0 + (i % 3)) for i in range(n)]


def test_a_pass_must_beat_the_monthly_arm():
    rows = _passing()
    better = [{**r, "net": r["net"] * 3} for r in rows]
    lost = m.result_doc({"rsi_pmcc": rows}, extra={"monthly_pmcc": better})
    won = m.result_doc({"rsi_pmcc": better}, extra={"monthly_pmcc": rows})
    assert won["verdict"]["rsi_pmcc"] == "pass", won["arms"]["rsi_pmcc"]["why"]
    assert lost["verdict"]["rsi_pmcc"] == "fail"
    assert "monthly" in lost["arms"]["rsi_pmcc"]["why"]


def test_shares_hold_the_rsi_days():
    closes = {"2024-01-02": 40.0, "2024-02-01": 42.0}
    r = m.share_row("XLF", "2024-01-02", "2024-02-01", closes, 0.0)
    assert r["bp"] == 4000.0 and r["days"] == 30
    assert r["net"] < 200.0 and r["net"] > 190.0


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
    entries = {"rsi_pmcc": [["XLF", ENTRY]], "monthly_pmcc": [["XLF", ENTRY], ["XLE", "2024-02-01"]]}
    reqs, seen = [], set()
    for rows in entries.values():
        for sym, e in rows:
            for r in m.position_requests(sym, e):
                k = (sym, r["expiration"], r["start"], r["through"])
                if k not in seen:
                    seen.add(k)
                    reqs.append(r)
    for r in reqs:
        d = date.fromisoformat(r["start"])
        while d.isoformat() <= r["through"]:
            s = d.isoformat()
            d += timedelta(days=7)  # weekly sessions: marks between keep their last
            if not cal.is_trading_day(date.fromisoformat(s)):
                continue
            rows = [
                (r["symbol"], s, r["expiration"], k, rt, b, a)
                for k, rt, b, a in _rows(s, r["expiration"], 100.0, 0.3)
            ]
            for x in range(10):  # other expiries on the same session: a scan reads them, a seek skips
                rows += [
                    (r["symbol"], s, f"2029-{x + 1:02d}-15", k, rt, 1.0, 1.1)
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
    closes = {s: _closes([40.0 + 0.01 * i for i in range(400)], "2023-06-01") for s in ("XLF", "XLE")}
    last = {"XLF": "2024-12-31", "XLE": "2024-12-31"}
    plan = {"spec": m.SPEC, "entries": entries, "last_close": last, "requests": reqs, "closes": closes}
    (tmp_path / "path_requests.json").write_text(json.dumps({"requests": reqs}), encoding="utf-8")
    (tmp_path / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    monkeypatch.setattr(m.common, "rate_reader", lambda n: lambda d: 0.01)
    return Inputs(tmp_path / "path_requests.json"), db


def test_the_study_does_not_go_quiet(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item170-stall") as rep:
                m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()


def test_the_whole_study_writes_a_result_the_queue_can_record(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item170-e2e") as rep:
            got = m.trades(inputs, conn, rep)
            phase = {p["name"]: p for p in rep.doc["phases"]}["entries"]
    finally:
        conn.close()
    doc = json.loads(json.dumps(m.result_doc(got.model, extra=got.extra), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["verdict"] == {"rsi_pmcc": "no verdict"}
    assert phase["done"] == phase["total"] == 3
    assert len(got.model["rsi_pmcc"]) == 1 and len(got.extra["monthly_pmcc"]) == 2
    assert "monthly_pmcc" in doc["beside"] and "shares_on_rsi_days" in doc["beside"]
