"""The shared streamer health check (`_check_streamer_health`) and the top-level producer watchdog
(`_check_producer`). This is the silence-based restart contract MEIC's streamer and the standalone
producer share — the load-bearing bit of the walk-away guarantee — so it's exercised directly.
"""

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from cherrypick.orchestrator import watchdog as wd

pytestmark = pytest.mark.unit


class _Result:
    def __init__(self, returncode, stdout):
        self.returncode = returncode
        self.stdout = stdout


@pytest.fixture
def calls(monkeypatch):
    """Record restart side-effects instead of shelling out."""
    rec = {"start": [], "stop": []}
    monkeypatch.setattr(wd, "_start_streamer", lambda root, argv: (rec["start"].append(argv), True)[1])
    monkeypatch.setattr(wd, "_stop_streamer", lambda root, spec: (rec["stop"].append(spec), True)[1])
    return rec


def _spec(**overrides):
    spec = {
        "status_argv": ["run.py", "--status"],
        "start_argv": ["run.py"],
        "stop_argv": ["run.py", "--stop"],
        "auto_restart": True,
        "stale_restart_seconds": 240,
    }
    spec.update(overrides)
    return spec


def _status(monkeypatch, payload, returncode=0):
    monkeypatch.setattr(
        wd,
        "_run_module",
        lambda root, argv, timeout=15: _Result(returncode, json.dumps(payload)),
    )


def test_running_fresh_is_ok(monkeypatch, calls, tmp_path):
    _status(monkeypatch, {"running": True})
    findings = wd._check_streamer_health("streamer", tmp_path, _spec())
    assert len(findings) == 1 and findings[0].status == wd.OK
    assert calls["start"] == [] and calls["stop"] == []


def test_down_triggers_restart(monkeypatch, calls, tmp_path):
    _status(monkeypatch, {"running": False})
    findings = wd._check_streamer_health("streamer", tmp_path, _spec())
    assert findings[0].status == wd.WARN and "was down" in findings[0].title
    assert calls["start"] == [["run.py"]] and calls["stop"] == []


def test_down_no_auto_restart_just_warns(monkeypatch, calls, tmp_path):
    _status(monkeypatch, {"running": False})
    findings = wd._check_streamer_health("streamer", tmp_path, _spec(auto_restart=False))
    assert findings[0].status == wd.WARN and findings[0].title == "Streamer down"
    assert calls["start"] == []


def test_stalled_stops_then_restarts(monkeypatch, calls, tmp_path):
    # running=true but silent for 999s, connected long ago (not settling) -> stop then start.
    _status(
        monkeypatch,
        {"running": True, "oldest_event_age_s": 999, "connected_since": "2020-01-01T00:00:00+00:00"},
    )
    findings = wd._check_streamer_health("streamer", tmp_path, _spec())
    assert "stalled" in findings[0].title
    assert calls["stop"] and calls["start"] == [["run.py"]]


def test_stalled_but_settling_does_not_restart(monkeypatch, calls, tmp_path):
    # Just reconnected (connection age < limit): stale but still resubscribing — must NOT restart-loop.
    recent = datetime.now(timezone.utc).isoformat()
    _status(monkeypatch, {"running": True, "oldest_event_age_s": 999, "connected_since": recent})
    findings = wd._check_streamer_health("streamer", tmp_path, _spec())
    assert findings[0].title == "Streamer stalled"  # reported, but not restart-looped while warming up
    assert calls["start"] == [] and calls["stop"] == []


def test_chain_fetch_error_triggers_restart_even_with_healthy_aggregate_ages(monkeypatch, calls, tmp_path):
    # running=true, aggregate ages fresh (other symbols ticking fine), but XSP's chain fetch failed --
    # the 2026-07-31 incident this check exists for.
    _status(
        monkeypatch,
        {
            "running": True,
            "oldest_event_age_s": 1.0,
            "underlyings_stale_age_s": 1.0,
            "connected_since": "2020-01-01T00:00:00+00:00",
            "chain_fetch_errors": {"XSP": "Couldn't parse response: <html>"},
        },
    )
    findings = wd._check_streamer_health("streamer", tmp_path, _spec())
    assert "stalled" in findings[0].title
    assert "XSP" in findings[0].message
    assert calls["stop"] and calls["start"] == [["run.py"]]


