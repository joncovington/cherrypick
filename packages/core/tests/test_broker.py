"""Tests for cherrypick.core.broker using a fake Account class + fake option objects.

No tastytrade, no network: the account class is injected and options are hand-built. Async is driven
via asyncio.run() so no pytest-asyncio plugin is required.
"""

import asyncio
import re
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import anyio
import pytest

from cherrypick.core import broker


def _run(coro):
    return asyncio.run(coro)


class FakeAccount:
    def __init__(self, number, nickname=None, type_name=None):
        self.account_number = number
        self.nickname = nickname
        self.account_type_name = type_name


def make_account_cls(accounts, by_number=None):
    """Build a stand-in for tastytrade.account.Account: get(session)->list, get(session, n)->one."""
    by_number = by_number or {}
    calls = {"list": 0, "by_number": []}

    class _Acct:
        @classmethod
        async def get(cls, session, number=None):
            if number is not None:
                calls["by_number"].append(number)
                return by_number[number]
            calls["list"] += 1
            return list(accounts)

    return _Acct, calls


class FakeOption:
    def __init__(self, strike):
        self.strike_price = strike


# --------------------------------------------------------------------------- resolve_account
def test_resolve_account_explicit_number_takes_precedence():
    a1, a2 = FakeAccount("A1"), FakeAccount("A2")
    cls, calls = make_account_cls([a1], by_number={"A2": a2})
    got = _run(broker.resolve_account("sess", account_number="A2", default_number="A1", account_cls=cls))
    assert got is a2
    assert calls["by_number"] == ["A2"]  # explicit beats default; no list fetch
    assert calls["list"] == 0


def test_resolve_account_falls_back_to_default_number():
    a2 = FakeAccount("A2")
    cls, calls = make_account_cls([], by_number={"A2": a2})
    got = _run(broker.resolve_account("sess", default_number="A2", account_cls=cls))
    assert got is a2
    assert calls["by_number"] == ["A2"]


def test_resolve_account_uses_first_when_no_number():
    first, second = FakeAccount("A1"), FakeAccount("A2")
    cls, _ = make_account_cls([first, second])
    got = _run(broker.resolve_account("sess", account_cls=cls))
    assert got is first


def test_resolve_account_raises_when_no_accounts():
    cls, _ = make_account_cls([])
    with pytest.raises(RuntimeError, match="No accounts found"):
        _run(broker.resolve_account("sess", account_cls=cls))


# --------------------------------------------------------------------------- list_accounts / count
def test_list_accounts_serializes_fields():
    accounts = [FakeAccount("A1", nickname="main", type_name="Margin"), FakeAccount("A2")]
    cls, _ = make_account_cls(accounts)
    out = _run(broker.list_accounts("sess", account_cls=cls))
    assert out == [
        {"account_number": "A1", "nickname": "main", "account_type": "Margin"},
        {"account_number": "A2", "nickname": None, "account_type": None},
    ]


def test_account_count():
    cls, _ = make_account_cls([FakeAccount("A1"), FakeAccount("A2"), FakeAccount("A3")])
    assert _run(broker.account_count("sess", account_cls=cls)) == 3


# --------------------------------------------------------------------------- option-chain helpers
def test_strike_of_valid_and_invalid():
    assert broker.strike_of(FakeOption(430)) == 430.0
    assert broker.strike_of(FakeOption(None)) is None
    assert broker.strike_of(FakeOption("nope")) is None


def test_nearest_expiration_picks_closest_to_target():
    today = date.today()
    exps = [today + timedelta(days=d) for d in (1, 7, 30, 60)]
    assert broker.nearest_expiration(exps, target_days=0) == exps[0]
    assert broker.nearest_expiration(exps, target_days=28) == exps[2]


def test_atm_window_keeps_strikes_around_center():
    opts = [FakeOption(s) for s in (90, 95, 100, 105, 110)]
    kept = broker.atm_window(opts, strike_count=1, around_price=100)
    assert sorted(broker.strike_of(o) for o in kept) == [95.0, 100.0, 105.0]


def test_atm_window_defaults_to_median_strike():
    opts = [FakeOption(s) for s in (90, 95, 100, 105, 110)]
    kept = broker.atm_window(opts, strike_count=0)  # just the ATM (median) strike
    assert [broker.strike_of(o) for o in kept] == [100.0]


def _chain(root, underlying, kind):
    return SimpleNamespace(root_symbol=root, underlying_symbol=underlying, option_chain_type=kind)


