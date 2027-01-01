import json

import pytest
from conftest import at

from cherrypick.ladder import analytics, db, orders, paper_loop, provider, stream_request

DAY = "2026-11-13"  # a Friday session
NEXT = "2026-11-16"  # the Monday after


def _tick(config, ledger, cache, day=DAY, hhmm="10:00"):
    return paper_loop.run_once(config, ledger, cache_path=cache.path, when=at(day, hhmm))


def _only(config, arm):
    return {**config, "arms": {arm: config["arms"][arm]}}


def test_reference_close_prefers_the_sessions_prev_close_then_the_prior_day_close(cache):
    assert provider.reference_close(cache.path, "TQQQ", __import__("datetime").date(2026, 11, 13)) is None
    cache.summary("TQQQ", "2026-11-12", day_close=100.0)
    assert provider.reference_close(cache.path, "TQQQ", __import__("datetime").date(2026, 11, 13)) == 100.0
    cache.summary("TQQQ", DAY, prev_day_close=101.0)
    assert provider.reference_close(cache.path, "TQQQ", __import__("datetime").date(2026, 11, 13)) == 101.0


def test_nothing_buys_above_the_level(config, ledger, cache):
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 93.00, 93.02)
    _tick(config, ledger, cache)
    assert db.open_lots(ledger) == []


def test_once_buys_one_lot_a_session_at_the_level(config, ledger, cache):
    cfg = _only(config, "once")
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 92.98, 93.00)
    _tick(cfg, ledger, cache)
    _tick(cfg, ledger, cache, hhmm="10:01")
    lots = db.open_lots(ledger)
    assert len(lots) == 1
    lot = lots[0]
    assert lot["buy_price"] == 93.0 and lot["buy_level"] == 93.0 and lot["quantity"] == 10
    assert lot["position_id"] == f"once:TQQQ:{DAY}:1"
    assert lot["entry_value"] == -930.0 and lot["target_price"] == 96.72


def test_a_lot_carries_the_time_of_the_tick_that_bought_it(config, ledger, cache):
    """The tick's snapshot and its lot share one time, so a replay of the snapshots names the lot's tick."""
    cfg = _only(config, "once")
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 92.98, 93.00)
    _tick(cfg, ledger, cache)
    (snap,) = ledger.execute("SELECT ts FROM ladder_snapshots WHERE kind = 'tick'").fetchall()
    assert snap[0] == db.open_lots(ledger)[0]["buy_time"]


def test_a_gap_under_the_level_buys_at_the_ask_sized_at_the_level(config, ledger, cache):
    cfg = _only(config, "once")
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 80.00, 80.02)
    _tick(cfg, ledger, cache)
    lot = db.open_lots(ledger)[0]
    assert lot["buy_level"] == 93.0 and lot["buy_price"] == 80.02 and lot["quantity"] == 10
    # 80.02 x 1.04 = 83.2208 -> 83.23: the target is worked from the fill
    assert lot["entry_value"] == -800.2 and lot["target_price"] == 83.23


def test_a_price_crossing_between_ticks_fills_at_the_limit(config, ledger, cache):
    cfg = _only(config, "once")
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 93.45, 93.50)
    _tick(cfg, ledger, cache)
    cache.quote("TQQQ", 92.00, 92.05)
    _tick(cfg, ledger, cache, hhmm="10:01")
    lot = db.open_lots(ledger)[0]
    assert lot["buy_price"] == 93.0 and lot["buy_ask"] == 92.05
    cache.quote("TQQQ", 96.50, 96.55)
    _tick(cfg, ledger, cache, hhmm="11:00")
    cache.quote("TQQQ", 97.40, 97.45)
    _tick(cfg, ledger, cache, hhmm="11:01")
    closed = db.positions(ledger, status="closed")[0]
    assert closed["sell_price"] == 96.72 and closed["sell_bid"] == 97.40


def test_a_gap_over_the_target_sells_at_the_bid(config, ledger, cache):
    cfg = _only(config, "once")
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 92.98, 93.00)
    _tick(cfg, ledger, cache)
    cache.summary("TQQQ", NEXT, prev_day_close=97.0).quote("TQQQ", 98.00, 98.03)
    _tick(cfg, ledger, cache, day=NEXT)
    closed = db.positions(ledger, status="closed")[0]
    assert closed["target_price"] == 96.72 and closed["sell_price"] == 98.0
    assert closed["exit_value"] == 980.0 and closed["slippage"] == 0.0


def test_chain_chains_from_each_fill_down_to_the_cap(config, ledger, cache):
    cfg = _only(config, "chain")
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 70.00, 70.02)
    _tick(cfg, ledger, cache)
    # a gap fills the first lot at the ask; the next level is 93% of that fill, not of 93.00
    assert [lot["buy_price"] for lot in db.open_lots(ledger)] == [70.02]
    for i, ask in enumerate((65.11, 60.55, 56.31)):
        cache.quote("TQQQ", round(ask - 0.02, 2), ask)
        _tick(cfg, ledger, cache, hhmm=f"1{i + 1}:00")
    lots = db.open_lots(ledger)
    assert [lot["buy_price"] for lot in lots] == [70.02, 65.11, 60.55]
    assert [lot["chained_from"] for lot in lots] == [None, 70.02, 65.11]
    reasons = {r["reason"] for r in ledger.execute("SELECT reason FROM ladder_decisions")}
    assert "name_cap_full" in reasons


