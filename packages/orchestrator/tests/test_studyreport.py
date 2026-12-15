"""The study report reads result files into arms, measures and plain words. Every figure here is
invented: real results are licensed and never leave the home."""

from __future__ import annotations

import pytest

from cherrypick.orchestrator import studyreport as sr


def _meic_file(window: str, gated_both_t: float = 3.0) -> dict:
    # The MEIC study shape: a reference block and arms each with own figures and a paired difference.
    return {
        "window": window,
        "provisional": True,
        "reference": {"base": {"mean_net": 10.0, "t": 2.5, "trades": 90, "n": 100}},
        "arms": {
            "wide": {
                "own": {"mean_net": 12.0, "t": 2.1, "trades": 40, "n": 100},
                "vs_base": {"mean": 2.0, "t": 0.5, "n": 100, "p": 0.3},
                "vs_base_both_entered": {"mean": 20.0, "t": gated_both_t, "n": 40, "p": 0.001},
                "per_risk": {"arm": 0.02, "base": 0.03},
                "verdict": "fail",
            },
        },
        "coverage": {"wide": {"mean": 1.0}},  # a working block, never an arm
    }


def test_arms_reads_own_figures_paired_difference_and_works_out_the_rest():
    rows = {r["arm"]: r for r in sr.arms(_meic_file("design"), "study-design.json")}
    assert set(rows) == {"base", "wide"}
    wide = rows["wide"]
    assert wide["window"] == "design" and wide["mean"] == 12.0 and wide["n"] == 40
    assert wide["paired"]["mean"] == 2.0 and wide["paired_vs"] == "base"
    assert wide["paired_both"]["t"] == 3.0
    assert wide["entry_rate"] == 0.4
    # Net per session counts the 60 sessions with no entry at zero: 12 x 100 / 40 a trade.
    assert wide["net_per_trade"] == 30.0 and wide["net_per_trade_derived"] is True
    assert (wide["per_risk"], wide["per_risk_base"]) == (0.02, 0.03)


def test_arms_reads_design_and_holdout_inside_one_arm_and_a_bootstrap_cell():
    data = {
        "arms": {"a": {"design": {"mean": -5.0, "n": 50}, "holdout": {"mean": -7.0, "n": 20}}},
        "cells": {"c/gated": {"design": {"boot": {"mean": 3.0, "p": 0.4}}, "verdict": "FAIL"}},
    }
    rows = {(r["arm"], r["window"]): r for r in sr.arms(data, "results.json")}
    assert rows[("a", "design")]["mean"] == -5.0 and rows[("a", "holdout")]["mean"] == -7.0
    assert rows[("c/gated", "design")]["mean"] == 3.0 and rows[("c/gated", "design")]["verdict"] == "fail"


def test_an_unknown_shape_yields_no_rows_never_a_guess():
    assert sr.arms({"verdict": "pass", "summary": {"x": {"mean": 1.0}}, "rows": [1, 2]}, "x.json") == []
    assert sr.arms([], "x.json") == []


def test_final_words_keep_a_design_fail_and_let_the_holdout_confirm_a_pass():
    words = sr.final_words(
        [
            ("a", "design", "fail"),
            ("a", "holdout", "pass"),  # a holdout never rescues a design failure
            ("b", "design", "pass"),
            ("b", "holdout", "fail"),
            ("c", "design", "pass"),
            (None, "whole", "no verdict"),
        ]
    )
    assert words == {"a": "fail", "b": "fail", "c": "pass", None: "no verdict"}


def test_reading_names_an_arm_that_trades_better_but_trades_less():
    rows = sr.arms(_meic_file("design"), "study-design.json")
    kinds = [p["kind"] for p in sr.reading({}, rows, [], [])]
    assert "trades_less" in kinds and "entries" in kinds and "risk" in kinds
    # Not said when the both-entered difference is no stronger than the overall one.
    rows = sr.arms(_meic_file("design", gated_both_t=0.4), "study-design.json")
    assert "trades_less" not in [p["kind"] for p in sr.reading({}, rows, [], [])]


