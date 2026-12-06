"""The read-side CLI's verbs: each listed in the module docstring, and `arm-settings` prints JSON."""

import json
from pathlib import Path

from cherrypick.weeklyput import cli

EXAMPLE = Path(__file__).resolve().parents[1] / "config.example.json"


def test_every_verb_is_listed_in_the_module_docstring():
    """Matched as the first token of a listed line, so a verb that is a prefix of another fails."""
    lines = cli.__doc__.splitlines()
    listed = {line.split()[0] for line in lines if line.startswith("    ") and line.strip()}
    for verb in cli.build_parser()._subparsers._group_actions[0].choices:  # noqa: SLF001
        assert verb in listed, f"{verb!r} is not listed in cli.py's docstring (found: {sorted(listed)})"


def test_arm_settings_prints_each_arm(capsys):
    assert cli.main(["--config", str(EXAMPLE), "arm-settings"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] is True and doc["module"] == "weeklyput"
    assert [a["name"] for a in doc["arms"]] == ["unhedged", "spread-long3"]
