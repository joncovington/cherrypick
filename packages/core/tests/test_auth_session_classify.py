"""The token refresh names an outage and a dead login before the SDK's own error hides which."""

from __future__ import annotations

import pytest

from cherrypick.core.auth import BrokerAuthDead, BrokerOutage, error_class, is_invalid_grant
from cherrypick.core.auth.session import _raise_for_token_response


class Resp:
    def __init__(self, status, body=None, text=""):
        self.status_code, self._body, self.text = status, body, text

    def json(self):
        if self._body is None:
            raise ValueError("not json")
        return self._body


PAGE = "<HTML><HEAD><TITLE>Error</TITLE></HEAD><BODY>An error occurred while processing your request."


@pytest.mark.parametrize("resp", [Resp(503, text=PAGE), Resp(500, {"error": "x"}), Resp(403, text=PAGE)])
def test_a_5xx_or_an_error_page_is_an_outage(resp):
    with pytest.raises(BrokerOutage) as info:
        _raise_for_token_response(resp)
    assert error_class(info.value) == "outage"


def test_an_invalid_grant_is_a_dead_login_and_keeps_the_text():
    body = {"error_code": "invalid_grant", "error_description": "Grant revoked"}
    with pytest.raises(BrokerAuthDead) as info:
        _raise_for_token_response(Resp(400, body))
    assert is_invalid_grant(info.value) and "Grant revoked" in str(info.value)


@pytest.mark.parametrize(
    "resp",
    [Resp(200, {"access_token": "t"}), Resp(400, {"error": "invalid_scope"}), Resp(429, {"error": "slow"})],
)
def test_success_a_scope_refusal_and_a_rate_cut_are_left_to_the_sdk(resp):
    assert _raise_for_token_response(resp) is None
