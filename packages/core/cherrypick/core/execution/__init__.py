"""cherrypick.core.execution — the one live broker adapter and the fill primitives every live
loop shares.

`cherrypick.core.broker` is the submission seam: the single function that can place or replace a
live order, structurally preflight-then-submit, plus status / cancel / working orders / history /
alerts. What each module used to write AROUND that seam is what lives here (2026-09-17):

* **`Broker`** — the adapter. Holds ONE session and account for its lifetime, drives every SDK
  call on ONE process-wide event loop, drops and rebuilds the session on any broker error, and
  fails closed in the shape each caller can act on. It is the flies adapter hoisted verbatim,
  because that adapter's three docstrings each record a live incident (a per-instance loop that
  silently disabled placement for most of 2026-08-04; a half-built adapter that considered itself
  ready forever; an orphan sweep that reported success on a check it never ran). Those lessons
  were about to be re-learned by the next module to go live. meic's adapter shelled out to its own
  CLI and scraped stdout; earnings had none.
* **`order_id_of`** — the one extraction of an order id from a `place_order` result. There were
  three copies, and the flies one records that getting it wrong caused a real incident.
* **`fill_state`** — the one reading of a status row into `filled` / `working` / a terminal
  unfilled state, with the fill price parsed once. What a module DOES with a fill (which ledger
  columns, which journal row) stays module-side; how it reads the broker's answer does not.
* **`orphans`** — working orders the ledger has never heard of: broker truth against ledger
  belief, the sweep every live loop must run first.
* **`watch`** — the fill-watch loop skeleton: poll the pending order ids, each on a heartbeat,
  early when the caller's `touched` predicate says the market touched the working limit or a
  pushed alert named the order, until nothing is pending or the deadline passes. The predicate
  and the alert source are injected; the loop is not copied.

The module keeps: its order-spec builders (a butterfly and a condor are different specs), its
gates (`readiness` / `live_gates` -- paper/live isolation is a per-module contract), its ledger
schema, and its loop. Nothing here reads a module's config, and nothing here imports a module:
the session, the account, the gate and the serializer are handed in.
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from cherrypick.core import broker as _broker
from cherrypick.core import jsonio as _jsonio


class AccountNotDesignated(RuntimeError):
    """The adapter has no designated account to trade (unset, empty or unreadable). Raised
    rather than resolved: `core.broker.resolve_account`'s fallback is the login's first account."""


class BrokerCallTimeout(TimeoutError):
    """A broker call did not finish within its deadline (`Broker.run`). The call was abandoned, not
    answered: a submit that times out takes the same uncertain path as any other raise."""


#: Status strings (lower-cased) after which a working order will never fill. `removed` and
#: `partially removed` are the SDK's too (`OrderStatus`, 2026-11-02): read as working, a removed
#: entry held its slot, a removed close was re-priced every tick and a removed resting stop blocked
#: its side's close. A partially removed order may have filled in part; nothing here reads the
#: filled quantity, which is safe only while every live order is one contract.
TERMINAL_UNFILLED = frozenset({"cancelled", "rejected", "expired", "removed", "partially removed"})

#: Seconds one broker call may take (`Broker.run`). Without it the only bound was httpx's per-phase
#: 5 s, and a call that kept trickling never ended; a tick holding the loop lock stalled with it.
CALL_TIMEOUT_SECONDS = 30.0


# --------------------------------------------------------------------------- result readers
def order_id_of(result: dict | None) -> str | None:
    """The broker order id in a `place_order` / `replace_order` result, or None.

    The SDK's placed-order response serializes as `{"order": {"id": ...}, ...}` under `response`.
    Reading it in three places produced three readings; on 2026-07-30 one of them silently kept
    a rejected attempt's row under a stale id."""
    if not isinstance(result, dict):
        return None
    explicit = result.get("order_id")
    if explicit is not None:
        return str(explicit)
    response = result.get("response")
    order = response.get("order") if isinstance(response, dict) else None
    if isinstance(order, dict) and order.get("id") is not None:
        return str(order["id"])
    return None


def fill_state(status: dict | None, *, fallback_price: float | None = None) -> tuple[str, float | None]:
    """`("filled", price)`, `("working", None)`, or `(<terminal>, None)` for one status row.

    `price` is the absolute fill price when it parses; when the broker reports a fill without a
    parseable price the caller's `fallback_price` (its modeled price) is returned rather than a
    corrupting zero -- keeping the model beats keeping a wrong number. Terminal states are the
    lower-cased status string itself so a ledger can record WHICH way an order died."""
    state = str((status or {}).get("status") or "").strip().lower()
    if state == "filled":
        try:
            return "filled", abs(float((status or {}).get("price")))
        except (TypeError, ValueError):
            return "filled", fallback_price
    if state in TERMINAL_UNFILLED:
        return state, None
    return "working", None


