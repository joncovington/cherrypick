"""#1135: item 27's `decay` exit read forward in paper against `once`, the arm beside it, by the
paired change in the two arms' marked values (`paired_marked`). Invented series and books only: no
ledger is opened and nothing under the home folder is read."""

from __future__ import annotations

from pathlib import Path

from cherrypick.orchestrator import forwardcheck as fc
from cherrypick.orchestrator import hypotheses

SPEC = {
    "module": "ladder",
    "schema": "ladder_lot",
    "arm": "decay",
    "base": "once",
    "measure": "paired_marked",
    "since": "2026-12-01",
    "min_obs": 3,
    "reference": None,
    "kill_z": -2.0,
    "drift_z": -1.0,
}
# Trading sessions from the one before `since` (Monday 2026-11-30) on.
DAYS = ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08"]
TODAY = "2026-12-09"
LOT = (("SOXL", "2026-10-01", 500.0),)


def _side(values, books=None):
    """One arm: its marked value and its open book per session (one lot everywhere by default)."""
    return {
        "series": {d: v for d, v in zip(DAYS, values, strict=True) if v is not None},
        "books": {d: (books or {}).get(d, LOT) for d in DAYS},
    }


def test_a_paired_block_needs_a_base_other_than_its_arm_and_no_reference_or_per():
    assert fc.problems(SPEC) == []
    assert "field" not in SPEC  # the measure reads marked values, not a trade field
    no_base = {k: v for k, v in SPEC.items() if k != "base"}
    assert any("base" in p for p in fc.problems(no_base))
    assert any("base" in p for p in fc.problems({**SPEC, "base": "decay"}))
    ref = {"file": "{home}/r.json", "mean": "m", "t": "t", "n": "n"}
    assert any("reference" in p for p in fc.problems({**SPEC, "reference": ref}))
    assert any("per" in p for p in fc.problems({**SPEC, "per": "capital"}))
    # The closed-trade measures still need their field.
    closed = {**SPEC, "measure": "session_sum"}
    del closed["base"]
    assert "forward needs field" in fc.problems(closed)


def test_identical_books_give_no_observation():
    same = _side([0, 10, 20, 15, 30, 40, 50])
    assert fc.paired_observations(SPEC, same, same, TODAY) == {}


def test_books_that_part_give_the_paired_change_signed_for_the_arm():
    sold = {d: () for d in DAYS[3:]}  # decay sells its lot on 12-03 and holds nothing after
    decay = _side([0, 10, 20, 25, 25, 25, 25], sold)
    once = _side([0, 10, 20, 15, 30, 40, 10])
    obs = fc.paired_observations(SPEC, decay, once, TODAY)
    # 12-03: decay +5, once -5 -> +10; 12-04: 0 - 15 -> -15; 12-07: -10; 12-08: +30.
    assert obs == {"2026-12-03": 10.0, "2026-12-04": -15.0, "2026-12-07": -10.0, "2026-12-08": 30.0}


def test_books_that_come_back_together_stop_counting_though_realized_net_differs():
    parted = {"2026-12-02": ()}  # decay sold on 12-02 and bought the same lot back on 12-03
    decay = _side([0, 10, 25, 35, 45, 55, 65], parted)
    once = _side([0, 10, 20, 30, 40, 50, 60])
    obs = fc.paired_observations(SPEC, decay, once, TODAY)
    # 12-02 and 12-03 touch the parted close; after that both books match and the 5 kept apart is flat.
    assert set(obs) == {"2026-12-02", "2026-12-03"}


def test_a_gap_session_is_skipped_with_the_change_across_it():
    sold = {d: () for d in DAYS[1:]}
    decay = _side([0, 1, None, 3, 4, 5, 6], sold)
    once = _side([0, 0, 0, 0, 0, 0, 0])
    obs = fc.paired_observations(SPEC, decay, once, TODAY)
    assert "2026-12-02" not in obs and "2026-12-03" not in obs  # no value on 12-02: never bridged
    assert set(obs) == {"2026-12-01", "2026-12-04", "2026-12-07", "2026-12-08"}


def test_the_session_in_progress_is_never_an_observation():
    sold = {d: () for d in DAYS[1:]}
    decay, once = _side([0, 1, 2, 3, 4, 5, 6], sold), _side([0] * 7)
    obs = fc.paired_observations(SPEC, decay, once, "2026-12-08")
    assert "2026-12-08" not in obs and "2026-12-07" in obs


def test_an_arm_with_no_lots_is_collecting_and_does_not_raise():
    empty = {"series": {}, "books": {}}
    row = {"id": 120, "study": "item120", "forward": SPEC}
    out = fc.check(row, [], None, spec=SPEC, paired=(empty, empty), today=TODAY)
    assert out["state"] == "collecting" and out["n"] == 0


def _row_for(obs_values):
    """A check over a decay arm whose books always differ from once's, changing by `obs_values`."""
    days = ["2026-11-30", *DAYS[1:]]
    level, decay_vals = 0.0, [0.0]
    for v in obs_values:
        level += v
        decay_vals.append(level)
    decay = {"series": dict(zip(days, decay_vals, strict=True)), "books": {d: () for d in days}}
    once = {"series": {d: 0.0 for d in days}, "books": {d: LOT for d in days}}
    row = {"id": 120, "study": "item120", "forward": SPEC}
    return fc.check(row, [], None, spec=SPEC, paired=(decay, once), today=TODAY)