def test_chain_fetch_error_no_auto_restart_just_warns(monkeypatch, calls, tmp_path):
    _status(
        monkeypatch,
        {
            "running": True,
            "oldest_event_age_s": 1.0,
            "underlyings_stale_age_s": 1.0,
            "connected_since": "2020-01-01T00:00:00+00:00",
            "chain_fetch_errors": {"XSP": "boom"},
        },
    )
    findings = wd._check_streamer_health("streamer", tmp_path, _spec(auto_restart=False))
    assert findings[0].title == "Streamer stalled"
    assert calls["start"] == []


def test_an_unlisted_requested_date_warns_but_never_restarts(monkeypatch, calls, tmp_path):
    """A module asking for a date the broker does not list is a request problem. Until 2026-10-04
    it read as a chain-fetch stall, and the restart it triggered took every live module's quotes
    down with it, on every pass, while restarting could never list the date."""
    from cherrypick.core import streamcache

    _status(
        monkeypatch,
        {
            "running": True,
            "oldest_event_age_s": 1.0,
            "underlyings_stale_age_s": 1.0,
            "connected_since": "2020-01-01T00:00:00+00:00",
            "chain_fetch_errors": {"SLV@2027-09-17": streamcache.UNLISTED_EXPIRATION_ERROR},
        },
    )
    findings = wd._check_streamer_health("streamer", tmp_path, _spec())
    assert calls["stop"] == [] and calls["start"] == []
    assert not any("stalled" in f.title for f in findings)
    unlisted = [f for f in findings if f.key.endswith(".unlisted_expirations")]
    assert unlisted and unlisted[0].status == wd.WARN
    assert "SLV@2027-09-17" in unlisted[0].message


def test_a_real_fetch_error_beside_an_unlisted_date_still_restarts(monkeypatch, calls, tmp_path):
    from cherrypick.core import streamcache

    _status(
        monkeypatch,
        {
            "running": True,
            "oldest_event_age_s": 1.0,
            "underlyings_stale_age_s": 1.0,
            "connected_since": "2020-01-01T00:00:00+00:00",
            "chain_fetch_errors": {"XSP": "boom", "SLV@2027-09-17": streamcache.UNLISTED_EXPIRATION_ERROR},
        },
    )
    findings = wd._check_streamer_health("streamer", tmp_path, _spec())
    assert "stalled" in findings[0].title and "XSP" in findings[0].message
    assert "SLV@2027-09-17" not in findings[0].message
    assert calls["stop"]


def test_dead_underlying_triggers_restart_even_with_healthy_aggregate_ages(monkeypatch, calls, tmp_path):
    # running=true, every aggregate fresh (SPX ticking fine), but TQQQ's own spot subscription died
    # mid-flight -- the 2026-08-17..21 incident this check exists for: four sessions dead behind a
    # live SPX, pmcc reading no_long_chain, and nothing restarted.
    _status(
        monkeypatch,
        {
            "running": True,
            "oldest_event_age_s": 1.0,
            "underlyings_stale_age_s": 1.0,
            "connected_since": "2020-01-01T00:00:00+00:00",
            "chain_fetch_errors": {},
            "dead_underlyings": {"TQQQ": 311302.0},
        },
    )
    findings = wd._check_streamer_health("streamer", tmp_path, _spec())
    assert "stalled" in findings[0].title
    assert "TQQQ" in findings[0].message and "dead spot subscription" in findings[0].message
    assert calls["stop"] and calls["start"] == [["run.py"]]


def test_dead_underlying_no_auto_restart_just_warns(monkeypatch, calls, tmp_path):
    _status(
        monkeypatch,
        {
            "running": True,
            "oldest_event_age_s": 1.0,
            "underlyings_stale_age_s": 1.0,
            "connected_since": "2020-01-01T00:00:00+00:00",
            "dead_underlyings": {"TQQQ": 900.5},
        },
    )
    findings = wd._check_streamer_health("streamer", tmp_path, _spec(auto_restart=False))
    assert findings[0].title == "Streamer stalled"
    assert calls["start"] == []


def test_dead_underlyings_absent_degrades_cleanly(monkeypatch, calls, tmp_path):
    # A producer on code from before this field must not trip anything -- the running 08-17
    # producer is exactly that during the fault it can't see.
    _status(
        monkeypatch,
        {
            "running": True,
            "oldest_event_age_s": 1.0,
            "underlyings_stale_age_s": 1.0,
            "chain_fetch_errors": {},
        },
    )
    findings = wd._check_streamer_health("streamer", tmp_path, _spec())
    assert findings[0].status == wd.OK
    assert calls["start"] == [] and calls["stop"] == []


