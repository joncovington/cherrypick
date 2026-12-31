"""`_check_live` on a supervisor-driven box — the re-keyed dead-man's switch.

Every safety property the schtasks-keyed checks pinned (test_watchdog_live.py, which still covers
the pre-cutover branch) has its supervisor equivalent here: the arm RECORD is the armed signal, the
job registry is the run record, and two new states are strictly stronger than before — a dead
supervisor while armed, and an armed record whose job never enabled.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from cherrypick.orchestrator import liveops, supersnap, supervisor
from cherrypick.orchestrator import watchdog as wd
from cherrypick.orchestrator.watchdog import CRITICAL, OK

pytestmark = pytest.mark.unit

_TODAY = "2026-07-30"
_MIDDAY = datetime(2026, 7, 30, 11, 0)
_PAST_DISARM = datetime(2026, 7, 30, 17, 45)  # past 17:00 + 30m grace


def _mcfg(**live_over):
    live = {
        "task_name": "cherrypick-flies-live-loop",
        "status_argv": ["src/live_loop.py", "--status"],
        "log": "flies_live.log",
        "freshness_minutes": 5,
        "disarm_time": "17:00",
        "disarm_grace_minutes": 30,
        "settlement_grace_minutes": 30,
    }
    live.update(live_over)
    return {"live": live}


def _iso_ago(minutes: float, now=_MIDDAY) -> str:
    return (now.astimezone(timezone.utc) - timedelta(minutes=minutes)).isoformat()


def _setup(monkeypatch, tmp_path, *, status_obj, heartbeat_age=0.0, hb_pid=None):
    monkeypatch.setattr(wd.cfgmod, "module_root", lambda *a, **k: Path("."))
    monkeypatch.setattr(wd.cfgmod, "module_logs_dir", lambda name: tmp_path / "logs")
    monkeypatch.setattr(liveops, "halt_flag_path", lambda: tmp_path / "halt-live.flag")
    # any schtasks read is only legal as the transition belt-and-braces when the record is absent
    monkeypatch.setattr(wd.tasks, "exists", lambda name: False)

    ts = datetime.now(timezone.utc) - timedelta(seconds=heartbeat_age)
    supervisor.heartbeat_path().parent.mkdir(parents=True, exist_ok=True)
    supervisor.heartbeat_path().write_text(
        json.dumps({"ts": ts.isoformat(), "pid": hb_pid if hb_pid is not None else os.getpid()}),
        encoding="utf-8",
    )

    class _R:
        returncode = 0
        stdout = json.dumps(status_obj) if status_obj is not None else ""

    monkeypatch.setattr(wd, "_run_module", lambda *a, **k: _R())


def _arm(date=_TODAY):
    supervisor.arm_record_path("flies").write_text(
        json.dumps({"date": date, "armed_by": "live-flies-start"}), encoding="utf-8"
    )


def _jobs(state: dict):
    supervisor.jobs_path().write_text(json.dumps({"schema": 1, "jobs": state}), encoding="utf-8")


def test_armed_with_running_tick_is_ok(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, status_obj={"armed_for": _TODAY})
    _arm()
    _jobs({"flies-live": {"enabled": True, "last_start": _iso_ago(0.5), "running_pid": os.getpid()}})
    out = wd._check_live("flies", _mcfg(), _MIDDAY, True)
    fresh = next(f for f in out if f.key == "flies.live_fresh")
    assert fresh.status == OK and "running" in fresh.message


def test_armed_fresh_last_tick_is_ok_even_with_no_log(monkeypatch, tmp_path):
    """The quiet-but-healthy tick: recent start, clean exit, nothing logged — never a CRITICAL
    (the false alarm `last_run_info` was introduced to kill, preserved under the registry)."""
    _setup(monkeypatch, tmp_path, status_obj={"armed_for": _TODAY})
    _arm()
    _jobs(
        {
            "flies-live": {
                "enabled": True,
                "last_start": _iso_ago(2),
                "running_pid": None,
                "last_exit_code": 0,
            }
        }
    )
    out = wd._check_live("flies", _mcfg(), _MIDDAY, True)
    assert next(f for f in out if f.key == "flies.live_fresh").status == OK


def test_stale_last_tick_is_critical(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, status_obj={"armed_for": _TODAY})
    _arm()
    _jobs({"flies-live": {"enabled": True, "last_start": _iso_ago(20), "last_exit_code": 0}})
    out = wd._check_live("flies", _mcfg(), _MIDDAY, True)
    fresh = next(f for f in out if f.key == "flies.live_fresh")
    assert fresh.status == CRITICAL and "unwatched" in fresh.message


def test_nonzero_exit_is_critical_even_if_recent(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, status_obj={"armed_for": _TODAY})
    _arm()
    _jobs({"flies-live": {"enabled": True, "last_start": _iso_ago(1), "last_exit_code": 1}})
    out = wd._check_live("flies", _mcfg(), _MIDDAY, True)
    fresh = next(f for f in out if f.key == "flies.live_fresh")
    assert fresh.status == CRITICAL and "exit=1" in fresh.message


def test_armed_but_job_missing_is_critical(monkeypatch, tmp_path):
    """Arming didn't take: the record exists but the supervisor derived no enabled job."""
    _setup(monkeypatch, tmp_path, status_obj={"armed_for": _TODAY})
    _arm()
    _jobs({})
    out = wd._check_live("flies", _mcfg(), _MIDDAY, True)
    fresh = next(f for f in out if f.key == "flies.live_fresh")
    assert fresh.status == CRITICAL and "did not take" in fresh.message


