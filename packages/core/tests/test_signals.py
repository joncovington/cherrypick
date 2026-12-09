"""core.signals: each kind fires on a series built for it and never on its mirror, the event and state
forms agree, no firing reads a later bar, and each firing rule holds on a series built to break it."""

from __future__ import annotations

import random

import pytest

from cherrypick.core import signals as sg
from cherrypick.core.signals import Bar

DAY1, DAY2, DAY3 = "2026-01-05", "2026-01-06", "2026-01-07"
CLOSE = {"name": "close"}


def bars(closes, session=DAY1, size=5, opens=None):
    """5-minute bars from 09:30; each opens at the previous close (or `opens`), with the bar's range
    the span of its open and close."""
    out = []
    prev = closes[0] if opens is None else opens
    for i, c in enumerate(closes):
        o = prev if i else (closes[0] if opens is None else opens)
        out.append(Bar(session, 570 + i * size, 570 + (i + 1) * size, o, max(o, c), min(o, c), c))
        prev = c
    return out


def mirror(bs, about=100.0):
    return [
        Bar(
            b.session,
            b.start,
            b.end,
            2 * about - b.open,
            2 * about - b.low,
            2 * about - b.high,
            2 * about - b.close,
        )
        for b in bs
    ]


def fired(spec, bs):
    return [f.index for f in sg.firings(spec, bs)]


def cross(level, direction="above", **rules):
    return {"kind": "cross", "a": CLOSE, "b": level, "direction": direction, "seed": True, **rules}


# --- bars ---------------------------------------------------------------------------------------------


def test_from_trail_returns_only_completed_bars_inside_the_session():
    trail = [(560, 1.0), (570, 10.0), (572, 12.0), (574, 9.0), (575, 11.0), (581, 13.0), (960, 99.0)]
    out = sg.from_trail(DAY1, trail, 5)
    assert [(b.start, b.open, b.high, b.low, b.close) for b in out] == [
        (570, 10.0, 12.0, 9.0, 9.0),
        (575, 11.0, 11.0, 11.0, 11.0),
        (580, 13.0, 13.0, 13.0, 13.0),
    ]
    # At 10:44 the 10:40 bar is still forming, so it is not a bar yet.
    assert [b.start for b in sg.from_trail(DAY1, trail, 5, until=584)] == [570, 575]


def test_daily_bars_sort_by_session():
    rows = [
        {"session": DAY2, "open": 2, "high": 3, "low": 1, "close": 2},
        {"session": DAY1, "open": 1, "high": 1, "low": 1, "close": 1},
    ]
    assert [b.session for b in sg.daily(rows)] == [DAY1, DAY2]


# --- kinds --------------------------------------------------------------------------------------------


def test_a_level_cross_fires_where_it_crosses_and_never_on_its_mirror():
    bs = bars([100, 101, 103, 106, 104, 107])  # up through 105, back under, up through again
    assert fired(cross(105), bs) == [3, 5]
    assert fired(cross(105), mirror(bs)) == []
    assert fired(cross(95, "below"), mirror(bs)) == [3, 5]


def test_a_series_already_past_the_level_when_defined_has_not_crossed():
    assert fired(cross(105), bars([110, 111, 112])) == []


def test_a_line_cross_fires_once_the_fast_line_passes_the_slow():
    closes = [110, 108, 106, 104, 102, 100, 102, 105, 109, 114]
    spec = {
        "kind": "cross",
        "a": {"name": "ema", "n": 2},
        "b": {"name": "ema", "n": 4},
        "direction": "above",
        "seed": True,
    }
    bs = bars(closes)
    got = fired(spec, bs)
    assert len(got) == 1 and got[0] >= 6
    assert fired(spec, mirror(bs)) == []


def test_a_range_fires_on_entering_and_on_leaving():
    bs = bars([90, 95, 101, 103, 99, 112, 115])
    enters = {"kind": "range", "a": CLOSE, "low": 100, "high": 110, "direction": "enters", "seed": True}
    assert fired(enters, bs) == [2]
    assert fired({**enters, "direction": "exits"}, bs) == [4]


def test_a_gap_fires_on_the_first_bar_of_the_session_and_not_on_the_mirror():
    bs = bars([100, 100, 100]) + bars([102, 103], session=DAY2, opens=101.5)
    spec = {"kind": "gap", "direction": "up", "pct": 1.0}
    assert fired(spec, bs) == [3]
    assert fired(spec, mirror(bs)) == []
    assert fired({**spec, "direction": "down"}, mirror(bs)) == [3]


