"""Item 164's script (spy_spread_calendar_item164.py): invented trades only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import date
from pathlib import Path

import pytest
from cherrypick.core import bs, progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "spy_spread_calendar_item164",
    Path(__file__).resolve().parents[1] / "scripts" / "spy_spread_calendar_item164.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


# --------------------------------------------------------------------------- invented chains


def _rows(session: str, expiry: str, fwd: float, iv: float = 0.20) -> list[tuple]:
    """A whole two-sided chain priced Black-76 at r = 0 around `fwd`, $1 strikes, 40 a side."""
    years = max((date.fromisoformat(expiry) - date.fromisoformat(session)).days, 1) / 365.0
    out = []
    for i in range(-40, 41):
        k = round(fwd) + i
        for r in ("C", "P"):
            p = max(bs.price(fwd, k, years, iv, r, 0.0), 0.05)
            out.append((float(k), "CALL" if r == "C" else "PUT", round(p - 0.02, 2), round(p + 0.02, 2)))
    return out


def _chain(session: str, expiry: str, fwd: float, iv: float = 0.20) -> Chain:
    return Chain(_rows(session, expiry, fwd, iv), session, expiry)


def _week(d: str, net: float, bp: float = 300.0) -> dict:
    return {"date": d, "net": net, "cost": 0.0, "bp": bp, "days": 7, "rate": 0.0, "financed": 0.0,
            "credit": 100.0, "how": "week"}  # fmt: skip


def _weeks(nets: list[float], bp: float = 300.0) -> list[dict]:
    start = date(2021, 1, 8).toordinal()
    return [_week(date.fromordinal(start + 7 * i).isoformat(), n, bp) for i, n in enumerate(nets)]


ALONE = [-300.0 - 40.0 * (i % 7) if i % 10 == 0 else 50.0 for i in range(200)]
ENOUGH = {"weeks": 200, "unpriced": 0, "unhedged": 0, "max_losses": 5}


# --------------------------------------------------------------------------- the rule and the chain


def test_the_rule_is_read_from_the_source_as_declared():
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert rule["max_ratio"] == 0.80 and rule["t_bar"] == 2.0 and rule["min_n"] == 100
    assert rule["holm"] == {"alpha": 0.05} and rule["splits"] == []


def test_the_result_is_one_the_queue_can_record():
    rows = [
        {"date": f"2024-01-{d:02d}", "net": 1.0, "bp": 100.0, "days": 1, "rate": 0.0, "financed": 0.0}
        for d in range(2, 9)
    ]
    doc = json.loads(json.dumps(m.result_doc({"arm": rows}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


# --------------------------------------------------------------------------- the schedule


def test_a_week_enters_on_its_first_full_session_for_its_last_trading_day():
    w = m.schedule(date(2021, 3, 1), date(2021, 3, 31))
    assert w[0] == {"entry": "2021-03-01", "expiry": "2021-03-05", "back": "2021-04-16"}
    assert all(date.fromisoformat(x["expiry"]).weekday() == 4 for x in w)


def test_a_friday_holiday_moves_the_expiry_to_thursday_and_a_monday_holiday_the_entry_to_tuesday():
    good_friday = m.schedule(date(2021, 3, 29), date(2021, 4, 2))[0]
    assert good_friday["expiry"] == "2021-04-01"
    mlk = m.schedule(date(2021, 1, 18), date(2021, 1, 22))[0]
    assert mlk["entry"] == "2021-01-19"
    half_day = m.schedule(date(2023, 7, 3), date(2023, 7, 7))[0]  # an early close, then the holiday
    assert half_day["entry"] == "2023-07-05"


def test_every_week_has_a_back_monthly_21_to_56_days_out():
    weeks = m.schedule(date(2020, 1, 2), date(2022, 12, 30))
    assert len(weeks) >= 150
    for w in weeks:
        gap = (date.fromisoformat(w["back"]) - date.fromisoformat(w["entry"])).days
        assert 21 <= gap <= 56


def test_two_paths_a_week_from_entry_through_expiry(monkeypatch, tmp_path):
    monkeypatch.setattr(m.common, "out_dir", lambda item: tmp_path)
    reqs = m.requests()
    weeks = json.loads((tmp_path / "schedule.json").read_text(encoding="utf-8"))["weeks"]
    assert len(reqs) == 2 * len(weeks)
    assert reqs[0] == {"symbol": "SPY", "expiration": weeks[0]["expiry"], "start": weeks[0]["entry"],
                       "through": weeks[0]["expiry"]}  # fmt: skip
    assert reqs[1]["expiration"] == weeks[0]["back"]


# --------------------------------------------------------------------------- the legs


def test_the_2to1_short_takes_a_credit_nearest_a_third_of_the_width():
    ch = _chain("2021-03-01", "2021-03-05", 400.0, iv=0.40)
    legs = m.spread_of(ch, "2to1")
    assert legs["long"] == legs["short"] - 5
    assert legs["credit"] == pytest.approx(5 / 3, abs=0.15)
    others = [m._pair(ch, q["strike"]) for q in ch.otm("P")]
    gaps = [abs(m._mid(p[0]) - m._mid(p[1]) - 5 / 3) for p in others if p]
    assert abs(legs["credit"] - 5 / 3) == pytest.approx(min(gaps))


def test_the_d20_short_is_the_put_nearest_a_fifth_delta():
    ch = _chain("2021-03-01", "2021-03-05", 400.0)
    legs = m.spread_of(ch, "d20")
    assert abs(abs(ch.delta(ch.by["P"][legs["short"]])) - 0.20) < 0.05
    assert legs["short"] < m.spread_of(ch, "2to1")["short"]  # further out than 2:1


def test_a_chain_below_the_coverage_floor_opens_nothing():
    rows = [r for r in _rows("2021-03-01", "2021-03-05", 400.0) if abs(r[0] - 400) <= 5]
    assert m.spread_of(Chain(rows, "2021-03-01", "2021-03-05"), "d20") == {"skip": "below the coverage floor"}


def test_the_spread_settles_at_intrinsic_and_loses_its_width_below_the_long():
    legs = {"short": 395.0, "long": 390.0, "credit": 1.6, "quotes": [{"bid": 1.0, "ask": 1.1}] * 2}
    up = m.spread_week(legs, 410.0)
    down = m.spread_week(legs, 380.0)
    assert up["net"] == pytest.approx(160.0 - up["cost"]) and not up["max_loss"]
    assert down["net"] == pytest.approx(160.0 - 500.0 - down["cost"]) and down["max_loss"]
    assert up["risk"] == pytest.approx(340.0)


def test_the_calendar_gains_on_a_fall_with_volatility_rising_and_risks_its_debit():
    front = _chain("2021-03-01", "2021-03-05", 400.0)
    back_in = _chain("2021-03-01", "2021-04-16", 400.0)
    calm = m.calendar_week(400.0, front, back_in, _chain("2021-03-05", "2021-04-16", 400.0), 400.0)
    crash = m.calendar_week(400.0, front, back_in, _chain("2021-03-05", "2021-04-16", 385.0, 0.45), 385.0)
    assert (
        crash["net"]
        > m.calendar_week(400.0, front, back_in, _chain("2021-03-05", "2021-04-16", 385.0, 0.20), 385.0)[
            "net"
        ]
    )
    assert calm["risk"] == pytest.approx(calm["debit"]) and calm["debit"] > 0


def test_a_calendar_with_no_exit_quote_is_left_out():
    front = _chain("2021-03-01", "2021-03-05", 400.0)
    back_in = _chain("2021-03-01", "2021-04-16", 400.0)
    rows = _rows("2021-03-05", "2021-04-16", 400.0)
    gone = Chain([r for r in rows if r[0] != 400.0], "2021-03-05", "2021-04-16")
    one_sided = Chain(
        [(k, r, None if (k, r) == (400, "PUT") else b, a) for k, r, b, a in rows], "2021-03-05", "2021-04-16"
    )
    assert m.calendar_week(400.0, front, back_in, gone, 400.0) == {"skip": "no exit quote"}
    assert m.calendar_week(400.0, front, back_in, one_sided, 400.0) == {"skip": "no exit quote"}


def test_the_stress_costs_scale_and_the_quarter_fill_costs_more():
    q = [{"bid": 1.0, "ask": 1.2}, {"bid": 0.5, "ask": 0.7}]
    base = m.costs(q, opening=True, sell_legs=1)
    assert m.costs(q, opening=True, sell_legs=1, mult=2.0) == pytest.approx(2 * base)
    assert m.costs(q, opening=True, sell_legs=1, fill=0.25) > base


# --------------------------------------------------------------------------- the rule


def _arms(hedged_nets, alone_nets, bp_h=400.0):
    out = {}
    for a in m.ARMS:
        out[a] = _weeks(alone_nets)
        out[m.hedged(a)] = _weeks(hedged_nets, bp_h)
    return out


def _nets(n, gain, loss, every=10, spread=0.0):
    """`gain` most weeks and a loss every `every`th, the losses `spread` apart so the tail varies."""
    return [loss - spread * (i % 7) if i % every == 0 else gain for i in range(n)]


def test_a_calendar_that_halves_the_tail_and_still_earns_passes():
    doc = m.judge(_arms(_nets(200, 60.0, -150.0), ALONE), {a: ENOUGH for a in m.ARMS},
                  resamples=300)  # fmt: skip
    assert set(doc["verdict"].values()) == {"pass"}


def test_a_calendar_that_cuts_the_tail_but_loses_money_fails_on_cost():
    doc = m.judge(_arms(_nets(200, 5.0, -150.0), ALONE), {a: ENOUGH for a in m.ARMS},
                  resamples=300)  # fmt: skip
    assert set(doc["verdict"].values()) == {"fail"}
    assert "capital fail" in doc["arms"]["2to1+cal"]["why"]


def test_a_calendar_that_barely_cuts_the_tail_fails():
    doc = m.judge(_arms(_nets(200, 50.0, -345.0), ALONE, bp_h=300.0), {a: ENOUGH for a in m.ARMS},
                  resamples=300)  # fmt: skip
    assert set(doc["verdict"].values()) == {"fail"}


def test_a_tail_cut_short_of_a_fifth_fails_however_sure():
    doc = m.judge(_arms(_nets(200, 50.0, -400.0), ALONE, bp_h=300.0), {a: ENOUGH for a in m.ARMS},
                  resamples=300)  # fmt: skip
    arm = doc["arms"]["2to1+cal"]
    assert 0.80 < arm["tail"]["tail_ratio"] < 1.0 and arm["tail"]["t"] >= 2.0
    assert arm["verdict"] == "fail" and "misses" in arm["why"]


def test_holm_is_recorded_beside_each_arms_word():
    doc = m.judge(_arms(_nets(200, 60.0, -150.0), ALONE),
                  {a: ENOUGH for a in m.ARMS}, resamples=300)  # fmt: skip
    assert all(a["holm"] is True for a in doc["arms"].values())


@pytest.mark.parametrize(
    "n, counts, said",
    [
        (60, ENOUGH, "60 weeks"),
        (200, {**ENOUGH, "unpriced": 30}, "unpriced"),
        (200, {**ENOUGH, "unhedged": 30}, "unhedged"),
        (200, {**ENOUGH, "max_losses": 2}, "lost its width"),
    ],
)
def test_too_few_weeks_or_too_many_unpriced_or_unhedged_is_no_verdict(n, counts, said):
    doc = m.judge(_arms(_nets(n, 60.0, -150.0), ALONE[:n]), {a: counts for a in m.ARMS},
                  resamples=50)  # fmt: skip
    assert set(doc["verdict"].values()) == {"no verdict"}
    assert said in doc["arms"]["d20+cal"]["why"]


# --------------------------------------------------------------------------- the whole study


WEEKS = [
    {"entry": "2021-03-01", "expiry": "2021-03-05", "back": "2021-04-16"},
    {"entry": "2021-03-08", "expiry": "2021-03-12", "back": "2021-04-16"},
    {"entry": "2021-03-15", "expiry": "2021-03-19", "back": "2021-04-16"},
]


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
    reqs = []
    for i, w in enumerate(WEEKS):
        for s in (w["entry"], w["expiry"]):
            fwd = 400.0 - (8.0 * i if s == w["expiry"] else 0.0)
            rows = []
            for x in (w["expiry"], w["back"]):
                rows += [("SPY", s, x, k, r, b, a) for k, r, b, a in _rows(s, x, fwd)]
            for x in range(30):  # other expiries on the same session: a scan reads them, a seek skips
                rows += [("SPY", s, f"2027-{x // 28 + 1:02d}-{x % 28 + 1:02d}", float(k), r, 1.0, 1.1)
                         for k in range(350, 450) for r in ("CALL", "PUT")]  # fmt: skip
            c.executemany("INSERT OR IGNORE INTO eod_chain_quotes (symbol, session, expiration, strike, right, bid, ask) "  # noqa: E501
                          "VALUES (?, ?, ?, ?, ?, ?, ?)", rows)  # fmt: skip
        for x in (w["expiry"], w["back"]):
            reqs.append({"symbol": "SPY", "expiration": x, "start": w["entry"], "through": w["expiry"]})
    c.commit()
    c.close()
    (tmp_path / "path_requests.json").write_text(json.dumps({"requests": reqs}), encoding="utf-8")
    (tmp_path / "schedule.json").write_text(json.dumps({"weeks": WEEKS}), encoding="utf-8")
    monkeypatch.setattr(m.common, "rate_reader", lambda stale: lambda s: 0.01)
    inputs = Inputs(tmp_path / "path_requests.json")
    inputs.smoke = False
    return inputs, db


def test_the_study_does_not_go_quiet(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item164-stall") as rep:
                got = m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()
    assert all(len(got.model[k]) == 3 for k in got.model)
    assert not any(got.extra["skipped"].values())


def test_the_whole_study_writes_a_result_the_queue_can_record(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item164-e2e") as rep:
            got = m.trades(inputs, conn, rep)
    finally:
        conn.close()
    doc = json.loads(json.dumps(m.result_doc(got.model, extra=got.extra), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert set(doc["verdict"].values()) == {"no verdict"}  # three invented weeks
    assert got.extra["counts"]["2to1"]["max_losses"] >= 1  # the third week falls through both strikes
    lines = m.rows_file(got, {**doc, "inputs": {}})
    assert lines[0]["study"] == "item164" and {ln["arm"] for ln in lines[1:]} == {
        "2to1",
        "2to1+cal",
        "d20",
        "d20+cal",
    }
