"""The scout (#1728): a brief with no suite data in it, and a reply admitted only through the module's
own check."""

from __future__ import annotations

import io
import json
from contextlib import redirect_stdout

import pytest
from cherrypick.core import automationkey

from cherrypick.advisor import __main__ as cli
from cherrypick.advisor import scout

LEG = {"name": "L1", "action": "STO", "qty": 1, "side": "call", "strike": {"rule": "delta", "target": 0.3}}
TRADE = {
    "symbol": "SPX",
    "expiry": {"kind": "dte", "days": 0},
    "entry": {"kind": "time", "at": "13:45", "window": 5},
    "legs": [
        LEG,
        {**LEG, "name": "L2", "action": "BTO", "strike": {"rule": "from_leg", "leg": "L1", "points": 10}},
    ],
}
SECRET = "account-9876-private"


def _inputs(**over):
    doc = {
        "catalog": {
            "ok": True,
            "schema": {"signals": {"cross": ["a", "b"]}, "words": {"signals": {}}, "event_about": SECRET},
            "examples": [{**TRADE, "name": "iron-fly", "group": SECRET, "note": SECRET, "register": SECRET}],
            "entry_examples": [{"preset": "orb", "entry": {"kind": "orb", "minutes": 30}, "note": SECRET}],
            "config": {"automations": {SECRET: {}}},
        },
        "register": [{"title": SECRET, "status": "failed", "mechanism": SECRET}],
        "focus": "SPX 0DTE",
        "accounts": SECRET,
    }
    doc.update(over)
    return doc


def test_no_suite_data_reaches_the_brief_wherever_the_inputs_carry_it():
    """Shown to fail: adding `event_about` to `SCHEMA_KEYS`, keeping an example's `group`, or showing
    the register's rows puts the secret in the brief."""
    brief = scout.brief(_inputs())
    assert SECRET not in json.dumps(brief)
    assert brief["schema"] == {"signals": {"cross": ["a", "b"]}, "words": {"signals": {}}}
    assert brief["examples"]["automations"] == [TRADE]
    assert brief["examples"]["entries"] == [{"preset": "orb", "entry": {"kind": "orb", "minutes": 30}}]
    assert set(brief["tried"]) == {"earlier"}
    assert brief["focus"] == "SPX 0DTE" and scout.intact(brief)


def test_earlier_candidates_are_listed_by_name_and_title_only():
    brief = scout.brief(_inputs(earlier=[{"name": "rsi-fade", "title": "RSI fade", "automation": SECRET}]))
    assert brief["tried"]["earlier"] == [{"name": "rsi-fade", "title": "RSI fade"}]


@pytest.mark.parametrize("over", [{"catalog": None}, {"catalog": {"schema": "x"}}, {"focus": 3}])
def test_inputs_without_a_catalog_are_refused(over):
    with pytest.raises(scout.InputsError):
        scout.brief(_inputs(**over))


def _cand(name, automation=None, **over):
    c = {
        "name": name,
        "title": f"{name} title",
        "automation": TRADE if automation is None else automation,
        "mechanism": "sellers of the afternoon pin are paid by buyers of lottery tickets",
        "sources": [{"url": "https://example.org/a", "title": "A post", "passage": "sell at 13:45"}],
    }
    c.update(over)
    return c


def _raw(cands, ideas=()):
    return "Here it is:\n" + json.dumps({"candidates": cands, "ideas": list(ideas)})


def _checks(raw, problems=None, entry=lambda a: {**a, "enabled": False}):
    """The module's check as the script builds it: every first-stage candidate checked."""
    return {
        c["name"]: {"submitted_sha": c["submitted_sha"], "problems": (problems or {}).get(c["name"], []),
                    **({} if (problems or {}).get(c["name"]) else {"entry": entry(c["automation"])})}
        for c in scout.candidates(raw)["candidates"]
    }  # fmt: skip


