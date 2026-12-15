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


def test_a_lagged_indicator_reaches_the_brief_through_the_types_and_the_words():
    """`source_rules` is not a schema key of its own in the brief: the model reads `ago` where the types
    and the words carry it, beside every other key, so `SCHEMA_KEYS` stays as it is."""
    schema = {
        "sources": {"ibs": [], "rsi": ["n"]},
        "source_rules": ["ago"],
        "types": {"signals": {"source_rules": {"ago": {"type": "int", "min": 1, "required": False}}}},
        "words": {"source_rules": {"ago": {"label": "Bars ago", "sentence": "as it stood {ago}"}}},
    }
    doc = _inputs()
    doc["catalog"]["schema"] = schema
    got = scout.brief(doc)["schema"]
    assert "source_rules" not in got and got["sources"]["ibs"] == []
    assert got["types"]["signals"]["source_rules"]["ago"]["min"] == 1
    assert got["words"]["source_rules"]["ago"]["label"] == "Bars ago"


def test_earlier_candidates_are_listed_by_name_and_title_only():
    brief = scout.brief(_inputs(earlier=[{"name": "rsi-fade", "title": "RSI fade", "automation": SECRET}]))
    assert brief["tried"]["earlier"] == [{"name": "rsi-fade", "title": "RSI fade"}]


@pytest.mark.parametrize("over", [{"catalog": None}, {"catalog": {"schema": "x"}}, {"focus": 3}])
def test_inputs_without_a_catalog_are_refused(over):
    with pytest.raises(scout.InputsError):
        scout.brief(_inputs(**over))