def test_a_lot_sells_at_its_target_and_frees_its_slot(config, ledger, cache):
    cfg = _only(config, "chain")
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 92.98, 93.00)
    _tick(cfg, ledger, cache)
    cache.quote("TQQQ", 86.47, 86.49)
    _tick(cfg, ledger, cache, hhmm="10:30")
    assert [lot["buy_price"] for lot in db.open_lots(ledger)] == [93.0, 86.49]
    # 86.49 x 1.04 = 89.9496 -> 89.95: the second lot sells, the first holds
    cache.quote("TQQQ", 89.95, 89.97)
    _tick(cfg, ledger, cache, hhmm="11:00")
    open_ = db.open_lots(ledger)
    assert [lot["buy_price"] for lot in open_] == [93.0]
    closed = db.positions(ledger, status="closed")[0]
    assert (
        closed["sell_price"] == 89.95 and closed["exit_reason"] == "target_gain" and closed["hold_days"] == 0
    )
    assert closed["gross_pnl"] == round(closed["entry_value"] + closed["exit_value"], 2)
    assert closed["net_pnl"] == round(closed["gross_pnl"] - closed["fees"], 2)
    # the anchor stays the last lot bought (86.49) while the book still holds one
    assert (
        paper_loop.chain_anchor([dict(r) for r in ledger.execute("SELECT * FROM ladder_positions")]) == 86.49
    )


def test_an_empty_book_resets_the_chain_to_the_reference(config, ledger, cache):
    cfg = _only(config, "chain")
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 92.98, 93.00)
    _tick(cfg, ledger, cache)
    cache.quote("TQQQ", 96.72, 96.75)
    _tick(cfg, ledger, cache, hhmm="12:00")
    assert db.open_lots(ledger) == []
    lots = [dict(r) for r in ledger.execute("SELECT * FROM ladder_positions")]
    assert paper_loop.chain_anchor(lots) is None
    cache.quote("TQQQ", 92.98, 93.00)
    _tick(cfg, ledger, cache, hhmm="13:00")
    assert [lot["buy_price"] for lot in db.open_lots(ledger)] == [93.0]


def test_decay_sells_at_breakeven_after_day_30(config, ledger, cache):
    cfg = _only(config, "decay")
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 92.90, 92.95)
    _tick(cfg, ledger, cache)
    lot = db.open_lots(ledger)[0]
    later = "2026-12-15"  # day 32
    cache.summary("TQQQ", later, prev_day_close=93.5).quote("TQQQ", 93.05, 93.07)
    _tick(cfg, ledger, cache, day=later)
    closed = db.position(ledger, lot["position_id"])
    assert closed["status"] == "closed" and closed["exit_reason"] == "target_breakeven"
    assert closed["net_pnl"] >= 0 and closed["hold_days"] == 32


def test_stale_quote_or_missing_close_does_nothing_and_says_so(config, ledger, cache):
    cfg = _only(config, "once")
    cache.quote("TQQQ", 50.0, 50.02)  # no summary: no reference close
    _tick(cfg, ledger, cache)
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 50.0, 50.02, age=600)
    _tick(cfg, ledger, cache, hhmm="10:05")
    assert db.open_lots(ledger) == []
    reasons = {r["reason"] for r in ledger.execute("SELECT reason FROM ladder_decisions")}
    assert {"no_reference_close", "no_fresh_quote"} <= reasons


def test_outside_hours_and_holidays_skip(config, ledger, cache):
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 50.0, 50.02)
    assert _tick(config, ledger, cache, hhmm="07:59")["skipped"] == "outside_hours"
    assert _tick(config, ledger, cache, hhmm="20:00")["skipped"] == "outside_hours"
    assert _tick(config, ledger, cache, day="2026-11-14")["skipped"] == "not_a_trading_day"
    assert db.open_lots(ledger) == []
    assert _tick(config, ledger, cache, hhmm="19:59")["actions"] > 0


def test_a_lot_too_small_is_refused(config, ledger, cache):
    cfg = _only(config, "once")
    cfg["names"] = {"TQQQ": {"lot_dollars": 150}}
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 90.0, 90.02)
    _tick(cfg, ledger, cache)
    assert db.open_lots(ledger) == []
    detail = ledger.execute("SELECT detail FROM ladder_decisions WHERE reason = 'lot_too_small'").fetchone()
    assert json.loads(detail[0])["shares"] == 1


def test_the_arm_cap_spans_funds(config, ledger, cache):
    cfg = _only(config, "session")
    cfg["defaults"] = {**cfg["defaults"], "max_open_lots_total": 4}
    cfg["names"] = {"TQQQ": {}, "SPXL": {}}
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 70.0, 70.02)
    cache.summary("SPXL", DAY, prev_day_close=200.0).quote("SPXL", 140.0, 140.04)
    _tick(cfg, ledger, cache)
    assert db.open_count(ledger, "session") == 4
    reasons = {r["reason"] for r in ledger.execute("SELECT reason FROM ladder_decisions")}
    assert "arm_cap_full" in reasons


def test_arms_keep_separate_books(config, ledger, cache):
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 92.0, 92.02)
    _tick(config, ledger, cache)
    assert sorted(lot["arm"] for lot in db.open_lots(ledger)) == ["chain", "decay", "once", "session"]


def test_summary_counts_the_groups_18_day_hospital(config, ledger, cache):
    cfg = _only(config, "once")
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 92.0, 92.02)
    _tick(cfg, ledger, cache)
    out = analytics.summary(ledger, today=__import__("datetime").date(2026, 12, 2))["arms"]["once"]
    assert out["open"] == 1 and out["in_hospital"] == 1 and out["sold_within_18d"] == 0


