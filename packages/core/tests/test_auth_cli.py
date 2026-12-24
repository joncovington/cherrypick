"""The shared broker-credential CLI (python -m cherrypick.core.auth): setup/status/migrate.

The redesign's structural piece: one shared service, read through by module stores; migrate
consolidates a module service's copies into it (deleting the source — the confirmed
decision) and never silently clobbers a conflicting shared value.
"""

import argparse

from cherrypick.core.auth import (
    ACCOUNT_NUMBER,
    CLIENT_SECRET,
    REFRESH_TOKEN,
    SHARED_SERVICE,
    CredentialStore,
)
from cherrypick.core.auth import __main__ as cli


def _args(**kw):
    return argparse.Namespace(**kw)


def test_module_store_reads_through_the_shared_service(mem_keyring):
    CredentialStore(SHARED_SERVICE).set_secret(CLIENT_SECRET, "shared-secret")
    module = CredentialStore("meicagent", legacy_service_names=("tastytrade-mcp", SHARED_SERVICE))
    assert module.get_secret(CLIENT_SECRET) == "shared-secret"
    # The module's own service still wins when set — the override layer.
    module.set_secret(CLIENT_SECRET, "own-secret")
    assert module.get_secret(CLIENT_SECRET) == "own-secret"
    # And writes never landed in the shared service.
    assert CredentialStore(SHARED_SERVICE).get_secret(CLIENT_SECRET) == "shared-secret"


def test_setup_writes_hidden_input_and_blank_keeps(mem_keyring, monkeypatch):
    values = iter(["s3kret", ""])  # second key left blank
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: next(values))
    out = cli.cmd_setup(_args(keys=[CLIENT_SECRET, REFRESH_TOKEN]))
    assert out["ok"] and out["service"] == SHARED_SERVICE
    assert out["secrets"][CLIENT_SECRET] is True and out["secrets"][REFRESH_TOKEN] is False


def test_migrate_moves_and_deletes_source(mem_keyring):
    src = CredentialStore("fliesagent")
    src.set_secret(CLIENT_SECRET, "a")
    src.set_secret(REFRESH_TOKEN, "b")
    out = cli.cmd_migrate(_args(from_service="fliesagent", keep_source=False, overwrite=False))
    assert out["ok"] is True
    assert set(out["migrated"]) == {CLIENT_SECRET, REFRESH_TOKEN}
    assert ACCOUNT_NUMBER in out["absent"]
    shared = CredentialStore(SHARED_SERVICE)
    assert shared.get_secret(CLIENT_SECRET) == "a"
    # Source copies are gone — one rotation point remains (the confirmed decision).
    assert src.get_secret(CLIENT_SECRET) is None


def test_migrate_never_silently_clobbers_a_different_shared_value(mem_keyring):
    CredentialStore(SHARED_SERVICE).set_secret(CLIENT_SECRET, "shared-old")
    src = CredentialStore("meicagent")
    src.set_secret(CLIENT_SECRET, "module-new")
    out = cli.cmd_migrate(_args(from_service="meicagent", keep_source=False, overwrite=False))
    assert out["ok"] is False and out["skipped_conflicts"] == [CLIENT_SECRET]
    # Nothing moved, nothing deleted: the conflict is reported for a deliberate --overwrite.
    assert CredentialStore(SHARED_SERVICE).get_secret(CLIENT_SECRET) == "shared-old"
    assert src.get_secret(CLIENT_SECRET) == "module-new"
    out2 = cli.cmd_migrate(_args(from_service="meicagent", keep_source=False, overwrite=True))
    assert out2["ok"] is True
    assert CredentialStore(SHARED_SERVICE).get_secret(CLIENT_SECRET) == "module-new"


def test_migrate_keep_source_copies_without_deleting(mem_keyring):
    src = CredentialStore("earningsagent")
    src.set_secret(REFRESH_TOKEN, "r")
    out = cli.cmd_migrate(_args(from_service="earningsagent", keep_source=True, overwrite=False))
    assert out["ok"] is True and out["deleted_source_copies"] is False
    assert src.get_secret(REFRESH_TOKEN) == "r"
    assert CredentialStore(SHARED_SERVICE).get_secret(REFRESH_TOKEN) == "r"


def test_status_reports_presence_never_values(mem_keyring):
    CredentialStore(SHARED_SERVICE).set_secret(CLIENT_SECRET, "x")
    out = cli.cmd_status(_args())
    assert out["secrets"][CLIENT_SECRET] is True
    assert "x" not in str(out)


# ---------------------------------------------------------- check / rotate (#2186 items 6, 7)
import json  # noqa: E402

import pytest  # noqa: E402

from cherrypick.core.auth import logins as _logins  # noqa: E402
from cherrypick.core.auth.session import probe_login  # noqa: E402