def test_a_gap_at_the_first_bars_close_reads_that_close_not_the_open():
    # Opens 1.5% up, but the first bar closes only 0.5% up: a gap at the open, none at its close.
    bs = bars([100, 100, 100]) + bars([100.5, 103], session=DAY2, opens=101.5)
    spec = {"kind": "gap", "direction": "up", "pct": 1.0}
    assert fired(spec, bs) == [3]
    assert fired({**spec, "at": "first_bar_close"}, bs) == []
    late = bars([100, 100, 100]) + bars([101.2, 103], session=DAY2, opens=100.2)
    assert fired(spec, late) == [] and fired({**spec, "at": "first_bar_close"}, late) == [3]
    assert fired({**spec, "at": "open"}, late) == []


def test_at_is_a_gap_parameter_only_and_names_open_or_the_first_bars_close():
    with pytest.raises(ValueError, match="signal.at"):
        sg.validate({"kind": "gap", "direction": "up", "pct": 1.0, "at": "09:35"})
    with pytest.raises(ValueError, match="unknown key 'at'"):
        sg.validate({"kind": "change", "direction": "up", "pct": 1.0, "at": "open"})


def test_a_gap_fill_fires_when_price_trades_back_to_the_prior_close():
    bs = bars([100, 100]) + bars([101, 100.5, 99.8, 101], session=DAY2, opens=101.5)
    assert fired({"kind": "gap_fill", "min_pct": 1.0}, bs) == [4]
    assert fired({"kind": "gap_fill", "min_pct": 2.0}, bs) == []


def test_a_change_from_the_open_fires_once_it_reaches_the_percent():
    bs = bars([100, 100.4, 100.6, 100.2, 100.7], opens=100)
    spec = {"kind": "change", "from": "open", "direction": "up", "pct": 0.5}
    assert fired(spec, bs) == [2, 4]  # back under 0.5% at bar 3 re-arms it
    assert fired({**spec, "first_of_day": True}, bs) == [2]
    assert fired(spec, mirror(bs)) == []


def test_an_opening_range_break_waits_for_the_range_to_finish():
    # Six 5-minute bars make the 30-minute range 99..101; bar 4 dips under it but the range is not done.
    closes = [100, 101, 99.5, 100, 98, 100.5, 100, 98.5, 97]
    bs = bars(closes, opens=100)
    spec = {"kind": "opening_range", "minutes": 30, "side": "below"}
    lo = min(b.low for b in bs[:6])
    first = next(i for i in range(6, len(bs)) if bs[i].close < lo)
    assert fired(spec, bs) == [first]
    assert fired({**spec, "minutes": 32}, bs) == []  # 5-minute bars cannot make a 32-minute range


def test_a_prior_session_high_break_needs_the_prior_session():
    bs = bars([100, 102, 101]) + bars([101, 102.5, 103], session=DAY2, opens=101)
    spec = {"kind": "prior_session", "side": "high"}
    assert fired(spec, bs) == [4]
    assert fired(spec, bs[3:]) == []


def test_new_highs_in_a_row_fire_once_and_again_after_a_pause():
    bs = bars([100, 101, 102, 103, 102.5, 104])
    spec = {"kind": "new_extreme", "side": "high", "lookback": "session"}
    assert fired(spec, bs) == [1, 5]
    assert fired({**spec, "side": "low"}, bs) == []


def test_consecutive_closes():
    bs = bars([100, 99, 100, 101, 102, 101, 102])
    spec = {"kind": "consecutive", "n": 3, "direction": "up", "seed": True}
    assert fired(spec, bs) == [4]
    assert fired(spec, mirror(bs)) == []


def test_a_run_of_lower_lows_reads_the_lows_not_the_closes():
    # Closes rise bar on bar while each low falls below the one before.
    bs = [
        Bar(DAY1, 570 + i * 5, 575 + i * 5, 100.0 + i, 101.0 + i, lo, 100.5 + i)
        for i, lo in enumerate([99.0, 99.5, 98.0, 97.0, 96.0])
    ]
    lows = {"kind": "consecutive", "n": 3, "direction": "down", "price": "low", "seed": True}
    assert fired(lows, bs) == [4]  # the first run of three lower lows, after one that was not
    assert fired({k: v for k, v in lows.items() if k != "price"}, bs) == []  # the closes never fall
    assert fired({**lows, "price": "high"}, bs) == []  # nor do the highs


def test_a_source_read_bars_ago_is_its_own_value_that_many_bars_earlier():
    bs = bars([100, 102, 101, 104, 103, 106, 105, 108, 107, 110])
    rsi = {"name": "rsi", "n": 2}
    now = sg.source(rsi, bs, seed=True)
    back = sg.source({**rsi, "ago": 3}, bs, seed=True)
    assert back == [None, None, None, *now[:-3]]
    # Without seed each session starts cold: the lag never reaches into the session before.
    two = bs + bars([110, 111, 112, 113], session=DAY2)
    cold = sg.source({**rsi, "ago": 1}, two, seed=False)
    assert cold[len(bs)] is None