def test_supervisor_down_while_armed_is_critical(monkeypatch, tmp_path):
    """A dead supervisor while live is armed = a silent live loop. Strictly stronger than any
    freshness read — this state had no detector at all under schtasks."""
    _setup(monkeypatch, tmp_path, status_obj={"armed_for": _TODAY}, heartbeat_age=600)
    _arm()
    _jobs({"flies-live": {"enabled": True, "last_start": _iso_ago(1), "last_exit_code": 0}})
    out = wd._check_live("flies", _mcfg(), _MIDDAY, True)
    down = next(f for f in out if f.key == "flies.live_supervisor")
    assert down.status == CRITICAL and "no live ticks are being fired" in down.message


def test_a_surviving_arm_record_nothing_obeys_is_removed_not_halted(monkeypatch, tmp_path):
    """2026-10-09: the supervisor has already turned the live job off past disarm, so a record that
    outlives the window (the machine was off when the tick would have deleted it) drives nothing.
    Halting on it re-set the suite halt every pass and blocked the next day's live entries."""
    _setup(monkeypatch, tmp_path, status_obj={"armed_for": _TODAY})
    _arm()
    _jobs({"flies-live": {"enabled": False, "enabled_reason": "past disarm 17:00 (+30m grace)"}})
    out = wd._check_live("flies", _mcfg(), _PAST_DISARM, False)
    disarm = next(f for f in out if f.key == "flies.live_disarm")
    assert disarm.status == OK and "removed" in disarm.message
    assert not (tmp_path / "halt-live.flag").exists()


def test_a_previous_days_arm_record_is_removed_even_mid_morning(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, status_obj={"armed_for": "2026-07-29"})
    _arm(date="2026-07-29")
    _jobs({})
    out = wd._check_live("flies", _mcfg(), _MIDDAY, True)
    assert any(f.key == "flies.live_disarm" and f.status == OK for f in out)
    assert not (tmp_path / "halt-live.flag").exists()


def test_no_backstop_when_record_already_removed(monkeypatch, tmp_path):
    """Self-disarm worked: record gone → no halt flag, no CRITICAL."""
    _setup(monkeypatch, tmp_path, status_obj={"armed_for": None})
    _jobs({})
    out = wd._check_live("flies", _mcfg(), _PAST_DISARM, False)
    assert not any(f.status == CRITICAL for f in out)
    assert not (tmp_path / "halt-live.flag").exists()


def test_missing_armed_signal_mid_window_is_critical(monkeypatch, tmp_path):
    """Module status says armed-for-today but no record and no legacy task exists."""
    _setup(monkeypatch, tmp_path, status_obj={"armed_for": _TODAY})
    _jobs({})
    out = wd._check_live("flies", _mcfg(), _MIDDAY, True)
    task = next(f for f in out if f.key == "flies.live_task")
    assert task.status == CRITICAL and "no arm record" in task.message


