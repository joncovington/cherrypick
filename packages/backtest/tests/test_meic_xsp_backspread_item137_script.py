"""Item 137's script (meic_xsp_backspread_item137.py): invented trades only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import date
from pathlib import Path

import pytest
from cherrypick.core import bs, progress, studyresult
from cherrypick.core import calendar as cal
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "meic_xsp_backspread_item137",
    Path(__file__).resolve().parents[1] / "scripts" / "meic_xsp_backspread_item137.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


# --------------------------------------------------------------------------- invented chains


def _rows(session: str, expiry: str, fwd: float, iv: float = 0.20, step: float = 5.0) -> list[tuple]:
    """A whole two-sided chain priced Black-76 at r = 0 around `fwd`, 30 strikes a side."""
    years = max((date.fromisoformat(expiry) - date.fromisoformat(session)).days, 1) / 365.0
    out = []
    for i in range(-30, 31):
        k = round(fwd + i * step)
        for r in ("C", "P"):
            p = max(bs.price(fwd, k, years, iv, r, 0.0), 0.05)
            out.append((float(k), "CALL" if r == "C" else "PUT", round(p - 0.05, 2), round(p + 0.05, 2)))
    return out


def _chain(session: str, expiry: str, fwd: float, iv: float = 0.20) -> Chain:
    return Chain(_rows(session, expiry, fwd, iv), session, expiry)


def _week(d: str, net: float, bp: float = 1000.0) -> dict:
    return {"date": d, "net": net, "cost": 0.0, "bp": bp, "days": 7, "rate": 0.0, "financed": 0.0,
            "credit": 100.0, "how": "week"}  # fmt: skip


def _weeks(nets: list[float], bp: float = 1000.0) -> list[dict]:
    start = date(2021, 1, 8).toordinal()
    return [_week(date.fromordinal(start + 7 * i).isoformat(), n, bp) for i, n in enumerate(nets)]


# --------------------------------------------------------------------------- the rule and the chain


def test_the_rule_is_read_from_the_source_as_declared():
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert rule == studyresult.as_written(m.RULE)
    assert rule["splits"] == [] and rule["max_ratio"] == 0.80 and rule["seed"] == 137


def test_the_result_is_one_the_queue_can_record():
    arms = {"meic": _weeks([10.0] * 120), "hedged": _weeks([9.0] * 120)}
    doc = json.loads(
        json.dumps(m.result_doc(arms, {"counts": {"months": 30, "unhedged": 0, "payouts": 3}}), default=str)
    )
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


# --------------------------------------------------------------------------- the schedule


def test_every_month_enters_on_its_first_full_session_with_a_monthly_40_to_60_days_out():
    units = m.schedule(date(2020, 1, 3), date(2026, 11, 30))
    assert len(units) == 83  # every month from 2020-01 through 2026-11, none without a monthly
    for u in units:
        e, x, out = (date.fromisoformat(u[k]) for k in ("entry", "expiry", "exit"))
        assert cal.is_trading_day(e) and not cal.is_early_close(e) and e.day <= 7
        assert 40 <= (x - e).days <= 60
        before = cal.previous_trading_day(out)
        assert cal.is_trading_day(out) and (x - out).days <= 21 and (before <= e or (x - before).days > 21)
    assert units[0]["entry"] == "2020-01-02"  # the XSP chains reach the day before MEIC's first session
    assert {u["entry"]: u["expiry"] for u in units}["2020-04-01"] == "2020-05-15"  # 44 days: inside 40-60


def test_an_early_close_is_skipped_to_the_next_full_session(monkeypatch):
    monkeypatch.setattr(m.cal, "is_early_close", lambda d: d == date(2021, 6, 1))
    assert m.first_full_session(2021, 6) == date(2021, 6, 2)


def test_a_unit_whose_exit_falls_after_the_last_session_is_open_at_the_end():
    units = m.schedule(date(2020, 1, 3), date(2020, 1, 10))
    assert len(units) == 1 and units[0]["open_at_end"] and units[0]["exit"] == "2020-01-10"


def test_a_paths_sessions_are_the_exchanges_trading_days():
    assert m.trading_days("2020-12-23", "2020-12-29") == [
        "2020-12-23",
        "2020-12-24",
        "2020-12-28",
        "2020-12-29",
    ]


# --------------------------------------------------------------------------- the hedge


def test_the_backspread_sells_the_quarter_delta_put_and_buys_two_tenth_delta_puts_beyond_it():
    ch = _chain("2021-01-04", "2021-02-19", 400.0)
    legs = m.legs_of(ch)
    assert legs["long"] < legs["short"] < 400.0
    assert abs(abs(ch.delta(ch.by["P"][legs["short"]])) - 0.25) < 0.04
    assert abs(abs(ch.delta(ch.by["P"][legs["long"]])) - 0.10) < 0.04


def test_a_chain_below_the_coverage_floor_opens_no_hedge():
    thin = Chain(_rows("2021-01-04", "2021-02-19", 400.0)[:20], "2021-01-04", "2021-02-19")
    assert m.legs_of(thin) == {"skip": "below the coverage floor"}
    assert m.legs_of(None) == {"skip": "no chain"}


def test_the_loss_zone_is_the_gap_on_one_short_plus_the_debit():
    assert m.loss_zone(380.0, 350.0, 50.0) == pytest.approx(3050.0)
    assert m.loss_zone(380.0, 350.0, -40.0) == pytest.approx(2960.0)  # a credit lowers it


def _path(fwds: dict[str, float], expiry: str = "2021-02-19", iv: dict[str, float] | None = None):
    chains = {s: _chain(s, expiry, f, (iv or {}).get(s, 0.20)) for s, f in fwds.items()}
    sessions = sorted(fwds)
    unit = {"entry": sessions[0], "expiry": expiry, "exit": sessions[-1], "sessions": sessions}
    return unit, chains.get


def test_the_marks_sum_to_the_change_in_value_and_costs_are_paid_at_entry_and_exit():
    unit, chain_at = _path({"2021-01-04": 400.0, "2021-01-05": 390.0, "2021-01-06": 370.0})
    got = m.run_unit(unit, chain_at)
    last = chain_at("2021-01-06")
    v_end = m.unit_value(
        sum(last.by["P"][got["legs"]["short"]][k] for k in ("bid", "ask")) / 2,
        sum(last.by["P"][got["legs"]["long"]][k] for k in ("bid", "ask")) / 2,
    )
    assert sum(got["marks"].values()) == pytest.approx(v_end - got["entry_value"])
    assert set(got["costs"]) == {"2021-01-04", "2021-01-06"} and all(c > 0 for c in got["costs"].values())
    assert got["sessions"] == ["2021-01-04", "2021-01-05", "2021-01-06"]


def test_a_fall_with_volatility_rising_gains_on_the_backspread():
    unit, chain_at = _path({"2021-01-04": 400.0, "2021-01-05": 340.0}, iv={"2021-01-05": 0.45})
    got = m.run_unit(unit, chain_at)
    assert sum(got["marks"].values()) > 0
    assert got["paid_out"]  # the forward closed under the long strike


def test_a_unit_open_at_the_end_is_marked_and_pays_no_close():
    unit, chain_at = _path({"2021-01-04": 400.0, "2021-01-05": 401.0})
    got = m.run_unit({**unit, "open_at_end": True}, chain_at)
    assert set(got["costs"]) == {"2021-01-04"}


def test_the_stress_costs_scale_and_the_quarter_fill_costs_more():
    ch = _chain("2021-01-04", "2021-02-19", 400.0)
    legs = m.legs_of(ch)
    qs = [ch.by["P"][legs["short"]], ch.by["P"][legs["long"]]]
    base = m.leg_costs(qs, opening=True)
    assert m.leg_costs(qs, opening=True, mult=2.0) == pytest.approx(2 * base)
    assert m.leg_costs(qs, opening=True, fill=0.25) > base


# --------------------------------------------------------------------------- the books and the rule


def test_the_hedged_book_adds_the_hedge_on_every_session_either_holds():
    meic = {"2021-01-04": {"net": 50.0, "cost": 5.0, "risk": 900.0, "credit": 120.0}}
    hedge = {
        "2021-01-04": {"net": -10.0, "cost": 3.0, "risk": 3000.0},
        "2021-01-05": {"net": 4.0, "cost": 0.0, "risk": 3000.0},
    }
    b = m.books(meic, hedge)
    assert b["meic"]["2021-01-05"]["net"] == 0.0 and b["meic"]["2021-01-05"]["risk"] == 0.0
    assert b["hedged"]["2021-01-04"] == {"net": 40.0, "cost": 8.0, "risk": 3900.0, "credit": 120.0}
    assert b["hedged"]["2021-01-05"]["risk"] == 3000.0


def test_a_week_sums_its_sessions_and_holds_their_mean_risk():
    days = {
        "2021-01-04": {"net": 10.0, "cost": 1.0, "risk": 100.0},
        "2021-01-06": {"net": -4.0, "cost": 1.0, "risk": 300.0},
        "2021-01-11": {"net": 2.0, "cost": 0.0, "risk": 50.0},
    }
    w = m.weekly(days, lambda s: 0.05)
    assert [r["date"] for r in w] == ["2021-01-06", "2021-01-11"]
    assert w[0]["net"] == 6.0 and w[0]["bp"] == 200.0 and w[0]["days"] == 7
    assert w[1]["days"] == 5 and w[1]["rate"] == 0.05


def test_a_hedge_that_halves_the_tail_and_still_earns_passes():
    base = [10.0] * 190 + [-100.0] * 10
    hedged = [9.0] * 190 + [-50.0] * 10
    arms = {"meic": _weeks(base), "hedged": _weeks(hedged)}
    out = m.judge(arms, {"months": 46, "unhedged": 0, "payouts": 4}, resamples=300)
    assert out["arms"]["hedged"]["tail"]["tail_ratio"] == pytest.approx(0.5)
    assert out["verdict"]["hedged"] == "pass"


def test_a_hedge_that_cuts_the_tail_but_loses_money_fails_on_cost():
    base = [10.0] * 190 + [-400.0] * 10
    hedged = [-1.0] * 190 + [-200.0] * 10
    out = m.judge(
        {"meic": _weeks(base), "hedged": _weeks(hedged)}, {"months": 46, "payouts": 4}, resamples=300
    )
    assert out["verdict"]["hedged"] == "fail" and "capital fail" in out["arms"]["hedged"]["why"]


def test_a_hedge_that_barely_cuts_the_tail_fails():
    base = [10.0] * 190 + [-400.0] * 10
    hedged = [10.0] * 190 + [-360.0] * 10
    out = m.judge(
        {"meic": _weeks(base), "hedged": _weeks(hedged)}, {"months": 46, "payouts": 4}, resamples=300
    )
    assert out["verdict"]["hedged"] == "fail" and "misses" in out["arms"]["hedged"]["why"]


def test_the_hedges_loss_zone_counts_against_it_per_dollar_at_risk():
    base = [10.0] * 190 + [-400.0] * 10
    hedged = [9.0] * 190 + [-200.0] * 10
    out = m.judge(
        {"meic": _weeks(base), "hedged": _weeks(hedged, bp=3000.0)},
        {"months": 46, "payouts": 4},
        resamples=300,
    )
    assert out["arms"]["hedged"]["tail"]["tail_ratio"] == pytest.approx(0.5 / 3.0)


@pytest.mark.parametrize(
    ("weeks", "counts", "said"),
    [
        (50, {"months": 12, "payouts": 4}, "under 100"),
        (200, {"months": 46, "payouts": 2}, "in the money"),
        (200, {"months": 46, "unhedged": 6, "payouts": 4}, "unhedged"),
    ],
)
def test_too_few_weeks_payouts_or_hedged_months_is_no_verdict(weeks, counts, said):
    nets = [10.0] * (weeks - 5) + [-300.0] * 5
    out = m.judge({"meic": _weeks(nets), "hedged": _weeks(nets)}, counts, resamples=50)
    assert out["verdict"]["hedged"] == "no verdict" and said in out["arms"]["hedged"]["why"]


# --------------------------------------------------------------------------- the whole study


EXPIRIES = {"2021-01-04": "2021-02-19", "2021-02-01": "2021-03-19"}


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
    units, reqs = [], []
    for entry, expiry in EXPIRIES.items():
        e = date.fromisoformat(entry)
        sessions = []
        d = e
        while len(sessions) < 6:
            if cal.is_trading_day(d):
                sessions.append(d.isoformat())
            d = date.fromordinal(d.toordinal() + 1)
        for i, s in enumerate(sessions):
            rows = [("XSP", s, expiry, k, r, b, a) for k, r, b, a in _rows(s, expiry, 400.0 - 3 * i)]
            for x in range(30):  # other expiries on the same session: a scan reads them, a seek skips
                rows += [("XSP", s, f"2027-{x // 28 + 1:02d}-{x % 28 + 1:02d}", float(k), r, 1.0, 1.1)
                         for k in range(300, 420, 5) for r in ("CALL", "PUT")]  # fmt: skip
            c.executemany("INSERT INTO eod_chain_quotes (symbol, session, expiration, strike, right, bid, ask) "  # noqa: E501
                          "VALUES (?, ?, ?, ?, ?, ?, ?)", rows)  # fmt: skip
        units.append({"entry": entry, "expiry": expiry, "exit": sessions[-1], "open_at_end": False})
        reqs.append({"symbol": "XSP", "expiration": expiry, "start": entry, "through": sessions[-1]})
    c.commit()
    c.close()
    (tmp_path / "path_requests.json").write_text(json.dumps({"requests": reqs}), encoding="utf-8")
    (tmp_path / "schedule.json").write_text(json.dumps({"units": units}), encoding="utf-8")
    meic = {
        s: {"net": 40.0 if i % 5 else -300.0, "cost": 5.0, "credit": 150.0, "risk": 850.0}
        for i, s in enumerate(
            f"2021-0{mo}-{dd:02d}"
            for mo in (1, 2)
            for dd in range(4, 28)
            if cal.is_trading_day(date(2021, mo, dd))
        )  # fmt: skip
    }

    def fake_meic(smoke, rep):
        rep.split("meic", ["SPX"], unit="runs")
        rep.advance("meic", key="SPX")
        return {"sessions": meic, "run_id": "invented", "vix_fallback_sessions": 0}

    monkeypatch.setattr(m, "meic_sessions", fake_meic)
    monkeypatch.setattr(m.common, "rate_reader", lambda stale: lambda s: 0.01)
    inputs = Inputs(tmp_path / "path_requests.json")
    inputs.smoke = False
    return inputs, db


def test_the_study_does_not_go_quiet(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item137-stall") as rep:
                got = m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()
    assert got.extra["counts"]["months"] == 2 and not got.extra["skipped"]


def test_the_whole_study_writes_a_result_the_queue_can_record(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item137-e2e") as rep:
            got = m.trades(inputs, conn, rep)
    finally:
        conn.close()
    doc = json.loads(json.dumps(m.result_doc(got.model, extra=got.extra), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["verdict"]["hedged"] == "no verdict"  # eight invented weeks
    assert set(doc["reported"]["capital"]) >= {"meic", "hedged", "hedge alone", "hedged@costs x2.0"}
    lines = m.rows_file(got, {**doc, "inputs": {}})
    assert lines[0]["study"] == "item137" and {ln["arm"] for ln in lines[1:]} == {"meic", "hedged"}