def test_stream_request_names_each_fund_as_underlying_and_leg(config, ledger, managed_home):
    from cherrypick.core import streamrequests

    stream_request.write(config, ledger, "unused")
    data = json.loads(streamrequests.request_path("ladder").read_text())
    assert data["symbols"] == ["TQQQ"]
    assert data["legs"] == ["TQQQ"]
    assert data["nearest_window"] == {"TQQQ": False}


def test_a_held_fund_stays_requested_after_it_leaves_the_config(config, ledger, cache, managed_home):
    from cherrypick.core import streamrequests

    cfg = _only(config, "once")
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 92.0, 92.02)
    _tick(cfg, ledger, cache)
    cfg["names"] = {"TQQQ": {"enabled": False}, "SPXL": {}}
    stream_request.write(cfg, ledger, "unused")
    data = json.loads(streamrequests.request_path("ladder").read_text())
    assert data["symbols"] == ["SPXL", "TQQQ"]
    assert data["entry_symbols"] == ["SPXL"]


def test_status_shows_each_arms_next_level(config, ledger, cache):
    cache.summary("TQQQ", NEXT, prev_day_close=100.0)
    out = paper_loop.run_status(config, ledger, cache_path=cache.path)
    assert out["ok"] and set(out["arms"]) == {"chain", "once", "decay", "session"}
    assert set(out["funds"]["TQQQ"]["next_buy"]) == {"chain", "once", "decay", "session"}


def test_session_restarts_from_the_close_each_session_over_older_lots(config, ledger, cache):
    cfg = _only(config, "session")
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 92.98, 93.00)
    _tick(cfg, ledger, cache)
    cache.quote("TQQQ", 86.47, 86.49)
    _tick(cfg, ledger, cache, hhmm="10:30")
    assert [lot["buy_price"] for lot in db.open_lots(ledger)] == [93.0, 86.49]
    assert [lot["chained_from"] for lot in db.open_lots(ledger)] == [None, None]
    # the 86.49 lot sells at 89.95; its level does not buy again this session
    cache.quote("TQQQ", 89.95, 89.97)
    _tick(cfg, ledger, cache, hhmm="11:00")
    cache.quote("TQQQ", 86.40, 86.45)
    _tick(cfg, ledger, cache, hhmm="12:00")
    assert [lot["buy_price"] for lot in db.open_lots(ledger)] == [93.0]
    # next session: 93% of the new close, though the 93.00 lot is still held (chain would want 86.49)
    cache.summary("TQQQ", NEXT, prev_day_close=88.0).quote("TQQQ", 81.80, 81.84)
    _tick(cfg, ledger, cache, day=NEXT)
    assert [lot["buy_price"] for lot in db.open_lots(ledger)] == [93.0, 81.84]
    assert db.open_lots(ledger)[1]["position_id"] == f"session:TQQQ:{NEXT}:1"


def test_session_stops_at_the_name_cap(config, ledger, cache):
    cfg = _only(config, "session")
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 70.00, 70.02)
    _tick(cfg, ledger, cache)
    # a gap through three levels fills all three resting orders at the ask
    assert [lot["buy_price"] for lot in db.open_lots(ledger)] == [70.02, 70.02, 70.02]
    assert [lot["buy_level"] for lot in db.open_lots(ledger)] == [93.0, 86.49, 80.43]
    reasons = {r["reason"] for r in ledger.execute("SELECT reason FROM ladder_decisions")}
    assert "name_cap_full" in reasons


# --------------------------------------------------------------------------- the follower (live-shadow)
LIVE = {
    "enabled": False,
    "dry_run": True,
    "arm": "session",
    "symbols": ["soxl"],
    "lot_dollars": 250,
    "max_open_lots": 2,
    "max_open_lots_total": 2,
    "max_open_lots_per_group": 2,
    "correlated_groups": {"semis": ["TQQQ", "SOXL"]},
    "max_open_dollars": 600,
    "drawdown_breaker_frac": 0.5,
    "hospital_alert_days": 18,
    "session_start": "09:30",
    "disarm_at": "16:00",
}


def _follow(config, *, block=None, **live):
    return {
        **config,
        "names": {"TQQQ": {"lot_dollars": 500}, "SOXL": {}},
        "arms": {**config["arms"], "live-shadow": block if block is not None else {"follows_live": True}},
        "live": {**LIVE, **live},
    }


def _dip(cache, *symbols, ref=20.0, bid=18.58, ask=18.60, day=DAY):
    for s in symbols:
        cache.summary(s, day, prev_day_close=ref).quote(s, bid, ask)


def _lots(ledger, arm):
    return [lot for lot in db.open_lots(ledger) if lot["arm"] == arm]


def _refusals(ledger, arm, reason):
    return ledger.execute(
        "SELECT COUNT(*) FROM ladder_decisions WHERE arm = ? AND reason = ?", (arm, reason)
    ).fetchone()[0]


