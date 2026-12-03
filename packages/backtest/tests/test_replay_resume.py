"""#1636: an automations replay cut short carries on from where it stopped, and the book it ends with is
the one an uninterrupted replay holds, a position held across the cut included."""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from cherrypick.backtest import replayresume as rr

PACKAGES = Path(__file__).resolve().parents[2]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


# The automations package's own synthetic market and its end-of-day driver fixtures.
_load("market", PACKAGES / "automations" / "tests" / "market.py")
eod = _load("driver_eod_fixtures", PACKAGES / "automations" / "tests" / "test_driver_eod.py")
ab = _load("automation_backtest", PACKAGES / "backtest" / "scripts" / "automation_backtest.py")

CODE = "tree-a,tree-b"
DAYS = ["2026-03-02", "2026-03-03"]


def _replay(arms, h, days, resume=None, stop_after=None):
    """The Builder's loop: one session at a time on one book, skipping what `resume` says is done."""
    from cherrypick.automations import driver
    from market import CALENDAR

    book, done = resume.start(driver.Book, days) if resume else (driver.Book(), [])
    for i, session in enumerate(days):
        if session in done:
            continue
        if stop_after is not None and i > stop_after:
            return book, "stopped"
        book = driver.run(arms, h, [session], events=CALENDAR, vix_daily={}, book=book)
        if resume:
            resume.saved(book, session)
    return book, "done"


def _same(a, b):
    assert a.trades == b.trades
    assert a.entries == b.entries
    assert a.why == b.why
    assert [(p.arm, p.entry) for p in a.open] == [(p.arm, p.entry) for p in b.open]


def test_a_replay_cut_while_a_position_is_held_ends_with_the_uncut_book(monkeypatch):
    monkeypatch.setattr(rr, "EVERY_S", 0.0)  # every session saved, so the cut is exactly where it stops
    days = eod.sessions()
    h = eod.eod_history(days, moves={eod.EXPIRY: 320.0})
    arms = {"gld": eod.gld("15:59", 1)}
    whole, _ = _replay(arms, h, days)
    assert len(whole.trades) == 1

    first = rr.open_resume("test-replay", {"days": days}, (), code=CODE)
    cut, how = _replay(arms, h, days, first, stop_after=5)
    assert how == "stopped" and cut.open, "a position is held across the cut, so the book's state matters"
    assert first.path.is_file()

    retry = rr.open_resume("test-replay", {"days": days}, (), code=CODE)
    assert retry.path == first.path
    book, done = retry.start(lambda: pytest.fail("a stopped run's book is read back, not a new one"), days)
    assert done == days[:6]
    ended, how = _replay(arms, h, days, retry)
    assert how == "done"
    _same(ended, whole)
    retry.finish()
    assert not first.path.exists()


def test_saves_wait_for_the_interval(monkeypatch):
    now = [0.0]
    r = rr.Resume(rr.pending_dir() / "throttle.pkl", clock=lambda: now[0])
    r.start(dict, DAYS)
    r.saved({"n": 1}, "2026-03-02")
    assert not r.path.exists(), "within the interval nothing is written"
    now[0] = rr.EVERY_S
    r.saved({"n": 2}, "2026-03-03")
    book, done = rr.Resume(r.path).start(dict, DAYS)
    assert book == {"n": 2} and done == ["2026-03-02", "2026-03-03"]


def test_other_inputs_or_other_code_never_carry_on():
    a = rr.open_resume("job", {"days": ["2026-03-02"]}, (), code=CODE).path
    assert a == rr.open_resume("job", {"days": ["2026-03-02"]}, (), code=CODE).path
    assert a != rr.open_resume("job", {"days": ["2026-03-03"]}, (), code=CODE).path
    assert a != rr.open_resume("job", {"days": ["2026-03-02"]}, (), code="tree-c,tree-b").path
    assert a != rr.open_resume("other-job", {"days": ["2026-03-02"]}, (), code=CODE).path


def test_uncommitted_or_unknown_code_never_saves(monkeypatch):
    monkeypatch.setattr(rr, "EVERY_S", 0.0)
    monkeypatch.setattr(rr, "code_pin", lambda trees: None)
    for code, why in ((CODE + "+dirty", "uncommitted"), (None, "not a committed checkout")):
        r = rr.open_resume("job", {}, ("a",), code=code)
        assert r.path is None and why in r.why_not
        book, done = r.start(lambda: "new", DAYS)
        r.saved(book, "2026-03-02")
        assert (book, done) == ("new", []) and not rr.pending_dir().exists()