def test_a_share_class_keeps_its_standard_chain_under_a_root_without_the_slash():
    """The broker's reply for BRK/B, probed 2026-10-27: root BRKB, type Standard, 100 shares. The old
    root-equals-symbol test dropped it, so BRK.B never had a chain (or a liquidity verdict)."""
    brkb = _chain("BRKB", "BRK/B", "Standard")
    assert broker.standard_chains([brkb], "BRK.B") == [brkb]
    assert broker.standard_chains(brkb, "BRK/B") == [brkb]  # a single reply, not a list


def test_an_adjusted_deliverables_chain_is_left_out():
    """LEN's reply, probed the same day: LEN (Standard) and LEN1 (type '1', an adjusted deliverable)."""
    len_, len1 = _chain("LEN", "LEN", "Standard"), _chain("LEN1", "LEN", "1")
    assert broker.standard_chains([len1, len_], "LEN") == [len_]
    assert broker.standard_chains([_chain("XYZ", "OTHER", "Standard")], "XYZ") == []


def test_a_reply_without_a_chain_type_falls_back_to_the_root():
    old = SimpleNamespace(root_symbol="AAPL")
    assert broker.standard_chains([old], "AAPL") == [old]
    assert broker.standard_chains([SimpleNamespace(root_symbol="AAPL1")], "AAPL") == []
    assert broker.standard_chains([None], "AAPL") == []


def test_atm_window_empty_options_passthrough():
    assert broker.atm_window([], strike_count=5) == []


# --------------------------------------------------------------------------- build_order
class _FakeActionEnum:
    def __getitem__(self, name):  # mimics OrderAction[name]
        return f"Action.{name}"


class FakeLeg:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class FakeNewOrder:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def _fake_order_ns():
    return SimpleNamespace(
        Leg=FakeLeg,
        NewOrder=FakeNewOrder,
        OrderAction=_FakeActionEnum(),
        OrderTimeInForce=lambda v: f"TIF:{v}",
        OrderType=lambda v: f"Type:{v}",
    )


def _leg(action="sell to open", qty=1):
    return {
        "instrument_type": "Equity Option",
        "symbol": "AAPL  240119C00190000",
        "action": action,
        "quantity": qty,
    }


def test_build_order_defaults_and_leg_mapping():
    order = broker.build_order({"legs": [_leg("buy to open", 2)]}, order_ns=_fake_order_ns())
    assert order.time_in_force == "TIF:Day"  # default
    assert order.order_type == "Type:Limit"  # default
    assert len(order.legs) == 1
    leg = order.legs[0]
    assert leg.action == "Action.BUY_TO_OPEN"
    assert leg.quantity == Decimal("2")  # coerced to Decimal
    assert "price" not in order.__dict__  # no price key when unset


def test_build_order_credit_price_is_positive():
    """tastytrade's own NewOrder.price docstring: "negative = debit, positive = credit" — verified
    against the installed SDK's source (order.py), not assumed. Was inverted here until a live
    entry order (2026-07-30) submitted as a credit was routed as a debit and rejected by the
    exchange as outside the acceptable price range."""
    order = broker.build_order(
        {"legs": [_leg()], "price": 1.50, "price_effect": "Credit"}, order_ns=_fake_order_ns()
    )
    assert order.price == Decimal("1.5")


def test_build_order_debit_price_is_negative():
    order = broker.build_order(
        {"legs": [_leg()], "price": 1.50, "price_effect": "Debit"}, order_ns=_fake_order_ns()
    )
    assert order.price == Decimal("-1.5")


def test_build_order_price_without_effect_kept_as_is():
    order = broker.build_order({"legs": [_leg()], "price": "2.25"}, order_ns=_fake_order_ns())
    assert order.price == Decimal("2.25")


def test_build_order_maps_all_actions():
    for spec_str, enum_name in broker.ACTION_MAP.items():
        order = broker.build_order({"legs": [_leg(spec_str)]}, order_ns=_fake_order_ns())
        assert order.legs[0].action == f"Action.{enum_name}"


def test_build_order_stop_trigger_passed_through_when_present():
    order = broker.build_order({"legs": [_leg()], "stop_trigger": "3.10"}, order_ns=_fake_order_ns())
    assert order.stop_trigger == Decimal("3.10")
    # ...and omitted entirely when absent (EarningsAgent never sets it)
    order2 = broker.build_order({"legs": [_leg()]}, order_ns=_fake_order_ns())
    assert "stop_trigger" not in order2.__dict__


# --------------------------------------------------------------------------- place_order
class FakeBPE:
    def __init__(self, current, new, change):
        self.current_buying_power = current
        self.new_buying_power = new
        self.change_in_buying_power = change


