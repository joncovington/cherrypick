"""Item 171's script (low_ivr_long_straddle_item171.py): invented chains only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import math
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
    "low_ivr_long_straddle_item171",
    Path(__file__).resolve().parents[1] / "scripts" / "low_ivr_long_straddle_item171.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

STRIKES = [float(k) for k in range(60, 141)]
EXPIRY = "2024-03-15"


def _rows(session: str, expiry: str, fwd: float, vol: float) -> list[tuple]:
    """Invented quotes at Black-76 prices, a cent either side of mid."""
    t = max((date.fromisoformat(expiry) - date.fromisoformat(session)).days, 1) / 365.0
    out = []
    for k in STRIKES:
        for r in ("C", "P"):
            mid = round(bs.price(fwd, k, t, vol, r, 0.0), 2)
            out.append((k, "CALL" if r == "C" else "PUT", max(mid - 0.01, 0.0), mid + 0.01))
    return out


def _days(first: str, last: str) -> list[str]:
    d, out = date.fromisoformat(first), []
    while d.isoformat() <= last:
        if cal.is_trading_day(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _chain_on(fwd_on, vol=0.30, expiry=EXPIRY, quiet=()):
    def chain_on(s):
        return None if s in quiet else Chain(_rows(s, expiry, fwd_on(s), vol), s, expiry)

    return chain_on


def _row(d, net, sym="AAPL", cycle=None, rank=10.0):
    return {
        "date": d, "symbol": sym, "cycle": cycle or d[:7], "exit": d, "net": net, "bp": 100.0, "days": 39,
        "rate": 0.0, "financed": 0.0, "how": "time", "rank": rank, "fees": 1.0, "slippage": 1.0,
        "iv0": 0.3, "iv1": 0.31, "implied_move": 0.1, "realised_move": 0.05,
    }  # fmt: skip


def _series(n=120, net=lambda i: 10.0 + (i % 3), sym=lambda i: "AAPL", rank=10.0):
    return [
        _row((date(2017, 1, 3) + timedelta(days=28 * i)).isoformat(), net(i), sym=sym(i), rank=rank)
        for i in range(n)
    ]


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)
    assert m.RULE["splits"] == [] and "holdout_min_n" not in m.RULE
    assert set(m.COMPARE_RULE) == {"t_bar", "min_entries", "cluster", "halves"}


def test_the_result_is_one_the_queue_can_record():
    doc = json.loads(
        json.dumps(m.result_doc({"low": _series(7)}, extra={"rest": _series(7, rank=60.0)}), default=str)
    )
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


def test_the_universe_is_the_32_declared_names():
    assert len(m.NAMES) == len(set(m.NAMES)) == 32
    assert set(m.FUNDS) <= set(m.NAMES)


def test_entry_is_60_days_before_the_monthly_and_never_under_45():
    day = m.entry_day(EXPIRY)
    assert 45 <= (date.fromisoformat(EXPIRY) - date.fromisoformat(day)).days <= 60
    assert cal.is_trading_day(date.fromisoformat(day))
    assert all(m.is_monthly(e) for e in m.monthly_expiries())
    assert m.monthly_expiries()[0] == "2016-03-18" and m.monthly_expiries()[-1] == "2026-12-18"


def test_requests_keep_a_held_path_and_ask_for_the_rest():
    start = (date.fromisoformat(EXPIRY) - timedelta(days=80)).isoformat()
    reqs = m.requests({("AAPL", EXPIRY): [(start, EXPIRY)]})
    mine = [r for r in reqs if r["expiration"] == EXPIRY]
    assert {"symbol": "AAPL", "expiration": EXPIRY, "start": start, "through": EXPIRY} in mine
    amd = next(r for r in mine if r["symbol"] == "AMD")
    assert (date.fromisoformat(EXPIRY) - date.fromisoformat(amd["start"])).days == 66
    assert len(reqs) == len(m.NAMES) * len(m.monthly_expiries())


def test_the_rank_reads_the_session_before_entry_over_a_year():
    days = _days("2022-06-01", "2023-12-29")
    series = {d: 0.20 + 0.10 * (i / (len(days) - 1)) for i, d in enumerate(days)}
    assert m.iv_rank(series, cal.next_trading_day(date.fromisoformat(days[-1])).isoformat()) == 100.0
    low = {**series, days[-1]: min(series.values())}
    assert m.iv_rank(low, cal.next_trading_day(date.fromisoformat(days[-1])).isoformat()) == 0.0
    assert m.iv_rank({d: series[d] for d in days[-100:]}, days[-1]) is None  # under 200 readings
    assert m.iv_rank({d: 0.3 for d in days}, days[-1]) is None  # flat


def test_the_straddle_is_the_strike_nearest_the_forward_on_both_sides():
    legs = m.open_legs(Chain(_rows("2024-01-16", EXPIRY, 100.3, 0.30), "2024-01-16", EXPIRY))
    assert [(q["right"], q["strike"]) for q in legs] == [("C", 100.0), ("P", 100.0)]
    assert m.open_legs(None) == "no entry forward"


def test_a_flat_market_loses_the_decay_and_closes_at_21_days():
    entry = m.entry_day(EXPIRY)
    got = m.trade("AAPL", EXPIRY, entry, _chain_on(lambda s: 100.0), _days(entry, EXPIRY))
    assert got["exit_kind"] == "time" and got["net"] < 0
    left = (date.fromisoformat(EXPIRY) - date.fromisoformat(got["exit"])).days
    assert left <= 21 and left >= 18
    assert got["bp"] == got["debit"] > 0 and abs(got["delta"]) < 15
    assert got["fees"] > 0 and got["slippage"] > 0


def test_a_large_move_pays_the_straddle():
    entry = m.entry_day(EXPIRY)
    got = m.trade(
        "AAPL", EXPIRY, entry, _chain_on(lambda s: 100.0 if s <= entry else 125.0), _days(entry, EXPIRY)
    )
    assert got["net"] > 0 and got["realised_move"] > got["implied_move"]


def test_a_session_without_a_mark_waits_and_no_mark_at_all_settles():
    entry = m.entry_day(EXPIRY)
    days = _days(entry, EXPIRY)
    inside = [
        s for s in days if (date.fromisoformat(EXPIRY) - date.fromisoformat(s)).days <= 21 and s < EXPIRY
    ]
    waited = m.trade("AAPL", EXPIRY, entry, _chain_on(lambda s: 100.0, quiet={inside[0]}), days)
    assert waited["exit"] == inside[1] and waited["exit_kind"] == "time"
    settled = m.trade("AAPL", EXPIRY, entry, _chain_on(lambda s: 110.0, quiet=set(inside)), days)
    assert settled["exit_kind"] == "settled" and settled["exit"] == EXPIRY
    none = m.trade("AAPL", EXPIRY, entry, _chain_on(lambda s: 100.0, quiet={*inside, EXPIRY}), days)
    assert none == {"skip": "no exit mark and no expiry forward"}


def test_the_comparison_is_clustered_by_cycle():
    low = [_row("2020-01-02", 10.0 + i % 2, cycle=f"c{i % 30}") for i in range(120)]
    rest = [_row("2020-01-02", 0.0 + i % 2, cycle=f"c{i % 30}", rank=50.0) for i in range(120)]
    got = m.clustered_difference(low, rest)
    assert got["clusters"] == 30 and abs(got["difference"] - 0.10) < 1e-9 and got["t"] > 2
    assert m.clustered_difference(low, [])["t"] is None


def test_a_pass_needs_the_bars_and_the_comparison():
    syms = lambda i: ("AAPL", "KO", "SPY", "XOM")[i % 4]  # noqa: E731 -- both name-halves
    assert {m.robustness.name_half(s) for s in ("AAPL", "KO", "SPY", "XOM")} == {0, 1}
    good = _series(net=lambda i: 10.0 + (i % 3), sym=syms)
    poor = _series(net=lambda i: 1.0 + (i % 3), sym=syms, rank=60.0)
    won = m.result_doc({"low": good}, extra={"rest": poor})
    assert won["verdict"]["low"] == "pass", won["arms"]["low"]["why"]
    lost = m.result_doc({"low": poor}, extra={"rest": good})
    assert lost["arms"]["low"]["bars_verdict"] == "pass"
    assert lost["verdict"]["low"] == "fail" and "did not beat" in lost["arms"]["low"]["why"]
    thin = m.result_doc({"low": good}, extra={"rest": poor[:50]})
    assert thin["verdict"]["low"] == "no verdict"
    assert set(won["beside"]) >= {"rest", "base"}


def test_combine_fails_on_either_rule():
    assert m.combine("pass", "pass") == "pass"
    assert m.combine("fail", "pass") == m.combine("pass", "fail") == "fail"
    assert m.combine("no verdict", "pass") == m.combine("pass", "no verdict") == "no verdict"


def test_the_coverage_floor_drops_a_thin_name_year():
    quality = {"quotes": {"AAPL": {"2024": {"two_sided": 0.9, "strikes_per_chain": 30.0}}}}
    entries = [{"symbol": "AAPL", "entry": "2024-01-16"}, {"symbol": "AMD", "entry": "2024-01-16"}]
    kept, dropped = m.meets_floor(quality, entries)
    assert kept == entries[:1] and dropped == ["AMD 2024: no quotes"]


def _small_store(tmp_path):
    """Two names, a year and a half of monthly paths with a chain every session, and other expiries
    beside each one: many rows under few sessions, so a scan of the store costs far more than a seek."""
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
    reqs = [r for r in m.requests({}) if r["symbol"] in ("AAPL", "AMD") and r["expiration"] in expiries]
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
    (tmp_path / "path_requests.json").write_text(json.dumps({"requests": reqs}), encoding="utf-8")
    return Inputs(tmp_path / "path_requests.json"), db


def test_the_study_does_not_go_quiet(tmp_path):
    inputs, db = _small_store(tmp_path)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item171-stall") as rep:
                m.trades(inputs, conn, rep, quality=None, rate=lambda d: 0.01)
        finally:
            conn.close()
    guard.assert_quiet()


def test_the_whole_study_writes_a_result_the_queue_can_record(tmp_path):
    inputs, db = _small_store(tmp_path)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item171-e2e") as rep:
            got = m.trades(inputs, conn, rep, quality=None, rate=lambda d: 0.01)
            phases = {p["name"]: p for p in rep.doc["phases"]}
    finally:
        conn.close()
    assert phases["paths"]["done"] == phases["paths"]["total"] == len(inputs.keys)
    rows = [*got.model["low"], *got.extra["rest"]]
    assert rows and got.extra["skips"]["no IV rank"] > 0  # the first year only builds the readings
    assert all(r["rank"] < 20 for r in got.model["low"]) and all(r["rank"] >= 20 for r in got.extra["rest"])
    assert all(r["net"] < 0 for r in rows)  # a flat market at a fair price pays the decay and the costs
    doc = json.loads(json.dumps(m.result_doc(got.model, extra=got.extra), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["verdict"] == {"low": "no verdict"}


def test_a_split_inside_the_trade_is_skipped():
    assert m.split_inside("AAPL", "2020-07-20", "2020-09-18")  # the kit's calendar: 2020-08-31
    assert m.split_inside("TJX", "2018-09-17", "2018-11-16")  # beside the calendar
    assert not m.split_inside("AAPL", "2020-08-31", "2020-10-16")  # entered on the ex-date: already new
    assert not m.split_inside("KO", "2020-07-20", "2020-09-18")
    assert m.split_inside("KO", "2024-01-16", EXPIRY, known=[EXPIRY])


def test_the_run_skips_an_entry_that_spans_a_split(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path)
    spanned = "2024-02-16"
    monkeypatch.setitem(m.SPLITS_BESIDE_THE_CALENDAR, "AMD", (spanned,))
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item171-split") as rep:
            got = m.trades(inputs, conn, rep, quality=None, rate=lambda d: 0.01)
    finally:
        conn.close()
    rows = [*got.model["low"], *got.extra["rest"]]
    assert got.extra["skips"]["a split inside the trade"] >= 1
    assert not [r for r in rows if r["symbol"] == "AMD" and r["date"] < spanned <= r["cycle"]]
    assert [r for r in rows if r["symbol"] == "AAPL" and r["date"] < spanned <= r["cycle"]]
