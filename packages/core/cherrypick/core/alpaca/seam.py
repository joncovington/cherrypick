"""`core.broker`'s functions over Alpaca: the same names, arguments and row shapes, so
`execution.Broker`'s duplicate-order protocol drives either one. `session` is a `client.Client`."""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from types import SimpleNamespace
from typing import Any

from cherrypick.core.clock import ET as NEW_YORK
from cherrypick.core.redact import mask_account

from . import orders
from .client import AlpacaError, Client

ORDER_PAGE = 500  # the most `GET /v2/orders` returns
ACTIVITY_PAGE = 100
ACTIVITY_PAGES = 50

#: Answers to a submit that say the order was not taken. Any other error leaves it unknown.
REFUSED = frozenset({400, 401, 403, 404, 422, 429})


class AccountMismatch(RuntimeError):
    """The key answers for another account than the designated one."""


async def resolve_account(session: Client, designated: str) -> Any:
    answer = session.request("GET", "/v2/account")
    number = str(answer.get("account_number") or "")
    session.hide(number, str(answer.get("id") or ""))
    if not number or number != designated:
        raise AccountMismatch(
            f"the Alpaca key is for account {mask_account(number)}, "
            f"not the designated {mask_account(designated)}"
        )
    return SimpleNamespace(account_number=number)


def build_order(spec: dict) -> dict:
    return orders.payload(spec)


async def place_order(
    account: Any,
    session: Client,
    order: dict,
    *,
    live: bool = False,
    serialize: Any = None,  # noqa: ARG001 -- the seam's signature; an answer here is already plain
    deploy_limit_pct: float | None = None,  # noqa: ARG001 -- needs a preflight, which Alpaca has not
) -> dict:
    base = {"account_number": mask_account(account.account_number), "buying_power": {"warnings": []}}
    if not live:
        return {"ok": True, "dry_run": True, "validated": False, **base, "response": {"request": order}}
    try:
        answer = session.request("POST", "/v2/orders", body=order)
    except AlpacaError as exc:
        # A refusal that names the identifier means an order already carries it: raise, so the
        # adapter's read-back finds that order instead of the caller hearing "not placed".
        if exc.status in REFUSED and "client_order_id" not in str(exc):
            return {"ok": False, "error": f"rejected by Alpaca: {exc}", "problems": [str(exc)], **base}
        raise
    if not isinstance(answer, dict) or not answer.get("id"):
        raise AlpacaError("the submit's answer names no order")
    placed = orders.row(answer)
    if placed["status"] == "rejected":
        return {"ok": False, "error": "rejected by Alpaca", "problems": ["the order was rejected"], **base}
    return {
        "ok": True,
        "dry_run": False,
        **base,
        "response": {"order": {"id": placed["order_id"], "status": placed["broker_status"]}},
    }


async def order_status(account: Any, session: Client, order_id: Any) -> dict:  # noqa: ARG001
    return orders.row(session.request("GET", f"/v2/orders/{order_id}", params={"nested": "true"}))


async def order_by_identifier(session: Client, identifier: str) -> dict | None:
    """The order carrying `identifier`, whatever its state or age, or None on a clean "not found"."""
    params = {"client_order_id": identifier}
    try:
        return orders.row(session.request("GET", "/v2/orders:by_client_order_id", params=params))
    except AlpacaError as exc:
        # The code and the words, not any 404: a wrong path answers 404 too, and "absent" permits
        # a resubmission.
        if exc.status == 404 and "order not found" in str(exc):
            return None
        raise


async def cancel_order(account: Any, session: Client, order_id: Any) -> dict:  # noqa: ARG001
    try:
        session.request("DELETE", f"/v2/orders/{order_id}")
        return {"ok": True, "order_id": order_id}
    except Exception as exc:  # noqa: BLE001 -- reported, as `core.broker.cancel_order` does
        return {"ok": False, "order_id": order_id, "error": f"{type(exc).__name__}: {exc}"}


def _orders(session: Client, **params) -> list[dict]:
    answer = session.request(
        "GET", "/v2/orders", params={"limit": str(ORDER_PAGE), "nested": "true", **params}
    )
    if not isinstance(answer, list):
        raise AlpacaError("the order list was not a list")
    if len(answer) >= ORDER_PAGE:
        raise AlpacaError(f"{ORDER_PAGE} orders or more: the list may be cut short")
    return [orders.row(o) for o in answer]


