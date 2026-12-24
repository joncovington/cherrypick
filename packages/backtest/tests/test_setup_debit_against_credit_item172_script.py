"""Item 172's script (setup_debit_against_credit_item172.py): invented chains only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import math
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from cherrypick.core import bs, progress, studyresult
from cherrypick.core import calendar as cal
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "setup_debit_against_credit_item172",
    Path(__file__).resolve().parents[1] / "scripts" / "setup_debit_against_credit_item172.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

STRIKES = [float(k) for k in range(60, 141)]
EXPIRY = "2024-03-15"
ENTRY = "2024-02-05"  # 39 days before the expiry


def _rows(session: str, expiry: str, fwd: float, vol: float) -> list[tuple]:
    """Invented quotes at Black-76 prices, a cent either side of mid."""
    t = max((date.fromisoformat(expiry) - date.fromisoformat(session)).days, 1) / 365.0
    out = []
    for k in STRIKES:
        for r in ("C", "P"):
            mid = round(bs.price(fwd, k, t, vol, r, 0.0), 2)
            out.append((k, "CALL" if r == "C" else "PUT", max(mid - 0.01, 0.0), mid + 0.01))
    return out


def _chain(session: str, fwd: float, vol: float = 0.30, expiry: str = EXPIRY) -> Chain:
    return Chain(_rows(session, expiry, fwd, vol), session, expiry)


def _days(first: str, last: str) -> list[str]:
    d, out = date.fromisoformat(first), []
    while d.isoformat() <= last:
        if cal.is_trading_day(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _row(i, net, sym="AAPL", side="bull", rank=10.0):
    d = (date(2017, 1, 3) + timedelta(days=21 * i)).isoformat()
    return {
        "date": d, "symbol": sym, "cycle": d[:7], "exit": d, "side": side, "setups": ["trend"],
        "rank": rank, "report_in_trade": False, "net": net, "bp": 100.0, "days": 39, "rate": 0.0,
        "financed": 0.0, "fees": 1.0, "slippage": 1.0, "premium": 100.0, "width": 500.0,
    }  # fmt: skip


SYMS = ("AAPL", "KO", "SPY", "XOM")


def _series(net, n=150, rank=10.0):
    return [_row(i, net(i), sym=SYMS[i % 4], rank=rank) for i in range(n)]


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)
    assert m.RULE["splits"] == [] and "holdout_min_n" not in m.RULE
    assert m.ARMS == ("debit30", "debit45", "debit60")
    assert set(m.COMPARE_RULE) == {"t_bar", "min_entries", "cluster", "halves"}


def test_the_result_is_one_the_queue_can_record():
    rows = _series(lambda i: 1.0, n=7)
    doc = json.loads(
        json.dumps(m.result_doc({a: rows for a in m.ARMS}, extra={"credit": {"low": rows}}), default=str)
    )
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


def test_the_expiry_is_the_latest_monthly_30_to_45_days_out():
    assert m.expiry_for(ENTRY) == EXPIRY
    for d in _days("2023-01-03", "2023-03-31"):
        e = m.expiry_for(d)
        assert e is None or (
            30 <= (date.fromisoformat(e) - date.fromisoformat(d)).days <= 45 and m.is_monthly(e)
        )


def test_a_signal_enters_the_next_session_once_per_direction():
    dates = _days("2024-01-02", "2024-01-31")
    runs = {
        "trend": [SimpleNamespace(entry=3)],
        "pullback": [SimpleNamespace(entry=3)],
        "reversion-short": [SimpleNamespace(entry=3), SimpleNamespace(entry=len(dates) - 1)],
    }
    sides = {"trend": "P", "pullback": "P", "reversion-short": "C"}
    got = m.signal_entries(dates, runs, sides)
    assert got == [
        {"entry": dates[4], "side": "bear", "setups": ["reversion-short"]},
        {"entry": dates[4], "side": "bull", "setups": ["pullback", "trend"]},
    ]
    planned = m.plan_entries({"AAPL": [{"entry": ENTRY, "side": "bull", "setups": ["trend"]}]})
    assert planned["entries"] == [
        {"symbol": "AAPL", "entry": ENTRY, "side": "bull", "setups": ["trend"], "expiry": EXPIRY}
    ]


def test_an_in_the_money_delta_comes_from_the_other_side_of_the_strike():
    c = _chain(ENTRY, 100.0)
    assert abs(m.delta_at(c, "C", 95.0) - (c.delta(c.by["P"][95.0]) + 1.0)) < 1e-12
    assert abs(m.delta_at(c, "P", 105.0) - (c.delta(c.by["C"][105.0]) - 1.0)) < 1e-12
    assert m.delta_at(c, "C", 95.0) > 0.5 > m.delta_at(c, "C", 105.0) > 0


def test_the_debit_spread_is_in_the_setups_direction_and_the_credit_on_the_other_side():
    c = _chain(ENTRY, 100.0)
    for side, debit_right, credit_right in (("bull", "C", "P"), ("bear", "P", "C")):
        for arm in m.ARMS:
            long, short = m.structure_legs(c, arm, side)
            target = int(arm[5:]) / 100.0
            assert long["right"] == short["right"] == debit_right
            assert (
                abs(abs(long["delta"]) - target) <= 0.08 and abs(abs(short["delta"]) - (target - 0.2)) <= 0.08
            )
            assert (short["strike"] > long["strike"]) == (debit_right == "C")
        long, short = m.structure_legs(c, "credit", side)
        assert long["right"] == short["right"] == credit_right
        assert abs(abs(short["delta"]) - 0.40) <= 0.08 and abs(abs(long["delta"]) - 0.20) <= 0.08
        assert (long["strike"] < short["strike"]) == (credit_right == "P")
    assert m.structure_legs(c, "debit60", "bull")[0]["strike"] < 100.0  # the 0.60 long is in the money


def test_a_move_with_the_setup_pays_both_and_a_move_against_loses_both():
    c0 = _chain(ENTRY, 100.0)
    up = m.entry_trades("AAPL", "bull", ENTRY, EXPIRY, c0, _chain(EXPIRY, 115.0))["structures"]
    down = m.entry_trades("AAPL", "bull", ENTRY, EXPIRY, c0, _chain(EXPIRY, 85.0))["structures"]
    for name in (*m.ARMS, "credit"):
        assert up[name]["net"] > 0 > down[name]["net"], name
        assert 0 < up[name]["bp"] < up[name]["width"]
        assert abs(down[name]["net"] + down[name]["bp"]) < 20  # the whole risk, plus costs
        assert up[name]["delta"] > 0
    assert up["debit30"]["premium"] > 0 > up["credit"]["premium"]
    bear = m.entry_trades("AAPL", "bear", ENTRY, EXPIRY, c0, _chain(EXPIRY, 85.0))["structures"]
    assert all(bear[n]["net"] > 0 and bear[n]["delta"] < 0 for n in (*m.ARMS, "credit"))
    assert m.entry_trades("AAPL", "bull", ENTRY, EXPIRY, c0, None) == {"skip": "no expiry forward"}
    assert m.entry_trades("AAPL", "bull", ENTRY, EXPIRY, None, c0) == {"skip": "no entry forward"}


def test_a_report_inside_the_trade_is_known_only_when_bracketed():
    reports = ["2023-11-02", "2024-02-01", "2024-05-02"]
    assert m.report_in_trade(reports, "2024-01-20", "2024-02-16") is True
    assert m.report_in_trade(reports, ENTRY, EXPIRY) is False
    assert m.report_in_trade(reports[:2], ENTRY, EXPIRY) is None
    assert m.report_in_trade(None, ENTRY, EXPIRY) is False


def test_the_paired_mean_is_clustered_by_expiry():
    spread = [(0.10 + 0.01 * (i % 5), f"c{i % 30}") for i in range(150)]
    got = m.clustered_mean(spread)
    assert got["clusters"] == 30 and abs(got["mean"] - 0.12) < 1e-9 and got["t"] > 2.2
    one = m.clustered_mean([(x, "c") for x, _ in spread])
    assert one["t"] is None
    credit = _series(lambda i: 0.0)
    debit = _series(lambda i: 10.0)
    pairs = m.paired(debit, credit[:100])
    assert len(pairs) == 100 and all(abs(x - 0.10) < 1e-12 for x, _, _ in pairs)


def test_a_pass_needs_the_bars_and_the_comparison():
    assert {m.robustness.name_half(s) for s in SYMS} == {0, 1}
    good = _series(lambda i: 10.0 + (i % 3))
    poor = _series(lambda i: 1.0 + (i % 5))
    won = m.result_doc({"debit45": good}, extra={"credit": {"low": poor}})
    assert won["verdict"]["debit45"] == "pass", won["arms"]["debit45"]["why"]
    lost = m.result_doc({"debit45": poor}, extra={"credit": {"low": good}})
    assert lost["arms"]["debit45"]["bars_verdict"] == "pass"
    assert lost["verdict"]["debit45"] == "fail" and "did not beat" in lost["arms"]["debit45"]["why"]
    thin = m.result_doc({"debit45": good}, extra={"credit": {"low": poor[:50]}})
    assert thin["verdict"]["debit45"] == "no verdict"
    rest = m.result_doc(
        {"debit45": good}, extra={"credit": {"low": poor, "rest": good}, "rest": {"debit45": poor}}
    )
    assert rest["comparison_at_other_ranks"]["debit45"]["verdict"] == "fail"
    assert set(rest["beside"]) == {"debit45-rest", "credit-low", "credit-rest"}


def test_the_vix_bands_are_the_declared_ones():
    assert [m.vix_band(v) for v in (14.99, 15.0, 20.0, 20.01)] == [
        "under 15", "15 to 20", "15 to 20", "over 20",
    ]  # fmt: skip
    assert m.vix_band(None) == m.NO_CLOSE


def test_the_comparison_is_split_by_the_vix_close_on_the_entry_session():
    rows = _series(lambda i: 10.0, n=4)
    credit = _series(lambda i: 1.0, n=4)
    days = [r["date"] for r in rows]
    # the close before the first entry is in another band: the entry session's own close tags it
    vix = {"2016-12-30": 30.0, days[0]: 12.0, days[1]: 18.0, days[2]: 25.0, days[3]: 40.0}
    got = m.paired_by_vix_band(m.paired(rows, credit), vix)
    assert [got[b]["n"] for b in m.VIX_BANDS] == [1, 1, 2]
    assert got["over 20"]["mean"] == pytest.approx(0.09)
    gap = m.by_vix_band(rows, {days[1]: 14.0}, m.report)
    assert gap[m.NO_CLOSE]["n"] == 3 and gap["under 15"]["n"] == 1
    assert m.by_vix_band(rows, {}, m.report) == {"words": m.kit_bands.NO_VIX}
    doc = m.result_doc({"debit45": rows}, extra={"credit": {"low": credit}}, vix=vix)
    assert doc["comparison_by_vix_band"]["debit45"]["low_rank"]["over 20"]["n"] == 2
    assert doc["cuts_by_vix_band"]["credit-low"]["under 15"]["n"] == 1


def test_combine_fails_on_either_rule():
    assert m.combine("pass", "pass") == "pass"
    assert m.combine("fail", "pass") == m.combine("pass", "fail") == "fail"
    assert m.combine("no verdict", "pass") == m.combine("pass", "no verdict") == "no verdict"


def _small_store(tmp_path):
    """Two names, a year and a half of monthly paths with a chain every session, other expiries beside
    each one, and a plan of entries: many rows under few sessions, so a scan costs far more than a seek."""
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
    expiries = [e for e in m.monthly_expiries() if "2023-01" <= e[:7] <= "2024-06"]
    reqs = [r for r in m.path_requests({}) if r["symbol"] in ("AAPL", "AMD") and r["expiration"] in expiries]
    first = date(2022, 11, 1)
    for r in reqs:
        for s in _days(r["start"], r["through"]):
            i = (date.fromisoformat(s) - first).days
            vol = 0.30 + 0.08 * math.sin(i / 40.0)
            rows = [
                (r["symbol"], s, r["expiration"], k, rt, b, a)
                for k, rt, b, a in _rows(s, r["expiration"], 100.0, vol)
            ]
            for x in range(3):  # other expiries on the same session: a scan reads them, a seek skips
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
    signals = {
        s: [
            {"entry": d, "side": "bull" if j % 2 else "bear", "setups": ["trend"]}
            for j, d in enumerate(_days("2023-02-01", "2024-05-01")[::9])
        ]
        for s in ("AAPL", "AMD")
    }
    (tmp_path / "path_requests.json").write_text(json.dumps({"requests": reqs}), encoding="utf-8")
    (tmp_path / "plan.json").write_text(json.dumps(m.plan_entries(signals)), encoding="utf-8")
    reports = {"dates": {"AAPL": ["2022-10-27", "2024-02-01", "2026-01-29"], "AMD": []}}
    (tmp_path / "reports.json").write_text(json.dumps(reports), encoding="utf-8")
    return Inputs(tmp_path / "path_requests.json"), db


def test_the_study_does_not_go_quiet(tmp_path):
    inputs, db = _small_store(tmp_path)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item172-stall") as rep:
                m.trades(inputs, conn, rep, quality=None, rate=lambda d: 0.01)
        finally:
            conn.close()
    guard.assert_quiet()


def test_the_whole_study_writes_a_result_the_queue_can_record(tmp_path):
    inputs, db = _small_store(tmp_path)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item172-e2e") as rep:
            got = m.trades(inputs, conn, rep, quality=None, rate=lambda d: 0.01)
            phases = {p["name"]: p for p in rep.doc["phases"]}
    finally:
        conn.close()
    planned = json.loads((tmp_path / "plan.json").read_text(encoding="utf-8"))["entries"]
    assert phases["entries"]["done"] == phases["entries"]["total"] == len(planned)
    low = got.model["debit45"]
    rest = got.extra["rest"]["debit45"]
    assert low and rest and got.extra["skips"]["no IV rank"] > 0  # the first year only builds readings
    assert all(r["rank"] < 20 for r in low) and all(r["rank"] >= 20 for r in rest)
    assert {r["report_in_trade"] for r in [*low, *rest] if r["symbol"] == "AAPL"} <= {True, False}
    assert all(r["report_in_trade"] is None for r in [*low, *rest] if r["symbol"] == "AMD")
    assert len(got.extra["credit"]["low"]) >= len(m.paired(low, got.extra["credit"]["low"])) > 0
    doc = json.loads(json.dumps(m.result_doc(got.model, extra=got.extra), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["verdict"] == {a: "no verdict" for a in m.ARMS}


def test_a_split_inside_the_trade_is_skipped():
    assert m.split_inside("AAPL", "2020-07-20", "2020-09-18")  # the kit's calendar: 2020-08-31
    assert m.split_inside("TJX", "2018-09-17", "2018-11-16")  # beside the calendar
    assert not m.split_inside("AAPL", "2020-08-31", "2020-10-16")  # entered on the ex-date: already new
    assert not m.split_inside("KO", "2020-07-20", "2020-09-18")
    assert m.split_inside("KO", ENTRY, EXPIRY, known=[EXPIRY])


def test_the_run_skips_an_entry_that_spans_a_split(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path)
    spanned = "2024-02-20"
    monkeypatch.setitem(m.SPLITS_BESIDE_THE_CALENDAR, "AMD", (spanned,))
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item172-split") as rep:
            got = m.trades(inputs, conn, rep, quality=None, rate=lambda d: 0.01)
    finally:
        conn.close()
    rows = [*got.model["debit45"], *got.extra["rest"]["debit45"]]
    assert got.extra["skips"]["a split inside the trade"] >= 1
    assert not [r for r in rows if r["symbol"] == "AMD" and r["date"] < spanned <= r["cycle"]]
    assert [r for r in rows if r["symbol"] == "AAPL" and r["date"] < spanned <= r["cycle"]]
