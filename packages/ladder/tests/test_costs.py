"""costs: what fees took by arm, by source and by side, and live's fills beside its paper twin's."""

import json

from test_arms import TODAY, cfg, live, no_cache, now  # noqa: F401 - the arms tab's own fixtures
from test_held import _arm, _lot
from test_sold import _sell

from cherrypick.ladder import arms, cli, costs, live_db, sold

TUE, WED, THU, FRI = "2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20"
TWIN = "live-shadow"


def _quote(conn, pid, side, bid, ask):
    conn.execute(
        f"UPDATE ladder_positions SET {side}_bid = ?, {side}_ask = ? WHERE position_id = ?", (bid, ask, pid)
    )
    conn.commit()


def _pair(live, ledger, day, n=1, *, ours=40.0, theirs=40.0, sold_at=None, twin_sold_at=None, shares=7):  # noqa: F811
    """The same step bought on both sides, and sold on each where a price is given."""
    mine, paper = f"session:SOXL:{day}:{n}", f"{TWIN}:SOXL:{day}:{n}"
    _lot(live, mine, "session", "SOXL", shares, ours, day)
    _lot(ledger, paper, TWIN, "SOXL", shares, theirs, day)
    _quote(ledger, paper, "buy", theirs - 0.02, theirs)
    if sold_at is not None:
        _sell(live, mine, sold_at, FRI, buy_fees=0.0064, sell_fees=0.0164, fees=0.02, fees_source="broker")
    if twin_sold_at is not None:
        _sell(ledger, paper, twin_sold_at, FRI)
        _quote(ledger, paper, "sell", twin_sold_at, twin_sold_at + 0.03)
    return mine, paper


def _fills(live, ledger, cfg):  # noqa: F811
    return costs.live_costs(cfg, live, ledger)["fills"]


def test_every_arms_money_is_the_history_tabs(ledger, cfg):  # noqa: F811
    _lot(ledger, f"session:SOXL:{WED}:1", "session", "SOXL", 20, 40.0, WED)
    _sell(ledger, f"session:SOXL:{WED}:1", 41.6, FRI)
    _lot(ledger, f"session:SOXL:{THU}:1", "session", "SOXL", 20, 41.0, THU, bid=39.0)
    got, want = costs.paper_costs(cfg, ledger), sold.paper_sold(cfg, ledger)
    assert [a["arm"] for a in got["arms"]] == [a["arm"] for a in want["arms"]]
    for a, b in zip(got["arms"], want["arms"], strict=True):
        assert {k: a[k] for k in ("sold", "open", "total")} == {k: b[k] for k in ("sold", "open", "total")}
    a = _arm(got, "session")["sold"]
    assert round(a["gross"] + a["fees"] + a["settlement"] + a["slippage"], 2) == a["net"]
    assert _arm(got, "session")["share_pct"] == round(-a["fees"] / a["gross"] * 100, 2) > 0
    assert (got["since"], _arm(got, "session")["since"], _arm(got, "chain")["since"]) == (WED, WED, None)


def test_fees_have_no_share_of_a_gross_that_is_zero_or_a_loss(ledger, cfg):  # noqa: F811
    for arm, at in (("session", 41.6), ("session-decay", 38.0), ("once", 40.0)):
        _lot(ledger, f"{arm}:SOXL:{WED}:1", arm, "SOXL", 20, 40.0, WED)
        _sell(ledger, f"{arm}:SOXL:{WED}:1", at, FRI)
    got = costs.paper_costs(cfg, ledger)
    assert [_arm(got, a)["share_pct"] for a in ("session-decay", "once", "chain")] == [None] * 3
    assert got["highest"] == {"share_pct": _arm(got, "session")["share_pct"], "arms": ["session"]}


def test_with_nothing_sold_there_is_no_highest_share(ledger, cfg):  # noqa: F811
    got = costs.paper_costs(cfg, ledger)
    assert (got["highest"], got["since"], got["quotes"]["lots"], got["quotes"]["width"]) == (
        None,
        None,
        [],
        None,
    )


