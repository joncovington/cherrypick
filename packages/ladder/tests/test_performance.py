"""performance: each arm's path to its total, how far it fell, what it tied up, and live beside its twin."""

import json

import pytest
from test_arms import TODAY, cfg, live, no_cache, now  # noqa: F401 - the arms tab's own fixtures
from test_day import _tick
from test_held import _arm, _lot, _order
from test_sold import _sell

from cherrypick.ladder import arms, cli, performance, rules, sold

WED, THU, FRI, MON, TUE = "2026-11-18", "2026-11-19", "2026-11-20", "2026-11-23", "2026-11-24"
EVENING = "20:30"


def _net(shares, buy, at):
    return rules.money(shares, buy, at)["net_pnl"]


def _bids(conn, bids, symbol="SOXL"):
    """One last bid a session, recorded at 19:59."""
    for d, bid in bids.items():
        _tick(conn, d, "19:59", bid, symbol=symbol, ref=40.0)


def _marked(conn, bid, symbol="SOXL"):
    """What the loop writes on each open lot at its tick: the price every other tab's mark reads."""
    conn.execute(
        "UPDATE ladder_positions SET last_bid = ?, last_mark_time = ? WHERE status = 'open' AND symbol = ?",
        (bid, f"{TODAY}T14:40:00-05:00", symbol),
    )
    conn.commit()


def _seed(conn, arm="session"):
    """Bought Wednesday and sold Friday at a gain; a second lot bought Thursday is still held."""
    _lot(conn, f"{arm}:1", arm, "SOXL", 20, 40.0, WED)
    _sell(conn, f"{arm}:1", 41.6, FRI)
    _lot(conn, f"{arm}:2", arm, "SOXL", 20, 41.0, THU)


BIDS = {WED: 39.0, THU: 40.5, FRI: 41.5, MON: 36.0, TUE: 38.0, TODAY: 39.0}


@pytest.fixture
def seeded(ledger):
    _seed(ledger)
    _bids(ledger, BIDS)
    _marked(ledger, BIDS[TODAY])
    return ledger


def _by(row):
    return {(p["session"], p["now"]): p for p in row["points"]}


def test_a_point_is_the_lots_sold_and_the_open_ones_at_the_sessions_last_bid(seeded, cfg):  # noqa: F811
    a = _arm(performance.paper_performance(cfg, seeded), "session")
    got = _by(a)
    assert list(got) == [(d, False) for d in (WED, THU, FRI, MON, TUE)] + [(TODAY, True)]
    assert (got[(WED, False)]["sold"], got[(WED, False)]["open"]) == (0.0, _net(20, 40.0, 39.0))
    held = round(_net(20, 40.0, 40.5) + _net(20, 41.0, 40.5), 2)
    assert (got[(THU, False)]["sold"], got[(THU, False)]["open"]) == (0.0, held)
    made = _net(20, 40.0, 41.6)
    assert got[(FRI, False)]["sold"] == made and got[(FRI, False)]["open"] == _net(20, 41.0, 41.5)
    for p in a["points"]:
        assert p["total"] == round(p["sold"] + p["open"], 2)


@pytest.mark.parametrize("quotes", [None, {"SOXL": {"bid": 37.0, "at": f"{TODAY}T21:10:00-05:00"}}])
def test_the_last_point_is_the_history_tabs_total_to_the_cent(seeded, cfg, now, quotes):  # noqa: F811
    if quotes:
        now("21:15")
    marking = {"quotes": quotes, "in_session": quotes is None}
    got = performance.paper_performance(cfg, seeded, **marking)
    of_history = sold.paper_sold(cfg, seeded, **marking)
    for a in got["arms"]:
        want = _arm(of_history, a["arm"])
        assert (a["sold"], a["open"], a["total"]) == (want["sold"], want["open"], want["total"])
        assert a["points"][-1]["total"] == want["total"]
    assert got["at"] == ({"date": TODAY, "time": "21:10"} if quotes else {"date": TODAY, "time": "19:59"})


