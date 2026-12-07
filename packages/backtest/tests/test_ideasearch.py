"""The idea search (#1294): a planted losing condition is found and survives, noise is not, the held-out
part's P&L is never read by the search, and features use only what was known before entry."""

import random
from datetime import date, timedelta

import pytest
from cherrypick.core import indicators

from cherrypick.backtest import ideasearch as ids

DRAWS = 300


def _days(n, start=date(2023, 1, 2)):
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _world(n=480, seed=5, planted="smooth"):
    """`n` sessions of bars, VIX and one trade a session, every session earning noise around +20 but
    the planted ones. "smooth": sessions whose prior VIX close is 25-30 lose 100 and 30 or over lose
    160. "cliff": only 30 or over lose, 150. None: noise only."""
    rng = random.Random(seed)
    days = _days(n + 1)
    bars, px = [], 100.0
    for d in days:
        o = px * (1 + rng.gauss(0, 0.004))
        px = o * (1 + rng.gauss(0, 0.008))
        bars.append({"session": d, "open": round(o, 4), "close": round(px, 4)})
    vix = {d: rng.choice([13, 17, 22, 27, 33]) + rng.random() for d in days}
    trades = []
    for k, d in enumerate(days[1:], start=1):
        net, v = rng.gauss(20, 60), vix[days[k - 1]]
        if planted == "smooth" and v >= 25:
            net = rng.gauss(-160 if v >= 30 else -100, 60)
        elif planted == "cliff" and v >= 30:
            net = rng.gauss(-150, 60)
        trades.append(
            {
                "arm": "a",
                "session": d,
                "net": {"verdict": round(net, 2)},
                "fees": 4.0,
                "slippage": {"verdict": 6.0},
            }
        )
    return days[1:], bars, vix, trades


def _search(planted="smooth", **kw):
    sessions, bars, vix, trades = _world(planted=planted)
    feats = ids.features(sessions, bars, vix)
    split = ids.split_date(sessions[0], sessions[-1])
    return ids.search(trades, feats, split, draws=DRAWS, **kw), trades, feats, split


def test_an_idea_reads_as_its_conditions_holding_at_once():
    assert ids.idea_words([("vix", "above", 3)]) == "skip when VIX at the prior close is 25 and over"
    assert ids.idea_words([("event:FOMC", "bin", 1)]) == "skip on FOMC days"
    pair = [("vix", "bin", 4), ("weekday", "bin", 0)]
    assert ids.idea_words(pair) == "skip on Mondays when VIX at the prior close is 30 and over"
    assert ids.idea_words([("weekday", "bin", 0), ("event:OPEX", "bin", 1)]) == (
        "skip on Mondays that are also OPEX days"
    )
    assert ids.idea_words([("trend", "bin", 0), ("rsi", "below", 2)]) == (
        "skip when the prior close is below its 200-day average and RSI(14) at the prior close is under 50"
    )


def test_split_date_is_two_thirds_of_the_span():
    assert ids.split_date("2024-01-01", "2024-01-31") == "2024-01-21"


def test_features_read_only_what_was_known_before_entry():
    sessions, bars, vix, _ = _world(n=260)
    s = sessions[230]
    before = ids.features([s], bars, vix)[s]
    i = next(k for k, b in enumerate(bars) if b["session"] == s)
    moved = [dict(b) for b in bars]
    moved[i]["close"] *= 1.5  # the session's own close is not known at its entry
    vix2 = {**vix, s: 99.0}  # nor is its own VIX close
    assert ids.features([s], moved, vix2)[s] == before
    moved[i]["open"] *= 1.05  # its open is: the gap moves
    assert ids.features([s], moved, vix)[s]["gap"] != before["gap"]
    assert before["vix"] == ids._band(vix[bars[i - 1]["session"]], ids.DIMS["vix"][1])


def test_search_finds_the_planted_condition_and_it_survives():
    out, *_ = _search()
    assert out["tried"] > 50
    top = out["rows"][0]
    assert top["survives"], top["gates"]
    assert top["id"] == "vix:above:3"  # VIX 25 and over: the whole losing band
    assert top["skipped_ci"][1] < 0
    assert 0 < top["uplift_shrunk"] < top["uplift"]
    assert top["held_out"]["testable"]


