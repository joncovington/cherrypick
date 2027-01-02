"""Item 178's script (relative_value_spreads_item178.py): invented chains and prices only, the store never
read."""

from __future__ import annotations

import importlib.util
import json
import math
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest
from cherrypick.core import bs, progress, robustness, studyresult
from cherrypick.core import calendar as cal
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "relative_value_spreads_item178",
    Path(__file__).resolve().parents[1] / "scripts" / "relative_value_spreads_item178.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

STRIKES = [float(k) for k in range(70, 121)]
EXPIRY = "2024-03-15"
MONTH = m.month_days(EXPIRY)


def _days(first: str, last: str) -> list[str]:
    d, out = date.fromisoformat(first), []
    while d.isoformat() <= last:
        if cal.is_trading_day(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _rows(session, expiry, fwd=100.0, vol=0.30, rich=None, half=0.01, strikes=STRIKES):
    """Invented quotes at Black-76 prices, `half` either side of mid; `rich` adds vol at a strike."""
    t = max((date.fromisoformat(expiry) - date.fromisoformat(session)).days, 1) / 365.0
    out = []
    for k in strikes:
        for r in ("C", "P"):
            mid = bs.price(fwd, k, t, vol + (rich or {}).get(k, 0.0), r, 0.0)
            out.append((k, "CALL" if r == "C" else "PUT", max(mid - half, 0.0), mid + half))
    return out


def _chain(session, fwd=100.0, vol=0.30, expiry=EXPIRY, **kw) -> Chain:
    return Chain(_rows(session, expiry, fwd, vol, **kw), session, expiry)


def _bars(first="2011-06-01", last="2024-06-28", sd=0.01, seed=1) -> list[list]:
    rng, price, out = random.Random(seed), 100.0, []
    for d in _days(first, last):
        o = price * math.exp(rng.gauss(0, sd / 2))
        c = o * math.exp(rng.gauss(0, sd))
        out.append([d, o, max(o, c) * (1 + sd / 3), min(o, c) * (1 - sd / 3), c])
        price = c
    return out


def _trade(net, financed=0.0, cost=0.0):
    return {"net": net, "bp": 100.0, "financed": financed, "fees": cost, "slippage": 0.0, "days": 39,
            "rate": 0.0, "entry": "x", "how": "time"}  # fmt: skip


#: Names whose two fixed halves each hold enough to rank.
NAMES = m.NAMES[:12]


def _months(net, n=120, names=NAMES, **kw):
    """`n` months; `net(month, place)` is the net of the name at that place in both arms' order."""
    out = []
    for i in range(n):
        y, mo = 2016 + i // 12, i % 12 + 1
        ns = [
            {
                "symbol": s, "reports": "clear", "scores": {"forecast": -j, "strike": -j},
                "trade": _trade(net(i, j), **kw),
            }
            for j, s in enumerate(names)
        ]  # fmt: skip
        out.append({"expiry": f"{y}-{mo:02d}-20", "entry": f"{y}-{mo:02d}-02", "names": ns})
    return out


def _falling(i, j):
    return (12.0 - 2.0 * j) * (1 + 0.3 * (i % 3))


# ------------------------------------------------------------------------------ the declared shape
def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)
    item = (Path(__file__).resolve().parents[3] / "research" / "items" / "item178.md").read_text("utf-8")
    assert len(m.NAMES) == 28 and all(s in item for s in m.NAMES)
    assert (m.RANK_RULE["t_bar"], m.RANK_RULE["min_months"], m.RANK_RULE["min_names"]) == (2.0, 80, 9)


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


# ------------------------------------------------------------------------------ the calendar
def test_the_trade_is_a_session_after_the_signal():
    assert MONTH == {"expiry": EXPIRY, "signal": "2024-01-12", "entry": "2024-01-16", "out": "2024-02-23"}
    assert m.sessions_after("2024-01-12", "2024-01-17") == 2  # the holiday is not one


@pytest.mark.parametrize(
    "reports, state",
    [
        (None, "clear"),
        (["2023-10-25", "2024-04-25"], "clear"),
        (["2023-10-25", "2024-01-12", "2024-04-25"], "in trade"),  # the signal session
        (["2023-10-25", "2024-02-23", "2024-04-25"], "in trade"),  # the time exit
        (["2023-10-25", "2024-02-26"], "tail"),
        (["2023-10-25", "2024-03-15"], "tail"),
        (["2023-10-25"], "unknown"),
        (["2024-04-25"], "unknown"),
        ([], "unknown"),
    ],
)
def test_report_state(reports, state):
    assert m.report_state(reports, MONTH["signal"], MONTH["out"], EXPIRY) == state


