"""Pytest fixtures + path setup for cherrypick tests.

Unit/reliability lane only: no broker, no network, no OS scheduler. Live/Windows-integration tests
belong behind the `live` / `windows` markers (see pytest.ini).
"""

from __future__ import annotations

import sys
from pathlib import Path

# Make the src-layout `cherrypick` package importable regardless of pytest's cwd (no install needed).
_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import pytest  # noqa: E402


class FakeNotifier:
    """Records notifications instead of sending them."""

    def __init__(self):
        self.sent: list[dict] = []

    def notify(self, level, key, title, message):
        self.sent.append({"level": level, "key": key, "title": title, "message": message})
        return {"log": {"ok": True}}


@pytest.fixture
def fake_notifier():
    return FakeNotifier()


@pytest.fixture(autouse=True)
def restore_process_zone():
    """Give the process back the zone it started with. `cli.main()` puts a POSIX process on the market
    clock (`TZ=America/New_York` and `tzset`), and a test that runs it for real would leave every
    later test on Eastern time: a date taken at import then disagrees with one taken at call time
    between 00:00 UTC and midnight Eastern, which broke the account-alert tests on a UTC runner."""
    import os
    import time

    before = os.environ.get("TZ")
    yield
    if os.environ.get("TZ") != before:
        if before is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = before
        if hasattr(time, "tzset"):
            time.tzset()


@pytest.fixture(autouse=True)
def isolated_register(tmp_path, monkeypatch):
    """Point the register and its Result files at an empty temp folder, so no test reads this machine's
    register (it lives in the home, not the repo) and no queue test records a verdict into it. A test
    that needs rows writes them with the `register_rows` fixture."""
    from cherrypick.orchestrator import hypotheses

    folder = tmp_path / "research-register"
    monkeypatch.setattr(hypotheses, "research_dir", lambda: folder)
    # Nor does `load` import rows from the repo plan's register-row blocks: a test that wants that
    # points `plan_path` at a plan of its own.
    monkeypatch.setattr(hypotheses, "plan_path", lambda: tmp_path / "no-plan.md")
    # Nor does a Declare read the plan on origin/main for the next free item number.
    monkeypatch.setattr(hypotheses, "plans_md", lambda: "")
    return folder


@pytest.fixture
def register_rows(isolated_register):
    """Write a register of `rows` into the test's register folder, with `results` {study: text} as its
    Result files."""
    import json

    def write(rows, rule_changes=(), results=None):
        isolated_register.mkdir(parents=True, exist_ok=True)
        (isolated_register / "hypotheses.json").write_text(
            json.dumps({"hypotheses": list(rows), "rule_changes": list(rule_changes)}), encoding="utf-8"
        )
        for study, text in (results or {}).items():
            (isolated_register / "results").mkdir(exist_ok=True)
            (isolated_register / "results" / f"{study}.md").write_text(text, encoding="utf-8")

    return write


@pytest.fixture(autouse=True)
def isolated_home(request, tmp_path):
    """Each test's own empty cherrypick home, for every path resolved through `core.home` at call time.

    Held on its own MonkeyPatch, not the test's `monkeypatch`: a test that calls `monkeypatch.undo()`
    to drop one of its patches would otherwise drop this one too. (`undo()` still drops every other
    fixture's patches, the fake job table and spawner included, so a test must not call it; see
    `test_no_test_calls_monkeypatch_undo`.) `@pytest.mark.real_state` opts out with the rest."""
    if request.node.get_closest_marker("real_state"):
        yield None
        return
    home = tmp_path / "cherrypick-home"
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("CHERRYPICK_HOME", str(home))
        yield home