def test_no_chain_fetch_errors_and_healthy_ages_is_ok(monkeypatch, calls, tmp_path):
    _status(monkeypatch, {"running": True, "chain_fetch_errors": {}})
    findings = wd._check_streamer_health("streamer", tmp_path, _spec())
    assert findings[0].status == wd.OK
    assert calls["start"] == [] and calls["stop"] == []


def test_status_unreadable_is_unknown(monkeypatch, calls, tmp_path):
    _status(monkeypatch, {}, returncode=1)
    findings = wd._check_streamer_health("streamer", tmp_path, _spec())
    assert findings[0].title == "Streamer status unknown"
    assert calls["start"] == []


def test_label_is_used(monkeypatch, calls, tmp_path):
    _status(monkeypatch, {"running": True})
    findings = wd._check_streamer_health("some.label", tmp_path, _spec())
    assert findings[0].key == "some.label"


# --------------------------------------------------------------------------- top-level producer
def test_producer_dormant_without_config():
    assert wd._check_producer({}, in_session=True) == []
    assert wd._check_producer({"streamer": {"enabled": False}}, in_session=True) == []


def test_producer_off_hours_emits_ok_liveness_finding_without_restart(monkeypatch, calls, tmp_path):
    _status(monkeypatch, {"running": True})
    cfg = {"streamer": _spec(enabled=True, path=str(tmp_path))}
    findings = wd._check_producer(cfg, in_session=False)
    assert len(findings) == 1
    assert findings[0].status == wd.OK
    assert findings[0].key == "streamer"
    assert "off-hours" in findings[0].message
    assert calls["start"] == [] and calls["stop"] == []


def test_producer_off_hours_down_is_ok_not_warn(monkeypatch, calls, tmp_path):
    _status(monkeypatch, {"running": False})
    cfg = {"streamer": _spec(enabled=True, path=str(tmp_path))}
    findings = wd._check_producer(cfg, in_session=False)
    assert findings[0].status == wd.OK
    assert "not running" in findings[0].message
    assert calls["start"] == [] and calls["stop"] == []


def test_producer_off_hours_names_its_own_start(monkeypatch, calls, tmp_path):
    """`streamer.session_start` (2026-10-15) is the time the finding promises, not a hard-coded 9:15."""
    _status(monkeypatch, {"running": False})
    cfg = {"streamer": {**_spec(enabled=True, path=str(tmp_path)), "session_start": "08:45"}}
    assert "08:45 ET" in wd._check_producer(cfg, in_session=False)[0].message
    cfg = {"streamer": _spec(enabled=True, path=str(tmp_path))}
    assert "09:15 ET" in wd._check_producer(cfg, in_session=False)[0].message


def test_producer_off_hours_missing_checkout_is_ok_not_warn(tmp_path):
    cfg = {"streamer": _spec(enabled=True, path=str(tmp_path / "nope"))}
    findings = wd._check_producer(cfg, in_session=False)
    assert findings[0].status == wd.OK
    assert str(tmp_path) not in findings[0].message


def test_producer_active_when_enabled(monkeypatch, calls, tmp_path):
    _status(monkeypatch, {"running": True})
    cfg = {"streamer": _spec(enabled=True, path=str(tmp_path))}
    findings = wd._check_producer(cfg, in_session=True)
    assert len(findings) == 1 and findings[0].status == wd.OK and findings[0].key == "streamer"


def test_producer_missing_checkout_warns(tmp_path):
    cfg = {"streamer": _spec(enabled=True, path=str(tmp_path / "nope"))}
    findings = wd._check_producer(cfg, in_session=True)
    assert findings[0].status == wd.WARN and "checkout missing" in findings[0].title
    # this Finding's message is rendered verbatim into the served/static dashboard's Findings
    # panel (dashboard._findings_html) -- must never carry the absolute checkout path.
    assert str(tmp_path) not in findings[0].message


def test_service_missing_checkout_warns_without_leaking_path(tmp_path):
    cfg = {"services": [{"id": "gex-recorder", "enabled": True, "path": str(tmp_path / "nope")}]}
    findings = wd._check_services(cfg)
    assert findings[0].status == wd.WARN and "checkout missing" in findings[0].title
    assert str(tmp_path) not in findings[0].message