def test_judged_on_paper_alone_kill_drift_and_confirm():
    kill = _row_for([-10, -11, -10, -12, -10, -11])
    assert kill["state"] == "kill" and kill["t"] <= -2
    assert kill["basis"].startswith("paper alone: declared")
    assert (kill["module"], kill["arm"], kill["base"], kill["n"]) == ("ladder", "decay", "once", 6)
    assert _row_for([5, -20, 4, -15, 3, 2])["state"] == "drift"  # mean below zero, t above the kill bar
    assert _row_for([5, 6, 4, 7, 5, 6])["state"] == "confirm"


def test_run_reads_a_paired_block_through_its_reader_and_says_when_there_is_none():
    reg = {"hypotheses": [{"id": 120, "study": "item120", "forward": SPEC}]}
    asked = []

    def marked_for(module, schema, arm, sessions):
        asked.append((module, schema, arm))
        return {"series": {}, "books": {}}

    out = fc.run(reg, lambda m, s: [], None, marked_for=marked_for, today=TODAY)
    assert [(r["module"], r["arm"], r["base"], r["state"]) for r in out] == [
        ("ladder", "decay", "once", "collecting")
    ]
    assert sorted(asked) == [("ladder", "ladder_lot", "decay"), ("ladder", "ladder_lot", "once")]
    none = fc.run(reg, lambda m, s: [], None, today=TODAY)
    assert none[0]["state"] == "collecting" and "paired" in none[0]["why"]


def test_the_plans_item_120_declares_a_sound_paired_block():
    root = Path(__file__).resolve().parents[3]
    md = (root / "research" / "edge-hypotheses-plan.md").read_text(encoding="utf-8")
    rows, _ = hypotheses.plan_rows(md)
    row = next(r for r in rows if r["id"] == 120)
    block = row["forward"]
    assert fc.problems(block) == []
    assert (block["module"], block["arm"], block["base"], block["measure"]) == (
        "ladder",
        "decay",
        "once",
        "paired_marked",
    )
    assert block["reference"] is None


def _ledger(tmp_path):
    """An invented ladder ledger: both arms buy 10 SOXL at 50 on 12-01; decay sells it on 12-02 for a
    net of 5, once still holds it. One usable tick at each session's close."""
    import sqlite3
    from datetime import datetime

    from cherrypick.core.clock import ET

    def at(day, hour):
        return datetime(2026, 12, day, hour, tzinfo=ET).isoformat()

    conn = sqlite3.connect(tmp_path / "ladder.db")
    conn.execute(
        "CREATE TABLE ladder_positions (position_id TEXT, arm TEXT, symbol TEXT, quantity INTEGER, "
        "buy_price REAL, buy_time TEXT, buy_session TEXT, status TEXT, sell_time TEXT, sell_session TEXT, "
        "entry_value REAL, gross_pnl REAL, fees REAL, settlement REAL, slippage REAL, net_pnl REAL, "
        "exit_reason TEXT, buy_bid REAL, sell_bid REAL)"
    )
    conn.execute(
        "CREATE TABLE ladder_snapshots (id INTEGER PRIMARY KEY, ts TEXT, trade_date TEXT, symbol TEXT, "
        "status TEXT, bid REAL)"
    )
    conn.executemany(
        "INSERT INTO ladder_positions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            ("D1", "decay", "SOXL", 10, 50.0, at(1, 10), "2026-12-01", "closed", at(2, 11), "2026-12-02",
             -500.0, 5.1, 0.1, 0.0, 0.0, 5.0, "target", 50.0, 50.51),
            ("O1", "once", "SOXL", 10, 50.0, at(1, 10), "2026-12-01", "open", None, None,
             -500.0, None, None, None, None, None, None, 50.0, None),
        ],
    )  # fmt: skip
    conn.executemany(
        "INSERT INTO ladder_snapshots (ts, trade_date, symbol, status, bid) VALUES (?,?,?,?,?)",
        [(at(1, 15), "2026-12-01", "SOXL", "ok", 49.0), (at(2, 15), "2026-12-02", "SOXL", "ok", 52.0)],
    )
    conn.commit()
    conn.close()
    from cherrypick.core import ledgers

    return ledgers.connect_ro(tmp_path / "ladder.db")


def test_each_arms_side_is_its_marked_value_and_its_open_book_per_session(tmp_path):
    conn = _ledger(tmp_path)
    days = ["2026-12-01", "2026-12-02"]
    decay = fc.marked_sides(conn, "ladder_lot", "decay", days)
    once = fc.marked_sides(conn, "ladder_lot", "once", days)
    assert decay["series"] == {"2026-12-01": -10.0, "2026-12-02": 5.0}
    assert once["series"] == {"2026-12-01": -10.0, "2026-12-02": 20.0}
    lot = [("SOXL", "2026-12-01", 500.0)]
    assert decay["books"] == {"2026-12-01": lot, "2026-12-02": []}
    assert once["books"] == {"2026-12-01": lot, "2026-12-02": lot}
    assert fc.marked_sides(conn, "weeklyput_put", "decay", days) == {"series": {}, "books": {}}
    spec = {**SPEC, "since": "2026-12-02"}
    assert fc.paired_observations(spec, decay, once, "2026-12-03") == {"2026-12-02": -15.0}
