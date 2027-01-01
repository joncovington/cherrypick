"""arms: each arm's rule with its levels, what it waits for and has made, and live beside its twin."""

import json
from datetime import datetime

import pytest
from cherrypick.core import clock
from test_day import _tick
from test_held import LIVE, _arm, _lot, _order
from test_sold import _sell

from cherrypick.ladder import arms, cli, day, held, live_db, paper_loop, rules, sold

TODAY = "2026-11-25"
BEFORE = "2026-11-24"


@pytest.fixture
def now(monkeypatch):
    """Set the moment the read runs at; 2:40 PM of the session unless a test moves it."""

    def at(hhmm: str, on: str = TODAY):
        when = datetime.fromisoformat(f"{on}T{hhmm}:00").replace(tzinfo=clock.ET)
        monkeypatch.setattr(clock, "now_et", lambda: when)
        monkeypatch.setattr(clock, "today_iso", lambda: on)

    at("14:40")
    return at


@pytest.fixture
def cfg(config, tmp_path):
    more = {
        "live-shadow": {"follows_live": True},
        "close-reset": {"entry": "close_reset", "target": "fixed"},
    }
    return {
        **config,
        "names": {"TQQQ": {}, "SOXL": {"max_open_lots": 2}},
        "arms": {**config["arms"], **more},
        "live": LIVE,
        "stream_cache": str(tmp_path / "none.db"),
    }


@pytest.fixture
def live(tmp_path):
    return live_db.connect(str(tmp_path / "live_trades.db"))


@pytest.fixture(autouse=True)
def no_cache(monkeypatch, now):
    """No posted close but the ones a test latches or ticks."""
    monkeypatch.setattr(day.provider, "reference_close", lambda *a: None)
    monkeypatch.setattr(paper_loop.provider, "day_close", lambda *a: None)


def _prices(levels):
    return [(s["price"], s["reached"], s["bought_date"] is not None, s["waits"]) for s in levels["steps"]]


def _levels(ledger, cfg, arm, fund="SOXL"):
    return _arm(arms.paper_arms(cfg, ledger), arm)["levels"][fund]


def test_a_session_arms_ladder_runs_from_the_close_to_its_cap(ledger, cfg):
    _tick(ledger, TODAY, "10:00", 37.1, symbol="SOXL", ref=40.0)
    _tick(ledger, TODAY, "14:40", 37.65, symbol="SOXL", ref=40.0)
    _lot(ledger, f"session:SOXL:{TODAY}:1", "session", "SOXL", 26, 37.2, TODAY)
    got = _levels(ledger, cfg, "session")
    assert (got["start"], got["from_last_lot"]) == (40.0, False)
    # SOXL holds two lots at most here; the bought one, then the one still to come.
    assert _prices(got) == [(37.2, True, True, None), (34.59, False, False, None)]
    assert got["steps"][0]["bought_time"] == "10:00"
    # The one still to come is the today tab's own next buy.
    todays = _arm(day.paper_day(cfg, ledger, TODAY), "session")["steps"]["SOXL"][0]
    assert (todays["price"], todays["waits"]) == (34.59, None)


def test_an_arms_lots_are_the_open_lots_tabs_own(ledger, cfg):
    _tick(ledger, TODAY, "14:40", 38.0, symbol="SOXL", ref=40.0)
    _lot(ledger, f"session:SOXL:{BEFORE}:1", "session", "SOXL", 20, 39.0, BEFORE, bid=38.0)
    got = _arm(arms.paper_arms(cfg, ledger), "session")
    funds = _arm(held.paper_held(cfg, ledger), "session")["funds"]
    assert got["lots"] == [r for f in funds for r in f["lots"]] and len(got["lots"]) == 1
    assert got["next_sale"]["to_go_pct"] == got["lots"][0]["to_go_pct"]
    assert _arm(arms.paper_arms(cfg, ledger), "once")["lots"] == []


