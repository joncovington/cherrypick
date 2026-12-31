"""Which account the ladder is designated to, read from the OS keyring, and whose secrets it opens a
session with. Presence only.

The live gates need to know whether an account is designated, and nothing else about the broker:
this module opens no session and holds no order code. The designation is the one `cherrypick
account` writes; it reads through to the suite-wide shared login, as every module's store does.

A further real account (`live_accounts.<login>`) is on another broker login. Its secrets are that login's
own service, and its designation the ladder's entry there (`cherrypick account --module ladder --login
<name> --set <last4>`). Neither falls back to the main login: that would trade main's account under this
one's name.
"""

from __future__ import annotations

from cherrypick.core.auth import SHARED_SERVICE, CredentialStore
from cherrypick.core.auth import logins as _logins

from cherrypick.ladder import live_account

SERVICE_NAME = "ladderagent"

store = CredentialStore(SERVICE_NAME, legacy_service_names=(SHARED_SERVICE,))
designated_account = store.designated_account


def session_store() -> CredentialStore:
    """The secrets this process opens its broker session with."""
    login = live_account.login()
    return store if login is None else CredentialStore(_logins.login_service(login))


def designation(login: str) -> CredentialStore:
    """Where the ladder's designated account on `login` is kept, beside that login's secrets."""
    return CredentialStore(_logins.login_service(login), prefix="ladder")


def own_account() -> str | None:
    """The designated account of the real account this process trades."""
    login = live_account.login()
    return designated_account() if login is None else designation(login).designated_account()