def _service_cfg(tmp_path, **overrides):
    svc = {"id": "gex-recorder", "enabled": True, "path": str(tmp_path), **_spec(**overrides)}
    return {"services": [svc]}


def test_service_stalled_is_recycled_stop_then_start(monkeypatch, calls, tmp_path):
    """Alive-but-wedged (the service's own heartbeat went silent): a plain start would lose to the
    wedged pid's single-instance lock, so the watchdog must stop THEN start."""
    _status(monkeypatch, {"running": True, "stalled": True, "heartbeat_age_seconds": 400})
    findings = wd._check_services(_service_cfg(tmp_path))
    assert findings[0].status == wd.WARN and "stalled — recycled" in findings[0].title
    assert "400" in findings[0].message
    assert len(calls["stop"]) == 1 and calls["start"] == [["run.py"]]


def test_service_stalled_without_auto_restart_only_warns(monkeypatch, calls, tmp_path):
    _status(monkeypatch, {"running": True, "stalled": True})
    findings = wd._check_services(_service_cfg(tmp_path, auto_restart=False))
    assert findings[0].status == wd.WARN and findings[0].title == "gex-recorder stalled"
    assert calls["stop"] == [] and calls["start"] == []


def test_service_running_not_stalled_takes_the_stale_config_path(monkeypatch, calls, tmp_path):
    _status(monkeypatch, {"running": True, "stalled": False})
    monkeypatch.setattr(
        wd, "_recycle_if_stale", lambda svc, root, sid: wd.Finding(f"service.{sid}", wd.OK, sid, "running")
    )
    findings = wd._check_services(_service_cfg(tmp_path))
    assert findings[0].status == wd.OK
    assert calls["stop"] == [] and calls["start"] == []


def test_service_without_stall_key_is_unchanged_behavior(monkeypatch, calls, tmp_path):
    """A service that never learned to publish `stalled` (or a pre-heartbeat daemon) keeps the
    original contract: running means healthy, nothing is touched."""
    _status(monkeypatch, {"running": True})
    monkeypatch.setattr(
        wd, "_recycle_if_stale", lambda svc, root, sid: wd.Finding(f"service.{sid}", wd.OK, sid, "running")
    )
    findings = wd._check_services(_service_cfg(tmp_path))
    assert findings[0].status == wd.OK
    assert calls["stop"] == [] and calls["start"] == []


# --- reconnect churn: the state no other check can see --------------------------------


def _churn(monkeypatch, tmp_path, label="streamer"):
    from cherrypick.orchestrator import config as cfgmod

    monkeypatch.setattr(cfgmod, "state_file", lambda name: tmp_path / name)
    return label


def test_churn_needs_a_baseline_before_it_can_judge(monkeypatch, tmp_path):
    """The first observation only records — a cumulative counter says nothing on its own."""
    label = _churn(monkeypatch, tmp_path)
    assert wd._streamer_churn_finding(label, {"reconnect_count": 40}) is None


def test_churn_warns_on_a_fast_reconnect_rate(monkeypatch, tmp_path):
    """2026-08-24's shape: the producer reported running and streamed between kills, so every
    other branch passed while it reconnected ~60x/hour."""
    label = _churn(monkeypatch, tmp_path)
    wd._streamer_churn_finding(label, {"reconnect_count": 40})
    # Rewind the baseline 10 minutes and jump the counter.
    p = tmp_path / "streamer-reconnects.json"
    state = json.loads(p.read_text())
    state[label]["at"] -= 600
    p.write_text(json.dumps(state))

    f = wd._streamer_churn_finding(label, {"reconnect_count": 50})
    assert f is not None and f.status == wd.WARN
    assert "churn" in f.title.lower()
    assert "10 reconnect" in f.message


def test_churn_is_quiet_for_an_ordinary_reconnect(monkeypatch, tmp_path):
    """A healthy day takes the odd reconnect; only a sustained RATE is the signal."""
    label = _churn(monkeypatch, tmp_path)
    wd._streamer_churn_finding(label, {"reconnect_count": 40})
    p = tmp_path / "streamer-reconnects.json"
    state = json.loads(p.read_text())
    state[label]["at"] -= 3600
    p.write_text(json.dumps(state))
    assert wd._streamer_churn_finding(label, {"reconnect_count": 42}) is None