# --------------------------------------------------------------------------- the adapter
def run_on_loop(coro, *, timeout: float | None = None):
    """Drive a coroutine on the one process-wide loop (`Broker._shared_loop`: see its docstring for
    why there is one).

    Every call has a deadline (`timeout`, else `CALL_TIMEOUT_SECONDS`; 2026-11-02): past it the
    coroutine is cancelled and `BrokerCallTimeout` raised."""
    if Broker._shared_loop is None:
        Broker._shared_loop = asyncio.new_event_loop()
    if timeout is None:
        timeout = CALL_TIMEOUT_SECONDS

    async def bounded():
        started = asyncio.get_running_loop().time()
        try:
            return await asyncio.wait_for(coro, timeout)
        except TimeoutError as exc:
            if asyncio.get_running_loop().time() - started < timeout:
                raise  # the call's own timeout (a REST read's), not this deadline
            raise BrokerCallTimeout(f"broker call did not finish within {timeout:g} s") from exc

    return Broker._shared_loop.run_until_complete(bounded())


class Broker:
    """The real submission seam over core.broker, holding ONE session/account for its lifetime
    (a per-call session build was ~1 OAuth handshake per broker op). All calls run on one event
    loop so the SDK's async client stays bound to a single loop. On any broker exception the
    session is dropped and rebuilt once on the next call.

    **The loop is process-wide (`_shared_loop`), not per-instance.** A module's `get_session` is
    a process-global cached SessionManager, so every adapter in a tick gets the SAME session
    object -- and a tastytrade session's asyncio primitives bind to whichever loop first drives
    them. A per-instance loop therefore broke the moment a tick built a second adapter: adapter #2
    drove adapter #1's cached session on a different loop and the SDK raised `RuntimeError:
    <asyncio.locks.Event ...> is bound to a different event loop`. One cached session must mean
    one loop. Measured on 2026-08-04 in flies: this fired on EVERY live tick and, via the
    half-built state `_ensure` used to leave behind, silently disabled live order placement for
    most of the session -- 8 entries the engine wanted were never submitted.

    Injected, never imported: `get_session()` -> the module's cached session; `designated_account()`
    -> the account number it is designated to trade (None refuses); `live_gates()` -> the unmet
    live gates as a list of strings (empty means a live submit may proceed) -- re-checked on EVERY
    live placement, so a gate flipped mid-session bites on the next order; `serialize` -> the
    module's JSON shaper for SDK objects (the 2026-07-30 regression: forgetting it leaves raw SDK
    objects in the result); `deploy_limit_pct` -> the account deploy governor cap, or None.
    """

    _shared_loop: asyncio.AbstractEventLoop | None = None

    #: The broker functions this adapter drives (`core.broker`'s names and row shapes). Another broker
    #: supplies its own (`core.alpaca.seam`) and keeps the hold, the recovery and the health record.
    _seam: Any = _broker

    def __init__(
        self,
        *,
        get_session: Callable[[], Any],
        designated_account: Callable[[], str | None],
        live_gates: Callable[[], list[str]] | None = None,
        serialize: Callable[[Any], Any] | None = None,
        deploy_limit_pct: float | None = None,
        hold_path: str | os.PathLike | None = None,
        health_path: str | os.PathLike | None = None,
    ):
        self._get_session = get_session
        self._designated_account = designated_account
        self._live_gates = live_gates or (lambda: [])
        self._serialize = serialize
        self._deploy_limit_pct = deploy_limit_pct
        self._session = None
        self._account = None
        self._resolved_for: str | None = None  # the designation `_account` was resolved for
        # Identities whose outcome is unknown (the submit raised AND the read-back failed), and
        # identities the read-back later FOUND at the broker that no caller recorded. Either one
        # refuses every further live submission from this adapter -- see `place`.
        self._unresolved: dict[str, str] = {}
        self._unrecorded: dict[str, dict] = {}
        # The hold OUTLIVES the process when `hold_path` is given (2026-10-08). Each live tick is a
        # short-lived `--once` process, so a hold kept only in memory lifted itself 60 s later and
        # the next tick could submit the duplicate the hold exists to prevent. Loaded here, saved on
        # every change; an unreadable file holds (it cannot show nothing is held).
        self._hold_path = Path(hold_path) if hold_path else None
        self._load_hold()
        # Broker contact, persisted beside the hold (2026-10-08). Every failure here is caught and
        # returned as data -- the seam's job -- so a tick against a dead broker, an expired login or
        # no network exited 0 and read as healthy to the supervisor and the watchdog. This file is
        # the one place an outage leaves a trace: `failing_since` is set by the first failure after
        # a success and cleared by the next success, across ticks (`read_broker_health`).
        if health_path is None and self._hold_path is not None:
            health_path = self._hold_path.with_name(HEALTH_FILENAME)
        self._health_path = Path(health_path) if health_path else None
        self._health = read_broker_health(self._health_path) if self._health_path else {}
        self._health_written = 0.0

    # --- lifecycle -------------------------------------------------------------------------
    def run(self, coro, *, _counts_as_contact: bool = True, timeout: float | None = None):
        """Drive a coroutine on the process-wide loop. Public so a module can run its OWN
        broker-side coroutine (a REST quote refresh, a settlement-print fetch) on the same loop
        the cached session is bound to, without a second adapter."""
        return self._call(coro, _counts_as_contact=_counts_as_contact, timeout=timeout)

    def _call(self, coro, *, _counts_as_contact: bool = True, timeout: float | None = None):
        """`run_on_loop`, with the outcome recorded as broker contact. Callers already treat a raise as
        "no answer", and a timed-out submit is recovered by its identifier (`place`), whose read-back
        has the same deadline."""
        try:
            out = run_on_loop(coro, timeout=timeout)
        except Exception as exc:
            self._note_contact(exc)
            raise
        if _counts_as_contact:
            self._note_contact(None)
        return out

    def _note_contact(self, error: BaseException | None) -> None:
        """Record one broker call's outcome. A success rewrites the file only when it ends a
        failure streak or every 30 s; a failure always does."""
        if self._health_path is None:
            return
        now = datetime.now(UTC)
        h = self._health
        if error is None:
            h["last_ok_at"] = now.isoformat()
            if not h.get("failing_since") and now.timestamp() - self._health_written < 30:
                return
            h["failing_since"], h["failures"] = None, 0
        else:
            h.setdefault("failing_since", None)
            if not h["failing_since"]:
                h["failing_since"] = now.isoformat()
            h["failures"] = int(h.get("failures") or 0) + 1
            h["last_error_at"] = now.isoformat()
            h["last_error"] = f"{type(error).__name__}: {error}"[:300]
        try:
            _jsonio.write_json_atomic(self._health_path, h, indent=None, default=None)
            self._health_written = now.timestamp()
        except OSError:
            pass  # a health note must never break a broker call

    def _ensure(self):
        """Build session+account, or raise having changed nothing.

        Atomic on purpose: the old form assigned `self._session` and then `self._account` on the
        next line, so a raise in between left the adapter half-built -- session set, account None.
        Its guard was `if self._session is None`, so it then considered itself ready forever and
        every later `place()` handed `None` to `core.broker.place_order`, which surfaced as
        `AttributeError: 'NoneType' object has no attribute 'place_order'` rather than as the
        broker error it really was. Locals first, `self` only once both succeed, and the guard
        checks BOTH fields so a half-built adapter repairs itself on the next call.

        **No designated account refuses (2026-10-12).** The docstring always said so, but this
        handed the None straight to `core.broker.resolve_account`, whose last resort is the FIRST
        account on the login -- so a module whose designation was unset, or whose keyring could
        not be read, would have traded whichever account the broker listed first. The designation
        is read on every call, not only on the first: one cleared mid-session refuses the next
        call, and one changed mid-session rebuilds against the new account."""
        try:
            designated = self._designated_account()
        except Exception as exc:  # noqa: BLE001 -- unreadable is unset: refuse, never guess
            self._reset()
            raise AccountNotDesignated(
                f"designated account unreadable ({type(exc).__name__}: {exc})"
            ) from exc
        if not designated:
            self._reset()
            raise AccountNotDesignated("no designated account -- refusing rather than default to the first")
        if self._session is not None and self._account is not None and self._resolved_for == designated:
            return
        try:
            session = self._get_session()
        except Exception as exc:  # an expired login or no network fails here, before any call
            self._note_contact(exc)
            self._reset()
            raise
        try:
            # Its failure is recorded; its success is not proof of health -- an account lookup that
            # works while every orders call fails would otherwise clear the streak each tick.
            account = self._call(self._seam.resolve_account(session, designated), _counts_as_contact=False)
        except Exception:
            self._reset()
            raise
        self._session, self._account, self._resolved_for = session, account, designated

    def _reset(self):
        self._session = None
        self._account = None
        self._resolved_for = None

    def _designation_refusal(self) -> dict | None:
        """The refusal `place`/`replace` return for an undesignated adapter, checked BEFORE the
        submit path: raised inside it, the refusal would read as a failed submit and start the
        uncertain-outcome hold over an order that was never sent."""
        try:
            designated = self._designated_account()
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"designated account unreadable ({type(exc).__name__}: {exc})"}
        if not designated:
            return {
                "ok": False,
                "error": "no designated account -- refusing rather than default to the first",
            }
        return None

    def _load_hold(self) -> None:
        if self._hold_path is None or not self._hold_path.exists():
            return
        try:
            doc = json.loads(self._hold_path.read_text(encoding="utf-8"))
            self._unresolved = dict(doc.get("unresolved") or {})
            self._unrecorded = dict(doc.get("unrecorded") or {})
        except (OSError, ValueError) as exc:
            # Fail closed: a hold file that cannot be read may be hiding an unresolved submission.
            self._unresolved = {"<unreadable hold file>": f"{type(exc).__name__}: {exc}"}

    def _save_hold(self) -> None:
        if self._hold_path is None:
            return
        if not self._unresolved and not self._unrecorded:
            self._hold_path.unlink(missing_ok=True)
            return
        _jsonio.write_json_atomic(
            self._hold_path,
            {"unresolved": self._unresolved, "unrecorded": self._unrecorded},
            indent=None,
            default=str,
        )

    @property
    def session(self):
        self._ensure()
        return self._session

    @property
    def account(self):
        self._ensure()
        return self._account

    # --- submission ------------------------------------------------------------------------
    def place(self, spec: dict, live: bool) -> dict:
        """Build and submit `spec` (dry-run unless `live`). A live submit re-checks the module's
        gates first. The result is core.broker's, with `order_id` extracted when one came back.
        Any broker exception is surfaced as `{ok: False, error}` and the session rebuilt next call.

        **Every live submission carries an `external_identifier`, and an uncertain outcome is
        recovered by it (2026-09-17).** tastytrade does not deduplicate retries and has no
        idempotency header: a timeout or a 5xx after the broker has accepted the order looks, from
        here, exactly like a failure before it, and a caller that resubmits on that has placed the
        same order twice. So the seam stamps its own identity on the order before submitting (the
        spec's `external_identifier` if the module supplied one, else one minted here), and when
        the live submit raises it reads back today's orders -- terminal ones included, since the
        order may have filled in the meantime -- and, finding that identity, returns the placement
        as OK with the broker's order id and `recovered: True`. Only when nothing at the broker
        carries the identity is the raise reported as a failure. The identity rides on the result
        as `external_identifier` so a ledger can store it beside the order id.

        **An outcome that could not be read back holds the adapter (2026-09-17).** tastytrade's
        retry protocol is: never resubmit until a read of today's orders has shown the identity
        absent. When the submit raised and the read-back raised too, this adapter knows neither
        whether the order exists nor that it does not, so it reports `{ok: False, uncertain:
        True}` and REFUSES every later live submission until a read succeeds. If that read finds
        the identity absent, the hold lifts and the new submission proceeds. If it finds the
        order -- placed, and recorded nowhere, because the caller was told it failed -- the
        adapter keeps refusing, naming the order, until `acknowledge()` is called for it: a live
        order this process cannot account for is a human's call, and a loop that kept placing
        beside it would be the duplicate the protocol exists to prevent. Dry runs are never
        held; they place nothing."""
        refused = self._designation_refusal()
        if refused is not None:
            return refused
        if live:
            unmet = self._live_gates()
            if unmet:
                return {"ok": False, "error": "live submission gated", "unmet_gates": list(unmet)}
            held = self._resolve_held()
            if held is not None:
                return held
        ext = str(spec.get("external_identifier") or f"cp-{uuid.uuid4().hex}")
        spec = {**spec, "external_identifier": ext}
        try:
            self._ensure()
            order = self._seam.build_order(spec)
            result = self._call(
                self._seam.place_order(
                    self._account,
                    self._session,
                    order,
                    live=live,
                    serialize=self._serialize,
                    deploy_limit_pct=self._deploy_limit_pct,
                )
            )
        except Exception as exc:  # noqa: BLE001 -- surfaced to the caller, session rebuilt next call
            self._reset()
            if live:
                recovered, read_ok = self._recover(ext)
                if recovered is not None:
                    return {
                        "ok": True,
                        "dry_run": False,
                        "recovered": True,
                        "order_id": str(recovered["order_id"]),
                        "external_identifier": ext,
                        "response": recovered,
                        "error": (
                            f"submit raised {type(exc).__name__}: {exc}; "
                            "order found at the broker by its identifier"
                        ),
                    }
                if not read_ok:
                    self._unresolved[ext] = f"{type(exc).__name__}: {exc}"
                    self._save_hold()
                    return {
                        "ok": False,
                        "uncertain": True,
                        "error": (
                            f"{type(exc).__name__}: {exc}; and today's orders could not be read back, so "
                            f"whether {ext} was placed is unknown -- held; no live submission until a read "
                            "resolves it"
                        ),
                        "external_identifier": ext,
                    }
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}", "external_identifier": ext}
        result["external_identifier"] = ext
        oid = order_id_of(result)
        if oid is not None:
            result["order_id"] = oid
        return result

    def _recover(self, external_identifier: str) -> tuple[dict | None, bool]:
        """`(today's order carrying the identity or None, whether the read succeeded)`. Absent
        and unreadable are different answers -- only the first permits a resubmission -- so a
        read that itself fails is `(None, False)`, never a phantom absence."""
        try:
            self._ensure()
            return self._find_submitted([external_identifier]).get(external_identifier), True
        except Exception:  # noqa: BLE001
            self._reset()
            return None, False

    def _find_submitted(self, identifiers: list[str]) -> dict[str, dict]:
        """`{identifier: order row}` for those of `identifiers` the broker has an order for, terminal
        ones included. Raises when it cannot be read: absent is a claim a resubmission rests on."""
        orders = self._call(self._seam.orders_today(self._account, self._session))
        return {
            o["external_identifier"]: o
            for o in orders
            if o.get("external_identifier") in identifiers and o.get("order_id") is not None
        }

    def _resolve_held(self) -> dict | None:
        """Resolve every held identity against one read of today's orders. Returns the refusal
        to hand back in place of a submission, or None when nothing holds the adapter."""
        if self._unresolved:
            try:
                self._ensure()
                by_ext = self._find_submitted(list(self._unresolved))
            except Exception as exc:  # noqa: BLE001
                self._reset()
                return {
                    "ok": False,
                    "uncertain": True,
                    "error": (
                        f"prior submission(s) {sorted(self._unresolved)} unresolved and today's orders "
                        f"still unreadable ({type(exc).__name__}: {exc}) -- refusing to submit"
                    ),
                    "unresolved": sorted(self._unresolved),
                }
            for ext in list(self._unresolved):
                found = by_ext.get(ext)
                if found is not None:
                    self._unrecorded[ext] = found
                del self._unresolved[ext]
            self._save_hold()
        if self._unrecorded:
            listing = ", ".join(f"{ext} -> order {o.get('order_id')}" for ext, o in self._unrecorded.items())
            return {
                "ok": False,
                "unrecorded": {ext: str(o.get("order_id")) for ext, o in self._unrecorded.items()},
                "error": (
                    "prior submission(s) reported failed were FOUND at the broker, recorded nowhere: "
                    f"{listing} -- refusing every live submission until acknowledged"
                ),
            }
        return None

    def acknowledge(self, external_identifier: str) -> bool:
        """Lift the hold on an unrecorded order a caller has now accounted for (recorded, or
        cancelled at the broker by a human). True if it was held."""
        held = self._unrecorded.pop(external_identifier, None) is not None
        self._save_hold()
        return held

    @property
    def held(self) -> dict:
        """What currently refuses live submissions: `{unresolved: [...], unrecorded: {ext: order_id}}`."""
        return {
            "unresolved": sorted(self._unresolved),
            "unrecorded": {ext: str(o.get("order_id")) for ext, o in self._unrecorded.items()},
        }

    def trading_status(self) -> dict:
        """The designated account's restrictions and day-trade standing (`core.broker.trading_status`).
        Raises on failure: its caller blocks entries on an unreadable status, never assumes one."""
        try:
            self._ensure()
            return self._call(self._seam.trading_status(self._account, self._session))
        except Exception:
            self._reset()
            raise

    def orders_today(self) -> list[dict]:
        """Every order placed today, terminal ones included, each with its external identifier."""
        try:
            self._ensure()
            return self._call(self._seam.orders_today(self._account, self._session))
        except Exception:
            self._reset()
            raise

    def replace(self, order_id: str, spec: dict, live: bool) -> dict:
        """Replace a working order with `spec`, on the same gated, governed path as `place`."""
        refused = self._designation_refusal()
        if refused is not None:
            return {**refused, "order_id": order_id}
        if live:
            unmet = self._live_gates()
            if unmet:
                return {"ok": False, "error": "live submission gated", "unmet_gates": list(unmet)}
        try:
            self._ensure()
            order = self._seam.build_order(spec)
            return self._call(
                self._seam.replace_order(
                    self._account,
                    self._session,
                    order_id,
                    order,
                    live=live,
                    serialize=self._serialize,
                    deploy_limit_pct=self._deploy_limit_pct,
                )
            )
        except Exception as exc:  # noqa: BLE001
            self._reset()
            return {"ok": False, "order_id": order_id, "error": f"{type(exc).__name__}: {exc}"}

    # --- order lifecycle -------------------------------------------------------------------
    def status(self, order_id: str) -> dict:
        try:
            self._ensure()
            return self._call(self._seam.order_status(self._account, self._session, order_id))
        except Exception as exc:  # noqa: BLE001
            self._reset()
            return {"order_id": order_id, "status": None, "error": f"{type(exc).__name__}: {exc}"}

    def cancel(self, order_id: str) -> dict:
        try:
            self._ensure()
            return self._call(self._seam.cancel_order(self._account, self._session, order_id))
        except Exception as exc:  # noqa: BLE001
            self._reset()
            return {"ok": False, "order_id": order_id, "error": f"{type(exc).__name__}: {exc}"}

    def rest_quotes(
        self,
        *,
        options=(),
        indices=(),
        timeout_seconds: float = 10.0,
        max_age_seconds: float = _broker.REST_QUOTE_MAX_AGE_SECONDS,
    ) -> dict:
        """`core.broker.rest_quotes` on this adapter's session: the price path that does not go
        through DXLink, for managing a position when the stream is down. Fails closed to empty maps
        on any error or after `timeout_seconds`, which the caller treats as "no price" -- never as
        a reason to reuse an older one. `max_age_seconds` stays at the default for anything that
        manages a position; only a by-hand price check (`core.quotes` off-hours) widens it."""
        empty = {"options": {}, "indices": {}}
        try:
            self._ensure()
            return self._call(
                asyncio.wait_for(
                    self._seam.rest_quotes(
                        self._session,
                        options=list(options),
                        indices=list(indices),
                        max_age_seconds=max_age_seconds,
                    ),
                    timeout_seconds,
                )
            )
        except Exception:  # noqa: BLE001 -- fail-closed, see docstring
            self._reset()
            return empty

    def working_orders(self) -> list[dict]:
        """Drops the session on any error, then **re-raises** -- deliberately not the `return []`
        every sibling here uses. In flies this was the one method with no try/except at all,
        which made it the leak that poisoned the adapter: the orphan sweep calls it first on
        every tick and catches its own exceptions, so a raise here escaped without ever running
        `_reset()`, and the half-built adapter it left behind is what broke `place()` later in
        the SAME tick.

        It re-raises rather than failing closed to `[]` because this caller's failure must stay
        LOUD: swallowing the error into an empty list would render as a clean 'no orphans', which
        is precisely the sweep reporting success on a check it never performed. `[]` is the one
        return value this method must never invent."""
        try:
            self._ensure()
            return self._call(self._seam.working_orders(self._account, self._session))
        except Exception:
            self._reset()
            raise

    def wait_for_order_alerts(self, order_ids: Iterable[str], timeout_seconds: float) -> list[dict]:
        """Block (up to `timeout_seconds`) for PUSHED fill/cancel/reject updates on `order_ids`
        via the account-alert websocket. Same row shape as `.status()`. Fails closed to `[]` on
        any error -- the caller's own heartbeat poll is the safety net that makes this an
        optimization, not a dependency."""
        try:
            self._ensure()
            return self._call(
                self._seam.wait_for_order_alerts(
                    self._session, self._account, set(order_ids), timeout_seconds
                ),
                timeout=timeout_seconds + CALL_TIMEOUT_SECONDS,  # listening IS the call; bound past it
            )
        except Exception:  # noqa: BLE001
            self._reset()
            return []

    def positions(self) -> list[dict] | None:
        """The account's open positions (`core.broker.positions`), or None when they could not be
        read. Fails closed the way `history` does, and never returns `[]` for a failure: an empty list
        means the account holds nothing, which is a claim a caller may act on."""
        try:
            self._ensure()
            return self._call(self._seam.positions(self._account, self._session))
        except Exception:  # noqa: BLE001 -- fail-closed, see docstring
            self._reset()
            return None

    def cash_funds(self) -> dict | None:
        """The account's margin-or-cash kind and cash figures (`core.broker.cash_funds`), or None when
        they could not be read. Fails closed like `positions`: None is unknown, never no cash."""
        try:
            self._ensure()
            return self._call(self._seam.cash_funds(self._account, self._session))
        except Exception:  # noqa: BLE001 -- fail-closed, see docstring
            self._reset()
            return None

    def history(self, trade_date: str, symbol: str | None = None) -> tuple[list[dict] | None, str | None]:
        """Real broker transactions for one session (the fee-reconciliation source of truth).
        Fails closed: any error returns `(None, reason)`, which a caller treats as "try again
        next tick" -- never a reason to reconcile from an empty or partial list."""
        try:
            self._ensure()
            d = date.fromisoformat(trade_date)
            transactions = self._call(
                self._seam.transaction_history(
                    self._account, self._session, start_date=d, underlying_symbol=symbol
                )
            )
            return transactions, None
        except Exception as exc:  # noqa: BLE001 -- fail-closed, see docstring
            self._reset()
            return None, f"{type(exc).__name__}: {exc}"


