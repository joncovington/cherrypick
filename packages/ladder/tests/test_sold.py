"""sold: every sold lot, its arm's sums, and the price while it was held."""

import json

import pytest
from test_held import LIVE, _arm, _lot, _tick

from cherrypick.ladder import cli, day, held, live_db, rules, sold

TODAY = "2026-11-25"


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


def _sell(conn, pid, price, on, *, at="15:00", reason="target_gain", **live_cols):
    r = conn.execute("SELECT * FROM ladder_positions WHERE position_id = ?", (pid,)).fetchone()
    m = rules.money(r["quantity"], r["buy_price"], price)
    cols = {
        "status": "closed",
        "sell_price": price,
        "sell_session": on,
        "sell_time": f"{on}T{at}:00-05:00",
        "exit_reason": reason,
        "hold_days": (sold.held.date.fromisoformat(on) - sold.held.date.fromisoformat(r["buy_session"])).days,
        "exit_value": round(r["quantity"] * price, 2),
        "gross_pnl": m["gross_pnl"],
        "fees": m["fees"],
        "settlement": 0.0,
        "slippage": 0.0,
        "net_pnl": m["net_pnl"],
        "net_pct": 1.0,
        **live_cols,
    }
    conn.execute(
        f"UPDATE ladder_positions SET {', '.join(f'{c} = ?' for c in cols)} WHERE position_id = ?",
        (*cols.values(), pid),
    )
    conn.commit()


def _seed(conn, arm="session"):
    _lot(conn, "a", arm, "SOXL", 20, 40.0, "2026-11-02")
    _sell(conn, "a", 41.6, "2026-11-21")
    _lot(conn, "b", arm, "SOXL", 20, 38.0, "2026-11-20")
    _sell(conn, "b", 39.52, "2026-11-24")
    _lot(conn, "c", arm, "TQQQ", 10, 80.0, TODAY, bid=75.0)


def test_the_rows_add_up_to_the_arm_and_each_row_adds_up_across(ledger, cfg):
    _seed(ledger)
    out = sold.paper_sold(cfg, ledger)
    a = _arm(out, "session")
    assert [r["position_id"] for r in out["lots"]] == ["b", "a"]  # newest sale first
    for key in ("entry", "exit", "gross", "fees", "settlement", "slippage", "net"):
        assert a["sold"][key] == round(sum(r[key] for r in out["lots"]), 2)
    for r in [*out["lots"], a["sold"]]:
        assert r["gross"] == round(r["entry"] + r["exit"], 2)
        assert r["net"] == round(r["gross"] + r["fees"] + r["settlement"] + r["slippage"], 2)
        assert r["entry"] < 0 < r["exit"] and r["fees"] < 0
    assert (a["sold"]["lots"], a["sold"]["bands"], a["sold"]["longest_days"]) == (2, [0, 1, 0, 1], 19)
    assert (a["open"]["bands"], a["open"]["oldest_days"]) == ([1, 0, 0, 0], 0)


def test_net_per_lot_is_the_arms_net_over_its_lots_and_none_where_there_is_none(ledger, cfg):
    _seed(ledger)
    a = _arm(sold.paper_sold(cfg, ledger), "session")["sold"]
    assert a["per_lot"] == round(a["net"] / 2, 2) > 0
    assert _arm(sold.paper_sold(cfg, ledger), "once")["sold"]["per_lot"] is None  # sold none
    ledger.execute("UPDATE ladder_positions SET net_pnl = NULL WHERE position_id = 'a'")
    assert _arm(sold.paper_sold(cfg, ledger), "session")["sold"]["per_lot"] is None  # a net not recorded


def test_the_day_bands_take_both_their_ends():
    assert sold._bands([0, 1, 4, 5, 18, 19, 400, None]) == [1, 2, 2, 2]


def test_only_a_schedule_fee_is_counted_as_one(live, ledger, cfg):
    for pid, source in (("a", "broker"), ("b", "broker"), ("c", "modeled")):
        _lot(live, pid, "session", "SOXL", 10, 40.0, "2026-11-20")
        _sell(live, pid, 41.6, "2026-11-23", buy_fees=0.01, sell_fees=0.02, fees_source=source)
    assert sold.live_sold(cfg, live, ledger)["arms"][0]["sold"]["on_schedule_fee"] == 1