def test_a_report_dated_twice_is_one():
    assert m.report_events(["2024-01-25", "2024-01-24", "2024-04-25"]) == [
        ("2024-01-24", "2024-01-25"),
        ("2024-04-25", "2024-04-25"),
    ]


def test_a_split_in_the_trade_is_seen():
    assert m.split_inside("AAPL", "2020-07-20", "2020-09-18")
    assert m.split_inside("TJX", "2018-09-17", "2018-11-16")  # beside the calendar
    assert not m.split_inside("KO", "2020-07-20", "2020-09-18")


# ------------------------------------------------------------------------------ the forecast
def test_a_day_s_variance_is_the_overnight_move_plus_garman_klass():
    p = m.Prices([["2024-01-02", 100, 101, 99, 100], ["2024-01-03", 102, 104, 101, 103]])
    want = math.log(1.02) ** 2 + 0.5 * math.log(104 / 101) ** 2
    want -= (2 * math.log(2) - 1) * math.log(103 / 102) ** 2
    assert p.var[1] == pytest.approx(want)


def test_report_sessions_stay_out_of_the_forecast_and_price_the_report():
    bars = _bars("2020-01-02", "2022-12-30")
    days = [b[0] for b in bars]
    hits = [days[i] for i in range(70, 700, 63)]
    for h in hits:  # a 10% jump between the close before the report and the one after it
        i = days.index(h)
        for b in bars[i + 1 :]:
            b[1:] = [x * 1.10 for x in b[1:]]
    with_, without = m.Prices(bars, hits), m.Prices(bars)
    i = days.index(hits[3]) + 3
    assert with_.features(i)[1] < without.features(i)[1] - 0.5
    assert with_.report_variance("2022-12-30") == pytest.approx(math.log(1.1) ** 2, rel=0.35)
    assert with_.report_variance(hits[3]) is None  # three over by then: under the floor of four


def test_a_forecast_never_reads_past_its_signal():
    bars = _bars("2018-01-02", "2022-12-30")
    day = "2021-06-15"
    changed = [b if b[0] < day else [b[0], *(x * (1 + 0.1 * (i % 5)) for x in b[1:])]
               for i, b in enumerate(bars)]  # fmt: skip
    a, b = (m.fit_models(m.training_rows({"KO": m.Prices(x)}), [day]) for x in (bars, changed))
    assert a == b and set(a[day]) == set(m.FORECASTS)
    later = "2021-12-15"
    a, b = (m.fit_models(m.training_rows({"KO": m.Prices(x)}), [later]) for x in (bars, changed))
    assert a != b  # the same change is read once its targets are over


def test_the_forecast_recovers_a_known_level():
    quiet, loud = m.Prices(_bars(sd=0.01)), m.Prices(_bars(sd=0.03, seed=2))
    model = m.fit_models(m.training_rows({"A": quiet, "B": loud}), ["2024-01-12"])["2024-01-12"]
    for p in (quiet, loud):
        i = p.at("2024-01-12")
        typical = sum(p.var[1:]) / (len(p.var) - 1)
        assert m.predict(model["forecast"], p.features(i)) == pytest.approx(typical, rel=0.25)


def test_solve():
    assert m.solve([[0.0, 2.0], [1.0, 1.0]], [4.0, 5.0]) == pytest.approx([3.0, 2.0])
    assert m.solve([[1.0, 1.0], [1.0, 1.0]], [1.0, 2.0]) is None


# ------------------------------------------------------------------------------ the scores
def _scores(chain, ratio=1.0, **kw):
    strikes = m.pick_strikes(chain)
    total = (0.30 * ratio) ** 2 * chain.years
    return m.scores("KO", chain, strikes, {k: total for k in m.FORECASTS}, 0.30), strikes