@pytest.fixture(autouse=True)
def isolated_state(request, tmp_path, monkeypatch, isolated_home):
    """Point every test's state writes at a temp dir instead of the developer's `~/.cherrypick/state`.

    The unit lane is supposed to touch nothing real, but nothing enforced it for state: any test that
    reached a code path which *writes* state wrote it into the running developer's live suite. That
    stopped being theoretical with the service launch stamps — a `_check_streamer_health` test left a
    `service-streamer.launch.json` behind holding the hash of a tmp_path fixture, which a subsequent
    real watchdog tick would have read as "config changed" and recycled the live streamer over.

    Autouse, because the hazard is the tests that DON'T know they write state; a test that wants a
    specific state dir still overrides these itself. `@pytest.mark.real_state` opts out — for the one
    test that asserts where the real paths resolve to, which is the thing this fixture moves.

    Logs are moved for the same reason. Until 2026-09-13 only state was isolated, and every run of
    the supervisor tests appended three lines to the developer's live `logs/supervisor.log` — a
    config reload with a tmp_path mtime and a "registry row dropped" for a fixture job — which,
    interleaved with the real daemon's lines, read as the daemon reloading a config nobody had
    edited and cost a diagnosis on the night it mattered.
    """
    from cherrypick.orchestrator import config as cfgmod

    if request.node.get_closest_marker("real_state"):
        return cfgmod.STATE_DIR

    # Laid out under the test's own home, as the real ones are, so a path resolved through
    # `core.home` at call time (the notifier's log) and config's own folders agree.
    state = isolated_home / "state"
    state.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cfgmod, "STATE_DIR", state, raising=False)
    monkeypatch.setattr(cfgmod, "state_file", lambda name: state / name)
    logs = isolated_home / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cfgmod, "LOGS_DIR", logs, raising=False)
    monkeypatch.setattr(cfgmod, "log_file", lambda name: logs / name)
    # And the outbound record (notifier.send_webhook): on 2026-10-07 a 429 test wrote
    # two fake sends into the developer's real data/outbound, where `run.py sent` would list them.
    from cherrypick.notify import notifier

    outbound = isolated_home / "data" / "outbound"
    monkeypatch.setattr(notifier, "outbound_dir", lambda: outbound)
    # Module constants built from STATE_DIR or LOGS_DIR at import, before this fixture moved them.
    # Only a module already imported holds a stale one: one imported later builds its constants
    # from the folders above. `test_home_isolation` fails on a constant missing from the list.
    for module, name, folder in IMPORT_TIME_PATHS:
        loaded = sys.modules.get(module)
        if loaded is not None:
            base = state if folder == "state" else logs
            monkeypatch.setattr(loaded, name, base / getattr(loaded, name).name)
    return state


# (module, attribute, "state" | "logs"): every module-level path in this package fixed at import from
# config's STATE_DIR or LOGS_DIR. `isolated_state` moves each into the test's folders.
IMPORT_TIME_PATHS = (
    ("cherrypick.orchestrator.watchdog", "_WATCHDOG_LOG", "logs"),
    ("cherrypick.orchestrator.watchdog", "_STATE_FILE", "state"),
    ("cherrypick.orchestrator.watchdog", "_HEARTBEAT", "state"),
    ("cherrypick.orchestrator.trade_notifier", "_STATE", "state"),
    ("cherrypick.orchestrator.trade_notifier", "_LOCK", "state"),
)


@pytest.fixture
def import_time_paths():
    """`IMPORT_TIME_PATHS`, for a test: a fixture rather than `from conftest import`, since every
    package has a conftest and a session that collects several holds only one under that name."""
    return IMPORT_TIME_PATHS


@pytest.fixture
def drafted():
    """A register row as the backtest drafts it on Declare: `drafted(tool, result, item)`, the result
    its name. Every field the register asks for is there but the id, the study and, but for the
    library's, the mechanism."""

    def make(tool: str, result: str, item: str, *, mechanism=None) -> dict:
        from cherrypick.orchestrator import declarerow, hypotheses

        key = declarerow.key_of(tool)
        item_key = hypotheses.BACK[key]["item"]
        return {
            "id": None,
            "study": None,
            "title": f"mine: {item}",
            "status": "declared",
            "legacy": False,
            "setup": "mine",
            "side": "filter",
            "structure": "entry filter",
            "window": "held-out sessions of one Builder run",
            "measure": "the net of the sessions the filter would skip, per entry session",
            "expected": "negative: the skipped sessions lost money",
            "sample": "one run of mine, split fixed at 2026-07-18; the search read only sessions before it",
            "rule": "on the sessions from 2026-07-18: the interval's upper bound below zero; tested once",
            "mechanism": mechanism,
            "rivals": [{"explanation": "chance", "check": "beat the best random filter of 40 tries"}],
            key: {
                "result": f"{{home}}/data/backtest/automations/{result}.json",
                item_key: item,
                "split": "2026-07-18",
            },
        }

    return make
