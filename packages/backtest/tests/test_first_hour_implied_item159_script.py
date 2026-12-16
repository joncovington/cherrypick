"""Item 159's script (first_hour_implied_item159.py): invented prices only; the store is never read."""

from __future__ import annotations

import importlib.util
import json
import math
import random
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from cherrypick.core import progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest import store

_spec = importlib.util.spec_from_file_location(
    "first_hour_implied_item159",
    Path(__file__).resolve().parents[1] / "scripts" / "first_hour_implied_item159.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

ET = ZoneInfo("America/New_York")


def test_the_chain_smokes_then_studies():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


def test_the_result_is_one_the_queue_can_record():
    run = {"rows": [], "skipped": [], "dropped": {}, "arm": m.judge([], [], m.FORECAST_RULE)}
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    for smoke in (False, True):
        doc = json.loads(json.dumps(m.result_doc(run, smoke), default=str))
        assert studyresult.problems(doc, rule) == []


# --------------------------------------------------------------------------- the implied move
def test_the_implied_move_is_the_straddle_nearest_parity_over_the_forward():
    quotes = [
        (m.PUT, 4990.0, 4.0, 4.2), (m.CALL, 4990.0, 15.0, 15.4),
        (m.PUT, 5000.0, 8.8, 9.2), (m.CALL, 5000.0, 9.8, 10.2),  # nearest parity: mids 9 and 10
        (m.PUT, 5010.0, 14.0, 14.4), (m.CALL, 5010.0, 5.0, 5.2),
    ]  # fmt: skip
    assert m.implied_move(quotes) == pytest.approx(19.0 / 5001.0)


def test_a_strike_not_two_sided_on_both_sides_is_not_at_the_money():
    quotes = [
        (m.PUT, 5000.0, 0.0, 9.2), (m.CALL, 5000.0, 9.8, 10.2),  # the put bids nothing
        (m.PUT, 5010.0, 14.0, 14.4), (m.CALL, 5010.0, 5.0, 5.2),
    ]  # fmt: skip
    assert m.implied_move(quotes) == pytest.approx((14.2 + 5.1) / (5010.0 + 5.1 - 14.2))
    assert m.implied_move([(m.CALL, 5000.0, 9.8, 10.2)]) is None


# --------------------------------------------------------------------------- the judgement
def _rows(n, w_effect, im_effect=0.0, *, seed=1, start="2023-10-01", tie=0.0):
    """Invented days where y moves with w by `w_effect` and with ln_im by `im_effect`. `tie` makes
    ln_im carry w, so the implied move can absorb it."""
    rng = random.Random(seed)
    d0 = date.fromisoformat(start)
    out = []
    for i in range(n):
        w = rng.gauss(0, 0.4)
        im = tie * w + rng.gauss(0, 0.3)
        r = {"date": (d0 + timedelta(days=i * 2)).isoformat(), "w": w, "ln_im": im}
        for c in m.HAR_TERMS:
            r[c] = rng.gauss(0, 0.3)
        r["y"] = w_effect * w + im_effect * im + rng.gauss(0, 0.1)
        out.append(r)
    return out


RULE = {**m.FORECAST_RULE, "bootstrap": {"block": 10, "resamples": 200, "seed": 1}}


def test_a_first_hour_that_carries_beyond_the_implied_move_passes():
    out = m.judge(_rows(400, 0.3), [], RULE)
    assert out["verdict"] == m.PASS and all(out["checks"].values())


def test_a_first_hour_the_implied_move_already_prices_fails():
    # y follows the implied move, which carries w: without the control w looks strong, with it, not.
    rows = _rows(400, 0.0, 0.5, tie=1.0)
    out = m.judge(rows, [], RULE)
    assert out["verdict"] == m.FAIL and not out["checks"]["effect"]
    assert m.reported(rows)["w_without_implied"] > 0.3


def test_an_effect_under_the_floor_fails():
    out = m.judge(_rows(400, 0.05), [], RULE)
    assert out["verdict"] == m.FAIL and not out["checks"]["effect"]


def test_an_effect_in_one_half_only_fails():
    rows = _rows(400, 0.3)
    for r in rows:
        if r["date"] >= RULE["halves"]:
            r["y"] -= 0.6 * r["w"]
    out = m.judge(rows, [], RULE)
    assert not out["checks"]["halves"] and out["verdict"] == m.FAIL


def test_too_few_days_is_no_verdict():
    assert m.judge(_rows(150, 0.3), [], RULE)["verdict"] == m.NO_VERDICT


def test_more_days_without_an_implied_move_than_the_floor_is_no_verdict():
    rows = _rows(400, 0.3)
    assert m.judge(rows, ["x"] * 30, RULE)["verdict"] == m.NO_VERDICT
    assert m.judge(rows, ["x"] * 10, RULE)["verdict"] == m.PASS


def test_a_day_without_an_implied_move_is_skipped_and_counted():
    rows, skipped = m.with_implied([{"date": "a"}, {"date": "b"}, {"date": "c"}], {"a": 0.01, "b": None})
    assert [r["date"] for r in rows] == ["a"] and rows[0]["ln_im"] == pytest.approx(math.log(0.01))
    assert skipped == ["b", "c"]


# --------------------------------------------------------------------------- the store
def _small_store(path: Path, days: list[str]) -> None:
    conn = sqlite3.connect(path)
    for ddl in (*store.RECORDER_DDL, *store.VENDOR_DDL):
        conn.execute(ddl)
    rng = random.Random(7)
    sid = 0
    for d in days:
        conn.execute(
            "INSERT INTO vendor_sessions (symbol, trade_date, status, vendor, root, fetched_at) "
            "VALUES ('SPX', ?, 'complete', 'x', 'SPXW', 0)",
            (d,),
        )
        y, mo, dd = map(int, d.split("-"))
        open_ = datetime(y, mo, dd, 9, 30, tzinfo=ET).timestamp()
        px = 5000.0
        for k in range(390):
            px += rng.gauss(0, 1.0)
            conn.execute("INSERT INTO gex_spot_history VALUES ('SPX', ?, ?, ?)", (d, open_ + 60 * k, px))
            if k in (59, 60, 61):  # 10:29, 10:30, 10:31: the sample at 10:30 is read
                sid += 1
                conn.execute(
                    "INSERT INTO gex_quote_samples (id, symbol, trade_date, ts, expiration) "
                    "VALUES (?, 'SPX', ?, ?, ?)",
                    (sid, d, open_ + 60 * k, d),
                )
                for strike in range(4900, 5101, 5):
                    for side in (m.PUT, m.CALL):
                        conn.execute(
                            "INSERT INTO gex_quotes (sample_id, side, strike, bid, ask, mid) "
                            "VALUES (?, ?, ?, ?, ?, ?)",
                            (sid, side, float(strike), 9.0 + (k - 60), 9.4 + (k - 60), 9.2),
                        )
    conn.commit()
    conn.close()


def _weekdays(n, start="2024-01-02"):
    d, out = date.fromisoformat(start), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def test_the_study_reads_each_session_and_its_1030_straddle(tmp_path, monkeypatch):
    monkeypatch.setitem(m.FORECAST_RULE, "from", "2024-01-01")
    db = tmp_path / "s.db"
    days = _weekdays(30)
    _small_store(db, days)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item159-test") as rep:
            run = m.study(conn, False, rep, resamples=20)
    finally:
        conn.close()
    assert run["inputs"]["sessions"] == 30
    # 22 sessions of history, then each day is a row with the 10:30 sample's straddle (9.2 + 9.2); every
    # strike ties on parity, so the lowest is at the money and the forward is 4900
    assert [r["date"] for r in run["rows"]] == days[22:] and run["skipped"] == []
    assert run["rows"][0]["ln_im"] == pytest.approx(math.log(18.4 / 4900.0))


def test_the_study_does_not_go_quiet(tmp_path, monkeypatch):
    monkeypatch.setitem(m.FORECAST_RULE, "from", "2024-01-01")
    db = tmp_path / "s.db"
    _small_store(db, _weekdays(40))
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item159-stall") as rep:
                m.study(conn, False, rep, resamples=20)
        finally:
            conn.close()
    guard.assert_quiet()
