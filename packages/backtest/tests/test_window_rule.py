"""Where every tool cuts a history into parts, pinned (#1772): a split date is the first day of the part
after it, a split is fixed a share of the way through a span in calendar days, and the runner's windows
are closed intervals. Each reader of a cut is held to the same answer here, so folding them into one
rule changes no output."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from cherrypick.backtest import (
    exitgrid,
    ideafiles,
    ideasearch,
    library,
    placebo,
    runner,
    splitrule,
    variantgrid,
)
from cherrypick.backtest.study import rule

SPLIT = "2026-07-18"
DAYS = ["2026-07-16", "2026-07-17", "2026-07-18", "2026-07-19"]


def test_a_split_day_opens_the_part_after_it():
    assert [rule.part_of(d, [SPLIT]) for d in DAYS] == [0, 0, 1, 1]
    assert [rule.part_of(d, ["2025-01-01", SPLIT]) for d in ["2024-12-31", "2025-01-01", SPLIT]] == [0, 1, 2]
    assert [placebo.part_of(d, SPLIT) for d in DAYS] == ["design", "design", "holdout", "holdout"]
    assert placebo.part_of("2099-01-01", None) == "design", "no split: every day is design"
    with pytest.raises(TypeError):
        rule.part_of(SPLIT, SPLIT)


def test_cut_puts_each_row_in_its_part_by_entry_date():
    rows = [{"date": d, "n": i} for i, d in enumerate(reversed(DAYS))]
    assert [[r["date"] for r in part] for part in rule.cut(rows, [SPLIT])] == [DAYS[:2], DAYS[2:]]


def test_year_cuts_are_each_new_year_then_the_declaration():
    assert rule.year_cuts("2023-03-01", "2025-06-01") == ["2024-01-01", "2025-01-01", "2025-06-01"]
    assert rule.year_cuts("2023-03-01", "2025-01-01") == ["2024-01-01", "2025-01-01"], (
        "a declaration on Jan 1"
    )


def test_the_split_is_a_share_of_the_span_in_calendar_days_rounded_half_to_even():
    assert ideasearch.split_date("2025-11-17", "2026-11-16") == "2026-07-18"
    # 3 days * 0.5 = 1.5 rounds to 2; 5 days * 0.5 = 2.5 rounds to 2: Python's round, half to even.
    assert ideasearch.split_date("2026-01-01", "2026-01-04", 0.5) == "2026-01-03"
    assert ideasearch.split_date("2026-01-01", "2026-01-06", 0.5) == "2026-01-03"
    assert ideasearch.split_date("2026-01-01", "2026-01-01") == "2026-01-01"


def test_a_runs_split_is_two_thirds_through_its_span():
    assert ideafiles.run_split({"sessions": ["2025-11-17", "2026-11-16"]}) == "2026-07-18"
    assert ideafiles.run_split({"sessions": []}) is None


def test_the_library_window_ends_its_design_part_the_day_before_the_split():
    assert library.window("2025-11-17", "2026-11-16") == {
        "first": "2025-11-17",
        "design_last": "2026-07-17",
        "split": "2026-07-18",
        "last": "2026-11-16",
    }
    assert list(library.window("2025-11-17", "2026-11-16")) == ["first", "design_last", "split", "last"]
    with pytest.raises(library.Refused, match="too short to split"):
        library.window("2026-01-01", "2026-01-01")
    with pytest.raises(library.Refused, match="YYYY-MM-DD"):
        library.window("2026-1-1", "2026-02-01")


def test_design_reads_stop_before_the_split():
    assert library.design_only(DAYS, SPLIT) == DAYS[:2]
    trades = [{"session": f"{d}T10:00:00"} for d in DAYS] + [{"session": None}, {}]
    assert [t.get("session") for t in library.design_trades(trades, SPLIT)] == [
        "2026-07-16T10:00:00",
        "2026-07-17T10:00:00",
        None,
        None,
    ], "a trade with no session sorts before every split"


def test_the_grids_and_the_searches_split_their_sessions_the_same_way():
    base = [{"session": d, "net": 10.0} for d in DAYS]
    held = exitgrid.holdout(base, base, DAYS, SPLIT)
    assert held["sessions"] == 2, "the held-out test reads the split day and after"
    design_seen: list[list[str]] = []
    real = exitgrid.changes

    def spy(b, s, sessions):
        design_seen.append(list(sessions))
        return real(b, s, sessions)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(exitgrid, "changes", spy)
        variantgrid.family(
            [{"run": "r", "split": SPLIT, "replayed_sessions": DAYS, "variants": {"v1": {}}, "name": "x"}],
            "r",
            SPLIT,
        )
    assert design_seen == [DAYS[:2]]
    out = ideasearch.holdout(base, {}, SPLIT, "weekday:bin:0")
    assert out["sessions"] == 2


def test_the_runner_reads_closed_windows_and_runs_all_to_the_end_of_time():
    s = {"windows": {"design": ["2022-05-16", "2025-06-30"], "holdout": ["2025-07-01", "2026-10-12"]}}
    assert runner._window(s, "design") == ("2022-05-16", "2025-06-30")
    assert runner._window(s, runner.ALL) == ("2022-05-16", "9999-12-31")
    assert runner.reads_holdout(s, "2025-06-01", "2025-07-01"), "touching its first day reads it"
    assert runner.reads_holdout(s, "2026-10-12", "2026-12-01"), "touching its last day reads it"
    assert not runner.reads_holdout(s, "2025-01-01", "2025-06-30")
    assert not runner.reads_holdout(s, "2026-10-13", "2027-01-01")


def test_every_day_of_three_years_falls_where_the_rules_say():
    """A sweep over each day and span: the parts, the split and the design read agree day by day."""
    start = date(2024, 1, 1)
    days = [(start + timedelta(days=i)).isoformat() for i in range(3 * 366)]
    for n in (1, 2, 3, 30, 31, 365, 700):
        split = ideasearch.split_date(days[0], days[n])
        assert split == (start + timedelta(days=round(n * ideasearch.SPLIT_SHARE))).isoformat()
        design = library.design_only(days, split)
        assert design == [d for d in days if rule.part_of(d, [split]) == 0]
        assert all(placebo.part_of(d, split) == ("design" if d in design else "holdout") for d in days)


TRADES = [{"session": f"{d}T10:00:00", "net": 10.0} for d in DAYS]


def test_the_grid_scores_the_design_part_and_counts_the_rest(monkeypatch):
    menu = {"a": {"axis": "x", "value": 1, "words": "w"}}
    setting = {"a": [{**t, "net": 12.0} for t in TRADES]}
    seen: list[list[str]] = []
    real = exitgrid.changes
    monkeypatch.setattr(exitgrid, "changes", lambda b, s, days: seen.append(list(days)) or real(b, s, days))
    out = exitgrid.score(
        TRADES,
        setting,
        menu,
        DAYS,
        SPLIT,
        plateau_of=lambda k, m: {"verdict": "plateau"},
        rules_doc={},
        draws=20,
    )
    assert seen[0] == DAYS[:2], "the menu is read on the design days only"
    assert out["base"] == {"sessions": 2, "trades": 2, "net": 20.0, "held_out_sessions": 2}


def test_the_variants_read_their_design_part_for_the_plateau(monkeypatch):
    seen: list[list[str]] = []
    monkeypatch.setattr(variantgrid, "plateau_reader", lambda b, s, leaves, design: seen.append(list(design)))
    monkeypatch.setattr(exitgrid, "score", lambda *a, **k: {})
    variantgrid.search(TRADES, {}, {}, {}, DAYS, SPLIT, earlier={})
    assert seen == [DAYS[:2]]


def test_the_idea_search_reads_its_design_part_and_counts_the_held_out_by_name(monkeypatch):
    seen: dict[str, list[str]] = {}
    monkeypatch.setattr(
        ideasearch, "menu", lambda feats, design: seen.setdefault("design", list(design)) and {}
    )
    out = ideasearch.search(TRADES, {}, SPLIT, draws=10)
    assert seen["design"] == DAYS[:2]
    assert out["base"]["trades"] == 2 and out["base"]["held_out_sessions"] == 2


def test_a_runs_sessions_are_its_entry_days():
    doc = {"trades": [*reversed(TRADES), {"session": None}]}
    assert ideafiles._entry_sessions(doc) == DAYS


def test_the_edges_of_the_rule():
    assert rule.part_of(SPLIT, []) == 0, "no split: one part"
    assert splitrule.held_days(DAYS, SPLIT) == DAYS[2:] and splitrule.design_days(DAYS, SPLIT) == DAYS[:2]
    s = {"windows": {"design": ["2022-05-16", "2025-06-30"], "holdout": ["2025-07-01", "2026-10-12"]}}
    assert runner.reads_holdout(s, "2025-01-01", "2027-01-01"), "a span holding the whole holdout reads it"
    assert library.window("2026-01-01", "2026-01-02")["split"] == "2026-01-02", "a split on the last day"


def test_a_missing_split_is_an_error_except_where_the_placebo_reads_none():
    for read in (library.design_only, splitrule.held_days):
        with pytest.raises(TypeError):
            read(DAYS, None)
    with pytest.raises(TypeError):
        exitgrid.holdout(TRADES, TRADES, DAYS, None)
    assert placebo.part_of(SPLIT, None) == "design"


def test_the_library_reads_its_design_trades_only():
    out = library.read(TRADES, SPLIT)
    assert (out["trades"], out["sessions"]) == (2, 2), "the split day's trade is held out"
