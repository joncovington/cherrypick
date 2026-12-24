"""A dead login (`invalid_grant`) is told apart from an outage, a timeout and a rate cut."""

from __future__ import annotations

import pytest

from cherrypick.core.auth import EXIT_AUTH_DEAD, BrokerAuthDead, BrokerOutage, error_class, is_invalid_grant


class TastytradeError(Exception):
    """Stand-in for the broker SDK's error: only its text matters to the predicate."""


DEAD = [
    TastytradeError(
        "Couldn't parse response: {'error_code': 'invalid_grant', 'error_description': 'Grant revoked'}"
    ),
    TastytradeError("Couldn't parse response: {'error': {'code': 'invalid_grant'}}"),
    TastytradeError("{'error_code': 'invalid_grant', 'error_description': 'Client secret mismatch'}"),
]

ALIVE = [
    ValueError("Couldn't parse response: <HTML><HEAD><TITLE>Error</TITLE></HEAD>"),
    TimeoutError("timed out"),
    TastytradeError("429 Too Many Requests"),
    ConnectionError("connection reset"),
]


def test_the_exit_code_is_78():
    assert EXIT_AUTH_DEAD == 78


@pytest.mark.parametrize("exc", DEAD)
def test_an_invalid_grant_is_dead(exc):
    assert is_invalid_grant(exc)


@pytest.mark.parametrize("exc", ALIVE)
def test_an_outage_a_timeout_or_a_rate_cut_is_not(exc):
    assert not is_invalid_grant(exc)


def test_inside_an_exception_group():
    group = BaseExceptionGroup("unhandled errors in a TaskGroup", [ValueError("x"), DEAD[0]])  # noqa: F821
    assert is_invalid_grant(group)
    assert not is_invalid_grant(BaseExceptionGroup("g", [ALIVE[0]]))  # noqa: F821


def test_behind_a_cause_or_a_context():
    try:
        try:
            raise DEAD[1]
        except TastytradeError as inner:
            raise RuntimeError("account not designated") from inner
    except RuntimeError as outer:
        assert is_invalid_grant(outer)
    try:
        try:
            raise DEAD[2]
        except TastytradeError:
            raise RuntimeError("while handling")  # noqa: B904 — the implicit context is the point
    except RuntimeError as outer:
        assert is_invalid_grant(outer)


def test_a_cycle_in_the_chain_ends():
    a, b = RuntimeError("a"), RuntimeError("b")
    a.__context__, b.__context__ = b, a
    assert not is_invalid_grant(a)


# --------------------------------------------------------------------------- error_class
OUTAGE_PAGE = TastytradeError(
    "Couldn't parse response: <HTML><HEAD><TITLE>Error</TITLE></HEAD><BODY>\n"
    "An error occurred while processing your request.<p>\nReference&#32;&#35;102"
)

OTHER = [
    TastytradeError(
        "Fatal streamer error: Your authentication token has expired, reauthentication is required"
    ),
    TastytradeError("Fatal streamer error: The number of user sessions has exceeded the configured limit"),
    TastytradeError("Fatal streamer error: The timeout for KEEPALIVE has been reached."),
    TimeoutError("timed out"),
    TastytradeError("429 Too Many Requests"),
]


@pytest.mark.parametrize("exc", OTHER)
def test_a_streamer_session_error_is_not_dead(exc):
    assert not is_invalid_grant(exc)


@pytest.mark.parametrize("exc", DEAD)
def test_error_class_names_a_dead_login(exc):
    assert error_class(exc) == "auth_dead"


def test_error_class_names_an_html_error_page_an_outage():
    assert error_class(OUTAGE_PAGE) == "outage"
    assert error_class(RuntimeError("wrapped")) == "other"
    try:
        try:
            raise OUTAGE_PAGE
        except TastytradeError as inner:
            raise RuntimeError("chain fetch failed") from inner
    except RuntimeError as outer:
        assert error_class(outer) == "outage"


def test_error_class_names_a_typed_outage_and_a_typed_auth_error():
    assert error_class(BrokerOutage("HTTP 503: upstream")) == "outage"
    assert error_class(BrokerAuthDead("HTTP 400: {'error_code': 'invalid_grant'}")) == "auth_dead"
    assert is_invalid_grant(BrokerAuthDead("HTTP 400: {'error_code': 'invalid_grant'}"))


@pytest.mark.parametrize("exc", OTHER)
def test_error_class_leaves_the_rest_other(exc):
    assert error_class(exc) == "other"


def test_dead_outranks_outage_in_one_chain():
    group = BaseExceptionGroup("g", [OUTAGE_PAGE, DEAD[0]])  # noqa: F821
    assert error_class(group) == "auth_dead"