def test_stale_legacy_task_still_trips_backstop_during_transition(monkeypatch, tmp_path):
    """Belt-and-braces: no arm record, but a leftover schtasks live task past disarm still sets
    the halt flag — deleting the record must not blind the backstop to a stale registration."""
    _setup(monkeypatch, tmp_path, status_obj={"armed_for": _TODAY})
    monkeypatch.setattr(wd.tasks, "exists", lambda name: True)
    _jobs({})
    out = wd._check_live("flies", _mcfg(), _PAST_DISARM, False)
    assert any(f.key == "flies.live_disarm" and f.status == CRITICAL for f in out)
    assert (tmp_path / "halt-live.flag").exists()


def test_supersnap_never_queried_when_heartbeat_absent(monkeypatch, tmp_path):
    """Pre-cutover boxes stay on the legacy branch (covered by test_watchdog_live.py) — the
    supervisor state files are not even consulted."""
    monkeypatch.setattr(wd.cfgmod, "module_root", lambda *a, **k: Path("."))
    monkeypatch.setattr(wd.cfgmod, "module_logs_dir", lambda name: tmp_path / "logs")
    monkeypatch.setattr(liveops, "halt_flag_path", lambda: tmp_path / "halt-live.flag")
    monkeypatch.setattr(wd.tasks, "exists", lambda name: False)
    monkeypatch.setattr(wd, "_run_module", lambda *a, **k: type("R", (), {"returncode": 1, "stdout": ""})())
    monkeypatch.setattr(
        supersnap, "job_state", lambda *a, **k: (_ for _ in ()).throw(AssertionError("registry read"))
    )
    out = wd._check_live("flies", _mcfg(), _MIDDAY, True)
    assert not any(f.key == "flies.live_supervisor" for f in out)


# --------------------------------------------------------------------------- unarmed and holding
_HOLDING = {
    "armed_for": None,
    "session_settled": False,
    "open_positions": 1,
    "pending_orders": [],
    "unmet_gates": [],
}


def test_an_unarmed_meic_loop_holding_positions_is_watched_for_freshness(monkeypatch, tmp_path):
    """Shown to fail with freshness gated on the arm alone: MEIC manages what it holds without an
    arm (2026-11-02), and a silent tick then leaves those positions unwatched."""
    _setup(monkeypatch, tmp_path, status_obj=_HOLDING)
    _jobs({"meic-live": {"enabled": True, "last_start": _iso_ago(20), "last_exit_code": 0}})
    out = wd._check_live("meic", _mcfg(), _MIDDAY, True)
    fresh = next(f for f in out if f.key == "meic.live_fresh")
    assert fresh.status == CRITICAL and "the live book holds positions" in fresh.message


def test_an_unarmed_flat_book_is_not_watched(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, status_obj={**_HOLDING, "session_settled": True, "open_positions": 0})
    _jobs({"meic-live": {"enabled": True, "last_start": _iso_ago(20), "last_exit_code": 0}})
    out = wd._check_live("meic", _mcfg(), _MIDDAY, True)
    assert not any(f.key == "meic.live_fresh" for f in out)


def test_holding_with_a_live_gate_unmet_is_critical(monkeypatch, tmp_path):
    """Shown to fail without (c7): the master switch off left positions unmanaged, and nothing said so."""
    status = {**_HOLDING, "pending_orders": ["P1"], "unmet_gates": ["enable_live_trading is false"]}
    _setup(monkeypatch, tmp_path, status_obj=status)
    out = wd._check_live("meic", _mcfg(), _MIDDAY, False)
    unmanaged = next(f for f in out if f.key == "meic.live_unmanaged")
    assert unmanaged.status == CRITICAL
    assert "1 open live position(s) and 1 pending order(s)" in unmanaged.message
    assert "enable_live_trading is false" in unmanaged.message