def test_once_the_hours_are_over_the_last_close_is_the_reading_now(seeded, cfg, now):  # noqa: F811
    now(EVENING)
    got = performance.paper_performance(cfg, seeded, in_session=False)
    a = _arm(got, "session")
    assert [(p["session"], p["now"]) for p in a["points"]][-1] == (TODAY, False) and got["sessions"] == 6
    # A fresher overnight bid moved it: the reading now stands apart from the close.
    late = {"SOXL": {"bid": 37.0, "at": f"{TODAY}T21:10:00-05:00"}}
    a = _arm(performance.paper_performance(cfg, seeded, quotes=late, in_session=False), "session")
    assert [(p["session"], p["now"]) for p in a["points"]][-2:] == [(TODAY, False), (TODAY, True)]


def test_a_session_under_way_has_its_point_though_nothing_moved_since_the_last_close(seeded, cfg):  # noqa: F811
    _bids(seeded, {TODAY: BIDS[TUE]})
    _marked(seeded, BIDS[TUE])
    points = _arm(performance.paper_performance(cfg, seeded), "session")["points"]
    assert [(p["session"], p["now"]) for p in points[-2:]] == [(TUE, False), (TODAY, True)]
    assert points[-1]["total"] == points[-2]["total"]


def test_an_arm_counts_the_sessions_it_ran_not_the_pages(seeded, cfg, now):  # noqa: F811
    _lot(seeded, "once:1", "once", "SOXL", 20, 38.0, TUE)
    got = performance.paper_performance(cfg, seeded)
    # Tuesday and the session in progress; the page's window starts with the first arm's Wednesday.
    assert (got["sessions"], _arm(got, "session")["sessions"], _arm(got, "once")["sessions"]) == (6, 6, 2)
    assert _arm(got, "chain")["sessions"] == 0  # not begun
    now(EVENING)
    assert _arm(performance.paper_performance(cfg, seeded, in_session=False), "once")["sessions"] == 2


def test_before_the_open_the_reading_now_is_the_last_close(seeded, cfg, now):  # noqa: F811
    seeded.execute("DELETE FROM ladder_snapshots WHERE trade_date = ?", (TODAY,))
    _marked(seeded, BIDS[TUE])
    now("07:30")
    got = performance.paper_performance(cfg, seeded, in_session=False)
    assert _arm(got, "session")["points"][-1]["session"] == TUE and got["sessions"] == 5


def test_the_fall_runs_from_the_best_total_reached_before_it(seeded, cfg):  # noqa: F811
    a = _arm(performance.paper_performance(cfg, seeded), "session")
    got = _by(a)
    high = got[(FRI, False)]["total"]
    assert high == max(p["total"] for p in a["points"])
    # Before Friday the best it had stood at was zero.
    assert got[(WED, False)]["below"] == got[(WED, False)]["total"] < 0
    deepest = round(got[(MON, False)]["total"] - high, 2)
    assert a["fall"] == {
        "deepest": deepest,
        "session": MON,
        "now": False,
        "below_now": round(a["total"] - high, 2),
    }


def test_a_fall_deepest_now_says_so_and_a_book_that_never_fell_names_no_day(seeded, cfg):  # noqa: F811
    _marked(seeded, 30.0)
    fell = _arm(performance.paper_performance(cfg, seeded), "session")["fall"]
    assert (fell["session"], fell["now"], fell["deepest"]) == (TODAY, True, fell["below_now"])
    seeded.execute("DELETE FROM ladder_positions WHERE position_id = 'session:2'")
    seeded.execute("UPDATE ladder_snapshots SET bid = 41.0")
    flat = _arm(performance.paper_performance(cfg, seeded), "session")["fall"]
    assert flat == {"deepest": 0.0, "session": None, "now": False, "below_now": 0.0}


def test_money_tied_up_is_read_at_closes_never_now(seeded, cfg):  # noqa: F811
    _lot(seeded, "session:3", "session", "SOXL", 100, 39.0, TODAY, bid=39.0)
    tied = _arm(performance.paper_performance(cfg, seeded), "session")["tied_up"]
    # 800 Wednesday, 1,620 Thursday, 820 on each of the three closes after the sale.
    assert tied == {
        "now": 4720.0,
        "average": round((800 + 1620 + 820 * 3) / 5, 2),
        "most": 1620.0,
        "most_session": THU,
    }


def test_a_session_with_no_bid_is_counted_and_left_out_of_the_fall(seeded, cfg):  # noqa: F811
    seeded.execute(
        "UPDATE ladder_snapshots SET status = 'no_fresh_quote', bid = NULL WHERE trade_date = ?", (MON,)
    )
    a = _arm(performance.paper_performance(cfg, seeded), "session")
    gap = _by(a)[(MON, False)]
    assert (gap["open"], gap["total"], gap["below"]) == (None, None, None) and gap["sold"] > 0
    assert a["unpriced"] == 1 and a["fall"]["session"] == TUE


