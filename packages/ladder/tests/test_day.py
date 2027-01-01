"""day.paper_day / day.live_day: one session told as what happened, read only."""

import json

import pytest

from cherrypick.ladder import day, live_db, rules

MON, TUE, WED = "2026-11-23", "2026-11-24", "2026-11-25"


def _lot(
    conn,
    pid,
    arm,
    *,
    qty,
    level,
    buy,
    bought,
    at="10:00",
    sold=None,
    sell=None,
    sell_at="13:00",
    target=None,
    symbol="TQQQ",
    anchor=None,
):
    m = rules.money(qty, buy, sell) if sold else {"entry_value": round(-qty * buy, 2)}
    conn.execute(
        "INSERT INTO ladder_positions (position_id, arm, symbol, entry_rule, target_rule, quantity, "
        "ref_close, chained_from, buy_level, buy_price, buy_session, buy_time, status, target_price, "
        "sell_price, sell_session, sell_time, hold_days, entry_value, exit_value, gross_pnl, fees, "
        "settlement, slippage, net_pnl) "
        "VALUES (?, ?, ?, 'once', 'fixed', ?, 50.0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            pid,
            arm,
            symbol,
            qty,
            anchor,
            level,
            buy,
            bought,
            f"{bought}T{at}:00-05:00",
            "closed" if sold else "open",
            target if target is not None else rules.ceil_cent(buy * 1.04),
            sell,
            sold,
            f"{sold}T{sell_at}:00-05:00" if sold else None,
            0 if sold else None,
            m["entry_value"],
            m.get("exit_value"),
            m.get("gross_pnl"),
            m.get("fees"),
            m.get("settlement"),
            m.get("slippage"),
            m.get("net_pnl"),
        ),
    )
    conn.commit()
    return m


def _tick(conn, d, hhmm, bid, *, symbol="TQQQ", status="ok", ref=50.0):
    conn.execute(
        "INSERT INTO ladder_snapshots (ts, trade_date, symbol, kind, status, bid, ask, ref_close) "
        "VALUES (?, ?, ?, 'tick', ?, ?, ?, ?)",
        (f"{d}T{hhmm}:00-05:00", d, symbol, status, bid, None if bid is None else bid + 0.02, ref),
    )
    conn.commit()


def _refusal(
    conn, d, arm, reason, *, n=5, first="09:00", last="09:04", detail=None, symbol="TQQQ", mode="entry"
):
    conn.execute(
        "INSERT INTO ladder_decisions (trade_date, arm, symbol, mode, reason, accepted, occurrences, "
        "first_ts, last_ts, detail) VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?)",
        (
            d,
            arm,
            symbol,
            mode,
            reason,
            n,
            f"{d}T{first}:00-05:00",
            f"{d}T{last}:00-05:00",
            json.dumps(detail) if detail else None,
        ),
    )
    conn.commit()


@pytest.fixture
def cfg(config):
    return {**config, "live": {"arm": "session", "symbols": ["TQQQ"]}}


def _full_day(conn, d, bids):
    for i, b in enumerate(bids):
        _tick(conn, d, f"{8 + i:02d}:15", b)


def test_shared_fills_fold_into_one_and_arms_are_never_added_together(ledger, cfg):
    _full_day(ledger, TUE, [47.0] * 12)
    for arm in ("once", "decay", "session"):
        _lot(
            ledger, f"{arm}:TQQQ:{TUE}:1", arm, qty=21, level=46.5, buy=46.5, bought=TUE, sold=TUE, sell=48.36
        )
    out = day.paper_day(cfg, ledger, TUE)
    buys = [f for f in out["fills"] if f["side"] == "buy"]
    sells = [f for f in out["fills"] if f["side"] == "sell"]
    assert len(buys) == 1 and sorted(x["arm"] for x in buys[0]["lots"]) == ["decay", "once", "session"]
    assert len(sells) == 1 and len(sells[0]["lots"]) == 3
    net = rules.money(21, 46.5, 48.36)["net_pnl"]
    rows = {a["arm"]: a for a in out["arms"]}
    # each arm carries its own lot's money; no row or field sums the arms
    assert rows["once"]["net_pnl"] == rows["session"]["net_pnl"] == net
    assert "total" not in out and all(set(a) >= {"net_pnl", "gross_pnl", "fees"} for a in out["arms"])
    assert out["arms"][0]["arm"] == "session" and out["arms"][0]["live"] is True


def test_a_fill_through_its_level_is_a_gap_and_one_at_it_crossed(ledger, cfg):
    _full_day(ledger, TUE, [47.0] * 12)
    _lot(ledger, "once:TQQQ:a", "once", qty=21, level=46.5, buy=45.9, bought=TUE, at="08:15")
    _lot(ledger, "chain:TQQQ:a", "chain", qty=21, level=46.5, buy=46.5, bought=TUE, at="09:30")
    hows = {f["time"]: f["how"] for f in day.paper_day(cfg, ledger, TUE)["fills"]}
    assert hows == {"08:15": "gap", "09:30": "crossed"}


def test_a_sale_above_its_target_is_a_gap(ledger, cfg):
    _full_day(ledger, TUE, [47.0] * 12)
    _lot(
        ledger,
        "once:TQQQ:a",
        "once",
        qty=21,
        level=46.5,
        buy=46.5,
        bought=MON,
        sold=TUE,
        sell=49.0,
        target=48.36,
    )
    (fill,) = day.paper_day(cfg, ledger, TUE)["fills"]
    assert fill["side"] == "sell" and fill["how"] == "gap" and fill["lots"][0]["target"] == 48.36


