"""The library screen (#1729): the candidate from its sealed batch, the design-only window, the
library-wide trial ledger, the provisional pass, Declare, and the driver on synthetic data only."""

from __future__ import annotations

import ast
import copy
import importlib.util
import io
import json
import os
import statistics
import subprocess
import sys
import types
from collections import Counter
from contextlib import redirect_stdout
from datetime import date, timedelta
from pathlib import Path

import pytest
from cherrypick.core import automationkey

from cherrypick.backtest import ideafiles, library, paths, placebo, purge, summaries

ROOT = Path(__file__).resolve().parents[3]
ADVISOR_SCOUT = ROOT / "packages" / "advisor" / "src" / "cherrypick" / "advisor" / "scout.py"
SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
STAMP = "2612041800"
FIRST, LAST = "2025-01-02", "2025-12-31"
SPLIT = "2025-09-01"


def _load(name):
    sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ls = _load("library_screen")
eg = ls.exit_grid
TRADE = automationkey.spec(ls.ens_config.load_arms({})["put-spread-1300"])


def _batch(**over):
    cand = {
        "id": "c1", "name": "put-spread", "title": "Afternoon put spread", "mechanism": "puts are dear",
        "sources": [{"url": "https://example.org/p", "title": "P", "passage": "sell at 13:00"}],
        "automation": {**TRADE, "enabled": False}, "trade_sha256": automationkey.spec_sha(TRADE),
    }  # fmt: skip
    doc = {"kind": library.KIND_BATCH, "candidates": [cand], "refused": [], **over}
    doc["sha256"] = library.sealed(doc)
    return doc


def _days(first=FIRST, last=LAST):
    d, out = date.fromisoformat(first), []
    while d.isoformat() <= last:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


# --------------------------------------------------------------------------- the pure rules
def test_the_batch_kind_is_the_advisors_own():
    tree = ast.parse(ADVISOR_SCOUT.read_text(encoding="utf-8"))
    value = next(
        n.value.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Assign) and any(getattr(t, "id", None) == "KIND_BATCH" for t in n.targets)
    )
    assert library.KIND_BATCH == value


def test_a_candidate_comes_only_from_its_sealed_batch_as_admitted():
    assert library.candidate(_batch(), "c1")["name"] == "put-spread"
    with pytest.raises(library.Refused, match="not a scout batch"):
        library.candidate({**_batch(), "kind": "advisor-variants-batch"}, "c1")
    edited = _batch()
    edited["candidates"][0]["mechanism"] = "something else"
    with pytest.raises(library.Refused, match="changed after it was sealed"):
        library.candidate(edited, "c1")
    with pytest.raises(library.Refused, match="no candidate 'c2'"):
        library.candidate(_batch(), "c2")
    swapped = _batch()
    swapped["candidates"][0]["automation"]["symbol"] = "XSP"
    swapped["sha256"] = library.sealed(swapped)
    with pytest.raises(library.Refused, match="no longer hashes"):
        library.candidate(swapped, "c1")


def test_the_design_part_ends_the_day_before_the_split():
    w = library.window(FIRST, LAST)
    assert w["split"] > w["design_last"] and date.fromisoformat(w["split"]) - date.fromisoformat(
        w["design_last"]
    ) == timedelta(days=1)
    assert library.design_only(["2025-08-29", w["split"], "2025-12-01"], w["split"]) == ["2025-08-29"]
    with pytest.raises(library.Refused, match="too short"):
        library.window(FIRST, FIRST)
    with pytest.raises(library.Refused, match="YYYY-MM-DD"):
        library.window("2024-1-2", LAST)


def test_a_library_name_is_no_other_tools_and_its_folder_is_its_own():
    name = library.result_name(STAMP, "c1")
    assert name == f"library-{STAMP}-c1"
    assert not name.startswith(("builder-", "ideas-", "grid-", "variants-"))
    assert paths.library_dir(False) != paths.automations_dir(False)
    assert paths.library_dir(True) != paths.automations_dir(True)
    with pytest.raises(library.Refused):
        library.result_name("26120418", "c1")
    with pytest.raises(library.Refused):
        library.result_name(STAMP, "../x")


def test_the_ledger_counts_each_trade_once_per_window_across_the_library():
    w, other = library.window(FIRST, LAST), library.window("2023-01-03", "2024-12-31")
    assert library.count() == 0
    assert library.record(STAMP, "c1", {"base": "a", "x=1": "b"}, w) == 2
    assert library.record(STAMP, "c1", {"base": "a", "x=1": "b"}, w) == 0, "the same plan again adds nothing"
    assert library.record("2612051800", "c3", {"base": "b", "x=1": "c"}, w) == 1, "a trade tried already"
    assert library.record("2612051800", "c3", {"base": "b"}, other) == 1, "another window is another look"
    assert library.count() == 4


def test_the_ledger_survives_a_purge_of_derived_results():
    assert not library.ledger_path().is_relative_to(paths.results_dir())
    assert not paths.library_plans_dir().is_relative_to(paths.results_dir())


def _trades(n, net, session0="2025-01-02", fees=1.0):
    days = _days(session0)[:n]
    return [{"session": d, "net": {"verdict": net}, "fees": fees, "slippage": {"verdict": 0.0}} for d in days]


def test_the_provisional_pass_needs_trades_sessions_and_a_net_that_survives_stress():
    assert library.read(_trades(40, 5.0), SPLIT)["passes"]
    assert not library.read(_trades(10, 5.0), SPLIT)["passes"], "too few trades"
    assert not library.read(_trades(40, -1.0), SPLIT)["passes"]
    assert not library.read(_trades(40, 0.4, fees=1.0), SPLIT)["passes"], "gone at 1.5x costs"
    late = _trades(40, 5.0, session0=SPLIT)
    assert library.read(late, SPLIT)["trades"] == 0, "a held-out trade is never read"


@pytest.fixture(autouse=True)
def no_offered_windows(monkeypatch):
    """No test reads this machine's stores for a longer window: each that wants one offers its own."""
    monkeypatch.setattr(ls, "offered", lambda arm, licence=None: [])


# --------------------------------------------------------------------------- the driver
@pytest.fixture
def world(tmp_path, monkeypatch):
    seen = {"days": []}
    h = types.SimpleNamespace(sessions=_days())

    def prepare(chosen, symbol, start, end, named, s, *, min_density, rep=None):
        seen["load"] = (start, end)
        return type("Src", (), {"name": "x", "licensed": False})(), Path("x"), h, {}, {}

    def run(chosen, history, days, *, book, **_kw):
        seen["days"] += list(days)
        for name in chosen:
            book.trades.append({"arm": name, "session": days[0], "net": {"verdict": 3.0}, "fees": 1.0,
                                "slippage": {"verdict": 0.0}, "entry_minute": 600})  # fmt: skip
        return book

    monkeypatch.setattr(eg.ab, "prepare", prepare)
    monkeypatch.setattr(eg.ab.driver, "run", run)
    monkeypatch.setattr(ls.settings, "load", lambda _p: {})
    monkeypatch.setattr(eg.ens_config, "load_config", lambda: {})
    monkeypatch.setattr(eg.events, "load_calendar", lambda path=None: None)
    monkeypatch.setattr(
        eg.ab, "queue_add", lambda *a, **k: seen.setdefault("queued", []).append((a, k)) or {"id": 9}
    )
    batch = tmp_path / f"scout-{STAMP}.json"
    batch.write_text(json.dumps(_batch()), encoding="utf-8")
    return batch, seen


def _main(*argv):
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = ls.main(list(argv))
    return code, json.loads(buf.getvalue().strip().splitlines()[-1])


def _plan(batch):
    return _main("plan", "--batch", str(batch), "--candidate", "c1", "--from", FIRST, "--to", LAST)


def test_a_plan_counts_the_candidate_and_every_setting_of_its_grid(world):
    """Shown to fail: dropping a grid setting from `library.trials` leaves the count one short."""
    batch, _ = world
    code, out = _plan(batch)
    assert code == 0, out
    plan = json.loads(Path(out["plan"]).read_text(encoding="utf-8"))
    assert set(plan["points"]) == {library.BASE, *plan["grid"]} and len(plan["grid"]) >= 10
    assert out["added"] == len(plan["points"]) == library.count()
    assert plan["candidate"]["sources"] and plan["candidate"]["mechanism"] == "puts are dear"
    assert plan["window"]["split"] == library.window(FIRST, LAST)["split"]
    assert plan["points"][library.BASE] == automationkey.spec_sha(TRADE), "the scout's own hash"
    code, again = _plan(batch)
    assert code == 1 and "write-once" in again["error"] and library.count() == len(plan["points"])


def test_an_edited_batch_plans_nothing_and_counts_nothing(world):
    batch, _ = world
    doc = json.loads(batch.read_text(encoding="utf-8"))
    doc["candidates"][0]["title"] = "renamed"
    batch.write_text(json.dumps(doc), encoding="utf-8")
    code, out = _plan(batch)
    assert code == 1 and "sealed" in out["error"] and library.count() == 0


def test_a_held_out_session_never_reaches_a_library_result(world):
    """Shown to fail: loading or replaying to the window's last day instead of `design_last`."""
    batch, seen = world
    _, planned = _plan(batch)
    code, out = _main("run", "--plan", planned["plan"])
    assert code == 0, out
    split = library.window(FIRST, LAST)["split"]
    assert seen["load"][1] < split and seen["days"] and max(seen["days"]) < split
    result = json.loads(Path(out["path"]).read_text(encoding="utf-8"))
    assert result["kind"] == library.KIND_RESULT and result["replayed"]["last"] < split
    assert all(t["session"] < split for trades in result["trades"].values() for t in trades)
    assert {r["id"] for r in result["rows"]} == set(json.loads(Path(planned["plan"]).read_text())["points"])
    assert result["library_trials"] == library.count()
    code, again = _main("run", "--plan", planned["plan"])
    assert code == 1 and "write-once" in again["error"]


def _edit_plan(planned, change, *, reseal):
    path = Path(planned["plan"])
    plan = json.loads(path.read_text(encoding="utf-8"))
    change(plan)
    if reseal:
        plan["sha256"] = library.sealed(plan)
    path.write_text(json.dumps(plan), encoding="utf-8")


def test_an_edited_plan_replays_nothing(world):
    batch, seen = world
    _, planned = _plan(batch)
    _edit_plan(
        planned, lambda p: p["points"].pop(next(k for k in p["points"] if k != library.BASE)), reseal=False
    )
    code, out = _main("run", "--plan", planned["plan"])
    assert code == 1 and "changed after it was written" in out["error"] and not seen["days"]


def test_a_later_split_is_refused_even_in_a_resealed_plan(world):
    """Shown to fail: dropping the window check in `the_plan` replays sessions the split held out."""
    batch, seen = world
    _, planned = _plan(batch)

    def later(p):
        p["window"].update(split="2025-12-01", design_last="2025-11-30")

    _edit_plan(planned, later, reseal=True)
    code, out = _main("run", "--plan", planned["plan"])
    assert code == 1 and "split is not the one its window fixes" in out["error"] and not seen["days"]


def test_a_grid_whose_points_changed_is_refused(world):
    batch, seen = world
    _, planned = _plan(batch)
    _edit_plan(
        planned, lambda p: p["points"].pop(next(k for k in p["points"] if k != library.BASE)), reseal=True
    )
    code, out = _main("run", "--plan", planned["plan"])
    assert code == 1 and "plan the candidate again" in out["error"] and not seen["days"]


def _result(passes=True):
    w = library.window(FIRST, LAST)
    row = {"id": library.BASE, "words": "as published", "trade_sha256": "abc", "passes": passes}
    cand = _batch()["candidates"][0]
    return {
        "name": library.result_name(STAMP, "c1"), "kind": library.KIND_RESULT, "batch": "{home}/b.json",
        "candidate": {k: cand[k] for k in ls.CANDIDATE_KEYS}, "window": w, "rows": [row],
        "library_trials": 14, "declared": [],
    }  # fmt: skip


def _fixed_time_plan():
    """A sealed plan for the fixed-time candidate `_result` reads: its entry waits on no signal."""
    plan = {"name": library.result_name(STAMP, "c1"), "kind": library.KIND_PLAN, "arm": TRADE}
    plan["sha256"] = library.sealed(plan)
    library.plan_file(plan["name"]).parent.mkdir(parents=True, exist_ok=True)
    library.plan_file(plan["name"]).write_text(json.dumps(plan), encoding="utf-8")


def test_declare_drafts_a_passing_points_row_with_its_sources_mechanism_and_split_once():
    path = paths.library_dir(False) / f"{library.result_name(STAMP, 'c1')}.json"
    path.parent.mkdir(parents=True)
    _fixed_time_plan()
    path.write_text(json.dumps(_result()), encoding="utf-8")
    out = library.declare(library.result_name(STAMP, "c1"), library.BASE, now="2026-12-05T10:00:00-05:00")
    assert out["ok"], out
    row = out["row"]
    assert row["sources"][0]["url"] == "https://example.org/p" and row["mechanism"] == "puts are dear"
    assert row["library"]["split"] == library.window(FIRST, LAST)["split"] and row["status"] == "declared"
    assert row["library"]["result"] == ideafiles.home_path(path)
    again = library.declare(library.result_name(STAMP, "c1"), library.BASE, now="x")
    assert not again["ok"] and "declared already" in again["error"]
    assert again["row"] == row, "the stored draft comes back, for a register write that failed"
    assert len(json.loads(path.read_text(encoding="utf-8"))["declared"]) == 1
    listed = library.results()
    assert listed["results"][0]["declared"] == [library.BASE] and "trades" not in listed["results"][0]


def test_a_point_that_did_not_pass_is_not_declared():
    path = paths.library_dir(False) / f"{library.result_name(STAMP, 'c1')}.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(_result(passes=False)), encoding="utf-8")
    out = library.declare(library.result_name(STAMP, "c1"), library.BASE, now="x")
    assert not out["ok"] and "passed" in out["error"]
    assert copy.deepcopy(json.loads(path.read_text(encoding="utf-8")))["declared"] == []


