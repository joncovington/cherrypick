"""Item 130's script (breakdown_call_spread_stop_item130.py): invented bars, sessions and trades only, the
store never read."""

from __future__ import annotations

import importlib.util
import json
import random
import sqlite3
from pathlib import Path

import pytest
from cherrypick.core import progress, signals, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import common, minutesource
from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "breakdown_call_spread_stop_item130",
    Path(__file__).resolve().parents[1] / "scripts" / "breakdown_call_spread_stop_item130.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

PREV, DAY = "2024-03-04", "2024-03-05"  # a Monday and the Tuesday after it
LOW = 4000.0  # the Monday's daily low


def _bars(prev, day):
    """30-minute bars, each flat at its close, behind a session at the day before's first close so the
    20-bar EMA is defined from the day's first bar."""
    out = []
    for session, closes in (("2024-03-01", [prev[0]] * 13), (PREV, prev), (DAY, day)):
        for i, c in enumerate(closes):
            start = 570 + 30 * i
            out.append(signals.Bar(session, start, start + 30, c, c, c, c))
    return out


FALLING = [4100.0 - 7.0 * i for i in range(13)]  # the day before, closing above its daily low of 4000


# --------------------------------------------------------------------------- the declaration


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)
    assert m.RULE["splits"] == []


def test_the_chain_smokes_then_studies():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


def test_the_window_is_the_full_store_from_the_vendors_first_session():
    assert set(m.MINUTE) == minutesource.MINUTE_KEYS
    assert m.MINUTE["store"] == "SPX-60s-full.db" and m.MINUTE["from"] == "2020-01-02"


def test_both_arms_are_valid_automations_and_only_the_stopped_one_has_a_stop():
    from cherrypick.automations import arms

    stopped, held = m.arm_at(630, m.ARM, 12.5), m.arm_at(630, m.HOLD)
    assert arms.validate(stopped) == [] and arms.validate(held) == []
    assert stopped["exit"] == {"touch": {"points": 12.5}} and held["exit"] == {}
    assert stopped["entry"] == {"kind": "time", "at": "10:30", "window": 1}
    for k in ("legs", "gates", "size", "limits", "expiry", "weekdays"):
        assert stopped[k] == m.STRUCTURE[k] == held[k]


# --------------------------------------------------------------------------- the signal and the stop


def test_a_sample_closes_the_minute_bar_ending_then():
    trail = [(571, 1.0), (600, 2.0), (601, 3.0), (960, 4.0)]
    bars = signals.from_trail(DAY, m.bar_ticks(trail), 30)
    assert [(b.start, b.end, b.close) for b in bars] == [(570, 600, 2.0), (600, 630, 3.0), (930, 960, 4.0)]


def test_it_fires_on_the_first_close_below_the_daily_low_by_the_margin():
    just_above = LOW * (1 - 0.0002)
    below = LOW * (1 - 0.0005)
    day = [LOW + 5, just_above, below, below - 5] + [below - 10] * 9
    assert m.firing_minute(_bars(FALLING, day), DAY, LOW) == 660  # the 10:30 bar, ending 11:00


def test_the_level_is_the_daily_low_not_the_bars_lowest_close():
    # The day before's lowest bar close is 4016; a close of 4010 is below that but above the daily low.
    assert m.firing_minute(_bars(FALLING, [4010.0] * 13), DAY, LOW) is None


def test_nothing_fires_without_a_daily_low_or_after_the_cutoff():
    below = LOW * (1 - 0.0005)
    assert m.firing_minute(_bars(FALLING, [below] * 13), DAY, None) is None
    late = [LOW + 50] * 11 + [below, below]  # first close below on the 15:00-15:30 bar
    assert m.firing_minute(_bars(FALLING, late), DAY, LOW) is None


def test_the_daily_low_is_the_previous_trading_days_or_none():
    lows = {"2024-03-01": 3990.0, PREV: LOW}
    assert m.prior_low(lows, DAY) == LOW
    assert m.prior_low(lows, PREV) == 3990.0  # a Monday reads the Friday
    assert m.prior_low(lows, "2024-03-07") is None  # the Wednesday is not held


def test_the_stop_is_the_points_up_to_the_daily_low():
    assert m.stop_points(LOW, 3990.25) == 9.75


def test_placebo_draws_take_a_minute_and_its_stop_together():
    pool = [(600, 5.0), (690, 12.0)]
    plan = m.draw_entries(["a", "b", "c"], pool, 4, random.Random(130))
    assert all(len(v) == 4 and all(x in pool for x in v) for v in plan.values())
    assert plan == m.draw_entries(["a", "b", "c"], pool, 4, random.Random(130))
    assert m.draw_entries(["a"], [], 4, random.Random(1)) == {"a": []}


