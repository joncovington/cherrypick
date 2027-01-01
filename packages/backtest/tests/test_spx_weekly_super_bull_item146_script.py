"""Item 146's script (spx_weekly_super_bull_item146.py): invented quotes only, the stores never read."""

from __future__ import annotations

import importlib.util
import json
import math
import sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from cherrypick.core import progress, studyresult
from cherrypick.core.intradaychains import IntradayChains
from stall_guard import STEP, StallGuard

from cherrypick.backtest.intradayfetch import SCHEMA as NEAR_SCHEMA
from cherrypick.backtest.store import RECORDER_DDL, VENDOR_DDL
from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "spx_weekly_super_bull_item146",
    Path(__file__).resolve().parents[1] / "scripts" / "spx_weekly_super_bull_item146.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

ET = ZoneInfo("America/New_York")
WEEK = {
    "week": "2024-06-07",
    "sessions": ["2024-06-03", "2024-06-04", "2024-06-05", "2024-06-06", "2024-06-07"],
    "entry": "2024-06-07",
    "expiry": "2024-06-14",
}


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_one_read_no_split_two_arms_under_holm():
    assert m.RULE["splits"] == [] and "holdout_min_n" not in m.RULE
    assert m.ARMS == ("hold", "stop50") and "holm" in m.RULE and m.VERDICT_FILL == "model"
    assert (m.ENTRY_BAR, m.PUT_WIDTH, m.CALL_WIDTH, m.STOP_SHARE) == ("15:45", 10, 10, 0.5)


