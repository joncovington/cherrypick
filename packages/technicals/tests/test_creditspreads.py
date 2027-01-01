"""Our own credit-spread list (creditspreads.py): the signal, the short, the user's width rule and the
width table.

Chains are priced by the model itself, so every IV solves back and every delta is exact; each test
breaks one thing a row depends on and checks the row follows.
"""

from __future__ import annotations

import pytest
from cherrypick.core import bs, fees, incomerules, jadelizard

from cherrypick.technicals import creditspreads, incomelists
from cherrypick.technicals.setups import Trade

SESSION = "2026-10-20"
CS_EXPIRY, CS_DTE = "2026-11-20", 31


def _chain(spot=100.0, iv=0.30, dte=CS_DTE, strikes=range(60, 141), rights="PC", width=0.04):
    out = []
    for k in strikes:
        for right in rights:
            if (right == "P" and k >= spot) or (right == "C" and k <= spot):
                continue
            mid = bs.price(spot, float(k), dte / 365.0, iv, right, incomerules.RATE)
            if mid < 0.02:
                continue
            out.append(
                {
                    "strike": float(k),
                    "right": right,
                    "option": f"X{right}{k}",
                    "bid": round(max(0.0, mid - width / 2), 4),
                    "ask": round(mid + width / 2, 4),
                    "open_interest": 500,
                    "volume": 20,
                    "passes": True,
                    "quiet": False,
                }
            )
    return out


BARS = {"min_bid": 0.05, "min_open_interest": 100, "max_spread_pct": 0.25, "max_spread_abs": 0.10}


def _entry(**over):
    e = {
        "spot": 100.0,
        "expiry": "2026-12-11",
        "dte": 52,
        "options": [],
        "earnings_date": None,
        "ex_dividend_date": None,
        "iv_index": 0.3,
        "cs": {"expiry": CS_EXPIRY, "dte": CS_DTE, "options": _chain()},
    }
    e.update(over)
    return e


def _doc(symbols):
    return {"session": SESSION, "taken_at": "t", "complete": True, "bars": BARS, "symbols": symbols}


PUT_SIGNAL = [{"setup": "pullback", "side": "P", "date": "2026-10-19", "ago": 0}]
CALL_SIGNAL = [{"setup": "reversion-short", "side": "C", "date": "2026-10-16", "ago": 1}]


def _spreads(symbols, signals):
    return incomelists.build_lists(_doc(symbols), signals=signals)


# --- the signal --------------------------------------------------------------------------------


def test_a_fresh_entry_is_an_open_position_entered_on_one_of_the_last_closes():
    dates = [f"d{i}" for i in range(20)]
    runs = {
        "trend": [Trade(17)],  # open, 2 sessions ago: fresh
        "pullback": [Trade(18, exit=19, reason="stop")],  # entered lately but already out
        "reversion": [Trade(14)],  # open, but 5 sessions ago: one too old
        "breakout-short": [Trade(19)],  # open, on the last close
        "st-vortex": [Trade(19)],  # study-only: never a spread
    }
    got = creditspreads.fresh_entries(runs, dates)
    assert got == [
        {"setup": "breakout-short", "side": "C", "date": "d19", "ago": 0},
        {"setup": "trend", "side": "P", "date": "d17", "ago": 2},
    ]


def test_a_long_setup_is_a_put_spread_and_its_mirror_a_call_spread():
    assert {s for s, side in creditspreads.SPREAD_SIDE.items() if side == "P"} == {
        "trend",
        "pullback",
        "reversion",
        "breakout",
    }
    assert all(
        creditspreads.SPREAD_SIDE[f"{s}-short"] == "C" for s in ("trend", "pullback", "reversion", "breakout")
    )


# --- the row -----------------------------------------------------------------------------------


def test_the_short_is_the_option_nearest_40_delta_on_the_30_to_45_day_monthly():
    (row,) = _spreads({"AAA": _entry()}, {"AAA": PUT_SIGNAL})["lists"]["credit-spreads"]
    assert row["spread"] == "put" and row["setups"] == ["pullback"]
    assert (row["expiry"], row["dte"]) == (CS_EXPIRY, CS_DTE)
    assert abs(row["short"]["delta"]) == pytest.approx(0.40, abs=0.03) and row["short"]["strike"] < 100
    assert row["conflict"] is False and row["ex_dividend"] is None