def test_reading_leads_with_the_registers_decision_and_labels_the_file_words():
    rows = sr.arms(_meic_file("holdout"), "study-holdout.json")
    paras = sr.reading({"outcome": "wide passes"}, rows, [], [])
    assert paras[0] == {"kind": "decision", "text": "**Decision (the register):** wide passes"}
    tally = next(p["text"] for p in paras if p["kind"] == "tally")
    assert tally.startswith("**As the study's files wrote them:**") and "the decision stands" in tally


def test_report_offers_only_the_measures_it_has_and_the_gates_it_uses():
    rep = sr.report(
        {"title": "the stabilization gate", "queue": {"tasks": []}},
        [{"name": "study-design.json", "data": _meic_file("design")}],
    )
    assert [m["key"] for m in rep["measures"]] == [
        "paired",
        "paired_both",
        "mean",
        "net_per_trade",
        "per_risk",
        "entry_rate",
    ]
    assert [g["key"] for g in rep["gates"]] == ["stabilization"]
    # The file still says provisional, as a run written while history waited on validation does; only
    # the register's outcome decides, and this row's says nothing of the kind.
    assert _meic_file("design").get("provisional") is True
    assert rep["provisional"] is False and rep["windows"] == ["design"]
    declared = sr.report(
        {"title": "t", "outcome": "provisional by declaration: item 73 read it", "queue": {"tasks": []}},
        [{"name": "study-design.json", "data": _meic_file("design")}],
    )
    assert declared["provisional"] is True
    assert any(p["kind"] == "provisional" and "outcome says why" in p["text"] for p in declared["reading"])
    bare = sr.report({"title": "x"}, [{"name": "results.json", "data": {"arms": {"a": {"mean": 1.0}}}}])
    assert [m["key"] for m in bare["measures"]] == ["mean"] and bare["gates"] == []


def test_a_failed_step_counts_until_a_later_run_of_it_is_done():
    tasks = [
        {"step": "study", "status": "failed", "finished_at": "2026-01-02T10:00:00"},
        {"step": "fetch", "status": "failed", "finished_at": "2026-01-01T10:00:00"},
        {"step": "fetch", "status": "done", "finished_at": "2026-01-01T12:00:00"},
    ]
    assert sr.failed_steps(tasks) == ["study"]


def test_a_retry_named_with_a_number_clears_its_steps_failures():
    tasks = [
        {"step": "study", "status": "failed", "finished_at": "2026-01-02T10:00:00"},
        {"step": "study-2", "status": "failed", "finished_at": "2026-01-02T11:00:00"},
        {"step": "study-3", "status": "done", "finished_at": "2026-01-02T12:00:00"},
        {"step": "fetch-oi", "status": "failed", "finished_at": "2026-01-02T13:00:00"},
    ]
    assert sr.failed_steps(tasks) == ["fetch-oi"]
    assert sr.step_base("fetch-chains-12") == "fetch-chains" and sr.step_base("study") == "study"


def test_a_tests_estimate_is_read_as_its_figure():
    data = {"tests": {"call|rank": {"n": 40, "estimate": 0.06, "p": 0.001, "decision": "pass"}}}
    row = sr.arms(data, "design.json")[0]
    assert (row["arm"], row["window"], row["mean"], row["n"], row["verdict"]) == (
        "call|rank",
        "design",
        0.06,
        40,
        "pass",
    )


