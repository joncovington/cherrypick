"""Item 167's script (meic_defense_fly_item167.py): invented trades and minute paths only, walked by
MEIC's own evaluator; the store is never read."""

from __future__ import annotations

import importlib.util
import json
import math
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from cherrypick.core import fees, progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "meic_defense_fly_item167",
    Path(__file__).resolve().parents[1] / "scripts" / "meic_defense_fly_item167.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

ET = ZoneInfo("America/New_York")
DAY = "2024-03-01"
MEIC_EXAMPLE = Path(__file__).resolve().parents[2] / "meic" / "config.example.json"


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    rows = [
        {"date": f"2024-01-{d:02d}", "net": 1.0, "bp": 100.0, "days": 1, "rate": 0.0, "financed": 0.0}
        for d in range(2, 9)
    ]
    doc = json.loads(json.dumps(m.result_doc({"chris": rows}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_smokes_then_studies():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


PM200 = {"stop_trigger_ratio": 2.0, "per_side_stop_management": True, "wing_width_points": 10}


def test_the_arms_are_built_on_pm200_and_hold_differs_only_in_the_stop():
    reg = m.study_registry({"profiles": {"pm-200": dict(PM200)}})["profiles"]
    live, hold = reg["live"], reg["hold"]
    assert (live["paper_entry_window_start"], live["entry_window_end"]) == ("14:00", "14:30")
    assert live["daily_ic_trade_target"] == 1 and live["stop_resting"] is True
    assert live["per_side_stop_management"] is True and hold["per_side_stop_management"] is False
    assert {k: v for k, v in hold.items() if k != "per_side_stop_management"} == {
        k: v for k, v in live.items() if k != "per_side_stop_management"
    }
    assert m.JUDGED == ("chris",) and m.REPLAYED == ("live", "hold")


@pytest.mark.parametrize("change", [{"stop_trigger_ratio": 1.0}, {"per_side_stop_management": False}])
def test_a_changed_pm200_is_refused(change):
    with pytest.raises(SystemExit):
        m.study_registry({"profiles": {"pm-200": {**PM200, **change}}})


# --------------------------------------------------------------------------- the fly
def test_each_placement_sets_its_strikes_toward_the_money():
    p = m.PLACEMENTS
    assert m.fly_strikes("put", 5000.0, p["chris"]) == (5005.0, 4975.0, 4945.0)
    assert m.fly_strikes("call", 5050.0, p["chris"]) == (5045.0, 5075.0, 5105.0)
    assert m.fly_strikes("put", 5000.0, p["wing-at-short"]) == (5000.0, 4970.0, 4940.0)
    assert m.fly_strikes("put", 5000.0, p["wide50"]) == (5005.0, 4955.0, 4905.0)
    assert m.fly_strikes("put", 5000.0, p["body-inside"]) == (5025.0, 4995.0, 4965.0)
    assert m.fly_strikes("put", 5000.0, p["body-toward"]) == (5035.0, 5005.0, 4975.0)
    assert m.fly_strikes("call", 5050.0, p["body-inside"]) == (5025.0, 5055.0, 5085.0)


def _q(bid, ask):
    return {"bid": bid, "ask": ask, "mid": round((bid + ask) / 2, 4)}


#: Put quotes on the 5-point grid, worth more nearer the money (spot 5025).
def _book(spot=5025.0, right="P"):
    out = {}
    for k in range(4800, 5255, 5):
        intrinsic = max(k - spot, 0.0) if right == "P" else max(spot - k, 0.0)
        dist = abs(k - spot)
        v = intrinsic + 0.05 + 8.0 * math.exp(-dist / 25.0)  # convex in strike, so a fly costs something
        out[float(k)] = _q(round(v - 0.05, 2), round(v + 0.05, 2))
    return out


def _sample(hhmm, spot=5025.0, **over):
    h, mm = hhmm.split(":")
    ts = datetime(2024, 3, 1, int(h), int(mm), tzinfo=ET).timestamp()
    s = {"ts": ts, "expiration": DAY, "underlying_price": spot, "puts": _book(spot, "P"),
         "calls": _book(spot, "C")}  # fmt: skip
    s.update(over)
    return s


def test_the_fly_fills_at_mid_plus_slippage_with_core_fees():
    s = _sample("14:30", 5010.0)
    got = m.buy_fly(s, "put", 5000.0, m.PLACEMENTS["chris"], None)
    qs = [s["puts"][k] for k in (5005.0, 4975.0, 4945.0)]
    assert got["debit"] == pytest.approx(qs[0]["mid"] - 2 * qs[1]["mid"] + qs[2]["mid"])
    assert got["slip"] == fees.slippage_dollars([qs[0], qs[1], qs[1], qs[2]], 1, {}, symbol="SPX")
    assert got["fee"] == fees.ic_open_fee("SPX", 1, legs=4, sell_legs=2, ndigits=4)


def test_a_fly_with_a_leg_not_two_sided_is_unpriced():
    s = _sample("14:30", 5010.0)
    s["puts"][4975.0] = {"bid": None, "ask": 1.0}
    assert m.buy_fly(s, "put", 5000.0, m.PLACEMENTS["chris"], None) == {"skip": "a leg not two-sided"}


def test_a_fly_over_the_cap_is_refused():
    s = _sample("14:30", 5010.0)
    assert m.buy_fly(s, "put", 5000.0, m.PLACEMENTS["chris"], 0.01) == {"refused": "over the cap"}
    assert "legs" in m.buy_fly(s, "put", 5000.0, m.PLACEMENTS["chris"], 50.0)


def test_the_cap_reads_the_fill_with_its_slippage():
    s = _sample("14:30", 5010.0)
    got = m.buy_fly(s, "put", 5000.0, m.PLACEMENTS["chris"], None)
    between = got["debit"] + got["slip"] / 200.0  # above mid, under mid plus slippage
    assert m.buy_fly(s, "put", 5000.0, m.PLACEMENTS["chris"], between) == {"refused": "over the cap"}


def test_the_fly_settles_at_intrinsic_with_five_dollars_a_strike_in_the_money():
    fly = {"legs": [(5005.0, 1), (4975.0, -2), (4945.0, 1)], "right": "P", "debit": 2.0, "slip": 3.0,
           "fee": 4.0}  # fmt: skip
    got = m.settle_fly(fly, 4975.0)
    assert got["net"] == pytest.approx((30.0 - 2.0) * 100 - 3.0 - 4.0 - fees.ic_expire_fee(1))
    assert m.settle_fly(fly, 5100.0)["net"] == pytest.approx(-200.0 - 7.0)


def test_the_trigger_is_halfway_from_the_entry_spot_and_only_on_an_open_side():
    r = {"put_strike": 5000.0, "call_strike": 5050.0}
    assert m.threatened(r, 5025.0, 5012.5, True, True) == "put"
    assert m.threatened(r, 5025.0, 5013.0, True, True) is None
    assert m.threatened(r, 5025.0, 5012.0, False, True) is None
    assert m.threatened(r, 5025.0, 5037.5, True, True) == "call"


# --------------------------------------------------------------------------- the walk
@pytest.fixture
def meic(monkeypatch):
    pytest.importorskip("cherrypick.meic.paper")
    monkeypatch.setenv("MEIC_CONFIG", str(MEIC_EXAMPLE))
    return m.Meic(registry=m.study_registry({"profiles": {"pm-200": dict(PM200)}}))


TRADE = {
    "ic_order_id": "t1", "trade_date": DAY, "symbol": "SPX", "put_strike": 5000.0, "call_strike": 5050.0,
    "wing_width": 10.0, "put_symbol": ".SPXW240301P5000", "call_symbol": ".SPXW240301C5050",
    "long_put_symbol": ".SPXW240301P4990", "long_call_symbol": ".SPXW240301C5060",
    "put_credit": 0.6, "call_credit": 0.4, "net_credit": 1.0, "quantity": 1, "put_wing": 10.0,
    "call_wing": 10.0, "stop_trigger_original": 2.0, "entry_time": f"{DAY} 14:10:00-05:00",
}  # fmt: skip


def _leg(hhmm, spot, put=(0.5, 0.6, 0.05, 0.1), call=(0.3, 0.4, 0.05, 0.1)):
    """A minute: the condor's four legs as given, every other strike from `_book`."""
    s = _sample(hhmm, spot)
    s["puts"].update({5000.0: _q(*put[:2]), 4990.0: _q(*put[2:])})
    s["calls"].update({5050.0: _q(*call[:2]), 5060.0: _q(*call[2:])})
    return s


CALM = [_leg("14:10", 5025.0), _leg("14:30", 5025.0), _leg("15:00", 5025.0)]
#: Spot halfway to the put at 14:30 while its spread is still under the stop; it stops at 14:40.
DROP = [
    _leg("14:10", 5025.0),
    _leg("14:30", 5012.0, put=(1.0, 1.2, 0.1, 0.2)),
    _leg("14:40", 4998.0, put=(2.6, 2.8, 0.3, 0.4)),
    _leg("15:00", 4990.0, put=(9.0, 9.4, 0.5, 0.6)),
]
#: The put spread runs through its stop in the same minute spot reaches halfway.
STOP_AT_TRIGGER = [
    _leg("14:10", 5025.0),
    _leg("14:30", 5012.0, put=(2.6, 2.8, 0.3, 0.4)),
    _leg("15:00", 5025.0),
]


def test_a_calm_session_is_never_threatened(meic):
    assert m.walk(dict(TRADE), CALM, 5030.0, "live", meic)["trigger"] is None


def test_the_trigger_fires_once_at_the_first_halfway_minute(meic):
    got = m.walk(dict(TRADE), DROP, 4980.0, "live", meic)
    assert got["trigger"]["side"] == "put" and got["trigger"]["at"] == "14:30"
    assert got["stops"] == 1  # live's stop still fires later; the fly is kept through it


def test_a_side_that_stops_in_the_trigger_minute_is_not_defended(meic):
    assert m.walk(dict(TRADE), STOP_AT_TRIGGER, 5030.0, "live", meic)["trigger"] is None


def test_hold_is_walked_without_stops(meic):
    got = m.walk(dict(TRADE), DROP, 4980.0, "hold", meic)
    assert got["stops"] == 0 and got["trigger"]["side"] == "put" and got["trigger"]["at"] == "14:30"


def test_the_defense_is_kept_through_the_stop_to_the_close(meic):
    w = m.walk(dict(TRADE), DROP, 4975.0, "live", meic)
    d = m.defend(w["trigger"], TRADE, 4975.0, m.PLACEMENTS["chris"], capped=False)
    # Settled at the fly's body: the near wing is 30 points in the money.
    assert d["side"] == "put" and d["fly"]["net"] > 2000.0
    capped = m.defend(w["trigger"], TRADE, 4975.0, m.PLACEMENTS["chris"], capped=True)
    assert capped == {"none": "over the cap"}  # the fly costs more than the condor's $1 credit


# --------------------------------------------------------------------------- the box condor
def _box_day(fill_spot=5025.0, reach=True):
    """09:30 at spot 5025 (the straddle there), then a run toward the call edge that fills at 10:00."""
    s0 = _sample("09:30", 5025.0)
    s0["calls"][5025.0], s0["puts"][5025.0] = _q(9.9, 10.1), _q(9.9, 10.1)  # EM = 0.85 x 20 = 17
    s1, s2 = _sample("10:00", fill_spot), _sample("15:00", 5025.0)

    def legs(s, short):
        # natural credit: 2 x (short bid - 0.1); 5.0 reaches the $4 limit, 1.0 does not
        for k, v in ((4995.0, short), (4975.0, (0.05, 0.1)), (5050.0, short), (5070.0, (0.05, 0.1))):
            (s["puts"] if k < 5025 else s["calls"])[k] = _q(*v)

    legs(s0, (0.6, 0.7))
    legs(s1, (2.6, 2.7) if reach else (0.6, 0.7))
    legs(s2, (0.6, 0.7))
    return [s0, s1, s2]


def test_the_box_sits_at_the_prior_close_plus_and_minus_the_expected_move():
    got = m.box_entry(_box_day(), 5022.0)
    r = got["row"]
    assert m.hhmm(got["fill"]["ts"]) == "10:00"
    # Edges 5022 -/+ 1.4 x 17 = 4998.2 / 5045.8: the first strikes at or beyond them, 20 wide.
    assert (r["put_strike"], r["call_strike"], r["wing_width"]) == (4995.0, 5050.0, 20.0)
    assert r["net_credit"] == 4.0 and r["em"] == pytest.approx(17.0)


def test_the_box_rests_at_its_limit_and_a_session_that_never_reaches_it_is_not_filled():
    assert m.box_entry(_box_day(reach=False), 5022.0) == {"skip": "not filled"}
    assert m.box_entry(_box_day(), None) == {"skip": "no prior close"}


def test_the_box_settles_held_to_the_close_without_a_stop():
    r = {"put_strike": 5005.0, "call_strike": 5040.0, "net_credit": 4.0, "wing_width": 20.0}
    inside = m.box_settle(r, 5020.0)
    assert inside["net"] == pytest.approx(
        400.0 - fees.ic_open_fee("SPX", 1, legs=4, sell_legs=2, ndigits=4), abs=0.01
    )
    assert inside["bp"] == 1600.0
    assert m.box_settle(r, 4900.0)["net"] < -1500.0


# --------------------------------------------------------------------------- the paired rule
def _rows(days, net, defended=True):
    return [{"date": d, "net": net(i), "bp": 1000.0, "days": 1, "rate": 0.0, "defended": defended}
            for i, d in enumerate(days)]  # fmt: skip


DAYS = [f"{y}-0{mo}-1{k}" for y in (2021, 2024) for mo in range(1, 10) for k in range(10)]


def test_the_paired_rule_needs_a_gain_over_live_in_both_halves():
    live = _rows(DAYS, lambda i: 0.0)
    assert m.judge_paired(_rows(DAYS, lambda i: 1.0 + (i % 3)), live, m.PAIRED_RULE)["verdict"] == m.PASS
    early = m.judge_paired(_rows(DAYS, lambda i: (3.0 + i % 3) if i < 90 else -0.5), live, m.PAIRED_RULE)
    assert early["window"]["mean"] > 0 and early["verdict"] == m.FAIL


@pytest.mark.parametrize(
    ("bars", "pair", "word"),
    [("pass", "pass", "pass"), ("pass", "fail", "fail"), ("fail", "pass", "fail"),
     ("pass", "no verdict", "no verdict"), ("no verdict", "pass", "no verdict")],
)  # fmt: skip
def test_a_pass_needs_both_literals(bars, pair, word):
    assert m.combine(bars, pair) == word


def _extra(defended, mismatch=()):
    return {
        "live": _rows(DAYS, lambda i: 0.0),
        "counts": {"chris": {"defended": defended, "not threatened": 0, "unpriced": 0, "over the cap": 0}},
        "reproduced": {"mismatch": {"live": list(mismatch), "hold": []}},
        "beside_arms": {
            "live": _rows(DAYS, lambda i: 0.0),
            "chris-uncapped": _rows(DAYS, lambda i: 2.0 + i % 3),
        },
    }


def test_a_good_overlay_passes_and_only_chris_is_judged():
    doc = m.result_doc({"chris": _rows(DAYS, lambda i: 30.0 + 5 * (i % 3))}, extra=_extra(150))
    assert set(doc["verdict"]) == {"chris"} and doc["verdict"]["chris"] == m.PASS
    assert doc["beside"]["chris-uncapped"]["reported"] == "never judged"
    assert "chris-uncapped" in doc["beside_paired"]


def test_too_few_flies_is_no_verdict():
    doc = m.result_doc({"chris": _rows(DAYS, lambda i: 30.0 + 5 * (i % 3))}, extra=_extra(99))
    assert (
        doc["verdict"]["chris"] == m.NO_VERDICT
        and "99 sessions defended, under 100" in doc["arms"]["chris"]["why"]
    )


def test_too_many_unpriced_flies_is_no_verdict():
    extra = _extra(150)
    extra["counts"]["chris"].update(unpriced=20)  # 20 of 170 triggered: over a tenth
    doc = m.result_doc({"chris": _rows(DAYS, lambda i: 30.0 + 5 * (i % 3))}, extra=extra)
    assert doc["verdict"]["chris"] == m.NO_VERDICT and "could not be priced" in doc["arms"]["chris"]["why"]
    extra["counts"]["chris"].update(unpriced=10)
    assert (
        m.result_doc({"chris": _rows(DAYS, lambda i: 30.0 + 5 * (i % 3))}, extra=extra)["verdict"]["chris"]
        == m.PASS
    )


def test_a_smoke_with_triggers_and_no_priced_fly_refuses():
    with pytest.raises(SystemExit):
        m.refuse_a_smoke_with_no_fly({"chris-uncapped": {"defended": 0, "unpriced": 3}})
    m.refuse_a_smoke_with_no_fly({"chris-uncapped": {"defended": 1, "unpriced": 3}})
    m.refuse_a_smoke_with_no_fly({"chris-uncapped": {"defended": 0, "unpriced": 0}})


def test_the_paired_read_carries_its_detectable_effect():
    got = m.paired(_rows(DAYS, lambda i: 1.0 + (i % 3)), _rows(DAYS, lambda i: 0.0))
    assert isinstance(got["mde"], dict) and got["mde"]


def test_a_session_the_walk_does_not_reproduce_leaves_the_overlay_no_verdict():
    doc = m.result_doc({"chris": _rows(DAYS, lambda i: 30.0 + 5 * (i % 3))}, extra=_extra(150, [DAYS[3]]))
    assert doc["verdict"]["chris"] == m.NO_VERDICT
    assert "did not reproduce live on 1 sessions" in doc["arms"]["chris"]["why"]


# --------------------------------------------------------------------------- the run
def _days(n):
    return [f"2024-{1 + i // 28:02d}-{1 + i % 28:02d}" for i in range(n)]


def _run(days, walked_net, path):
    ledger = [
        {**TRADE, "arm": a, "trade_date": d, "ic_order_id": f"{a}-{d}"} for d in days for a in m.REPLAYED
    ]
    sessions = {a: {d: {"net": walked_net[a][d], "fees": 8.0, "trades": 1} for d in days} for a in m.REPLAYED}
    return {
        "run_id": "r1", "store": "SPX-60s-full.db", "data_fingerprint": "f", "sessions": sessions,
        "ledger": ledger, "stored": list(days), "refused": {}, "vix_fallback_sessions": 0,
        "closes": dict.fromkeys(days, 4975.0), "paths": dict.fromkeys(days, path),
    }  # fmt: skip


@pytest.fixture
def flat_rate(monkeypatch):
    monkeypatch.setattr(m.common, "rate_reader", lambda stale: lambda day: 0.0)


def _fills(run, tmp_path, meic):
    inputs, conn = m.RunSource().open(tmp_path, False)
    inputs.run = run
    try:
        with progress.Reporter("item167-test") as rep:
            return m.trades(inputs, conn, rep, meic=meic)
    finally:
        conn.close()


def _walked(days, meic, path, close=4975.0):
    return {a: {d: m.walk({**TRADE, "trade_date": d}, path, close, a, meic)["net"] for d in days}
            for a in m.REPLAYED}  # fmt: skip


def test_the_whole_study_pairs_each_overlay_with_live_on_the_same_sessions(tmp_path, flat_rate, meic):
    days = _days(4)
    fills = _fills(_run(days, _walked(days, meic, DROP), DROP), tmp_path, meic)
    assert fills.extra["reproduced"]["mismatch"] == {"live": [], "hold": []}
    live = {r["date"]: r for r in fills.extra["live"]}
    unc = fills.extra["beside_arms"]["chris-uncapped"]
    assert [r["date"] for r in unc] == days and all(r["defended"] for r in unc)
    assert all(r["net"] > live[r["date"]]["net"] for r in unc)  # settled at the fly's body
    assert fills.extra["counts"]["chris"]["over the cap"] == 4
    assert [r["net"] for r in fills.model["chris"]] == [live[d]["net"] for d in days]
    doc = json.loads(json.dumps(m.result_doc(fills.model, extra=fills.extra), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["verdict"] == {"chris": m.NO_VERDICT}


def test_a_runner_net_off_by_two_cents_is_a_mismatch(tmp_path, flat_rate, meic):
    days = _days(3)
    walked = _walked(days, meic, DROP)
    walked["live"][days[1]] += 0.02
    fills = _fills(_run(days, walked, DROP), tmp_path, meic)
    assert fills.extra["reproduced"]["mismatch"]["live"] == [days[1]]


def test_the_study_does_not_go_quiet(tmp_path, flat_rate, meic):
    days = _days(150)
    with StallGuard(limit=5 * STEP) as guard:
        _fills(
            _run(
                days,
                _walked(days[:1], meic, CALM, 5030.0) and {a: dict.fromkeys(days, 0.0) for a in m.REPLAYED},
                CALM,
            ),
            tmp_path,
            meic,
        )
    guard.assert_quiet()