def test_marks_held_lots_from_the_previous_close_and_new_ones_from_cost(ledger, cfg):
    _tick(ledger, MON, "19:59", 44.0)
    _full_day(ledger, TUE, [45.0] * 11 + [46.0])
    _lot(ledger, "chain:TQQQ:old", "chain", qty=20, level=48.0, buy=48.0, bought="2026-11-19")
    _lot(ledger, "chain:TQQQ:new", "chain", qty=22, level=44.64, buy=44.64, bought=TUE, anchor=48.0)
    row = next(a for a in day.paper_day(cfg, ledger, TUE)["arms"] if a["arm"] == "chain")
    # Gross at the bid, before the cost of selling: the basis the arm strip and the open lots use (#1741).
    old_now, old_before = 20 * (46.0 - 48.0), 20 * (44.0 - 48.0)
    new_now = 22 * (46.0 - 44.64)
    assert row["open_at_close"] == 2
    assert row["marked_change"] == round(old_now - old_before + new_now, 2)


def test_a_lot_sold_after_the_session_was_still_open_at_its_close(ledger, cfg):
    _full_day(ledger, TUE, [47.0] * 12)
    _lot(ledger, "once:TQQQ:a", "once", qty=21, level=46.5, buy=46.5, bought=TUE, sold=WED, sell=48.36)
    row = next(a for a in day.paper_day(cfg, ledger, TUE)["arms"] if a["arm"] == "once")
    assert row["bought"] == 1 and row["sold"] == 0 and row["open_at_close"] == 1


def test_quote_gaps_are_runs_with_no_quote_and_stretches_with_no_tick(ledger, cfg):
    for hhmm in ("08:15", "08:16", "08:17"):
        _tick(ledger, TUE, hhmm, None, status="no_fresh_quote")
    _tick(ledger, TUE, "08:18", 47.0)
    _tick(ledger, TUE, "10:00", 47.0)  # nothing recorded 08:18-10:00
    _tick(ledger, TUE, "19:59", 47.0)
    gaps = day.paper_day(cfg, ledger, TUE)["funds"]["TQQQ"]["gaps"]
    assert {"start": "08:15", "end": "08:17", "kind": "no_quotes"} in gaps
    assert {"start": "08:18", "end": "10:00", "kind": "no_ticks"} in gaps


def test_a_full_day_of_ticks_has_no_gap(ledger, cfg):
    for h in range(8, 20):
        for m in (15, 18, 21):
            _tick(ledger, TUE, f"{h:02d}:{m:02d}", 47.0)
    for h in range(8, 20):
        for m in (24, 27, 30, 33, 36, 39, 42, 45, 48, 51, 54, 57):
            _tick(ledger, TUE, f"{h:02d}:{m:02d}", 47.0)
    for h in range(9, 20):
        for m in (0, 3, 6, 9, 12):
            _tick(ledger, TUE, f"{h:02d}:{m:02d}", 47.0)
    assert day.paper_day(cfg, ledger, TUE)["funds"]["TQQQ"]["gaps"] == []


def test_the_lowest_ask_and_highest_bid_come_with_their_times(ledger, cfg):
    _tick(ledger, TUE, "08:15", 47.0)
    _tick(ledger, TUE, "09:36", 45.5)
    _tick(ledger, TUE, "15:36", 49.0)
    _tick(ledger, TUE, "19:59", 48.0)
    f = day.paper_day(cfg, ledger, TUE)["funds"]["TQQQ"]
    assert (f["low_ask"], f["low_at"], f["high_bid"], f["high_at"], f["last_bid"]) == (
        45.52,
        "09:36",
        49.0,
        "15:36",
        48.0,
    )
    assert f["ref_close"] == 50.0 and f["path"][0][0] == "08:15"


def test_a_skip_names_the_funds_own_cap_where_it_sets_one(ledger, cfg):
    cfg = {**cfg, "names": {"TQQQ": {"max_open_lots": 5}}}
    _full_day(ledger, TUE, [47.0] * 12)
    _refusal(ledger, TUE, "session", "name_cap_full", detail={"level": 46.5, "held": 5})
    (skip,) = day.paper_day(cfg, ledger, TUE)["skipped"]
    assert (skip["held"], skip["cap"]) == (5, 5)


def test_the_day_carries_each_arms_drop(ledger, cfg):
    cfg = {**cfg, "arms": {**cfg["arms"], "once": {"entry": "once", "target": "fixed", "drop": 0.05}}}
    drops = day.paper_day(cfg, ledger, TUE)["drops"]
    assert drops["once"] == 0.05 and drops["chain"] == 0.07


def test_the_day_prices_a_fund_by_the_arms_own_level_for_it(ledger, cfg):
    _tick(ledger, TUE, "10:00", 79.0)
    assert day.paper_day(cfg, ledger, TUE)["levels"] == {}
    cfg["arms"]["once"]["levels"] = {"TQQQ": {"drop": 0.04, "gain": 0.02}}
    out = day.paper_day(cfg, ledger, TUE)
    assert out["levels"] == {"once": {"TQQQ": {"drop": 0.04, "gain": 0.02}}}
    steps = {a["arm"]: a["steps"]["TQQQ"] for a in out["arms"] if a["enabled"] and a["steps"].get("TQQQ")}
    ref = out["funds"]["TQQQ"]["ref_close"]
    assert steps["once"][0]["price"] == rules.buy_level("once", ref_close=ref, last_buy=None, drop=0.04)
    assert steps["decay"][0]["price"] == rules.buy_level("once", ref_close=ref, last_buy=None)


def test_skips_fold_across_arms_with_the_cap_they_hit(ledger, cfg):
    _full_day(ledger, TUE, [47.0] * 12)
    for arm in ("session", "decay"):
        _refusal(ledger, TUE, arm, "name_cap_full", detail={"level": 46.5, "held": 3})
    _refusal(ledger, TUE, "once", "no_fresh_quote")  # a missing quote is a gap, not a skip
    (skip,) = day.paper_day(cfg, ledger, TUE)["skipped"]
    assert skip["reason"] == "name_cap_full" and sorted(skip["arms"]) == ["decay", "session"]
    assert (skip["level"], skip["held"], skip["cap"]) == (46.5, 3, 3)


