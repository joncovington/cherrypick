"""Item 117's script (pl5_hedged_bwb_item117.py): invented chains and trades only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest
from cherrypick.core import bs, progress, studyresult
from cherrypick.core.intradaychains import IntradayChains
from stall_guard import STEP, StallGuard

from cherrypick.backtest import fullset, intradayfetch
from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "pl5_hedged_bwb_item117", Path(__file__).resolve().parents[1] / "scripts" / "pl5_hedged_bwb_item117.py"
)
m = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = m  # its dataclasses look their module up by name
_spec.loader.exec_module(m)

VOL = 0.18
STRIKES = [float(k) for k in range(2500, 5401, 25)]


class _Quiet:
    """A reporter that records nothing: the replay's tests read its trades, not its progress."""

    def split(self, *a, **k):
        pass

    def advance(self, *a, **k):
        pass


def _flat_rate(_session):
    return 0.05


def _quotes(spot: float, years: float, vol: float = VOL) -> list[tuple]:
    """Every strike's put and call at `spot` (the forward, zero rate), a cent-wide market a dime
    around the model price; strikes whose bid would be at or below zero are left out."""
    out = []
    for k in STRIKES:
        for right in ("P", "C"):
            px = bs.price(spot, k, years, vol, right, 0.0)
            if px - 0.05 > 0:
                out.append((k, "PUT" if right == "P" else "CALL", round(px - 0.05, 2), round(px + 0.05, 2)))
    return out