def test_an_alert_names_the_held_ic(monkeypatch, tmp_path):
    """Shown to fail without `_held`: the alert said how many, never which or what was left."""
    status = {**_HOLDING, "unmet_gates": ["x"], "open_ics": ["LIVE-SPX-14 SPX 7565p/7615c 10w, holds call"]}
    _setup(monkeypatch, tmp_path, status_obj=status)
    out = wd._check_live("meic", _mcfg(), _MIDDAY, False)
    message = next(f for f in out if f.key == "meic.live_unmanaged").message
    assert message.endswith("Held: LIVE-SPX-14 SPX 7565p/7615c 10w, holds call.")


def test_the_loops_critical_lines_are_announced_one_incident_each(monkeypatch, tmp_path):
    """Shown to fail without (c8): the loop's CRITICALs reached only its own log."""
    criticals = [
        {"at": "2026-07-30T14:22:05-04:00", "message": "CRITICAL: held legs unpriced"},
        {"at": "2026-07-30T14:22:05-04:00", "message": "CRITICAL: held legs unpriced"},  # logged twice
        {"at": "2026-07-30T14:23:05-04:00", "message": "CRITICAL: close order failed"},
    ]
    _setup(monkeypatch, tmp_path, status_obj={**_HOLDING, "criticals_today": criticals})
    found = next(f for f in wd._check_live("meic", _mcfg(), _MIDDAY, False) if f.key == "meic.live_critical")
    assert found.status == CRITICAL and len(found.members) == 2
    assert "14:23 CRITICAL: close order failed" in found.message
    _setup(monkeypatch, tmp_path, status_obj={**_HOLDING, "criticals_today": []})
    found = next(f for f in wd._check_live("meic", _mcfg(), _MIDDAY, False) if f.key == "meic.live_critical")
    assert found.status == OK


def test_gates_met_or_a_flat_book_is_not_unmanaged(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, status_obj=_HOLDING)
    out = wd._check_live("meic", _mcfg(), _MIDDAY, False)
    assert next(f for f in out if f.key == "meic.live_unmanaged").status == OK
    flat = {**_HOLDING, "session_settled": True, "open_positions": 0, "unmet_gates": ["x"]}
    _setup(monkeypatch, tmp_path, status_obj=flat)
    out = wd._check_live("meic", _mcfg(), _MIDDAY, False)
    assert next(f for f in out if f.key == "meic.live_unmanaged").status == OK


# --------------------------------------------------------------------------- earnings: held overnight
_CONDOR = {
    "ok": True,
    "armed_for": None,
    "session_settled": False,
    "holds_overnight": True,
    "open_positions": 1,
    "working_orders": 0,
    "unmet_gates": ["arm.record", "live.limits", "halt.flag"],  # an ordinary unarmed day: entries only
    "manage_blockers": [],
    "overdue_settlement": [],
    "criticals_today": [],
}


def _earnings_mcfg():
    return _mcfg(task_name="cherrypick-earnings-live-loop", disarm_time="16:00", log="earnings_live.log")


def _earnings(monkeypatch, tmp_path, now, in_session, **status):
    _setup(monkeypatch, tmp_path, status_obj={**_CONDOR, **status})
    return {f.key.split(".")[1]: f for f in wd._check_live("earnings", _earnings_mcfg(), now, in_session)}


def test_a_condor_held_overnight_raises_nothing(monkeypatch, tmp_path):
    """Shown to fail twice over before: the arm gate read as unmanaged, and open past the close as
    overdue, on every evening of an ordinary hold."""
    _jobs({"earnings-live": {"enabled": True, "last_start": _iso_ago(1), "last_exit_code": 0}})
    midday = _earnings(monkeypatch, tmp_path, _MIDDAY, True)
    evening = _earnings(monkeypatch, tmp_path, _PAST_DISARM, False)
    assert midday["live_fresh"].status == OK
    assert {f.status for f in [*midday.values(), *evening.values()]} == {OK}


def test_a_silent_earnings_job_is_critical_while_a_condor_is_held(monkeypatch, tmp_path):
    _jobs({"earnings-live": {"enabled": True, "last_start": _iso_ago(20), "last_exit_code": 0}})
    fresh = _earnings(monkeypatch, tmp_path, _MIDDAY, True)["live_fresh"]
    assert fresh.status == CRITICAL and "the live book holds positions" in fresh.message


