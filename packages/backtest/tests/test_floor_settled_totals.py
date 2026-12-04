"""A trade that settled with a far leg at its floor is counted beside the whole net on every surface that
totals a run: the card's tiles, years, curve, log and brief, the reference, the grid row and the summary. The
whole net stays the headline; `core.floortotals` is the one place that decides (invented trades only)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from cherrypick.core import floortotals

from cherrypick.backtest import automationcards as ac
from cherrypick.backtest import automationref, grid


def _t(session, net, *, floor=False, minute="15:00"):
    t = {
        "arm": "mine",
        "session": session,
        "exit_session": session,
        "exit_minute": minute,
        "gross": net + 1.8,
        "fees": 1.3,
        "settlement": 0.0,
        "slippage": {"verdict": 0.5, "stress": 1.0, "mid": 0.0},
        "net": {"verdict": net, "stress": net - 0.5, "mid": net + 0.5},
        "legs": [],
    }
    if floor:
        t["floor_settled"] = True
    return t


#: Two measured wins, one measured loss, two floor settlements that lost.
TRADES = [
    _t("2025-03-03", 100.0),
    _t("2025-04-01", -30.0),
    _t("2025-05-01", -400.0, floor=True),
    _t("2025-06-02", 60.0),
    _t("2026-01-05", -250.0, floor=True),
]


def test_the_tiles_keep_the_whole_net_and_set_the_priced_net_beside_it():
    tiles = ac.tiles(TRADES, 40)
    assert tiles["net"] == pytest.approx(-520.0)
    assert (tiles["floor_settled"], tiles["net_priced"]) == (2, 130.0)
    assert tiles["trades"] == 5 and tiles["win_rate"] == pytest.approx(0.4)
    assert tiles["max_dd"] == pytest.approx(-620.0)  # the whole run's drawdown, unchanged
    assert tiles["max_dd_priced"] == pytest.approx(-30.0)


def test_both_figures_add_up_from_the_same_trade_list_and_each_floor_trade_counts_once():
    rows = ac.years(TRADES)
    all_row = rows[-1]
    floor_net = sum(t["net"]["verdict"] for t in TRADES if t.get("floor_settled"))
    assert all_row["net"] == pytest.approx(all_row["net_priced"] + floor_net)
    assert sum(r["floor_settled"] for r in rows[:-1]) == all_row["floor_settled"] == 2
    assert sum(r["net"] for r in rows[:-1]) == pytest.approx(all_row["net"])
    last = ac.curve(TRADES)[-1]
    assert (last["net"], last["net_priced"]) == (all_row["net"], all_row["net_priced"])
    assert sum(1 for x in ac.trade_log(TRADES) if x["floor_settled"]) == 2
    brief = ac.brief({"trades": TRADES}, "mine")
    assert (brief["net"], brief["floor_settled"], brief["net_priced"]) == (-520.0, 2, 130.0)


def test_a_run_with_no_marker_reads_as_measured_in_every_figure():
    plain = [{k: v for k, v in t.items() if k != "floor_settled"} for t in TRADES]
    tiles, rows = ac.tiles(plain, 40), ac.years(plain)
    assert tiles["floor_settled"] == 0 and tiles["net_priced"] == tiles["net"]
    assert tiles["max_dd_priced"] == tiles["max_dd"]
    assert rows[-1]["net_priced"] == rows[-1]["net"] and not any(
        x["floor_settled"] for x in ac.trade_log(plain)
    )


def test_the_reference_sets_the_priced_mean_beside_the_whole_mean():
    trades = [_t(f"2025-01-{d:02d}", 10.0) for d in range(1, 29)] + [
        _t("2025-02-03", -200.0, floor=True),
        _t("2025-02-04", -100.0, floor=True),
    ]
    ref = automationref.reference({"trades": trades, "summary": {}}, "mine", resamples=50)
    assert ref["floor_settled"] == 2
    assert ref["mean"] == pytest.approx((280.0 - 300.0) / 30, abs=0.01) and ref["mean_priced"] == 10.0


def test_a_grid_row_carries_the_count_and_priced_mean_its_run_summary_wrote():
    doc = {
        "arms": {"a": {"own": {"mean_net": 4.0, "n": 9, "floor_settled": 2, "mean_net_priced": 7.5}}},
        "reference": {},
    }
    row = grid.block(doc, "p", {"a": 1.0}, "a")["rows"][0]
    assert (row["mean"], row["floor_settled"], row["mean_priced"]) == (4.0, 2, 7.5)
    doc["arms"]["a"]["own"] = {"mean_net": 4.0, "n": 9}
    row = grid.block(doc, "p", {"a": 1.0}, "a")["rows"][0]
    assert "floor_settled" not in row and row["mean"] == 4.0


def _driver():
    path = Path(__file__).resolve().parents[1] / "scripts" / "automation_backtest.py"
    spec = importlib.util.spec_from_file_location("automation_backtest_floor", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_the_helper_is_the_only_place_that_decides(monkeypatch):
    """Make every trade a floor settlement in the helper alone: the card, the reference and the run
    summary all follow, so none of them keeps a filter of its own."""
    driver = _driver()
    trades = [_t(f"2025-01-{d:02d}", 10.0) for d in range(1, 33)]
    book = SimpleNamespace(why={"mine": {"entered": 32}}, trades=trades)
    assert "floor_settled" not in driver.summarise(book)["mine"]
    assert ac.tiles(trades, 40)["floor_settled"] == 0
    monkeypatch.setattr(floortotals, "is_floor", lambda row: True)
    assert driver.summarise(book)["mine"]["floor_settled"] == 32
    assert ac.tiles(trades, 40)["floor_settled"] == 32 and ac.tiles(trades, 40)["net_priced"] is None
    assert ac.years(trades)[-1]["floor_settled"] == 32
    assert all(x["floor_settled"] for x in ac.trade_log(trades))
    assert ac.curve(trades)[-1]["net_priced"] == 0.0
    ref = automationref.reference({"trades": trades, "summary": {}}, "mine", resamples=50)
    assert ref["floor_settled"] == 32 and ref["mean_priced"] is None
