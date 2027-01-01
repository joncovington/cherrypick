"""changes: each arm beside the one it changes a rule of, counted over the same lots and sessions."""

import json
from datetime import date, timedelta

import pytest
from cherrypick.core import calendar as _cal
from test_arms import cfg as arms_cfg  # noqa: F401
from test_arms import live, no_cache, now  # noqa: F401 - the arms tab's own fixtures
from test_day import _tick
from test_held import _lot
from test_sold import _sell

from cherrypick.ladder import changes, cli, db, paper_loop, performance, rules, sold

FIRST = "2026-10-26"
TODAY = "2026-11-25"


def _days(first=FIRST, last="2026-11-24"):
    d, out = date.fromisoformat(first), []
    while d.isoformat() <= last:
        if _cal.is_trading_day(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


DAYS = _days()


def _net(shares, buy, at):
    return rules.money(shares, buy, at)["net_pnl"]


def _bids(conn, at=lambda i: 40.0 + (i % 3), days=DAYS):
    for i, d in enumerate(days):
        if at(i) is not None:
            _tick(conn, d, "19:59", at(i), symbol="SOXL", ref=40.0)


def _buy(conn, arm, on, price=40.0, *, n=1, qty=20, **kw):
    pid = f"{arm}:SOXL:{on}:{n}"
    _lot(conn, pid, arm, "SOXL", qty, price, on, **kw)
    return pid


def _row(out, arm):
    return next(r for r in out["changes"] if r["arm"] == arm)


def _read(ledger, cfg, arm):  # noqa: F811
    return _row(changes.paper_changes(cfg, ledger), arm)


def _brk(conn, on, key, old=None, new=None):
    db.record_measurement_break(conn, break_date=on, key=key, old_value=old, new_value=new, note="n")


@pytest.fixture
def cfg(arms_cfg):  # noqa: F811
    """The arms tab's config with the arm that buys as `session` does and sells on a falling target."""
    more = {"session-decay": {"entry": "session", "target": "decay"}}
    return {**arms_cfg, "arms": {**arms_cfg["arms"], **more}}


@pytest.fixture
def both(ledger):
    """`once` and `session` from the first day, a lot each, and a bid at every close."""
    _bids(ledger)
    for arm in ("once", "session"):
        _buy(ledger, arm, FIRST)
    return ledger


def test_an_arm_is_read_against_the_one_it_changes_a_rule_of(cfg):  # noqa: F811
    params = paper_loop.arms(cfg)
    assert {a: changes.against_of(a, params) for a in params} == {
        "chain": "session",
        "once": "session",
        "decay": "once",
        "session": None,
        "session-decay": "session",
        "live-shadow": None,
        "close-reset": "session",
    }


def test_two_arms_with_the_same_rules_are_read_one_way_only(cfg):  # noqa: F811
    more = {**cfg, "arms": {**cfg["arms"], "small": {"entry": "session", "target": "fixed", "drop": 0.05}}}
    params = paper_loop.arms(more)
    assert changes.against_of("small", params) == "session" and changes.against_of("session", params) is None
    assert changes._differs(params["small"], params["session"]) == ["drop"]


def test_the_sessions_add_up_to_the_gap_between_the_two_totals(both, cfg):  # noqa: F811
    _buy(both, "session", DAYS[3], 41.0)
    _sell(both, f"session:SOXL:{DAYS[3]}:1", 42.64, DAYS[8])
    r = _read(both, cfg, "once")
    last = 40.0 + ((len(DAYS) - 1) % 3)
    own, against = _net(20, 40.0, last), round(_net(20, 40.0, last) + _net(20, 41.0, 42.64), 2)
    assert r["total"] == {"own": own, "against": against} and r["gap"] == round(own - against, 2)
    assert r["sessions"] == len(DAYS) and r["mean"] == round(r["gap"] / len(DAYS), 2)
    assert r["path"][-1] == [DAYS[-1], r["mean"], *r["range"]]
    assert len(r["path"]) == len(DAYS) - 2 and r["direction"] == "worse"


def test_with_one_start_the_totals_are_the_performance_tabs(both, cfg, now):  # noqa: F811
    now("20:30", DAYS[-1])
    _buy(both, "session", DAYS[3], 41.0)
    at_close = 40.0 + ((len(DAYS) - 1) % 3)
    stamp = f"{DAYS[-1]}T19:59:00-05:00"
    both.execute("UPDATE ladder_positions SET last_bid = ?, last_mark_time = ?", (at_close, stamp))
    r = _read(both, cfg, "once")
    points = {
        a["arm"]: a["points"][-1]["total"]
        for a in performance.paper_performance(cfg, both, in_session=False)["arms"]
        if a["points"]
    }
    assert r["total"] == {"own": points["once"], "against": points["session"]}


def test_an_open_loss_counts_though_nothing_was_sold(ledger, cfg):  # noqa: F811
    _bids(ledger, lambda i: 40.0 - i / 2)
    _buy(ledger, "session", FIRST)
    _buy(ledger, "once", FIRST, qty=5)
    r = _read(ledger, cfg, "once")
    assert sold.paper_sold(cfg, ledger)["lots"] == [] and r["gap"] > 0 and r["state"] == "ready"


def test_lots_the_other_arm_already_held_are_left_out_and_counted(both, cfg):  # noqa: F811
    start = DAYS[8]
    _buy(both, "chain", start, 41.0)
    _buy(both, "session", start, 41.0, n=2)
    r = _read(both, cfg, "chain")
    # The two bought the same lot on the day the newer arm began: nothing older makes a gap.
    assert (r["since"], r["gap"], r["left_out"]) == (start, 0.0, {"own": 0, "against": 1})
    assert r["sessions"] == len(DAYS) - 8


@pytest.mark.parametrize("roster", [("once,session", "once,session,chain"), (None, None)])
def test_an_arm_counts_from_the_day_it_joined_not_its_first_lot(both, cfg, roster):  # noqa: F811
    _brk(both, DAYS[4], "arm_added:chain", *roster)
    _buy(both, "session", DAYS[6], 41.0)
    _buy(both, "chain", DAYS[12], 38.0)
    r = _read(both, cfg, "chain")
    # The lot `session` bought while `chain` waited is the rule at work, so it counts.
    assert (r["since"], r["left_out"]["against"], r["sessions"]) == (DAYS[4], 1, len(DAYS) - 4)
    last = 40.0 + ((len(DAYS) - 1) % 3)
    assert r["total"] == {"own": _net(20, 38.0, last), "against": _net(20, 41.0, last)}


def test_a_gap_that_is_not_clear_is_called_so(ledger, cfg):  # noqa: F811
    _bids(ledger, lambda i: 40.0 + 3 * (i % 2))
    _buy(ledger, "session", FIRST)
    _buy(ledger, "once", FIRST, qty=5)
    r = _read(ledger, cfg, "once")
    assert r["range"][0] < 0 < r["range"][1] and r["state"] in ("cant", "leaning")
    read = {"sessions": 12, "reading": "leaning"}
    assert [changes._state({**read, "reading": x}, False, None) for x in ("leaning", "ready", "early")] == [
        "leaning",
        "ready",
        "cant",
    ]


def test_with_no_bid_at_the_last_close_the_figures_stay_as_of_the_one_before(both, cfg):  # noqa: F811
    assert _read(both, cfg, "once")["to"] == DAYS[-1]
    _buy(both, "session", DAYS[2], 44.0)
    both.execute("DELETE FROM ladder_snapshots WHERE trade_date = ?", (DAYS[-1],))
    r = _read(both, cfg, "once")
    assert (r["to"], r["unpriced"], r["path"][-1][0]) == (DAYS[-2], 1, DAYS[-2])


def test_a_session_under_way_is_not_counted(both, cfg, now):  # noqa: F811
    _tick(both, TODAY, "14:39", 90.0, symbol="SOXL", ref=40.0)
    before = _read(both, cfg, "once")
    assert before["path"][-1][0] == DAYS[-1]
    now("20:30")
    assert _read(both, cfg, "once")["path"][-1][0] == TODAY


def test_a_session_with_no_bid_is_carried_into_the_next(both, cfg):  # noqa: F811
    _buy(both, "session", DAYS[2], 44.0)
    whole = _read(both, cfg, "once")
    both.execute("DELETE FROM ladder_snapshots WHERE trade_date = ?", (DAYS[5],))
    r = _read(both, cfg, "once")
    assert (r["unpriced"], r["sessions"]) == (1, whole["sessions"] - 1)
    assert (r["gap"], r["total"]) == (whole["gap"], whole["total"])
    assert r["mean"] == round(r["gap"] / r["sessions"], 2)


def test_under_ten_sessions_there_is_no_reading(both, cfg):  # noqa: F811
    for n, state in ((9, "short"), (10, "same")):
        both.execute("DELETE FROM ladder_positions WHERE arm = 'chain'")
        both.execute("DELETE FROM ladder_positions WHERE position_id LIKE '%:7'")
        _buy(both, "chain", DAYS[-n], 41.0)
        _buy(both, "session", DAYS[-n], 41.0, n=7)
        r = _read(both, cfg, "chain")
        assert (r["sessions"], r["state"], r["range"] is None, r["mean"] is None) == (
            n,
            state,
            n < 10,
            n < 10,
        )


def test_a_falling_target_no_lot_has_reached_is_not_read(ledger, cfg):  # noqa: F811
    _bids(ledger, lambda i: 40.0 - i / 10)
    _buy(ledger, "session", DAYS[0])
    _buy(ledger, "session-decay", DAYS[0], rule="decay", qty=5)
    r = _read(ledger, cfg, "session-decay")
    assert (date.fromisoformat(DAYS[-1]) - date.fromisoformat(DAYS[0])).days == 29
    assert (r["used"], r["state"], r["gap"] != 0) == (0, "unused", True)


@pytest.mark.parametrize(
    ("bought", "sold_on", "used"), [(31, None, 1), (30, None, 0), (40, 12, 0), (40, 5, 1), (30, -1, 0)]
)
def test_a_lot_uses_the_falling_target_once_it_is_held_past_day_30(ledger, cfg, bought, sold_on, used):  # noqa: F811
    end = date.fromisoformat(DAYS[-1])
    pid = _buy(ledger, "session-decay", (end - timedelta(days=bought)).isoformat(), rule="decay")
    if sold_on is not None:
        _sell(ledger, pid, 41.6, (end - timedelta(days=sold_on)).isoformat())
    lots = performance._lots(ledger)
    got = changes._reached(lots, DAYS[-1])
    assert sum(x["sold"] + x["waiting"] for x in got.values()) == used


def _adds_up(r):
    """The lots shown and the rest, then the three sums, come to the row's own gap."""
    got = r["lots"]
    shown = got["rows"][: got["differ"] - got["more"]["lots"]]
    assert round(sum(x["diff"] for x in shown) + got["more"]["diff"], 2) == round(
        got["sold"] + got["open"], 2
    )
    assert round(got["sold"] + got["open"] + got["fees"], 2) == r["gap"]
    return got


def test_the_lots_that_differ_add_up_to_the_gap(both, cfg):  # noqa: F811
    _buy(both, "session", DAYS[3], 41.0)
    _sell(both, f"session:SOXL:{DAYS[3]}:1", 42.64, DAYS[8])
    for n in range(7):
        _buy(both, "session", DAYS[9 + n], 39.0 + n / 2)
    _buy(both, "once", DAYS[4], 43.0)
    r = _read(both, cfg, "once")
    got = _adds_up(r)
    assert (got["differ"], got["alike"], got["first"]) == (9, {"sold": 0, "open": 1}, DAYS[3])
    assert got["more"]["lots"] == 9 - changes.LOTS_SHOWN and got["fees"] > 0
    sizes = [abs(x["diff"]) for x in got["rows"]]
    assert sizes == sorted(sizes, reverse=True)
    (won,) = [x for x in got["rows"] if x["bought"] == DAYS[3]]
    assert (won["own"], won["against"]["value"]) == (None, _net(20, 41.0, 42.64))
    assert (won["against"]["fees"], won["against"]["sold"], won["diff"]) == (
        None,
        DAYS[8],
        -won["against"]["value"],
    )
    (held,) = [x for x in got["rows"] if x["bought"] == DAYS[4]]
    last = 40.0 + ((len(DAYS) - 1) % 3)
    # An open lot is at the bid, its fees apart.
    assert held["own"]["value"] == round(20 * (last - 43.0), 2) and held["own"]["fees"] < 0
    assert (held["own"]["sold"], held["own"]["stage"], held["own"]["above"]) == (None, None, False)


def test_a_lot_sold_or_bought_since_the_last_close_is_as_it_stood_then(both, cfg):  # noqa: F811
    before = _read(both, cfg, "once")
    _sell(both, f"session:SOXL:{FIRST}:1", 41.6, TODAY)
    _buy(both, "session", TODAY, 41.0)
    r = _read(both, cfg, "once")
    assert (_adds_up(r), r["gap"]) == (before["lots"], before["gap"])
    assert r["lots"]["alike"] == {"sold": 0, "open": 1}


def test_lots_bought_on_one_tick_are_one_buy_though_their_prices_differ(both, cfg):  # noqa: F811
    _buy(both, "once", DAYS[5], 40.6)
    _buy(both, "session", DAYS[5], 40.5)
    _buy(both, "session", DAYS[5], 40.6, n=2)
    got = _adds_up(_read(both, cfg, "once"))
    # The same price first: what is left stands beside nothing.
    assert got["alike"]["open"] == 2
    assert [(x["own"], x["against"]["paid"]) for x in got["rows"]] == [(None, 40.5)]
    _buy(both, "once", DAYS[7], 40.7, qty=10)
    _buy(both, "session", DAYS[7], 40.8)
    got = _adds_up(_read(both, cfg, "once"))
    (met,) = [x for x in got["rows"] if x["bought"] == DAYS[7]]
    assert (met["own"]["paid"], met["against"]["paid"], met["own"]["shares"]) == (40.7, 40.8, 10)
    # One tick later is another buy, and so is another fund on the same one.
    both.execute(
        "UPDATE ladder_positions SET buy_time = ? WHERE buy_price = 40.7", (f"{DAYS[7]}T10:01:00-05:00",)
    )
    got = _adds_up(_read(both, cfg, "once"))
    assert len([x for x in got["rows"] if x["bought"] == DAYS[7]]) == 2


def test_a_lot_both_hold_is_alike_though_one_target_has_fallen(ledger, cfg):  # noqa: F811
    early = _days("2026-10-05", "2026-10-23")
    _bids(ledger)
    _bids(ledger, days=early)
    _buy(ledger, "session", early[0])
    _buy(ledger, "session-decay", early[0], rule="decay")
    r = _read(ledger, cfg, "session-decay")
    assert (r["reached"]["breakeven"]["waiting"], r["lots"]["differ"], r["lots"]["alike"]["open"]) == (
        1,
        0,
        1,
    )
    assert r["used"] == 1
    for arm in ("session", "session-decay"):
        _sell(ledger, f"{arm}:SOXL:{early[0]}:1", 42.0, DAYS[-2])
    ledger.execute("UPDATE ladder_positions SET target_price = 40.01 WHERE arm = 'session-decay'")
    assert _read(ledger, cfg, "session-decay")["lots"]["alike"] == {"sold": 1, "open": 0}
    # The same day at another price is another trade.
    _sell(ledger, f"session:SOXL:{early[0]}:1", 41.6, DAYS[-2])
    assert _read(ledger, cfg, "session-decay")["lots"]["differ"] == 1


@pytest.mark.parametrize(("lots", "hidden"), [(5, 0), (6, 0), (7, 2)])
def test_one_lot_over_what_a_card_lists_is_listed_too(both, cfg, lots, hidden):  # noqa: F811
    for n in range(lots):
        _buy(both, "session", DAYS[1 + n], 39.0)
    assert _adds_up(_read(both, cfg, "once"))["more"]["lots"] == hidden


def test_a_lot_says_at_which_step_it_sold_and_whether_over_it(ledger, cfg):  # noqa: F811
    _bids(ledger)
    _buy(ledger, "session", FIRST)
    pid = _buy(ledger, "session-decay", FIRST, rule="decay")
    _sell(ledger, pid, 43.0, DAYS[6])
    own = _read(ledger, cfg, "session-decay")["lots"]["rows"][0]["own"]
    assert (own["stage"], own["above"], own["sold_price"]) == ("gain", True, 43.0)
    _sell(ledger, pid, 41.6, DAYS[6])
    own = _read(ledger, cfg, "session-decay")["lots"]["rows"][0]["own"]
    assert own["above"] is False


def test_what_a_falling_target_has_done_and_when_its_next_step_can_come(ledger, cfg):  # noqa: F811
    end = date.fromisoformat(DAYS[-1])
    ago = lambda n: (end - timedelta(days=n)).isoformat()  # noqa: E731
    _buy(ledger, "session-decay", ago(121), rule="decay")
    _buy(ledger, "session-decay", ago(120), rule="decay")
    _sell(ledger, _buy(ledger, "session-decay", ago(60), rule="decay"), 40.1, ago(29))
    _buy(ledger, "session-decay", ago(4), rule="decay")
    # Sold after the close the row is as of, so still waiting there.
    _sell(ledger, _buy(ledger, "session-decay", ago(40), rule="decay"), 40.1, TODAY)
    # Neither one sold early nor one bought since says when the next step can come.
    _sell(ledger, _buy(ledger, "session-decay", ago(9), rule="decay"), 41.6, ago(7))
    _buy(ledger, "session-decay", TODAY, rule="decay")
    got = changes._reached(performance._lots(ledger), DAYS[-1])
    # Day 31 of a lot bought Nov 20 is Dec 21; day 121 of one bought Jul 27 is Nov 25.
    assert got == {
        "breakeven": {"sold": 1, "waiting": 2, "next": "2026-12-21"},
        "floor": {"sold": 0, "waiting": 1, "next": "2026-11-25"},
    }
    # Bought since that close: not held at it.
    late = [x for x in performance._lots(ledger) if x["buy_session"] == TODAY]
    assert late and changes._reached(late, DAYS[-1])["breakeven"]["next"] is None
    # A step that falls on a closed day is taken the session after.
    assert changes._session_after("2026-10-27", 30) == "2026-11-27"


def test_the_lots_left_out_of_the_count_are_not_listed(both, cfg):  # noqa: F811
    _buy(both, "session", DAYS[2], 43.0)
    _buy(both, "chain", DAYS[8], 41.0)
    r = _read(both, cfg, "chain")
    assert r["left_out"]["against"] == 2 and _adds_up(r)["differ"] == 1
    assert r["lots"]["alike"] == {"sold": 0, "open": 0}


def test_two_falling_targets_are_told_apart_by_their_lots_alone(ledger, cfg):  # noqa: F811
    cfg = {
        **cfg,
        "arms": {a: v for a, v in cfg["arms"].items() if a in ("session", "session-decay", "decay")},
    }
    _bids(ledger)
    for arm in ("session", "session-decay", "decay"):
        _buy(ledger, arm, FIRST, rule="fixed" if arm == "session" else "decay")
    r = _read(ledger, cfg, "decay")
    assert (r["against"], r["reached"], r["lots"]["differ"]) == ("session-decay", None, 0)


def test_a_sale_missing_its_price_or_day_does_not_stop_the_read(ledger, cfg):  # noqa: F811
    _bids(ledger)
    _buy(ledger, "session", FIRST, 39.0)
    for n, col in ((1, "sell_price"), (2, "sell_session")):
        pid = _buy(ledger, "session-decay", FIRST, rule="decay", n=n)
        _sell(ledger, pid, 41.6, DAYS[4])
        ledger.execute(f"UPDATE ladder_positions SET {col} = NULL WHERE position_id = ?", (pid,))
    r = _read(ledger, cfg, "session-decay")
    assert _adds_up(r)["differ"] == 2
    assert [x["own"]["above"] for x in r["lots"]["rows"] if x["own"]] == [False, False]
    # With no day it is still a sale: never open, and at no step.
    (undated,) = [x["own"] for x in r["lots"]["rows"] if x["own"] and x["own"]["sold"] is None]
    assert (undated["open"], undated["stage"], undated["fees"]) == (False, None, None)
    # `session`'s one open lot is all there is in the open side of the gap.
    assert r["lots"]["open"] == -round(20 * (40.0 + (len(DAYS) - 1) % 3 - 39.0), 2)
    late = [x for x in performance._lots(ledger) if x["arm"] == "session-decay" and not x["sell_session"]]
    got = changes._reached(late, "2027-03-31")
    assert late and [(x["sold"], x["waiting"]) for x in got.values()] == [(0, 0), (0, 0)]


def test_only_a_falling_target_against_a_fixed_one_has_steps(both, cfg):  # noqa: F811
    _buy(both, "session-decay", FIRST, rule="decay")
    assert _read(both, cfg, "once")["reached"] is None
    r = _read(both, cfg, "session-decay")
    assert r["used"] == 0 and r["reached"]["breakeven"]["next"] == "2026-11-27"
    assert _read(both, cfg, "chain")["lots"] is None


def test_a_rule_change_restarts_the_pairs_it_touched(both, cfg):  # noqa: F811
    _buy(both, "chain", FIRST)
    for key in ("half_day_no_entries", "arms", "arm_added:chain"):
        _brk(both, DAYS[4], key, "a", "a, chain")
    assert (_read(both, cfg, "chain")["since"], _read(both, cfg, "chain")["restarted"]) == (FIRST, False)
    _brk(both, DAYS[6], "close_source:chain")
    assert (_read(both, cfg, "chain")["since"], _read(both, cfg, "chain")["restarted"]) == (DAYS[6], True)
    assert _read(both, cfg, "once")["since"] == FIRST
    _brk(both, DAYS[7], "tick_cadence")
    assert _read(both, cfg, "once")["since"] == DAYS[7] == _read(both, cfg, "chain")["since"]
    # A change to the other arm restarts it too, and one still to come restarts nothing.
    _brk(both, DAYS[9], "buy_rule:session")
    _brk(both, "2026-12-01", "tick_cadence_2")
    assert _read(both, cfg, "once")["since"] == DAYS[9]


def test_an_arm_with_no_lot_yet_is_listed_with_no_figure(both, cfg):  # noqa: F811
    r = _read(both, cfg, "chain")
    assert (r["since"], r["sessions"], r["gap"], r["total"], r["path"]) == (None, 0, None, None, [])
    assert r["state"] == "short" and _read(both, cfg, "session-decay")["state"] == "unused"


def test_an_empty_ledger_reads_nothing(ledger, cfg):  # noqa: F811
    out = changes.paper_changes(cfg, ledger)
    assert (out["to"], out["rules"]) == (None, []) and all(r["gap"] is None for r in out["changes"])


def test_the_readable_changes_come_first(ledger, cfg):  # noqa: F811
    _bids(ledger, lambda i: 40.0 - i / 2)
    _buy(ledger, "session", FIRST)
    _buy(ledger, "once", FIRST, qty=5)
    _buy(ledger, "chain", DAYS[-3], qty=5)
    out = [(r["arm"], r["state"]) for r in changes.paper_changes(cfg, ledger)["changes"]]
    assert out[0] == ("once", "ready") and {s for _, s in out[-2:]} == {"short"}


def test_the_rules_log_says_whom_each_change_reached(both, cfg):  # noqa: F811
    _brk(both, DAYS[2], "arm_added:chain", "once,session", "once,session,chain")
    _brk(both, DAYS[4], "half_day_no_entries", "bought", "not bought")
    _brk(both, DAYS[6], "close_source:close-reset", "last trade", "the close")
    got = changes.paper_changes(cfg, both)["rules"]
    assert [(r["date"], r["kind"], r["arms"], r["restarts"], r["sessions"]) for r in got] == [
        (DAYS[6], "rule", ["close-reset"], True, len(DAYS) - 6),
        (DAYS[4], "rule", [], False, len(DAYS) - 4),
        (DAYS[2], "joined", ["chain"], False, len(DAYS) - 2),
        (FIRST, "start", ["once", "session"], False, len(DAYS)),
    ]


def test_live_says_its_rule_its_limits_then_and_now_and_what_its_lots_were_bought_by(live, cfg):  # noqa: F811
    _buy(live, "session", DAYS[10])
    _brk(
        live,
        DAYS[12],
        "live_limits",
        "lot_dollars 1500; max_open_lots 5; max_open_lots_per_group 7",
        "lot_dollars 1700.5; max_open_lots 6",
    )
    got = changes.live_changes(cfg, live)
    assert (got["arm"], got["since"]) == (cfg["live"]["arm"], DAYS[10])
    keys = {
        "lot_dollars",
        "max_open_lots",
        "max_open_lots_total",
        "max_open_lots_per_group",
        "max_open_dollars",
    }
    assert got["limits"] == {k: float(cfg["live"][k]) for k in keys if k in cfg["live"]}
    assert got["bought_by"] == [{"entry": "session", "target": "fixed", "lots": 1}]
    was, now_ = (
        {"lot_dollars": 1500.0, "max_open_lots": 5.0, "max_open_lots_per_group": 7.0},
        {"lot_dollars": 1700.5, "max_open_lots": 6.0},
    )
    assert [(r["kind"], r["limits"]) for r in got["rules"]] == [
        ("limits", {"was": was, "now": now_}),
        ("start", {"was": None, "now": was}),
    ]


def test_what_live_wrote_down_before_its_first_order_is_how_it_started(live, cfg):  # noqa: F811
    _brk(live, DAYS[4], "live_limits", None, "lot_dollars 1500")
    _brk(live, DAYS[4], "stale_quote_gate", None, "no_fresh_quote over 600s")
    # A loop that has sent no order has a journal and no record yet.
    assert changes.live_changes(cfg, live)["rules"] == []
    _brk(live, DAYS[6], "live_limits", "lot_dollars 1500", "lot_dollars 1700")
    _buy(live, "session", DAYS[10])
    got = changes.live_changes(cfg, live)["rules"]
    assert [(r["kind"], r["limits"]["now"]) for r in got] == [("start", {"lot_dollars": 1700.0})]
    # One written for the first time after that order did change what live does.
    _brk(live, DAYS[12], "other_gate", None, "on")
    # Limits with no old value are the first ones seen, whenever that was.
    _brk(live, DAYS[13], "live_limits", None, "lot_dollars 1700")
    assert [r["key"] for r in changes.live_changes(cfg, live)["rules"]] == ["other_gate", "start"]


def test_limits_changed_on_the_day_of_the_first_order_are_a_change(live, cfg):  # noqa: F811
    _buy(live, "session", DAYS[10])
    _brk(live, DAYS[10], "live_limits", "lot_dollars 1500", "lot_dollars 1700")
    got = changes.live_changes(cfg, live)["rules"]
    assert [(r["kind"], r["limits"]["now"]["lot_dollars"]) for r in got] == [
        ("limits", 1700.0),
        ("start", 1500.0),
    ]


def test_a_live_ledgers_first_limits_are_its_start_and_no_change(live, cfg):  # noqa: F811
    _buy(live, "session", DAYS[10])
    _brk(live, DAYS[10], "live_limits", None, "lot_dollars 1500")
    got = changes.live_changes(cfg, live)["rules"]
    assert [(r["kind"], r["limits"]["now"]) for r in got] == [("start", {"lot_dollars": 1500.0})]


def test_live_before_its_first_order_has_a_rule_and_no_record(live, cfg):  # noqa: F811
    got = changes.live_changes(cfg, live)
    assert (got["since"], got["to"], got["bought_by"], got["rules"]) == (None, None, [], [])


def test_the_verb_reads_either_ledger(tmp_path, capsys, both, live, cfg, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cli, "load_config", lambda *a: cfg)
    path = ["--db", both.execute("PRAGMA database_list").fetchone()[2]]
    assert cli.main([*path, "changes"]) == 0
    assert len(json.loads(capsys.readouterr().out)["changes"]) == 5
    assert cli.main([*path, "changes", "--live", "--live-db", str(tmp_path / "live_trades.db")]) == 0
    assert json.loads(capsys.readouterr().out)["mode"] == "live"


def test_an_edit_to_a_funds_own_levels_restarts_that_arm_alone(both, cfg):  # noqa: F811
    _buy(both, "decay", FIRST)
    _brk(both, DAYS[6], "levels:once", "", "SOXL: 4% under, 2% over cost")
    rows = changes.paper_changes(cfg, both)
    once, decay = _row(rows, "once"), _row(rows, "decay")
    assert (once["since"], once["restarted"]) == (DAYS[6], True)
    assert decay["since"] == DAYS[6]  # it is read against `once`, whose count began again
    _buy(both, "chain", FIRST)
    assert _read(both, cfg, "chain")["since"] == FIRST  # against `session`: untouched
    said = next(r for r in rows["rules"] if r["key"] == "levels:once")
    assert (said["kind"], said["arms"], said["restarts"]) == ("rule", ["once"], True)


def test_two_arms_that_differ_on_a_fund_say_so(cfg):  # noqa: F811
    own = {"entry": "session", "target": "fixed", "levels": {"SOXL": {"drop": 0.04}}}
    params = paper_loop.arms({**cfg, "arms": {**cfg["arms"], "small": own}})
    mine, theirs = changes._rule(params["small"]), changes._rule(params["session"])
    assert changes.against_of("small", params) == "session"
    assert changes._differs(params["small"], params["session"]) == ["levels"]
    assert (mine["levels"], theirs["levels"]) == ({"SOXL": {"drop": 0.04, "gain": 0.04}}, {})


def _with(cfg, **symbols):  # noqa: F811
    return {**cfg, "arms": {a: {**b, **({"symbols": symbols[a]} if a in symbols else {})}
                            for a, b in cfg["arms"].items()}}  # fmt: skip


def test_two_arms_are_read_on_the_funds_both_trade(both, cfg):  # noqa: F811
    for i, d in enumerate(DAYS):
        _tick(both, d, "19:59", 50.0 + i, symbol="TQQQ", ref=50.0)
    _lot(both, "session:TQQQ:x:1", "session", "TQQQ", 10, 50.0, FIRST)
    alone = _read(both, cfg, "once")
    own = _with(cfg, once=["SOXL"])
    r = _read(both, own, "once")
    assert alone["funds"] is None and alone["gap"] < 0
    assert (r["funds"], r["gap"], r["state"]) == (["SOXL"], 0.0, "same")
    assert [x["symbol"] for x in alone["lots"]["rows"]] == ["TQQQ"] and r["lots"]["rows"] == []
    # The same list on both sides leaves nothing out, whatever else `names` holds.
    wider = {
        **_with(cfg, once=["SOXL", "TQQQ"], session=["SOXL", "TQQQ"]),
        "names": {**cfg["names"], "X": {}},
    }
    same = _read(both, wider, "once")
    assert same["funds"] is None and same["gap"] == alone["gap"]


def test_an_arm_is_not_read_against_one_it_shares_no_fund_with(cfg):  # noqa: F811
    params = paper_loop.arms(_with(cfg, decay=["TQQQ"], once=["SOXL"]))
    assert changes.against_of("decay", params) == "session-decay"  # `once` buys as it does, on another fund
    params = paper_loop.arms(_with(cfg, once=["TQQQ"], session=["SOXL"]))
    assert changes.against_of("once", params) is None


def test_an_edit_to_an_arms_funds_restarts_that_arm_alone_and_a_first_list_of_the_same_ones_none(both, cfg):  # noqa: F811
    _buy(both, "chain", FIRST)
    _brk(both, DAYS[4], "symbols:once", "SOXL, TQQQ", "SOXL, TQQQ")
    rows = changes.paper_changes(cfg, both)
    assert _row(rows, "once")["since"] == FIRST
    assert next(r for r in rows["rules"] if r["key"] == "symbols:once")["restarts"] is False
    _brk(both, DAYS[6], "symbols:once", "SOXL, TQQQ", "SOXL")
    rows = changes.paper_changes(cfg, both)
    assert (_row(rows, "once")["since"], _row(rows, "once")["restarted"]) == (DAYS[6], True)
    assert _row(rows, "chain")["since"] == FIRST
    said = next(r for r in rows["rules"] if r["date"] == DAYS[6])
    assert (said["kind"], said["arms"], said["restarts"]) == ("rule", ["once"], True)
