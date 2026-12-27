"""Every earnings change under test in one read: its pairs add up, and the arms' own verdicts stand."""

import json
import sqlite3

from test_exit_arm_read import _pair as _exit_pair
from test_exit_arm_read import _trade as _exit_trade
from test_filtered_arm_read import KEEP, SKIP, _pair, _trade
from test_filtered_arm_read import book as book  # noqa: F401  (the shared ledger fixture)

from cherrypick.earnings import changes, exit_arm, filtered_arm


def _build(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        out = changes.build(conn)
    finally:
        conn.close()
    return out, {c["arm"]: c for c in out["changes"]}


def test_every_arm_under_test_is_listed_with_nothing_read(book):
    out, by = _build(book)
    assert set(by) == {
        *(filtered_arm.tag(s) for s in filtered_arm.RULES),
        *(exit_arm.tag(s) for s in exit_arm.STRATEGIES),
    }
    assert out["needed"] == 70
    for c in by.values():
        assert c["difference"] is None and c["interval"] is None and c["pairs"] == []
        assert c["tests"] == {"effect": None, "return": None} and c["status"] == "pending"


def test_a_filter_s_left_out_entry_counts_at_nothing(book):
    _pair(book, 1, "AAA", "2026-12-21", KEEP, 50.0, 40.0)
    _pair(book, 2, "BBB", "2026-12-22", SKIP, -200.0)
    _pair(book, 3, "CCC", "2026-12-22", KEEP, 10.0)  # no copy: counted, priced into nothing
    _trade(book, "c4", "strat_test:iron_fly", "DDD", "2026-12-23", SKIP)  # left out, original still open
    _pair(book, 5, "EEE", "2026-12-23", KEEP, 10.0)
    _trade(book, "filtered-c5", "filtered:iron_fly", "EEE", "2026-12-23", KEEP)  # copy still open
    c = _build(book)[1]["filtered:iron_fly"]
    assert c["changed"] == {"pairs": 1, "difference": 200.0}
    assert c["same"] == {"pairs": 1, "difference": -10.0}
    assert c["difference"] == 190.0
    assert (c["no_copy"], c["open_pairs"]) == (1, 2)
    assert c["tests"]["effect"] is True
    assert [p["symbol"] for p in c["pairs"]] == ["BBB", "AAA"]  # newest first
    left_out = c["pairs"][0]
    assert left_out["arm"] is None and left_out["changed"] and left_out["difference"] == 200.0
    assert left_out["control"]["net"] == -200.0 and left_out["session"] == "2026-12-22"
    assert round(sum(p["difference"] for p in c["pairs"]), 2) == c["difference"]


def test_an_exit_changes_only_the_pairs_it_closed(book):
    _exit_pair(book, 1, "AAA", "2026-12-21", 100.0, -5.0, "protect_breakeven")
    _exit_pair(book, 2, "BBB", "2026-12-21", 30.0, 28.0)
    _exit_pair(book, 3, "CCC", "2026-12-22", 30.0)
    _exit_trade(book, "c4", "strat_test:iron_condor", "DDD", "2026-12-22")
    _exit_trade(book, "exit-protect-breakeven-c4", "exit:protect-breakeven:iron_condor", "DDD", "2026-12-22")
    c = _build(book)[1]["exit:protect-breakeven:iron_condor"]
    assert c["changed"] == {"pairs": 1, "difference": -105.0}
    assert c["same"] == {"pairs": 1, "difference": -2.0}
    assert c["difference"] == -107.0
    assert (c["no_copy"], c["open_pairs"], c["events"]) == (1, 1, 3)
    assert c["tests"] == {"effect": False, "return": False}
    assert {p["symbol"]: p["arm"]["exit_reason"] for p in c["pairs"]} == {
        "AAA": "protect_breakeven",
        "BBB": "profit_target",
    }


def test_a_changed_pair_that_made_no_difference_does_not_help(book):
    _exit_pair(book, 1, "AAA", "2026-12-21", 30.0, 30.0, "protect_breakeven")
    c = _build(book)[1]["exit:protect-breakeven:iron_condor"]
    assert c["changed"] == {"pairs": 1, "difference": 0.0} and c["tests"]["effect"] is False


def test_the_verdict_and_both_readings_agree(book):
    for i in range(70):
        ctx, day = (SKIP, "2027-01-05") if i < 10 else (KEEP, "2027-01-06")
        _pair(book, i, f"S{i}", day, ctx, *((-50.0,) if i < 10 else (20.0, 20.0)))
    c = _build(book)[1]["filtered:iron_fly"]
    assert c["status"] == "pass" and c["tests"] == {"effect": True, "return": True}


def test_the_command_line_reads_without_writing(book, capsys):
    before = book.read_bytes()
    assert changes.main(["--db", str(book)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True and len(out["changes"]) == 4
    assert book.read_bytes() == before