def test_a_follower_resolves_to_the_live_arms_rule_and_the_live_limits(config):
    p = paper_loop.arms(_follow(config))["live-shadow"]
    assert (p["entry"], p["target"], p["follows"], p["arm"]) == ("session", "fixed", "session", "live-shadow")
    assert (p["drop"], p["gain"], p["min_shares"]) == (0.07, 0.04, 3)
    assert p["funds"] == ["SOXL"]
    assert (p["lot_dollars"], p["max_open_lots"], p["max_open_lots_total"]) == (250.0, 2, 2)
    assert (p["max_open_lots_per_group"], p["max_open_dollars"]) == (2, 600.0)
    assert p["correlated_groups"] == {"semis": ["TQQQ", "SOXL"]}
    assert (p["buy_start"], p["buy_end"]) == ("09:30", "16:00")
    # The rule arm it copies is untouched, and a follower takes no fund's own size.
    assert paper_loop.arms(_follow(config))["session"]["lot_dollars"] == 1000
    assert paper_loop.name_params(p, {"lot_dollars": 500}, "SOXL")["lot_dollars"] == 250.0


def test_a_follower_buys_only_live_symbols_sized_from_live_lot_dollars(config, ledger, cache):
    cfg = _follow(config)
    _dip(cache, "TQQQ", "SOXL")
    _tick(cfg, ledger, cache)
    (lot,) = _lots(ledger, "live-shadow")
    assert lot["symbol"] == "SOXL" and lot["quantity"] == 13  # $250 at 18.60
    assert {(x["symbol"], x["quantity"]) for x in _lots(ledger, "session")} == {("TQQQ", 26), ("SOXL", 53)}


def test_a_follower_takes_each_symbol_s_own_live_size_and_depth(config, ledger, cache):
    """A symbol whose live ladder is off buys nothing in paper either, and what paper holds of it sells."""
    both = {"symbols": ["TQQQ", "SOXL"], "max_open_lots_total": 4, "max_open_lots_per_group": 4}
    wide = {**both, "lot_dollars": 200, "max_open_dollars": 2000}
    cfg = _follow(config, **wide, ladders={"SOXL": {"lot_dollars": 400, "max_open_lots": 1}})
    _dip(cache, "TQQQ", "SOXL", bid=17.0, ask=17.02)  # under two steps
    _tick(cfg, ledger, cache)
    got = sorted((x["symbol"], x["quantity"]) for x in _lots(ledger, "live-shadow"))
    assert got == [("SOXL", 21), ("TQQQ", 10), ("TQQQ", 11)]  # 400 at 18.60; 200 at 18.60 and at 17.29
    off = _follow(config, **wide, ladders={"SOXL": {"enabled": False}})
    _dip(cache, "SOXL", bid=30.0, ask=30.1)
    _tick(off, ledger, cache, hhmm="10:02")
    assert "SOXL" not in {x["symbol"] for x in _lots(ledger, "live-shadow")}
    _dip(cache, "SOXL", bid=10.0, ask=10.1)
    _tick(off, ledger, cache, hhmm="10:03")
    assert "SOXL" not in {x["symbol"] for x in _lots(ledger, "live-shadow")}


def test_a_follower_s_first_own_size_is_journaled_once_and_joins_no_arm(config, ledger, cache):
    plain, own = _follow(config), _follow(config, ladders={"SOXL": {"lot_dollars": 200}})
    _dip(cache, "SOXL")
    _tick(plain, ledger, cache)
    _tick(own, ledger, cache, hhmm="10:02")  # the day it joins already has its `arms` row

    def rows():
        return [b for b in db.measurement_breaks(ledger) if b["key"] == "arms"]

    assert len(rows()) == 1
    for day in ("2026-11-24", "2026-11-25"):
        _dip(cache, "SOXL", day=day)
        _tick(own, ledger, cache, day=day)
    [_, row] = rows()
    assert row["break_date"] == "2026-11-24" and "SOXL lot_dollars 200" in row["note"]
    assert row["old_value"] == row["new_value"] == rows()[0]["new_value"]


def test_a_follower_still_sells_a_lot_on_a_fund_live_no_longer_trades(config, ledger, cache):
    _dip(cache, "SOXL")
    _tick(_follow(config), ledger, cache)
    cache.quote("SOXL", 19.40, 19.42)
    _tick(_follow(config, symbols=["TQQQ"]), ledger, cache, hhmm="10:01")
    assert _lots(ledger, "live-shadow") == []
    assert db.positions(ledger, status="closed")[0]["arm"] == "live-shadow"


def test_a_follower_stops_at_the_group_cap(config, ledger, cache):
    cfg = _follow(config, symbols=["TQQQ", "SOXL"], max_open_lots_total=3, max_open_lots_per_group=1)
    _dip(cache, "TQQQ", "SOXL")
    _tick(cfg, ledger, cache)
    assert len(_lots(ledger, "live-shadow")) == 1
    assert _refusals(ledger, "live-shadow", "group_cap_full") == 1


def test_a_follower_stops_at_the_dollar_ceiling(config, ledger, cache):
    # Level 1 is 18.60 (13 shares, filled at the 17.02 ask: 221.26); level 2 is 17.29 (14 shares,
    # 242.06), which would take the open cost to 463.32, over the 300 ceiling.
    cfg = _follow(config, max_open_dollars=300)
    _dip(cache, "SOXL", bid=17.00, ask=17.02)
    _tick(cfg, ledger, cache)
    assert len(_lots(ledger, "live-shadow")) == 1
    assert _refusals(ledger, "live-shadow", "dollar_ceiling") == 1


def test_rule_arms_take_no_group_or_dollar_cap(config, ledger, cache):
    cfg = _follow(config, symbols=["TQQQ", "SOXL"], max_open_lots_per_group=1, max_open_dollars=300)
    _dip(cache, "TQQQ", "SOXL", bid=17.00, ask=17.02)
    _tick(cfg, ledger, cache)
    assert len(_lots(ledger, "session")) == 4
    for reason in ("group_cap_full", "dollar_ceiling"):
        assert _refusals(ledger, "session", reason) == 0