def test_a_plan_the_ledger_could_not_count_is_never_written(world, monkeypatch):
    """Shown to fail: writing the plan before `library.record`."""
    batch, _ = world

    def locked(*_a, **_k):
        raise RuntimeError("ledger locked")

    monkeypatch.setattr(ls.library, "record", locked)
    with pytest.raises(RuntimeError):
        _plan(batch)
    assert (
        not list(paths.library_plans_dir().glob("*.plan.json"))
        if paths.library_plans_dir().exists()
        else True
    )


# --------------------------------------------------------------------------- screen: the queue's verb
def test_screen_plans_on_the_suggested_window_then_replays(world, monkeypatch):
    batch, seen = world
    monkeypatch.setattr(ls, "suggested", lambda cand: (FIRST, LAST, "own"))
    code, out = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0 and out["planned"] is True, out
    plan = json.loads(ls.plan_path(STAMP, "c1").read_text(encoding="utf-8"))
    assert plan["source"] == "own" and plan["window"] == library.window(FIRST, LAST)
    assert seen["days"] and max(seen["days"]) < plan["window"]["split"]
    assert "placebo" not in out and "queued" not in seen, "a fixed-time candidate queues no placebo"


def test_a_retried_screen_replays_its_own_plan_and_counts_nothing_twice(world, monkeypatch):
    batch, _ = world
    monkeypatch.setattr(ls, "suggested", lambda cand: (FIRST, LAST, None))
    real = ls.run_plan

    def crash(path):
        raise ls.exit_grid.Stop("the store went away", 2)

    monkeypatch.setattr(ls, "run_plan", crash)
    code, out = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 2 and "went away" in out["error"]
    counted = library.count()
    assert counted > 0, "the plan was counted before the replay"
    monkeypatch.setattr(ls, "run_plan", real)
    monkeypatch.setattr(ls, "suggested", lambda cand: pytest.fail("a retry asks for no new window"))
    code, out = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0 and out["planned"] is False and library.count() == counted


def test_a_candidate_our_data_does_not_cover_is_refused_and_never_counted(world, monkeypatch):
    batch, seen = world
    from cherrypick.automations import drafts

    def uncovered(config, name, automation, today, licence=None):
        assert name == "scout-put-spread"
        sug = {"window": [FIRST, LAST], "possible": False, "needs": [{"field": "intraday", "covered": False}]}
        return {"ok": True, "problems": [], "view": {"suggestion": sug}}

    monkeypatch.setattr(drafts, "draft", uncovered)
    code, out = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 1 and "does not cover" in out["error"] and "intraday" in out["error"]
    assert library.count() == 0 and not seen["days"]


def test_the_suggested_window_and_store_are_the_modules(monkeypatch):
    from cherrypick.automations import drafts

    def covered(config, name, automation, today, licence=None):
        assert config == {}, "shipped defaults only, as the plan loads the arm"
        needs = [{"field": "vix", "covered": True, "source": "cboe"},
                 {"field": "chain", "covered": True, "source": "vendor-0dte"}]  # fmt: skip
        return {"ok": True, "problems": [], "view": {"suggestion": {"window": [FIRST, LAST], "possible": True,
                                                                    "needs": needs}}}  # fmt: skip

    monkeypatch.setattr(drafts, "draft", covered)
    assert ls.suggested(_batch()["candidates"][0]) == (FIRST, LAST, "vendor-0dte", library.SUGGESTED)


def test_chains_covered_by_different_stores_are_refused(monkeypatch):
    from cherrypick.automations import drafts

    def split_stores(config, name, automation, today, licence=None):
        needs = [{"field": "chain", "covered": True, "source": "own"},
                 {"field": "chain", "covered": True, "source": "vendor-0dte"}]  # fmt: skip
        sug = {"window": [FIRST, LAST], "possible": True, "needs": needs}
        return {"ok": True, "problems": [], "view": {"suggestion": sug}}

    monkeypatch.setattr(drafts, "draft", split_stores)
    with pytest.raises(ls.exit_grid.Stop, match="different stores"):
        ls.suggested(_batch()["candidates"][0])


# --------------------------------------------------------------------------- coverage and its fixes
NEAREST = {"source": "own-intraday", "first": "2026-10-01", "last": "2026-12-07", "why": "recording began"}
MONTHLY = {"source": "vendor-mid", "first": "2020-01-02", "through": "2026-12-07"}


def _uncovered(need, full_set=True):
    chain = {"field": "chain", "expiry": "all", "cadence": "1m", "covered": False, **need}
    needs = [{"field": "spot", "covered": True, "source": "dolt"}, chain]
    return {"window": [FIRST, LAST], "possible": False, "full_set": full_set, "needs": needs}


@pytest.mark.parametrize(
    "kind, need, full_set",
    [
        ("add_to_full_set", {}, False),
        ("nearest_store", {"nearest": NEAREST}, True),
        ("monthly_candidate", {"monthly": MONTHLY}, True),
        ("no_store", {"why": "none of our stores holds its expiries at 1m"}, True),
        ("none_known", {}, True),
    ],
)
def test_each_uncovered_need_lists_its_fixes_from_the_suggestions_shape(kind, need, full_set):
    got = library.fixes(_uncovered(need, full_set), "aapl")
    assert [n["field"] for n in got] == ["chain"], "a covered need lists nothing"
    assert [f["kind"] for f in got[0]["fixes"]] == [kind]
    fix = got[0]["fixes"][0]
    if kind == "add_to_full_set":
        assert fix["symbol"] == "AAPL" and fix["spends_vendor"] is True
    if kind == "nearest_store":
        assert {k: fix[k] for k in NEAREST} == NEAREST
    if kind == "monthly_candidate":
        assert fix["source"] == MONTHLY["source"] and "different candidate" in fix["why"]
    if kind == "no_store":
        assert fix["why"] == need["why"]


def test_a_monthly_fix_from_a_licensed_store_says_so():
    licensed = library.fixes(_uncovered({"monthly": {**MONTHLY, "licensed": True}}, True), "SPY")
    assert licensed[0]["fixes"][0]["licensed"] is True
    own = library.fixes(_uncovered({"monthly": MONTHLY}, True), "SPY")
    assert "licensed" not in own[0]["fixes"][0]


def test_fixes_are_keyed_on_shape_never_on_the_fields_name():
    sug = _uncovered({"nearest": NEAREST}, full_set=False)
    sug["needs"][1]["field"] = "a-field-added-later"
    got = library.fixes(sug, "META")
    assert [f["kind"] for f in got[0]["fixes"]] == ["add_to_full_set", "nearest_store"]
    assert got[0]["nearest"] == NEAREST, "the need is carried as the suggestion gave it"


def _drafting(monkeypatch, sug=None, problems=()):
    from cherrypick.automations import drafts

    monkeypatch.setattr(drafts, "draft", lambda config, name, automation, today, licence=None: {
        "ok": True, "problems": list(problems), "view": {"suggestion": sug}})  # fmt: skip


def test_coverage_answers_not_covered_with_its_needs_and_fixes_and_writes_nothing(world, monkeypatch):
    batch, seen = world
    _drafting(monkeypatch, _uncovered({"nearest": NEAREST}, full_set=False))
    code, out = _main("coverage", "--batch", str(batch), "--candidate", "c1")
    assert code == 0, out
    c1 = out["candidates"]["c1"]
    assert c1["state"] == ls.NOT_COVERED and c1["title"] == "Afternoon put spread"
    assert c1["symbol"] == "SPX" and c1["full_set"] is False and c1["window"] == [FIRST, LAST]
    assert [f["kind"] for f in c1["needs"][0]["fixes"]] == ["add_to_full_set", "nearest_store"]
    assert c1["why"].startswith(ls.NOT_COVERED_WORDS)
    assert library.count() == 0 and not ls.plan_path(STAMP, "c1").exists() and not seen["days"]


def test_coverage_answers_each_state(world, monkeypatch):
    batch, _ = world
    covered = {"window": [FIRST, LAST], "possible": True,
               "needs": [{"field": "chain", "covered": True, "source": "vendor-0dte"}]}  # fmt: skip
    _drafting(monkeypatch, covered)
    code, out = _main("coverage", "--batch", str(batch), "--candidate", "c1", "--candidate", "c9")
    assert out["candidates"]["c1"] == {"state": ls.COVERED, "window": [FIRST, LAST], "source": "vendor-0dte",
                                       "title": "Afternoon put spread"}  # fmt: skip
    assert out["candidates"]["c9"]["state"] == ls.REFUSED and "no candidate" in out["candidates"]["c9"]["why"]
    _drafting(monkeypatch, covered, problems=["no such entry"])
    _, out = _main("coverage", "--batch", str(batch), "--candidate", "c1")
    assert (
        out["candidates"]["c1"]["state"] == ls.REFUSED and "no such entry" in out["candidates"]["c1"]["why"]
    )
    _drafting(monkeypatch, covered)
    assert _plan(batch)[0] == 0
    counted = library.count()
    _, out = _main("coverage", "--batch", str(batch), "--candidate", "c1")
    assert out["candidates"]["c1"]["state"] == ls.PLANNED and library.count() == counted
    assert _main("screen", "--batch", str(batch), "--candidate", "c1")[0] == 0
    _, out = _main("coverage", "--batch", str(batch), "--candidate", "c1")
    assert out["candidates"]["c1"]["state"] == ls.SCREENED


@pytest.mark.parametrize("allowed", [True, False])
def test_coverage_asks_about_the_licence_once_for_all_its_candidates(world, monkeypatch, allowed):
    """Shown to fail when each candidate asked for itself: every ask starts a process, and they were most
    of the time the Not covered list took (#2243). The next answer asks again."""
    from cherrypick.automations import licence, paper_loop

    batch, _ = world
    doc = json.loads(batch.read_text(encoding="utf-8"))
    doc["candidates"] = [{**doc["candidates"][0], "id": cid} for cid in ("c1", "c2", "c3")]
    doc["sha256"] = library.sealed({k: v for k, v in doc.items() if k != "sha256"})
    batch.write_text(json.dumps(doc), encoding="utf-8")
    asked, heard = [], []
    monkeypatch.setattr(licence, "allows_new_work", lambda: asked.append(1) or allowed)

    def suggestions(arms, today, *, licence=None):
        heard.append(licence())
        covered = {"window": [FIRST, LAST], "possible": True, "needs": []}
        return {name: covered if len(heard) == 3 else _uncovered({}) for name in arms}

    monkeypatch.setattr(paper_loop, "backtest_suggestions", suggestions)
    # A covered candidate asks a second time, for its long window: the same answer serves it.
    monkeypatch.setattr(ls, "offered", lambda arm, licence=None: heard.append(licence()) or [])
    cids = ["c1", "c2", "c3"]
    out = ls.coverage(batch, cids)
    assert [out["candidates"][c]["state"] for c in cids] == [ls.NOT_COVERED, ls.NOT_COVERED, ls.COVERED]
    assert heard == [allowed] * 4 and len(asked) == 1
    ls.coverage(batch, cids)
    assert len(asked) == 2, "an answer is never kept for a later one"


@pytest.mark.parametrize("possible", [True, False])
def test_screen_and_coverage_cannot_disagree(world, monkeypatch, possible):
    """Shown to fail by giving `coverage` its own copy of the check that reads `full_set` as possible."""
    batch, _ = world
    chain = {"field": "chain", "covered": possible, "source": "vendor-0dte" if possible else None}
    sug = {"window": [FIRST, LAST], "possible": possible, "full_set": True, "needs": [chain]}
    _drafting(monkeypatch, sug)
    _, said = _main("coverage", "--batch", str(batch), "--candidate", "c1")
    said = said["candidates"]["c1"]
    code, out = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert (said["state"] == ls.NOT_COVERED) == (code != 0)
    if said["state"] == ls.COVERED:
        plan = json.loads(ls.plan_path(STAMP, "c1").read_text(encoding="utf-8"))
        assert plan["source"] == said["source"] and plan["window"] == library.window(*said["window"])
    else:
        assert out["error"] == said["why"]


def test_a_candidate_already_screened_answers_with_its_result_and_replays_nothing(world, monkeypatch):
    batch, seen = world
    monkeypatch.setattr(ls, "suggested", lambda cand: (FIRST, LAST, None))
    code, first = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0 and seen["days"]
    seen["days"].clear()
    code, again = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0 and again["already"] is True and again["path"] == first["path"] and not seen["days"]


# --------------------------------------------------------------------------- the rank and the placebo
ORB = {"kind": "orb", "minutes": 60, "direction": "above", "latest": "12:00", "single_shot": True}
SIGNAL = {**TRADE, "entry": ORB}


def _signal_batch(batch, automation=SIGNAL):
    cand = {**_batch()["candidates"][0], "automation": {**automation, "enabled": False},
            "trade_sha256": automationkey.spec_sha(automation)}  # fmt: skip
    doc = {"kind": library.KIND_BATCH, "candidates": [cand], "refused": []}
    doc["sha256"] = library.sealed(doc)
    batch.write_text(json.dumps(doc), encoding="utf-8")


def _values(n, mean, spread=10.0):
    return [mean + spread * ((i * 7) % 5 - 2) for i in range(n)]


def test_the_corrected_rank_falls_as_the_library_tries_more():
    """Shown to fail: ranking at a fixed trial count, or by the raw Sharpe."""
    luck = {f"p{i}": {"trades": 60, "values": _values(60, 2.0 * (i % 3), 15.0)} for i in range(6)}
    luck["best"] = {"trades": 60, "values": _values(60, 6.0)}
    dsrs = [library.ranks(luck, trials)["best"]["dsr"] for trials in (1, 10, 100, 1000)]
    assert all(a > b for a, b in zip(dsrs, dsrs[1:], strict=False)), dsrs
    assert library.ranks(luck, 1)["best"]["read"] == library.RANKED


