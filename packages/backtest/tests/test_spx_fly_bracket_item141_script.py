"""Item 141's script (spx_fly_bracket_item141.py): invented quotes only, the store never read."""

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
from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "spx_fly_bracket_item141", Path(__file__).resolve().parents[1] / "scripts" / "spx_fly_bracket_item141.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

DAY = "2024-06-04"


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_one_read_no_split_from_the_stores_first_session():
    assert m.RULE["splits"] == [] and "holdout_min_n" not in m.RULE
    assert m.WINDOW["from"] == "2020-01-02" and m.WINDOW["store"] == "SPX-60s-full.db"
    assert m.ARMS == ("bracket",) and m.VERDICT_FILL == "model"


def test_the_declared_setting():
    assert (m.ENTRY_TIME, m.CENTER_FROM, m.CENTER_BY) == ("09:45", "09:46", "12:00")
    assert (m.WIDTH, m.GRID, m.OFFSET_MULT, m.RATIO) == (10, 5, 0.5, 5)


def test_the_result_is_one_the_queue_can_record():
    rows = [
        {
            "date": f"2024-01-{d:02d}",
            "net": 1.0,
            "bp": 100.0,
            "days": 1,
            "rate": 0.0,
            "financed": 0.0,
            "debit": 3.0,
            "offset": 20.0,
            "cheap": True,
        }  # fmt: skip
        for d in range(2, 9)
    ]
    days = [r["date"] for r in rows]
    doc = json.loads(json.dumps(m.result_doc({"bracket": rows}, m.unpriced(days, {})), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_smokes_then_studies_with_no_fetch():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


def test_the_sessions_leave_out_holidays_weekends_and_early_closes():
    assert m.sessions_in("2024-07-01", "2024-07-08") == [
        "2024-07-01",
        "2024-07-02",
        "2024-07-05",
        "2024-07-08",
    ]


# --------------------------------------------------------------------------- invented chains
def _chain(spot: float, hours: float, *, step: float = 5.0, width: int = 40, vol: float = 0.15) -> dict:
    """Black-Scholes at `vol`, r = 0, `hours` to the close, bid/ask a nickel either side of mid."""
    t = max(hours, 0.05) / (24 * 365)
    out = {}
    for i in range(-width, width + 1):
        k = round(spot / step) * step + i * step
        d1 = (math.log(spot / k) + 0.5 * vol * vol * t) / (vol * math.sqrt(t))
        nd1 = 0.5 * (1 + math.erf(d1 / math.sqrt(2)))
        nd2 = 0.5 * (1 + math.erf((d1 - vol * math.sqrt(t)) / math.sqrt(2)))
        call = spot * nd1 - k * nd2
        put = call - spot + k
        for r, px, d in (("C", call, nd1), ("P", put, nd1 - 1)):
            px = max(px, 0.10)
            out[(k, r)] = {"bid": round(px - 0.05, 2), "ask": round(px + 0.05, 2), "delta": d}
    return out


def _session(spot: float, path: list[float]) -> dict:
    """09:45 chain at `spot`, then one call mark a minute from 09:46 for each spot in `path`."""
    marks = []
    for i, s in enumerate(path, start=1):
        minute = 45 + i
        t = f"{9 + minute // 60:02d}:{minute % 60:02d}"
        bars = {k: q for k, q in _chain(s, 6.25 - i / 60).items() if k[1] == "C"}
        marks.append((t, (bars, s)))
    return {"chain": _chain(spot, 6.25), "spot": spot, "close": path[-1] if path else spot, "marks": marks}


def test_the_straddle_is_at_the_strike_nearest_spot_and_sets_the_offset():
    chain = _chain(5001.0, 6.25)
    k0, strad = m.straddle(chain, 5001.0)
    assert k0 == 5000.0
    assert strad == pytest.approx(m.mid(chain[(5000.0, "C")]) + m.mid(chain[(5000.0, "P")]))
    assert m.offset_of(41.0) == 20 and m.offset_of(44.0) == 20 and m.offset_of(46.0) == 25
    assert m.offset_of(3.0) == 5  # at least one step


def test_a_fly_is_long_the_wings_and_short_twice_the_body():
    assert m.fly_legs(5000.0, "P", 10) == [((4990.0, "P"), 1), ((5000.0, "P"), -2), ((5010.0, "P"), 1)]
    legs = m.fly_legs(5000.0, "C", 10)
    assert m.settled_at(legs, 5000.0) == (10.0, 1)  # the body itself settles at zero
    assert m.settled_at(legs, 5004.0) == (6.0, 2)
    assert m.settled_at(legs, 5030.0) == (0.0, 3)
    assert m.settled_at(m.fly_legs(5000.0, "P", 10), 4995.0) == (5.0, 2)


def test_the_outer_flies_sit_half_a_straddle_from_k0():
    sess = _session(5000.0, [5000.0] * 10)
    t = m.trade(sess, 5000.0, 0.0, fill="mid")
    assert "skip" not in t
    assert t["flies"]["put"]["center"] == t["k0"] - t["offset"]
    assert t["flies"]["call"]["center"] == t["k0"] + t["offset"]
    assert t["offset"] == m.offset_of(t["straddle"])


def test_the_center_is_bought_the_first_minute_it_is_cheap_enough():
    # Spot sits on 5000: the at-the-money fly dearens as the morning passes, so a bar between its first
    # and later debits is met only by the minutes before it crosses.
    sess = _session(5000.0, [5000.0] * 135)
    legs = m.fly_legs(5000.0, "C", 10)
    debits = [m.debit_mid(m.quotes_for(b, legs), legs) for _, (b, _) in sess["marks"]]
    assert debits[0] < debits[-1]
    f = m.center_fly(sess, "mid", 10, 5)
    assert f["cheap"] is True and f["at"] == "09:46" and debits[0] <= 2.0
    # Spot opens away from any strike's fly being cheap, then the fly is first cheap at a later minute.
    sess2 = _session(5000.0, [5000.0] * 3 + [5002.0] * 3)
    legs2 = m.fly_legs(5000.0, "C", 10)
    d2 = [m.debit_mid(m.quotes_for(b, legs2), legs2) for _, (b, _) in sess2["marks"]]
    bar = (d2[2] + d2[3]) / 2  # under the on-strike minutes' debits, over the off-strike ones'
    g2 = m.center_fly(sess2, "mid", 10, 10 / bar)
    assert d2[3] < bar < d2[2] and g2["cheap"] is True and g2["at"] == sess2["marks"][3][0]
    # A bar the fly can never meet buys it at the last minute, noon.
    g = m.center_fly(sess, "mid", 10, 1000)
    assert g["cheap"] is False and g["at"] == sess["marks"][-1][0] == "12:00"


def test_the_center_follows_spot_minute_by_minute():
    sess = _session(5000.0, [5000.0, 5003.0, 5011.0])
    g = m.center_fly(sess, "mid", 10, 1000)
    assert g["center"] == 5010.0 and g["at"] == "09:48"


def test_a_session_whose_center_cannot_be_priced_is_skipped_for_the_bracket_but_its_outer_flies_kept():
    sess = _session(5000.0, [5000.0] * 3)
    sess["marks"] = []
    t = m.trade(sess, 5000.0, 0.0, fill="mid")
    assert t["skip"].startswith("center fly")
    assert set(t["flies"]) == {"put", "call"}


def test_a_settlement_on_a_body_pays_the_width_less_the_debit_and_costs():
    sess = _session(5000.0, [5000.0] * 10)
    t = m.trade(sess, 5000.0, 0.0, fill="mid")
    c = t["flies"]["center"]
    assert c["net"] == pytest.approx((m.WIDTH - c["debit"]) * 100 - c["cost"], abs=0.01)
    p = t["flies"]["put"]
    assert p["net"] == pytest.approx(-p["debit"] * 100 - p["cost"], abs=0.01)  # put fly far below: zero


def test_the_fills_cost_model_and_half_more_than_mid():
    sess = _session(5000.0, [5000.0] * 10)
    cost = {f: m.trade(sess, 5000.0, 0.0, fill=f)["flies"]["put"]["cost"] for f in m.FILLS}
    assert cost["mid"] < cost["model"] and cost["mid"] < cost["half"]


def test_the_bracket_row_sums_the_three_flies():
    sess = _session(5000.0, [5000.0] * 10)
    t = m.trade(sess, 5003.0, 0.05, fill="model")
    row = m.kit_row(DAY, t, 0.05)
    assert row["net"] == pytest.approx(sum(f["net"] for f in t["flies"].values()), abs=0.02)
    assert row["bp"] == pytest.approx(sum(f["debit"] for f in t["flies"].values()) * 100, abs=0.05)
    assert row["days"] == 1 and row["rate"] == 0.05


# --------------------------------------------------------------------------- the store
def _ts(day: str, hhmm: str) -> float:
    return datetime.fromisoformat(f"{day}T{hhmm}:00").replace(tzinfo=m.ET).timestamp()


def _small_store(tmp_path):
    """Sessions at every minute 09:31-15:59, each sample a full 81-strike chain both sides, plus many
    other sessions' rows, so a scan costs far more than a seek. Spot drifts up slowly; the close is
    the last minute's spot. Returns (sessions, path)."""
    path = tmp_path / "zero.db"
    conn = sqlite3.connect(path)
    for ddl in RECORDER_DDL + VENDOR_DDL:
        conn.execute(ddl)
    conn.execute("INSERT INTO vendor_unlisted_days VALUES ('SPX', '2024-06-06', 'SPXW', 0)")
    sid = 0
    for day in ["2024-06-03", DAY, "2024-06-05", "2024-06-06"]:
        for minute in range(31, 420):
            hhmm = f"{9 + minute // 60:02d}:{minute % 60:02d}"
            if hhmm > "15:59":
                break
            sid += 1
            ts = _ts(day, hhmm)
            spot = 5000.0 + (minute - 30) / 39
            conn.execute("INSERT INTO gex_quote_samples VALUES (?, 'SPX', ?, ?, ?)", (sid, day, ts, day))
            conn.execute("INSERT INTO gex_spot_history VALUES ('SPX', ?, ?, ?)", (day, ts, spot))
            conn.executemany(
                "INSERT INTO gex_quotes (sample_id, side, strike, bid, ask, mid, delta) "
                "VALUES (?,?,?,?,?,?,?)",
                [
                    (sid, 0 if r == "P" else 1, k, q["bid"], q["ask"], (q["bid"] + q["ask"]) / 2, q["delta"])
                    for (k, r), q in _chain(spot, (960 - minute - 30) / 60).items()
                ],
            )
        conn.execute("INSERT INTO daily_closes VALUES ('SPX', ?, ?, 0, 'test')", (day, spot))
    conn.commit()
    conn.close()
    return [DAY, "2024-06-05"], path


def _trades(db, days):
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item141-replay") as rep:
            return m.trades(days, conn, rep, rate=lambda _d: 0.05)
    finally:
        conn.close()


def test_the_replay_reads_the_store(tmp_path):
    days, db = _small_store(tmp_path)
    got = _trades(db, days)
    rows, skips = got["by_fill"]["model"]
    assert skips == {}
    assert [r["date"] for r in rows["bracket"]] == days
    assert {n: len(v) for n, v in got["flies"].items()} == {"put": 2, "call": 2, "center": 2}
    assert set(got["neighbors"]) == {
        "offset_mult=0.4", "offset_mult=0.6", "width=5", "width=15", "ratio=4", "ratio=6",
    }  # fmt: skip
    assert got["settled"] == {d: "test" for d in days}


def test_the_later_minutes_hold_only_calls_near_spot_through_noon(tmp_path):
    _, db = _small_store(tmp_path)
    conn = sqlite3.connect(db)
    try:
        s = m.load_session(conn, DAY)
    finally:
        conn.close()
    assert s["marks"][0][0] == "09:46" and s["marks"][-1][0] == "12:00"
    assert all(
        all(r == "C" and abs(k - spot) <= m.CENTER_BAND for k, r in bars) for _, (bars, spot) in s["marks"]
    )


def test_the_unlisted_days_are_set_aside(tmp_path):
    _, db = _small_store(tmp_path)
    conn = sqlite3.connect(db)
    try:
        unlisted = m.unlisted_days(conn)
        assert m.last_session(conn) == "2024-06-06"
    finally:
        conn.close()
    keep, aside = m.eligible(["2024-06-05", "2024-06-06"], unlisted)
    assert keep == ["2024-06-05"] and aside == {"2024-06-06": "no same-day expiry listed"}


def test_the_written_document_is_one_the_queue_can_record(tmp_path):
    days, db = _small_store(tmp_path)
    got = _trades(db, days)
    doc = json.loads(json.dumps(m.document(got, days), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["window"]["through"] == days[-1]
    assert set(doc["beside"]["flies"]) == set(m.FLIES)
    assert sum(doc["beside"]["center_cheap"].values()) == 2
    lines = m.rows_file(got, doc)
    assert lines[0]["study"] == "item141"
    assert {r["fill"] for r in lines[1:]} == set(m.FILLS)


def test_a_run_where_every_session_skips_still_writes_its_document(tmp_path):
    _, db = _small_store(tmp_path)
    days = ["2024-06-10", "2024-06-11"]
    got = _trades(db, days)
    assert got["by_fill"]["model"][1] == {d: "no settlement close" for d in days}
    doc = json.loads(json.dumps(m.document(got, days), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_study_does_not_go_quiet(tmp_path):
    inputs, db = _small_store(tmp_path)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item141-stall") as rep:
                m.trades(inputs, conn, rep, rate=lambda _d: 0.05)
        finally:
            conn.close()
    guard.assert_quiet()
