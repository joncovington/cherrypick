"""Item 176's script (monthly_time_spreads_item176.py): invented chains only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import date
from pathlib import Path

import pytest
from cherrypick.core import bs, progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import checks
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "monthly_time_spreads_item176",
    Path(__file__).resolve().parents[1] / "scripts" / "monthly_time_spreads_item176.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

STRIKES = [float(k) for k in range(60, 141)]  # 60 to 140 by 1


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


def _paths(spec: dict):
    """`chains(symbol, expiry)` over invented paths: {expiry: {session: (fwd, vol)}}."""

    def chains(symbol, expiry):
        days = spec[expiry]
        return sorted(days), lambda s: _chain(s, expiry, *days[s]) if s in days else m.NOT_FETCHED

    return chains


C = {"symbol": "AAA", "expiry": "2024-02-16", "back": "2024-03-15", "entry": "2024-01-02",
     "t21": "2024-01-26", "last": "2024-02-16"}  # fmt: skip
DAYS = ("2024-01-02", "2024-01-10", "2024-01-26", "2024-02-05", "2024-02-16")


C = {"symbol": "SPY", "expiry": "2024-02-16", "back": "2024-03-15", "entry": "2024-01-02",
     "day30": "2024-02-01", "last": "2024-02-15"}  # fmt: skip
DAYS = ("2024-01-02", "2024-01-10", "2024-01-26", "2024-02-01", "2024-02-05", "2024-02-15", "2024-02-16")


def _moves(moves=None, vol=0.30):
    """Both expiries at forward 100 every day, `moves` {session: forward} applied to both."""
    moves = moves or {}
    return {e: {d: (moves.get(d, 100.0), vol) for d in DAYS} for e in ("2024-02-16", "2024-03-15")}


FALL = {d: 80.0 for d in DAYS[1:]}
#: Far enough from the strike that the calendar never reaches its target, near enough not to lose half.
DRIFT = {d: 107.0 for d in DAYS[1:]}


def _row(d, net=1.0, bp=100.0):
    return {"date": d, "net": net, "bp": bp, "days": 1, "rate": 0.0, "financed": 0.0}


def _months(n, net):
    return [_row(f"{2016 + i // 12}-{i % 12 + 1:02d}-02", net(i)) for i in range(n)]


def test_the_declared_rules_are_complete():
    kit_rule.check_rule(m.RULE)
    kit_rule.check_rule(m.EXIT_RULE)


def test_the_result_is_one_the_queue_can_record():
    rows = [_row(f"2024-01-{d:02d}") for d in range(2, 9)]
    doc = json.loads(json.dumps(m.result_doc({a: rows for a in m.ARMS}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert set(doc["verdict"]) == set(m.ARMS)


def test_holm_reads_the_three_shapes_and_not_the_exits():
    rows = _months(130, lambda i: 5.0 + (i % 7) - 3)
    doc = m.result_doc({a: rows for a in m.ARMS})
    assert all("holm" in doc["arms"][s] for s in m.SHAPES)
    assert not any("holm" in doc["arms"][a] for a in m.PAIRED)
    assert set(doc["verdict"].values()) == {"pass"}


def test_too_many_unpriced_entries_is_no_verdict():
    rows = _months(130, lambda i: 5.0 + (i % 7) - 3)
    dates = [r["date"] for r in rows]
    cov = {a: {"eligible": dates, "skipped": dates[:20] if a == "calendar" else []} for a in m.ARMS}
    doc = m.result_doc({a: rows for a in m.ARMS}, {"coverage": cov})
    assert doc["verdict"]["calendar"] == "no verdict" and doc["verdict"]["put_diagonal"] == "pass"


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


def test_the_calendar():
    plan = m.plan_entries(["SPY"], date(2024, 6, 1))
    c = {e["expiry"]: e for e in plan["entries"]}["2024-02-16"]
    assert c == C
    assert min(e["entry"] for e in plan["entries"]) >= "2016-01-04"
    assert {
        (r["expiration"], r["start"], r["through"]) for r in plan["requests"] if r["start"] == C["entry"]
    } == {
        ("2024-02-16", "2024-01-02", "2024-02-15"),
        ("2024-03-15", "2024-01-02", "2024-02-15"),
    }


def test_a_cycle_not_finished_is_not_planned():
    got = {e["expiry"] for e in m.plan_entries(["SPY"], date(2024, 2, 15))["entries"]}
    assert "2024-02-16" not in got and "2024-01-19" in got


def test_a_good_friday_expiry_closes_the_session_before_its_last():
    # The April 2019 monthly fell on Good Friday: last session Thursday, so the close is Wednesday.
    assert m.before("2019-04-19") == "2019-04-17"


def test_the_three_shapes_are_debits_of_their_declared_legs():
    f, b = _chain("2024-01-02", "2024-02-16", 100.0), _chain("2024-01-02", "2024-03-15", 100.0)
    cal_ = m.open_shape("calendar", f, b)
    assert [(lg["right"], lg["strike"], lg["qty"], lg["where"]) for lg in cal_] == [
        ("C", 100.0, -1, "front"),
        ("C", 100.0, 1, "back"),
    ]
    for shape, right, side in (("call_diagonal", "C", 1), ("put_diagonal", "P", -1)):
        short, long = m.open_shape(shape, f, b)
        assert (short["right"], short["qty"], short["where"]) == (right, -1, "front")
        assert (long["right"], long["qty"], long["where"], long["strike"]) == (right, 1, "back", 100.0)
        assert (short["strike"] - 100.0) * side > 0
        assert abs(abs(f.delta(short["q0"])) - 0.30) < 0.05
        assert m.value([short, long]) > 0


def test_hold_closes_the_session_before_expiry_and_day30_at_thirty_days():
    cal_ = m.run_entry(C, _paths(_moves(DRIFT)))["calendar"]
    assert {e: (cal_[e]["exit"], cal_[e]["why"]) for e in m.EXITS} == {
        "hold": ("2024-02-15", "before expiry"),
        "half": ("2024-02-15", "before expiry"),
        "day30": ("2024-02-01", "30 days held"),
        "rules": ("2024-02-01", "30 days held"),
    }


def test_a_loss_of_half_the_debit_closes_half_and_rules_alone():
    cal_ = m.run_entry(C, _paths(_moves(FALL)))["calendar"]
    assert {e: cal_[e]["exit"] for e in m.EXITS} == {
        "hold": "2024-02-15",
        "half": "2024-01-10",
        "day30": "2024-02-01",
        "rules": "2024-01-10",
    }
    assert cal_["half"]["why"] == "half the debit"
    assert cal_["half"]["gross"] <= -0.5 * cal_["half"]["bp"]


@pytest.mark.parametrize(
    "values, half, hold",
    [
        ([100.0, 51.0, 50.0, 60.0], ("half the debit", 2), ("before expiry", 3)),
        ([100.0, 124.0, 125.0, 90.0], ("target", 2), ("target", 2)),
    ],
)
def test_the_stop_is_half_the_debit_and_the_target_a_quarter(monkeypatch, values, half, hold):
    days = ["2024-01-08", "2024-01-09", "2024-01-10", C["last"]]
    marks = iter(values)
    monkeypatch.setattr(m, "remark", lambda legs, ons, s: None)
    monkeypatch.setattr(m, "value", lambda legs: next(marks))
    got = m.walk([], days, {}, C, 100.0)
    assert (got["half"][1], got["half"][0]) == (half[0], days[half[1]])
    assert (got["hold"][1], got["hold"][0]) == (hold[0], days[hold[1]])


def test_every_exit_takes_the_same_target():
    cal_ = m.run_entry(C, _paths(_moves()))["calendar"]
    first = cal_["hold"]
    assert first["why"] == "target" and first["gross"] >= 0.25 * first["bp"]
    assert cal_["half"]["exit"] == first["exit"]


def test_the_put_diagonal_loses_on_a_rise_and_carries_short_delta():
    got = m.run_entry(C, _paths(_moves({d: 110.0 for d in DAYS[1:]})))
    assert got["put_diagonal"]["hold"]["delta"] < 0 < got["call_diagonal"]["hold"]["delta"]
    assert got["put_diagonal"]["hold"]["gross"] < 0


def test_an_unpriced_entry_is_a_skip():
    assert m.run_entry(C, lambda s, e: ([], lambda d: m.NOT_FETCHED)) == {"skip": m.NOT_FETCHED}


def _named(symbol, net, bp, days, rate=0.05):
    return {"entry": "2024-01-02", "cycle": "2024-02-16", "symbol": symbol, "net": net, "bp": bp,
            "days": days, "rate": rate, "financed": 2.0, "why": "target"}  # fmt: skip


def test_a_month_row_charges_the_sum_of_its_trades_bills():
    rs = [_named("SPY", 30.0, 200.0, 10), _named("QQQ", -50.0, 300.0, 40)]
    (row,) = m.month_rows(rs)
    assert (row["net"], row["bp"], row["financed"], row["names"]) == (-20.0, 500.0, 4.0, 2)
    want = sum(checks.bill_on(r["bp"], r["rate"], r["days"]) for r in rs)
    assert checks.bill_on(row["bp"], row["rate"], row["days"]) == pytest.approx(want)


def test_a_paired_row_is_the_exit_less_hold_with_the_bill_it_gives_back():
    a, h = _named("SPY", 30.0, 200.0, 10), _named("SPY", -50.0, 200.0, 40)
    p = m.paired(a, h)
    assert (p["net"], p["bp"], p["days"], p["financed"]) == (80.0, 200.0, -30, 0.0)
    # Pooled over a month, the charge is the exits' bills less hold's: money freed early counts for it.
    (row,) = m.month_rows([p, m.paired(_named("QQQ", 5.0, 300.0, 40), _named("QQQ", 5.0, 300.0, 40))])
    want = checks.bill_on(200.0, 0.05, 10) - checks.bill_on(200.0, 0.05, 40)
    assert checks.bill_on(row["bp"], row["rate"], row["days"]) == pytest.approx(want)


def test_cuts_split_by_name_era_and_debit():
    rows = [{**_named("SPY", 10.0, 400.0, 5), "entry": "2019-05-01"}, _named("QQQ", -4.0, 900.0, 5)]
    got = m.cuts(rows)
    assert (got["all"]["n"], got["by_name"]["SPY"]["net"], got["by_name"]["IWM"]["n"]) == (2, 10.0, 0)
    assert (got["before_era"]["net"], got["from_era"]["net"], got["small_debit"]["n"]) == (10.0, -4.0, 1)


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
    plan = m.plan_entries(["SPY", "QQQ"], date(2024, 6, 1))
    entries = [e for e in plan["entries"] if e["entry"] >= "2024-01-01"]
    reqs = [r for r in plan["requests"] if r["start"] >= "2024-01-01"]
    for r in reqs:
        for s in sorted(
            {
                r["start"],
                r["through"],
                *(d for d in ("2024-01-10", "2024-02-01") if r["start"] < d < r["through"]),
            }
        ):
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
    return Inputs(tmp_path / "path_requests.json"), db


def test_the_study_does_not_go_quiet(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item176-stall") as rep:
                m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()


def test_the_whole_study_writes_a_result_the_queue_can_record(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item176-e2e") as rep:
            got = m.trades(inputs, conn, rep)
            phase = {p["name"]: p for p in rep.doc["phases"]}["entries"]
    finally:
        conn.close()
    doc = json.loads(json.dumps(m.result_doc(got.model, extra=got.extra), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["verdict"] == {a: "no verdict" for a in m.ARMS}
    assert phase["done"] == phase["total"] > 0
    assert got.model["calendar"] and all(r["names"] == 2 for r in got.model["calendar"])
    assert set(doc["per_exit"]) == {f"{s}@{e}" for s in m.SHAPES for e in m.EXITS}
    assert set(doc["stressed"]) == {f"{s}@{w}" for s in m.SHAPES for w, _ in m.STRESSES}
