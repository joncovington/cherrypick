"""A ladder paper pair is written by hand: its stage and limits are not the Config page's to change."""

from __future__ import annotations

import copy

from cherrypick.orchestrator import configedit


def test_no_edit_reaches_a_ladder_pair():
    before = {"live_accounts": {"alpaca.paper": {"stage": "dry_run", "lot_dollars": 300}}}
    after = copy.deepcopy(before)
    after["live_accounts"]["alpaca.paper"]["stage"] = "on"
    assert any("/live_accounts" in v for v in configedit.guard_violations("ladder", before, after))
    assert configedit.guard_violations("ladder", before, copy.deepcopy(before)) == []
