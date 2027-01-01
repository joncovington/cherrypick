"""held.paper_held / held.live_held: every open lot now, its room and its sums, read only."""

import json

import pytest

from cherrypick.ladder import analytics, cli, held, live_db, rules

TODAY = "2026-11-25"
LIVE = {
    "arm": "session",
    "symbols": ["SOXL"],
    "lot_dollars": 200,
    "max_open_lots": 3,
    "max_open_lots_total": 3,
    "max_open_lots_per_group": 3,
    "correlated_groups": {"nasdaq-semis": ["TQQQ", "SOXL"]},
    "max_open_dollars": 500,
    "drawdown_breaker_frac": 0.1,
    "hospital_alert_days": 18,
    "session_start": "08:15",
    "disarm_at": "20:00",
}


@pytest.fixture(autouse=True)
def today(monkeypatch):
    monkeypatch.setattr(held._et, "today_iso", lambda: TODAY)


@pytest.fixture
def cfg(config):
    arms = {**config["arms"], "live-shadow": {"follows_live": True}}
    return {**config, "names": {"TQQQ": {}, "SOXL": {"max_open_lots": 2}}, "arms": arms, "live": LIVE}


@pytest.fixture
def live(tmp_path):
    return live_db.connect(str(tmp_path / "live_trades.db"))


def _lot(conn, pid, arm, symbol, qty, price, bought, *, rule="fixed", bid=None, low=None, target=None):
    conn.execute(
        "INSERT INTO ladder_positions (position_id, arm, symbol, entry_rule, target_rule, quantity, "
        "buy_level, buy_price, buy_session, buy_time, status, target_price, entry_value) "
        "VALUES (?, ?, ?, 'session', ?, ?, ?, ?, ?, ?, 'open', ?, ?)",
        (
            pid,
            arm,
            symbol,
            rule,
            qty,
            price,
            price,
            bought,
            f"{bought}T10:00:00-05:00",
            target if target is not None else rules.ceil_cent(price * 1.04),
            round(-qty * price, 2),
        ),
    )
    if bid is not None:
        conn.execute(
            "UPDATE ladder_positions SET last_bid = ?, last_mark_time = ?, low_bid = ?, low_bid_time = ? "
            "WHERE position_id = ?",
            (bid, f"{TODAY}T14:40:00-05:00", low or bid, "2026-11-24T11:05:00-05:00", pid),
        )
    conn.commit()


def _tick(conn, d, hhmm, bid, symbol="SOXL"):
    conn.execute(
        "INSERT INTO ladder_snapshots (ts, trade_date, symbol, kind, status, bid, ask) "
        "VALUES (?, ?, ?, 'tick', 'ok', ?, ?)",
        (f"{d}T{hhmm}:00-05:00", d, symbol, bid, bid + 0.02),
    )
    conn.commit()


def _order(conn, cid, side, shares, limit, *, lot=None, final=0):
    conn.execute(
        "INSERT INTO ladder_orders (client_id, side, symbol, lot_id, shares, limit_price, time_in_force, "
        "state, final, placed_session) VALUES (?, ?, 'SOXL', ?, ?, ?, 'GTC', 'live', ?, ?)",
        (cid, side, lot, shares, limit, final, TODAY),
    )
    conn.commit()


def _arm(out, name):
    return next(a for a in out["arms"] if a["arm"] == name)


def test_an_arms_rows_add_up_to_its_book_and_agree_with_summary(ledger, cfg):
    _lot(ledger, "a", "session", "TQQQ", 10, 80.0, "2026-11-02", bid=75.0, low=71.0)
    _lot(ledger, "b", "session", "SOXL", 20, 40.0, TODAY, bid=41.0)
    a = _arm(held.paper_held(cfg, ledger), "session")
    book = a["book"]
    rows = [r for f in a["funds"] for r in f["lots"]]
    assert (book["cost"], book["worth"], book["mark"]) == (-1600.0, 1570.0, -30.0)
    for key in ("cost", "worth", "mark", "fees"):
        assert book[key] == round(sum(r[key] for r in rows), 2) == round(sum(f[key] for f in a["funds"]), 2)
    assert book["mark"] == analytics.summary(ledger)["arms"]["session"]["unrealised_at_bid"]
    # The net is what a sale at the bid books, fees of both fills in it.
    sale = [rules.money(10, 80.0, 75.0), rules.money(20, 40.0, 41.0)]
    assert book["net"] == round(sum(s["net_pnl"] for s in sale), 2) < book["mark"]
    assert (book["oldest_days"], book["over_18"], book["in_loss"]) == (23, 1, 1)
    assert book["nearest_pct"] == round((41.6 / 41.0 - 1) * 100, 2)
    tqqq = next(f for f in a["funds"] if f["symbol"] == "TQQQ")
    assert (tqqq["bid"], tqqq["bid_time"]) == (75.0, "14:40")
    assert tqqq["lots"][0]["low"] == {"price": 71.0, "date": "2026-11-24", "time": "11:05"}