def test_chain_buys_next_under_its_last_lot_while_an_older_one_is_open(ledger, cfg):
    _full_day(ledger, TUE, [40.0] * 12)
    _lot(ledger, "chain:TQQQ:1", "chain", qty=20, level=48.0, buy=48.0, bought="2026-11-19")
    _lot(
        ledger,
        "chain:TQQQ:2",
        "chain",
        qty=25,
        level=40.0,
        buy=40.0,
        bought=TUE,
        at="09:00",
        anchor=48.0,
        sold=TUE,
        sell=41.6,
        sell_at="11:00",
    )
    rows = day.paper_day(cfg, ledger, TUE)["next_buys"]["TQQQ"]
    chain = next(r for r in rows if "chain" in r["arms"])
    assert chain["basis"] == "last_lot" and chain["anchor"] == 40.0 and chain["oldest_open"] == 48.0
    assert chain["price"] == rules.buy_level("chain", ref_close=50.0, last_buy=40.0)


def test_an_arm_at_its_fund_cap_has_no_next_level(ledger, cfg):
    _full_day(ledger, TUE, [40.0] * 12)
    for i in range(3):
        _lot(ledger, f"session:TQQQ:{MON}:{i}", "session", qty=20, level=46.5, buy=46.5, bought=MON)
    rows = day.paper_day(cfg, ledger, TUE)["next_buys"]["TQQQ"]
    capped = next(r for r in rows if "session" in r["arms"])
    assert capped["price"] is None and capped["basis"] == "name_cap_full" and capped["cap"] == 3


def test_arms_that_share_a_level_fold_into_one(ledger, cfg):
    _full_day(ledger, TUE, [49.0] * 12)
    rows = day.paper_day(cfg, ledger, TUE)["next_buys"]["TQQQ"]
    assert len(rows) == 1 and sorted(rows[0]["arms"]) == ["chain", "decay", "once", "session"]
    assert rows[0]["price"] == rules.buy_level("once", ref_close=50.0, last_buy=None)


def test_the_next_sessions_levels_wait_for_the_close_to_post(ledger, cfg):
    _full_day(ledger, TUE, [49.0] * 12)
    assert day.paper_day(cfg, ledger, TUE)["next_session"] is None  # no close anywhere yet


def test_the_next_sessions_levels_come_from_the_posted_close(ledger, cfg, cache):
    """The next session starts again from this session's posted close: a session-rule arm that bought
    today is back at its first step, and chain keeps its anchor."""
    _full_day(ledger, TUE, [44.0] * 12)
    _lot(ledger, f"session:TQQQ:{TUE}:1", "session", qty=21, level=46.5, buy=46.5, bought=TUE)
    cache.summary("TQQQ", TUE, day_close=52.0)
    conf = {**cfg, "source": {"stream_cache_db": cache.path}}
    ns = day.paper_day(conf, ledger, TUE)["next_session"]
    assert ns["date"] == WED and ns["ref_closes"] == {"TQQQ": 52.0} and ns["half_day"] is False
    rows = {a: r for r in ns["buys"]["TQQQ"] for a in r["arms"]}
    assert rows["session"]["price"] == rules.buy_level(
        "session", ref_close=52.0, last_buy=None, bought_today=0
    )
    assert rows["once"]["price"] == rules.buy_level("once", ref_close=52.0, last_buy=None)
    # Today's own levels are unchanged: the session arm's second step from today's close.
    today = {a: r for r in day.paper_day(conf, ledger, TUE)["next_buys"]["TQQQ"] for a in r["arms"]}
    assert today["session"]["basis"] == "session_step"


def test_a_close_in_the_cache_is_not_read_before_the_session_ends(ledger, cfg, cache, monkeypatch):
    """The guard: a running intraday figure is never taken for the close (drop the `closed` check in
    `_next_refs` and this fails)."""
    from datetime import datetime

    from cherrypick.core import clock as core_clock

    _full_day(ledger, TUE, [44.0] * 12)
    cache.summary("TQQQ", TUE, day_close=51.2)
    conf = {**cfg, "source": {"stream_cache_db": cache.path}}
    midday = datetime(2026, 11, 24, 11, 0, tzinfo=core_clock.ET)
    monkeypatch.setattr(day._et, "now_et", lambda: midday)
    assert day.paper_day(conf, ledger, TUE)["next_session"] is None
    monkeypatch.setattr(day._et, "now_et", lambda: midday.replace(hour=16, minute=5))
    assert day.paper_day(conf, ledger, TUE)["next_session"]["ref_closes"] == {"TQQQ": 51.2}


def test_a_failed_next_session_read_leaves_the_day_whole(ledger, cfg, monkeypatch):
    _full_day(ledger, TUE, [44.0] * 12)

    def boom(*a, **k):
        raise OSError("cache locked")

    monkeypatch.setattr(day, "_next_refs", boom)
    doc = day.paper_day(cfg, ledger, TUE)
    assert doc["next_session"] is None and doc["next_buys"]["TQQQ"]


def test_a_recorded_next_session_reference_wins_and_a_half_day_says_so(ledger, cfg, cache):
    _full_day(ledger, WED, [44.0] * 12)
    _tick(ledger, "2026-11-27", "09:30", 45.0, ref=45.28)  # the next session's own reference
    cache.summary("TQQQ", WED, day_close=45.93)  # the cache's figure loses to the recorded one
    ns = day.paper_day({**cfg, "source": {"stream_cache_db": cache.path}}, ledger, WED)["next_session"]
    assert ns["date"] == "2026-11-27" and ns["ref_closes"] == {"TQQQ": 45.28}
    assert ns["half_day"] is True  # 2026-11-27 closes at 13:00: no new lot, all day


def test_the_stepper_names_the_sessions_either_side_and_defaults_to_the_latest(ledger, cfg):
    for d in (MON, TUE, WED):
        _tick(ledger, d, "10:00", 47.0)
    assert day.paper_day(cfg, ledger)["date"] == WED
    s = day.paper_day(cfg, ledger, TUE)["sessions"]
    assert (s["prev"], s["next"], s["latest"]) == (MON, WED, WED)


def test_an_empty_ledger_is_an_empty_day_not_an_error(ledger, cfg):
    out = day.paper_day(cfg, ledger, TUE)
    assert out["ok"] is True and out["fills"] == [] and out["funds"]["TQQQ"]["ticks"] == 0


