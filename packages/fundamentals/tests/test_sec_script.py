"""scripts/fetch_sec_facts.py: what it exits with when SEC cannot be reached or refuses."""

from __future__ import annotations

import importlib.util
import socket
import urllib.error
from pathlib import Path

import pytest
from cherrypick.core import exitcodes

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "fetch_sec_facts.py"
spec = importlib.util.spec_from_file_location("fetch_sec_facts", SCRIPT)
fsf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fsf)


def _http(code):
    return urllib.error.HTTPError("https://x", code, "said", {}, None)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch, tmp_path):
    monkeypatch.setenv("SEC_USER_AGENT", "test contact")
    monkeypatch.setattr(fsf.paths, "sec_dir", lambda: tmp_path)
    monkeypatch.setattr(fsf.time, "sleep", lambda _s: None)


@pytest.mark.parametrize(
    "raised, code",
    [
        (urllib.error.URLError(socket.gaierror(11001, "getaddrinfo failed")), 75),
        (ConnectionResetError(), 75),
        (_http(503), 75),
        (_http(429), 75),
        (_http(403), 1),  # SEC refuses this client: asking on would not help
    ],
)
def test_the_exit_code_says_whether_sec_was_down(monkeypatch, capsys, raised, code):
    def down(*_a, **_k):
        raise raised

    monkeypatch.setattr(fsf.urllib.request, "urlopen", down)
    assert fsf.main(["--names", "AAA"]) == code
    assert exitcodes.parse_outcome(capsys.readouterr().err)["parts"]["sec"]["code"] == code


def test_a_page_that_is_not_there_is_a_fault_not_a_stop(monkeypatch):
    def gone(*_a, **_k):
        raise _http(404)

    monkeypatch.setattr(fsf.urllib.request, "urlopen", gone)
    with pytest.raises(urllib.error.HTTPError):
        fsf.main(["--names", "AAA"])
