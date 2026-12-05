"""MEIC's arms in words (#1798): every setting the module ships or reads is worded or skipped on
purpose, the live block never prints, and an arm reads as the paper loop resolves it. Invented
configs only."""

import json
import re
from pathlib import Path

from cherrypick.core.armwords import unknown_keys

from cherrypick.meic import armwords, paper

PKG = Path(__file__).resolve().parents[1]


def _shipped_keys() -> set[str]:
    base = json.loads((PKG / "config.example.json").read_text(encoding="utf-8"))
    risk = json.loads((PKG / "config.risk.example.json").read_text(encoding="utf-8"))
    keys = set(base)
    for profile in risk["profiles"].values():
        keys |= set(profile)
    src = "".join(p.read_text(encoding="utf-8") for p in (PKG / "src" / "cherrypick" / "meic").glob("*.py"))
    keys |= set(re.findall(r'params(?:\.get\(|\[)"([a-z0-9_]+)"', src))
    return keys


def test_every_setting_meic_ships_or_reads_is_worded_or_skipped_on_purpose():
    assert unknown_keys(_shipped_keys(), armwords.TABLE, armwords.SKIP) == []


BASE = {
    "symbols": ["SPX"],
    "quantity": 1,
    "entry_window_start": "10:00",
    "entry_window_end": "14:30",
    "min_iv_rank": 0.3,
    "stop_trigger_ratio": 0.95,
    "enable_live_trading": True,
    "live": {"arm": None, "symbol": "XSP", "gate0_confirmed": "someone"},
    "live_accounts": {"margin": {"enabled": True}},
}
PROFILES = {
    "control": {"min_iv_rank": 0.0, "paper_entry_window_start": "09:45", "_summary": "x"},
    "tight": {
        "stop_trigger_ratio": 0.5,
        "quantity": 2,
        "short_delta_target": 0.1,
        "novel_knob": 7,
        "enabled": True,
    },
}


def _arms() -> dict:
    doc = armwords.settings(BASE, PROFILES, ["control", "tight"])
    return {a["name"]: a for a in doc["arms"]}


def test_an_arm_reads_as_the_paper_loop_resolves_it():
    arms = _arms()
    control = {r["key"]: r["value"] for r in arms["control"]["rows"]}
    tight = {r["key"]: r["value"] for r in arms["tight"]["rows"]}
    assert control["when"] == "any time from 09:45 to 14:30 ET"
    assert tight["when"] == "any time from 10:00 to 14:30 ET"
    assert (control["meic:min_iv_rank"], tight["meic:min_iv_rank"]) == ("0%", "30%")
    assert tight["meic:stop_trigger_ratio"] == "0.5×"
    assert (control["meic:short_delta_target"], tight["meic:short_delta_target"]) == ("the default", "0.1")
    assert arms["tight"]["spec"] == {"weekdays": [0, 1, 2, 3, 4], "size": {"contracts": 2}}
    assert (control["meic:novel_knob"], tight["meic:novel_knob"]) == ("the default", "7")


def test_the_live_block_and_the_accounts_never_print():
    text = json.dumps(_arms())
    for leaked in ("gate0", "someone", "live_accounts", "margin", "enable_live_trading", "XSP"):
        assert leaked not in text


def test_a_key_skipped_on_purpose_never_prints_even_when_an_arm_sets_it():
    rows = {r["key"] for r in _arms()["tight"]["rows"]}
    assert not {"meic:quantity", "meic:enabled", "meic:symbols", "meic:entry_window_start"} & rows


def test_a_twin_of_live_reads_what_live_trades(monkeypatch):
    base = {**BASE, "live": {"arm": None, "symbol": "XSP", "entry_window_start": "11:00"}}
    profiles = {
        "control": {"min_iv_rank": 0.0},
        "shadow": {"follows_live": True, "min_iv_rank": 0.2},
        "twin": {"shadow_of": "control"},
    }
    monkeypatch.setattr(paper, "load_profiles", lambda: profiles)
    doc = armwords.settings(base, profiles, ["control", "shadow", "twin"])
    arms = {a["name"]: {r["key"]: r["value"] for r in a["rows"]} for a in doc["arms"]}
    assert arms["control"]["symbol"] == "SPX"
    assert (arms["shadow"]["symbol"], arms["shadow"]["when"]) == ("XSP", "any time from 11:00 to 14:30 ET")
    assert (arms["twin"]["symbol"], arms["twin"]["meic:min_iv_rank"]) == ("XSP", "0%")
    assert (arms["shadow"]["meic:follows_live"], arms["twin"]["meic:shadow_of"]) == ("on", "control")


def test_the_window_and_the_symbol_read_the_module_defaults_and_the_old_single_symbol():
    doc = armwords.settings({"symbol": "spx"}, {"control": {}}, ["control"])
    rows = {r["key"]: r["value"] for r in doc["arms"][0]["rows"]}
    assert (rows["symbol"], rows["when"]) == ("SPX", "any time from 10:00 to 14:30 ET")