class FakePreflight:
    def __init__(self, errors=(), warnings=(), bpe=None, tag="preflight"):
        self.errors = list(errors)
        self.warnings = list(warnings)
        self.buying_power_effect = bpe
        self.tag = tag


class FakeBalances:
    def __init__(self, used, available):
        self.used_derivative_buying_power = used
        self.derivative_buying_power = available


class FakeSubmitAccount:
    """Records every place_order call so tests can assert whether a live submit happened."""

    def __init__(
        self, preflight, live_response=None, account_number="A1", balances=None, balances_raise=False
    ):
        self.account_number = account_number
        self._preflight = preflight
        self._live_response = live_response or FakePreflight(tag="live")
        self._balances = balances
        self._balances_raise = balances_raise
        self.calls = []  # list of dry_run flags, in order

    async def place_order(self, session, order, dry_run):
        self.calls.append(dry_run)
        return self._preflight if dry_run else self._live_response

    async def replace_order(self, session, order_id, order, dry_run):
        self.calls.append(("replace", order_id, dry_run))
        return self._preflight if dry_run else self._live_response

    async def get_balances(self, session):
        if self._balances_raise:
            raise RuntimeError("balances endpoint down")
        return self._balances


def test_place_order_dry_run_never_submits_live():
    acct = FakeSubmitAccount(FakePreflight(bpe=FakeBPE("1000", "800", "-200")))
    out = _run(broker.place_order(acct, "sess", "order", live=False, serialize=lambda p: p.tag))
    assert out["ok"] is True and out["dry_run"] is True
    assert out["account_number"] == "A1"
    assert out["response"] == "preflight"
    assert out["buying_power"]["change_in_buying_power"] == "-200"
    # safety: only the dry-run preflight call, never a live submit
    assert acct.calls == [True]


def test_place_order_preflight_errors_block_submission():
    acct = FakeSubmitAccount(FakePreflight(errors=["insufficient buying power"]))
    out = _run(broker.place_order(acct, "sess", "order", live=True, serialize=lambda p: p.tag))
    assert out["ok"] is False
    assert out["error"] == "pre-flight validation failed"
    assert out["problems"] == ["insufficient buying power"]
    # safety: even with live=True, an errored preflight must NOT place a live order
    assert acct.calls == [True]


def test_place_order_live_submits_after_clean_preflight():
    acct = FakeSubmitAccount(
        FakePreflight(warnings=["near the close"]), live_response=FakePreflight(tag="live")
    )
    out = _run(broker.place_order(acct, "sess", "order", live=True, serialize=lambda p: p.tag))
    assert out["ok"] is True and out["dry_run"] is False
    assert out["response"] == "live"
    assert out["buying_power"]["warnings"] == ["near the close"]
    # dry-run preflight first, then the live submit
    assert acct.calls == [True, False]


def test_place_order_default_serialize_is_the_shared_flattener():
    """Identity until 2026-09-18. flies recorded the failure that default produced: a caller that
    forgot to pass a serializer read the order id off a raw SDK object and found nothing."""
    pf = FakePreflight()
    acct = FakeSubmitAccount(pf)
    out = _run(broker.place_order(acct, "sess", "order", live=False))
    assert out["response"] == broker.serialize(pf)
    assert not isinstance(out["response"], FakePreflight)


def test_serialize_flattens_sdk_objects_and_leaves_plain_values_alone():
    class FakeSdkOrder:
        def model_dump(self, mode="json"):
            return {"id": 900000003, "status": "Received", "reject_reason": None}

    class Plain:
        def __str__(self):
            return "plain-repr"

    assert broker.serialize(None) is None and broker.serialize(5) == 5 and broker.serialize("x") == "x"
    assert broker.serialize(True) is True
    assert broker.serialize({"k": [1, FakeSdkOrder()]}) == {
        "k": [1, {"id": 900000003, "status": "Received", "reject_reason": None}]
    }
    assert broker.serialize(Plain()) == "plain-repr"


# --------------------------------------------------------------------------- place_order + governor
def _acct(change, used, available, **kw):
    # preflight whose order consumes -`change` BP, against an account with `used`/`available` BP
    pf = FakePreflight(bpe=FakeBPE("x", "y", change))
    return FakeSubmitAccount(pf, balances=FakeBalances(used, available), **kw)


def test_governor_off_by_default_never_fetches_balances():
    acct = _acct(change="-1000", used="9999999", available="0")  # would blow any cap if consulted
    out = _run(broker.place_order(acct, "sess", "order", live=True))  # no deploy_limit_pct
    assert out["ok"] is True and out["dry_run"] is False
    assert "governor" not in out
    assert acct.calls == [True, False]  # live submit happened; governor never ran