def test_a_follower_buys_only_inside_the_live_window(config, ledger, cache):
    cfg = _follow(config)
    _dip(cache, "SOXL")
    _tick(cfg, ledger, cache, hhmm="09:00")
    _tick(cfg, ledger, cache, hhmm="16:30")
    assert _lots(ledger, "live-shadow") == [] and len(_lots(ledger, "session")) == 1
    _tick(cfg, ledger, cache, hhmm="10:00")
    assert len(_lots(ledger, "live-shadow")) == 1
    cache.quote("SOXL", 19.40, 19.42)
    _tick(cfg, ledger, cache, hhmm="17:00")
    assert _lots(ledger, "live-shadow") == []


UNRESOLVED = {
    "no live block": lambda c: {k: v for k, v in c.items() if k != "live"},
    "bad limits": lambda c: {**c, "live": {**c["live"], "lot_dollars": 0}},
    "no live.arm": lambda c: {**c, "live": {**c["live"], "arm": ""}},
    "live.arm disabled": lambda c: {
        **c,
        "arms": {**c["arms"], "session": {**c["arms"]["session"], "enabled": False}},
    },
    "live.arm unknown": lambda c: {**c, "live": {**c["live"], "arm": "nope"}},
    "live.arm is the follower": lambda c: {**c, "live": {**c["live"], "arm": "live-shadow"}},
    "no symbols": lambda c: {**c, "live": {**c["live"], "symbols": []}},
    "symbol not in names": lambda c: {**c, "live": {**c["live"], "symbols": ["XYZ"]}},
    "a value of its own": lambda c: {
        **c,
        "arms": {**c["arms"], "live-shadow": {"follows_live": True, "lot_dollars": 100}},
    },
}


@__import__("pytest").mark.parametrize("case", sorted(UNRESOLVED))
def test_an_unresolvable_follower_is_skipped(case, config, ledger, cache):
    cfg = UNRESOLVED[case](_follow(config))
    assert "live-shadow" not in paper_loop.arms(cfg)
    try:
        paper_loop.follower_params(cfg, "live-shadow", cfg["arms"]["live-shadow"])
    except ValueError as exc:
        assert str(exc)
    else:
        raise AssertionError("an unresolvable follower must raise")
    _dip(cache, "SOXL")
    _tick(cfg, ledger, cache)
    assert _lots(ledger, "live-shadow") == []


def test_a_follower_journals_one_arms_break_when_it_starts(config, ledger, cache):
    _dip(cache, "SOXL")
    _tick(config | {"names": {"TQQQ": {}, "SOXL": {}}}, ledger, cache, hhmm="09:59")
    assert db.measurement_breaks(ledger) == []
    cfg = _follow(config)
    _tick(cfg, ledger, cache)
    _tick(cfg, ledger, cache, hhmm="10:01")
    _dip(cache, "SOXL", day=NEXT)
    _tick(cfg, ledger, cache, day=NEXT)
    (row,) = db.measurement_breaks(ledger)
    assert (row["break_date"], row["key"]) == (DAY, "arms")
    assert row["old_value"] == "chain, once, decay, session"
    assert row["new_value"] == "chain, once, decay, session, live-shadow"
    assert "session" in row["note"] and "SOXL" in row["note"]


# --------------------------------------------------------------------------- a fund's own levels
OWN = {"TQQQ": {"drop": 0.04, "gain": 0.02}}


def _levels(config, arm="once", levels=None, **names):
    """`arm` with its own levels, beside every other arm of the fixture."""
    block = {**config["arms"][arm], "levels": OWN if levels is None else levels}
    return {**config, "names": {"TQQQ": {}, "SOXL": {}, **names}, "arms": {**config["arms"], arm: block}}


def _rows(ledger):
    return [r for r in db.measurement_breaks(ledger) if r["key"].startswith("levels:")]


def test_a_fund_trades_at_the_levels_its_arm_sets_for_it_and_nothing_else_moves(config, ledger, cache):
    cfg = _levels(config)
    for s in ("TQQQ", "SOXL"):
        cache.summary(s, DAY, prev_day_close=100.0).quote(s, 95.98, 96.00)
    _tick(cfg, ledger, cache)
    (lot,) = db.open_lots(ledger)  # no other arm, and no other fund on this one
    assert (lot["arm"], lot["symbol"], lot["buy_level"]) == ("once", "TQQQ", 96.0)
    assert lot["target_price"] == 97.92
    for s in ("TQQQ", "SOXL"):
        cache.quote(s, 92.98, 93.00)
    _tick(cfg, ledger, cache, hhmm="10:01")
    assert {(x["arm"], x["symbol"], x["buy_level"], x["target_price"]) for x in db.open_lots(ledger)} == {
        ("once", "TQQQ", 96.0, 97.92),
        ("once", "SOXL", 93.0, 96.72),
        *((a, s, 93.0, 96.72) for a in ("chain", "decay", "session") for s in ("TQQQ", "SOXL")),
    }


def test_chain_steps_from_its_last_lot_by_the_funds_own_drop(config, ledger, cache):
    cfg = _only(_levels(config, "chain"), "chain")
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 94.98, 95.00)
    _tick(cfg, ledger, cache)
    cache.quote("TQQQ", 91.18, 91.20)
    _tick(cfg, ledger, cache, hhmm="10:01")
    assert [(x["buy_price"], x["buy_level"]) for x in db.open_lots(ledger)] == [(95.0, 96.0), (91.2, 91.2)]