# --------------------------------------------------------------------------- live
@pytest.fixture
def live(tmp_path):
    return live_db.connect(str(tmp_path / "live_trades.db"))


def _journal(conn, d, mode, reason, *, symbol="TQQQ", detail=None, first="08:15", last="08:15", n=1):
    conn.execute(
        "INSERT INTO ladder_decisions (trade_date, arm, symbol, mode, reason, accepted, occurrences, "
        "first_ts, last_ts, detail) VALUES (?, 'session', ?, ?, ?, 1, ?, ?, ?, ?)",
        (
            d,
            symbol,
            mode,
            reason,
            n,
            f"{d}T{first}:00-05:00",
            f"{d}T{last}:00-05:00",
            json.dumps(detail) if detail else None,
        ),
    )
    conn.commit()


def _arm_events(home, rows):
    path = home / "data" / "live" / "arm_events.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_the_live_day_reads_its_arm_its_intents_and_paper_beside_it(live, ledger, cfg, managed_home):
    _arm_events(
        managed_home,
        [
            {
                "at": f"{TUE}T02:11:04-05:00",
                "module": "ladder",
                "event": "arm",
                "armed_for": TUE,
                "actor": "live-ladder-start",
            },
            {
                "at": f"{TUE}T20:00:03-05:00",
                "module": "ladder",
                "event": "disarm",
                "record_date": TUE,
                "actor": "ladder-tick",
                "reason": "past_disarm_at",
            },
            {"at": f"{TUE}T09:00:00-05:00", "module": "meic", "event": "arm", "armed_for": TUE, "actor": "x"},
        ],
    )
    _journal(
        live,
        TUE,
        "dry_run",
        "would place buy TQQQ ldr.b.TQQQ.20261124.1.10x4684",
        detail={
            "shares": 10,
            "limit": 46.84,
            "tif": "Ext",
            "reason": "level 1 at 46.84",
            "validation": {"ok": True},
        },
    )
    _journal(live, TUE, "blocked", "name_cap_full", first="08:15", last="19:59", n=699)
    _tick(ledger, TUE, "09:36", 50.83)
    out = day.live_day(cfg, live, ledger, TUE)
    assert out["armed"] == {
        "armed_at": "02:11",
        "armed_on": TUE,
        "armed_by": "live-ladder-start",
        "disarmed_at": "20:00",
        "disarmed_on": TUE,
        "disarmed_by": "ladder-tick",
        "disarm_reason": "past_disarm_at",
    }
    (it,) = out["intents"]
    assert (it["kind"], it["side"], it["symbol"], it["shares"], it["limit"], it["validated"]) == (
        "place",
        "buy",
        "TQQQ",
        10,
        46.84,
        True,
    )
    assert out["blocked"][0]["occurrences"] == 699
    assert out["paper_lows"]["TQQQ"] == {"low_ask": 50.85, "low_at": "09:36"}
    assert out["dry_run"] is True and out["arm"] == "session" and out["net"]["sold"] == 0
    assert out["checks"] is None  # the checks file is another day's (or absent)


def test_a_live_lot_held_through_a_past_session_is_open_at_its_close(live, ledger, cfg):
    _journal(live, TUE, "blocked", "name_cap_full")
    _lot(live, "session:TQQQ:1", "session", qty=21, level=46.5, buy=46.5, bought=MON, sold=WED, sell=48.36)
    out = day.live_day(cfg, live, ledger, TUE)
    assert out["net"]["open_at_close"] == 1 and out["net"]["bought"] == 0 and out["net"]["sold"] == 0
    assert out["hours"] == {"start": "08:15", "end": "20:00"}


def test_the_live_day_says_whether_today_is_a_session(live, ledger, cfg, monkeypatch):
    _journal(live, TUE, "blocked", "name_cap_full")
    # Tuesday, a Saturday, and Thanksgiving: by the trading calendar, whatever the ledger holds for the day
    for today, session in [("2026-12-01", True), ("2026-12-05", False), ("2026-11-26", False)]:
        monkeypatch.setattr(day._et, "today_iso", lambda today=today: today)
        assert day.live_day(cfg, live, ledger, TUE)["today"] == {"date": today, "session": session}


def test_the_live_day_counts_paper_twin_lots_on_the_pilot_funds_only(live, ledger, cfg):
    _journal(live, TUE, "blocked", "name_cap_full")
    _lot(ledger, "session:TQQQ:1", "session", qty=21, level=46.5, buy=46.5, bought=TUE, sold=TUE, sell=48.36)
    _lot(ledger, "session:SOXL:1", "session", qty=21, level=36.5, buy=36.5, bought=TUE, symbol="SOXL")
    twin = day.live_day(cfg, live, ledger, TUE)["paper_twin"]
    assert (twin["bought"], twin["sold"]) == (1, 1)
    assert twin["net_pnl"] == rules.money(21, 46.5, 48.36)["net_pnl"]


def test_the_cli_says_when_there_is_no_live_ledger(ledger, tmp_path, capsys, monkeypatch):
    from cherrypick.ladder import cli

    monkeypatch.setattr(cli, "load_config", lambda _path=None: {"names": {"TQQQ": {}}, "arms": {}})
    paper = str(tmp_path / "paper_trades.db")
    rc = cli.main(["--db", paper, "day", "--live", "--live-db", str(tmp_path / "none.db")])
    out = json.loads(capsys.readouterr().out)
    assert rc == 0 and out["ok"] is False and "no live ledger" in out["error"]


FOLLOW_LIVE = {
    "arm": "session",
    "symbols": ["SOXL"],
    "lot_dollars": 250,
    "max_open_lots": 2,
    "max_open_lots_total": 2,
    "max_open_lots_per_group": 2,
    "correlated_groups": {"semis": ["TQQQ", "SOXL"]},
    "max_open_dollars": 600,
    "drawdown_breaker_frac": 0.5,
    "hospital_alert_days": 18,
    "session_start": "08:15",
    "disarm_at": "20:00",
}


