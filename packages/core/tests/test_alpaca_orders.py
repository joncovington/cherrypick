"""Alpaca's orders in the suite's terms, both ways, and what its adapter does that the shared one does not."""

from __future__ import annotations

import pytest
from broker_harness import SPX_LEGS, AlpacaHarness, condor_spec

from cherrypick.core import alpaca, execution
from cherrypick.core.alpaca import orders


@pytest.fixture(autouse=True)
def _fresh_loop():
    execution.Broker._shared_loop = None
    yield
    if execution.Broker._shared_loop is not None:
        execution.Broker._shared_loop.close()
    execution.Broker._shared_loop = None


@pytest.fixture
def venue(monkeypatch):
    return AlpacaHarness(monkeypatch)


def _leg(symbol, action, quantity=1, kind="Equity Option"):
    return {"instrument_type": kind, "symbol": symbol, "action": action, "quantity": quantity}


# --------------------------------------------------------------------------- spec -> order
def test_spec_translation():
    entry = orders.payload(condor_spec(external_identifier="meic-1"))
    assert entry == {
        "type": "limit",
        "time_in_force": "day",
        "client_order_id": "meic-1",
        "order_class": "mleg",
        "qty": "1",
        "limit_price": "-1.05",  # a credit
        "legs": [
            {
                "symbol": "SPXW260708P05830000",
                "ratio_qty": "1",
                "side": "sell",
                "position_intent": "sell_to_open",
            },
            {
                "symbol": "SPXW260708P05820000",
                "ratio_qty": "1",
                "side": "buy",
                "position_intent": "buy_to_open",
            },
            {
                "symbol": "SPXW260708C05980000",
                "ratio_qty": "1",
                "side": "sell",
                "position_intent": "sell_to_open",
            },
            {
                "symbol": "SPXW260708C05990000",
                "ratio_qty": "1",
                "side": "buy",
                "position_intent": "buy_to_open",
            },
        ],
    }
    close = orders.payload(
        condor_spec(
            price=2.1,
            price_effect="debit",
            legs=[_leg(SPX_LEGS[0][0], "buy to close", 2), _leg(SPX_LEGS[1][0], "sell to close", 2)],
        )
    )
    assert (close["qty"], close["limit_price"]) == ("2", "2.1")
    assert [(x["ratio_qty"], x["position_intent"]) for x in close["legs"]] == [
        ("1", "buy_to_close"),
        ("1", "sell_to_close"),
    ]


@pytest.mark.parametrize(
    "over",
    [
        {"order_type": "Stop Limit", "stop_trigger": 2.0},
        {"order_type": "Market"},
        {"time_in_force": "Ext"},
        {"external_identifier": "x" * 129},
        {"price": None},
        {"price": 0},
        {"price": float("nan")},
        {"price_effect": None},
        {"legs": []},
        {"legs": [_leg(SPX_LEGS[0][0], "sell to open")] * 2},
        {"legs": [_leg(SPX_LEGS[0][0], "sell to open", 0.5), _leg(SPX_LEGS[1][0], "buy to open")]},
        {"legs": [_leg("SPY", "buy to open", kind="Equity"), _leg(SPX_LEGS[1][0], "buy to open")]},
        {"legs": [_leg("SPY", "sell to open", kind="Equity")]},
        {"legs": [_leg("SPX", "buy to open"), _leg(SPX_LEGS[1][0], "buy to open")]},
    ],
)
def test_a_spec_alpaca_cannot_take_is_refused_not_altered(venue, over):
    out = venue.adapter().place(condor_spec(**over), live=True)
    assert out["ok"] is False and out["error"].startswith("SpecRefused")
    assert venue.requests == []


def test_a_single_leg_carries_no_multi_leg_fields():
    share = orders.payload(condor_spec(legs=[_leg("SOXL", "buy to open", 3, "Equity")]))
    assert (share["symbol"], share["qty"], share["side"], share["limit_price"]) == (
        "SOXL",
        "3",
        "buy",
        "1.05",
    )
    assert "order_class" not in share and "position_intent" not in share


@pytest.mark.parametrize(
    ("tif", "sent", "extended"),
    [("Day", "day", None), ("GTC", "gtc", None), ("Ext", "day", True), ("GTC Ext", "gtc", True)],
)
def test_shares_may_trade_extended_hours(tif, sent, extended):
    legs = [_leg("SOXL", "sell to close", 3, "Equity")]
    order = orders.payload(condor_spec(time_in_force=tif, legs=legs))
    assert (order["time_in_force"], order.get("extended_hours")) == (sent, extended)