def test_a_lone_peak_is_rejected_and_a_tail_must_earn_its_widest_bin():
    out, *_ = _search(planted="cliff")
    # Only the top VIX bin lost; its neighbour made money, so the bin is a lone peak, not a plateau.
    row = next(r for r in out["rows"] if r["id"] == "vix:bin:4")
    assert row["gates"]["beats_menu"] and row["gates"]["loses"]
    assert row["plateau"]["verdict"] == "lone_peak" and not row["survives"]
    # VIX 25 and over still loses on the whole, but the 25-30 bin it adds made money.
    wider = next(r for r in out["rows"] if r["id"] == "vix:above:3")
    assert wider["gates"]["loses"] and wider["gates"]["beats_menu"]
    assert wider["adds"]["adds"] is False and not wider["survives"]


def test_search_over_noise_hands_back_nothing():
    out, *_ = _search(planted=None)
    assert out["survivors"] == 0
    assert out["tried"] > 50


def test_search_never_reads_the_held_out_pnl():
    # Guard: the held-out part is spent once, by `holdout`. Moving its P&L must not move the search.
    out, trades, feats, split = _search()
    flipped = [
        {**t, "net": {"verdict": -t["net"]["verdict"] * 7}} if t["session"] >= split else t for t in trades
    ]
    again = ids.search(flipped, feats, split, draws=DRAWS)
    assert again == out


def test_holdout_tests_one_idea_on_the_later_sessions():
    out, trades, feats, split = _search()
    read = ids.holdout(trades, feats, split, out["rows"][0]["id"])
    assert read["verdict"] == "passed"
    assert read["skipped"] >= ids.HELD_MIN
    thin = ids.holdout(trades, feats, split, "event:FOMC:bin:1")
    assert thin["verdict"] == "no_verdict"


def test_a_pair_must_add_to_its_first_condition():
    _, trades, feats, split = _search()
    sessions = sorted(feats)
    nets = ids.session_nets(trades)
    design = [s for s in sessions if s < split]
    read = ids.adds([("vix", "bin", 4), ("weekday", "bin", 0)], feats, design, nets)
    # Skipping only high-VIX Mondays leaves the other high-VIX days, which lost: no addition.
    assert read["adds"] is False


def test_declaration_drafts_a_register_row_with_the_split_fixed():
    out, *_ = _search()
    result = {**out, "automation": "iron-fly-1000", "sessions": ["2023-01-03", "2024-11-01"]}
    row = ids.declaration(result, out["rows"][0]["id"], result_path="{home}/backtest/automations/x.json")
    assert row["status"] == "declared" and row["id"] is None and row["mechanism"] is None
    assert out["split"] in row["sample"] and out["split"] in row["rule"]
    assert row["idea_search"]["split"] == out["split"]
    with pytest.raises(ValueError):
        ids.declaration(result, "vix:bin:9", result_path="x")


# --------------------------------------------------------------------------- ADX and reward over risk (#1641)


def _hl_world(n=120, seed=3, trend=0.0):
    """Bars with a high and a low: a drift of `trend` a session under some noise."""
    rng = random.Random(seed)
    days, bars, px = _days(n + 1), [], 100.0
    for d in days:
        o = px
        px = o * (1 + trend + rng.gauss(0, 0.004))
        hi = max(o, px) * (1 + abs(rng.gauss(0, 0.002)))
        lo = min(o, px) * (1 - abs(rng.gauss(0, 0.002)))
        bars.append({"session": d, "open": o, "high": hi, "low": lo, "close": px})
    return days[1:], bars, dict.fromkeys(days, 18.0)


def test_adx_reads_the_prior_close_in_its_declared_bands():
    sessions, bars, vix = _hl_world(trend=0.01)
    series = indicators.adx([b["high"] for b in bars], [b["low"] for b in bars], [b["close"] for b in bars])
    feats = ids.features(sessions, bars, vix)
    assert ids.DIMS["adx"][1] == (20, 25, 40) and len(ids.DIMS["adx"][2]) == 4
    for i, s in enumerate(sessions, start=1):  # the bar before the session is bars[i - 1]
        want = None if series[i - 1] is None else ids._band(series[i - 1], ids.DIMS["adx"][1])
        assert feats[s]["adx"] == want
    assert feats[sessions[0]]["adx"] is None  # the warm-up reads None, never a guess
    assert feats[sessions[-1]]["adx"] == 3  # a steady climb is a strong trend


def test_a_session_whose_bars_lack_a_high_or_low_reads_no_adx():
    sessions, bars, vix = _hl_world()
    plain = [{k: v for k, v in b.items() if k not in ("high", "low")} for b in bars]
    feats = ids.features(sessions, plain, vix)
    assert {f["adx"] for f in feats.values()} == {None} and feats[sessions[-1]]["rsi"] is not None
    holed = [dict(b) for b in bars]
    holed[40]["low"] = None
    got = ids.features(sessions, holed, vix)
    assert all(got[s]["adx"] is None for s in sessions[:55])  # through the bad bar and a fresh warm-up
    assert (
        got[sessions[-1]]["adx"]
        == ids.features(sessions[-1:], bars[41:], vix)[sessions[-1]]["adx"]
        is not None
    )