def test_digest_lists_recent_studies_with_counts_and_skips_data_checks():
    rows = [
        {
            "id": 2,
            "study": "item2",
            "title": "t",
            "status": "declared",
            "results": [
                {"name": "validation.json", "present": True, "modified": "2026-01-05T09:00:00",
                 "verdicts": [{"arm": None, "verdict": "pass"}]},
                {"name": "results.json", "present": True, "modified": "2026-01-05T10:00:00",
                 "verdicts": [{"arm": "verdict", "verdict": "no verdict"},
                              {"arm": "why", "verdict": "0 trades"}]},
            ],
            "queue": {"tasks": []},
        },
        {"id": 1, "study": "item1", "title": "old", "results": [
            {"name": "results.json", "present": True, "modified": "2025-12-01T10:00:00", "verdicts": []}]},
    ]  # fmt: skip
    d = sr.digest(rows, "2026-01-01")
    assert [s["id"] for s in d["studies"]] == [2]
    assert d["studies"][0]["tally"] == {"pass": 0, "fail": 0, "no_verdict": 1}
    assert d["totals"] == {"pass": 0, "fail": 0, "no_verdict": 1} and d["no_reading"] == []


def test_window_files_are_told_from_working_files():
    assert sr.is_window_file("study-design-2022-05-16-2025-06-30.json")
    assert sr.is_window_file("holdout.json")
    assert not sr.is_window_file("design.version.json")
    assert not sr.is_window_file("chain_requests_SPY.json")
    assert not sr.is_window_file("coverage.json")


def _kinds(advice: list[dict]) -> list[str]:
    assert all(a["kind"] in sr.ADVICE_KINDS and a["text"] and a["why"] for a in advice)
    return [a["kind"] for a in advice]


def test_advice_proposes_a_tick_by_tick_fallback_for_an_arm_that_trades_better_but_less():
    own = sr.arms(_meic_file("design"), "study-design.json")
    adv = sr.advice({}, own, [], [])
    fallback = [a for a in adv if a["kind"] == "new_study"]
    assert len(fallback) == 1 and "**wide**" in fallback[0]["text"] and "tick by tick" in fallback[0]["text"]
    # More dollars, less per dollar of buying power: never adopted on dollars alone.
    assert any(a["kind"] == "ruleset" and "equal buying power" in a["text"] for a in adv)
    weak = sr.arms(_meic_file("design", gated_both_t=0.4), "study-design.json")
    assert "new_study" not in _kinds(sr.advice({}, weak, [], []))


def test_advice_rereads_a_design_pass_that_missed_and_defers_to_the_register():
    verdicts = [
        {"arm": "a", "verdict": "pass", "file": "study-design.json"},
        {"arm": "a", "verdict": "fail", "file": "study-holdout.json"},
    ]
    adv = sr.advice({"outcome": "a passes"}, [], verdicts, [])
    reread = next(a for a in adv if a["kind"] == "reread")
    assert "**a**" in reread["text"] and "the register's outcome decides" in reread["why"]
    assert "ruleset" not in _kinds(adv)  # a holdout miss is no candidate


def test_advice_on_a_module_rule_that_fails_everywhere_names_the_retirement_call():
    verdicts = [{"arm": a, "verdict": "fail", "file": "results.json"} for a in ("x", "y")]
    adv = sr.advice({"title": "The calendars module's own rule at real quotes"}, [], verdicts, [])
    assert any("retiring or redesigning" in a["text"] for a in adv)
    other = sr.advice({"title": "A new entry filter"}, [], verdicts, [])
    assert not any("retiring" in a["text"] for a in other)


def test_advice_treats_one_pass_in_a_big_grid_as_a_lead_and_asks_to_record_a_written_verdict():
    verdicts = [{"arm": f"c{i}", "verdict": "fail", "file": "results.json"} for i in range(11)]
    verdicts.append({"arm": "c99", "verdict": "pass", "file": "results.json"})
    adv = sr.advice({"status": "declared"}, [], verdicts, [])
    assert _kinds(adv) == ["new_study", "register"]
    assert "**c99**" in adv[0]["text"]


