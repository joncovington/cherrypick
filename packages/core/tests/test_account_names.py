"""Broker account names, `<broker>.<account>`."""

from __future__ import annotations

import pytest

from cherrypick.core.auth import accountnames as names

SUITE = {
    "broker": {
        "accounts": {
            "_comment": "not an account",
            "tastytrade.ira": {"login": "main", "label": "Traditional IRA"},
            "tastytrade.margin": {"login": "margin"},
            "tastytrade.cash": {"login": "margin"},
            "alpaca.paper": {},
        }
    }
}


@pytest.mark.parametrize(
    ("name", "broker", "login", "paper"),
    [
        ("tastytrade.ira", "tastytrade", "main", False),
        ("tastytrade.cash", "tastytrade", "margin", False),
        ("alpaca.paper", "alpaca", None, True),
    ],
)
def test_a_name_gives_its_broker_login_and_kind(name, broker, login, paper):
    found = names.account(name, SUITE)
    assert (found.broker, found.login, found.paper) == (broker, login, paper)
    assert names.problems(SUITE) == []


@pytest.mark.parametrize(
    "name",
    [
        "tastytrade.IRA",
        "Tastytrade.ira",
        "tastytrade",
        "tastytrade.",
        ".ira",
        "ira",
        "schwab.ira",
        "tastytrade.main",
        "tastytrade.paper",
        "tastytrade.paper-2",
        "alpaca.main",
        "alpaca.margin",
        "alpaca.papers",
        "tastytrade.a.b",
        "tastytrade.5wt",
        "tastytrade.ira\n",
        None,
    ],
)
def test_a_bad_name_is_refused(name):
    with pytest.raises(names.AccountNameError):
        names.split(name)


@pytest.mark.parametrize(
    ("name", "entry"),
    [
        ("tastytrade.ira", None),
        ("tastytrade.ira", {}),
        ("tastytrade.ira", {"login": "Not A Login"}),
        ("alpaca.paper", {"login": "main"}),
    ],
)
def test_a_name_must_be_defined_whole(name, entry):
    suite = {"broker": {"accounts": {name: entry}}}
    with pytest.raises(names.AccountNameError):
        names.account(name, suite)
    assert len(names.problems(suite)) == 1
    with pytest.raises(names.AccountNameError):
        names.account(name, {})


def test_a_paper_pair_s_live_key():
    keys = ("meic", "meic.margin", "meic.alpaca", "meic.alpaca.paper", "meic.alpaca.paper.trial")
    assert [names.is_paper_key(k) for k in keys] == [False, False, False, True, True]


def test_the_name_shown_for_a_login():
    assert names.name_of_login(None, SUITE) == names.name_of_login("main", SUITE) == "tastytrade.ira"
    assert names.name_of_login("margin", SUITE) == "tastytrade.margin"  # two there: the one named for it
    two = {"broker": {"accounts": {"tastytrade.a": {"login": "x"}, "tastytrade.b": {"login": "x"}}}}
    assert names.name_of_login("x", two) is None and names.name_of_login("main", {}) is None