def test_a_row_no_width_of_which_can_be_traded_is_no_row_and_is_counted():
    """2026-10-27, the user: no symbol in a screener that would never be traded. A dollar-wide quote
    on every leg costs far more than any width's credit to trade as one order."""
    wide = _entry(cs={"expiry": CS_EXPIRY, "dte": CS_DTE, "options": _chain(width=1.0)})
    out = _spreads({"AAA": wide}, {"AAA": PUT_SIGNAL})
    assert out["lists"]["credit-spreads"] == []
    assert out["dropped"]["credit-spreads"] == {"no width passes the leg bars": 1}
    # A reading from before the bars (no `bars` block) carries no verdict and keeps its row.
    old = incomelists.build_lists({**_doc({"AAA": wide}), "bars": None}, signals={"AAA": PUT_SIGNAL})
    assert len(old["lists"]["credit-spreads"]) == 1


LO, HI = creditspreads.CREDIT_SHARE


def test_the_band_is_30_to_40_percent():
    """The user widened it from 35-40% on 2026-11-07; item 17's record stays at the 35-40% it tested."""
    assert creditspreads.CREDIT_SHARE == (0.30, 0.40)
    assert creditspreads.rule()["credit_share"] == (0.30, 0.40)
    assert creditspreads.SELECTIONS["credit-share"]["label"] == "30-40% credit rule"


def test_the_pick_is_the_widest_long_giving_the_credit_share_of_the_width():
    (row,) = _spreads({"AAA": _entry()}, {"AAA": PUT_SIGNAL})["lists"]["credit-spreads"]
    pick = row["pick"]
    assert pick is not None and LO <= pick["credit_width"] <= HI
    assert pick["long"] < row["short"]["strike"]
    assert pick["max_loss"] == pytest.approx(pick["width"] - pick["credit"])
    # Nothing wider lands in the range: every wider listed long gives less or more than the band.
    short = next(
        o for o in incomelists.priced(_chain(), 100.0, CS_DTE) if o["option"] == row["short"]["option"]
    )
    pool = incomelists.priced(_chain(), 100.0, CS_DTE)
    for o in creditspreads.beyond(pool, short):
        if o["strike"] < pick["long"]:
            s = creditspreads.spread("AAA", short, o, BARS)
            assert s is None or not (LO <= s["credit_width"] <= HI)


def _q(strike, bid, ask, delta, right="P"):
    return {
        "strike": strike,
        "right": right,
        "option": f"{right}{strike}",
        "bid": bid,
        "ask": ask,
        "delta": delta,
    }


def test_no_width_in_the_range_is_no_pick_and_the_widest_in_it_wins():
    short = _q(95.0, 1.98, 2.02, -0.40)  # mid 2.00
    # Working credit per width: 94 -> 0.50, 93 -> ~0.45, 90 -> ~0.26: none inside 30-40%.
    pool = [short, _q(94.0, 1.48, 1.52, -0.36), _q(93.0, 1.08, 1.12, -0.32), _q(90.0, 0.68, 0.72, -0.2)]
    assert creditspreads.pick_width("AAA", short, pool, None) is None
    # Add strikes landing at ~38% (92) and ~36% (91): the wider of the two is the pick.
    pool += [_q(92.0, 0.84, 0.88, -0.29), _q(91.0, 0.54, 0.58, -0.24)]
    pick = creditspreads.pick_width("AAA", short, pool, None)
    assert pick["long"] == 91.0 and LO <= pick["credit_width"] <= HI
    # A wider long at ~32% was outside the old 35-40% band and is the pick under 30-40%.
    pool += [_q(89.0, 0.06, 0.10, -0.05)]
    pick = creditspreads.pick_width("AAA", short, pool, None)
    assert pick["long"] == 89.0 and 0.30 <= pick["credit_width"] < 0.35


def test_the_width_table_has_every_declared_width_in_both_units():
    (row,) = _spreads({"AAA": _entry()}, {"AAA": PUT_SIGNAL})["lists"]["credit-spreads"]
    units = [(w["unit"], w["size"]) for w in row["widths"]]
    assert units == [("strikes", 1), ("strikes", 2), ("strikes", 3), ("strikes", 5)] + [
        ("move", 0.25),
        ("move", 0.5),
        ("move", 0.75),
    ]
    steps = [w["width"] for w in row["widths"] if w["unit"] == "strikes"]
    assert steps == [1.0, 2.0, 3.0, 5.0]  # $1 strikes
    # The move widths: the listed long nearest the short less that share of one SD to expiry.
    move = 100.0 * 0.3 * (CS_DTE / 365.0) ** 0.5
    assert row["move"] == pytest.approx(move, abs=1e-3)
    for w in (w for w in row["widths"] if w["unit"] == "move"):
        assert w["long"] == pytest.approx(round(row["short"]["strike"] - w["size"] * move), abs=1.0)
    # The credit's share of the width falls as the spread widens.
    shares = [w["credit_width"] for w in row["widths"] if w["unit"] == "strikes"]
    assert shares == sorted(shares, reverse=True)


