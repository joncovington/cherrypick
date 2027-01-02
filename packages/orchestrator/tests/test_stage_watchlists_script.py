"""scripts/sync_stage_watchlists.py's plan: a write to the broker account, so its refusals are tested."""

from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import pytest
from cherrypick.core import exitcodes

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "sync_stage_watchlists.py"
spec = importlib.util.spec_from_file_location("sync_stage_watchlists", SCRIPT)
ssw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ssw)

DOC = {
    "session": "2026-10-16",
    "lists": {"Early Breakdown": [{"symbol": "TSM"}, {"symbol": "BRK.B"}], "Early Breakout": []},
}


def test_a_new_list_is_created_in_the_brokers_spelling_under_our_group():
    p = ssw.plan(DOC, {}, date(2026, 10, 19))
    eb = next(x for x in p["lists"] if x["name"] == "cherrypick early breakdown")
    assert eb["action"] == "create" and eb["entries"] == ["TSM", "BRK/B"]
    assert ssw.body(eb["name"], eb["entries"])["group-name"] == "cherrypick"


def test_a_list_our_rule_leaves_empty_is_left_as_it_was():
    p = ssw.plan(DOC, {}, date(2026, 10, 19))
    assert next(x for x in p["lists"] if x["name"] == "cherrypick early breakout")["action"] == "skip"


def test_a_same_named_list_a_person_made_is_never_replaced():
    mine = {"cherrypick early breakdown": {"group_name": None, "symbols": ["AAPL"]}}
    p = ssw.plan(DOC, mine, date(2026, 10, 19))
    assert next(x for x in p["lists"] if x["name"] == "cherrypick early breakdown")["action"] == "refuse"


def test_ours_is_replaced_whole_and_an_unchanged_one_left_alone():
    ours = {"cherrypick early breakdown": {"group_name": "cherrypick", "symbols": ["TSM", "PANW"]}}
    item = next(
        x for x in ssw.plan(DOC, ours, date(2026, 10, 19))["lists"] if x["name"].endswith("breakdown")
    )
    assert (item["action"], item["add"], item["remove"]) == ("replace", ["BRK/B"], ["PANW"])
    same = {"cherrypick early breakdown": {"group_name": "cherrypick", "symbols": ["TSM", "BRK/B"]}}
    item = next(
        x for x in ssw.plan(DOC, same, date(2026, 10, 19))["lists"] if x["name"].endswith("breakdown")
    )
    assert item["action"] == "none"


def test_stale_or_missing_lists_write_nothing():
    assert ssw.plan(DOC, {}, date(2026, 10, 21))["ok"] is False  # five days old
    assert ssw.plan(None, {}, date(2026, 10, 19))["ok"] is False


def test_the_scheduled_run_writes_only_lists_built_today():
    built = dict(DOC, built_at="2026-10-17T10:36:00+00:00")  # 06:36 ET on the 17th
    assert ssw.plan(built, {}, date(2026, 10, 19), built_on=date(2026, 10, 17))["ok"] is True
    assert ssw.plan(built, {}, date(2026, 10, 19), built_on=date(2026, 10, 19))["ok"] is False
    assert ssw.plan(DOC, {}, date(2026, 10, 19), built_on=date(2026, 10, 19))["ok"] is False  # no stamp


def test_every_configured_login_is_synced_and_one_failing_does_not_stop_the_rest():
    seen = []

    def one(login):
        seen.append(login)
        if login == "margin":
            raise RuntimeError("token expired")
        return {"ok": True, "session": "2026-10-16", "lists": []}

    out = ssw.sync_logins(["main", "margin", "joint"], one)
    assert seen == ["main", "margin", "joint"]
    assert [r["login"] for r in out["logins"]] == ["main", "margin", "joint"]
    assert [r["ok"] for r in out["logins"]] == [True, False, True]
    assert "token expired" in out["logins"][1]["reason"]
    assert out["ok"] is False
    assert ssw.sync_logins(["main"], one)["ok"] is True


def test_the_logins_come_from_the_suites_config_main_first():
    cfg = {"broker": {"logins": [{"name": "margin"}, {"name": "Bad Name"}]}}
    assert ssw.configured_logins(cfg) == ["main", "margin"]
    assert ssw.configured_logins({}) == ["main"]


def _login(raised=None, **result):
    def one(_login):
        if raised:
            raise raised
        return {"ok": True, "session": "2026-10-16", "lists": [], **result}

    return one


@pytest.fixture
def warned(monkeypatch):
    out = []
    monkeypatch.setattr(ssw._common, "warn", lambda source, title, message: out.append(message))
    return out


@pytest.mark.parametrize(
    "one, code, warnings",
    [
        (_login(), 0, 0),
        # 2026-12-28: an outage page, and a warning for each try. The pipeline's own comes if it lasts.
        (_login(RuntimeError("HTTP 503: <HTML><HEAD>")), 75, 0),
        (_login(ConnectionResetError()), 75, 0),
        (_login(RuntimeError("invalid_grant")), 78, 1),
        (_login(ok=False, reason="credentials_missing"), 1, 1),
        (_login(ok=False, reason="not built today"), 1, 1),
    ],
)
def test_the_exit_code_says_why_a_login_was_not_synced(warned, capsys, one, code, warnings):
    assert ssw.finish(ssw.sync_logins(["main"], one)["logins"]) == code
    assert len(warned) == warnings
    outcome = exitcodes.parse_outcome(capsys.readouterr().err)
    assert outcome is None if code == 0 else outcome["parts"]["main"]["code"] == code


def test_a_login_that_failed_for_its_own_reason_is_warned_about_beside_one_that_is_down(warned):
    results = [
        {"login": "main", "ok": False, "reason": "down", "code": 75},
        {"login": "margin", "ok": False, "reason": "a list named x exists without the group"},
        {"login": "joint", "ok": True},
    ]
    assert ssw.finish(results) == 80 and "margin" in warned[0]