async def orders_today(account: Any, session: Client, *, now: datetime | None = None) -> list[dict]:  # noqa: ARG001
    """Every order submitted this New York day, final ones included."""
    today = (now or datetime.now(UTC)).astimezone(NEW_YORK).date()
    midnight = datetime.combine(today, time(), NEW_YORK).astimezone(UTC)
    return _orders(session, status="all", after=midnight.strftime("%Y-%m-%dT%H:%M:%SZ"))


async def working_orders(account: Any, session: Client) -> list[dict]:  # noqa: ARG001
    return [o for o in _orders(session, status="open") if not o["terminal"]]


async def positions(account: Any, session: Client) -> list[dict]:  # noqa: ARG001
    answer = session.request("GET", "/v2/positions")
    if not isinstance(answer, list):
        raise AlpacaError("the position list was not a list")
    return [p for p in map(orders.position, answer) if p["quantity"]]


async def trading_status(account: Any, session: Client) -> dict:  # noqa: ARG001
    """`core.broker.trading_status`' keys from `GET /v2/account`. The three flags that can stop trading
    must be there: a restriction that cannot be read raises, never reads as none. Alpaca no
    longer sends a day-trade count or flag, so they read 0 and False unless they come back."""
    answer = session.request("GET", "/v2/account")
    status = str(answer["status"]).strip().upper()
    blocked = bool(answer["account_blocked"]) or bool(answer["trading_blocked"])
    try:
        net_liq = float(answer.get("equity"))
    except (TypeError, ValueError):
        net_liq = None
    return {
        "day_trade_count": int(answer.get("daytrade_count") or 0),
        "is_pattern_day_trader": bool(answer.get("pattern_day_trader")),
        "pdt_reset_on": None,
        "is_closing_only": bool(answer.get("trade_suspended_by_user")),
        "is_frozen": blocked or status != "ACTIVE",
        "is_risk_reducing_only": False,
        "is_in_margin_call": False,
        "is_in_day_trade_equity_maintenance_call": False,
        "margin_or_cash": "Cash" if str(answer.get("multiplier")) == "1" else "Margin",
        "net_liquidating_value": net_liq,
    }


#: Alpaca's buying-power multiplier -> the kind of account. Any other raises.
_ACCOUNT_KIND = {"1": "Cash", "2": "Margin", "4": "Margin"}


async def cash_funds(account: Any, session: Client) -> dict:  # noqa: ARG001
    """The account's kind alone. What Alpaca calls settled cash has not been established, so a cash account
    carries no figure, and `core.live.cash.settled_cash` lets nothing be bought in one."""
    return {"margin_or_cash": _ACCOUNT_KIND[str(session.request("GET", "/v2/account").get("multiplier"))]}


async def transaction_history(
    account: Any,  # noqa: ARG001
    session: Client,
    *,
    start_date: date,
    end_date: date | None = None,
    underlying_symbol: str | None = None,
) -> list[dict]:
    """The account's activities (fills, expirations, fees) over a range, as Alpaca sends them. Its dates
    are when a row was created: an expiration or a fee is usually on the next trading day."""
    first = datetime.combine(start_date, time(), NEW_YORK)
    last = datetime.combine(end_date or start_date, time(23, 59, 59), NEW_YORK)
    params = {
        "after": first.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "until": last.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "direction": "asc",
        "page_size": str(ACTIVITY_PAGE),
    }
    out: list[dict] = []
    for _ in range(ACTIVITY_PAGES):
        page = session.request("GET", "/v2/account/activities", params=params)
        if not isinstance(page, list):
            raise AlpacaError("the activity list was not a list")
        out.extend(page)
        if len(page) < ACTIVITY_PAGE:
            break
        params["page_token"] = str(page[-1]["id"])
    else:
        raise AlpacaError("more activities than can be read")
    if underlying_symbol is None:
        return out
    return [r for r in out if orders.underlying(r.get("symbol")) == orders.underlying(underlying_symbol)]