def test_the_total_is_the_today_tabs_total_and_the_open_side_is_the_open_lots_tabs(ledger, cfg):
    _seed(ledger)
    a = _arm(sold.paper_sold(cfg, ledger), "session")
    book = _arm(held.paper_held(cfg, ledger), "session")["book"]
    assert a["open"]["net"] == book["net"] and a["open"]["mark"] == book["mark"]
    assert a["total"] == round(a["sold"]["net"] + book["net"], 2)
    # The day's read marks at that session's last recorded bid: the same 75.00 here.
    _tick(ledger, TODAY, "14:40", 75.0, symbol="TQQQ")
    assert a["total"] == _arm(day.paper_day(cfg, ledger, TODAY), "session")["book"]["total"]


def test_an_open_lot_at_an_overnight_bid_says_so_with_its_time(ledger, cfg):
    _seed(ledger)
    assert _arm(sold.paper_sold(cfg, ledger), "session")["open"]["overnight"] is None
    quotes = {"TQQQ": {"bid": 76.5, "at": f"{TODAY}T21:30:00-05:00"}}
    a = _arm(sold.paper_sold(cfg, ledger, quotes=quotes, in_session=False), "session")
    assert a["open"]["overnight"] == {"date": TODAY, "time": "21:30"} and a["open"]["worth"] == 765.0
    # A fund it is not looking at does not count.
    out = sold.paper_sold(cfg, ledger, quotes=quotes, in_session=False, fund="SOXL")
    assert _arm(out, "session")["open"]["overnight"] is None


def test_a_range_of_days_is_what_sold_in_it_with_no_open_lots_and_no_total(ledger, cfg):
    _seed(ledger)
    for asked in ({"date_from": "2026-11-24"}, {"date_from": "2026-11-24", "date_to": "2026-11-24"}):
        out = sold.paper_sold(cfg, ledger, **asked)
        a = _arm(out, "session")
        assert [r["position_id"] for r in out["lots"]] == ["b"]
        assert a["open"] is None and a["total"] is None and a["sold"]["net"] == out["lots"][0]["net"]
    early = sold.paper_sold(cfg, ledger, date_to="2026-11-23")
    assert [r["position_id"] for r in early["lots"]] == ["a"]


def test_a_fund_narrows_the_sold_and_the_open_lots_and_keeps_the_total(ledger, cfg):
    _seed(ledger)
    soxl = _arm(sold.paper_sold(cfg, ledger, fund="SOXL"), "session")
    tqqq = _arm(sold.paper_sold(cfg, ledger, fund="TQQQ"), "session")
    both = _arm(sold.paper_sold(cfg, ledger), "session")
    assert (soxl["sold"]["lots"], soxl["open"]["open"]) == (2, 0)
    assert (tqqq["sold"]["lots"], tqqq["open"]["open"]) == (0, 1)
    assert both["total"] == round(soxl["total"] + tqqq["total"], 2)
    assert sold.paper_sold(cfg, ledger, fund="SOXL")["funds"] == ["SOXL", "TQQQ"]


def test_an_open_lot_with_no_price_leaves_the_total_unknown(ledger, cfg):
    _seed(ledger)
    _lot(ledger, "d", "session", "SOXL", 5, 41.0, TODAY)
    a = _arm(sold.paper_sold(cfg, ledger), "session")
    assert a["open"]["unmarked"] == 1 and a["total"] is None and a["sold"]["net"] is not None


def test_arms_that_sold_one_fill_share_its_name_whatever_their_size(ledger, cfg):
    _lot(ledger, "a", "session", "SOXL", 20, 40.0, "2026-11-20")
    _lot(ledger, "b", "live-shadow", "SOXL", 5, 40.0, "2026-11-20")
    _lot(ledger, "c", "once", "SOXL", 20, 40.0, "2026-11-20")
    for pid, at in (("a", "15:00"), ("b", "15:00"), ("c", "15:01")):
        _sell(ledger, pid, 41.6, "2026-11-24", at=at)
    fill = {r["position_id"]: r["fill"] for r in sold.paper_sold(cfg, ledger)["lots"]}
    assert fill["a"] == fill["b"] != fill["c"]


def test_an_arm_switched_off_is_listed_while_its_lots_are_on_record(ledger, cfg):
    _lot(ledger, "a", "gone", "SOXL", 20, 40.0, "2026-11-20")
    _sell(ledger, "a", 41.6, "2026-11-24")
    a = _arm(sold.paper_sold(cfg, ledger), "gone")
    assert a["enabled"] is False and a["sold"]["lots"] == 1 and a["total"] == a["sold"]["net"]