def test_an_open_lot_with_no_price_leaves_the_total_and_the_place_unknown(seeded, cfg):  # noqa: F811
    seeded.execute("UPDATE ladder_positions SET last_bid = NULL")
    a = _arm(performance.paper_performance(cfg, seeded), "session")
    assert (a["total"], a["points"][-1]["total"], a["fall"]["below_now"]) == (None, None, None)
    assert (a["apart"], a["rank"]) == ("no_price", None)


def test_a_net_never_recorded_is_not_a_zero(seeded, cfg):  # noqa: F811
    seeded.execute("UPDATE ladder_positions SET net_pnl = NULL WHERE position_id = 'session:1'")
    a = _arm(performance.paper_performance(cfg, seeded), "session")
    got = _by(a)
    assert got[(THU, False)]["total"] is not None and got[(FRI, False)]["sold"] is None
    assert a["total"] is None and a["points"][-1]["total"] is None


def test_from_a_later_day_only_sales_since_count_and_every_open_lot_does(seeded, cfg):  # noqa: F811
    whole = _arm(performance.paper_performance(cfg, seeded), "session")
    got = performance.paper_performance(cfg, seeded, since=MON)
    a = _arm(got, "session")
    assert (got["since"], got["sessions"], [p["session"] for p in a["points"]]) == (MON, 3, [MON, TUE, TODAY])
    assert a["sold"]["lots"] == 0 and a["open"] == whole["open"] and a["total"] == a["open"]["net"]
    # The best it starts from is where the open lot stood at Friday's close, not zero.
    assert a["points"][0]["below"] == round(_net(20, 41.0, 36.0) - _net(20, 41.0, 41.5), 2)


def test_arms_are_placed_by_total_and_by_lots_sold_alone(ledger, cfg):  # noqa: F811
    # `once` sold more, and holds a lot far under its cost: ahead on sales, behind on everything.
    for arm, sell in (("once", 42.0), ("session", 41.6)):
        _lot(ledger, f"{arm}:1", arm, "SOXL", 20, 40.0, WED)
        _sell(ledger, f"{arm}:1", sell, FRI)
    _lot(ledger, "once:2", "once", "SOXL", 20, 41.0, THU)
    _bids(ledger, BIDS)
    _marked(ledger, 30.0)
    got = performance.paper_performance(cfg, ledger)
    places = {a["arm"]: (a["rank"], a["rank_sold"]) for a in got["arms"] if a["apart"] is None}
    assert places == {"session": (1, 2), "once": (2, 1)}
    ahead = round(_arm(got, "session")["total"] - _arm(got, "once")["total"], 2)
    assert got["lead"] == {"arm": "session", "next": "once", "ahead": ahead}


def test_arms_that_made_the_same_share_a_place(ledger, cfg):  # noqa: F811
    for arm in ("once", "session"):
        _seed(ledger, arm)
    _bids(ledger, BIDS)
    _marked(ledger, 39.0)
    got = performance.paper_performance(cfg, ledger)
    assert {a["rank"] for a in got["arms"] if a["apart"] is None} == {1} and got["lead"]["ahead"] == 0.0


def test_an_arm_not_over_the_same_days_takes_no_place(seeded, cfg):  # noqa: F811
    _lot(seeded, "chain:1", "chain", "SOXL", 20, 39.0, MON, bid=39.0)
    _lot(seeded, "live-shadow:1", "live-shadow", "SOXL", 5, 40.0, WED, bid=39.0)
    _lot(seeded, "gone:1", "gone", "SOXL", 5, 40.0, WED, bid=39.0)
    got = performance.paper_performance(cfg, seeded)
    apart = {a["arm"]: a["apart"] for a in got["arms"]}
    assert apart["session"] is None and apart["chain"] == "late" and apart["live-shadow"] == "twin"
    assert apart["gone"] == "off" and apart["close-reset"] == "not_begun"
    assert _arm(got, "chain")["points"][0]["session"] == MON
    empty = _arm(got, "close-reset")
    assert (empty["since"], empty["sold"]["lots"], empty["tied_up"]["average"]) == (None, 0, None)
    # Counted from the late arm's first day, both ran every day of it.
    late = performance.paper_performance(cfg, seeded, since=MON)
    assert {a["arm"] for a in late["arms"] if a["rank"]} == {"session", "chain"}