def test_a_reached_level_with_no_room_is_reached_and_waits(ledger, cfg):
    _tick(ledger, TODAY, "10:00", 36.0, symbol="SOXL", ref=40.0)
    for i in (1, 2):
        _lot(ledger, f"session:SOXL:{BEFORE}:{i}", "session", "SOXL", 20, 45.0, BEFORE)
    first = _prices(_levels(ledger, cfg, "session"))[0]
    assert first == (37.2, True, False, "name_cap_full")


def test_reached_is_judged_on_the_ask_at_the_level_and_not_above_it(ledger, cfg):
    _tick(ledger, TODAY, "10:00", 37.19, symbol="SOXL", ref=40.0)  # ask 37.21
    assert _levels(ledger, cfg, "session")["steps"][0]["reached"] is False
    _tick(ledger, TODAY, "10:01", 37.18, symbol="SOXL", ref=40.0)  # ask 37.20
    assert _levels(ledger, cfg, "session")["steps"][0]["reached"] is True


def test_one_lot_a_session_has_one_level_and_no_next_buy_once_bought(ledger, cfg):
    _tick(ledger, TODAY, "10:00", 37.1, symbol="SOXL", ref=40.0)
    before = _arm(arms.paper_arms(cfg, ledger), "once")
    assert len(before["levels"]["SOXL"]["steps"]) == 1 and before["next_buys"]["SOXL"]["price"] == 37.2
    _lot(ledger, f"once:SOXL:{TODAY}:1", "once", "SOXL", 26, 37.2, TODAY)
    after = _arm(arms.paper_arms(cfg, ledger), "once")
    assert _prices(after["levels"]["SOXL"]) == [(37.2, True, True, None)]
    assert after["next_buys"]["SOXL"] is None


def test_from_the_last_lot_starts_at_that_lot_and_reads_the_low_since_it(ledger, cfg):
    _tick(ledger, TODAY, "09:35", 36.0, symbol="SOXL", ref=40.0)  # before the buy at 10:00
    _tick(ledger, TODAY, "14:40", 39.0, symbol="SOXL", ref=40.0)
    assert _levels(ledger, cfg, "chain")["start"] == 40.0  # with no lot, the close
    _lot(ledger, f"chain:SOXL:{TODAY}:1", "chain", "SOXL", 25, 39.0, TODAY)
    got = _levels(ledger, cfg, "chain")
    assert (got["start"], got["from_last_lot"]) == (39.0, True)
    assert _prices(got) == [(36.27, False, False, None)]


def test_every_close_reads_the_low_since_its_own_close(ledger, cfg):
    ledger.execute(
        "INSERT INTO ladder_close_latches (symbol, session, close, latched_at) VALUES ('SOXL', ?, 40.0, ?)",
        (BEFORE, f"{BEFORE}T16:00:10-05:00"),
    )
    _tick(ledger, BEFORE, "15:00", 30.0, symbol="SOXL")  # under the old levels, before the close
    _tick(ledger, TODAY, "10:00", 39.0, symbol="SOXL", ref=40.0)
    assert [s["reached"] for s in _levels(ledger, cfg, "close-reset")["steps"]] == [False, False]
    _tick(ledger, BEFORE, "18:00", 37.0, symbol="SOXL")  # that evening
    assert [s["reached"] for s in _levels(ledger, cfg, "close-reset")["steps"]] == [True, False]


def test_the_levels_are_the_next_sessions_only_once_this_one_is_over(ledger, cfg, now, monkeypatch):
    monkeypatch.setattr(day.provider, "reference_close", lambda *a: 50.0)
    _tick(ledger, TODAY, "10:00", 37.0, symbol="SOXL", ref=40.0)
    now("19:59")
    got = arms.paper_arms(cfg, ledger)
    assert got["session"]["date"] == TODAY and _arm(got, "session")["levels"]["SOXL"]["start"] == 40.0
    now("20:00")
    got = arms.paper_arms(cfg, ledger)
    # 2026-11-26 is Thanksgiving and the day after it closes early.
    assert got["session"] == {"date": "2026-11-27", "half_day": True}
    level = _arm(got, "session")["levels"]["SOXL"]
    assert level["start"] == 50.0 and level["steps"][0]["reached"] is False
    assert level["steps"][0]["waits"] == paper_loop.HALF_DAY_REASON