def _admit(raw, checks=None, known=()):
    brief = scout.brief(_inputs())
    return scout.admit(
        raw, brief, checks=_checks(raw) if checks is None else checks, known=set(known),
        model="opus", model_id="claude-test-1", at="2026-12-04T18:00:00-05:00",
    )  # fmt: skip


def test_each_candidate_is_admitted_switched_off_or_refused_with_its_reason():
    later = {**TRADE, "entry": {"kind": "time", "at": "14:00", "window": 5}}
    cands = [
        _cand("pin-seller"),
        _cand("Bad Name"),
        _cand("newline\n", later),
        _cand("pin-seller", later),
        _cand("no-why", later, mechanism=""),
        _cand("no-source", later, sources=[]),
        _cand("bad-url", later, sources=[{"url": "ftp://x", "title": "t"}]),
        _cand("url-newline", later, sources=[{"url": "https://example.org/x\n", "title": "t"}]),
        _cand("switched-on", {**later, "enabled": True}),
        _cand("colour", {**later, "colour": "red"}),
        _cand("no-legs", {k: v for k, v in later.items() if k != "legs"}),
        _cand("same-trade", TRADE),
        "not an object",
    ]
    batch = _admit(_raw(cands, [{"title": "VIX term", "text": "needs VIX3M", "missing": ["VIX3M series"]}]))
    assert batch["error"] is None and scout.intact(batch)
    [c] = batch["candidates"]
    assert c["id"] == "c1" and c["name"] == "pin-seller" and c["automation"]["enabled"] is False
    assert (
        c["trade_sha256"] == automationkey.spec_sha(TRADE) and c["sources"][0]["passage"] == "sell at 13:45"
    )
    assert [(r["name"], r["reason"]) for r in batch["refused"]] == [
        ("Bad Name", "bad_name"),
        ("newline\n", "bad_name"),
        ("pin-seller", "duplicate_name"),
        ("no-why", "no_mechanism"),
        ("no-source", "bad_sources"),
        ("bad-url", "bad_sources"),
        ("url-newline", "bad_sources"),
        ("switched-on", "protected_key:enabled"),
        ("colour", "unknown_key:colour"),
        ("no-legs", "missing_key:legs"),
        ("same-trade", "duplicate_in_batch"),
        (None, "not_an_object"),
    ]
    assert batch["ideas"] == [{"title": "VIX term", "text": "needs VIX3M", "missing": ["VIX3M series"]}]


def test_only_the_modules_check_of_that_very_trade_admits_a_candidate():
    raw = _raw(
        [_cand("aa"), _cand("bb", {**TRADE, "symbol": "XSP"}), _cand("cc", {**TRADE, "symbol": "SPY"})]
    )
    checks = _checks(raw, problems={"bb": ["scout-bb.legs: no strike"]})
    checks["cc"]["submitted_sha"] = automationkey.spec_sha(TRADE)
    del checks["aa"]
    batch = _admit(raw, checks=checks)
    assert batch["candidates"] == []
    assert [(r["name"], r["reason"]) for r in batch["refused"]] == [
        ("aa", "not_checked"), ("bb", "module_check"), ("cc", "check_of_another_trade"),
    ]  # fmt: skip
    assert batch["refused"][1]["problems"] == ["scout-bb.legs: no strike"]


def test_a_trade_already_saved_here_is_refused_by_its_checked_entry():
    raw = _raw([_cand("pin-seller")])
    assert _admit(raw, known={automationkey.spec_sha(TRADE)})["refused"][0]["reason"] == "already_saved"


def test_a_batch_admits_at_most_its_size():
    cands = [
        _cand(f"c{i}", {**TRADE, "entry": {"kind": "time", "at": f"10:{i:02d}", "window": 5}})
        for i in range(25)
    ]
    batch = _admit(_raw(cands))
    assert len(batch["candidates"]) == scout.BATCH_SIZE
    assert {r["reason"] for r in batch["refused"]} == {"over_batch_size"}