def test_a_lot_is_old_only_past_eighteen_days(ledger, cfg):
    _lot(ledger, "a", "session", "TQQQ", 10, 80.0, "2026-11-07", bid=75.0)
    _lot(ledger, "b", "session", "TQQQ", 10, 79.0, "2026-11-06", bid=75.0)
    (f,) = _arm(held.paper_held(cfg, ledger), "session")["funds"]
    # Highest price paid first.
    assert [(r["price"], r["days"], r["old"]) for r in f["lots"]] == [(80.0, 18, False), (79.0, 19, True)]


def test_a_lot_with_no_bid_is_left_out_and_counted_never_a_loss(ledger, cfg):
    _lot(ledger, "a", "session", "TQQQ", 10, 80.0, TODAY, bid=75.0)
    _lot(ledger, "b", "session", "SOXL", 20, 40.0, TODAY)
    book = _arm(held.paper_held(cfg, ledger), "session")["book"]
    assert (book["open"], book["mark"], book["cost"]) == (2, -50.0, -800.0)
    assert (book["unmarked"], book["unmarked_cost"], book["in_loss"]) == (1, -800.0, 1)
    _lot(ledger, "c", "once", "SOXL", 20, 40.0, TODAY)
    none = _arm(held.paper_held(cfg, ledger), "once")
    assert none["book"]["mark"] is None and none["book"]["net"] is None and none["book"]["worth"] is None
    row = none["funds"][0]["lots"][0]
    assert row["mark"] is None and row["to_go_pct"] is None and row["low"] is None


def test_an_overnight_bid_marks_the_lot_and_can_be_its_lowest(ledger, cfg):
    _lot(ledger, "a", "session", "TQQQ", 10, 80.0, TODAY, bid=75.0, low=74.0)
    quotes = {"TQQQ": {"bid": 73.5, "at": f"{TODAY}T21:30:00-05:00"}}
    (f,) = _arm(held.paper_held(cfg, ledger, quotes=quotes, in_session=False), "session")["funds"]
    assert (f["bid"], f["source"], f["bid_time"]) == (73.5, "overnight", "21:30")
    assert f["lots"][0]["low"] == {"price": 73.5, "date": TODAY, "time": "21:30"}
    assert f["lots"][0]["mark"] == -65.0


def test_a_falling_target_names_the_next_price_and_the_day_it_starts(ledger, cfg):
    _lot(ledger, "a", "decay", "TQQQ", 10, 80.0, "2026-11-20", rule="decay", bid=75.0)
    _lot(ledger, "b", "decay", "TQQQ", 10, 70.0, "2026-10-01", rule="decay", bid=75.0)
    _lot(ledger, "c", "decay", "TQQQ", 10, 60.0, "2026-06-01", rule="decay", bid=75.0)
    _lot(ledger, "d", "session", "TQQQ", 10, 60.0, "2026-11-20", bid=75.0)
    out = held.paper_held(cfg, ledger)
    rows = {r["position_id"]: r for a in out["arms"] for f in a["funds"] for r in f["lots"]}
    assert (rows["a"]["stage"], rows["b"]["stage"], rows["c"]["stage"]) == ("gain", "breakeven", "floor")
    assert rows["a"]["next_target"] == {"price": rules.breakeven(80.0, 10), "from": "2026-12-21"}
    assert rows["b"]["next_target"] == {"price": 66.5, "from": "2027-01-30"}
    # The date named is the first day the rule asks that price.
    for pid, bought in (("a", "2026-11-20"), ("b", "2026-10-01")):
        nxt = rows[pid]["next_target"]
        age = rules.age_days(held.date.fromisoformat(bought), held.date.fromisoformat(nxt["from"]))
        at = [rules.target("decay", cost=rows[pid]["price"], shares=10, age=x) for x in (age - 1, age)]
        assert at[0] > at[1] == nxt["price"]
    assert rows["c"]["next_target"] is None and rows["d"]["next_target"] is None


