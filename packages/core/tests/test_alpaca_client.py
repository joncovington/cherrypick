"""What may leave for Alpaca, and what may come back out: the address, the calls, the secrets."""

from __future__ import annotations

import io
import json
import logging
import re
import urllib.request
from email.message import Message
from pathlib import Path
from urllib.response import addinfourl

import pytest
from broker_harness import AlpacaHarness, condor_spec

from cherrypick.core import execution
from cherrypick.core.alpaca import __main__ as cli
from cherrypick.core.alpaca import client


@pytest.fixture(autouse=True)
def _fresh_loop():
    execution.Broker._shared_loop = None
    yield
    if execution.Broker._shared_loop is not None:
        execution.Broker._shared_loop.close()
    execution.Broker._shared_loop = None


@pytest.fixture
def venue(monkeypatch):
    return AlpacaHarness(monkeypatch)


def _raised(call, *args):
    """What `call` raised, or None: these tests assert on it, so a removed check fails as an assertion."""
    try:
        call(*args)
    except Exception as exc:  # noqa: BLE001 -- judged by the caller
        return exc
    return None


@pytest.mark.parametrize(
    "base",
    [
        "https://api.alpaca.markets",
        "http://paper-api.alpaca.markets",
        "https://paper-api.alpaca.markets:8443",
        "https://paper-api.alpaca.markets@evil.example",
        "https://paper-api.alpaca.markets.evil.example",
        "https://data.alpaca.markets",
    ],
)
def test_only_the_paper_host(base):
    sent = []
    c = client.Client("k", "s", transport=lambda *a: sent.append(a), base_url=base)
    refused = _raised(c.request, "GET", "/v2/account")
    assert sent == [] and isinstance(refused, client.RequestRefused)


class _Answers(urllib.request.HTTPSHandler):
    """Stands where the network is: a redirect to another host, then a success if one is asked for."""

    def __init__(self):
        super().__init__()
        self.urls = []

    def https_open(self, req):
        self.urls.append(req.full_url)
        headers = Message()
        status = 302 if len(self.urls) == 1 else 200
        if status == 302:
            headers["Location"] = "https://api.alpaca.markets/v2/account"
        answer = addinfourl(io.BytesIO(b"{}"), headers, req.full_url, status)
        answer.msg = "answer"
        return answer


def test_a_redirect_is_not_followed():
    network = _Answers()
    c = client.Client("k", "s", transport=lambda *a: client.send(*a, handlers=(network,)))
    failed = _raised(c.request, "GET", "/v2/account")
    assert network.urls == ["https://paper-api.alpaca.markets/v2/account"]
    assert isinstance(failed, client.AlpacaError) and failed.status == 302


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("DELETE", "/v2/orders"),
        ("DELETE", "/v2/orders/"),
        ("DELETE", "/v2/positions"),
        ("DELETE", "/v2/positions/SPY"),
        ("PATCH", "/v2/account/configurations"),
        ("PATCH", "/v2/orders/6a165692-eef7-4b27-b4cf-cacf85575f25"),
        ("GET", "/v2/orders/../positions"),
        ("GET", "/v2/orders/1001"),
        ("POST", "/v2/positions"),
    ],
)
def test_only_listed_calls_are_sent(venue, method, path):
    refused = _raised(venue.client.request, method, path)
    assert venue.requests == [] and isinstance(refused, client.RequestRefused)


