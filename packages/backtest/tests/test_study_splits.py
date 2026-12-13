"""The study kit's split layer: the convention (ex-date bar is post-split), forward and reverse ratios,
two splits in one path, the refusals, and the committed calendar's shape and a hand cross-check."""

from __future__ import annotations

import pytest

from cherrypick.backtest.study import splits as sp
from cherrypick.backtest.study.splits import Bar, Split

CAL = {
    "AAA": (Split("AAA", "2020-08-31", 4, 1),),
    "REV": (Split("REV", "2021-04-23", 1, 4),),
    "TWO": (Split("TWO", "2021-01-21", 2, 1), Split("TWO", "2022-01-13", 2, 1)),
}


def test_forward_split_lowers_the_old_prices_and_leaves_the_ex_date_bar():
    dates = ["2020-08-27", "2020-08-28", "2020-08-31", "2020-09-01"]
    out = sp.adjust_closes("AAA", dates, [400.0, 500.0, 130.0, 134.0], CAL)
    assert out == [100.0, 125.0, 130.0, 134.0]


def test_reverse_split_raises_the_old_prices_and_shrinks_the_old_volume():
    bars = [Bar("2021-04-22", 5.0, 6.0, 4.0, 5.0, 4000.0), Bar("2021-04-23", 21.0, 22.0, 19.0, 20.0, 1000.0)]
    out = sp.adjust_bars("REV", bars, CAL)
    assert out[0] == Bar("2021-04-22", 20.0, 24.0, 16.0, 20.0, 1000.0)
    assert out[1] == bars[1]


def test_forward_split_grows_the_old_volume():
    bars = [Bar("2020-08-28", 500.0, 500.0, 500.0, 500.0, 100.0), Bar("2020-08-31", 1.0, 1.0, 1.0, 1.0, 5.0)]
    assert sp.adjust_bars("AAA", bars, CAL)[0].volume == 400.0


def test_two_splits_in_one_path_compound():
    dates = ["2021-01-20", "2021-01-21", "2022-01-12", "2022-01-13"]
    assert sp.split_factors(dates, CAL["TWO"]) == [0.25, 0.5, 0.5, 1.0]


def test_a_path_with_no_split_is_unchanged():
    dates = ["2020-01-02", "2020-01-03"]
    assert sp.adjust_closes("AAA", dates, [10.0, 11.0], CAL) == [10.0, 11.0]


def test_a_path_starting_on_or_after_the_ex_date_is_unchanged():
    dates = ["2020-08-31", "2020-09-01"]
    assert sp.adjust_closes("AAA", dates, [130.0, 134.0], CAL) == [130.0, 134.0]


def test_a_split_after_the_last_bar_changes_nothing():
    assert sp.adjust_closes("AAA", ["2020-08-27", "2020-08-28"], [400.0, 500.0], CAL) == [400.0, 500.0]


def test_an_unknown_ticker_is_a_no_op():
    assert sp.adjust_closes("ZZZZ", ["2020-08-28", "2020-08-31"], [1.0, 2.0], CAL) == [1.0, 2.0]
    assert sp.splits_for("ZZZZ") == ()


def test_a_ticker_is_matched_upper_cased_and_trimmed():
    # A lower-case or padded name must find its splits, or the path would come back raw across the split.
    for name in ("aapl", " AAPL ", "Aapl"):
        assert sp.splits_for(name) == sp.splits_for("AAPL") != ()
    adjusted = sp.adjust_closes(" aaa", ["2020-08-28", "2020-08-31"], [400.0, 100.0], CAL)
    assert adjusted == [100.0, 100.0]


def test_an_empty_path_is_empty():
    assert sp.adjust_closes("AAA", [], [], CAL) == []


@pytest.mark.parametrize("to, for_", [(0, 1), (1, 0), (-2, 1), (2, -1)])
def test_a_ratio_that_is_not_positive_is_refused(to, for_):
    with pytest.raises(ValueError, match="not positive"):
        Split("AAA", "2020-08-31", to, for_)


def test_a_bad_date_and_a_path_out_of_order_are_refused():
    with pytest.raises(ValueError):
        Split("AAA", "2020-13-01", 2, 1)
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        Split("AAA", "20200831", 2, 1)
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        sp.split_factors(["20200828", "20200831"], CAL["AAA"])
    with pytest.raises(ValueError, match="strictly increasing"):
        sp.split_factors(["2020-08-31", "2020-08-28"], CAL["AAA"])
    with pytest.raises(ValueError, match="strictly increasing"):
        sp.split_factors(["2020-08-28", "2020-08-28"], CAL["AAA"])
    with pytest.raises(ValueError, match="differ in length"):
        sp.adjust_closes("AAA", ["2020-08-28"], [1.0, 2.0], CAL)


