"""The marks held lots are worth now: paper's own record for both ledgers, and the overnight bid."""

from datetime import date

from cherrypick.ladder import analytics, rules

MON, TUE = "2026-11-23", "2026-11-24"


def _lot(conn, pid, arm, *, qty, buy, bought, sold=None, sell=None, symbol="TQQQ"):
    m = rules.money(qty, buy, sell) if sold else {"entry_value": round(-qty * buy, 2)}
    conn.execute(
        "INSERT INTO ladder_positions (position_id, arm, symbol, entry_rule, target_rule, quantity, "
        "buy_level, buy_price, buy_session, buy_time, status, sell_price, sell_session, entry_value, "
        "exit_value, gross_pnl, fees, settlement, slippage, net_pnl) "
        "VALUES (?, ?, ?, 'once', 'fixed', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            pid,
            arm,
            symbol,
            qty,
            buy,
            buy,
            bought,
            bought + "T10:00:00-05:00",
            "closed" if sold else "open",
            sell,
            sold,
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


def _tick(conn, day, bid, *, symbol="TQQQ", hhmm="19:59", status="ok"):
    conn.execute(
        "INSERT INTO ladder_snapshots (ts, trade_date, symbol, kind, status, bid, ask) "
        "VALUES (?, ?, ?, 'tick', ?, ?, ?)",
        (f"{day}T{hhmm}:00-05:00", day, symbol, status, bid, None if bid is None else bid + 0.02),
    )
    conn.commit()


# --------------------------------------------------------------------------- the live book, marked from paper
def _live(tmp_path):
    from cherrypick.ladder import live_db

    return live_db.connect(str(tmp_path / "live_trades.db"))


def test_the_live_summary_marks_held_lots_at_papers_latest_recorded_bid(ledger, tmp_path):
    live = _live(tmp_path)
    won = _lot(
        live, "session:SOXL:1", "session", qty=7, buy=34.18, bought=MON, sold=TUE, sell=35.55, symbol="SOXL"
    )
    _lot(live, "session:SOXL:2", "session", qty=7, buy=33.03, bought=TUE, symbol="SOXL")
    _tick(ledger, MON, 34.0, symbol="SOXL")
    _tick(ledger, TUE, 33.10, symbol="SOXL", hhmm="12:00")
    _tick(ledger, TUE, 33.19, symbol="SOXL")
    _tick(ledger, TUE, None, symbol="SOXL", hhmm="19:59", status="no_fresh_quote")  # not a mark
    out = analytics.live_summary(live, ledger, today=date.fromisoformat(TUE))
    a = out["arms"]["session"]
    assert a["closed"] == 1 and a["net_pnl"] == won["net_pnl"]
    assert a["open"] == 1 and a["unmarked"] == 0
    assert a["open_marked"] == round(7 * 33.19, 2)
    assert a["unrealised_at_bid"] == round(7 * 33.19 - 7 * 33.03, 2)
    assert out["marks"]["SOXL"] == {"bid": 33.19, "at": f"{TUE}T19:59:00-05:00", "source": "session"}
    (lot,) = out["open_lots"]
    assert lot == {
        "position_id": "session:SOXL:2",
        "symbol": "SOXL",
        "bid": 33.19,
        "at": f"{TUE}T19:59:00-05:00",
        "source": "session",
        "value_at_bid": round(7 * 33.19, 2),
        "change_at_bid": round(7 * 33.19 - 7 * 33.03, 2),
    }


def test_a_live_lot_with_no_recorded_bid_is_unmarked_never_a_loss(ledger, tmp_path):
    live = _live(tmp_path)
    _lot(live, "session:SOXL:1", "session", qty=7, buy=33.03, bought=TUE, symbol="SOXL")
    _lot(live, "session:TQQQ:1", "session", qty=5, buy=46.0, bought=TUE)
    _tick(ledger, TUE, 33.19, symbol="SOXL")
    a = analytics.live_summary(live, ledger, today=date.fromisoformat(TUE))["arms"]["session"]
    assert a["open"] == 2 and a["unmarked"] == 1
    assert a["unrealised_at_bid"] is None and a["open_marked"] is None
    lots = {x["symbol"]: x for x in analytics.live_summary(live, ledger)["open_lots"]}
    assert lots["TQQQ"]["bid"] is None and lots["TQQQ"]["value_at_bid"] is None
    assert lots["TQQQ"]["change_at_bid"] is None
    # No paper ledger at all: every held lot is unmarked.
    a = analytics.live_summary(live, None)["arms"]["session"]
    assert a["unmarked"] == 2 and a["unrealised_at_bid"] is None


# --------------------------------------------------------------------------- off-session: the overnight bid
NIGHT = f"{TUE}T23:40:00-05:00"  # a quote's time, after Tuesday's last recorded tick
REC = {"bid": 33.19, "at": f"{TUE}T19:59:00-05:00"}


def test_off_session_a_fresh_quote_newer_than_the_record_is_the_mark():
    m = analytics.overlay_mark(REC, {"bid": 34.02, "at": NIGHT}, in_session=False)
    assert m == {"bid": 34.02, "at": NIGHT, "source": "overnight"}


def test_in_session_the_recorded_bid_stands_even_with_a_fresh_quote():
    m = analytics.overlay_mark(REC, {"bid": 34.02, "at": NIGHT}, in_session=True)
    assert m == {**REC, "source": "session"}


def test_no_quote_or_an_older_one_leaves_the_recorded_bid_and_its_own_time():
    assert analytics.overlay_mark(REC, None, in_session=False) == {**REC, "source": "session"}
    older = {"bid": 34.02, "at": f"{TUE}T19:58:00-05:00"}
    assert analytics.overlay_mark(REC, older, in_session=False) == {**REC, "source": "session"}
    zero = {"bid": 0.0, "at": NIGHT}
    assert analytics.overlay_mark(REC, zero, in_session=False) == {**REC, "source": "session"}


def test_no_quote_and_no_record_is_unmarked_never_zero():
    assert analytics.overlay_mark(None, None, in_session=False) is None
    assert analytics.overlay_mark(None, {"bid": 0.0, "at": NIGHT}, in_session=False) is None
    # A quote with nothing recorded is still a mark off-session.
    assert analytics.overlay_mark(None, {"bid": 34.0, "at": NIGHT}, in_session=False)["source"] == "overnight"


def test_the_live_summary_marks_at_the_overnight_bid_per_fund(ledger, tmp_path):
    live = _live(tmp_path)
    _lot(live, "session:SOXL:1", "session", qty=7, buy=33.03, bought=TUE, symbol="SOXL")
    _lot(live, "session:TQQQ:1", "session", qty=5, buy=46.01, bought=TUE)
    _tick(ledger, TUE, 33.19, symbol="SOXL")
    _tick(ledger, TUE, 46.50)
    quotes = {"SOXL": {"bid": 34.02, "at": NIGHT}}  # TQQQ has no fresh quote: it stays at the session bid
    out = analytics.live_summary(live, ledger, today=date.fromisoformat(TUE), quotes=quotes, in_session=False)
    lots = {x["symbol"]: x for x in out["open_lots"]}
    assert (
        lots["SOXL"]["source"] == "overnight" and lots["SOXL"]["bid"] == 34.02 and lots["SOXL"]["at"] == NIGHT
    )
    assert lots["SOXL"]["value_at_bid"] == round(7 * 34.02, 2)
    assert lots["TQQQ"]["source"] == "session" and lots["TQQQ"]["bid"] == 46.50
    assert out["marks"]["SOXL"]["source"] == "overnight" and out["marks"]["TQQQ"]["source"] == "session"
    a = out["arms"]["session"]
    assert a["unrealised_at_bid"] == round(sum(x["change_at_bid"] for x in out["open_lots"]), 2)
    assert a["open_marked"] == round(sum(x["value_at_bid"] for x in out["open_lots"]), 2)
    # In session the same quote changes nothing.
    same = analytics.live_summary(live, ledger, today=date.fromisoformat(TUE), quotes=quotes, in_session=True)
    assert {x["source"] for x in same["open_lots"]} == {"session"}


def test_the_paper_summary_marks_each_open_lot_and_its_rows_add_up(ledger):
    _lot(ledger, "once:SOXL:1", "once", qty=7, buy=33.033, bought=TUE, symbol="SOXL")
    _lot(ledger, "once:SOXL:2", "once", qty=3, buy=32.517, bought=TUE, symbol="SOXL")
    _lot(ledger, "once:TQQQ:1", "once", qty=5, buy=46.011, bought=TUE)
    ledger.execute(
        "UPDATE ladder_positions SET last_bid = 33.19, last_mark_time = ? WHERE symbol = 'SOXL'", (REC["at"],)
    )
    ledger.execute(
        "UPDATE ladder_positions SET last_bid = 46.5, last_mark_time = ? WHERE symbol = 'TQQQ'", (REC["at"],)
    )
    ledger.commit()
    for in_session, quotes in ((True, {}), (False, {"SOXL": {"bid": 34.027, "at": NIGHT}})):
        out = analytics.summary(ledger, today=date.fromisoformat(TUE), quotes=quotes, in_session=in_session)
        lots = {x["position_id"]: x for x in out["open_lots"]}
        assert len(lots) == 3
        want = "overnight" if quotes else "session"
        assert lots["once:SOXL:1"]["source"] == want and lots["once:TQQQ:1"]["source"] == "session"
        a = out["arms"]["once"]
        assert a["unrealised_at_bid"] == round(sum(x["change_at_bid"] for x in lots.values()), 2)
        assert a["open_marked"] == round(sum(x["value_at_bid"] for x in lots.values()), 2)
        assert out["marks"]["SOXL"]["source"] == want


def test_a_paper_lot_with_no_recorded_bid_is_unmarked_never_a_loss(ledger):
    _lot(ledger, "once:SOXL:1", "once", qty=7, buy=33.03, bought=TUE, symbol="SOXL")
    out = analytics.summary(ledger, today=date.fromisoformat(TUE))
    (lot,) = out["open_lots"]
    assert lot["bid"] is None and lot["value_at_bid"] is None and lot["source"] is None
    a = out["arms"]["once"]
    assert (a["open"], a["unmarked"]) == (1, 1)
    assert a["unrealised_at_bid"] is None and a["open_marked"] is None