def test_the_result_is_one_the_queue_can_record():
    rows = [
        {
            "date": f"2024-01-{d:02d}",
            "net": 1.0,
            "bp": 900.0,
            "days": 7,
            "rate": 0.0,
            "financed": 0.0,
            "credit": 0.5,
            "stopped": False,
            "exit": "settled",
        }  # fmt: skip
        for d in range(2, 9)
    ]
    days = [r["date"] for r in rows]
    doc = json.loads(json.dumps(m.result_doc({a: rows for a in m.ARMS}, m.unpriced(days, {})), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_smokes_then_studies():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


def test_the_plan_enters_on_the_weeks_last_full_session_for_next_weeks_expiry():
    weeks, aside = m.plan("2024-06-03", "2024-06-21")
    assert weeks[0] == WEEK
    assert [w["expiry"] for w in weeks] == ["2024-06-14", "2024-06-21"]
    # Juneteenth's week still enters on its Friday.
    assert weeks[1]["sessions"] == ["2024-06-10", "2024-06-11", "2024-06-12", "2024-06-13", "2024-06-14"]


def test_a_week_whose_expiry_is_past_the_near_store_is_set_aside():
    # Good Friday 2024-03-29: the week enters Thursday, eight days before the next Friday.
    _, aside = m.plan("2024-03-25", "2024-04-05")
    assert aside == {"2024-03-29": "expiry outside the near store"}


def test_the_legs_sit_at_the_weeks_low_and_end_at_its_high():
    chain = _chain(5000.0, 100.0)
    legs = m.legs_for(chain, 4953.0, 5047.0, 5000.0, 10)
    assert legs == [((4940.0, "P"), 1), ((4950.0, "P"), -1), ((5040.0, "C"), 1), ((5050.0, "C"), -1)]


def test_a_range_that_does_not_straddle_spot_is_set_aside():
    chain = _chain(5000.0, 100.0)
    assert m.legs_for(chain, 4953.0, 5008.0, 5000.0, 10) == {"aside": "the range does not straddle spot"}


def test_the_settlement_pays_each_spread_at_its_width():
    legs = [((4940.0, "P"), 1), ((4950.0, "P"), -1), ((5040.0, "C"), 1), ((5050.0, "C"), -1)]
    assert m.payoff(legs, 5100.0) == (10.0, 2)
    assert m.payoff(legs, 4900.0) == (-10.0, 2)
    assert m.payoff(legs, 5000.0) == (0.0, 0)


def test_the_stop_closes_at_the_first_mark_past_its_share_of_max_loss():
    legs = [((4940.0, "P"), 1), ((4950.0, "P"), -1), ((5040.0, "C"), 1), ((5050.0, "C"), -1)]
    pos = {"legs": legs, "credit": 1.0, "open_cost": 0.0, "bp": 900.0}

    def marks(*values):
        # A chain whose put spread is worth `v` against the holder and the call spread nothing.
        out = []
        for i, v in enumerate(values):
            q = lambda p: {"bid": p, "ask": p + 0.0001, "delta": 0.0}  # noqa: E731
            chain = {(4940.0, "P"): q(1.0), (4950.0, "P"): q(1.0 + v), (5040.0, "C"): q(0.0),
                     (5050.0, "C"): q(0.0)}  # fmt: skip
            out.append(("2024-06-10", f"10:{i:02d}", chain, 4950.0))
        return out

    got = m.run_week(pos, marks(2.0, 5.0, 5.6, 8.0), 5000.0, stop_share=0.5, fill="mid")
    assert got["stopped"] and got["exit"] == "2024-06-10 10:02"
    assert m.run_week(pos, marks(2.0, 5.0), 5000.0, stop_share=0.5, fill="mid")["exit"] == "settled"


# --------------------------------------------------------------------------- invented stores
def _chain(spot: float, hours: float, *, step: float = 10.0, width: int = 20) -> dict:
    """Black-Scholes, r = 0, a vol that rises as the strike falls (skew, parity kept), bid/ask a nickel
    either side."""
    t = max(hours, 0.05) / (24 * 365)
    out = {}
    for i in range(-width, width + 1):
        k = round(spot / step) * step + i * step
        vol = max(0.03, 0.08 + (5000.0 - k) * 0.0004)
        for r in ("C", "P"):
            d1 = (math.log(spot / k) + 0.5 * vol * vol * t) / (vol * math.sqrt(t))
            nd1 = 0.5 * (1 + math.erf(d1 / math.sqrt(2)))
            nd2 = 0.5 * (1 + math.erf((d1 - vol * math.sqrt(t)) / math.sqrt(2)))
            call = spot * nd1 - k * nd2
            px, d = (call, nd1) if r == "C" else (call - spot + k, nd1 - 1)
            px = max(px, 0.10)
            out[(k, r)] = {"bid": round(px - 0.05, 2), "ask": round(px + 0.05, 2), "delta": d}
    return out


def _ts(day: str, hhmm: str) -> float:
    return datetime.fromisoformat(f"{day}T{hhmm}").replace(tzinfo=ET).timestamp()


def _hours_left(day: str, hhmm: str, expiry: str) -> float:
    return (_ts(expiry, "16:00") - _ts(day, hhmm)) / 3600


def _spot(day_i: int, bar_i: int, falling: bool) -> float:
    if falling:
        return 5000.0 - (day_i * 78 + bar_i) * 0.3
    return 5015.0 + 65.0 * math.sin((day_i * 78 + bar_i) / 40.0)


def _small_store(tmp_path):
    """A week ranging about 4950-5080 that enters at 5000, then a week falling through the put spread
    to its Friday expiry. The near store holds every five-minute bar's chain; the same-day store the
    expiry day's. Returns ([WEEK], near_path, zero_path)."""
    near_p, zero_p = tmp_path / "near.db", tmp_path / "zero.db"
    near = sqlite3.connect(near_p)
    near.executescript(NEAR_SCHEMA)
    days = WEEK["sessions"] + ["2024-06-10", "2024-06-11", "2024-06-12", "2024-06-13"]
    for di, day in enumerate(days):
        falling = day > WEEK["entry"]
        for bi, bar in enumerate(m.bars_of(day)):
            s = (
                _spot(di - 5 if falling else di, bi, falling)
                if not (day == WEEK["entry"] and bar == "15:45")
                else 5000.0
            )
            near.executemany(
                "INSERT INTO intraday_chain_quotes VALUES ('SPXW', ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL)",
                [(day, WEEK["expiry"], bar, k, "CALL" if r == "C" else "PUT", q["bid"], q["ask"], q["delta"])
                 for (k, r), q in _chain(s, _hours_left(day, bar, WEEK["expiry"])).items()],
            )  # fmt: skip
    near.commit()
    near.close()
    zero = sqlite3.connect(zero_p)
    for ddl in RECORDER_DDL + VENDOR_DDL:
        zero.execute(ddl)
    day, sid = WEEK["expiry"], 0
    for bi, bar in enumerate(m.bars_of(day)):
        sid += 1
        s = _spot(4, bi, True)
        ts = _ts(day, bar)
        zero.execute("INSERT INTO gex_quote_samples VALUES (?, 'SPX', ?, ?, ?)", (sid, day, ts, day))
        zero.execute("INSERT INTO gex_spot_history VALUES ('SPX', ?, ?, ?)", (day, ts, s))
        zero.executemany(
            "INSERT INTO gex_quotes (sample_id, side, strike, bid, ask, mid, delta) VALUES (?,?,?,?,?,?,?)",
            [(sid, 0 if r == "P" else 1, k, q["bid"], q["ask"], (q["bid"] + q["ask"]) / 2, q["delta"])
             for (k, r), q in _chain(s, _hours_left(day, bar, day)).items()],
        )  # fmt: skip
    zero.execute("INSERT INTO daily_closes VALUES ('SPX', ?, ?, 0, 'test')", (day, s))
    zero.commit()
    zero.close()
    return [WEEK], near_p, zero_p


def _trades(near_p, zero_p, weeks):
    near, zero = IntradayChains.open(near_p), sqlite3.connect(zero_p)
    try:
        with progress.Reporter("item146-replay") as rep:
            return m.trades(weeks, m.Stores(near, zero), rep, rate=lambda _d: 0.05)
    finally:
        near.close()
        zero.close()


def test_the_replay_reads_the_stores(tmp_path):
    weeks, near_p, zero_p = _small_store(tmp_path)
    got = _trades(near_p, zero_p, weeks)
    rows, skips = got["by_fill"]["model"]
    assert skips == {} and got["aside"] == {}
    hold, stop = rows["hold"][0], rows["stop50"][0]
    assert hold["exit"] == "settled" and hold["net"] < 0
    assert stop["stopped"] and stop["net"] > hold["net"]
    assert set(got["neighbors"]) == {"call_width=15", "call_width=20", "stop_share=0.2", "stop_share=0.3"}
    assert got["neighbors"]["stop_share=0.2"]["hold"] == []


def test_the_written_document_is_one_the_queue_can_record(tmp_path):
    weeks, near_p, zero_p = _small_store(tmp_path)
    got = _trades(near_p, zero_p, weeks)
    doc = json.loads(json.dumps(m.document(got, weeks, {WEEK["entry"]: 20.0}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["beside"]["by_vix_band"]["hold"]["elevated"]["n"] == 1


def test_the_iv_split_uses_meics_bands_on_the_prior_close():
    series = {"2024-06-05": 17.0, "2024-06-06": 26.0}
    vix = m.prior_vix(series, ["2024-06-06", "2024-06-07", "2024-06-03"])
    assert vix == {"2024-06-06": 17.0, "2024-06-07": 26.0, "2024-06-03": None}
    assert [m.vix_band(v) for v in vix.values()] == ["low", "high", "unread"]


def test_the_study_does_not_go_quiet(tmp_path):
    weeks, near_p, zero_p = _small_store(tmp_path)
    with StallGuard(limit=5 * STEP) as guard:
        near, zero = IntradayChains.open(near_p), sqlite3.connect(zero_p)
        try:
            with progress.Reporter("item146-stall") as rep:
                m.trades(weeks, m.Stores(near, zero), rep, rate=lambda _d: 0.05)
        finally:
            near.close()
            zero.close()
    guard.assert_quiet()
