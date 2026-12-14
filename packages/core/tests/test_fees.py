"""Tests for cherrypick.core.fees.

Part 1 pins the cost-model outputs (extracted verbatim from EarningsAgent's costs.py). Part 2 asserts
the IC open-fee schedule reproduces MEICAgent's hardcoded fee_estimate_fallback_per_contract constants.
"""

import math

import pytest

from cherrypick.core import fees

# A 2-leg spread, 3 contracts; leg spreads 0.10 and 0.06.
ORDER_2LEG = {"order": {"legs": [{}, {}]}}
LEG_QUOTES = [{"bid": 1.00, "ask": 1.10}, {"bid": 0.50, "ask": 0.56}]


def test_entry_costs_open_commission_pass_through_slippage():
    out = fees.apply_entry_costs(ORDER_2LEG, LEG_QUOTES, quantity=3, config={})
    # commission: 2 legs * min(3*1.00, 10) = 6.00 ; pass-through: 2*3*(0.10+0.04)=0.84
    # slippage: (0.10+0.06)*0.125*100*3 = 6.00 (cap 0.15*mid not binding on these liquid legs)
    assert out == {"commission": 6.00, "pass_through_fees": 0.84, "slippage": 6.00, "total_cost": 12.84}


def test_exit_costs_are_open_only_zero_commission():
    out = fees.apply_exit_costs(ORDER_2LEG, LEG_QUOTES, quantity=3, config={})
    assert out == {"commission": 0.00, "pass_through_fees": 0.84, "slippage": 6.00, "total_cost": 6.84}


def test_commission_cap_per_leg():
    # 15 contracts * $1 = $15/leg, capped at $10/leg -> 2 legs = $20.
    out = fees.apply_entry_costs(
        ORDER_2LEG, [{"bid": 0, "ask": 0}, {"bid": 0, "ask": 0}], quantity=15, config={}
    )
    assert out["commission"] == 20.00


def test_config_overrides_default_costs():
    out = fees.apply_entry_costs(
        ORDER_2LEG, LEG_QUOTES, quantity=3, config={"tastytrade_costs": {"slippage_frac_of_spread": 0.5}}
    )
    assert out["slippage"] == 24.00  # (0.10+0.06)*0.5*100*3, overriding the 0.125 default


def test_negative_spread_clamped_to_zero_slippage():
    crossed = [{"bid": 1.10, "ask": 1.00}, {"bid": 0.56, "ask": 0.50}]  # ask < bid
    out = fees.apply_entry_costs(ORDER_2LEG, crossed, quantity=1, config={})
    assert out["slippage"] == 0.00


def test_slippage_cap_bounds_junk_wing():
    # A deep-OTM wing quoted wide vs its value: 0.02 x 0.40 (mid 0.21, spread 0.38).
    # Uncapped: 0.38*0.125 = 0.0475/contract; cap: 0.15*0.21 = 0.0315 -> the cap binds.
    out = fees.apply_entry_costs(
        {"order": {"legs": [{}]}}, [{"bid": 0.02, "ask": 0.40}], quantity=1, config={}
    )
    assert out["slippage"] == 3.15  # 0.0315 * 100 * 1, not the uncapped 4.75


# --- Ratioed legs: costs are per contract, not per price level ----------------------------------
# A 1-2-1 broken-wing-butterfly shape: the x2 body is one price level but two contracts.
ORDER_BWB = {"order": {"legs": [{"quantity": 1}, {"quantity": 2}, {"quantity": 1}]}}
BWB_QUOTES = [{"bid": 1.00, "ask": 1.10}, {"bid": 2.00, "ask": 2.10}, {"bid": 0.50, "ask": 0.56}]


def test_ratioed_leg_charges_commission_per_contract():
    out = fees.apply_entry_costs(ORDER_BWB, BWB_QUOTES, quantity=1, config={})
    # 4 contracts (1+2+1) * $1, not 3 price levels * $1.
    assert out["commission"] == 4.00
    # pass-through: 4 * (0.10+0.04) = 0.56, not 3 * 0.14 = 0.42.
    assert out["pass_through_fees"] == 0.56


