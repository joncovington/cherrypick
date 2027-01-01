"""Item 177's script (time_spread_roll_vs_close_item177.py): invented chains only, the store never read."""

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
    "time_spread_roll_vs_close_item177",
    Path(__file__).resolve().parents[1] / "scripts" / "time_spread_roll_vs_close_item177.py",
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


E1, E2, LONG, LATER = "2024-02-16", "2024-03-15", "2024-06-21", "2024-09-20"
C = {"symbol": "SPY", "expiry": E1, "next": E2, "long": LONG, "fresh_long": LONG,
     "entry": "2024-01-02", "decide": "2024-02-01", "end": "2024-03-04"}  # fmt: skip
DAYS = ("2024-01-02", "2024-01-10", "2024-02-01", "2024-02-14", "2024-03-04")


def _moves(moves=None, vol=0.30, drop=()):
    """Every expiry at forward 100 every day, `moves` {session: forward} applied to all."""
    moves = moves or {}
    return {
        e: {d: (moves.get(d, 100.0), vol) for d in DAYS if (e, d) not in drop} for e in (E1, E2, LONG, LATER)
    }


def _run(moves=None, **kw):
    return m.run_entry(C, _paths(_moves(moves, **kw)))


def _row(d, net=1.0, bp=100.0):
    return {"date": d, "net": net, "bp": bp, "days": 1, "rate": 0.0, "financed": 0.0}


