"""Shared fixtures for cherrypick-core tests.

Unit lane only: no real keyring backend, no broker, no network. An in-memory keyring stand-in lets
the credential + session logic be tested deterministically and offline.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Make the `cherrypick.core` namespace package importable from the repo root without an install.
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import keyring  # noqa: E402
import keyring.errors  # noqa: E402
import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def managed_home(tmp_path, monkeypatch):
    """Autouse: no core test reads or writes the real home (a script run through `main` writes a
    progress file under `state/progress`)."""
    home = tmp_path / "cherrypick-home"
    monkeypatch.setenv("CHERRYPICK_HOME", str(home))
    # A Reporter writes this variable straight into `os.environ`: set it first, so teardown clears it.
    monkeypatch.setenv("CHERRYPICK_PROGRESS_FILE", "")
    monkeypatch.delenv("CHERRYPICK_PROGRESS_FILE")
    return home


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Autouse: a test that would reach the network fails instead, whatever keys this machine holds."""

    def refuse(*_args, **_kwargs):
        raise AssertionError("a core test tried to open a network connection")

    monkeypatch.setattr("socket.create_connection", refuse)
    monkeypatch.setattr("socket.getaddrinfo", refuse)


@pytest.fixture
def mem_keyring(monkeypatch):
    """Patch keyring's password functions with an in-memory dict keyed by (service, entry)."""
    store: dict[tuple[str, str], str] = {}

    def get_password(service, entry):
        return store.get((service, entry))

    def set_password(service, entry, value):
        store[(service, entry)] = value

    def delete_password(service, entry):
        if (service, entry) not in store:
            raise keyring.errors.PasswordDeleteError("not found")
        del store[(service, entry)]

    monkeypatch.setattr(keyring, "get_password", get_password)
    monkeypatch.setattr(keyring, "set_password", set_password)
    monkeypatch.setattr(keyring, "delete_password", delete_password)
    return store