@pytest.fixture
def follow(config):
    return {
        **config,
        "names": {"TQQQ": {}, "SOXL": {}},
        "arms": {**config["arms"], "live-shadow": {"follows_live": True}},
        "live": FOLLOW_LIVE,
    }


def test_a_follower_has_next_levels_only_on_its_funds(ledger, follow):
    _full_day(ledger, TUE, [49.0] * 12)
    for i in range(12):
        _tick(ledger, TUE, f"{8 + i:02d}:15", 49.0, symbol="SOXL")
    nxt = day.paper_day(follow, ledger, TUE)["next_buys"]
    assert not any("live-shadow" in r["arms"] for r in nxt["TQQQ"])
    assert any("live-shadow" in r["arms"] for r in nxt["SOXL"])


def test_the_live_days_twin_is_the_follower(live, ledger, follow, managed_home):
    out = day.live_day(follow, live, ledger, TUE)
    assert out["arm"] == "session" and out["paper_twin"]["arm"] == "live-shadow"
    off = {**follow, "arms": {**follow["arms"], "live-shadow": {"follows_live": True, "enabled": False}}}
    assert day.live_day(off, live, ledger, TUE)["paper_twin"]["arm"] == "session"


SKIP_LIVE = {
    "arm": "session",
    "symbols": ["TQQQ"],
    "lot_dollars": 250,
    "max_open_lots": 2,
    "max_open_lots_total": 2,
    "max_open_lots_per_group": 1,
    "correlated_groups": {"nasdaq-semis": ["TQQQ", "SOXL"]},
    "max_open_dollars": 600,
    "drawdown_breaker_frac": 0.5,
    "hospital_alert_days": 18,
    "session_start": "08:15",
    "disarm_at": "20:00",
}


def test_a_followers_group_cap_and_dollar_ceiling_are_skips_with_their_cap(ledger, config):
    cfg = {**config, "arms": {**config["arms"], "live-shadow": {"follows_live": True}}, "live": SKIP_LIVE}
    _full_day(ledger, TUE, [47.0] * 12)
    _refusal(
        ledger,
        TUE,
        "live-shadow",
        "group_cap_full",
        detail={"level": 46.5, "group": "nasdaq-semis", "held": 1},
    )
    _refusal(ledger, TUE, "live-shadow", "dollar_ceiling", first="10:00", last="10:04",
             detail={"level": 43.24, "shares": 5, "open_cost": 470.47})  # fmt: skip
    skips = {s["reason"]: s for s in day.paper_day(cfg, ledger, TUE)["skipped"]}
    group, dollars = skips["group_cap_full"], skips["dollar_ceiling"]
    assert (group["held"], group["cap"], group["group"], group["arms"]) == (
        1,
        1,
        "nasdaq-semis",
        ["live-shadow"],
    )
    assert (dollars["cap"], dollars["open_cost"], dollars["level"]) == (600, 470.47, 43.24)
    # The other skips carry the new keys empty.
    _refusal(ledger, TUE, "session", "name_cap_full", detail={"level": 46.5, "held": 3})
    name = next(s for s in day.paper_day(cfg, ledger, TUE)["skipped"] if s["reason"] == "name_cap_full")
    assert (name["group"], name["open_cost"]) == (None, None)


def _joins(conn, arm, d):
    from cherrypick.ladder import db

    db.record_measurement_break(
        conn, break_date=d, key="arms", old_value="chain", new_value=f"chain, {arm}", note=f"{arm} joins"
    )


def test_the_day_leads_with_lives_twin_from_the_session_it_joined(ledger, follow):
    _joins(ledger, "live-shadow", TUE)
    _full_day(ledger, MON, [49.0] * 12)
    _full_day(ledger, TUE, [49.0] * 12)
    out = day.paper_day(follow, ledger, TUE)
    assert out["twin_arm"] == "live-shadow"
    assert [a["arm"] for a in out["arms"]][:2] == ["live-shadow", "session"]
    rows = {a["arm"]: a for a in out["arms"]}
    assert rows["live-shadow"]["twin"] is True and rows["session"]["twin"] is False
    assert rows["session"]["live"] is True
    # Before it joined it had no session to lead: the live arm leads, as it did.
    before = day.paper_day(follow, ledger, MON)
    assert before["twin_arm"] is None and before["arms"][0]["arm"] == "session"
    assert not any(a["twin"] for a in before["arms"])


def test_no_follower_or_no_join_row_leaves_no_twin(ledger, cfg, follow):
    _full_day(ledger, TUE, [49.0] * 12)
    assert day.paper_day(cfg, ledger, TUE)["twin_arm"] is None
    assert day.paper_day(follow, ledger, TUE)["twin_arm"] is None


def test_the_live_day_marks_its_lots_at_papers_recorded_bids_on_papers_basis(live, ledger, cfg):
    _journal(live, TUE, "blocked", "name_cap_full")
    # Held over from Monday, and bought Tuesday: marked as paper_day marks them.
    _lot(live, "session:TQQQ:1", "session", qty=20, level=48.0, buy=48.0, bought=MON)
    _lot(live, "session:TQQQ:2", "session", qty=21, level=46.5, buy=46.5, bought=TUE)
    _tick(ledger, MON, "19:59", 47.0)
    _tick(ledger, TUE, "10:00", 46.0)
    _tick(ledger, TUE, "19:59", 46.8)
    out = day.live_day(cfg, live, ledger, TUE)
    held = rules.money(20, 48.0, 46.8)["gross_pnl"] - rules.money(20, 48.0, 47.0)["gross_pnl"]
    new = rules.money(21, 46.5, 46.8)["gross_pnl"]
    assert out["net"]["marked_change"] == round(held + new, 2) and out["net"]["unmarked"] == 0
    assert [lot["position_id"] for lot in out["open_lots"]] == ["session:TQQQ:1", "session:TQQQ:2"]
    assert out["open_lots"][0]["bid"] == 46.8
    # Each live fund's day from paper's snapshots: the chart's path and previous close.
    assert set(out["fund_days"]) == {"TQQQ"} and out["fund_days"]["TQQQ"]["ref_close"] == 50.0
    assert out["fund_days"]["TQQQ"]["last_bid"] == 46.8
    assert "marked_change" in out["paper_twin"]