def test_every_priced_spread_carries_what_one_contract_makes_and_loses_after_its_opening_fee():
    fee = fees.ic_open_fee("AAA", 1, legs=2, sell_legs=1)
    rows = _spreads({"AAA": _entry()}, {"AAA": PUT_SIGNAL + CALL_SIGNAL})["lists"]["credit-spreads"]
    assert {r["spread"] for r in rows} == {"put", "call"}
    for r in rows:
        away = -1 if r["spread"] == "put" else 1
        chosen = [r["pick"], *r["widths"], *(v for v in r["selections"].values() if v)]
        assert len(chosen) == 9  # the pick, seven widths and the credit rule's own copy
        for p in chosen:
            t = p["trade"]
            assert t["fee_open"] == fee > 0
            assert t["net_credit"] == pytest.approx(p["credit"] * 100 - fee, abs=0.006)
            assert t["net_credit"] + t["max_loss"] == pytest.approx(p["width"] * 100)
            assert t["margin"] == pytest.approx(p["max_loss"] * 100, abs=0.006)
            assert t["breakeven"] == pytest.approx(r["short"]["strike"] + away * t["net_credit"] / 100)
            assert t["risk_per_credit"] == pytest.approx(t["max_loss"] / t["net_credit"], abs=0.006)
        right = "P" if r["spread"] == "put" else "C"
        want = bs.prob_itm(
            100.0, r["short"]["strike"], CS_DTE / 365.0, r["short"]["iv"], right, incomerules.RATE
        )
        assert r["short"]["prob_past"] == pytest.approx(want, abs=1e-3)
        # The sold strike is out of the money on its own side, so the chance is under even.
        assert 0.3 < r["short"]["prob_past"] < 0.5


def test_a_spread_its_fee_eats_has_no_risk_per_credit():
    t = creditspreads.trade_terms("AAA", "P", 95.0, 1.0, 0.01)
    assert t["net_credit"] < 0 and t["max_loss"] > 100 and t["risk_per_credit"] is None
    assert t["breakeven"] > 95.0  # it loses at the strike it sold


def test_the_opening_fee_never_moves_the_pick():
    """The 30-40% rule reads the working credit, as item 17 did."""
    short = _q(95.0, 1.98, 2.02, -0.40)
    pick = creditspreads.pick_width("AAA", short, [short, _q(94.0, 1.66, 1.70, -0.37)], None)
    assert pick["credit_width"] == pytest.approx(0.30, abs=0.005)
    assert pick["trade"]["net_credit"] / 100 < LO


def test_the_list_states_the_loss_limit_and_still_builds_every_row():
    assert creditspreads.rule()["max_loss"] == jadelizard.MAX_LOSS
    big = _entry(
        spot=400.0,
        cs={
            "expiry": CS_EXPIRY,
            "dte": CS_DTE,
            "options": _chain(400.0, strikes=range(300, 501, 10), width=0.1),
        },
    )
    (row,) = _spreads({"AAA": big}, {"AAA": PUT_SIGNAL})["lists"]["credit-spreads"]
    assert all(w["trade"]["max_loss"] > jadelizard.MAX_LOSS for w in row["widths"] if "trade" in w)


def test_a_width_past_the_chain_is_a_row_with_no_figures():
    short_chain = _entry(cs={"expiry": CS_EXPIRY, "dte": CS_DTE, "options": _chain(strikes=range(96, 141))})
    (row,) = _spreads({"AAA": short_chain}, {"AAA": PUT_SIGNAL})["lists"]["credit-spreads"]
    beyond = [
        o for o in short_chain["cs"]["options"] if o["right"] == "P" and o["strike"] < row["short"]["strike"]
    ]
    assert 1 <= len(beyond) < 5  # the chain stops under five strikes past the short
    by_size = {w["size"]: w for w in row["widths"] if w["unit"] == "strikes"}
    assert "credit" in by_size[1]
    assert by_size[5] == {"unit": "strikes", "size": 5}