def test_advice_for_a_study_with_nothing_to_read_or_a_failed_step():
    assert _kinds(sr.advice({}, [], [], [])) == ["data"]
    assert _kinds(sr.advice({}, [], [], ["study"])) == ["rerun"]
    nothing = [{"arm": None, "verdict": "no verdict", "file": "results.json", "why": "0 trades"}]
    assert _kinds(sr.advice({}, [], nothing, [])) == ["data"]


def test_an_arms_scorecard_rides_through_on_its_row():
    card = {
        "stats": {"total_pl": 120.0, "max_drawdown": 40.0, "return_on_dd": 3.0},
        "insights": [{"key": "longest_drawdown", "text": "Longest drawdown lasted 9 days.", "flag": False}],
    }
    data = {
        "arms": {
            "a": {"design": {"mean": 2.0, "n": 60, "scorecard": card}},
            "b": {"mean": 1.0, "n": 30, "scorecard": card},
            "c": {"mean": 1.0, "n": 30, "scorecard": {"stats": "not a table"}},
        }
    }
    rows = {r["arm"]: r for r in sr.arms(data, "results.json")}
    assert rows["a"]["scorecard"] == card and rows["b"]["scorecard"] == card
    assert "scorecard" not in rows["c"], "another shape is left out, never guessed at"
    # The scorecard's own numbers are never read as the arm's figures.
    assert rows["a"]["mean"] == 2.0 and rows["b"]["n"] == 30


def _seen_files():
    return [
        {
            "name": "results.json",
            "data": {
                "arms": {"a": {"design": {"mean": -5.0, "n": 50}, "holdout": {"mean": 9.0, "n": 20}}},
                "reported": {"a": {"mean": 3.0, "n": 70}},
                "verdict": {"a": "fail"},
            },
        },
        {"name": "holdout.json", "data": {"verdict": {"a": "pass"}}},
    ]


def test_a_study_whose_holdout_was_seen_shows_its_design_rows_only_and_says_why():
    row = {"title": "t", "queue": {"tasks": []}, "holdout_seen": {"on": "2026-11-30", "why": "reported"}}
    rep = sr.report(row, _seen_files())
    assert {r["window"] for r in rep["arms"]} == {"design"}, "no holdout row, no whole-sample row"
    assert rep["windows"] == ["design"]
    assert all(v["file"] != "holdout.json" for v in rep["verdicts"]), "nor a holdout file's word"
    assert rep["reading"][0]["kind"] == "holdout_seen"
    assert not any("holdout" in p["text"].lower() and "9" in p["text"] for p in rep["reading"])


def test_a_marked_study_with_only_whole_sample_figures_charts_nothing_and_says_so():
    # A whole-sample figure blends the holdout in, so it goes too; the reading says why the tab is empty.
    row = {"title": "t", "queue": {"tasks": []}, "holdout_seen": {"on": "2026-11-30", "why": "reported"}}
    rep = sr.report(row, [{"name": "results.json", "data": {"reported": {"a": {"mean": 3.0, "n": 70}}}}])
    assert rep["arms"] == [] and rep["windows"] == []
    assert "nothing is charted" in rep["reading"][0]["text"]


def test_an_unmarked_study_still_shows_its_holdout():
    rep = sr.report({"title": "t", "queue": {"tasks": []}}, _seen_files())
    assert {r["window"] for r in rep["arms"]} == {"design", "holdout", "whole"}
    assert any(v["file"] == "holdout.json" for v in rep["verdicts"])
    assert all(p["kind"] != "holdout_seen" for p in rep["reading"])


# --------------------------------------------------------------------------- the long run (#1770)


def _long_run(**over) -> dict:
    year = {
        "year": 2022,
        "sessions": {"weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri"], "from": "2022-05-03", "to": None},
        "n": 120,
        "net": -310.5,
        "drawdown": -900.0,
        "market": "falling, volatile",
    }
    table = {
        "years": [year],
        "all": {
            "years": 1,
            "n": 120,
            "net": -310.5,
            "drawdown": -900.0,
            "from": "2022-01-03",
            "to": "2022-12-30",
        },
        "left_out": [{"from": "2023-01-01", "before": None}],
        **over,
    }
    return {"reported": "beside the verdict, never judged", "market": "SPY", "arms": {"wide": table}}