def test_nothing_secret_leaves(venue, tmp_path, caplog, capsys, mem_keyring, monkeypatch):
    """Every way out, with an API that echoes the key, the secret and the account back in its error."""
    caplog.set_level(logging.DEBUG)
    leak = f"{venue.KEY_ID} {venue.SECRET} {venue.ACCOUNT} {venue.ACCOUNT_ID}"
    venue.submit_answer = (403, {"code": 1, "message": f"no: {leak}", "detail": "WHOLE-BODY"})
    adapter = venue.adapter(hold_path=tmp_path / "held.json")
    out = [adapter.place(condor_spec(), live=True)]
    venue.submit_answer = (500, {"message": leak, "detail": "WHOLE-BODY"})
    out.append(adapter.place(condor_spec(), live=True))

    def bad_header(*_):
        raise ValueError(f"Invalid header value {leak!r}")

    monkeypatch.setattr(venue.client, "_transport", bad_header)
    out.append(adapter.status("6a165692-eef7-4b27-b4cf-cacf85575f25"))
    with pytest.raises(client.AlpacaError) as failed:
        venue.client.request("GET", "/v2/account")
    assert failed.value.__cause__ is None and failed.value.__suppress_context__

    for name, value in ((client.KEY_ID, venue.KEY_ID), (client.SECRET, venue.SECRET)):
        client.store().set_secret(name, value)
    monkeypatch.setattr(venue.client, "_transport", venue.transport)
    monkeypatch.setattr(client, "open_client", lambda: venue.client)
    assert cli.main(["status"]) == 0
    shown = json.dumps(out) + str(failed.value) + repr(venue.client) + capsys.readouterr().out + caplog.text
    shown += "".join(p.read_text(encoding="utf-8") for p in tmp_path.glob("*.json"))
    assert "rejected by Alpaca" in shown and "****0001" in shown
    for secret in (venue.KEY_ID, venue.SECRET, venue.ACCOUNT, venue.ACCOUNT_ID, "WHOLE-BODY"):
        assert secret not in shown


def test_the_suite_cannot_reach_the_network():
    with pytest.raises(client.AlpacaError, match="tried to open a network connection"):
        client.Client("PKTEST", "TOPSECRET").request("GET", "/v2/account")


def test_the_key_must_match_the_designation(venue, mem_keyring, monkeypatch, capsys):
    monkeypatch.setattr(client, "open_client", lambda: venue.client)
    adapter = venue.adapter(designated_account=lambda: client.store().designated_account())

    monkeypatch.setattr("builtins.input", lambda _prompt: "yes")
    assert cli.main(["designate"]) == 0
    assert client.store().designated_account() is None
    assert "designated" in adapter.place(condor_spec(), live=True)["error"]

    monkeypatch.setattr("builtins.input", lambda _prompt: "YES")
    assert cli.main(["designate"]) == 0
    assert client.store().designated_account() == venue.ACCOUNT
    assert venue.ACCOUNT not in capsys.readouterr().out
    assert adapter.place(condor_spec(), live=True)["ok"] is True

    client.store().set_secret("account_number", "PA0ANOTHER9")
    out = adapter.place(condor_spec(), live=True)
    assert out["ok"] is False and "uncertain" not in out and "not the designated ****HER9" in out["error"]
    assert len(venue.submitted) == 1


def test_no_key_says_how_to_set_one(mem_keyring):
    with pytest.raises(client.RequestRefused, match="key set"):
        client.open_client()


#: The source files outside the package that may name it: MEIC's paper pair and the ladder's.
USERS = [
    "packages/ladder/src/cherrypick/ladder/live_tick.py",
    "packages/meic/src/cherrypick/meic/live_account.py",
    "packages/meic/src/cherrypick/meic/live_loop.py",
    "packages/meic/src/cherrypick/meic/paper_pair.py",
]


def test_only_these_files_use_the_package():
    """Who may reach Alpaca, by source. A module that starts to is added above on purpose."""
    root = Path(client.__file__).resolve().parents[5]
    uses = re.compile(r"core\.alpaca|core import .*\balpaca\b|paper-api\.alpaca")
    sources = [f for d in ("packages", "scripts") for f in (root / d).rglob("*.py")]
    users = sorted(
        f.relative_to(root).as_posix()
        for f in sources
        if not {"tests", "alpaca", "node_modules", ".venv", "build"} & set(f.relative_to(root).parts)
        and f.name != "guard_mutants_plugin.py"
        and uses.search(f.read_text(encoding="utf-8", errors="replace"))
    )
    assert len(sources) > 500 and users == USERS