def test_a_fair_spread_scores_nothing_before_costs_and_a_dear_one_more():
    fair, strikes = _scores(_chain("2024-01-12"))
    assert fair["low_cost"] < -4e-3  # its costs would show in a score that took them off
    assert fair["forecast"] == pytest.approx(0.0, abs=2e-3)
    assert fair["strike"] == pytest.approx(0.0, abs=2e-3)
    low, _ = _scores(_chain("2024-01-12"), ratio=0.8)
    high, _ = _scores(_chain("2024-01-12"), ratio=1.2)
    assert low["forecast"] > fair["forecast"] > high["forecast"]
    assert low["strike"] == fair["strike"]  # the strike score knows nothing of the forecast


def test_the_strike_score_reads_the_legs_against_their_neighbors():
    short, long = m.pick_strikes(_chain("2024-01-12"))
    fair = _scores(_chain("2024-01-12"))[0]["strike"]
    for rich, sign in (({short: 0.004}, 1), ({long: 0.004}, -1)):
        chain = _chain("2024-01-12", rich=rich)
        total = {k: 0.09 * chain.years for k in m.FORECASTS}
        got = m.scores("KO", chain, (short, long), total, 0.30)["strike"]
        assert (got - fair) * sign > 1e-3


def test_neighbor_iv_follows_a_smile_and_leaves_both_legs_out():
    smile = {k: 0.4 * math.log(k / 100.0) ** 2 - 0.2 * math.log(k / 100.0) for k in STRIKES}
    chain = _chain("2024-01-12", rich=smile)
    assert m.neighbor_iv(chain, 90.0, 85.0, 3) == pytest.approx(0.30 + smile[90.0], abs=1e-3)
    odd = _chain("2024-01-12", rich={**smile, 90.0: 0.2, 88.0: 0.2})
    assert m.neighbor_iv(odd, 90.0, 88.0, 3) == pytest.approx(0.30 + smile[90.0], abs=1e-3)
    edge = _chain("2024-01-12", strikes=[88.0, 90.0, 92.0, 94.0, 96.0, 98.0, 100.0, 102.0])
    assert m.neighbor_iv(edge, 90.0, 92.0, 3) is None  # one strike below


def test_a_wide_short_leg_has_no_strikes():
    assert m.pick_strikes(_chain("2024-01-12", half=0.30)) == "short leg too wide"


# ------------------------------------------------------------------------------ the trade
def _run(path: dict, hold=False, strikes=(90.0, 85.0)):
    sessions = _days(MONTH["entry"], EXPIRY)
    return m.trade("KO", strikes, EXPIRY, sessions, lambda s: path.get(s), hold=hold)


def _path(fwd):
    return {s: _chain(s, fwd(i)) for i, s in enumerate(_days(MONTH["entry"], EXPIRY))}


def test_the_exits():
    flat, up, down = (_run(_path(f)) for f in (
        lambda i: 97.0 if i else 100.0, lambda i: 100.0 + i, lambda i: 100.0 - 2 * i))  # fmt: skip
    assert (flat["how"], up["how"], down["how"]) == ("time", "target", "stop")
    assert flat["exit"] == MONTH["out"]
    assert up["net"] > 0 > down["net"] and down["delta"] > 0
    assert up["bp"] == pytest.approx(500.0 - up["credit"])


def test_held_to_settlement_pays_the_assignment():
    won, lost = _run(_path(lambda i: 100.0), hold=True), _run(_path(lambda i: 100.0 - i * 0.6), hold=True)
    assert won["how"] == lost["how"] == "settled" and won["exit"] == EXPIRY
    assert won["net"] == pytest.approx(won["credit"] - won["fees"] - won["slippage"])
    assert lost["fees"] > won["fees"] + 9  # both legs in the money
    assert lost["net"] == pytest.approx(lost["credit"] - 500.0 - lost["fees"] - lost["slippage"], abs=1.0)


def test_a_trade_not_quoted_at_entry_is_not_filled():
    path = _path(lambda i: 100.0)
    path[MONTH["entry"]] = _chain(MONTH["entry"], half=0.30)
    assert _run(path) == {"skip": "short leg too wide at entry"}
    path[MONTH["entry"]] = None
    assert _run(path) == {"skip": "no entry forward"}


# ------------------------------------------------------------------------------ the ranking
def test_thirds_round_down_and_break_ties_by_symbol():
    ns = [{"symbol": s, "scores": {"x": 1.0}} for s in "KJIHGFEDCBA"]
    top, middle, bottom = m.ends(ns, "x")
    assert ["".join(n["symbol"] for n in g) for g in (top, middle, bottom)] == ["ABC", "DEFGH", "IJK"]


