"""The advisor's variants, judged by the grid's rules (#1548): the batch check, the variant's automation,
duplicates, neighbors, the running count, and the replay script, on synthetic data only.

`fixtures/advisor_variants/` is one inputs document, a reply, and the brief and batch the advisor made
from them; `packages/advisor/tests/test_variants.py` holds that the advisor still makes the same two, so
the shapes the two packages exchange cannot drift apart unseen."""

from __future__ import annotations

import ast
import copy
import importlib.util
import io
import json
import random
import sys
import types
import zlib
from contextlib import redirect_stdout
from datetime import date, timedelta
from pathlib import Path

import pytest
from cherrypick.core import jsonio

from cherrypick.backtest import exitgrid, ideasearch, paths
from cherrypick.backtest import variantgrid as vg

FIX = Path(__file__).resolve().parent / "fixtures" / "advisor_variants"
SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def _fixture(name: str):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


INPUTS, BRIEF, BATCH = _fixture("inputs.json"), _fixture("brief.json"), _fixture("batch.json")
STORED = INPUTS["arm"]
RUN = INPUTS["run"]
SPLIT = INPUTS["split"]


def _ok(brief=BRIEF, batch=BATCH, stored=STORED, replayed=frozenset(), split=SPLIT):
    return vg.problems(brief, batch, stored, automation="fly", run=RUN, split=split, replayed=set(replayed))


def _resealed(doc):
    return {**doc, "sha256": vg.sealed(doc)}


# --------------------------------------------------------------------------- the batch check
def test_the_shared_batch_is_accepted_for_its_run():
    assert _ok() == []


def test_an_edited_brief_or_batch_is_refused_and_a_resealed_brief_breaks_the_link():
    brief = copy.deepcopy(BRIEF)
    brief["arm"]["exit"]["stop_credit_multiple"] = 9.0
    assert "the brief was changed after it was sealed" in _ok(brief=brief)
    assert "the batch was not made from this brief" in _ok(brief=_resealed(brief))
    batch = copy.deepcopy(BATCH)
    batch["proposals"][0]["arm"]["entry"]["at"] = "11:00"
    assert "the batch was changed after it was sealed" in _ok(batch=batch)


def _constant(tree, name):
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"no {name} in the advisor's variants")


ADVISOR = Path(__file__).resolve().parents[2] / "advisor" / "src" / "cherrypick" / "advisor" / "variants.py"


def test_the_batch_rules_are_the_advisors_own():
    tree = ast.parse(ADVISOR.read_text(encoding="utf-8"))
    assert vg.PATCHABLE == _constant(tree, "PATCHABLE")
    assert vg.BATCH_SIZE == _constant(tree, "BATCH_SIZE")


def test_a_sealed_batch_of_the_wrong_shape_is_refused():
    wider = _resealed({**BRIEF, "patchable": [*BRIEF["patchable"], "size"]})
    linked = _resealed({**BATCH, "brief_sha256": jsonio.canonical_sha256(wider)})
    assert "the brief's patchable keys are not the advisor's" in _ok(brief=wider, batch=linked)
    many = _resealed({**BATCH, "proposals": [{**BATCH["proposals"][0], "id": f"v{i}"} for i in range(6)]})
    assert "the batch must hold at most 5 proposals" in _ok(batch=many)
    twice = _resealed({**BATCH, "proposals": [BATCH["proposals"][0], BATCH["proposals"][0]]})
    assert "each proposal needs its own id" in _ok(batch=twice)
    empty = _resealed({**BATCH, "proposals": [], "error": "no readable reply"})
    assert "the batch holds no proposals" in _ok(batch=empty)
    shadow = _resealed({**BATCH, "proposals": [{**BATCH["proposals"][0], "id": "v1-"}]})
    assert "each proposal needs its own id" in _ok(batch=shadow)
    armless = _resealed({**BATCH, "proposals": [{"id": "v1"}]})
    assert "each proposal needs the automation it makes" in _ok(batch=armless)


