"""Declare writes its register row (#1772): an idea, a setting, a variant or a library point declared
from its result becomes one register row, numbered, with a card, the mechanism the person typed, and a
back-pointer to its result in place of a plan section and a chain."""

from __future__ import annotations

import json

import pytest

from cherrypick.orchestrator import declarerow as dr
from cherrypick.orchestrator import gridqueue as gq
from cherrypick.orchestrator import hypotheses as hy
from cherrypick.orchestrator import ideaqueue as iq
from cherrypick.orchestrator import libraryqueue as lq
from cherrypick.orchestrator import studyautoqueue as saq
from cherrypick.orchestrator import studycard as sc
from cherrypick.orchestrator import variantqueue as vq

MECHANISM = "Dealers hedge into the close, so the late drift is paid for by their flow."
LIB = "library-2612011200-c1"
TOOLS = {
    "ideas": (iq, {"name": "mine", "id": "ideas-mine-2611181000", "idea": "vix:above:3"}, "idea"),
    "grid": (gq, {"name": "mine", "id": "grid-mine-2611181000", "setting": "width=x1.5"}, "setting"),
    "variants": (vq, {"name": "mine", "id": "variants-mine-2611291400", "variant": "v2"}, "variant"),
    "library": (lq, {"id": LIB, "point": "base"}, "point"),
}


class _Backtest:
    def __init__(self, reply):
        self.calls, self.reply = [], reply

    def __call__(self, argv):
        self.calls.append(argv)
        return self.reply


def _rows() -> list[dict]:
    path = hy.register_path()
    return json.loads(path.read_text(encoding="utf-8"))["hypotheses"] if path.exists() else []


def _declare(tool, drafted, *, reply=None, mechanism=MECHANISM, draft_mechanism=None):
    mod, req, item_key = TOOLS[tool]
    draft = drafted(tool, req["id"], req[item_key], mechanism=draft_mechanism)
    bt = _Backtest(reply if reply is not None else {"ok": True, "row": draft})
    return mod.declare({}, {**req, **({"mechanism": mechanism} if mechanism else {})}, backtest=bt), bt, draft


@pytest.mark.parametrize("tool", ["ideas", "grid", "variants"])
def test_a_builder_declare_writes_one_whole_register_row(tool, drafted, register_rows):
    register_rows([{"id": 130, "study": "item130", "status": "declared"}])
    out, _bt, draft = _declare(tool, drafted)
    assert out["ok"] and out["item"] == 131 and out["study"] == "item131"
    (row,) = [r for r in _rows() if r["id"] == 131]
    assert row["mechanism"] == MECHANISM and row["status"] == "declared" and row["outcome"] is None
    assert hy.card_problems(row["card"]) == []
    assert {k: v for k, v in row.items() if k in draft and k not in ("id", "study", "mechanism")} == {
        k: v for k, v in draft.items() if k not in ("id", "study", "mechanism")
    }
    assert hy.check({"hypotheses": [row]}) == [], "the row it writes is one the register's check passes"


@pytest.mark.parametrize("tool", ["ideas", "grid", "variants"])
def test_a_builder_declare_without_a_mechanism_asks_the_backtest_nothing(tool, drafted):
    out, bt, _ = _declare(tool, drafted, mechanism=None)
    assert out["ok"] is False and "mechanism" in out["error"] and bt.calls == []
    out, bt, _ = _declare(tool, drafted, mechanism="It drifts 0.5 a day")
    assert out["ok"] is False and "no figure" in out["error"] and bt.calls == []
    assert _rows() == []


def test_the_library_takes_the_scouts_mechanism_unless_one_is_typed(drafted):
    out, _bt, _ = _declare("library", drafted, mechanism=None, draft_mechanism="The scout's reason.")
    assert out["ok"] and _rows()[0]["mechanism"] == "The scout's reason."


def test_a_library_point_its_gate_refuses_writes_no_row(drafted):
    why = "a signal entry is declared only once it beats a random entry time (it reads no)"
    out, _bt, _ = _declare("library", drafted, reply={"ok": False, "error": why})
    assert out == {"ok": False, "error": why, "code": "invalid"} and _rows() == []


