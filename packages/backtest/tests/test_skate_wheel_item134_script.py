"""Item 134's script (skate_wheel_item134.py): invented bars and chains only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest
from cherrypick.core import bs, progress, studyresult
from cherrypick.core import calendar as cal
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "skate_wheel_item134", Path(__file__).resolve().parents[1] / "scripts" / "skate_wheel_item134.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)
    assert m.RULE["splits"] == [] and m.RULE["min_n"] == 100 and m.RULE["t_bar"] == 2.0
    assert m.RULE["coverage"] == {"max_skipped_share": 0.10} and "holm" not in m.RULE
    assert m.SPEC["account"] == 100_000.0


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
# Invented markets.


def _sessions(first: str, last: str) -> list[str]:
    d, end, out = date.fromisoformat(first), date.fromisoformat(last), []
    while d <= end:
        if cal.is_trading_day(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _bars(path: dict[str, float]) -> list[dict]:
    """Bars whose close follows `path` (a close from each date on), no split."""
    out, px = [], None
    for d in _sessions("2020-01-02", "2020-03-31"):
        px = path.get(d, px)
        out.append({"date": d, "high": px, "low": px, "close": px, "raw_close": px})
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
    return m.wheel_name("AAA", bars, divs or {}, cands, chain_for, lambda d: rate, **kw)


def test_the_put_is_cash_secured_on_the_names_account():
    assert m.put_lots(93.0) == 10 and m.put_lots(1001.0) == 0
    t = m.sell_leg("AAA", _chain("2020-01-03", "2020-01-17", 100.0), "put", 100.0 - 6.5)
    assert t["strike"] == 93.0 and t["lots"] == 10  # snapped at or below the band
    call = m.sell_leg("AAA", _chain("2020-01-03", "2020-01-17", 100.0), "call", 106.5, 0)
    assert call == {"skip": "under a lot"}


def test_a_put_assigned_becomes_shares_then_a_call_sells_them_away():
    # 100 -> 80 before the first expiry (put assigned at 93), 120 before the second (called away at 87).
    got = _run(_bars({"2020-01-02": 100.0, "2020-01-06": 80.0, "2020-01-21": 120.0}))
    ev = got["events"]
    assert ev["puts sold"] == 2 and ev["assigned"] == 1 and ev["calls sold"] == 1 and ev["called away"] == 1
    assert got["end_state"] == "cash" and got["skipped"] == []


def test_holding_shares_the_difference_is_the_call_alone():
    # Assigned on 01-17; a call from 01-17 to 01-31 expires worthless at a flat 80. The shares are on
    # both sides, so the weeks after the call's entry carry its credit alone, and no delta moves.
    # The price moves under the call's strike while it is open and a bill is paid: neither reaches the
    # difference, since the hold side owns the same shares.
    got = _run(
        _bars({"2020-01-02": 100.0, "2020-01-06": 80.0, "2020-01-24": 84.0}), cands=CANDS[:2], rate=0.05
    )
    assert got["events"]["calls sold"] == 1 and got["end_state"] == "shares"
    after = [v for w, v in got["rows"].items() if w > "2020-01-17"]
    t = m.sell_leg("AAA", _chain("2020-01-17", "2020-01-31", 80.0), "call", 80.0 + 6.5, 10)
    assert sum(v[0] for v in after) == pytest.approx(t["credit"], abs=1e-6)
    assert sum(v[1] for v in after) == pytest.approx(t["delta"] * 4.0, abs=1e-6)  # the call's delta alone


def test_in_cash_the_hold_side_takes_the_dividend():
    bars = _bars({"2020-01-02": 100.0})
    plain, paid = _run(bars, cands=CANDS[:1]), _run(bars, cands=CANDS[:1], divs={"2020-01-10": 0.5})
    assert _net(plain) - _net(paid) == pytest.approx(1000 * 0.5)  # ten lots' shares


def test_in_cash_the_wheel_earns_the_bill_on_the_hold_sides_shares_while_it_waits_too():
    bars = _bars({"2020-01-02": 100.0})
    a, b = _run(bars, cands=CANDS[:1]), _run(bars, cands=CANDS[:1], rate=0.05)
    days = (date.fromisoformat("2020-03-31") - date.fromisoformat("2020-01-03")).days
    assert _net(b) - _net(a) == pytest.approx(1000 * 100.0 * 0.05 * days / 365.0, rel=1e-6)


def test_in_cash_the_hold_side_takes_the_shares_move():
    # The price rises 10 after the put is sold and the put expires worthless: the wheel trails the
    # shares by the move less the put's credit.
    flat = _run(_bars({"2020-01-02": 100.0}), cands=CANDS[:1])
    up = _run(_bars({"2020-01-02": 100.0, "2020-01-06": 110.0}), cands=CANDS[:1])
    assert _net(flat) - _net(up) == pytest.approx(1000 * 10.0)


def test_a_leg_it_cannot_price_is_skipped_and_the_wheel_waits():
    bars = _bars({"2020-01-02": 100.0})

    def first_missing(c):
        return m.NOT_FETCHED if c["entry"] == "2020-01-03" else _chain(c["entry"], c["expiry"], 100.0)

    got = _run(bars, chain_for=first_missing)
    assert got["skipped"] == ["2020-01-03"] and got["why"] == {"put: not fetched": 1}
    assert got["events"]["puts sold"] == 2  # waited, then sold at the next candidates
    unlisted = _run(bars, chain_for=lambda c: None)
    assert unlisted["eligible"] == [] and unlisted["events"]["put: not listed"] == 3


def test_costs_scale_and_the_quarter_fill_costs_more():
    bars = _bars({"2020-01-02": 100.0})
    one = _run(bars)
    assert _net(_run(bars, mult=2.0)) < _net(one)
    assert _net(_run(bars, fill="quarter")) < _net(one)
    assert _run(bars, tight_only=True)["rows"] == one["rows"]  # the invented quotes pass the spread bar


def test_shares_across_a_split_are_counted_on_the_post_split_basis():
    # Assigned on 01-17 at a raw 80; a 2-for-1 split on 01-21 halves the raw close. The 1,000 raw shares
    # become 2,000, so the next call is on twenty lots, and the split itself moves nothing.
    bars = []
    for d in _sessions("2020-01-02", "2020-03-31"):
        rawp = 100.0 if d < "2020-01-06" else 80.0 if d < "2020-01-21" else 40.0
        post = rawp / 2.0 if d < "2020-01-21" else rawp
        bars.append({"date": d, "high": post, "low": post, "close": post, "raw_close": rawp})
    cands = [_cand("2020-01-03", "2020-01-17"), _cand("2020-01-31", "2020-02-14", 5.0)]
    seen = {}

    def chain_for(c):
        spot = {b["date"]: b["raw_close"] for b in bars}[c["entry"]]
        ch = _chain(c["entry"], c["expiry"], spot)
        seen[c["entry"]] = ch
        return ch

    got = _run(bars, cands=cands, chain_for=chain_for)
    assert got["events"]["assigned"] == 1 and got["events"]["calls sold"] == 1
    t = m.sell_leg("AAA", seen["2020-01-31"], "call", 40.0 + 0.65 * 5.0, 20)
    call_week = got["rows"][m.week_of("2020-01-31")]
    assert call_week[0] == pytest.approx(-(t["fees"] + t["slip"]), abs=1e-6)  # only its costs that week
    assert got["rows"][m.week_of("2020-01-21")][0] == pytest.approx(0.0, abs=1e-6)


def test_weekly_rows_sum_across_names_and_fill_quiet_weeks():
    a = {"rows": {"2020-01-10": [1.0, 2.0, 700.0, 1]}}
    b = {"rows": {"2020-01-10": [2.0, 0.0, 700.0, 1]}}
    rows = m.weekly_rows({"A": a, "B": b}, ["2020-01-10", "2020-01-17"])
    assert rows[0]["net"] == 3.0 and rows[0]["financed"] == 2.0 and rows[0]["bp"] == 200.0
    assert rows[0]["entries"] == 2 and rows[1]["net"] == 0.0 and rows[1]["rate"] == 0.0


def test_a_split_the_calendar_lacks_drops_the_name():
    class S:
        def __init__(self, d):
            self.ex_date = d

    # A 4-for-1 left in the post-split closes on 01-21, recorded by the store two days early.
    left = _bars({"2020-01-02": 100.0, "2020-01-21": 25.0})
    assert m.split_gap(left, [S("2020-01-17")]) == ["2020-01-17"]
    # The calendar took it out (no jump): nothing dropped. A split recorded far from the jump is
    # not that jump.
    assert m.split_gap(_bars({"2020-01-02": 100.0}), [S("2020-01-17")]) == []
    assert m.split_gap(left, [S("2020-03-02")]) == []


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
    bars = _bars({"2020-01-02": 100.0, "2020-01-06": 80.0, "2020-01-21": 120.0})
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
                "(symbol, session, expiration, strike, right, bid, ask) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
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
            with progress.Reporter("item134-stall") as rep:
                got = m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()
    assert set(got.extra["names"]) == {"AAA", "BBB", "CCC"}


def test_the_whole_study_writes_a_result_the_queue_can_record(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item134-e2e") as rep:
            got = m.trades(inputs, conn, rep)
            phase = {p["name"]: p for p in rep.doc["phases"]}["candidates"]
    finally:
        conn.close()
    doc = json.loads(json.dumps(m.result_doc(got.model, extra=got.extra), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["verdict"] == {m.ARM: "no verdict"}  # a few weeks, under 100
    assert phase["done"] == phase["total"] == 9
    assert doc["beside"]["events"]["called away"] == 3 and doc["skip_share"] == 0.0
    assert set(doc["beside"]["bars"]) == {s[0] for s in m.STRESSES}