@pytest.mark.parametrize("tif", ["Ext", "GTC Ext"])
def test_an_option_never_trades_extended_hours(tif):
    with pytest.raises(orders.SpecRefused, match="extended hours"):
        orders.payload(condor_spec(time_in_force=tif))
    with pytest.raises(orders.SpecRefused, match="extended hours"):
        orders.payload(condor_spec(time_in_force=tif, legs=[_leg(SPX_LEGS[0][0], "buy to open")]))


@pytest.mark.parametrize(
    ("multiplier", "funds"),
    [
        ("4", {"margin_or_cash": "Margin"}),
        ("2", {"margin_or_cash": "Margin"}),
        ("1", {"margin_or_cash": "Cash"}),
        (None, None),
        ("8", None),
    ],
)
def test_the_kind_of_account_decides_whether_settled_cash_limits_a_buy(venue, multiplier, funds):
    """A cash account gives no settled figure, so `settled_cash` still lets nothing be bought in one."""
    from cherrypick.core.live.cash import settled_cash

    venue.account["multiplier"] = multiplier
    read = venue.adapter().cash_funds()
    assert read == funds
    verdict = settled_cash(read, 0.0)
    margin = bool(funds) and funds["margin_or_cash"] == "Margin"
    assert verdict["readable"] is margin and verdict["limit"] == (None if margin else 0.0)


def test_a_dry_run_sends_nothing(venue):
    out = venue.adapter().place(condor_spec(), live=False)
    assert out["ok"] is True and out["dry_run"] is True and out["validated"] is False
    assert out["response"]["request"]["order_class"] == "mleg"
    assert venue.requests == []


# --------------------------------------------------------------------------- order -> row
@pytest.mark.parametrize(
    ("theirs", "state"),
    [
        ("canceled", "cancelled"),
        ("expired", "expired"),
        ("rejected", "rejected"),
        ("replaced", "cancelled"),
        *[
            (s, "working")
            for s in (
                "new",
                "accepted",
                "pending_new",
                "partially_filled",
                "pending_cancel",
                "pending_replace",
                "done_for_day",
                "stopped",
                "suspended",
                "held",
                "calculated",
                "a status added later",
            )
        ],
    ],
)
def test_statuses(theirs, state):
    row = orders.row({"id": "x", "status": theirs, "qty": "1", "filled_qty": "0", "symbol": "SPY"})
    assert execution.fill_state(row) == (state, None)
    assert row["terminal"] is (state != "working") and row["partial"] is False


def _filled(status, parent, legs):
    return {
        "id": "x",
        "status": status,
        "order_class": "mleg",
        "qty": "2",
        "filled_qty": parent,
        "limit_price": "-1.05",
        "filled_avg_price": "-1.10",
        "legs": [
            {
                "symbol": s.replace(" ", ""),
                "position_intent": a.replace(" ", "_"),
                "qty": "2",
                "filled_qty": q,
                "filled_avg_price": "1.0",
            }
            for (s, a), q in zip(SPX_LEGS, legs, strict=True)
        ],
    }


@pytest.mark.parametrize(
    "order",
    [
        _filled("canceled", "1", ["1", "1", "1", "1"]),
        _filled("expired", "0", ["2", "0", "0", "0"]),
        _filled("filled", "2", ["2", "2", "2", "0"]),
        _filled("filled", "1", ["2", "2", "2", "2"]),
        {**_filled("filled", "2", ["2"] * 4), "legs": None},
    ],
)
def test_a_partial_fill_is_never_a_fill_or_a_miss(order):
    row = orders.row(order)
    assert row["partial"] is True and row["terminal"] is True and row["filled"] is False
    assert row["status"] not in execution.TERMINAL_UNFILLED
    assert execution.fill_state(row) == ("working", None)
    itemised = [leg for leg in order["legs"] or [] if leg["filled_qty"] != "0"]
    if itemised:
        assert [f["quantity"] for f in row["fills"]] == [leg["filled_qty"] for leg in itemised]


def test_a_whole_fill_is_at_what_it_filled_for():
    row = orders.row(_filled("filled", "2", ["2"] * 4))
    assert execution.fill_state(row) == ("filled", 1.10) and row["partial"] is False
    assert row["fills"][0]["symbol"] == SPX_LEGS[0][0] and row["fills"][0]["action"] == "Sell to Open"
    assert row["underlying_symbol"] == "SPX"


