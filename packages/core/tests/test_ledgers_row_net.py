"""`ledgers.ROW_NET`: the per-schema net rule over one raw row, for surfaces that show one trade.

MEIC's and earnings' `pnl` columns are GROSS; the trade notifier printed them under "P&L" until
2026-10-12. Its exit cards now call this table, so it must answer for every schema a reader does.
"""

import sqlite3

import pytest

from cherrypick.core import ledgers


def _row(**cols):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    return conn.execute("SELECT " + ", ".join(f"? AS {k}" for k in cols), tuple(cols.values())).fetchone()


def test_every_closed_reader_schema_has_a_row_net_rule():
    assert set(ledgers.ROW_NET) == set(ledgers.READERS)


def test_meic_net_is_pnl_less_fees_and_earnings_less_both_cost_legs():
    assert ledgers.ROW_NET["meic_ic"](_row(pnl=100.0, fees=7.5)) == pytest.approx(92.5)
    assert ledgers.ROW_NET["earnings"](_row(pnl=50.0, entry_cost=6.0, exit_cost=4.0)) == pytest.approx(40.0)
    assert ledgers.ROW_NET["bwb_132"](_row(gross_pnl=10.0, fees=None)) == pytest.approx(10.0)


def test_an_unrecorded_gross_is_none_not_minus_the_fees():
    assert ledgers.ROW_NET["meic_ic"](_row(pnl=None, fees=3.0)) is None
    assert ledgers.ROW_NET["contango_etf"](_row(net_pnl=None)) is None


def test_the_meic_reader_agrees_with_the_row_rule():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE ic_trades (id INTEGER PRIMARY KEY, symbol TEXT, risk_profile TEXT, pnl REAL, "
        "fees REAL, exit_time TEXT)"
    )
    conn.execute("INSERT INTO ic_trades VALUES (1, 'SPX', 'control', 100.0, 7.5, '2026-10-09 16:00:00')")
    # A closed row with no fees recorded: n/r in the reader, so n/r on the card too.
    conn.execute("INSERT INTO ic_trades VALUES (2, 'SPX', 'control', 100.0, NULL, '2026-10-09 16:00:00')")
    recs = ledgers.READERS["meic_ic"](conn)
    rows = conn.execute("SELECT * FROM ic_trades ORDER BY id").fetchall()
    assert len(recs) == 2
    assert sorted((r["net_pnl"] is None, r["net_pnl"]) for r in recs) == sorted(
        (ledgers.ROW_NET["meic_ic"](r) is None, ledgers.ROW_NET["meic_ic"](r)) for r in rows
    )
    assert ledgers.ROW_NET["meic_ic"](rows[1]) is None


def _meic_db(mode):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE ic_trades (id INTEGER PRIMARY KEY, ic_order_id TEXT, symbol TEXT, risk_profile TEXT,"
        " pnl REAL, fees REAL, exit_time TEXT, quantity INTEGER, put_strike REAL, call_strike REAL,"
        " wing_width REAL, net_credit REAL, settle_underlying REAL, execution_mode TEXT)"
    )
    conn.execute("CREATE TABLE ic_spread_legs (ic_order_id TEXT, side TEXT, status TEXT, exit_time TEXT)")
    arm = "live" if mode == "live" else "control"
    for i, (oid, fee) in enumerate((("A", None), ("B", 9.0), ("C", None)), start=1):
        conn.execute(
            "INSERT INTO ic_trades VALUES (?, ?, 'SPX', ?, 100.0, ?, '2026-12-01 16:00:00', 1,"
            " 5900, 6100, 10, 1.5, 6000, ?)",
            (i, oid, arm, fee, mode),
        )
    for oid in ("A", "B"):
        conn.executemany(
            "INSERT INTO ic_spread_legs VALUES (?, ?, 'expired', NULL)", [(oid, "put"), (oid, "call")]
        )
    # C has no legs record: it cannot be priced and stays n/r.
    return conn


@pytest.mark.parametrize("mode", ["paper", "live"])
def test_a_fee_less_meic_row_is_filled_and_only_a_live_one_says_so(mode):
    conn = _meic_db(mode)
    recs = {r["position_id"]: r for r in ledgers.READERS["meic_ic"](conn)}
    open_fee = round(ledgers.core_fees.ic_open_fee("SPX", 1, ndigits=4), 2)
    assert recs["A"]["cost"] == pytest.approx(open_fee)
    assert recs["A"]["net_pnl"] == pytest.approx(100.0 - open_fee)
    assert recs["A"]["fee_estimated"] is (mode == "live")
    # A recorded fee is the broker's (or the engine's) and is never replaced.
    assert recs["B"]["net_pnl"] == pytest.approx(91.0) and recs["B"]["fee_estimated"] is False
    assert recs["C"]["net_pnl"] is None and recs["C"]["fee_estimated"] is False


