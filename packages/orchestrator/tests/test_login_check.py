"""The pre-open login check: one forced token refresh per configured login, in a core child (#2186 item 7)."""

from __future__ import annotations

import pytest

from cherrypick.orchestrator import authops, watchdog
from cherrypick.orchestrator.authhold import repair_command

CFG = {"broker": {"logins": [{"name": "margin"}]}}


@pytest.fixture()
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(
        watchdog, "_process_notifications", lambda findings, notifier, renotify: out.extend(findings)
    )
    return out


def _answers(by_login):
    seen = []

    def child(login):
        seen.append(login)
        return by_login[login]

    return child, seen


def test_one_child_per_login_and_a_dead_one_is_critical_and_named(sent):
    child, seen = _answers(
        {
            "main": {"ok": True, "class": "ok", "error": None},
            "margin": {"ok": False, "class": "auth_dead", "error": "invalid_grant"},
        }
    )
    res = authops.run_login_check(CFG, child=child)
    assert seen == ["main", "margin"]
    assert res["failing"] == ["margin"] and res["ok"] is False
    by_key = {f.key: f for f in sent}
    assert set(by_key) == {"auth.main", "auth.margin"}
    assert by_key["auth.main"].status == watchdog.OK
    assert by_key["auth.margin"].status == watchdog.CRITICAL
    assert (
        "margin" in by_key["auth.margin"].message
        and repair_command("margin") in by_key["auth.margin"].message
    )


@pytest.mark.parametrize("klass", ["outage", "other"])
def test_a_login_that_could_not_be_verified_warns(sent, klass):
    child, _ = _answers({"main": {"ok": False, "class": klass, "error": "HTTP 503"}})
    res = authops.run_login_check({}, child=child)
    assert res["failing"] == ["main"]
    assert sent[0].key == "auth.main" and sent[0].status == watchdog.WARN


def test_a_login_with_nothing_stored_is_not_a_failure(sent):
    child, _ = _answers({"main": {"ok": False, "class": "missing", "error": None}})
    res = authops.run_login_check({}, child=child)
    assert res["failing"] == [] and res["ok"] is True
    assert sent[0].status == watchdog.OK


def test_a_child_that_answers_nothing_warns(sent):
    child, _ = _answers({"main": {}})
    res = authops.run_login_check({}, child=child)
    assert res["failing"] == ["main"] and sent[0].status == watchdog.WARN


def test_the_child_argv_is_the_core_check(monkeypatch):
    calls = []

    class R:
        returncode, stdout = 1, '{"ok": false, "login": "margin", "class": "auth_dead", "error": "x"}'

    monkeypatch.setattr(authops.subprocess, "run", lambda argv, **kw: calls.append(argv) or R())
    out = authops._check_child("margin")
    assert calls[0][1:] == ["-m", "cherrypick.core.auth", "check", "--login", "margin"]
    assert out["class"] == "auth_dead"


def test_the_child_opens_no_console_window(monkeypatch):
    seen = {}

    class R:
        returncode, stdout = 0, '{"ok": true, "login": "main", "class": "ok", "error": null}'

    monkeypatch.setattr(authops.subprocess, "run", lambda argv, **kw: seen.update(kw) or R())
    authops._check_child("main")
    assert seen["creationflags"] == authops.CREATE_NO_WINDOW