def test_a_lagged_source_feeds_a_cross_and_a_range():
    bs = bars([100, 99, 98, 101, 103, 104, 102])
    lagged = {"name": "close", "ago": 2}
    assert fired({**cross(100), "a": lagged}, bs) == [5]
    inside = {"kind": "range", "a": lagged, "low": 98.5, "high": 99.5, "direction": "enters", "seed": True}
    assert fired(inside, bs) == [3]


def test_ibs_is_where_the_close_sits_in_the_bars_range_and_a_flat_bar_has_none():
    bs = [
        Bar(DAY1, 570, 575, 100.0, 104.0, 100.0, 101.0),  # IBS 0.25
        Bar(DAY1, 575, 580, 101.0, 102.0, 98.0, 101.0),  # 0.75
        Bar(DAY1, 580, 585, 101.0, 101.0, 101.0, 101.0),  # flat: undefined
        Bar(DAY1, 585, 590, 101.0, 105.0, 101.0, 101.4),  # 0.1
    ]
    assert sg.source({"name": "ibs"}, bs, seed=True) == [0.25, 0.75, None, pytest.approx(0.1)]
    below = {"kind": "cross", "a": {"name": "ibs"}, "b": 0.2, "direction": "below", "seed": True}
    assert fired(below, bs) == [3]  # armed at 0.75, not re-armed by the flat bar, fired at 0.1


# --- firing rules ------------------------------------------------------------------------------------


def test_confirmation_needs_the_state_to_hold_for_that_many_bars():
    poke = bars([100, 106, 104, 104])
    held = bars([100, 106, 107, 104])
    assert fired(cross(105), poke) == [1]
    assert fired(cross(105, confirm=2), poke) == []
    assert fired(cross(105, confirm=2), held) == [2]


def test_reset_rearms_only_past_the_distance():
    bs = bars([100, 106, 104, 106, 99, 106])
    assert fired(cross(105), bs) == [1, 3, 5]
    assert fired(cross(105, reset=3), bs) == [1, 5]


def test_first_of_day_and_latest():
    bs = bars([100, 106, 104, 106, 104, 106])
    assert fired(cross(105, first_of_day=True), bs) == [1]
    assert fired(cross(105, latest="09:45"), bs) == [1]  # bar 1 closes 09:40, bar 3 at 09:50
    assert fired(cross(105, latest="09:35"), bs) == []


def test_only_when_filters_a_firing_without_counting_it():
    bs = bars([100, 106, 104, 106])
    gate = {"kind": "new_extreme", "side": "high", "lookback": "session"}
    # Bar 1 is a new high, bar 3 equals it (not a new high): only bar 1 survives the filter.
    assert fired(cross(105, only_when=[gate]), bs) == [1]
    never = {"kind": "change", "from": "open", "direction": "down", "pct": 50.0}
    assert fired(cross(105, only_when=[never], first_of_day=True), bs) == []


def test_a_filter_on_its_own_interval_reads_only_its_last_completed_bar():
    # Five-minute closes; the filter reads fifteen-minute bars, closing 102, 105 and 100.
    bs = bars([100, 101, 102, 103, 104, 105, 103, 104, 100])
    wide_above = {**cross(102.5), "bar_minutes": 15}
    assert [b.close for b in sg.widen(bs, 15)] == [102, 105, 100]
    # The trigger fires at bars 4 (09:55) and 7 (10:10). At 09:55 the 09:45 bar (102) is the last one
    # completed, and the 10:00 bar still forming would read 105; at 10:10 the 10:00 bar (105) is, and
    # the forming 10:15 bar would read 100. Only the firing at bar 7 passes.
    assert fired(cross(103.5), bs) == [4, 7]
    assert fired(cross(103.5, only_when=[wide_above]), bs) == [7]
    # A trigger bar ending where a fifteen-minute bar ends reads that bar, completed with it.
    edge = bars([100, 101, 104, 102, 102, 101])
    assert fired(cross(103.5, only_when=[{**cross(103), "bar_minutes": 15}]), edge) == [2]


def test_a_filter_on_its_own_interval_is_undefined_until_a_bar_completes_and_carries_across_the_close():
    bs = bars([103, 104, 103, 104, 105, 106]) + bars([100, 104, 103, 104], session=DAY2)
    wide_above = {**cross(102.5), "bar_minutes": 15}
    trigger = {"kind": "cross", "a": CLOSE, "b": 103.5, "direction": "above", "seed": False}
    # Day 1 fires at bar 1 (09:40), before any fifteen-minute bar has completed; day 2 at bar 7 reads
    # day 1's last fifteen-minute bar (106), and at bar 9 its own 09:45 bar (103).
    assert fired(trigger, bs) == [1, 3, 7, 9]
    assert fired({**trigger, "only_when": [wide_above]}, bs) == [3, 7, 9]
    below = {**cross(102.5, "below"), "bar_minutes": 15}
    assert fired({**trigger, "only_when": [below]}, bs) == []


