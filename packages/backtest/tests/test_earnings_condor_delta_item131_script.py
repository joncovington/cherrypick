"""Item 131's script (earnings_condor_delta_item131.py): invented chains and trades only, the store and
Dolt never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest
from cherrypick.core import bs, progress, robustness, studyresult
from cherrypick.core import calendar as cal
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import checks as ck
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "earnings_condor_delta_item131",
    Path(__file__).resolve().parents[1] / "scripts" / "earnings_condor_delta_item131.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


@pytest.fixture(autouse=True)
def _no_paper_ledger(monkeypatch):
    # The result reads the paper ledger under the home folder; a test never does.
    monkeypatch.setattr(m, "paper_trades", lambda: [])


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    rows = [
        {"date": f"2024-01-{d:02d}", "symbol": "AAA", "net": 1.0, "bp": 100.0, "days": 1, "rate": 0.0,
         "financed": 0.0, "how": "settled", "credit": 50.0, "gross": 2.0, "fees": 0.5, "slippage": 0.5,
         "band": "mid", "short_call_delta": 0.2, "short_put_delta": -0.2, "paper_name": False}
        for d in range(2, 9)
    ]  # fmt: skip
    doc = json.loads(json.dumps(m.result_doc({"arm": rows}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


def test_the_universe_is_item_31s_names_and_the_paper_names_once_each():
    assert len(m.ITEM31_NAMES) == 141 and len(m.PAPER_NAMES) == 46
    assert not set(m.ITEM31_NAMES) & set(m.PAPER_NAMES)
    assert len(m.names()) == 187


def test_the_calendar_is_read_through_this_studys_last_report(monkeypatch):
    asked = {}

    def dolt_rows(names, host, port):
        asked["window"] = (m.item31.FIRST_REPORT, m.item31.LAST_REPORT)
        return [("AAA", date(2026, 11, 17), "After market close"), ("AAA", date(2026, 12, 9), None)]

    monkeypatch.setattr(m.item31, "dolt_rows", dolt_rows)
    rows = m.calendar_rows("h", 0)
    assert asked["window"] == (m.FIRST_REPORT, m.LAST_REPORT)
    assert rows == [("AAA", date(2026, 11, 17), "After market close")]
    assert m.item31.LAST_REPORT == date(2026, 7, 14), "item 31's own window is put back"


def test_the_wing_multiple_follows_the_iv_rv_band():
    assert m.wing_multiple(None) == 3.0
    assert m.wing_multiple(1.0) == 2.5
    assert m.wing_multiple(1.25) == 3.0
    assert m.wing_multiple(1.74) == 3.0
    assert m.wing_multiple(1.75) == 3.5


# --------------------------------------------------------------------------- the condor


def chain(
    session: str, spot: float, vol: float, expiry: str, spread: float = 0.04, skew: float = 0.0
) -> Chain:
    """A Black-Scholes chain on whole-dollar strikes; `skew` lifts the put side's vol per dollar below
    spot."""
    years = max((date.fromisoformat(expiry) - date.fromisoformat(session)).days, 1) / 365.0
    rows = []
    for k in range(50, 151):
        for r in ("C", "P"):
            v = vol + (skew * max(spot - k, 0.0) if r == "P" else 0.0)
            px = bs.price(spot, float(k), years, v, r, 0.0)
            rows.append((float(k), r, round(max(px - spread / 2, 0.0), 4), round(px + spread / 2, 4)))
    return Chain(rows, session, expiry)


ENTRY, EXPIRY = "2025-01-28", "2025-01-31"


def test_the_em_arm_shorts_sit_at_the_expected_move_and_the_wings_beyond():
    c = chain(ENTRY, 100.0, 0.80, EXPIRY)
    em = m.expected_move(c)
    sc, sp, lc, lp = m.build(c, "em", em, 1.5)
    assert sc["strike"] == round(c.forward + em) and sp["strike"] == round(c.forward - em)
    width = 3.0 * (m._mid(sc) + m._mid(sp))
    assert lc["strike"] > sc["strike"] and lp["strike"] < sp["strike"]
    assert abs(lc["strike"] - sc["strike"] - width) <= 0.5 + 1e-9
    assert abs(sp["strike"] - lp["strike"] - width) <= 0.5 + 1e-9


@pytest.mark.parametrize("arm", ["d20", "d15", "d10"])
def test_each_delta_arm_takes_the_strike_nearest_its_delta_on_each_side(arm):
    c = chain(ENTRY, 100.0, 0.80, EXPIRY, skew=0.01)
    sc, sp, _, _ = m.build(c, arm, m.expected_move(c), 1.5)
    target = m.ARMS[arm]
    assert abs(c.delta(sc) - target) < 0.04
    assert abs(abs(c.delta(sp)) - target) < 0.04


def test_lower_deltas_sit_further_out_and_collect_less():
    c = chain(ENTRY, 100.0, 0.80, EXPIRY)
    em = m.expected_move(c)
    got = {a: m.build(c, a, em, 1.5) for a in ("d20", "d15", "d10")}
    assert got["d20"][0]["strike"] < got["d15"][0]["strike"] < got["d10"][0]["strike"]
    assert got["d20"][1]["strike"] > got["d15"][1]["strike"] > got["d10"][1]["strike"]
    credit = {a: m._mid(g[0]) + m._mid(g[1]) for a, g in got.items()}
    assert credit["d20"] > credit["d15"] > credit["d10"]


def _path(spots: list[float], vol: float = 0.80, expiry: str = EXPIRY, start: str = ENTRY):
    d, out = date.fromisoformat(start), []
    for s in spots:
        while not cal.is_trading_day(d):
            d += timedelta(days=1)
        out.append((d.isoformat(), chain(d.isoformat(), s, vol if not out else 0.30, expiry)))
        d += timedelta(days=1)
    return out


def test_a_quiet_report_takes_its_profit_after_the_crush():
    path = _path([100.0, 100.5, 100.0, 100.0])
    t = m.trade("AAA", "em", path, EXPIRY, m.expected_move(path[0][1]), 1.5)
    assert t["exit_kind"] == "take_profit" and t["exit"] == path[1][0]
    assert t["gross"] > 0 and t["net"] == pytest.approx(t["gross"] - t["fees"] - t["slippage"])


def test_a_gap_through_the_wing_settles_at_the_max_loss_and_no_stop_acts():
    path = _path([100.0, 130.0, 131.0, 132.0])
    t = m.trade("AAA", "em", path, EXPIRY, m.expected_move(path[0][1]), 1.5)
    assert t["exit_kind"] == "settled" and t["exit"] == EXPIRY
    assert t["gross"] == pytest.approx(-t["bp"], abs=1.0), "the whole wing less the credit is lost"
    assert t["fees"] > 0, "the settlement fee on the legs in the money"


def test_an_event_too_far_from_its_expiry_or_too_quiet_is_not_admitted():
    assert m.admitted(chain(ENTRY, 100.0, 0.80, "2025-02-21"), ENTRY, "2025-02-21") == "front expiry too far"
    assert m.admitted(chain(ENTRY, 100.0, 0.05, EXPIRY), ENTRY, EXPIRY) == "expected move under the floor"
    assert isinstance(m.admitted(chain(ENTRY, 100.0, 0.80, EXPIRY), ENTRY, EXPIRY), float)


def test_a_structure_over_the_risk_budget_is_skipped(monkeypatch):
    monkeypatch.setattr(m, "MAX_RISK", 10.0)
    path = _path([100.0, 100.0, 100.0, 100.0])
    assert m.trade("AAA", "em", path, EXPIRY, m.expected_move(path[0][1]), 1.5) == {
        "skip": "over the risk budget"
    }


def test_the_paper_rule_reading_stops_a_loser_the_verdict_holds_to_expiry():
    path = _path([100.0, 125.0, 126.0, 127.0])
    t = m.trade("AAA", "em", path, EXPIRY, m.expected_move(path[0][1]), 1.5)
    assert t["exit_kind"] == "settled"
    paper = t["readings"]["paper"]
    assert paper["how"] in ("stop", "pead_loser") and paper["net"] > t["net"]
    assert t["readings"]["hold"]["how"] == "settled" and t["readings"]["hold"]["net"] == pytest.approx(
        t["net"]
    )


def test_the_hold_reading_skips_the_take_profit():
    path = _path([100.0, 100.5, 100.0, 100.0])
    t = m.trade("AAA", "em", path, EXPIRY, m.expected_move(path[0][1]), 1.5)
    assert t["exit_kind"] == "take_profit" and t["readings"]["hold"]["how"] == "settled"


def test_the_three_session_cap_closes_a_paper_reading():
    rule = {"take_profit": None, "stop": None, "pead": False, "max_sessions": 3}
    exp = "2025-02-07"
    path = _path([100.0, 101.0, 101.0, 101.0, 101.0, 101.0, 101.0, 101.0], expiry=exp)
    legs = m.build(path[0][1], "em", m.expected_move(path[0][1]), 1.5)
    credit = -100.0 * sum(s * m._mid(q) for s, q in zip(m.SIGNS, legs, strict=True))
    out = m.close_out("AAA", path, exp, legs, credit, rule)
    assert out["kind"] == "max_hold" and out["session"] == path[3][0]


# --------------------------------------------------------------------------- the result


def _rows(net_of, n=200, symbols=("AAA", "BBB", "CCC", "DDD")):
    out, d = [], date(2020, 2, 3)
    for i in range(n):
        while not cal.is_trading_day(d):
            d += timedelta(days=1)
        sym = symbols[i % len(symbols)]
        out.append({"date": d.isoformat(), "symbol": sym, "net": net_of(i, d, sym), "bp": 400.0, "days": 3,
                    "rate": 0.0, "financed": 0.0, "how": "settled", "credit": 100.0, "gross": 0.0,
                    "fees": 1.0, "slippage": 1.0, "band": "mid", "short_call_delta": 0.2,
                    "short_put_delta": -0.2, "paper_name": False})  # fmt: skip
        d += timedelta(days=9)
    return out


def test_a_pass_that_loses_in_one_half_is_recorded_as_a_fail():
    rows = _rows(lambda i, d, s: 40.0 + (i % 5) if d.isoformat() < m.HALVES["date"] else -5.0)
    doc = {"arms": {"em": {"verdict": ck.PASS, "why": "x"}}, "verdict": {"em": ck.PASS}}
    out = m.apply_halves(doc, {"em": rows})
    assert out["verdict"]["em"] == ck.FAIL and "after" in out["arms"]["em"]["why"]
    assert "halves" in out["arms"]["em"]["failed"]


def test_a_pass_above_zero_in_every_half_stands():
    rows = _rows(lambda i, d, s: 40.0 + (i % 5))
    doc = {"arms": {"em": {"verdict": ck.PASS, "why": "x"}}, "verdict": {"em": ck.PASS}}
    assert m.apply_halves(doc, {"em": rows})["verdict"]["em"] == ck.PASS


def test_the_name_halves_are_the_suites_fixed_hash():
    rows = _rows(lambda i, d, s: 1.0)
    h = m.halves(rows)
    zero = sum(1 for r in rows if robustness.name_half(r["symbol"]) == 0)
    assert h["names_0"]["n"] == zero and h["names_1"]["n"] == len(rows) - zero


def test_the_delta_arms_are_read_against_the_control_on_the_same_events():
    base = _rows(lambda i, d, s: 10.0, n=10)
    wide = [{**r, "net": r["net"] + 3.0} for r in base[:8]]
    assert m.paired({"em": base, "d15": wide})["d15"] == {"n": 8, "mean": 3.0, "total": 24.0}


def test_the_report_counts_the_tail():
    r = m.report(_rows(lambda i, d, s: -1000.0 if i < 4 else 20.0))
    assert r["n"] == 200 and r["worst_2pct_share_of_losses"] == pytest.approx(1.0)
    assert r["worst_5pct_mean"] < 0


# --------------------------------------------------------------------------- the replay on a store


def _store(tmp_path, n_events: int, *, others: int = 0):
    """An invented store of one name, AAA: one report a week, its front weekly from the entry Tuesday
    through the Friday, every fourth one gapping; `others` extra expiries a session, which a keyed read
    skips and a scan would read. Returns (inputs, db, events)."""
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
    reqs, evs, tue = [], [], date(2024, 1, 9)
    for i in range(n_events):
        fri = tue + timedelta(days=3)
        rows, d = [], tue
        while d <= fri:
            if cal.is_trading_day(d):
                spot = 100.0 + (0.0 if d == tue else (30.0 if i % 4 == 0 else 0.5))
                ch = chain(d.isoformat(), spot, 0.80 if d == tue else 0.30, fri.isoformat())
                for right in ("C", "P"):
                    for k, q in ch.by[right].items():
                        rows.append(("AAA", d.isoformat(), fri.isoformat(), k, right, q["bid"], q["ask"]))
                for x in range(others):
                    far = f"2030-{x // 28 + 1:02d}-{x % 28 + 1:02d}"
                    rows += [
                        ("AAA", d.isoformat(), far, float(k), r, 1.0, 1.1)
                        for k in range(60, 141)
                        for r in "CP"
                    ]
            d += timedelta(days=1)
        c.executemany(
            "INSERT OR IGNORE INTO eod_chain_quotes (symbol, session, expiration, strike, right, bid, ask) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        c.execute(
            "INSERT INTO eod_chain_paths VALUES ('AAA', ?, ?, ?, 'complete', 1, 1, NULL, 0)",
            (fri.isoformat(), tue.isoformat(), fri.isoformat()),
        )
        reqs.append(
            {
                "symbol": "AAA",
                "expiration": fri.isoformat(),
                "start": tue.isoformat(),
                "through": fri.isoformat(),
            }
        )
        evs.append({"symbol": "AAA", "entry_session": tue.isoformat(), "expiration": fri.isoformat()})
        tue += timedelta(days=7)
    c.commit()
    c.close()
    (tmp_path / "path_requests.json").write_text(json.dumps({"requests": reqs}), encoding="utf-8")
    inputs = Inputs(tmp_path / "path_requests.json")
    inputs.smoke = False
    return inputs, db, evs


def _offline(monkeypatch, evs):
    monkeypatch.setattr(m, "events", lambda *a, **k: evs)
    monkeypatch.setattr(m, "ratios", lambda e, rep=None: {})
    monkeypatch.setattr(m.common, "rate_reader", lambda _d: lambda _s: 0.02)


def test_the_replay_builds_every_arm_on_the_same_events(tmp_path, monkeypatch):
    inputs, db, evs = _store(tmp_path, 8)
    _offline(monkeypatch, evs)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item131-replay") as rep:
            arms = m.trades(inputs, conn, rep)
    finally:
        conn.close()
    assert set(arms) == set(m.ARMS)
    assert all(len(rows) == 8 for rows in arms.values()), m.SKIPS
    assert {r["how"] for r in arms["em"]} == {"take_profit", "settled"}
    for a in ("d20", "d15", "d10"):
        assert {(r["symbol"], r["date"]) for r in arms[a]} == {(r["symbol"], r["date"]) for r in arms["em"]}


_EVENTS: list[dict] = []


def _small_store(tmp_path):
    inputs, db, evs = _store(tmp_path, 3, others=40)
    _EVENTS[:] = evs
    return inputs, db


def test_the_study_does_not_go_quiet(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path)
    _offline(monkeypatch, _EVENTS)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item131-stall") as rep:
                m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()


def test_the_report_carries_the_readings_the_worst_and_the_delta_bands():
    rows = _rows(lambda i, d, s: -1000.0 if i < 4 else 20.0)
    for r in rows:
        r["readings"] = {"hold": {"net": r["net"] - 1.0, "how": "settled"}, "paper": None}
    r = m.report(rows)
    assert r["exit_readings"]["hold"]["n"] == 200
    assert r["exit_readings"]["hold"]["net"] == pytest.approx(r["net"] - 200.0)
    assert r["exit_readings"]["paper"]["n"] == 0
    assert len(r["worst"]) == m.WORST_LISTED and r["worst"][0]["net"] == -1000.0
    assert set(r["short_delta_bands"]) == {"0.20-0.25"}


def test_the_backtest_is_set_beside_paper_on_the_events_both_traded():
    em = [
        {"symbol": "AAA", "date": "2026-08-04", "strikes": [110.0, 90.0, 120.0, 80.0], "credit": 150.0,
         "net": 60.0, "how": "take_profit", "readings": {"paper": {"net": 55.0, "how": "take_profit"}}},
        {"symbol": "BBB", "date": "2026-08-05", "strikes": [55.0, 45.0, 60.0, 40.0], "credit": 80.0,
         "net": -200.0, "how": "settled", "readings": {"paper": {"net": -90.0, "how": "stop"}}},
    ]  # fmt: skip
    paper = [
        {"symbol": "AAA", "date": "2026-08-04", "strikes": [110.0, 90.0, 120.0, 80.0], "credit": 140.0,
         "net": 50.0, "how": "profit_target"},
        {"symbol": "BBB", "date": "2026-08-05", "strikes": [65.0, 45.0, 70.0, 40.0], "credit": 70.0,
         "net": -95.0, "how": "stop_loss"},
        {"symbol": "CCC", "date": "2026-08-06", "strikes": [1.0, 1.0, 1.0, 1.0], "credit": 1.0,
         "net": 1.0, "how": "expired"},
    ]  # fmt: skip
    got = m.beside_paper(em, paper)
    assert got["matched"] == 2 and got["paper_unmatched"] == 1
    assert got["strikes_agree_share"] == 0.5, "BBB's short call is two strikes away"
    assert got["net"] == {"paper": -45.0, "backtest": -140.0, "backtest_paper_rule": -35.0}


def test_the_market_data_is_one_read_that_names_its_wait(monkeypatch):
    import time

    calls = []

    def load(names, host, port):
        calls.append(list(names))
        time.sleep(0.25)
        return m.item31.MarketData({n: {} for n in names}, {n: [(date(2024, 1, 1), 0.2, 0.3)] for n in names})

    monkeypatch.setattr(m, "load_iv_rv", load)
    monkeypatch.setattr(m, "MARKET_BEAT", 0.05)
    evs = [{"symbol": s, "entry_session": "2024-02-01"} for s in ("A", "B", "C")]
    beats = []
    with progress.Reporter("item131-market") as rep:
        real = rep.at
        monkeypatch.setattr(rep, "at", lambda name, current: (beats.append(current), real(name, current))[1])
        got = m.ratios(evs, rep)
    assert calls == [["A", "B", "C"]], "one query for every name: ohlcv's key leads with the date"
    assert sum(" s" in b for b in beats) >= 2, "the wait is named while the read runs"
    assert got[("A", "2024-02-01")] == pytest.approx(1.5)


def test_the_market_data_reads_the_volatility_history_alone(monkeypatch):
    import sys
    import types

    sent = []

    class Cursor:
        def execute(self, sql, params):
            sent.append((sql, params))

        def fetchall(self):
            return [("BRK.B", date(2024, 1, 2), 0.2, 0.3), ("AAPL", date(2024, 1, 2), 0.25, 0.25)]

    class Conn:
        def cursor(self):
            return Cursor()

        def close(self):
            pass

    connector = types.SimpleNamespace(connect=lambda **kw: (sent.append(kw["database"]), Conn())[1])
    monkeypatch.setitem(sys.modules, "mysql", types.SimpleNamespace(connector=connector))
    monkeypatch.setitem(sys.modules, "mysql.connector", connector)
    got = m.market_data(["AAPL", "BRK/B"])
    assert sent[0] == "options" and len(sent) == 2, "one query, on the options database only"
    assert "ohlcv" not in sent[1][0] and "volatility_history" in sent[1][0]
    assert got.iv_rv("BRK/B", date(2024, 1, 3)) == {"ok": True, "iv_rv_ratio": pytest.approx(1.5)}
    assert got.bars == {}


def test_a_failed_market_data_read_fails_the_run(monkeypatch):
    def load(names, host, port):
        raise ConnectionError("dolt down")

    monkeypatch.setattr(m, "load_iv_rv", load)
    with pytest.raises(ConnectionError):
        m.ratios([{"symbol": "A", "entry_session": "2024-02-01"}])


def test_the_smoke_counts_its_sample_check_and_the_calendar(tmp_path, monkeypatch):
    inputs, db, evs = _store(tmp_path, 3)
    _offline(monkeypatch, evs)
    gone = sqlite3.connect(db)  # the sample left the last event's entry unfetched
    gone.execute("DELETE FROM eod_chain_quotes WHERE session = ?", (evs[-1]["entry_session"],))
    gone.commit()
    gone.close()
    inputs.smoke = True
    seen = []
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item131-smoke-phases") as rep:
            real = rep.phase
            monkeypatch.setattr(rep, "phase", lambda name, **k: (seen.append(name), real(name, **k))[1])
            real_split = rep.split
            monkeypatch.setattr(
                rep, "split", lambda name, *a, **k: (seen.append(name), real_split(name, *a, **k))[1]
            )
            arms = m.trades(inputs, conn, rep)
    finally:
        conn.close()
    assert seen[:2] == ["calendar", "sample"]
    assert all(len(r) == 2 for r in arms.values()), "the unfetched event is left out of the smoke"