def test_each_files_long_run_comes_through_as_the_study_wrote_it():
    rep = sr.report(
        {"title": "t", "queue": {"tasks": []}}, [{"name": "results.json", "data": {"long_run": _long_run()}}]
    )
    assert rep["long_run"] == [
        {
            "file": "results.json",
            "arms": [
                {
                    "arm": "wide",
                    "years": [
                        {
                            "year": 2022,
                            "span": "from May",
                            "n": 120,
                            "net": -310.5,
                            "drawdown": -900.0,
                            "market": "falling, volatile",
                            "against": None,
                        }
                    ],
                    "all": {"years": 1, "n": 120, "net": -310.5, "drawdown": -900.0, "against": None},
                    "left_out": [{"from": "2023-01-01", "before": None}],
                }
            ],
            "bills": None,
        }
    ]
    assert rep["arms"] == [], "the long run is never read as a table of arms"


@pytest.mark.parametrize(
    "bills, against",
    [
        ({"held": True, "counted": True, "hard": False}, {"words": "held", "held": True}),
        ({"held": False, "counted": True, "hard": False}, {"words": "fell short", "held": False}),
        ({"held": True, "counted": True, "hard": True}, {"words": "held, a hard year", "held": True}),
        ({"held": False, "counted": True, "hard": True}, {"words": "fell short, a hard year", "held": False}),
        ({"held": True, "counted": False, "hard": False}, {"words": "too few trades", "held": None}),
        ({"held": 1, "counted": True, "hard": False}, None),
        ({"held": True, "counted": True}, None),
        (None, None),
    ],
)
def test_each_year_of_a_yearly_study_is_worded_against_bills(bills, against):
    assert sr.against_year(bills) == against


@pytest.mark.parametrize(
    "bills, against",
    [
        (
            {"counted": 7, "held": 5, "majority": True, "hard": 0, "hard_held": 0},
            {"words": "held in 5 of 7", "held": True},
        ),
        (
            {"counted": 6, "held": 3, "majority": False, "hard": 2, "hard_held": 1},
            {"words": "held in 3 of 6; 1 of 2 hard", "held": False},
        ),
        (
            {"counted": 0, "held": 0, "majority": False, "hard": 0, "hard_held": 0},
            {"words": "no year counted", "held": None},
        ),
        ({"counted": 7, "held": True, "majority": True, "hard": 0, "hard_held": 0}, None),
        ({"counted": 7, "held": 5, "majority": True, "hard": 0}, None),
        ({"counted": 7, "held": 5, "majority": "yes", "hard": 0, "hard_held": 0}, None),
    ],
)  # fmt: skip
def test_the_whole_run_of_a_yearly_study_is_held_in_n_of_its_counted_years(bills, against):
    assert sr.against_all(bills) == against


def test_a_yearly_studys_long_run_carries_its_words_and_its_baseline():
    block = _long_run()
    block["arms"]["wide"]["years"][0]["bills"] = {"held": False, "counted": True, "hard": True}
    block["arms"]["wide"]["all"]["bills"] = {
        "counted": 1,
        "held": 0,
        "majority": False,
        "hard": 1,
        "hard_held": 0,
    }
    block["bills"] = {"baseline": "control", "min_trades": 20}
    (table,) = sr.report(
        {"title": "t", "queue": {"tasks": []}}, [{"name": "r.json", "data": {"long_run": block}}]
    )["long_run"]
    (arm,) = table["arms"]
    assert arm["years"][0]["against"] == {"words": "fell short, a hard year", "held": False}
    assert arm["all"]["against"] == {"words": "held in 0 of 1; 0 of 1 hard", "held": False}
    assert table["bills"] == {"baseline": "control", "min_trades": 20}
    for bad in (
        {"baseline": "control", "min_trades": True},
        {"baseline": 5, "min_trades": 20},
        {"min_trades": 20},
    ):
        block["bills"] = bad
        (table,) = sr.report(
            {"title": "t", "queue": {"tasks": []}}, [{"name": "r.json", "data": {"long_run": block}}]
        )["long_run"]
        assert table["bills"] is None, bad