def test_a_thin_point_reads_too_few_never_a_rank():
    pts = {
        "thin": {"trades": 29, "values": _values(29, 50.0)},
        "crowded": {"trades": 30, "values": _values(10, 50.0)},
        "enough": {"trades": 30, "values": _values(20, 50.0)},
    }
    out = library.ranks(pts, 14)
    assert out["thin"]["read"] == out["crowded"]["read"] == library.TOO_FEW and out["thin"]["dsr"] is None
    assert "29 trades over 29 sessions" in out["thin"]["why"]
    assert out["enough"]["read"] == library.RANKED and out["enough"]["dsr"] is not None


def test_results_rank_every_point_and_list_the_ranked_best_first(world):
    batch, _seen = world
    _, planned = _plan(batch)
    _main("run", "--plan", planned["plan"])
    out = library.results()
    rows = out["results"][0]["rows"]
    assert all(r["rank"]["read"] in (library.RANKED, library.TOO_FEW, library.NO_RANK) for r in rows)
    dsrs = [p["dsr"] for p in out["ranking"]]
    assert dsrs == sorted(dsrs, reverse=True)
    assert all(r["placebo"] is None for r in rows), "a fixed-time candidate has no placebo"
    seen_days = len(_seen["days"])
    code, none = _main("placebo", "--result", library.result_name(STAMP, "c1"))
    assert code == 0 and none["path"] is None, none
    assert len(_seen["days"]) == seen_days, "a fixed-time candidate replays no placebo"
    assert not list(paths.library_dir(False).glob(f"*{placebo.SUFFIX}")), "nor writes one"


def test_a_signal_candidate_queues_its_placebo_and_it_replays_the_passing_points_once(world, monkeypatch):
    """Shown to fail: a placebo replaying past the split, or over the points that did not pass."""
    batch, seen = world
    _signal_batch(batch)
    monkeypatch.setattr(ls, "suggested", lambda cand: (FIRST, LAST, "own"))
    run, loser = eg.ab.driver.run, []

    def one_setting_loses(chosen, history, days, *, book, **kw):
        if len(chosen) > 1 and not loser:
            loser.append(list(chosen)[-1])  # the last setting of the design replay; never the base
        book = run(chosen, history, days, book=book, **kw)
        for t in book.trades:
            if loser and t["arm"] == loser[0]:
                t["net"] = {"verdict": -3.0}
        return book

    monkeypatch.setattr(eg.ab.driver, "run", one_setting_loses)
    code, out = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0 and out["placebo"] == {"queued": True, "task": 9}, out
    (study, kind, spec), kw = seen["queued"][0]
    name = library.result_name(STAMP, "c1")
    assert (study, kw["step"], spec["args"]) == (
        "library",
        f"{STAMP}-c1-placebo",
        ["placebo", "--result", name],
    )
    before = library.results()["results"][0]["rows"]
    assert any(not r["passes"] for r in before if r["id"] != library.BASE), "a setting that did not pass"
    assert {r["id"] for r in before if r["placebo"]} == {
        r["id"] for r in before if r["id"] == library.BASE or r["passes"]
    }
    assert all(r["placebo"]["answer"] == placebo.NOT_RUN for r in before if r["placebo"])
    seen["days"] = []
    code, done = _main("placebo", "--result", name)
    assert code == 0, done
    split = library.window(FIRST, LAST)["split"]
    assert seen["days"] and max(seen["days"]) < split
    written = json.loads(Path(done["path"]).read_text(encoding="utf-8"))
    assert written["kind"] == placebo.KIND and set(written["arms"]) == {
        r["id"] for r in before if r["id"] == library.BASE or r["passes"]
    }
    after = library.results()["results"][0]["rows"]
    assert all(r["placebo"]["answer"] != placebo.NOT_RUN for r in after if r["placebo"])
    code, again = _main("placebo", "--result", name)
    assert code == 1 and "write-once" in again["error"]


def test_the_placebo_takes_the_candidate_as_published_and_each_passing_setting_only():
    doc = {
        "rows": [
            {"id": library.BASE, "passes": False},
            {"id": "a=1", "passes": True},
            {"id": "a=2", "passes": False},
        ]
    }
    assert library.placebo_points(doc) == [library.BASE, "a=1"]


def test_the_ranking_lists_the_best_corrected_point_first(monkeypatch):
    split = "2025-09-01"

    def doc(name, mean, held_out=0.0):
        trades = [{"session": f"2025-0{1 + i // 28}-{1 + i % 28:02d}", "net": {"verdict": v}}
                  for i, v in enumerate(_values(60, mean))]  # fmt: skip
        trades += [{"session": f"2025-1{i // 28}-{1 + i % 28:02d}", "net": {"verdict": v}}
                   for i, v in enumerate(_values(50, held_out, 1.0))]  # fmt: skip
        body = {"name": name, "window": {"split": split}, "trades": {library.BASE: trades},
                "rows": [{"id": library.BASE, "trades": 60}]}  # fmt: skip
        return body

    # c1's held-out sessions would put it first if they were read
    _on_disk(doc("library-1-c1", 1.0, held_out=500.0), doc("library-1-c2", 9.0))
    monkeypatch.setattr(library, "count", lambda: 20)
    out = library.results()
    assert [p["result"] for p in out["ranking"]] == ["library-1-c2", "library-1-c1"]
    by_result = {p["result"]: p["dsr"] for p in out["ranking"]}
    assert {r["name"]: r["rows"][0]["rank"]["dsr"] for r in out["results"]} == by_result


def test_a_points_values_are_its_design_sessions_only():
    trades = [
        {"session": "2025-08-29", "net": {"verdict": 5.0}},
        {"session": "2025-09-01", "net": {"verdict": 7.0}},
    ]
    assert library.session_values(trades, "2025-09-01") == [5.0]


def test_a_thin_point_still_counts_as_a_try():
    """Shown to fail: the spread of luck read from the ranked points alone."""
    pts = {f"p{i}": {"trades": 60, "values": _values(60, 1.0 + i, 15.0)} for i in range(3)}
    alone = library.ranks(pts, 14)["p2"]["dsr"]
    pts["thin"] = {"trades": 5, "values": _values(5, 400.0, 1.0)}
    assert library.ranks(pts, 14)["p2"]["dsr"] != alone


def test_the_spread_of_luck_is_worked_out_once_for_each_window_rule(monkeypatch):
    """Every ranked point of one rule reads the same spread, so it is not worked out again for each."""
    values = {f"p{i}": [float(5 + i), -3.0, 8.0, -float(i)] * 10 for i in range(6)}
    points = {
        k: {"trades": 40, "values": v, "rule": (library.SUGGESTED, library.STORE_SPAN)[i % 2]}
        for i, (k, v) in enumerate(values.items())
    }
    asked, real = [], statistics.variance
    monkeypatch.setattr(statistics, "variance", lambda pool, *a: asked.append(list(pool)) or real(pool, *a))
    got = library.ranks(points, 50)
    assert {r["read"] for r in got.values()} == {library.RANKED}
    assert len(asked) == 2 and all(len(pool) == 3 for pool in asked)


def test_a_point_with_no_spread_reads_no_rank_and_is_not_ranked():
    pts = {"flat": {"trades": 30, "values": [5.0] * 20}, "live": {"trades": 30, "values": _values(20, 5.0)}}
    out = library.ranks(pts, 14)
    assert out["flat"]["read"] == library.NO_RANK and out["flat"]["dsr"] is None
    assert out["live"]["read"] == library.RANKED


def test_a_placebo_the_queue_refused_is_queued_by_a_retried_screen(world, monkeypatch):
    batch, seen = world
    _signal_batch(batch)
    monkeypatch.setattr(ls, "suggested", lambda cand: (FIRST, LAST, "own"))
    queue = eg.ab.queue_add

    def down(*a, **k):
        raise RuntimeError("the queue is down")

    monkeypatch.setattr(eg.ab, "queue_add", down)
    code, first = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0 and first["placebo"]["queued"] is False
    monkeypatch.setattr(eg.ab, "queue_add", queue)
    code, retry = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0 and retry["already"] and retry["placebo"] == {"queued": True, "task": 9}, retry
    code, done = _main("placebo", "--result", library.result_name(STAMP, "c1"))
    assert code == 0, done
    code, after = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0 and "placebo" not in after, "a written placebo is never queued again"


def test_a_placebo_on_another_store_than_its_results_is_refused(world, monkeypatch):
    batch, seen = world
    _signal_batch(batch)
    monkeypatch.setattr(ls, "suggested", lambda cand: (FIRST, LAST, "own"))
    _main("screen", "--batch", str(batch), "--candidate", "c1")
    name = library.result_name(STAMP, "c1")
    path = paths.library_dir(False) / f"{name}.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert doc["store"] == "x"
    for store in ("elsewhere", None):
        path.write_text(json.dumps({**doc, "store": store}), encoding="utf-8")
        code, out = _main("placebo", "--result", name)
        assert code == 2 and "store" in out["error"], (store, out)
        assert not placebo.file_for(path).exists()
    code, retry = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0 and retry["already"] and "placebo" not in retry, "a result with no store queues none"


# --------------------------------------------------------------------------- a setting's automation (#1733)
#: A put spread in the spelling the scout writes (actions, named sides), never the loaded one.
WRITTEN = {
    "symbol": "SPX",
    "expiry": {"kind": "dte", "days": 0},
    "entry": {"kind": "time", "at": "13:00", "window": 5},
    "legs": [
        {
            "name": "short_put",
            "action": "STO",
            "qty": 1,
            "side": "put",
            "strike": {"rule": "delta", "target": 0.15},
        },
        {
            "name": "long_put",
            "action": "BTO",
            "qty": 1,
            "side": "put",
            "strike": {"rule": "from_leg", "leg": "short_put", "points": -10},
        },
    ],
    "exit": {"profit_target_pct": 50, "stop_credit_multiple": 2.0},
    "weekdays": [0, 1, 2, 3, 4],
    "size": {"contracts": 1},
    "limits": {"max_open": 1, "per_day": 1},
    "enabled": False,
}


def test_each_setting_is_the_scouts_written_automation_with_its_one_change(world):
    """Shown to fail: a setting built from the loaded form, or the change left out. Each point's written
    automation loads to the very trade the plan counted for it."""
    batch, _ = world
    _signal_batch(batch, WRITTEN)
    code, planned = _plan(batch)
    assert code == 0, planned
    plan = json.loads(Path(planned["plan"]).read_text(encoding="utf-8"))
    out = library.automations(plan)
    assert set(out) == set(plan["points"]) and {"width=x1.5", "profit_target_pct=off"} <= set(out)
    assert out[library.BASE] == WRITTEN, "the candidate as the scout wrote it"
    assert out["width=x1.5"]["legs"][1]["strike"]["points"] == -15
    assert "profit_target_pct" not in out["profit_target_pct=off"]["exit"]
    for pid, written in out.items():
        assert written["legs"][0]["side"] == "put", f"{pid} is in the written spelling"
        if pid != library.BASE:
            loaded = ls.ens_config.load_arms({"automations": {"x": written}})["x"]
            assert automationkey.spec_sha(loaded) == plan["points"][pid], pid


def test_a_setting_from_an_edited_batch_is_refused(world):
    batch, _ = world
    _, planned = _plan(batch)
    plan = json.loads(Path(planned["plan"]).read_text(encoding="utf-8"))
    doc = json.loads(batch.read_text(encoding="utf-8"))
    doc["candidates"][0]["title"] = "renamed"
    doc["sha256"] = library.sealed(doc)
    batch.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(library.Refused, match="batch"):
        library.automations(plan)


def test_results_carry_the_scouts_reasons_and_each_settings_automation(world):
    batch, _ = world
    _, planned = _plan(batch)
    _main("run", "--plan", planned["plan"])
    got = library.results()["results"][0]
    assert got["candidate"]["mechanism"] == "puts are dear" and got["candidate"]["sources"][0]["title"] == "P"
    assert got["signal"] is False
    plan = json.loads(Path(planned["plan"]).read_text(encoding="utf-8"))
    want = library.automations(plan)
    assert {r["id"]: r["automation"] for r in got["rows"]} == want


# --------------------------------------------------------------------------- the Declare gate (#1733)
def _signal_result(world, monkeypatch, answer=None):
    """A screened signal candidate whose every point passed, and its placebo's answer for each, if any."""
    batch, _ = world
    _signal_batch(batch)
    monkeypatch.setattr(ls, "suggested", lambda cand: (FIRST, LAST, "own"))
    _main("screen", "--batch", str(batch), "--candidate", "c1")
    name = library.result_name(STAMP, "c1")
    path = paths.library_dir(False) / f"{name}.json"
    if answer is not None:
        doc = json.loads(path.read_text(encoding="utf-8"))
        arms = {r["id"]: {"question": placebo.QUESTION, "answer": answer} for r in doc["rows"]}
        placebo.file_for(path).write_text(json.dumps({"kind": placebo.KIND, "arms": arms}), encoding="utf-8")
    return name, path


@pytest.mark.parametrize("answer", [None, placebo.NOT_RUN, placebo.NO, placebo.TOO_FEW])
def test_a_signal_entry_is_declared_only_once_it_beats_a_random_entry_time(world, monkeypatch, answer):
    """Shown to fail: declaring a signal entry whose placebo has not answered yes."""
    name, path = _signal_result(world, monkeypatch, answer)
    out = library.declare(name, library.BASE, now="x")
    assert not out["ok"] and "random entry time" in out["error"], out
    assert json.loads(path.read_text(encoding="utf-8"))["declared"] == []
    row = next(r for r in library.results()["results"][0]["rows"] if r["id"] == library.BASE)
    assert "random entry time" in row["why_not"]