def _stopped(live):
    """Live last ran on BEFORE."""
    live.execute(
        "INSERT INTO ladder_decisions (trade_date, arm, symbol, mode, reason, accepted, occurrences, "
        "first_ts, last_ts) VALUES (?, 'session', 'SOXL', 'blocked', 'not armed', 0, 1, ?, ?)",
        (BEFORE, f"{BEFORE}T10:00:00-05:00", f"{BEFORE}T10:00:00-05:00"),
    )


@pytest.mark.parametrize(
    ("on", "hhmm", "session"),
    [
        ("2026-12-02", "14:40", "2026-12-02"),
        ("2026-12-02", "20:00", "2026-12-03"),
        ("2026-12-05", "14:40", "2026-12-07"),  # a Saturday
    ],
)
def test_live_unarmed_for_days_still_shows_the_session_ahead(live, ledger, cfg, now, on, hhmm, session):
    _pair(live, ledger)
    _stopped(live)
    _tick(ledger, session, "09:35", 58.0, symbol="SOXL", ref=60.0)
    now(hhmm, on)
    got = arms.live_arms(cfg, live, ledger)
    assert got["session"]["date"] == session and got["levels"]["SOXL"]["start"] == 60.0
    # The older session's 37.67 ask is not this one's low.
    assert got["levels"]["SOXL"]["steps"][0]["reached"] is False


@pytest.mark.parametrize("on", ["2026-11-26", "2026-11-28"])  # Thanksgiving, then a Saturday
def test_a_day_with_no_session_shows_the_next_ones_levels(live, ledger, cfg, now, monkeypatch, on):
    _pair(live, ledger)
    _stopped(live)
    monkeypatch.setattr(day.provider, "reference_close", lambda *a: 50.0)
    now("14:40", on)
    ahead = {"2026-11-26": "2026-11-27", "2026-11-28": "2026-11-30"}[on]
    paper, own = arms.paper_arms(cfg, ledger), arms.live_arms(cfg, live, ledger)
    assert paper["session"]["date"] == own["session"]["date"] == ahead
    assert _arm(paper, "session")["levels"]["SOXL"]["start"] == own["levels"]["SOXL"]["start"] == 50.0


def test_a_late_read_keeps_today_until_its_close_posts(live, ledger, cfg, now):
    _pair(live, ledger)
    _stopped(live)
    _tick(ledger, "2026-12-02", "09:35", 58.0, symbol="SOXL", ref=60.0)
    now("20:00", "2026-12-02")
    got = arms.live_arms(cfg, live, ledger)
    assert got["session"]["date"] == "2026-12-02" and got["levels"]["SOXL"]["start"] == 60.0


def test_distances_are_from_one_bid_per_fund_an_overnight_one_included(ledger, cfg):
    _tick(ledger, TODAY, "14:40", 40.0, symbol="SOXL", ref=40.0)
    _lot(ledger, "a", "session", "SOXL", 20, 41.0, BEFORE, bid=40.0)
    a = _arm(arms.paper_arms(cfg, ledger), "session")
    assert a["next_buys"]["SOXL"]["below_pct"] == 7.0  # 37.20 under 40.00
    assert a["next_sale"] == {"symbol": "SOXL", "price": 42.64, "to_go_pct": 6.6}
    quotes = {"SOXL": {"bid": 41.0, "at": f"{TODAY}T21:30:00-05:00"}}
    out = arms.paper_arms(cfg, ledger, quotes=quotes, in_session=False)
    soxl = next(f for f in out["funds"] if f["symbol"] == "SOXL")
    assert soxl["bid"] == {"bid": 41.0, "date": TODAY, "time": "21:30", "source": "overnight"}
    b = _arm(out, "session")
    assert (b["next_buys"]["SOXL"]["below_pct"], b["next_sale"]["to_go_pct"]) == (9.27, 4.0)
    assert next(f for f in out["funds"] if f["symbol"] == "TQQQ")["bid"] is None