def test_churn_rebaselines_when_the_counter_resets(monkeypatch, tmp_path):
    """A daemon restart zeroes the counter; a negative delta is a new baseline, never churn."""
    label = _churn(monkeypatch, tmp_path)
    wd._streamer_churn_finding(label, {"reconnect_count": 80})
    assert wd._streamer_churn_finding(label, {"reconnect_count": 0}) is None
    state = json.loads((tmp_path / "streamer-reconnects.json").read_text())
    assert state[label]["count"] == 0


def test_churn_ignores_a_status_without_the_counter(monkeypatch, tmp_path):
    label = _churn(monkeypatch, tmp_path)
    assert wd._streamer_churn_finding(label, {"running": True}) is None


# --------------------------------------------------------------------------- off-session identity
def _producer_cfg(root):
    return {"streamer": {"enabled": True, "path": str(root), **_spec()}}


def test_off_session_says_WHICH_producer_is_running(monkeypatch, tmp_path):
    """A bare boolean cannot see a process swap.

    On 2026-09-02 this finding read "running" at 06:32 UTC and again at 06:42 with a DIFFERENT
    process in between, started at 06:37:34 by something still unidentified — and that restart's
    reconnect snapshot poisoned curve's regime basis for the session. `--status` already returns
    both fields; carrying them makes the swap self-evident in the log.
    """
    _status(monkeypatch, {"running": True, "pid": 75492, "connected_since": "2026-09-02T06:37:37+00:00"})
    monkeypatch.setattr(wd.cfgmod, "module_root", lambda spec, name=None: tmp_path)

    findings = wd._check_producer(_producer_cfg(tmp_path), in_session=False)

    assert len(findings) == 1 and findings[0].status == wd.OK
    assert "pid=75492" in findings[0].message
    assert "since=2026-09-02T06:37:37+00:00" in findings[0].message


def test_off_session_identity_degrades_when_the_status_cannot_say(monkeypatch, tmp_path):
    """An older streamer, or a truncated status, must still produce the liveness line rather than a
    finding decorated with "pid=None"."""
    _status(monkeypatch, {"running": True})
    monkeypatch.setattr(wd.cfgmod, "module_root", lambda spec, name=None: tmp_path)

    findings = wd._check_producer(_producer_cfg(tmp_path), in_session=False)

    assert findings[0].status == wd.OK
    assert "running (off-hours" in findings[0].message
    assert "pid=" not in findings[0].message and "None" not in findings[0].message


def test_off_session_down_is_unchanged(monkeypatch, tmp_path):
    """Identity is only meaningful for a process that exists; the down message must not grow one."""
    _status(monkeypatch, {"running": False})
    monkeypatch.setattr(wd.cfgmod, "module_root", lambda spec, name=None: tmp_path)

    findings = wd._check_producer(_producer_cfg(tmp_path), in_session=False)

    assert findings[0].status == wd.OK
    assert "not running (off-hours" in findings[0].message and "pid=" not in findings[0].message


def test_stale_chain_triggers_restart_even_with_healthy_aggregate_ages(monkeypatch, calls, tmp_path):
    """The 2026-09-10 fault: the nightly reconnect at 23:58 ET reloaded the already-expired chain,
    the process survived the night, and every aggregate stayed fresh all session (the SPX index
    ticked, a 1DTE extra window ticked) while the base window served yesterday's expiration. A
    chain dated before the session is a stall the same way a dead chain fetch is."""
    _status(
        monkeypatch,
        {
            "running": True,
            "oldest_event_age_s": 3,
            "underlyings_stale_age_s": 3,
            "chain_fetch_errors": {},
            "stale_chains": {"SPX": "2026-09-09"},
        },
    )
    findings = wd._check_streamer_health("streamer", tmp_path, _spec())
    assert calls["stop"] and calls["start"]
    assert findings[0].status == wd.WARN
    assert "SPX" in findings[0].message and "2026-09-09" in findings[0].message


def test_stale_chains_absent_degrades_cleanly(monkeypatch, calls, tmp_path):
    _status(monkeypatch, {"running": True, "oldest_event_age_s": 3, "chain_fetch_errors": {}})
    findings = wd._check_streamer_health("streamer", tmp_path, _spec())
    assert findings[0].status == wd.OK
    assert calls["start"] == [] and calls["stop"] == []