def test_a_signal_entry_that_beats_a_random_entry_time_is_declared(world, monkeypatch):
    name, _path = _signal_result(world, monkeypatch, placebo.YES)
    got = library.results()["results"][0]
    assert got["signal"] is True, "the result says its entry waits on a signal"
    row = next(r for r in got["rows"] if r["id"] == library.BASE)
    assert row["why_not"] is None
    assert library.declare(name, library.BASE, now="x")["ok"]


@pytest.mark.parametrize("damage", ["missing", "edited"])
def test_a_result_whose_plan_cannot_be_read_is_never_declared(world, monkeypatch, damage):
    """Fails closed: without its sealed plan nobody can tell whether the entry waits on a signal."""
    name, _path = _signal_result(world, monkeypatch, placebo.YES)
    plan = library.plan_file(name)
    if damage == "missing":
        plan.unlink()
    else:
        doc = json.loads(plan.read_text(encoding="utf-8"))
        doc["arm"]["entry"] = {"kind": "time", "at": "13:00", "window": 1}
        plan.write_text(json.dumps(doc), encoding="utf-8")
    out = library.declare(name, library.BASE, now="x")
    assert not out["ok"] and "plan" in out["error"], out
    got = library.results()["results"][0]
    assert got["signal"] is None and "plan" in got["automations_refused"]
    assert all(r["automation"] is None for r in got["rows"]), "nothing to save from an unread plan"


def test_a_retried_screen_says_why_it_queues_no_placebo_for_a_changed_plan(world, monkeypatch):
    """Shown to fail: reading a changed plan as a fixed-time entry, which skips the placebo quietly."""
    name, _path = _signal_result(world, monkeypatch)
    batch, seen = world
    queued = len(seen["queued"])
    plan = library.plan_file(name)
    doc = json.loads(plan.read_text(encoding="utf-8"))
    doc["arm"]["entry"] = {"kind": "time", "at": "13:00", "window": 1}
    plan.write_text(json.dumps(doc), encoding="utf-8")
    code, retry = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0 and retry["placebo"] == {
        "queued": False,
        "error": "its plan was changed after it was written",
    }
    assert len(seen["queued"]) == queued


# --------------------------------------------------------------------------- the filtered control (#1792)
ABOVE = {
    "kind": "range",
    "a": {"name": "close"},
    "low": 1,
    "high": 100000,
    "direction": "enters",
    "seed": True,
}
FILTERED = {
    **TRADE,
    "entry": {
        "kind": "trigger",
        "trigger": {
            "signal": {"kind": "gap", "direction": "up", "pct": 0.1, "only_when": [ABOVE]},
            "window": {"open": "09:45", "close": "12:00"},
            "within": 5,
        },
        "bar_minutes": 5,
    },
}


def test_a_candidate_whose_signal_keeps_filters_queues_both_controls_and_reads_both(world, monkeypatch):
    batch, seen = world
    _signal_batch(batch, FILTERED)
    monkeypatch.setattr(ls, "suggested", lambda cand: (FIRST, LAST, "own"))
    code, out = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0 and out["placebo"]["queued"] and out["placebo_filtered"]["queued"], out
    name = library.result_name(STAMP, "c1")
    assert [(kw["step"], spec["args"]) for (_s, _k, spec), kw in seen["queued"]] == [
        (f"{STAMP}-c1-placebo", ["placebo", "--result", name]),
        (f"{STAMP}-c1-placebo-filtered", ["placebo", "--result", name, "--filtered"]),
    ]
    (result,) = library.results()["results"]
    base = next(r for r in result["rows"] if r["id"] == library.BASE)
    assert base["placebo_filtered"] == {"question": placebo.QUESTION_FILTERED, "answer": placebo.NOT_RUN}
    replayed = []
    run = eg.ab.driver.run

    def seen_run(chosen, history, days, **kw):
        replayed.append(dict(chosen))
        return run(chosen, history, days, **kw)

    monkeypatch.setattr(eg.ab.driver, "run", seen_run)
    code, done = _main("placebo", "--result", name, "--filtered")
    streams = {n: a for arms in replayed for n, a in arms.items() if n != placebo.base_arm(n)}
    assert streams and all(
        placebo.FILTERED in n and a["entry"]["trigger"]["only_when"] == [ABOVE] for n, a in streams.items()
    )
    assert code == 0 and done["path"].endswith(placebo.SUFFIX_FILTERED), done
    assert json.loads(Path(done["path"]).read_text(encoding="utf-8"))["kind"] == placebo.KIND_FILTERED
    assert not list(paths.library_dir(False).glob(f"*{placebo.SUFFIX}")), "the plain control is its own run"
    (result,) = library.results()["results"]
    base = next(r for r in result["rows"] if r["id"] == library.BASE)
    assert (
        base["placebo_filtered"]["answer"] != placebo.NOT_RUN and base["placebo"]["answer"] == placebo.NOT_RUN
    )
    # A signal without filters reads no filtered control.
    assert library._inside_of(Path("x.json"), {}, {"arm": SIGNAL}) is None


def test_a_screen_queues_only_the_control_still_due(world, monkeypatch):
    batch, seen = world
    _signal_batch(batch, FILTERED)
    monkeypatch.setattr(ls, "suggested", lambda cand: (FIRST, LAST, "own"))
    name = library.result_name(STAMP, "c1")
    _main("screen", "--batch", str(batch), "--candidate", "c1")
    path = paths.library_dir(False) / f"{name}.json"
    placebo.file_for(path).write_text(json.dumps({"kind": placebo.KIND, "arms": {}}), encoding="utf-8")
    seen["queued"] = []
    code, out = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0 and "placebo" not in out and out["placebo_filtered"]["queued"], out
    assert [spec["args"] for (_s, _k, spec), _kw in seen["queued"]] == [
        ["placebo", "--result", name, "--filtered"]
    ]


def test_the_filtered_control_of_a_signal_without_filters_replays_nothing(world, monkeypatch):
    batch, _seen = world
    _signal_batch(batch)
    monkeypatch.setattr(ls, "suggested", lambda cand: (FIRST, LAST, "own"))
    _main("screen", "--batch", str(batch), "--candidate", "c1")
    name = library.result_name(STAMP, "c1")
    code, out = _main("placebo", "--result", name, "--filtered")
    assert code == 0 and out["path"] is None and "keeps no filters" in out["why"], out
    assert not list(paths.library_dir(False).glob(f"*{placebo.SUFFIX_FILTERED}"))


@pytest.mark.parametrize("inside", [None, placebo.NO])
def test_a_signal_with_filters_is_declared_only_once_both_controls_answer_yes(world, monkeypatch, inside):
    """Shown to fail: Declare reading the plain control alone for a signal with filters."""
    batch, _seen = world
    _signal_batch(batch, FILTERED)
    monkeypatch.setattr(ls, "suggested", lambda cand: (FIRST, LAST, "own"))
    _main("screen", "--batch", str(batch), "--candidate", "c1")
    name = library.result_name(STAMP, "c1")
    path = paths.library_dir(False) / f"{name}.json"
    ids = [r["id"] for r in json.loads(path.read_text(encoding="utf-8"))["rows"]]
    for filtered, answer in ((False, placebo.YES), (True, inside)):
        if answer is not None:
            c = placebo.CONTROLS[filtered]
            arms = {i: {"question": c.question, "answer": answer} for i in ids}
            placebo.file_for(path, filtered=filtered).write_text(
                json.dumps({"kind": c.kind, "arms": arms}), encoding="utf-8"
            )
    row = next(r for r in library.results()["results"][0]["rows"] if r["id"] == library.BASE)
    assert row["passes"], "the point passed the design read"
    assert "inside them" in row["why_not"]
    out = library.declare(name, library.BASE, now="x")
    assert not out["ok"] and "inside them" in out["error"], out
    # Both yes: declared.
    c = placebo.CONTROLS[True]
    placebo.file_for(path, filtered=True).write_text(
        json.dumps({"kind": c.kind, "arms": {i: {"answer": placebo.YES} for i in ids}}), encoding="utf-8"
    )
    assert library.declare(name, library.BASE, now="x")["ok"]


# --------------------------------------------------------------------------- adapted copies
def _month_end(timing, days, at):
    signal = {
        "kind": "event",
        "event": "MonthEnd",
        "timing": timing,
        "days": days,
        "unit": "sessions",
        "at": at,
    }
    return {
        "trigger": {"signal": signal, "window": {"open": at, "close": "13:05"}, "within": 5},
        "bar_minutes": 1,
    }


#: A candidate either change can adapt: a later expiry, a month-end trigger entry and a signal exit.
ADAPTABLE = {
    **TRADE,
    "expiry": {"kind": "at_least", "days": 14},
    "entry": {"kind": "trigger", **_month_end("before", 3, "13:00")},
    "exit": {"signal": _month_end("before", 1, "13:00")},
}


def _covered_when_adapted(monkeypatch):
    """The module's suggestion as a stand-in: covered for monthlies or a daily entry, else not."""
    from cherrypick.automations import drafts

    def draft(config, name, automation, today, licence=None):
        ok = bool((automation.get("expiry") or {}).get("monthly")) or bool(
            ((automation.get("entry") or {}).get("trigger") or {}).get("daily")
        )
        chain = {"field": "chain", "covered": ok, "source": "store-x" if ok else None,
                 "why": None if ok else "no store holds it"}  # fmt: skip
        sug = {"window": [FIRST, LAST], "possible": ok, "full_set": True, "needs": [chain]}
        return {"ok": True, "problems": [], "view": {"suggestion": sug}}

    monkeypatch.setattr(drafts, "draft", draft)


def _adapt(batch, change="monthly", cid="c1"):
    return _main("adapt", "--batch", str(batch), "--candidate", cid, "--change", change)


def _home_files(root):
    return {p.relative_to(root): p.read_bytes() for p in Path(root).rglob("*") if p.is_file()}


def test_each_change_is_the_named_edit_and_nothing_else():
    """Shown to fail on main: `library.adapted` does not exist there."""
    before = copy.deepcopy(ADAPTABLE)
    monthly = library.adapted(ADAPTABLE, "monthly")
    assert monthly["expiry"] == {"kind": "at_least", "days": 14, "monthly": True}
    assert {k: v for k, v in monthly.items() if k != "expiry"} == {
        k: v for k, v in ADAPTABLE.items() if k != "expiry"
    }
    daily = library.adapted(ADAPTABLE, "daily")
    for holder in (daily["entry"], daily["exit"]["signal"]):
        assert holder["trigger"]["daily"] is True and holder["trigger"]["window"] == library.CLOSE_WINDOW
        assert "bar_minutes" not in holder
        assert holder["trigger"]["signal"]["kind"] == "event" and holder["trigger"]["within"] == 5
    assert {k: v for k, v in daily.items() if k not in ("entry", "exit")} == {
        k: v for k, v in ADAPTABLE.items() if k not in ("entry", "exit")
    }
    assert ADAPTABLE == before, "the parent's document is left as it was"
    with pytest.raises(library.Refused, match="trigger"):
        library.adapted(TRADE, "daily")
    with pytest.raises(library.Refused, match="one of"):
        library.adapted(ADAPTABLE, "weekly")


def test_adapt_writes_one_sealed_copy_naming_its_parent_and_nothing_else(world, monkeypatch, tmp_path):
    batch, seen = world
    _signal_batch(batch, ADAPTABLE)
    _covered_when_adapted(monkeypatch)
    monkeypatch.setattr(ls.ab, "queue_step", lambda *a, **k: pytest.fail("adapt queues nothing"))
    home = paths.data_dir()
    before = _home_files(home)
    code, out = _adapt(batch)
    assert code == 0, out
    assert out["candidate"] == "c1a1" and Path(out["path"]) == library.adapted_file(STAMP, "c1a1")
    written = set(_home_files(home)) - set(before)
    assert written == {Path(out["path"]).relative_to(home)}, "one file and nothing else"
    doc = json.loads(Path(out["path"]).read_text(encoding="utf-8"))
    scout = json.loads(batch.read_text(encoding="utf-8"))
    assert doc["kind"] == library.KIND_ADAPTED and doc["sha256"] == library.sealed(doc)
    assert doc["parent"] == {
        "batch": ideafiles.home_path(batch),
        "sha256": scout["sha256"],
        "candidate": "c1",
        "trade_sha256": scout["candidates"][0]["trade_sha256"],
    }
    (cand,) = doc["candidates"]
    assert cand["trade_sha256"] == automationkey.spec_sha(cand["automation"]) != doc["parent"]["trade_sha256"]
    assert cand["adapted"] == {"from": "c1", "change": "monthly", "words": library.change_words("monthly")}
    assert cand["title"] == scout["candidates"][0]["title"]
    assert not {"source", "window", "store", "rows"} & set(doc), "no store, window or figure"
    assert "store-x" not in json.dumps(doc)
    assert library.count() == 0 and not ls.plan_path(STAMP, "c1a1").exists() and "queued" not in seen


def _refusal_case(name, world, monkeypatch):
    batch, _ = world
    _signal_batch(batch, ADAPTABLE)
    _covered_when_adapted(monkeypatch)
    change, cid = "monthly", "c1"
    if name == "not a scout batch":
        renamed = batch.with_name("notes.json")
        batch.rename(renamed)
        batch = renamed
    elif name == "batch changed":
        doc = json.loads(batch.read_text(encoding="utf-8"))
        doc["candidates"][0]["title"] = "renamed"
        batch.write_text(json.dumps(doc), encoding="utf-8")
    elif name == "candidate no longer its trade":
        doc = json.loads(batch.read_text(encoding="utf-8"))
        doc["candidates"][0]["automation"]["expiry"]["days"] = 21
        doc["sha256"] = library.sealed(doc)
        batch.write_text(json.dumps(doc), encoding="utf-8")
    elif name == "a copy":
        cid = "c1a1"
    elif name == "unknown change":
        change = "weekly"
    elif name == "trade unchanged":
        _signal_batch(batch, {**ADAPTABLE, "expiry": {**ADAPTABLE["expiry"], "monthly": True}})
    elif name == "daily on a fixed time":
        _signal_batch(batch, {**ADAPTABLE, "entry": TRADE["entry"]})
        change = "daily"
    elif name == "the check refuses":
        monkeypatch.setattr(ls.exit_grid, "refusal", lambda arm: "no such entry")
    elif name == "parent covered":
        from cherrypick.automations import drafts

        covered = {"window": [FIRST, LAST], "possible": True, "full_set": True,
                   "needs": [{"field": "chain", "covered": True, "source": "store-x"}]}  # fmt: skip
        monkeypatch.setattr(
            drafts, "draft", lambda *a, **k: {"ok": True, "problems": [], "view": {"suggestion": covered}}
        )
    elif name == "copy not covered":
        _drafting(monkeypatch, _uncovered({"nearest": NEAREST}))
    elif name == "same trade copied":
        assert _adapt(batch)[0] == 0
    return batch, change, cid