@pytest.mark.parametrize(("minute", "status"), [(20, OK), (31, OK), (34, OK), (37, CRITICAL)])
def test_the_open_waits_for_the_first_tick_of_the_day(monkeypatch, tmp_path, minute, status):
    """The watchdog's session starts at 09:15 and the unarmed job's at 09:30, so the last run on record is
    yesterday's; that is not a silent loop until a tick is late."""
    now = datetime(2026, 7, 30, 9, minute)
    _jobs({"earnings-live": {"enabled": True, "last_start": _iso_ago(17 * 60, now), "last_exit_code": 0}})
    assert _earnings(monkeypatch, tmp_path, now, True)["live_fresh"].status == status


def test_the_open_wait_is_not_meics(monkeypatch, tmp_path):
    now = datetime(2026, 7, 30, 9, 31)
    _setup(monkeypatch, tmp_path, status_obj=_HOLDING)
    _jobs({"meic-live": {"enabled": True, "last_start": _iso_ago(17 * 60, now), "last_exit_code": 0}})
    out = wd._check_live("meic", _mcfg(), now, True)
    assert next(f for f in out if f.key == "meic.live_fresh").status == CRITICAL


def test_a_broker_outage_is_critical_while_a_condor_is_held_unarmed(monkeypatch, tmp_path):
    """Shown to fail while the check needed an arm: a dead login left a held condor unpriced, silently."""
    _jobs({"earnings-live": {"enabled": True, "last_start": _iso_ago(1), "last_exit_code": 0}})
    down = {"failing_since": _iso_ago(30), "failures": 30, "last_error": "x"}
    found = _earnings(monkeypatch, tmp_path, _MIDDAY, True, broker_health=down)["live_broker"]
    assert found.status == CRITICAL and "the live book holds positions" in found.message
    early = datetime(2026, 7, 30, 9, 20)  # yesterday's record; no tick has tried today
    assert "live_broker" not in _earnings(monkeypatch, tmp_path, early, True, broker_health=down)
    flat = {"session_settled": True, "open_positions": 0, "broker_health": down}
    assert "live_broker" not in _earnings(monkeypatch, tmp_path, _MIDDAY, True, **flat)


def test_a_condor_held_with_the_live_switch_off_is_unmanaged(monkeypatch, tmp_path):
    found = _earnings(monkeypatch, tmp_path, _MIDDAY, False, manage_blockers=["live.enabled"])
    message = found["live_unmanaged"].message
    assert found["live_unmanaged"].status == CRITICAL
    assert "live.enabled" in message and "arm.record" not in message and "Stops resting" not in message


def test_a_condor_past_its_expiration_is_overdue_in_its_own_words(monkeypatch, tmp_path):
    late = [{"session": "2026-07-29", "symbol": "AAA", "order_id": "1"}]
    found = _earnings(monkeypatch, tmp_path, _MIDDAY, False, overdue_settlement=late)["live_overdue"]
    assert found.status == CRITICAL and "AAA (expired 2026-07-29)" in found.message
    assert "--settle" not in found.message and "settle-overdue-live" not in found.message


def test_the_earnings_loops_criticals_are_pushed(monkeypatch, tmp_path):
    told = [{"at": "2026-07-30T14:22:05-04:00", "message": "AAA: close refused"}]
    found = _earnings(monkeypatch, tmp_path, _MIDDAY, False, criticals_today=told)["live_critical"]
    assert found.status == CRITICAL and "AAA: close refused" in found.message


# --------------------------------------------------------------------------- ladder's standing arm
_LADDER_PAST = datetime(2026, 7, 30, 20, 45)  # past 20:00 + 30m grace
_STANDING = {"date": "2026-07-27", "armed_by": "live-ladder-start", "persists": True, "dry_run": False}


def _ladder_mcfg():
    return _mcfg(task_name="cherrypick-ladder-live-loop", disarm_time="20:00", log="ladder_live.log")


def _arm_standing():
    supervisor.arm_record_path("ladder").write_text(json.dumps(_STANDING), encoding="utf-8")


