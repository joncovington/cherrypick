"""An automation's paper record set against its pinned Builder run (`automationref.reading`,
`read automation-reading`): each trade's place in the run's usual range, the running net in its band,
the sample and the entry rates. Synthetic runs and a synthetic paper ledger only."""

from __future__ import annotations

import json
import sqlite3

from cherrypick.backtest import automationref, paths, readout

NAME = "mine"
RUN = "builder-mine-2611201000"


def _doc(nets: list[float]) -> dict:
    trades = []
    for i, n in enumerate(nets):
        day = f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}"
        trades.append(
            {
                "arm": NAME,
                "session": day,
                "exit_session": day,
                "exit_minute": 960,
                "exit_kind": "settlement",
                "gross": n,
                "fees": 0,
                "settlement": 0,
                "slippage": {"verdict": 0},
                "net": {"verdict": n, "mid": n},
            }  # fmt: skip
        )
    reasons = {"entered": len(nets), "vix_max": len(nets) // 4}
    return {
        "name": RUN,
        "symbol": "SPX",
        "sessions": ["2026-01-01", "2026-06-30"],
        "summary": {NAME: {"sessions": sum(reasons.values()), "reasons": reasons}},
        "trades": trades,
    }


#: 100 trades from -50 to 49: the usual range is about -40 to 39.
RUN_NETS = [float(x) for x in range(-50, 50)]


def _paper(*nets: float) -> list[dict]:
    return [{"session": f"2026-11-{10 + i:02d}", "net": n} for i, n in enumerate(nets)]


def test_each_trade_is_placed_in_the_runs_usual_range_with_its_percentile():
    r = automationref.reading(_doc(RUN_NETS), NAME, _paper(-45, 0, 45, 10, -5), resamples=300)
    rows = r["paper"]["rows"]
    assert [x["place"] for x in rows] == ["below", "inside", "above", "inside", "inside"]
    assert rows[1]["percentile"] == 50.5
    assert [x["running"] for x in rows] == [-45.0, -45.0, 0.0, 10.0, 5.0]
    assert r["paper"]["counts"] == {"below": 1, "inside": 3, "above": 1}


def test_the_state_is_the_running_nets_place_in_the_band_once_there_are_enough_trades():
    good = automationref.reading(_doc(RUN_NETS), NAME, _paper(1, 2, 3, 4, 5), resamples=300)
    assert good["state"] == "inside" and good["paper"]["running_place"] == "inside"
    bad = automationref.reading(_doc(RUN_NETS), NAME, _paper(-49, -49, -49, -49, -49), resamples=300)
    assert bad["state"] == "below"
    few = automationref.reading(_doc(RUN_NETS), NAME, _paper(1, 2), resamples=300)
    assert few["state"] == "too_few" and few["paper"]["running_place"] is not None
    none = automationref.reading(_doc(RUN_NETS), NAME, [], resamples=300)
    assert none["state"] == "no_trades" and none["paper"]["band_at"] is None


def test_the_band_reaches_past_the_paper_record():
    paper = _paper(*([1.0] * 30))
    r = automationref.reading(_doc(RUN_NETS), NAME, paper, resamples=100)
    assert len(r["reference"]["band"]) == 30 + automationref.AHEAD
    assert r["paper"]["band_at"]["k"] == 30


def test_the_road_ahead_starts_from_papers_running_net_now():
    paper = _paper(10, 10, 10, 10, 10)
    r = automationref.reading(_doc(RUN_NETS), NAME, paper, resamples=200)
    ahead = r["paper"]["ahead"]
    assert [a["k"] for a in ahead] == list(range(6, 6 + automationref.AHEAD))
    # The same band from zero, moved up by paper's running net of 50.
    zero = automationref.band(
        RUN_NETS, r["reference"]["sessions"], horizon=automationref.AHEAD, resamples=200
    )
    assert [a["p50"] for a in ahead] == [round(50 + b["p50"], 2) for b in zero]
    assert all(a["p10"] <= a["p50"] <= a["p90"] for a in ahead)
    assert automationref.reading(_doc(RUN_NETS), NAME, [], resamples=50)["paper"]["ahead"] == []


def test_papers_exits_sit_beside_the_runs_share_of_each_kind():
    doc = _doc(RUN_NETS)
    for t in doc["trades"][:25]:
        t["exit_kind"] = "stop"
    paper = [
        {"session": "2026-11-10", "net": 20.0, "exit": "settlement"},
        {"session": "2026-11-11", "net": -40.0, "exit": "stop"},
        {"session": "2026-11-12", "net": 15.0, "exit": "settlement"},
        {"session": "2026-11-13", "net": 5.0, "exit": "profit_target"},
        {"session": "2026-11-14", "net": 1.0, "exit": None},
    ]
    rows = automationref.reading(doc, NAME, paper, resamples=50)["paper"]["exits"]
    assert [r["kind"] for r in rows] == ["settlement", "stop", "profit_target", "unknown"]
    assert rows[0] == {"kind": "settlement", "trades": 2, "share": 0.4, "net": 35.0, "run_share": 0.75}
    assert rows[1] == {"kind": "stop", "trades": 1, "share": 0.2, "net": -40.0, "run_share": 0.25}
    # A kind the run never had reads 0 there; the rows' trades add up to paper's.
    assert rows[2]["run_share"] == 0.0 and sum(r["trades"] for r in rows) == len(paper)
    assert automationref.exit_mix([], {"settlement": 1.0}) == [
        {"kind": "settlement", "trades": 0, "share": None, "net": 0.0, "run_share": 1.0}
    ]


def test_the_declared_sample_wins_over_the_computed_one():
    up = [30.0, -10.0] * 50
    declared = automationref.reading(_doc(up), NAME, _paper(1), declared=40, resamples=100)
    assert declared["sample"] == {"needed": 40, "basis": "declared", "have": 1}
    computed = automationref.reading(_doc(up), NAME, _paper(1), resamples=100)
    assert computed["sample"]["basis"] == "computed" and computed["sample"]["needed"] > 0


def test_paper_entry_rate_counts_entered_and_missed_days_only():
    r = automationref.reading(
        _doc(RUN_NETS), NAME, [], {"entered": 6, "missed": 2, "pending": 1}, resamples=50
    )
    assert r["paper"]["entry"] == {"entered": 6, "missed": 2, "rate": 0.75}
    assert r["reference"]["entry_rate"] == 0.8


def test_a_run_with_too_few_trades_gives_no_reading():
    r = automationref.reading(_doc([5.0] * 10), NAME, _paper(1, 2, 3, 4, 5, 6))
    assert r["state"] == "no_reference" and "rows" not in r["paper"]


def _ledger(path, floor: bool = False) -> None:
    """The paper ledger; with `floor`, the `floor_settled` column, set on trade `a` alone."""
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE automations_positions (position_id TEXT, arm TEXT, symbol TEXT, quantity INTEGER, "
        "entry_value REAL, max_profit REAL, capital REAL, gross_pnl REAL, fees REAL, settlement REAL, "
        "slippage REAL, net_pnl REAL, exit_reason TEXT, exit_session TEXT, entry_session TEXT, status TEXT, "
        "entry_time TEXT, exit_time TEXT, entry_spot REAL, exit_spot REAL"
        + (", floor_settled INTEGER)" if floor else ")")
    )
    for pid, arm, net, day, status, reason in [
        ("a", NAME, 12.0, "2026-11-11", "closed", "settlement"),
        ("b", NAME, -30.0, "2026-11-10", "closed", "stop"),
        ("c", "other", 99.0, "2026-11-10", "closed", "settlement"),
        ("d", NAME, None, None, "open", None),
    ]:
        conn.execute(
            "INSERT INTO automations_positions (position_id, arm, symbol, quantity, net_pnl, gross_pnl, "
            "fees, settlement, slippage, exit_session, entry_session, status, exit_reason) "
            "VALUES (?, ?, 'SPX', 1, ?, ?, 0, 0, 0, ?, ?, ?, ?)",
            (pid, arm, net, net, day, day, status, reason),
        )
    conn.execute("CREATE TABLE automations_entries (arm TEXT, symbol TEXT, entry_session TEXT, outcome TEXT)")
    for arm, outcome in [
        (NAME, "entered"),
        (NAME, "entered"),
        (NAME, "missed"),
        (NAME, "pending"),
        ("other", "missed"),
    ]:
        conn.execute("INSERT INTO automations_entries VALUES (?, 'SPX', '2026-11-10', ?)", (arm, outcome))
    if floor:
        conn.execute("UPDATE automations_positions SET floor_settled = 1 WHERE position_id = 'a'")
    conn.commit()
    conn.close()


def test_the_paper_record_is_this_automations_closed_trades_in_close_order(tmp_path):
    db = tmp_path / "paper_trades.db"
    _ledger(db)
    paper, entries = automationref.paper_record(str(db), NAME)
    assert paper == [
        {"session": "2026-11-10", "net": -30.0, "exit": "stop", "floor_settled": False},
        {"session": "2026-11-11", "net": 12.0, "exit": "settlement", "floor_settled": False},
    ]
    assert entries == {"entered": 2, "missed": 1, "pending": 1}
    assert automationref.paper_record(str(tmp_path / "none.db"), NAME) == ([], {})


def test_read_sets_the_ledger_against_the_named_run(tmp_path, monkeypatch):
    own = tmp_path / "own"
    own.mkdir()
    monkeypatch.setattr(paths, "automations_dir", lambda licensed: tmp_path / "lic" if licensed else own)
    (own / f"{RUN}.json").write_text(json.dumps(_doc(RUN_NETS)), encoding="utf-8")
    db = tmp_path / "paper_trades.db"
    _ledger(db)
    monkeypatch.setenv("AUTOMATIONS_DB_PATH", str(db))
    out = readout.automation_reading(NAME, RUN, 40)
    assert out["ok"] is True and out["licensed"] is False and out["run"] == RUN
    assert out["paper"]["trades"] == 2 and out["sample"]["basis"] == "declared"
    assert readout.automation_reading(NAME, "builder-mine-2601010000")["ok"] is False


def test_every_pinned_reading_in_one_read_each_cut_to_its_row(tmp_path, monkeypatch):
    own = tmp_path / "own"
    own.mkdir()
    monkeypatch.setattr(paths, "automations_dir", lambda licensed: tmp_path / "lic" if licensed else own)
    (own / f"{RUN}.json").write_text(json.dumps(_doc(RUN_NETS)), encoding="utf-8")
    db = tmp_path / "paper_trades.db"
    _ledger(db)
    monkeypatch.setenv("AUTOMATIONS_DB_PATH", str(db))
    out = readout.automation_readings(f"{NAME}={RUN}:40,other=builder-other-2601010000")
    mine = out["readings"][NAME]
    assert out["ok"] is True and mine["ok"] is True and mine["licensed"] is False
    assert mine["state"] == "too_few" and mine["paper"]["trades"] == 2 and mine["paper"]["net"] == -18.0
    assert mine["sample"] == {"needed": 40, "basis": "declared", "have": 2}
    assert mine["reference"]["trades"] == 100 and mine["reference"]["entry_rate"] == 0.8
    # A row only: no trade list, no band.
    assert "rows" not in mine["paper"] and "band" not in mine["reference"]
    # One run gone leaves the others read.
    assert out["readings"]["other"]["ok"] is False and "no Builder run" in out["readings"]["other"]["error"]
    assert readout.automation_readings(f"{NAME}=builder-other-2601010000")["ok"] is False
    assert readout.automation_readings(f"{NAME}={RUN}:forty")["ok"] is False
    assert readout.automation_readings("") == {"ok": True, "readings": {}}


def test_a_computed_sample_larger_than_the_run_is_out_of_reach():
    """The run's own 100 trades cannot tell a mean of 0.5 from zero: no target, basis `beyond_run`;
    a mean of 29.5 needs fewer than the run holds; a declared sample stands however large."""
    thin = [x + 1 for x in RUN_NETS]
    r = automationref.reading(_doc(thin), NAME, _paper(1, 2, 3, 4, 5), resamples=50)
    assert r["reference"]["sample_computed"] > len(thin)
    assert r["sample"] == {"needed": None, "basis": "beyond_run", "have": 5}
    wide = [x + 30 for x in RUN_NETS]
    r = automationref.reading(_doc(wide), NAME, _paper(1, 2, 3, 4, 5), resamples=50)
    assert r["sample"]["basis"] == "computed" and r["sample"]["needed"] <= len(wide)
    r = automationref.reading(_doc(thin), NAME, _paper(1, 2, 3, 4, 5), resamples=50, declared=5000)
    assert r["sample"] == {"needed": 5000, "basis": "declared", "have": 5}


# Floor-settled paper trades (#1686): a figure without them beside the whole one, decided by
# `core.floortotals` alone, and nothing the reading already gives moves.


def test_the_paper_record_keeps_the_floor_marker(tmp_path):
    db = tmp_path / "paper_trades.db"
    _ledger(db, floor=True)
    paper, _ = automationref.paper_record(str(db), NAME)
    assert [t["floor_settled"] for t in paper] == [False, True]


def _floor_paper() -> list[dict]:
    paper = _paper(-45, 0, 45, 10, -5)
    paper[0]["floor_settled"] = True
    paper[3]["floor_settled"] = True
    return paper


def test_the_reading_sets_papers_figure_without_floor_closes_beside_the_whole():
    p = automationref.reading(_doc(RUN_NETS), NAME, _floor_paper(), resamples=300)["paper"]
    assert p["floor_settled"] == 2
    assert p["net_priced"] == 40.0 and p["mean_priced"] == round(40 / 3, 2)
    assert p["net"] == 5.0 and p["net"] == p["net_priced"] + (-45 + 10)
    assert [r["floor_settled"] for r in p["rows"]] == [True, False, False, True, False]


def test_every_paper_trade_a_floor_close_has_no_priced_figure():
    paper = [dict(t, floor_settled=True) for t in _paper(1, 2, 3)]
    p = automationref.reading(_doc(RUN_NETS), NAME, paper, resamples=300)["paper"]
    assert p["floor_settled"] == 3 and p["net_priced"] is None and p["mean_priced"] is None


def test_floor_closes_move_nothing_the_reading_already_gives():
    marked = automationref.reading(_doc(RUN_NETS), NAME, _floor_paper(), resamples=300, seed=1)
    plain = automationref.reading(_doc(RUN_NETS), NAME, _paper(-45, 0, 45, 10, -5), resamples=300, seed=1)
    assert marked["state"] == plain["state"] and marked["sample"] == plain["sample"]
    for k in ("counts", "net", "mean", "band_at", "ahead", "exits", "running_place"):
        assert marked["paper"][k] == plain["paper"][k], k
    strip = [{k: v for k, v in r.items() if k != "floor_settled"} for r in marked["paper"]["rows"]]
    assert strip == [{k: v for k, v in r.items() if k != "floor_settled"} for r in plain["paper"]["rows"]]


def test_the_floor_helper_is_the_only_place_that_decides(monkeypatch):
    from cherrypick.core import floortotals

    monkeypatch.setattr(floortotals, "is_floor", lambda row: True)
    p = automationref.reading(_doc(RUN_NETS), NAME, _paper(1, 2, 3), resamples=300)["paper"]
    assert p["floor_settled"] == 3 and p["mean_priced"] is None
    assert all(r["floor_settled"] for r in p["rows"])


def test_the_readings_row_carries_both_sides_floor_figures(tmp_path, monkeypatch):
    own = tmp_path / "own"
    own.mkdir()
    monkeypatch.setattr(paths, "automations_dir", lambda licensed: tmp_path / "lic" if licensed else own)
    doc = _doc(RUN_NETS)
    doc["trades"][0]["floor_settled"] = True
    (own / f"{RUN}.json").write_text(json.dumps(doc), encoding="utf-8")
    db = tmp_path / "paper_trades.db"
    _ledger(db, floor=True)
    monkeypatch.setenv("AUTOMATIONS_DB_PATH", str(db))
    mine = readout.automation_readings(f"{NAME}={RUN}:40")["readings"][NAME]
    assert mine["paper"]["floor_settled"] == 1 and mine["paper"]["mean_priced"] == -30.0
    assert mine["reference"]["floor_settled"] == 1
    assert mine["reference"]["mean_priced"] == round((sum(RUN_NETS) + 50) / 99, 2)


def test_the_tests_read_this_checkouts_reading():
    from pathlib import Path

    assert Path(__file__).resolve().parents[1] in Path(automationref.__file__).resolve().parents
