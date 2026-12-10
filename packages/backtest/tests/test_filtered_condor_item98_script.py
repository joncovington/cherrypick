"""Item 98's script (filtered_condor_item98.py): invented trades only, the store never read."""

from __future__ import annotations

import importlib.util
import shutil
from datetime import date, timedelta
from pathlib import Path

import pytest

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "filtered_condor_item98", Path(__file__).resolve().parents[1] / "scripts" / "filtered_condor_item98.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)
    assert m.RULE["splits"] == [m.FILTER_RULE["split"]]
    assert m.FILTER_RULE["halves"] < m.FILTER_RULE["split"]


def test_the_chain_smokes_then_studies():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


def test_every_arm_is_a_valid_automation():
    from cherrypick.automations import arms

    for a in m.ARMS.values():
        assert arms.validate(a) == [], a["name"]


def test_the_judged_arm_is_the_source_as_stated():
    a = m.ARMS["ic60"]
    assert a["entry"] == {"kind": "time", "at": "10:30", "window": 1}
    assert a["exit"] == {"profit_target_pct": 75.0}
    assert a["skip_events"]["labels"] == ["MonthEnd", "PMI-Mfg"]
    strikes = {g["name"]: g["strike"] for g in a["legs"]}
    assert strikes["short_put"]["points"] == -60.0 and strikes["short_call"]["points"] == 60.0
    assert strikes["long_put"]["points"] == -15.0 and strikes["long_call"]["points"] == 15.0
    assert [g["gate"] for g in a["gates"]] == ["vix_level", "change_pct", "open_change_pct", "reward_risk"]


def test_the_every_day_arm_drops_only_the_filters_and_the_event_skips():
    a, e = m.ARMS["ic60"], m.ARMS["ic60-every-day"]
    assert e["gates"] == [m.CREDIT_FLOOR] and "skip_events" not in e
    for k in ("legs", "entry", "exit", "size", "limits", "expiry", "weekdays"):
        assert e[k] == a[k]


def test_the_hold_arm_drops_only_the_target():
    a, h = m.ARMS["ic60"], m.ARMS["ic60-hold"]
    assert h["exit"] == {}
    for k in ("legs", "entry", "gates", "skip_events", "size", "limits", "expiry", "weekdays"):
        assert h[k] == a[k]


def _trade(legs, credit, qty=1):
    return {"legs": legs, "entry_mid": credit, "quantity": qty}


def test_max_loss_is_the_widest_wing_less_the_credit():
    condor = [
        {"right": "P", "side": -1, "strike": 5940.0},
        {"right": "P", "side": 1, "strike": 5925.0},
        {"right": "C", "side": -1, "strike": 6060.0},
        {"right": "C", "side": 1, "strike": 6075.0},
    ]
    assert m.max_loss_dollars(_trade(condor, 1.1)) == 1390.0


def test_position_delta_signs_each_leg_and_refuses_a_missing_one():
    legs = [{"right": "P", "side": -1, "strike": 5940.0}, {"right": "P", "side": 1, "strike": 5925.0}]
    deltas = {(5940.0, "P"): -0.05, (5925.0, "P"): -0.03}
    assert m.position_delta(_trade(legs, 0.5), deltas) == pytest.approx(2.0)
    assert m.position_delta(_trade(legs, 0.5), {(5940.0, "P"): -0.05}) is None


def _days(start, n):
    d0 = date.fromisoformat(start)
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def _rows(dates, net):
    return [{"date": d, "net": net(i)} for i, d in enumerate(dates)]