def test_governor_allows_within_cap_and_submits_live():
    # capacity 10000, 50% cap = 5000; used 1000 + consume 1000 = 2000 <= 5000
    acct = _acct(change="-1000", used="1000", available="9000")
    out = _run(broker.place_order(acct, "sess", "order", live=True, deploy_limit_pct=50))
    assert out["ok"] is True and out["dry_run"] is False
    assert out["governor"]["deploy_governor"] == "enforced"
    assert out["governor"]["account_deployed_after"] == "2000"
    assert acct.calls == [True, False]


def test_governor_blocks_over_cap_and_never_submits_live():
    # capacity 10000, 50% cap = 5000; used 4800 + consume 500 = 5300 > 5000
    acct = _acct(change="-500", used="4800", available="5200")
    out = _run(broker.place_order(acct, "sess", "order", live=True, deploy_limit_pct=50))
    assert out["ok"] is False
    assert out["error"] == "account deploy limit exceeded"
    assert out["governor"]["deploy_governor"] == "enforced"
    # safety: blocked before the live submit
    assert acct.calls == [True]


def test_governor_fail_closed_when_change_unknown():
    # preflight has no buying_power_effect -> change unverifiable -> block on live
    acct = FakeSubmitAccount(FakePreflight(bpe=None), balances=FakeBalances("0", "10000"))
    out = _run(broker.place_order(acct, "sess", "order", live=True, deploy_limit_pct=50))
    assert out["ok"] is False
    assert out["error"] == "account deploy limit: could not verify account state"
    assert out["governor"]["deploy_governor"] == "unverified"
    assert acct.calls == [True]


def test_governor_fail_closed_when_balances_unavailable():
    acct = FakeSubmitAccount(FakePreflight(bpe=FakeBPE("x", "y", "-100")), balances_raise=True)
    out = _run(broker.place_order(acct, "sess", "order", live=True, deploy_limit_pct=50))
    assert out["ok"] is False
    assert out["error"] == "account deploy limit: could not verify account state"
    assert acct.calls == [True]


def test_governor_on_dry_run_reports_but_does_not_block():
    # over-cap order, but live=False -> informational governor, no block, no live submit
    acct = _acct(change="-9000", used="0", available="10000")  # consume 9000 > 5000 cap
    out = _run(broker.place_order(acct, "sess", "order", live=False, deploy_limit_pct=50))
    assert out["ok"] is True and out["dry_run"] is True
    assert out["governor"]["deploy_governor"] == "enforced"
    assert out["governor"]["account_deployed_after"] == "9000"
    assert acct.calls == [True]  # dry run only


def test_governor_get_balances_override_is_used():
    calls = {"n": 0}

    async def fake_get_balances(account, session):
        calls["n"] += 1
        return FakeBalances("1000", "9000")

    acct = FakeSubmitAccount(FakePreflight(bpe=FakeBPE("x", "y", "-1000")))  # no balances on account
    out = _run(
        broker.place_order(
            acct, "sess", "order", live=True, deploy_limit_pct=50, get_balances=fake_get_balances
        )
    )
    assert out["ok"] is True and calls["n"] == 1


# --------------------------------------------------------------------------- order_status / cancel_order
class FakePlacedOrder:
    def __init__(self, status, price=None, cancellable=True):
        self.status = status
        self.price = price
        self.cancellable = cancellable


class FakeOrderAccount:
    def __init__(self, orders=None, cancel_raises=None):
        self._orders = orders or {}
        self._cancel_raises = cancel_raises or {}
        self.cancel_calls = []

    async def get_order(self, session, order_id):
        return self._orders[order_id]

    async def delete_order(self, session, order_id):
        self.cancel_calls.append(order_id)
        if order_id in self._cancel_raises:
            raise self._cancel_raises[order_id]


def test_order_status_reports_filled():
    acct = FakeOrderAccount(orders={123: FakePlacedOrder("Filled", price=Decimal("1.23"), cancellable=False)})
    out = _run(broker.order_status(acct, "sess", 123))
    assert out == {
        "order_id": 123,
        "status": "Filled",
        "cancellable": False,
        "price": "1.23",
        "filled": True,
        "external_identifier": None,
        "underlying_symbol": None,
        "fills": [],
    }