def test_room_is_the_tightest_limit(ledger, cfg):
    for i in range(3):
        _lot(ledger, f"t{i}", "session", "TQQQ", 10, 80.0, TODAY, bid=75.0)
    out = held.paper_held(cfg, ledger)
    room = _arm(out, "session")["room"]
    # The fund's own cap of 2 on SOXL: five places in all, three taken, two left though TQQQ is full.
    assert (room["lots"], room["more"], room["dollars"]) == (5, 2, None)
    assert [(f["symbol"], f["taken"], f["lots"]) for f in room["per_fund"]] == [
        ("TQQQ", 3, 3),
        ("SOXL", 0, 2),
    ]
    twin = _arm(out, "live-shadow")["room"]
    assert out["twin_arm"] == "live-shadow"
    assert [f["symbol"] for f in twin["per_fund"]] == ["SOXL"] and twin["dollars"] == 500
    # The dollar ceiling allows two $200 lots, whatever the lot cap says.
    assert twin["more"] == 2 and twin["binds"] is None


def _live_cfg(cfg, **over):
    return {**cfg, "live": {**LIVE, "max_open_dollars": 5000, **over}}


def test_room_holds_to_a_groups_cap_and_counts_a_fund_no_longer_bought(live, ledger, cfg):
    both = _live_cfg(cfg, symbols=["TQQQ", "SOXL"], max_open_lots_total=6, max_open_lots_per_group=4)
    for i in range(3):
        _lot(live, f"t{i}", "session", "TQQQ", 2, 80.0, TODAY)
    # Two funds of three places each, but one group of four: one more, not three.
    assert held.live_held(both, live, ledger)["room"]["more"] == 1
    # TQQQ off the list and in no group: its lots still count, and SOXL keeps its own three places.
    one = _live_cfg(cfg, symbols=["SOXL"], max_open_lots_total=6, correlated_groups={"semis": ["SOXL"]})
    room = held.live_held(one, live, ledger)["room"]
    assert (room["open"], room["lots"], room["more"]) == (3, 6, 3)


def test_the_dollar_ceiling_is_named_when_it_is_what_leaves_no_room(live, ledger, cfg):
    _lot(live, "a", "session", "SOXL", 10, 40.0, TODAY)
    room = held.live_held(_live_cfg(cfg, max_open_dollars=500), live, ledger)["room"]
    assert (room["more"], room["binds"], room["open"], room["lots"]) == (0, "dollars", 1, 3)


def test_live_room_is_gone_once_the_largest_lot_does_not_fit(live, ledger, cfg):
    _lot(live, "a", "session", "TQQQ", 10, 95.0, TODAY)
    own = {"SOXL": {"lot_dollars": 300, "max_open_lots": 1}}
    both = {
        "symbols": ["TQQQ", "SOXL"],
        "max_open_lots_total": 9,
        "correlated_groups": {},
        "lot_dollars": 150,
    }
    room = held.live_held(_live_cfg(cfg, **both, max_open_dollars=1200, ladders=own), live, ledger)["room"]
    assert (room["more"], room["binds"]) == (0, "dollars")
    assert [(f["symbol"], f["lots"], f["lot_dollars"]) for f in room["per_fund"]] == [
        ("TQQQ", 3, 150.0),
        ("SOXL", 1, 300.0),
    ]
    room = held.live_held(_live_cfg(cfg, **both, max_open_dollars=1300, ladders=own), live, ledger)["room"]
    assert room["more"] == 2 and room["binds"] is None  # 350 left is two lots of 150


def test_limits_count_the_lots_the_live_planner_counts(live, ledger, cfg):
    from cherrypick.ladder.live_tick import REVIEW_MARK

    _lot(live, "mine", "session", "SOXL", 5, 40.0, TODAY)
    _lot(live, "look", "session", "SOXL", 5, 40.0, TODAY)
    _lot(live, "old", "chain", "SOXL", 5, 40.0, TODAY)
    live.execute("UPDATE ladder_positions SET exit_reason = ? WHERE position_id = 'look'", (REVIEW_MARK,))
    live.commit()
    _tick(ledger, TODAY, "14:40", 38.0)
    out = held.live_held(cfg, live, ledger)
    apart = {r["position_id"]: r["apart"] for r in out["funds"][0]["lots"]}
    assert apart == {"mine": None, "look": "review", "old": "other_arm"}
    assert (out["book"]["open"], out["room"]["open"], out["room"]["more"]) == (3, 1, 1)
    assert out["loss"]["down"] == 10.0


def test_a_live_falling_target_is_the_one_asked_today(live, ledger, cfg):
    _lot(live, "a", "session", "SOXL", 5, 40.0, "2026-10-20", rule="decay", target=41.6)
    row = held.live_held(cfg, live, ledger)["funds"][0]["lots"][0]
    assert (row["stage"], row["target"]) == ("breakeven", rules.breakeven(40.0, 5))