def test_adx_uses_only_what_was_known_before_entry():
    sessions, bars, vix = _hl_world(n=160)
    s = sessions[120]
    before = ids.features([s], bars, vix)[s]["adx"]
    i = next(k for k, b in enumerate(bars) if b["session"] == s)
    own = [dict(b) for b in bars]
    own[i].update(high=own[i]["high"] * 1.2, low=own[i]["low"] * 0.8, close=own[i]["close"] * 1.1)
    assert ids.features([s], own, vix)[s]["adx"] == before  # the session's own bar is not known at entry
    prior = [dict(b) for b in bars]
    prior[i - 1].update(high=prior[i - 1]["high"] * 1.2, low=prior[i - 1]["low"] * 0.8)
    assert ids.features([s], prior, vix)[s]["adx"] != before


def test_reward_over_risk_is_the_sessions_first_entrys_ceiling_over_its_max_loss():
    trades = [
        {"session": "2024-01-02", "entry_minute": 600, "max_profit": 300.0, "risk": 900.0},
        {"session": "2024-01-02", "entry_minute": 570, "max_profit": 100.0, "risk": 400.0},
        {"session": "2024-01-03", "entry_minute": 570, "risk": 400.0},  # no ceiling recorded
        {
            "session": "2024-01-08",
            "entry_minute": 570,
            "max_profit": True,
            "risk": 400.0,
        },  # a bool is no number
        {
            "session": "2024-01-04",
            "entry_minute": 570,
            "max_profit": 50.0,
            "risk": 0.0,
        },  # no risk to divide by
        {"session": "2024-01-05", "entry_minute": 600, "max_profit": 80.0, "risk": 400.0},
        {
            "session": "2024-01-05",
            "entry_minute": 570,
            "risk": 400.0,
        },  # the first entry has none: the day reads None
    ]
    got = ids.session_reward_risk(trades)
    assert got == {
        "2024-01-02": 0.25,
        "2024-01-03": None,
        "2024-01-04": None,
        "2024-01-05": None,
        "2024-01-08": None,
    }
    assert "2024-01-09" not in got  # a session with no trade is simply absent


def test_a_trade_with_no_readable_minute_sorts_last_and_one_with_no_session_is_dropped():
    trades = [
        {"session": "2024-01-02", "max_profit": 900.0, "risk": 900.0},  # no minute
        {
            "session": "2024-01-02",
            "entry_minute": True,
            "max_profit": 800.0,
            "risk": 800.0,
        },  # a bool is no minute
        {"session": "2024-01-02", "entry_minute": 600, "max_profit": 100.0, "risk": 400.0},
        {"entry_minute": 570, "max_profit": 100.0, "risk": 100.0},  # no session
    ]
    assert ids.session_reward_risk(trades) == {"2024-01-02": 0.25}


def test_reward_over_risk_bands_are_fixed_by_the_structure_and_a_missing_one_reads_none():
    sessions, bars, vix = _hl_world()
    s0, s1, s2, s3, s4 = sessions[60:65]
    given = {s0: 0.1, s1: 0.3, s2: 0.7, s3: 1.5, s4: None}
    feats = ids.features(sessions, bars, vix, reward_risk=given)
    assert [feats[s]["reward_risk"] for s in (s0, s1, s2, s3, s4)] == [0, 1, 2, 3, None]
    assert ids.DIMS["reward_risk"][1] == (0.25, 0.5, 1.0)
    assert feats[sessions[70]]["reward_risk"] is None  # no entry recorded that session
    assert ids.features(sessions, bars, vix)[s0]["reward_risk"] is None  # none given at all


def test_both_dimensions_are_in_the_menu_and_in_every_sessions_features():
    sessions, bars, vix = _hl_world()
    assert {"adx", "reward_risk"} <= set(ids.dimensions())
    assert all({"adx", "reward_risk"} <= set(f) for f in ids.features(sessions, bars, vix).values())
    assert len(ids.conditions("adx")) == len(ids.conditions("reward_risk")) == 8  # 4 bins, 2 tails of 2 and 3
    assert ids.idea_words([("adx", "above", 2)]) == "skip when ADX(14) at the prior close is 25 and over"
    assert "reward" in ids.idea_words([("reward_risk", "below", 2)])