def test_an_unfilled_name_keeps_its_place():
    (month,) = _months(_falling, n=1)
    month["names"][0]["trade"] = {"skip": "x"}
    ((_, gap),) = m.differences([month], "forecast")
    assert gap == pytest.approx(((10 + 8 + 6) / 3 - (-4 - 6 - 8 - 10) / 4) / 100)


def test_a_steady_lead_passes_and_each_check_can_fail_it():
    assert {robustness.name_half(s) for s in NAMES} == {0, 1}
    good = m.rank_test(_months(_falling), "forecast")
    assert good["verdict"] == "pass" and good["whole"]["months"] == 120
    assert m.rank_test(_months(lambda i, j: -_falling(i, j)), "forecast")["verdict"] == "fail"
    assert m.rank_test(_months(_falling, n=79), "forecast")["verdict"] == "no verdict"
    thin = m.rank_test(_months(_falling, names=NAMES[:8]), "forecast")
    assert thin["whole"]["months"] == 0 and thin["verdict"] == "no verdict"
    # A strong first half and a small loss after it: the whole clears its t, the half does not.
    early = m.rank_test(_months(lambda i, j: _falling(i, j) * (1 if i < 65 else -0.05)), "forecast")
    assert early["whole"]["t"] >= 2 and early["verdict"] == "fail" and "second_half" in early["why"]
    one = robustness.name_half(NAMES[0])
    sided = m.rank_test(
        _months(lambda i, j: _falling(i, j) * (1 if robustness.name_half(NAMES[j]) == one else -0.1)),
        "forecast",
    )
    assert sided["verdict"] == "fail" and f"name_half_{1 - one}" in sided["why"]


def test_a_weak_lead_fails_on_its_t_alone():
    got = m.rank_test(_months(lambda i, j: (12.0 - 2.0 * j) * (3.0 if i % 4 < 2 else -2.6)), "forecast")
    checks = [k for k, v in got.items() if isinstance(v, dict) and "mean" in v]
    assert len(checks) == 7 and all(got[k]["mean"] > 0 for k in checks)
    assert got["whole"]["t"] < 2 and got["verdict"] == "fail" and "by t 2.0" in got["why"]


@pytest.mark.parametrize("key, check", [("fees", "cost_stress"), ("financed", "net_of_delta")])
def test_costs_and_delta_can_fail_a_lead(key, check):
    months = _months(_falling)
    for mo in months:
        for j, n in enumerate(mo["names"]):
            n["trade"][key] = 90.0 - 8.0 * j
    got = m.rank_test(months, "forecast")
    assert got["whole"]["t"] >= 2 and got["verdict"] == "fail" and check in got["why"]


def test_too_many_unfilled_is_no_verdict():
    months = _months(_falling)
    for mo in months:
        for j in (5, 6):  # two of twelve, both in the middle: the difference does not move
            mo["names"][j]["trade"] = {"skip": "x"}
    got = m.rank_test(months, "forecast")
    assert got["unfilled_share"] == pytest.approx(1 / 6) and got["verdict"] == "no verdict"


def test_the_overlap_widens_the_error():
    xs = [1.0, 1.2, 0.8, 0.7, 1.5, 1.6, 0.6, 0.5, 1.4, 1.3]
    plain = m.newey_west_t(xs, 0)
    mean = sum(xs) / 10
    assert plain == pytest.approx(mean / math.sqrt(sum((x - mean) ** 2 for x in xs) / 100))
    assert m.newey_west_t(xs, 1) < plain


def test_a_pass_needs_both_rules():
    assert m.combine("pass", "pass") == "pass"
    assert m.combine("fail", "pass") == m.combine("pass", "fail") == m.combine("no verdict", "fail") == "fail"
    assert m.combine("no verdict", "pass") == m.combine("pass", "no verdict") == "no verdict"


def test_a_month_s_row_charges_the_sum_of_its_bills():
    (month,) = _months(_falling, n=1)
    a, b = month["names"][:2]
    a["trade"].update(bp=100.0, days=10, rate=0.02)
    b["trade"].update(bp=300.0, days=39, rate=0.05)
    r = m.month_row([a, b], month)
    bills = 100 * 10 * 0.02 + 300 * 39 * 0.05
    assert r["bp"] * r["days"] * r["rate"] == pytest.approx(bills)


