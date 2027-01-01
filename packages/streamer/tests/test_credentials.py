"""The credential chain must include the suite's shared broker login.

Regression for the 2026-07-29 cutover: `python -m cherrypick.core.auth migrate` moves the per-module
keyring copies into the shared `cherrypick-broker` service and DELETES the source, so any consumer whose
CredentialStore chain stops short of that service silently loses its login. The streamer was the
one consumer missed when the module stores gained the shared fallback — it reconnect-looped all night on
"Missing credentials" while every module authenticated fine.
"""

from cherrypick.streamer import credentials as _credentials
from cherrypick.streamer import daemon as _daemon


def _shared_service() -> str:
    from cherrypick.core.auth import SHARED_SERVICE

    return SHARED_SERVICE


def test_daemon_chain_reaches_shared_service():
    # Own service wins; the shared login is the one read-only fallback.
    store = _daemon.credential_store()
    assert store.service_name == "meicagent"
    assert store.legacy_service_names == (_shared_service(),)


def test_credentials_tool_uses_the_same_chain():
    store, daemon_store = _credentials.store(), _daemon.credential_store()
    assert store.service_name == daemon_store.service_name
    assert store.legacy_service_names == daemon_store.legacy_service_names
