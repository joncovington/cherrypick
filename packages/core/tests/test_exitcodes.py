"""`core.exitcodes`: what a data job's exit code says, and how a job of several parts settles on one."""

from __future__ import annotations

import errno
import io
import json
import os
import re
import socket
import ssl
import urllib.error
from pathlib import Path

import pytest

from cherrypick.core import exitcodes as ec
from cherrypick.core.auth import dead

REPO = Path(__file__).resolve().parents[3]
CODES = {k: v for k, v in vars(ec).items() if k.startswith("EXIT_")}


def _python_files(top: Path):
    for folder, inside, files in os.walk(top):
        inside[:] = [d for d in inside if d not in ("node_modules", "__pycache__", ".venv")]
        yield from (Path(folder) / f for f in files if f.endswith(".py"))


def test_the_numbers_are_distinct_valid_exit_codes_and_each_has_a_word():
    assert len(set(CODES.values())) == len(CODES)
    assert all(0 <= n <= 255 for n in CODES.values())
    assert set(CODES.values()) == set(ec.CLASSES) and len(set(ec.CLASSES.values())) == len(ec.CLASSES)


def test_no_other_file_gives_an_exit_name_one_of_these_numbers():
    """A second copy of 78 would drift from this one. Codes from 65 up only: study scripts have `EXIT_`
    names of their own (`EXIT_SESSIONS_BEFORE`) whose small numbers are not exit codes."""
    taken = {n for n in CODES.values() if n >= 65}
    assign = re.compile(r"^\s*(?:\w+\.)*_?EXIT_\w+\s*(?::[^=]+)?=\s*(\d+)\b", re.M)
    found = []
    for top in ("packages", "scripts", "tools"):
        for path in _python_files(REPO / top):
            if path == Path(ec.__file__).resolve():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if "EXIT_" in text and any(int(n) in taken for n in assign.findall(text)):
                found.append(path.relative_to(REPO).as_posix())
    assert found == []
    assert dead.EXIT_AUTH_DEAD == ec.EXIT_AUTH_DEAD == 78


@pytest.mark.parametrize(
    "parts, code",
    [
        # Every code but the one expected is in the parts below it, so each row pins its place in the order.
        ({"a": 78, "b": 2, "c": 1, "d": 75, "e": 0}, 78),
        ({"a": 2, "b": 1, "c": 75, "d": 0}, 2),
        ({"a": 1, "b": 75, "c": 69, "d": 0}, 80),  # another part landed
        ({"a": 1, "b": 75, "c": 69}, 1),
        ({"a": 80, "b": 75}, 80),  # a part that is itself partial landed something
        ({"a": 75, "b": 69, "c": 65, "d": 81, "e": 0}, 75),
        ({"a": 69, "b": 65, "c": 81, "d": 0}, 69),
        ({"a": 65, "b": 81, "c": 0}, 65),
        ({"a": 81, "b": 0}, 81),
        ({"a": 0, "b": 0}, 0),
        ({}, 0),
        ({"a": 3}, 1),  # a number outside the table
        ({"a": -15, "b": 0}, 80),
    ],
)
def test_a_mixed_outcome_settles_on_the_most_pressing_part(parts, code):
    assert ec.settle(parts) == code


def test_the_outcome_line_names_each_part_that_is_not_done_and_what_is_missing():
    out = io.StringIO()
    code = ec.report({"vix": 0, "occ": 1, "skew": 75}, said={"skew": "timed out"}, stream=out)
    assert code == 80
    doc = ec.parse_outcome("a traceback\n" + out.getvalue() + "last words\n")
    assert doc == {
        "code": 80,
        "class": "partial",
        "parts": {
            "occ": {"code": 1, "class": "failed"},
            "skew": {"code": 75, "class": "source down", "said": "timed out"},
        },
        "missing": ["occ", "skew"],
    }
    named = ec.parse_outcome(ec.outcome_line({"a": 0, "b": 1}, missing=["NVDA", "AMD"]))
    assert named["missing"] == ["NVDA", "AMD"]
    assert "missing" not in ec.parse_outcome(ec.outcome_line({"a": 0, "b": 75}))


def test_a_finished_job_prints_no_line_and_a_broken_one_is_passed_over():
    out = io.StringIO()
    assert ec.report({"a": 0}, stream=out) == 0 and out.getvalue() == ""
    good = ec.outcome_line({"a": 81})
    assert ec.parse_outcome(good + "\noutcome: {cut")["code"] == 81
    assert ec.parse_outcome("outcome: fine, thanks") is None
    assert not ec.is_outcome_line("outcome: fine") and ec.is_outcome_line(good)
    assert "\n" not in ec.outcome_line({"a": 1}, said={"a": "two\nlines"}) and json.loads(good[9:])


def _http(code):
    return urllib.error.HTTPError("https://x", code, "said", {}, None)


def _raised_from(outer, cause):
    try:
        raise outer from cause
    except type(outer) as exc:
        return exc


class _Refused(Exception):
    """An error that carries its answer, as the SDK's upgrade error does."""

    def __init__(self, status):
        super().__init__(f"<Response [{status}]>")
        self.response = type("Response", (), {"status_code": status})()


_ConnectTimeout = type(
    "ConnectTimeout", (type("TransportError", (Exception,), {"__module__": "httpx2"}),), {}
)


@pytest.mark.parametrize(
    "exc, code",
    [
        # What the suite's own logs held: DNS down (12-31), no answer, a cut TLS handshake, Census's 500.
        (urllib.error.URLError(socket.gaierror(11001, "getaddrinfo failed")), 75),
        (urllib.error.URLError(TimeoutError(10060, "no answer")), 75),
        (urllib.error.URLError(ssl.SSLEOFError(8, "EOF occurred in violation of protocol")), 75),
        (_http(500), 75),
        (_http(429), 75),
        (ConnectionResetError(), 75),
        (OSError(errno.ENETUNREACH, "unreachable"), 75),
        # The broker's: httpx's errors are not OSErrors, and the streamer raises its own inside a group.
        (_ConnectTimeout(), 75),
        (ExceptionGroup("streamer", [_Refused(502)]), 75),  # noqa: F821 -- a builtin from 3.11
        (dead.BrokerOutage("HTTP 503"), 75),
        (_raised_from(RuntimeError("no connection to SEC"), TimeoutError()), 75),
        # A source that is up and says no, though HTTPError is a URLError and an OSError.
        (_http(404), 1),
        (_http(403), 1),
        (_Refused(401), 1),
        # Ours to fix, and waiting does not.
        (PermissionError(errno.EACCES, "denied"), 1),
        (OSError(errno.ENOSPC, "disk full"), 1),
        (urllib.error.URLError("unknown url type"), 1),
        (urllib.error.URLError(ssl.SSLCertVerificationError(1, "expired")), 1),
        (ValueError("empty body"), 1),
        # A refused login outranks the outage it arrives with.
        (_raised_from(RuntimeError("invalid_grant"), TimeoutError()), 78),
    ],
)
def test_what_a_failed_fetch_exits_with(exc, code):
    assert ec.code_for(exc) == code


def test_a_part_says_the_day_its_data_is_for_when_it_is_not_the_runs():
    doc = ec.parse_outcome(ec.outcome_line({"a": 81, "b": 81}, days={"a": "2026-12-31"}))
    assert doc["parts"]["a"]["day"] == "2026-12-31" and "day" not in doc["parts"]["b"]
