"""`cli check`: would the paper loop stop on its config? Answered ahead of the open, writing nothing
(#1533)."""

import json
import pathlib

import pytest

from cherrypick.weeklyput import cli, paper_loop

EXAMPLE = pathlib.Path(cli._PKG_ROOT) / "config.example.json"


def _answer(capsys) -> dict:
    assert cli.main(["check"]) == 0
    return json.loads(capsys.readouterr().out)


def _write(home: pathlib.Path, text: str) -> pathlib.Path:
    path = home / "config" / "weeklyput.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _tree(root: pathlib.Path) -> dict:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_the_shipped_config_loads(managed_home, capsys):
    _write(managed_home, EXAMPLE.read_text(encoding="utf-8"))
    out = _answer(capsys)
    assert out["ok"] is True and out["path"].endswith("weeklyput.json")


def test_a_file_that_is_not_json_is_refused_naming_it(managed_home, capsys):
    path = _write(managed_home, "{ nope")
    out = _answer(capsys)
    assert out["ok"] is False and out["error"].startswith("config:")
    assert out["path"] == str(path)


def test_a_file_that_is_not_an_object_is_refused(managed_home, capsys):
    _write(managed_home, "[1]")
    assert "JSON object" in _answer(capsys)["error"]


def test_an_arm_that_is_not_an_object_is_refused_where_the_loop_would_stop(managed_home, capsys):
    doc = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    arm = next(a for a in doc["arms"] if not a.startswith("_"))
    doc["arms"][arm] = "on"
    _write(managed_home, json.dumps(doc))
    with pytest.raises(AttributeError):  # the loop's own step dies on it
        paper_loop.enabled_arms(doc)
    out = _answer(capsys)
    assert out["ok"] is False and out["error"].startswith("AttributeError")


def test_the_check_writes_nothing_in_the_home(managed_home, capsys, monkeypatch):
    from cherrypick.core import config as _cfg

    monkeypatch.setattr(_cfg, "_warned", set())  # the warning fires once a process: make it fire here
    doc = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    del doc["defaults"]  # an absent block makes the loop log a warning: the check must not
    _write(managed_home, json.dumps(doc))
    before = _tree(managed_home)
    assert _answer(capsys)["ok"] is True
    assert _tree(managed_home) == before


def test_an_arm_whose_quote_age_is_not_a_number_is_refused(managed_home, capsys):
    """Each arm's entry reads its own `max_quote_age_seconds` as a number."""
    doc = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    arm = next(a for a in doc["arms"] if not a.startswith("_"))
    doc["arms"][arm] = {**(doc["arms"][arm] or {}), "max_quote_age_seconds": "soon"}
    _write(managed_home, json.dumps(doc))
    out = _answer(capsys)
    assert out["ok"] is False and out["error"].startswith("ValueError")
