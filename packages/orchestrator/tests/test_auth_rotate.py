"""`auth-rotate`: prove a login's new values in a core child, then restart what runs on it (#2186 item 6).

Owner's calls (12-23): no restart goes to a `<module>-live` job (its next tick reads the new token);
account-alerts and its per-login copies are restarted like any resident.
"""

from __future__ import annotations

from types import SimpleNamespace as NS

from cherrypick.orchestrator import authops, holds
from cherrypick.orchestrator import jobspec as js

JOBS = [
    NS(id="console", argv=("py", "run.py", "console"), kind=js.KIND_RESIDENT, enabled=True),
    NS(id="account-alerts", argv=("py", "-m", "x.account_alerts"), kind=js.KIND_RESIDENT, enabled=True),
    NS(
        id="account-alerts.margin",
        argv=("py", "-m", "x.account_alerts", "--login", "margin"),
        kind=js.KIND_RESIDENT,
        enabled=True,
    ),
    NS(id="ladder-live", argv=("py", "x", "--login", "margin"), kind=js.KIND_INTERVAL, enabled=True),
    NS(id="meic-live", argv=("py", "x"), kind=js.KIND_INTERVAL, enabled=True),
    NS(id="report-margin", argv=("py", "x", "--login", "margin"), kind=js.KIND_DAILY, enabled=True),
    NS(id="paper-off", argv=("py", "x", "--login", "margin"), kind=js.KIND_RESIDENT, enabled=False),
]
STREAMERS = ["streamer", "streamer.margin"]


def _rotate(monkeypatch, login, child_result, held=None):
    restarted = []
    monkeypatch.setattr(holds, "all_holds", lambda: held or {})
    monkeypatch.setattr(holds, "is_held", lambda name: (held or {}).get(name))
    out = authops.rotate(
        {},
        login,
        child=lambda lg: child_result,
        jobs=JOBS,
        streamers=STREAMERS,
        restart_job=lambda name: (
            restarted.append(("job", name)) or {"ok": True, "name": name, "old_pid": 10, "new_pid": 11}
        ),
        restart_daemon=lambda name: (
            restarted.append(("daemon", name)) or {"ok": True, "name": name, "old_pid": 20, "new_pid": 21}
        ),
    )
    return out, restarted


OK = {"ok": True, "saved": True, "verified": True, "class": "ok", "error": None}


def test_a_good_rotation_restarts_the_login_s_residents_and_streamer_only(monkeypatch):
    out, restarted = _rotate(monkeypatch, "margin", OK)
    assert out["ok"] is True
    assert restarted == [("job", "account-alerts.margin"), ("daemon", "streamer.margin")]
    assert all(t["new_pid"] != t["old_pid"] for t in out["targets"])


def test_main_restarts_every_resident_that_names_no_login(monkeypatch):
    _, restarted = _rotate(monkeypatch, "main", OK)
    assert restarted == [("job", "console"), ("job", "account-alerts"), ("daemon", "streamer")]


def test_no_restart_goes_to_a_live_or_daily_job(monkeypatch):
    _, restarted = _rotate(monkeypatch, "margin", OK)
    names = {n for _, n in restarted}
    assert not names & {"ladder-live", "meic-live", "report-margin", "paper-off"}


def test_a_failed_child_restarts_nothing(monkeypatch):
    bad = {"ok": False, "saved": False, "verified": True, "class": "auth_dead", "error": "invalid_grant"}
    out, restarted = _rotate(monkeypatch, "margin", bad)
    assert out["ok"] is False and restarted == [] and out["child"]["class"] == "auth_dead"


def test_a_stop_hold_is_skipped_and_an_auth_hold_is_restarted(monkeypatch):
    held = {
        "streamer.margin": {"by": "run.py stop"},
        "account-alerts.margin": {"by": "supervisor", "reason": "auth", "login": "margin"},
    }
    out, restarted = _rotate(monkeypatch, "margin", OK, held=held)
    assert restarted == [("job", "account-alerts.margin")]
    skipped = [t for t in out["targets"] if t.get("held")]
    assert [t["name"] for t in skipped] == ["streamer.margin"]


def test_a_resident_outside_its_window_reports_no_new_pid(monkeypatch):
    monkeypatch.setattr(holds, "is_held", lambda name: None)
    out = authops.rotate(
        {},
        "margin",
        child=lambda lg: OK,
        jobs=JOBS,
        streamers=[],
        restart_job=lambda name: {
            "ok": True,
            "name": name,
            "old_pid": None,
            "new_pid": None,
            "state": "outside window",
        },
        restart_daemon=lambda name: {},
    )
    assert out["targets"][0]["new_pid"] is None and out["targets"][0]["state"] == "outside window"


def test_an_armed_live_companion_is_named_and_never_restarted(monkeypatch):
    """MEIC's order-alert daemon spawns a live tick as its child, and a restart ends the whole tree:
    restarting it could kill a tick mid-order. It keeps the old token, so the answer says so."""
    companion = NS(
        id="meic-alert-daemon.margin",
        argv=("py", "-m", "cherrypick.meic.alert_daemon", "--login", "margin"),
        kind=js.KIND_RESIDENT,
        enabled=True,
    )
    records = {"meic.margin": {"companions": {"alert-daemon": {}}}}
    monkeypatch.setattr(holds, "is_held", lambda name: None)
    monkeypatch.setattr(authops.supervisor, "read_arm_records", lambda cfg: records)
    monkeypatch.setattr(
        authops.jobspec,
        "derive_jobs",
        lambda cfg, arm_records=None, **kw: ([*JOBS, companion] if arm_records else JOBS, {}),
    )
    restarted = []
    out = authops.rotate(
        {},
        "margin",
        child=lambda lg: OK,
        streamers=[],
        restart_job=lambda name: restarted.append(name) or {"ok": True, "old_pid": 1, "new_pid": 2},
        restart_daemon=lambda name: {},
    )
    assert restarted == ["account-alerts.margin"]
    assert out["ok"] is True
    (left,) = [t for t in out["targets"] if t.get("not_restarted")]
    assert left["name"] == "meic-alert-daemon.margin"
    assert "restart meic-alert-daemon.margin" in left["not_restarted"]


def test_the_rotate_child_inherits_the_terminal_and_only_its_answer_is_read(monkeypatch):
    from cherrypick.orchestrator import connect

    calls = []

    class R:
        returncode, stdout = 0, '{"ok": true, "saved": true, "login": "margin"}'

    monkeypatch.setattr(connect.subprocess, "run", lambda argv, **kw: calls.append((argv, kw)) or R())
    assert connect.rotate_login("margin") == {"ok": True, "saved": True, "login": "margin"}
    argv, kw = calls[0]
    assert argv[1:] == ["-m", "cherrypick.core.auth", "rotate", "--login", "margin"]
    assert "stdin" not in kw and "stderr" not in kw and "creationflags" not in kw
