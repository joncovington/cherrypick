"""The weekly-put group (#1896) through the paper loop, on a stream cache built through the real DDL:
weeklyput's experiment as automations. Every automation is the one `config.example.json` ships, with
only the group switched on. Invented numbers throughout; nothing from weeklyput is read."""

from __future__ import annotations

import copy
import json
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

from cachebuilder import CacheBuilder
from cherrypick.core.clock import ET
from market import CALENDAR

from cherrypick.automations import config as config_mod
from cherrypick.automations import db, paper_loop, weekly

EXAMPLE = json.loads(
    (Path(__file__).resolve().parents[1] / "config.example.json").read_text(encoding="utf-8")
)
NAMES = [
    "weekly-put-spx", "weekly-put-spy", "weekly-put-qqq", "weekly-put-iwm",
    "weekly-put-spread-spy", "weekly-put-spread-qqq", "weekly-put-spread-iwm",
]  # fmt: skip
A, A_EXP = "2027-01-15", "2027-01-22"  # an entry session; its cycle expires the next entry session
B, B_EXP = "2027-01-22", "2027-01-29"
WEEK = 7 / 365.0


def at(day: str, hour: int, minute: int) -> datetime:
    return datetime.fromisoformat(day).replace(hour=hour, minute=minute, tzinfo=ET)


def config(keep=("weekly-put-spy",)) -> dict:
    """The example as shipped, its weekly-put group switched on and every member outside `keep` off."""
    c = copy.deepcopy(EXAMPLE)
    c["groups"]["weekly-put"]["enabled"] = True
    for name in NAMES:
        c["automations"][name]["enabled"] = name in keep
    return c


def world(tmp_path, keep=("weekly-put-spy",), *, day=A, expiry=A_EXP, width=40.0, spx=False):
    cache = CacheBuilder(tmp_path / "cache.db")
    cache.last("SPY", 600.0).last("VIX", 16.0)
    cache.history("SPY", day, [590.0 + i * 0.25 for i in range(40)])
    cache.history("VIX", day, [16.0, 16.0, 16.0])
    cache.summary("SPY", day, day_open=600.0)
    cache.listed("SPY", [expiry])
    cache.chain("SPY", expiry, "SPY", 600.0, WEEK, step=1.0, width=width)
    if spx:
        cache.last("SPX", 6000.0)
        cache.history("SPX", day, [5900.0 + i * 2.5 for i in range(40)])
        cache.summary("SPX", day, day_open=6000.0)
        cache.listed("SPX", [expiry])
        cache.chain("SPX", expiry, "SPXW", 6000.0, WEEK, step=5.0, width=400.0)
    cfg = config(keep)
    return SimpleNamespace(
        cache=cache, config=cfg, arms=config_mod.load_arms(cfg), conn=db.connect(str(tmp_path / "paper.db"))
    )


def tick(w, when):
    return paper_loop.run_once(w.config, w.arms, w.conn, cache_path=w.cache.path, when=when, evts=CALENDAR)


def test_the_dates_are_the_cycles_they_claim():
    assert weekly.cycle_entering(date.fromisoformat(A), 7).isoformat() == A_EXP
    assert weekly.cycle_entering(date.fromisoformat(B), 7).isoformat() == B_EXP


def test_the_example_ships_the_group_off_with_seven_automations():
    assert EXAMPLE["groups"]["weekly-put"] == {"enabled": False}
    shipped = config_mod.load_arms(EXAMPLE)
    for name in NAMES:
        a = shipped[name]
        assert a["group"] == "weekly-put" and a["enabled"] is False, name
        assert a["expiry"] == {"kind": "weekly", "days": 7}
        assert a["entry"] == {"kind": "time", "at": "15:45", "window": 11}
        assert a["weekdays"] == [0, 1, 2, 3, 4] and a["exit"] == {} and a["size"] == {"contracts": 1}
        assert a["limits"] == {"max_open": 2, "per_day": 1}
        short = {"rule": "delta", "target": 0.10, "match": "nearest", "bracketed": True}
        strikes = [g["strike"] for g in EXAMPLE["automations"][name]["legs"]]
        if "spread" in name:
            assert strikes == [short, {**short, "target": 0.03}]
            assert EXAMPLE["automations"][name]["gates"] == [{"gate": "mid_price", "min": 0.01}]
        else:
            assert strikes == [short] and "gates" not in EXAMPLE["automations"][name]
    assert {shipped[n]["symbol"] for n in NAMES} == {"SPX", "SPY", "QQQ", "IWM"}


def test_the_put_enters_in_the_window_and_settles_at_the_posted_close(tmp_path):
    w = world(tmp_path)
    assert tick(w, at(A, 15, 44))["entries"] == {}
    assert tick(w, at(A, 15, 45))["entries"] == {"weekly-put-spy": "entered"}
    pos = db.position(w.conn, f"weekly-put-spy:{A}")
    assert pos["expiration"] == A_EXP and pos["status"] == "open"
    legs = db.legs(w.conn, pos["position_id"])
    assert len(legs) == 1 and legs[0]["right"] == "P" and legs[0]["side"] == -1
    assert 570.0 <= legs[0]["strike"] <= 590.0  # about 1.3 weekly standard deviations under 600
    # The posted close of the expiry session settles it the next morning.
    w.cache.summary("SPY", "2027-01-25", prev_close=605.0)
    paper_loop.run_settlements(w.config, w.conn, cache_path=w.cache.path, when=at("2027-01-25", 9, 31))
    done = db.position(w.conn, pos["position_id"])
    assert done["status"] == "closed" and done["settle_source"] == "stream_summary"
    assert done["settle_price"] == 605.0
    assert done["net_pnl"] == round(
        done["gross_pnl"] - done["fees"] - done["settlement"] - done["slippage"], 2
    )


