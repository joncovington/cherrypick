"""The jade lizard list (jadelizards.py): the two forms, the no-upside-risk gate, the $350 cap on the
put-spread form, and no rows on a half day.

The chains are hand-made and already priced (strike, right, bid, ask, delta), with a zero-width
quote where a test needs the working price to equal the mid, so every figure can be checked by hand.
"""

from __future__ import annotations

import pytest
from cherrypick.core import fees

from cherrypick.technicals import incomelists, jadelizards

SESSION = "2026-12-11"
EXPIRY, DTE = "2026-01-15", 35


def _o(strike, right, price, delta=0.0):
    return {
        "strike": float(strike),
        "right": right,
        "option": f"X{right}{strike}",
        "bid": price,
        "ask": price,
        "mid": price,
        "iv": 0.3,
        "delta": delta,
        "open_interest": 500,
        "passes": True,
    }


def _chain(put=2.00):
    return [
        _o(95, "P", put, -0.25),
        _o(93, "P", 1.30, -0.18),
        _o(90, "P", 0.20, -0.06),
        _o(85, "P", 0.05, -0.02),
        _o(105, "C", 1.00, 0.25),
        _o(106, "C", 0.50, 0.15),
        _o(107, "C", 0.30, 0.10),
        _o(108, "C", 0.20, 0.07),
    ]


def _entry():
    return {"spot": 100.0, "earnings_date": None, "cs": {"expiry": EXPIRY, "dte": DTE, "options": []}}


def _build(chain):
    return jadelizards.build_row("XYZ", _entry(), chain, SESSION, "Stock", None)


def test_both_forms_figures():
    row, why = _build(_chain())
    assert why is None
    c = row["classic"]
    # The farthest one-strike call spread clearing its width: 107/108, credit 2.00 + 0.30 - 0.20.
    assert (c["call_short"], c["call_long"], c["call_width"]) == (107.0, 108.0, 1.0)
    assert c["credit"] == pytest.approx(2.10)
    assert c["max_loss"] == pytest.approx((95 - 2.10) * 100)
    assert c["cash_secured"] == pytest.approx(9500)
    assert c["breakeven_low"] == pytest.approx(95 - 2.10)
    assert c["breakeven_high"] is None
    d = row["defined"]
    assert d["put_long"] == 90.0 and d["put_width"] == 5.0
    assert d["credit"] == pytest.approx(1.90)
    assert d["max_loss"] == pytest.approx((5 - 1.90) * 100)
    assert row["short_put"]["strike"] == 95.0


def test_the_contract_after_its_opening_fee():
    row, _ = _build(_chain())
    three, four = (fees.ic_open_fee("XYZ", 1, legs=n, sell_legs=2) for n in (3, 4))
    assert four > three > 0
    c, d = row["classic"]["trade"], row["defined"]["trade"]
    assert (c["fee_open"], d["fee_open"]) == (three, four)
    assert c["net_credit"] == round(210 - three, 2) and d["net_credit"] == round(190 - four, 2)
    assert c["max_loss"] == round(9290 + three, 2) and d["max_loss"] == round(310 + four, 2)
    assert c["kept_above"] == round(110 - three, 2) and d["kept_above"] == round(90 - four, 2)
    assert c["breakeven"] == round(95 - c["net_credit"] / 100, 4) and c["breakeven_high"] is None
    # The hold is the broker's, before the fee. A cash-secured put has no floor.
    assert c["hold"] == row["classic"]["cash_required"] and d["hold"] == pytest.approx(310)
    dn, cn = d["net_credit"], c["net_credit"]
    assert d["points"] == [[90.0, -d["max_loss"]], [95.0, dn], [107.0, dn], [108.0, d["kept_above"]]]
    assert c["points"] == [[76.0, round(cn - 1900, 2)], [95.0, cn], [107.0, cn], [108.0, c["kept_above"]]]
    # The gate and the cap read the figures before fees, as they always have.
    assert row["defined"]["max_loss"] == pytest.approx(310)
    assert 0 < row["short_put"]["prob_past"] < 0.5 and row["short_put"]["iv"] == 0.3


def test_a_credit_equal_to_the_width_loses_the_fee_above():
    row, _ = _build([_o(95, "P", 0.90, -0.25), _o(105, "C", 0.50, 0.25), _o(106, "C", 0.40, 0.2)])
    t = row["classic"]["trade"]
    assert t["kept_above"] == -t["fee_open"]
    assert t["breakeven_high"] == round(105 + t["net_credit"] / 100, 4) < 106


def test_no_upside_risk_gate():
    one_spread = [_o(95, "P", 0.89, -0.25), _o(105, "C", 0.50, 0.25), _o(106, "C", 0.40, 0.2)]
    row, why = _build(one_spread)  # 0.89 + 0.10 is a cent short of the 1.00 width
    assert row is None and why == "no call spread clears its width"
    one_spread[0] = _o(95, "P", 0.90, -0.25)
    row, _ = _build(one_spread)
    assert row is not None and row["classic"]["credit"] == pytest.approx(1.00)


def test_loss_cap_takes_the_widest_inside():
    row, _ = _build(_chain())
    # 85 would be $795 at risk, over the cap; 90 is $310, inside it.
    assert row["defined"]["put_long"] == 90.0
    assert row["defined"]["max_loss"] <= jadelizards.MAX_LOSS


def test_no_defined_form_when_no_wing_fits():
    chain = [o for o in _chain() if not (o["right"] == "P" and o["strike"] in (90.0, 93.0))]
    row, _ = _build(chain)
    assert row["classic"] is not None and row["defined"] is None


def test_half_day_builds_no_rows():
    doc = {
        "session": "2026-11-27",  # the day after Thanksgiving closes at 13:00
        "symbols": {
            "XYZ": {"spot": 100.0, "options": [], "cs": {"expiry": EXPIRY, "dte": DTE, "options": []}}
        },
    }
    built = incomelists.build_lists(doc)
    assert built["lists"][incomelists.JADE_LIZARDS] == []
    assert built["dropped"][incomelists.JADE_LIZARDS] == {"half-day session": 1}


def test_no_list_without_cs_block():
    doc = {"session": SESSION, "symbols": {"XYZ": {"spot": 100.0, "options": []}}}
    assert incomelists.JADE_LIZARDS not in incomelists.build_lists(doc)["lists"]