def test_a_standing_ladder_arm_past_the_window_is_neither_removed_nor_halted(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, status_obj={"armed_for": _TODAY, "standing": True})
    _arm_standing()
    _jobs({"ladder-live": {"enabled": False, "enabled_reason": "past disarm 20:00 (+30m grace)"}})
    out = wd._check_live("ladder", _ladder_mcfg(), _LADDER_PAST, False)
    assert supervisor.arm_record_path("ladder").exists()
    assert not (tmp_path / "halt-live.flag").exists()
    assert not any(f.status == CRITICAL for f in out)


def test_a_standing_ladder_arm_with_a_tick_still_running_past_the_window_still_halts(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, status_obj={"armed_for": _TODAY, "standing": True})
    _arm_standing()
    _jobs(
        {
            "ladder-live": {
                "enabled": True,
                "last_start": _iso_ago(10, _LADDER_PAST),
                "running_pid": os.getpid(),
            }
        }
    )
    out = wd._check_live("ladder", _ladder_mcfg(), _LADDER_PAST, False)
    assert any(f.key == "ladder.live_disarm" and f.status == CRITICAL for f in out)
    assert (tmp_path / "halt-live.flag").exists()


def test_a_standing_ladder_tick_finishing_at_the_cutoff_does_not_halt(monkeypatch, tmp_path):
    """A standing record is still there at the cutoff, as a per-day one is not: a tick that started at
    20:29:50 and is still finishing when the watchdog passes at 20:30:05 is no failed stop."""
    at_cutoff = datetime(2026, 7, 30, 20, 30, 5)
    _setup(monkeypatch, tmp_path, status_obj={"armed_for": _TODAY, "standing": True})
    _arm_standing()
    running = {"enabled": True, "last_start": _iso_ago(0.25, at_cutoff), "running_pid": os.getpid()}
    _jobs({"ladder-live": running})
    out = wd._check_live("ladder", _ladder_mcfg(), at_cutoff, False)
    assert not (tmp_path / "halt-live.flag").exists()
    assert not any(f.status == CRITICAL for f in out)


@pytest.mark.parametrize(
    "when",
    [datetime(2026, 8, 1, 10, 0), datetime(2026, 7, 30, 7, 0)],  # a Saturday; a weekday before 08:00
    ids=["saturday", "before-the-window"],
)
def test_a_standing_ladder_arm_off_hours_is_kept_and_raises_nothing(monkeypatch, tmp_path, when):
    status = {"armed_for": when.date().isoformat(), "armed_today": True, "standing": True}
    _setup(monkeypatch, tmp_path, status_obj=status)
    _arm_standing()
    _jobs({"ladder-live": {"enabled": True, "last_start": _iso_ago(60 * 14, when), "last_exit_code": 0}})
    out = wd._check_live("ladder", _ladder_mcfg(), when, False)
    assert supervisor.arm_record_path("ladder").exists()
    assert not (tmp_path / "halt-live.flag").exists()
    assert not any(f.status == CRITICAL for f in out), [(f.key, f.message) for f in out]


def test_a_standing_earnings_arm_holding_overnight_is_kept_and_raises_nothing(monkeypatch, tmp_path):
    """Past its cutoff with a condor held: both the arm and the position are meant to outlive the day."""
    past = datetime(2026, 7, 30, 16, 45)
    status = {"armed_for": _TODAY, "standing": True, "holds_overnight": True, "session_settled": False}
    _setup(monkeypatch, tmp_path, status_obj={**status, "manage_blockers": [], "overdue_settlement": []})
    supervisor.arm_record_path("earnings").write_text(json.dumps(_STANDING), encoding="utf-8")
    _jobs({"earnings-live": {"enabled": True, "last_start": _iso_ago(15, past), "last_exit_code": 0}})
    mcfg = _mcfg(task_name="cherrypick-earnings-live-loop", disarm_time="16:00", log="earnings_live.log")
    out = wd._check_live("earnings", mcfg, past, False)
    assert supervisor.arm_record_path("earnings").exists()
    assert not (tmp_path / "halt-live.flag").exists()
    assert not any(f.status == CRITICAL for f in out), [(f.key, f.message) for f in out]


def test_a_standing_arm_stamp_on_another_module_is_not_honoured(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, status_obj={"armed_for": "2026-07-27"})
    supervisor.arm_record_path("flies").write_text(
        json.dumps({**_STANDING, "armed_by": "x"}), encoding="utf-8"
    )
    _jobs({})
    out = wd._check_live("flies", _mcfg(), _MIDDAY, True)
    assert any(f.key == "flies.live_disarm" for f in out)
    assert not supervisor.arm_record_path("flies").exists()