def test_an_unreadable_reply_is_a_batch_with_its_error():
    batch = _admit("I found nothing worth trading.")
    assert batch["error"].startswith("no readable reply") and batch["candidates"] == []
    assert _admit(json.dumps({"ideas": []}))["error"] == "the reply holds no candidates list"


def _cli(capsys, *argv):
    code = cli.main(list(argv))
    return code, json.loads(capsys.readouterr().out)


def test_the_cli_writes_brief_raw_and_batch_once_each_in_its_own_store(tmp_home, tmp_path, capsys):
    (tmp_path / "inputs.json").write_text(json.dumps(_inputs()), encoding="utf-8")
    code, out = _cli(
        capsys, "scout-brief", "--inputs", str(tmp_path / "inputs.json"), "--stamp", "2612041800"
    )
    assert code == 0 and out["ok"]
    assert (
        _cli(capsys, "scout-brief", "--inputs", str(tmp_path / "inputs.json"), "--stamp", "2612041800")[0]
        == 1
    )
    raw = _raw([_cand("pin-seller")])
    (tmp_path / "raw.txt").write_text(raw, encoding="utf-8")
    code, found = _cli(capsys, "scout-candidates", "--raw", str(tmp_path / "raw.txt"))
    assert code == 0 and [c["name"] for c in found["candidates"]] == ["pin-seller"]
    (tmp_path / "checks.json").write_text(json.dumps(_checks(raw)), encoding="utf-8")
    (tmp_path / "known.json").write_text(json.dumps({"shas": []}), encoding="utf-8")
    admit = ["scout-admit", "--stamp", "2612041800", "--raw", str(tmp_path / "raw.txt"),
             "--checks", str(tmp_path / "checks.json"), "--known", str(tmp_path / "known.json")]  # fmt: skip
    code, out = _cli(capsys, *admit, "--model", "opus", "--model-id", "claude-test-1")
    assert code == 0 and out["candidates"] == [{"id": "c1", "name": "pin-seller"}]
    assert _cli(capsys, *admit)[0] == 1, "a batch is write-once"
    store = tmp_home / "data" / "advisor" / "scout"
    assert sorted(p.name for p in store.iterdir()) == [
        "scout-2612041800.brief.json", "scout-2612041800.json", "scout-2612041800.raw.txt",
    ]  # fmt: skip
    (tmp_path / "inputs2.json").write_text(json.dumps(_inputs()), encoding="utf-8")
    _cli(capsys, "scout-brief", "--inputs", str(tmp_path / "inputs2.json"), "--stamp", "2612041900")
    later = json.loads((store / "scout-2612041900.brief.json").read_text(encoding="utf-8"))
    assert later["tried"]["earlier"] == [{"name": "pin-seller", "title": "pin-seller title"}]


def test_a_brief_changed_after_it_was_built_is_refused_at_admit(tmp_home, tmp_path, capsys):
    (tmp_path / "inputs.json").write_text(json.dumps(_inputs()), encoding="utf-8")
    _cli(capsys, "scout-brief", "--inputs", str(tmp_path / "inputs.json"), "--stamp", "2612041800")
    path = tmp_home / "data" / "advisor" / "scout" / "scout-2612041800.brief.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["focus"] = "something else"
    path.write_text(json.dumps(doc), encoding="utf-8")
    argv = ["scout-admit", "--stamp", "2612041800"]
    for flag, text in (("raw", "{}"), ("checks", "{}"), ("known", '{"shas": []}')):
        (tmp_path / flag).write_text(text, encoding="utf-8")
        argv += [f"--{flag}", str(tmp_path / flag)]
    code, out = _cli(capsys, *argv)
    assert code == 1 and "changed after it was built" in out["error"]


def test_a_verb_prints_one_json_object_and_nothing_else(tmp_home, tmp_path):
    (tmp_path / "raw.txt").write_text("nothing", encoding="utf-8")
    buf = io.StringIO()
    with redirect_stdout(buf):
        cli.main(["scout-candidates", "--raw", str(tmp_path / "raw.txt")])
    assert json.loads(buf.getvalue())["error"].startswith("no readable reply")