def test_arms_with_the_same_highest_share_are_both_named(ledger, cfg):  # noqa: F811
    for arm in ("session", "once"):
        _lot(ledger, f"{arm}:SOXL:{WED}:1", arm, "SOXL", 20, 40.0, WED)
        _sell(ledger, f"{arm}:SOXL:{WED}:1", 41.6, FRI)
    assert sorted(costs.paper_costs(cfg, ledger)["highest"]["arms"]) == ["once", "session"]


def test_the_twins_fills_carry_the_width_of_the_quote_and_never_a_zero_for_one_not_recorded(ledger, cfg):  # noqa: F811
    a, b = f"{TWIN}:SOXL:{WED}:1", f"{TWIN}:SOXL:{THU}:1"
    _lot(ledger, a, TWIN, "SOXL", 7, 40.0, WED)
    _quote(ledger, a, "buy", 39.96, 40.0)
    _sell(ledger, a, 41.6, FRI)
    _quote(ledger, a, "sell", 41.6, 41.61)
    _lot(ledger, b, TWIN, "SOXL", 7, 41.0, THU)
    got = costs.paper_costs(cfg, ledger)["quotes"]
    assert got["arm"] == TWIN and got["width"] == {"low": 0.01, "high": 0.04}
    assert [(x["bought_session"], x["buy_width"], x["sell_width"]) for x in got["lots"]] == [
        (THU, None, None),
        (WED, 0.04, 0.01),
    ]


def test_with_no_follower_the_quotes_are_the_arm_live_trades_by(ledger, cfg):  # noqa: F811
    cfg = {**cfg, "arms": {k: v for k, v in cfg["arms"].items() if k != TWIN}}
    _lot(ledger, f"session:SOXL:{WED}:1", "session", "SOXL", 20, 40.0, WED)
    got = costs.paper_costs(cfg, ledger)
    assert (got["twin_arm"], got["quotes"]["arm"], len(got["quotes"]["lots"])) == (None, "session", 1)


def test_the_two_sides_of_the_fees_add_up_to_the_recorded_fee(live, ledger, cfg):  # noqa: F811
    # Ten lots: the buys come to 6.4 cents and the sales to 16.4, which round to 22, and the ledger says 20.
    for n in range(1, 11):
        _pair(live, ledger, WED, n, sold_at=41.6)
    got = costs.live_costs(cfg, live, ledger)
    f = got["fees"]
    assert f["all"] == {"lots": 10, "buys": -0.06, "sales": -0.14, "both": -0.2}
    assert (
        f["all"]["both"]
        == got["sold"]["fees"]
        == sold.live_sold(cfg, live, ledger)["arms"][0]["sold"]["fees"]
    )
    assert f["each"] == {"buys": -0.006, "sales": -0.014, "both": -0.02}


def test_the_sources_add_up_to_every_lot_on_each_side(live, ledger, cfg):  # noqa: F811
    for n in range(1, 6):
        mine, _ = _pair(live, ledger, WED, n, sold_at=41.6)
        if n > 3:
            live.execute("UPDATE ladder_positions SET fees_source = 'modeled' WHERE position_id = ?", (mine,))
    live.commit()
    f = costs.live_costs(cfg, live, ledger)["fees"]
    assert [(p["source"], p["lots"]) for p in f["sources"]] == [("broker", 3), ("schedule", 2)]
    for k in ("buys", "sales", "both"):
        assert round(sum(p[k] for p in f["sources"]), 2) == f["all"][k]
    for p in [*f["sources"], f["all"]]:
        assert round(p["buys"] + p["sales"], 2) == p["both"]


