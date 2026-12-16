"""Item 154's script (meic_stop_variants_item154.py): invented trades and minute paths only, walked by
MEIC's own evaluator; the store is never read."""

from __future__ import annotations

import importlib.util
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from cherrypick.core import progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "meic_stop_variants_item154",
    Path(__file__).resolve().parents[1] / "scripts" / "meic_stop_variants_item154.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

ET = ZoneInfo("America/New_York")
DAY = "2024-03-01"
MEIC_EXAMPLE = Path(__file__).resolve().parents[2] / "meic" / "config.example.json"


def test_the_declared_rule_is_complete():
    # Fails until the declaration fills every value of RULE.
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    # Fails until the declaration fills RULE. The queue records the verdict only from this shape, and
    # holds the smoke to it: a result outside it is a study recorded by hand.
    rows = [
        {"date": f"2024-01-{d:02d}", "net": 1.0, "bp": 100.0, "days": 1, "rate": 0.0, "financed": 0.0}
        for d in range(2, 9)
    ]
    doc = json.loads(json.dumps(m.result_doc({"arm": rows}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_smokes_then_studies():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


PM200 = {"stop_trigger_ratio": 2.0, "per_side_stop_management": True, "wing_width_points": 10}


def test_the_arms_are_built_on_pm200_and_differ_only_in_the_stop():
    reg = m.study_registry({"profiles": {"pm-200": dict(PM200)}})["profiles"]
    live = reg["live"]
    assert (live["paper_entry_window_start"], live["entry_window_end"]) == ("14:00", "14:30")
    assert live["daily_ic_trade_target"] == 1 and live["stop_resting"] is True
    assert {a: reg[a]["stop_trigger_ratio"] for a in m.STOPS} == {"s18": 1.8, "s22": 2.2}
    for a in m.STOPS:
        assert {k: v for k, v in reg[a].items() if k != "stop_trigger_ratio"} == {
            k: v for k, v in live.items() if k != "stop_trigger_ratio"
        }
    assert m.SURV_RATIO == 1.5 and m.JUDGED == ("s18", "s22", "surv", "short")


@pytest.mark.parametrize("change", [{"stop_trigger_ratio": 1.0}, {"per_side_stop_management": False}])
def test_a_changed_pm200_is_refused(change):
    with pytest.raises(SystemExit):
        m.study_registry({"profiles": {"pm-200": {**PM200, **change}}})


# --------------------------------------------------------------------------- the composer
@pytest.fixture
def meic(monkeypatch):
    # The composer walks MEIC's own evaluator. Backtest's CI job installs no strategy package, so these
    # tests run where MEIC is installed (every machine the study runs on) and skip where it is not.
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


def _q(bid, ask):
    return {"bid": bid, "ask": ask, "mid": round((bid + ask) / 2, 4)}


def _minute(hhmm, *, put=(0.5, 0.6, 0.05, 0.1), call=(0.3, 0.4, 0.05, 0.1)):
    h, mm = hhmm.split(":")
    ts = datetime(2024, 3, 1, int(h), int(mm), tzinfo=ET).timestamp()
    return {
        "ts": ts, "expiration": DAY, "underlying_price": 5025.0,
        "puts": {5000.0: _q(*put[:2]), 4990.0: _q(*put[2:])},
        "calls": {5050.0: _q(*call[:2]), 5060.0: _q(*call[2:])},
    }  # fmt: skip


#: The call side runs through 2.0x the credit at 14:20 (spread ask 2.3); at 14:30 the put side's spread
#: ask reaches 1.6: past the surviving side's 1.5x, short of live's 2.0x.
PATH = [
    _minute("14:10"),
    _minute("14:20", call=(2.4, 2.6, 0.3, 0.5)),
    _minute("14:30", put=(1.7, 1.8, 0.2, 0.3), call=(2.4, 2.6, 0.3, 0.5)),
    _minute("15:00"),
]
OPEN, ONE_SIDE, LEG, ITM = 6.8866, 1.4433, 0.72, 5.0


def test_live_is_walked_as_paper_books_it(meic):
    got = m.compose(dict(TRADE), PATH, 5030.0, "live", meic)
    # The call side's resting stop pays the spread's ask, past its limit; the put side settles worthless.
    assert got["pnl"] == pytest.approx((0.4 - 2.3) * 100 + 0.6 * 100)
    assert got["fees"] == pytest.approx(OPEN + ONE_SIDE)
    assert got["stops"] == 1 and got["net"] == pytest.approx(-130 - OPEN - ONE_SIDE, abs=0.01)


def test_the_surviving_side_stops_at_the_tighter_ratio_once_the_other_has_stopped(meic):
    got = m.compose(dict(TRADE), PATH, 5030.0, "surv", meic)
    assert got["stops"] == 2
    assert got["pnl"] == pytest.approx((0.4 - 2.3) * 100 + (0.6 - 1.6) * 100)
    assert got["fees"] == pytest.approx(OPEN + 2 * ONE_SIDE)


def test_the_surviving_side_is_not_tightened_before_a_side_stops(meic):
    calm_call = [PATH[0], _minute("14:30", put=(1.7, 1.8, 0.2, 0.3)), PATH[3]]
    assert m.compose(dict(TRADE), calm_call, 5030.0, "surv", meic)["stops"] == 0


def test_a_short_only_stop_buys_back_the_short_at_its_ask_and_holds_the_long(meic):
    otm = m.compose(dict(TRADE), PATH, 5030.0, "short", meic)
    assert otm["pnl"] == pytest.approx((0.4 - 2.6) * 100 + 0.6 * 100)
    assert otm["fees"] == pytest.approx(OPEN + LEG)
    itm = m.compose(dict(TRADE), PATH, 5070.0, "short", meic)
    # Past the long call's strike the held long is worth its intrinsic, uncapped, and pays settlement.
    assert itm["pnl"] == pytest.approx(otm["pnl"] + 10.0 * 100)
    assert itm["fees"] == pytest.approx(OPEN + LEG + ITM)


def test_a_trade_that_never_stops_settles_alike_under_every_rule(meic):
    calm = [_minute("14:10"), _minute("14:30"), _minute("15:00")]
    nets = {r: m.compose(dict(TRADE), calm, 5030.0, r, meic)["net"] for r in ("live", "surv", "short")}
    assert len(set(nets.values())) == 1 and nets["live"] == pytest.approx(100 - OPEN, abs=0.01)


def test_the_long_value_is_its_intrinsic_past_the_wing():
    assert m.long_value(TRADE, "put", 4980.0) == 10.0
    assert m.long_value(TRADE, "put", 5000.0) == 0.0
    assert m.long_value(TRADE, "call", 5075.0) == 15.0


# --------------------------------------------------------------------------- the run
def _days(n):
    return [f"2024-{1 + i // 28:02d}-{1 + i % 28:02d}" for i in range(n)]


def _run(days, live_net, *, refused=()):
    """An invented run: each replayed arm enters every session once; the runner's `live` net is
    `live_net(day)`. Every session's path is `PATH`, settled at 5030."""
    ledger = [
        {**TRADE, "arm": a, "trade_date": d, "ic_order_id": f"{a}-{d}"} for d in days for a in m.REPLAYED
    ]
    sessions = {a: {d: {"net": 10.0, "fees": 1.0, "trades": 1} for d in days} for a in m.REPLAYED}
    for d in days:
        sessions[m.LIVE][d] = {"net": live_net(d), "fees": OPEN + ONE_SIDE, "trades": 1}
    return {
        "run_id": "r1", "store": "SPX-60s-full.db", "data_fingerprint": "f", "sessions": sessions,
        "ledger": ledger, "stored": sorted([*days, *refused]),
        "refused": {d: "no_settle_price" for d in refused}, "vix_fallback_sessions": 0,
        "closes": dict.fromkeys(days, 5030.0), "paths": dict.fromkeys(days, PATH),
    }  # fmt: skip


@pytest.fixture
def flat_rate(monkeypatch):
    monkeypatch.setattr(m.common, "rate_reader", lambda stale: lambda day: 0.0)


LIVE_NET = round(-130 - OPEN - ONE_SIDE, 2)


def _fills(run, tmp_path, meic):
    inputs, conn = m.RunSource().open(tmp_path, False)
    inputs.run = run
    try:
        with progress.Reporter("item154-test") as rep:
            return m.trades(inputs, conn, rep, meic=meic)
    finally:
        conn.close()


def test_the_composed_arms_read_live_entries_and_live_is_reproduced(tmp_path, flat_rate, meic):
    fills = _fills(_run(_days(3), lambda d: LIVE_NET), tmp_path, meic)
    assert fills.extra["reproduced"]["mismatch"] == []
    assert [r["net"] for r in fills.model["surv"]] == [
        pytest.approx(-290 - OPEN - 2 * ONE_SIDE, abs=0.01)
    ] * 3
    assert [r["bp"] for r in fills.model["short"]] == [r["bp"] for r in fills.extra["live"]]


def test_a_session_the_composer_does_not_reproduce_leaves_the_composed_arms_no_verdict(
    tmp_path, flat_rate, meic
):
    days = _days(120)
    # Live as the composer walks it on each day (an event day force-closes), the runner's off by $5 once.
    walked = {d: m.compose({**TRADE, "trade_date": d}, PATH, 5030.0, "live", meic)["net"] for d in days}
    fills = _fills(_run(days, lambda d: walked[d] + (5.0 if d == days[7] else 0.0)), tmp_path, meic)
    assert fills.extra["reproduced"]["mismatch"] == [days[7]]
    doc = m.result_doc(fills.model, extra=fills.extra)
    for a in m.COMPOSED:
        assert doc["verdict"][a] == m.NO_VERDICT
        assert "did not reproduce live on 1 sessions" in doc["arms"][a]["why"]
    assert doc["paired"]["s18"]["verdict"] != m.NO_VERDICT or doc["paired"]["s18"]["window"]["n"] >= 100


# --------------------------------------------------------------------------- the paired rule
def _rows(days, net):
    return [{"date": d, "net": net(i)} for i, d in enumerate(days)]


def test_the_paired_rule_needs_a_gain_over_live_in_both_halves():
    days = [f"{y}-0{mo}-1{k}" for y in (2021, 2024) for mo in range(1, 10) for k in range(10)]
    live = _rows(days, lambda i: 0.0)
    both = m.judge_paired(_rows(days, lambda i: 1.0 + (i % 3)), live, m.PAIRED_RULE)
    assert both["verdict"] == m.PASS
    early = m.judge_paired(_rows(days, lambda i: (3.0 + i % 3) if i < 90 else -0.5), live, m.PAIRED_RULE)
    assert early["window"]["mean"] > 0 and early["verdict"] == m.FAIL
    few = m.judge_paired(_rows(days[:50], lambda i: 1.0 + i % 3), live, m.PAIRED_RULE)
    assert few["verdict"] == m.NO_VERDICT


@pytest.mark.parametrize(
    ("bars", "pair", "word"),
    [("pass", "pass", "pass"), ("pass", "fail", "fail"), ("fail", "pass", "fail"),
     ("pass", "no verdict", "no verdict"), ("no verdict", "pass", "no verdict")],
)  # fmt: skip
def test_a_pass_needs_both_literals(bars, pair, word):
    assert m.combine(bars, pair) == word


def test_the_study_does_not_go_quiet(tmp_path, flat_rate, meic):
    # The runner reads the store, so the study's own loop is over a finished run: many sessions here.
    run = _run(_days(150), lambda d: LIVE_NET)
    with StallGuard(limit=5 * STEP) as guard:
        _fills(run, tmp_path, meic)
    guard.assert_quiet()


def test_meic_reads_the_machine_registry_it_is_not_handed(monkeypatch):
    # The study run builds `Meic()` with no registry: it reads `paper.load_profiles()`, which returns
    # the arms themselves, not a document with a `profiles` key.
    paper = pytest.importorskip("cherrypick.meic.paper")
    monkeypatch.setenv("MEIC_CONFIG", str(MEIC_EXAMPLE))
    monkeypatch.setattr(paper, "load_profiles", lambda: {"pm-200": dict(PM200)})
    assert m.Meic().params["stop_trigger_ratio"] == 2.0
