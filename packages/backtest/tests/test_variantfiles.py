"""The advisor's variant results (#1548): reads that never serve trades or automations, Declare and the
one held-out test, and their place in the run's shared held-out count. Synthetic data only."""

from __future__ import annotations

import json

from test_variantgrid import _run, world  # noqa: F401  (the fixture)

from cherrypick.backtest import declared, heldout, paths, variantfiles

RID = "variants-fly-2611291200"


def _replayed(world):  # noqa: F811
    tmp, own, _seen = world
    assert _run(tmp)[0] == 0
    return own / f"{RID}.json"


def _survives(path, vid="v2", testable=True):
    """Mark one row a testable survivor, as a replay with a real gain would leave it."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    for row in doc["rows"]:
        if row["id"] == vid:
            row["survives"] = True
            row["held_out"]["testable"] = testable
    path.write_text(json.dumps(doc), encoding="utf-8")


def test_a_read_serves_rows_and_words_and_never_trades_or_automations(world):  # noqa: F811
    _replayed(world)
    listed = variantfiles.batches("fly")
    assert [b["name"] for b in listed["batches"]] == [RID]
    brief = listed["batches"][0]
    assert brief["tried"] == 3 and brief["family"] == 0 and brief["refused"] == 1
    assert brief["model_id"] == "claude-test" and "rows" not in brief
    full = variantfiles.batch_result("fly", RID)
    assert {r["id"] for r in full["rows"]} == {"v1", "v2", "v3"}
    take_forty = next(r for r in full["rows"] if r["id"] == "v2")
    assert take_forty["name"] == "take-forty" and take_forty["diff"] == {"exit": {"profit_target_pct": 40}}
    assert take_forty["change_words"] == "exit: profit_target_pct 40", (
        "the module words the change; the page prints it"
    )
    assert full["refused"] == [
        {"id": "v4", "name": "grid-stop", "diff": {"exit": {"stop_credit_multiple": 3.0}},
         "hypothesis": "a looser stop", "change_words": "exit: stop_credit_multiple 3.0",
         "reason": "the same as the grid's stop_credit_multiple=3"},
    ]  # fmt: skip
    text = json.dumps(full)
    assert "trades" not in full and '"session"' not in text, "no trade rows"
    assert "variants" not in full and all("arm" not in r for r in full["rows"] + full["refused"]), (
        "no automation"
    )


def test_declare_only_a_testable_survivor_and_test_it_once(world):  # noqa: F811
    path = _replayed(world)
    assert (
        variantfiles.declare("fly", RID, "v2")["error"]
        == "only a variant that survived every check can be declared"
    )
    _survives(path, testable=False)
    untestable = "the held-out part cannot detect this variant's effect: not testable on our history"
    assert variantfiles.declare("fly", RID, "v2")["error"] == untestable
    _survives(path)
    got = variantfiles.declare("fly", RID, "v2")
    assert got["ok"], got
    row = got["row"]
    assert row["setup"] == "fly" and row["side"] == "variant" and row["mechanism"] is None
    assert row["advisor_variant"]["variant"] == "v2" and row["advisor_variant"]["model_id"] == "claude-test"
    assert row["advisor_variant"]["proposed"] == "bank the decay early", (
        "the model's words, never the mechanism"
    )
    repeat = variantfiles.declare("fly", RID, "v2")
    assert repeat["error"] == "this variant is declared already" and repeat["row"] == row
    first = variantfiles.holdout("fly", RID, "v2", {})
    assert first["ok"] and first["uses"] == 1 and first["run_uses"] == 1
    assert first["verdict"] in ("passed", "failed", "no_verdict")
    assert variantfiles.holdout("fly", RID, "v2", {})["error"] == "this variant has had its one held-out test"
    assert (
        variantfiles.holdout("fly", RID, "v1", {})["error"] == "declare the variant before its held-out test"
    )


def test_a_variant_test_spends_the_runs_shared_held_out_part(world):  # noqa: F811
    path = _replayed(world)
    _survives(path)
    variantfiles.declare("fly", RID, "v2")
    variantfiles.holdout("fly", RID, "v2", {})
    run = json.loads(path.read_text(encoding="utf-8"))["run"]
    assert heldout.count(run)["by_tool"] == {"ideas": 0, "grid": 0, "variants": 1}
    read = variantfiles.batch_result("fly", RID)
    assert read["held_out_used"] == 1 and read["held_out_used_here"] == 1
    assert next(r for r in read["rows"] if r["id"] == "v2")["held_out_read"]["use"] == 1


def test_a_declared_variant_is_listed_with_its_test(world):  # noqa: F811
    path = _replayed(world)
    _survives(path)
    variantfiles.declare("fly", RID, "v2")
    items = declared.declared("fly")["items"]
    assert [(i["source_kind"], i["item"]) for i in items] == [("variant", "v2")]
    assert items[0]["held_out"] is None
    variantfiles.holdout("fly", RID, "v2", {})
    assert declared.declared("fly")["items"][0]["held_out"]["use"] == 1


def test_a_licensed_result_is_not_tested_while_the_licence_allows_no_new_work(world, monkeypatch):  # noqa: F811
    path = _replayed(world)
    _survives(path)
    variantfiles.declare("fly", RID, "v2")
    doc = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**doc, "licensed": True}), encoding="utf-8")
    from cherrypick.backtest import licensing

    monkeypatch.setattr(licensing, "status", lambda _s: {"active": False})
    got = variantfiles.holdout("fly", RID, "v2", {})
    assert got["error"] == "the licence does not allow new work on this licensed result"


def test_one_folder_for_both_reads_once_and_counts_as_licensed(tmp_path, monkeypatch):
    shared = tmp_path / "both"
    shared.mkdir()
    monkeypatch.setattr(paths, "automations_dir", lambda licensed: shared)
    assert paths.automations_dirs() == [(True, shared)]
    own, lic = tmp_path / "own", tmp_path / "lic"
    own.mkdir()
    lic.mkdir()
    monkeypatch.setattr(paths, "automations_dir", lambda licensed: lic if licensed else own)
    assert paths.automations_dirs() == [(False, own), (True, lic)]


def test_a_result_whose_rows_and_variants_disagree_is_refused_not_a_crash(world):  # noqa: F811
    path = _replayed(world)
    _survives(path)
    doc = json.loads(path.read_text(encoding="utf-8"))
    del doc["variants"]["v2"]
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert variantfiles.declare("fly", RID, "v2") == {"ok": False, "error": "no variant 'v2' in this result"}
