"""The live gates: each one closed on its own, and what a closed one may stop."""

import json
from pathlib import Path

import pytest

from cherrypick.earnings import live_gates
from cherrypick.earnings import live_gates as lg

EXAMPLE = Path(__file__).resolve().parents[1] / "config" / "config.example.json"
TODAY = "2027-01-14"
ACCOUNT = "XY00001234"
ON = {
    "enabled": True,
    "gate0_confirmed": "owner 2027-01-10",
    "max_trade_dollars": 1500,
    "max_total_dollars": 4500,
    "max_positions": 3,
    "floor_share": 0.9,
    "kill": {"written": "2027-01-10", "hand_limit_dollars": 1500},
}


def config(**live) -> dict:
    doc = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    doc["live"].update({**ON, **live})
    return doc


def closed(cfg=None, **kw) -> dict:
    """The unmet gates, by name, each with what it blocks."""
    state = {
        "module_enabled": True,
        "armed_for": TODAY,
        "today": TODAY,
        "now_min": 15 * 60 + 45,
        "designated": ACCOUNT,
        "halted": False,
        **kw,
    }
    return {g.name: g.blocks for g in lg.unmet(lg.evaluate(cfg or config(), **state))}


def test_with_everything_set_no_gate_is_closed():
    assert closed() == {}


@pytest.mark.parametrize(
    ("cfg", "state", "gate", "blocks"),
    [
        (config(enabled="true"), {}, "live.enabled", "all"),
        (config(gate0_confirmed="  "), {}, "live.gate0_confirmed", "all"),
        (config(gate0_confirmed=True), {}, "live.gate0_confirmed", "all"),
        (None, {"module_enabled": False}, "modules.earnings.enabled", "all"),
        (None, {"designated": None}, "account.designated", "all"),
        (None, {"armed_for": None}, "arm.record", "entries"),
        (None, {"armed_for": "2027-01-13"}, "arm.record", "entries"),
        (None, {"now_min": 16 * 60}, "arm.record", "entries"),
        (config(max_trade_dollars=None), {}, "live.limits", "entries"),
        (config(max_positions=2.5), {}, "live.limits", "entries"),
        (config(entry_cutoff="15:40"), {}, "live.limits", "entries"),
        (config(select_at="3:45pm"), {}, "live.limits", "entries"),
        (config(kill=None), {}, "live.kill", "entries"),
        (config(kill={"written": "2027-01-10"}), {}, "live.kill", "entries"),
        (config(kill={"written": "soon", "hand_limit_dollars": 1500}), {}, "live.kill", "entries"),
        (None, {"halted": True}, "halt.flag", "entries"),
        (None, {"today": "2026-12-24", "armed_for": "2026-12-24"}, "session.half_day", "entries"),
    ],
)
def test_each_gate_closes_alone_and_blocks_what_it_says(cfg, state, gate, blocks):
    assert closed(cfg, **state) == {gate: blocks}


def test_a_missing_disarm_time_reads_as_passed():
    assert "arm.record" in closed(config(disarm_at=None), now_min=600)


STAMPED = {"date": "2027-01-11", "persists": True, "dry_run": True}


@pytest.mark.parametrize(
    ("value", "expected"), [(True, True), (False, False), ("true", False), (1, False), (None, False)]
)
def test_arm_persists_is_true_only_for_a_literal_true(value, expected):
    assert lg.arm_persists(config(arm_persists=value)) is expected
    assert lg.arm_persists(json.loads(EXAMPLE.read_text(encoding="utf-8"))) is False


@pytest.mark.parametrize(
    ("record", "live", "reason"),
    [
        (None, {}, "not_armed"),
        ({"date": TODAY}, {}, "not_stamped"),
        ({**STAMPED, "persists": "true"}, {}, "not_stamped"),
        (STAMPED, {"arm_persists": False}, "arm_persists_off"),
        (STAMPED, {"dry_run": False}, "dry_run_went_live"),
        ({**STAMPED, "dry_run": False}, {"dry_run": False}, "standing"),
        (STAMPED, {}, "standing"),
    ],
)
def test_an_arm_stands_only_when_stamped_and_the_key_is_on(record, live, reason):
    cfg = config(**{"arm_persists": True, **live})
    assert lg.standing_reason(cfg, record) == reason
    assert lg.standing_arm(cfg, record) is (reason == "standing")


def test_a_standing_arm_skips_the_date_and_keeps_the_hours():
    old = {"armed_for": "2027-01-11", "standing": True}
    assert closed(**old) == {}
    assert closed(**old, now_min=16 * 60) == {"arm.record": "entries"}
    assert closed(went_live=True) == {"arm.record": "entries"}


def test_a_live_block_from_before_v0_12_opens_nothing():
    old = {
        "enable_live_trading": True,
        "live": {"kill": {"written": "2026-10-24", "hand_limit_dollars": 300}},
    }
    assert {"live.enabled", "live.gate0_confirmed"} <= set(closed(old))


def test_the_example_ships_off_dry_and_with_no_number():
    live = json.loads(EXAMPLE.read_text(encoding="utf-8"))["live"]
    assert (live["enabled"], live["gate0_confirmed"], live["dry_run"]) == (False, "", True)
    assert live["validate_dry_run"] is True and "task_name" not in live
    assert [k for k, v in live.items() if isinstance(v, int | float) and not isinstance(v, bool)] == []


@pytest.mark.parametrize("groups", [["AAA", "BBB"], "AAA", [["AAA", 1]]])
def test_a_block_list_that_is_not_groups_of_names_stops_entries(groups):
    """A flat list would match no pair, and so switch the clash check off without a word."""
    cfg = {**config(), "correlation_block_list": groups}
    assert "correlation_block_list" in (live_gates.limits_problem(cfg) or "")