def test_order_status_carries_the_brokers_own_leg_fills():
    """`price` is the order's LIMIT. The leg fills are what it actually filled at, and when --
    serialised from the SDK's own models, so a field rename upstream fails here rather than
    reaching a ledger as an empty list."""
    from datetime import datetime, timezone

    from tastytrade.order import FillInfo, InstrumentType, Leg, OrderAction

    when = datetime(2026, 10, 2, 15, 24, 40, tzinfo=timezone.utc)

    def leg(symbol, action, price):
        fill = FillInfo(fill_id=symbol, quantity=Decimal(1), fill_price=Decimal(price), filled_at=when)
        return Leg(
            instrument_type=InstrumentType.EQUITY_OPTION,
            symbol=symbol,
            action=action,
            quantity=Decimal(1),
            fills=[fill],
        )

    placed = FakePlacedOrder("Filled", price=Decimal("2.25"), cancellable=False)
    placed.legs = [leg("FAR", OrderAction.BUY_TO_OPEN, "2.55"), leg("CTR", OrderAction.SELL_TO_OPEN, "0.35")]
    out = _run(broker.order_status(FakeOrderAccount(orders={7: placed}), "sess", 7))
    assert out["price"] == "2.25"
    assert out["fills"] == [
        {
            "symbol": "FAR",
            "action": "Buy to Open",
            "quantity": "1",
            "fill_price": "2.55",
            "filled_at": when.isoformat(),
        },
        {
            "symbol": "CTR",
            "action": "Sell to Open",
            "quantity": "1",
            "fill_price": "0.35",
            "filled_at": when.isoformat(),
        },
    ]


def test_order_status_reports_live_working_order():
    acct = FakeOrderAccount(orders={456: FakePlacedOrder("Live", price=Decimal("0.85"), cancellable=True)})
    out = _run(broker.order_status(acct, "sess", 456))
    assert out["status"] == "Live"
    assert out["filled"] is False
    assert out["cancellable"] is True
    assert out["price"] == "0.85"


def test_cancel_order_success():
    acct = FakeOrderAccount(orders={}, cancel_raises={})
    out = _run(broker.cancel_order(acct, "sess", 789))
    assert out == {"ok": True, "order_id": 789}
    assert acct.cancel_calls == [789]


def test_cancel_order_reports_sdk_failure_instead_of_raising():
    acct = FakeOrderAccount(cancel_raises={789: RuntimeError("order already filled")})
    out = _run(broker.cancel_order(acct, "sess", 789))
    assert out["ok"] is False
    assert out["order_id"] == 789
    assert "order already filled" in out["error"]


def test_working_orders_serializes_live_orders():
    class _Live:
        def __init__(self, oid, status, underlying):
            self.id = oid
            self.status = status
            self.underlying_symbol = underlying

    class _Acct:
        async def get_live_orders(self, session):
            return [_Live(11, "Live", "XSP"), _Live(12, "Received", "XSP")]

    out = _run(broker.working_orders(_Acct(), "sess"))
    assert out == [
        {"order_id": 11, "status": "Live", "external_identifier": None, "underlying_symbol": "XSP"},
        {"order_id": 12, "status": "Received", "external_identifier": None, "underlying_symbol": "XSP"},
    ]


def test_working_orders_drops_terminal_orders():
    """get_live_orders is really "orders placed today" -- filled/cancelled/rejected orders come
    back in the same list as still-resting ones, distinguished only by `terminal_at`. Without
    filtering on it, every decided order from earlier today (including unrelated manual trading
    in the same account) would read as a still-working orphan forever."""

    class _Order:
        def __init__(self, oid, status, underlying, terminal_at):
            self.id = oid
            self.status = status
            self.underlying_symbol = underlying
            self.terminal_at = terminal_at

    class _Acct:
        async def get_live_orders(self, session):
            return [
                _Order(11, "Live", "XSP", None),
                _Order(12, "Filled", "AAPL", "2026-07-30T14:00:00Z"),
                _Order(13, "Cancelled", "SOFI", "2026-07-30T13:00:00Z"),
                _Order(14, "Rejected", "XSP", "2026-07-30T12:00:00Z"),
            ]

    out = _run(broker.working_orders(_Acct(), "sess"))
    assert out == [
        {"order_id": 11, "status": "Live", "external_identifier": None, "underlying_symbol": "XSP"}
    ]


# --------------------------------------------------------------------------- transaction_history
class FakeTransaction:
    def __init__(self, **kw):
        self._data = kw

    def model_dump(self, mode="json"):
        return dict(self._data)