def test_a_proposal_that_cannot_be_read_is_refused_and_the_rest_go_on():
    broken = vg.arm_of(STORED, BRIEF["patchable"], {**STORED, "gates": ["not a gate"]})
    batch = {"proposals": [{"id": "v1", "name": "a", "arm": broken}, BATCH["proposals"][0] | {"id": "v2"}]}
    got = vg.admit(BRIEF, batch, STORED, "fly", [], read_legs=lambda a: a["legs"], check=lambda a: None)
    assert got["refused"]["v1"]["reason"] == "the automation it makes cannot be read (AttributeError)"
    assert set(got["variants"]) == {"v2"}


def test_a_neighbor_that_is_another_variant_reads_its_replay():
    later = vg.arm_of(STORED, BRIEF["patchable"], vg._set(STORED, ("entry", "at"), "10:30"))
    latest = vg.arm_of(STORED, BRIEF["patchable"], vg._set(STORED, ("entry", "at"), "10:45"))
    batch = {"proposals": [{"id": "v1", "name": "a", "arm": later}, {"id": "v2", "name": "b", "arm": latest}]}
    got = vg.admit(BRIEF, batch, STORED, "fly", [], read_legs=lambda a: a["legs"], check=lambda a: None)
    assert got["leaves"]["v1"]["sides"] == {"-": "10:15", "+": "10:45"}
    assert got["names"]["v1+"] == "fly~v2" and got["names"]["v2-"] == "fly~v1", "the same automation, once"
    assert set(got["chosen"]) == {"fly", "fly~v1", "fly~v1-", "fly~v2", "fly~v2+"}


def test_a_batch_for_another_split_or_run_state_is_refused():
    assert any("split" in p for p in _ok(split="2025-09-01"))
    moved = {**STORED, "exit": {"close_before_expiry_min": 30}}
    assert "the brief's exit is not the run's" in _ok(stored=moved)
    hidden = {**STORED, "skip_events": {"labels": ["CPI"], "through_expiry": False}}
    assert "the brief hid the run's skip_events" in _ok(stored=hidden)
    assert "this batch has been replayed on this run already" in _ok(replayed={BATCH["sha256"]})


def test_a_variant_keeps_the_runs_size_caps_and_budget_whatever_the_proposal_says():
    proposal = {**BATCH["proposals"][0]["arm"], "size": {"contracts": 9}, "budget": None}
    arm = vg.arm_of(STORED, BRIEF["patchable"], proposal)
    assert arm["size"] == STORED["size"] and arm["budget"] == STORED["budget"]
    assert arm["entry"]["at"] == "10:30" and arm["group"] == "g"


def test_two_copies_under_other_names_compare_equal_and_a_change_does_not():
    copy_ = exitgrid._own(STORED, "fly~v9", "fly")
    assert vg.fingerprint(copy_, "fly~v9") == vg.fingerprint(STORED, "fly")
    other = {**STORED, "exit": {"close_before_expiry_min": 30}}
    assert vg.fingerprint(other, "fly") != vg.fingerprint(STORED, "fly")


# --------------------------------------------------------------------------- neighbors
def _with(path, value):
    return vg._set(STORED, path, value)


def test_a_changed_time_number_or_new_key_gets_a_step_either_side():
    later = vg.neighbors(STORED, _with(("entry", "at"), "10:30"))
    assert {s: n["value"] for s, n in later.items()} == {"-": "10:15", "+": "10:45"}
    target = vg.neighbors(STORED, {**STORED, "exit": {**STORED["exit"], "profit_target_pct": 40}})
    assert {s: n["value"] for s, n in target.items()} == {"-": 30, "+": 50}
    assert target["+"]["arm"]["exit"]["profit_target_pct"] == 50
    stop = vg.neighbors(STORED, _with(("exit", "stop_credit_multiple"), 2.5))
    assert {s: n["value"] for s, n in stop.items()} == {"-": 1.875, "+": 3.125}


