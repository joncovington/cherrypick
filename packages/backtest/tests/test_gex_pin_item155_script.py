"""Item 155's script (gex_pin_item155.py): invented profiles and closes only; the store is never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from cherrypick.core import progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest import store

_spec = importlib.util.spec_from_file_location(
    "gex_pin_item155", Path(__file__).resolve().parents[1] / "scripts" / "gex_pin_item155.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

ET = ZoneInfo("America/New_York")


def test_the_result_is_one_the_queue_can_record():
    run = {
        "days": ["2024-01-02"],
        "scored": {a: [("2024-01-02", {"above": 1, "below": 0})] for a in m.arm_names()},
        "no_close": [],
    }
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    for smoke in (False, True):
        doc = json.loads(json.dumps(m.result_doc(run, smoke), default=str))
        assert studyresult.problems(doc, rule) == []


def test_the_chain_smokes_then_studies():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


def test_the_arms_are_two_level_types_at_three_times():
    assert m.arm_names() == ["gamma-1000", "oi-1000", "gamma-1200", "oi-1200", "gamma-1400", "oi-1400"]


# --------------------------------------------------------------------------- the score
@pytest.mark.parametrize(
    ("level", "close", "want"),
    [
        (5020.0, 5021.0, 1),  # near the level: a hit, not near the mirror
        (5020.0, 4981.0, -1),  # near the mirror (4980) instead
        (5020.0, 5000.0, 0),  # at spot: near neither
        (5020.0, 5040.0, 0),  # past the level by its distance: near neither
        (4980.0, 4979.0, 1),  # the side below, the same way
    ],
)
def test_the_score_is_near_the_level_less_near_its_mirror(level, close, want):
    assert m.score(level, 5000.0, close) == want


def test_a_level_too_near_spot_or_missing_is_not_read():
    assert m.score(5004.0, 5000.0, 5004.0) is None
    assert m.score(None, 5000.0, 5004.0) is None


def test_drift_lifts_one_side_and_lowers_the_other_so_it_cannot_pass_both():
    # Every close 15 points up from spot, levels 20 away on each side: the above side hits, the below
    # side's mirror is hit. Item 12's read scored this +1 on one side and the complement on the other.
    assert m.score(5020.0, 5000.0, 5015.0) == 1
    assert m.score(4980.0, 5000.0, 5015.0) == -1


def _rows(strikes, oi=None, gamma=0.001):
    oi = oi or {}
    return [
        {
            "strike": k,
            "call_oi": oi.get(k, 100.0),
            "put_oi": oi.get(k, 100.0),
            "call_gamma": gamma,
            "put_gamma": gamma,
        }
        for k in strikes
    ]


def test_the_oi_level_is_the_largest_open_interest_on_each_side():
    rows = _rows([4970.0, 4980.0, 4990.0, 5010.0, 5020.0, 5030.0], oi={4980.0: 900.0, 5030.0: 700.0})
    lv = m.levels(rows, 5000.0)
    assert lv["oi"] == {"above": 5030.0, "below": 4980.0}


def test_the_gamma_level_is_the_largest_absolute_net_exposure_on_each_side():
    rows = _rows([4980.0, 4990.0, 5010.0, 5020.0])
    lv = m.levels(rows, 5000.0)
    assert lv["gamma"]["above"] in (5010.0, 5020.0) and lv["gamma"]["below"] in (4980.0, 4990.0)


def test_a_reading_is_the_latest_at_or_before_the_time_and_never_stale_or_later():
    series = [(590, "a"), (598, "b"), (603, "c")]
    assert m.latest_at(series, 600) == "b"
    assert m.latest_at([(580, "x")], 600) is None
    assert m.latest_at([(601, "later")], 600) is None


# --------------------------------------------------------------------------- the verdict
def _days(n):
    # Half before the declared halves date, half after it.
    return [f"{2021 if i < n // 2 else 2024}-{1 + (i // 25) % 12:02d}-{1 + i % 25:02d}" for i in range(n)]


def _scored(above, below, n=400):
    days = sorted(_days(n))
    return [(d, {"above": above(i), "below": below(i)}) for i, d in enumerate(days)]


def _all(arm_rows):
    return {a: arm_rows for a in m.arm_names()}


def test_a_pin_on_both_sides_passes():
    arms = m.judge(_all(_scored(lambda i: 1 if i % 3 else 0, lambda i: 1 if i % 3 else 0)))
    assert {b["verdict"] for b in arms.values()} == {m.PASS}


def test_drift_one_side_up_one_side_down_fails():
    arms = m.judge(_all(_scored(lambda i: 1 if i % 3 else 0, lambda i: -1 if i % 3 else 0)))
    assert {b["verdict"] for b in arms.values()} == {m.FAIL}
    assert "below side" in arms["oi-1000"]["why"]


def test_a_pin_in_one_half_only_fails():
    rows = _scored(
        lambda i: 1 if i < 200 else (-1 if i % 2 else 0), lambda i: 1 if i < 200 else (-1 if i % 2 else 0)
    )
    arms = m.judge(_all(rows))
    assert arms["gamma-1000"]["verdict"] == m.FAIL and "both halves" in arms["gamma-1000"]["why"]


def test_too_few_sessions_on_a_side_is_no_verdict():
    rows = [(d, {"above": 1}) for d, _ in _scored(lambda i: 1, lambda i: 1)]
    arms = m.judge(_all(rows))
    assert arms["oi-1200"]["verdict"] == m.NO_VERDICT


def test_an_arm_clear_alone_but_not_after_holm_fails():
    rule = {**m.FORECAST_RULE, "t_bar": 0.0, "holm": {"alpha": -1.0}}
    arms = m.judge(_all(_scored(lambda i: 1 if i % 3 else 0, lambda i: 1 if i % 3 else 0)), rule)
    assert arms["oi-1000"]["verdict"] == m.FAIL and "Holm" in arms["oi-1000"]["why"]


# --------------------------------------------------------------------------- the store
def _small_store(path: Path, days: list[str]) -> None:
    conn = sqlite3.connect(path)
    for ddl in (*store.RECORDER_DDL, *store.VENDOR_DDL):
        conn.execute(ddl)
    for d in days:
        conn.execute(
            "INSERT INTO vendor_sessions (symbol, trade_date, status, vendor, root, fetched_at) "
            "VALUES ('SPX', ?, 'complete', 'x', 'SPXW', 0)",
            (d,),
        )
        conn.execute(
            "INSERT INTO daily_closes (symbol, trade_date, close, recorded_at, source) "
            "VALUES ('SPX', ?, 5021.0, 0, 'cboe:index_close')",
            (d,),
        )
        y, mo, dd = map(int, d.split("-"))
        for hh, mm in ((9, 55), (11, 55), (13, 55)):
            ts = datetime(y, mo, dd, hh, mm, tzinfo=ET).timestamp()
            conn.execute("INSERT INTO gex_spot_history VALUES ('SPX', ?, ?, 5000.0)", (d, ts))
            for k, oi in ((4980.0, 900.0), (4990.0, 100.0), (5010.0, 100.0), (5020.0, 900.0)):
                conn.execute(
                    "INSERT INTO gex_profile_history "
                    "(symbol, trade_date, ts, strike, call_oi, put_oi, call_gamma, put_gamma) "
                    "VALUES ('SPX', ?, ?, ?, ?, ?, 0.001, 0.001)",
                    (d, ts, k, oi, oi),
                )
    conn.commit()
    conn.close()


SESSIONS = [f"2024-{mo:02d}-{dd:02d}" for mo in range(1, 13) for dd in (2, 3, 4, 8, 9, 10, 11, 15, 16, 17)]


def _trading(days):
    from datetime import date

    from cherrypick.core import calendar as cal

    return [
        d
        for d in days
        if cal.is_trading_day(date.fromisoformat(d)) and not cal.is_early_close(date.fromisoformat(d))
    ]


def test_the_study_reads_each_session_and_scores_its_close(tmp_path):
    db = tmp_path / "s.db"
    days = _trading(SESSIONS[:10])
    _small_store(db, days)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item155-test") as rep:
            run = m.study(conn, False, rep)
    finally:
        conn.close()
    assert run["days"] == days and run["no_close"] == []
    # The close (5021) lands near the OI level above (5020), not near its mirror (4980) - which is the
    # OI level below, so that side's score is -1.
    assert run["scored"]["oi-1000"][0][1] == {"above": 1, "below": -1}


def test_the_study_does_not_go_quiet(tmp_path):
    db = tmp_path / "s.db"
    _small_store(db, _trading(SESSIONS))
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item155-stall") as rep:
                m.study(conn, False, rep)
        finally:
            conn.close()
    guard.assert_quiet()