def test_live_armed_modules_counts_a_standing_ladder_arm(monkeypatch, tmp_path):
    _arm_standing()
    assert wd.live_armed_modules(datetime(2026, 7, 30, 11, 0)) == ["ladder"]


def test_a_standing_ladder_arm_is_removed_when_ladder_is_disabled(monkeypatch, tmp_path):
    _arm_standing()
    cfg = {"modules": {"ladder": {"enabled": False, "live": {"task_name": "cherrypick-ladder-live-loop"}}}}
    out = wd._standing_arms_of_disabled_modules(cfg)
    assert not supervisor.arm_record_path("ladder").exists()
    assert [f.key for f in out] == ["ladder.live_disarm"]
    from cherrypick.core import live as _live

    [row] = [r for r in _live.arm_events("ladder") if r["event"] == "disarm"]
    assert (row["actor"], row["reason"], row["record_date"]) == ("watchdog", "module_disabled", "2026-07-27")


def test_a_standing_arm_of_an_enabled_module_is_left_alone(monkeypatch, tmp_path):
    _arm_standing()
    cfg = {"modules": {"ladder": {"enabled": True, "live": {"task_name": "cherrypick-ladder-live-loop"}}}}
    assert wd._standing_arms_of_disabled_modules(cfg) == []
    assert supervisor.arm_record_path("ladder").exists()


# --------------------------------------------------------------------------- a further ladder account's arm
_LOGIN_KEY = "ladder.margin"


def _arm_login(record=_STANDING, key=_LOGIN_KEY):
    path = supervisor.arm_record_path(key)
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


def test_a_login_s_standing_arm_past_the_window_is_neither_removed_nor_halted(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, status_obj={"armed_for": _TODAY, "standing": True})
    path = _arm_login()
    _jobs({"ladder-live.margin": {"enabled": False}})
    out = wd._check_live("ladder", _ladder_mcfg(), _LADDER_PAST, False, login="margin")
    assert path.exists() and not liveops.halt_flag_path().exists()
    assert not any(f.status == CRITICAL for f in out)


def test_a_login_s_standing_tick_stuck_past_the_window_halts(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, status_obj={"armed_for": _TODAY, "standing": True})
    _arm_login()
    stuck = {"enabled": True, "last_start": _iso_ago(10, _LADDER_PAST), "running_pid": os.getpid()}
    _jobs({"ladder-live.margin": stuck})
    out = wd._check_live("ladder", _ladder_mcfg(), _LADDER_PAST, False, login="margin")
    assert any(f.key == "ladder.margin.live_disarm" and f.status == CRITICAL for f in out)
    assert liveops.halt_flag_path().exists()


@pytest.mark.parametrize("module", ["ladder", "meic"])
def test_a_login_s_per_day_arm_past_the_window_is_removed(monkeypatch, tmp_path, module):
    """A MEIC login's `persists` stamp is not honored either: only `ARM_PERSISTS` modules stand."""
    _setup(monkeypatch, tmp_path, status_obj={"armed_for": _TODAY})
    record = {"date": _TODAY, "persists": True} if module == "meic" else {"date": _TODAY}
    path = _arm_login(record, f"{module}.margin")
    _jobs({f"{module}-live.margin": {"enabled": False}})
    wd._check_live(module, _ladder_mcfg(), _LADDER_PAST, False, login="margin")
    assert not path.exists() and not liveops.halt_flag_path().exists()


def test_live_armed_modules_counts_a_login_s_standing_arm():
    _arm_login()
    _arm_login(key="meic.margin")  # MEIC's arm is per-day: a stamp from another day arms nothing
    assert wd.live_armed_modules(datetime(2026, 7, 30, 11, 0)) == [_LOGIN_KEY]


def _ladder_config(monkeypatch, tmp_path, entry, *, enabled=True, logins=("margin",)):
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path / "home"))
    config = tmp_path / "home" / "config" / "ladder.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(entry if isinstance(entry, str) else json.dumps(entry), encoding="utf-8")
    ladder = {"enabled": enabled, "live": {"task_name": "cherrypick-ladder-live-loop"}}
    return {"broker": {"logins": [{"name": n} for n in logins]}, "modules": {"ladder": ladder}}