def test_a_step_landing_on_the_base_is_the_base_itself():
    one = vg.neighbors(STORED, _with(("legs", 0, "strike", "points"), 1))
    assert {s: n["value"] for s, n in one.items()} == {"+": 2}


def test_a_variant_changing_two_things_or_a_word_has_no_neighbours():
    two = _with(("legs", 2, "strike", "points"), -30)
    two = vg._set(two, ("legs", 3, "strike", "points"), 30)
    assert vg.neighbors(STORED, two) == {}
    assert vg.neighbors(STORED, _with(("legs", 0, "strike", "match"), "above")) == {}


# --------------------------------------------------------------------------- scoring
def _sessions(n=240):
    d, out = date(2025, 1, 2), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _trades(sessions, nets):
    return [
        {"session": s, "net": {"verdict": v}, "fees": 2.0, "slippage": {"verdict": 3.0}}
        for s, v in zip(sessions, nets, strict=True)
    ]


def _world():
    sessions = _sessions()
    rng = random.Random(7)
    base_nets = [rng.gauss(0, 100) for _ in sessions]

    def shifted(key, gain, share):
        r = random.Random(zlib.crc32(key.encode()))
        return _trades(
            sessions, [b + (gain + r.gauss(0, 10) if r.random() < share else 0.0) for b in base_nets]
        )

    return sessions, _trades(sessions, base_nets), shifted


def _leaf(base, value, lo, hi):
    return {"path": ["exit", "profit_target_pct"], "base": base, "value": value, "sides": {"-": lo, "+": hi}}


def test_a_variant_that_is_a_lone_peak_among_its_own_neighbors_fails_the_plateau():
    sessions, base, shifted = _world()
    settings = {
        "v1": shifted("v1", 25.0, 0.6),
        "v1-": shifted("v1-", -25.0, 0.6),
        "v1+": shifted("v1+", -25.0, 0.6),
    }
    menu = {"v1": {"axis": vg.AXIS, "words": "take-forty"}}
    leaves = {"v1": _leaf(None, 40, 30, 50)}
    split = ideasearch.split_date(sessions[0], sessions[-1])
    lone = vg.search(base, settings, menu, leaves, sessions, split, earlier={}, draws=200)
    row = lone["rows"][0]
    assert row["plateau"]["verdict"] == "lone_peak" and row["gates"]["plateau"] is False
    assert lone["tried"] == 1, "neighbors are robustness checks, never candidates"
    settings.update({"v1-": shifted("v1-", 20.0, 0.6), "v1+": shifted("v1+", 22.0, 0.6)})
    flat = vg.search(base, settings, menu, leaves, sessions, split, earlier={}, draws=200)
    assert flat["rows"][0]["plateau"]["verdict"] == "plateau"


def test_every_variant_already_tried_on_the_run_is_in_the_count():
    sessions, base, shifted = _world()
    split = ideasearch.split_date(sessions[0], sessions[-1])
    design = [s for s in sessions if s < split]
    settings = {"v1": shifted("v1", 3.0, 0.5)}
    menu = {"v1": {"axis": vg.AXIS, "words": "good"}}
    alone = vg.search(base, settings, menu, {}, sessions, split, earlier={}, draws=300)
    family = {
        f"variants-fly-2611010000/v{j}": exitgrid.changes(base, shifted(f"n{j}", 0.0, 0.4), design)
        for j in range(30)
    }
    family["variants-fly-2611010000/v99"] = exitgrid.changes(base, shifted("big", 40.0, 0.7), design)
    crowded = vg.search(base, settings, menu, {}, sessions, split, earlier=family, draws=300)
    assert alone["tried"] == 1 and alone["family"] == 0
    assert crowded["tried"] == 32 and crowded["family"] == 31
    assert [r["id"] for r in crowded["rows"]] == ["v1"], "rows are this batch's only"
    assert crowded["rows"][0]["p_menu"] > alone["rows"][0]["p_menu"]