def test_ratioed_leg_pays_slippage_per_contract():
    out = fees.apply_entry_costs(ORDER_BWB, BWB_QUOTES, quantity=1, config={})
    # spreads 0.10 / 0.10 / 0.06; the body's haircut counts twice:
    # (0.10*1 + 0.10*2 + 0.06*1) * 0.125 * 100 = 4.50 (cap not binding on these legs).
    assert out["slippage"] == 4.50


def test_ratioed_leg_scales_with_position_quantity():
    q1 = fees.apply_entry_costs(ORDER_BWB, BWB_QUOTES, quantity=1, config={})
    q3 = fees.apply_entry_costs(ORDER_BWB, BWB_QUOTES, quantity=3, config={})
    # Everything below the per-leg commission cap is linear in quantity.
    assert q3["pass_through_fees"] == pytest.approx(q1["pass_through_fees"] * 3, abs=0.01)
    assert q3["slippage"] == pytest.approx(q1["slippage"] * 3, abs=0.01)
    assert q3["commission"] == pytest.approx(q1["commission"] * 3, abs=0.01)


def test_commission_cap_applies_per_price_level_with_ratioed_body():
    # 8 position contracts: wings 8 each ($8 < cap), body 16 -> capped at $10/leg.
    out = fees.apply_entry_costs(ORDER_BWB, [{"bid": 0, "ask": 0}] * 3, quantity=8, config={})
    assert out["commission"] == 8.00 + 10.00 + 8.00


def test_flat_legs_unchanged_by_quantity_awareness():
    # Legs without a quantity field behave exactly as before the ratio fix.
    out = fees.apply_entry_costs(ORDER_2LEG, LEG_QUOTES, quantity=3, config={})
    assert out == {"commission": 6.00, "pass_through_fees": 0.84, "slippage": 6.00, "total_cost": 12.84}


# --- Part 2: IC open-fee schedule reproduces MEIC's constants -----------------------------------
@pytest.mark.parametrize(
    "symbol,expected",
    [
        ("SPX", 6.89),
        ("XSP", 4.49),
        ("NDX", 5.49),
        ("RUT", 5.21),
        ("AAPL", 4.49),  # AAPL -> DEFAULT
    ],
)
def test_ic_open_fee_matches_meic_constants(symbol, expected):
    assert fees.ic_open_fee(symbol) == expected


def test_ic_open_fee_scales_with_quantity():
    # Quantity 2 SPX IC: 4 legs * 2 * 1.72 + 2 sells * 2 * 0.00329 = 13.76 + 0.01316 -> 13.77.
    assert fees.ic_open_fee("SPX", quantity=2) == 13.77


def test_ic_open_fee_ndigits_preserves_subcent_precision():
    # MEIC's paper engine keeps 4dp; 2dp rounding would otherwise break fee linearity (x2).
    assert fees.ic_open_fee("SPX", 1, ndigits=4) == 6.8866
    assert fees.ic_open_fee("SPX", 2, ndigits=4) == fees.ic_open_fee("SPX", 1, ndigits=4) * 2


def test_ic_close_fee_excludes_open_commission():
    # Close = open minus the $1/contract commission on all 4 legs.
    assert fees.ic_close_fee("SPX", 1) == pytest.approx(fees.ic_open_fee("SPX", 1) - 1.00 * 4, abs=0.01)


def test_ic_close_fee_one_side_is_half_the_legs():
    full = fees.ic_close_fee("SPX", 1, legs=4, sell_legs=2)
    side = fees.ic_close_fee("SPX", 1, legs=2, sell_legs=1)
    assert side < full
    assert side == pytest.approx(full / 2, abs=0.01)


def test_ic_close_fee_default_symbol_has_no_index_exchange_fee():
    assert fees.ic_close_fee("AAPL") == fees.ic_close_fee("XSP")  # both 0.0 exchange fee


def test_ic_expire_fee_is_zero_with_no_itm_legs():
    assert fees.ic_expire_fee() == 0.0
    assert fees.ic_expire_fee(0) == 0.0