# --------------------------------------------------------------------------- the submit
@pytest.mark.parametrize("case", ["recovered", "absent", "unreadable"])
def test_uncertain_submit(venue, tmp_path, case):
    hold = tmp_path / "held.json"
    venue.submit_raises = "before" if case == "absent" else "after"
    venue.reads_fail = case == "unreadable"
    out = venue.adapter(hold_path=hold).place(condor_spec(external_identifier="meic-1"), live=True)
    if case == "recovered":
        assert out["ok"] is True and out["order_id"] == venue.submitted[0]
    elif case == "absent":
        assert out["ok"] is False and "uncertain" not in out and not hold.exists()
    else:
        assert out["uncertain"] is True and execution.read_hold(hold)["unresolved"] == ["meic-1"]
        venue.submit_raises, venue.reads_fail = None, False
        later = venue.adapter(hold_path=hold)
        assert later.place(condor_spec(), live=True)["unrecorded"] == {"meic-1": venue.submitted[0]}
        assert later.acknowledge("meic-1") and later.place(condor_spec(), live=True)["ok"] is True
    lookups = [r for r in venue.requests if r[1] == "/v2/orders:by_client_order_id"]
    assert lookups and lookups[0][2] == {"client_order_id": "meic-1"}


def test_a_404_that_is_not_order_not_found_is_not_an_absence(venue, monkeypatch):
    monkeypatch.setattr(venue, "_missing", lambda _name: (404, {"message": "Not Found"}))
    venue.submit_raises = "before"
    out = venue.adapter().place(condor_spec(), live=True)
    assert out["ok"] is False and out["uncertain"] is True


def test_a_refusal_is_an_answer_not_an_uncertain_submit(venue, tmp_path):
    venue.submit_answer = (403, {"code": 40310000, "message": "insufficient options buying power"})
    adapter = venue.adapter(hold_path=tmp_path / "held.json")
    out = adapter.place(condor_spec(), live=True)
    assert out["ok"] is False and "uncertain" not in out
    assert "insufficient options buying power" in out["problems"][0]
    assert execution.read_broker_health(tmp_path / execution.HEALTH_FILENAME)["failures"] == 0


def test_a_refused_duplicate_identifier_is_read_back(venue):
    adapter = venue.adapter()
    first = adapter.place(condor_spec(external_identifier="meic-1"), live=True)
    venue.submit_answer = (422, {"code": 40010001, "message": "client_order_id must be unique"})
    again = adapter.place(condor_spec(external_identifier="meic-1"), live=True)
    assert again["recovered"] is True and again["order_id"] == first["order_id"]


def test_a_full_order_page_is_not_read_as_the_whole_list(venue, monkeypatch):
    monkeypatch.setattr("cherrypick.core.alpaca.seam.ORDER_PAGE", 1)
    adapter = venue.adapter()
    adapter.place(condor_spec(), live=True)
    with pytest.raises(alpaca.client.AlpacaError):
        adapter.working_orders()


def test_an_order_is_never_replaced(venue):
    assert venue.adapter().replace("x", condor_spec(), live=True)["ok"] is False
    assert venue.requests == []


@pytest.mark.parametrize("missing", ["status", "account_blocked", "trading_blocked"])
def test_a_restriction_that_is_not_there_is_not_read_as_none(venue, monkeypatch, missing):
    adapter = venue.adapter()
    adapter.positions()
    answer = venue._answer

    def without(method, path, params, sent):
        status, body = answer(method, path, params, sent)
        return status, {k: v for k, v in body.items() if k != missing}

    monkeypatch.setattr(venue, "_answer", without)
    with pytest.raises(KeyError):
        adapter.trading_status()


# --------------------------------------------------------------------------- the data side
def test_the_data_side_cannot_place(venue):
    def dead():
        raise ConnectionError("no login")

    data = alpaca.MarketData(dead)
    for name in ("place", "cancel", "replace"):
        assert not hasattr(data, name)
    empty = {"options": {}, "indices": {}}
    assert data.rest_quotes(options=["SPXW  260708P05830000"]) == empty
    assert venue.adapter(market_data=data).rest_quotes(indices=["SPX"]) == empty
    assert venue.adapter().rest_quotes(indices=["SPX"]) == empty


def test_market_data_runs_on_the_one_loop_and_is_not_contact_with_alpaca(venue, tmp_path):
    adapter = venue.adapter(market_data=alpaca.MarketData(object), hold_path=tmp_path / "held.json")
    adapter.positions()
    loop = execution.Broker._shared_loop

    async def fails():
        raise ConnectionError("tastytrade is down")

    with pytest.raises(ConnectionError):
        adapter.run(fails(), _counts_as_contact=False)
    assert "_shared_loop" not in vars(alpaca.AlpacaBroker) and execution.Broker._shared_loop is loop
    health = execution.read_broker_health(tmp_path / execution.HEALTH_FILENAME)
    assert not health.get("failing_since")