def test_widened_bars_are_the_bars_the_trail_would_cut_at_that_width():
    rnd = random.Random(7)
    trail = [(570 + m, round(100 + rnd.uniform(-2, 2), 2), rnd.randint(1, 9)) for m in range(0, 390, 2)]
    assert sg.widen(sg.from_trail(DAY1, trail, 5), 15) == sg.from_trail(DAY1, trail, 15)
    assert sg.widen(sg.from_trail(DAY1, trail, 5), 60) == sg.from_trail(DAY1, trail, 60)
    hours = sg.widen(sg.from_trail(DAY1, trail, 5), 60)
    assert [(b.start, b.end) for b in hours[:2]] == [(570, 630), (630, 690)]  # cut from 09:30
    assert (hours[-1].start, hours[-1].end) == (930, 960)  # the last one ends at the close
    assert sg.widen(sg.from_trail(DAY1, trail[:-1] + [(959, 1.0)], 5), 60)[-1].volume is None


def test_a_bar_wider_than_the_filters_interval_is_refused():
    with pytest.raises(ValueError, match="15-minute"):
        sg.widen(bars([100, 101], size=10), 15)
    with pytest.raises(ValueError, match="15-minute"):
        sg.widen([Bar(DAY1, 565, 570, 1, 1, 1, 1)], 15)  # before the open
    daily = sg.daily([{"session": DAY1, "open": 1, "high": 2, "low": 0.5, "close": 1.5}])
    with pytest.raises(ValueError, match="15-minute"):
        sg.firings(cross(1, only_when=[{**cross(1), "bar_minutes": 15}]), daily)


def test_seed_false_starts_every_session_cold():
    bs = bars([100, 101, 102]) + bars([103, 104, 105], session=DAY2)
    spec = {"kind": "cross", "a": {"name": "sma", "n": 3}, "b": 0, "direction": "above", "seed": False}
    assert sg.state(spec, bs) == [None, None, True, None, None, True]
    assert sg.state({**spec, "seed": True}, bs) == [None, None, True, True, True, True]


# --- validation ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        ({"kind": "nope"}, "signal.kind"),
        ({**cross(105), "color": 1}, "unknown key 'color'"),
        ({"kind": "gap", "direction": "up"}, "needs 'pct'"),
        ({"kind": "gap", "direction": "sideways", "pct": 1}, "signal.direction"),
        ({"kind": "consecutive", "n": 3, "direction": "up", "seed": True, "reset": 1}, "signal.reset"),
        ({**cross(105), "a": {"name": "rsi"}}, "signal.a: rsi needs 'n'"),
        (
            {**cross(105), "a": {"name": "macd", "fast": 12, "slow": 26, "signal": 9, "output": "x"}},
            "signal.a.output",
        ),
        ({**cross(105), "only_when": [{"kind": "gap"}]}, "signal.only_when[0]"),
        ({**cross(105), "latest": "25:00"}, "signal.latest"),
        ({**cross(105), "confirm": 0}, "signal.confirm"),
        ({**cross(105), "bar_minutes": 15}, "unknown key 'bar_minutes'"),
        ({**cross(105), "a": {"name": "rsi", "n": 2, "ago": 0}}, "signal.a.ago"),
        ({**cross(105), "a": {"name": "rsi", "n": 2, "ago": -1}}, "signal.a.ago"),
        ({**cross(105), "a": {"name": "rsi", "n": 2, "ago": 1.5}}, "signal.a.ago"),
        ({**cross(105), "a": {"name": "rsi", "n": 2, "ago": True}}, "signal.a.ago"),
        ({**cross(105), "a": {"name": "ibs", "n": 2}}, "unknown key 'n' for ibs"),
        ({"kind": "consecutive", "n": 3, "direction": "up", "seed": True, "price": "hlc3"}, "signal.price"),
        ({**cross(105), "only_when": [{**cross(1), "bar_minutes": 0}]}, "signal.only_when[0].bar_minutes"),
        ({**cross(105), "only_when": [{**cross(1), "bar_minutes": 15, "x": 1}]}, "only_when[0]: unknown"),
    ],
)
def test_validate_refuses_with_the_path(spec, message):
    with pytest.raises(ValueError, match=message.replace("[", r"\[").replace("]", r"\]")):
        sg.validate(spec)