def test_ic_expire_fee_charges_five_dollars_per_settlement_event():
    """Per DISTINCT ITM symbol, not per contract. Corrected 2026-07-31 against real tastytrade
    transactions: a 2-contract XSP put leg was charged $5.00, not $10.00 (see the evidence in
    fees/__init__.py). Callers pass a count of settling SYMBOLS -- so a butterfly whose doubled
    centre finishes ITM contributes 1 here, not 2."""
    assert fees.ic_expire_fee(1) == 5.00
    assert fees.ic_expire_fee(3) == 15.00


# --------------------------------------------------------------------------- the share side
def test_a_buy_pays_the_clearing_fee_alone():
    """No commission, so a buy costs tastytrade's $0.0008 a share clearing fee, rounded up to a
    tenth of a cent: 3 shares are $0.0024, charged $0.003."""
    assert fees.stock_trade_fee(100, 40.00, side="buy", ndigits=4) == 0.08
    assert fees.stock_trade_fee(3, 400.00, side="buy", ndigits=4) == 0.003


def test_a_sell_adds_the_sec_fee_and_the_taf_each_rounded_up():
    """100 shares at $40: clearing $0.08; SEC $4,000 x $20.60/M = $0.0824, up to $0.09; TAF
    100 x $0.000195 = $0.0195, up to $0.020. 3 shares at $400: $0.003 + $0.03 + $0.001."""
    assert fees.stock_trade_fee(100, 40.00, side="sell", ndigits=4) == 0.19
    assert fees.stock_trade_fee(3, 400.00, side="sell", ndigits=4) == 0.034


def test_the_equity_taf_is_per_share_and_capped():
    """An order of magnitude below the per-CONTRACT option TAF — mixing the two would overstate a
    share disposal by ~20x."""
    assert fees.EQUITY_TAF_PER_SHARE_SOLD < fees.TAF_PER_SELL_CONTRACT
    n = 10_000_000
    huge = fees.stock_trade_fee(n, 1.00, side="sell", ndigits=4)
    sec = math.ceil(round(n * fees.SEC_FEE_PER_DOLLAR_SOLD / 0.01, 9)) * 0.01
    assert huge == round(n * fees.CLEARING_FEE_PER_SHARE + sec + fees.EQUITY_TAF_CAP_PER_TRADE, 4)


def test_a_zero_or_negative_fill_is_free_rather_than_an_error():
    assert fees.stock_trade_fee(0, 774.50, side="sell") == 0.0
    assert fees.stock_trade_fee(100, 0.0, side="sell") == 0.0
    assert fees.stock_trade_fee(100, 774.50, side="hold") == 0.0


def test_an_assignment_round_trip_charges_the_event_once_and_each_share_fill_it_pays():
    """The $5 is the same per-EVENT charge cash settlement pays. A delivered long sells at disposal;
    a delivered short sold at assignment and buys back, and that buy-back is an ordinary stock buy
    that carries the clearing fee."""
    long_side = fees.assignment_round_trip_fee(100, 770.0, 774.5, direction="long")
    short_side = fees.assignment_round_trip_fee(100, 770.0, 774.5, direction="short")
    assert long_side == round(
        fees.ASSIGNMENT_FEE_PER_SETTLEMENT + fees.stock_trade_fee(100, 774.5, side="sell", ndigits=4), 2
    )
    sell = fees.stock_trade_fee(100, 770.0, side="sell", ndigits=4)
    buy_back = fees.stock_trade_fee(100, 774.5, side="buy", ndigits=4)
    assert buy_back == round(100 * fees.CLEARING_FEE_PER_SHARE, 4)  # the clearing fee, nothing else
    assert short_side == round(fees.ASSIGNMENT_FEE_PER_SETTLEMENT + sell + buy_back, 2)


def test_an_etf_pays_no_index_exchange_fee():
    """SPY is not on the broad-based index schedule, so the option side of the move to it is
    already correct — `ic_open_fee` falls through to the plain equity/ETF stack."""
    assert fees.ic_open_fee("SPY") == fees.ic_open_fee("__unlisted__")
    assert fees.ic_open_fee("SPY") < fees.ic_open_fee("SPX")


