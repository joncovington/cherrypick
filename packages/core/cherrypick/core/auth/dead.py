"""A dead login: the broker refused the stored credentials (`invalid_grant`).

A revoked or deactivated refresh token, or a client secret that no longer matches, does not heal
by retrying: only a person re-entering the login does. A process that holds a broker session
exits with `EXIT_AUTH_DEAD` on one, and its supervisor holds it instead of restarting it. An outage
(an HTML or 5xx answer), a timeout or a rate cut is not dead and keeps its retry.
"""

from __future__ import annotations

EXIT_AUTH_DEAD = 78
"""The exit code of a process whose broker login is dead. Clear of 0-3 and the supervisor's -1..-4."""

_MARK = "invalid_grant"

AUTH_DEAD, OUTAGE, OTHER = "auth_dead", "outage", "other"
"""`error_class` answers: a dead login, a broker outage, or anything else (a timeout, a rate cut, a
streamer session error), each of which keeps its retry."""


class BrokerOutage(RuntimeError):
    """The broker's token endpoint answered with a 5xx or an error page instead of JSON."""


class BrokerAuthDead(RuntimeError):
    """The broker's token endpoint refused the stored login (`invalid_grant`); its text keeps the
    response, so `is_invalid_grant` matches it as it matches the SDK's own error."""


def _chain(exc: BaseException):
    """`exc`, then every exception inside a group or behind a cause or context, each once."""
    seen: set[int] = set()
    todo: list[BaseException] = [exc]
    while todo:
        cur = todo.pop()
        if id(cur) in seen:
            continue
        seen.add(id(cur))
        yield cur
        if isinstance(cur, BaseExceptionGroup):  # noqa: F821 -- a builtin from 3.11, which the suite runs
            todo.extend(cur.exceptions)
        for nxt in (cur.__cause__, cur.__context__):
            if nxt is not None:
                todo.append(nxt)


def is_invalid_grant(exc: BaseException) -> bool:
    """True when the broker answered `invalid_grant` anywhere in `exc`'s chain."""
    return any(_MARK in str(e) for e in _chain(exc))


def _is_outage(e: BaseException) -> bool:
    return isinstance(e, BrokerOutage) or "<html" in str(e).lower()


def error_class(exc: BaseException) -> str:
    """`AUTH_DEAD`, `OUTAGE` or `OTHER` for `exc`'s whole chain. A dead login outranks an outage:
    the outage heals by waiting, the login never does. An outage is a typed `BrokerOutage` or text
    carrying an HTML document, the page the broker served through the 2026-12-23 reset."""
    if is_invalid_grant(exc):
        return AUTH_DEAD
    if any(_is_outage(e) for e in _chain(exc)):
        return OUTAGE
    return OTHER