class FakeHistoryAccount:
    def __init__(self, transactions):
        self._transactions = transactions
        self.calls = []

    async def get_history(
        self, session, start_date, end_date, underlying_symbol, symbol, page_offset=0, per_page=250
    ):
        """As the SDK pages: `page_offset` 0 (its default) is the newest `per_page` rows only; None
        is every page."""
        self.calls.append((start_date, end_date, underlying_symbol, symbol))
        if page_offset is None:
            return self._transactions
        return self._transactions[page_offset * per_page : (page_offset + 1) * per_page]


def test_transaction_history_serializes_and_defaults_end_date_to_start_date():
    txns = [
        FakeTransaction(id=1, transaction_type="Trade", value="251.88"),
        FakeTransaction(id=2, transaction_type="Receive Deliver", value="-53.0"),
    ]
    acct = FakeHistoryAccount(txns)
    d = date(2026, 7, 30)
    out = _run(broker.transaction_history(acct, "sess", start_date=d, underlying_symbol="XSP"))
    assert out == [
        {"id": 1, "transaction_type": "Trade", "value": "251.88"},
        {"id": 2, "transaction_type": "Receive Deliver", "value": "-53.0"},
    ]
    assert acct.calls == [(d, d, "XSP", None)]


def test_transaction_history_reads_every_page_not_the_newest_250():
    # The SDK's default reads one page of 250: an account-wide year was cut to its last three weeks
    # (2026-11-04).
    txns = [FakeTransaction(id=i) for i in range(613)]
    out = _run(broker.transaction_history(FakeHistoryAccount(txns), "sess", start_date=date(2000, 1, 1)))
    assert len(out) == 613 and out[-1] == {"id": 612}


def test_transaction_history_respects_explicit_end_date_and_symbol():
    acct = FakeHistoryAccount([])
    start, end = date(2026, 7, 28), date(2026, 7, 30)
    leg_symbol = "XSP   260730P00744000"
    _run(broker.transaction_history(acct, "sess", start_date=start, end_date=end, symbol=leg_symbol))
    assert acct.calls == [(start, end, None, leg_symbol)]


# --------------------------------------------------------------------------- order_history
def test_order_history_reads_every_page_and_keeps_no_account_or_user():
    raw = {
        "id": 7,
        "status": "Cancelled",
        "price": "-0.75",
        "stop_trigger": "3.00",
        "replacing_order_id": 8,
        "account_number": "5WT12345",
        "username": "someone",
        "user_id": "99",
        "legs": [{"symbol": "XYZ", "action": "Buy to Close", "quantity": 1, "fills": [{"fill_id": "x"}]}],
    }

    class _Acct:
        async def get_order_history(self, session, per_page, page_offset, start_date, end_date):
            assert per_page <= 100 and page_offset is None  # the broker refuses more; None is every page
            self.asked = (start_date, end_date)
            return [FakeTransaction(**raw)]

    acct, start, end = _Acct(), date(2026, 12, 1), date(2026, 12, 31)
    (row,) = _run(broker.order_history(acct, "sess", start_date=start, end_date=end))
    assert acct.asked == (start, end)
    assert set(row) == {*broker.ORDER_HISTORY_FIELDS, "legs"}
    assert (row["price"], row["stop_trigger"], row["replacing_order_id"]) == ("-0.75", "3.00", 8)
    assert "5WT12345" not in str(row) and "someone" not in str(row) and "fill_id" not in str(row)


# --------------------------------------------------------------------------- wait_for_order_alerts
class FakePlacedAlertOrder:
    def __init__(self, order_id, status="Filled", cancellable=False, price="1.05"):
        self.id = order_id
        self.status = status
        self.cancellable = cancellable
        self.price = price


class FakeAlertStreamer:
    """Fake AlertStreamer: async context manager; subscribe_accounts records what it was given;
    listen(cls) yields a canned list of orders then stops, or hangs forever (for timeout tests)."""

    def __init__(self, session, orders=None, hang=False, raise_on_subscribe=None):
        self.session = session
        self._orders = orders or []
        self._hang = hang
        self._raise_on_subscribe = raise_on_subscribe
        self.subscribed = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def subscribe_accounts(self, accounts):
        if self._raise_on_subscribe:
            raise self._raise_on_subscribe
        self.subscribed = list(accounts)

    async def listen(self, alert_class):
        if self._hang:
            await anyio.sleep_forever()
            return
        for o in self._orders:
            yield o