def _working_buy(tmp_path):
    import sqlite3

    folder = tmp_path / "home" / "data" / "ladder" / "margin"
    folder.mkdir(parents=True)
    conn = sqlite3.connect(folder / "live_trades.db")
    conn.execute("CREATE TABLE ladder_positions (id INTEGER PRIMARY KEY, status TEXT)")
    conn.execute("CREATE TABLE ladder_orders (id INTEGER PRIMARY KEY, final INTEGER)")
    conn.execute("INSERT INTO ladder_orders (final) VALUES (0)")
    conn.commit()
    conn.close()


def _margin(on):
    return {"live_accounts": {"margin": {"enabled": on}}}


def test_a_login_s_standing_arm_ends_with_its_module(monkeypatch, tmp_path):
    cfg = _ladder_config(monkeypatch, tmp_path, _margin(True), enabled=False)
    main, login = supervisor.arm_record_path("ladder"), _arm_login()
    _arm_standing()
    out = wd._standing_arms_of_disabled_modules(cfg)
    assert not main.exists() and not login.exists()
    assert sorted(f.key for f in out) == ["ladder.live_disarm", "ladder.margin.live_disarm"]
    from cherrypick.core import live as _live

    for key in ("ladder", _LOGIN_KEY):  # each disarm is journaled under its own account
        [row] = [r for r in _live.arm_events(key) if r["event"] == "disarm"]
        assert row["reason"] == "module_disabled"


@pytest.mark.parametrize(
    "entry, logins",
    [(_margin(False), ("margin",)), ({"live_accounts": {}}, ("margin",)), (_margin(True), ())],
    ids=["switched-off", "entry-removed", "login-removed"],
)
def test_a_flat_login_with_no_live_job_loses_its_standing_arm(monkeypatch, tmp_path, entry, logins):
    """No job means no tick to end the arm, so switching it back on would trade on the old YES."""
    cfg = _ladder_config(monkeypatch, tmp_path, entry, logins=logins)
    login = _arm_login()
    _arm_standing()
    out = wd._standing_arms_of_disabled_modules(cfg)
    assert not login.exists() and supervisor.arm_record_path("ladder").exists()
    assert [f.key for f in out] == ["ladder.margin.live_disarm"] and "fresh arm" in out[0].message
    from cherrypick.core import live as _live

    [row] = [r for r in _live.arm_events(_LOGIN_KEY) if r["event"] == "disarm"]
    assert (row["actor"], row["reason"]) == ("watchdog", "account_disabled")
    assert not [r for r in _live.arm_events("ladder") if r["event"] == "disarm"]


def test_a_login_that_still_has_a_live_job_keeps_its_standing_arm(monkeypatch, tmp_path):
    cfg = _ladder_config(monkeypatch, tmp_path, _margin(True))
    login = _arm_login()
    assert wd._standing_arms_of_disabled_modules(cfg) == [] and login.exists()
    # Off with a buy resting: its own tick cancels the buy and then ends the arm.
    cfg = _ladder_config(monkeypatch, tmp_path, _margin(False))
    _working_buy(tmp_path)
    assert wd._standing_arms_of_disabled_modules(cfg) == [] and login.exists()


def test_a_config_that_cannot_be_read_ends_no_login_s_arm(monkeypatch, tmp_path):
    cfg = _ladder_config(monkeypatch, tmp_path, '{"live_accounts": {')
    login = _arm_login()
    assert wd._standing_arms_of_disabled_modules(cfg) == [] and login.exists()


def test_a_login_s_arm_is_not_ended_under_a_running_tick(monkeypatch, tmp_path):
    """A tick begun before the switch-off may be placing a buy the ledger does not show yet."""
    cfg = _ladder_config(monkeypatch, tmp_path, _margin(False))
    login = _arm_login()
    _jobs({"ladder-live.margin": {"last_start": _iso_ago(0.2), "running_pid": os.getpid()}})
    assert wd._standing_arms_of_disabled_modules(cfg) == [] and login.exists()
