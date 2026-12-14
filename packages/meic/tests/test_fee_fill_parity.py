"""Core's whole-row IC fee (`core.fees.ic_row_fee`, which fills a row with no recorded fee) books
what the paper engine charges for the same endings (#1858)."""

import pytest
from cherrypick.core import fees as core_fees

from cherrypick.meic import paper

ROW = {"symbol": "SPX", "quantity": 3, "put_strike": 5900.0, "call_strike": 6100.0, "wing_width": 10.0}
T = "2026-12-01 15:00:00"


def test_meic_settlement_strikes_is_cores():
    assert paper.settlement_itm_strikes is core_fees.settlement_itm_strikes


def test_both_expired_out_of_the_money():
    legs = {"put": {"status": "expired"}, "call": {"status": "expired"}}
    row = {**ROW, "settle_underlying": 6000.0}
    assert core_fees.ic_row_fee(row, legs) == pytest.approx(paper.open_fees("SPX", 3) + paper.expire_fees(0))


def test_one_side_stopped_the_other_settles_in_the_money():
    row = {**ROW, "settle_underlying": 6115.0}  # both call strikes ITM
    legs = {"put": {"status": "stopped", "exit_time": T}, "call": {"status": "expired"}}
    itm = paper.settlement_itm_strikes(5900.0, 6100.0, 10.0, 6115.0, put_open=False, call_open=True)
    assert itm == 2
    engine = paper.open_fees("SPX", 3) + paper.close_fees_one_side("SPX", 3) + paper.expire_fees(itm)
    assert core_fees.ic_row_fee(row, legs) == pytest.approx(engine)


def test_stop_both_is_a_full_ic_close():
    legs = {"put": {"status": "stopped", "exit_time": T}, "call": {"status": "stopped", "exit_time": T}}
    engine = paper.open_fees("SPX", 3) + paper.close_fees_full_ic("SPX", 3)
    assert core_fees.ic_row_fee(ROW, legs) == pytest.approx(engine)
