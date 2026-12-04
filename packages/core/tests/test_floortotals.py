"""The floor-settled split: both totals come from one trade list, a floor trade is counted once, and a row
without the marker (every row recorded before it existed) is measured."""

from cherrypick.core import floortotals as ft


def _net(r):
    return r["n"]


ROWS = [
    {"n": 10.0},
    {"n": -40.0, "floor_settled": True},
    {"n": 5.5, "floor_settled": None},
    {"n": -20.0, "floor_settled": 1},
]


def test_both_figures_add_up_and_each_row_counts_once():
    t = ft.totals(ROWS, _net)
    assert (t["trades"], t["floor_settled"]) == (4, 2)
    assert t["net"] == -44.5
    assert t["net_priced"] == 15.5
    assert t["net_floor"] == -60.0
    assert round(t["net_priced"] + t["net_floor"], 2) == t["net"]
    assert t["mean_net"] == -11.12 and t["mean_net_priced"] == 7.75


def test_rows_without_the_marker_read_as_measured():
    old = [{"n": 3.0}, {"n": -1.0, "floor_settled": None}, {"n": 2.0, "floor_settled": 0}]
    t = ft.totals(old, _net)
    assert t["floor_settled"] == 0 and t["net_priced"] == t["net"] == 4.0
    assert ft.measured(old) == old


def test_every_row_floor_settled_leaves_no_priced_figure():
    t = ft.totals([{"n": -9.0, "floor_settled": True}], _net)
    assert t["net_priced"] is None and t["mean_net_priced"] is None and t["net"] == -9.0


def test_no_rows():
    t = ft.totals([], _net)
    assert t["trades"] == 0 and t["net"] == 0.0 and t["mean_net"] is None and t["net_priced"] is None