def test_a_side_never_recorded_is_none_and_the_fee_still_stands(live, ledger, cfg):  # noqa: F811
    _pair(live, ledger, WED, 1, sold_at=41.6)
    mine, _ = _pair(live, ledger, WED, 2, sold_at=41.6)
    live.execute(
        "UPDATE ladder_positions SET sell_fees = NULL, fees_source = NULL WHERE position_id = ?", (mine,)
    )
    live.commit()
    f = costs.live_costs(cfg, live, ledger)["fees"]
    assert f["sources"][1] == {"source": None, "lots": 1, "buys": None, "sales": None, "both": -0.02}
    assert f["all"] == {"lots": 2, "buys": None, "sales": None, "both": -0.04} and f["each"] is None


def test_live_with_nothing_sold_has_no_fee_rows(live, ledger, cfg):  # noqa: F811
    _pair(live, ledger, WED)
    got = costs.live_costs(cfg, live, ledger)
    assert got["fees"]["sources"] == [] and got["fees"]["each"] is None and got["share_pct"] is None


def test_fills_at_another_price_are_worth_the_difference_between_the_two_grosses(live, ledger, cfg):  # noqa: F811
    _pair(live, ledger, WED, 1, sold_at=41.6, twin_sold_at=41.6)
    # A cent more paid on seven shares, then an average of 67.5 cents more on the sale.
    _pair(live, ledger, THU, 1, ours=40.01, theirs=40.0, sold_at=42.275, twin_sold_at=41.6)
    got = costs.live_costs(cfg, live, ledger)
    f = got["fills"]
    assert (f["compared"], f["same"], f["buys"], f["sales"]) == (4, 2, 2, 2)
    late, early = f["lots"]
    assert early["buy"] == early["sale"] == {"gap": 0.0, "worth": 0.0}
    assert late["buy"] == {"gap": 0.01, "worth": -0.07} and late["sale"]["gap"] == 0.675
    twin = _arm(costs.paper_costs(cfg, ledger), TWIN)["sold"]["gross"]
    assert f["worth"] == round(got["sold"]["gross"] - twin, 2) == round(sum(x["worth"] for x in f["lots"]), 2)
    assert f["worth"] in (4.65, 4.66) and f["width"] == {"low": 0.02, "high": 0.03}


def test_a_gap_under_a_cent_is_not_the_same_price(live, ledger, cfg):  # noqa: F811
    _pair(live, ledger, WED, 1, ours=40.004, theirs=40.0)
    f = _fills(live, ledger, cfg)
    assert (f["same"], f["lots"][0]["buy"]) == (0, {"gap": 0.004, "worth": -0.03})


def test_two_lots_of_one_session_meet_their_own_step(live, ledger, cfg):  # noqa: F811
    _pair(live, ledger, WED, 2, ours=37.2, theirs=37.2)
    _pair(live, ledger, WED, 1, ours=40.0, theirs=40.0)
    f = _fills(live, ledger, cfg)
    assert (f["compared"], f["same"]) == (2, 2)


def test_two_lots_bought_at_one_moment_are_told_apart_by_their_step(live, ledger, cfg):  # noqa: F811
    _pair(live, ledger, WED, 1)
    _pair(live, ledger, WED, 2)
    assert [x["step"] for x in _fills(live, ledger, cfg)["lots"]] == [2, 1]
    assert sorted(x["step"] for x in costs.paper_costs(cfg, ledger)["quotes"]["lots"]) == [1, 2]


def test_a_twin_that_buys_one_step_twice_in_a_session_loses_neither_lot(live, ledger, cfg):  # noqa: F811
    # A close-reset arm counts its steps from each close, so a session can hold two first steps.
    _pair(live, ledger, WED, 1)
    _lot(ledger, f"{TWIN}:SOXL:{WED}@close:1", TWIN, "SOXL", 7, 38.0, WED)
    f = _fills(live, ledger, cfg)
    assert (f["same"], f["twin_only"], len(f["lots"])) == (1, 1, 2)


