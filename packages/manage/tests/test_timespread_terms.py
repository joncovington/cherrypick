"""One time spread as money after fees, on a made-up chain priced at known volatilities."""

from datetime import date

import pytest
from cherrypick.core import fees

from cherrypick.manage import pricing
from cherrypick.manage import rules as _rules
from cherrypick.manage import timespread_terms as tt
from cherrypick.manage import timespreads as ts

SESSION = date(2026, 11, 6)
RULES = _rules.effective(None)[0]
RATE = float(RULES["pricing"]["rate"])


def side(expiration, dte, iv):
    options = []
    for k in (80 + 2.5 * i for i in range(17)):
        for right in ("C", "P"):
            px = pricing.price(100.0, k, dte / 365, iv, right, RATE)
            if px >= 0.03:
                half = max(px * 0.01, 0.01)
                options.append(
                    {
                        "strike": k,
                        "right": right,
                        "option": f"XYZ {right}{k:g}",
                        "bid": round(px - half, 2),
                        "ask": round(px + half, 2),
                        "volume": 50.0,
                        "open_interest": 500.0,
                    }
                )
    return {"expiration": expiration, "dte": dte, "options": options}


@pytest.fixture(scope="module")
def rows():
    entry = {"spot": 100.0, "front": side("2026-11-13", 7, 0.60), "back": side("2026-12-18", 42, 0.45)}
    return [{"underlying": "XYZ", "spot": 100.0, **r} for r in ts.structures(entry, SESSION, RULES)[0]]


def row(rows, kind, strike):
    return next(r for r in rows if r["kind"] == kind and r["long"]["strike"] == strike)


def test_the_money_is_the_rows_own_less_the_fees(rows):
    opening, closing = (f("XYZ", 1, legs=2, sell_legs=1) for f in (fees.ic_open_fee, fees.ic_close_fee))
    for r in rows:
        t = tt.trade_terms(r, SESSION, RATE)
        assert (t["fee_open"], t["fee_close"]) == (opening, closing) and opening > closing > 0
        assert t["max_loss"] == round(r["max_loss"] + opening, 2)
        assert t["flat"] == round(r["pnl_flat"] - opening - closing, 2)
        at_spot = next(c for c in t["curve"] if c[0] == 100.0)
        # The row stores its volatilities to four places, so the redrawn point may be cents away.
        assert at_spot[1] == pytest.approx(t["flat"], abs=0.5) and at_spot[2] == t["flat_vol_down"]


def test_a_calendar_peaks_at_its_strike_and_crosses_zero_at_its_breakevens(rows):
    t = tt.trade_terms(row(rows, "put calendar", 97.5), SESSION, RATE)
    assert t["best_at"] == 97.5 and t["best"] == max(c[1] for c in t["curve"])
    lo, hi = t["breakeven"]
    before = row(rows, "put calendar", 97.5)["breakeven"]
    assert before[0] < lo < 97.5 < hi < before[1]  # fees narrow the band
    prices = [c[0] for c in t["curve"]]
    assert prices == sorted(prices) and prices[0] < lo and prices[-1] > hi
    for price, pnl, _ in t["curve"]:
        if abs(price - lo) > 0.1 and abs(price - hi) > 0.1:
            assert (pnl > 0) == (lo < price < hi)


def test_a_fall_in_volatility_costs_money_at_every_price_near_the_strike(rows):
    for r in rows:
        t = tt.trade_terms(r, SESSION, RATE)
        assert t["vol_drop"] == 0.05 and t["flat_vol_down"] < t["flat"]
        assert all(down <= pnl for _, pnl, down in t["curve"])


def test_no_price_loses_more_than_the_most_it_can_lose(rows):
    deep = {**row(rows, "put calendar", 100.0), "spot": 60.0}  # the model alone reads this under zero
    for r in [*rows, deep]:
        t = tt.trade_terms(r, SESSION, 0.10)
        assert min(c[1] for c in t["curve"]) >= -t["max_loss"]
        assert t["flat"] >= -t["max_loss"]


def test_a_trade_that_never_clears_its_cost_has_no_breakeven(rows):
    dear = {**row(rows, "put calendar", 100.0), "max_loss": 5000.0, "pnl_flat": -4000.0}
    t = tt.trade_terms(dear, SESSION, RATE)
    assert t["breakeven"] is None and t["best"] < 0


def test_add_terms_marks_a_declared_fund_and_leaves_the_rows_as_they_were(rows):
    got = tt.add_terms(rows, SESSION, RATE, {"XYZ": "leveraged"})
    assert all(g["leveraged"] == "leveraged" and g["trade"]["curve"] for g in got)
    assert tt.add_terms(rows[:1], SESSION, RATE, {})[0]["leveraged"] is None
    for g, r in zip(got, rows, strict=True):
        assert "trade" not in r and {k: g[k] for k in r} == r