@pytest.mark.parametrize(
    "cover, words",
    [
        ({"weekdays": ["Mon", "Wed", "Fri"]}, ""),
        ({"weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri"], "from": "2022-05-03"}, "from May"),
        ({"weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri"]}, ""),
        ({"weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri"], "to": "2026-12-04"}, "to Dec 4"),
        ({"weekdays": ["Mon", "Wed", "Fri"], "to": "2026-12-04"}, "to Dec 4"),
        (
            {"weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri"], "from": "2026-03-02", "to": "2026-12-04"},
            "from Mar to Dec 4",
        ),
    ],
)
def test_a_year_says_only_where_its_coverage_starts_or_stops(cover, words):
    assert sr.span_words(cover) == words


def test_a_file_without_a_long_run_or_with_one_it_cannot_read_gives_none():
    files = [
        {"name": "old.json", "data": {"arms": {"a": {"mean": 1.0, "n": 9}}}},
        {"name": "odd.json", "data": {"long_run": {"arms": ["not", "a", "table"]}}},
        {"name": "empty.json", "data": {"long_run": _long_run(years=[{"year": "2022", "net": 1.0}])}},
        {"name": "list.json", "data": ["not a dict"]},
    ]
    assert sr.report({"title": "t", "queue": {"tasks": []}}, files)["long_run"] == []


def test_a_study_whose_holdout_was_seen_keeps_only_its_design_files_long_run():
    files = [
        {"name": "design.json", "data": {"long_run": _long_run()}},
        {"name": "holdout.json", "data": {"long_run": _long_run()}},
        {"name": "results.json", "data": {"long_run": _long_run()}},
    ]
    row = {"title": "t", "queue": {"tasks": []}, "holdout_seen": {"on": "2026-11-30", "why": "reported"}}
    assert [t["file"] for t in sr.report(row, files)["long_run"]] == ["design.json"]
    assert len(sr.report({"title": "t", "queue": {"tasks": []}}, files)["long_run"]) == 3


def test_a_long_run_holding_figures_is_never_charted_as_arms():
    # A table whose arms carry a mean is still the long run, not a table of arms.
    block = {"arms": {"wide": {"mean": 3.0, "n": 40, "years": [], "all": {"net": 1.0}}}}
    rep = sr.report(
        {"title": "t", "queue": {"tasks": []}}, [{"name": "results.json", "data": {"long_run": block}}]
    )
    assert rep["arms"] == []


def test_the_long_run_keeps_only_what_it_can_read():
    block = _long_run(
        years=[
            {"year": 2021, "net": "12"},
            {"year": 2022, "net": 5.0, "market": 7, "sessions": "Mon"},
            {"year": 2023, "net": 1.0, "sessions": {"weekdays": ["Mon", "Tue", "Wed", "Thu"]}},
        ],
        all={"net": 6.0},
        left_out=[{"from": "2024-01-01", "before": "2025-01-01"}, "not a part"],
    )
    table = sr.long_run([{"name": "results.json", "data": {"long_run": block}}])[0]["arms"][0]
    assert [(y["year"], y["span"], y["market"]) for y in table["years"]] == [
        (2022, "", None),
        (2023, "", None),
    ]
    assert table["all"] == {"years": 2, "n": None, "net": 6.0, "drawdown": None, "against": None}
    assert table["left_out"] == [{"from": "2024-01-01", "before": "2025-01-01"}]
    assert sr.long_run([{"name": "r.json", "data": {"long_run": _long_run(all={"net": "6"})}}]) == []