def test_losing_top_thirds_fail_the_floor_even_when_they_lead():
    months = _months(lambda i, j: _falling(i, j) - 40.0)
    got = m.result_doc({a: m.top_rows(months, a) for a in m.ARMS}, {"months": months_ready(months)}, vix={})
    assert got["ranking"]["forecast"]["verdict"] == "pass"
    assert got["verdict"]["forecast"] == "fail" and "alone failed its bars" in got["arms"]["forecast"]["why"]


def months_ready(months):
    """The months with the reported trades and scores beside the judged ones."""
    for mo in months:
        for n in mo["names"]:
            n.update(at_signal=n["trade"], held=n["trade"], realized=0.02, forecast_variance=0.02,
                     implied_variance=0.03)  # fmt: skip
            n["scores"] |= {k: n["scores"]["forecast"] for k in
                            ("atm_iv", "iv_over_rv21", "low_cost", *m.FORECASTS, *m.NEIGHBORS)}  # fmt: skip
    return months


# ------------------------------------------------------------------------------ the plan
def test_prices_are_adjusted_across_both_calendars():
    raw = [("2018-11-06", 100.0, 101.0, 99.0, 100.0), ("2018-11-07", 50.0, 51.0, 49.0, 50.0)]
    assert m.adjusted("TJX", raw)[0] == ["2018-11-06", 50.0, 50.5, 49.5, 50.0]
    assert m.adjusted("KO", raw)[0][1] == 100.0


def test_a_stored_path_keeps_its_own_dates():
    got = m.path_requests(
        {("KO", EXPIRY): [("2024-01-02", EXPIRY)], ("PG", EXPIRY): [("2024-02-02", EXPIRY)]}
    )
    by = {(r["symbol"], r["expiration"]): r["start"] for r in got}
    assert len(got) == len(m.NAMES) * len(m.monthly_expiries())
    assert by[("KO", EXPIRY)] == "2024-01-02" and by[("PG", EXPIRY)] == "2024-01-09"


# ------------------------------------------------------------------------------ the whole run
SYMS = m.NAMES[:10]


