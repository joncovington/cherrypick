"""Item 174's script (metf_gate_item174.py): invented trades only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import math
import sqlite3
from datetime import datetime
from pathlib import Path

import pytest
from cherrypick.core import progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.store import RECORDER_DDL, VENDOR_DDL
from cherrypick.backtest.study import minutesource
from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "metf_gate_item174", Path(__file__).resolve().parents[1] / "scripts" / "metf_gate_item174.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

SPX = m.SETTINGS["SPX"]
UNLISTED = "2024-06-03"
DAYS = [UNLISTED, "2024-06-04", "2024-06-05"]
FED = "2024-06-12"


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def _extra(arm, rows, control):
    """What `trades` hands the result beside one arm's rows."""
    covered = {"eligible": [r["date"] for r in rows], "skipped": []}
    return {"rows": {"SPX": {arm: rows}}, "control": {"SPX": {arm: control}},
            "coverage": {"SPX": {arm: covered}}, "counts": {}, "no_credit": {}}  # fmt: skip


def test_the_result_is_one_the_queue_can_record():
    # The queue records the verdict only from this shape, and
    # holds the smoke to it: a result outside it is a study recorded by hand.
    rows = [
        {"date": f"2024-01-{d:02d}", "net": 1.0, "bp": 100.0, "days": 1, "rate": 0.0, "financed": 0.0}
        for d in range(2, 9)
    ]
    doc = json.loads(
        json.dumps(
            m.result_doc({"ema20-40-stop": rows}, extra=_extra("ema20-40-stop", rows, [])), default=str
        )
    )
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_smokes_then_studies():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


# --------------------------------------------------------------------------- invented markets
def _q(price, spread=0.1, delta=0.1):
    return {"bid": max(0.0, price - spread / 2), "ask": max(0.0, price - spread / 2) + spread, "delta": delta}


def _chain(spot, scale=1.0):
    """Every option worth its intrinsic plus a time value falling off with distance, so a 30-point
    spread about thirty points out brings the target credit."""
    out = {}
    for i in range(-40, 41):
        k = round(spot / (5 * scale)) * 5 * scale + i * 5 * scale
        for r in "PC":
            inside = max(0.0, (k - spot) if r == "P" else (spot - k))
            d = 0.5 * math.exp(-abs(k - spot) / (25 * scale))
            price = inside + 10 * scale * math.exp(-abs(k - spot) / (25 * scale))
            out[(k, r)] = _q(price, 0.1 * scale, -d if r == "P" else d)
    return out


def _session(slope, after=0.0, close=None):
    """A session whose spot moves `slope` a minute to 14:45 and `after` a minute from then."""
    trail, entries, marks = [], {}, []
    spot = 5000.0
    for minute in range(570, 960):
        t = f"{minute // 60:02d}:{minute % 60:02d}"
        spot += slope if minute <= 885 else after
        trail.append(spot)
        if t in m.ENTRY_TIMES:
            entries[t] = {"chain": _chain(spot), "spot": spot, "trail": list(trail)}
        if t >= m.ENTRY_TIMES[0]:
            marks.append((t, _chain(spot), spot))
    return {"close": spot if close is None else close, "entries": entries, "marks": marks}


def test_the_faster_average_over_the_slower_sells_puts_and_under_it_calls():
    up = [100.0 + i for i in range(60)]
    assert m.gate_side(up, (20, 40)) == "P"
    assert m.gate_side(up[::-1], (20, 40)) == "C"
    assert m.gate_side([100.0] * 60, (20, 40)) is None  # equal: no view, no entry
    assert m.gate_side(up[:39], (20, 40)) is None  # the slow one is not defined yet


def test_the_spread_is_the_one_nearest_the_target_credit_inside_the_band():
    chain = _chain(5000.0)
    (short, _), (long, _) = m.pick(chain, 5000.0, "P", 30.0, SPX["credit"])
    assert short < 5000.0 and long == short - 30.0
    (cs, _), (cl, _) = m.pick(chain, 5000.0, "C", 30.0, SPX["credit"])
    assert cs > 5000.0 and cl == cs + 30.0
    credits = {
        k: m.spread_mid(chain, ((k, "P"), (k - 30.0, "P"))) for k, r in chain if r == "P" and k <= 5000.0
    }
    best = min(abs(c - 2.0) for c in credits.values() if c is not None)
    assert abs(credits[short] - 2.0) == pytest.approx(best)


def test_too_little_credit_is_no_entry_and_a_store_that_stops_short_is_unpriced():
    flat = {k: _q(0.2) for k in _chain(5000.0)}
    assert m.pick(flat, 5000.0, "P", 30.0, SPX["credit"]) == "no credit"
    near = {k: q for k, q in _chain(5000.0).items() if k[0] >= 4965.0}
    assert m.pick(near, 5000.0, "P", 30.0, SPX["credit"]) == "past the store's strikes"
    assert m.pick({}, 5000.0, "P", 30.0, SPX["credit"]) == "unpriced"


