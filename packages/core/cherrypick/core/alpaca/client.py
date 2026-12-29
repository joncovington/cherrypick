"""The one way a request reaches Alpaca: the paper address only, a listed set of calls only.

`Client.request` checks both before the transport is called, and never follows a redirect (urllib would
carry the key headers to wherever the answer pointed). What leaves here as an error is Alpaca's code and
message with the key and account number masked, never a header or a whole response body.

Keys live in the keyring service `cherrypick-alpaca`, the same entries `scripts/fetch_minute_bars.py`
stores, and nowhere else."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any, NamedTuple

from cherrypick.core.auth.credentials import CredentialStore
from cherrypick.core.redact import mask_account, redact_accounts

SERVICE = "cherrypick-alpaca"
KEY_ID, SECRET = "alpaca_key_id", "alpaca_secret"

#: Alpaca's paper trading address. There is no setting for it: the live host is refused like any other.
PAPER_URL = "https://paper-api.alpaca.markets"

SOCKET_TIMEOUT_SECONDS = 10.0
#: The whole answer's deadline, under `execution.CALL_TIMEOUT_SECONDS`. The request blocks the loop on
#: purpose: a submit abandoned in a thread could still land after its read-back had said "not there".
READ_DEADLINE_SECONDS = 20.0

_UUID = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"

#: Every call that may be sent. Not here, so never sent: the bulk cancel (`DELETE /v2/orders`), closing
#: positions, changing an order and changing the account's settings.
ALLOWED = tuple(
    (method, re.compile(path))
    for method, path in (
        ("GET", r"/v2/account"),
        ("GET", r"/v2/account/activities"),
        ("GET", r"/v2/positions"),
        ("GET", r"/v2/orders"),
        ("GET", r"/v2/orders:by_client_order_id"),
        ("GET", rf"/v2/orders/{_UUID}"),
        ("POST", r"/v2/orders"),
        ("DELETE", rf"/v2/orders/{_UUID}"),
    )
)


class RequestRefused(RuntimeError):
    """This client would not send the request. Nothing reached Alpaca."""


class AlpacaError(RuntimeError):
    """Alpaca did not answer, or answered with an error. `status` is None when there was no answer."""

    def __init__(self, message: str, *, status: int | None = None):
        super().__init__(message)
        self.status = status


class Response(NamedTuple):
    status: int
    body: bytes


Transport = Callable[[str, str, dict, bytes | None], Response]


def check_url(url: str) -> None:
    parts = urllib.parse.urlsplit(url)
    if f"{parts.scheme}://{parts.netloc}" != PAPER_URL:
        raise RequestRefused("only Alpaca's paper address may be called")


def check_call(method: str, path: str) -> None:
    if not any(method == m and rx.fullmatch(path) for m, rx in ALLOWED):
        raise RequestRefused(f"{method} {path} is not a call this adapter sends")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None  # urllib then raises the 3xx as an HTTPError


def send(method: str, url: str, headers: dict, body: bytes | None, *, handlers: tuple = ()) -> Response:
    """The real transport. `handlers` stands in for the network in tests."""
    opener = urllib.request.build_opener(NoRedirect, *handlers)
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with opener.open(request, timeout=SOCKET_TIMEOUT_SECONDS) as answer:
            return Response(answer.status, _read(answer))
    except urllib.error.HTTPError as exc:
        with exc:
            return Response(exc.code, _read(exc))


def _read(answer: Any) -> bytes:
    started, chunks = time.monotonic(), []
    while chunk := answer.read(65536):
        chunks.append(chunk)
        if time.monotonic() - started > READ_DEADLINE_SECONDS:
            raise TimeoutError("the answer did not finish in time")
    return b"".join(chunks)


class Client:
    """One key set's requests. `repr` and every error it raises are safe to log."""

    def __init__(self, key_id: str, secret: str, *, transport: Transport = send, base_url: str = PAPER_URL):
        self._key_id, self._secret = key_id.strip(), secret.strip()
        self._transport = transport
        self._base_url = base_url
        self._account: set[str] = set()

    def __repr__(self) -> str:
        return "Client(alpaca paper)"

    def hide(self, *values: str | None) -> None:
        """The account's number and id, to mask in every later error."""
        self._account.update(v for v in values if v)

    def _safe(self, text: str) -> str:
        for value in filter(None, (self._secret, self._key_id)):
            text = text.replace(value, "****")
        for value in self._account:
            text = text.replace(value, mask_account(value))
        return redact_accounts(text)[:200]

    def request(self, method: str, path: str, *, params: dict | None = None, body: dict | None = None) -> Any:
        """The parsed answer, or None for an empty one. Raises `RequestRefused` before anything is sent,
        else `AlpacaError`."""
        url = self._base_url + path
        check_url(url)
        check_call(method, path)
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {
            "APCA-API-KEY-ID": self._key_id,
            "APCA-API-SECRET-KEY": self._secret,
            "Accept": "application/json",
            "User-Agent": "cherrypick",
        }
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        try:
            answer = self._transport(method, url, headers, data)
        except Exception as exc:  # noqa: BLE001 -- http.client quotes a bad header, key and all
            # `from None`: a logged traceback would print the original beside this one.
            raise AlpacaError(self._safe(f"no answer ({type(exc).__name__}: {exc})")) from None
        if 200 <= answer.status < 300:
            if not answer.body.strip():
                return None
            try:
                return json.loads(answer.body)
            except ValueError:
                raise AlpacaError("the answer was not JSON", status=answer.status) from None
        if 300 <= answer.status < 400:
            raise AlpacaError(f"HTTP {answer.status}: a redirect, not followed", status=answer.status)
        raise AlpacaError(self._safe(f"HTTP {answer.status}: {_reason(answer.body)}"), status=answer.status)


def _reason(body: bytes) -> str:
    try:
        doc = json.loads(body)
        return f"{doc.get('code', '')} {doc.get('message', '')}".strip() or "no reason given"
    except (ValueError, AttributeError):
        return "no reason given"


# --------------------------------------------------------------------------- the key and the account
def store() -> CredentialStore:
    return CredentialStore(SERVICE)


def key_status() -> dict:
    held = store()
    return {"key_id": bool(held.get_secret(KEY_ID)), "secret": bool(held.get_secret(SECRET))}


def open_client() -> Client:
    held = store()
    key_id, secret = held.get_secret(KEY_ID), held.get_secret(SECRET)
    if not key_id or not secret:
        raise RequestRefused("no Alpaca key in the keyring: run `python -m cherrypick.core.alpaca key set`")
    return Client(key_id, secret)
