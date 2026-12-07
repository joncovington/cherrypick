"""A store new studies read that falls behind is reported (#1769).

The nightly refresh (`fullset-refresh`) and the backtest's own fetch keep the stores current; when one
stops, nothing else says so, and a new study would read data sessions old. The backtest is driven by
SUBPROCESS (`read freshness`), so the tests patch `_run_module`, never an import.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from cherrypick.orchestrator import backtestgate, doctor, watchdog
from cherrypick.orchestrator.watchdog import OK, WARN

ET = ZoneInfo("America/New_York")
MORNING = datetime(2026, 12, 8, 9, 0, tzinfo=ET)

VERDICT = {
    "ok": True,
    "through": "2026-12-07",
    "stores": [
        {"file": "SPX-60s.db", "state": "fresh", "last": "2026-12-07", "behind": 0},
        {"file": "open_interest.db", "state": "behind", "last": "2026-11-16", "behind": 15},
        {"file": "eod_chains.db", "state": "behind", "last": "2026-12-02", "behind": 3},
        {"file": "added-60s.db", "state": "unknown", "last": None, "behind": None},
    ],
}


class _Proc:
    def __init__(self, payload, code=0):
        self.stdout = json.dumps(payload) if payload is not None else ""
        self.stderr = ""
        self.returncode = code


@pytest.fixture
def backtest(monkeypatch):
    calls = []
    keys = []

    def gate(today=None, key_present=None):
        keys.append(key_present("service", "key"))
        return {"available": True, "reasons": []}

    monkeypatch.setattr(backtestgate, "backtest_feature", gate)

    def install(payload, code=0):
        def run(root, argv, timeout=25):
            calls.append(list(argv))
            if isinstance(payload, Exception):
                raise payload
            return _Proc(payload, code)

        monkeypatch.setattr(watchdog, "_run_module", run)
        return calls

    install.keys = keys
    return install


def test_each_store_behind_is_one_member_with_its_last_session(backtest):
    calls = backtest(VERDICT)
    [f] = watchdog._check_store_freshness({}, MORNING)
    assert calls == [["-m", "cherrypick.backtest", "read", "freshness"]]
    assert f.status == WARN and f.key == "backtest.freshness"
    assert f.members == ("eod_chains.db", "open_interest.db"), "the store alone, so a store joining posts"
    assert f.title == "2 store(s) behind 2026-12-07"
    assert "open_interest.db last 2026-11-16 (15 behind)" in f.message
    assert "eod_chains.db last 2026-12-02 (3 behind)" in f.message
    assert "1 not judged" in f.message


def test_stores_all_current_are_ok_and_say_what_was_not_judged(backtest):
    backtest({**VERDICT, "stores": [VERDICT["stores"][0], VERDICT["stores"][3]]})
    [f] = watchdog._check_store_freshness({}, MORNING)
    assert f.status == OK and f.members == ()
    assert f.message == "1 store(s) current through 2026-12-07; 1 not judged."


def test_the_backtest_is_asked_at_most_once_an_hour(backtest):
    calls = backtest(VERDICT)
    watchdog._check_store_freshness({}, MORNING)
    [f] = watchdog._check_store_freshness({}, MORNING + timedelta(minutes=59))
    assert len(calls) == 1 and f.status == WARN, "the cached verdict answers within the hour"
    watchdog._check_store_freshness({}, MORNING + timedelta(hours=1))
    assert len(calls) == 2


def test_the_vendor_gate_is_asked_without_the_keyring(backtest):
    backtest(VERDICT)
    watchdog._check_store_freshness({}, MORNING)
    assert backtest.keys == [True], "the tick never reads a secret, even for presence"


@pytest.mark.parametrize(
    "cfg, gate",
    [
        ({"research_queue": {"fullset_refresh": {"enabled": False}}}, {"available": True, "reasons": []}),
        ({"research_queue": {"enabled": False}}, {"available": True, "reasons": []}),
        ({}, {"available": False, "reasons": ["vendor licence ended"]}),
    ],
)
def test_nothing_is_said_while_no_store_is_kept_current(backtest, monkeypatch, cfg, gate):
    calls = backtest(VERDICT)
    monkeypatch.setattr(backtestgate, "backtest_feature", lambda today=None, key_present=None: gate)
    assert watchdog._check_store_freshness(cfg, MORNING) == []
    assert calls == []


@pytest.mark.parametrize(
    "payload, code, said",
    [
        (OSError("no python"), 0, "OSError: no python"),
        (None, 2, "no verdict (exit 2)"),
        ({"ok": False, "error": "inventory unreadable"}, 1, "inventory unreadable"),
        ({**VERDICT, "ok": False, "error": "freshness: bad day"}, 0, "freshness: bad day"),
    ],
)
def test_a_backtest_that_cannot_answer_is_a_warning(backtest, payload, code, said):
    backtest(payload, code)
    [f] = watchdog._check_store_freshness({}, MORNING)
    assert f.key == "backtest.freshness.read" and f.status == WARN and f.title == "Store freshness unknown"
    assert said in f.message


def test_doctor_reads_the_watchdogs_verdict_and_never_asks(backtest):
    calls = backtest(VERDICT)
    assert doctor._store_freshness_checks({}) == [], "nothing before the watchdog has asked"
    watchdog._check_store_freshness({}, datetime.now(ET))
    [c] = doctor._store_freshness_checks({})
    assert c.name == "backtest.freshness" and c.status == doctor.WARN and "2 store(s) behind" in c.detail
    assert len(calls) == 1, "doctor read the cache; only the watchdog ran the backtest"


def test_doctor_runs_the_freshness_check(monkeypatch):
    # `run` gathers every check by name; one left out raises nothing and says nothing.
    row = doctor.Check("backtest.freshness", doctor.WARN, "2 store(s) behind")
    monkeypatch.setattr(doctor, "_store_freshness_checks", lambda cfg: [row])
    cfg = {"timezone": "America/New_York", "modules": {}, "notify": {"channels": ["log"]}}
    assert row in doctor.run(cfg, fast=True)


def test_the_watchdog_sweep_runs_the_freshness_check():
    # The sweep is too wide to drive whole here; a call dropped from it would say nothing. Read as code,
    # so a comment or a string naming it does not count.
    import ast
    import inspect
    import textwrap

    tree = ast.parse(textwrap.dedent(inspect.getsource(watchdog.run)))
    called = [
        n for n in ast.walk(tree)
        if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "_check_store_freshness"
    ]  # fmt: skip
    assert [[getattr(a, "id", None) for a in n.args] for n in called] == [["cfg", "now"]]


def test_a_reply_of_any_shape_is_cached_and_never_raises(backtest):
    calls = backtest({**VERDICT, "stores": [{"state": "behind"}, "junk", VERDICT["stores"][1]]})
    [f] = watchdog._check_store_freshness({}, MORNING)
    assert f.members == ("open_interest.db",) and "2 not judged" in f.message
    watchdog._check_store_freshness({}, MORNING + timedelta(minutes=10))
    assert len(calls) == 1, "cached: the next tick does not ask again"


def test_a_failed_read_keeps_the_stores_behind_and_warns_on_its_own(backtest, monkeypatch):
    backtest(VERDICT)
    watchdog._check_store_freshness({}, MORNING)
    backtest(OSError("timed out"))
    found = {f.key: f for f in watchdog._check_store_freshness({}, MORNING + timedelta(hours=1))}
    assert found["backtest.freshness"].members == ("eod_chains.db", "open_interest.db"), "not read as cleared"
    assert "OSError: timed out" in found["backtest.freshness.read"].message
    backtest(VERDICT)
    keys = [f.key for f in watchdog._check_store_freshness({}, MORNING + timedelta(hours=2))]
    assert keys == ["backtest.freshness"], "an answer again clears the read warning"


def test_switching_the_refresh_off_silences_a_cached_verdict_at_once(backtest):
    calls = backtest(VERDICT)
    watchdog._check_store_freshness({}, MORNING)
    off = {"research_queue": {"fullset_refresh": {"enabled": False}}}
    assert watchdog._check_store_freshness(off, MORNING + timedelta(minutes=10)) == []
    assert doctor._store_freshness_checks(off) == [] and len(calls) == 1


def test_doctor_shows_nothing_from_a_verdict_the_watchdog_stopped_refreshing(backtest):
    backtest(VERDICT)
    watchdog._check_store_freshness({}, datetime.now(ET) - timedelta(hours=3, minutes=1))
    assert doctor._store_freshness_checks({}) == []
    assert watchdog._check_store_freshness({}, datetime.now(ET), ask=False) == []


def test_doctor_says_ok_when_every_store_is_current_and_warns_when_the_check_raises(backtest, monkeypatch):
    backtest({**VERDICT, "stores": [VERDICT["stores"][0]]})
    watchdog._check_store_freshness({}, datetime.now(ET))
    [c] = doctor._store_freshness_checks({})
    assert c.status == doctor.OK and "current through 2026-12-07" in c.detail

    def boom(cfg, now, ask=True):
        raise RuntimeError("cache unreadable")

    monkeypatch.setattr(watchdog, "_check_store_freshness", boom)
    [c] = doctor._store_freshness_checks({})
    assert c.status == doctor.WARN and "RuntimeError: cache unreadable" in c.detail


def _refresh_state(**fields):
    from cherrypick.orchestrator import config as cfgmod

    path = cfgmod.state_file("fullset-refresh.json")
    path.write_text(json.dumps(fields), encoding="utf-8")


def test_the_finding_says_the_refresh_cannot_fetch_when_the_job_found_no_vendor_key(backtest):
    backtest(VERDICT)
    _refresh_state(through="2026-12-04", no_key="2026-12-07")
    [f] = watchdog._check_store_freshness({}, MORNING)
    assert f.status == WARN and f.members == ("eod_chains.db", "open_interest.db")
    assert "open_interest.db last 2026-11-16 (15 behind)" in f.message
    assert "no vendor key in the keyring" in f.message and "2026-12-07" in f.message
    assert backtest.keys == [True], "the tick read a state file, never the keyring"


def test_the_finding_is_unchanged_while_the_job_has_not_recorded_a_missing_key(backtest):
    backtest(VERDICT)
    _refresh_state(through="2026-12-07")
    [f] = watchdog._check_store_freshness({}, MORNING)
    assert "key" not in f.message
    assert f.message.endswith("a failed or held one is on the research-queue list.")


@pytest.mark.parametrize("text", ["null", "[]", '"no_key"', "{"])
def test_a_refresh_state_file_that_is_not_an_object_leaves_the_finding_as_it_was(backtest, text):
    from cherrypick.orchestrator import config as cfgmod

    backtest(VERDICT)
    cfgmod.state_file("fullset-refresh.json").write_text(text, encoding="utf-8")
    [f] = watchdog._check_store_freshness({}, MORNING)
    assert f.status == WARN and f.message.endswith("a failed or held one is on the research-queue list.")