def test_a_draft_with_a_figure_in_its_own_words_still_makes_a_whole_card(drafted):
    mod, req, _ = TOOLS["ideas"]
    draft = drafted("ideas", req["id"], "vix:between:18.5:20", mechanism=None)
    draft["title"] = "mine: vix between 18.5 and 20"
    out = mod.declare({}, {**req, "mechanism": MECHANISM}, backtest=_Backtest({"ok": True, "row": draft}))
    assert out["ok"] and hy.check({"hypotheses": _rows()}) == []


def test_a_register_write_that_failed_is_made_on_the_next_declare_and_never_twice(drafted, monkeypatch):
    mod, req, _ = TOOLS["ideas"]
    draft = drafted("ideas", req["id"], req["idea"])
    real = hy.add_declared

    def broken(*a, **kw):
        raise OSError("disk full")

    monkeypatch.setattr(hy, "add_declared", broken)
    first = mod.declare({}, {**req, "mechanism": MECHANISM}, backtest=_Backtest({"ok": True, "row": draft}))
    assert first["ok"] is False and "not yet in the register" in first["error"] and _rows() == []
    monkeypatch.setattr(hy, "add_declared", real)
    # The backtest refuses a second Declare of the item, handing back the draft it stored.
    again = _Backtest({"ok": False, "error": "this idea is declared already", "row": draft})
    second = mod.declare({}, {**req, "mechanism": MECHANISM}, backtest=again)
    assert second["ok"] and second["item"] == 1 and len(_rows()) == 1
    assert "error" not in second, "a write that worked carries no refusal's words"
    third = mod.declare({}, {**req, "mechanism": MECHANISM}, backtest=again)
    assert third == {"ok": False, "error": "this idea is declared already (item 1)", "code": "invalid"}
    assert len(_rows()) == 1


def test_the_register_refuses_an_item_it_holds_even_when_asked_directly(drafted):
    draft = drafted("grid", "grid-mine-2611181000", "width=x1.5")
    kw = {"mechanism": MECHANISM, "card": dr.card("settings_grid"), "retest_note": dr.RETEST_NOTE}
    hy.add_declared(draft, **kw)
    with pytest.raises(hy.Refused, match="item 1 already"):
        hy.add_declared(draft, **kw)


def test_an_id_a_plan_section_took_is_never_given(drafted, register_rows, monkeypatch):
    """Shown to fail: with the plan unread, the row takes 41, which plan section 41 holds."""
    register_rows([{"id": 40, "study": "item40", "status": "declared"}])
    monkeypatch.setattr(hy, "plans_md", lambda: "### 41. A study on a branch\n")
    out, _bt, _ = _declare("variants", drafted)
    assert out["item"] == 42


def test_the_check_takes_a_back_pointer_in_place_of_a_plan_section_and_a_chain(drafted):
    row = {
        **drafted("ideas", "ideas-mine-2611181000", "vix:above:3", mechanism=MECHANISM),
        "id": 140,
        "study": "item140",
        "card": dr.card("idea_search"),
    }
    assert hy.check({"hypotheses": [row]}) == []
    bad = {**row, "idea_search": {"result": "C:/elsewhere/ideas.json", "idea": "vix:above:3"}}
    assert any("idea_search.result" in p for p in hy.check({"hypotheses": [bad]}))
    unpointed = {k: v for k, v in row.items() if k != "idea_search"}
    problems = hy.check({"hypotheses": [unpointed]})
    assert any("pointer" in p for p in problems) and any("study chain" in p for p in problems)


def test_the_board_names_where_its_held_out_test_is_run(drafted):
    row = {**drafted("grid", "grid-mine-2611181000", "width=x1.5"), "id": 140, "study": "item140"}
    out = sc.waiting_on(row, [], has_script=True)
    assert out == {"on": "you", "line": "Declared from the settings grid: run its one held-out test there."}
    lib = {**drafted("library", LIB, "base"), "id": 141, "study": "item141"}
    assert sc.waiting_on(lib, [], has_script=True)["on"] == "code"


