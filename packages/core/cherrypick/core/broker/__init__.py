"""cherrypick.core.broker — shared tastytrade broker primitives (account resolution + option-chain helpers).

Unifies the read-side broker surface that MEICAgent's and EarningsAgent's `tt.py` share: the
**verbatim-identical** account-resolution logic (`_get_account`), the near-identical connection /
list-accounts logic (both built on `tastytrade.account.Account`), and the pure option-chain
strike-window helpers (`_strike` / `_nearest_expiration` / `_atm_window`).

Same design point as `cherrypick.core.dxfeed`: the broker **session is injected** (never fetched from a
consumer global — invariant: core never reaches back into a module), and `tastytrade` is imported
lazily (and the account class is factory-injectable), so this module imports and unit-tests without
the broker SDK or a network.

The stored account-number lookup is *not* done here — the consumer passes it as `default_number`,
so the core stays decoupled from any module's `credentials` shim.

Order **construction** (`build_order`) is included — it's pure (a dict spec -> a NewOrder object,
no network) and unifies both repos' `_build_order`. The tastytrade order classes are imported lazily
(or injected as `order_ns`), so it too unit-tests without the broker SDK.

Order **submission** (`place_order`) is also included — it unifies the preflight-then-optionally-live
core of both repos' `cmd_execute_trade`, with the safety invariant that a live order is placed on
exactly one path (`live=True` with an error-free preflight). The account is passed in (its
`place_order` is mocked in tests), so this too runs offline. The per-module CLI gating
(`--live`/`--dry_run`), the live-trading-enabled check, and try/except response shaping stay in the
consumer.

Deliberately out of scope (module-local): MEIC's stream-cache-aware / futures chain fetch.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

# An account class exposes an async classmethod `get(session)` -> list[Account] and
# `get(session, number)` -> Account, matching `tastytrade.account.Account`.
AccountClass = Callable[..., Any]


def _default_account_cls() -> Any:
    from tastytrade.account import Account  # imported lazily so core imports without the broker SDK

    return Account


# --------------------------------------------------------------------------- account primitives
async def resolve_account(
    session: Any,
    account_number: str | None = None,
    default_number: str | None = None,
    *,
    account_cls: Any = None,
) -> Any:
    """Resolve a single Account. Precedence: explicit `account_number` > `default_number` (e.g. the
    consumer's stored ACCOUNT_NUMBER) > the first account on the credentials. Raises RuntimeError if
    the credentials have no accounts. Byte-for-byte the behavior of both repos' `_get_account`, with
    the stored-number lookup lifted out to the caller.
    """
    account = account_cls or _default_account_cls()
    number = account_number or default_number
    if number:
        return await account.get(session, number)
    accounts = await account.get(session)
    if not accounts:
        raise RuntimeError("No accounts found for these credentials.")
    return accounts[0]


async def list_accounts(session: Any, *, account_cls: Any = None) -> list[dict]:
    """Return [{account_number, nickname, account_type}] for every account on the session."""
    account = account_cls or _default_account_cls()
    accounts = await account.get(session)
    return [
        {
            "account_number": a.account_number,
            "nickname": getattr(a, "nickname", None),
            "account_type": getattr(a, "account_type_name", None),
        }
        for a in accounts
    ]


async def trading_status(account: Any, session: Any) -> dict:
    """The account's trading restrictions and day-trade standing, read-only: the day-trade count the
    pattern-day-trader rule is judged on, and every state that limits what may be opened. Also its
    net liq and whether it trades on margin, since the rule binds a margin account under $25,000."""
    status = await account.get_trading_status(session)
    balances = await account.get_balances(session)

    def flag(name: str) -> bool:
        return bool(getattr(status, name, False))

    try:
        net_liq = float(getattr(balances, "net_liquidating_value", None))
    except (TypeError, ValueError):
        net_liq = None
    return {
        "day_trade_count": int(getattr(status, "day_trade_count", 0) or 0),
        "is_pattern_day_trader": flag("is_pattern_day_trader"),
        "pdt_reset_on": str(getattr(status, "pdt_reset_on", "") or "") or None,
        "is_closing_only": flag("is_closing_only"),
        "is_frozen": flag("is_frozen"),
        "is_risk_reducing_only": flag("is_risk_reducing_only"),
        "is_in_margin_call": flag("is_in_margin_call"),
        "is_in_day_trade_equity_maintenance_call": flag("is_in_day_trade_equity_maintenance_call"),
        "margin_or_cash": getattr(account, "margin_or_cash", None),
        "net_liquidating_value": net_liq,
    }


async def account_count(session: Any, *, account_cls: Any = None) -> int:
    """Number of accounts on the session — the connectivity signal both `get_connection_status`
    commands report."""
    account = account_cls or _default_account_cls()
    return len(await account.get(session))


# --------------------------------------------------------------------------- option-chain helpers
def strike_of(option: Any) -> float | None:
    """Option strike as a float, or None if absent/non-numeric. (Both repos' `_strike`.)"""
    try:
        return float(option.strike_price)
    except (TypeError, ValueError):
        return None


def nearest_expiration(expirations: list[date], target_days: int = 0) -> date:
    """The expiration closest to `target_days` out from today. (Both repos' `_nearest_expiration`.)"""
    today = date.today()
    return min(expirations, key=lambda e: abs((e - today).days - target_days))


def atm_window(options: list, strike_count: int, around_price: float | None = None) -> list:
    """Keep the `strike_count` strikes on each side of the ATM strike (or of `around_price` when
    given), preserving every option at those strikes. (Both repos' `_atm_window`.)
    """
    strikes = sorted({s for s in (strike_of(o) for o in options) if s is not None})
    if not strikes:
        return options
    center = around_price if around_price is not None else strikes[len(strikes) // 2]
    nearest = min(range(len(strikes)), key=lambda i: abs(strikes[i] - center))
    lo = max(0, nearest - strike_count)
    hi = min(len(strikes), nearest + strike_count + 1)
    keep = set(strikes[lo:hi])
    return [o for o in options if strike_of(o) in keep]


STANDARD_CHAIN = "Standard"


def standard_chains(chains: Any, symbol: str) -> list:
    """The name's standard option chains among a `NestedOptionChain.get` reply: the broker's own
    `option_chain_type` "Standard" on the name's underlying, so an adjusted deliverable's chain
    (LEN1 beside LEN, type "1") is left out.

    Judged by the type, not the root symbol (2026-10-27): a share class's options trade under a
    root without the slash -- BRK/B's are `BRKB`, BF/B's `BFB`, both "Standard" with 100 shares --
    so the old `root_symbol == symbol` test threw away every share class's chain. `symbol` is
    either spelling (BRK.B or BRK/B). A reply with no type falls back to that root test."""
    want = symbol.replace(".", "/")
    out = []
    for c in chains if isinstance(chains, list) else [chains]:
        if c is None:
            continue
        kind = getattr(c, "option_chain_type", None)
        if kind is None:
            if getattr(c, "root_symbol", None) == want:
                out.append(c)
        elif kind == STANDARD_CHAIN and getattr(c, "underlying_symbol", want) == want:
            out.append(c)
    return out


# --------------------------------------------------------------------------- order construction
# Order-action spec string -> tastytrade OrderAction enum name. Byte-for-byte identical in both repos.
ACTION_MAP = {
    "buy to open": "BUY_TO_OPEN",
    "sell to open": "SELL_TO_OPEN",
    "buy to close": "BUY_TO_CLOSE",
    "sell to close": "SELL_TO_CLOSE",
}


def _default_order_ns() -> Any:
    # Imported lazily so the module imports without the broker SDK.
    from tastytrade.order import Leg, NewOrder, OrderAction, OrderTimeInForce, OrderType

    return SimpleNamespace(
        Leg=Leg,
        NewOrder=NewOrder,
        OrderAction=OrderAction,
        OrderTimeInForce=OrderTimeInForce,
        OrderType=OrderType,
    )


def build_order(spec: dict, *, order_ns: Any = None) -> Any:
    """Construct a tastytrade NewOrder from a plain dict `spec` — pure construction, no submission.

    Unifies both repos' `_build_order` (MEIC's is the superset — the extra `stop_trigger` is simply
    omitted when absent, so it also serves EarningsAgent). `spec` keys:
      - time_in_force (default "Day"), order_type (default "Limit")
      - legs: [{instrument_type, symbol, action, quantity}] — `action` is a human string
        ("buy to open", ...) mapped through ACTION_MAP to the OrderAction enum
      - price (optional) with price_effect "credit"/"debit" to sign it (credit -> positive,
        debit -> negative — tastytrade's own convention, `NewOrder.price`: "negative = debit,
        positive = credit"; verified against the installed SDK's source, not assumed)
      - stop_trigger (optional)

    The tastytrade order classes are imported lazily, or injected via `order_ns` (an object exposing
    Leg / NewOrder / OrderAction / OrderTimeInForce / OrderType) for offline tests.
    """
    ns = order_ns or _default_order_ns()
    tif = ns.OrderTimeInForce(str(spec.get("time_in_force", "Day")))
    otype = ns.OrderType(str(spec.get("order_type", "Limit")))
    legs = []
    for leg in spec.get("legs", []):
        action = ns.OrderAction[ACTION_MAP[str(leg["action"]).strip().lower()]]
        legs.append(
            ns.Leg(
                instrument_type=leg["instrument_type"],
                symbol=leg["symbol"],
                action=action,
                quantity=Decimal(str(leg["quantity"])),
            )
        )
    kwargs: dict = {"time_in_force": tif, "order_type": otype, "legs": legs}
    if spec.get("price") is not None:
        price = Decimal(str(spec["price"]))
        effect = spec.get("price_effect")
        if effect is not None:
            magnitude = abs(price)
            price = magnitude if str(effect).strip().lower() == "credit" else -magnitude
        kwargs["price"] = price
    if spec.get("stop_trigger") is not None:
        kwargs["stop_trigger"] = Decimal(str(spec["stop_trigger"]))
    # The client's own identity for this submission (2026-09-17). tastytrade does not deduplicate
    # retries and has no idempotency header; the server echoes this back on the placed order, so
    # after an uncertain outcome a caller can find the order it already placed instead of placing
    # it twice. `core.execution.Broker.place` sets one on every submission and recovers by it.
    if spec.get("external_identifier"):
        kwargs["external_identifier"] = str(spec["external_identifier"])
    return ns.NewOrder(**kwargs)


# --------------------------------------------------------------------------- order submission
def _buying_power_summary(preflight: Any) -> dict:
    warnings = [str(w) for w in (getattr(preflight, "warnings", None) or [])]
    summary: dict = {"warnings": warnings}
    bpe = getattr(preflight, "buying_power_effect", None)
    if bpe:
        summary.update(
            {
                "current_buying_power": str(getattr(bpe, "current_buying_power", None)),
                "new_buying_power": str(getattr(bpe, "new_buying_power", None)),
                "change_in_buying_power": str(getattr(bpe, "change_in_buying_power", None)),
            }
        )
    return summary


async def _deploy_governor(
    account: Any, session: Any, preflight: Any, limit_pct: float, get_balances: Callable[..., Any] | None
) -> tuple[bool, dict]:
    """Evaluate the account deploy-limit cap for a preflighted order via `risk.evaluate_deploy_limit`.

    Reads the order's buying-power consumption from the preflight and the account's live deployed /
    available buying power from `get_balances`. **Fail-closed**: if the buying-power change or the
    balance fields can't be read, returns `(False, {"deploy_governor": "unverified", ...})` so the
    caller blocks rather than deploying capital it couldn't check against the cap.
    """
    from cherrypick.core import risk  # sibling package; imported here to avoid any load-order coupling

    bpe = getattr(preflight, "buying_power_effect", None)
    change = getattr(bpe, "change_in_buying_power", None) if bpe is not None else None
    if change is None:
        return False, {"deploy_governor": "unverified", "reason": "no buying-power change in preflight"}

    fetch = get_balances or (lambda a, s: a.get_balances(s))
    try:
        balances = await fetch(account, session)
    except Exception as exc:  # noqa: BLE001 — fail-closed on any balance-fetch failure
        return False, {"deploy_governor": "unverified", "reason": f"balances unavailable: {exc}"}

    used = getattr(balances, "used_derivative_buying_power", None)
    available = getattr(balances, "derivative_buying_power", None)
    if used is None or available is None:
        return False, {"deploy_governor": "unverified", "reason": "missing balance fields"}

    consume = -Decimal(str(change))  # a debit (negative change) consumes buying power
    allowed, info = risk.evaluate_deploy_limit(
        Decimal(str(used)), Decimal(str(available)), consume, limit_pct
    )
    return allowed, {"deploy_governor": "enforced", **info}


async def place_order(
    account: Any,
    session: Any,
    order: Any,
    *,
    live: bool,
    serialize: Callable[[Any], Any] | None = None,
    deploy_limit_pct: float | None = None,
    get_balances: Callable[..., Any] | None = None,
) -> dict:
    """Preflight an order (always a dry-run first), then submit it live **only** if `live` is True
    and the preflight reported no errors. Unifies the submission core of both repos'
    `cmd_execute_trade`; the CLI gating (how `--live`/`--dry_run` map to `live`), the
    live-trading-enabled check, and try/except shaping stay in the caller.

    The body is `_preflight_then_submit` (shared with `replace_order` since 2026-09-17, when
    meic's adjust-order path was found submitting a replace through the SDK directly with no
    governor); this wrapper only names the SDK call.

    Safety invariant: a live order (`dry_run=False`) is placed on exactly one path — `live=True`
    with an error-free preflight **and** (when enabled) an allowing deploy governor.

    Deploy governor (opt-in, off by default): pass `deploy_limit_pct > 0` to cap how much of the
    account's buying power may be deployed at once (see `cherrypick.core.risk`). It is **fail-closed** —
    if account state can't be verified, a live order is blocked. Enforcement (blocking) happens only
    on a live submit; on a dry run the governor verdict is computed and attached as `governor` for
    visibility but never blocks. `get_balances` (async `(account, session) -> balances`) overrides
    the default `account.get_balances(session)`, for tests.

    Returns a JSON-safe dict (`serialize` shapes the raw tastytrade preflight/response objects;
    defaults to this module's `serialize`, the SDK-object flattener every caller used to pass).
    Includes a `governor` key whenever the governor ran:
      - preflight errors:  {ok: False, error: "pre-flight validation failed", problems, buying_power}
      - governor blocked:  {ok: False, error: "account deploy limit ...", governor, buying_power}
      - dry run:           {ok: True, dry_run: True,  account_number, buying_power, response[, governor]}
      - live:              {ok: True, dry_run: False, account_number, buying_power, response[, governor]}
    """

    async def submit(dry_run: bool):
        return await account.place_order(session, order, dry_run=dry_run)

    return await _preflight_then_submit(
        submit,
        account,
        session,
        live=live,
        serialize=serialize,
        deploy_limit_pct=deploy_limit_pct,
        get_balances=get_balances,
    )


async def replace_order(
    account: Any,
    session: Any,
    order_id: Any,
    order: Any,
    *,
    live: bool,
    serialize: Callable[[Any], Any] | None = None,
    deploy_limit_pct: float | None = None,
    get_balances: Callable[..., Any] | None = None,
) -> dict:
    """Replace a working order: the same preflight-then-submit path as `place_order`, against the
    SDK's `replace_order`, with the same governor and the same result shapes (plus `order_id`).

    Added 2026-09-17. A replace is a live submission like any other -- it can widen a working
    order's size or move its price -- and meic's adjust-order command had been making it through
    `account.replace_order(dry_run=False)` directly, outside this module, with an inline preflight
    and no deploy governor. Every live submit now goes through `_preflight_then_submit`, and
    `packages/core/tests/test_broker.py` scans every package for a `dry_run=False` outside here.
    """

    async def submit(dry_run: bool):
        return await account.replace_order(session, order_id, order, dry_run=dry_run)

    result = await _preflight_then_submit(
        submit,
        account,
        session,
        live=live,
        serialize=serialize,
        deploy_limit_pct=deploy_limit_pct,
        get_balances=get_balances,
    )
    result["order_id"] = order_id
    return result


def serialize(obj: Any) -> Any:
    """A tastytrade SDK object (or a nested structure of them) as a JSON-safe plain value, and the
    default shape of every `place_order`/`replace_order` result since 2026-09-18.

    It was three byte-identical module copies before (meic, earnings, flies), each passed in by
    hand -- and flies' docstring recorded why the default must not be identity: a caller that
    forgot to pass it read `result["response"]["order"]["id"]` off a raw SDK object, found
    nothing, and resubmitted the same entry every tick without ever recording it. The shape the
    order id is read from is now the shape every caller gets unless it asks otherwise."""
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, (list, tuple)):
        return [serialize(item) for item in obj]
    if isinstance(obj, dict):
        return {k: serialize(v) for k, v in obj.items()}
    dump = getattr(obj, "model_dump", None)
    if callable(dump):
        return dump(mode="json")
    return str(obj)


async def _preflight_then_submit(
    submit: Callable[[bool], Any],
    account: Any,
    session: Any,
    *,
    live: bool,
    serialize: Callable[[Any], Any] | None,
    deploy_limit_pct: float | None,
    get_balances: Callable[..., Any] | None,
) -> dict:
    """THE live submission path. `submit(dry_run)` is the one SDK call, awaited twice at most:
    once with `dry_run=True` (unconditional), and once with `dry_run=False` only when `live` is
    true, the preflight reported no errors, and the governor (when enabled) allowed it."""
    serialize = serialize or globals()["serialize"]  # the module-level flattener, shadowed here

    preflight = await submit(True)
    errors = [str(e) for e in (getattr(preflight, "errors", None) or [])]
    bp_summary = _buying_power_summary(preflight)
    if errors:
        return {
            "ok": False,
            "error": "pre-flight validation failed",
            "problems": errors,
            "buying_power": bp_summary,
        }

    governor_info = None
    if deploy_limit_pct is not None and deploy_limit_pct > 0:
        allowed, governor_info = await _deploy_governor(
            account, session, preflight, deploy_limit_pct, get_balances
        )
        if live and not allowed:
            reason = (
                "account deploy limit exceeded"
                if governor_info.get("deploy_governor") == "enforced"
                else "account deploy limit: could not verify account state"
            )
            return {"ok": False, "error": reason, "governor": governor_info, "buying_power": bp_summary}

    if not live:
        result = {
            "ok": True,
            "dry_run": True,
            "account_number": account.account_number,
            "buying_power": bp_summary,
            "response": serialize(preflight),
        }
        if governor_info is not None:
            result["governor"] = governor_info
        return result

    response = await submit(False)
    result = {
        "ok": True,
        "dry_run": False,
        "account_number": account.account_number,
        "buying_power": bp_summary,
        "response": serialize(response),
    }
    if governor_info is not None:
        result["governor"] = governor_info
    return result


# --------------------------------------------------------------------------- order lifecycle
def _leg_fills(placed: Any) -> list[dict]:
    """Every per-leg execution the broker reports on an order, as
    [{symbol, action, quantity, fill_price, filled_at}] -- strings, like `price`, so nothing is
    rounded on the way through. `price` is the order's own LIMIT; these are what it actually filled
    at, and when. Empty for a working order, and for a fill the broker has not itemised yet."""
    out = []
    for leg in getattr(placed, "legs", None) or []:
        action = getattr(leg, "action", None)
        for fill in getattr(leg, "fills", None) or []:
            filled_at = getattr(fill, "filled_at", None)
            out.append(
                {
                    "symbol": getattr(leg, "symbol", None),
                    "action": str(getattr(action, "value", action)) if action is not None else None,
                    "quantity": str(getattr(fill, "quantity", None)),
                    "fill_price": str(getattr(fill, "fill_price", None)),
                    "filled_at": filled_at.isoformat() if hasattr(filled_at, "isoformat") else filled_at,
                }
            )
    return out


def _serialize_placed_order(order_id: Any, placed: Any) -> dict:
    """A `PlacedOrder` (however it arrived — REST poll or account-alert push) -> the one
    {order_id, status, cancellable, price, filled, fills} shape every confirm path in this suite
    consumes. Shared so the push path (`wait_for_order_alerts`) and the poll path (`order_status`)
    are byte-for-byte interchangeable to their callers. `fills` (2026-10-02) carries the broker's
    own per-leg fill prices and times; a caller that does not read it is unaffected."""
    return {
        "order_id": order_id,
        "status": str(getattr(placed, "status", None)),
        "cancellable": bool(getattr(placed, "cancellable", False)),
        "price": str(getattr(placed, "price", None)),
        "filled": str(getattr(placed, "status", "")).strip().lower() == "filled",
        "external_identifier": getattr(placed, "external_identifier", None),
        "underlying_symbol": getattr(placed, "underlying_symbol", None),
        "fills": _leg_fills(placed),
    }


async def order_status(account: Any, session: Any, order_id: Any) -> dict:
    """Fetch a placed order's current state. `status` is the tastytrade lifecycle string
    ("Received"/"Live"/"Filled"/"Cancelled"/"Rejected"/...); `price` is the order's working
    (and, once `status == "Filled"`, effective) price — the closest a `PlacedOrder` gets to a
    real fill price without a separate transactions-API call, and materially truer than a
    caller's pre-trade model estimate. Raises whatever the SDK raises on a bad/foreign order id
    — callers decide how to treat that (there is no safe default to paper over)."""
    placed = await account.get_order(session, int(order_id))
    return _serialize_placed_order(order_id, placed)


REST_QUOTE_MAX_AGE_SECONDS = 60.0


async def rest_quotes(
    session: Any,
    *,
    options: list[str] | tuple[str, ...] = (),
    indices: list[str] | tuple[str, ...] = (),
    max_age_seconds: float = REST_QUOTE_MAX_AGE_SECONDS,
    now_ts: float | None = None,
    fetch: Any = None,
) -> dict:
    """One REST `GET /market-data/by-type` for OCC option symbols and index roots -- no DXLink
    handshake, so it answers when the quote websocket does not. On 2026-11-02 DXLink refused every
    connection for an hour (502), the stream cache and every per-tick websocket read went dark with
    it, and a live MEIC side was stopped 79 minutes late; this endpoint is the one price path that
    does not share that failure.

    Returns `{"options": {occ: {bid, ask, mid, age_seconds}}, "indices": {root: last}}`. A row is
    left out, never degraded, when it is crossed, has no ask, or its `updated_at` is older than
    `max_age_seconds` -- a broker-side feed that is itself stale says so here, and an old price must
    not decide a stop. Raises whatever the SDK raises; `execution.Broker.rest_quotes` fails closed.
    `fetch` replaces the SDK call in tests."""
    import time as _time

    if not options and not indices:
        return {"options": {}, "indices": {}}
    if fetch is None:
        from tastytrade.market_data import get_market_data_by_type as fetch
    rows = await fetch(session, options=list(options) or None, indices=list(indices) or None)
    now_ts = _time.time() if now_ts is None else now_ts
    wanted_options, wanted_indices = set(options), set(indices)
    out: dict = {"options": {}, "indices": {}}
    for row in rows:
        updated = getattr(row, "updated_at", None)
        age = None if updated is None else now_ts - updated.timestamp()
        if age is None or age > max_age_seconds:
            continue
        symbol = row.symbol
        if symbol in wanted_indices:
            for name in ("last", "mark", "mid"):
                value = getattr(row, name, None)
                if value is not None and float(value) > 0:
                    out["indices"][symbol] = float(value)
                    break
            continue
        if symbol not in wanted_options or row.bid is None or row.ask is None:
            continue
        bid, ask = float(row.bid), float(row.ask)
        if ask <= 0 or bid < 0 or bid > ask:
            continue
        mid = float(row.mid) if getattr(row, "mid", None) is not None else (bid + ask) / 2.0
        out["options"][symbol] = {"bid": bid, "ask": ask, "mid": mid, "age_seconds": round(age, 1)}
    return out


async def transaction_history(
    account: Any,
    session: Any,
    *,
    start_date: date,
    end_date: date | None = None,
    underlying_symbol: str | None = None,
    symbol: str | None = None,
) -> list[dict]:
    """Fetch broker transactions for a date range — GET-only, never mutates an order. This is the
    source of truth for actual fill/settlement cash flow (real per-transaction `value`/`net_value`
    and fee fields), unlike `order_status`'s `price` field, which is the order's own working/limit
    price and, as documented there, "the closest a `PlacedOrder` gets to a real fill price without
    a separate transactions-API call" — not a true realized amount. `end_date` defaults to
    `start_date` (a single-day query is the common case for reconciling one session).

    Every page is read (`page_offset=None`). The SDK's default is page 0 alone, the newest 250 rows,
    which cut an account-wide year of history to its last three weeks until 2026-11-04."""
    transactions = await account.get_history(
        session,
        start_date=start_date,
        end_date=end_date or start_date,
        underlying_symbol=underlying_symbol,
        symbol=symbol,
        page_offset=None,
    )
    return [t.model_dump(mode="json") for t in transactions]


# What the order history keeps. No account number, user name or id is among them; the broker leaves its
# own `cancel_username` empty, so who cancelled an order is not something this read can say.
ORDER_HISTORY_FIELDS = (
    "id",
    "status",
    "underlying_symbol",
    "order_type",
    "time_in_force",
    "price",
    "stop_trigger",
    "size",
    "received_at",
    "updated_at",
    "cancelled_at",
    "terminal_at",
    "replaces_order_id",
    "replacing_order_id",
    "complex_order_id",
    "complex_order_tag",
    "source",
    "external_identifier",
    "reject_reason",
)
ORDER_HISTORY_LEG_FIELDS = ("symbol", "instrument_type", "action", "quantity", "remaining_quantity")


async def order_history(account: Any, session: Any, *, start_date: date, end_date: date) -> list[dict]:
    """Every order the account changed in a date range, finished ones included -- GET-only. An order is in
    the range when it last changed in it, so one placed weeks ago and cancelled today is in today's.
    `price` is signed: + is a credit, - a debit. Every page is read; the broker refuses pages over 100."""
    orders = await account.get_order_history(
        session, per_page=100, page_offset=None, start_date=start_date, end_date=end_date
    )
    out = []
    for order in orders:
        raw = order.model_dump(mode="json")
        row = {k: raw.get(k) for k in ORDER_HISTORY_FIELDS}
        row["legs"] = [{k: leg.get(k) for k in ORDER_HISTORY_LEG_FIELDS} for leg in raw.get("legs") or []]
        out.append(row)
    return out


async def cancel_order(account: Any, session: Any, order_id: Any) -> dict:
    """Cancel a working order. Tastytrade's `delete_order` returns nothing on success and raises
    on failure (already cancelled/filled/unknown id) — both are reported here rather than raised,
    so a caller polling a stale order id gets a clean `{"ok": False, ...}` instead of a crash."""
    try:
        await account.delete_order(session, int(order_id))
        return {"ok": True, "order_id": order_id}
    except Exception as exc:  # noqa: BLE001 — the SDK's cancel-failure exceptions aren't a fixed set
        return {"ok": False, "order_id": order_id, "error": f"{type(exc).__name__}: {exc}"}


async def orders_today(account: Any, session: Any) -> list[dict]:
    """Every order placed today on the account, terminal ones INCLUDED, as
    [{order_id, status, price, external_identifier, underlying_symbol, terminal}]. The recovery read
    after an uncertain submit (2026-09-17): an order that filled in the seconds between the
    submit and the timeout is no longer working, and `working_orders` would miss it -- and
    missing it is exactly how a retry places the same order twice."""
    orders = await account.get_live_orders(session)
    return [
        {
            "order_id": getattr(o, "id", None),
            "status": str(getattr(o, "status", None)),
            "price": str(getattr(o, "price", None)),
            "external_identifier": getattr(o, "external_identifier", None),
            "underlying_symbol": getattr(o, "underlying_symbol", None),
            "terminal": getattr(o, "terminal_at", None) is not None,
        }
        for o in orders
    ]


async def recover_by_identifier(account: Any, session: Any, external_identifier: str) -> dict | None:
    """Today's order carrying `external_identifier`, terminal ones included, or None.

    The read after a submit that raised: tastytrade does not deduplicate retries, so an order the
    broker accepted in the seconds before a timeout must be FOUND, never re-placed. A recovery that
    itself fails returns None, so the caller reports the original error and never a phantom success."""
    try:
        for o in await orders_today(account, session):
            if o.get("external_identifier") == external_identifier and o.get("order_id") is not None:
                return o
    except Exception:  # noqa: BLE001 -- a failed recovery reports the original error
        return None
    return None


async def positions(account: Any, session: Any) -> list[dict]:
    """Every open position on the account, as [{symbol, instrument_type, underlying_symbol, quantity}]
    with `quantity` signed (long +, short -). GET-only.

    Read from the SDK's `CurrentPosition` (`Account.get_positions`): `quantity` is an unsigned
    Decimal and `quantity_direction` the string "Long", "Short" or "Zero". A row whose direction is
    none of those cannot be signed, so the whole read raises rather than count it as flat: a caller
    must treat a position it cannot read as unknown, never as zero. Zero-quantity rows are dropped."""
    out: list[dict] = []
    for p in await account.get_positions(session):
        qty = float(getattr(p, "quantity", 0) or 0)
        direction = str(getattr(p, "quantity_direction", "") or "").strip().lower()
        if direction == "zero" or qty == 0:
            continue
        if direction not in ("long", "short"):
            raise ValueError(f"position {getattr(p, 'symbol', '?')!r} has an unreadable direction")
        out.append(
            {
                "symbol": str(getattr(p, "symbol", "")),
                "instrument_type": str(getattr(p, "instrument_type", "")),
                "underlying_symbol": str(getattr(p, "underlying_symbol", "") or ""),
                "quantity": -abs(qty) if direction == "short" else abs(qty),
            }
        )
    return out


#: The balance figures `cash_funds` returns, each a float. tastytrade names no "settled cash":
#: `cash_available_to_withdraw` is the nearest, since an unsettled sale's proceeds cannot be withdrawn.
CASH_FIELDS = ("cash_balance", "cash_available_to_withdraw", "equity_buying_power", "pending_cash")


async def cash_funds(account: Any, session: Any) -> dict:
    """Whether the account trades on margin or cash, and its cash figures (`CASH_FIELDS`). GET-only.

    A cash account (an IRA is one) must not buy with an unsettled sale's proceeds and sell before
    they settle (a good-faith violation), and the broker's buying power is not settled cash
    (tastytrade says so), so a caller that buys in one needs these. A figure that is missing or not a
    number raises: a caller must treat funds it cannot read as unknown, never as zero or as plenty."""
    balances = await account.get_balances(session)
    out: dict = {"margin_or_cash": getattr(account, "margin_or_cash", None)}
    for name in CASH_FIELDS:
        value = getattr(balances, name, None)
        if value is None:
            raise ValueError(f"balance {name!r} is missing")
        out[name] = float(value)
    return out


def opens_position(spec: dict) -> bool:
    """Whether an order spec opens anything: any leg whose action is "... to open" (the human action
    strings `build_order` maps). Openings are what a halt, a kill verdict or an unarmed day refuse;
    a closing order must always get through."""
    return any("to open" in str(leg.get("action", "")).lower() for leg in spec.get("legs") or [])


async def working_orders(account: Any, session: Any) -> list[dict]:
    """Every order still resting (unfilled, not cancelled/rejected/expired) on the account, as
    [{order_id, status, underlying_symbol}].

    The account is truth and a caller's ledger is belief: a working order the ledger doesn't
    know about means a placement was recorded nowhere (e.g. a crash between place and the DB
    write) and is resting unwatched. This is the primitive an orphan sweep diffs against.

    `get_live_orders` is misleadingly named — despite the `/orders/live` endpoint, the SDK's own
    docstring says it returns "orders placed today," terminal ones included. Every `PlacedOrder`
    carries `terminal_at` (set once a status is final, None while still working), so that field —
    not the status string — is what actually distinguishes "still resting" from "already decided
    hours ago." Without this filter, every filled/cancelled/rejected order placed anywhere on the
    account today (including manual trading unrelated to whatever this session manages) reads as
    a still-working orphan forever."""
    placed = await account.get_live_orders(session)
    return [
        {
            "order_id": getattr(o, "id", None),
            "external_identifier": getattr(o, "external_identifier", None),
            "status": str(getattr(o, "status", None)),
            "underlying_symbol": getattr(o, "underlying_symbol", None),
        }
        for o in placed
        if getattr(o, "terminal_at", None) is None
    ]


def _default_streamer_cls() -> Any:
    from tastytrade.streamer import AlertStreamer  # imported lazily, same reason as _default_account_cls

    return AlertStreamer


async def wait_for_order_alerts(
    session: Any,
    account: Any,
    order_ids: set,
    timeout_seconds: float,
    *,
    streamer_cls: Any = None,
) -> list[dict]:
    """Block (up to `timeout_seconds`) for PUSHED updates on any of `order_ids`, via tastytrade's
    account-alert websocket (`AlertStreamer` — a separate stream from the shared market-data
    cache; this one carries order/balance/position pushes, not quotes). Returns them in the same
    {order_id, status, cancellable, price, filled} shape `order_status` returns, via the same
    `_serialize_placed_order` helper, so a caller's confirm logic needs no changes to consume
    either the push or the poll path.

    An empty `order_ids` reports EVERY order on the account until the timeout (the daemon's
    contract; see the loop body). A non-empty set ignores alerts for orders not in it — the
    account this streams from is not
    exclusive to one caller's ledger (a shared account may carry unrelated manual trading; see
    the 2026-07-30 orphan-sweep incident, the same reason `working_orders` scopes itself).

    Fails closed to `[]` on ANY error — auth, subscribe failure, a dropped websocket, a timeout
    with nothing seen. This is deliberately NOT a "the fill definitely didn't happen" signal, only
    "this call didn't see it" — callers must keep an independent poll-based fallback for exactly
    that reason, the same way every other network-facing function in this module fails closed
    rather than asserting a negative it cannot actually verify.
    """
    import anyio

    cls = streamer_cls or _default_streamer_cls()
    from tastytrade.order import PlacedOrder

    found: list[dict] = []
    try:
        async with cls(session) as streamer:
            await streamer.subscribe_accounts([account])
            with anyio.move_on_after(timeout_seconds):
                async for order in streamer.listen(PlacedOrder):
                    order_id = getattr(order, "id", None)
                    # An EMPTY `order_ids` means every order on the account, for the whole
                    # window (2026-09-18). The flies alert daemon subscribes that way on purpose --
                    # it has no ledger view and records whatever the account reports -- and until
                    # this line an empty set matched nothing: the daemon recorded zero alerts on
                    # every armed day from 2026-07-31 on, and the poll fallback did all the work.
                    if not order_ids:
                        found.append(_serialize_placed_order(order_id, order))
                        continue
                    if str(order_id) in order_ids:
                        found.append(_serialize_placed_order(order_id, order))
                        if len(found) >= len(order_ids):
                            break
    except Exception:  # noqa: BLE001 — fail closed; the caller's poll fallback is what makes this safe
        return []
    return found
