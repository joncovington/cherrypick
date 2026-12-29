"""A broker account for the adapter conformance tests: one small in-memory account per broker, each
behind the same controls, so `test_broker_conformance.py` states the contract once.

A harness gives `adapter(...)`, an adapter over its own account, and the controls below. The account
records what reached it (`submitted`, `cancelled`), so a test can tell a refusal from a submit."""

from __future__ import annotations

import itertools
import json
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from urllib.parse import parse_qsl, urlsplit

from cherrypick.core import alpaca, execution
from cherrypick.core import broker as _broker
from cherrypick.core.alpaca import client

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


class AlpacaHarness:
    """`AlpacaBroker` over a fake paper API: the real client, checks and translation run in between."""

    name = "alpaca"
    KEY_ID, SECRET, ACCOUNT, ACCOUNT_ID = "PKTESTKEYID0001", "s3cr3t-value", "PA0ACCT0001", "acct-uuid-1"

    def __init__(self, monkeypatch):  # noqa: ARG002 -- the harnesses' shared signature
        self.requests: list[tuple[str, str, dict, dict | None]] = []
        self.submitted: list[str] = []
        self.cancelled: list[str] = []
        self.orders: dict[str, dict] = {}
        self.held: list[dict] = []
        self.account: dict = {}  # laid over the account the fake answers with
        self.reads_fail = False
        self.submit_raises: str | None = None
        self.submit_answer: tuple[int, dict] | None = None  # an answer in place of accepting
        self.client = client.Client(self.KEY_ID, self.SECRET, transport=self.transport)

    def adapter(self, **kw):
        kw.setdefault("get_session", lambda: self.client)
        kw.setdefault("designated_account", lambda: self.ACCOUNT)
        return alpaca.AlpacaBroker(**kw)

    def fill(self, order_id, prices=(1.0, 0.4, 0.85, 0.4)):
        order = self.orders[order_id]
        order.update(status="filled", filled_qty=order["qty"], filled_avg_price=order["limit_price"])
        order["filled_at"] = datetime.now(UTC).isoformat()
        for leg, price in zip(order["legs"], prices, strict=False):
            leg.update(status="filled", filled_qty=leg["qty"], filled_avg_price=str(price))

    def kill(self, order_id, how="canceled"):
        self.orders[order_id]["status"] = {"cancelled": "canceled"}.get(how, how)

    def hold_position(self, symbol, quantity):
        self.held.append(
            {
                "symbol": symbol.replace(" ", ""),
                "qty": str(quantity),
                "side": "short" if quantity < 0 else "long",
                "asset_class": "us_option",
            }
        )

    # --- the fake paper API
    def transport(self, method, url, headers, body):  # noqa: ARG002
        parts = urlsplit(url)
        params = dict(parse_qsl(parts.query))
        sent = json.loads(body) if body else None
        self.requests.append((method, parts.path, params, sent))
        status, answer = self._answer(method, parts.path, params, sent)
        return client.Response(status, b"" if answer is None else json.dumps(answer).encode())

    def _answer(self, method, path, params, sent):
        if path == "/v2/account":
            # The first read is the adapter finding its account; what fails is every read after it.
            if self.reads_fail and sum(r[1] == path for r in self.requests) > 1:
                raise ConnectionError("no answer")
            return 200, {
                "id": self.ACCOUNT_ID,
                "account_number": self.ACCOUNT,
                "status": "ACTIVE",
                "account_blocked": False,
                "trading_blocked": False,
                "trade_suspended_by_user": False,
                "multiplier": "2",
                "equity": "100000",
                "daytrade_count": 1,
                **self.account,
            }
        if (method, path) == ("POST", "/v2/orders"):
            return self._submit(sent)
        if self.reads_fail:
            raise ConnectionError("no answer")
        if path == "/v2/positions":
            return 200, self.held
        if path == "/v2/account/activities":
            return 200, []
        if path == "/v2/orders":
            done = ("filled", "canceled", "expired", "rejected")
            everything = params["status"] == "all"
            return 200, [o for o in self.orders.values() if everything or o["status"] not in done]
        if path == "/v2/orders:by_client_order_id":
            wanted = params["client_order_id"]
            found = next((o for o in self.orders.values() if o["client_order_id"] == wanted), None)
            return (200, found) if found else self._missing(wanted)
        order_id = path.rsplit("/", 1)[1]
        if order_id not in self.orders:
            return self._missing(order_id)
        if method == "GET":
            return 200, self.orders[order_id]
        if self.orders[order_id]["status"] != "new":
            return 422, {"code": 42210000, "message": "order is not cancelable"}
        self.cancelled.append(order_id)
        self.kill(order_id)
        return 204, None

    @staticmethod
    def _missing(name):
        return 404, {"code": 40410000, "message": f"order not found for {name}"}

    def _submit(self, sent):
        if self.submit_raises == "before":
            raise ConnectionError("submit lost")
        if self.submit_answer:
            return self.submit_answer
        order_id = str(uuid.uuid4())
        legs = [
            {**leg, "qty": str(int(sent["qty"]) * int(leg["ratio_qty"])), "filled_qty": "0", "status": "new"}
            for leg in sent.get("legs", [])
        ]
        self.orders[order_id] = {
            "symbol": "",
            "order_class": "",
            **sent,
            "id": order_id,
            "status": "new",
            "filled_qty": "0",
            "filled_avg_price": None,
            "legs": legs or None,
        }
        self.submitted.append(order_id)
        if self.submit_raises == "after":
            raise ConnectionError("answer lost")
        return 200, {**self.orders[order_id], "status": "pending_new"}


HARNESSES = {"tastytrade": TastytradeHarness, "alpaca": AlpacaHarness}