def test_a_live_lots_low_starts_again_at_its_split(live, ledger, cfg):
    _lot(live, "a", "session", "SOXL", 5, 40.0, "2026-11-20")
    _tick(ledger, "2026-11-20", "11:00", 4.1)
    _tick(ledger, TODAY, "11:00", 39.0)
    cols = [r[1] for r in live.execute("PRAGMA table_info(ladder_lot_splits)")]
    given = {"position_id": "a", "ex_date": "2026-11-24"}
    live.execute(
        f"INSERT INTO ladder_lot_splits ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
        [given.get(c, 1) for c in cols],
    )
    live.commit()
    assert held.live_held(cfg, live, ledger)["funds"][0]["lots"][0]["low"]["price"] == 39.0


def test_an_arm_switched_off_still_shows_what_it_holds_and_has_no_room(ledger, cfg):
    _lot(ledger, "a", "gone", "TQQQ", 10, 80.0, TODAY, bid=75.0)
    a = _arm(held.paper_held(cfg, ledger), "gone")
    assert (a["enabled"], a["room"], a["entry"], a["book"]["mark"]) == (False, None, "session", -50.0)


def test_live_reads_its_sells_its_resting_buys_and_papers_lowest_bid(live, ledger, cfg):
    _lot(live, "L1", "session", "SOXL", 4, 40.0, "2026-11-24")
    _lot(live, "L2", "session", "SOXL", 5, 36.0, TODAY)
    for d, t, b in [("2026-11-24", "09:30", 30.0), ("2026-11-24", "11:00", 34.0), (TODAY, "14:40", 35.0)]:
        _tick(ledger, d, t, b)
    _order(live, "s1", "sell", 4, 41.6, lot="L1")
    _order(live, "s0", "sell", 5, 37.44, lot="L2", final=1)
    _order(live, "b1", "buy", 5, 33.48)
    out = held.live_held(cfg, live, ledger)
    rows = {r["position_id"]: r for f in out["funds"] for r in f["lots"]}
    assert rows["L1"]["sell"] == {"limit": 41.6, "tif": "GTC"}
    # An order that has ended is not a sell at the broker.
    assert rows["L2"]["sell"] is None
    # The 30.00 bid came before the lot was bought.
    assert rows["L1"]["low"] == {"price": 34.0, "date": "2026-11-24", "time": "11:00"}
    assert rows["L2"]["low"]["price"] == 35.0
    assert out["book"]["mark"] == -25.0
    room = out["room"]
    assert (room["used_dollars"], room["resting_buys"], room["resting_dollars"]) == (340.0, 1, 167.4)
    assert (room["open"], room["taken"], room["binds"]) == (2, 3, "dollars")
    assert (room["lots"], room["more"], room["per_fund"][0]["taken"]) == (3, 0, 3)
    assert out["loss"] == {"limit": 50.0, "down": 25.0, "past": False}


def test_a_part_filled_buy_counts_whole_until_it_is_a_lot(live, ledger, cfg):
    _order(live, "b1", "buy", 5, 33.48)
    whole = held.live_held(cfg, live, ledger)["room"]
    live_db.save_order(live, {"client_id": "b1", "filled_shares": 3})
    assert live_db.open_orders(live)[0]["filled_shares"] == 3
    assert held.live_held(cfg, live, ledger)["room"] == whole and whole["resting_dollars"] == 167.4


def test_lives_loss_limit_stops_buys_and_a_missing_bid_is_not_known(live, ledger, cfg):
    _lot(live, "L1", "session", "SOXL", 5, 40.0, TODAY)
    out = held.live_held(cfg, live, ledger)
    assert out["loss"] == {"limit": 50.0, "down": None, "past": None}
    _tick(ledger, TODAY, "14:40", 30.0)
    assert held.live_held(cfg, live, ledger)["loss"] == {"limit": 50.0, "down": 50.0, "past": True}
    broken = {**cfg, "live": {**LIVE, "arm": "nope"}}
    none = held.live_held(broken, live, ledger)
    assert none["room"] is None and none["loss"] is None and none["book"]["open"] == 1
    assert held.live_held(cfg, live, None)["book"]["mark"] is None


def test_the_cli_prints_both_reads_and_says_when_live_never_ran(ledger, tmp_path, capsys):
    path = tmp_path / "ladder.json"
    path.write_text("{}", encoding="utf-8")
    base = ["--config", str(path), "--db", str(tmp_path / "paper_trades.db"), "held"]
    cli.main(base)
    assert json.loads(capsys.readouterr().out)["mode"] == "paper"
    cli.main([*base, "--live", "--live-db", str(tmp_path / "none.db")])
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False and "has not ticked" in out["error"]
    live_db.connect(str(tmp_path / "live.db")).close()
    cli.main([*base, "--live", "--live-db", str(tmp_path / "live.db")])
    assert json.loads(capsys.readouterr().out)["mode"] == "live"
