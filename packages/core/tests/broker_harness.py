"""A broker account for the adapter conformance tests: one small in-memory account per broker, each
behind the same controls, so `test_broker_conformance.py` states the contract once.

A harness gives `adapter(...)`, an adapter over its own account, and the controls below. The account
records what reached it (`submitted`, `cancelled`), so a test can tell a refusal from a submit."""

from __future__ import annotations

import itertools
from datetime import UTC, datetime
from types import SimpleNamespace

from cherrypick.core import broker as _broker
from cherrypick.core import execution

SPX_LEGS = (
    ("SPXW  260708P05830000", "sell to open"),
    ("SPXW  260708P05820000", "buy to open"),
    ("SPXW  260708C05980000", "sell to open"),
    ("SPXW  260708C05990000", "buy to open"),
)


def condor_spec(**over) -> dict:
    """A four-leg credit entry, in the spec shape the live loops build."""
    return {
        "time_in_force": "Day",
        "order_type": "Limit",
        "price": 1.05,
        "price_effect": "credit",
        "legs": [
            {"instrument_type": "Equity Option", "symbol": s, "action": a, "quantity": 1} for s, a in SPX_LEGS
        ],
        **over,
    }


class TastytradeHarness:
    """`execution.Broker` over a fake SDK account: the real `core.broker` functions run in between."""

    name = "tastytrade"

    def __init__(self, monkeypatch):
        self.submitted: list[str] = []
        self.cancelled: list[str] = []
        self.orders: dict[int, SimpleNamespace] = {}
        self.held: list[SimpleNamespace] = []
        self.reads_fail = False
        self.submit_raises: str | None = None  # None, "before" or "after" the order is accepted
        self._ids = itertools.count(1001)

        ns = SimpleNamespace(
            Leg=lambda **k: SimpleNamespace(**k),
            NewOrder=lambda **k: SimpleNamespace(**{"external_identifier": None, "price": None, **k}),
            OrderAction={
                n: n for n in ("SELL_TO_OPEN", "BUY_TO_OPEN", "SELL_TO_CLOSE", "BUY_TO_CLOSE", "BUY", "SELL")
            },
            OrderTimeInForce=str,
            OrderType=str,
        )
        monkeypatch.setattr(_broker, "_default_order_ns", lambda: ns)

        async def resolve(session, number):
            return self

        monkeypatch.setattr(_broker, "resolve_account", resolve)

    # --- the adapter and the controls
    def adapter(self, **kw):
        kw.setdefault("get_session", lambda: object())
        kw.setdefault("designated_account", lambda: "ACCT0001")
        return execution.Broker(**kw)

    def fill(self, order_id, prices=(1.0, 0.4, 0.9, 0.35)):
        order = self.orders[int(order_id)]
        order.status, order.terminal_at = "Filled", datetime.now(UTC)
        for leg, price in zip(order.legs, prices, strict=False):
            leg.fills = [SimpleNamespace(quantity=1, fill_price=price, filled_at=datetime.now(UTC))]

    def kill(self, order_id, how="cancelled"):
        order = self.orders[int(order_id)]
        order.status, order.terminal_at = how.capitalize(), datetime.now(UTC)

    def hold_position(self, symbol, quantity):
        self.held.append(
            SimpleNamespace(
                symbol=symbol,
                instrument_type="Equity Option",
                underlying_symbol="SPXW",
                quantity=abs(quantity),
                quantity_direction="Short" if quantity < 0 else "Long",
            )
        )

    # --- the fake SDK account
    account_number = "ACCT0001"
    margin_or_cash = "Margin"

    def _read(self):
        if self.reads_fail:
            raise ConnectionError("no answer")

    async def place_order(self, session, order, dry_run=True):
        if dry_run:
            return SimpleNamespace(errors=[], buying_power_effect=None)
        if self.submit_raises == "before":
            raise ConnectionError("submit lost")
        oid = next(self._ids)
        placed = SimpleNamespace(
            id=oid,
            status="Live",
            cancellable=True,
            price=order.price,
            external_identifier=order.external_identifier,
            underlying_symbol="SPXW",
            legs=order.legs,
            terminal_at=None,
        )
        self.orders[oid] = placed
        self.submitted.append(str(oid))
        if self.submit_raises == "after":
            raise ConnectionError("answer lost")
        return SimpleNamespace(model_dump=lambda **_: {"order": {"id": oid}})

    async def get_order(self, session, order_id):
        self._read()
        return self.orders[order_id]

    async def get_live_orders(self, session):
        self._read()
        return list(self.orders.values())

    async def delete_order(self, session, order_id):
        if self.orders[order_id].terminal_at is not None:
            raise ValueError("order is final")
        self.cancelled.append(str(order_id))
        self.kill(order_id)

    async def get_positions(self, session):
        self._read()
        return list(self.held)

    async def get_trading_status(self, session):
        self._read()
        return SimpleNamespace(day_trade_count=1, is_closing_only=False)

    async def get_balances(self, session):
        self._read()
        return SimpleNamespace(net_liquidating_value=100000)

    async def get_history(self, session, **_):
        self._read()
        return []


HARNESSES = {"tastytrade": TastytradeHarness}