def test_each_arms_money_and_room_are_the_other_tabs_own(ledger, cfg):
    _tick(ledger, TODAY, "14:40", 37.65, symbol="SOXL", ref=40.0)
    for arm in ("session", "decay"):
        _lot(ledger, f"{arm}:1", arm, "SOXL", 20, 40.0, "2026-11-02")
        _sell(ledger, f"{arm}:1", 41.6, "2026-11-21")
        _lot(ledger, f"{arm}:2", arm, "SOXL", 20, 42.0, BEFORE, bid=37.65)
    out = arms.paper_arms(cfg, ledger)
    made, now_held = sold.paper_sold(cfg, ledger), held.paper_held(cfg, ledger)
    assert [a["arm"] for a in out["arms"]] == [a["arm"] for a in made["arms"]]
    for a in out["arms"]:
        assert {k: a[k] for k in ("sold", "open", "total")} == {
            k: _arm(made, a["arm"])[k] for k in ("sold", "open", "total")
        }
        assert a["room"] == _arm(now_held, a["arm"])["room"]
    s = _arm(out, "session")
    assert s["total"] == round(s["sold"]["net"] + s["open"]["mark"] + s["open"]["fees"], 2)


def test_an_arm_switched_off_keeps_its_money_and_has_no_rule_or_levels(ledger, cfg):
    _lot(ledger, "old:1", "old", "SOXL", 20, 40.0, BEFORE, bid=39.0)
    a = _arm(arms.paper_arms(cfg, ledger), "old")
    assert (a["enabled"], a["rule"], a["levels"], a["room"], a["held"]) == (
        False,
        None,
        {},
        None,
        {"SOXL": 1},
    )
    assert a["open"]["mark"] == -20.0


def test_a_rules_numbers_come_from_the_config_and_the_rules(ledger, cfg):
    cfg["arms"]["chain"] = {"entry": "chain", "target": "fixed", "drop": 0.1, "gain": 0.05}
    out = arms.paper_arms(cfg, ledger)
    assert _arm(out, "chain")["rule"] == {
        "entry": "chain",
        "drop": 0.1,
        "target": {"rule": "fixed", "gain": 0.05, "hold_days": None, "breakeven_days": None, "floor": None},
        "levels": {},
        "symbols": None,
    }
    falling = _arm(out, "decay")["rule"]["target"]
    assert (falling["hold_days"], falling["breakeven_days"], falling["floor"]) == (
        rules.DECAY_HOLD_DAYS,
        rules.DECAY_BREAKEVEN_DAYS,
        rules.DECAY_FLOOR,
    )


def _pair(live, ledger):
    """Live from 11-18; its twin from 11-10, with one sale before live's first day."""
    _tick(ledger, TODAY, "14:40", 37.65, symbol="SOXL", ref=40.0)
    for conn, arm in ((live, "session"), (ledger, "live-shadow")):
        _lot(conn, f"{arm}:1", arm, "SOXL", 5, 38.0, "2026-11-18")
        _sell(conn, f"{arm}:1", 39.52, "2026-11-19")
        _lot(conn, f"{arm}:2", arm, "SOXL", 5, 38.5, BEFORE, bid=37.65)
    _lot(ledger, "t:0", "live-shadow", "SOXL", 5, 36.0, "2026-11-10")
    _sell(ledger, "t:0", 37.44, "2026-11-12")


