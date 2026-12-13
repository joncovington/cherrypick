"""The jade lizard's shared pick and figures (cherrypick.core.jadelizard): the cash-secured form's
hold is the put's cash net of the credit plus the call width, as the broker holds it in an IRA
(dry run 2026-12-13: SMCI 19P 32/33C at 1.08 held $1,892)."""

from __future__ import annotations

import pytest

from cherrypick.core import jadelizard


def _o(strike, right, price):
    return {
        "strike": float(strike),
        "right": right,
        "option": f"X{right}{strike}",
        "bid": price,
        "ask": price,
    }


def test_cash_secured_hold_adds_the_call_width():
    put = _o(19, "P", 0.98)
    calls = [_o(32, "C", 0.30), _o(33, "C", 0.20)]
    f = jadelizard.best_call(put, None, calls, None)
    assert f["credit"] == pytest.approx(1.08)
    assert f["max_loss"] == pytest.approx((19 - 1.08) * 100)
    assert f["cash_required"] == pytest.approx((19 - 1.08 + 1) * 100)  # $1,892


def test_put_spread_form_holds_its_max_loss():
    put, wing = _o(19, "P", 0.98), _o(15, "P", 0.10)
    calls = [_o(24, "C", 0.30), _o(25, "C", 0.16)]
    f = jadelizard.best_call(put, wing, calls, None)
    assert f["cash_required"] is None
    assert f["max_loss"] == pytest.approx((4 - f["credit"]) * 100)