PAGE = "Couldn't parse response: <HTML><HEAD><TITLE>Error</TITLE></HEAD>"
DEAD = "Couldn't parse response: {'error_code': 'invalid_grant', 'error_description': 'Grant revoked'}"


def _probe_answering(result, seen=None):
    def probe(client_secret, refresh_token):
        if seen is not None:
            seen.append((client_secret, refresh_token))
        return result

    return probe


def _store(login="margin", cs="old-cs", rt="old-rt"):
    store = _logins.login_store(login)
    store.set_secret(CLIENT_SECRET, cs)
    store.set_secret(REFRESH_TOKEN, rt)
    return store


class _FakeSession:
    def __init__(self, err=None):
        self.err, self.forced = err, []

    async def refresh(self, force=False):
        self.forced.append(force)
        if self.err:
            raise self.err

    async def close(self):
        pass


@pytest.mark.parametrize(
    ("err", "klass"),
    [
        (None, "ok"),
        (RuntimeError(DEAD), "auth_dead"),
        (RuntimeError(PAGE), "outage"),
        (TimeoutError("t"), "other"),
    ],
)
def test_probe_login_forces_one_refresh_and_names_the_class(err, klass):
    fake = _FakeSession(err)
    out = probe_login("cs", "rt", factory=lambda cs, rt, is_test: fake)
    assert out["class"] == klass and fake.forced == [True]
    assert "cs" not in (out.get("error") or "").split() and "rt" not in (out.get("error") or "").split()


def test_check_reports_the_class_and_never_a_value(mem_keyring, monkeypatch, capsys):
    _store()
    seen = []
    monkeypatch.setattr(cli, "_probe", _probe_answering({"class": "auth_dead", "error": DEAD[:80]}, seen))
    rc = cli.main(["check", "--login", "margin"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 1
    assert out == {"ok": False, "login": "margin", "class": "auth_dead", "error": DEAD[:80]}
    assert seen == [("old-cs", "old-rt")]
    assert "old-cs" not in json.dumps(out) and "old-rt" not in json.dumps(out)


def test_check_on_a_login_with_nothing_stored_is_missing_without_a_call(mem_keyring, monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(cli, "_probe", _probe_answering({"class": "ok", "error": None}, seen))
    rc = cli.main(["check", "--login", "margin"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 1 and out["class"] == "missing" and seen == []


def test_check_ok_exits_0(mem_keyring, monkeypatch, capsys):
    _store("main")
    monkeypatch.setattr(cli, "_probe", _probe_answering({"class": "ok", "error": None}))
    assert cli.main(["check"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True


def _rotate(monkeypatch, capsys, typed, result, seen=None):
    values = iter(typed)
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: next(values))
    monkeypatch.setattr(cli, "_probe", _probe_answering(result, seen))
    rc = cli.main(["rotate", "--login", "margin"])
    return rc, json.loads(capsys.readouterr().out)


def test_rotate_saves_only_after_a_good_refresh(mem_keyring, monkeypatch, capsys):
    store = _store()
    seen = []
    rc, out = _rotate(monkeypatch, capsys, ["new-cs", "new-rt"], {"class": "ok", "error": None}, seen)
    assert rc == 0 and out["saved"] is True and out["verified"] is True
    assert seen == [("new-cs", "new-rt")]
    assert store.get_secret(CLIENT_SECRET) == "new-cs" and store.get_secret(REFRESH_TOKEN) == "new-rt"


def test_rotate_blank_keeps_the_stored_value_in_the_probe(mem_keyring, monkeypatch, capsys):
    _store()
    seen = []
    _rotate(monkeypatch, capsys, ["", "new-rt"], {"class": "ok", "error": None}, seen)
    assert seen == [("old-cs", "new-rt")]


@pytest.mark.parametrize(
    ("result", "verified"),
    [
        ({"class": "auth_dead", "error": DEAD}, True),
        ({"class": "other", "error": "timed out"}, False),
        ({"class": "outage", "error": PAGE}, False),
    ],
)
def test_rotate_with_a_refused_paste_or_an_outage_saves_nothing(
    mem_keyring, monkeypatch, capsys, result, verified
):
    store = _store()
    rc, out = _rotate(monkeypatch, capsys, ["bad-cs", "bad-rt"], result)
    assert rc == 1 and out["saved"] is False and out["class"] == result["class"]
    assert out["verified"] is verified
    assert store.get_secret(CLIENT_SECRET) == "old-cs" and store.get_secret(REFRESH_TOKEN) == "old-rt"
    assert "bad-cs" not in json.dumps(out) and "bad-rt" not in json.dumps(out)


def test_rotate_with_nothing_stored_and_blanks_is_missing(mem_keyring, monkeypatch, capsys):
    seen = []
    rc, out = _rotate(monkeypatch, capsys, ["", ""], {"class": "ok", "error": None}, seen)
    assert rc == 1 and out["class"] == "missing" and seen == [] and out["saved"] is False