def _months(n, net):
    return [_row(f"{2016 + i // 12}-{i % 12 + 1:02d}-02", net(i)) for i in range(n)]


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    rows = [_row(f"2024-01-{d:02d}") for d in range(2, 9)]
    doc = json.loads(json.dumps(m.result_doc({a: rows for a in m.ARMS}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert set(doc["verdict"]) == set(m.ARMS)


def test_every_shape_is_read_under_holm_and_on_its_delta():
    rows = [{**r, "financed": 50.0} for r in _months(100, lambda i: 5.0 + (i % 7) - 3)]
    doc = m.result_doc({a: rows for a in m.ARMS})
    assert all("holm" in doc["arms"][s] for s in m.SHAPES)
    assert set(doc["verdict"].values()) == {"fail"}  # the drift alone would have made it


def test_too_many_unpriced_rolls_is_no_verdict():
    rows = _months(100, lambda i: 5.0 + (i % 7) - 3)
    dates = [r["date"] for r in rows]
    cov = {a: {"eligible": dates, "skipped": dates[:20] if a == "calendar" else []} for a in m.ARMS}
    doc = m.result_doc({a: rows for a in m.ARMS}, {"coverage": cov})
    assert doc["verdict"]["calendar"] == "no verdict" and doc["verdict"]["put_diagonal"] == "pass"


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


def test_the_plan():
    plan = m.plan_entries(["SPY"], date(2024, 7, 1))
    by = {e["expiry"]: e for e in plan["entries"]}
    assert by[E1] == C
    assert by[E2]["fresh_long"] == LATER  # April's own long: July and August are not quarterly
    assert min(by.values(), key=lambda e: e["entry"])["entry"] >= "2016-01-04"
    got = {(r["expiration"], r["start"], r["through"]) for r in plan["requests"]}
    assert {(E1, "2024-01-02", "2024-02-01"), (E2, "2024-02-01", "2024-03-04"),
            (LONG, "2024-01-02", "2024-03-04")} <= got  # fmt: skip


def test_every_planned_roll_has_the_days_the_rule_asks_for():
    assert (m.SPEC["min_credit"], m.SPEC["min_long_days"]) == (0.10, 45)
    for e in m.plan_entries(["SPY"], date(2026, 12, 1))["entries"]:
        d = {k: date.fromisoformat(e[k]) for k in ("expiry", "next", "long", "decide", "end")}
        assert (d["long"] - d["next"]).days >= m.SPEC["min_long_days"]
        assert (d["next"] - d["expiry"]).days >= 27  # 27 only when Good Friday moves the next monthly
        assert d["decide"] < d["expiry"] and d["end"] < d["next"]


def test_a_cycle_not_finished_is_not_planned():
    got = {e["expiry"] for e in m.plan_entries(["SPY"], date(2024, 3, 4))["entries"]}
    assert E1 not in got and "2024-01-19" in got


def test_the_three_shapes_are_debits_of_their_declared_legs():
    f, b = _chain("2024-01-02", E1, 100.0), _chain("2024-01-02", LONG, 100.0)
    got = {
        s: [(x["right"], x["strike"], x["qty"], x["where"]) for x in m.open_shape(s, f, b)] for s in m.SHAPES
    }
    assert got["calendar"] == [("C", 100.0, -1, "short"), ("C", 100.0, 1, "long")]
    for shape, right, side in (("call_diagonal", "C", 1), ("put_diagonal", "P", -1)):
        short, long = got[shape]
        assert long == (right, 100.0, 1, "long") and (short[1] - 100.0) * side > 0


def test_the_roll_is_the_close_plus_the_new_position():
    """The whole rolled trade less the whole closed trade, leg by leg, is the row judged."""
    got = _run({"2024-02-14": 101.0, "2024-03-04": 102.0})["calendar"]["roll"]

    def mid(s, e, fwd):
        return m._mid(_chain(s, e, fwd).by["C"][100.0])

    d, end = "2024-02-01", "2024-03-04"
    entry = mid("2024-01-02", LONG, 100.0) - mid("2024-01-02", E1, 100.0)
    closed = mid(d, LONG, 100.0) - mid(d, E1, 100.0) - entry
    rolled = mid(d, E2, 100.0) - mid(d, E1, 100.0) + mid(end, LONG, 102.0) - mid(end, E2, 102.0) - entry
    assert got["gross"] == pytest.approx(100.0 * (rolled - closed))
    assert got["bp"] == pytest.approx(100.0 * (mid(d, LONG, 100.0) - mid(d, E2, 100.0)))
    assert (got["exit"], got["why"], got["days"]) == (end, "held to the end", 32)
    assert (got["fwd0"], got["fwd1"]) == pytest.approx((100.0, 102.0), abs=0.05)


def test_the_roll_pays_its_own_legs_less_the_longs_close_it_put_off():
    got = _run({"2024-02-14": 101.0, "2024-03-04": 102.0})["calendar"]["roll"]

    def at(s, e, fwd, qty):
        return [m.leg(_chain(s, e, fwd).by["C"][100.0], "C", qty, "x")]

    d, end = "2024-02-01", "2024-03-04"
    opens = m.costs("SPY", at(d, E2, 100.0, -1), "q0", False)
    both = m.costs("SPY", at(end, E2, 102.0, -1) + at(end, LONG, 102.0, 1), "q", True)
    old_way = m.costs("SPY", at(d, E1, 100.0, -1) + at(d, LONG, 100.0, 1), "q", True)
    buy_back = m.costs("SPY", at(d, E1, 100.0, -1), "q", True)
    assert old_way > buy_back
    assert got["cost"] == pytest.approx(opens + both - (old_way - buy_back))


@pytest.mark.parametrize("worst, why", [(50.0, "half the capital"), (50.1, "held to the end")])
def test_the_stop_is_half_the_capital(monkeypatch, worst, why):
    monkeypatch.setattr(m, "remark", lambda legs, ons, s: legs.append(s))
    monkeypatch.setattr(m, "value", lambda legs: worst if legs[-1] == "2024-01-10" else 100.0)
    assert m.hold([], ["2024-01-09", "2024-01-10", "2024-02-01"], {}, "2024-02-01", 100.0)[1] == why


def test_a_refused_roll_is_a_rule_skip_and_not_unpriced(monkeypatch):
    monkeypatch.setitem(m.SPEC, "min_credit", 99.0)
    assert _run()["calendar"] == {"rule_skip": "credit under the floor"}


def test_the_delta_is_the_rolled_positions_own():
    got = _run({"2024-02-01": 103.0, "2024-02-14": 103.0, "2024-03-04": 103.0})["call_diagonal"]["roll"]
    nxt, lng = _chain("2024-02-01", E2, 103.0), _chain("2024-02-01", LONG, 103.0)
    k = m.open_shape("call_diagonal", _chain("2024-01-02", E1, 100.0), _chain("2024-01-02", LONG, 100.0))[0]
    want = 100.0 * (lng.delta(lng.by["C"][100.0]) - nxt.delta(nxt.by["C"][k["strike"]]))
    assert got["delta"] == pytest.approx(want)


def test_a_trade_down_half_its_debit_is_stopped_and_never_rolled():
    got = _run({d: 70.0 for d in DAYS[1:]})
    assert got["calendar"] == {"rule_skip": "stopped before the decision"}


def test_a_rolled_trade_down_half_its_value_closes_there():
    got = _run({"2024-02-14": 70.0, "2024-03-04": 100.0})["calendar"]["roll"]
    assert (got["exit"], got["why"]) == ("2024-02-14", "half the capital")


def _refuse(shape, new_mid, debit, strike=105.0, right="C", last=1.0):
    old, lng = {"right": right, "strike": strike, "last": last}, {"strike": 100.0}
    return m.refused(shape, lng, old, new_mid, debit)


def test_manages_conditions_on_the_roll():
    assert _refuse("calendar", 1.09, 300.0) == "credit under the floor"
    assert _refuse("calendar", 1.11, 300.0) is None
    # Long at 100, paid 7.00, a credit of 1.00: breakeven 106, and the short is at 105.
    assert _refuse("call_diagonal", 2.0, 700.0) == "short inside the breakeven"
    assert _refuse("call_diagonal", 2.0, 590.0) is None
    assert _refuse("put_diagonal", 2.0, 700.0, strike=95.0, right="P") == "short inside the breakeven"
    assert _refuse("put_diagonal", 2.0, 590.0, strike=95.0, right="P") is None
    assert _refuse("calendar", 2.0, 700.0, strike=100.0) is None  # exempt: the long meets it


def test_an_unpriced_entry_or_roll_is_a_skip_and_a_refusal_is_not():
    assert m.run_entry(C, lambda s, e: ([], lambda d: m.NOT_FETCHED)) == {"skip": m.NOT_FETCHED}
    got = _run(drop={(E2, "2024-02-01")})
    assert all(got[s] == {"skip": f"at the roll: {m.NOT_FETCHED}"} for s in m.SHAPES)
    got = _run(drop={(LONG, "2024-02-01")})
    assert got["calendar"] == {"skip": "no session at the decision"}


def test_the_two_other_uses_of_the_money():
    got = _run({d: 102.0 for d in DAYS[2:]})
    cal_, dia = got["calendar"], got["call_diagonal"]
    assert "restrike" not in cal_ and cal_["fresh"]["bp"] > 0
    assert dia["restrike"]["bp"] > dia["roll"]["bp"]  # a higher strike sold for less leaves more at risk
    assert cal_["fresh"]["cost"] > cal_["roll"]["cost"]


def _named(symbol, net, bp, days, rate=0.05, state="up"):
    return {"entry": "2024-02-01", "cycle": E1, "symbol": symbol, "net": net, "bp": bp, "days": days,
            "rate": rate, "financed": 2.0, "why": "held to the end", "state": state}  # fmt: skip


def test_a_month_row_charges_the_sum_of_its_trades_bills():
    rs = [_named("SPY", 30.0, 200.0, 10), _named("QQQ", -50.0, 300.0, 40)]
    (row,) = m.month_rows(rs)
    assert (row["net"], row["bp"], row["financed"], row["names"]) == (-20.0, 500.0, 4.0, 2)
    want = sum(checks.bill_on(r["bp"], r["rate"], r["days"]) for r in rs)
    assert checks.bill_on(row["bp"], row["rate"], row["days"]) == pytest.approx(want)


def test_cuts_split_by_name_era_and_state():
    rows = [{**_named("SPY", 10.0, 400.0, 5), "entry": "2019-05-01"},
            _named("QQQ", -4.0, 900.0, 5, state="down")]  # fmt: skip
    got = m.cuts(rows)
    assert (got["all"]["n"], got["by_name"]["SPY"]["net"], got["by_name"]["IWM"]["n"]) == (2, 10.0, 0)
    assert (got["before_era"]["net"], got["from_era"]["net"]) == (10.0, -4.0)
    assert (got["up_at_the_decision"]["net"], got["down_at_the_decision"]["net"]) == (10.0, -4.0)
    assert got["all"]["beyond_delta"] == 2.0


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
    plan = m.plan_entries(["SPY", "QQQ"], date(2024, 7, 1))
    entries = [e for e in plan["entries"] if e["entry"] >= "2024-01-01"]
    reqs = [r for r in plan["requests"] if r["start"] >= "2024-01-01"]
    marks = sorted({e[k] for e in entries for k in ("entry", "decide", "end")})
    for r in reqs:
        for s in [d for d in marks if r["start"] <= d <= r["through"]]:
            rows = [
                (r["symbol"], s, r["expiration"], k, rt, b, a)
                for k, rt, b, a in _rows(s, r["expiration"], 100.0, 0.3)
            ]
            for x in range(30):  # other expiries on the same session: a scan reads them, a seek skips
                rows += [
                    (r["symbol"], s, f"2029-{x // 28 + 1:02d}-{x % 28 + 1:02d}", k, rt, 1.0, 1.1)
                    for k in STRIKES
                    for rt in ("CALL", "PUT")
                ]
            c.executemany(
                "INSERT OR IGNORE INTO eod_chain_quotes "
                "(symbol, session, expiration, strike, right, bid, ask) VALUES (?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
        c.execute(
            "INSERT OR IGNORE INTO eod_chain_paths VALUES (?, ?, ?, ?, 'complete', 1, 1, NULL, 0)",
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
            with progress.Reporter("item177-stall") as rep:
                m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()


def test_the_whole_study_writes_a_result_the_queue_can_record(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item177-e2e") as rep:
            got = m.trades(inputs, conn, rep)
            phase = {p["name"]: p for p in rep.doc["phases"]}["entries"]
    finally:
        conn.close()
    doc = json.loads(json.dumps(m.result_doc(got.model, extra=got.extra), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["verdict"] == {a: "no verdict" for a in m.ARMS}
    assert phase["done"] == phase["total"] > 0
    for s in m.SHAPES:
        assert got.model[s] == m.month_rows(got.extra["per_trade"][s])
    assert got.model["calendar"] and all(r["names"] == 2 for r in got.model["calendar"])
    assert got.model["calendar"][0]["date"] == C["decide"]
    assert set(doc["stressed"]) == {f"{s}@{w}" for s in m.SHAPES for w, _ in m.STRESSES}
    one, two = (got.extra["stressed"][f"calendar@costs x{k}"][0]["net"] for k in (1.5, 2.0))
    assert two < one < got.extra["per_trade"]["calendar"][0]["net"]