def test_a_lot_or_a_sale_only_one_side_has_is_counted_and_compared_with_nothing(live, ledger, cfg):  # noqa: F811
    _pair(live, ledger, WED, 1, sold_at=41.6)
    _lot(live, f"session:SOXL:{THU}:1", "session", "SOXL", 7, 39.0, THU)
    _lot(ledger, f"{TWIN}:SOXL:{FRI}:1", TWIN, "SOXL", 7, 38.0, FRI)
    f = _fills(live, ledger, cfg)
    assert (f["compared"], f["one_sold"], f["live_only"], f["twin_only"]) == (1, 1, 1, 1)
    assert [(x["bought_session"], x["live"] is None, x["twin"] is None) for x in f["lots"]] == [
        (FRI, True, False),
        (THU, False, True),
        (WED, False, False),
    ]
    assert f["lots"][1]["buy_width"] is None and f["lots"][2]["sale"] is None
    assert [x["worth"] for x in f["lots"]] == [None, None, 0.0]


def test_the_twins_lots_from_before_live_started_are_left_out_and_counted(live, ledger, cfg):  # noqa: F811
    _lot(ledger, f"{TWIN}:SOXL:{TUE}:1", TWIN, "SOXL", 7, 41.0, TUE)
    _pair(live, ledger, WED)
    f = _fills(live, ledger, cfg)
    assert f["from"] == WED and f["earlier"] == {"live": 0, "twin": 1} and len(f["lots"]) == 1
    assert f["from"] == arms.live_arms(cfg, live, ledger)["beside"]["from"]


def test_lives_lots_from_before_its_twin_ran_are_left_out_and_counted(live, ledger, cfg):  # noqa: F811
    _lot(live, f"session:SOXL:{TUE}:1", "session", "SOXL", 7, 41.0, TUE)
    _pair(live, ledger, WED)
    f = _fills(live, ledger, cfg)
    assert f["from"] == WED and f["earlier"] == {"live": 1, "twin": 0} and f["live_only"] == 0


def test_a_twin_lot_on_a_fund_live_never_trades_is_on_neither_side(live, ledger, cfg):  # noqa: F811
    _pair(live, ledger, WED)
    _lot(ledger, f"{TWIN}:QLD:{WED}:1", TWIN, "QLD", 7, 41.0, WED)
    assert _fills(live, ledger, cfg)["twin_only"] == 0


def test_a_lot_restated_for_a_split_is_shown_and_not_compared(live, ledger, cfg):  # noqa: F811
    mine, _ = _pair(live, ledger, WED, theirs=40.0, twin_sold_at=41.6)
    split = {"symbol": "SOXL", "ex_date": THU, "to_shares": 2, "for_shares": 1, "shares_before": 7}
    split |= {"shares_after": 14, "price_before": 40.0, "price_after": 20.0}
    live_db.apply_lot_split(live, mine, {"quantity": 14, "buy_price": 20.0}, split)
    f = _fills(live, ledger, cfg)
    assert (f["split"], f["compared"], f["worth"]) == (1, 0, 0.0) and f["lots"][0]["buy"] is None
    assert f["one_sold"] == 0


def test_there_is_no_comparison_until_live_has_started(live, ledger, cfg):  # noqa: F811
    _lot(ledger, f"{TWIN}:SOXL:{WED}:1", TWIN, "SOXL", 7, 41.0, WED)
    assert _fills(live, ledger, cfg) is None


def test_the_verb_reads_both_ledgers_and_live_needs_paper(tmp_path, capsys, live, ledger, cfg, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cli, "load_config", lambda *a: cfg)
    _pair(live, ledger, WED, sold_at=41.6)
    db = ["--db", str(tmp_path / "paper_trades.db")]
    path = ledger.execute("PRAGMA database_list").fetchone()[2]
    db[1] = path
    assert cli.main([*db, "costs"]) == 0 and json.loads(capsys.readouterr().out)["mode"] == "paper"
    beside = ["--live", "--live-db", str(tmp_path / "live_trades.db")]
    assert cli.main([*db, "costs", *beside]) == 0
    assert json.loads(capsys.readouterr().out)["fills"]["compared"] == 1
    assert costs.live_costs(cfg, live, None)["ok"] is False