REFUSALS = [
    ("not a scout batch", "scout batch file"),
    ("batch changed", "sealed"),
    ("candidate no longer its trade", "no longer hashes"),
    ("a copy", "a copy already"),
    ("unknown change", "one of"),
    ("trade unchanged", "leaves"),
    ("daily on a fixed time", "trigger"),
    ("the check refuses", "no such entry"),
    ("parent covered", "reads covered"),
    ("copy not covered", "reads not_covered"),
    ("same trade copied", "copy c1a1 is this trade already"),
]


@pytest.mark.parametrize(("case", "words"), REFUSALS)
def test_adapt_refuses_and_writes_nothing(world, monkeypatch, case, words):
    """Shown to fire: with the parent's coverage check removed by hand, "parent covered" writes a file."""
    batch, change, cid = _refusal_case(case, world, monkeypatch)
    before = _home_files(paths.data_dir())
    code, out = _adapt(batch, change, cid)
    assert code != 0 and words in out["error"], out
    assert _home_files(paths.data_dir()) == before and library.count() == 0


def test_a_copy_is_write_once_and_each_change_takes_the_next_id(world, monkeypatch):
    batch, _ = world
    _signal_batch(batch, ADAPTABLE)
    _covered_when_adapted(monkeypatch)
    _, first = _adapt(batch, "monthly")
    _, second = _adapt(batch, "daily")
    assert (first["candidate"], second["candidate"]) == ("c1a1", "c1a2")
    path = Path(first["path"])
    held = path.read_bytes()
    doc = json.loads(held)
    with pytest.raises(library.Refused, match="write-once"):
        library.write_adapted(path, {**doc, "change": "daily"})
    assert path.read_bytes() == held


def _adapted_world(world, monkeypatch, change="monthly", automation=ADAPTABLE):
    batch, seen = world
    _signal_batch(batch, automation)
    _covered_when_adapted(monkeypatch)
    code, out = _adapt(batch, change)
    assert code == 0, out
    return batch, Path(out["path"]), seen


def _plan_copy(batch, cid="c1a1"):
    return _main("plan", "--batch", str(batch), "--candidate", cid, "--from", FIRST, "--to", LAST)


def _tamper(name, batch, derived):
    doc = json.loads(derived.read_text(encoding="utf-8"))
    if name == "edited":
        doc["candidates"][0]["title"] = "renamed"
    elif name == "edited and resealed":
        doc["candidates"][0]["automation"]["expiry"]["days"] = 21
        doc["candidates"][0]["trade_sha256"] = automationkey.spec_sha(doc["candidates"][0]["automation"])
        doc["sha256"] = library.sealed(doc)
    elif name == "another parent":
        doc["parent"]["sha256"] = "0" * 64
        doc["sha256"] = library.sealed(doc)
    elif name == "scout changed":
        scout = json.loads(batch.read_text(encoding="utf-8"))
        scout["candidates"][0]["title"] = "renamed"
        batch.write_text(json.dumps(scout), encoding="utf-8")
        return
    elif name == "no such copy":
        derived.unlink()
        return
    derived.write_text(json.dumps(doc), encoding="utf-8")


@pytest.mark.parametrize(
    "damage", ["edited", "edited and resealed", "another parent", "scout changed", "no such copy"]
)
def test_an_edited_adapted_batch_plans_nothing_and_counts_nothing(world, monkeypatch, damage):
    """The lineage guard (`library.adapted_candidate`): mutant `library-adapted-lineage` accepts any
    derived batch, and this test kills it."""
    batch, derived, _ = _adapted_world(world, monkeypatch)
    _tamper(damage, batch, derived)
    code, out = _plan_copy(batch)
    assert code == 1 and "cannot be used" in out["error"], out
    assert library.count() == 0 and not ls.plan_path(STAMP, "c1a1").exists()


def test_a_copy_counts_as_new_trials_when_it_is_planned(world, monkeypatch):
    batch, _, _ = _adapted_world(world, monkeypatch)
    assert library.count() == 0, "adapting counts nothing"
    code, out = _plan_copy(batch)
    assert code == 0, out
    plan = json.loads(Path(out["plan"]).read_text(encoding="utf-8"))
    assert out["added"] == len(plan["points"]) == library.count() > 1
    with library._ledger() as conn:
        assert {r[0] for r in conn.execute("SELECT candidate FROM trials")} == {"c1a1"}
    code, again = _plan_copy(batch)
    assert code == 1 and "write-once" in again["error"] and library.count() == len(plan["points"])


def test_a_copys_names_never_collide_with_a_scout_candidates():
    assert library.result_name(STAMP, "c1a1") == f"library-{STAMP}-c1a1" != library.result_name(STAMP, "c1")
    assert library.RESULT_NAME.match(f"library-{STAMP}-c1a1")
    for bad in ("c1a", "c1a0", "a1", "c1a1a1"):
        with pytest.raises(library.Refused):
            library.result_name(STAMP, bad)
        assert not library.RESULT_NAME.match(f"library-{STAMP}-{bad}")
    with pytest.raises(library.Refused, match="never"):
        library.candidate(_batch(), "c1a1")


def test_a_copys_plan_and_result_name_its_batch_and_every_point_saves(world, monkeypatch):
    batch, derived, _ = _adapted_world(world, monkeypatch)
    monkeypatch.setattr(ls, "suggested", lambda cand: (FIRST, LAST, "own"))
    code, out = _main("screen", "--batch", str(batch), "--candidate", "c1a1")
    assert code == 0, out
    plan = json.loads(ls.plan_path(STAMP, "c1a1").read_text(encoding="utf-8"))
    doc = json.loads(derived.read_text(encoding="utf-8"))
    assert plan["batch"] == ideafiles.home_path(derived) and plan["batch_sha256"] == doc["sha256"]
    got = next(r for r in library.results()["results"] if r["name"] == library.result_name(STAMP, "c1a1"))
    assert got["candidate"]["adapted"]["change"] == "monthly" and got["automations_refused"] is None
    rows = {r["id"]: r for r in got["rows"]}
    assert all(r["automation"] for r in rows.values())
    assert rows[library.BASE]["automation"] == doc["candidates"][0]["automation"] != ADAPTABLE
    assert rows[library.BASE]["words"] == library.change_words("monthly")


def test_nothing_says_as_published_about_a_copy(world, monkeypatch):
    batch, _, _ = _adapted_world(world, monkeypatch)
    monkeypatch.setattr(ls, "suggested", lambda cand: (FIRST, LAST, "own"))
    _main("screen", "--batch", str(batch), "--candidate", "c1a1")
    _main("screen", "--batch", str(batch), "--candidate", "c1")  # the parent, refused for coverage
    found = library.named(library.result_name(STAMP, "c1a1"))
    assert found is not None
    _path, doc = found
    base = next(r for r in doc["rows"] if r["id"] == library.BASE)
    assert base["words"].startswith("adapted")
    draft = library.declaration(doc, base, result_path="x")
    assert "adapted from candidate c1" in draft["structure"] and "monthly" in draft["structure"]
    assert draft["library"]["adapted"] == {"from": "c1", "change": "monthly"}
    scout = library.declaration(_result(), _result()["rows"][0], result_path="x")
    assert (
        scout["structure"] == "a strategy found on the web, as published"
        and "adapted" not in scout["library"]
    )


def test_a_signal_copys_placebo_runs_by_its_name(world, monkeypatch):
    batch, _, seen = _adapted_world(world, monkeypatch, automation={**ADAPTABLE, "entry": ORB})
    monkeypatch.setattr(ls, "suggested", lambda cand: (FIRST, LAST, "own"))
    code, out = _main("screen", "--batch", str(batch), "--candidate", "c1a1")
    assert code == 0 and out["placebo"] == {"queued": True, "task": 9}, out
    (study, _kind, spec), kw = seen["queued"][0]
    name = library.result_name(STAMP, "c1a1")
    assert (study, kw["step"], spec["args"]) == (
        "library",
        f"{STAMP}-c1a1-placebo",
        ["placebo", "--result", name],
    )
    code, done = _main("placebo", "--result", name)
    assert code == 0 and done["path"], done


# --------------------------------------------------------------------------- why a session did not enter
def _why(monkeypatch, reasons, net=3.0):
    """The driver's own count of each session's last reason, per automation, beside the fixture's trade
    on the window's first three sessions only: every point stays under the floor."""
    run = eg.ab.driver.run

    def counted(chosen, history, days, *, book, **kw):
        book = run(chosen, history, days, book=book, **kw)
        book.trades[:] = [t for t in book.trades if t["session"] <= "2025-01-06"]
        for t in book.trades:
            t["net"] = {"verdict": net}
        for name in chosen:
            book.why[name] = Counter(reasons)
        return book

    monkeypatch.setattr(eg.ab.driver, "run", counted)


def _screened(world, monkeypatch, reasons):
    batch, seen = world
    _why(monkeypatch, reasons)
    monkeypatch.setattr(ls, "suggested", lambda cand: (FIRST, LAST, None))
    code, out = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0, out
    return batch, seen, Path(out["path"])


def _forget_reasons(path):
    """The result as one written before reasons were kept."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    for row in doc["rows"]:
        for key in library.ENTRY_KEYS:
            row.pop(key, None)
    path.write_text(json.dumps(doc), encoding="utf-8")


def test_each_points_row_carries_why_its_sessions_did_not_enter(world, monkeypatch):
    _batch_path, _seen, path = _screened(world, monkeypatch, {"entered": 1, "strike:short_put": 3})
    rows = json.loads(path.read_text(encoding="utf-8"))["rows"]
    assert rows and all(r["reasons"] == {"entered": 1, "strike:short_put": 3} for r in rows)
    assert all((r["entered"], r["available"]) == (1, 4) for r in rows)
    assert rows[0]["lost"][0]["step"] == "structure" and rows[0]["lost"][0]["sessions"] == 3
    read = library.results()["results"][0]["rows"][0]["rank"]
    assert read["read"] == library.NOT_TESTED and "strike:short_put" in read["why"], read


def test_a_point_the_replay_could_not_build_reads_not_tested_never_too_few():
    """Shown to fail: every point under the floor read "too few" whatever its reasons."""
    pts = {
        "strike": {"trades": 0, "values": [], "entry": ls.entered({"strike:short_put": 100})},
        "never": {"trades": 0, "values": [], "entry": ls.entered({"entry_not_due": 100})},
        "rare": {
            "trades": 5,
            "values": _values(5, 4.0),
            "entry": ls.entered({"entered": 5, "entry_not_due": 95}),
        },
        "unknown": {"trades": 5, "values": _values(5, 4.0)},
    }
    out = library.ranks(pts, 14)
    assert out["strike"]["read"] == out["never"]["read"] == library.NOT_TESTED
    assert "strike:short_put (structure), 100 sessions" in out["strike"]["why"]
    assert out["never"]["why"] == (
        "its own rule passed over every session; chiefly entry_not_due (trigger), 100 sessions"
    )
    assert out["rare"]["read"] == library.TOO_FEW, "a rare signal that entered whenever it fired"
    assert out["unknown"]["read"] == library.TOO_FEW, "no reasons kept: as before"
    assert all(out[k]["dsr"] is None for k in pts)


def _on_disk(*bodies):
    """Each body written as a library result over our own recording."""
    folder = paths.library_dir(False)
    folder.mkdir(parents=True, exist_ok=True)
    for body in bodies:
        doc = {"kind": library.KIND_RESULT, **body}
        (folder / f"{body['name']}.json").write_text(json.dumps(doc), encoding="utf-8")


def test_a_result_that_replayed_no_session_says_so(monkeypatch):
    body = {"name": "library-1-c1", "window": {"split": SPLIT}, "replayed": None, "trades": {},
            "rows": [{"id": library.BASE, "trades": 0}]}  # fmt: skip
    _on_disk(body)
    monkeypatch.setattr(library, "count", lambda: 3)
    rank = library.results()["results"][0]["rows"][0]["rank"]
    assert rank["read"] == library.NOT_TESTED and rank["why"] == "no session replayed"


def test_reasons_never_move_a_rank():
    """Shown to fail: a "not tested" point left out of the spread of luck."""
    pts = {f"p{i}": {"trades": 60, "values": _values(60, 1.0 + i, 15.0)} for i in range(3)}
    pts["thin"] = {"trades": 5, "values": _values(5, 400.0, 1.0)}
    plain = library.ranks(pts, 14)
    told = {k: {**p, "entry": ls.entered({"entered": len(p["values"]), "strike:short_put": 500})}
            for k, p in pts.items()}  # fmt: skip
    with_reasons = library.ranks(told, 14)
    assert with_reasons["thin"]["read"] == library.NOT_TESTED and plain["thin"]["read"] == library.TOO_FEW
    assert {k: v["dsr"] for k, v in with_reasons.items()} == {k: v["dsr"] for k, v in plain.items()}
    assert {k: v["sharpe"] for k, v in with_reasons.items()} == {k: v["sharpe"] for k, v in plain.items()}
    assert all(with_reasons[k]["read"] == library.RANKED for k in ("p0", "p1", "p2")), "never above the floor"


def test_reasons_for_an_existing_result_are_written_once_and_count_nothing(world, monkeypatch):
    _batch_path, seen, path = _screened(world, monkeypatch, {"entered": 1, "no_chain": 9})
    _forget_reasons(path)
    name, counted = path.stem, library.count()
    assert library.results()["results"][0]["rows"][0]["rank"]["read"] == library.TOO_FEW
    seen["days"] = []
    code, out = _main("reasons", "--result", name)
    assert code == 0, out
    split = library.window(FIRST, LAST)["split"]
    assert seen["days"] and max(seen["days"]) < split
    side = json.loads(Path(out["path"]).read_text(encoding="utf-8"))
    assert Path(out["path"]) == library.reasons_file(path) and side["kind"] == library.KIND_REASONS
    assert set(side["points"]) == {r["id"] for r in json.loads(path.read_text(encoding="utf-8"))["rows"]}
    assert library.count() == counted and len(library._docs()) == 1, "counted nowhere, no result of its own"
    row = library.results()["results"][0]["rows"][0]
    assert row["reasons"] == {"entered": 1, "no_chain": 9} and row["rank"]["read"] == library.NOT_TESTED
    code, again = _main("reasons", "--result", name)
    assert code == 1 and "write-once" in again["error"]


def test_results_read_a_rows_reasons_or_its_sidecars(world, monkeypatch):
    _batch_path, _seen, path = _screened(world, monkeypatch, {"entered": 1, "no_chain": 9})
    library.reasons_file(path).write_text(
        json.dumps({"kind": library.KIND_REASONS, "points": {library.BASE: ls.entered({"no_spot": 4})}}),
        encoding="utf-8",
    )
    row = library.results()["results"][0]["rows"][0]
    assert row["reasons"] == {"entered": 1, "no_chain": 9}, "the row's own reasons first"
    _forget_reasons(path)
    assert library.results()["results"][0]["rows"][0]["reasons"] == {"no_spot": 4}
    library.reasons_file(path).unlink()
    row = library.results()["results"][0]["rows"][0]
    assert "reasons" not in row and row["rank"]["read"] == library.TOO_FEW


def test_the_results_verb_prints_its_answer_on_one_line(world, monkeypatch):
    """Shown to fail: with `_emit`'s indentation the answer runs to a line per value."""
    from cherrypick.backtest import __main__ as cli

    _screened(world, monkeypatch, {"entered": 1, "no_chain": 9})
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = cli.cmd_library(types.SimpleNamespace(verb="results", id=None, point=None))
    printed = buf.getvalue()
    assert code == 0 and printed.endswith("\n") and "\n" not in printed[:-1] and ": " not in printed[:40]
    answer = library.results()
    assert answer["results"] and json.loads(printed) == json.loads(json.dumps(answer, default=str))


