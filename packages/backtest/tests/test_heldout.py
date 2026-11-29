"""One Builder run's held-out part is spent by every tool that reads it (#1548): a use by the settings
grid shows on the idea search's results for the same run, and the other way round, and never on a
result of another run."""

from __future__ import annotations

import json

from test_exitgrid import stored  # noqa: F401  (the fixture)

from cherrypick.backtest import gridfiles, heldout, ideafiles

RUN = "builder-fly-2611161730"
GRID = "grid-fly-2611181000"


def _idea_result(own, name: str, run: str, uses: list[dict]) -> None:
    doc = {"name": name, "automation": "fly", "run": run, "split": "2025-08-01", "rows": [], "declared": [],
           "held_out_uses": uses, "generated_at": "2026-11-18T09:00:00"}  # fmt: skip
    (own / f"{name}.json").write_text(json.dumps(doc), encoding="utf-8")


def test_a_grid_test_is_counted_on_the_idea_searches_of_the_same_run(stored):  # noqa: F811
    _idea_result(stored, "ideas-fly-2611180900", RUN, [])
    _idea_result(stored, "ideas-fly-2611180930", "builder-fly-2611011730", [])
    gridfiles.declare("fly", GRID, "good")
    assert gridfiles.holdout("fly", GRID, "good", {})["run_uses"] == 1

    same = ideafiles.search_result("fly", "ideas-fly-2611180900")
    assert same["held_out_used"] == 1 and same["held_out_used_here"] == 0
    assert same["held_out_by_tool"] == {"ideas": 0, "grid": 1, "variants": 0}
    other = ideafiles.search_result("fly", "ideas-fly-2611180930")
    assert other["held_out_used"] == 0, "another run's held-out part is its own"


def test_an_idea_test_is_counted_on_the_grid_and_in_its_own_answer(stored):  # noqa: F811
    _idea_result(stored, "ideas-fly-2611180900", RUN, [{"idea": "vix=0", "at": "2026-11-18T09:30:00"}])
    grid = gridfiles.grid_result("fly", GRID)
    assert grid["held_out_used"] == 1 and grid["held_out_used_here"] == 0
    gridfiles.declare("fly", GRID, "good")
    read = gridfiles.holdout("fly", GRID, "good", {})
    assert read["uses"] == 1 and read["run_uses"] == 2
    assert [u["tool"] for u in heldout.uses(RUN)] == ["ideas", "grid"], "oldest first"
    assert gridfiles.grids("fly")["grids"][0]["held_out_used"] == 2


def test_a_run_nobody_tested_reads_zero_and_an_unreadable_result_is_counted_as_such(stored):  # noqa: F811
    assert heldout.count(RUN) == {
        "total": 0,
        "by_tool": {"ideas": 0, "grid": 0, "variants": 0},
        "unreadable": 0,
    }
    (stored / "ideas-fly-2611180800.json").write_text("{not json", encoding="utf-8")
    assert heldout.count(RUN)["unreadable"] == 1, "a result it cannot read makes the count a floor"
    assert gridfiles.grid_result("fly", GRID)["held_out_unreadable"] == 1
    assert heldout.count("")["total"] == 0


def test_a_listing_reads_the_results_once_not_once_per_result(stored, monkeypatch):  # noqa: F811
    for i in range(5):
        _idea_result(stored, f"ideas-fly-26111809{i:02d}", RUN, [])
    calls = []
    real = heldout.index
    monkeypatch.setattr(heldout, "index", lambda: calls.append(1) or real())
    # (the fixture serves both directories from one, so each listing names every result twice)
    assert len(ideafiles.searches("fly")["searches"]) >= 5 and len(calls) == 1
    assert gridfiles.grids("fly")["grids"] and len(calls) == 2
