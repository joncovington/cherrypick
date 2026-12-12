"""Item 132's script (earnings_condor_gates_item132.py): invented chains, bars and trades only; the
store, the open-interest store, Dolt and the paper ledger are never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest
from cherrypick.core import bs, progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest import chainfetch
from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "earnings_condor_gates_item132",
    Path(__file__).resolve().parents[1] / "scripts" / "earnings_condor_gates_item132.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)
e31 = m.item31


@pytest.fixture(autouse=True)
def _no_paper_ledger(monkeypatch):
    # The result reads the paper ledger under the home folder; a test never does.
    monkeypatch.setattr(m, "paper_trades", lambda: [])


def _row(d="2024-01-02", sym="AAA", net=1.0, fails=(), **over):
    return {"date": d, "symbol": sym, "net": net, "bp": 100.0, "days": 1, "rate": 0.0, "how": "profit_target",
            "gross": net + 1.0, "fees": 0.5, "slippage": 0.5, "paper_name": False, "fails": list(fails),
            "readings": {"held_to_expiry": {"net": net - 1.0, "how": "expiry_close"}}, **over}  # fmt: skip


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    rows = [_row(f"2024-01-{d:02d}") for d in range(2, 9)]
    m.LAST["rows"] = rows
    doc = json.loads(json.dumps(m.result_doc({"gated": rows}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_fetches_open_interest_then_samples_smokes_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == [
        "plan", "oi-plan", "fetch-oi", "fetch-sample", "smoke", "fetch-chains", "study"
    ]  # fmt: skip


# --------------------------------------------------------------------------- plans


def _ev(sym="AAA", entry="2024-03-04", front="2024-03-08", report="2024-03-04"):
    return {"symbol": sym, "entry_session": entry, "expiration": front, "report_date": report,
            "timing": "after_close"}  # fmt: skip


def test_the_plan_asks_for_the_front_path_and_the_back_entry_chain_once_each():
    evs = [_ev(), _ev()]
    got = m.requests_for(evs)
    back = m.back_of(evs[0])
    assert back is not None and back > "2024-03-08"
    assert sorted((r["expiration"], r["start"], r["through"]) for r in got) == sorted(
        [("2024-03-08", "2024-03-04", "2024-03-08"), (back, "2024-03-04", "2024-03-04")]
    )


def test_the_open_interest_plan_skips_the_name_days_the_store_holds():
    evs = [_ev("AAA"), _ev("BBB"), _ev("CCC", entry="2024-03-05")]
    got = m.oi_plan(evs, {("BBB", "2024-03-04")})
    assert got == {"sessions": {"2024-03-04": ["AAA"], "2024-03-05": ["CCC"]}}


def _oi_store(rows, days, path=":memory:"):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE oi_days (symbol TEXT, session TEXT, status TEXT)")
    conn.execute("CREATE TABLE oi_contracts (symbol TEXT, session TEXT, expiration TEXT, right TEXT, "
                 "strike REAL, open_interest INTEGER)")  # fmt: skip
    conn.executemany("INSERT INTO oi_days VALUES (?, ?, ?)", days)
    conn.executemany("INSERT INTO oi_contracts VALUES (?, ?, ?, ?, ?, ?)", rows)
    conn.commit()
    return conn


def test_front_open_interest_sums_both_rights_of_the_front_expiry_only():
    conn = _oi_store(
        [("AAA", "2024-03-04", "2024-03-08", "C", 100.0, 1500),
         ("AAA", "2024-03-04", "2024-03-08", "P", 95.0, 700),
         ("AAA", "2024-03-04", "2024-03-15", "C", 100.0, 9999)],
        [("AAA", "2024-03-04", "complete"), ("BBB", "2024-03-04", "refused")],
    )  # fmt: skip
    assert m.front_open_interest(conn, "AAA", "2024-03-04", "2024-03-08") == 2200
    assert m.front_open_interest(conn, "AAA", "2024-03-04", "2024-03-01") == 0
    assert m.front_open_interest(conn, "BBB", "2024-03-04", "2024-03-08") is None, (
        "a refused day is unverified"
    )
    assert m.front_open_interest(conn, "CCC", "2024-03-04", "2024-03-08") is None


# --------------------------------------------------------------------------- the gates


def test_each_gate_rejects_at_the_modules_threshold():
    ok = {"front_open_interest": 2000, "front_volume": 500.0, "dispersion": 0.25}
    assert m.gate_failures(ok) == []
    assert m.gate_failures({**ok, "front_open_interest": 1999}) == ["open_interest"]
    assert m.gate_failures({**ok, "front_open_interest": None}) == ["open_interest"], "unverified is a reject"
    assert m.gate_failures({**ok, "front_volume": 499.0}) == ["option_volume"]
    assert m.gate_failures({**ok, "front_volume": None}) == ["option_volume"]
    assert m.gate_failures({**ok, "dispersion": 0.2501}) == ["dispersion"]
    assert m.gate_failures({**ok, "dispersion": None}) == [], "the module does not gate on no dispersion"


def test_the_judged_arm_holds_only_the_events_that_clear_every_gate():
    rows = [
        _row(sym="A"),
        _row(sym="B", fails=["dispersion"]),
        _row(sym="C", fails=["open_interest", "option_volume"]),
    ]
    assert [r["symbol"] for r in m.arms_of(rows)["gated"]] == ["A"]
    g = m.gate_breakdown(rows)
    assert g["base"]["n"] == 3 and g["gated"]["n"] == 1
    assert g["dispersion_only"]["n"] == 2 and g["dispersion_rejected"]["n"] == 1
    assert g["open_interest_only"]["n"] == 2 and g["option_volume_rejected"]["n"] == 1


def test_a_row_is_the_managed_exit_with_the_other_exits_as_readings():
    rec = {
        "symbol": "AAA", "entry_session": "2024-03-04", "capital_at_risk": 380.0, "credit": 1.2,
        "front_open_interest": 5000, "front_volume": 900.0, "dispersion": 0.1,
        "exits": {
            "managed": {"session": "2024-03-05", "reason": "profit_target", "gross": 60.0, "entry_fees": 4.0,
                        "exit_fees": 1.0, "settlement": 0.0, "entry_slippage": 2.0, "exit_slippage": 1.0,
                        "net": 52.0},
            "held_to_expiry": {"session": "2024-03-08", "reason": "expiry_close", "net": -30.0},
        },
    }  # fmt: skip
    r = m.row_of(rec, lambda d: 0.05)
    assert (r["net"], r["bp"], r["days"], r["rate"], r["how"]) == (52.0, 380.0, 1, 0.05, "profit_target")
    assert r["gross"] - r["fees"] - r["slippage"] == pytest.approx(r["net"]), "the columns add up"
    assert r["fails"] == [] and r["readings"] == {"held_to_expiry": {"net": -30.0, "how": "expiry_close"}}


def test_the_paper_comparison_sorts_each_paper_trade_by_what_the_gates_did():
    rows = [
        _row("2026-08-03", "AAA", 10.0),
        _row("2026-08-04", "BBB", -5.0, fails=["dispersion"]),
        _row("2026-08-05", "CCC", 7.0),
        _row("2026-06-01", "DDD", 3.0),  # before the paper window: not compared
    ]
    paper = [
        {"symbol": "AAA", "date": "2026-08-03", "net": 12.0},
        {"symbol": "BBB", "date": "2026-08-04", "net": -50.0},
        {"symbol": "EEE", "date": "2026-08-06", "net": 4.0},
    ]
    got = m.beside_paper(rows, paper)
    assert got["admitted_by_gates"] == {"n": 1, "paper_net": 12.0, "backtest_net": 10.0}
    assert got["turned_away_by_gates"]["n"] == 1 and got["turned_away_by_gates"]["by_gate"]["dispersion"] == 1
    assert got["not_traded_by_replay"] == {"n": 1, "paper_net": 4.0}
    assert got["gated_paper_skipped"] == {"n": 1, "backtest_net": 7.0}


def test_a_pass_on_the_bars_that_fails_a_half_is_recorded_as_a_fail(monkeypatch):
    rows = [_row(f"2024-01-{d:02d}", sym="A" if d % 2 else "B") for d in range(2, 30)]
    monkeypatch.setattr(m.common, "result_doc", lambda item, rule, arms, rep: {
        "verdict": {"gated": "pass"}, "arms": {"gated": {"verdict": "pass", "why": "passed"}}})  # fmt: skip
    m.LAST["rows"] = rows
    doc = m.result_doc({"gated": rows})
    assert doc["verdict"]["gated"] == "fail"
    assert "before" in doc["arms"]["gated"]["why"], "every row sits after the time-half cut"


# --------------------------------------------------------------------------- the replay


SYM = "TST"
ENTRY = date(2024, 3, 4)


def _chain_rows(spot, years, vol, strikes=range(60, 141), volume=100.0):
    out = []
    for k in strikes:
        for right in ("C", "P"):
            mid = bs.price(spot, float(k), years, vol, right, 0.0)
            half = max(0.04, 0.03 * mid) / 2
            out.append({"strike": float(k), "right": right, "bid": max(0.0, mid - half), "ask": mid + half,
                        "close": mid, "volume": volume})  # fmt: skip
    return out


def _bars(first, last):
    out, d = {}, first
    while d <= last:
        if e31.cal.is_trading_day(d):
            out[d] = (100.0, 2_000_000.0)
        d += timedelta(days=1)
    return {SYM: out}


def _world(tmp_path, monkeypatch, *, others=0, oi=5000):
    """An event on TST: its entry front and back chains and each later session's front chain in a store
    file, `others` other expiries on each of those sessions, bars and IV/RV, and an open-interest store.
    Returns (inputs, path to the store)."""
    pytest.importorskip("cherrypick.earnings.management")
    front = e31.front_expiry(ENTRY, "after_close", ENTRY)
    back = e31.back_expiry(front, e31.weekly_candidates(ENTRY))
    db = tmp_path / "eod_chains.db"
    conn = sqlite3.connect(db)
    conn.executescript(chainfetch.SCHEMA)
    lay = [(ENTRY, front, 1.0), (ENTRY, back, 0.5)]
    lay += [(s, front, 0.4) for s in e31.sessions_between(e31.cal.next_trading_day(ENTRY), front)]
    for session, exp, vol in lay:
        years = max((exp - session).days, 1) / 365.0
        chainfetch.write_chain(
            conn, (SYM, session.isoformat(), exp.isoformat()), _chain_rows(100.0, years, vol)
        )
        for i in range(others):
            other = exp + timedelta(days=35 + 7 * i)
            chainfetch.write_chain(conn, (SYM, session.isoformat(), other.isoformat()),
                                   _chain_rows(100.0, (other - session).days / 365.0, 0.5))  # fmt: skip
    conn.commit()
    conn.close()
    oi_db = tmp_path / "open_interest.db"
    _oi_store([(SYM, ENTRY.isoformat(), front.isoformat(), "C", 100.0, oi)],
              [(SYM, ENTRY.isoformat(), "complete")], str(oi_db)).close()  # fmt: skip
    ev = {**e31.event_row(SYM, ENTRY, "after_close"), "expiration": front.isoformat()}
    data = e31.MarketData(_bars(ENTRY - timedelta(days=130), front + timedelta(days=40)),
                          {SYM: [(ENTRY - timedelta(days=i), 1.0, 1.5) for i in range(1, 8)]})  # fmt: skip
    monkeypatch.setattr(m, "events", lambda: [ev])
    monkeypatch.setattr(m, "market_data", lambda names, rep=None: data)
    monkeypatch.setattr(m, "all_reports", lambda names: {})
    monkeypatch.setattr(m, "oi_db", lambda: oi_db)
    monkeypatch.setattr(m.common, "rate_reader", lambda years: lambda d: 0.0)

    class Inputs:
        smoke = False

    return Inputs(), db


def _run(inputs, db):
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item132-replay") as rep:
            return m.trades(inputs, conn, rep)
    finally:
        conn.close()


def test_the_replay_trades_the_modules_condor_and_reads_its_front_open_interest(tmp_path, monkeypatch):
    arms = _run(*_world(tmp_path, monkeypatch))
    assert len(m.LAST["rows"]) == 1, m.SKIPS
    r = m.LAST["rows"][0]
    assert r["symbol"] == SYM and r["bp"] > 0 and r["fails"] == []
    assert arms["gated"] == m.LAST["rows"]


def test_an_event_under_the_open_interest_floor_is_traded_but_not_judged(tmp_path, monkeypatch):
    arms = _run(*_world(tmp_path, monkeypatch, oi=1999))
    assert [r["fails"] for r in m.LAST["rows"]] == [["open_interest"]]
    assert arms["gated"] == []


def test_the_replay_reads_no_path_it_did_not_ask_for(tmp_path, monkeypatch):
    _, db = _world(tmp_path, monkeypatch)
    front = e31.front_expiry(ENTRY, "after_close", ENTRY)
    conn = sqlite3.connect(db)
    try:
        assert m.StoreChains(conn, set()).rows(SYM, ENTRY, front) == []
        assert m.StoreChains(conn, {(SYM, ENTRY.isoformat(), front.isoformat())}).rows(SYM, ENTRY, front)
    finally:
        conn.close()


def _small_store(tmp_path, monkeypatch):
    """Many rows under few sessions (twelve other expiries on each), so a scan of the store costs far
    more than a seek."""
    return _world(tmp_path, monkeypatch, others=12)


def test_the_study_does_not_go_quiet(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item132-stall") as rep:
                m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()


def test_the_oi_plan_skips_a_day_the_vendor_has_no_data_for(tmp_path, monkeypatch):
    db = tmp_path / "open_interest.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE oi_days (symbol TEXT, session TEXT, status TEXT, reason TEXT)")
    conn.executemany(
        "INSERT INTO oi_days VALUES (?, ?, ?, ?)",
        [
            ("AAA", "2024-03-04", "complete", None),
            ("BBB", "2024-03-04", "refused", "no_data: No data found for: option_history_open_interest(BBB)"),
            ("CCC", "2024-03-04", "refused", "transport: connection reset"),
        ],
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(m, "oi_db", lambda: db)
    held = m.held_oi_days()
    assert held == {("AAA", "2024-03-04"), ("BBB", "2024-03-04")}, "another refusal is asked again"
    assert m.oi_plan([_ev("AAA"), _ev("BBB"), _ev("CCC")], held) == {"sessions": {"2024-03-04": ["CCC"]}}