def test_live_and_its_twin_are_counted_over_the_days_both_ran(live, ledger, cfg):
    _pair(live, ledger)
    got = arms.live_arms(cfg, live, ledger)["beside"]
    assert (got["twin_arm"], got["from"]) == ("live-shadow", "2026-11-18")
    assert (got["live"]["since"], got["twin"]["since"]) == ("2026-11-18", "2026-11-10")
    assert got["live"]["sold"]["lots"] == got["twin"]["sold"]["lots"] == 1
    assert got["live"]["total"] == got["twin"]["total"]
    left = got["twin"]["left_out"]
    assert left["days"] == ["2026-11-12"] and left["net"] == rules.money(5, 36.0, 37.44)["net_pnl"]
    assert got["live"]["left_out"]["days"] == []
    for side in (got["live"], got["twin"]):
        assert side["total"] == round(side["sold"]["net"] + side["open"]["net"], 2)


def test_when_live_started_first_its_earlier_sales_are_the_ones_left_out(live, ledger, cfg):
    _pair(live, ledger)
    ledger.execute("DELETE FROM ladder_positions WHERE buy_session < ?", (BEFORE,))
    got = arms.live_arms(cfg, live, ledger)["beside"]
    assert got["from"] == BEFORE and got["live"]["left_out"]["days"] == ["2026-11-19"]
    assert got["live"]["sold"]["lots"] == 0


def test_a_twin_lot_on_a_fund_live_does_not_buy_is_not_compared(live, ledger, cfg):
    _pair(live, ledger)
    _lot(ledger, "t:9", "live-shadow", "TQQQ", 5, 80.0, "2026-11-19", bid=70.0)
    _lot(ledger, "t:8", "live-shadow", "TQQQ", 5, 80.0, "2026-11-19")
    _sell(ledger, "t:8", 83.2, "2026-11-20")
    got = arms.live_arms(cfg, live, ledger)["beside"]
    assert got["live"]["total"] == got["twin"]["total"]


def test_a_fund_live_no_longer_buys_still_counts_on_both_sides(live, ledger, cfg):
    _pair(live, ledger)
    _tick(ledger, TODAY, "14:40", 70.0, symbol="TQQQ", ref=80.0)
    for conn, arm in ((live, "session"), (ledger, "live-shadow")):
        _lot(conn, f"{arm}:9", arm, "TQQQ", 5, 80.0, "2026-11-19", bid=70.0)
        _lot(conn, f"{arm}:8", arm, "TQQQ", 5, 80.0, "2026-11-19")
        _sell(conn, f"{arm}:8", 83.2, "2026-11-20")
    got = arms.live_arms(cfg, live, ledger)["beside"]
    assert got["live"]["sold"]["lots"] == got["twin"]["sold"]["lots"] == 2
    assert got["live"]["open"]["open"] == got["twin"]["open"]["open"] == 2
    assert got["live"]["total"] == got["twin"]["total"]


def test_the_twin_says_whether_it_takes_lives_sizes(live, ledger, cfg):
    _pair(live, ledger)
    assert arms.live_arms(cfg, live, ledger)["beside"]["follows"] is True
    alone = {**cfg, "arms": {k: v for k, v in cfg["arms"].items() if k != "live-shadow"}}
    _lot(ledger, "s:1", "session", "SOXL", 20, 38.0, "2026-11-18", bid=37.65)
    got = arms.live_arms(alone, live, ledger)["beside"]
    assert (got["twin_arm"], got["follows"]) == ("session", False)


def test_live_starts_with_its_first_order_and_has_no_comparison_before_it(live, ledger, cfg):
    _lot(ledger, "t:1", "live-shadow", "SOXL", 5, 38.0, "2026-11-10", bid=37.0)
    assert arms.live_arms(cfg, live, ledger)["beside"] is None
    _order(live, "c1", "buy", 5, 37.2)
    live.execute("UPDATE ladder_orders SET placed_session = '2026-11-20'")
    assert arms.live_arms(cfg, live, ledger)["beside"]["live"]["since"] == "2026-11-20"