def test_the_code_pin_reads_each_tree_and_marks_uncommitted_changes():
    def git(answers):
        def run(argv, **_kw):
            return SimpleNamespace(returncode=0, stdout=answers.pop(0))

        return run

    assert rr.code_pin(("a", "b"), run=git(["t1\n", "t2\n", ""])) == "t1,t2"
    assert rr.code_pin(("a",), run=git(["t1\n", " M a/x.py\n"])) == "t1+dirty"
    assert rr.code_pin(("a",), run=lambda *a, **k: SimpleNamespace(returncode=128, stdout="")) is None


def test_a_run_still_going_is_neither_read_nor_written(monkeypatch):
    r = rr.open_resume("job", {}, (), code=CODE)
    monkeypatch.setattr(rr, "EVERY_S", 0.0)
    r.start(dict, DAYS)
    r.saved({"n": 1}, "2026-03-02")
    other = rr.open_resume("job", {}, (), code=CODE)
    me = os.getpid()
    monkeypatch.setattr(rr.os, "getpid", lambda: me + 1)  # a second process
    monkeypatch.setattr(rr, "_alive", lambda pid, path: True)
    book, done = other.start(lambda: "new", DAYS)
    assert (book, done) == ("new", []) and other.path is None and "another run" in other.why_not


def test_an_unreadable_state_is_a_fresh_start():
    r = rr.open_resume("job", {}, (), code=CODE)
    r.path.parent.mkdir(parents=True, exist_ok=True)
    r.path.write_bytes(b"not a pickle")
    assert r.start(lambda: "new", DAYS) == ("new", [])


def test_the_builders_key_counts_only_closes_and_volumes_up_to_its_last_session():
    days = ["2026-03-02", "2026-03-03"]
    args = ({"a": {}}, "SPX", days, "recorded-0dte", Path("s.db"), object(), {"x": 1})
    vix, vols = {"2026-03-02": 20.0, "2026-03-03": 21.0}, {"SPY": {"2026-03-03": {600: 1.0}}}
    before = ab.resume_parts(*args, vix, vols)
    grown = ab.resume_parts(
        *args, {**vix, "2026-03-04": 22.0}, {"SPY": {**vols["SPY"], "2026-03-04": {600: 2.0}}}
    )
    assert before == grown, "a day recorded after the run's window leaves its key alone"
    assert before != ab.resume_parts(*args, {**vix, "2026-03-03": 30.0}, vols), "one inside it does not"


def test_a_failed_save_stops_the_saving_never_the_run(monkeypatch):
    monkeypatch.setattr(rr, "EVERY_S", 0.0)
    r = rr.open_resume("job", {}, (), code=CODE)
    r.start(dict, DAYS)
    r.saved({"n": 1}, DAYS[0])
    assert r.path.is_file()

    def full(*_a, **_kw):
        raise OSError("no space left on the device")

    monkeypatch.setattr(rr, "replace_with_retry", full)
    r.saved({"n": 2}, DAYS[1])  # does not raise
    assert "saving failed" in r.why_not
    assert not list(r.path.parent.glob("*.tmp")), "the half-written copy goes"
    r.finish()
    assert not r.path.exists(), "what an earlier save wrote still goes once the result is written"


def test_saved_sessions_that_are_not_this_runs_first_ones_start_afresh(monkeypatch):
    monkeypatch.setattr(rr, "EVERY_S", 0.0)
    r = rr.open_resume("job", {}, (), code=CODE)
    r.start(dict, DAYS)
    r.saved({"n": 1}, DAYS[1])  # out of order
    assert rr.open_resume("job", {}, (), code=CODE).start(lambda: "new", DAYS) == ("new", [])


def test_the_builders_key_counts_daily_bars_only_up_to_its_last_session():
    days = ["2026-03-02", "2026-03-03"]
    bars = [{"session": d, "close": 1.0} for d in days]

    def parts(daily):
        return ab.resume_parts({}, "SPX", days, "src", Path("s.db"), SimpleNamespace(daily=daily), {}, {}, {})

    assert parts(bars) == parts([*bars, {"session": "2026-03-04", "close": 2.0}])
    assert parts(bars) != parts([bars[0], {"session": days[1], "close": 9.0}])