# --- properties over random sessions ----------------------------------------------------------------

SPECS = [
    cross(100),
    cross(100, "below", confirm=2),
    {"kind": "cross", "a": {"name": "rsi", "n": 5}, "b": 60, "direction": "above", "seed": True, "reset": 5},
    {
        "kind": "cross",
        "a": {"name": "ema", "n": 3},
        "b": {"name": "ema", "n": 8},
        "direction": "below",
        "seed": False,
    },
    {
        "kind": "cross",
        "a": {"name": "macd", "fast": 3, "slow": 6, "signal": 3, "output": "line"},
        "b": {"name": "macd", "fast": 3, "slow": 6, "signal": 3, "output": "signal"},
        "direction": "above",
        "seed": True,
    },
    {
        "kind": "cross",
        "a": {"name": "stochastic", "k_period": 5, "k_smooth": 2, "d_smooth": 2, "output": "k"},
        "b": 80,
        "direction": "above",
        "seed": True,
    },
    {"kind": "range", "a": CLOSE, "low": 99, "high": 101, "direction": "exits", "seed": True},
    {"kind": "gap", "direction": "down", "pct": 0.2},
    {"kind": "gap_fill", "min_pct": 0.2},
    {"kind": "change", "from": "prior_close", "direction": "up", "pct": 0.3, "first_of_day": True},
    {"kind": "opening_range", "minutes": 15, "side": "above"},
    {"kind": "prior_session", "side": "low"},
    {"kind": "new_extreme", "side": "high", "lookback": 6},
    {"kind": "consecutive", "n": 2, "direction": "down", "seed": False, "latest": "11:00"},
    cross(100, only_when=[{"kind": "new_extreme", "side": "high", "lookback": "session"}]),
    {"kind": "distance", "side": "high", "lookback": "session", "direction": "beyond", "pct": 0.3},
    {"kind": "distance", "side": "low", "lookback": 8, "direction": "within", "pct": 0.1, "reset": 0.2},
    {"kind": "event", "event": "fomc", "timing": "before", "days": 1, "unit": "sessions", "at": "10:00"},
    {"kind": "candle", "pattern": "bullish_engulfing"},
    {"kind": "candle", "pattern": "inside_bar", "first_of_day": True},
    cross(
        100,
        only_when=[
            {"kind": "event", "event": "fomc", "timing": "on", "days": 0, "unit": "sessions", "at": "09:30"}
        ],
    ),
    {"kind": "level_break", "side": "resistance", "k": 2},
    {"kind": "level_break", "side": "support", "k": 1, "confirm": 2},
    {"kind": "trendline_break", "side": "resistance", "k": 2},
    {"kind": "trendline_break", "side": "support", "k": 1, "reset": 0.2},
    {"kind": "consolidation_break", "n": 4, "max_pct": 0.8, "side": "above"},
    {
        "kind": "cross",
        "a": {"name": "dmi", "n": 5, "output": "plus"},
        "b": {"name": "dmi", "n": 5, "output": "minus"},
        "direction": "above",
        "seed": True,
    },
    {"kind": "cross", "a": {"name": "adxr", "n": 3}, "b": 30, "direction": "above", "seed": False},
    {"kind": "cross", "a": {"name": "rsi", "n": 3, "ago": 2}, "b": 50, "direction": "above", "seed": True},
    {
        "kind": "cross",
        "a": CLOSE,
        "b": {"name": "ema", "n": 3, "ago": 1},
        "direction": "below",
        "seed": False,
    },
    {"kind": "cross", "a": {"name": "ibs"}, "b": 0.3, "direction": "below", "seed": True},
    {"kind": "consecutive", "n": 2, "direction": "up", "price": "high", "seed": True},
    {
        "kind": "cross",
        "a": CLOSE,
        "b": {"name": "ema", "n": 3},
        "direction": "above",
        "seed": True,
        "only_when": [{**cross({"name": "sma", "n": 2}), "bar_minutes": 15}],
    },
]


def test_the_trend_strength_sources_read_the_indicators_by_name():
    from cherrypick.core import indicators as ind

    bs = random_bars(0)
    hlc = ([b.high for b in bs], [b.low for b in bs], [b.close for b in bs])
    plus, minus = ind.directional(*hlc, 5)
    assert plus != minus
    assert sg.source({"name": "dmi", "n": 5, "output": "plus"}, bs, seed=True) == plus
    assert sg.source({"name": "dmi", "n": 5, "output": "minus"}, bs, seed=True) == minus
    assert sg.source({"name": "adxr", "n": 5}, bs, seed=True) == ind.adxr(*hlc, 5)
    assert ind.adxr(*hlc, 5) != ind.adx(*hlc, 5)
    with pytest.raises(ValueError, match="output"):
        sg.validate(cross({"name": "dmi", "n": 5, "output": "x"}))