def test_declare_keeps_its_indented_answer(capsys):
    """Shown to fail: with `declare` printed through `_emit_compact`."""
    from cherrypick.backtest import __main__ as cli

    assert cli.cmd_library(types.SimpleNamespace(verb="declare", id=None, point=None)) == 1
    printed = capsys.readouterr().out
    assert printed == json.dumps(json.loads(printed), indent=1) + "\n" and printed.count("\n") > 1


def test_a_sidecar_or_placebo_file_is_never_parsed_as_a_candidate_result(world, monkeypatch):
    """Shown to fail: without the name check `_docs` reads each one whole before dropping it by kind."""
    _batch_path, _seen, path = _screened(world, monkeypatch, {"entered": 1, "no_chain": 9})
    beside = [library.reasons_file(path), *(placebo.file_for(path, filtered=f) for f in (False, True))]
    for other in beside:
        other.write_text(json.dumps({"kind": "other"}), encoding="utf-8")
    assert all(other.name.startswith(library.PREFIX) for other in beside), "each matches the results' glob"
    read, read_text = [], Path.read_text

    def counted(self, *args, **kwargs):
        read.append(self.name)
        return read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", counted)
    docs = library._docs()
    assert [p for p, _doc, _lic in docs] == [path] and read == [path.name]
    read.clear()
    library.results()
    assert all(read.count(other.name) <= 1 for other in beside), "each read by its own reader alone"


@pytest.mark.parametrize("case", ["other-trades", "no-store"])
def test_reasons_from_a_replay_that_differs_are_refused(world, monkeypatch, case):
    """Shown to fail: mutant `library-reasons-other-trades` (the comparison removed)."""
    _batch_path, _seen, path = _screened(world, monkeypatch, {"entered": 1, "no_chain": 9})
    _forget_reasons(path)
    if case == "other-trades":
        _why(monkeypatch, {"entered": 1, "no_chain": 9}, net=4.0)
    else:
        doc = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**doc, "store": None}), encoding="utf-8")
    code, out = _main("reasons", "--result", path.stem)
    assert code != 0 and ("differ" in out["error"] or "records no store" in out["error"]), out
    if case == "no-store":
        assert not library.reasons_file(path).exists()
        return
    # The refusal is kept and no point with it: the result reads as before, and nothing replays it again.
    side = json.loads(library.reasons_file(path).read_text(encoding="utf-8"))
    assert side["points"] == {} and "differ" in side["refused"]
    row = library.results()["results"][0]["rows"][0]
    assert "reasons" not in row and row["rank"]["read"] == library.TOO_FEW
    code, retry = _main("screen", "--batch", str(_batch_path), "--candidate", "c1")
    assert code == 0 and "reasons" not in retry, "a refused replay is never queued again"


def test_reasons_for_a_result_whose_plan_is_gone_are_refused_in_words(world, monkeypatch):
    _batch_path, _seen, path = _screened(world, monkeypatch, {"entered": 1, "no_chain": 9})
    _forget_reasons(path)
    library.plan_file(path.stem).unlink()
    code, out = _main("reasons", "--result", path.stem)
    assert code == 1 and "plan cannot be read" in out["error"], out


def test_a_retried_screen_queues_the_reasons_still_due(world, monkeypatch):
    batch, seen, path = _screened(world, monkeypatch, {"entered": 1, "no_chain": 9})
    assert not seen.get("queued"), "a new result carries its reasons: nothing is due"
    _forget_reasons(path)
    code, retry = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0 and retry["already"] and retry["reasons"] == {"queued": True, "task": 9}, retry
    (study, _kind, spec), kw = seen["queued"][0]
    assert (study, kw["step"], spec["args"]) == (
        "library",
        f"{STAMP}-c1-reasons",
        ["reasons", "--result", path.stem],
    )
    code, done = _main("reasons", "--result", path.stem)
    assert code == 0, done
    code, after = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0 and "reasons" not in after, "a written sidecar is never queued again"


# --------------------------------------------------------------------------- the long window
LONG_FIRST = "2024-01-02"


def _offering(monkeypatch, *windows):
    """The suggestion covers FIRST..LAST from `own`; the stores offer `windows` (start, source, thin)."""
    needs = [{"field": "chain", "covered": True, "source": "own"}]
    _drafting(monkeypatch, {"window": [FIRST, LAST], "possible": True, "needs": needs})
    offered = [
        {"start": a, "end": LAST, "source": name, "thin": thin, "licensed": False}
        for a, name, thin in windows
    ]
    monkeypatch.setattr(ls, "offered", lambda arm, licence=None: offered)
    monkeypatch.setattr(ls, "kept_current", lambda source: source != "stale")


def test_screen_plans_on_the_longest_window_its_stores_all_cover(world, monkeypatch):
    """Shown to fail: the suggestion's twelve months planned whatever the stores hold."""
    batch, seen = world
    _offering(monkeypatch, (FIRST, "own", False), (LONG_FIRST, "deep", False), ("2015-01-02", "sparse", True))
    code, out = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0 and out["planned"] is True, out
    plan = json.loads(ls.plan_path(STAMP, "c1").read_text(encoding="utf-8"))
    assert plan["window"] == library.window(LONG_FIRST, LAST) and plan["source"] == "deep"
    assert plan["window_rule"] == library.STORE_SPAN
    assert seen["load"] == (LONG_FIRST, plan["window"]["design_last"])
    assert seen["days"] and max(seen["days"]) < plan["window"]["split"], (
        "no held-out session on the long window"
    )
    result = json.loads(Path(out["path"]).read_text(encoding="utf-8"))
    assert result["window_rule"] == library.STORE_SPAN
    got = library.results()
    assert got["results"][0]["window_rule"] == library.STORE_SPAN
    assert all(r["window_rule"] == library.STORE_SPAN for r in got["results"][0]["rows"])
    assert all(p["window_rule"] == library.STORE_SPAN for p in got["ranking"])


def test_the_long_window_comes_from_a_store_kept_current(world, monkeypatch):
    """Shown to fail: the earliest start won whichever store held it, one nothing refreshes included."""
    batch, _seen = world
    _offering(monkeypatch, (FIRST, "own", False), ("2015-01-02", "stale", False), (LONG_FIRST, "deep", False))
    code, out = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0, out
    plan = json.loads(ls.plan_path(STAMP, "c1").read_text(encoding="utf-8"))
    assert plan["window"] == library.window(LONG_FIRST, LAST) and plan["source"] == "deep"


def test_a_vendor_store_is_kept_current_only_when_refreshed():
    from cherrypick.backtest import stores

    assert "SPX-60s-full.db" in stores.REFRESHED and "QQQ-60s-wide.db" not in stores.REFRESHED
    assert ls.kept_current("vendor-0dte-spx-60s-full") is True
    assert ls.kept_current("vendor-0dte-qqq-60s-wide") is False
    assert ls.kept_current("no-such-source") is False


def test_a_candidate_no_store_holds_longer_keeps_the_suggested_window(world, monkeypatch):
    batch, _seen = world
    _offering(monkeypatch, (FIRST, "own", False), ("2015-01-02", "sparse", True))
    code, out = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0, out
    plan = json.loads(ls.plan_path(STAMP, "c1").read_text(encoding="utf-8"))
    assert plan["window"] == library.window(FIRST, LAST) and plan["source"] == "own"
    assert plan["window_rule"] == library.SUGGESTED


@pytest.mark.parametrize("where", ["skip_events", "avoid_events"])
@pytest.mark.parametrize(
    ("label", "rule"),
    [("CPI", library.SUGGESTED), ("FOMC", library.STORE_SPAN), ("MonthEnd", library.STORE_SPAN)],
)
def test_an_event_candidate_keeps_the_suggested_window(world, monkeypatch, label, rule, where):
    """An event whose dates the calendar does not hold over the long window (CPI before 2025) would be
    traded through there; one the calendar holds (FOMC from 2000) or computes (a month's end) is known."""
    batch, _seen = world
    doc = json.loads(batch.read_text(encoding="utf-8"))
    cand = doc["candidates"][0]
    if where == "skip_events":
        cand["automation"]["skip_events"] = {"labels": [label], "through_expiry": False}
    else:
        cand["automation"]["exit"] = {"avoid_events": {"labels": [label], "before_close_min": 60}}
    cand["trade_sha256"] = automationkey.spec_sha(
        {k: v for k, v in cand["automation"].items() if k != "enabled"}
    )
    doc["sha256"] = library.sealed({k: v for k, v in doc.items() if k != "sha256"})
    batch.write_text(json.dumps(doc), encoding="utf-8")
    _offering(monkeypatch, (LONG_FIRST, "deep", False))
    got = ls.assess(ls.the_batch(batch, "c1")[2])
    assert got["state"] == ls.COVERED and got.get("window_rule", library.SUGGESTED) == rule, got
    assert got["window"][0] == (LONG_FIRST if rule == library.STORE_SPAN else FIRST)


def test_a_plan_written_before_window_rules_reads_suggested(world, monkeypatch):
    batch, _seen = world
    monkeypatch.setattr(ls, "suggested", lambda cand: (FIRST, LAST, None))
    code, out = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0, out
    path = Path(out["path"])
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert doc.pop("window_rule") == library.SUGGESTED
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert library.results()["results"][0]["window_rule"] == library.SUGGESTED


def test_the_spread_of_luck_is_read_among_points_of_the_same_window_rule():
    """Shown to fail: one spread for every point, so thin short-window tries move a long-window rank."""
    long = {f"l{i}": {"trades": 60, "values": _values(60, 1.0 + i, 15.0), "rule": library.STORE_SPAN}
            for i in range(3)}  # fmt: skip
    alone = library.ranks(long, 14)["l2"]["dsr"]
    short = {"thin": {"trades": 5, "values": _values(5, 400.0, 1.0), "rule": library.SUGGESTED}}
    assert library.ranks({**long, **short}, 14)["l2"]["dsr"] == alone
    same = {"thin": {**short["thin"], "rule": library.STORE_SPAN}}
    assert library.ranks({**long, **same}, 14)["l2"]["dsr"] != alone, "a try under its own rule still counts"
    unmarked = {k: {a: b for a, b in p.items() if a != "rule"} for k, p in {**long, **short}.items()}
    marked = {k: {**p, "rule": library.SUGGESTED} for k, p in unmarked.items()}
    assert library.ranks(unmarked, 14) == library.ranks(marked, 14), "no rule kept reads suggested"


def test_a_window_named_by_hand_is_marked_so_and_shares_neither_rules_spread(world):
    batch, _seen = world
    _, planned = _plan(batch)
    plan = json.loads(Path(planned["plan"]).read_text(encoding="utf-8"))
    assert plan["window_rule"] == library.BY_HAND
    _main("run", "--plan", planned["plan"])
    assert library.results()["results"][0]["window_rule"] == library.BY_HAND


# --------------------------------------------------------------------------- a second screen
def _first_then_longer(world, monkeypatch, thin=True):
    """A candidate screened on the suggested window, the stores then offering a longer one. `thin`: it
    traded on three sessions only, so no point of the first result reached the floor."""
    batch, seen = world
    if thin:
        _why(monkeypatch, {"entered": 3, "outside_window": 9})
    _offering(monkeypatch, (FIRST, "own", False))
    code, out = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0, out
    _offering(monkeypatch, (FIRST, "own", False), (LONG_FIRST, "deep", False))
    return batch, seen, Path(out["path"])