def test_row_net_agrees_with_the_reader_on_a_filled_row():
    conn = _meic_db("live")
    recs = {r["position_id"]: r for r in ledgers.READERS["meic_ic"](conn)}
    raw = dict(conn.execute("SELECT * FROM ic_trades WHERE ic_order_id = 'A'").fetchone())
    raw["fee_fill"] = ledgers.meic_fee_fill(conn, "A")
    assert ledgers.ROW_NET["meic_ic"](raw) == pytest.approx(recs["A"]["net_pnl"])
    assert ledgers.row_kinds("meic_ic", raw) == ["fee_estimated"]
    assert ledgers.row_kinds("meic_ic", {**raw, "execution_mode": "paper", "risk_profile": "x"}) == []


def test_an_earnings_row_with_a_missing_cost_side_is_filled_from_the_fee_schedule():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE trades (order_id TEXT, symbol TEXT, arm TEXT, strategy TEXT, pnl REAL,"
        " entry_cost REAL, exit_cost REAL, closed_at REAL, legs_json TEXT, quantity INTEGER)"
    )
    legs = '[{"action": "SELL"}, {"action": "SELL"}, {"action": "BUY"}, {"action": "BUY"}]'
    conn.execute(
        "INSERT INTO trades VALUES ('a', 'AAPL', 'default', 'iron_fly', 80.0, 5.0, NULL, 1.7e9, ?, 2)",
        (legs,),
    )
    conn.execute(
        "INSERT INTO trades VALUES ('b', 'AAPL', 'default', 'iron_fly', 80.0, 5.0, NULL, 1.7e9, NULL, 2)"
    )
    recs = {
        r["position_id"] if "position_id" in r else i: r
        for i, r in enumerate(ledgers.READERS["earnings"](conn))
    }
    exit_fee = ledgers.core_fees.apply_exit_costs(
        {"order": {"legs": [{}] * 4}}, [{"bid": 0.0, "ask": 0.0}] * 4, 2, {}, symbol="AAPL"
    )["total_cost"]
    nets = sorted((r["net_pnl"] is None, r["net_pnl"] or 0) for r in recs.values())
    assert nets == [(False, pytest.approx(75.0 - exit_fee)), (True, 0)]
    assert not any(r.get("fee_estimated") for r in recs.values())
    rows = conn.execute("SELECT * FROM trades ORDER BY order_id").fetchall()
    assert ledgers.ROW_NET["earnings"](rows[0]) == pytest.approx(75.0 - exit_fee)
    assert ledgers.ROW_NET["earnings"](rows[1]) is None


def test_calibration_scores_a_filled_paper_row_and_leaves_an_unpriceable_one_unscored():
    from cherrypick.core.metrics import calibration_reading, first_unscored

    recs = ledgers.READERS["meic_ic"](_meic_db("paper"))
    reading = calibration_reading(recs)
    assert reading["unscored"] == 1  # C, with no legs record; A is filled and scored
    assert first_unscored(recs)["records"] == 1


def test_an_earnings_exit_at_expiry_is_not_filled_from_the_close_schedule():
    # Expiry pays settlement per ITM leg, not the close schedule: that side stays n/r.
    legs = '[{"action": "SELL"}, {"action": "BUY"}]'
    row = {"symbol": "AAPL", "pnl": 80.0, "entry_cost": 2.0, "exit_cost": None, "legs_json": legs,
           "quantity": 1, "exit_reason": "expired"}  # fmt: skip
    assert ledgers.earnings_costs(row) == (2.0, None)
    assert ledgers.earnings_costs({**row, "exit_reason": "profit_target"})[1] is not None


def test_a_meic_condor_settled_after_midnight_stays_in_the_session_it_traded():
    # Live trade 14 (2026-11-02) had its settlement written at 00:39 the next day; dated by its exit
    # it fell into 11-03 and two sessions read as one.
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE ic_trades (id INTEGER PRIMARY KEY, trade_date TEXT, symbol TEXT, risk_profile TEXT,"
        " pnl REAL, fees REAL, exit_time TEXT)"
    )
    ins = "INSERT INTO ic_trades VALUES (?, ?, 'SPX', 'a', ?, 8.32, ?)"
    conn.execute(ins, (1, "2026-11-02", -535, "2026-11-03 00:39:36-05:00"))
    conn.execute(ins, (2, "2026-11-03", -205, "2026-11-03 16:20:25-05:00"))
    recs = ledgers.READERS["meic_ic"](conn)
    assert sorted(r["session"] for r in recs) == ["2026-11-02", "2026-11-03"]
    one = ledgers.READERS["meic_ic"](conn, "2026-11-02", "2026-11-02")
    assert [r["session"] for r in one] == ["2026-11-02"]