def test_no_yearly_retest_is_asked_and_the_auto_queue_leaves_it_alone(drafted):
    out, _bt, _ = _declare("ideas", drafted)
    reg = {"hypotheses": _rows()}
    plan = hy.retest_plan(reg, 2027)
    assert plan["declined"] == [out["study"]] and plan["needs_recipe"] == []
    assert saq._due({**reg["hypotheses"][0], "id": 200}, set()) is False


def test_a_read_carries_the_item_number_of_each_declared_item(drafted):
    out, _bt, _ = _declare("grid", drafted)
    read = gq.grid(
        {}, {"name": "mine", "id": "grid-mine-2611181000"}, backtest=_Backtest({"ok": True, "rows": []})
    )
    assert read["items"] == {"width=x1.5": out["item"]}
    _declare("library", drafted, draft_mechanism="The scout's reason.")
    board = lq.results(
        {}, {}, backtest=_Backtest({"ok": True, "results": [{"name": LIB}, {"name": "library-x"}]})
    )
    assert [r["items"] for r in board["results"]] == [{"base": out["item"] + 1}, {}]


@pytest.mark.parametrize("tool", ["ideas", "library"])
def test_a_mechanism_over_its_limit_asks_the_backtest_nothing(tool, drafted):
    out, bt, _ = _declare(tool, drafted, mechanism="why " * 101)
    assert out["ok"] is False and "at most 400 characters" in out["error"] and bt.calls == []


def test_each_item_and_each_result_gets_its_own_row(drafted):
    mod, req, _ = TOOLS["grid"]
    other = "grid-mine-2611190900"
    for rid, setting in ((req["id"], "width=x1.5"), (req["id"], "width=x2"), (other, "width=x1.5")):
        draft = drafted("grid", rid, setting)
        ask = {**req, "id": rid, "setting": setting, "mechanism": MECHANISM}
        assert mod.declare({}, ask, backtest=_Backtest({"ok": True, "row": draft}))["ok"]
    # The same result and item under another tool is not the grid's item either.
    idea = drafted("ideas", req["id"], "width=x1.5")
    assert hy.add_declared(idea, mechanism=MECHANISM, card=dr.card("idea_search"), retest_note=dr.RETEST_NOTE)
    assert [r["id"] for r in _rows()] == [1, 2, 3, 4]
    assert dr.numbered("settings_grid") == {
        req["id"]: {"width=x1.5": 1, "width=x2": 2},
        other: {"width=x1.5": 3},
    }


def test_the_register_refuses_a_row_with_no_mechanism_or_one_its_check_refuses(drafted):
    kw = {"card": dr.card("library"), "retest_note": dr.RETEST_NOTE}
    with pytest.raises(hy.Refused, match="mechanism"):
        hy.add_declared(drafted("library", LIB, "base"), mechanism="  ", **kw)
    bad = drafted("library", LIB, "base")
    bad["library"]["result"] = "C:/elsewhere/library.json"
    with pytest.raises(hy.Refused, match="library.result"):
        hy.add_declared(bad, mechanism=MECHANISM, **kw)
    assert _rows() == []


def test_a_typed_mechanism_wins_over_the_scouts_and_is_kept_on_one_line(drafted):
    out, _bt, _ = _declare(
        "library", drafted, mechanism="Puts  are\ndear here.", draft_mechanism="The scout's."
    )
    assert out["ok"] and _rows()[0]["mechanism"] == "Puts are dear here."


def test_a_declare_waits_for_another_writing_the_register_and_never_writes_past_it(drafted, monkeypatch):
    from cherrypick.orchestrator import util

    monkeypatch.setattr(hy, "LOCK_WAIT_S", 0.0)
    lock = hy.research_dir() / "hypotheses.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    assert util.acquire_pid_lock(lock), "this process holds it, as another Declare would"
    draft = drafted("ideas", "ideas-mine-2611181000", "vix:above:3")
    kw = {"mechanism": MECHANISM, "card": dr.card("idea_search"), "retest_note": dr.RETEST_NOTE}
    with pytest.raises(hy.Refused, match="another Declare"):
        hy.add_declared(draft, **kw)
    assert _rows() == []
    util.release_pid_lock(lock)
    assert hy.add_declared(draft, **kw)["id"] == 1 and not lock.exists()
