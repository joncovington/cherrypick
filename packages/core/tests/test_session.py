"""Tests for cherrypick.core.auth.session.SessionManager (injected factory, no broker/network)."""

import asyncio
import threading

import pytest

from cherrypick.core.auth import (
    CLIENT_SECRET,
    REFRESH_TOKEN,
    CredentialError,
    CredentialStore,
    SessionManager,
)


class _Counter:
    """A session factory that returns a fresh sentinel per call and counts calls."""

    def __init__(self):
        self.calls = 0

    def __call__(self, client_secret, refresh_token, is_test):
        self.calls += 1
        return {"id": self.calls, "cs": client_secret, "rt": refresh_token, "is_test": is_test}


@pytest.fixture
def store_with_secrets(mem_keyring):
    store = CredentialStore("meicagent")
    store.set_secret(CLIENT_SECRET, "cs-value")
    store.set_secret(REFRESH_TOKEN, "rt-value")
    return store


def test_builds_once_and_caches(store_with_secrets):
    factory = _Counter()
    mgr = SessionManager(store_with_secrets, thread_local=False, session_factory=factory)
    s1 = mgr.get_session()
    s2 = mgr.get_session()
    assert s1 is s2
    assert factory.calls == 1
    assert s1["cs"] == "cs-value" and s1["rt"] == "rt-value" and s1["is_test"] is False


def test_reset_forces_rebuild(store_with_secrets):
    factory = _Counter()
    mgr = SessionManager(store_with_secrets, session_factory=factory)
    mgr.get_session()
    mgr.reset_session()
    mgr.get_session()
    assert factory.calls == 2


def test_missing_credentials_raises(mem_keyring):
    empty = CredentialStore("meicagent")  # nothing stored
    mgr = SessionManager(empty, session_factory=_Counter())
    with pytest.raises(CredentialError):
        mgr.get_session()


def test_is_test_flag_passthrough(store_with_secrets):
    factory = _Counter()
    mgr = SessionManager(store_with_secrets, session_factory=factory, is_test=True)
    assert mgr.get_session()["is_test"] is True


