"""Item 168's script (meic_defense_fly_late_item168.py): invented trades and minute paths only, walked by
MEIC's own evaluator; the store is never read."""

from __future__ import annotations

import importlib.util
import json
import math
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from cherrypick.core import progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "meic_defense_fly_late_item168",
    Path(__file__).resolve().parents[1] / "scripts" / "meic_defense_fly_late_item168.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

ET = ZoneInfo("America/New_York")
DAY = "2024-03-01"
MEIC_EXAMPLE = Path(__file__).resolve().parents[2] / "meic" / "config.example.json"
PM200 = {"stop_trigger_ratio": 2.0, "per_side_stop_management": True, "wing_width_points": 10}


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)
    assert m.RULE["holm"]["bars"] == ["capital"] and m.RULE["tail"]["seed"] == 168


def test_the_result_is_one_the_queue_can_record():
    rows = [
        {"date": f"2024-01-{d:02d}", "net": 1.0, "bp": 100.0, "days": 1, "rate": 0.0, "financed": 0.0}
        for d in range(2, 9)
    ]
    doc = json.loads(json.dumps(m.result_doc({a: rows for a in m.JUDGED}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_smokes_then_studies():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


def test_two_placements_are_judged_and_wing_at_short_is_gone():
    assert m.JUDGED == ("chris", "body-toward")
    assert "wing-at-short" not in m.PLACEMENTS
    names = [o[0] for o in m.overlays()]
    assert names[:2] == ["chris", "body-toward"] and len(names) == len(set(names))
    assert "chris@late75/uncapped" in names and "body-toward@any75/cap10" in names
    assert "wide50" in names and "body-inside" in names


@pytest.mark.parametrize("change", [{"stop_trigger_ratio": 1.0}, {"per_side_stop_management": False}])
def test_a_changed_pm200_is_refused(change):
    with pytest.raises(SystemExit):
        m.study_registry({"profiles": {"pm-200": {**PM200, **change}}})


# --------------------------------------------------------------------------- the trigger and cap
def test_the_trigger_reads_its_share_of_the_way_to_the_short():
    r = {"put_strike": 5000.0, "call_strike": 5050.0}
    assert m.threatened(r, 5025.0, 5006.25, True, True, 0.75) == "put"
    assert m.threatened(r, 5025.0, 5006.5, True, True, 0.75) is None
    assert m.threatened(r, 5025.0, 5000.0, True, True, 1.0) == "put"
    assert m.threatened(r, 5025.0, 5043.75, True, True, 0.75) == "call"
    assert m.threatened(r, 5025.0, 5000.0, False, True, 0.75) is None


def test_the_cap_is_a_share_of_the_fly_wing_width():
    assert m.cap_for(m.PLACEMENTS["chris"], "cap10") == pytest.approx(3.0)
    assert m.cap_for(m.PLACEMENTS["wide50"], "cap10") == pytest.approx(5.0)
    assert m.cap_for(m.PLACEMENTS["chris"], "cap7.5") == pytest.approx(2.25)
    assert m.cap_for(m.PLACEMENTS["chris"], "uncapped") is None


def _q(bid, ask):
    return {"bid": bid, "ask": ask, "mid": round((bid + ask) / 2, 4)}


def _book(spot=5025.0, right="P"):
    out = {}
    for k in range(4800, 5255, 5):
        intrinsic = max(k - spot, 0.0) if right == "P" else max(spot - k, 0.0)
        v = intrinsic + 0.05 + 8.0 * math.exp(-abs(k - spot) / 25.0)
        out[float(k)] = _q(round(v - 0.05, 2), round(v + 0.05, 2))
    return out


def _sample(hhmm, spot=5025.0):
    h, mm = hhmm.split(":")
    ts = datetime(2024, 3, 1, int(h), int(mm), tzinfo=ET).timestamp()
    return {"ts": ts, "expiration": DAY, "underlying_price": spot, "puts": _book(spot, "P"),
            "calls": _book(spot, "C")}  # fmt: skip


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
    s = _sample(hhmm, spot)
    s["puts"].update({5000.0: _q(*put[:2]), 4990.0: _q(*put[2:])})
    s["calls"].update({5050.0: _q(*call[:2]), 5060.0: _q(*call[2:])})
    return s


CALM = [_leg("14:10", 5025.0), _leg("14:30", 5025.0), _leg("15:00", 5025.0)]
#: Three quarters of the way to the put at 14:30 and again at 15:10, the spread under the stop both times.
EARLY_AND_LATE = [
    _leg("14:10", 5025.0),
    _leg("14:30", 5006.0, put=(1.0, 1.2, 0.1, 0.2)),
    _leg("14:50", 5020.0),
    _leg("15:10", 5005.0, put=(1.0, 1.2, 0.1, 0.2)),
    _leg("15:30", 5004.0, put=(1.1, 1.3, 0.1, 0.2)),
]


def test_a_calm_session_never_triggers(meic):
    w = m.walk(dict(TRADE), CALM, 5030.0, "live", meic)
    assert all(m.first_trigger(TRADE, w, t) is None for t in m.TRIGGERS.values())


def test_the_late_trigger_waits_for_three_oclock_and_any75_does_not(meic):
    w = m.walk(dict(TRADE), EARLY_AND_LATE, 5010.0, "live", meic)
    assert m.first_trigger(TRADE, w, m.TRIGGERS["any75"])["at"] == "14:30"
    late = m.first_trigger(TRADE, w, m.TRIGGERS["late75"])
    assert late["side"] == "put" and late["at"] == "15:10"
    assert m.first_trigger(TRADE, w, m.TRIGGERS["late100"]) is None  # spot never reached the short


def test_the_walk_money_is_item_167s(meic):
    got = m.walk(dict(TRADE), EARLY_AND_LATE, 5010.0, "live", meic)
    theirs = m.base.walk(dict(TRADE), EARLY_AND_LATE, 5010.0, "live", meic)
    assert (got["net"], got["fees"], got["stops"]) == (theirs["net"], theirs["fees"], theirs["stops"])


def test_a_fly_over_its_width_cap_is_refused_and_one_under_is_bought(meic, monkeypatch):
    w = m.walk(dict(TRADE), EARLY_AND_LATE, 4975.0, "live", meic)
    trig = m.first_trigger(TRADE, w, m.TRIGGERS["late75"])
    bought = m.defend(trig, TRADE, 4975.0, m.PLACEMENTS["chris"], "uncapped")
    assert bought["side"] == "put" and bought["at"] == "15:10" and bought["fly"]["net"] > 0
    share = bought["fly"]["debit"] / 100.0 / m.PLACEMENTS["chris"]["width"]  # the mid's share of 30
    monkeypatch.setitem(m.CAPS, "cap10", share * 0.9)
    assert m.defend(trig, TRADE, 4975.0, m.PLACEMENTS["chris"], "cap10") == {"none": "over the cap"}
    monkeypatch.setitem(m.CAPS, "cap10", share * 3)
    assert "fly" in m.defend(trig, TRADE, 4975.0, m.PLACEMENTS["chris"], "cap10")


# --------------------------------------------------------------------------- the box condor
def _box_day(open_spot, prev_close_far=True):
    """09:30 at `open_spot` with its straddle there (EM 17), legs rich enough to fill at 10:00."""
    s0 = _sample("09:30", open_spot)
    k = float(round(open_spot / 5) * 5)
    s0["calls"][k], s0["puts"][k] = _q(9.9, 10.1), _q(9.9, 10.1)
    s1 = _sample("10:00", open_spot)
    lo, hi = open_spot - 1.4 * 17.0, open_spot + 1.4 * 17.0
    ps, cs = math.floor(lo / 5) * 5.0, math.ceil(hi / 5) * 5.0
    for s, rich in ((s0, False), (s1, True)):
        for strike, side in ((ps, "puts"), (cs, "calls")):
            s[side][strike] = _q(2.6, 2.7) if rich else _q(0.6, 0.7)
        s["puts"][ps - 20], s["calls"][cs + 20] = _q(0.05, 0.1), _q(0.05, 0.1)
    return [s0, s1, _sample("15:00", open_spot)], ps, cs


def test_the_box_is_centred_on_the_open_not_the_prior_close():
    samples, ps, cs = _box_day(5060.0)
    got = m.box_entry(samples)
    r = got["row"]
    assert (r["put_strike"], r["call_strike"]) == (ps, cs)
    assert r["put_strike"] < 5060.0 < r["call_strike"]
    assert m.base.hhmm(got["fill"]["ts"]) == "10:00"


# --------------------------------------------------------------------------- the verdict
def _rows(days, net, defended=True):
    return [{"date": d, "net": net(i), "bp": 1000.0, "days": 1, "rate": 0.0, "defended": defended}
            for i, d in enumerate(days)]  # fmt: skip


DAYS = [f"{y}-0{mo}-1{k}" for y in (2021, 2024) for mo in range(1, 10) for k in range(10)]


def _extra(defended, mismatch=()):
    return {
        "live": _rows(DAYS, lambda i: 0.0),
        "counts": {
            a: {"defended": defended, "not threatened": 0, "unpriced": 0, "over the cap": 0} for a in m.JUDGED
        },  # fmt: skip
        "reproduced": {"mismatch": {"live": list(mismatch), "hold": []}},
        "beside_arms": {
            "live": _rows(DAYS, lambda i: 0.0),
            "chris@late75/uncapped": _rows(DAYS, lambda i: 2.0 + i % 3),
        },  # fmt: skip
    }


GOOD = {a: _rows(DAYS, lambda i: 30.0 + 5 * (i % 3)) for a in m.JUDGED}


def test_good_overlays_pass_and_only_the_two_are_judged():
    doc = m.result_doc(GOOD, extra=_extra(150))
    assert doc["verdict"] == {"chris": m.PASS, "body-toward": m.PASS}
    assert doc["beside"]["chris@late75/uncapped"]["reported"] == "never judged"
    assert "holm" in doc["arms"]["chris"]


def test_too_few_flies_is_no_verdict():
    doc = m.result_doc(GOOD, extra=_extra(99))
    assert doc["verdict"]["chris"] == m.NO_VERDICT
    assert "99 sessions defended, under 100" in doc["arms"]["chris"]["why"]


def test_a_session_the_walk_does_not_reproduce_leaves_both_no_verdict():
    doc = m.result_doc(GOOD, extra=_extra(150, [DAYS[3]]))
    assert set(doc["verdict"].values()) == {m.NO_VERDICT}


def test_a_smoke_with_triggers_and_no_priced_fly_refuses():
    with pytest.raises(SystemExit):
        m.refuse_a_smoke_with_no_fly({"body-toward@late75/uncapped": {"defended": 0, "unpriced": 3}})
    m.refuse_a_smoke_with_no_fly({"chris@late75/uncapped": {"defended": 1, "unpriced": 3}})


# --------------------------------------------------------------------------- the run
def _days(n):
    return [f"2024-{1 + i // 28:02d}-{1 + i % 28:02d}" for i in range(n)]


def _run(days, walked_net, path, close=4975.0):
    ledger = [
        {**TRADE, "arm": a, "trade_date": d, "ic_order_id": f"{a}-{d}"} for d in days for a in m.REPLAYED
    ]
    sessions = {a: {d: {"net": walked_net[a][d], "fees": 8.0, "trades": 1} for d in days} for a in m.REPLAYED}
    return {
        "run_id": "r1", "store": "SPX-60s-full.db", "data_fingerprint": "f", "sessions": sessions,
        "ledger": ledger, "stored": list(days), "refused": {}, "vix_fallback_sessions": 0,
        "closes": dict.fromkeys(days, close), "paths": dict.fromkeys(days, path),
    }  # fmt: skip


@pytest.fixture
def flat_rate(monkeypatch):
    monkeypatch.setattr(m.common, "rate_reader", lambda stale: lambda day: 0.0)


def _fills(run, tmp_path, meic):
    inputs, conn = m.RunSource().open(tmp_path, False)
    inputs.run = run
    try:
        with progress.Reporter("item168-test") as rep:
            return m.trades(inputs, conn, rep, meic=meic)
    finally:
        conn.close()


def _walked(days, meic, path, close=4975.0):
    return {a: {d: m.walk({**TRADE, "trade_date": d}, path, close, a, meic)["net"] for d in days}
            for a in m.REPLAYED}  # fmt: skip


def test_the_whole_study_pairs_each_overlay_with_live(tmp_path, flat_rate, meic):
    days = _days(4)
    fills = _fills(_run(days, _walked(days, meic, EARLY_AND_LATE), EARLY_AND_LATE), tmp_path, meic)
    assert fills.extra["reproduced"]["mismatch"] == {"live": [], "hold": []}
    live = {r["date"]: r for r in fills.extra["live"]}
    unc = fills.extra["beside_arms"]["chris@late75/uncapped"]
    assert all(r["defended"] for r in unc) and all(r["net"] > live[r["date"]]["net"] for r in unc)
    doc = json.loads(json.dumps(m.result_doc(fills.model, extra=fills.extra), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert set(doc["verdict"]) == set(m.JUDGED)


def test_a_runner_net_off_by_two_cents_is_a_mismatch(tmp_path, flat_rate, meic):
    days = _days(3)
    walked = _walked(days, meic, EARLY_AND_LATE)
    walked["live"][days[1]] += 0.02
    fills = _fills(_run(days, walked, EARLY_AND_LATE), tmp_path, meic)
    assert fills.extra["reproduced"]["mismatch"]["live"] == [days[1]]


def test_the_study_does_not_go_quiet(tmp_path, flat_rate, meic):
    days = _days(150)
    with StallGuard(limit=5 * STEP) as guard:
        _fills(_run(days, {a: dict.fromkeys(days, 0.0) for a in m.REPLAYED}, CALM, 5030.0), tmp_path, meic)
    guard.assert_quiet()
