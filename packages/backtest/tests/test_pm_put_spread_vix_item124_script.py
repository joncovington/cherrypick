"""Item 124's script (pm_put_spread_vix_item124.py): invented quotes only, the store never read."""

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
    "pm_put_spread_vix_item124",
    Path(__file__).resolve().parents[1] / "scripts" / "pm_put_spread_vix_item124.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

DAY = "2024-06-04"


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_declared_parent_is_item_123_and_its_own_floor():
    """Compare › studies reads PARENT as a literal: it must name item 123 and this script's floor."""
    assert m.PARENT["study"] == "item123"
    assert m.PARENT["filter"] == {"measure": "prior_vix_close", "above": m.VIX_FLOOR}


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


def _session(spot: float, path: list[float], *, hours0: float = 2.0) -> dict:
    """14:00 chain at `spot`, then one mark a minute for each spot in `path`."""
    marks = []
    for i, s in enumerate(path, start=1):
        t = f"{14 + i // 60:02d}:{i % 60:02d}"
        bars = {k: q for k, q in _chain(s, hours0 - i / 60).items() if k[1] == "P"}
        marks.append((t, (bars, s)))
    return {"chain": _chain(spot, hours0), "spot": spot, "close": path[-1] if path else spot, "marks": marks}


def test_a_quiet_day_stops_nothing_and_every_arm_keeps_the_full_credit():
    sess = _session(5000.0, [5000.0 + 0.1 * i for i in range(119)])
    t = m.trade(sess, sess["close"], fill="mid")
    for arm in m.ARMS:
        a = t["arms"][arm]
        assert a["how"] == "settled 0 itm"
        assert a["net"] == pytest.approx(t["credit"] * 100 - a["cost"], abs=0.01)


def test_a_selloff_stops_each_arm_at_its_first_minute_past_its_loss():
    path = [5000.0 - 0.5 * i for i in range(119)]
    sess = _session(5000.0, path)
    t = m.trade(sess, path[-1], fill="mid")
    legs = m.spread_legs(t["short"], m.WIDTH)

    def price(j: int) -> float:
        return m.spread_mid(m.quotes_for(sess["marks"][j][1][0], legs), legs)

    hold = t["arms"]["hold"]
    assert hold["how"] == "settled 2 itm"
    assert hold["net"] == pytest.approx((t["credit"] - m.WIDTH) * 100 - hold["cost"], abs=0.01)
    when = {}
    for arm, stop in m.STOPS.items():
        if stop is None:
            continue
        a = t["arms"][arm]
        assert a["how"].startswith("stopped")
        when[arm] = a["how"].split()[1]
        i = next(i for i, (hhmm, _) in enumerate(sess["marks"]) if hhmm == when[arm])
        assert price(i) >= (1 + stop) * t["credit"] > price(i - 1)  # the first minute past it
        assert -(a["net"] + a["cost"]) >= stop * t["credit"] * 100 - 0.01  # a loss of `stop` credits
        assert a["net"] > hold["net"]  # cut before the width
    assert when["stop1"] < when["stop2"] < when["stop3"]


def test_the_model_fill_costs_more_than_mid():
    sess = _session(5000.0, [5000.0] * 10)
    assert (
        m.trade(sess, 5000.0, fill="model")["arms"]["hold"]["cost"]
        > m.trade(sess, 5000.0, fill="mid")["arms"]["hold"]["cost"]
    )