def test_a_day_nothing_traded_or_one_to_come_counts_from_the_next_there_is(seeded, cfg):  # noqa: F811
    _lot(seeded, "chain:1", "chain", "SOXL", 20, 39.0, MON, bid=39.0)
    got = performance.paper_performance(cfg, seeded, since="2026-11-21")
    assert got["sessions"] == 3 and _arm(got, "chain")["apart"] is None
    ahead = performance.paper_performance(cfg, seeded, since="2027-01-04")
    assert (ahead["since"], ahead["sessions"]) == (TODAY, 1)


def test_the_deepest_fall_names_its_arms_and_never_the_twin(ledger, cfg):  # noqa: F811
    assert performance.paper_performance(cfg, ledger)["deepest"] is None
    _lot(ledger, "live-shadow:1", "live-shadow", "SOXL", 90, 40.0, WED)
    _bids(ledger, BIDS)
    _marked(ledger, 39.0)
    assert performance.paper_performance(cfg, ledger)["deepest"] is None
    for arm in ("once", "session"):
        _seed(ledger, arm)
    _marked(ledger, 39.0)
    got = performance.paper_performance(cfg, ledger)
    fall = _arm(got, "session")["fall"]
    assert _arm(got, "live-shadow")["fall"]["deepest"] < fall["deepest"] < 0
    assert (got["deepest"]["deepest"], got["deepest"]["session"]) == (fall["deepest"], fall["session"])
    assert sorted(got["deepest"]["arms"]) == ["once", "session"]


def test_a_reader_may_count_from_each_arms_first_day_and_each_rule_change(seeded, cfg):  # noqa: F811
    _lot(seeded, "chain:1", "chain", "SOXL", 20, 39.0, MON, bid=39.0)
    seeded.execute(
        "INSERT INTO measurement_breaks (break_date, key, note) VALUES (?, 'arms_changed', 'words')", (FRI,)
    )
    got = performance.paper_performance(cfg, seeded)
    assert got["starts"] == [
        {"date": WED, "arms": ["session"], "breaks": []},
        {"date": FRI, "arms": [], "breaks": ["arms_changed"]},
        {"date": MON, "arms": ["chain"], "breaks": []},
    ]
    assert got["since"] == WED and [b["key"] for b in got["breaks"]] == ["arms_changed"]


def test_an_empty_ledger_has_arms_with_nothing_made_and_no_lead(ledger, cfg):  # noqa: F811
    got = performance.paper_performance(cfg, ledger)
    assert got["lead"] is None and got["starts"] == [] and got["at"] is None
    assert {a["apart"] for a in got["arms"]} == {"not_begun", "twin"}


# --------------------------------------------------------------------------- live
def _pair(live, ledger):  # noqa: F811
    """Live and its twin on the same fills from Wednesday; the twin alone sold a lot before that."""
    _seed(live)
    _seed(ledger, "live-shadow")
    _lot(ledger, "t:0", "live-shadow", "SOXL", 5, 36.0, "2026-11-10")
    _sell(ledger, "t:0", 37.44, "2026-11-12")
    _bids(ledger, BIDS)
    _marked(ledger, BIDS[TODAY])


def test_live_is_one_book_whichever_arm_bought_its_lots(live, ledger, cfg):  # noqa: F811
    _pair(live, ledger)
    live.execute("UPDATE ladder_positions SET arm = 'once' WHERE position_id = 'session:1'")
    got = performance.live_performance(cfg, live, ledger)
    want = sold.live_sold(cfg, live, ledger)["arms"][0]
    assert got["book"]["sold"]["lots"] == 1 and got["book"]["open"]["open"] == 1
    assert got["book"]["total"] == want["total"] == got["book"]["points"][-1]["total"]
    assert (got["first_buy"], got["since"], got["book"]["since"]) == (WED, WED, WED)
    assert got["book"]["room"]["dollars"] == 500