def test_a_live_day_with_no_recorded_bid_is_unmarked(live, ledger, cfg):
    _journal(live, TUE, "blocked", "name_cap_full")
    _lot(live, "session:TQQQ:1", "session", qty=21, level=46.5, buy=46.5, bought=TUE)
    out = day.live_day(cfg, live, ledger, TUE)
    assert out["net"]["marked_change"] is None and out["net"]["unmarked"] == 1
    assert out["open_lots"][0]["bid"] is None


# --------------------------------------------------------------------------- the book and the next steps
def test_the_book_is_the_performance_tabs_total_for_the_session(ledger, cfg):
    from cherrypick.ladder import performance

    _full_day(ledger, MON, [48.0] * 12)
    _full_day(ledger, TUE, [47.0] * 12)
    _lot(ledger, "session:TQQQ:a", "session", qty=21, level=46.5, buy=46.5, bought=MON, sold=MON, sell=48.36)
    _lot(ledger, "session:TQQQ:b", "session", qty=20, level=49.0, buy=49.0, bought=MON)
    _lot(ledger, "session:TQQQ:c", "session", qty=21, level=46.0, buy=46.0, bought=TUE)
    got = performance.paper_performance(cfg, ledger)["arms"]
    (points,) = [a["points"] for a in got if a["arm"] == "session"]
    for d, n_open in ((MON, 1), (TUE, 2)):
        (row,) = [a for a in day.paper_day(cfg, ledger, d)["arms"] if a["arm"] == "session"]
        book = row["book"]
        (point,) = [p for p in points if p["session"] == d and not p["now"]]
        assert book["total"] == pytest.approx(point["total"], abs=0.011) and book["open"] == n_open
        assert book["sold"] == 1 and book["sold_net"] == point["sold"]
        assert round(book["sold_net"] + book["mark"] + book["open_fees"], 2) == book["total"]
        assert book["open_fees"] < 0 and book["open_value"] < 0
        assert book["mark"] == round(sum(x["mark"] for x in row["open_lots"]), 2)


def test_a_held_lot_with_no_bid_leaves_the_book_unknown_never_its_cost(ledger, cfg):
    _lot(ledger, "session:TQQQ:a", "session", qty=21, level=46.5, buy=46.5, bought=MON, sold=MON, sell=48.36)
    _lot(ledger, "session:TQQQ:b", "session", qty=20, level=49.0, buy=49.0, bought=TUE)
    (row,) = [a for a in day.paper_day(cfg, ledger, TUE)["arms"] if a["arm"] == "session"]
    assert (row["book"]["mark"], row["book"]["open_fees"], row["book"]["total"]) == (None, None, None)
    assert row["book"]["unmarked"] == 1 and row["book"]["sold_net"] > 0
    assert row["open_lots"][0]["mark"] is None and row["open_lots"][0]["bid"] is None


def test_a_lot_sold_later_is_open_in_an_earlier_sessions_book(ledger, cfg):
    _full_day(ledger, MON, [48.0] * 12)
    _lot(ledger, "session:TQQQ:a", "session", qty=20, level=47.0, buy=47.0, bought=MON, sold=TUE, sell=48.88)
    (row,) = [a for a in day.paper_day(cfg, ledger, MON)["arms"] if a["arm"] == "session"]
    assert (row["book"]["sold"], row["book"]["sold_net"], row["book"]["open"]) == (0, 0.0, 1)
    assert row["book"]["mark"] == 20.0


def test_an_open_row_has_its_time_age_target_and_mark(ledger, cfg):
    _full_day(ledger, WED, [47.0] * 12)
    _lot(ledger, "session:TQQQ:a", "session", qty=20, level=46.5, buy=46.5, bought=MON, at="10:12")
    (row,) = [a for a in day.paper_day(cfg, ledger, WED)["arms"] if a["arm"] == "session"]
    (lot,) = row["open_lots"]
    assert (lot["bought_time"], lot["days"], lot["mark"]) == ("10:12", 2, 10.0)
    assert lot["target"] == rules.ceil_cent(46.5 * 1.04) and row["bought_value"] == 0.0


def test_a_falling_target_is_read_at_the_age_it_had_that_session(ledger, cfg):
    _lot(ledger, "decay:TQQQ:a", "decay", qty=20, level=46.5, buy=46.5, bought=MON, target=40.0)
    ledger.execute("UPDATE ladder_positions SET target_rule = 'decay'")
    ledger.commit()
    (row,) = [a for a in day.paper_day(cfg, ledger, TUE)["arms"] if a["arm"] == "decay"]
    assert row["open_lots"][0]["target"] == rules.ceil_cent(46.5 * 1.04)


def test_the_next_two_steps_wait_for_a_sale_once_the_lots_before_them_fill_the_cap(ledger, follow):
    _full_day(ledger, TUE, [49.0] * 12)
    for i in range(12):
        _tick(ledger, TUE, f"{8 + i:02d}:15", 49.0, symbol="SOXL")

    def steps():
        rows = {a["arm"]: a for a in day.paper_day(follow, ledger, TUE)["arms"]}
        return rows["live-shadow"]

    free = steps()
    assert free["limits"] == {"lots": 2, "dollars": 600.0} and set(free["steps"]) == {"SOXL"}
    assert free["steps"]["SOXL"] == [
        {"price": 46.5, "shares": 5, "waits": None},
        {"price": 43.24, "shares": 5, "waits": None},
    ]
    _lot(
        ledger, "live-shadow:SOXL:x:1", "live-shadow", qty=5, level=46.5, buy=46.5, bought=TUE, symbol="SOXL"
    )
    one = steps()["steps"]["SOXL"]
    assert [(s["price"], s["waits"]) for s in one] == [(43.24, None), (40.21, "name_cap_full")]
    _lot(
        ledger,
        "live-shadow:SOXL:x:2",
        "live-shadow",
        qty=5,
        level=43.24,
        buy=43.24,
        bought=TUE,
        symbol="SOXL",
    )
    assert [s["waits"] for s in steps()["steps"]["SOXL"]] == ["name_cap_full", "name_cap_full"]