def _rescreen(batch):
    return _main("screen", "--batch", str(batch), "--candidate", "c1", "--rescreen")


def test_a_rescreen_is_a_new_result_and_leaves_the_first_as_it_was(world, monkeypatch):
    """Shown to fail: `screen` answered with the first result whatever the stores had come to hold."""
    batch, _seen, first = _first_then_longer(world, monkeypatch)
    plan_one = ls.plan_path(STAMP, "c1")
    kept = first.read_bytes(), plan_one.read_bytes()
    code, out = _rescreen(batch)
    assert code == 0 and out["planned"] is True, out
    name = library.result_name(STAMP, "c1", True)
    assert name == f"library-{STAMP}-c1w" and Path(out["path"]).name == f"{name}.json"
    plan = json.loads(ls.plan_path(STAMP, "c1", True).read_text(encoding="utf-8"))
    was = json.loads(first.read_text(encoding="utf-8"))
    assert plan["name"] == name and plan["window"] == library.window(LONG_FIRST, LAST)
    assert plan["window_rule"] == library.STORE_SPAN and plan["source"] == "deep"
    assert plan["earlier"] == {
        "name": was["name"],
        "window": was["window"],
        "replayed": {k: was["replayed"][k] for k in ("first", "last")},
    }
    assert json.loads(Path(out["path"]).read_text(encoding="utf-8"))["earlier"] == plan["earlier"]
    assert (first.read_bytes(), plan_one.read_bytes()) == kept
    got = {r["name"]: r for r in library.results()["results"]}
    assert set(got) == {was["name"], name} and got[name]["earlier"]["name"] == was["name"]
    assert got[was["name"]]["earlier"] is None
    # Its own result answers a second ask, as a screen's does: nothing planned or replayed again.
    counted = library.count()
    code, again = _rescreen(batch)
    assert code == 0 and again["already"] is True and library.count() == counted, again


@pytest.mark.parametrize("case", ["no-earlier-result", "no-longer-window", "first-on-the-long-window"])
def test_a_rescreen_is_refused_before_anything_is_planned_or_counted(world, monkeypatch, case):
    batch, _seen = world
    if case == "no-earlier-result":
        _offering(monkeypatch, (FIRST, "own", False), (LONG_FIRST, "deep", False))
        words = "no earlier result"
    elif case == "no-longer-window":
        _first_then_longer(world, monkeypatch)
        _offering(monkeypatch, (FIRST, "own", False))
        words = "no longer window"
    else:
        run = eg.ab.driver.run
        monkeypatch.setattr(
            eg.ab.driver, "run", lambda *a, book, **k: run(*a, book=book, **k).trades.clear() or book
        )
        _offering(monkeypatch, (FIRST, "own", False), (LONG_FIRST, "deep", False))
        assert _main("screen", "--batch", str(batch), "--candidate", "c1")[0] == 0
        words = "no longer window"
    counted = library.count()
    code, out = _rescreen(batch)
    assert code != 0 and words in out["error"], out
    assert library.count() == counted and not ls.plan_path(STAMP, "c1", True).exists()


def test_a_rescreen_counts_each_point_again_on_its_new_window(world, monkeypatch):
    batch, _seen, _first = _first_then_longer(world, monkeypatch)
    points = library.count()
    assert points > 0
    assert _rescreen(batch)[0] == 0
    assert library.count() == 2 * points, "the same trades on another window are another look"


def test_a_candidate_with_a_readable_point_is_never_rescreened(world, monkeypatch):
    """Shown to fail (mutant `library-rescreen-readable`): a result somebody could read was screened
    again on another window, a second look at a candidate already judged."""
    batch, _seen, first = _first_then_longer(world, monkeypatch, thin=False)
    doc = json.loads(first.read_text(encoding="utf-8"))
    assert any(library.enough(r["trades"], r["sessions"]) for r in doc["rows"]) and library.readable(doc)
    counted = library.count()
    code, out = _rescreen(batch)
    assert code != 0 and "never screened again" in out["error"], out
    assert library.count() == counted and not ls.plan_path(STAMP, "c1", True).exists()
    code, asked = _main("rescreens", "--batch", str(batch), "--candidate", "c1")
    assert code == 0 and asked["candidates"]["c1"]["state"] == ls.REFUSED, asked


def test_rescreens_says_how_each_candidate_stands_and_writes_nothing(world, monkeypatch):
    batch, _seen, _first = _first_then_longer(world, monkeypatch)
    counted = library.count()
    code, asked = _main("rescreens", "--batch", str(batch), "--candidate", "c1", "--candidate", "c9")
    assert code == 0, asked
    assert asked["candidates"]["c1"] == {"state": ls.ELIGIBLE, "window": [LONG_FIRST, LAST], "source": "deep"}
    assert asked["candidates"]["c9"]["state"] == ls.REFUSED
    assert library.count() == counted and not ls.plan_path(STAMP, "c1", True).exists()
    assert _rescreen(batch)[0] == 0
    _, asked = _main("rescreens", "--batch", str(batch), "--candidate", "c1")
    assert asked["candidates"]["c1"] == {"state": ls.SCREENED}


def test_a_rescreens_draft_names_the_sessions_an_earlier_screen_read(world, monkeypatch):
    """Shown to fail: the draft said the held-out part "was never replayed", of days the first screen read."""
    batch, _seen, first = _first_then_longer(world, monkeypatch)
    code, out = _rescreen(batch)
    assert code == 0, out
    was = json.loads(first.read_text(encoding="utf-8"))
    doc = json.loads(Path(out["path"]).read_text(encoding="utf-8"))
    w = doc["window"]
    assert w["split"] <= was["replayed"]["last"], "the fixture's earlier screen read held-out days"
    sample = library.declaration(doc, doc["rows"][0], result_path="x")["sample"]
    assert "never replayed" not in sample
    assert f"{was['name']}) replayed {w['split']}..{was['replayed']['last']} of it" in sample
    assert "was never replayed" in library.declaration(was, was["rows"][0], result_path="x")["sample"]
    # An earlier screen that read none of the held-out part leaves the sentence as it was.
    apart = {
        **doc,
        "earlier": {**doc["earlier"], "replayed": {"first": LONG_FIRST, "last": w["design_last"]}},
    }
    assert "was never replayed" in library.declaration(apart, doc["rows"][0], result_path="x")["sample"]
    # One that replayed no session read none of it either; one from before the span was kept read its
    # design days.
    assert library.earlier_look({**was, "replayed": None})["replayed"] == {"first": None, "last": None}
    none = {**doc, "earlier": library.earlier_look({**was, "replayed": None})}
    assert "was never replayed" in library.declaration(none, doc["rows"][0], result_path="x")["sample"]
    old = library.earlier_look({k: v for k, v in was.items() if k != "replayed"})["replayed"]
    assert old == {"first": was["window"]["first"], "last": was["window"]["design_last"]}


def test_a_signal_rescreens_placebo_runs_by_its_own_name(world, monkeypatch):
    batch, seen = world
    _signal_batch(batch)
    _first_then_longer(world, monkeypatch)
    seen["queued"] = []
    code, out = _rescreen(batch)
    assert code == 0 and out["placebo"] == {"queued": True, "task": 9}, out
    (study, _kind, spec), kw = seen["queued"][0]
    name = library.result_name(STAMP, "c1", True)
    assert (study, kw["step"], spec["args"]) == (
        "library",
        f"{STAMP}-c1w-placebo",
        ["placebo", "--result", name],
    )


@pytest.mark.parametrize(
    ("name", "taken"),
    [("c4", True), ("c4w", True), ("c4a1", True), ("c4a1w", True), ("c4ww", False), ("c4wa1", False),
     ("w", False), ("c4x", False)],
)  # fmt: skip
def test_a_result_name_takes_a_rescreens_and_nothing_else(name, taken):
    assert bool(library.RESULT_NAME.match(f"library-{STAMP}-{name}")) is taken
    with pytest.raises(library.Refused):
        library.result_name(STAMP, "c4w")  # a candidate's id never carries the mark itself


# --------------------------------------------------------------------------- what counts as a trial
def _doc(cid, rows, first=FIRST, last=LAST, rescreen=False):
    name = library.result_name(STAMP, cid, rescreen)
    return Path(f"{name}.json"), {"name": name, "window": {"first": first, "last": last}, "rows": rows}, False


def test_a_point_that_entered_no_session_is_no_trial():
    """Shown to fail: every planned point counted, one that never entered included (#2098)."""
    w, long = library.window(FIRST, LAST), library.window(LONG_FIRST, LAST)
    library.record(STAMP, "c1", {"base": "a", "x=1": "b", "x=2": "c"}, w)
    library.record(STAMP, "c1", {"base": "a", "x=1": "b", "x=2": "c"}, long)
    library.record(STAMP, "c2", {"base": "d"}, w)  # planned, not yet replayed: it counts
    assert library.count() == 7
    first = _doc("c1", [{"id": "base", "trades": 4}, {"id": "x=1", "trades": 0}, {"id": "x=2", "trades": 0}])
    assert library.tried([first]) == 5
    again = _doc("c1", [{"id": "base", "trades": 0}, {"id": "x=1", "trades": 9}, {"id": "x=2", "trades": 0}],
                 first=LONG_FIRST, rescreen=True)  # fmt: skip
    assert library.tried([first, again]) == 3, "a re-screen's idle points are its window's, not the first's"
    assert library.count() == 7, "the ledger keeps every planned row"


def test_points_that_gave_the_same_trades_on_a_window_are_one_trial():
    """Shown to fail: a setting trading exactly as the candidate did counted as a trial of its own."""
    w, long = library.window(FIRST, LAST), library.window(LONG_FIRST, LAST)
    library.record(STAMP, "c1", {"base": "a", "x=1": "b", "x=2": "c"}, w)
    library.record(STAMP, "c2", {"base": "d"}, w)
    library.record(STAMP, "c1", {"base": "a"}, long)
    one = [{"arm": "scout-a", "session": FIRST, "net": 3.0}, {"arm": "scout-a", "session": LAST, "net": -1.0}]
    other = [{**one[0], "net": 4.0}]

    def named(trades, arm):
        return [{**t, "arm": arm} for t in trades]

    first = _doc("c1", [{"id": "base", "trades": 2}, {"id": "x=1", "trades": 2}, {"id": "x=2", "trades": 1}])
    first[1]["trades"] = {"base": one, "x=1": named(one, "scout-a-x=1"), "x=2": other}
    second = _doc("c2", [{"id": "base", "trades": 2}])
    second[1]["trades"] = {"base": named(list(reversed(one)), "scout-b")}
    longer = _doc("c1", [{"id": "base", "trades": 2}], first=LONG_FIRST, rescreen=True)
    longer[1]["trades"] = {"base": one}
    # base, x=1 and c2's base gave the same trades on one window: one trial; x=2 another; the long
    # window's the same trades on other data: a third.
    assert library.count() == 5 and library.tried([first, second, longer]) == 3
    assert library.tried([first]) == 4, "a point not yet replayed counts alone"


def test_results_rank_at_the_count_of_points_that_entered(world, monkeypatch):
    batch, _seen = world
    run = eg.ab.driver.run

    def base_only(chosen, history, days, *, book, **kw):
        book = run(chosen, history, days, book=book, **kw)
        base = next(iter(chosen))  # the candidate as published comes first
        book.trades[:] = [t for t in book.trades if t["arm"] == base]
        return book

    monkeypatch.setattr(eg.ab.driver, "run", base_only)
    monkeypatch.setattr(ls, "suggested", lambda cand: (FIRST, LAST, None, library.SUGGESTED))
    code, out = _main("screen", "--batch", str(batch), "--candidate", "c1")
    assert code == 0, out
    doc = json.loads(Path(out["path"]).read_text(encoding="utf-8"))
    idle = [r["id"] for r in doc["rows"] if not r["trades"]]
    assert idle and len(idle) < len(doc["rows"]), doc["rows"]
    assert library.results()["library_trials"] == library.count() - len(idle) == library.tried()


# --------------------------------------------------------------------------- the kept summaries (#2209)
def _varied(n, mean, session0="2025-01-02", arm="scout-x"):
    nets = _values(n, mean)
    return [{**t, "arm": arm, "net": {"verdict": v}}
            for t, v in zip(_trades(n, 0.0, session0), nets, strict=True)]  # fmt: skip


def _shelve(cid, batch_path, automation, trades, *, licensed=False, rescreen=False, first=FIRST, **extra):
    """One candidate's sealed plan and its written result, made up."""
    name, win = library.result_name(STAMP, cid, rescreen), library.window(first, LAST)
    batch = json.loads(batch_path.read_text(encoding="utf-8"))
    plan = {
        "kind": library.KIND_PLAN,
        "batch": ideafiles.home_path(batch_path),
        "batch_sha256": batch["sha256"],
        "candidate": {"id": cid},
        "arm": automation,
        "grid": {"stop=2": {"axis": "stop", "value": 2, "words": "stop at 2x"}},
    }
    plan["sha256"] = library.sealed(plan)
    library.plan_file(name).parent.mkdir(parents=True, exist_ok=True)
    library.plan_file(name).write_text(json.dumps(plan), encoding="utf-8")
    library.record(STAMP, cid, {point: f"{cid}-{point}" for point in trades}, win)
    doc = {
        "kind": library.KIND_RESULT, "name": name, "batch": plan["batch"], "symbol": "SPY",
        "window": win, "library_trials": 3, "candidate": {"id": cid, "name": f"made-up-{cid}"},
        "rows": [{"id": point, **library.read(mine, win["split"])} for point, mine in trades.items()],
        "trades": trades, **extra,
    }  # fmt: skip
    path = paths.library_dir(licensed) / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