def test_a_session_without_its_14_00_sample_is_skipped():
    assert m.trade({"chain": None, "spot": None, "close": 5000.0, "marks": []}, 5000.0, fill="model") == {
        "skip": "no 14:00 same-day sample"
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


def _small_store(tmp_path, fall: float = 0.0):
    """Two sessions at every minute 09:31-15:59, each sample a full 81-strike chain both sides, plus
    many other sessions' rows, so a scan costs far more than a seek. Spot rises slowly all day, and
    after 14:00 falls `fall` points a minute; the close is the last minute's spot. Returns (sessions,
    path)."""
    path = tmp_path / "zero.db"
    conn = sqlite3.connect(path)
    for ddl in RECORDER_DDL + VENDOR_DDL:
        conn.execute(ddl)
    conn.execute("INSERT INTO vendor_unlisted_days VALUES ('SPX', '2024-06-06', 'SPXW', 0)")
    sid = 0
    days = ["2024-06-03", DAY, "2024-06-05", "2024-06-06"]
    for day in days:
        for minute in range(31, 390 + 30):
            hhmm = f"{9 + minute // 60:02d}:{minute % 60:02d}"
            if hhmm > "15:59":
                break
            sid += 1
            ts = _ts(day, hhmm)
            spot = 5000.0 + (minute - 30) / 39 - fall * max(0, minute - 270)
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
        with progress.Reporter("item124-replay") as rep:
            return m.trades(days, conn, rep, rate=lambda _d: 0.05)
    finally:
        conn.close()


def test_the_replay_reads_the_store(tmp_path):
    days, db = _small_store(tmp_path)
    got = _trades(db, days)
    rows, skips = got["by_fill"]["model"]
    assert skips == {}
    assert [r["date"] for r in rows["hold"]] == days
    # A slow rise stops nothing: every arm settles out of the money.
    assert all(r["how"] == "settled 0 itm" for a in m.ARMS for r in rows[a])
    assert set(got["neighbors"]) == {"em_mult=0.7", "em_mult=1.0", "width=10", "width=30"}
    assert all(len(v["hold"]) == 2 for v in got["neighbors"].values())
    assert got["settled"] == {d: "test" for d in days}
    assert got["fingerprint"]["sessions"] == 2


def test_a_falling_afternoon_is_stopped_from_the_narrowed_minutes(tmp_path):
    days, db = _small_store(tmp_path, fall=1.0)
    rows, skips = _trades(db, days)["by_fill"]["model"]
    assert skips == {}
    assert all(r["how"].startswith("settled") and r["how"] != "settled 0 itm" for r in rows["hold"])
    assert all(r["how"].startswith("stopped") for a in ("stop1", "stop2", "stop3") for r in rows[a])
    assert all(s["net"] > h["net"] for s, h in zip(rows["stop1"], rows["hold"], strict=True))


def test_the_later_minutes_hold_only_the_strikes_a_setting_could_trade(tmp_path):
    _, db = _small_store(tmp_path)
    conn = sqlite3.connect(db)
    try:
        s = m.load_session(conn, DAY)
    finally:
        conn.close()
    assert len(s["marks"]) == 119  # 14:01 through 15:59
    wanted = set(m.candidate_strikes(s["chain"], s["spot"]))
    assert 2 <= len(wanted) <= 2 * len(m.SETTINGS)
    assert all({k for k, _ in bars} <= wanted for _, (bars, _) in s["marks"])


def test_the_written_document_is_one_the_queue_can_record(tmp_path):
    days, db = _small_store(tmp_path)
    doc = json.loads(json.dumps(m.document(_trades(db, days), days), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["beside"]["settled_by"] == {"test": 2}
    assert set(doc["beside"]["paired_vs_hold"]) == {"stop1", "stop2", "stop3"}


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
            with progress.Reporter("item124-stall") as rep:
                m.trades(inputs, conn, rep, rate=lambda _d: 0.05)
        finally:
            conn.close()
    guard.assert_quiet()


def test_the_trade_sells_at_0_85_of_the_straddle_at_14_00():
    sess = _session(5000.0, [5000.0] * 5)
    t = m.trade(sess, 5000.0, fill="mid")
    assert m.EM_MULT == 0.85 and m.ENTRY_TIME == "14:00"
    assert t["short"] <= 5000.0 - 0.85 * t["em"] < t["short"] + 5.0


def test_every_judged_session_is_holdout_judged_once_and_unread():
    # The store's same-day sessions start after the suite's 2020-01-01 split: no design part, one read.
    assert m.RULE["splits"] == [] and "holdout_min_n" not in m.RULE
    assert m.WINDOW["from"] >= "2020-01-01"
    # Judged only before item 123's window, which items 122 and 123 read; that window is reported.
    assert m.WINDOW["through"] < m.SEEN["from"] == "2022-05-16"


def test_the_vix_band_is_meics_on_the_close_before_the_session():
    assert [m.vix_band(v) for v in (12.0, 18.0, 18.01, 25.0, 30.0, 35.0, 40.0, None)] == [
        "low", "low", "elevated", "elevated", "high", "high", "crisis", "unread",
    ]  # fmt: skip
    closes = {"2024-06-03": 13.0, "2024-06-04": 26.0, "2024-06-05": 19.0}
    # Each session reads the close before it, never its own.
    assert m.prior_closes(closes, ["2024-06-03", "2024-06-04", "2024-06-05", "2024-06-06"]) == {
        "2024-06-03": None, "2024-06-04": 13.0, "2024-06-05": 26.0, "2024-06-06": 19.0,
    }  # fmt: skip


def test_the_document_reports_each_arm_by_vix_band(tmp_path):
    days, db = _small_store(tmp_path)
    prior = {days[0]: 14.0, days[1]: 28.0}
    doc = json.loads(json.dumps(m.document(_trades(db, days), days, prior), default=str))
    bands = doc["beside"]["by_vix_band"]
    assert set(bands) == set(m.ARMS)
    assert list(bands["hold"]) == ["low", "elevated", "high", "crisis"]
    assert [bands["hold"][b]["n"] for b in ("low", "elevated", "high", "crisis")] == [1, 0, 1, 0]


# --------------------------------------------------------------------------- the filter
def test_a_session_trades_only_above_the_floor_with_a_same_day_expiry_listed():
    days = ["2021-03-01", "2021-03-02", "2021-03-03", "2021-03-04", "2021-03-05"]
    prior = dict(zip(days, (25.0, 30.0, 18.0, None, 18.01), strict=True))
    keep, aside = m.eligible(days, {"2021-03-02"}, prior)
    assert m.VIX_FLOOR == 18.0
    assert keep == ["2021-03-01", "2021-03-05"]
    assert aside == {
        "2021-03-02": "no same-day expiry listed",
        "2021-03-03": "D-1 VIX at or below the floor",  # 18 is MEIC's low band: not traded
        "2021-03-04": "no D-1 VIX close",
    }


def test_the_unlisted_days_are_the_stores(tmp_path):
    _, db = _small_store(tmp_path)
    conn = sqlite3.connect(db)
    try:
        assert m.unlisted_days(conn) == {"2024-06-06"}
    finally:
        conn.close()


def test_only_the_judged_sessions_reach_the_verdict_and_the_seen_ones_are_reported(tmp_path):
    days, db = _small_store(tmp_path)
    got = _trades(db, days)
    judged, seen = [days[0]], [days[1]]
    prior = {days[0]: 22.0, days[1]: 30.0}
    aside = {"2024-06-06": "no same-day expiry listed"}
    doc = json.loads(json.dumps(m.document(got, judged, prior, aside=aside, seen_days=seen), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["window"]["sessions"] == 1
    assert doc["window"]["set_aside"] == {"no same-day expiry listed": 1}
    assert doc["beside"]["settled_by"] == {"test": 1}
    assert {b: v["n"] for b, v in doc["beside"]["by_vix_band"]["hold"].items()} == {
        "low": 0, "elevated": 1, "high": 0, "crisis": 0,
    }  # fmt: skip
    seen_doc = doc["beside"]["seen_window"]
    assert seen_doc["sessions"] == 1 and seen_doc["arms"]["hold"]["n"] == 1
    assert seen_doc["by_vix_band"]["hold"]["high"]["n"] == 1
    assert set(seen_doc["by_year"]["hold"]) == {"2024"}


def test_the_seen_sessions_never_move_the_verdict(tmp_path):
    days, db = _small_store(tmp_path, fall=1.0)
    got = _trades(db, days)
    alone = m.document(m.only_days(got, [days[0]]), [days[0]])
    beside = m.document(got, [days[0]], seen_days=[days[1]])
    for a in m.ARMS:
        assert alone["arms"][a] == beside["arms"][a]


def test_the_rows_file_is_this_results_and_holds_judged_and_seen_apart(tmp_path):
    days, db = _small_store(tmp_path)
    got = _trades(db, days)
    judged, seen = days[:1], days[1:]
    doc = json.loads(json.dumps(m.document(got, judged, seen_days=seen), default=str))
    lines = m.rows_file(
        got,
        doc,
        judged={"from": judged[0], "through": judged[-1]},
        seen={"from": seen[0], "through": seen[-1]},
    )
    head, body = lines[0], lines[1:]
    assert head["study"] == "item124" and head["inputs"] == doc["inputs"]
    assert [(w["key"], w["judged"]) for w in head["windows"]] == [("judged", True), ("seen", False)]
    for arm, b in doc["arms"].items():
        n = sum(1 for r in body if (r["arm"], r["fill"], r["window"]) == (arm, m.VERDICT_FILL, "judged"))
        assert n == b["parts"][0]["n"]
    assert {r["date"] for r in body if r["window"] == "seen"} <= set(seen)
    assert {r["fill"] for r in body} == set(m.FILLS)
