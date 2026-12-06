"""A study's card (#1765): why it exists and what its result would change, in plain words, beside the
declaration. A new study declares its card in its `register-row` block; an older row's is written on
this machine. What was done about a result is recorded on this machine only."""

from __future__ import annotations

import json

import pytest

from cherrypick.orchestrator import hypotheses as hy
from cherrypick.orchestrator import verdictstore as vs

BLOCK = {
    "title": "A new study",
    "measure": "m",
    "expected": "e",
    "sample": "s",
    "rule": "r",
    "mechanism": "why",
    "setup": "x",
    "side": "y",
    "structure": "z",
    "window": "w",
}


def _plan(*sections: str) -> str:
    return "# Plan\n\n## The hypotheses\n\n" + "\n".join(sections) + "\n## Process\n\nText.\n"


def _section(n: int, title: str, block: dict) -> str:
    return f"### {n}. {title}\n\nDeclared.\n\n```register-row\n{json.dumps(block, indent=2)}\n```\n\n"


CARD = {
    "purpose": "Find out whether the rule pays.",
    "hypothesis": "It pays after costs.",
    "hope": "A clear answer either way.",
    "if_pass": "The arm is offered for paper.",
    "if_fail": "The idea is dropped.",
}
NEW = hy.CARD_FROM


def _held(rid: int, **more) -> dict:
    return {**BLOCK, "id": rid, "study": f"item{rid}", "status": "declared", "outcome": None, **more}


def test_a_new_study_declares_its_whole_card():
    rows, problems = hy.plan_rows(_plan(_section(NEW, "With a card", {**BLOCK, "card": CARD})))
    assert problems == [] and rows[0]["card"] == CARD
    for lacking in (BLOCK, {**BLOCK, "card": {**CARD, "if_fail": " "}}, {**BLOCK, "card": "words"}):
        rows, problems = hy.plan_rows(_plan(_section(NEW, "Card missing", lacking)))
        assert rows == [] and len(problems) == 1 and "card" in problems[0]


def test_a_study_declared_before_the_card_needs_none_in_its_block():
    rows, problems = hy.plan_rows(_plan(_section(NEW - 1, "Older", BLOCK)))
    assert problems == [] and len(rows) == 1


def test_a_card_an_older_study_does_carry_is_held_to_the_same_rule(tmp_path):
    half = {**CARD, "if_pass": ""}
    rows, problems = hy.plan_rows(_plan(_section(NEW - 1, "Older", {**BLOCK, "card": half})))
    assert rows == [] and "if_pass" in problems[0]
    assert any("if_pass" in p for p in hy.check({"hypotheses": [_held(5, card=half)]}, root=tmp_path))


@pytest.mark.parametrize(
    "bad, word",
    [
        ({**CARD, "why": "x"}, "why"),
        ({**CARD, "hope": "a 0.42 edge"}, "figure"),
        ({**CARD, "if_pass": "worth $300"}, "figure"),
        ({**CARD, "purpose": 3}, "purpose"),
    ],
)
def test_a_card_is_its_five_fields_in_words(bad, word):
    assert any(word in p for p in hy.card_problems(bad))
    rows, problems = hy.plan_rows(_plan(_section(NEW, "Bad card", {**BLOCK, "card": bad})))
    assert rows == [] and any(word in p for p in problems)


def test_what_was_done_is_never_declared():
    acted = {"state": "done", "link": "https://example.test/pr/1"}
    rows, problems = hy.plan_rows(_plan(_section(NEW, "Acted", {**BLOCK, "card": CARD, "acted": acted})))
    assert rows == [] and "acted" in problems[0] and "recorded on the machine" in problems[0]


def test_check_wants_a_card_on_a_new_row_and_lists_the_older_rows_without_one(tmp_path):
    reg = {"hypotheses": [_held(NEW), _held(NEW + 1, card=CARD), _held(5), _held(6, card=CARD)]}
    problems = hy.check(reg, root=tmp_path)
    assert [p for p in problems if "card" in p] == [
        f"row {NEW}: a study states its card: {', '.join(hy.CARD)}"
    ]
    assert hy.card_missing(reg) == [5]


def test_an_older_rows_card_is_written_here_and_a_verdict_leaves_it_be(register_rows):
    register_rows([_held(7)])
    assert hy.set_card("item7", {k: f"  {v} " for k, v in CARD.items()})["card"] == CARD
    vs.record("item7", "failed", "the bar was not met", "{home}/data/research/item7/r.json", by="hand")
    row = hy.load()["hypotheses"][0]
    assert row["card"] == CARD and row["status"] == "failed"
    # Writing a card over a recorded row leaves the verdict as it was.
    hy.set_card("item7", {**CARD, "hope": "Something else."})
    row = hy.load()["hypotheses"][0]
    assert (
        row["card"]["hope"] == "Something else."
        and row["status"] == "failed"
        and row["recorded_by"] == "hand"
    )


def test_a_card_is_refused_whole(register_rows):
    register_rows([_held(7), _held(NEW, card=CARD)])
    for study, card, word in [
        ("item7", {**CARD, "if_fail": ""}, "if_fail"),
        ("item7", {**CARD, "hope": "a 1.5 ratio"}, "figure"),
        ("item9", CARD, "no register row"),
        (f"item{NEW}", {**CARD, "hope": "Other."}, "declaration"),
    ]:
        with pytest.raises(hy.Refused, match=word):
            hy.set_card(study, card)
    assert "card" not in hy.load()["hypotheses"][0]


