"""`paper_loop check`: would a tick stop on the config? Answered ahead of the open, writing nothing (#1533)."""

import json
import pathlib
import sys

import pytest

from cherrypick.earnings import paper_loop, scanner
from cherrypick.earnings import paths as _paths


def _example() -> pathlib.Path:
    return _paths._PKG_ROOT / "config" / "config.example.json"


def _answer(capsys, monkeypatch) -> dict:
    monkeypatch.setattr(sys, "argv", ["paper_loop", "check"])
    paper_loop.main()
    return json.loads(capsys.readouterr().out)


def _write(home: pathlib.Path, text: str) -> pathlib.Path:
    path = home / "config" / "earnings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _tree(root: pathlib.Path) -> dict:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_the_shipped_config_loads(_isolated_home, capsys, monkeypatch):
    path = _write(_isolated_home, _example().read_text(encoding="utf-8"))
    out = _answer(capsys, monkeypatch)
    assert out["ok"] is True and out["path"] == str(path)


def test_a_file_that_is_not_json_is_refused_naming_it(_isolated_home, capsys, monkeypatch):
    path = _write(_isolated_home, "{ nope")
    out = _answer(capsys, monkeypatch)
    assert out["ok"] is False and out["error"].startswith("config:")
    assert out["path"] == str(path)


def test_strategies_that_are_not_an_object_are_refused_where_the_tick_would_stop(
    _isolated_home, capsys, monkeypatch
):
    doc = json.loads(_example().read_text(encoding="utf-8"))
    doc["strategies"] = ["iron_fly"]
    _write(_isolated_home, json.dumps(doc))
    with pytest.raises(AttributeError):  # the tick's own load dies on it
        scanner._load_config()
    out = _answer(capsys, monkeypatch)
    assert out["ok"] is False and out["error"].startswith("config: AttributeError")


def test_the_check_writes_nothing_in_the_home(_isolated_home, capsys, monkeypatch):
    _write(_isolated_home, _example().read_text(encoding="utf-8"))
    before = _tree(_isolated_home)
    assert _answer(capsys, monkeypatch)["ok"] is True
    assert _tree(_isolated_home) == before


def test_a_management_block_that_is_not_an_object_is_refused(_isolated_home, capsys, monkeypatch):
    """The phase reads the management policy for its execution window, at its own minute of the day."""
    doc = json.loads(_example().read_text(encoding="utf-8"))
    doc["management"] = ["exec_window_start"]
    _write(_isolated_home, json.dumps(doc))
    out = _answer(capsys, monkeypatch)
    assert out["ok"] is False and out["error"].startswith("AttributeError")
