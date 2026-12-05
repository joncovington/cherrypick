"""What the advisor's scout reads from this module, and the hashes it refuses against (#1728)."""

from __future__ import annotations

import copy
import io
import json
from datetime import date

from cherrypick.core import automationkey

from cherrypick.automations import arms, cli, drafts, scoutcatalog

TODAY = date(2026, 12, 4)
CONFIG = {"automations": {"my-condor": {**copy.deepcopy(arms.ARMS["iron-condor-1345"]), "group": "default"}}}
CONFIG["automations"]["my-condor"]["entry"] = {"kind": "time", "at": "14:15", "window": 5}
CONFIG["automations"]["my-condor"].pop("register")


def _no_config(*_a, **_k):
    raise AssertionError("the scout's catalog read this machine's config")


def test_the_catalog_reads_no_config(monkeypatch):
    """Everything in the catalog can reach a model with web access, so nothing of this machine's may
    be in it: every way into the config raises here."""
    monkeypatch.setattr(scoutcatalog.config_mod, "load_config", _no_config)
    monkeypatch.setattr(scoutcatalog.config_mod, "arm_overrides", _no_config)
    monkeypatch.setattr(scoutcatalog.config_mod, "load_arms", _no_config)
    out = scoutcatalog.catalog()
    assert out["ok"] and out["schema"]["signals"] and out["schema"]["sources"]
    assert len(out["examples"]) == len(arms.ARMS)
    assert {e["preset"] for e in out["entry_examples"]} >= {"rsi_overbought", "ma_cross", "orb"}


def test_the_examples_are_trades_only_and_each_passes_the_builders_check():
    for spec in scoutcatalog.catalog()["examples"]:
        assert set(spec) <= set(automationkey.SPEC_KEYS), "no name, group, register, note or switch"
        out = drafts.draft({}, "scout-example", spec, TODAY)
        assert out["problems"] == [], out["problems"]


def test_a_candidate_already_saved_hashes_as_the_saved_one_whatever_its_name():
    """The two sides of the refusal must agree: the hash `known` gives a saved automation is the hash
    of the entry the Builder's check returns for the same trade under the scout's name."""
    shas = set(scoutcatalog.known(CONFIG)["shas"])
    for name in ("iron-condor-1345", "my-condor"):
        spec = drafts.editable(CONFIG, name)
        entry = drafts.draft(CONFIG, f"scout-{name}", spec, TODAY)["entry"]
        assert automationkey.spec_sha(entry) in shas
    other = drafts.editable(CONFIG, "my-condor")
    other["entry"] = {"kind": "time", "at": "11:00", "window": 5}
    entry = drafts.draft(CONFIG, "scout-other", other, TODAY)["entry"]
    assert automationkey.spec_sha(entry) not in shas


def test_both_verbs_print_one_json_object(monkeypatch, capsys):
    monkeypatch.setattr(cli.config_mod, "load_config", lambda path=None: CONFIG)
    assert cli.main(["scout-catalog"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"]
    assert cli.main(["scout-known"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and out["count"] == len(arms.ARMS) + 1


def test_the_draft_the_scout_asks_for_writes_nothing(monkeypatch, capsys):
    monkeypatch.setattr(cli.config_mod, "load_config", lambda path=None: {})
    req = {"name": "scout-x", "automation": scoutcatalog.catalog()["examples"][0]}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(req)))
    assert cli.main(["draft"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["problems"] == [] and out["entry"]["enabled"] is False


def test_every_top_key_is_either_the_trade_or_the_automations_own():
    """A new top key must land on one side: in the trade hash, or named here as not the trade."""
    own = {"name", "enabled", "group", "register", "start", "forward", "note", "retired"}
    assert set(automationkey.SPEC_KEYS) | own == arms.TOP_KEYS
    assert not set(automationkey.SPEC_KEYS) & own
