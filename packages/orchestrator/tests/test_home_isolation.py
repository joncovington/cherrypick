"""No test writes into the developer's real cherrypick home.

The live suite runs on the same machine as the tests, so a test that reaches a real path writes into
a running trading home: notifications in its log, rows in its state, a supervisor pass that starts
its jobs. These pin the ways that happened (conftest.py has the fixtures)."""

from __future__ import annotations

import re
from pathlib import Path

from cherrypick.core import home as _home

from cherrypick.notify import notifier
from cherrypick.orchestrator import config as cfgmod

_REAL_HOME = Path.home() / ".cherrypick"


def _under(path: Path, root: Path) -> bool:
    try:
        Path(path).resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def test_a_notification_from_a_test_lands_in_the_test_home(isolated_home):
    # The floor's path used to be fixed at import, before any fixture moved the home, so every full
    # run wrote its test notices into the real logs/notify.log.
    notifier.Notifier({"channels": ["log"]}).notify("INFO", "isolation", "T", "B")
    assert (isolated_home / "logs" / "notify.log").exists()
    assert not _under(notifier.log_path(), _REAL_HOME)


def test_the_home_a_test_resolves_is_its_own(isolated_home):
    assert _home.home() == isolated_home


def test_config_state_and_logs_are_the_test_s(isolated_state):
    # config fixes these at import; `isolated_state` moves them for each test.
    for path in (cfgmod.STATE_DIR, cfgmod.LOGS_DIR, cfgmod.state_file("x"), cfgmod.log_file("x")):
        assert not _under(path, _REAL_HOME), path


def test_monkeypatch_undo_keeps_the_test_home(isolated_home, monkeypatch):
    # The home redirect is on its own MonkeyPatch, so a test's undo() cannot take it away.
    monkeypatch.setenv("SOMETHING_ELSE", "1")
    monkeypatch.undo()
    assert _home.home() == isolated_home


def test_no_test_calls_monkeypatch_undo():
    # `undo()` reverts every patch the test's monkeypatch holds, the fixtures' included: the fake job
    # table and spawner of a supervisor test, so a real pass starts the real jobs. Drop one patch by
    # setting the attribute back, or use a MonkeyPatch of your own.
    call = re.compile(r"^[^#]*\bmonkeypatch\.undo\(\)", re.M)
    here = Path(__file__).resolve()
    offenders = [
        p.name
        for p in here.parent.glob("test_*.py")
        if p != here and call.search(p.read_text(encoding="utf-8"))
    ]
    assert offenders == []