def test_matches_the_technicals_adjustment_on_the_same_splits():
    adj = pytest.importorskip("cherrypick.technicals.adjust")
    dates = ["2021-01-20", "2021-01-21", "2022-01-12", "2022-01-13", "2022-01-14"]
    raw = [10.0, 20.0, 21.0, 40.0, 41.0]
    ours = sp.adjust_closes("TWO", dates, raw, CAL)
    bars = [adj.Bar(d, c, c, c, c, 1.0) for d, c in zip(dates, raw, strict=True)]
    theirs = adj.adjust(bars, [adj.Split(s.ex_date, s.to, s.for_) for s in CAL["TWO"]])
    assert ours == pytest.approx([b.close for b in theirs])


# The committed calendar.

# Splits known by hand, as (ticker, ex-date, to, for): Apple 4-for-1 (2020-08-31), Nvidia 10-for-1
# (2024-06-10), Amazon 20-for-1 (2022-06-06), Alphabet 20-for-1 (2022-07-18), Walmart 3-for-1
# (2024-02-26), Visa 4-for-1 (2015-03-19), TQQQ 3-for-1 (2018-05-24), VXX's reverse splits
# (2021-04-23, 2023-03-07, 2024-07-24, one for four), SVXY's 1-for-4 (2018-09-18), Tesla 5-for-1
# (2020-08-31; Dolt records it 4-for-1), GE's 1-for-8 (2021-08-02; its spin-offs are not splits).
KNOWN = [
    ("TSLA", "2020-08-31", 5, 1),
    ("GE", "2021-08-02", 1, 8),
    ("AAPL", "2020-08-31", 4, 1),
    ("NVDA", "2024-06-10", 10, 1),
    ("AMZN", "2022-06-06", 20, 1),
    ("GOOGL", "2022-07-18", 20, 1),
    ("WMT", "2024-02-26", 3, 1),
    ("V", "2015-03-19", 4, 1),
    ("TQQQ", "2018-05-24", 3, 1),
    ("VXX", "2021-04-23", 1, 4),
    ("VXX", "2023-03-07", 1, 4),
    ("VXX", "2024-07-24", 1, 4),
    ("SVXY", "2018-09-18", 1, 4),
]


def test_the_calendar_parses_and_is_not_empty():
    cal = sp.load_calendar()
    assert len(cal) >= 10
    assert sum(len(v) for v in cal.values()) >= 30


def test_the_calendar_is_sorted_without_duplicates_and_positive():
    rows = [(s.ticker, s.ex_date, s.to, s.for_) for v in sp.load_calendar().values() for s in v]
    keys = [r[:2] for r in rows]
    assert keys == sorted(keys)
    assert len(set(keys)) == len(keys)
    assert all(r[2] > 0 and r[3] > 0 for r in rows)


@pytest.mark.parametrize("ticker, ex, to, for_", KNOWN)
def test_the_calendar_holds_the_known_splits(ticker, ex, to, for_):
    assert Split(ticker, ex, to, for_) in sp.splits_for(ticker)


def test_real_path_across_a_known_split_is_continuous():
    # Apple closed 499.23 on 2020-08-28 and 129.04 on 2020-08-31: the adjusted pair is a normal move.
    out = sp.adjust_closes("AAPL", ["2020-08-28", "2020-08-31"], [499.23, 129.04])
    assert out[0] == pytest.approx(124.8075)
    assert out[1] == 129.04


def test_a_calendar_out_of_order_or_repeated_is_refused(tmp_path):
    head = "ticker,ex_date,to,for\n"
    bad_order = tmp_path / "order.csv"
    bad_order.write_text(head + "B,2020-01-01,2,1\nA,2020-01-01,2,1\n", encoding="utf-8")
    dup = tmp_path / "dup.csv"
    dup.write_text(head + "A,2020-01-01,2,1\nA,2020-01-01,2,1\n", encoding="utf-8")
    zero = tmp_path / "zero.csv"
    zero.write_text(head + "A,2020-01-01,0,1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="not sorted"):
        sp.load_calendar(bad_order)
    with pytest.raises(ValueError, match="twice"):
        sp.load_calendar(dup)
    with pytest.raises(ValueError, match="not positive"):
        sp.load_calendar(zero)