def test_spread_book_slippage_is_the_suite_model_in_dollars():
    """12.5% of each leg's spread, capped at 15% of its mid, x quantity x 100, to the cent. A leg quoted
    1.00/1.40: 0.05 of spread, cap 0.18 -- 0.05. A junk wing 0.00/0.40: 0.05 of spread, cap 0.03 -- 0.03.
    At quantity 2: (0.05 + 0.03) x 2 x 100 = 16.00."""
    from cherrypick.core import fees

    assert fees.slippage_dollars([{"bid": 1.00, "ask": 1.40}, {"bid": 0.00, "ask": 0.40}], 2, {}) == 16.00


def test_spread_book_costs_tolerate_a_missing_quote_and_a_null_override():
    """The spread books read a missing bid as 0 and `tastytrade_costs: null` as no override; the older
    private helper would have raised on either. 0.00/0.40 with a None bid is the junk wing above: 3.00."""
    from cherrypick.core import fees

    assert fees.slippage_dollars([{"bid": None, "ask": 0.40}], 1, {"tastytrade_costs": None}) == 3.00
    cost = fees.spread_entry_cost("SPY", [{"bid": 1.00, "ask": 1.40}, {"ask": 0.40}], 1, {})
    assert cost["slippage"] == 8.00 and cost["total"] == round(cost["fee"] + 8.00, 2)


def test_leg_pnl_is_sold_entry_minus_close_bought_close_minus_entry():
    from cherrypick.core.settlement import leg_pnl

    assert leg_pnl({"action": "Sell to Open", "entry_mid": 2.5, "close_value": 0.4}) == 2.1
    assert leg_pnl({"action": "Buy to Open", "entry_mid": 2.5, "close_value": 0.4}) == -2.1
    assert leg_pnl({"action": "Sell to Open", "entry_mid": 2.5, "close_value": None}) is None


# --------------------------------------------------------------------------- whole IC row (#1858)
_IC = {"symbol": "SPX", "quantity": 2, "put_strike": 5900.0, "call_strike": 6100.0, "wing_width": 10.0}


def _end(status, t="2026-12-01 15:00:00"):
    return {"status": status, "exit_time": None if status == "expired" else t}


def test_an_ic_held_to_expiry_out_of_the_money_pays_the_open_fee_only():
    row = {**_IC, "settle_underlying": 6000.0}
    fee = fees.ic_row_fee(row, {"put": _end("expired"), "call": _end("expired")})
    assert fee == pytest.approx(fees.ic_open_fee("SPX", 2, ndigits=4))


def test_both_sides_closed_together_are_one_full_ic_close():
    legs = {"put": _end("force_closed"), "call": _end("force_closed")}
    want = fees.ic_open_fee("SPX", 2, ndigits=4) + fees.ic_close_fee("SPX", 2, ndigits=4)
    assert fees.ic_row_fee(_IC, legs) == pytest.approx(want)


def test_a_stopped_side_and_an_itm_settlement_each_pay_their_own_charge():
    # The put stopped intraday; the call is held and settles between its short and long strikes:
    # one ITM symbol, one settlement charge.
    row = {**_IC, "settle_underlying": 6105.0}
    legs = {"put": _end("stopped"), "call": _end("expired")}
    want = (
        fees.ic_open_fee("SPX", 2, ndigits=4)
        + fees.ic_close_fee("SPX", 2, legs=2, sell_legs=1, ndigits=4)
        + fees.ASSIGNMENT_FEE_PER_SETTLEMENT
    )
    assert fees.ic_row_fee(row, legs) == pytest.approx(want)


def test_sides_stopped_at_different_times_are_two_one_side_closes():
    legs = {"put": _end("stopped", "2026-12-01 11:00:00"), "call": _end("stopped", "2026-12-01 14:00:00")}
    want = fees.ic_open_fee("SPX", 2, ndigits=4) + 2 * fees.ic_close_fee(
        "SPX", 2, legs=2, sell_legs=1, ndigits=4
    )
    assert fees.ic_row_fee(_IC, legs) == pytest.approx(want)


@pytest.mark.parametrize(
    "row, legs",
    [
        ({**_IC, "symbol": None}, {"put": _end("stopped"), "call": _end("stopped")}),
        (_IC, {"put": _end("stopped")}),
        (_IC, {"put": _end("expired"), "call": _end("expired")}),  # no settlement price
    ],
)
def test_a_row_that_cannot_be_priced_is_none_never_zero(row, legs):
    assert fees.ic_row_fee(row, legs) is None