def test_the_grid_scores_as_before_without_a_family_and_refuses_a_shared_id():
    sessions, base, shifted = _world()
    split = ideasearch.split_date(sessions[0], sessions[-1])
    menu = {"v1": {"axis": vg.AXIS, "words": "x"}}
    out = exitgrid.score(
        base,
        {"v1": shifted("v1", 5.0, 0.5)},
        menu,
        sessions,
        split,
        plateau_of=lambda k, m: {"verdict": "no_neighbours", "rows": []},
        rules_doc={},
        draws=50,
    )
    assert "family" not in out
    with pytest.raises(ValueError):
        exitgrid.score(
            base,
            {},
            menu,
            sessions,
            split,
            plateau_of=lambda k, m: {},
            rules_doc={},
            family={"v1": {}},
            draws=10,
        )


# --------------------------------------------------------------------------- the script
def _load(name):
    sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


vr = _load("variant_replay")
eg = vr.eg


@pytest.fixture
def world(tmp_path, monkeypatch):
    own = tmp_path / "own"
    own.mkdir()
    (tmp_path / "licensed").mkdir(exist_ok=True)
    monkeypatch.setattr(paths, "automations_dir", lambda licensed: tmp_path / "licensed" if licensed else own)
    sessions = _sessions()
    run_trades = [{"arm": "fly", "session": s, "net": {"verdict": 1.0}} for s in sessions]
    doc = {"name": RUN, "symbol": "SPX", "source": "x", "sessions": [sessions[0], sessions[-1]],
           "arms": {"fly": STORED}, "trades": run_trades, "generated_at": "2026-11-16T17:30:00"}  # fmt: skip
    (own / f"{RUN}.json").write_text(json.dumps(doc), encoding="utf-8")
    (tmp_path / "brief.json").write_text(json.dumps(BRIEF), encoding="utf-8")
    (tmp_path / "batch.json").write_text(json.dumps(BATCH), encoding="utf-8")

    h = types.SimpleNamespace(sessions=sessions)
    seen = {"arms": set()}

    def prepare(chosen, symbol, start, end, named, s, *, min_density, rep=None):
        seen["prepare"] = list(chosen)
        seen["rep"] = rep is not None
        return type("Src", (), {"name": "x", "licensed": False})(), Path("x"), h, {}, {}

    def run(chosen, history, days, *, book, **_kw):
        seen["arms"] |= set(chosen)
        for name in chosen:
            r = random.Random(zlib.crc32(f"{name}{days[0]}".encode()))
            book.trades.append(
                {"arm": name, "session": days[0], "net": {"verdict": 1.0 if name == "fly" else r.gauss(1, 5)}}
            )
        return book

    monkeypatch.setattr(eg.ab, "prepare", prepare)
    monkeypatch.setattr(eg.ab.driver, "run", run)
    monkeypatch.setattr(vr.settings, "load", lambda _p: {})
    monkeypatch.setattr(eg.licensing, "status", lambda _s: {"active": True})
    monkeypatch.setattr(eg.ens_config, "load_config", lambda: {})
    monkeypatch.setattr(eg.events, "load_calendar", lambda path=None: None)
    return tmp_path, own, seen


def _run(tmp, out="variants-fly-2611291200", batch="batch.json"):
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = vr.main(
            [
                "run",
                "--name",
                "fly",
                "--run",
                RUN,
                "--split",
                SPLIT,
                "--brief",
                str(tmp / "brief.json"),
                "--batch",
                str(tmp / batch),
                "--out",
                out,
                "--draws",
                "50",
            ]
        )
    return code, json.loads(buf.getvalue())