def test_a_step_past_the_dollar_ceiling_waits_and_one_lot_arms_have_one_step(ledger, follow):
    _full_day(ledger, TUE, [49.0] * 12)
    for i in range(12):
        _tick(ledger, TUE, f"{8 + i:02d}:15", 49.0, symbol="SOXL")
    tight = {**follow, "live": {**FOLLOW_LIVE, "max_open_dollars": 300}}
    rows = {a["arm"]: a for a in day.paper_day(tight, ledger, TUE)["arms"]}
    assert [s["waits"] for s in rows["live-shadow"]["steps"]["SOXL"]] == [None, "dollar_ceiling"]
    assert len(rows["once"]["steps"]["TQQQ"]) == 1 and rows["once"]["limits"]["dollars"] is None
    _lot(ledger, "once:TQQQ:x:1", "once", qty=21, level=46.5, buy=46.5, bought=TUE)
    rows = {a["arm"]: a for a in day.paper_day(tight, ledger, TUE)["arms"]}
    assert rows["once"]["steps"]["TQQQ"] == []
    assert [s["price"] for s in rows["chain"]["steps"]["TQQQ"]] == [46.5, rules.floor_cent(46.5 * 0.93)]


def test_lives_steps_rest_together_until_what_is_held_leaves_no_room(follow):
    def steps(lots, symbol="SOXL", **over):
        wide = {"max_open_lots": 3, "max_open_lots_total": 9, "max_open_lots_per_group": 9}
        cfg = {**follow, "live": {**FOLLOW_LIVE, **wide, "lot_dollars": 300, "max_open_dollars": 600, **over}}
        p = day._live_params(cfg)
        refs = {"SOXL": 50.0, "TQQQ": 50.0}
        return [s["waits"] for s in day._steps(day.live_on(p, symbol), lots, symbol, TUE, refs, ahead=3)]

    lot = {
        "symbol": "SOXL", "status": "open", "buy_session": MON, "sell_session": None, "buy_price": 50.0,
        "quantity": 6, "buy_time": f"{MON}T10:00:00-05:00", "position_id": f"session:SOXL:{MON}:1",
    }  # fmt: skip
    assert steps([]) == [None, None, None]  # 900 may rest under a 600 ceiling
    assert steps([lot]) == [None, None, "name_cap_full"]
    assert steps([lot, {**lot, "quantity": 1}]) == ["over_cap", "name_cap_full", "name_cap_full"]
    assert steps([], ladders={"SOXL": {"enabled": False}}) == ["ladder_off"] * 3
    # The account's next lot is TQQQ's 300, not SOXL's own 200: with 350 open it fits under 650, not 600.
    small = {"symbols": ["SOXL", "TQQQ"], "ladders": {"SOXL": {"lot_dollars": 200}}}
    one = {**lot, "quantity": 7}
    assert steps([one], **small, max_open_dollars=650)[0] is None
    assert steps([one], **small)[0] == "over_cap"


def test_live_steps_price_from_its_latched_close_and_say_what_rests(live, ledger, follow):
    for i in range(12):
        _tick(ledger, TUE, f"{8 + i:02d}:15", 49.0, symbol="SOXL")
    live_db.save_reference_latch(live, "SOXL", TUE, 60.0, f"{TUE}T08:15:00-05:00")
    live.execute(
        "INSERT INTO ladder_orders (client_id, side, symbol, shares, limit_price, state, final, "
        "placed_session) VALUES ('ldr.b.SOXL.1', 'buy', 'SOXL', 4, 55.8, 'live', 0, ?)",
        (TUE,),
    )
    # the shape of a real day: a third buy refused all session while no lot is held
    _journal(live, TUE, "blocked", "name_cap_full")
    live.commit()
    out = day.live_day(follow, live, ledger, TUE)
    assert out["steps"]["SOXL"] == [
        {"price": 55.8, "shares": 4, "waits": None, "resting": True},
        {"price": 51.89, "shares": 4, "waits": None, "resting": False},
    ]
    assert out["limits"] == {"lots": 2, "dollars": 600.0}
    assert out["book"]["total"] == 0.0 and out["book"]["open"] == 0
    broken = {**follow, "live": {**FOLLOW_LIVE, "arm": "gone"}}
    none = day.live_day(broken, live, ledger, TUE)
    assert none["steps"] == {} and none["limits"] is None and none["next_session"] is None


def test_the_live_book_counts_lots_sold_before_the_session(live, ledger, cfg):
    _journal(live, WED, "blocked", "name_cap_full")
    _full_day(ledger, WED, [47.0] * 12)
    _lot(live, "session:TQQQ:a", "session", qty=21, level=46.5, buy=46.5, bought=MON, sold=MON, sell=48.36)
    _lot(live, "session:TQQQ:b", "session", qty=20, level=46.0, buy=46.0, bought=WED)
    out = day.live_day(cfg, live, ledger, WED)
    assert out["book"]["sold"] == 1 and out["net"]["sold"] == 0
    assert out["book"]["mark"] == 20.0 and out["net"]["bought_value"] == -920.0


def test_live_and_its_twin_are_the_same_by_fund_and_shares_and_say_when_prices_differ(live, ledger, cfg):
    _journal(live, TUE, "blocked", "name_cap_full")
    _lot(live, "session:TQQQ:1", "session", qty=21, level=46.5, buy=46.5, bought=TUE)
    _lot(ledger, "session:TQQQ:1", "session", qty=21, level=46.5, buy=46.5, bought=TUE)
    same = lambda: day.live_day(cfg, live, ledger, TUE)["paper_twin"]["same"]  # noqa: E731
    assert same() == {"lots": True, "prices": True}
    ledger.execute("UPDATE ladder_positions SET buy_price = 46.4")
    ledger.commit()
    assert same() == {"lots": True, "prices": False}
    _lot(ledger, "session:TQQQ:2", "session", qty=22, level=43.2, buy=43.2, bought=TUE)
    assert same() == {"lots": False, "prices": False}


