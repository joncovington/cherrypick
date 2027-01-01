"""`cli check`: would the paper loop stop on its config? Answered ahead of the open, writing nothing
(#1533)."""

import json
import pathlib

import pytest

from cherrypick.ladder import cli, paper_loop

EXAMPLE = pathlib.Path(cli._PKG_ROOT) / "config.example.json"


def _answer(capsys) -> dict:
    assert cli.main(["check"]) == 0
    return json.loads(capsys.readouterr().out)


def _write(home: pathlib.Path, text: str) -> pathlib.Path:
    path = home / "config" / "ladder.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _tree(root: pathlib.Path) -> dict:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_the_shipped_config_loads(managed_home, capsys):
    _write(managed_home, EXAMPLE.read_text(encoding="utf-8"))
    out = _answer(capsys)
    assert out["ok"] is True and out["path"].endswith("ladder.json")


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
        paper_loop.arms(doc)
    out = _answer(capsys)
    assert out["ok"] is False and out["error"].startswith("AttributeError")


def test_a_number_the_tick_cannot_read_is_refused(managed_home, capsys):
    doc = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    doc["defaults"]["max_quote_age_seconds"] = "soon"
    _write(managed_home, json.dumps(doc))
    out = _answer(capsys)
    assert out["ok"] is False and out["error"].startswith("ValueError")


def test_the_check_writes_nothing_in_the_home(managed_home, capsys, monkeypatch):
    """An arm with an unknown rule makes the loop log that it is skipped, to its log file: the check
    must not, and must still answer ok (a skip is the loop's choice, not a stop)."""
    doc = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    arm = next(a for a in doc["arms"] if not a.startswith("_"))
    doc["arms"][arm] = {**(doc["arms"][arm] or {}), "entry": "no-such-rule"}
    _write(managed_home, json.dumps(doc))
    before = _tree(managed_home)
    assert _answer(capsys)["ok"] is True
    assert _tree(managed_home) == before


def test_an_arm_with_levels_of_another_shape_is_a_skip_not_a_stop(managed_home, capsys):
    doc = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    doc["arms"]["once"]["levels"] = {"TQQQ": {"drop": 4}}
    _write(managed_home, json.dumps(doc))
    out = _answer(capsys)
    assert out["ok"] is True and any(
        "arm once: levels.TQQQ.drop" in n and "not sold" in n for n in out["notes"]
    )
    assert "once" not in paper_loop.arms(doc) and "chain" in paper_loop.arms(doc)


def test_the_check_names_an_arm_that_lists_a_fund_taken_out(managed_home, capsys):
    doc = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    doc["arms"]["once"]["symbols"] = ["TQQQ", "GONE"]
    _write(managed_home, json.dumps(doc))
    assert any(
        n.startswith("arm once: symbols GONE not in names; it is skipped") for n in _answer(capsys)["notes"]
    )


def test_the_check_names_levels_an_arms_own_symbols_leave_unread(managed_home, capsys):
    doc = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    doc["names"]["SOXL"] = {}
    doc["arms"]["once"].update(symbols=["TQQQ"], levels={"TQQQ": {"drop": 0.04}, "SOXL": {"drop": 0.05}})
    _write(managed_home, json.dumps(doc))
    out = _answer(capsys)
    assert out["ok"] is True and any("arm once: levels for SOXL are not read" in n for n in out["notes"])
    assert paper_loop.arms(doc)["once"]["levels"] == {"TQQQ": {"drop": 0.04, "gain": 0.04}}
    del doc["arms"]["once"]["levels"]["SOXL"]
    _write(managed_home, json.dumps(doc))
    assert "notes" not in _answer(capsys)
