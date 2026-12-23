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
