"""Alpaca's published schedule, worked by hand."""

from __future__ import annotations

import ast
import inspect

import pytest

from cherrypick.core.alpaca import fees


def _fill(symbol, action, price, quantity=1):
    return {"symbol": symbol, "action": action, "quantity": str(quantity), "fill_price": str(price)}


CONDOR = [
    _fill("SPXW  260708P05830000", "Sell to Open", 1.20),
    _fill("SPXW  260708P05820000", "Buy to Open", 0.60),
    _fill("SPXW  260708C05980000", "Sell to Open", 0.90),
    _fill("SPXW  260708C05990000", "Buy to Open", 0.45),
]


def test_a_condor_at_both_premium_tiers():
    # sold 210.00 of premium: 210 x 0.0000206 = 0.0043; CAT 400 shares = 0.0012
    assert fees.day_fees(CONDOR) == {
        "commission": 2.00,
        "exchange": 2.09,  # one leg at a dollar or more
        "orf": 0.06,
        "occ": 0.10,
        "cat": 0.01,
        "sec": 0.01,
        "total": 4.27,
    }


def test_the_sec_fee_is_on_sales_alone():
    bought = fees.day_fees([_fill("SOXL", "Buy", 100, 1000)])
    sold = fees.day_fees([_fill("SOXL", "Sell", 100, 1000)])
    assert (bought["sec"], sold["sec"]) == (0.0, 2.06)
    assert bought["total"] == 0.01  # CAT, 0.003, up to the cent


def test_each_kind_is_rounded_once_over_the_day():
    one = fees.day_fees([CONDOR[1]])
    assert one["orf"] == 0.02 and fees.day_fees([CONDOR[1]] * 2)["orf"] == 0.03


@pytest.mark.parametrize(
    ("root", "price", "quantity", "exchange"),
    [
        ("SPXW", 0.99, 1, 0.50),
        ("SPXW", 1.00, 1, 0.59),
        ("SPX", 1.00, 1, 0.66),
        ("XSP", 1.00, 9, 0.0),
        ("XSP", 1.00, 10, 0.70),
        ("VIX", 0.10, 1, 0.10),
        ("VIXW", 2.00, 1, 0.45),
    ],
)
def test_the_exchange_fee_by_root(root, price, quantity, exchange):
    out = fees.day_fees([_fill(f"{root:<6}260708C00050000", "Buy to Open", price, quantity)])
    assert out["exchange"] == exchange and out["commission"] == 0.5 * quantity


def test_an_equity_option_has_no_commission():
    out = fees.day_fees([_fill("SPY   260708C00600000", "Buy to Open", 1.0)])
    assert out["commission"] == 0 and out["exchange"] == 0 and out["total"] == 0.06


def test_a_revised_rate_can_come_from_config():
    rates = fees.schedule({"_note": "x", "occ_per_contract": 0.05})
    assert fees.day_fees(CONDOR, rates=rates)["occ"] == 0.20
    rates = fees.schedule({"index_exchange_per_contract": {"XSP": {"quantity": [[0, 0.1]]}}})
    assert fees.day_fees(CONDOR, rates=rates)["exchange"] == 2.09
    with pytest.raises(ValueError, match="occ_fee"):
        fees.schedule({"occ_fee": 1})


def test_it_is_not_tastytrades_schedule():
    names = [n.module for n in ast.walk(ast.parse(inspect.getsource(fees))) if isinstance(n, ast.ImportFrom)]
    assert not [n for n in names if n and n.startswith("cherrypick.core.fees")]
