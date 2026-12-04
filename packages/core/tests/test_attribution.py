"""core.attribution: factors plus residual add up on every step, the trading clock keeps an overnight
step's theta and vega where the calendar clock moves value between them, and a leg with no quote is
counted, not dropped.

The guards, each broken on purpose while this was written: dropping vanna_charm from the sum fails the
add-up test; a clock that ignores half days fails the half-day test; making `cents` leave the residual
as computed (not net less the rounded factors) fails the rounded-row test; skipping the gap branch (a
returning quote booked as a normal step) fails the unquoted-leg test; pricing the calendar clock
with the trading one fails the overnight test; and the CLI's rows fail the add-up checks if `unmarked`
is not gross less the marked path or the net is shifted by a cent. The analytic delta fails the
delta test if it is swapped for a bump of the wrong size; the cause test fails if the worst step is not
the largest residual or the reason ignores a quote gap.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from cherrypick.core import attribution as A
from cherrypick.core import bs
from cherrypick.core.attribution import meic
from cherrypick.core.clock import ET

EXPIRY = date(2026, 12, 18)
KEYS = (*A.FACTORS, "residual")


def at(day: int, hour: int, minute: int = 0, month: int = 12) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=ET)


def mark(t, spot, vol, clock=A.TRADING, strikes=(("a", 100.0, "C"),), expiry=EXPIRY):
    mids = {i: bs.price(spot, k, A.years_to_expiry(clock, t, expiry), vol, r, 0.0) for i, k, r in strikes}
    return A.Mark(t, spot, mids)


CALL = A.Leg("a", 100.0, "C", 1, 100.0, EXPIRY)


def assert_adds_up(result, places=9):
    for s in result["steps"]:
        assert sum(s[k] for k in KEYS) == pytest.approx(s["net"], abs=10**-places)
    for k in (*KEYS, "net"):
        assert result["totals"][k] == pytest.approx(sum(s[k] for s in result["steps"]))


def test_factors_and_residual_add_up_on_every_step_with_spot_and_vol_moving():
    path = [
        (at(3, 10), 100.0, 0.20),
        (at(3, 11), 101.5, 0.23),
        (at(3, 12), 99.0, 0.18),
        (at(4, 10), 100.2, 0.21),
    ]
    strikes = (("a", 100.0, "C"), ("b", 95.0, "P"))
    legs = [CALL, A.Leg("b", 95.0, "P", -2, 100.0, EXPIRY)]
    marks = [mark(t, s, v, strikes=strikes) for t, s, v in path]
    result = A.attribute(legs, marks)
    assert_adds_up(result)
    # Non-trivial: every factor moved, and the model reached every mid (residual is rounding-sized).
    for k in ("theta", "vega", "delta", "gamma"):
        assert abs(result["totals"][k]) > 1.0
    assert abs(result["totals"]["residual"]) < 1e-6


def test_vanna_charm_is_a_real_term_not_a_remainder_bucket():
    # A far-out-of-the-money call, a spot move and a vol move together: the cross term is not zero.
    leg = A.Leg("a", 110.0, "C", 1, 100.0, EXPIRY)
    strikes = (("a", 110.0, "C"),)
    marks = [mark(at(3, 10), 100.0, 0.20, strikes=strikes), mark(at(3, 11), 104.0, 0.28, strikes=strikes)]
    totals = A.attribute([leg], marks)["totals"]
    assert abs(totals["vanna_charm"]) > 0.05
    assert sum(totals[k] for k in KEYS) == pytest.approx(totals["net"], abs=1e-9)


def test_overnight_step_calendar_clock_moves_value_between_theta_and_vega_trading_clock_does_not():
    # The market decays in trading time at a constant 20% vol, spot unchanged: nothing but time passes.
    times = [at(3, 15), at(3, 16), at(4, 9, 30), at(4, 10)]
    marks = [mark(t, 100.0, 0.20, clock=A.TRADING) for t in times]
    trading = A.attribute([CALL], marks, clock=A.TRADING)
    calendar = A.attribute([CALL], marks, clock=A.CALENDAR)
    overnight_t, overnight_c = trading["steps"][1], calendar["steps"][1]
    assert overnight_t["crosses_close"] and overnight_c["crosses_close"]
    # Trading clock: the night is theta and the vol did not move.
    assert abs(overnight_t["vega"]) < 1e-6
    assert overnight_t["theta"] == pytest.approx(overnight_t["net"], abs=1e-6)
    # Calendar clock: far more theta than the trade lost, booked back as vega the next morning.
    assert overnight_c["theta"] < overnight_t["theta"] - 1.0
    assert overnight_c["vega"] > 1.0
    # What does not depend on the clock: theta + vega, each step and on the crossing steps.
    for a, b in zip(trading["steps"], calendar["steps"], strict=True):
        assert a["theta_vega"] == pytest.approx(b["theta_vega"], abs=1e-6)
    assert trading["totals"]["crossing_theta_vega"] == pytest.approx(
        calendar["totals"]["crossing_theta_vega"], abs=1e-6
    )
    assert trading["totals"]["crossing_theta_vega"] == pytest.approx(overnight_t["net"], abs=1e-6)
    assert_adds_up(trading)
    assert_adds_up(calendar)


def test_trading_minutes_count_a_half_day_as_its_own_length_and_a_gap_as_its_fraction():
    # 2026-11-27, the day after Thanksgiving, closes at 13:00.
    assert A.trading_minutes(at(27, 10, month=11), at(27, 13, month=11)) == pytest.approx(180)
    # After the early close the clock is in the closed stretch to Monday (68.5 hours), not a session.
    weekend = (A.OVERNIGHT_FRACTION + 2 * A.NON_TRADING_DAY_FRACTION) * A.FULL_SESSION_MIN
    assert A.trading_minutes(at(27, 13, month=11), at(27, 16, month=11)) == pytest.approx(weekend * 3 / 68.5)
    # Wednesday's close to Friday's open: one holiday (Thanksgiving) inside the closed stretch.
    gap = (A.OVERNIGHT_FRACTION + A.NON_TRADING_DAY_FRACTION) * A.FULL_SESSION_MIN
    assert A.trading_minutes(at(25, 16, month=11), at(27, 9, 30, month=11)) == pytest.approx(gap)
    # A weekday night, and Friday to Monday.
    assert A.trading_minutes(at(3, 16), at(4, 9, 30)) == pytest.approx(A.OVERNIGHT_FRACTION * 390)
    assert A.trading_minutes(at(4, 16), at(7, 9, 30)) == pytest.approx(weekend)
    # A mark inside the gap takes its share of it.
    half = A.trading_minutes(at(3, 16), at(3, 16) + (at(4, 9, 30) - at(3, 16)) / 2)
    assert half == pytest.approx(A.OVERNIGHT_FRACTION * 390 / 2)


def test_a_leg_with_no_quote_is_counted_and_its_return_goes_to_the_residual():
    legs = [CALL, A.Leg("b", 105.0, "C", -1, 100.0, EXPIRY)]
    strikes = (("a", 100.0, "C"), ("b", 105.0, "C"))
    marks = [mark(at(3, 10, m), 100.0 + m * 0.1, 0.2, strikes=strikes) for m in range(0, 40, 10)]
    marks[1].mids["b"] = None
    marks[2].mids["b"] = None
    result = A.attribute(legs, marks)
    steps = result["steps"]
    assert [s["unpriced_legs"] for s in steps] == [1, 1, 1]
    assert_adds_up(result)
    # While b is dark its change is held at zero; when it returns the whole gap is residual.
    assert [s["residual"] for s in steps[:2]] == pytest.approx([0.0, 0.0], abs=1e-6)
    assert steps[2]["residual"] == pytest.approx(-(marks[3].mids["b"] - marks[0].mids["b"]) * 100.0, abs=1e-6)
    assert result["totals"]["unpriced_leg_steps"] == 3


def test_cents_rows_add_up():
    path = [(at(3, 10), 100.0, 0.20), (at(3, 10, 1), 100.37, 0.205), (at(3, 10, 2), 100.11, 0.2)]
    marks = [mark(t, s, v) for t, s, v in path]
    rounded = A.cents(A.attribute([CALL], marks))
    for s in rounded["steps"]:
        assert round(sum(s[k] for k in KEYS), 2) == s["net"]
        assert s["net"] == round(s["net"], 2)
        assert s["theta_vega"] == round(s["theta"] + s["vega"], 2)
    for k in (*KEYS, "net"):
        assert rounded["totals"][k] == pytest.approx(sum(s[k] for s in rounded["steps"]), abs=1e-9)


def test_over_bound_lists_a_residual_past_the_bound():
    quiet = {**{k: 100.0 for k in A.FACTORS}, "residual": 10.0}
    loud = {**{k: 100.0 for k in A.FACTORS}, "residual": 80.0}
    tiny = {**{k: 1.0 for k in A.FACTORS}, "residual": A.RESIDUAL_BOUND_FLOOR + 1}
    assert not A.over_bound(quiet)
    assert A.over_bound(loud)
    assert A.over_bound(tiny)


# ------------------------------------------------------------------------------------ MEIC adapter

DAY = "2026-12-03"


def _condor_ledger():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE ic_trades (ic_order_id TEXT, trade_date TEXT, symbol TEXT, entry_time TEXT, "
        "exit_time TEXT, wing_width REAL, dollar_multiplier REAL, quantity INT, put_strike REAL, "
        "call_strike REAL)"
    )
    conn.execute("CREATE TABLE ic_spread_legs (ic_order_id TEXT, side TEXT, exit_time TEXT)")
    conn.execute(
        "INSERT INTO ic_trades VALUES ('c1', ?, 'SPX', ?, ?, 5, 100, 1, 95, 105)",
        (DAY, f"{DAY} 10:00:00-05:00", f"{DAY} 12:00:00-05:00"),
    )
    conn.execute("INSERT INTO ic_spread_legs VALUES ('c1', 'put', ?)", (f"{DAY} 11:00:00-05:00",))
    conn.execute("INSERT INTO ic_spread_legs VALUES ('c1', 'call', NULL)")
    return conn


def _samples():
    out = []
    for minute in range(0, 150, 15):  # 10:00 to 12:15 every 15 minutes
        t = datetime(2026, 12, 3, 10, 0, tzinfo=ET).timestamp() + minute * 60
        when = datetime.fromtimestamp(t, ET)
        spot = 100.0 + 0.02 * minute
        years = A.years_to_expiry(A.TRADING, when, date(2026, 12, 3))

        def mid(k, right, spot=spot, years=years):
            return bs.price(spot, k, years, 0.15, right, 0.0, 0.0)

        out.append(
            {
                "ts": t,
                "dte": 0,
                "underlying_price": spot,
                "puts": {k: {"mid": mid(k, "P")} for k in (90.0, 95.0)},
                "calls": {k: {"mid": mid(k, "C")} for k in (105.0, 110.0)},
            }
        )
    return out


def test_meic_condor_holds_a_side_until_it_exits_and_lays_the_money_out_to_add_up():
    out = meic.trade(
        _condor_ledger(),
        "c1",
        {
            "arm": "control",
            "session": DAY,
            "gross_pnl": 12.5,
            "fees": 3.0,
            "settlement": 0.0,
            "net_pnl": 9.5,
            "slippage": 1.0,
        },
        lambda symbol, day: _samples(),
    )
    assert not isinstance(out, str), out
    steps = out["attribution"]["steps"]
    # The put side exits at 11:00: from then on the condor's steps are the call side's alone.
    row = dict(_condor_ledger().execute("SELECT * FROM ic_trades").fetchone())
    legs = meic._legs(row, {}, date(2026, 12, 3))
    marks = meic._marks(_samples(), legs)
    calls_only = A.attribute([leg for leg in legs if leg.right == "C"], marks)["steps"]
    late = [i for i, s in enumerate(steps) if s["t0"] >= f"{DAY}T11:00"]
    assert late and all(steps[i]["net"] == pytest.approx(calls_only[i]["net"]) for i in late)
    assert steps[0]["net"] != pytest.approx(calls_only[0]["net"])
    totals = out["attribution"]["totals"]
    assert out["marked"] + out["unmarked"] == pytest.approx(out["gross"])
    assert sum(totals[k] for k in KEYS) == pytest.approx(totals["net"], abs=1e-9)
    assert out["gross"] - out["fees"] - out["settlement"] == out["net"]


def test_meic_names_the_reason_it_cannot_read_a_trade():
    conn = _condor_ledger()
    rec = {"gross_pnl": 1.0, "fees": 0.5, "net_pnl": 0.5}
    conn.execute("UPDATE ic_trades SET symbol = 'QQQ'")
    assert "no recorded quote history" in meic.trade(conn, "c1", rec, lambda s, d: [])
    conn.execute("UPDATE ic_trades SET symbol = 'SPX', call_strike = NULL")
    assert "strikes or wing width" in meic.trade(conn, "c1", rec, lambda s, d: [])
    conn.execute("UPDATE ic_trades SET call_strike = 105")
    assert "fewer than two" in meic.trade(conn, "c1", rec, lambda s, d: [])
    assert "no position" in meic.trade(conn, "nope", rec, lambda s, d: [])


# ------------------------------------------------------------------------------------------- the CLI


def _files(tmp_path):
    """A MEIC ledger of three closed condors (two arms; one lacks its fees) and a quote history."""
    history = tmp_path / "gex_history.db"
    h = sqlite3.connect(history)
    h.execute(
        "CREATE TABLE gex_quote_samples (id INTEGER PRIMARY KEY, symbol TEXT, trade_date TEXT, ts REAL, "
        "expiration TEXT)"
    )
    h.execute(
        "CREATE TABLE gex_quotes (sample_id INTEGER, side INTEGER, strike REAL, bid REAL, ask REAL, "
        "mid REAL, age_s REAL, delta REAL)"
    )
    h.execute("CREATE TABLE gex_spot_history (symbol TEXT, trade_date TEXT, ts REAL, spot REAL)")
    for s in _samples():
        cur = h.execute(
            "INSERT INTO gex_quote_samples (symbol, trade_date, ts, expiration) VALUES ('SPX', ?, ?, ?)",
            (DAY, s["ts"], DAY),
        )
        for side, book in ((0, s["puts"]), (1, s["calls"])):
            for strike, q in book.items():
                h.execute(
                    "INSERT INTO gex_quotes VALUES (?,?,?,?,?,?,0.5,NULL)",
                    (cur.lastrowid, side, strike, q["mid"] - 0.01, q["mid"] + 0.01, q["mid"]),
                )
        h.execute(
            "INSERT INTO gex_spot_history VALUES ('SPX', ?, ?, ?)", (DAY, s["ts"], s["underlying_price"])
        )
    h.commit()
    h.close()
    ledger = tmp_path / "paper_trades.db"
    c = sqlite3.connect(ledger)
    c.execute(
        "CREATE TABLE ic_trades (ic_order_id TEXT, trade_date TEXT, symbol TEXT, entry_time TEXT, "
        "exit_time TEXT, "
        "wing_width REAL, dollar_multiplier REAL, quantity INT, put_strike REAL, call_strike REAL, arm TEXT, "
        "pnl REAL, fees REAL, settlement_fees REAL, slippage_dollars REAL, exit_reason TEXT)"
    )
    c.execute("CREATE TABLE ic_spread_legs (ic_order_id TEXT, side TEXT, exit_time TEXT)")
    rows = [
        ("c1", "control", 12.5, 3.0, 1.0),
        ("c2", "wide", -7.25, 2.5, None),
        ("c3", "control", 4.0, None, None),
    ]
    for oid, arm, pnl, fees, settle in rows:
        c.execute(
            "INSERT INTO ic_trades VALUES "
            "(?, ?, 'SPX', ?, ?, 5, 100, 1, 95, 105, ?, ?, ?, ?, 0.5, 'expired_settlement')",
            (oid, DAY, f"{DAY} 10:00:00-05:00", f"{DAY} 12:00:00-05:00", arm, pnl, fees, settle),
        )
    c.execute("INSERT INTO ic_spread_legs VALUES ('c1', 'put', ?)", (f"{DAY} 11:00:00-05:00",))
    c.commit()
    c.close()
    return str(ledger), str(history)


# ------------------------------------------------------------------- delta, cause, coverage


def test_delta_is_the_analytic_one_so_a_step_across_a_kink_does_not_depend_on_a_bump():
    # A minute from the close the model's delta changes within a few cents of spot, so a bump of 1e-4
    # of spot is not small against it: the step's delta term must be the analytic one exactly.
    leg = A.Leg("a", 100.05, "C", 1, 100.0, date(2026, 12, 3))
    strikes = (("a", 100.05, "C"),)
    t0, t1 = at(3, 15, 59), at(3, 15, 59) + (at(3, 16) - at(3, 15, 59)) / 2
    marks = [
        mark(t0, 100.0, 0.15, strikes=strikes, expiry=leg.expiry),
        mark(t1, 100.4, 0.15, strikes=strikes, expiry=leg.expiry),
    ]
    step = A.attribute([leg], marks)["steps"][0]
    years = A.years_to_expiry(A.TRADING, t0, leg.expiry)
    vol = bs.implied_vol(100.0, 100.05, years, marks[0].mids["a"], "C", 0.0, 0.0)
    analytic = bs.delta(100.0, 100.05, years, vol, "C", 0.0, 0.0)
    bump = 1e-4 * 100.0
    central = (
        bs.price(100.0 + bump, 100.05, years, vol, "C", 0.0, 0.0)
        - bs.price(100.0 - bump, 100.05, years, vol, "C", 0.0, 0.0)
    ) / (2 * bump)
    assert abs(analytic - central) * 0.4 * 100.0 > 0.01  # the bump would move the step by over a cent
    assert step["delta"] == pytest.approx(analytic * 0.4 * 100.0, abs=1e-9)
    assert_adds_up({"steps": [step], "totals": {k: step[k] for k in (*KEYS, "net")}})


def _quiet_path(minutes=(0, 1, 2, 3)):
    return [
        mark(at(3, 10, m), 100.0 + 0.1 * m, 0.2, strikes=(("a", 100.0, "C"), ("b", 105.0, "C")))
        for m in minutes
    ]


def test_worst_residual_names_the_largest_step_and_why():
    legs = [CALL, A.Leg("b", 105.0, "C", -1, 100.0, EXPIRY)]
    marks = _quiet_path()
    marks[1].mids["b"] = None  # dark on the second mark, back on the third
    steps = A.attribute(legs, marks)
    rounded = A.cents(steps)
    worst = A.worst_residual(rounded)
    assert worst["reason"] == A.QUOTE_GAP and worst["reason"] in A.RESIDUAL_REASONS
    assert worst["t1"] == steps["steps"][1]["t1"]  # the step the quote came back on carries the gap
    assert abs(worst["residual"]) == max(abs(s["residual"]) for s in rounded["steps"])
    # A mid under intrinsic cannot be reached by any vol: that is the cause, not a model miss.
    deep = [mark(at(3, 10, m), 100.0, 0.2) for m in (0, 1)]
    deep[1].mids["a"] = 0.0
    assert A.worst_residual(A.attribute([CALL], deep))["reason"] == A.AT_INTRINSIC
    # Nothing special on the step: the model missed.
    miss = A.attribute([CALL], _quiet_path((0, 1)))
    miss["steps"][0]["residual"] = 1.0
    assert A.worst_residual(miss)["reason"] == A.MODEL_MISS
    assert A.worst_residual({"steps": []}) is None


def test_a_trade_whose_quotes_end_early_shows_its_marked_path_against_the_whole_trade():
    samples = [s for s in _samples() if s["ts"] <= datetime(2026, 12, 3, 10, 30, tzinfo=ET).timestamp()]
    rec = {
        "arm": "control",
        "session": DAY,
        "gross_pnl": 266.0,
        "fees": 3.0,
        "settlement": 0.0,
        "net_pnl": 263.0,
    }
    out = meic.trade(_condor_ledger(), "c1", rec, lambda symbol, day: samples)
    assert out["first_mark"].startswith(f"{DAY}T10:00") and out["last_mark"].startswith(f"{DAY}T10:30")
    assert out["entry_time"].startswith(f"{DAY}T10:00") and out["exit_time"].startswith(f"{DAY}T12:00")
    assert out["coverage"] == pytest.approx(30 / 120)
    row = meic.row(out)
    # The marked path is a small part of a +266 trade: the rest is off the path, and says so.
    assert row["unmarked"] == pytest.approx(266.0 - row["marked"], abs=0.005)
    assert abs(row["unmarked"]) > abs(row["marked"])
    assert round(row["marked"] + row["unmarked"], 2) == row["gross"]
    assert round(row["gross"] - row["fees"] - row["settlement"], 2) == row["net"]


def test_row_carries_the_cause_only_when_over_the_bound():
    rec = {"arm": "a", "session": DAY, "gross_pnl": 12.5, "fees": 3.0, "settlement": None, "net_pnl": 9.5}
    out = meic.trade(_condor_ledger(), "c1", rec, lambda symbol, day: _samples())
    assert meic.row(out)["over_bound_cause"] is None and meic.row(out)["settlement"] is None
    loud = {**out, "over_bound": True}
    cause = meic.row(loud)["over_bound_cause"]
    assert cause["reason"] in A.RESIDUAL_REASONS and {"t0", "t1", "residual"} <= set(cause)