def test_a_call_spread_carries_the_ex_dividend_state_and_both_sides_are_a_conflict():
    e = _entry(ex_dividend_date="2026-11-02")
    rows = _spreads({"AAA": e}, {"AAA": PUT_SIGNAL + CALL_SIGNAL})["lists"]["credit-spreads"]
    put, call = sorted(rows, key=lambda r: r["spread"], reverse=True)
    assert (put["spread"], call["spread"]) == ("put", "call")
    assert put["conflict"] and call["conflict"]
    assert call["ex_dividend"] == "in-trade" and put["ex_dividend"] is None
    assert call["short"]["strike"] > 100 and call["short"]["delta"] == pytest.approx(0.40, abs=0.03)


def test_earnings_inside_the_trade_are_flagged_never_dropped():
    e = _entry(earnings_date="2026-11-05", earnings_time="AMC")
    (row,) = _spreads({"AAA": e}, {"AAA": PUT_SIGNAL})["lists"]["credit-spreads"]
    assert row["earnings"] == "in-trade"


# --- what builds no row ------------------------------------------------------------------------


def test_no_signal_no_monthly_and_no_store_each_say_so():
    out = _spreads({"AAA": _entry(), "BBB": _entry(cs=None)}, {"BBB": PUT_SIGNAL})
    assert out["lists"]["credit-spreads"] == []
    assert out["dropped"]["credit-spreads"] == {"no fresh setup entry": 1, "no 30-45 or 28-63 day monthly": 1}
    # No history store: no credit-spread list at all, never an empty one that reads as "no signals".
    out = incomelists.build_lists(_doc({"AAA": _entry()}))
    assert "credit-spreads" not in out["lists"]


def test_the_list_says_no_selection_has_a_tested_edge():
    assert "no setup, side, short or width passed" in creditspreads.rule()["tested"]
    assert set(creditspreads.rule()["selections"]) == {"credit-share", "reversion-d20-s5", "reversion-d40-s5"}


REVERSION_PUT = [{"setup": "reversion", "side": "P", "date": "2026-10-19", "ago": 0}]


def test_a_mean_reversion_selection_lists_only_mean_reversion_puts():
    (row,) = _spreads({"AAA": _entry()}, {"AAA": PUT_SIGNAL})["lists"]["credit-spreads"]  # pullback
    assert row["selections"]["reversion-d20-s5"] is None and row["selections"]["reversion-d40-s5"] is None
    assert row["selections"]["credit-share"] is not None  # the credit rule reads every setup
    (call,) = _spreads({"AAA": _entry()}, {"AAA": CALL_SIGNAL})["lists"]["credit-spreads"]  # reversion-short
    assert call["selections"]["reversion-d20-s5"] is None  # puts only


def test_each_mean_reversion_selection_has_its_own_short_and_a_5_strike_long():
    (row,) = _spreads({"AAA": _entry()}, {"AAA": REVERSION_PUT})["lists"]["credit-spreads"]
    d20, d40 = row["selections"]["reversion-d20-s5"], row["selections"]["reversion-d40-s5"]
    assert abs(d20["short"]["delta"]) == pytest.approx(0.20, abs=0.03)
    assert abs(d40["short"]["delta"]) == pytest.approx(0.40, abs=0.03)
    assert d20["short"]["strike"] < d40["short"]["strike"] < 100
    for sel in (d20, d40):
        assert sel["width"] == pytest.approx(5.0)  # five listed $1 strikes beyond the short
        assert sel["long"] == sel["short"]["strike"] - 5
        assert sel["max_loss"] == pytest.approx(sel["width"] - sel["credit"])
    # The credit-share selection is the row's own pick, on the row's own short.
    assert row["selections"]["credit-share"]["long"] == row["pick"]["long"]


def test_a_row_says_which_expiry_window_it_came_from():
    (row,) = _spreads({"AAA": _entry()}, {"AAA": PUT_SIGNAL})["lists"]["credit-spreads"]
    assert row["window"] == "30-45"  # a chain written before the fallback has no window: the studied one
    late = _entry(cs={"expiry": "2026-12-18", "dte": 56, "window": "45-60", "options": _chain(dte=56)})
    (row,) = _spreads({"AAA": late}, {"AAA": PUT_SIGNAL})["lists"]["credit-spreads"]
    assert row["window"] == "45-60" and row["dte"] == 56
