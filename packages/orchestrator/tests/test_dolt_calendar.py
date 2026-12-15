"""The earnings-calendar read after a Dolt pull, and the watchdog warning built on it.

On 2026-09-27 a pull succeeded but the calendar read straight after it failed once; the null it
wrote sat in the state file until the next day's pull, so the watchdog warned every hour about a
calendar that answered fine minutes later -- and could not say why, because the error was
swallowed. These pin the fix: the read retries, a failure is recorded with its reason, and the
warning quotes it and names the way to clear it.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from cherrypick.orchestrator import config as cfgmod
from cherrypick.orchestrator import watchdog

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "refresh_dolt_data.py"


def _module():
    spec = importlib.util.spec_from_file_location("refresh_dolt_data", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rdd = _module()


def _flaky(*answers):
    calls = iter(answers)

    def read():
        answer = next(calls)
        if isinstance(answer, Exception):
            raise answer
        return answer

    return read


def test_a_read_that_fails_once_after_a_pull_is_retried():
    read = _flaky(ConnectionError("server settling"), "2026-11-06")
    assert rdd.calendar_max_date(read, attempts=3, pause=lambda: None) == ("2026-11-06", None)


def test_a_read_that_keeps_failing_records_why():
    read = _flaky(*(ConnectionError("refused"),) * 3)
    value, error = rdd.calendar_max_date(read, attempts=3, pause=lambda: None)
    assert value is None and error == "ConnectionError: refused"


def test_an_empty_calendar_is_an_error_not_a_date():
    value, error = rdd.calendar_max_date(_flaky(None, None), attempts=2, pause=lambda: None)
    assert value is None and "empty" in error


def _state(**fields):
    path = cfgmod.state_file("dolt_data.json")  # where the watchdog reads it
    path.write_text(json.dumps({"refreshed_at": "2026-09-27T16:13:30+00:00", **fields}), encoding="utf-8")


def _calendar_finding():
    cfg = {"capabilities": {"dolt": True}, "modules": {"earnings": {"enabled": True}}}
    found = [f for f in watchdog._check_earnings_calendar(cfg) if f.key == "earnings.calendar"]
    return found[0] if found else None


def test_the_warning_quotes_the_recorded_error_and_names_the_recheck():
    _state(earnings_calendar_max_date=None, earnings_calendar_error="ConnectionError: refused")
    finding = _calendar_finding()
    assert finding is not None and finding.status == watchdog.WARN
    assert "ConnectionError: refused" in finding.message and "--recheck" in finding.message


# --------------------------------------------------------------------------- compaction


def _clone(tmp_path: Path, name: str, loose: int, archived: int = 1000) -> Path:
    noms = tmp_path / name / ".dolt" / "noms"
    (noms / "oldgen").mkdir(parents=True)
    (noms / ("a" * 32)).write_bytes(b"x" * loose)  # a table file a pull left
    (noms / "oldgen" / f"{'b' * 32}.darc").write_bytes(b"x" * archived)  # already compacted
    (noms / "manifest").write_bytes(b"x" * 50)
    return tmp_path / name


def test_loose_bytes_counts_table_files_not_archives_or_the_manifest(tmp_path):
    repo = _clone(tmp_path, "stocks", loose=700, archived=5000)
    assert rdd.loose_bytes(repo) == 700
    assert rdd.loose_bytes(tmp_path / "missing") == 0


def test_only_a_clone_past_the_threshold_is_compacted(tmp_path):
    _clone(tmp_path, "stocks", loose=900)
    _clone(tmp_path, "earnings", loose=100)
    ran = []
    out = rdd.compact_loose(tmp_path, ["stocks", "earnings"], threshold=500, gc=ran.append)
    assert ran == ["stocks"]
    assert out["stocks"]["compacted"] is True and "before_bytes" in out["stocks"]
    assert out["earnings"] == {"loose_bytes": 100, "compacted": False}


def test_a_failed_compaction_is_recorded_not_raised(tmp_path):
    _clone(tmp_path, "stocks", loose=900)

    def boom(name):
        raise RuntimeError("server busy")

    out = rdd.compact_loose(tmp_path, ["stocks"], threshold=500, gc=boom)
    assert out["stocks"]["compacted"] is False
    assert out["stocks"]["error"] == "RuntimeError: server busy"


def _bare_clone(tmp_path, name="earnings"):
    repo = tmp_path / name
    (repo / ".dolt").mkdir(parents=True)
    return repo


class _Refused(Exception):
    errno = 2003


def test_the_pull_goes_through_the_running_server(tmp_path, monkeypatch):
    """2026-10-09: the CLI pull opened a server-held clone read-only and failed; through the server
    it lands, and the CLI is never run while a server answers."""
    monkeypatch.setattr(rdd, "_pull_cli", lambda repo: (_ for _ in ()).throw(AssertionError("cli ran")))
    got = rdd._pull(_bare_clone(tmp_path), via_server=lambda name: f"{name}: merge successful")
    assert got == {"ok": True, "via": "server", "tail": ["earnings: merge successful"]}


def test_only_an_unreachable_server_falls_back_to_the_cli(tmp_path, monkeypatch):
    monkeypatch.setattr(rdd, "_pull_cli", lambda repo: {"ok": True, "via": "cli"})

    def refused(name):
        raise _Refused("Can't connect to MySQL server on '127.0.0.1:3306'")

    assert rdd._pull(_bare_clone(tmp_path), via_server=refused) == {"ok": True, "via": "cli"}


def test_a_pull_the_server_refuses_is_recorded_not_retried_by_the_cli(tmp_path, monkeypatch):
    monkeypatch.setattr(rdd, "_pull_cli", lambda repo: (_ for _ in ()).throw(AssertionError("cli ran")))

    def conflicted(name):
        raise RuntimeError("merge conflict in earnings_calendar")

    got = rdd._pull(_bare_clone(tmp_path), via_server=conflicted)
    assert got["ok"] is False and got["via"] == "server" and "merge conflict" in got["reason"]


def test_a_pull_the_server_answers_with_a_conflict_is_not_ok(tmp_path, monkeypatch):
    """2026-12-13 (#2066): DOLT_PULL answered with this message, nothing merged, and the pull was
    recorded ok, so the clone sat on a stale stopgap and the watchdog said nothing."""
    monkeypatch.setattr(rdd, "_pull_cli", lambda repo: (_ for _ in ()).throw(AssertionError("cli ran")))
    message = "merge has unresolved conflicts or constraint violations"
    got = rdd._pull(_bare_clone(tmp_path), via_server=lambda name: message)
    assert got["ok"] is False and got["via"] == "server" and got["reason"] == message


# ----------------------------------------------------------------- future announcements lost upstream
#
# 2026-12-05: upstream's weekly calendar update deleted every announcement after 12-04 and added
# none. The pull "succeeded"; the running-out warning fired but told the reader to rerun the pull,
# which could not help. A drop that keeps one far-off date would not have warned at all.


def test_a_pull_records_the_future_announcements_before_and_after_it(monkeypatch):
    counts = iter([197, 0])
    written = {}
    monkeypatch.setattr(rdd, "_read_forward_once", lambda after: next(counts))
    monkeypatch.setattr(
        rdd, "_pull", lambda repo: {"ok": True, "via": "server", "tail": ["merge successful"]}
    )
    monkeypatch.setattr(rdd, "calendar_max_date", lambda: ("2026-12-04", None))
    monkeypatch.setattr(rdd, "compact_loose", lambda base, names: {})
    monkeypatch.setattr(rdd, "_read_state", lambda: {})
    monkeypatch.setattr(rdd.progress, "track", lambda items, **kw: items)
    monkeypatch.setattr(rdd, "_write_state", written.update)
    assert rdd.main([]) == 0
    forward = written["earnings_calendar_forward"]
    assert forward["before_pull"] == 197 and forward["after_pull"] == 0 and forward["after"]
    drop = written["earnings_calendar_drop"]
    assert drop["before_pull"] == 197 and drop["after_pull"] == 0


def test_a_count_read_while_the_server_settles_is_retried():
    flaky = _flaky(ConnectionError("settling"), 197)
    assert rdd.forward_count("2026-12-06", read=lambda after: flaky(), attempts=2, pause=lambda: None) == 197


def test_a_count_that_cannot_be_read_is_none_not_an_error():
    flaky = _flaky(*(ConnectionError("refused"),) * 2)
    assert rdd.forward_count("2026-12-06", read=lambda after: flaky(), attempts=2, pause=lambda: None) is None


def test_a_sharp_drop_is_recorded_and_a_few_moved_dates_are_not():
    assert rdd.calendar_drop(197, 0, "2026-12-06", None)["before_pull"] == 197
    assert rdd.calendar_drop(197, 190, "2026-12-06", None) is None
    assert rdd.calendar_drop(500, 300, "2026-12-06", None) is None  # many fewer, but not under half
    assert rdd.calendar_drop(30, 12, "2026-12-06", None) is None  # under half, but under 20 fewer
    assert rdd.calendar_drop(25, 5, "2026-12-06", None) is not None  # exactly 20 fewer counts


def test_the_drop_is_kept_by_the_next_pull_while_the_dates_are_still_missing():
    """The day after the drop, the pull compares 0 with 0; the record must survive that."""
    first = rdd.calendar_drop(197, 0, "2026-12-06", None)
    assert rdd.calendar_drop(0, 0, "2026-12-07", first) == first
    assert rdd.calendar_drop(0, None, "2026-12-07", first) == first  # a count that failed decides nothing


def test_the_drop_clears_once_the_dates_come_back():
    first = rdd.calendar_drop(197, 0, "2026-12-06", None)
    assert rdd.calendar_drop(0, 190, "2026-12-13", first) is None
    even = rdd.calendar_drop(100, 0, "2026-12-06", None)
    assert rdd.calendar_drop(0, 50, "2026-12-13", even) is None  # back to half is recovered


def _drop(before, after):
    return {"pulled_on": "2026-12-06", "after": "2026-12-06", "before_pull": before, "after_pull": after}


def _far_horizon():
    return (watchdog.timeutil.now_et().date() + watchdog.timedelta(days=30)).isoformat()


def test_a_recorded_drop_warns_even_with_a_far_horizon():
    _state(earnings_calendar_max_date=_far_horizon(), earnings_calendar_drop=_drop(197, 40))
    finding = _calendar_finding()
    assert finding.status == watchdog.WARN
    assert "197" in finding.message and "40" in finding.message and "upstream" in finding.message


def test_a_short_horizon_after_an_upstream_drop_names_upstream_not_the_pull():
    _state(earnings_calendar_max_date="2026-01-02", earnings_calendar_drop=_drop(197, 0))
    finding = _calendar_finding()
    assert finding.status == watchdog.WARN and "upstream" in finding.message
    assert "Run scripts/refresh_dolt_data.py" not in finding.message


def test_no_drop_record_and_a_far_horizon_stays_ok():
    _state(earnings_calendar_max_date=_far_horizon(), earnings_calendar_drop=None)
    assert _calendar_finding().status == watchdog.OK
