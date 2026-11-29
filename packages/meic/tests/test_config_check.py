"""`cli check`: would the paper loop stop on its config? Answered ahead of the open, writing nothing (#1533).

MEIC reads two files each iteration: its base config and the arm registry. Either can stop it, and the
answer names the registry in `reads` so the watchdog checks again when it changes.
"""

import json
import pathlib

from cherrypick.meic import cli
from cherrypick.meic import paths as _paths

EXAMPLE = _paths._PKG_ROOT / "config.example.json"
RISK_EXAMPLE = _paths._PKG_ROOT / "config.risk.example.json"


def _answer(capsys) -> dict:
    assert cli.main(["check"]) == 0
    return json.loads(capsys.readouterr().out)


def _home(home: pathlib.Path, config: str, risk: str | None = None) -> tuple[pathlib.Path, pathlib.Path]:
    cfg = home / "config" / "meic.json"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(config, encoding="utf-8")
    reg = home / "config" / "meic.risk.json"
    reg.write_text(risk if risk is not None else RISK_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    return cfg, reg


def _tree(root: pathlib.Path) -> dict:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_the_shipped_configs_load_and_the_registry_is_named(_isolated_home, capsys, monkeypatch):
    monkeypatch.delenv("MEIC_RISK_CONFIG", raising=False)
    cfg, reg = _home(_isolated_home, EXAMPLE.read_text(encoding="utf-8"))
    out = _answer(capsys)
    assert out["ok"] is True
    assert out["path"] == str(cfg) and out["reads"] == [str(reg)]


def test_a_base_config_that_is_not_json_is_refused_naming_it(_isolated_home, capsys, monkeypatch):
    monkeypatch.delenv("MEIC_RISK_CONFIG", raising=False)
    cfg, _ = _home(_isolated_home, "{ nope")
    out = _answer(capsys)
    assert out["ok"] is False and out["error"].startswith("config:")
    assert out["path"] == str(cfg)


def test_a_registry_that_is_not_json_is_refused_naming_it(_isolated_home, capsys, monkeypatch):
    monkeypatch.delenv("MEIC_RISK_CONFIG", raising=False)
    _, reg = _home(_isolated_home, EXAMPLE.read_text(encoding="utf-8"), risk="{ nope")
    out = _answer(capsys)
    assert out["ok"] is False and str(reg) in out["error"]


def test_a_base_config_that_is_a_list_is_refused(_isolated_home, capsys, monkeypatch):
    monkeypatch.delenv("MEIC_RISK_CONFIG", raising=False)
    _home(_isolated_home, "[]")
    assert "JSON object" in _answer(capsys)["error"]


def test_an_arm_the_candidate_menu_cannot_merge_is_refused(_isolated_home, capsys, monkeypatch):
    """An arm whose widths are not a list stops `union_widths_for_symbol`, which every iteration runs."""
    monkeypatch.delenv("MEIC_RISK_CONFIG", raising=False)
    risk = json.loads(RISK_EXAMPLE.read_text(encoding="utf-8"))
    name = next(n for n in risk["profiles"] if not n.startswith("_"))
    risk["profiles"][name] = {**risk["profiles"][name], "wing_widths_by_symbol": 5}
    _home(_isolated_home, EXAMPLE.read_text(encoding="utf-8"), risk=json.dumps(risk))
    out = _answer(capsys)
    assert out["ok"] is False and out["error"].startswith(("AttributeError", "TypeError"))


def test_the_check_writes_nothing_in_the_home(_isolated_home, capsys, monkeypatch):
    monkeypatch.delenv("MEIC_RISK_CONFIG", raising=False)
    _home(_isolated_home, EXAMPLE.read_text(encoding="utf-8"))
    before = _tree(_isolated_home)
    assert _answer(capsys)["ok"] is True
    assert _tree(_isolated_home) == before