# --------------------------------------------------------------------------- overnight symbols
# `streamer.overnight_symbols` keeps the producer up outside the session while those symbols' venues
# trade (`timeutil.in_extended_hours`), so their quotes stay current around the clock. On 2026-12-08
# the machine rebooted at 01:44 ET and nothing restarted the streamer until 09:15.
def _overnight_cfg(root, symbols=("SOXL", "TQQQ"), **overrides):
    spec = {"enabled": True, "path": str(root), **_spec(**overrides), "overnight_symbols": list(symbols)}
    return {"streamer": spec}


def _old_connection():
    return "2026-01-01T00:00:00+00:00"


def test_overnight_down_is_started(monkeypatch, calls, tmp_path):
    _status(monkeypatch, {"running": False})
    findings = wd._check_producer(_overnight_cfg(tmp_path), in_session=False, extended_hours=True)
    assert len(calls["start"]) == 1 and calls["stop"] == []
    assert findings[0].status == wd.WARN and "overnight" in findings[0].title.lower()


def test_overnight_needs_its_symbols(monkeypatch, calls, tmp_path):
    """Without `overnight_symbols` the off-session check is exactly what it was."""
    _status(monkeypatch, {"running": False})
    cfg = {"streamer": _spec(enabled=True, path=str(tmp_path))}
    findings = wd._check_producer(cfg, in_session=False, extended_hours=True)
    assert calls["start"] == [] and findings[0].status == wd.OK
    assert "not running (off-hours" in findings[0].message


def test_overnight_outside_extended_hours_is_unchanged(monkeypatch, calls, tmp_path):
    _status(monkeypatch, {"running": False})
    findings = wd._check_producer(_overnight_cfg(tmp_path), in_session=False, extended_hours=False)
    assert calls["start"] == [] and findings[0].status == wd.OK


def test_overnight_fresh_quote_is_ok(monkeypatch, calls, tmp_path):
    _status(
        monkeypatch,
        {
            "running": True,
            "connected_since": _old_connection(),
            "oldest_event_age_s": 9000,  # SPX options are silent overnight: never judged here
            "underlyings_stale_age_s": 9000,
            "underlying_quote_ages_s": {"SOXL": 4.0, "TQQQ": 2000.0, "SPX": 9000.0},
        },
    )
    findings = wd._check_producer(_overnight_cfg(tmp_path), in_session=False, extended_hours=True)
    assert calls["start"] == [] and calls["stop"] == []
    assert findings[0].status == wd.OK and "SOXL" in findings[0].message


def test_overnight_silent_quotes_restart(monkeypatch, calls, tmp_path):
    _status(
        monkeypatch,
        {
            "running": True,
            "connected_since": _old_connection(),
            "underlying_quote_ages_s": {"SOXL": 1500.0, "TQQQ": 1300.0},
        },
    )
    findings = wd._check_producer(_overnight_cfg(tmp_path), in_session=False, extended_hours=True)
    assert len(calls["stop"]) == 1 and len(calls["start"]) == 1
    assert findings[0].status == wd.WARN


def test_overnight_silence_limit_is_config(monkeypatch, calls, tmp_path):
    _status(
        monkeypatch,
        {"running": True, "connected_since": _old_connection(), "underlying_quote_ages_s": {"SOXL": 1500.0}},
    )
    cfg = _overnight_cfg(tmp_path, symbols=("SOXL",), overnight_stale_seconds=1800)
    wd._check_producer(cfg, in_session=False, extended_hours=True)
    assert calls["start"] == [] and calls["stop"] == []


def test_overnight_settling_does_not_restart(monkeypatch, calls, tmp_path):
    just_now = datetime.now(timezone.utc).isoformat()
    _status(
        monkeypatch,
        {"running": True, "connected_since": just_now, "underlying_quote_ages_s": {"SOXL": 5000.0}},
    )
    wd._check_producer(_overnight_cfg(tmp_path), in_session=False, extended_hours=True)
    assert calls["start"] == [] and calls["stop"] == []


def test_overnight_symbol_nobody_streams_warns_without_restart(monkeypatch, calls, tmp_path):
    """A restart cannot subscribe a symbol no module requests: say so instead of looping."""
    _status(
        monkeypatch,
        {"running": True, "connected_since": _old_connection(), "underlying_quote_ages_s": {"SPX": 9000.0}},
    )
    findings = wd._check_producer(_overnight_cfg(tmp_path), in_session=False, extended_hours=True)
    assert calls["start"] == [] and calls["stop"] == []
    assert findings[0].status == wd.WARN and "SOXL" in findings[0].message


