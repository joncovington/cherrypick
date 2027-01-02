"""cherrypick.core.exitcodes -- what a data job's exit code says, in one place.

A job that only says "1" leaves whoever started it one answer: run it again. These codes say why it
ended, so the supervisor and the pipeline runner can wait for a source, stop asking, or ask a person.
They count only for the jobs and steps that opt in (`orchestrator.jobspec.EXIT_CODES_READ`); from any
other process a nonzero code still means no more than "failed". `EXIT_AUTH_DEAD` is the one exception,
read from every job.

One number cannot carry a mixed outcome, so a job made of parts settles them with `settle` and prints
one stderr line beside the code, `outcome: {json}` (`outcome_line`), naming each part that is not done.

Numbers from 64 up are the sysexits range, clear of 0-3, argparse's 2 and the supervisor's negative ones.
"""

from __future__ import annotations

import errno
import http.client
import json
import socket
import ssl
import sys
import urllib.error
from collections.abc import Iterable, Mapping
from typing import Any

EXIT_OK = 0
EXIT_FAILED = 1
"""Nothing known about why: retried as any failure is."""
EXIT_USAGE = 2
"""Started wrongly (argparse's own code). A retry would say the same."""
EXIT_DISAGREES = 65
"""The data is there and a check on it does not pass. A person looks; a retry would say the same."""
EXIT_NOT_POSTED = 69
"""The source answers and does not have it yet. Tried later, until a deadline."""
EXIT_SOURCE_DOWN = 75
"""The source cannot be reached. Tried later, without using up the retries."""
EXIT_AUTH_DEAD = 78
"""The broker refused the stored login. Held until a person re-enters it."""
EXIT_PARTIAL = 80
"""Some of it landed and some did not. Retried for what is missing."""
EXIT_LOST = 81
"""The time it could be read in is over. Recorded once as a gap, never retried."""

CLASSES: dict[int, str] = {
    EXIT_OK: "done",
    EXIT_FAILED: "failed",
    EXIT_USAGE: "usage",
    EXIT_DISAGREES: "data disagrees",
    EXIT_NOT_POSTED: "not posted yet",
    EXIT_SOURCE_DOWN: "source down",
    EXIT_AUTH_DEAD: "login refused",
    EXIT_PARTIAL: "partial",
    EXIT_LOST: "lost",
}
"""The word for each code: what the registry, `status` and the warnings show."""

OUTCOME_PREFIX = "outcome: "


def read_code(code: int) -> int:
    """`code` as an opted-in job means it: one of the table's, and 1 for any other number."""
    return code if code in CLASSES else EXIT_FAILED


_NO_ROUTE = frozenset({errno.ENETDOWN, errno.ENETUNREACH, errno.EHOSTDOWN, errno.EHOSTUNREACH})
# The broker SDK's client is httpx under either name, and its errors are not OSErrors: matched by name, so
# core needs neither installed.
_CLIENT_ERRORS = frozenset({"TransportError", "WebSocketNetworkError", "WebSocketDisconnect"})


def _unreachable(exc: BaseException) -> bool:
    """True for a connection that failed, and for an answer that says to come back later (429, any 5xx).
    Any other answer (403, 404) came from a source that is up, and a local file error is no source's."""
    status = (
        exc.code
        if isinstance(exc, urllib.error.HTTPError)
        else getattr(getattr(exc, "response", None), "status_code", None)
    )
    if isinstance(status, int):
        return status == 429 or status >= 500
    if isinstance(exc, urllib.error.URLError):
        return isinstance(exc.reason, BaseException) and _unreachable(exc.reason)
    if isinstance(exc, ssl.SSLCertVerificationError):
        return False  # a wrong clock or certificate: waiting does not mend it
    if isinstance(
        exc,
        (
            ConnectionError,
            TimeoutError,
            socket.gaierror,
            ssl.SSLError,
            http.client.IncompleteRead,
            http.client.BadStatusLine,
        ),
    ):
        return True
    if isinstance(exc, OSError):
        return exc.errno in _NO_ROUTE
    return any(c.__name__ in _CLIENT_ERRORS and c.__module__.startswith("httpx") for c in type(exc).__mro__)


def code_for(exc: BaseException) -> int:
    """The code for a fetch that raised `exc`: login refused, source down, or 1 for anything else. The whole
    chain is read, because the broker's streamer raises its errors inside a group."""
    from cherrypick.core.auth import dead

    answer = dead.error_class(exc)
    if answer == dead.AUTH_DEAD:
        return EXIT_AUTH_DEAD
    if answer == dead.OUTAGE or any(_unreachable(e) for e in dead.chain(exc)):
        return EXIT_SOURCE_DOWN
    return EXIT_FAILED


def settle(parts: Mapping[str, int]) -> int:
    """The one code for a job whose `parts` ended with these, the most pressing first: a refused login,
    a usage error, an unclassified failure (partial when another part landed), a source that is down, one
    that has not posted, data that disagrees, data lost for good, done."""
    codes = {read_code(c) for c in parts.values()}
    for first in (EXIT_AUTH_DEAD, EXIT_USAGE):
        if first in codes:
            return first
    if EXIT_PARTIAL in codes:
        return EXIT_PARTIAL
    if EXIT_FAILED in codes:
        return EXIT_PARTIAL if EXIT_OK in codes else EXIT_FAILED
    for then in (EXIT_SOURCE_DOWN, EXIT_NOT_POSTED, EXIT_DISAGREES, EXIT_LOST):
        if then in codes:
            return then
    return EXIT_OK


def outcome_line(
    parts: Mapping[str, int],
    *,
    missing: Iterable[str] = (),
    said: Mapping[str, str] | None = None,
    days: Mapping[str, str] | None = None,
) -> str:
    """The `outcome: {json}` line: the settled code, and each part that is not done with its code, its
    class, what it `said`, and the day its data is for when that is not the run's own (`days`,
    YYYY-MM-DD). A partial run lists what is `missing`, its unfinished parts when not given."""
    code = settle(parts)
    left = {name: read_code(c) for name, c in parts.items() if read_code(c) != EXIT_OK}
    doc: dict[str, Any] = {"code": code, "class": CLASSES[code], "parts": {}}
    for name, c in left.items():
        doc["parts"][name] = {"code": c, "class": CLASSES[c]}
        if said and said.get(name):
            doc["parts"][name]["said"] = said[name]
        if days and days.get(name):
            doc["parts"][name]["day"] = days[name]
    if code == EXIT_PARTIAL:
        doc["missing"] = list(missing) or list(left)
    return OUTCOME_PREFIX + json.dumps(doc)


def report(
    parts: Mapping[str, int],
    *,
    missing: Iterable[str] = (),
    said: Mapping[str, str] | None = None,
    days: Mapping[str, str] | None = None,
    stream=None,
) -> int:
    """Settle `parts`, print the outcome line to stderr unless everything is done, and return the code to
    exit with."""
    code = settle(parts)
    if code != EXIT_OK:
        print(outcome_line(parts, missing=missing, said=said, days=days), file=stream or sys.stderr)
    return code


def is_outcome_line(line: str) -> bool:
    return line.startswith(OUTCOME_PREFIX + "{")


def parse_outcome(text: str) -> dict[str, Any] | None:
    """The last readable outcome line in a job's stderr, or None."""
    for line in reversed(text.splitlines()):
        if is_outcome_line(line):
            try:
                doc = json.loads(line[len(OUTCOME_PREFIX) :])
            except ValueError:
                continue
            if isinstance(doc, dict):
                return doc
    return None