def test_skipped_days_are_the_every_day_trades_off_the_kept_sessions():
    kept = _rows(["2024-01-02", "2024-01-04"], lambda i: 1.0)
    every = _rows(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"], lambda i: 2.0)
    assert [r["date"] for r in m.skipped(kept, every)] == ["2024-01-03", "2024-01-05"]


def test_the_filter_passes_kept_days_clearly_above_skipped_days_in_every_part():
    design = _days("2022-06-01", 200) + _days("2023-11-01", 200)
    holdout = _days("2025-08-01", 100)
    kept = _rows(design + holdout, lambda i: 60.0 + (i % 7))
    skip = _rows(design + holdout, lambda i: -5.0 + (i % 5))
    got = m.judge_filter(kept, skip, m.FILTER_RULE)
    assert got["verdict"] == m.PASS and got["holdout"]["verdict"] == m.PASS


def test_the_filter_fails_kept_days_above_skipped_days_in_one_half_only():
    first, second = _days("2022-06-01", 200), _days("2023-11-01", 200)
    kept = _rows(first, lambda i: 80.0 + (i % 3)) + _rows(second, lambda i: -10.0 + (i % 3))
    skip = _rows(first + second, lambda i: 0.0 + (i % 3))
    got = m.judge_filter(kept, skip, m.FILTER_RULE)
    assert got["verdict"] == m.FAIL and got["holdout"] == {"verdict": m.NOT_READ}


def test_the_filter_gives_no_verdict_under_its_design_floor():
    kept = _rows(_days("2022-06-01", 40), lambda i: 50.0 + i % 3)
    skip = _rows(_days("2022-06-01", 400), lambda i: i % 3)
    assert m.judge_filter(kept, skip, m.FILTER_RULE)["verdict"] == m.NO_VERDICT


def test_a_pass_needs_both_literals():
    assert m.combine(m.PASS, m.PASS) == m.PASS
    assert m.combine(m.PASS, m.FAIL) == m.FAIL
    assert m.combine(m.FAIL, m.NO_VERDICT) == m.FAIL
    assert m.combine(m.NO_VERDICT, m.PASS) == m.NO_VERDICT


# --------------------------------------------------------------------------- the result's shape

MARKET = ({}, {})  # no SPY or VIX closes: the long run's market words stay empty, nothing local is read
EVERY, HOLD = f"{m.JUDGED}-every-day", f"{m.JUDGED}-hold"


def _sessions(start: str, n: int) -> list[str]:
    from cherrypick.core import calendar as cal

    d, out = date.fromisoformat(start), []
    while len(out) < n:
        if cal.is_trading_day(d):
            out.append(d.isoformat())
        d = cal.next_trading_day(d)
    return out


DESIGN = _sessions("2023-03-01", 240)  # straddles the filter's halves, 2023-10-01
HOLDOUT = _sessions("2025-07-01", 120)
KEPT = set(DESIGN[::2] + HOLDOUT[::2])  # the filtered arm enters every other session


def _kit_rows(dates, net):
    return [
        {
            "date": d, "net": net(i), "net_mid": net(i) + 1.0, "bp": 500.0, "days": 1, "rate": 0.05,
            "minute": 630, "exit": "target", "fees": 2.0, "slippage": 1.0, "financed": 0.0,
        }
        for i, d in enumerate(dates)
    ]  # fmt: skip


def _by_arm(kept_net, skipped_net):
    days = DESIGN + HOLDOUT
    kept = [d for d in days if d in KEPT]
    every = _kit_rows(kept, kept_net) + _kit_rows([d for d in days if d not in KEPT], skipped_net)
    return {
        m.JUDGED: _kit_rows(kept, kept_net),
        EVERY: sorted(every, key=lambda r: r["date"]),
        HOLD: _kit_rows(kept, kept_net),
    }


def _failing():
    """ic60 loses in design, so the bars leave the holdout unread; its holdout rows win."""
    rows = _by_arm(lambda i: -30.0 + i % 7, lambda i: -60.0 + i % 3)
    for n in rows:
        rows[n] = [
            {**r, "net": 90.0 + i % 5} if r["date"] >= HOLDOUT[0] else r for i, r in enumerate(rows[n])
        ]
    return rows


def _passing():
    return _by_arm(lambda i: 60.0 + (i % 9) - 4, lambda i: -20.0 + i % 3)


def _doc(rows):
    return m.document(
        rows=rows, missing_delta={n: 0 for n in m.ARMS}, reasons={n: {} for n in m.ARMS},
        sessions=DESIGN + HOLDOUT, inputs={"minutes_sha256": "x"}, market=MARKET,
    )  # fmt: skip


def test_the_verdict_is_the_bars_and_the_filter_combined():
    rows = _failing()
    doc = _doc(rows)
    bars = kit_rule.evaluate(m.RULE, {m.JUDGED: rows[m.JUDGED]})
    filt = m.judge_filter(rows[m.JUDGED], m.skipped(rows[m.JUDGED], rows[EVERY]), m.FILTER_RULE)
    assert doc["bars"]["verdict"] == bars["verdict"] and doc["filter"] == filt
    assert doc["verdict"] == {m.JUDGED: m.combine(bars["verdict"][m.JUDGED], filt["verdict"])}


def test_a_filter_that_fails_fails_bars_that_pass():
    rows = _by_arm(lambda i: 60.0 + (i % 9) - 4, lambda i: 200.0 + i % 3)  # the skipped days do better
    doc = _doc(rows)
    assert doc["bars"]["verdict"][m.JUDGED] == m.PASS and doc["filter"]["verdict"] == m.FAIL
    assert doc["verdict"] == {m.JUDGED: m.FAIL}
    assert doc["arms"][m.JUDGED]["why"].startswith("the bars passed")


def test_each_case_of_the_why():
    kit = "the design part failed on t"
    assert m.explain(kit, m.FAIL, {"verdict": m.PASS}) == kit, "the bars decided: the kit's line"
    assert m.explain(kit, m.NO_VERDICT, {"verdict": m.PASS}) == kit
    said = m.explain("passed", m.PASS, {"verdict": m.FAIL, "holdout": {"verdict": m.NOT_READ}})
    assert "skipped" in said and said.startswith("the bars passed"), "the filter decided its design"
    said = m.explain("passed", m.PASS, {"verdict": m.FAIL, "holdout": {"verdict": m.FAIL}})
    assert "holdout" in said
    said = m.explain("no", m.NO_VERDICT, {"verdict": m.FAIL, "holdout": {"verdict": m.NOT_READ}})
    assert not said.startswith("the bars passed"), "a bars no-verdict is never called a pass"
    said = m.explain("passed", m.PASS, {"verdict": m.NO_VERDICT, "why": "40 design trades, under 100"})
    assert "40 design trades" in said
    assert "both" in m.explain("passed", m.PASS, {"verdict": m.PASS})


def test_the_judged_arm_carries_its_why_and_the_others_are_not_judged():
    doc = _doc(_failing())
    assert set(doc["arms"]) == {m.JUDGED}
    assert doc["arms"][m.JUDGED]["why"] and "\n" not in doc["arms"][m.JUDGED]["why"]


def test_nothing_reported_shows_a_holdout_the_verdict_did_not_read():
    doc = _doc(_failing())
    for n in m.ARMS:
        assert set(doc["reported"][n]["years"]) == {d[:4] for d in DESIGN}, n
    assert doc["reported"]["skipped_days"]["n"] == len([d for d in DESIGN if d not in KEPT])
    assert doc["long_run"]["arms"][m.JUDGED]["left_out"], "the long run names the part it left out"


def test_a_holdout_the_verdict_read_is_reported_with_the_rest():
    doc = _doc(_passing())
    assert doc["bars"]["arms"][m.JUDGED]["parts"][0]["verdict"] == m.PASS
    for n in m.ARMS:
        assert "2025" in doc["reported"][n]["years"], n
    assert doc["reported"]["skipped_days"]["n"] == len([d for d in DESIGN + HOLDOUT if d not in KEPT])
    assert doc["long_run"]["arms"][m.JUDGED]["left_out"] == []


def test_the_rows_file_holds_the_judged_arm_only():
    rows = _failing()
    doc = _doc(rows)
    lines = m.trade_lines(doc, rows)
    head, rest = lines[0], lines[1:]
    assert head["inputs"] == doc["inputs"] and head["verdict_fill"] == "verdict"
    assert rest and all(r["date"] < m.SPLIT for r in rest), "no unread holdout row"
    assert {r["arm"] for r in rest} == {m.JUDGED}, "never the every-day or held arm"


@pytest.mark.parametrize("make", [_failing, _passing])
def test_compare_can_read_the_result_and_its_rows(make, tmp_path):
    import json

    from cherrypick.backtest.study import compare
    from cherrypick.backtest.study import rows as kit_rows

    rows = make()
    doc = _doc(rows)
    (tmp_path / "results.json").write_text(json.dumps(doc, default=str), encoding="utf-8")
    kit_rows.write(tmp_path, m.trade_lines(doc, rows), smoke=False)
    assert compare.load(tmp_path)["head"]["inputs"] == doc["inputs"]


def _cmd_world(store, tmp_path, monkeypatch):
    import item90_store
    from cherrypick.automations import config as ens_config
    from cherrypick.core import volindex

    from cherrypick.backtest import licensing, paths, settings
    from cherrypick.backtest.study import longrun

    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(settings, "load", lambda _p: {})
    monkeypatch.setattr(licensing, "status", lambda _s: {"active": True})
    monkeypatch.setattr(paths, "vendor_dir", lambda _s: store.parent)
    monkeypatch.setattr(ens_config, "load_config", lambda: {})
    monkeypatch.setattr(volindex, "closes", lambda _name: item90_store.VIX)
    monkeypatch.setattr(longrun, "market_closes", lambda *a: {})
    monkeypatch.setattr(m, "_rate_reader", lambda: lambda _s: 0.05)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    import item90_store

    full = item90_store.build(tmp_path_factory.mktemp("item98") / m.WINDOW["store"])
    shutil.copyfile(full, full.parent / m.WINDOW["vix_store"])
    return full


def test_quotes_come_from_the_full_store_and_vix_from_the_plain_one(tmp_path):
    """The replay reads ic60's legs from the full set's store and VIX at the minute from the plain store,
    which holds VIX where the full store has none."""
    import sqlite3

    import item90_store

    full = item90_store.build(tmp_path / m.WINDOW["store"])
    plain = item90_store.build(tmp_path / m.WINDOW["vix_store"])
    with sqlite3.connect(full) as c:
        c.execute("DELETE FROM market_regime_history")
    with sqlite3.connect(plain) as c:
        c.execute("UPDATE market_regime_history SET value = 21.5")
        c.execute("UPDATE gex_quotes SET bid = bid + 1, ask = ask + 1")
    h = m.store_history(full, plain, "SPX")
    day = item90_store.DAYS[0]
    minute = h.minutes(day)[60]
    assert h.vix_at(day, minute) == 21.5
    assert h.vix_held(day)
    from cherrypick.automations import history

    expiry = h.listed(day, minute)[0]
    bids = lambda hh: [r["bid"] for r in hh.rows(day, expiry, minute)]  # noqa: E731
    assert bids(h) == bids(history.StoreHistory(full, "SPX"))
    assert bids(h) != bids(history.StoreHistory(plain, "SPX"))


def test_a_smoke_writes_no_rows_file_and_a_study_does(store, tmp_path, monkeypatch):
    import json

    _cmd_world(store, tmp_path, monkeypatch)
    out = tmp_path / "smoke" / "smoke.json"
    assert m.main(["study", "--smoke", "--out", str(out)]) == 0
    assert not (out.parent / "trades.jsonl").exists()
    out = tmp_path / "study" / "results.json"
    assert m.main(["study", "--out", str(out)]) == 0
    lines = (out.parent / "trades.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0])["inputs"] == json.loads(out.read_text(encoding="utf-8"))["inputs"]


def test_one_progress_file_covers_every_pass_and_ends_after_the_result(store, tmp_path, monkeypatch):
    import json

    _cmd_world(store, tmp_path, monkeypatch)
    out = tmp_path / "study" / "results.json"
    assert m.main(["study", "--out", str(out)]) == 0
    files = list((tmp_path / "home").rglob("filtered_condor_item98-study*.json"))
    assert len(files) == 1, files
    doc = json.loads(files[0].read_text(encoding="utf-8"))
    assert doc["state"] == "done"
    names = [p["name"] for p in doc["phases"]]
    assert {"sessions", "trade-rows"} <= set(names), names


def test_the_correction_log_names_the_new_shape_then_the_full_store():
    shape, store = m.REPLAY_CORRECTIONS
    assert shape["before_read"] is False and store["before_read"] is False
    for word in ("why", "long_run", "trades.jsonl", "holdout"):
        assert word in shape["what"]
    for word in (m.WINDOW["store"], m.WINDOW["vix_store"], "VIX"):
        assert word in store["what"]


def test_the_studies_board_reads_the_correction_log():
    studyversion = pytest.importorskip("cherrypick.orchestrator.studyversion")  # not in backtest's own CI
    assert studyversion.corrections(Path(m.__file__)) == list(m.REPLAY_CORRECTIONS)