# --------------------------------------------------------------------------- the control and the word


def _rows(net, days):
    return [{"date": d, "net": net + (i % 3)} for i, d in enumerate(days)]


DAYS_1 = [f"2021-{mo:02d}-{d:02d}" for mo in range(1, 13) for d in (4, 11, 18)]
DAYS_2 = [f"2024-{mo:02d}-{d:02d}" for mo in range(1, 13) for d in (4, 11, 18)]
RULE = {**m.CONTROL_RULE, "min_n": 10}


def test_the_control_passes_an_arm_clearly_above_its_placebo_in_both_halves():
    got = m.judge_control(_rows(50, DAYS_1 + DAYS_2), _rows(0, DAYS_1 + DAYS_2), RULE)
    assert got["verdict"] == m.PASS and got["whole"]["t"] >= 2.0


def test_the_control_fails_an_arm_that_beats_its_placebo_in_one_half_only():
    arm = _rows(80, DAYS_1) + _rows(-5, DAYS_2)
    assert m.judge_control(arm, _rows(0, DAYS_1 + DAYS_2), RULE)["verdict"] == m.FAIL


def test_the_control_gives_no_verdict_under_its_floor():
    got = m.judge_control(_rows(50, DAYS_1[:5]), _rows(0, DAYS_1), m.CONTROL_RULE)
    assert got["verdict"] == m.NO_VERDICT and "under 150" in got["why"]


def test_the_arm_passes_only_on_both_literals():
    assert m.combine(m.PASS, m.PASS) == m.PASS
    assert m.combine(m.PASS, m.FAIL) == m.FAIL == m.combine(m.FAIL, m.PASS)
    assert m.combine(m.NO_VERDICT, m.PASS) == m.NO_VERDICT


def test_each_case_of_the_why():
    assert m.explain("kit", m.FAIL, {"verdict": m.PASS}) == "kit"
    assert "did not beat its placebo" in m.explain("kit", m.PASS, {"verdict": m.FAIL})
    assert m.explain("kit", m.PASS, {"verdict": m.PASS}) == "the bars and the placebo control both passed"


def test_stop_less_hold_is_paired_on_the_sessions_both_traded():
    a = [{"date": "d1", "net": 10.0}, {"date": "d2", "net": 4.0}, {"date": "d3", "net": 1.0}]
    b = [{"date": "d1", "net": 5.0}, {"date": "d2", "net": 6.0}]
    got = m.paired(a, b)
    assert got["n"] == 2 and got["mean"] == 1.5


# --------------------------------------------------------------------------- the result


def _kit_rows(n=7, net=1.0):
    return [
        {
            "date": f"2024-01-{d:02d}",
            "net": net,
            "bp": 100.0,
            "days": 1,
            "rate": 0.0,
            "financed": 0.0,
            "minute": 600,
            "exit": "touch",
            "fees": 1.0,
            "slippage": 0.5,
        }  # fmt: skip
        for d in range(2, 2 + n)
    ]