def test_process_global_shares_one_session_across_threads(store_with_secrets):
    factory = _Counter()
    mgr = SessionManager(store_with_secrets, thread_local=False, session_factory=factory)
    results = {}

    def worker(name):
        results[name] = mgr.get_session()

    threads = [threading.Thread(target=worker, args=(f"t{i}",)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    # One shared session across all threads.
    assert factory.calls == 1
    assert len({id(v) for v in results.values()}) == 1


def test_thread_local_builds_one_session_per_thread(store_with_secrets):
    factory = _Counter()
    mgr = SessionManager(store_with_secrets, thread_local=True, session_factory=factory)
    results = {}

    def worker(name):
        results[name] = mgr.get_session()

    threads = [threading.Thread(target=worker, args=(f"t{i}",)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    # A distinct session per thread.
    assert factory.calls == 4
    assert len({id(v) for v in results.values()}) == 4


# --------------------------------------------------------------------------- User-Agent (2026-09-17)
def test_the_default_factory_brands_the_token_client_with_product_slash_version():
    """tastytrade asks for `User-Agent: product/version` on the calls that mint tokens. Shown to
    fail: with the stamp removed the client keeps httpx's own library string."""
    from cherrypick.core.auth import session as session_mod

    class _Client:
        headers = {"User-Agent": "python-httpx/0.28.1", "Accept": "application/json"}

    class _Session:
        _client = _Client()

    out = session_mod.brand_session(_Session())
    ua = out._client.headers["User-Agent"]
    product, _, version = ua.partition("/")
    assert product == "cherrypick" and version and " " not in ua
    assert out._client.headers["Accept"] == "application/json"  # nothing else touched
    # a session with no HTTP client (a test double) is returned untouched, not rejected
    assert session_mod.brand_session({"stub": True}) == {"stub": True}


# --------------------------------------------------------------------------- trade scope
class _Response:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class _Request:
    def __init__(self):
        self.headers = {"Authorization": "Bearer old"}


class _Client:
    """Records each `/oauth/token` body and replays prepared responses."""

    def __init__(self, responses):
        self.bodies = []
        self.headers = {}
        self._responses = list(responses)

    def build_request(self, method, url, json):
        self.bodies.append(json)
        return _Request()

    async def send(self, request):
        return self._responses.pop(0)


class _Lock:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


def _session_with(client):
    pytest.importorskip("tastytrade")
    from cherrypick.core.auth import session as session_mod

    session = session_mod._default_session_factory("cs-value", "rt-value", False)
    session._client = client
    session._lock = _Lock()
    return session


def test_the_default_session_asks_for_the_trade_scope():
    """The SDK's refresh names no scope, so the broker mints a read-only token and refuses every
    order 403. Shown to fail: drop `TRADE_SCOPE` from the refresh body and the first body has no
    `scope` key."""
    client = _Client([_Response(200, {"access_token": "trade-token", "expires_in": 900})])
    session = _session_with(client)

    asyncio.run(session.refresh(force=True))

    assert client.bodies[0]["scope"] == "read trade"
    assert session.session_token == "trade-token"


def test_a_read_only_grant_falls_back_to_the_plain_refresh():
    """A refresh token that cannot mint trade scope must still read: the scoped call's 4xx is
    retried without a scope, so read-only modules keep working."""
    client = _Client(
        [
            _Response(403, {"error": {"message": "insufficient scopes"}}),
            _Response(200, {"access_token": "read-token", "expires_in": 900}),
        ]
    )
    session = _session_with(client)

    asyncio.run(session.refresh(force=True))

    assert client.bodies[0]["scope"] == "read trade"
    assert "scope" not in client.bodies[1]
    assert session.session_token == "read-token"


def test_the_read_only_fallback_is_logged(caplog):
    """A grant that loses `trade` must show in the module's log, not first at an order's 403."""
    client = _Client(
        [
            _Response(400, {"error": {"code": "invalid_scope", "message": "invalid scope"}}),
            _Response(200, {"access_token": "read-token", "expires_in": 900}),
        ]
    )
    session = _session_with(client)

    with caplog.at_level("WARNING", logger="cherrypick.core.auth.session"):
        asyncio.run(session.refresh(force=True))

    assert any("read-only" in r.getMessage() and "400" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("status", [429, 500, 503])
def test_a_transient_error_raises_rather_than_minting_a_read_only_token(status):
    """A 429 or 5xx is not a refusal of the scope. Falling back on it would hand a trade-capable
    grant a read-only token for its whole lifetime, and an armed loop's entries and stops would be
    refused 403 until the next refresh. Shown to fail: with the fallback on any status >= 400, the
    second (plain) body is sent and the read-only token stored."""
    from tastytrade.utils import TastytradeError

    client = _Client(
        [
            _Response(status, {"error": {"message": "try again"}}),
            _Response(200, {"access_token": "read-token", "expires_in": 900}),
        ]
    )
    session = _session_with(client)

    with pytest.raises(TastytradeError):
        asyncio.run(session.refresh(force=True))

    assert len(client.bodies) == 1
    assert session.session_token != "read-token"


@pytest.mark.parametrize(
    ("status", "payload"),
    [
        (400, {"error": {"code": "invalid_grant", "message": "refresh token expired"}}),
        (401, {"error": {"code": "invalid_client", "message": "client authentication failed"}}),
    ],
)
def test_a_dead_grant_raises_from_the_first_call_and_is_not_called_read_only(status, payload, caplog):
    """An expired or revoked refresh token, or a wrong client secret, answers 400 or 401 without
    naming a scope. It must raise its own error from the scoped call, not log a read-only fallback
    that points the operator at scopes. Shown to fail: with the status alone deciding, the plain
    body is sent second and the read-only warning logged."""
    from tastytrade.utils import TastytradeError

    client = _Client([_Response(status, payload), _Response(status, payload)])
    session = _session_with(client)

    with caplog.at_level("WARNING", logger="cherrypick.core.auth.session"), pytest.raises(TastytradeError):
        asyncio.run(session.refresh(force=True))

    assert len(client.bodies) == 1
    assert not [r for r in caplog.records if "read-only" in r.getMessage()]


def test_a_read_only_grant_is_remembered_and_warned_once(caplog):
    """A read-only grant refreshes about every 15 minutes. After the first refusal the session sends
    the plain body alone and logs nothing more. Shown to fail: without the remembered refusal, the
    second refresh sends the scoped body again and logs a second warning."""
    refused = _Response(403, {"error": {"message": "Token has insufficient scopes"}})
    client = _Client(
        [
            refused,
            _Response(200, {"access_token": "read-1", "expires_in": 900}),
            _Response(200, {"access_token": "read-2", "expires_in": 900}),
        ]
    )
    session = _session_with(client)

    with caplog.at_level("WARNING", logger="cherrypick.core.auth.session"):
        asyncio.run(session.refresh(force=True))
        asyncio.run(session.refresh(force=True))

    assert [("scope" in b) for b in client.bodies] == [True, False, False]
    assert session.session_token == "read-2"
    assert len([r for r in caplog.records if "read-only" in r.getMessage()]) == 1


def test_a_scoped_refresh_that_succeeds_logs_nothing(caplog):
    client = _Client([_Response(200, {"access_token": "trade-token", "expires_in": 900})])
    session = _session_with(client)

    with caplog.at_level("WARNING", logger="cherrypick.core.auth.session"):
        asyncio.run(session.refresh(force=True))

    assert len(client.bodies) == 1
    assert not caplog.records


def test_a_read_only_fallback_whose_retry_fails_raises():
    """A scope refusal followed by a failing plain retry raises the retry's error; no token is kept."""
    from tastytrade.utils import TastytradeError

    client = _Client(
        [
            _Response(403, {"error": {"message": "insufficient scopes"}}),
            _Response(401, {"error": {"code": "invalid_grant", "message": "revoked"}}),
        ]
    )
    session = _session_with(client)

    with pytest.raises(TastytradeError):
        asyncio.run(session.refresh(force=True))

    assert len(client.bodies) == 2
    assert session.session_expiration == 0.0