def test_what_was_done_is_recorded_with_its_link_and_can_be_taken_back(register_rows):
    register_rows([_held(7, status="passed", outcome="it paid")])
    row = hy.act("item7", "proposed", link="https://example.test/issues/2", at="2026-12-05T10:00:00-05:00")
    assert row["acted"] == {
        "state": "proposed",
        "link": "https://example.test/issues/2",
        "at": "2026-12-05T10:00:00-05:00",
    }
    assert (
        json.loads(hy.register_path().read_text(encoding="utf-8"))["hypotheses"][0]["acted"] == row["acted"]
    )
    assert "acted" not in hy.act("item7", "none")
    for state, link, word in [
        ("maybe", "x", "state"),
        ("done", None, "link"),
        ("done", " ", "link"),
        ("proposed", None, "link"),
        ("declined", None, "link or a note"),
    ]:
        with pytest.raises(hy.Refused, match=word):
            hy.act("item7", state, link=link)
    assert hy.act("item7", "declined", note="not worth the risk")["acted"]["note"] == "not worth the risk"
    with pytest.raises(hy.Refused, match="figure"):
        hy.act("item7", "declined", note="only $40 a trade")


def test_the_scaffolds_block_carries_an_empty_card():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("study_new", hy.repo_root() / "tools" / "study_new.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    block = mod.register_block([Path("a.py"), Path("t.py")])
    row = json.loads(block.split("\n", 1)[1].rsplit("\n```", 1)[0])
    assert row["card"] == dict.fromkeys(hy.CARD, "")


def test_the_study_card_verb_writes_reads_and_refuses(register_rows, capsys):
    from types import SimpleNamespace

    from cherrypick import cli

    def run(**kw):
        args = SimpleNamespace(
            **{"study": "item7", "card": None, "acted": None, "link": None, "note": None, **kw}
        )
        try:
            cli.cmd_study_card(args)
            code = 0
        except SystemExit as exc:
            code = exc.code
        return code, json.loads(capsys.readouterr().out)

    register_rows([_held(7, title="A rule", status="failed", outcome="no")])
    assert run() == (0, {"ok": True, "study": "item7", "title": "A rule", "card": None, "acted": None})
    code, out = run(card=json.dumps(CARD), acted="declined", note="no arm to change")
    assert code == 0 and out["card"] == CARD and out["acted"]["state"] == "declined"
    code, out = run(card="{oops")
    assert code == 2 and not out["ok"]
    code, out = run(acted="done")
    assert code == 1 and "link" in out["error"]
    assert run(study=None)[0] == 2
    # A card sent with an action that is refused is not written either.
    code, out = run(card=json.dumps({**CARD, "hope": "Changed."}), acted="proposed")
    assert code == 1 and run()[1]["card"] == CARD
    code, out = run(acted="done", link="https://example.test/pr/3")
    assert code == 0 and out["acted"]["link"] == "https://example.test/pr/3"


def test_the_parser_takes_the_verb_and_its_flags():
    from cherrypick import cli

    args = cli.build_parser().parse_args(
        ["study-card", "--study", "item7", "--card", "{}", "--acted", "done", "--link", "x", "--note", "n"]
    )
    assert (args.command, args.study, args.card, args.acted, args.link, args.note) == (
        "study-card",
        "item7",
        "{}",
        "done",
        "x",
        "n",
    )


def test_nothing_is_done_about_a_result_that_is_not_in(register_rows):
    register_rows([_held(7), _held(8, status="no_verdict", outcome="too few")])
    with pytest.raises(hy.Refused, match="no result yet"):
        hy.act("item7", "done", link="https://example.test/pr/4")
    assert hy.act("item8", "declined", note="not enough to act on")["acted"]["state"] == "declined"
    assert "acted" not in hy.act("item7", "none")


def test_a_declared_card_follows_its_declaration(tmp_path, monkeypatch, register_rows):
    older = {**CARD, "purpose": "Written here."}
    register_rows([_held(7, card=older), _held(NEW, card=CARD, status="passed", outcome="it paid")])
    plan = tmp_path / "plan.md"
    fixed = {**CARD, "hope": "A corrected sentence."}
    plan.write_text(
        _plan(_section(7, "Older", {**BLOCK, "card": CARD}), _section(NEW, "New", {**BLOCK, "card": fixed})),
        encoding="utf-8",
    )
    monkeypatch.setattr(hy, "plan_path", lambda: plan)
    rows = hy.load()["hypotheses"]
    # The correction to a declared card arrives with its PR; the verdict beside it is not touched,
    # and an older row's card stays the one written on this machine.
    assert rows[1]["card"] == fixed and rows[1]["status"] == "passed" and rows[1]["outcome"] == "it paid"
    assert rows[0]["card"] == older
    assert json.loads(hy.register_path().read_text(encoding="utf-8"))["hypotheses"][1]["card"] == fixed
    stamp = hy.register_path().stat().st_mtime_ns
    hy.load()
    assert hy.register_path().stat().st_mtime_ns == stamp  # nothing to change, nothing written