def test_wait_for_order_alerts_returns_only_matching_orders():
    """The account isn't exclusive to this caller -- an alert for an order not asked for (a
    shared account's own manual trade) must never surface as if it were."""
    orders = [FakePlacedAlertOrder(11, status="Filled"), FakePlacedAlertOrder(99, status="Filled")]
    streamer_cls = lambda session: FakeAlertStreamer(session, orders=orders)  # noqa: E731
    out = _run(broker.wait_for_order_alerts("sess", "acct", {"11"}, 1.0, streamer_cls=streamer_cls))
    assert out == [
        {
            "order_id": 11,
            "status": "Filled",
            "cancellable": False,
            "price": "1.05",
            "filled": True,
            "external_identifier": None,
            "underlying_symbol": None,
            "fills": [],
        }
    ]


def test_wait_for_order_alerts_stops_once_every_requested_order_is_seen():
    orders = [FakePlacedAlertOrder(11, status="Filled"), FakePlacedAlertOrder(12, status="Cancelled")]
    streamer_cls = lambda session: FakeAlertStreamer(session, orders=orders)  # noqa: E731
    out = _run(broker.wait_for_order_alerts("sess", "acct", {"11", "12"}, 1.0, streamer_cls=streamer_cls))
    assert {o["order_id"] for o in out} == {11, 12}


def test_wait_for_order_alerts_times_out_to_empty_when_nothing_arrives():
    streamer_cls = lambda session: FakeAlertStreamer(session, hang=True)  # noqa: E731
    out = _run(broker.wait_for_order_alerts("sess", "acct", {"11"}, 0.05, streamer_cls=streamer_cls))
    assert out == []


def test_wait_for_order_alerts_fails_closed_on_subscribe_error():
    streamer_cls = lambda session: FakeAlertStreamer(  # noqa: E731
        session, raise_on_subscribe=RuntimeError("auth expired")
    )
    out = _run(broker.wait_for_order_alerts("sess", "acct", {"11"}, 1.0, streamer_cls=streamer_cls))
    assert out == []


# --------------------------------------------------------------------------- replace_order (2026-09-17)
def test_replace_order_dry_run_never_submits_live():
    acct = FakeSubmitAccount(FakePreflight(bpe=FakeBPE("1000", "800", "-200")))
    out = _run(broker.replace_order(acct, "sess", "OID-1", "order", live=False, serialize=lambda p: p.tag))
    assert out["ok"] is True and out["dry_run"] is True and out["order_id"] == "OID-1"
    assert out["response"] == "preflight"
    assert acct.calls == [("replace", "OID-1", True)]


def test_replace_order_preflight_errors_block_submission():
    acct = FakeSubmitAccount(FakePreflight(errors=["price outside range"]))
    out = _run(broker.replace_order(acct, "sess", "OID-1", "order", live=True))
    assert out["ok"] is False and out["problems"] == ["price outside range"]
    assert acct.calls == [("replace", "OID-1", True)]


def test_replace_order_live_submits_after_clean_preflight():
    acct = FakeSubmitAccount(FakePreflight(), live_response=FakePreflight(tag="live"))
    out = _run(broker.replace_order(acct, "sess", "OID-1", "order", live=True, serialize=lambda p: p.tag))
    assert out["ok"] is True and out["dry_run"] is False and out["response"] == "live"
    assert acct.calls == [("replace", "OID-1", True), ("replace", "OID-1", False)]


def test_replace_order_is_governed_like_a_placement():
    """A replace can widen a working order; it is subject to the deploy cap like an entry."""
    acct = _acct("-600", "0", "1000")
    out = _run(broker.replace_order(acct, "sess", "OID-1", "order", live=True, deploy_limit_pct=50))
    assert out["ok"] is False and "deploy limit" in out["error"]
    assert acct.calls == [("replace", "OID-1", True)]


def test_every_live_submit_in_the_suite_goes_through_core_broker():
    """Shown to fail on the pre-2026-09-17 tree, where meic's adjust-order command called the
    SDK's replace with dry_run=False itself. A `dry_run=False` anywhere in a package's source
    other than this module is a live submission outside the preflight-then-submit path and
    outside the governor."""
    import re
    from pathlib import Path

    repo = Path(__file__).resolve().parents[3]
    pattern = re.compile(r"dry_run\s*=\s*False")
    offenders = []
    for src in sorted((repo / "packages").glob("*/src/**/*.py")):
        if "core/broker" in src.as_posix() or "core\\broker" in str(src):
            continue
        for lineno, line in enumerate(src.read_text(encoding="utf-8").splitlines(), start=1):
            if pattern.search(line) and not line.lstrip().startswith("#"):
                offenders.append(f"{src.relative_to(repo)}:{lineno}: {line.strip()}")
    assert not offenders, "live submit outside core.broker:\n" + "\n".join(offenders)