def test_quotes_that_do_not_bracket_ten_delta_enter_nothing_and_the_window_closes_missed(tmp_path):
    w = world(tmp_path, width=8.0)  # 592 to 608: every put above 0.10 delta
    assert tick(w, at(A, 15, 45))["entries"] == {"weekly-put-spy": "strike:short_put"}
    assert db.open_position_count(w.conn) == 0
    tick(w, at(A, 15, 55))
    w.cache.chain("SPY", A_EXP, "SPY", 600.0, WEEK, step=1.0, width=40.0)  # brackets it now, too late
    assert tick(w, at(A, 15, 56))["entries"] == {}
    assert db.entry(w.conn, "weekly-put-spy", "SPY", A)["outcome"] == "missed"
    assert db.open_position_count(w.conn) == 0


def test_the_next_cycle_enters_while_the_last_waits_for_its_posted_close(tmp_path):
    w = world(tmp_path)
    tick(w, at(A, 15, 45))
    w.cache.summary("SPY", B, day_open=600.0)
    w.cache.listed("SPY", [A_EXP, B_EXP])
    w.cache.chain("SPY", A_EXP, "SPY", 600.0, 0.25 / 365, step=1.0, width=40.0)
    w.cache.chain("SPY", B_EXP, "SPY", 600.0, WEEK, step=1.0, width=40.0)
    w.cache.history("SPY", B, [590.0 + i * 0.25 for i in range(40)])
    assert tick(w, at(B, 15, 45))["entries"] == {"weekly-put-spy": "entered"}
    open_ = sorted(p["expiration"] for p in db.open_positions(w.conn))
    assert open_ == [A_EXP, B_EXP]


def test_the_spreads_long_put_is_the_bracketed_three_delta_below_the_short(tmp_path):
    w = world(tmp_path, keep=("weekly-put-spread-spy",))
    assert tick(w, at(A, 15, 45))["entries"] == {"weekly-put-spread-spy": "entered"}
    legs = db.legs(w.conn, f"weekly-put-spread-spy:{A}")
    short = next(g for g in legs if g["side"] == -1)
    long_ = next(g for g in legs if g["side"] == 1)
    assert long_["right"] == "P" and long_["strike"] < short["strike"]
    assert 560.0 <= long_["strike"] <= 575.0  # about 1.9 weekly standard deviations under 600


def test_an_etf_put_deep_in_the_money_is_flagged_assignment_exposed_and_an_index_put_is_not(
    tmp_path, monkeypatch
):
    w = world(tmp_path, keep=("weekly-put-spy", "weekly-put-spx"), spx=True)
    assert tick(w, at(A, 15, 45))["entries"] == {"weekly-put-spy": "entered", "weekly-put-spx": "entered"}
    spy = db.position(w.conn, f"weekly-put-spy:{A}")
    spx = db.position(w.conn, f"weekly-put-spx:{A}")
    assert spy["assignment_exposed_at"] is None and spx["assignment_exposed_at"] is None
    # A day before expiry both are deep in the money with almost no time value left.
    day = "2027-01-21"
    w.cache.last("SPY", 540.0).last("SPX", 5400.0)
    w.cache.chain("SPY", A_EXP, "SPY", 540.0, 1 / 365, step=1.0, width=80.0)
    w.cache.chain("SPX", A_EXP, "SPXW", 5400.0, 1 / 365, step=5.0, width=800.0)
    net_before = (spy["net_pnl"], spx["net_pnl"])
    paper_loop.run_positions(w.config, w.conn, cache_path=w.cache.path, when=at(day, 10, 0), force_mark=True)
    spy, spx = db.position(w.conn, spy["position_id"]), db.position(w.conn, spx["position_id"])
    assert spy["assignment_exposed_at"] is not None
    assert spx["assignment_exposed_at"] is None
    assert (spy["net_pnl"], spx["net_pnl"]) == net_before  # measured, never booked
    # The first mark that crossed is kept.
    first = spy["assignment_exposed_at"]
    monkeypatch.setattr(paper_loop, "now_iso", lambda: "2027-01-21T11:00:00-05:00")
    paper_loop.run_positions(w.config, w.conn, cache_path=w.cache.path, when=at(day, 11, 0), force_mark=True)
    assert db.position(w.conn, spy["position_id"])["assignment_exposed_at"] == first


def test_only_a_sold_put_in_the_money_with_little_time_value_left_is_exposed():
    sold = [{"side": -1, "right": "P", "strike": 580.0}]
    bought = [{"side": 1, "right": "P", "strike": 580.0}]
    worn = [{"bid": 19.98, "ask": 20.04}]  # 20 of intrinsic at 560, 0.01 of time value
    assert paper_loop.assignment_exposed("SPY", sold, worn, 560.0)
    assert not paper_loop.assignment_exposed("SPY", bought, worn, 560.0)
    assert not paper_loop.assignment_exposed("SPY", sold, [{"bid": 20.10, "ask": 20.30}], 560.0)  # 0.20 left
    # Two cents out of the money with a penny left: under the time-value bar, but not in the money.
    assert not paper_loop.assignment_exposed("SPY", sold, [{"bid": 0.0, "ask": 0.02}], 580.02)
    assert not paper_loop.assignment_exposed("XSP", sold, worn, 560.0)
