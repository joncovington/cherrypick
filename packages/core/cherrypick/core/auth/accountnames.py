"""Broker account names: `<broker>.<account>`, lower case, as in `tastytrade.ira` or `alpaca.paper`.

A name says which ACCOUNT, where a login name (`logins`) says whose credentials: one login can hold
several accounts. Each is defined once, in the suite config's `broker.accounts`:

    "accounts": {
        "tastytrade.ira": {"login": "main", "label": "Traditional IRA"},
        "tastytrade.margin": {"login": "margin"},
        "alpaca.paper": {}
    }

A name grants nothing. No module trades an account for being named here. `paper` is kept for paper
accounts, and is the only kind of Alpaca account there can be until a change allows another. The account
number stays in the keyring and no part of it belongs in a name.
"""

from __future__ import annotations

import re
from typing import Any, NamedTuple

from . import logins as _logins

TASTYTRADE, ALPACA = "tastytrade", "alpaca"
BROKERS = (TASTYTRADE, ALPACA)

_ACCOUNT_RE = re.compile(r"[a-z][a-z0-9-]{0,31}")
_PAPER_RE = re.compile(r"paper(-[a-z0-9-]+)?")


class AccountNameError(ValueError):
    pass


class Account(NamedTuple):
    name: str
    broker: str
    login: str | None  # the tastytrade login its number is found under; None for Alpaca
    label: str | None

    @property
    def paper(self) -> bool:
        return self.broker == ALPACA


def split(name: Any) -> tuple[str, str]:
    """`(broker, account)` of a well-formed name; anything else raises."""
    broker, dot, account = str(name).partition(".")
    if broker not in BROKERS or not dot or not _ACCOUNT_RE.fullmatch(account):
        raise AccountNameError(
            f"not an account name: {name!r} (<broker>.<account>, lower case, the broker one of "
            f"{', '.join(BROKERS)})"
        )
    if account == _logins.DEFAULT_LOGIN:
        raise AccountNameError(f"{name!r}: `main` is a login, not an account; name the account by its type")
    if (broker == ALPACA) != bool(_PAPER_RE.fullmatch(account)):
        raise AccountNameError(
            f"{name!r}: `paper` names an Alpaca paper account, and an Alpaca account must be one"
        )
    return broker, account


def is_paper_key(live_key: str) -> bool:
    """Whether a live key (`<module>`, `<module>.<login>` or `<module>.<account name>`) is a paper
    pair's. For the readers that find live files by scanning a folder: simulated trades must not reach
    a page, a total or an alert about real money. No login name holds a dot, so none reads as one."""
    _, _, account = str(live_key).partition(".")
    return account.startswith(f"{ALPACA}.")


def _defined(suite: Any) -> dict[str, Any]:
    broker = suite.get("broker") if isinstance(suite, dict) else None
    raw = broker.get("accounts") if isinstance(broker, dict) else None
    return {k: v for k, v in raw.items() if not str(k).startswith("_")} if isinstance(raw, dict) else {}


def account(name: str, suite: Any) -> Account:
    """The account `name` stands for in the suite config, or raises saying what is wrong with it."""
    broker, _ = split(name)
    entry = _defined(suite).get(name)
    if not isinstance(entry, dict):
        raise AccountNameError(f"{name!r} is not in the suite config's broker.accounts")
    login = entry.get("login")
    if broker == ALPACA:
        if login is not None:
            raise AccountNameError(f"{name!r}: an Alpaca account has no login, only the stored Alpaca key")
    elif not _logins.valid_login_name(login):
        raise AccountNameError(f"{name!r} needs `login`, the tastytrade login it is found under")
    return Account(name, broker, login, entry.get("label") or None)


def problems(suite: Any) -> list[str]:
    """What is wrong with `broker.accounts`, one line each."""
    out = []
    for name in _defined(suite):
        try:
            account(name, suite)
        except AccountNameError as exc:
            out.append(str(exc))
    return out


def name_of_login(login: str | None, suite: Any) -> str | None:
    """The account name of what a login trades, for display: the login's only named account, or, of
    several, the one that carries the login's own name. None when that does not settle it."""
    login = _logins.check_login_name(login)
    named = []
    for name in _defined(suite):
        try:
            found = account(name, suite)
        except AccountNameError:
            continue
        if found.login == login:
            named.append(name)
    if len(named) == 1:
        return named[0]
    own = f"{TASTYTRADE}.{login}"
    return own if own in named else None