def test_sessions_nth_step_compounds_the_funds_own_drop(config, ledger, cache):
    cfg = _only(_levels(config, "session"), "session")
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 88.00, 88.02)
    _tick(cfg, ledger, cache)
    assert [x["buy_level"] for x in db.open_lots(ledger)] == [96.0, 92.16, 88.47]


def test_a_falling_target_starts_at_the_funds_own_gain_and_falls_as_before(config, ledger, cache):
    cfg = _only(_levels(config, "decay"), "decay")
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 95.98, 96.00)
    _tick(cfg, ledger, cache)
    seen = {}
    for day in ("2026-12-11", "2026-12-15", "2027-03-16"):  # days 28, 32 and 123
        cache.summary("TQQQ", day, prev_day_close=90.0).quote("TQQQ", 90.00, 90.02)
        _tick(cfg, ledger, cache, day=day)
        lot = db.positions(ledger)[0]
        seen[lot["target_stage"]] = lot["target_price"]
    assert seen["gain"] == 97.92 and 96.0 < seen["breakeven"] < 96.1 and seen["floor"] == 91.2


def test_a_fund_that_sets_one_of_the_two_takes_the_arms_other(config):
    half = {"tqqq": {"drop": 0.04, "_note": "n"}, "SOXL": {"gain": 0.02}, "_note": "n"}
    p = paper_loop.arms(_levels(config, levels=half))["once"]
    assert p["levels"] == {"TQQQ": {"drop": 0.04, "gain": 0.04}, "SOXL": {"drop": 0.07, "gain": 0.02}}


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        {"TQQQ": 0.04},
        {"TQQQ": {"dip": 0.04}},
        {"TQQQ": {"drop": 4}},
        {"TQQQ": {"drop": 0}},
        {"TQQQ": {"gain": 1}},
        {"TQQQ": {"gain": True}},
        {"TQQQ": {"gain": "0.02"}},
        {"TQQQ": {"gain": float("nan")}},
    ],
)
def test_levels_of_another_shape_skip_that_arm_alone(config, ledger, cache, bad, monkeypatch):
    said = []
    monkeypatch.setattr(paper_loop, "_log", said.append)
    cfg = _levels(config)
    cfg["arms"]["once"]["levels"] = bad
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 92.98, 93.00)
    _tick(cfg, ledger, cache)
    assert {x["arm"] for x in db.open_lots(ledger)} == {"chain", "decay", "session"}
    assert any(s.startswith("arm once: levels") and s.endswith("skipped") for s in said)


@pytest.mark.parametrize("levels", [OWN, {"TQQQ": {"drop": 4}}])
@pytest.mark.parametrize("where", ["live", "live_accounts", "main_live"])
def test_an_arm_a_live_block_names_takes_no_levels(config, ledger, cache, where, levels, monkeypatch):
    said = []
    monkeypatch.setattr(paper_loop, "_log", said.append)
    plain = {**config, where: {"margin": {"arm": "once"}} if where == "live_accounts" else {"arm": "once"}}
    cfg = _levels(plain, levels=levels)
    assert paper_loop.arms(cfg) == paper_loop.arms(plain)
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 95.98, 96.00)
    _tick(cfg, ledger, cache)
    assert db.open_lots(ledger) == [] and _rows(ledger) == []
    assert any("levels not read" in s for s in said)


@pytest.mark.parametrize("flat", [None, [], {}, "x"])
def test_a_flat_value_no_fund_can_take_skips_that_arm_alone(config, flat):
    """Live reads its rule through `arms`, so another arm's unreadable drop may not raise out of it."""
    cfg = _levels(config, levels={"TQQQ": {"gain": 0.02}})
    cfg["arms"]["once"] = {**cfg["arms"]["once"], "drop": flat}
    assert set(paper_loop.arms(cfg)) == set(paper_loop.arms(config)) - {"once"}


@pytest.mark.parametrize("levels", [{"TQQQ": {}}, {"TQQQ": {"drop": 0.07, "gain": 0.04}}])
def test_levels_that_change_nothing_are_not_an_edit(config, ledger, cache, levels):
    cfg = _levels(config, levels=levels)
    assert paper_loop.arms(cfg) == paper_loop.arms(config)
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 98.98, 99.00)
    _tick(cfg, ledger, cache)
    assert _rows(ledger) == []


def test_a_follower_takes_nothing_from_levels_on_lives_arm(config):
    with_levels = _follow(config)
    with_levels["arms"]["session"] = {**with_levels["arms"]["session"], "levels": {"SOXL": {"drop": 0.04}}}
    assert paper_loop.arms(with_levels)["live-shadow"] == paper_loop.arms(_follow(config))["live-shadow"]


def test_defaults_hold_no_levels(config):
    config["defaults"]["levels"] = OWN
    assert all("levels" not in p for p in paper_loop.arms(config).values())


def test_an_edit_reprices_the_held_lots_and_journals_one_row(config, ledger, cache):
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 92.98, 93.00)
    _tick(config, ledger, cache)
    assert _rows(ledger) == []  # no arm has levels: nothing to say
    cfg = _levels(config)
    for hhmm in ("10:01", "10:02"):
        _tick(cfg, ledger, cache, hhmm=hhmm)
    assert {x["arm"]: x["target_price"] for x in db.open_lots(ledger)} == {
        "chain": 96.72,
        "decay": 96.72,
        "session": 96.72,
        "once": 94.86,
    }
    (row,) = _rows(ledger)
    assert (row["break_date"], row["key"], row["old_value"]) == (DAY, "levels:once", "")
    assert row["new_value"] == "TQQQ: 4% under, 2% over cost"
    cache.summary("TQQQ", NEXT, prev_day_close=93.0).quote("TQQQ", 92.98, 93.00)
    _tick(config, ledger, cache, day=NEXT)  # taken away again
    assert [(r["old_value"], r["new_value"]) for r in _rows(ledger)][1:] == [(row["new_value"], "")]