def _small_store(tmp_path):
    """Ten names over two months, a chain every session and other expiries beside it: many rows under few
    sessions, so a scan of the store costs far more than a seek."""
    db = tmp_path / "eod_chains.db"
    c = sqlite3.connect(db)
    c.execute(
        "CREATE TABLE eod_chain_quotes (symbol TEXT NOT NULL, session TEXT NOT NULL, "
        "expiration TEXT NOT NULL, strike REAL NOT NULL, right TEXT NOT NULL, bid REAL, ask REAL, "
        "PRIMARY KEY (symbol, session, expiration, strike, right))"
    )
    c.execute(
        "CREATE TABLE eod_chain_paths (symbol TEXT NOT NULL, expiration TEXT NOT NULL, start TEXT NOT NULL, "
        "through TEXT NOT NULL, status TEXT NOT NULL, PRIMARY KEY (symbol, expiration, start, through))"
    )
    reqs = [
        r
        for r in m.path_requests({})
        if r["symbol"] in SYMS and r["expiration"] in ("2018-04-20", "2018-05-18")
    ]
    for r in reqs:
        j = SYMS.index(r["symbol"])
        for s in _days(r["start"], r["through"]):
            rows = [
                (r["symbol"], s, r["expiration"], *q)
                for q in _rows(s, r["expiration"], vol=0.25 + 0.01 * j, rich={90.0: 0.001 * (j % 4)})
            ]
            rows += [
                (r["symbol"], s, f"2029-{x + 1:02d}-15", k, rt, 1.0, 1.1)
                for x in range(3)
                for k in STRIKES
                for rt in ("CALL", "PUT")
            ]
            c.executemany("INSERT OR IGNORE INTO eod_chain_quotes VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
        c.execute(
            "INSERT INTO eod_chain_paths VALUES (?, ?, ?, ?, 'complete')",
            (r["symbol"], r["expiration"], r["start"], r["through"]),
        )
    c.commit()
    c.close()
    prices = {s: _bars("2016-06-01", "2018-06-29", seed=j) for j, s in enumerate(SYMS)}
    clear = ["2017-01-20", "2017-04-20", "2017-07-20", "2017-10-20", "2018-01-20", "2018-07-20"]
    dates = {s: clear for s in SYMS}
    dates[SYMS[0]] = [*clear, "2018-03-22"]  # inside both trades
    dates[SYMS[1]] = [*clear, "2018-05-10"]  # in the second month, after the exit and before the expiry
    (tmp_path / "path_requests.json").write_text(json.dumps({"requests": reqs}), encoding="utf-8")
    (tmp_path / "prices.json").write_text(json.dumps(prices), encoding="utf-8")
    (tmp_path / "reports.json").write_text(json.dumps({"dates": dates}), encoding="utf-8")
    return Inputs(tmp_path / "path_requests.json"), db


def test_the_study_does_not_go_quiet(tmp_path):
    inputs, db = _small_store(tmp_path)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item178-stall") as rep:
                m.trades(inputs, conn, rep, quality=None, rate=lambda d: 0.01)
        finally:
            conn.close()
    guard.assert_quiet()


def test_the_whole_study_writes_a_result_the_queue_can_record(tmp_path):
    inputs, db = _small_store(tmp_path)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item178-e2e") as rep:
            got = m.trades(inputs, conn, rep, quality=None, rate=lambda d: 0.01)
            phases = {p["name"]: p for p in rep.doc["phases"]}
    finally:
        conn.close()
    assert phases["names"]["done"] == phases["names"]["total"] == 20
    assert got.extra["skips"] == {"a report in the trade": 2}
    months = got.extra["months"]
    assert [len(x["names"]) for x in months] == [9, 9]
    assert {n["symbol"]: n["reports"] for n in months[1]["names"]}[SYMS[1]] == "tail"
    assert all(n["trade"]["entry"] == x["entry"] > n["at_signal"]["entry"] == x["signal"]
               for x in months for n in x["names"])  # fmt: skip
    assert all(len(got.model[a]) == 2 and got.model[a][0]["names"] == 3 for a in m.ARMS)
    assert got.mid["strike"][0]["net"] > got.model["strike"][0]["net"]
    doc = json.loads(json.dumps(m.result_doc(got.model, extra=got.extra, vix={}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["verdict"] == {a: "no verdict" for a in m.ARMS}
    assert set(doc["files"]) == {"prices.json", "reports.json"} and doc["forecast_error"]["n"] == 18


def test_the_plan_and_the_smoke_run_from_the_command_line(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path)
    prices = json.loads((tmp_path / "prices.json").read_text(encoding="utf-8"))
    reports = json.loads((tmp_path / "reports.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(m.common.paths, "results_dir", lambda: tmp_path / "results")
    monkeypatch.setattr(m.chainsource, "chain_store", lambda: sqlite3.connect(db))
    monkeypatch.setattr(m.common, "rate_reader", lambda days: lambda d: 0.01)
    monkeypatch.setattr(m, "read_prices", lambda: prices)
    monkeypatch.setattr(m, "fetch_reports", lambda names: reports)
    monkeypatch.setattr(m, "read_quality", lambda: None)
    monkeypatch.setattr(m.volindex, "closes", lambda name: {})
    assert m.main(["plan"]) == 0
    out = tmp_path / "results" / "research" / "item178"
    planned = json.loads((out / "path_requests.json").read_text(encoding="utf-8"))["requests"]
    assert len(planned) == len(m.NAMES) * len(m.monthly_expiries())
    assert {"prices.json", "reports.json"} <= {f.name for f in out.iterdir()}
    (out / "path_requests.json").write_text(
        json.dumps({"requests": [dict(zip(("symbol", "expiration", "start", "through"), k, strict=True))
                                 for k in inputs.keys]}), encoding="utf-8",
    )  # fmt: skip
    assert m.main(["study", "--smoke"]) == 0
    doc = json.loads((out / "smoke.json").read_text(encoding="utf-8"))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert doc["smoke"] is True and studyresult.problems(doc, rule) == []
    assert doc["inputs"]["paths"] == 20 and all(doc["arms"][a]["n"] == 2 for a in m.ARMS)
    assert m.main(["study"]) == 0
    assert (out / "results.json").exists() and (out / "trades.jsonl").exists()