def test_live_beside_its_twin_is_the_arms_tabs_with_each_sides_fall(live, ledger, cfg):  # noqa: F811
    _pair(live, ledger)
    got = performance.live_performance(cfg, live, ledger)
    want = arms.live_arms(cfg, live, ledger)["beside"]
    for side in ("live", "twin"):
        fall = got["beside"][side].pop("fall")
        assert fall == got["book"]["fall"] and got["beside"][side] == want[side]
    assert got["beside"]["apart"] == 0.0 and got["beside"]["from"] == WED
    # A later first day moves live's own book, never the comparison.
    late = performance.live_performance(cfg, live, ledger, since=MON)
    assert late["book"]["sold"]["lots"] == 0 and late["beside"]["live"]["sold"]["lots"] == 1


def test_live_beside_its_twin_reads_the_same_funds_when_lives_own_do_not_resolve(live, ledger, cfg):  # noqa: F811
    _pair(live, ledger)
    # With no rule to follow there is no follower: live is read beside its own arm.
    _seed(ledger)
    _lot(ledger, "t:9", "session", "TQQQ", 5, 80.0, THU, bid=40.0)
    _bids(ledger, {d: 40.0 for d in BIDS}, symbol="TQQQ")
    broken = {**cfg, "live": {**cfg["live"], "symbols": ["SOXL", "TQQQ", "XYZ"]}}
    want = arms.live_arms(broken, live, ledger)
    got = performance.live_performance(broken, live, ledger)["beside"]
    assert want["rule"] is None and got["twin_arm"] == "session"
    assert got["twin"]["open"]["open"] == 2 and got["twin"]["total"] == want["beside"]["twin"]["total"]


def test_the_twins_lot_on_a_fund_live_does_not_buy_is_not_in_its_fall(live, ledger, cfg):  # noqa: F811
    _pair(live, ledger)
    _lot(ledger, "t:9", "live-shadow", "TQQQ", 50, 80.0, THU, bid=40.0)
    _bids(ledger, {d: 40.0 for d in BIDS}, symbol="TQQQ")
    got = performance.live_performance(cfg, live, ledger)
    assert got["beside"]["twin"]["fall"] == got["beside"]["live"]["fall"]


def test_live_counts_from_its_first_order_and_has_no_twin_card_before_it(live, ledger, cfg):  # noqa: F811
    assert performance.live_performance(cfg, live, ledger)["beside"] is None
    _lot(ledger, "t:1", "live-shadow", "SOXL", 5, 38.0, WED, bid=37.0)
    _order(live, "c1", "buy", 5, 37.2)
    live.execute("UPDATE ladder_orders SET placed_session = ?", (FRI,))
    got = performance.live_performance(cfg, live, ledger)
    assert (got["book"]["since"], got["first_buy"], got["beside"]["from"]) == (FRI, None, FRI)


def test_a_session_before_a_split_is_marked_on_the_terms_the_lot_had_then(live, ledger, cfg):  # noqa: F811
    _lot(live, "session:1", "session", "SOXL", 40, 20.0, WED)
    live.execute(
        "INSERT INTO ladder_lot_splits (position_id, symbol, ex_date, to_shares, for_shares, shares_before, "
        "shares_after, price_before, price_after) VALUES ('session:1', 'SOXL', ?, 2, 1, 20, 40, 40.0, 20.0)",
        (FRI,),
    )
    _bids(ledger, {WED: 39.0, THU: 41.0, FRI: 20.5, MON: 21.0, TUE: 21.0, TODAY: 21.0})
    got = _by(performance.live_performance(cfg, live, ledger)["book"])
    assert got[(THU, False)]["total"] == _net(20, 40.0, 41.0)
    assert got[(FRI, False)]["total"] == _net(40, 20.0, 20.5)


def test_the_command_prints_both_ledgers_from_a_day(live, ledger, cfg, tmp_path, capsys):  # noqa: F811
    _pair(live, ledger)
    path = tmp_path / "ladder.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    on_live = ["performance", "--live", "--live-db", str(tmp_path / "live_trades.db")]

    def run(db, *argv):
        cli.main(["--config", str(path), "--db", str(db), *argv])
        return json.loads(capsys.readouterr().out)

    paper = tmp_path / "paper_trades.db"
    assert run(paper, "performance")["since"] == "2026-11-10"
    assert run(paper, "performance", "--since", MON)["since"] == MON
    assert run(paper, *on_live)["mode"] == "live"
    assert run(tmp_path / "missing.db", *on_live)["ok"] is False
    assert run(paper, *on_live[:3], str(tmp_path / "none.db"))["ok"] is False