def test_a_second_edit_the_same_day_is_journaled_by_the_next_session(config, ledger, cache):
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 99.0, 99.02)
    _tick(_levels(config), ledger, cache)
    again = _levels(config, levels={"TQQQ": {"drop": 0.05}})
    _tick(again, ledger, cache, hhmm="10:01")
    assert len(_rows(ledger)) == 1
    _tick(again, ledger, cache, day=NEXT)
    assert _rows(ledger)[1]["old_value"] == "TQQQ: 4% under, 2% over cost"
    assert _rows(ledger)[1]["new_value"] == "TQQQ: 5% under, 4% over cost"


def test_status_shows_the_funds_own_next_level(config, ledger, cache, monkeypatch):
    monkeypatch.setattr(paper_loop, "now_et", lambda: at(DAY, "10:00"))
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 99.0, 99.02)
    nxt = paper_loop.run_status(_levels(config), ledger, cache_path=cache.path)["funds"]["TQQQ"]["next_buy"]
    assert nxt == {"chain": 93.0, "once": 96.0, "decay": 93.0, "session": 93.0}


# --------------------------------------------------------------------------- an arm's own funds
def _symbols(config, symbols, arm="once", **names):
    block = {**config["arms"][arm], "symbols": symbols}
    return {**config, "names": {"TQQQ": {}, "SOXL": {}, **names}, "arms": {**config["arms"], arm: block}}


def _symbol_rows(ledger):
    return [
        (r["break_date"], r["key"], r["old_value"], r["new_value"])
        for r in db.measurement_breaks(ledger)
        if r["key"].startswith("symbols:")
    ]


def test_an_arm_buys_its_own_funds_and_every_other_arm_all_of_them(config, ledger, cache):
    cfg = _symbols(config, ["soxl"])
    _dip(cache, "TQQQ", "SOXL")
    out = _tick(cfg, ledger, cache)
    assert {(x["arm"], x["symbol"]) for x in db.open_lots(ledger)} == {
        ("once", "SOXL"),
        *((a, s) for a in ("chain", "decay", "session") for s in ("TQQQ", "SOXL")),
    }
    assert "once:TQQQ" not in out["by_arm"]  # not its fund: nothing looked at, nothing refused
    cache.conn.execute("DELETE FROM stream_quotes")
    cache.conn.commit()
    _tick(cfg, ledger, cache, hhmm="10:01")
    refused = ledger.execute("SELECT arm, symbol FROM ladder_decisions WHERE reason = 'no_fresh_quote'")
    assert ("once", "TQQQ") not in {tuple(r) for r in refused}


@pytest.mark.parametrize("after", ["list", "off", "gone"])
def test_a_lot_on_a_fund_an_arm_no_longer_buys_is_marked_and_sold(config, ledger, cache, after):
    cfg = {**_only(config, "session"), "names": {"TQQQ": {}, "SOXL": {}}}
    _dip(cache, "TQQQ", "SOXL")
    _tick(cfg, ledger, cache)
    if after == "list":
        cfg = _only(_symbols(config, ["SOXL"], "session"), "session")
    else:
        cfg = {**cfg, "names": {"SOXL": {}, **({"TQQQ": {"enabled": False}} if after == "off" else {})}}
    _dip(cache, "TQQQ", bid=17.00, ask=17.02)  # under its next step
    _tick(cfg, ledger, cache, hhmm="10:01")
    (lot,) = [x for x in db.open_lots(ledger) if x["symbol"] == "TQQQ"]  # no second one
    assert lot["last_bid"] == lot["low_bid"] == 17.00
    cache.quote("TQQQ", 19.50, 19.52)
    _tick(cfg, ledger, cache, hhmm="10:02")
    (sold,) = db.positions(ledger, status="closed")
    assert sold["symbol"] == "TQQQ" and sold["net_pnl"] > 0
    _dip(cache, "TQQQ", bid=17.00, ask=17.02)
    _tick(cfg, ledger, cache, hhmm="10:03")
    assert [x["symbol"] for x in db.open_lots(ledger)] == ["SOXL"]


def test_a_fund_switched_off_still_sells_at_the_arms_own_level_for_it(config, ledger, cache):
    cfg = _only(_levels(config), "once")
    cache.summary("TQQQ", DAY, prev_day_close=100.0).quote("TQQQ", 95.98, 96.00)
    _tick(cfg, ledger, cache)
    cfg["names"] = {"TQQQ": {"enabled": False}, "SOXL": {}}
    cache.quote("TQQQ", 97.95, 97.97)
    _tick(cfg, ledger, cache, hhmm="10:01")
    assert db.positions(ledger)[0]["target_price"] == 97.92 and db.open_lots(ledger) == []
    assert len(_rows(ledger)) == 1  # the fund went off, the arm's levels did not change