@pytest.fixture
def shelf(managed_home):
    """A made-up library with every kind of file a read opens: a declared candidate with a reasons
    sidecar over the vendor's store, its re-screen, a signal with both controls, an adapted copy, and a
    result whose plan is gone."""
    batch = managed_home / "data" / "advisor" / f"scout-{STAMP}.json"
    batch.parent.mkdir(parents=True)
    cands = [
        {**_batch()["candidates"][0], "id": cid, "automation": auto,
         "trade_sha256": automationkey.spec_sha(auto)}
        for cid, auto in (("c1", ADAPTABLE), ("c2", FILTERED))
    ]  # fmt: skip
    doc = {"kind": library.KIND_BATCH, "candidates": cands, "refused": []}
    doc["sha256"] = library.sealed(doc)
    batch.write_text(json.dumps(doc), encoding="utf-8")
    derived = library.adapted_file(STAMP, "c1a1")
    library.write_adapted(
        derived,
        library.adapted_batch(doc, ideafiles.home_path(batch), cands[0], "monthly", "c1a1", now="now"),
    )
    good, thin = _varied(60, 6.0), _varied(5, 1.0)
    at = types.SimpleNamespace(batch=batch, derived=derived)
    at.c1 = _shelve("c1", batch, ADAPTABLE, {"base": good, "stop=2": thin}, licensed=True,
                    declared=[{"point": "base", "at": "now", "row": {}}])  # fmt: skip
    library.reasons_file(at.c1).write_text(
        json.dumps({"kind": library.KIND_REASONS, "points": {"stop=2": ls.entered({"no_spot": 4})}}),
        encoding="utf-8",
    )
    _shelve("c1", batch, ADAPTABLE, {"base": _varied(70, 5.0), "stop=2": thin}, licensed=True, rescreen=True,
            first="2023-01-03", window_rule=library.STORE_SPAN)  # fmt: skip
    at.c2 = _shelve("c2", batch, FILTERED, {"base": _varied(50, 7.0), "stop=2": good})
    for filtered, control in placebo.CONTROLS.items():
        placebo.file_for(at.c2, filtered=filtered).write_text(
            json.dumps({"kind": control.kind, "arms": {"base": {"answer": placebo.YES}}}), encoding="utf-8"
        )
    _shelve("c1a1", derived, library.adapted(ADAPTABLE, "monthly"), {"base": _varied(40, 4.0)})
    _shelve("c3", batch, ADAPTABLE, {"base": thin})
    library.plan_file(library.result_name(STAMP, "c3")).unlink()
    return at


def _kept_files():
    return sorted(p for lic in (True, False) for p in (paths.library_dir(lic) / summaries.FOLDER).glob("*"))


def _unaided(monkeypatch):
    """The answer worked out from the files, with no summary read or written."""
    with monkeypatch.context() as m:
        m.setattr(summaries, "load", lambda *_a: None)
        m.setattr(summaries, "save", lambda *_a: True)
        return library.results()


def _by_name(answer):
    return {r["name"].removeprefix(f"library-{STAMP}-"): r for r in answer["results"]}


def test_a_read_with_nothing_changed_opens_no_result_and_works_nothing_out_again(shelf, monkeypatch):
    """Shown to fail: with `summaries.load` answering None every result is parsed and worked out."""
    library.results()
    called, opened, read_text = Counter(), [], Path.read_text
    for name in ("traded_alike", "session_values", "automations", "sealed_plan", "_summarize"):
        real = getattr(library, name)
        monkeypatch.setattr(
            library, name, lambda *a, _n=name, _f=real, **k: called.update([_n]) or _f(*a, **k)
        )
    monkeypatch.setattr(
        Path, "read_text", lambda self, *a, **k: opened.append(self) or read_text(self, *a, **k)
    )
    library.results()
    assert not called and len(opened) == 5 and {p.parent.name for p in opened} == {summaries.FOLDER}


def test_the_cold_and_the_warm_read_are_the_answer_worked_out_from_the_files(shelf, monkeypatch):
    """Shown to fail: a figure changed by hand in one summary is in the warm answer."""
    want = _unaided(monkeypatch)
    assert not _kept_files()
    assert library.results() == want and len(_kept_files()) == 5
    assert library.results() == want
    got = _by_name(want)
    assert set(got) == {"c1", "c1w", "c2", "c1a1", "c3"} and want["library_trials"] == library.tried()
    assert got["c1"]["declared"] == ["base"] and got["c1"]["licensed"] and not got["c2"]["licensed"]
    assert got["c1"]["rows"][1]["reasons"] == {"no_spot": 4}
    assert got["c2"]["rows"][0]["placebo_filtered"] == got["c2"]["rows"][0]["placebo"]
    assert got["c1a1"]["rows"][0]["automation"]["expiry"]["monthly"] is True
    assert got["c3"]["automations_refused"] == "its plan cannot be read"
    assert any(r["rank"]["dsr"] for r in got["c1"]["rows"]) and len(want["ranking"]) >= 4
    kept = summaries.file_for(shelf.c2)
    doc = json.loads(kept.read_text(encoding="utf-8"))
    doc["body"]["rows"][0]["row"]["net"] = -1
    kept.write_text(json.dumps(doc), encoding="utf-8")
    assert library.results() != want, "the warm answer is the summaries'"


def _edit(path, change):
    doc = json.loads(path.read_text(encoding="utf-8"))
    change(doc)
    path.write_text(json.dumps(doc), encoding="utf-8")


#: Each file a summary is built from: the file, a change to it, and what the read then says.
CHANGED = {
    "result": (
        lambda at: at.c2,
        lambda d: d.setdefault("declared", []).append({"point": "stop=2"}),
        lambda got: got["c2"]["declared"] == ["stop=2"],
    ),
    "reasons": (
        lambda at: library.reasons_file(at.c1),
        lambda d: d["points"]["stop=2"].update(reasons={"no_chain": 11}),
        lambda got: got["c1"]["rows"][1]["reasons"] == {"no_chain": 11},
    ),
    "placebo": (
        lambda at: placebo.file_for(at.c2),
        lambda d: d["arms"]["base"].update(answer="too few"),
        lambda got: got["c2"]["rows"][0]["placebo"]["answer"] == "too few",
    ),
    "filtered placebo": (
        lambda at: placebo.file_for(at.c2, filtered=True),
        lambda d: d["arms"]["base"].update(answer="too few"),
        lambda got: got["c2"]["rows"][0]["placebo_filtered"]["answer"] == "too few",
    ),
    "plan": (
        lambda at: library.plan_file(at.c2.stem),
        lambda d: d.update(edited=True),
        lambda got: "its plan was changed" in str(got["c2"]["automations_refused"]),
    ),
    "batch": (
        lambda at: at.batch,
        lambda d: d.update(sha256="0"),
        lambda got: "not the one it was planned from" in str(got["c2"]["automations_refused"]),
    ),
    "a copy's batch": (
        lambda at: at.derived,
        lambda d: d.update(sha256="0"),
        lambda got: "not the one it was planned from" in str(got["c1a1"]["automations_refused"]),
    ),
    "a copy's parent batch": (
        lambda at: at.batch,
        lambda d: d.update(edited=True),
        lambda got: "the batch was changed" in str(got["c1a1"]["automations_refused"]),
    ),
}


@pytest.mark.parametrize("which", CHANGED)
def test_a_change_to_any_file_a_summary_is_built_from_shows_at_the_next_read(shelf, monkeypatch, which):
    """Each shown to fail in place: with that one file's stamp brought up to date in the summaries, and
    nothing else, the read still gives the answer from before the change."""
    find, change, shows = CHANGED[which]
    before, path = library.results(), find(shelf)
    assert not shows(_by_name(before))
    _edit(path, change)
    asked = {kept: kept.read_text(encoding="utf-8") for kept in _kept_files()}
    for kept, text in asked.items():
        doc = json.loads(text)
        if ideafiles.home_path(path) in doc["inputs"]:
            doc["inputs"][ideafiles.home_path(path)] = summaries.stamp(path)
            kept.write_text(json.dumps(doc), encoding="utf-8")
    assert library.results() == before, "nothing but this file's stamp notices the change"
    for kept, text in asked.items():
        kept.write_text(text, encoding="utf-8")
    after = library.results()
    assert shows(_by_name(after)) and after == _unaided(monkeypatch)


@pytest.mark.parametrize("which", ["reasons", "placebo", "filtered placebo", "plan"])
def test_a_file_that_appears_after_the_summary_shows_at_the_next_read(shelf, monkeypatch, which):
    """Shown to fail: a summary that keeps no stamp for a file that was not there never looks again."""
    path = CHANGED[which][0](shelf)
    text = path.read_text(encoding="utf-8")
    path.unlink()
    without = library.results()
    path.write_text(text, encoding="utf-8")
    after = library.results()
    assert after != without and after == _unaided(monkeypatch)


def test_a_new_try_moves_the_count_and_every_deflated_sharpe_and_rebuilds_nothing(shelf, monkeypatch):
    """Shown to fail: with the count kept in a summary, the ranks stand still."""
    before = library.results()
    monkeypatch.setattr(library, "_summarize", lambda *_a: pytest.fail("rebuilt"))
    library.record(STAMP, "c9", {f"p{i}": f"other-{i}" for i in range(20)}, library.window(FIRST, LAST))
    after = library.results()
    assert after["library_trials"] == before["library_trials"] + 20

    def dsrs(answer):
        return {(r["result"], r["point"]): r["dsr"] for r in answer["ranking"]}

    was, now = dsrs(before), dsrs(after)
    assert was.keys() == now.keys() and all(now[k] <= was[k] for k in was)
    assert any(now[k] < was[k] for k in was)


@pytest.mark.parametrize("damage", ["not json", "other kind", "a key gone", "another result's", "other code"])
def test_a_summary_that_cannot_be_used_is_built_again(shelf, monkeypatch, damage):
    """Each shown to fail: without that check in `summaries.load` the read uses the summary."""
    want = library.results()
    kept, other = summaries.file_for(shelf.c2), summaries.file_for(shelf.c1)
    good = kept.read_text(encoding="utf-8")
    doc = json.loads(other.read_text(encoding="utf-8") if damage == "another result's" else good)
    doc["body"]["head"]["symbol"] = "planted"
    if damage == "other kind":
        doc["kind"] = "other"
    elif damage == "a key gone":
        del doc["body"]["tried"]
    elif damage == "other code":
        doc["code"] = "0" * 64
    kept.write_text(good[:-20] if damage == "not json" else json.dumps(doc), encoding="utf-8")
    assert library.results() == want and kept.read_text(encoding="utf-8") == good


def test_a_folder_that_takes_no_summary_still_gives_the_whole_answer(shelf, monkeypatch):
    want, tries, write = _unaided(monkeypatch), [], summaries.jsonio.write_json_atomic
    (paths.library_dir(False) / summaries.FOLDER).write_text("in the way", encoding="utf-8")
    (paths.library_dir(True) / summaries.FOLDER).write_text("in the way", encoding="utf-8")
    monkeypatch.setattr(
        summaries.jsonio, "write_json_atomic", lambda *a, **k: tries.append(a) or write(*a, **k)
    )
    assert library.results() == want and len(tries) == 1, "asked once a read, never once a result"


def test_what_was_built_while_a_file_was_held_is_not_kept(shelf, monkeypatch):
    """Shown to fail: with `Inputs.sure` ignored, the read after it still lacks the reasons."""
    want, held, read_text = _unaided(monkeypatch), library.reasons_file(shelf.c1), Path.read_text

    def refused(self, *a, **k):
        if self == held:
            raise PermissionError(self)
        return read_text(self, *a, **k)

    with monkeypatch.context() as m:
        m.setattr(Path, "read_text", refused)
        assert library.results() != want
    assert not summaries.file_for(shelf.c1).exists() and summaries.file_for(shelf.c2).exists()
    assert library.results() == want


def test_a_summary_goes_with_its_result(shelf):
    """Shown to fail: without `summaries.sweep` the summary outlives the result."""
    library.results()
    shelf.c2.unlink()
    assert "c2" not in _by_name(library.results())
    assert not summaries.file_for(shelf.c2).exists() and len(_kept_files()) == 4


def test_a_kept_read_never_loads_the_keyring(shelf):
    """The console starts a fresh interpreter for each read, and the keyring is the slowest thing one can
    load. Only a verb that uses the vendor's key needs it."""
    library.results()
    asked = (
        "import sys; from cherrypick.backtest.__main__ import main; code = main(['library', 'results']); "
        "print([m for m in ('keyring', 'cherrypick.backtest.credential') if m in sys.modules], "
        "file=sys.stderr); "
        "sys.exit(code)"
    )
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)}
    ran = subprocess.run([sys.executable, "-c", asked], env=env, capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    assert json.loads(ran.stdout) == json.loads(json.dumps(library.results(), default=str))
    assert ran.stderr.strip() == "[]"


def test_no_summary_holds_what_depends_on_the_rest_of_the_library(shelf):
    library.results()

    def keys(value):
        if isinstance(value, dict):
            yield from value
        for inner in value.values() if isinstance(value, dict) else value if isinstance(value, list) else ():
            yield from keys(inner)

    for kept in _kept_files():
        held = set(keys(json.loads(kept.read_text(encoding="utf-8"))))
        assert "values" in held and not held & {"dsr", "rank", "ranking", "library_trials"}


def test_a_summary_sits_apart_from_the_results_and_goes_in_a_purge(shelf):
    """Shown to fail: written beside the result, a summary matches the results' own glob."""
    docs = library._docs()
    library.results()
    assert [p for p, _d, _l in library._docs()] == [p for p, _d, _l in docs]
    assert {p.parent for p in _kept_files()} == {
        paths.library_dir(lic) / summaries.FOLDER for lic in (True, False)
    }
    listed = {f["path"] for f in purge.plan({"vendor": {"name": "made-up"}}, derived=True)["listing"]}
    for kept in _kept_files():
        assert (str(kept) in listed) is kept.is_relative_to(paths.results_dir())
    assert str(summaries.file_for(shelf.c1)) in listed
