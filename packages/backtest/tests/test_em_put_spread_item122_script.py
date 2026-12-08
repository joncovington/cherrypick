"""Item 122's script (em_put_spread_item122.py): invented quotes only, the store never read."""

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

from cherrypick.backtest.store import RECORDER_DDL
from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "em_put_spread_item122", Path(__file__).resolve().parents[1] / "scripts" / "em_put_spread_item122.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

DAY = "2024-06-04"


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    rows = [
        {
            "date": f"2024-01-{d:02d}",
            "net": 1.0,
            "bp": 100.0,
            "days": 1,
            "rate": 0.0,
            "financed": 0.0,
            "credit": 1.0,
            "em": 30.0,
            "how": "settled 0 itm",
        }  # fmt: skip
        for d in range(2, 9)
    ]
    days = [r["date"] for r in rows]
    doc = json.loads(json.dumps(m.result_doc({a: rows for a in m.ARMS}, m.unpriced(days, {})), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_smokes_then_studies_with_no_fetch():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


def test_the_sessions_leave_out_holidays_weekends_and_early_closes():
    days = m.sessions_in("2024-07-01", "2024-07-08")
    # 07-03 closes at 13:00, 07-04 is a holiday, 07-06/07 a weekend.
    assert days == ["2024-07-01", "2024-07-02", "2024-07-05", "2024-07-08"]


# --------------------------------------------------------------------------- invented chains
def _chain(spot: float, hours: float, *, step: float = 5.0, width: int = 40, vol: float = 0.15) -> dict:
    """Black-Scholes at `vol`, r = 0, `hours` to the close, bid/ask a dime either side of mid."""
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
            px = max(px, 0.05)
            out[(k, r)] = {"bid": round(max(px - 0.1, 0.0), 2), "ask": round(px + 0.1, 2), "delta": d}
    return out


def test_the_expected_move_is_the_straddle_nearest_spot():
    chain = {
        (5000.0, "C"): {"bid": 14.0, "ask": 15.0, "delta": 0.5},
        (5000.0, "P"): {"bid": 15.0, "ask": 16.0, "delta": -0.5},
        (5005.0, "C"): {"bid": 11.0, "ask": 12.0, "delta": 0.4},
        (5005.0, "P"): {"bid": 17.0, "ask": 18.0, "delta": -0.6},
    }
    assert m.expected_move(chain, 5001.0) == pytest.approx(14.5 + 15.5)
    # A one-sided call at the nearest strike passes it over.
    chain[(5000.0, "C")] = {"bid": 14.0, "ask": None, "delta": 0.5}
    assert m.expected_move(chain, 5001.0) == pytest.approx(11.5 + 17.5)


def test_the_short_is_the_highest_put_at_or_under_spot_less_the_move():
    chain = _chain(5000.0, 6.0)
    em = m.expected_move(chain, 5000.0)
    short = m.pick_short(chain, 5000.0, em)
    assert short <= 5000.0 - em < short + 5.0


def _session(spot: float, path: list[float], *, hours0: float = 6.0) -> dict:
    """10:00 chain at `spot`, then one mark a minute for each spot in `path`."""
    marks = []
    for i, s in enumerate(path, start=1):
        t = f"{10 + i // 60:02d}:{i % 60:02d}"
        bars = {k: q for k, q in _chain(s, hours0 - i / 60).items() if k[1] == "P"}
        marks.append((t, (bars, s)))
    return {"chain": _chain(spot, hours0), "spot": spot, "close": path[-1] if path else spot, "marks": marks}


def test_a_quiet_day_takes_the_targets_and_holds_to_a_full_credit():
    sess = _session(5000.0, [5000.0 + 0.1 * i for i in range(300)])
    t = m.trade(sess, sess["close"], fill="mid")
    assert t["arms"]["hold"]["how"] == "settled 0 itm"
    assert t["arms"]["hold"]["net"] == pytest.approx(t["credit"] * 100 - t["arms"]["hold"]["cost"], abs=0.01)
    assert t["arms"]["pt25"]["how"].startswith("bought")
    assert t["arms"]["pt50"]["how"].startswith("bought")
    assert t["arms"]["pt25"]["how"] <= t["arms"]["pt50"]["how"]  # 25% kept comes no later than 50%
    for arm, keep in (("pt25", 0.25), ("pt50", 0.50)):
        a = t["arms"][arm]
        assert a["net"] + a["cost"] >= keep * t["credit"] * 100 - 0.01  # the target is banked at mid


def test_a_selloff_through_both_strikes_loses_the_width_less_the_credit():
    sess = _session(5000.0, [5000.0 - 0.5 * i for i in range(300)])
    t = m.trade(sess, 4800.0, fill="mid")
    for arm in m.ARMS:
        a = t["arms"][arm]
        assert a["how"] == "settled 2 itm"
        assert a["net"] == pytest.approx((t["credit"] - m.WIDTH) * 100 - a["cost"], abs=0.01)


def test_the_model_fill_costs_more_than_mid():
    sess = _session(5000.0, [5000.0] * 10)
    assert (
        m.trade(sess, 5000.0, fill="model")["arms"]["hold"]["cost"]
        > m.trade(sess, 5000.0, fill="mid")["arms"]["hold"]["cost"]
    )


def test_a_session_without_its_10_00_sample_is_skipped():
    assert m.trade({"chain": None, "spot": None, "close": 5000.0, "marks": []}, 5000.0, fill="model") == {
        "skip": "no 10:00 same-day sample"
    }


def test_the_kit_row_finances_the_entry_delta_to_the_exit():
    sess = _session(5000.0, [5000.0 + 0.1 * i for i in range(300)])
    t = m.trade(sess, sess["close"], fill="model")
    row = m.kit_row(DAY, t, "hold", 0.0)
    assert t["delta"] > 0  # a short put spread is long the index
    assert row["financed"] == pytest.approx(t["delta"] * (sess["close"] - 5000.0), abs=0.01)
    assert row["days"] == m.DAYS_HELD and row["bp"] == t["bp"]


# --------------------------------------------------------------------------- the store
def _ts(day: str, hhmm: str) -> float:
    return datetime.fromisoformat(f"{day}T{hhmm}:00").replace(tzinfo=m.ET).timestamp()


def _small_store(tmp_path):
    """Two sessions at every minute 09:31-15:59, each sample a full 81-strike chain both sides, plus
    many other sessions' rows, so a scan costs far more than a seek. Returns (sessions, path)."""
    path = tmp_path / "zero.db"
    conn = sqlite3.connect(path)
    for ddl in RECORDER_DDL:
        conn.execute(ddl)
    sid = 0
    days = ["2024-06-03", DAY, "2024-06-05", "2024-06-06"]
    for day in days:
        conn.execute("INSERT INTO daily_closes VALUES ('SPX', ?, 5010.0, 0, 'test')", (day,))
        for minute in range(31, 390 + 30):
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
    conn.commit()
    conn.close()
    return [DAY, "2024-06-05"], path


def _trades(db, days):
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item122-replay") as rep:
            return m.trades(days, conn, rep, rate=lambda _d: 0.05)
    finally:
        conn.close()


def test_the_replay_reads_the_store(tmp_path):
    days, db = _small_store(tmp_path)
    got = _trades(db, days)
    rows, skips = got["by_fill"]["model"]
    assert skips == {}
    assert [r["date"] for r in rows["hold"]] == days
    assert all(r["how"] == "settled 0 itm" for r in rows["hold"])
    # A slow rise decays both puts: the targets are bought back from the narrowed minutes.
    assert all(r["how"].startswith("bought") for a in ("pt25", "pt50") for r in rows[a])
    assert set(got["neighbors"]) == {"em_mult=0.7", "em_mult=1.0", "width=10", "width=30"}
    assert all(len(v["hold"]) == 2 for v in got["neighbors"].values())
    assert got["settled_by"] == {"test": 2}
    assert got["fingerprint"]["sessions"] == 2


def test_the_later_minutes_hold_only_the_strikes_a_setting_could_trade(tmp_path):
    _, db = _small_store(tmp_path)
    conn = sqlite3.connect(db)
    try:
        s = m.load_session(conn, DAY)
    finally:
        conn.close()
    assert len(s["marks"]) == 359  # 10:01 through 15:59
    wanted = set(m.candidate_strikes(s["chain"], s["spot"]))
    assert 2 <= len(wanted) <= 2 * len(m.SETTINGS)
    assert all({k for k, _ in bars} <= wanted for _, (bars, _) in s["marks"])


def test_the_written_document_is_one_the_queue_can_record(tmp_path):
    days, db = _small_store(tmp_path)
    doc = json.loads(json.dumps(m.document(_trades(db, days), days), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["beside"]["settled_by"] == {"test": 2}
    assert set(doc["beside"]["paired_vs_hold"]) == {"pt25", "pt50"}


def test_a_run_where_every_session_skips_still_writes_its_document(tmp_path):
    _, db = _small_store(tmp_path)
    days = ["2024-06-10", "2024-06-11"]  # sessions the store does not hold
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
            with progress.Reporter("item122-stall") as rep:
                m.trades(inputs, conn, rep, rate=lambda _d: 0.05)
        finally:
            conn.close()
    guard.assert_quiet()


def test_the_trade_sells_at_0_85_of_the_straddle():
    sess = _session(5000.0, [5000.0] * 5)
    t = m.trade(sess, 5000.0, fill="mid")
    assert m.EM_MULT == 0.85
    assert t["short"] <= 5000.0 - 0.85 * t["em"] < t["short"] + 5.0


def test_the_rows_file_is_this_results_and_holds_what_its_verdict_read(tmp_path):
    days, db = _small_store(tmp_path)
    got = _trades(db, days)
    doc = json.loads(json.dumps(m.document(got, days), default=str))
    lines = m.rows_file(got, doc)
    head, body = lines[0], lines[1:]
    assert head["study"] == "item122" and head["inputs"] == doc["inputs"]
    assert head["fills"] == list(m.FILLS) and head["verdict_fill"] == m.VERDICT_FILL
    assert all(w["judged"] for w in head["windows"])
    assert {w["key"] for w in head["windows"]} == (
        {"judged"} if not m.RULE["splits"] else {"design", "holdout1"}
    )
    for arm, b in doc["arms"].items():
        for i, part in enumerate(b["parts"]):
            key = head["windows"][i]["key"]
            got_n = sum(1 for r in body if (r["arm"], r["fill"], r["window"]) == (arm, m.VERDICT_FILL, key))
            assert got_n == (0 if part["verdict"] == kit_rule.NOT_READ else part["n"])
    assert {r["fill"] for r in body} == set(m.FILLS)
