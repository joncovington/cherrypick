"""The read-side CLI's verbs: each listed in the module docstring, and `arm-settings` prints JSON."""

import json
from pathlib import Path

from cherrypick.earnings import cli

EXAMPLE = Path(__file__).resolve().parents[1] / "config" / "config.example.json"


def test_every_verb_is_listed_in_the_module_docstring():
    """Matched as the first token of a listed line, so a verb that is a prefix of another fails."""
    lines = cli.__doc__.splitlines()
    listed = {line.split()[0] for line in lines if line.startswith("    ") and line.strip()}
    for verb in cli.build_parser()._subparsers._group_actions[0].choices:  # noqa: SLF001
        assert verb in listed, f"{verb!r} is not listed in cli.py's docstring (found: {sorted(listed)})"


def test_arm_settings_prints_each_arm_of_the_config_it_is_given_on_the_session_asked(capsys, tmp_path):
    config = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    config["strategies"]["only_here"] = {}
    path = tmp_path / "earnings.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    assert cli.main(["--config", str(path), "arm-settings", "--session", "2026-10-13"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] is True and doc["module"] == "earnings"
    states = {a["name"]: a["state"] for a in doc["arms"]}
    assert states["strat_test:only_here"] == "off"
    assert states["strat_test:expected_move_butterfly"] == "off"  # not started on 10-13