# --------------------------------------------------------------------------- sweeps and watches
HEALTH_FILENAME = "live_broker_health.json"


def read_broker_health(path: str | os.PathLike) -> dict:
    """The persisted broker-contact record (`{last_ok_at, failing_since, failures, last_error_at,
    last_error}`), or {} when there is none or it cannot be read -- for status surfaces and the
    watchdog, which never talk to the broker."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def read_hold(path: str | os.PathLike) -> dict:
    """What a persisted hold holds, from the file alone -- for status surfaces, which never talk to
    the broker. `{unresolved: [...], unrecorded: {ext: order_id}}`; empty lists when nothing is held,
    and an unreadable file reported as held (it cannot show that nothing is)."""
    p = Path(path)
    if not p.exists():
        return {"unresolved": [], "unrecorded": {}}
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"unresolved": [f"<unreadable hold file: {type(exc).__name__}>"], "unrecorded": {}}
    return {
        "unresolved": sorted(doc.get("unresolved") or {}),
        "unrecorded": {
            ext: str((o or {}).get("order_id")) for ext, o in (doc.get("unrecorded") or {}).items()
        },
    }


def orphans(broker: Any, known_order_ids: Iterable[Any]) -> list[dict]:
    """Working orders at the broker that `known_order_ids` (the ledger's) does not contain.

    Broker truth against ledger belief, first thing on every live tick. Raises what
    `working_orders` raises: a sweep that cannot run must not report 'no orphans'."""
    known = {str(k) for k in known_order_ids if k is not None}
    return [o for o in broker.working_orders() if str(o.get("order_id")) not in known]


KNOWN_ORDERS_DIRNAME = "live_known_orders"


def _known_orders_dir() -> Path:
    from cherrypick.core import home as _home

    return _home.state_dir() / KNOWN_ORDERS_DIRNAME


def publish_known_orders(module: str, order_ids: Iterable[Any], *, now_iso: str) -> None:
    """Write `module`'s ledger order ids where every other live loop's sweep can read them
    (`state/live_known_orders/<module>.json`). Best-effort: a failed write costs the other loops
    a false orphan -- which blocks their entries, the safe direction -- never a missed one."""
    try:
        target = _known_orders_dir() / f"{module}.json"
        ids = sorted({str(i) for i in order_ids if i is not None})
        _jsonio.write_json_atomic(
            target, {"module": module, "at": now_iso, "order_ids": ids}, indent=None, default=None
        )
    except OSError:
        pass


def other_modules_known_orders(module: str) -> set[str]:
    """Every order id another live loop has published (`publish_known_orders`), excluding
    `module`'s own. An unreadable file contributes nothing."""
    out: set[str] = set()
    try:
        files = list(_known_orders_dir().glob("*.json"))
    except OSError:
        return out
    for f in files:
        if f.stem == module:
            continue
        try:
            out.update(str(i) for i in json.loads(f.read_text(encoding="utf-8")).get("order_ids") or [])
        except (OSError, ValueError, AttributeError):
            continue
    return out


def read_known_orders() -> tuple[dict[str, dict[str, Any]], str | None]:
    """Every live loop's published order ids (`publish_known_orders`), per module:
    `{module: {"at": iso | None, "order_ids": [...]}}`, and an error string when the folder itself
    cannot be listed. For readers outside the loops (manage's 0DTE view, 2026-11-03), which need to
    tell a loop's order from a hand-placed one by the loops' own belief. An unreadable file is listed
    with `error` instead of ids, so a reader can say which loop it could not hear from."""
    out: dict[str, dict[str, Any]] = {}
    folder = _known_orders_dir()
    if not folder.exists():
        return out, None
    try:
        files = sorted(folder.glob("*.json"))
    except OSError as exc:
        return out, f"{type(exc).__name__}: {exc}"
    for f in files:
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
            out[f.stem] = {"at": doc.get("at"), "order_ids": [str(i) for i in doc.get("order_ids") or []]}
        except (OSError, ValueError, AttributeError) as exc:
            out[f.stem] = {"at": None, "order_ids": [], "error": f"{type(exc).__name__}: {exc}"}
    return out, None


def sweep_orphans(
    broker: Any,
    known_order_ids: Iterable[Any],
    *,
    symbol: str,
    path: str | Path,
    now_iso: str,
    log: Callable[[str], None],
    module: str | None = None,
) -> int | None:
    """The live tick's orphan sweep, first thing every tick: broker truth against ledger belief.

    The one crash window nothing else covers is a tick dying between a successful place and the DB
    write, which leaves a real order resting at the broker with no ledger row. Any working order the
    ledger has never heard of is persisted to `path` (which `--status` reports and the watchdog
    raises on) and logged loudly. Detection only: cancelling an order this process cannot account
    for is a human's call, made with the broker UI open.

    Returns the orphan count, or **None when the sweep could not look** (the broker read raised, or
    the broker offers no `working_orders` at all). Unknown is not zero, and the callers block new
    entries on it.

    Scoped to `symbol`, because the account is not exclusively the loop's: a resting order in
    another underlying (manual trading, another module) is real and none of this sweep's business.
    An order whose underlying is **unknown** (`None`) is kept. It could be ours, and counting it
    blocks this loop's entries until a person looks, which is the safe direction for a live gate.
    Dropping it would let the tick place a second order beside one nothing recorded. bwb always
    kept it; flies dropped it until this fold (2026-10-12).

    `module` (2026-10-14): the loops share an account AND an underlying -- flies, bwb and MEIC all
    trade SPX -- so one loop's resting order was another's orphan, and a loop that found one blocked
    its own entries. Given its name, a loop publishes its own ids (`publish_known_orders`) and
    counts every other loop's as known. Without it the sweep is the ledger's alone, as before."""
    known = [str(k) for k in known_order_ids if k is not None]
    if module:
        publish_known_orders(module, known, now_iso=now_iso)
        known = [*known, *other_modules_known_orders(module)]
    try:
        found = orphans(broker, known)
    except Exception as exc:  # noqa: BLE001 -- a failed sweep must not break the tick
        log(f"orphan sweep failed ({type(exc).__name__}: {exc}) -- will retry next tick")
        return None  # unknown -- and unknown blocks the entry
    found = [o for o in found if o.get("underlying_symbol") in (None, symbol)]
    try:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "w", encoding="utf-8") as f:
            json.dump({"at": now_iso, "orphans": found}, f)
    except OSError:
        pass
    if found:
        log(
            f"ORPHANED ORDERS at the broker, unknown to the ledger: {[o.get('order_id') for o in found]} "
            "-- a placement was recorded nowhere (or another system is trading this account). "
            "Review in the broker UI before any further arming."
        )
    return len(found)