def test_the_replay_runs_each_admitted_variant_and_its_neighbors_and_refuses_a_grid_setting(world):
    tmp, own, seen = world
    code, said = _run(tmp)
    assert code == 0, said
    out = json.loads((own / "variants-fly-2611291200.json").read_text(encoding="utf-8"))
    assert seen["prepare"] == ["fly"], "the run's own store, chosen by its base only"
    assert seen["rep"], "the load reports into the replay's own progress file"
    assert set(out["variants"]) == {"v1", "v2", "v3"}
    assert out["refused"]["v4"]["reason"] == "the same as the grid's stop_credit_multiple=3"
    assert out["neighbors"]["v1"]["sides"] == {"-": "10:15", "+": "10:45"}
    assert out["neighbors"]["v2"]["sides"] == {"-": 30, "+": 50}
    assert "v3" not in out["neighbors"], "wider wings change two numbers"
    assert {"fly~v1-", "fly~v1+", "fly~v2-", "fly~v2+", "fly~v3"} <= seen["arms"]
    assert out["variants"]["v3"]["arm"]["legs"][2] == {
        "name": "long_put", "right": "P", "side": 1,
        "strike": {"rule": "from_leg", "leg": "short_put", "points": -30, "match": "nearest"},
    }, "a reply's written legs are replayed in the engine's spelling"  # fmt: skip
    assert out["variants"]["v1"]["arm"]["size"] == STORED["size"]
    assert out["tried"] == 3 and out["family"] == 0 and out["base_matches_run"] is True
    assert out["base_mismatch"] is None
    assert out["batch"]["sha256"] == BATCH["sha256"]
    assert {"base", "v1", "v1-", "v1+", "v2", "v2-", "v2+", "v3"} == set(out["trades"])


def test_a_batch_is_replayed_once_and_a_later_batch_counts_the_earlier(world):
    tmp, own, _seen = world
    assert _run(tmp)[0] == 0
    code, said = _run(tmp, out="variants-fly-2611291300")
    assert code == 1 and said["error"] == "this batch has been replayed on this run already"
    later = copy.deepcopy(BATCH)
    p = copy.deepcopy(later["proposals"][1])
    p["arm"]["exit"]["profit_target_pct"] = 60
    p["id"] = "v1"
    later["proposals"] = [p, copy.deepcopy(later["proposals"][1])]
    (tmp / "later.json").write_text(json.dumps(_resealed(later)), encoding="utf-8")
    code, said = _run(tmp, out="variants-fly-2611291300", batch="later.json")
    assert code == 0, said
    out = json.loads((own / "variants-fly-2611291300.json").read_text(encoding="utf-8"))
    assert out["refused"]["v2"]["reason"] == "the same as variants-fly-2611291200's v2"
    assert out["family"] == 3 and out["tried"] == 4


def test_a_variant_needing_another_kind_of_history_than_the_run_read_is_refused(world):
    tmp, own, seen = world
    later = copy.deepcopy(BATCH)
    later["proposals"] = [copy.deepcopy(later["proposals"][0])]
    later["proposals"][0]["arm"]["expiry"] = {"kind": "dte", "days": 1}
    (tmp / "later.json").write_text(json.dumps(_resealed(later)), encoding="utf-8")
    code, said = _run(tmp, batch="later.json")
    assert code == 0, said
    out = json.loads((own / "variants-fly-2611291200.json").read_text(encoding="utf-8"))
    assert out["refused"]["v1"]["reason"] == "it needs another kind of history than the run read"
    assert out["variants"] == {} and out["tried"] == 0 and "fly~v1" not in seen["arms"]


def test_a_result_is_never_replaced(world):
    tmp, own, seen = world
    (own / "variants-fly-2611291200.json").write_text("{}", encoding="utf-8")
    code, said = _run(tmp)
    assert code == 1 and said["error"] == "variants-fly-2611291200 exists already: a result is never replaced"
    assert "prepare" not in seen