def test_lives_levels_start_from_the_close_live_latched(live, ledger, cfg):
    _pair(live, ledger)
    got = arms.live_arms(cfg, live, ledger)
    assert got["levels"]["SOXL"]["start"] == 40.0
    live_db.save_reference_latch(live, "SOXL", TODAY, 41.0, f"{TODAY}T08:15:00-05:00")
    got = arms.live_arms(cfg, live, ledger)
    assert got["levels"]["SOXL"]["start"] == 41.0 and got["next_buys"]["SOXL"]["price"] == 38.13
    assert list(got["levels"]) == ["SOXL"] and [r["position_id"] for r in got["lots"]] == ["session:2"]


def test_live_with_settings_that_are_no_rule_has_none_and_still_shows_its_lots(live, ledger, cfg):
    _pair(live, ledger)
    got = arms.live_arms({**cfg, "live": {**LIVE, "arm": "gone"}}, live, ledger)
    assert (got["rule"], got["levels"], got["room"]) == (None, {}, None) and len(got["lots"]) == 1


def test_the_command_prints_both_ledgers_and_live_needs_papers_prices(ledger, live, cfg, tmp_path, capsys):
    _pair(live, ledger)
    path = tmp_path / "ladder.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    on_live = ["arms", "--live", "--live-db", str(tmp_path / "live_trades.db")]

    def run(db, *argv):
        cli.main(["--config", str(path), "--db", str(db), *argv])
        return json.loads(capsys.readouterr().out)

    assert run(tmp_path / "paper_trades.db", "arms")["mode"] == "paper"
    assert run(tmp_path / "paper_trades.db", *on_live)["beside"]["from"] == "2026-11-18"
    assert run(tmp_path / "missing.db", *on_live)["ok"] is False


def test_a_sale_on_the_first_shared_day_counts_whenever_its_lot_was_bought(live, ledger, cfg):
    _pair(live, ledger)
    _lot(ledger, "t:7", "live-shadow", "SOXL", 5, 37.0, "2026-11-17")
    _sell(ledger, "t:7", 38.48, "2026-11-18")
    twin = arms.live_arms(cfg, live, ledger)["beside"]["twin"]
    assert twin["sold"]["lots"] == 2 and twin["left_out"]["days"] == ["2026-11-12"]


def test_the_nearest_sale_is_the_lot_with_the_least_to_go(ledger, cfg):
    _lot(ledger, "a", "session", "SOXL", 20, 45.0, BEFORE, bid=40.0)
    _lot(ledger, "b", "session", "SOXL", 20, 39.0, BEFORE, bid=40.0)
    assert _arm(arms.paper_arms(cfg, ledger), "session")["next_sale"]["price"] == 40.56


def test_a_funds_own_levels_are_in_the_rule_and_the_prices(ledger, cfg):
    cfg["arms"]["once"]["levels"] = {"SOXL": {"drop": 0.04}}
    _tick(ledger, TODAY, "14:40", 39.5, symbol="SOXL", ref=40.0)
    a = _arm(arms.paper_arms(cfg, ledger), "once")
    assert a["rule"]["drop"] == 0.07 and a["rule"]["levels"] == {"SOXL": {"drop": 0.04, "gain": 0.04}}
    assert [s["price"] for s in a["levels"]["SOXL"]["steps"]] == [38.4]
    assert _prices(_levels(ledger, cfg, "decay"))[0][0] == 37.2


def test_an_arm_has_levels_and_room_on_its_own_funds_only(ledger, cfg):
    cfg["arms"]["once"]["symbols"] = ["TQQQ"]
    for s in ("TQQQ", "SOXL"):
        _tick(ledger, TODAY, "10:00", 39.0, symbol=s, ref=40.0)
    got = arms.paper_arms(cfg, ledger)
    a, rest = _arm(got, "once"), _arm(got, "decay")
    assert a["rule"]["symbols"] == ["TQQQ"] and rest["rule"]["symbols"] is None
    assert set(a["levels"]) == set(a["next_buys"]) == {"TQQQ"} and set(rest["levels"]) == {"TQQQ", "SOXL"}
    assert ([f["symbol"] for f in a["room"]["per_fund"]], a["room"]["lots"]) == (["TQQQ"], 3)
    assert rest["room"]["lots"] == 5
