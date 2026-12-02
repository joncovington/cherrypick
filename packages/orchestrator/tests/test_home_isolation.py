"""No test writes into the developer's real cherrypick home.

The live suite runs on the same machine as the tests, so a test that reaches a real path writes into
a running trading home: notifications in its log, rows in its state, a supervisor pass that starts
its jobs. These pin the isolation conftest.py provides."""

from __future__ import annotations

import os
import re
from pathlib import Path

from cherrypick.core import home as _home
from conftest import IMPORT_TIME_PATHS

from cherrypick.notify import notifier
from cherrypick.orchestrator import config as cfgmod

# The home this machine really uses, read at import, before any test's fixture moves it: an
# operator's CHERRYPICK_HOME if one is set, else the default.
_REAL_HOME = (
    Path(os.environ["CHERRYPICK_HOME"]) if os.environ.get("CHERRYPICK_HOME") else Path.home() / ".cherrypick"
)
_TESTS = Path(__file__).resolve().parent
_SRC = _TESTS.parent / "src" / "cherrypick"


def _under(path: Path, root: Path) -> bool:
    try:
        Path(path).resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def test_a_notification_from_a_test_lands_in_the_test_home(isolated_home):
    # The notifier resolves its log on each write, so the test's home is the one it writes to.
    notifier.Notifier({"channels": ["log"]}).notify("INFO", "isolation", "T", "B")
    assert (isolated_home / "logs" / "notify.log").exists()
    assert not _under(notifier.log_path(), _REAL_HOME)


def test_the_home_a_test_resolves_is_its_own(isolated_home):
    assert _home.home() == isolated_home


def test_config_state_and_logs_are_the_test_s(isolated_state):
    for path in (cfgmod.STATE_DIR, cfgmod.LOGS_DIR, cfgmod.state_file("x"), cfgmod.log_file("x")):
        assert not _under(path, _REAL_HOME), path


def test_every_import_time_path_is_moved_for_each_test():
    # A module constant built from STATE_DIR or LOGS_DIR (or config's state_file / log_file) at import
    # keeps the real folder however the fixture moves config's, so each must be in conftest's list,
    # which moves it too. Unindented assignments only: inside a function the path is resolved late.
    # The package only: `tools/` scripts (governor_smoke) run on their own and no test imports them.
    built = re.compile(
        r"^(_?[A-Z][A-Z0-9_]*)\s*(?::[^=]+)?=\s*(?:(?:cfgmod|config)\.)?"
        r"(?:STATE_DIR\b|LOGS_DIR\b|state_file\(|log_file\()",
        re.M,
    )
    found = set()
    for path in _SRC.rglob("*.py"):
        if path.name == "config.py" and path.parent.name == "orchestrator":
            continue  # where the folders themselves are defined
        module = ".".join(("cherrypick", *path.relative_to(_SRC).with_suffix("").parts))
        found |= {(module, name) for name in built.findall(path.read_text(encoding="utf-8"))}
    listed = {(module, name) for module, name, _ in IMPORT_TIME_PATHS}
    assert found == listed


def test_the_import_time_paths_are_in_the_test_s_folders(isolated_state):
    import importlib

    for module, name, _ in IMPORT_TIME_PATHS:
        path = getattr(importlib.import_module(module), name)
        assert not _under(path, _REAL_HOME), (module, name, path)


def test_monkeypatch_undo_keeps_the_test_home(isolated_home, monkeypatch):
    # The home redirect is on its own MonkeyPatch, so a test's undo() cannot take it away.
    monkeypatch.setenv("SOMETHING_ELSE", "1")
    monkeypatch.undo()
    assert _home.home() == isolated_home


def test_no_test_calls_monkeypatch_undo():
    # `undo()` reverts every patch the test's monkeypatch holds, the fixtures' included: the fake job
    # table and spawner of a supervisor test, so a real pass starts the real jobs. Drop one patch by
    # setting the attribute back, or use a MonkeyPatch of your own.
    here = Path(__file__).resolve()
    offenders = [
        str(p.relative_to(_TESTS)) for p in _TESTS.rglob("*.py") if p != here and _calls_monkeypatch_undo(p)
    ]
    assert offenders == []


def _calls_monkeypatch_undo(path: Path) -> bool:
    """`monkeypatch.undo(` as code: read as tokens, so a docstring or comment that names it is not a call."""
    import io
    import tokenize

    toks = [
        t.string
        for t in tokenize.generate_tokens(io.StringIO(path.read_text(encoding="utf-8")).readline)
        if t.type in (tokenize.NAME, tokenize.OP)
    ]
    return any(toks[i : i + 4] == ["monkeypatch", ".", "undo", "("] for i in range(len(toks) - 3))
