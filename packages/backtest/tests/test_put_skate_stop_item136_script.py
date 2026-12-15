"""Item 136's script (put_skate_stop_item136.py): invented bars and chains only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest
from cherrypick.core import bs, fees, progress, studyresult
from cherrypick.core import calendar as cal
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "put_skate_stop_item136", Path(__file__).resolve().parents[1] / "scripts" / "put_skate_stop_item136.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)
    assert m.RULE["splits"] == [] and m.RULE["min_n"] == 100 and m.RULE["t_bar"] == 2.0
    assert m.RULE["coverage"] == {"max_skipped_share": 0.10} and "holm" not in m.RULE
    assert m.SPEC["account"] == 100_000.0 and m.SPEC["gap"] == 0.05


def test_the_result_is_one_the_queue_can_record():
    rows = [
        {"date": f"2024-01-{d:02d}", "net": 1.0, "bp": 100.0, "days": 1, "rate": 0.0, "financed": 0.0}
        for d in range(2, 9)
    ]
    doc = json.loads(json.dumps(m.result_doc({m.ARM: rows}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


# ------------------------------------------------------------------------------------------------
# Invented markets: a close (and an open) from each date on.


def _sessions(first: str, last: str) -> list[str]:
    d, end, out = date.fromisoformat(first), date.fromisoformat(last), []
    while d <= end:
        if cal.is_trading_day(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _bars(path: dict[str, float], opens: dict[str, float] | None = None) -> list[dict]:
    """Bars whose close follows `path`; each open is the prior close unless `opens` names it."""
    out, px, last = [], None, None
    for d in _sessions("2020-01-02", "2020-03-31"):
        px = path.get(d, px)
        op = (opens or {}).get(d, last if last is not None else px)
        out.append({"date": d, "high": px, "low": px, "close": px, "raw_close": px, "raw_open": op})
        last = px
    return out


def _chain(session: str, expiry: str, spot: float) -> Chain:
    t = max((date.fromisoformat(expiry) - date.fromisoformat(session)).days, 1) / 365.0
    rows = [
        (float(k), r, round(max(px - 0.02, 0.01), 2), round(px + 0.02, 2))
        for k in range(20, 151)
        for r in ("C", "P")
        for px in [bs.price(spot, k, t, 0.3, r, 0.0)]
    ]
    return Chain(rows, session, expiry)


def _cand(entry: str, expiry: str, rng: float = 10.0) -> dict:
    return {"symbol": "AAA", "entry": entry, "expiry": expiry, "days": 14, "haircut": 0.65, "range": rng}


CANDS = [
    _cand("2020-01-03", "2020-01-17"),
    _cand("2020-01-17", "2020-01-31"),
    _cand("2020-01-31", "2020-02-14"),
]


def _net(got: dict) -> float:
    return sum(v[0] for v in got["rows"].values())


def _run(bars, cands=CANDS, chain_for=None, rate=0.0, divs=None, **kw):
    spot = {b["date"]: b["raw_close"] for b in bars}
    chain_for = chain_for or (lambda c: _chain(c["entry"], c["expiry"], spot[c["entry"]]))
    return m.run_name("AAA", bars, divs or {}, cands, chain_for, lambda d: rate, **kw)


def _put(spot: float = 100.0) -> dict:
    return m.sell_leg("AAA", _chain("2020-01-03", "2020-01-17", spot), "put", spot - 6.5)


def test_the_put_is_cash_secured_and_its_break_even_is_strike_less_credit():
    t = _put()
    assert t["strike"] == 93.0 and t["lots"] == 10
    assert m.break_even(t) == pytest.approx(93.0 - t["credit"] / 1000.0)


def test_a_flat_market_keeps_the_premium_less_costs():
    got = _run(_bars({"2020-01-02": 100.0}), cands=CANDS[:1])
    t = _put()
    assert got["events"]["puts sold"] == 1 and "stopped" not in got["events"]
    assert _net(got) == pytest.approx(t["credit"] - t["fees"] - t["slip"], abs=1e-6)


def test_a_close_through_break_even_stops_the_put_and_takes_no_shares():
    # Drifts to 85 on 01-08 with a normal open: bought back that close, back in cash.
    bars = _bars({"2020-01-02": 100.0, "2020-01-08": 85.0}, opens={"2020-01-08": 99.0})
    got = _run(bars, cands=CANDS[:1])
    assert got["events"]["stopped"] == 1 and "assigned" not in got["events"] and got["end_state"] == "cash"
    t = _put()
    value = m.leg_value(t, 85.0, t["f0"] / 100.0, "2020-01-08", "2020-01-17")
    assert _net(got) == pytest.approx(
        t["credit"] - value - t["fees"] - 2 * t["slip"] - t["close_fees"], abs=1e-6
    )


def test_a_gap_five_percent_under_break_even_holds_into_shares_then_calls_at_cost():
    # Opens at 80 on 01-08 (more than 5% under break-even): held, assigned at 93 on 01-17, the
    # shares then carry a call struck at the cost even though the band sits below it.
    bars = _bars({"2020-01-02": 100.0, "2020-01-08": 80.0}, opens={"2020-01-08": 80.0})
    seen = {}

    def chain_for(c):
        seen[c["entry"]] = _chain(c["entry"], c["expiry"], {"2020-01-03": 100.0}.get(c["entry"], 80.0))
        return seen[c["entry"]]

    got = _run(bars, cands=CANDS[:2], chain_for=chain_for)
    ev = got["events"]
    assert ev["gapped: held"] == 1 and ev["assigned"] == 1 and "stopped" not in ev
    assert ev["calls sold"] == 1 and got["end_state"] == "shares"
    t = _put()
    assert m.break_even(t) > 80.0 + 6.5  # the cost sits above the band
    assert got["sold"][1] == ("2020-01-17", "call", 93.0, 10)  # the first strike at or above the cost


def test_in_the_money_at_expiry_without_a_gap_settles_in_cash():
    # Ends at 92.8: under the 93 strike, above the 92.7 break-even, no gap. No stop, no shares.
    bars = _bars({"2020-01-02": 100.0, "2020-01-08": 92.8})
    got = _run(bars, cands=CANDS[:1])
    ev = got["events"]
    assert ev["settled in cash in the money"] == 1 and "assigned" not in ev and "stopped" not in ev
    assert got["end_state"] == "cash"


def test_a_gap_under_five_percent_still_stops():
    # Opens at 89, under break-even (92.7) but less than 5% under it: stopped at the close.
    bars = _bars({"2020-01-02": 100.0, "2020-01-08": 89.0}, opens={"2020-01-08": 89.0})
    t = _put()
    assert m.break_even(t) * 0.95 < 89.0 < m.break_even(t)
    got = _run(bars, cands=CANDS[:1])
    assert got["events"]["stopped"] == 1 and "gapped: held" not in got["events"]


def test_called_away_returns_to_puts_and_pays_the_share_sale():
    bars = _bars({"2020-01-02": 100.0, "2020-01-08": 80.0, "2020-01-21": 120.0}, opens={"2020-01-08": 80.0})
    got = _run(bars)
    ev = got["events"]
    assert ev["assigned"] == 1 and ev["called away"] == 1 and ev["puts sold"] == 2
    assert got["end_state"] == "cash"


def test_the_shares_move_and_dividends_are_in_the_net_while_held():
    path = {"2020-01-02": 100.0, "2020-01-08": 80.0}
    base = _run(_bars(path, opens={"2020-01-08": 80.0}), cands=CANDS[:1])
    paid = _run(_bars(path, opens={"2020-01-08": 80.0}), cands=CANDS[:1], divs={"2020-02-03": 0.5})
    up = _run(_bars({**path, "2020-02-03": 82.0}, opens={"2020-01-08": 80.0}), cands=CANDS[:1])
    assert base["end_state"] == "shares"
    assert _net(paid) - _net(base) == pytest.approx(1000 * 0.5)
    assert _net(up) - _net(base) == pytest.approx(1000 * 2.0)


def test_held_mode_never_stops_and_never_takes_shares():
    bars = _bars({"2020-01-02": 100.0, "2020-01-08": 80.0}, opens={"2020-01-08": 80.0})
    got = _run(bars, cands=CANDS[:1], mode="held")
    t = _put()
    assert "stopped" not in got["events"] and got["end_state"] == "cash"
    assert got["events"]["settled in cash in the money"] == 1
    owed = 1000 * (93.0 - 80.0)
    assert _net(got) == pytest.approx(
        t["credit"] - owed - t["fees"] - t["slip"] - fees.ic_expire_fee(1), abs=1e-6
    )


def test_the_stop_vol_stress_buys_back_dearer():
    bars = _bars({"2020-01-02": 100.0, "2020-01-08": 85.0}, opens={"2020-01-08": 99.0})
    assert _net(_run(bars, cands=CANDS[:1], stop_vol=1.5)) < _net(_run(bars, cands=CANDS[:1]))


def test_the_bill_is_on_the_account_and_in_financed():
    bars = _bars({"2020-01-02": 100.0})
    got = _run(bars, cands=CANDS[:1], rate=0.05)
    bill = sum(v[4] for v in got["rows"].values())
    days = (date.fromisoformat("2020-03-31") - date.fromisoformat("2020-01-03")).days
    assert bill == pytest.approx(100_000 * 0.05 * days / 365.0)
    assert sum(v[1] for v in got["rows"].values()) == pytest.approx(bill)  # a flat price moves no delta


def test_a_leg_it_cannot_price_is_skipped_and_waits():
    bars = _bars({"2020-01-02": 100.0})

    def first_missing(c):
        return m.NOT_FETCHED if c["entry"] == "2020-01-03" else _chain(c["entry"], c["expiry"], 100.0)

    got = _run(bars, chain_for=first_missing)
    assert got["skipped"] == ["2020-01-03"] and got["why"] == {"put: not fetched": 1}
    assert got["events"]["puts sold"] == 2


def test_weekly_rows_carry_the_bill_as_a_rate():
    a = {"rows": {"2020-01-10": [1.0, 2.0, 700_000.0, 1, 10.0]}}
    rows = m.weekly_rows({"A": a}, ["2020-01-10", "2020-01-17"])
    assert rows[0]["bp"] == 100_000.0 and rows[0]["rate"] == pytest.approx(10.0 * 365 / 700_000.0)
    assert rows[1]["net"] == 0.0 and rows[1]["bp"] == 1.0


def test_a_split_the_calendar_lacks_drops_the_name():
    class S:
        def __init__(self, d):
            self.ex_date = d

    left = _bars({"2020-01-02": 100.0, "2020-01-21": 25.0})
    assert m.split_gap(left, [S("2020-01-17")]) == ["2020-01-17"]
    assert m.split_gap(_bars({"2020-01-02": 100.0}), [S("2020-01-17")]) == []


# ------------------------------------------------------------------------------------------------
# The study end to end on a small store.


def _small_store(tmp_path, monkeypatch):
    """Many rows under few sessions, so a scan of the store costs far more than a seek: write them to a
    SQLite file under `tmp_path` and return `(inputs, path_to_the_file)`. Do not open the file here: the
    test opens it under the guard, and a connection opened before the guard counts nothing."""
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
    bars = _bars({"2020-01-02": 100.0, "2020-01-08": 80.0, "2020-01-21": 120.0}, opens={"2020-01-08": 80.0})
    spot = {b["date"]: b["raw_close"] for b in bars}
    names, reqs = {}, []
    for sym in ("AAA", "BBB", "CCC"):
        cands = [{**x, "symbol": sym} for x in CANDS]
        for cd in cands:
            ch = _chain(cd["entry"], cd["expiry"], spot[cd["entry"]])
            rows = [
                (
                    sym,
                    cd["entry"],
                    cd["expiry"],
                    q["strike"],
                    "CALL" if r == "C" else "PUT",
                    q["bid"],
                    q["ask"],
                )
                for r in ("C", "P")
                for q in ch.by[r].values()
            ]
            for x in range(30):  # other expiries on the same session: a scan reads them, a seek skips
                rows += [
                    (sym, cd["entry"], f"2027-{x // 28 + 1:02d}-{x % 28 + 1:02d}", float(k), r, 1.0, 1.1)
                    for k in range(20, 151)
                    for r in ("CALL", "PUT")
                ]
            c.executemany(
                "INSERT OR IGNORE INTO eod_chain_quotes "
                "(symbol, session, expiration, strike, right, bid, ask) VALUES (?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
            c.execute(
                "INSERT INTO eod_chain_paths VALUES (?, ?, ?, ?, 'complete', 1, 262, NULL, 0)",
                (sym, cd["expiry"], cd["entry"], cd["entry"]),
            )
            reqs.append(
                {"symbol": sym, "expiration": cd["expiry"], "start": cd["entry"], "through": cd["entry"]}
            )
        names[sym] = {
            "bars": bars,
            "dividends": {},
            "candidates": cands,
            "unread_years": [],
            "skipped_sessions": {},
        }
    c.commit()
    c.close()
    (tmp_path / "path_requests.json").write_text(json.dumps({"requests": reqs}), encoding="utf-8")
    plan = {"universe": {"names": list(names), "left_out": {}}, "dropped": {}, "names": names}
    (tmp_path / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    monkeypatch.setattr(m, "rate_source", lambda: lambda d: 0.01)
    return Inputs(tmp_path / "path_requests.json"), db


def test_the_study_does_not_go_quiet(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item136-stall") as rep:
                got = m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()
    assert set(got.extra["names"]) == {"AAA", "BBB", "CCC"}


def test_the_whole_study_writes_a_result_the_queue_can_record(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item136-e2e") as rep:
            got = m.trades(inputs, conn, rep)
            phase = {p["name"]: p for p in rep.doc["phases"]}["candidates"]
    finally:
        conn.close()
    doc = json.loads(json.dumps(m.result_doc(got.model, extra=got.extra), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["verdict"] == {m.ARM: "no verdict"}  # a few weeks, under 100
    assert phase["done"] == phase["total"] == 9
    assert doc["beside"]["events"]["gapped: held"] == 3 and doc["beside"]["events"]["called away"] == 3
    expected = {s[0] for s in m.STRESSES} | {"shares held", f"{m.ARM} less put held"}
    assert set(doc["beside"]["bars"]) == expected and doc["skip_share"] == 0.0
