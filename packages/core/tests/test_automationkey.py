"""`core.automationkey` (#1728): one trade, one hash, whatever the automation is called or switched."""

from __future__ import annotations

from cherrypick.core import automationkey

TRADE = {
    "symbol": "SPX",
    "expiry": {"kind": "dte", "days": 0},
    "entry": {"kind": "time", "at": "13:45", "window": 5},
    "legs": [
        {"name": "L1", "action": "STO", "qty": 1, "side": "call", "strike": {"rule": "delta", "target": 0.3}}
    ],
}


def test_the_name_switch_group_and_note_do_not_change_the_trade():
    dressed = {**TRADE, "name": "a", "enabled": True, "group": "g", "note": "n", "register": {"item": 1}}
    assert automationkey.spec(dressed) == TRADE
    assert automationkey.spec_sha(dressed) == automationkey.spec_sha(TRADE)


def test_any_setting_of_the_trade_changes_it():
    other = {**TRADE, "entry": {"kind": "time", "at": "14:00", "window": 5}}
    assert automationkey.spec_sha(other) != automationkey.spec_sha(TRADE)


def test_key_order_does_not_matter():
    assert automationkey.spec_sha(dict(reversed(list(TRADE.items())))) == automationkey.spec_sha(TRADE)