def test_overnight_no_auto_restart_only_warns(monkeypatch, calls, tmp_path):
    _status(monkeypatch, {"running": False})
    findings = wd._check_producer(
        _overnight_cfg(tmp_path, auto_restart=False), in_session=False, extended_hours=True
    )
    assert calls["start"] == [] and findings[0].status == wd.WARN


def test_overnight_held_producer_is_left_alone(monkeypatch, calls, tmp_path):
    _status(monkeypatch, {"running": False})
    monkeypatch.setattr(wd._holds, "is_held", lambda name: {"by": "test"})
    monkeypatch.setattr(wd._holds, "describe", lambda name, held: "held for a test")
    findings = wd._check_producer(_overnight_cfg(tmp_path), in_session=False, extended_hours=True)
    assert calls["start"] == [] and findings[0].status == wd.OK


# -- a streamer refused at login is held, not restarted (#2186) --------------------------------------
# Nobody keeps the detached streamer's exit code, so its `--status` says so (`auth_dead`), and the
# watchdog places the auth hold. Restarting it would only start another copy on the dead token.


@pytest.fixture
def notices(monkeypatch):
    from cherrypick.orchestrator import authhold

    sent = []
    monkeypatch.setattr(authhold, "_notify", lambda *a: sent.append(a))
    return sent


DEAD_LOGINS = {"streamer": "main", "streamer.margin": "margin"}  # streamer label -> broker login name


@pytest.mark.parametrize("label", sorted(DEAD_LOGINS))
def test_a_dead_login_is_held_not_restarted(monkeypatch, calls, tmp_path, notices, label):
    login = DEAD_LOGINS[label]
    from cherrypick.orchestrator import holds

    _status(monkeypatch, {"running": False, "auth_dead": True})
    findings = wd._check_streamer_health(label, tmp_path, _spec())
    assert calls["start"] == []
    h = holds.is_held(label)
    assert h and h["reason"] == "auth" and h["login"] == login and h["by"] == "watchdog"
    assert f"auth setup --login {login}" in findings[0].message
    assert len(notices) == 1

    again = wd._check_streamer_health(label, tmp_path, _spec())
    assert calls["start"] == [] and len(notices) == 1
    assert "stopped on purpose" not in again[0].message and f"--login {login}" in again[0].message


def test_overnight_a_dead_login_is_held_not_started(monkeypatch, calls, tmp_path, notices):
    from cherrypick.orchestrator import holds

    _status(monkeypatch, {"running": False, "auth_dead": True})
    findings = wd._check_streamer_overnight("streamer.margin", tmp_path, _spec(), ["SOXL"])
    assert calls["start"] == []
    assert holds.is_held("streamer.margin")["reason"] == "auth"
    assert "--login margin" in findings[0].message


# --------------------------------------------------------- failed-connection alert (#2186 item 10)
def _failing(n, klass="other", since="2026-12-23T14:00:00+00:00"):
    return {
        "running": True,
        "consecutive_failures": n,
        "failing_since": since if n else None,
        "last_error_class": klass if n else None,
        "last_error": "Couldn't parse response: <HTML>" if klass == "outage" else "timed out",
    }


def _reconnects(findings):
    return [f for f in findings if f.key == "streamer.reconnects"]


@pytest.fixture
def churn_home(monkeypatch, tmp_path):
    monkeypatch.setattr(wd, "_streamer_churn_state_path", lambda: tmp_path / "streamer-reconnects.json")


def test_below_the_threshold_is_ok(monkeypatch, calls, tmp_path, churn_home):
    _status(monkeypatch, _failing(4))
    found = _reconnects(wd._check_streamer_health("streamer", tmp_path, _spec()))
    assert len(found) == 1 and found[0].status == wd.OK


def test_at_the_threshold_warns_with_how_long_and_why(monkeypatch, calls, tmp_path, churn_home):
    _status(monkeypatch, _failing(5))
    (f,) = _reconnects(wd._check_streamer_health("streamer", tmp_path, _spec()))
    assert f.status == wd.WARN
    assert "5 failed" in f.message and "since" in f.message and "timed out" in f.message