#: The stars want a body gap, which `random_bars` never has (each bar opens at the close before).
STAR_SPECS = [
    {"kind": "candle", "pattern": name, "penetration": 0.1, **({"body_pct": 40} if "doji" in name else {})}
    for name in ("morning_star", "evening_star", "morning_doji_star", "evening_doji_star")
]

EVENTS = {"fomc": [DAY2]}


def random_bars(seed):
    rnd = random.Random(seed)
    out, price = [], 100.0
    for session in (DAY1, DAY2, DAY3):
        price += rnd.uniform(-1, 1)  # an overnight gap
        closes = []
        for _ in range(24):
            price += rnd.uniform(-0.6, 0.6)
            closes.append(round(price, 2))
        out += bars(closes, session=session, opens=round(price - rnd.uniform(-0.5, 0.5), 2))
    return out


def gapped_bars(seed):
    """Random bars each opening away from the close before, so bodies can gap as a star's do."""
    rnd = random.Random(seed)
    out, price = [], 100.0
    for session in (DAY1, DAY2, DAY3):
        for i in range(20):
            o = price + rnd.uniform(-1.5, 1.5)
            c = o + rnd.uniform(-2, 2)
            hi, lo = max(o, c) + rnd.uniform(0, 0.5), min(o, c) - rnd.uniform(0, 0.5)
            out.append(Bar(session, 570 + 5 * i, 575 + 5 * i, o, hi, lo, c))
            price = c
    return out


#: Each family of specs, the random bars it is read on, and how many of them may never fire there.
SERIES = {"plain": (SPECS, random_bars, 2), "gapped": (STAR_SPECS, gapped_bars, 0)}


@pytest.mark.parametrize("series", sorted(SERIES))
@pytest.mark.parametrize("seed", range(6))
def test_the_event_form_fires_only_where_the_state_holds(seed, series):
    specs, make, _ = SERIES[series]
    bs = make(seed)
    for spec in specs:
        st = sg.state(spec, bs, EVENTS)
        for f in sg.firings(spec, bs, EVENTS):
            assert st[f.index] is True, (spec, f)


@pytest.mark.parametrize("series", sorted(SERIES))
@pytest.mark.parametrize("seed", range(6))
def test_no_firing_reads_a_later_bar(seed, series):
    """Truncation invariance: what fired on the first k bars is exactly what the whole series says fired
    there. A signal that peeked at the next bar would change its past when the future is cut off."""
    specs, make, _ = SERIES[series]
    bs = make(seed)
    for spec in specs:
        full = sg.firings(spec, bs, EVENTS)
        for k in range(1, len(bs) + 1, 3):
            assert sg.firings(spec, bs[:k], EVENTS) == [f for f in full if f.index < k], (spec, k)


@pytest.mark.parametrize("series", sorted(SERIES))
def test_the_random_specs_fire_at_all(series):
    """The properties above mean little if nothing fires: most of the specs fire on some seed."""
    specs, make, silent = SERIES[series]
    hits = sum(any(sg.firings(spec, make(s), EVENTS) for s in range(6)) for spec in specs)
    assert hits >= len(specs) - silent


# --- distance -----------------------------------------------------------------------------------------


def test_distance_within_and_beyond_a_high():
    bs = bars([100, 102, 101.9, 100.5, 101.95])
    within = {"kind": "distance", "side": "high", "lookback": "session", "direction": "within", "pct": 0.2}
    # The first bar is the session's high so far (0% away); it stays within through bar 2, bar 3 is
    # 1.5% under the 102 high, and bar 4 is back within 0.2%.
    assert fired(within, bs) == [0, 4]
    assert fired({**within, "direction": "beyond", "pct": 1.0}, bs) == [3]


# --- market events ------------------------------------------------------------------------------------


def event(timing, days, unit="sessions", at="10:00", label="fomc"):
    return {"kind": "event", "event": label, "timing": timing, "days": days, "unit": unit, "at": at}


def three_days():
    # Friday 2026-01-09, Monday 01-12, Tuesday 01-13.
    return (
        bars([100] * 12, session="2026-01-09")
        + bars([100] * 12, session="2026-01-12")
        + bars([100] * 12, session="2026-01-13")
    )


def test_an_event_fires_once_at_its_time_on_its_target_session():
    bs = three_days()
    got = sg.firings(event("on", 0), bs, {"fomc": ["2026-01-12"]})
    assert [(f.session, f.minute) for f in got] == [("2026-01-12", 600)]