def test_build_order_passes_the_external_identifier_through():
    ns = _fake_order_ns()
    order = broker.build_order({"legs": [_leg()], "external_identifier": "cp-abc"}, order_ns=ns)
    assert order.external_identifier == "cp-abc"
    assert not hasattr(broker.build_order({"legs": [_leg()]}, order_ns=ns), "external_identifier")


# What a module may not carry its own copy of, now that core owns it. Each entry is a regex over a
# source line and the core module that owns the thing; a match anywhere else in a package's `src/`
# or in `scripts/` is a copy that will drift. Each entry was shown to fail by re-adding the copy it
# retired on the day it landed.
_RETIRED_COPIES = (
    # 2026-09-18: meic recomputed the halt path without `$VAR` expansion; the smoke script ignored
    # `CHERRYPICK_HOME`. A kill switch is only a kill switch if every loop looks at the same file.
    (re.compile(r"""["']halt-live\.flag["']"""), "core/home.py"),
    # 2026-09-18: three byte-identical SDK-object flatteners, each passed to the seam by hand.
    (re.compile(r"^\s*def _serialize\("), "core/broker/__init__.py"),
    # 2026-09-18: the nickel tick rounding, one copy in meic (floor + ceil) and one in flies.
    (re.compile(r"^\s*def tick_(floor|ceil)\("), "core/structures/__init__.py"),
)


def test_no_module_keeps_a_copy_of_what_core_owns():
    from pathlib import Path

    repo = Path(__file__).resolve().parents[3]
    files = sorted((repo / "packages").glob("*/src/**/*.py")) + sorted(
        (repo / "packages").glob("*/scripts/*.py")
    )
    files += sorted((repo / "scripts").glob("*.py"))
    offenders = []
    for src in files:
        posix = src.as_posix()
        for pattern, owner in _RETIRED_COPIES:
            if posix.endswith(owner):
                continue
            for lineno, line in enumerate(src.read_text(encoding="utf-8").splitlines(), start=1):
                if pattern.search(line) and not line.lstrip().startswith("#"):
                    offenders.append(f"{src.relative_to(repo)}:{lineno}: {line.strip()}  (owner: {owner})")
    assert not offenders, "module-local copy of something core owns:\n" + "\n".join(offenders)


def test_wait_for_order_alerts_with_no_order_ids_reports_every_order_on_the_account():
    """The flies alert daemon subscribes to the ACCOUNT -- it passes an empty id set on purpose,
    because it has no ledger view and records whatever the account reports for the readers to
    filter. Shown to fail: the filter treated an empty set as "match nothing", so the daemon
    recorded zero alerts on every armed day from 2026-07-31 to 2026-09-18 while four fills and a
    cancel went by, and every fill was confirmed by the poll fallback instead."""
    orders = [FakePlacedAlertOrder(11, status="Filled"), FakePlacedAlertOrder(99, status="Cancelled")]
    streamer_cls = lambda session: FakeAlertStreamer(session, orders=orders)  # noqa: E731
    out = _run(broker.wait_for_order_alerts("sess", "acct", set(), 1.0, streamer_cls=streamer_cls))
    assert [o["order_id"] for o in out] == [11, 99]


class _TodayAccount:
    def __init__(self, orders=None, fail=False):
        self._orders, self._fail = orders or [], fail

    async def get_live_orders(self, session):
        if self._fail:
            raise RuntimeError("orders endpoint down")
        return self._orders


def test_recover_by_identifier_finds_todays_order_terminal_ones_included():
    filled = SimpleNamespace(
        id=7, status="Filled", external_identifier="bwb-abc", underlying_symbol="SPX", terminal_at="t"
    )
    other = SimpleNamespace(
        id=8, status="Live", external_identifier="bwb-zzz", underlying_symbol="SPX", terminal_at=None
    )
    acct = _TodayAccount([other, filled])
    assert _run(broker.recover_by_identifier(acct, "s", "bwb-abc"))["order_id"] == 7
    assert _run(broker.recover_by_identifier(acct, "s", "bwb-none")) is None


def test_a_recovery_that_fails_reports_nothing_never_a_phantom_success():
    assert _run(broker.recover_by_identifier(_TodayAccount(fail=True), "s", "bwb-abc")) is None


def test_opens_position_reads_the_leg_actions():
    assert broker.opens_position({"legs": [{"action": "Sell to Open"}, {"action": "Buy to Close"}]})
    assert not broker.opens_position({"legs": [{"action": "Buy to Close"}, {"action": "Sell to Close"}]})
    assert not broker.opens_position({})