def read_orphans(path: str | Path) -> list[dict]:
    """The last sweep's orphans, as persisted by `sweep_orphans`; [] when there is no readable file."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f).get("orphans", [])
    except (OSError, ValueError):
        return []


def watch(
    broker: Any,
    pending: dict[str, Any],
    *,
    deadline: float,
    poll_seconds: float,
    heartbeat_seconds: float,
    clock: Callable[[], float],
    sleep: Callable[[float], None],
    touched: Callable[[str, Any], bool] | None = None,
    alerts: Callable[[set[str], float], Iterable[dict]] | None = None,
    on_status: Callable[[str, Any, dict], bool],
) -> int:
    """The fill-watch loop. `pending` maps order id -> the caller's own handle (a position row);
    `on_status(order_id, handle, status)` receives each fresh status row and returns True when
    that order is resolved (filled or terminal) and should stop being watched. Returns how many
    were resolved.

    Cache-gated on purpose (streamer before API): an order is polled EARLY only when `touched`
    says the cached market touched its working limit, or a pushed alert (from `alerts`, the
    module's daemon inbox or the websocket) named it; otherwise it is polled on the heartbeat. A
    push is treated exactly like a cache touch -- still confirmed through `.status()`, never a
    second, divergent write path. This is the flies watcher's loop with its two predicates
    injected, so the next module gets the same behaviour without the same 150 lines."""
    start = clock()
    last_poll: dict[str, float] = {}
    resolved = 0
    while pending and clock() < deadline:
        ids = set(pending)
        alerted: set[str] = set()
        if alerts is not None:
            try:
                alerted = {str(a.get("order_id")) for a in (alerts(ids, poll_seconds) or [])}
            except Exception:  # noqa: BLE001 -- an alert source is an accelerator, never a dependency
                alerted = set()
        for oid in list(pending):
            handle = pending[oid]
            hit = True if touched is None else bool(touched(oid, handle))
            hit = hit or oid in alerted
            due = clock() - last_poll.get(oid, start) >= heartbeat_seconds
            if not hit and not due:
                continue
            last_poll[oid] = clock()
            status = broker.status(oid)
            if on_status(oid, handle, status):
                resolved += 1
                del pending[oid]
        if pending:
            remaining = deadline - clock()
            if remaining > 0:
                sleep(min(poll_seconds, remaining))
    return resolved