def test_sessions_before_skip_the_weekend_and_calendar_days_do_not():
    bs = three_days()
    ev = {"fomc": ["2026-01-12"]}
    assert [f.session for f in sg.firings(event("before", 1), bs, ev)] == ["2026-01-09"]
    # One calendar day before a Monday is a Sunday: no session, so it never fires.
    assert sg.firings(event("before", 1, unit="calendar"), bs, ev) == []
    assert [f.session for f in sg.firings(event("after", 1), bs, ev)] == ["2026-01-13"]


def test_an_event_the_caller_did_not_supply_is_refused():
    with pytest.raises(ValueError, match="no dates given for event 'cpi'"):
        sg.firings(event("on", 0, label="cpi"), three_days(), {"fomc": []})
    with pytest.raises(ValueError, match="signal.days"):
        sg.validate(event("on", 1))


# --- candles ------------------------------------------------------------------------------------------


def bar(o, h, lo, c, i=0, session=DAY1):
    return Bar(session, 570 + 5 * i, 575 + 5 * i, o, h, lo, c)


def pattern(name, **params):
    return {"kind": "candle", "pattern": name, **params}


def star_bars(middle=(99.0, 99.5, 98.0, 98.5), third_close=102.0):
    """A down bar (body 105 to 100), a small bar whose body sits under it, and an up bar from 99."""
    return [
        bar(105, 105.5, 99.5, 100),
        bar(*middle, 1),
        bar(99, max(99.2, third_close + 0.2), 98.8, third_close, 2),
    ]


STARS = {
    "morning_star": {"penetration": 0.3},
    "evening_star": {"penetration": 0.3},
    "morning_doji_star": {"penetration": 0.3, "body_pct": 10},
    "evening_doji_star": {"penetration": 0.3, "body_pct": 10},
}


def test_each_pattern_on_a_bar_built_for_it_and_not_on_its_mirror():
    cases = {
        "doji": [bar(100, 101, 99, 100.05)],
        "hammer": [bar(100, 100.6, 97, 100.5)],
        "shooting_star": [bar(100, 103, 99.9, 99.5)],
        "bullish_engulfing": [bar(101, 101.2, 99.8, 100), bar(99.9, 101.5, 99.7, 101.3, 1)],
        "bearish_engulfing": [bar(100, 101.2, 99.8, 101), bar(101.1, 101.3, 99.5, 99.7, 1)],
        "inside_bar": [bar(100, 102, 98, 101), bar(100.5, 101, 99, 100, 1)],
        "outside_bar": [bar(100, 101, 99, 100.5), bar(100.5, 102, 98, 99, 1)],
        "morning_star": star_bars(),
        "morning_doji_star": star_bars((98.5, 99.0, 98.0, 98.55)),  # a 0.05 body in a 1.0 range
    }
    params = {"doji": {"body_pct": 10}, "hammer": {"body_pct": 30, "shadow_ratio": 2}, **STARS}
    params["shooting_star"] = params["hammer"]
    mirror_of = {
        "hammer": "shooting_star",
        "shooting_star": "hammer",
        "bullish_engulfing": "bearish_engulfing",
        "bearish_engulfing": "bullish_engulfing",
        "morning_star": "evening_star",
        "morning_doji_star": "evening_doji_star",
    }
    for name, bs in cases.items():
        spec = pattern(name, **params.get(name, {}))
        assert fired(spec, bs) == [len(bs) - 1], name
        if name in mirror_of:
            assert fired(spec, mirror(bs)) == [], name
            other = mirror_of[name]
            assert fired(pattern(other, **params.get(other, {})), mirror(bs)) == [len(bs) - 1], name


def test_a_star_needs_its_penetration_its_gap_and_a_small_middle():
    star = pattern("morning_star", penetration=0.3)
    # The third close must reach 30% into the first body: 100 + 0.3 x 5 = 101.5.
    assert fired(star, star_bars(third_close=101.6)) == [2]
    assert fired(star, star_bars(third_close=101.4)) == []
    assert fired(star, star_bars(third_close=101.5)) == []  # reaching it exactly is not past it
    assert fired(pattern("morning_star", penetration=0.2), star_bars(third_close=101.4)) == [2]
    # The middle body must sit under the first (its top under 100), and be smaller than both others:
    # 5.5 is over the first's 5 though under the third's 7; 3.5 is under the first's but over the third's 2.6.
    assert fired(star, star_bars((100.2, 100.5, 98.0, 99.8))) == []
    assert fired(star, star_bars((99.5, 99.6, 93.0, 94.0), third_close=106.0)) == []
    assert fired(star, star_bars((99.5, 99.6, 95.5, 96.0), third_close=101.6)) == []
    # The first bar must fall and the third rise.
    rising_first = [bar(95, 100.5, 94.5, 100), *star_bars()[1:]]
    falling_third = [*star_bars()[:2], bar(103, 103.2, 101.8, 102, 2)]
    assert fired(star, rising_first) == [] and fired(star, falling_third) == []
    # A doji star's middle bar is a doji; the plain star's 0.5 body in a 1.5 range is not one at 10%.
    for name in ("morning_doji_star", "evening_doji_star"):
        plain = star_bars() if name.startswith("morning") else mirror(star_bars())
        assert fired(pattern(name, **STARS[name]), plain) == [], name


