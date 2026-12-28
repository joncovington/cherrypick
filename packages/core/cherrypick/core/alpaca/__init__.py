"""Alpaca's paper account as a broker account the live loops can trade.

`AlpacaBroker` is `execution.Broker` with Alpaca's functions behind it (`seam`): the same methods and
row shapes, the same duplicate-order protocol, the same hold and health files. It can reach only
Alpaca's paper address (`client`).

Alpaca serves no index-option quotes to this account, so prices and the settlement print come from
`MarketData`, a tastytrade session that has no way to place, cancel or replace an order."""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Callable
from typing import Any

from cherrypick.core import broker as _tastytrade
from cherrypick.core import execution

from . import client, orders, seam

CANCEL_WAITS_SECONDS = (0.25, 0.5, 1.0, 2.0)

__all__ = ["AlpacaBroker", "MarketData", "designated_account"]


def designated_account() -> str | None:
    """The account number `python -m cherrypick.core.alpaca designate` stored, or None."""
    return client.store().designated_account()


def _over_unfilled(order: dict) -> bool:
    """Whether an order can no longer fill and never did: the only state in which it may be replaced."""
    return bool(order.get("terminal")) and order["status"] not in ("filled", orders.PARTIAL)


class MarketData:
    """Quotes and prints from a tastytrade session. It holds no account and has no order method."""

    def __init__(self, get_session: Callable[[], Any]):
        self._get_session = get_session

    def run(self, coro, *, timeout: float | None = None):
        return execution.run_on_loop(coro, timeout=timeout)

    def rest_quotes(
        self,
        *,
        options=(),
        indices=(),
        timeout_seconds: float = 10.0,
        max_age_seconds: float = _tastytrade.REST_QUOTE_MAX_AGE_SECONDS,
    ) -> dict:
        """`execution.Broker.rest_quotes`, and like it empty on any failure."""
        try:
            read = _tastytrade.rest_quotes(
                self._get_session(),
                options=list(options),
                indices=list(indices),
                max_age_seconds=max_age_seconds,
            )
            return self.run(asyncio.wait_for(read, timeout_seconds))
        except Exception:  # noqa: BLE001 -- fail-closed, see docstring
            return {"options": {}, "indices": {}}


class AlpacaBroker(execution.Broker):
    """See the module docstring. `market_data` serves `rest_quotes` and `run`; without one there are no
    quotes and `run` raises."""

    _seam = seam

    def __init__(
        self,
        *,
        get_session: Callable[[], Any] = client.open_client,
        designated_account: Callable[[], str | None] = designated_account,
        market_data: MarketData | None = None,
        live_gates: Callable[[], list[str]] | None = None,
        hold_path=None,
        health_path=None,
    ):
        super().__init__(
            get_session=get_session,
            designated_account=designated_account,
            live_gates=live_gates,
            hold_path=hold_path,
            health_path=health_path,
        )
        self._market_data = market_data

    def place(self, spec: dict, live: bool) -> dict:
        """`execution.Broker.place`. A dry run only translates the order: Alpaca has no preflight, so
        `validated` is false and no request is made. A spec Alpaca cannot take, or an account that
        cannot be read, is refused here: nothing was sent, so it is not an uncertain submit."""
        refused = self._designation_refusal()
        if refused is not None:
            return refused
        ext = str(spec.get("external_identifier") or f"cp-{uuid.uuid4().hex}")
        spec = {**spec, "external_identifier": ext}
        try:
            order = orders.payload(spec)
        except (ValueError, KeyError) as exc:
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}", "external_identifier": ext}
        if not live:
            return {
                "ok": True,
                "dry_run": True,
                "validated": False,
                "external_identifier": ext,
                "response": {"request": order},
            }
        if not self._unresolved:  # with a submit still unresolved, the shared refusal says so
            try:
                self._ensure()
            except Exception as exc:  # noqa: BLE001 -- see docstring
                return {"ok": False, "error": f"{type(exc).__name__}: {exc}", "external_identifier": ext}
        return super().place(spec, live)

    def cancel(self, order_id: str) -> dict:
        """`execution.Broker.cancel`, ok only once the order is over and none of it filled. Alpaca's own
        answer means the request was taken: the order can still fill, and a caller that replaced it on
        that answer could hold the position twice."""
        sent = super().cancel(order_id)
        if not sent.get("ok"):
            return sent
        for wait in (0, *CANCEL_WAITS_SECONDS):
            time.sleep(wait)
            seen = self.status(order_id)
            if seen.get("terminal"):
                break
        if _over_unfilled(seen):
            return sent
        state = seen.get("broker_status") or "unknown"
        return {"ok": False, "order_id": order_id, "error": f"cancel not confirmed: the order is {state}"}

    def replace(self, order_id: str, spec: dict, live: bool) -> dict:  # noqa: ARG002
        """Never sent: cancel, confirm it, and place again."""
        return {"ok": False, "order_id": order_id, "error": "Alpaca orders are not replaced"}

    def _find_submitted(self, identifiers: list[str]) -> dict[str, dict]:
        """Read by identifier, so an order from an earlier day is found too."""
        found = {i: self._call(seam.order_by_identifier(self._session, i)) for i in identifiers}
        return {i: order for i, order in found.items() if order is not None}

    # --- not Alpaca's to answer ------------------------------------------------------------
    def run(self, coro, *, _counts_as_contact: bool = True, timeout: float | None = None):  # noqa: ARG002
        """A module's own coroutine, on the market-data session's loop. Never counted as contact with
        Alpaca, either way."""
        if self._market_data is None:
            coro.close()
            raise RuntimeError("no market data on this adapter")
        return self._market_data.run(coro, timeout=timeout)

    def rest_quotes(self, **kwargs) -> dict:
        if self._market_data is None:
            return {"options": {}, "indices": {}}
        return self._market_data.rest_quotes(**kwargs)

    def cash_funds(self) -> dict | None:
        """Unknown: what Alpaca calls settled cash has not been established."""
        return None

    def wait_for_order_alerts(self, order_ids, timeout_seconds: float) -> list[dict]:  # noqa: ARG002
        """None are pushed; a caller's own poll is the read."""
        return []