def _store(tmp_path, spot, *, start="2024-01-02", through="2024-06-28", bars=("10:00", "11:30", "14:00"),
           frozen=False):  # fmt: skip
    """The full set's own long requests for SPX from `start`, written as the study's requests file,
    and an invented store answering them at `bars`: `spot(session, bar)` gives the underlying, every
    strike priced at a flat vol. `frozen` prices every session as if it were the first (no decay).
    Returns (Windows, path to the store)."""
    doc = fullset.long_requests("SPX", start, through)
    req = tmp_path / "intraday_requests.json"
    req.write_text(json.dumps(doc), encoding="utf-8")
    db = tmp_path / "SPX-long-5m.db"
    conn = sqlite3.connect(db)
    conn.executescript(intradayfetch.SCHEMA)
    first = doc["requests"][0]["session"]
    rows, done = [], []
    for r in doc["requests"]:
        day = first if frozen else r["session"]
        years = (date.fromisoformat(r["expiration"]) - date.fromisoformat(day)).days / 365.0
        for bar in bars:
            s = spot(r["session"], bar)
            for k, right, b, a in _quotes(s, years):
                rows.append(("SPX", r["session"], r["expiration"], bar, k, right, b, a, None, None, s))
        done.append(("SPX", r["session"], r["expiration"], r["start"], r["end"], r["interval"], "complete",
                     len(bars) * 10, len(bars), None, 0.0))  # fmt: skip
    conn.executemany("INSERT INTO intraday_chain_quotes VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
    conn.executemany("INSERT INTO intraday_chain_requests VALUES (?,?,?,?,?,?,?,?,?,?,?)", done)
    conn.commit()
    conn.close()
    return m.Windows(req), db


def _run(tmp_path, spot, **kw):
    inputs, db = _store(tmp_path, spot, **kw)
    conn = sqlite3.connect(db)
    try:
        return m.trades(inputs, IntradayChains(conn), _Quiet(), rate=_flat_rate)
    finally:
        conn.close()


def _trade(day, net, *, expiry="2024-12-20", reason="take", bp=10_000.0, fees=10.0):
    return {"date": day, "exit": day, "net": net, "bp": bp, "days": 10, "rate": 0.04, "expiry": expiry,
            "slot": 0, "reason": reason, "fees": fees, "slippage": 20.0, "spread": 80.0, "cost": 30.0,
            "mark": net, "forced_legs": [], "spot_in": 5000.0, "spot_out": 5010.0, "deltas": {},
            "dte": 100, "pm_bp": 3000.0}  # fmt: skip


def _invented_run(pl5_net=60.0, bwb_net=-5.0, years=range(2020, 2027), per_year=30):
    """Two arms' invented trades, `per_year` a year, alternating around the given means, and every
    session priced."""
    arms = {"pl5": [], "bwb": []}
    for y in years:
        for i in range(per_year):
            day = f"{y}-{1 + i // 3:02d}-{1 + (i % 3) * 9:02d}"
            wobble = 40.0 if i % 2 else -40.0
            arms["pl5"].append(_trade(day, pl5_net + wobble, expiry=f"{y}-{1 + i // 3:02d}-x{i % 3}"))
            arms["bwb"].append(_trade(day, bwb_net + wobble))
    days = sorted({t["date"] for t in arms["pl5"]})
    cover = {"eligible": days, "skipped": []}
    return {"arms": arms, "coverage": {a: cover for a in arms}, "sessions": dict.fromkeys(days, True),
            "skipped": {}, "open": 0, "half_days": []}  # fmt: skip


# --------------------------------------------------------------------------- the declaration


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    # The queue records the verdict only from this shape, and holds the smoke to it.
    doc = json.loads(json.dumps(m.result_doc(_invented_run()), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert set(doc["verdict"]) == {"pl5", "bwb"}


def test_the_chain_samples_smokes_then_fetches_and_studies():
    steps = ["plan", "sample", "fetch-sample", "smoke", "fetch-chains", "study"]
    assert [s["step"] for s in m.CHAIN] == steps
    assert {s["task_args"]["requests"] for s in m.CHAIN if s["kind"] == "fetch-intraday-chains"} == {
        "{results}/sample_requests.json",
        "{results}/intraday_requests.json",
    }


def test_the_plan_is_the_full_sets_long_part():
    # The same windows the set asks for, into the same store, so a fetched window is complete at once.
    assert m.requests("2020-03-31") == fullset.long_requests("SPX", fullset.START, "2020-03-31")


def test_the_sample_keeps_whole_sessions():
    doc = fullset.long_requests("SPX", "2024-01-02", "2024-04-30")
    small = m.sample(doc, 5)
    sessions = sorted({r["session"] for r in small["requests"]})
    assert len(sessions) == 5
    for s in sessions:
        assert [r for r in small["requests"] if r["session"] == s] == [
            r for r in doc["requests"] if r["session"] == s
        ]
    assert small["store"] == doc["store"]


def test_the_smoke_sample_reaches_a_time_limit():
    doc = fullset.long_requests("SPX", "2024-01-02", "2024-06-28")
    sessions = sorted({r["session"] for r in m.sample(doc)["requests"]})
    assert m.days_between(sessions[0], sessions[-1]) >= m.HOLD_DAYS


# --------------------------------------------------------------------------- the entry


def test_the_monthly_nearest_100_days_inside_80_to_120():
    assert m.pick_expiry("2024-01-02", ["2024-03-15", "2024-04-19", "2024-05-17"]) == "2024-04-19"
    # A tie goes to the further one: 95 and 105 days out.
    assert m.pick_expiry("2024-01-01", ["2024-04-05", "2024-04-15"]) == "2024-04-15"
    assert m.pick_expiry("2024-01-02", ["2024-02-16", "2024-06-21"]) is None


def test_the_monthly_range_is_80_to_120_days_inclusive():
    day = date(2024, 1, 2)

    def out(*days):
        return [(day + timedelta(days=d)).isoformat() for d in days]

    assert m.pick_expiry(day.isoformat(), out(79, 121)) is None
    assert m.pick_expiry(day.isoformat(), out(79, 80)) == out(80)[0]
    assert m.pick_expiry(day.isoformat(), out(120, 121)) == out(120)[0]


def test_the_time_limit_falls_on_the_session_exactly_60_days_out():
    # 2024-01-01 plus 60 days is 2024-03-01 (a leap year).
    assert m.due_session(["2024-01-01", "2024-02-29", "2024-03-01", "2024-03-04"], 0) == "2024-03-01"
    assert m.due_session(["2024-01-01", "2024-02-29"], 0) == "9999-12-31"


def test_the_strikes_are_the_declared_deltas():
    rows = [{"strike": k, "right": "P" if r == "PUT" else "C", "bid": b, "ask": a, "underlying": 5000.0}
            for k, r, b, a in _quotes(5000.0, 100 / 365)]  # fmt: skip
    e, why = m.entry_for("2024-01-02", "2024-04-11", rows)
    assert e is not None, why
    assert e.strikes["upper"] > e.strikes["short"] > e.strikes["lower"]
    for name, target in m.TARGETS.items():
        assert abs(e.deltas[name] - target) < 0.02, (name, e.deltas[name])


def test_the_pm_reading_is_moves_of_the_model_not_the_market_gap():
    rows = [{"strike": k, "right": "P" if r == "PUT" else "C", "bid": b, "ask": a, "underlying": 5000.0}
            for k, r, b, a in _quotes(5000.0, 100 / 365)]  # fmt: skip
    e, _ = m.entry_for("2024-01-02", "2024-04-11", rows)
    off = {n: {"bid": q["bid"] + 3.0, "ask": q["ask"] + 3.0} for n, q in e.quotes.items()}
    for qty in m.ARMS.values():
        assert m.pm_loss(e, qty) == pytest.approx(m.pm_loss(replace(e, quotes=off), qty))


def test_an_entry_with_no_two_sided_put_is_skipped_and_said_why():
    rows = [{"strike": 5000.0, "right": "C", "bid": 1.0, "ask": 1.1, "underlying": 5000.0}]
    assert m.entry_for("2024-01-02", "2024-04-11", rows) == (None, "no parity forward")


def test_buying_power_is_the_defined_risk_max_loss():
    k = {"upper": 4800.0, "short": 4600.0, "lower": 3700.0}
    assert m.max_loss(k, 550.0) == (9200 - 4800 - 3700) * 100 + 550.0


# --------------------------------------------------------------------------- the replay


def test_a_crash_stops_both_slots_at_the_bar_that_crosses(tmp_path):
    # Flat until 2024-01-10's 14:00 bar, then a fall of 11%: both open positions stop there.
    def spot(day, bar):
        return 5000.0 if (day, bar) < ("2024-01-10", "14:00") else 4450.0

    run = _run(tmp_path, spot, through="2024-01-31")
    first = run["arms"]["pl5"][:2]
    assert [(t["date"], t["exit"], t["exit_bar"], t["reason"]) for t in first] == [
        ("2024-01-02", "2024-01-10", "14:00", "stop"),
        ("2024-01-03", "2024-01-10", "14:00", "stop"),
    ]
    assert all(t["mark"] <= m.STOP for t in first)
    assert [t["slot"] for t in first] == [0, 1]
    # Each arm reports its own mark at the exit (the trigger is pl5's).
    assert [t["mark"] for t in run["arms"]["bwb"][:2]] != [t["mark"] for t in first]


def test_a_crash_at_the_entry_bar_stops_there_and_the_slots_refill_at_once(tmp_path):
    def spot(day, bar):
        return 5000.0 if (day, bar) < ("2024-01-10", "11:30") else 4450.0

    run = _run(tmp_path, spot, through="2024-01-31")
    pl5 = run["arms"]["pl5"]
    assert [(t["date"], t["exit"], t["exit_bar"], t["reason"]) for t in pl5[:2]] == [
        ("2024-01-02", "2024-01-10", "11:30", "stop"),
        ("2024-01-03", "2024-01-10", "11:30", "stop"),
    ]
    # A freed slot is taken at that bar (still open when the run ends).
    cover = run["coverage"]["pl5"]
    assert "2024-01-10" in cover["eligible"] and "2024-01-10" not in cover["skipped"]
    assert run["open"] >= 1


def test_a_target_reached_before_the_entry_bar_takes_there(tmp_path):
    # A still underlying with the chain decaying: the mark climbs to the target, crossed at 10:00.
    run = _run(tmp_path, lambda day, bar: 5000.0, through="2024-02-29")
    t = run["arms"]["pl5"][0]
    assert (t["date"], t["reason"], t["exit_bar"]) == ("2024-01-02", "take", "10:00")
    assert t["mark"] >= m.TAKE
    assert run["arms"]["bwb"][0]["reason"] == "take"


def test_two_slots_at_most_one_entry_a_session_and_the_plain_fly_mirrors(tmp_path):
    run = _run(tmp_path, lambda day, bar: 5000.0, through="2024-04-30")
    pl5, bwb = run["arms"]["pl5"], run["arms"]["bwb"]
    assert pl5, "the replay closed no trade"
    assert len({t["date"] for t in pl5}) == len(pl5)  # one entry a session
    for day in {t["date"] for t in pl5} | {t["exit"] for t in pl5}:
        held = [t for t in pl5 if t["date"] <= day < t["exit"]]
        assert len(held) <= m.SLOTS
    assert [(t["date"], t["exit"], t["reason"]) for t in pl5] == [
        (t["date"], t["exit"], t["reason"]) for t in bwb
    ]
    assert all(a["bp"] > b["bp"] for a, b in zip(pl5, bwb, strict=True))  # the extra put's debit


def test_a_still_market_closes_at_the_time_limit(tmp_path):
    # No decay and no move: the mark sits at minus the entry slippage, so only the time limit closes.
    run = _run(tmp_path, lambda day, bar: 5000.0, through="2024-06-28", frozen=True)
    pl5 = run["arms"]["pl5"]
    assert pl5 and all(t["reason"] == "time" for t in pl5)
    assert all(t["days"] >= m.HOLD_DAYS for t in pl5)
    assert run["open"] == m.SLOTS


def test_a_hold_to_the_time_limit_stays_inside_the_long_store(tmp_path):
    # Entered 2024-02-20 on the May monthly, 87 days out; the time limit closes it about 25 days out,
    # below a 30-day floor: the store's plan must still hold that window.
    run = _run(tmp_path, lambda day, bar: 5000.0, start="2024-02-20", through="2024-05-10", frozen=True)
    first = run["arms"]["pl5"][0]
    assert (first["date"], first["expiry"], first["reason"]) == ("2024-02-20", "2024-05-17", "time")
    assert first["exit"] == "2024-04-22"


def test_a_time_exit_with_no_entry_bar_quotes_takes_the_next_bar(tmp_path):
    inputs, db = _store(
        tmp_path, lambda day, bar: 5000.0, start="2024-02-20", through="2024-05-10", frozen=True
    )
    conn = sqlite3.connect(db)
    try:
        conn.execute("DELETE FROM intraday_chain_quotes WHERE session = '2024-04-22' AND bar = '11:30' "
                     "AND expiration = '2024-05-17'")  # fmt: skip
        first = m.trades(inputs, IntradayChains(conn), _Quiet(), rate=_flat_rate)["arms"]["pl5"][0]
    finally:
        conn.close()
    assert (first["date"], first["exit"], first["exit_bar"], first["reason"]) == (
        "2024-02-20", "2024-04-22", "14:00", "time",
    )  # fmt: skip


def test_a_time_exit_with_a_partly_quoted_entry_bar_takes_the_next_whole_bar(tmp_path):
    # The due day's 11:30 bar is there, but the lower long has no bid in it.
    still = lambda day, bar: 5000.0  # noqa: E731
    inputs, db = _store(tmp_path, still, start="2024-02-20", through="2024-05-10", frozen=True)
    conn = sqlite3.connect(db)
    try:
        e, _ = m.entry_for(
            "2024-02-20",
            "2024-05-17",
            inputs.chain_at(IntradayChains(conn), "2024-02-20", "2024-05-17", "11:30"),
        )
        conn.execute(
            "UPDATE intraday_chain_quotes SET bid = NULL WHERE session = '2024-04-22' AND bar = '11:30' "
            "AND expiration = '2024-05-17' AND right = 'PUT' AND strike = ?",
            (e.strikes["lower"],),
        )
        run = m.trades(inputs, IntradayChains(conn), _Quiet(), rate=_flat_rate)
    finally:
        conn.close()
    first = run["arms"]["pl5"][0]
    assert (first["date"], first["exit"], first["exit_bar"], first["reason"], first["forced_legs"]) == (
        "2024-02-20", "2024-04-22", "14:00", "time", [],
    )  # fmt: skip
    # Both slots fall due that day and close after the entry bar: neither refills before next session.
    assert "2024-04-22" not in run["coverage"]["pl5"]["eligible"]
    assert "2024-04-23" in run["coverage"]["pl5"]["eligible"]


def test_a_slot_freed_at_the_entry_bar_refills_there(tmp_path):
    run = _run(tmp_path, lambda day, bar: 5000.0, through="2024-06-28", frozen=True)
    pl5 = run["arms"]["pl5"]
    entries = {t["date"] for t in pl5}
    assert any(t["exit"] in entries for t in pl5)


def test_net_carries_fees_and_slippage_both_ways(tmp_path):
    run = _run(tmp_path, lambda day, bar: 5000.0, through="2024-06-28", frozen=True)
    t = run["arms"]["pl5"][0]
    # Frozen prices: the mark round trip is zero, so the net is minus every cost.
    assert t["net"] == pytest.approx(-(t["fees"] + t["slippage"]), abs=0.02)


def test_a_half_day_is_no_entry_day(tmp_path):
    # 2024-07-03 closes at 13:00. Frozen prices hold both slots once filled: 07-02, then 07-05.
    run = _run(tmp_path, lambda day, bar: 5000.0, start="2024-07-02", through="2024-07-12", frozen=True)
    assert run["coverage"]["pl5"]["eligible"] == ["2024-07-02", "2024-07-05"]
    assert run["half_days"] == ["2024-07-03"]
    assert "2024-07-03" not in run["sessions"]


def test_a_half_day_still_marks_and_closes_what_is_open(tmp_path):
    # The fall comes after the entry bar, before the 13:00 close: the half day's later bars are read.
    def spot(day, bar):
        return 5000.0 if (day, bar) < ("2024-07-03", "12:30") else 4450.0

    run = _run(tmp_path, spot, start="2024-07-01", through="2024-07-12", bars=("10:00", "11:30", "12:30"))
    assert [(t["date"], t["exit"], t["exit_bar"]) for t in run["arms"]["pl5"][:2]] == [
        ("2024-07-01", "2024-07-03", "12:30"),
        ("2024-07-02", "2024-07-03", "12:30"),
    ]


def test_an_unquoted_exit_leg_is_priced_against_the_trade():
    entry_quote = {"bid": 1.0, "ask": 1.4}
    assert m.adverse(entry_quote, 4000.0, -2, 3900.0) == {"bid": 100.4, "ask": 100.4}
    assert m.adverse(entry_quote, 4000.0, 1, 3900.0) == {"bid": 99.6, "ask": 99.6}
    assert m.adverse(entry_quote, 3000.0, 1, 3900.0) == {"bid": 0.0, "ask": 0.0}


def test_a_window_the_study_did_not_request_is_refused(tmp_path):
    inputs, db = _store(tmp_path, lambda day, bar: 5000.0, through="2024-01-10")
    conn = sqlite3.connect(db)
    try:
        with pytest.raises(m.Undeclared):
            inputs.chain_at(IntradayChains(conn), "2024-01-02", "2024-12-20", "11:30")
        with pytest.raises(m.Undeclared):
            inputs.chain_at(IntradayChains(conn), "2024-01-02", inputs.expiries("2024-01-02")[0], "17:00")
    finally:
        conn.close()


def test_marks_read_puts_however_the_store_spells_the_right(tmp_path):
    inputs, db = _store(tmp_path, lambda day, bar: 5000.0, through="2024-01-10")
    conn = sqlite3.connect(db)
    try:
        exp = inputs.expiries("2024-01-03")[0]
        before = inputs.marks(IntradayChains(conn), "2024-01-03", exp, [4000.0, 4500.0])
        conn.execute("UPDATE intraday_chain_quotes SET right = lower(right)")
        after = inputs.marks(IntradayChains(conn), "2024-01-03", exp, [4000.0, 4500.0])
    finally:
        conn.close()
    assert before and after == before


# --------------------------------------------------------------------------- the gate


def test_a_kit_pass_with_a_weak_expiry_average_is_a_fail():
    run = _invented_run()
    # Every trade on one expiry: the expiry-averaged t has one value and cannot reach the bar.
    for t in run["arms"]["pl5"]:
        t["expiry"] = "2030-01-18"
    doc = m.result_doc(run)
    assert doc["arms"]["pl5"]["verdict"] == "fail"
    assert "expiry_t" in doc["arms"]["pl5"]["failed"]


def test_a_kit_pass_that_fails_at_one_and_a_half_costs_is_a_fail():
    run = _invented_run()
    base = m.result_doc(run)
    assert base["arms"]["pl5"]["verdict"] == "pass", base["arms"]["pl5"]["why"]
    for t in run["arms"]["pl5"]:
        t["fees"], t["slippage"] = 60.0, 60.0  # half of 120 more takes the mean of 60 to zero
    doc = m.result_doc(run)
    assert doc["arms"]["pl5"]["verdict"] == "fail"
    assert "cost_stress" in doc["arms"]["pl5"]["failed"]


def test_a_history_year_under_the_coverage_floor_is_no_verdict():
    run = _invented_run()
    days = [d for d in run["sessions"] if d.startswith("2022")]
    for d in days[: len(days) // 5]:
        run["sessions"][d] = False
    doc = m.result_doc(run)
    assert doc["judged"]["years_short"] == ["2022"]
    assert doc["verdict"] == {"pl5": "no verdict", "bwb": "fail"}  # a fail stays a fail


def test_a_short_year_does_not_hide_a_failed_script_bar():
    run = _invented_run()
    for t in run["arms"]["pl5"]:
        t["expiry"] = "2030-01-18"
    days = [d for d in run["sessions"] if d.startswith("2022")]
    for d in days[: len(days) // 5]:
        run["sessions"][d] = False
    doc = m.result_doc(run)
    assert doc["verdict"]["pl5"] == "fail"
    assert "expiry_t" in doc["arms"]["pl5"]["failed"]


def test_both_coverage_readings_count_stored_sessions_only():
    run = _invented_run()
    gone = sorted(run["sessions"])[-3:]
    run["skipped"] = {gone[0]: "no chain at the entry bar", sorted(run["sessions"])[0]: "no parity forward"}
    run["half_days"] = [gone[1]]
    out = m.stored_only(run, set(run["sessions"]) - set(gone))
    assert not set(gone) & set(out["sessions"])
    assert out["skipped"] == {sorted(run["sessions"])[0]: "no parity forward"}
    assert out["half_days"] == []
    for c in out["coverage"].values():
        assert not set(gone) & (set(c["eligible"]) | set(c["skipped"]))
    assert out["arms"] is run["arms"]


def test_the_gate_reads_the_history_only():
    run = _invented_run()
    block = kit_rule.evaluate(m.RULE, run["arms"], coverage=run["coverage"], sessions=sorted(run["sessions"]))
    # After the declared date: trades that would sink both gate checks, and sessions never priced.
    later = [f"2026-12-{d:02d}" for d in range(8, 32)]
    arms = {a: [*rows, *(_trade(d, -5000.0, fees=900.0) for d in later)] for a, rows in run["arms"].items()}
    priceable = {**run["sessions"], **dict.fromkeys(later, False)}
    out, read = m.gate(block, arms, priceable)
    assert out["arms"]["pl5"]["verdict"] == "pass"
    assert read["years_short"] == []


def test_the_smoke_writes_a_result_the_queue_can_record(tmp_path, monkeypatch):
    inputs, db = _store(tmp_path, lambda day, bar: 5000.0, through="2024-03-28")
    (tmp_path / "sample_requests.json").write_text(inputs.file.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(m, "out_dir", lambda: tmp_path)
    monkeypatch.setattr(m, "chain_store", lambda store: IntradayChains.open(db))
    monkeypatch.setattr(m, "bill_reader", lambda: _flat_rate)
    assert m.main(["study", "--smoke"]) == 0
    doc = json.loads((tmp_path / "smoke.json").read_text(encoding="utf-8"))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["arms"]["pl5"]["n"] > 0
    assert doc["inputs"]["complete"] == doc["inputs"]["windows"]


# --------------------------------------------------------------------------- the stall guard


def _small_store(tmp_path):
    """Many rows under few sessions, so a scan of the store costs far more than a seek: a whole
    chain at many bars for a few weeks of sessions. Returns `(inputs, path_to_the_file)`; the file is
    opened by the test, under the guard."""
    bars = tuple(f"{h:02d}:{mm:02d}" for h in range(10, 16) for mm in (0, 30)) + ("11:30",)
    return _store(tmp_path, lambda day, bar: 5000.0 - 2 * int(day[8:10]), through="2024-01-31",
                  bars=tuple(sorted(set(bars))))  # fmt: skip


def test_the_study_does_not_go_quiet(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path)
    monkeypatch.setattr(m, "bill_reader", lambda: _flat_rate)
    # Per session: one bar's chain and each position's strikes at each bar, both by key. The range read
    # this replaced (the rest of the chain at every bar) ran about four times this on the fixture.
    with StallGuard(limit=20 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item117-stall") as rep:
                m.trades(inputs, IntradayChains(conn), rep)
        finally:
            conn.close()
    guard.assert_quiet()
