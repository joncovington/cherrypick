"""Readiness (`readiness.py`, `cli readiness`): for each automation, whether a finished explore run tested
it as saved, whether a reference is pinned, and whether the calendar speaks today for every label its
skips read. A read: it warns and writes nothing."""

from __future__ import annotations

import copy
import io
import json
from datetime import date

from cherrypick.automations import arms, cli, enrollment, events, readiness

A = arms.load_arms()
TODAY = date(2026, 11, 18)


def mine(**over) -> dict:
    """An automation saved from the Builder: none of its blocks is in the register."""
    arm = copy.deepcopy(A["long-put-1030"])
    arm.pop("register", None)
    arm.pop("group", None)
    arm.update(name="mine", **over)
    return arm


def run(arm, stamp="2611171000", **over) -> dict:
    row = {"run": f"builder-mine-{stamp}", "generated_at": stamp, "sizing": "as_saved", "licensed": False}
    return {**row, "automation": copy.deepcopy(arm), **over}


def test_a_run_of_the_automation_as_saved_is_ready_whatever_its_switch_and_start():
    tested = mine()
    saved = mine(enabled=True, start="2026-11-19", note="switched on since")
    item = readiness.run_item(saved, [run(tested, "2611161000"), run(tested, "2611171000")])
    assert item == {"state": "ready", "run": "builder-mine-2611171000", "generated_at": "2611171000"}


def test_a_run_of_an_earlier_edit_names_the_newest_and_the_blocks_that_differ():
    old = mine()
    saved = mine()
    saved["exit"] = {**saved["exit"], "close_at_dte": 1}
    item = readiness.run_item(saved, [run(old, "2611161000"), run(old, "2611171000")])
    assert item["state"] == "earlier_edit" and item["run"] == "builder-mine-2611171000"
    assert item["blocks"] == ["exit"]


def test_no_run_at_the_saved_size_is_none():
    assert readiness.run_item(mine(), []) == {"state": "none"}


def test_a_one_contract_run_never_makes_it_ready():
    arm = mine()
    assert readiness.run_item(arm, [run(arm, sizing="one_contract")]) == {"state": "none"}


def test_an_automation_whose_every_block_is_backtested_reads_study():
    arm = A["long-put-1030"]
    assert {r["state"] for r in enrollment.labels(arm).values()} == {enrollment.BACKTESTED}
    assert readiness.run_item(arm, []) == {"state": "study"}
    assert readiness.run_item(arm, None) == {"state": "study"}


def test_no_runs_handed_in_or_none_holding_its_automation_is_unknown():
    arm = mine()
    assert readiness.run_item(arm, None) == {"state": "unknown"}
    assert readiness.run_item(arm, [run(arm, automation=None)]) == {"state": "unknown"}


def test_the_reference_is_pinned_none_or_unknown():
    assert readiness.reference_item("mine", {"mine": "builder-mine-2611171000"}) == {
        "state": "pinned",
        "run": "builder-mine-2611171000",
    }
    assert readiness.reference_item("mine", {}) == {"state": "none"}
    assert readiness.reference_item("mine", None) == {"state": "unknown"}


def test_no_skip_labels_reads_none_read():
    arm = mine()
    arm.pop("skip_events", None)
    assert readiness.events_item(arm, events.EventCalendar(), TODAY) == {"state": "none_read", "labels": []}


def test_a_data_label_is_covered_only_when_its_range_holds_today():
    arm = mine(skip_events={"labels": ["Sentiment"]})
    stale = events.EventCalendar({"Sentiment": []}, {"Sentiment": [("2026-01-01", "2026-11-17")]})
    item = readiness.events_item(arm, stale, TODAY)
    assert item["state"] == "uncovered"
    assert item["labels"] == [{"label": "Sentiment", "known": False, "through": None}]
    fresh = events.EventCalendar({"Sentiment": []}, {"Sentiment": [("2026-01-01", "2026-11-18")]})
    item = readiness.events_item(arm, fresh, TODAY)
    assert item["state"] == "covered"
    assert item["labels"] == [{"label": "Sentiment", "known": True, "through": "2026-11-18"}]


def test_fomc_in_a_year_core_does_not_hold_is_uncovered(monkeypatch):
    arm = mine(skip_events={"labels": ["FOMC", "OPEX"]})
    monkeypatch.setattr(events.cal, "fomc_year_known", lambda year: False)
    # A file that claims FOMC is covered changes nothing: the engine reads FOMC by rule.
    claimed = events.EventCalendar({"FOMC": []}, {"FOMC": [("2026-01-01", "2026-12-31")]})
    item = readiness.events_item(arm, claimed, TODAY)
    assert item["state"] == "uncovered"
    assert [(r["label"], r["known"]) for r in item["labels"]] == [("FOMC", False), ("OPEX", True)]


def test_a_rule_label_is_known_with_no_event_file_at_all():
    arm = mine(skip_events={"labels": ["OPEX"]})
    item = readiness.events_item(arm, events.EventCalendar(), TODAY)
    assert item == {"state": "covered", "labels": [{"label": "OPEX", "known": True, "through": None}]}


def _cli(tmp_path, capsys, monkeypatch, stdin: str, config: dict):
    cfg = tmp_path / "automations.json"
    cfg.write_text(json.dumps(config), encoding="utf-8")
    before = cfg.read_bytes()
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
    assert cli.main(["--config", str(cfg), "readiness"]) == 0
    assert cfg.read_bytes() == before
    return json.loads(capsys.readouterr().out)


def test_the_cli_answers_all_three_for_every_automation_and_writes_nothing(
    tmp_path, capsys, monkeypatch, managed_home
):
    arm = mine(skip_events={"labels": ["OPEX"]})
    config = {"automations": {"mine": arm}, "references": {"mine": "builder-mine-2611171000"}}
    out = _cli(tmp_path, capsys, monkeypatch, json.dumps({"runs": {"mine": [run(arm)]}}), config)
    assert out["ok"] is True and set(out["automations"]) == set(A) | {"mine"}
    got = out["automations"]["mine"]
    assert got["run"]["state"] == "ready" and got["reference"]["state"] == "pinned"
    assert got["events"]["state"] == "covered"
    assert out["automations"]["long-put-1030"]["run"]["state"] == "study"
    assert not managed_home.exists() or not any(managed_home.rglob("*.db"))


def test_the_cli_with_no_runs_handed_in_reads_the_run_unknown(tmp_path, capsys, monkeypatch):
    out = _cli(tmp_path, capsys, monkeypatch, "", {"automations": {"mine": mine()}})
    got = out["automations"]["mine"]
    assert got["run"] == {"state": "unknown"} and got["reference"] == {"state": "none"}