def test_only_a_one_lot_arm_that_bought_says_its_session_is_done(ledger, cfg):
    _full_day(ledger, "2026-11-30", [47.0] * 5)
    by = {a["arm"]: a for a in day.paper_day(cfg, ledger, "2026-11-30")["arms"]}
    assert not any(a["once_done"] for a in by.values())
    _lot(ledger, "o1", "once", qty=20, level=46.5, buy=46.5, bought="2026-11-30")
    _lot(ledger, "s1", "session", qty=20, level=46.5, buy=46.5, bought="2026-11-30")
    by = {a["arm"]: a for a in day.paper_day(cfg, ledger, "2026-11-30")["arms"]}
    assert by["once"]["once_done"] is True and by["once"]["steps"]["TQQQ"] == []
    assert by["session"]["bought"] == 1 and by["session"]["once_done"] is False


def test_no_step_buys_on_a_half_day(ledger, cfg):
    _full_day(ledger, "2026-11-27", [47.0] * 5)
    (row,) = [a for a in day.paper_day(cfg, ledger, "2026-11-27")["arms"] if a["arm"] == "session"]
    assert [s["waits"] for s in row["steps"]["TQQQ"]] == ["half_day_no_entries"] * 2


def test_a_standing_arm_covers_every_session_until_it_is_ended():
    def arm(at, given, **over):
        return {"at": f"{at}:00-05:00", "event": "arm", "armed_for": given, "actor": "x", **over}

    def end(at, given, why=None):
        return {"at": f"{at}:00-05:00", "event": "disarm", "record_date": given, "actor": "y", "reason": why}

    events = [
        arm("2026-11-16T09:00", "2026-11-16"),
        end("2026-11-16T20:00", "2026-11-16", "past_disarm_at"),
        arm("2026-11-17T12:30", "2026-11-17", persists=True),
        end("2026-11-19T18:40", "2026-11-17"),
        arm("2026-11-19T18:41", "2026-11-19", persists=True),
        end("2026-11-22T10:15", "2026-11-19"),
    ]

    def read(d):
        a = day._armed(events, d)
        return a["armed_on"], a["armed_at"], a["disarmed_on"], a["disarmed_at"]

    assert read("2026-11-13") == (None, None, None, None)
    # An arm for one day covers that day alone.
    assert read("2026-11-16") == ("2026-11-16", "09:00", "2026-11-16", "20:00")
    assert read("2026-11-18") == ("2026-11-17", "12:30", "2026-11-19", "18:40")
    # Ended and given again the same evening: it still stood when that session closed.
    assert read("2026-11-19") == ("2026-11-17", "12:30", "2026-11-22", "10:15")
    assert read("2026-11-20") == ("2026-11-19", "18:41", "2026-11-22", "10:15")
    assert read("2026-11-23") == (None, None, None, None)
    # One nobody has ended covers every later session.
    assert day._armed(events[:-1], "2026-11-25")["disarmed_at"] is None
    assert day._armed(events[:-1], "2026-11-25")["armed_on"] == "2026-11-19"
    # One given for a single day never covers the next, even with no end on record.
    assert day._armed(events[:1], "2026-11-17")["armed_at"] is None


def test_the_paper_day_says_whether_today_is_a_session(ledger, cfg, monkeypatch):
    _full_day(ledger, TUE, [47.0] * 5)
    monkeypatch.setattr(day._et, "today_iso", lambda: "2026-11-26")
    assert day.paper_day(cfg, ledger, TUE)["today"] == {"date": "2026-11-26", "session": False}
    monkeypatch.setattr(day._et, "today_iso", lambda: "2026-11-27")
    assert day.paper_day(cfg, ledger, TUE)["today"] == {"date": "2026-11-27", "session": True}


def test_an_arm_has_steps_and_room_on_its_own_funds_only(ledger, cfg):
    cfg = {**cfg, "names": {"TQQQ": {}, "SOXL": {}}}
    cfg["arms"] = {**cfg["arms"], "once": {"entry": "once", "target": "fixed", "symbols": ["SOXL"]}}
    for s in ("TQQQ", "SOXL"):
        _tick(ledger, TUE, "10:00", 79.0, symbol=s)
    out = day.paper_day(cfg, ledger, TUE)
    a = {x["arm"]: x for x in out["arms"]}
    assert set(a["once"]["steps"]) == {"SOXL"} and set(a["decay"]["steps"]) == {"TQQQ", "SOXL"}
    assert (a["once"]["limits"]["lots"], a["decay"]["limits"]["lots"]) == (3, 6)
    assert all("once" not in r["arms"] for r in out["next_buys"]["TQQQ"])
    _lot(ledger, "once:TQQQ:x:1", "once", qty=10, level=80.0, buy=80.0, bought=MON, target=90.0)
    a = {x["arm"]: x for x in day.paper_day(cfg, ledger, TUE)["arms"]}
    assert a["once"]["limits"]["lots"] == 4  # the lot on a fund it no longer buys is over its three


def test_a_past_days_falling_target_starts_at_the_arms_own_gain(ledger, cfg):
    cfg = {**cfg, "arms": {**cfg["arms"], "decay": {"entry": "once", "target": "decay", "gain": 0.02}}}
    _lot(ledger, "decay:TQQQ:x:1", "decay", qty=10, level=80.0, buy=80.0, bought=MON, target=81.6)
    ledger.execute("UPDATE ladder_positions SET target_rule = 'decay'")
    _tick(ledger, TUE, "10:00", 79.0)
    (row,) = next(a for a in day.paper_day(cfg, ledger, TUE)["arms"] if a["arm"] == "decay")["open_lots"]
    assert row["target"] == 81.6
    # Its level for the one fund comes first, a fund since switched off included.
    cfg["arms"]["decay"]["levels"] = {"TQQQ": {"gain": 0.03}}
    cfg["names"] = {"TQQQ": {"enabled": False}}
    (row,) = next(a for a in day.paper_day(cfg, ledger, TUE)["arms"] if a["arm"] == "decay")["open_lots"]
    assert row["target"] == 82.4