@pytest.mark.parametrize("bad", ["2024", "2024-13-01", "May", 20240501, None])
def test_a_coverage_date_it_cannot_read_is_left_out_of_the_words_not_a_crash(bad):
    cover = {"weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri"], "from": bad, "to": bad}
    assert sr.span_words(cover) == ""
    block = _long_run(years=[{"year": 2022, "net": 1.0, "sessions": cover}], all={"net": 1.0})
    assert (
        sr.long_run([{"name": "r.json", "data": {"long_run": block}}])[0]["arms"][0]["years"][0]["span"] == ""
    )


def test_a_year_with_no_weekdays_and_a_start_reads_cleanly():
    assert sr.span_words({"weekdays": [], "from": "2022-05-03"}) == "from May"
    assert sr.span_words({"weekdays": [], "to": "2022-12-30"}) == "to Dec 30"


def test_a_year_that_is_true_or_false_is_not_a_year_and_an_empty_left_out_part_is_dropped():
    block = _long_run(
        years=[{"year": True, "net": 1.0}, {"year": 2022, "net": 2.0}],
        left_out=[{}, {"from": "May", "before": None}, {"from": "May", "before": "2020-01-01"}],
    )
    table = sr.long_run([{"name": "r.json", "data": {"long_run": block}}])[0]["arms"][0]
    assert [y["year"] for y in table["years"]] == [2022]
    assert table["left_out"] == [{"from": None, "before": "2020-01-01"}]


# --------------------------------------------------------------------------- observations
OBS = {"replays": {"r_hold": {"study": "item9220", "arm": "hold"}}, "already_read": "item9220's design part"}


@pytest.mark.parametrize(
    "first,lasts,withheld",
    [
        ("2021-06-01", {"r_hold": "2020-11-20"}, False),
        ("2020-06-01", {"r_hold": "2020-11-20"}, True),
        ("2020-11-20", {"r_hold": "2020-11-20"}, True),
        (None, {"r_hold": "2020-11-20"}, True),
        ("2021-06-01", None, True),
        ("2021-06-01", {}, False),
    ],
)
def test_guard_an_observation_past_its_replayed_studys_split_is_withheld(first, lasts, withheld):
    # Guard 11c. Mutant: never withhold; the replay's rows past item9220's first split then report.
    assert sr.replay_withheld(OBS, {"item9220": first}, lasts) is withheld


def test_an_observation_without_replays_is_never_withheld():
    assert sr.observation_of([{"name": "results.json", "data": {"observation": {"replays": {}}}}]) == {
        "replays": {}
    }
    assert sr.replay_withheld({"replays": {}}, {}, None) is False
    assert sr.observation_of([{"name": "results.json", "data": {"arms": {}}}]) is None


