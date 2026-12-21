"""A one-minute quote blowout holds a side's stop for one tick (#2170).

Each tick re-reads the trade from a real ledger (`db init_db`, `paper._save_trade`) and writes its
decision through `paper._apply_exit_decision`, the path the paper loop, the replay and the live loop
take, under `paper.pinned_clock`. Quotes are invented.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from cherrypick.meic import paper

DAY = "2026-07-08"
OID = "PAPER-SPX-1"
T0 = datetime(2026, 7, 8, 14, 1, tzinfo=ZoneInfo("America/New_York"))
LEGS = {
    "sp": ".SPXW260708P5000",
    "lp": ".SPXW260708P4990",
    "sc": ".SPXW260708C5050",
    "lc": ".SPXW260708C5060",
}
# Net credit 1.00 at a 2x stop: a side stops at a cost to close of 2.00. At a fill fraction of 0.5
# the cost to close is the short leg's ask less the long leg's bid.
PARAMS = {"stop_trigger_ratio": 2.0, "slippage_frac_of_spread": 0.5}


def q(bid: float, ask: float) -> dict:
    return {"bid": bid, "ask": ask, "mid": round((bid + ask) / 2, 4)}


NORMAL = {"sp": q(0.60, 0.70), "lp": q(0.20, 0.25), "sc": q(0.40, 0.50), "lc": q(0.10, 0.15)}
WIDE = {"sp": q(0.30, 2.60), "lp": q(0.01, 0.40), "sc": q(0.20, 2.50), "lc": q(0.01, 0.40)}
PUT_MOVE = {**NORMAL, "sp": q(2.40, 2.50), "lp": q(0.30, 0.35)}


def _db(tmp_path) -> str:
    db_path = str(tmp_path / "paper.db")
    subprocess.run(
        [sys.executable, "-m", "cherrypick.meic.db", "--db", db_path, "init_db"],
        check=True,
        capture_output=True,
    )
    paper._save_trade(
        {
            "ic_order_id": OID, "trade_date": DAY, "entry_time": f"{DAY} 14:00:00", "expiration": DAY,
            "symbol": "SPX", "put_strike": 5000, "call_strike": 5050, "wing_width": 10,
            "put_symbol": LEGS["sp"], "call_symbol": LEGS["sc"],
            "long_put_symbol": LEGS["lp"], "long_call_symbol": LEGS["lc"],
            "put_credit": 0.6, "call_credit": 0.4, "net_credit": 1.0, "quantity": 1, "status": "open",
            "arm": "control", "fees": paper.open_fees("SPX", 1),
        },
        db_path,
    )  # fmt: skip
    return db_path


def _row(db_path) -> dict:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        return dict(conn.execute("SELECT * FROM ic_trades WHERE ic_order_id = ?", (OID,)).fetchone())
    finally:
        conn.close()


def _tick(db_path, quotes: dict, minute: int, params: dict | None = None, **kw) -> dict:
    """One tick: read the row, decide, write. Nothing survives between ticks but the ledger."""
    with paper.pinned_clock(T0 + timedelta(minutes=minute)):
        trade = _row(db_path)
        leg_quotes = {LEGS[k]: v for k, v in quotes.items()}
        decision = paper.evaluate_open_trade(
            trade, leg_quotes, params or PARAMS, kw.pop("force_close", False), underlying_price=5025.0, **kw
        )
        paper._apply_exit_decision(trade, decision, "SPX", db_path)
    return decision


def _loop_rows(db_path) -> list[tuple]:
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(
            "SELECT action, reasoning FROM loop_log WHERE action = 'stop_skipped_quote_blowout'"
        ).fetchall()
    finally:
        conn.close()


def test_a_one_minute_blowout_stops_nothing(tmp_path):
    db = _db(tmp_path)
    assert _tick(db, NORMAL, 0)["action"] == "hold"
    assert _tick(db, WIDE, 1)["action"] == "hold"
    assert _tick(db, NORMAL, 2)["action"] == "hold"
    row = _row(db)
    assert row["status"] == "open" and row["put_stop_cost"] is None and row["call_stop_cost"] is None


def test_the_reference_is_read_from_the_row(tmp_path):
    db = _db(tmp_path)
    _tick(db, NORMAL, 0)
    ref = json.loads(_row(db)["stop_quote_ref"])
    assert ref["put"] == [0.1, 0.05] and ref["call"] == [0.1, 0.05]
    assert ref["t"] == (T0).timestamp() and ref["skipped"] is False
    _tick(db, WIDE, 1)
    ref = json.loads(_row(db)["stop_quote_ref"])
    assert ref["put"] == [2.3, 0.39] and ref["t"] == (T0 + timedelta(minutes=1)).timestamp()
    assert ref["skipped"] is True


def test_a_market_that_stays_wide_stops_the_next_minute(tmp_path):
    db = _db(tmp_path)
    _tick(db, NORMAL, 0)
    assert _tick(db, WIDE, 1)["action"] == "hold"
    assert _tick(db, WIDE, 2)["action"] == "stop_both"


def test_a_stop_is_never_skipped_two_ticks_running(tmp_path):
    # Wider again by the multiple on the tick after a skip: the cap, not the reference, stops it.
    wider = {k: q(v["bid"] / 10, v["ask"] * 4) for k, v in WIDE.items()}
    db = _db(tmp_path)
    _tick(db, NORMAL, 0)
    assert _tick(db, WIDE, 1)["action"] == "hold"
    assert _tick(db, wider, 2)["action"] == "stop_both"


def test_a_stop_on_ordinary_spreads_fires_at_once(tmp_path):
    db = _db(tmp_path)
    _tick(db, NORMAL, 0)
    assert _tick(db, PUT_MOVE, 1)["action"] == "stop_put"


def test_a_small_widening_does_not_hold_a_stop(tmp_path):
    # The short put's spread triples (0.02 -> 0.06) but widens by 0.04, under a tenth of the credit.
    calm = {**NORMAL, "sp": q(2.00, 2.02), "lp": q(0.30, 0.31)}
    jitter = {**NORMAL, "sp": q(2.30, 2.36), "lp": q(0.29, 0.30)}
    db = _db(tmp_path)
    assert _tick(db, calm, 0)["action"] == "hold"
    assert _tick(db, jitter, 1)["action"] == "stop_put"


def test_a_stale_or_missing_reference_checks_as_today(tmp_path):
    # No reference: the condor's first tick.
    db = _db(tmp_path)
    assert _tick(db, WIDE, 0)["action"] == "stop_both"
    # A reference older than the age bound.
    (tmp_path / "b").mkdir()
    db2 = _db(tmp_path / "b")
    _tick(db2, NORMAL, 0)
    assert _tick(db2, WIDE, 3)["action"] == "stop_both"


def test_the_other_side_still_stops(tmp_path):
    # The put side is blown out; the call side runs past its trigger on ordinary spreads.
    mixed = {"sp": WIDE["sp"], "lp": WIDE["lp"], "sc": q(2.40, 2.50), "lc": q(0.20, 0.25)}
    db = _db(tmp_path)
    _tick(db, NORMAL, 0)
    assert _tick(db, mixed, 1)["action"] == "stop_call"
    row = _row(db)
    assert row["call_stop_cost"] is not None and row["put_stop_cost"] is None and row["stop_skips"] == 1


def test_a_zero_bid_is_measured_and_a_crossed_leg_still_holds(tmp_path):
    db = _db(tmp_path)
    _tick(db, NORMAL, 0)
    ref_before = _row(db)["stop_quote_ref"]
    crossed = {**NORMAL, "sp": q(0.80, 0.70)}
    assert _tick(db, crossed, 1)["reason"] == "quotes_unavailable"
    assert _row(db)["stop_quote_ref"] == ref_before
    # A zero long bid is an ordinary quote: it is measured, and on ordinary spreads it does not hold.
    zero = {**NORMAL, "lp": q(0.0, 0.05)}
    assert _tick(db, zero, 2)["action"] == "hold"
    assert json.loads(_row(db)["stop_quote_ref"])["put"] == [0.1, 0.05]


def test_a_skipped_side_writes_no_max_cost(tmp_path):
    db = _db(tmp_path)
    _tick(db, NORMAL, 0)
    before = _row(db)
    _tick(db, WIDE, 1)
    after = _row(db)
    assert (after["put_max_cost"], after["call_max_cost"]) == (
        before["put_max_cost"],
        before["call_max_cost"],
    )


def test_a_skip_is_counted_on_the_row_and_logged(tmp_path):
    db = _db(tmp_path)
    _tick(db, NORMAL, 0)
    _tick(db, WIDE, 1)
    row = _row(db)
    assert row["stop_skips"] == 1
    assert row["last_stop_skip_at"] == str(T0 + timedelta(minutes=1))
    logged = _loop_rows(db)
    assert len(logged) == 2
    assert all(OID in reason for _, reason in logged)
    assert sorted(reason.split()[1] for _, reason in logged) == ["call", "put"]


def test_a_force_close_and_a_settlement_are_never_held(tmp_path):
    db = _db(tmp_path)
    _tick(db, NORMAL, 0)
    with paper.pinned_clock(T0 + timedelta(minutes=1)):
        trade, lq = _row(db), {LEGS[k]: v for k, v in WIDE.items()}
        assert paper.evaluate_open_trade(trade, lq, PARAMS, True, underlying_price=5025.0)["action"] == (
            "force_close"
        )
        assert (
            paper.evaluate_open_trade(trade, lq, PARAMS, False, underlying_price=5025.0, settle=True)[
                "action"
            ]
            == "expire"
        )


def test_a_resting_stop_arm_is_not_held(tmp_path):
    db = _db(tmp_path)
    resting = {**PARAMS, "stop_resting": True}
    _tick(db, NORMAL, 0, resting)
    assert _tick(db, WIDE, 1, resting)["action"] == "stop_both"


def test_the_rule_off_is_todays_rule(tmp_path):
    off = {**PARAMS, "stop_blowout_multiple": None}
    db = _db(tmp_path)
    _tick(db, NORMAL, 0, off)
    assert _row(db)["stop_quote_ref"] is None
    assert _tick(db, WIDE, 1, off)["action"] == "stop_both"
    db0 = tmp_path / "zero"
    db0.mkdir()
    db0 = _db(db0)
    zero = {**PARAMS, "stop_blowout_multiple": 0}
    _tick(db0, NORMAL, 0, zero)
    assert _tick(db0, WIDE, 1, zero)["action"] == "stop_both"