@pytest.mark.parametrize("bad", [None, [], "TQQQ", {}, ["NOPE"], ["TQQQ", 7], [["TQQQ"]]])
def test_symbols_of_another_shape_skip_that_arm_alone(config, bad, monkeypatch):
    said = []
    monkeypatch.setattr(paper_loop, "_log", said.append)
    assert set(paper_loop.arms(_symbols(config, bad))) == set(config["arms"]) - {"once"}
    assert any(s.startswith("arm once: symbols") and s.endswith("skipped") for s in said)
    # On an arm live trades by it is not read, and never a reason to stop.
    live = {**_symbols(config, bad), "live": {"arm": "once"}}
    assert paper_loop.arms(live) == paper_loop.arms({**config, "names": live["names"], "live": live["live"]})
    assert any("arm once: symbols" in s and "not read" in s for s in said)


def test_a_list_keeps_a_fund_that_is_switched_off_and_defaults_hold_none(config):
    cfg = _symbols(config, ["SOXL", "TQQQ", "TQQQ"], SOXL={"enabled": False})
    assert paper_loop.arms(cfg)["once"]["symbols"] == ["TQQQ", "SOXL"]
    cfg["defaults"] = {**cfg["defaults"], "symbols": ["TQQQ"]}
    assert "symbols" not in paper_loop.arms(cfg)["decay"]


def test_the_funds_on_lives_arm_never_reach_live_or_its_twin(config, ledger, cache):
    """Paper's list is paper's: a fund added to the account is bought by live and by its twin."""
    plain = _follow(config, symbols=["TQQQ", "SOXL"])
    cfg = {**plain, "arms": {**plain["arms"], "session": {**config["arms"]["session"], "symbols": ["TQQQ"]}}}
    assert paper_loop.arms(cfg)["live-shadow"] == paper_loop.arms(plain)["live-shadow"]
    assert orders.arm_rule(cfg) == orders.arm_rule(plain) is not None
    _dip(cache, "TQQQ", "SOXL")
    _tick(cfg, ledger, cache)
    assert {x["symbol"] for x in _lots(ledger, "live-shadow")} == {"TQQQ", "SOXL"}
    assert {x["symbol"] for x in _lots(ledger, "session")} == {"TQQQ"}


def test_an_edit_to_an_arms_funds_journals_one_row(config, ledger, cache):
    both = {**config, "names": {"TQQQ": {}, "SOXL": {}}}
    _dip(cache, "TQQQ", "SOXL")
    _tick(both, ledger, cache)
    assert _symbol_rows(ledger) == []  # no arm lists its funds: nothing to say
    _dip(cache, "TQQQ", "SOXL", "TECL", day=NEXT)
    listed = _symbols(config, ["SOXL", "TQQQ"], TECL={})  # the same two, as a third fund joins
    for hhmm in ("10:00", "10:01"):
        _tick(listed, ledger, cache, day=NEXT, hhmm=hhmm)
    assert _symbol_rows(ledger) == [(NEXT, "symbols:once", "SOXL, TQQQ", "SOXL, TQQQ")]
    later = "2026-11-17"
    _dip(cache, "TQQQ", "SOXL", "TECL", day=later)
    _tick(listed, ledger, cache, day=later)
    assert len(_symbol_rows(ledger)) == 1
    _dip(cache, "TQQQ", "SOXL", "TECL", day="2026-11-18")
    _tick({**listed, "arms": config["arms"]}, ledger, cache, day="2026-11-18")  # the list taken out again
    assert _symbol_rows(ledger)[1:] == [("2026-11-18", "symbols:once", "SOXL, TQQQ", "SOXL, TECL, TQQQ")]


@pytest.mark.parametrize("names", [{"TQQQ": {}, "SOXL": {"enabled": False}}, {"TQQQ": {}}])
def test_a_first_list_is_read_on_the_funds_switched_on(config, ledger, cache, names):
    """A fund switched off or taken out, ticked for a lot still held, is not read as a change."""
    _dip(cache, "TQQQ", "SOXL")
    _tick({**config, "names": {"TQQQ": {}, "SOXL": {}}}, ledger, cache)
    _dip(cache, "TQQQ", "SOXL", day=NEXT)
    _tick({**config, "names": names}, ledger, cache, day=NEXT)
    later = "2026-11-17"
    _dip(cache, "TQQQ", "SOXL", day=later)
    block = {**config["arms"]["once"], "symbols": list(names)}
    _tick({**config, "names": names, "arms": {**config["arms"], "once": block}}, ledger, cache, day=later)
    said = ", ".join(sorted(names))
    assert _symbol_rows(ledger) == [(later, "symbols:once", said, said)]


def test_an_arm_that_starts_with_its_own_funds_had_none_before(config, ledger, cache):
    both = {**config, "names": {"TQQQ": {}, "SOXL": {}}}
    _dip(cache, "TQQQ", "SOXL")
    _tick(both, ledger, cache)
    _dip(cache, "TQQQ", "SOXL", day=NEXT)
    new = {**both, "arms": {**config["arms"], "mine": {**config["arms"]["session"], "symbols": ["TQQQ"]}}}
    _tick(new, ledger, cache, day=NEXT)
    assert _symbol_rows(ledger) == [(NEXT, "symbols:mine", "", "TQQQ")]


def test_the_status_reads_an_arm_on_its_own_funds(config, ledger, cache, monkeypatch):
    monkeypatch.setattr(paper_loop, "now_et", lambda: at(DAY, "10:00"))
    _dip(cache, "TQQQ", "SOXL")
    funds = paper_loop.run_status(_symbols(config, ["SOXL"]), ledger, cache_path=cache.path)["funds"]
    assert "once" not in funds["TQQQ"]["next_buy"] and "once" in funds["SOXL"]["next_buy"]