def _marks(*mids):
    legs = ((4970.0, "P"), (4940.0, "P"))
    return legs, [
        (f"13:{i:02d}", {legs[0]: _q(v + 1.0), legs[1]: _q(1.0)}, 4990.0) for i, v in enumerate(mids)
    ]


def _pos(legs):
    return {"legs": legs, "right": "P", "credit": 2.0, "spot": 5000.0, "delta": 5.0, "bp": 2800.0,
            "fees": 3.0, "slip": 2.0}  # fmt: skip


def test_a_stop_fills_at_the_minute_after_its_trigger():
    legs, marks = _marks(3.9, 4.0, 5.5, 9.0)
    got = m.close_out(_pos(legs), marks, 5000.0, 2.0, "SPX")
    assert got["how"] == "stopped"
    assert got["gross"] == pytest.approx(-350.0)  # sold at 2.00, bought back at 5.50, not at 4.00
    assert got["fees"] > 3.0 and got["slip"] > 2.0


def test_a_one_minute_blowout_is_named_and_a_trigger_with_no_minute_after_it_settles():
    legs, marks = _marks(2.0, 12.0, 2.1)
    assert m.close_out(_pos(legs), marks, 5000.0, 2.0, "SPX")["how"] == "stopped, back under"
    legs, marks = _marks(2.0, 12.0)
    assert m.close_out(_pos(legs), marks, 5000.0, 2.0, "SPX")["how"] == "settled"


def test_a_held_spread_pays_what_it_owes_at_the_close():
    legs, marks = _marks(9.0, 9.0, 9.0)
    kept = m.close_out(_pos(legs), marks, 5000.0, None, "SPX")
    assert (kept["gross"], kept["fees"]) == (200.0, 3.0)
    part = m.close_out(_pos(legs), marks, 4960.0, None, "SPX")
    assert (part["gross"], part["fees"]) == (-800.0, 8.0)  # ten points owed, one leg in the money
    full = m.close_out(_pos(legs), marks, 4900.0, None, "SPX")
    assert (full["gross"], full["fees"]) == (-2800.0, 13.0)


def test_a_steady_rise_sells_six_put_spreads_and_beats_the_seller_with_no_view():
    got = m.play(_session(0.3), SPX)["ema20-40-hold"]
    assert [t for t, _ in got["entries"]] == list(m.ENTRY_TIMES)
    assert {e["right"] for _, e in got["entries"]} == {"P"}
    assert got["unpriced"] == 0 and got["control"] > 0


def test_a_late_reversal_stops_them_together_and_the_gate_loses_to_no_view():
    got = m.play(_session(0.3, after=-1.5), SPX)["ema20-40-stop"]
    assert all(e["how"].startswith("stopped") for _, e in got["entries"][-3:])
    assert got["control"] < 0


def test_a_missing_entry_minute_or_close_is_unpriced_never_quiet():
    s = _session(0.3)
    del s["entries"]["13:00"]
    got = m.play(s, SPX)["ema20-40-hold"]
    assert got["unpriced"] == 1 and len(got["entries"]) == 5
    assert m.play({**_session(0.3), "close": None}, SPX)["ema20-40-hold"]["unpriced"] == 6


def test_the_session_row_adds_its_entries_up():
    entries = m.play(_session(0.3), SPX)["ema20-40-hold"]["entries"]
    row = m.session_row("2024-06-04", entries, 0.05)
    assert row["bp"] == pytest.approx(sum(e["bp"] for _, e in entries))
    assert row["net"] == pytest.approx(sum(e["net"] for e in row["entries"]), abs=0.05)
    assert row["mid"] - row["net"] == pytest.approx(row["slippage"], abs=0.02)


def test_fed_decision_and_minutes_days_are_left_out():
    assert m.fed_day(FED) and m.fed_day("2024-07-03")
    assert not m.fed_day("2024-06-04")
    with pytest.raises(SystemExit):
        m.fed_day("2040-06-04")


# --------------------------------------------------------------------------- the verdict
def _control(value, n=400, wobble=5.0):
    days = [f"{y}-{mo:02d}-{d:02d}" for y in (2022, 2024) for mo in range(1, 11) for d in range(1, 21)][:n]
    return [{"date": d, "net": value + (wobble if i % 2 else -wobble)} for i, d in enumerate(days)]


def test_the_control_needs_its_t_both_halves_and_its_sessions():
    assert m.judge_control(_control(5.0))["verdict"] == "pass"
    assert m.judge_control(_control(0.0))["verdict"] == "fail"
    assert m.judge_control(_control(5.0, n=100))["verdict"] == "no verdict"
    one_half = [{**r, "net": r["net"] if r["date"] < "2023" else -0.5} for r in _control(9.0)]
    assert m.judge_control(one_half)["verdict"] == "fail"