def test_an_outage_says_the_broker_is_serving_an_error_page(monkeypatch, calls, tmp_path, churn_home):
    _status(monkeypatch, _failing(9, "outage"))
    (f,) = _reconnects(wd._check_streamer_health("streamer", tmp_path, _spec()))
    assert f.status == wd.WARN and "error page" in f.message


def test_no_record_means_no_finding(monkeypatch, calls, tmp_path, churn_home):
    _status(monkeypatch, {"running": True})
    assert _reconnects(wd._check_streamer_health("streamer", tmp_path, _spec())) == []


def test_the_threshold_comes_from_config(monkeypatch, calls, tmp_path, churn_home):
    _status(monkeypatch, _failing(3))
    (f,) = _reconnects(wd._check_streamer_health("streamer", tmp_path, _spec(reconnect_alert_failures=3)))
    assert f.status == wd.WARN


def test_a_held_streamer_raises_no_alert(monkeypatch, calls, tmp_path, churn_home):
    monkeypatch.setattr(wd._holds, "is_held", lambda name: {"by": "run.py stop"})
    _status(monkeypatch, _failing(50))
    assert _reconnects(wd._check_streamer_health("streamer", tmp_path, _spec())) == []


# --------------------------------------------------------------------------- a status that cannot be read
# 2026-12-31: one failed read while the nightly backup loaded the machine warned "status unknown" about a
# recorder that ran throughout, and did not say why the read failed.
def _answers(monkeypatch, *answers):
    """Each status read takes the next answer: a payload, a `_Result`, or an exception to raise."""
    asked = []

    def run(root, argv, timeout=15):
        answer = answers[len(asked)]
        asked.append(timeout)
        if isinstance(answer, Exception):
            raise answer
        return _Result(0, json.dumps(answer)) if isinstance(answer, dict) else answer

    monkeypatch.setattr(wd, "_run_module", run)
    return asked


def _timed_out(seconds):
    return subprocess.TimeoutExpired(["python", "run.py", "--status"], seconds)


def _check(which, tmp_path):
    if which == "service":
        return wd._check_services(_service_cfg(tmp_path))
    if which == "overnight":
        return wd._check_streamer_overnight("streamer", tmp_path, _spec(), ["SOXL"])
    if which == "off-hours":
        cfg = {"streamer": _spec(enabled=True, path=str(tmp_path))}
        return wd._check_producer(cfg, in_session=False)
    return wd._check_streamer_health("streamer", tmp_path, _spec())


CHECKS = ["service", "session", "overnight", "off-hours"]


@pytest.mark.parametrize("which", CHECKS)
def test_one_slow_status_read_is_asked_again_and_warns_nobody(which, monkeypatch, calls, tmp_path):
    up = {"running": True, "underlying_quote_ages_s": {"SOXL": 1}}
    asked = _answers(monkeypatch, _timed_out(15), up)
    findings = _check(which, tmp_path)
    assert [f.status for f in findings] == [wd.OK]
    assert len(asked) == 2 and asked[1] > asked[0]
    assert calls == {"start": [], "stop": []}


@pytest.mark.parametrize("which", CHECKS)
def test_a_status_never_read_says_why_and_restarts_nothing(which, monkeypatch, calls, tmp_path):
    failed = _Result(3, "")
    failed.stderr = "Traceback\n  " + str(Path.home()) + "\nValueError: no config\n"
    _answers(monkeypatch, _timed_out(15), failed)
    (finding,) = _check(which, tmp_path)
    assert finding.status == (wd.OK if which == "off-hours" else wd.WARN)
    assert "no answer in 15 s, then exit 3 (ValueError: no config)" in finding.message
    assert calls == {"start": [], "stop": []}


def test_the_reason_never_carries_the_home_path(monkeypatch, calls, tmp_path):
    lost = FileNotFoundError(f"no such file: {Path.home() / 'x' / 'run.py'}")
    _answers(monkeypatch, lost, lost)
    (finding,) = _check("service", tmp_path)
    assert "FileNotFoundError" in finding.message and str(Path.home()) not in finding.message


def test_a_daemon_that_says_it_is_down_is_not_asked_twice(monkeypatch, calls, tmp_path):
    asked = _answers(monkeypatch, {"running": False})
    assert "was down" in _check("service", tmp_path)[0].title
    assert len(asked) == 1 and calls["start"] == [["run.py"]]