def test_a_star_reads_the_two_bars_before_it_and_its_penetration_is_a_fraction():
    star = pattern("morning_star", penetration=0.3)
    assert fired(star, star_bars()[1:]) == []
    # Until two bars lie before it, a star is not yet defined rather than false.
    assert sg.state(star, star_bars())[:2] == [None, None]
    # The second bar has one bar before it, never the series' last: rotated, the star's three bars
    # would read as one at index 1 if the bar two back wrapped round to the end.
    rotated = star_bars()[1:] + star_bars()[:1]
    assert fired(star, rotated) == []
    with pytest.raises(ValueError, match="signal.penetration"):
        sg.validate(pattern("morning_star", penetration=30))
    with pytest.raises(ValueError, match="needs 'body_pct'"):
        sg.validate(pattern("morning_doji_star", penetration=0.3))


def test_a_candle_fires_on_every_bar_it_appears_on():
    bs = [bar(100, 103, 97, 101, 0), bar(100.5, 102, 98, 100, 1), bar(100.2, 101, 99, 100.4, 2)]
    assert fired(pattern("inside_bar"), bs) == [1, 2]


def test_a_candle_takes_no_confirmation_or_reset():
    with pytest.raises(ValueError, match="signal.confirm"):
        sg.validate(pattern("inside_bar", confirm=2))
    with pytest.raises(ValueError, match="signal.reset"):
        sg.validate(pattern("inside_bar", reset=1))
    with pytest.raises(ValueError, match="needs 'shadow_ratio'"):
        sg.validate(pattern("hammer", body_pct=30))
    with pytest.raises(ValueError, match="unknown key 'body_pct'"):
        sg.validate(pattern("inside_bar", body_pct=30))


# --- swing breaks -------------------------------------------------------------------------------------


def peaks(highs):
    """Bars with the given highs, each closing 0.5 under its high with a one-point range."""
    return [bar(h - 0.5, h, h - 1, h - 0.5, i) for i, h in enumerate(highs)]


def test_a_level_break_crosses_the_latest_confirmed_swing_high():
    bs = bars([100, 102, 101, 101.5, 103])  # a swing high of 102 at bar 1, confirmed at bar 2
    spec = {"kind": "level_break", "side": "resistance", "k": 1}
    assert fired(spec, bs) == [4]
    assert fired(spec, mirror(bs)) == []
    assert fired({**spec, "side": "support"}, mirror(bs)) == [4]


def test_a_swing_point_is_not_read_before_it_is_confirmed():
    # Bar 2's 103 is a swing high with k=2 only once bars 3 and 4 have stayed under it: until bar 4 there
    # is no level at all, then the close is under it, then bar 5 clears it.
    bs = peaks([99, 100, 103, 101, 100.5, 104.5])
    spec = {"kind": "level_break", "side": "resistance", "k": 2}
    assert sg.state(spec, bs) == [None, None, None, None, False, True]
    assert fired(spec, bs) == [5]


def test_a_trendline_break_crosses_the_line_through_two_swing_highs():
    # Swing highs 105 at bar 1 and 103 at bar 3 make a line falling a point a bar; confirmed at bar 4.
    bs = peaks([100, 105, 101, 103, 100, 100.5, 101, 102.5])
    trend = {"kind": "trendline_break", "side": "resistance", "k": 1}
    assert fired(trend, bs) == [6]  # the line is at 100 there and the bar closes at 100.5
    # The flat level at the latest swing high (103) is never cleared.
    assert fired({"kind": "level_break", "side": "resistance", "k": 1}, bs) == []
    assert fired(trend, mirror(bs)) == []
    assert fired({**trend, "side": "support"}, mirror(bs)) == [6]


def test_a_consolidation_break_needs_a_tight_range_first():
    tight = bars([100, 100.2, 99.9, 100.1, 100.0, 101.2], opens=100)
    spec = {"kind": "consolidation_break", "n": 4, "max_pct": 0.5, "side": "above"}
    assert fired(spec, tight) == [5]
    assert fired({**spec, "max_pct": 0.1}, tight) == []
    assert fired(spec, mirror(tight)) == []
    assert fired({**spec, "side": "below"}, mirror(tight)) == [5]
