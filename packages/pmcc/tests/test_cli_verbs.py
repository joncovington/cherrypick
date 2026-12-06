"""The read CLI's verbs: each listed in the module docstring, and `arm-settings` prints JSON, refuses a
session that is no date, and writes nothing."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from cherrypick.pmcc import cli

EXAMPLE = Path(__file__).resolve().parents[1] / "config.example.json"


def test_every_verb_is_listed_in_the_module_docstring():
    """Matched as the first token of a listed line, so a verb that is a prefix of another fails."""
    listed = {
        line.split()[0] for line in cli.__doc__.splitlines() if line.startswith("    ") and line.strip()
    }
    for verb in cli.build_parser()._subparsers._group_actions[0].choices:  # noqa: SLF001
        assert verb in listed, f"{verb!r} is not listed in cli.py's docstring (found: {sorted(listed)})"


def test_arm_settings_prints_each_arm_of_the_config_it_is_given_on_the_session_asked(capsys, tmp_path):
    config = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    config["books"]["shield_guard"]["enabled"] = True
    path = tmp_path / "pmcc.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    assert cli.main(["--config", str(path), "arm-settings", "--session", "2026-10-25"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] is True and doc["module"] == "pmcc"
    assert {a["name"]: a["reason"] for a in doc["arms"]}["shield_guard"] == "starts 2026-10-26"


def test_a_session_that_is_not_an_iso_date_is_refused(capsys):
    with pytest.raises(SystemExit):
        cli.main(["--config", str(EXAMPLE), "arm-settings", "--session", "10/26/2026"])
    assert "10/26/2026" in capsys.readouterr().err


def test_arm_settings_writes_nothing_in_an_empty_home(tmp_path):
    """Run as the console runs it, in a process of its own, so a path a module resolves on import
    is caught too."""
    home = tmp_path / "home"
    home.mkdir()
    env = {**os.environ, "CHERRYPICK_HOME": str(home), "PYTHONPATH": os.pathsep.join(sys.path)}
    argv = [sys.executable, "-m", "cherrypick.pmcc.cli", "--config", str(EXAMPLE), "arm-settings"]
    done = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=120, check=False)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["ok"] is True
    assert [p for p in home.rglob("*")] == []
