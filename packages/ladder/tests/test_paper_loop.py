import json

from conftest import at

from cherrypick.ladder import analytics, db, paper_loop, provider, stream_request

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