def test_an_arm_passes_only_on_the_bars_and_the_control_together():
    rows = [{**r, "net": 100.0 + r["net"], "bp": 1000.0, "days": 1, "rate": 0.0, "financed": 0.0}
            for r in _control(0.0)]  # fmt: skip
    arm = "ema20-40-hold"

    def word(control):
        doc = m.result_doc({arm: rows}, extra=_extra(arm, rows, control))
        assert doc["bars_verdict"][arm] == "pass"
        assert doc["arms"][arm]["verdict"] == doc["verdict"][arm]
        return doc["verdict"][arm]

    assert word(_control(5.0)) == "pass"
    assert word(_control(0.0)) == "fail"
    assert word(_control(5.0, n=100)) == "no verdict"


# --------------------------------------------------------------------------- the store
def _write(path, symbol, scale):
    conn = sqlite3.connect(path)
    for ddl in RECORDER_DDL + VENDOR_DDL:
        conn.execute(ddl)
    conn.execute("INSERT INTO vendor_unlisted_days VALUES (?, ?, 'X', 0)", (symbol, UNLISTED))
    sid = 0
    for day in DAYS[1:]:
        for minute in range(570, 960):
            sid += 1
            ts = datetime.fromisoformat(day).replace(
                hour=minute // 60, minute=minute % 60, tzinfo=m.ET
            ).timestamp()  # fmt: skip
            spot = (5000.0 + 0.3 * (minute - 570)) * scale
            conn.execute("INSERT INTO gex_quote_samples VALUES (?, ?, ?, ?, ?)", (sid, symbol, day, ts, day))
            conn.execute("INSERT INTO gex_spot_history VALUES (?, ?, ?, ?)", (symbol, day, ts, spot))
            conn.executemany(
                "INSERT INTO gex_quotes (sample_id, side, strike, bid, ask, mid, delta) "
                "VALUES (?,?,?,?,?,?,?)",
                [
                    (sid, "PC".index(r), k, q["bid"], q["ask"], (q["bid"] + q["ask"]) / 2, q["delta"])
                    for (k, r), q in _chain(spot, scale).items()
                ],
            )
        conn.execute("INSERT INTO daily_closes VALUES (?, ?, ?, 0, 'test')", (symbol, day, spot))
    conn.commit()
    conn.close()


def _small_store(tmp_path):
    """Two sessions of whole chains at every minute, one day with no same-day expiry, in an SPX store
    and an XSP one at a tenth."""
    _write(tmp_path / "SPX.db", "SPX", 1.0)
    _write(tmp_path / "XSP.db", "XSP", 0.1)
    return minutesource.MinuteInputs("SPX.db", DAYS), tmp_path / "SPX.db"


@pytest.fixture
def xsp(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "open_xsp", lambda: sqlite3.connect(tmp_path / "XSP.db"))
    monkeypatch.setattr(m.common, "rate_reader", lambda days: lambda s: 0.05)


def test_the_replay_reads_both_stores_and_its_result_is_recordable(tmp_path, xsp):
    inputs, db = _small_store(tmp_path)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item174-replay") as rep:
            got = m.trades(inputs, conn, rep)
    finally:
        conn.close()
    assert set(got.model) == set(m.ARMS)
    for name in m.SETTINGS:
        rows = got.extra["rows"][name]["ema20-40-stop"]
        assert [r["date"] for r in rows] == DAYS[1:]
        assert all(len(r["entries"]) == 6 for r in rows)
        assert got.extra["coverage"][name]["ema20-40-stop"]["eligible"] == DAYS[1:]
    assert got.extra["counts"]["XSP"] == {"fed days": 0, "no same-day expiry": 1}
    big, small = (got.extra["rows"][n]["ema20-40-hold"][0] for n in ("SPX", "XSP"))
    assert small["bp"] == pytest.approx(big["bp"] / 10, rel=0.02)
    # the same session read whole in memory gives the same entries: only the held strikes are read later
    doc = json.loads(json.dumps(m.result_doc(got.model, extra=got.extra), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert set(doc["beside"]) == {"SPX-25-wide", "SPX-35-wide", "XSP"}


def test_a_later_minute_read_on_held_strikes_only_prices_as_the_whole_chain(tmp_path, xsp):
    _, db = _small_store(tmp_path)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item174-load") as rep:
            read = m.load_session(conn, "SPX", DAYS[1], [SPX], rep)
    finally:
        conn.close()
    whole = {**read, "marks": [(t, _chain(s), s) for t, _, s in read["marks"]]}
    assert m.play(read, SPX) == m.play(whole, SPX)


def test_the_study_does_not_go_quiet(tmp_path, xsp):
    inputs, db = _small_store(tmp_path)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item174-stall") as rep:
                m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()