def test_an_edited_batch_replays_nothing(world):
    tmp, own, seen = world
    batch = copy.deepcopy(BATCH)
    batch["proposals"][0]["arm"]["size"] = {"contracts": 5}
    (tmp / "edited.json").write_text(json.dumps(batch), encoding="utf-8")
    code, said = _run(tmp, batch="edited.json")
    assert code == 1 and said["error"] == "the batch was changed after it was sealed"
    assert "prepare" not in seen and not list(own.glob("variants-*.json"))


def test_the_inputs_have_the_shape_the_advisor_reads(world):
    tmp, _own, _seen = world
    assert _run(tmp)[0] == 0
    buf = io.StringIO()
    with redirect_stdout(buf):
        assert vr.main(["inputs", "--name", "fly", "--run", RUN]) == 0
    got = json.loads(buf.getvalue())
    assert set(got) == set(INPUTS)
    assert got["arm"] == STORED and got["split"] == SPLIT and got["run"] == RUN
    assert set(got["schema"]["fields"]) == {"name", "symbol", "size", "limits", *BRIEF["patchable"]}
    for part in ("grid", "ideas"):
        assert {frozenset(r) for r in got["covered"][part]} == {frozenset(INPUTS["covered"][part][0])}
    rows = [r for b in got["earlier"] for r in b["variants"]]
    assert {frozenset(r) for r in rows} == {frozenset({"name", "diff", "hypothesis", "verdict"})}
    assert {r["name"]: r["verdict"] for r in rows}["grid-stop"] == "refused"
    text = json.dumps(got)
    assert '"net"' not in text and '"trades"' not in text, "no figure from any run"


def test_the_result_hashes_what_the_advisor_sealed():
    assert jsonio.canonical_sha256(BRIEF) == BATCH["brief_sha256"]
    assert vg.sealed(BATCH) == BATCH["sha256"] and vg.sealed(BRIEF) == BRIEF["sha256"]


def test_a_change_is_worded_as_the_merge_patch_applies_it():
    assert vg.change_words({"exit": {"profit_target_pct": 40}}) == "exit: profit_target_pct 40"
    assert vg.change_words({"entry": {"at": "10:30"}, "legs": [{}, {}, {}, {}]}) == (
        'entry: at "10:30"; legs: 4 legs, replaced whole'
    )
    assert vg.change_words({"far_expiry": None, "exit": {"close_at_dte": None}}) == (
        "far_expiry: removed; exit: close_at_dte removed"
    )
    assert vg.change_words({"weekdays": [1, 3]}) == "weekdays: 2 items, replaced whole"
    assert vg.change_words(None) == "no change recorded"
    assert vg.change_words({"exit": {}}) == "exit: no change", "never a dangling label"


def test_a_variant_replay_resumes_under_its_own_job_and_code_and_leaves_nothing_saved(world, monkeypatch):
    from cherrypick.backtest import replayresume

    tmp, _own, _seen = world
    monkeypatch.setattr(replayresume, "EVERY_S", 0.0)
    monkeypatch.setattr(replayresume, "code_pin", lambda trees: "pinned:" + ",".join(trees))
    keyed, real = [], eg.ab.replay_resumed

    def spy(job, code, *a, **kw):
        keyed.append((job, code))
        book, rs = real(job, code, *a, **kw)
        assert rs.path is not None and rs.path.name.startswith("variant_replay-run-")
        assert rs.path.is_file(), "the book was saved as the replay went"
        return book, rs

    monkeypatch.setattr(eg.ab, "replay_resumed", spy)
    code, _ = _run(tmp)
    assert code == 0
    assert keyed == [("variant_replay-run", vr.REPLAY_CODE)]
    assert "packages/backtest/scripts/variant_replay.py" in vr.REPLAY_CODE
    assert set(eg.REPLAY_CODE) < set(vr.REPLAY_CODE), "the grid's code and this script's"
    assert not list(replayresume.pending_dir().glob("*.pkl")), "the result is written, so the state goes"
