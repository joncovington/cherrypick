"""The suite's trial ledger, built dormant (#1772): every tool that tries a trade writes it, a trade is
one trial per window, it holds no figure and survives a purge, and nothing reads it yet."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from cherrypick.core import automationkey

from cherrypick.backtest import ideasearch, ledger, library, paths, purge, settings

W = ("2025-01-02", "2025-12-31")
OTHER = ("2024-01-02", "2024-12-31")


def _rows():
    with sqlite3.connect(ledger.ledger_path()) as conn:
        return [
            tuple(r) for r in conn.execute("SELECT trade_sha, first, last, tool, name, point FROM trials")
        ]


def test_a_trade_is_one_trial_per_window_whichever_tool_counted_it():
    assert ledger.count() == 0
    assert ledger.record("library", "b/c1", {"base": "a", "x=1": "b"}, *W) == 2
    assert ledger.record("library", "b/c1", {"base": "a", "x=1": "b"}, *W) == 0, "the same plan again"
    assert ledger.record("settings_grid", "g", {"v": "b", "w": "c"}, *W) == 1, "a trade another tool tried"
    assert ledger.record("settings_grid", "g", {"v": "b"}, *OTHER) == 1, "another window is another look"
    assert ledger.count() == 4


def test_each_row_says_what_counted_it_and_on_which_window():
    ledger.record("settings_grid", "g1", {"v": "abc"}, *W)
    assert _rows() == [("abc", *W, "settings_grid", "g1", "v")]
    win = {"first": W[0], "last": W[1]}
    library.record("2612041800", "c1", {"base": "d"}, win)
    assert ("d", *W, "library", "2612041800/c1", "base") in _rows()


def test_it_holds_a_hash_a_window_and_what_counted_it_and_no_figure():
    ledger.record("library", "b/c1", {"base": "a"}, *W)
    with sqlite3.connect(ledger.ledger_path()) as conn:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(trials)")]
    assert cols == ["trade_sha", "first", "last", "tool", "name", "point", "counted_at"]


def test_it_sits_outside_results_and_a_purge_leaves_it():
    assert not ledger.ledger_path().is_relative_to(paths.results_dir())
    s = settings.resolve({})
    ledger.record("library", "b/c1", {"base": "a"}, *W)
    paths.results_dir().mkdir(parents=True, exist_ok=True)
    paths.results_db().write_bytes(b"r")
    purge.apply(s, derived=True)
    assert not paths.results_dir().exists()
    assert ledger.count() == 1


def test_the_library_writes_its_own_ledger_and_the_suites():
    win = {"first": W[0], "last": W[1]}
    assert library.record("2612041800", "c1", {"base": "a", "x=1": "b"}, win) == 2
    assert library.count() == ledger.count() == 2
    assert library.record("2612041800", "c1", {"base": "a", "x=1": "b"}, win) == 0
    assert library.count() == ledger.count() == 2


def test_a_failed_ledger_write_does_not_fail_a_library_plan(monkeypatch):
    def broken(*a, **k):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(ledger, "record", broken)
    win = {"first": W[0], "last": W[1]}
    assert library.record("2612041800", "c1", {"base": "a"}, win) == 1
    assert library.count() == 1 and ledger.count() == 0


def test_the_library_count_is_the_old_stores_whatever_the_suite_ledger_holds():
    ledger.record("settings_grid", "g", {"v": "z", "w": "y", "u": "x"}, *W)
    win = {"first": W[0], "last": W[1]}
    assert library.record("2612041800", "c1", {"base": "a"}, win) == 1
    assert library.count() == 1 and ledger.count() == 4


def test_an_idea_search_counts_every_idea_of_its_menu_not_the_rows_it_keeps(monkeypatch):
    monkeypatch.setattr(ideasearch, "menu", lambda feats, design: {"a": [], "b": [], "c": []})
    trades = [{"session": "2025-01-02", "net": 1.0}, {"session": "2025-06-02", "net": 1.0}]
    base = {"name": "x", "symbol": "SPY", "entry": "10:00"}
    points = ledger.idea_points(base, "run1", trades, {}, "2025-06-01")
    assert sorted(points) == ["a", "b", "c"] and len(set(points.values())) == 3
    assert points == ledger.idea_points(base, "run1", trades, {}, "2025-06-01"), "a pure function"
    assert set(points.values()).isdisjoint(
        ledger.idea_points({**base, "entry": "11:00"}, "run1", trades, {}, "2025-06-01").values()
    )
    assert ledger.idea_points(None, "run1", trades, {}, "2025-06-01") != ledger.idea_points(
        None, "run2", trades, {}, "2025-06-01"
    ), "a run holding no automation is named by its own name"


def test_the_idea_menu_is_read_on_the_design_sessions_only(monkeypatch):
    seen = []
    monkeypatch.setattr(ideasearch, "menu", lambda feats, design: seen.append(list(design)) or {})
    trades = [{"session": "2025-01-02", "net": 1.0}, {"session": "2025-06-02", "net": 1.0}]
    ideasearch.menu_ids(trades, {}, "2025-06-01")
    assert seen == [["2025-01-02"]]


def test_an_idea_searched_at_another_split_is_another_trial(monkeypatch):
    monkeypatch.setattr(ideasearch, "menu", lambda feats, design: {"a": []})
    trades = [{"session": "2025-01-02", "net": 1.0}, {"session": "2025-06-02", "net": 1.0}]
    first = ledger.idea_points({"symbol": "SPY"}, "r", trades, {}, "2025-03-01")
    other = ledger.idea_points({"symbol": "SPY"}, "r", trades, {}, "2025-06-01")
    assert first["a"] != other["a"]


def test_a_grids_points_are_the_hashes_of_the_trades_they_describe():
    arms = {
        "v1": {"name": "a", "symbol": "SPY", "entry": "10:00"},
        "v2": {"name": "b", "symbol": "SPY", "entry": "11:00"},
    }
    got = ledger.arm_points(arms)
    assert got == {k: automationkey.spec_sha(v) for k, v in arms.items()}
    assert got["v1"] != got["v2"]


def test_nothing_reads_the_ledger_yet():
    """The dormancy guard: only `ledger.py` itself reads the count, the path or the switch."""
    root = Path(ledger.__file__).parents[3]
    readers = re.compile(r"\bledger\.(count|READ_FROM|ledger_path)\b|from \.ledger import")
    hits = [
        str(p.relative_to(root))
        for folder in ("src", "scripts")
        for p in (root / folder).rglob("*.py")
        if p.name != "ledger.py" and readers.search(p.read_text(encoding="utf-8"))
    ]
    assert hits == []
    assert ledger.READ_FROM is None