def _cand(name, automation=None, **over):
    automation = TRADE if automation is None else automation
    legs = automation.get("legs") if isinstance(automation, dict) else None
    c = {
        "name": name,
        "title": f"{name} title",
        "instrument": "option" if isinstance(legs, list) and len(legs) == 1 else "spread",
        "automation": automation,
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


def _passing(request, **over):
    """A verifier's reply that passes every candidate in `request`, with `over[name]` laid over one."""
    verdicts = []
    for c in request["candidates"]:
        v = {
            "name": c["name"],
            "sources": [{"url": s["url"], "opened": True, "passage_on_page": True} for s in c["sources"]],
            "matches_rule": True, "differences": [], "rule_complete": True, "unstated": [],
        }  # fmt: skip
        v.update(over.get(c["name"], {}))
        verdicts.append(v)
    return json.dumps({"verdicts": verdicts})


def _admit(raw, checks=None, known=(), verify=None, verifier_error=None):
    brief = scout.brief(_inputs())
    checks = _checks(raw) if checks is None else checks
    if verify is None and verifier_error is None:
        verify = _passing(scout.verify_request(raw, brief, checks))
    return scout.admit(
        raw, brief, checks=checks, known=set(known),
        model="opus", model_id="claude-test-1", at="2026-12-04T18:00:00-05:00",
        verify_raw=verify, verifier_model_id="claude-test-2", verifier_error=verifier_error,
    )  # fmt: skip


def test_the_verifier_is_asked_about_checked_candidates_in_the_replys_own_words_only():
    raw = _raw([_cand("pin-seller"), _cand("bad-check", {**TRADE, "symbol": "XSP"})])
    brief = scout.brief(_inputs())
    checks = _checks(raw, problems={"bad-check": ["no chain"]})
    request = scout.verify_request(raw, brief, checks)
    assert set(request) == {"kind", "schema", "candidates", "reply"}
    assert request["kind"] == "advisor-scout-verify" and request["schema"] == brief["schema"]
    assert request["reply"] == scout.VERIFY_CONTRACT
    [c] = request["candidates"]  # the one the module refused is not asked about
    assert set(c) == {"name", "title", "instrument", "automation", "sources"}
    assert c["automation"] == TRADE, "the automation as submitted, never the module's entry"
    assert set(c["sources"][0]) == {"url", "title", "passage"}
    assert "problems" not in json.dumps(request) and "submitted_sha" not in json.dumps(request)


def test_a_verdict_keeps_only_its_own_sources_and_bounded_lists():
    raw = _raw([_cand("pin-seller")])
    brief = scout.brief(_inputs())
    checks = _checks(raw)
    request = scout.verify_request(raw, brief, checks)
    extra = {"url": "https://elsewhere.example/x", "opened": True, "passage_on_page": True}
    verify = _passing(request, **{"pin-seller": {
        "sources": [{"url": "https://example.org/a", "opened": True, "passage_on_page": True}, extra],
        "matches_rule": False, "differences": ["x" * 400] * 15,
    }})  # fmt: skip
    batch = _admit(raw, checks=checks, verify=verify)
    [row] = batch["refused"]
    assert row["reason"] == "rule_mismatch"
    assert [s["url"] for s in row["verdict"]["sources"]] == ["https://example.org/a"]
    assert len(row["verdict"]["differences"]) == scout.PROBLEMS_MAX
    assert all(len(d) <= 300 for d in row["verdict"]["differences"])


def test_each_verifier_reason_refuses_in_order_and_the_verdict_is_kept():
    later = lambda m: {**TRADE, "entry": {"kind": "time", "at": f"14:{m:02d}", "window": 5}}  # noqa: E731
    names = ["passes", "no-verdict", "malformed", "not-opened", "not-on-page", "no-passage",
             "mismatch", "incomplete", "one-good-source"]  # fmt: skip
    cands = [_cand(n, later(i)) for i, n in enumerate(names)]
    cands[5]["sources"] = [{"url": "https://example.org/a", "title": "A post"}]
    cands[8]["sources"] = [
        {"url": "https://example.org/a", "title": "A", "passage": "p"},
        {"url": "https://example.org/b", "title": "B", "passage": "q"},
    ]
    raw = _raw(cands)
    brief = scout.brief(_inputs())
    checks = _checks(raw)
    request = scout.verify_request(raw, brief, checks)
    shut = [{"url": "https://example.org/a", "opened": False, "passage_on_page": False}]
    verify = json.loads(_passing(request, **{
        "malformed": {"matches_rule": "yes"},
        "not-opened": {"sources": shut},
        "not-on-page": {
            "sources": [{"url": "https://example.org/a", "opened": True, "passage_on_page": False}]
        },
        "mismatch": {"matches_rule": False, "differences": ["enters at 14:00, not 13:45"]},
        "incomplete": {"rule_complete": False, "unstated": ["the spread's width"]},
        "one-good-source": {"sources": [
            {"url": "https://example.org/a", "opened": False, "passage_on_page": False},
            {"url": "https://example.org/b", "opened": True, "passage_on_page": True},
        ]},
    }))  # fmt: skip
    verify["verdicts"] = [v for v in verify["verdicts"] if v["name"] != "no-verdict"]
    batch = _admit(raw, checks=checks, verify=json.dumps(verify))
    assert batch["error"] is None and batch["verifier"]["error"] is None and scout.intact(batch)
    assert [c["name"] for c in batch["candidates"]] == ["passes", "one-good-source"]
    assert all(c["verdict"]["matches_rule"] is True for c in batch["candidates"])
    assert [(r["name"], r["reason"]) for r in batch["refused"]] == [
        ("no-verdict", "not_verified"),
        ("malformed", "not_verified"),
        ("not-opened", "source_not_opened"),
        ("not-on-page", "passage_not_on_page"),
        ("no-passage", "passage_not_on_page"),
        ("mismatch", "rule_mismatch"),
        ("incomplete", "rule_incomplete"),
    ]
    rows = {r["name"]: r for r in batch["refused"]}
    assert "verdict" not in rows["no-verdict"] and "verdict" not in rows["malformed"]
    assert rows["incomplete"]["verdict"]["unstated"] == ["the spread's width"]
    assert batch["verifier"] == {"model": "opus", "model_id": "claude-test-2", "error": None, "usage": None}


def test_a_verifier_that_failed_or_answered_nothing_readable_refuses_every_candidate_it_was_sent():
    raw = _raw([_cand("pin-seller"), _cand("bad-check", {**TRADE, "symbol": "XSP"})])
    checks = _checks(raw, problems={"bad-check": ["no chain"]})
    failed = _admit(raw, checks=checks, verifier_error="claude exited 1")
    assert failed["verifier"]["error"] == "claude exited 1" and failed["error"] is None
    assert [(r["name"], r["reason"]) for r in failed["refused"]] == [
        ("pin-seller", "not_verified"), ("bad-check", "module_check"),
    ]  # fmt: skip
    garbled = _admit(raw, checks=checks, verify="I could not open the pages.")
    assert garbled["verifier"]["error"].startswith("no readable verdicts")
    assert garbled["candidates"] == [] and scout.intact(garbled)
    listless = _admit(raw, checks=checks, verify=json.dumps({"verdicts": "none"}))
    assert listless["verifier"]["error"] == "the verifier's reply holds no verdicts list"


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


def test_an_over_long_title_is_cut_at_a_word_and_a_blank_one_is_refused():
    long = "QQQ opening-range break, call side, " + "entered on the first close above the range " * 3
    assert len(long) > scout.TITLE_MAX
    later = {**TRADE, "entry": {"kind": "time", "at": "14:00", "window": 5}}
    batch = _admit(_raw([_cand("orb-call", title=long), _cand("blank", later, title="  ")]))
    [c] = batch["candidates"]
    assert len(c["title"]) <= scout.TITLE_MAX and c["title"].endswith("…")
    assert long.startswith(c["title"][:-1]) and long[len(c["title"]) - 1] == " "
    assert [(r["name"], r["reason"]) for r in batch["refused"]] == [("blank", "bad_title")]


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
    store = tmp_home / "data" / "advisor" / "scout"
    before = sorted(p.name for p in store.iterdir())
    verify = ["scout-verify", "--stamp", "2612041800", "--raw", str(tmp_path / "raw.txt"),
              "--checks", str(tmp_path / "checks.json")]  # fmt: skip
    code, asked = _cli(capsys, *verify)
    assert code == 0 and [c["name"] for c in asked["request"]["candidates"]] == ["pin-seller"]
    assert sorted(p.name for p in store.iterdir()) == before, "scout-verify writes nothing"
    (tmp_path / "verify.txt").write_text(_passing(asked["request"]), encoding="utf-8")
    admit = ["scout-admit", "--stamp", "2612041800", "--raw", str(tmp_path / "raw.txt"),
             "--checks", str(tmp_path / "checks.json"), "--known", str(tmp_path / "known.json"),
             "--verify-raw", str(tmp_path / "verify.txt")]  # fmt: skip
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
    for flag, text in (("raw", "{}"), ("checks", "{}"), ("known", '{"shas": []}'), ("verify-raw", "{}")):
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
    buf = io.StringIO()
    with redirect_stdout(buf):
        cli.main(["scout-verify", "--stamp", "2612041800", "--raw", str(tmp_path / "raw.txt"),
                  "--checks", str(tmp_path / "raw.txt")])  # fmt: skip
    assert json.loads(buf.getvalue())["ok"] is False, "no brief: one JSON refusal, nothing else"


SIGNAL = {
    "symbol": "SPY",
    "entry": {"kind": "time", "at": "15:50", "window": 5},
    "exit": {"touch": {"pct": 2}},
}
SETTINGS = {"vertical": {"target": 0.5, "width": 5, "dte": 30, "size": {"max_risk": 300, "minimum": 0}}}
STRUCTURE = {"expiry": {"kind": "at_least", "days": 30}, "size": {"max_risk": 300, "minimum": 0}}


def _member(strategy, signal=SIGNAL):
    target = {"vertical": 0.5, "butterfly": 0.3}[strategy]
    leg = {**LEG, "action": "BTO", "strike": {"rule": "delta", "target": target}}
    return {"strategy": strategy, "automation": {**signal, **STRUCTURE, "legs": [leg]}}


def _structures(**families):
    """What the script hands `admit`: the settings, and per share candidate what the module built."""
    return {
        "settings": SETTINGS,
        "families": {
            name: {"strategy_type": "directional_debit", "members": members, "problems": []}
            for name, members in families.items()
        },
    }


def _member_checks(structures, problems=None):
    out = {}
    for family, f in structures["families"].items():
        for m in f["members"]:
            name = scout._member_name(family, m["strategy"])
            bad = (problems or {}).get(name)
            out[name] = {"submitted_sha": automationkey.spec_sha(m["automation"]), "problems": bad or [],
                         **({} if bad else {"entry": m["automation"]})}  # fmt: skip
    return out


def _admit_shares(raw, structures, problems=None, over=None, checks=None):
    brief = scout.brief(_inputs())
    checks = {**_checks(raw), **_member_checks(structures, problems)} if checks is None else checks
    verify = _passing(scout.verify_request(raw, brief, checks, structures), **(over or {}))
    return scout.admit(
        raw, brief, checks=checks, known=set(), model="opus", model_id="claude-test-1",
        at="2026-12-07T18:00:00-05:00", verify_raw=verify, structures=structures,
    )  # fmt: skip


def _shares(name, signal=SIGNAL, **over):
    return _cand(name, signal, **{"instrument": "shares", "direction": "long", **over})


@pytest.mark.parametrize(
    "cand, reason",
    [
        (_cand("dip", instrument=None), "bad_instrument"),
        (_cand("dip", instrument="futures"), "bad_instrument"),
        (_shares("dip", direction="up"), "bad_direction"),
        (_shares("dip", TRADE), "structure_on_shares:legs"),
        (_shares("dip", {**SIGNAL, "size": {"contracts": 1}}), "structure_on_shares:size"),
        (_shares("dip", {"entry": SIGNAL["entry"]}), "missing_key:symbol"),
        (
            _shares("dip", {**SIGNAL, "exit": {"stop_debit_pct": 50}}),
            "share_exit_not_on_the_underlying:stop_debit_pct",
        ),
        (
            _shares("dip", {**SIGNAL, "exit": {"close_at_dte": 21}}),
            "share_exit_not_on_the_underlying:close_at_dte",
        ),
        (_cand("dip", instrument="option"), "instrument_legs_mismatch"),
        (_cand("dip", {**TRADE, "legs": [LEG]}, instrument="spread"), "instrument_legs_mismatch"),
        (
            _cand("dip", {k: v for k, v in TRADE.items() if k != "legs"}, instrument="spread"),
            "missing_key:legs",
        ),
    ],
)
def test_the_reply_names_its_instrument_and_a_share_signal_carries_no_structure(cand, reason):
    found = scout.candidates(_raw([cand]))
    assert found["refused"] == [{"index": 0, "name": "dip", "reason": reason}]


def test_a_share_signal_may_hold_a_fixed_number_of_sessions():
    """A holding period is read on time alone, so it means the same on any structure the signal becomes."""
    found = scout.candidates(_raw([_shares("dip", {**SIGNAL, "exit": {"hold_sessions": 5}})]))
    assert found["refused"] == [] and found["candidates"][0]["automation"]["exit"] == {"hold_sessions": 5}


def test_a_share_signal_becomes_one_candidate_per_member_under_one_verdict():
    raw = _raw([_shares("dip-buyer"), _cand("pin-seller")])
    structures = _structures(**{"dip-buyer": [_member("vertical"), _member("butterfly")]})
    checks = {**_checks(raw), **_member_checks(structures)}
    request = scout.verify_request(raw, scout.brief(_inputs()), checks, structures)
    family, spread = request["candidates"]
    assert (
        family["name"] == "dip-buyer" and family["instrument"] == "shares" and family["direction"] == "long"
    )
    assert family["automation"] == SIGNAL, "the signal as the reply gave it: no member, no structure"
    assert spread["instrument"] == "spread" and "direction" not in spread
    batch = _admit_shares(raw, structures)
    assert [(c["id"], c["name"]) for c in batch["candidates"]] == [
        ("c1", "dip-buyer-vertical"), ("c2", "dip-buyer-butterfly"), ("c3", "pin-seller"),
    ]  # fmt: skip
    vertical = batch["candidates"][0]
    assert {k: vertical[k] for k in ("family", "instrument", "direction", "strategy_type", "strategy")} == {
        "family": "dip-buyer", "instrument": "shares", "direction": "long",
        "strategy_type": "directional_debit", "strategy": "vertical",
    }  # fmt: skip
    assert vertical["automation"]["enabled"] is False and vertical["verdict"]["matches_rule"] is True
    assert vertical["trade_sha256"] == automationkey.spec_sha(vertical["automation"])
    assert batch["candidates"][2]["instrument"] == "spread" and "family" not in batch["candidates"][2]
    assert batch["structures"] == SETTINGS and batch["version"] == 2 and scout.intact(batch)


def test_one_members_check_problems_split_the_family():
    raw = _raw([_shares("dip-buyer")])
    structures = _structures(**{"dip-buyer": [_member("vertical"), _member("butterfly")]})
    batch = _admit_shares(raw, structures, problems={"dip-buyer-vertical": ["no chain"]})
    assert [c["name"] for c in batch["candidates"]] == ["dip-buyer-butterfly"]
    [row] = batch["refused"]
    assert (row["name"], row["family"], row["reason"], row["problems"]) == (
        "dip-buyer-vertical", "dip-buyer", "module_check", ["no chain"],
    )  # fmt: skip


def test_the_familys_verdict_refuses_every_member():
    raw = _raw([_shares("dip-buyer")])
    structures = _structures(**{"dip-buyer": [_member("vertical"), _member("butterfly")]})
    batch = _admit_shares(
        raw, structures, over={"dip-buyer": {"matches_rule": False, "differences": ["calls"]}}
    )
    assert batch["candidates"] == []
    assert [(r["name"], r["reason"]) for r in batch["refused"]] == [
        ("dip-buyer-vertical", "rule_mismatch"), ("dip-buyer-butterfly", "rule_mismatch"),
    ]  # fmt: skip
    assert batch["refused"][0]["verdict"]["differences"] == ["calls"]


def test_a_share_signal_with_no_members_or_another_signal_is_refused():
    raw = _raw([_shares("no-settings"), _shares("swapped")])
    other = {**SIGNAL, "entry": {"kind": "time", "at": "10:00", "window": 5}}
    structures = _structures(**{"swapped": [_member("vertical", other)]})
    structures["families"]["no-settings"] = {
        "strategy_type": "directional_debit",
        "members": [],
        "problems": ["vertical: no settings in advisor.structures"],
    }
    batch = _admit_shares(raw, structures, checks={**_member_checks(structures)})
    assert batch["candidates"] == []
    assert [(r["name"], r["reason"], r.get("problems")) for r in batch["refused"]] == [
        ("no-settings", "no_structure_settings", ["vertical: no settings in advisor.structures"]),
        ("swapped-vertical", "member_of_another_signal", None),
    ]  # fmt: skip
    unset = scout.admit(raw, scout.brief(_inputs()), checks={}, known=set(), model="opus", model_id=None,
                        at="2026-12-07T18:00:00-05:00", verify_raw='{"verdicts": []}')  # fmt: skip
    assert {r["reason"] for r in unset["refused"]} == {"no_structure_settings"} and unset[
        "structures"
    ] is None


def test_a_members_name_fits_and_keeps_its_strategy():
    assert scout._member_name("a" * 40, "broken_wing") == "a" * 28 + "-broken-wing"
    assert scout.NAME.fullmatch(scout._member_name("a" * 40, "broken_wing"))
    assert scout._member_name("dip-buyer", "vertical") == "dip-buyer-vertical"


def test_the_cli_admits_a_family_from_its_structures_and_lists_it_once_later(tmp_home, tmp_path, capsys):
    (tmp_path / "inputs.json").write_text(json.dumps(_inputs()), encoding="utf-8")
    _cli(capsys, "scout-brief", "--inputs", str(tmp_path / "inputs.json"), "--stamp", "2612071800")
    raw = _raw([_shares("dip-buyer")])
    structures = _structures(**{"dip-buyer": [_member("vertical"), _member("butterfly")]})
    files = {"raw": raw, "checks": json.dumps(_member_checks(structures)), "known": '{"shas": []}',
             "structures": json.dumps(structures)}  # fmt: skip
    for name, text in files.items():
        (tmp_path / f"{name}.json").write_text(text, encoding="utf-8")
    common = ["--stamp", "2612071800", "--raw", str(tmp_path / "raw.json"), "--checks",
              str(tmp_path / "checks.json"), "--structures", str(tmp_path / "structures.json")]  # fmt: skip
    code, asked = _cli(capsys, "scout-verify", *common)
    assert code == 0 and [c["name"] for c in asked["request"]["candidates"]] == ["dip-buyer"]
    (tmp_path / "verify.txt").write_text(_passing(asked["request"]), encoding="utf-8")
    code, out = _cli(capsys, "scout-admit", *common, "--known", str(tmp_path / "known.json"),
                     "--verify-raw", str(tmp_path / "verify.txt"))  # fmt: skip
    assert code == 0 and [c["name"] for c in out["candidates"]] == [
        "dip-buyer-vertical",
        "dip-buyer-butterfly",
    ]
    (tmp_path / "inputs2.json").write_text(json.dumps(_inputs()), encoding="utf-8")
    _cli(capsys, "scout-brief", "--inputs", str(tmp_path / "inputs2.json"), "--stamp", "2612071900")
    later = json.loads(
        (tmp_home / "data" / "advisor" / "scout" / "scout-2612071900.brief.json").read_text("utf-8")
    )
    assert later["tried"]["earlier"] == [{"name": "dip-buyer", "title": "dip-buyer title"}]


def test_a_member_never_takes_a_name_the_reply_holds_and_a_problem_is_kept():
    """A spread literally named `dip-buyer-vertical` keeps its name and its check; the member that would
    take it is refused `duplicate_name` and never checked. A structure the module could not build is
    kept beside the members it did."""
    raw = _raw([_cand("dip-buyer-vertical"), _shares("dip-buyer")])
    structures = _structures(**{"dip-buyer": [_member("vertical"), _member("butterfly")]})
    structures["families"]["dip-buyer"]["problems"] = ["iron_fly: no settings in advisor.structures"]
    assert [m["name"] for m in scout.members(raw, structures)] == ["dip-buyer-butterfly"]
    checks = {**_member_checks(structures), **_checks(raw)}
    batch = _admit_shares(raw, structures, checks=checks)
    assert [c["name"] for c in batch["candidates"]] == ["dip-buyer-vertical", "dip-buyer-butterfly"]
    assert batch["candidates"][0]["instrument"] == "spread"
    assert [(r["name"], r["reason"], r.get("problems")) for r in batch["refused"]] == [
        ("dip-buyer", "structure_problems", ["iron_fly: no settings in advisor.structures"]),
        ("dip-buyer-vertical", "duplicate_name", None),
    ]  # fmt: skip