def _obs_home(tmp_path, first_split, last):
    import json

    research = tmp_path / "data" / "backtest" / "results" / "research"
    (research / "item9220").mkdir(parents=True)
    (research / "item9220" / "results.json").write_text(
        json.dumps({"rule": {"splits": [first_split] if first_split else []}}), encoding="utf-8"
    )
    obs = research / "item9221"
    obs.mkdir()
    (obs / "results.json").write_text(
        json.dumps({"rule": {"splits": []}, "observation": OBS, "arms": {"r_hold": {"n": 1}}}),
        encoding="utf-8",
    )
    rows = [{"windows": []}, {"date": last, "arm": "r_hold", "fill": "model", "window": "read"}]
    (obs / "trades.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return obs / "results.json"


@pytest.mark.parametrize("first_split,withheld", [("2020-06-01", True), ("2021-06-01", False), (None, True)])
def test_the_report_command_withholds_an_observation_past_a_split(
    monkeypatch, capsys, tmp_path, first_split, withheld
):
    import json
    from types import SimpleNamespace

    from cherrypick.core import home as core_home

    from cherrypick import cli

    result = _obs_home(tmp_path, first_split, "2020-11-20")
    row = {
        "study": "item9221",
        "status": "observation",
        "results": [{"name": "results.json", "path": str(result)}],
    }

    def read(path):
        return json.loads(open(path, encoding="utf-8").read()), None

    monkeypatch.setattr(core_home, "home", lambda: tmp_path)
    monkeypatch.setattr(cli, "_board", lambda cfg=None: ({"rows": [row]}, read))
    monkeypatch.setattr(cli, "_licensed_while_closed", lambda: None)
    args = SimpleNamespace(study="item9221", since=None)
    if withheld:
        with pytest.raises(SystemExit):
            cli.cmd_study_report(args)
        assert json.loads(capsys.readouterr().out) == {"ok": False, "error": sr.OBS_WITHHELD}
    else:
        cli.cmd_study_report(args)
        assert json.loads(capsys.readouterr().out)["ok"] is True


BANDS = {
    "rows": [
        {"band": "low", "top": 18.0, "n": 40, "net": 120.5, "mean": 3.0125, "t": 2.4},
        {"band": "elevated", "top": 25.0, "n": 12, "net": -30.0, "mean": -2.5, "t": None},
        {"band": "high", "top": 35.0, "n": 0},
        {"band": "crisis", "top": None, "n": 0},
    ]
}
REFERENCE = {
    "bar": 2.0,
    "ratio": 1.4,
    "market": {"symbol": "SPY", "from": "2022-01-03", "to": "2022-12-30", "weeks": 51, "ratio": 3.4},
}


def _arm_of(block: dict) -> dict:
    rep = sr.report({"title": "t", "queue": {"tasks": []}}, [{"name": "r.json", "data": {"long_run": block}}])
    return rep["long_run"][0]["arms"][0]


def test_the_band_rows_and_the_tail_reference_come_through_as_written():
    arm = _arm_of(_long_run(bands=BANDS, tail_reference=REFERENCE))
    assert arm["bands"] == {"rows": BANDS["rows"], "words": None}
    assert arm["tail_reference"] == {
        "bar": 2.0, "ratio": 1.4, "why": None,
        "market": {"symbol": "SPY", "from": "2022-01-03", "to": "2022-12-30", "weeks": 51, "ratio": 3.4,
                   "words": None},
    }  # fmt: skip


def test_words_stand_in_for_a_figure_the_study_could_not_give():
    words = {"words": "no Cboe VIX history in the market files", "rows": []}
    market = {"symbol": "SPY", "from": "2022-01-03", "to": "2022-12-30", "words": "SPY lost"}
    ref = {"bar": 1.0, "ratio": None, "why": "40 trades, under 100", "market": market}
    arm = _arm_of(_long_run(bands=words, tail_reference=ref))
    assert arm["bands"] == {"rows": [], "words": "no Cboe VIX history in the market files"}
    assert arm["tail_reference"]["ratio"] is None and arm["tail_reference"]["why"] == "40 trades, under 100"
    assert arm["tail_reference"]["market"]["ratio"] is None
    assert arm["tail_reference"]["market"]["words"] == "SPY lost"


@pytest.mark.parametrize(
    "bands, reference",
    [(["not", "a", "block"], "nor this"), ({"rows": [{"band": 3, "n": "x"}]}, {"bar": "two"}), (None, None)],
)
def test_a_block_it_cannot_read_is_dropped_and_the_arm_kept(bands, reference):
    arm = _arm_of(_long_run(bands=bands, tail_reference=reference))
    assert arm["arm"] == "wide" and "bands" not in arm and "tail_reference" not in arm


def test_a_file_written_before_the_split_reads_as_it_did():
    assert "bands" not in _arm_of(_long_run()) and "tail_reference" not in _arm_of(_long_run())
