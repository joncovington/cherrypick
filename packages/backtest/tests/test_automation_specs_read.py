"""`read automation-specs`: each finished Builder result's stored automation, for the readiness read. It
gives the run's name, date, sizing, whether it is licensed and the automation it ran, and no figure."""

from __future__ import annotations

import json

from cherrypick.backtest import automationspecs, paths
from cherrypick.backtest.__main__ import main


def _write(d, name, **over):
    d.mkdir(parents=True, exist_ok=True)
    auto = name[len("builder-") : -11]
    doc = {"name": name, "kind": "explore", "symbol": "SPX", "source": "recorded-0dte", "licensed": False,
           "sizing": "as_saved", "arms": {auto: {"symbol": "SPX", "exit": {"close_at_dte": 0}}},
           "summary": {auto: {"sessions": 3, "trades": 2, "net": 10.0}}, "trades": [{"net": 1}],
           "generated_at": name[-10:], **over}  # fmt: skip
    (d / f"{name}.json").write_text(json.dumps(doc), encoding="utf-8")


def _folders(tmp_path, monkeypatch):
    own, lic = tmp_path / "own", tmp_path / "lic"
    monkeypatch.setattr(paths, "automations_dir", lambda licensed: lic if licensed else own)
    return own, lic


def test_every_finished_builder_result_by_automation_newest_first(tmp_path, monkeypatch):
    own, lic = _folders(tmp_path, monkeypatch)
    _write(own, "builder-mine-2611161730")
    _write(lic, "builder-mine-2611171730", sizing="one_contract")
    _write(own, "builder-mine-two-2611161730")
    _write(own, "my-hand-run-2611161730")  # a run not queued by the Builder
    (own / "builder-mine-2611181730.json").write_text("{", encoding="utf-8")
    out = automationspecs.automation_specs(None)
    assert out["ok"] is True and set(out["specs"]) == {"mine", "mine-two"}
    rows = out["specs"]["mine"]
    assert [r["run"] for r in rows] == ["builder-mine-2611171730", "builder-mine-2611161730"]
    assert [r["licensed"] for r in rows] == [True, False]
    assert [r["sizing"] for r in rows] == ["one_contract", "as_saved"]
    assert rows[1]["automation"] == {"symbol": "SPX", "exit": {"close_at_dte": 0}}
    assert out["unreadable"] == ["builder-mine-2611181730.json"]


def test_a_row_holds_exactly_five_keys_and_no_figure(tmp_path, monkeypatch):
    own, _ = _folders(tmp_path, monkeypatch)
    _write(own, "builder-mine-2611161730")
    (row,) = automationspecs.automation_specs("mine")["specs"]["mine"]
    assert set(row) == {"run", "generated_at", "sizing", "licensed", "automation"}


def test_a_result_without_its_automation_is_listed_with_none(tmp_path, monkeypatch):
    own, _ = _folders(tmp_path, monkeypatch)
    _write(own, "builder-mine-2611161730", arms={"other": {}})
    _write(own, "builder-mine-2611171730", arms=None)
    rows = automationspecs.automation_specs("mine")["specs"]["mine"]
    assert [r["automation"] for r in rows] == [None, None]


def test_one_name_reads_only_that_automation_and_a_bad_name_is_refused(tmp_path, monkeypatch):
    own, _ = _folders(tmp_path, monkeypatch)
    _write(own, "builder-mine-2611161730")
    _write(own, "builder-mine-two-2611161730")
    assert set(automationspecs.automation_specs("mine")["specs"]) == {"mine"}
    assert automationspecs.automation_specs("../x")["ok"] is False


def test_the_read_verb_prints_it(tmp_path, monkeypatch, capsys):
    own, _ = _folders(tmp_path, monkeypatch)
    _write(own, "builder-mine-2611161730")
    assert main(["read", "automation-specs"]) == 0
    assert list(json.loads(capsys.readouterr().out)["specs"]) == ["mine"]
    assert main(["read", "automation-specs", "--name", "../x"]) == 1