def test_an_unrecorded_fee_makes_the_sums_unknown_never_zero(ledger, cfg):
    _seed(ledger)
    ledger.execute("UPDATE ladder_positions SET fees = NULL, net_pnl = NULL WHERE position_id = 'a'")
    a = _arm(sold.paper_sold(cfg, ledger), "session")
    assert a["sold"]["fees"] is None and a["sold"]["net"] is None and a["total"] is None
    assert a["sold"]["gross"] is not None


def test_live_is_one_book_and_says_whose_fee_each_lot_carries(live, ledger, cfg):
    _lot(live, "a", "session", "SOXL", 5, 40.0, "2026-11-20")
    _sell(live, "a", 41.6, "2026-11-23", buy_fees=0.01, sell_fees=0.02, fees_source="broker", fees=0.03)
    _lot(live, "b", "once", "SOXL", 5, 38.0, "2026-11-23")
    _sell(live, "b", 39.52, "2026-11-24", buy_fees=0.0, sell_fees=0.02, fees_source="modeled")
    out = sold.live_sold(cfg, live, ledger)
    (a,) = out["arms"]
    assert (out["mode"], a["arm"], a["sold"]["lots"], a["sold"]["on_schedule_fee"]) == (
        "live",
        "session",
        2,
        1,
    )
    row = next(r for r in out["lots"] if r["position_id"] == "a")
    assert (row["buy_fees"], row["sell_fees"], row["fees"]) == (-0.01, -0.02, -0.03)
    assert a["total"] == a["sold"]["net"]


def test_the_path_runs_from_the_buy_to_the_sale_and_keeps_its_lowest(ledger):
    _lot(ledger, "a", "session", "SOXL", 20, 40.0, "2026-11-20")  # bought 10:00
    _sell(ledger, "a", 41.6, "2026-11-23", at="11:00")
    _tick(ledger, "2026-11-20", "09:59", 30.0)  # before the buy
    _tick(ledger, "2026-11-23", "11:01", 31.0)  # after the sale
    _tick(ledger, "2026-11-20", "10:30", 33.0, symbol="TQQQ")
    for i in range(300):
        _tick(ledger, "2026-11-20", f"{10 + i // 60:02d}:{i % 60:02d}", 36.0 if i == 157 else 39.0)
    _tick(ledger, "2026-11-23", "10:59", 41.5)
    out = sold.lot_path(ledger, "a", prices=ledger)
    bids = [p["bid"] for p in out["points"]]
    assert len(bids) <= sold.PATH_POINTS + 2 and min(bids) == 36.0 and bids[-1] == 41.5
    assert out["low"] == {"price": 36.0, "date": "2026-11-20", "time": "12:37", "mark": -80.0}


def test_a_live_lot_reads_papers_prices_from_its_last_split(live, ledger):
    _lot(live, "a", "session", "SOXL", 20, 40.0, "2026-11-20")
    _sell(live, "a", 41.6, "2026-11-24")
    _tick(ledger, "2026-11-20", "11:00", 80.0)
    _tick(ledger, "2026-11-23", "11:00", 39.0)
    assert len(sold.lot_path(live, "a", prices=ledger)["points"]) == 2
    live.execute(
        "INSERT INTO ladder_lot_splits (position_id, symbol, ex_date, to_shares, for_shares, shares_before, "
        "shares_after, price_before, price_after, applied_at) "
        "VALUES ('a', 'SOXL', '2026-11-23', 2, 1, 10, 20, 80, 40, 'x')"
    )
    out = sold.lot_path(live, "a", prices=ledger)
    assert (out["split"], [p["bid"] for p in out["points"]]) == ("2026-11-23", [39.0])
    assert sold.lot_path(live, "a", prices=None)["low"] is None


def test_the_commands_print_both_ledgers_and_refuse_a_lot_never_sold(ledger, live, cfg, tmp_path, capsys):
    _seed(ledger)
    _lot(live, "z", "session", "SOXL", 5, 40.0, "2026-11-20")
    _sell(live, "z", 41.6, "2026-11-23")
    path = tmp_path / "ladder.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    base = ["--config", str(path), "--db", str(tmp_path / "paper_trades.db")]
    on_live = ["--live", "--live-db", str(tmp_path / "live_trades.db")]

    def run(*argv):
        cli.main([*base, *argv])
        return json.loads(capsys.readouterr().out)

    assert run("sold", "--from", "2026-11-24", "--fund", "SOXL")["lots"][0]["position_id"] == "b"
    assert run("sold", *on_live)["lots"][0]["position_id"] == "z"
    assert run("sold-lot", "--id", "a")["ok"] and run("sold-lot", "--id", "z", *on_live)["ok"]
    assert run("sold-lot", "--id", "c") == {"ok": False, "error": "no such sold lot"}  # still open
