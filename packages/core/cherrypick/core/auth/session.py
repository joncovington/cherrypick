"""Lazy tastytrade OAuth session management (parameterized).

Unifies MEICAgent's thread-local session and EarningsAgent's process-global session. The only real
difference was caching scope, so `thread_local` is a constructor flag:

  - thread_local=True  (MEIC): the streamer daemon runs the DXLink connection on the main thread's
    event loop and a REST poller on a separate thread with its own loop; tastytrade's Session holds an
    httpx.AsyncClient bound to whichever loop first uses it, so a session-per-thread keeps each bound
    to a single loop (sharing one would silently hang awaits from the second loop).
  - thread_local=False (Earnings): short-lived `tt.py` subprocesses with no daemon — one process-wide
    cached session is sufficient.

The broker session is built lazily and via an injectable factory, so this module imports (and unit
tests) without `tastytrade` installed and without a live network/auth — honoring the suite invariant
that core code never forces a network dependency at import time.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from .credentials import CLIENT_SECRET, REFRESH_TOKEN, CredentialError, CredentialStore
from .dead import BrokerAuthDead, BrokerOutage

# A factory turns (client_secret, refresh_token, is_test) into a broker session object.
SessionFactory = Callable[[str, str, bool], Any]

_log = logging.getLogger("cherrypick.core.auth.session")

#: The scope every session asks the token endpoint for. The OAuth refresh grant narrows the minted
#: access token to the scopes the request names, and the tastytrade SDK's own `refresh` names none
#: -- the broker then issues a READ-ONLY token, and every order (a dry run included) is refused
#: `403 Token has insufficient scopes`. Asking for `read trade` is what lets the suite's one
#: submission seam place an order; a read-only refresh token refuses it and falls back below.
TRADE_SCOPE = "read trade"


def _token_request_body(client_secret: str, refresh_token: str, scope: str | None = None) -> dict[str, str]:
    """The `/oauth/token` refresh body, with its scope when one is asked for. Pulled out so the
    scope the session requests is a pure, testable value rather than a line inside an SDK copy."""
    body = {
        "grant_type": "refresh_token",
        "client_secret": client_secret,
        "refresh_token": refresh_token,
    }
    if scope:
        body["scope"] = scope
    return body


#: The statuses with which the token endpoint refuses a scope the grant does not hold: OAuth's
#: `invalid_scope` is a 400, and the broker may also answer 401 or 403. Anything else (a 429, a 5xx)
#: is not a refusal of the scope and must not mint a read-only token for a trade-capable grant.
_SCOPE_REFUSED = frozenset({400, 401, 403})


def _scope_refused(status_code: int, error_text: str) -> bool:
    """Whether a scoped refresh was refused because the grant lacks the scope, so the plain body is
    retried. The status alone is not enough: an expired or revoked refresh token or a wrong client
    secret answers 400 or 401 too, and must raise from the first call with its own error rather
    than be logged as read-only. So the error must also name the scope, as `invalid_scope` and
    `insufficient scopes` do (the console's probe reads the same word). A transient error raises
    too: the next refresh asks for the trade scope again."""
    return status_code in _SCOPE_REFUSED and "scope" in error_text.lower()


def _error_text(response: Any) -> str:
    """The token endpoint's error body as text, for `_scope_refused`; empty when there is none."""
    try:
        return json.dumps(response.json())
    except Exception:  # noqa: BLE001 -- a body we cannot parse names no scope
        return str(getattr(response, "text", "") or "")


def _raise_for_token_response(
    response: Any, outage: type[Exception] = BrokerOutage, dead: type[Exception] = BrokerAuthDead
) -> None:
    """Name an outage or a dead login from the token endpoint's answer, before the SDK's
    `validate_response` turns both into one `Couldn't parse response` error.

    A 5xx, or a non-2xx body that is not JSON (the HTML page the broker served through the
    2026-12-23 reset), raises `BrokerOutage`; a body naming `invalid_grant` raises `BrokerAuthDead`
    with the body in its text. Anything else returns, and the SDK raises as it always has. The session
    passes subclasses that are also the SDK's `TastytradeError`, so a caller catching that still does."""
    status = int(getattr(response, "status_code", 0) or 0)
    if 200 <= status < 300:
        return
    try:
        body = response.json()
    except Exception:  # noqa: BLE001 -- an unparsable body is the outage signal itself
        body = None
    text = json.dumps(body) if body is not None else str(getattr(response, "text", "") or "")
    if "invalid_grant" in text:
        raise dead(f"HTTP {status}: {text[:300]}")
    if status >= 500 or body is None:
        raise outage(f"HTTP {status}: {text[:300]}")


def user_agent() -> str:
    """`product/version`, which tastytrade asks every client to send on the REST calls that mint
    its tokens (developer.tastytrade.com/docs/concepts/streaming). The SDK sends none of its own,
    so without this the broker sees `python-httpx/x.y` -- a library, not a product."""
    try:
        from importlib.metadata import version

        return f"cherrypick/{version('cherrypick-core')}"
    except Exception:  # noqa: BLE001 -- an uninstalled checkout still identifies itself
        return "cherrypick/0"


def brand_session(session: Any) -> Any:
    """Stamp the suite's User-Agent on the session's HTTP client. Every token mint and refresh
    goes through that one client (`Session.refresh` builds its /oauth/token request on it), so
    stamping it once at construction covers them all; a session without such a client (a test
    double) is returned untouched."""
    client = getattr(session, "_client", None)
    headers = getattr(client, "headers", None)
    if headers is not None:
        try:
            headers["User-Agent"] = user_agent()
        except Exception:  # noqa: BLE001 -- a header we cannot set must not cost the session
            pass
    return session


def _default_session_factory(client_secret: str, refresh_token: str, is_test: bool) -> Any:
    # Imported lazily so core imports without the broker SDK.
    from tastytrade import Session
    from tastytrade.utils import TastytradeError, validate_response

    class _Outage(BrokerOutage, TastytradeError):
        pass

    class _Dead(BrokerAuthDead, TastytradeError):
        pass

    class _TradeScopedSession(Session):
        """The SDK's session, refreshing with the trade scope the SDK itself never asks for.

        Same lock, same one client, same token fields as `Session.refresh`; only the scope differs.
        A refresh token that is genuinely read-only refuses the trade scope (`_scope_refused`), so
        the plain SDK body is retried -- read-only modules keep working and only a trade-capable
        grant mints a token the order endpoints accept. The refusal is remembered for the session,
        so it is logged once and later refreshes send the plain body alone; a session holds one
        refresh token, and a grant given `trade` later is stored as a new one. Any other error
        raises as the SDK's own refresh would, rather than degrading to read-only.
        """

        #: Set once the token endpoint has refused the trade scope for this session's grant.
        read_only_grant = False

        async def _request_token(self, scope: str | None) -> Any:
            request = self._client.build_request(
                "POST",
                "/oauth/token",
                json=_token_request_body(self.provider_secret, self.refresh_token, scope),
            )
            # Don't send the Authorization header for this request (the SDK's own rule).
            request.headers.pop("Authorization", None)
            return await self._client.send(request)

        async def refresh(self, force: bool = False) -> None:
            if not force and time.time() < self.session_expiration - 60:
                return
            async with self._lock:
                if not force and time.time() < self.session_expiration - 60:
                    return
                if self.read_only_grant:
                    response = await self._request_token(None)
                else:
                    response = await self._request_token(TRADE_SCOPE)
                    if _scope_refused(response.status_code, _error_text(response)):
                        self.read_only_grant = True
                        _log.warning(
                            "token endpoint refused scope %r (HTTP %s: %s); "
                            "refreshing read-only, so orders will be refused",
                            TRADE_SCOPE,
                            response.status_code,
                            _error_text(response)[:200],
                        )
                        response = await self._request_token(None)
                _raise_for_token_response(response, _Outage, _Dead)
                validate_response(response)
                data = response.json()
                self.session_token = data["access_token"]
                self.session_expiration = time.time() + data.get("expires_in", 900)
                self._client.headers.update({"Authorization": f"Bearer {self.session_token}"})

    return brand_session(_TradeScopedSession(client_secret, refresh_token, is_test=is_test))


def probe_login(
    client_secret: str, refresh_token: str, *, factory: SessionFactory | None = None, is_test: bool = False
) -> dict[str, str | None]:
    """One forced token refresh with these values: `{"class": "ok"|"auth_dead"|"outage"|"other",
    "error": text or None}`. The values never appear in the answer; the error is the broker's text,
    trimmed. The pre-open login check and `rotate` both ask this before trusting a login."""
    import asyncio

    from .dead import error_class

    session = (factory or _default_session_factory)(client_secret, refresh_token, is_test)

    async def _go() -> None:
        try:
            await session.refresh(force=True)
        finally:
            closer = getattr(session, "close", None) or getattr(
                getattr(session, "_client", None), "aclose", None
            )
            if closer is not None:
                try:
                    await closer()
                except Exception:  # noqa: BLE001 -- closing a probe's client never decides its answer
                    pass

    try:
        asyncio.run(_go())
    except Exception as exc:  # noqa: BLE001 -- every failure is an answer here
        text = str(exc).replace(client_secret, "****").replace(refresh_token, "****")
        return {"class": error_class(exc), "error": text[:300]}
    return {"class": "ok", "error": None}


class SessionManager:
    def __init__(
        self,
        credentials: CredentialStore,
        thread_local: bool = False,
        session_factory: SessionFactory | None = None,
        is_test: bool = False,
    ):
        self._creds = credentials
        self._thread_local = thread_local
        self._factory = session_factory or _default_session_factory
        self._is_test = is_test
        self._local = threading.local() if thread_local else None
        self._global_session: Any = None

    def _get_cached(self) -> Any:
        if self._thread_local:
            return getattr(self._local, "session", None)
        return self._global_session

    def _set_cached(self, session: Any) -> None:
        if self._thread_local:
            self._local.session = session
        else:
            self._global_session = session

    def get_session(self) -> Any:
        """Return a cached OAuth session, building it on first use (per-thread or process-wide)."""
        session = self._get_cached()
        if session is None:
            missing = self._creds.missing_secrets()
            if missing:
                raise CredentialError(
                    f"Missing credentials: {', '.join(missing)}. "
                    "Run your module's `secrets_set` command to store them."
                )
            client_secret = self._creds.get_secret(CLIENT_SECRET)
            refresh_token = self._creds.get_secret(REFRESH_TOKEN)
            session = self._factory(client_secret, refresh_token, self._is_test)
            self._set_cached(session)
        return session

    def reset_session(self) -> None:
        self._set_cached(None)