def test_the_result_is_one_the_queue_can_record():
    doc = json.loads(json.dumps(m.result_doc({"arm": _kit_rows()}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_word_is_the_bars_and_the_control_combined_in_both_places():
    rows = _kit_rows(n=20)
    run = {"placebo": [{"date": r["date"], "net": 5.0} for r in rows], "hold": rows, "mid": rows}
    doc = m.document({m.ARM: rows}, run)
    assert doc["verdict"][m.ARM] == doc["arms"][m.ARM]["verdict"]
    assert doc["bars_verdict"][m.ARM] in (m.PASS, m.FAIL, m.NO_VERDICT)
    assert set(doc["reported"][m.ARM]) >= {
        "years",
        "exits",
        "costs",
        "mid",
        "hold",
        "stop_less_hold",
        "placebo",
    }


# --------------------------------------------------------------------------- the replay, on an invented store

SESSIONS = ["2024-03-01", "2024-03-04", "2024-03-05", "2024-03-06"]
FIRED = SESSIONS[2:]  # the 20-bar EMA is defined only from the third session's noon bar


def _small_store(tmp_path, smoke=False):
    """Many minute rows under few sessions: each day's spot falls under the day before's low at noon and
    is back above it from 15:00, so a session fires on the bar ending 12:30 once the EMA is defined."""
    db = tmp_path / "minutes.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE minutes (session TEXT, minute INTEGER, spot REAL, PRIMARY KEY (session, minute))"
    )
    for s in SESSIONS:
        conn.executemany(
            "INSERT INTO minutes VALUES (?, ?, ?)",
            [(s, mi, 3980.0 if 720 < mi <= 900 else 4050.0) for mi in range(571, 961)],
        )
    conn.commit()
    conn.close()
    return minutesource.MinuteInputs("minutes.db", SESSIONS, smoke=smoke), db


class _History:
    """The engine's history read from the invented store, one session by key."""

    def __init__(self, conn):
        self.conn = conn

    def minutes(self, s):
        return [r[0] for r in self.conn.execute("SELECT minute FROM minutes WHERE session = ?", (s,))]

    def trail(self, s, upto):
        q = "SELECT minute, spot FROM minutes WHERE session = ? AND minute <= ?"
        return list(self.conn.execute(q, (s, upto)))

    def spot_at(self, s, minute):
        r = self.conn.execute(
            "SELECT spot FROM minutes WHERE session = ? AND minute = ?", (s, minute)
        ).fetchone()
        return r[0] if r else None

    def settle(self, s):
        return self.spot_at(s, 960)

    def rows(self, s, expiry, minute):
        return [
            {"strike": 4050.0, "right": "C", "delta": 0.3},
            {"strike": 4065.0, "right": "C", "delta": 0.2},
        ]


def _replay(todays, h, session, book):
    for name, a in todays.items():
        stopped = bool(a["exit"])
        minute = int(a["entry"]["at"][:2]) * 60 + int(a["entry"]["at"][3:])
        book.trades.append({
            "arm": name, "session": session, "entry_minute": minute, "expiry": session,
            "legs": [{"strike": 4050.0, "right": "C", "side": -1},
                     {"strike": 4065.0, "right": "C", "side": 1}],
            "quantity": 1, "entry_mid": 4.0, "exit_kind": "touch" if stopped else "settlement",
            "exit_minute": 800 if stopped else None, "fees": 2.0,
            "slippage": {"verdict": 1.0, "mid": 0.0},
            "net": {"verdict": -50.0 if stopped else 300.0, "mid": 10.0},
        })  # fmt: skip


@pytest.fixture
def invented(monkeypatch):
    def use(conn):
        monkeypatch.setattr(m, "history", lambda: _History(conn))
        monkeypatch.setattr(m, "daily_lows", lambda: {d: 4000.0 for d in ["2024-02-29", *SESSIONS]})
        monkeypatch.setattr(m, "replay", _replay)
        monkeypatch.setattr(m.common, "rate_reader", lambda days: lambda s: 0.04)

    return use


def test_the_replay_judges_the_stopped_arm_and_reports_the_hold_beside_it(tmp_path, invented):
    inputs, db = _small_store(tmp_path)
    conn = sqlite3.connect(db)
    invented(conn)
    try:
        with progress.Reporter("item130-replay") as rep:
            got = m.trades(inputs, conn, rep)
    finally:
        conn.close()
    assert isinstance(got, common.Fills) and set(got.model) == set(got.mid) == {m.ARM}
    extra = got.extra
    assert [(r["date"], r["minute"], r["exit"]) for r in got.model[m.ARM]] == [
        (d, 750, "touch") for d in FIRED
    ]
    assert [r["net"] for r in got.mid[m.ARM]] == [10.0] * len(FIRED)
    assert [r["net"] for r in extra["hold"]] == [300.0] * len(FIRED)
    assert len(extra["placebo"]) == len(SESSIONS) * m.CONTROL_RULE["draws"]  # every session, not only fired
    assert {r["net"] for r in extra["placebo"]} == {-50.0}  # each draw carries its stop, as the arm does
    assert extra["counts"]["fired"] == len(FIRED) and extra["counts"]["missing_delta"] == 0
    assert inputs.fingerprint()["sessions"] == len(SESSIONS)
    doc = m.result_doc(got.model, extra=extra)
    assert doc["reported"][m.ARM]["stop_less_hold"]["mean"] == -350.0


def test_a_smoke_draws_fewer_placebo_copies(tmp_path, invented):
    inputs, db = _small_store(tmp_path, smoke=True)
    conn = sqlite3.connect(db)
    invented(conn)
    try:
        with progress.Reporter("item130-smoke") as rep:
            got = m.trades(inputs, conn, rep)
    finally:
        conn.close()
    assert len(got.extra["placebo"]) == len(SESSIONS) * m.SMOKE_DRAWS


def test_the_study_does_not_go_quiet(tmp_path, invented):
    inputs, db = _small_store(tmp_path)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        invented(conn)
        try:
            with progress.Reporter("item130-stall") as rep:
                m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()
