"""core.indicators: the stochastic and MACD series added for core.signals. The rest is the copy
technicals' own tests have always pinned (they now run against this module through its re-export)."""

from __future__ import annotations

import pytest

from cherrypick.core import indicators as ind


def test_stochastic_matches_the_definition_by_hand():
    highs = [10, 12, 11, 13, 14, 12]
    lows = [8, 9, 9, 10, 11, 10]
    closes = [9, 11, 10, 12, 13, 11]
    k, d = ind.stochastic(highs, lows, closes, 3, 2, 2)
    raw = [None, None]
    for i in range(2, 6):
        hi, lo = max(highs[i - 2 : i + 1]), min(lows[i - 2 : i + 1])
        raw.append(100 * (closes[i] - lo) / (hi - lo))
    want_k = [None, None, None] + [(raw[i - 1] + raw[i]) / 2 for i in range(3, 6)]
    assert k == pytest.approx(want_k)
    assert d[:4] == [None] * 4
    assert d[4:] == pytest.approx([(want_k[3] + want_k[4]) / 2, (want_k[4] + want_k[5]) / 2])


def test_a_flat_window_reads_fifty():
    k, _ = ind.stochastic([5] * 4, [5] * 4, [5] * 4, 3, 1, 1)
    assert k == [None, None, 50.0, 50.0]


def test_macd_is_the_ema_difference_and_its_signal():
    closes = [float(x) for x in [10, 11, 12, 11, 13, 14, 13, 15, 16, 15, 17]]
    line, sig, hist = ind.macd(closes, 3, 5, 3)
    f, s = ind.ema(closes, 3), ind.ema(closes, 5)
    assert line[:4] == [None] * 4
    assert line[4:] == pytest.approx([f[i] - s[i] for i in range(4, 11)])
    assert sig[:6] == [None] * 6
    assert sig[6:] == pytest.approx(ind.ema(line[4:], 3)[2:])
    assert hist[6:] == pytest.approx([line[i] - sig[i] for i in range(6, 11)])


def test_a_gap_inside_a_series_is_refused():
    with pytest.raises(ValueError):
        ind._on_tail(ind.sma, [None, 1.0, None, 2.0], 2)


# The DMI worked by hand with n = 2:
#   bar   +DM  -DM  TR | smoothed +DM  -DM   TR    | +DI     -DI     DX  | ADX  ADXR
#    1     2    0    3 |
#    2     0    0    2 |  1      0     2.5   | 40      0       100 |
#    3     2    0    3 |  1.5    0     2.75  | 54.55   0       100 | 100
#    4     0    1    3 |  0.75   0.5   2.875 | 26.09   17.39   20  |  60   80
DMI_BARS = ([10, 12, 11, 13, 12], [8, 9, 9, 10, 9], [9, 11, 10, 12, 10])


def test_the_directional_indicators_match_the_definition_by_hand():
    plus, minus = ind.directional(*DMI_BARS, 2)
    assert plus[:2] == [None, None] and minus[:2] == [None, None]
    assert plus[2:] == pytest.approx([40.0, 150 / 2.75, 75 / 2.875])
    assert minus[2:] == pytest.approx([0.0, 0.0, 50 / 2.875])
    assert ind.adx(*DMI_BARS, 2) == pytest.approx([None, None, None, 100.0, 60.0])


def test_adxr_averages_adx_with_its_value_n_minus_one_bars_before():
    assert ind.adxr(*DMI_BARS, 2) == pytest.approx([None, None, None, None, 80.0])


def test_no_range_reads_no_direction():
    plus, minus = ind.directional([5.0] * 4, [5.0] * 4, [5.0] * 4, 2)
    assert plus == [None, None, 0.0, 0.0] and minus == [None, None, 0.0, 0.0]


def test_adxr_is_as_long_as_its_input_however_short():
    for size in range(5):
        assert ind.adxr(*(series[:size] for series in DMI_BARS), 3) == [None] * size


def test_adx_reads_a_fall_as_strongly_as_the_mirrored_rise_and_a_flat_series_as_zero():
    highs, lows, closes = DMI_BARS
    fall = ([40 - x for x in lows], [40 - x for x in highs], [40 - x for x in closes])
    plus, minus = ind.directional(*fall, 2)
    assert minus[4] > plus[4]
    assert ind.adx(*fall, 2) == pytest.approx(ind.adx(*DMI_BARS, 2))
    assert ind.adx([5.0] * 5, [5.0] * 5, [5.0] * 5, 2) == [None, None, None, 0.0, 0.0]


def test_ibs_is_the_close_within_the_range_and_none_on_a_flat_bar():
    assert ind.ibs([104.0, 101.0, 100.0], [100.0, 101.0, 98.0], [103.0, 101.0, 98.0]) == [0.75, None, 0.0]
