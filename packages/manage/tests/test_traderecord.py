"""Trade records: origin, grouping, risk at entry and money (traderecord.py). Synthetic rows only."""

from __future__ import annotations

import json

from cherrypick.manage import traderecord as tr

_n = iter(range(1, 10_000))


def row(
    sym,
    action,
    qty,
    price,
    *,
    oid=None,
    at="2026-03-02T15:00:00Z",
    sub=None,
    ttype="Trade",
    und=None,
    fee=0.5,
    inst="Equity Option",
):
    value = round(price * qty * (100 if inst == "Equity Option" else 1), 2)
    value = value if str(action or sub or "").startswith("Sell") else -value
    if sub in tr.CASH_ONLY or sub == "Expiration":
        value = price
    return {
        "id": next(_n),
        "order_id": oid,
        "executed_at": at,
        "transaction_type": ttype,
        "transaction_sub_type": sub or action,
        "action": action if ttype == "Trade" else None,
        "symbol": sym,
        "underlying_symbol": und or sym.split(" ")[0],
        "instrument_type": inst,
        "quantity": str(qty),
        "price": str(price),
        "value": str(value),
        "net_value": str(round(value - fee, 2)),
    }


def opt(root, exp, right, strike):
    return f"{root:<6}{exp}{right}{int(strike * 1000):08d}"


P100, P95 = opt("AAA", "260320", "P", 100), opt("AAA", "260320", "P", 95)
C110, C115 = opt("AAA", "260320", "C", 110), opt("AAA", "260320", "C", 115)


def credit_spread(oid, at="2026-03-02T15:00:00Z", credit=1.5):
    return [
        row(P100, "Sell to Open", 1, credit + 1.0, oid=oid, at=at),
        row(P95, "Buy to Open", 1, 1.0, oid=oid, at=at),
    ]


def close_spread(oid, at="2026-03-05T15:00:00Z", debit=0.5):
    return [
        row(P100, "Buy to Close", 1, debit + 0.2, oid=oid, at=at),
        row(P95, "Sell to Close", 1, 0.2, oid=oid, at=at),
    ]


def build(rows, ledger=None, ira=True, closes=None):
    return tr.build(rows, ledger, account="main-0001", ira=ira, entry_closes=closes)


def test_a_hand_credit_spread_records_risk_net_and_return():
    b = build(credit_spread(1) + close_spread(2))
    (rec,) = b["records"]
    assert rec["origin"] == "hand" and rec["shape"] == "credit spread" and rec["kind"] == "credit"
    assert rec["entry_cash"] == 150.0 and rec["risk"] == 350.0
    assert rec["gross"] == 100.0 and rec["fees"] == 2.0 and rec["settlement"] == 0.0
    assert rec["net"] == rec["gross"] - rec["fees"] - rec["settlement"] == 98.0
    assert rec["return_on_risk"] == round(98.0 / 350.0, 4)


def test_origin_is_the_ledgers_word():
    ledger = {
        "meic": {
            "positions": [
                {
                    "key": "7",
                    "arm": "live",
                    "session": "2026-03-02",
                    "orders": [{"order_id": "1", "role": "entry"}],
                }
            ],
            "error": None,
        }
    }
    b = build(credit_spread(1) + close_spread(2), ledger)
    (rec,) = b["records"]
    assert rec["origin"] == "meic" and rec["position"] == "7" and rec["id"] == "meic:7"


def test_two_loop_positions_sharing_strikes_stay_apart():
    ledger = {
        "flies": {
            "error": None,
            "positions": [
                {
                    "key": "A",
                    "arm": "x",
                    "session": "d",
                    "orders": [{"order_id": "1", "role": "entry"}, {"order_id": "3", "role": "close"}],
                },
                {
                    "key": "B",
                    "arm": "x",
                    "session": "d",
                    "orders": [{"order_id": "2", "role": "entry"}, {"order_id": "4", "role": "close"}],
                },
            ],
        }
    }
    rows = credit_spread(1, credit=1.0) + credit_spread(2, at="2026-03-02T16:00:00Z", credit=3.0)
    rows += close_spread(4, debit=2.0) + close_spread(3, at="2026-03-05T16:00:00Z", debit=0.1)
    recs = {r["position"]: r for r in build(rows, ledger)["records"]}
    assert recs["A"]["gross"] == 100.0 - 10.0  # its own close, not B's earlier one
    assert recs["B"]["gross"] == 300.0 - 200.0


def test_a_cash_settlement_row_is_shared_by_contracts_to_the_cent():
    s = opt("XYZ", "260320", "P", 100)
    rows = [
        row(s, "Sell to Open", 1, 1.0, oid=1),
        row(s, "Sell to Open", 2, 1.0, oid=2, at="2026-03-02T16:00:00Z"),
        row(
            s, None, 3, 0.0, sub="Cash Settled Assignment", at="2026-03-20T21:00:00Z", ttype="Receive Deliver"
        ),
    ]
    rows[-1]["value"], rows[-1]["net_value"] = "0.0", "0.0"
    rows[-1]["transaction_sub_type"] = "Assignment"
    cash = row(
        s,
        None,
        0,
        -100.01,
        sub="Cash Settled Assignment",
        at="2026-03-20T21:00:00Z",
        ttype="Receive Deliver",
        fee=0.03,
    )
    b = build(rows + [cash])
    gross = sorted(r["gross"] for r in b["records"])
    assert round(sum(gross), 2) == round(100 + 200 - 100.01, 2)
    assert gross == [round(100 - 33.34, 2), round(200 - 66.67, 2)]
    assert tr.check_sum(rows + [cash], b) == 0.0


def test_a_naked_call_and_a_multi_expiry_credit_have_no_risk_with_a_reason():
    naked = build([row(C110, "Sell to Open", 1, 2.0, oid=1)])["records"][0]
    assert naked["risk"] is None and naked["risk_reason"] == "naked short"
    later = opt("AAA", "260417", "P", 95)
    diag = build([row(P100, "Sell to Open", 1, 4.0, oid=1), row(later, "Buy to Open", 1, 3.0, oid=1)])[
        "records"
    ][0]
    assert diag["risk"] is None and diag["risk_reason"] == "multi-expiry"
    assert diag["return_on_risk"] is None


def test_a_multi_expiry_debit_risks_its_debit():
    later = opt("AAA", "260417", "P", 100)
    cal = build([row(P100, "Sell to Open", 1, 2.0, oid=1), row(later, "Buy to Open", 1, 3.0, oid=1)])[
        "records"
    ][0]
    assert cal["shape"] == "calendar" and cal["risk"] == 100.0


def test_a_naked_put_is_cash_secured_in_an_ira_and_reg_t_in_margin():
    rows = [row(P100, "Sell to Open", 1, 2.0, oid=1, at="2026-03-02T15:00:00Z")]
    assert build(rows, ira=True)["records"][0]["risk"] == 100 * 100 - 200
    margin = build(rows, ira=False, closes={"AAA": {"2026-03-02": 105.0}})["records"][0]
    assert margin["risk"] == round(100 * max(0.2 * 105 - 5, 0.1 * 100), 2)
    none = build(rows, ira=False)["records"][0]
    assert none["risk"] is None and "Reg T" in none["risk_reason"]


def test_an_assigned_covered_call_joins_its_shares():
    call = opt("AAA", "260320", "C", 50)
    rows = [
        row("AAA", "Buy to Open", 100, 48.0, oid=1, inst="Equity"),
        row(call, "Sell to Open", 1, 1.0, oid=2, at="2026-03-02T16:00:00Z"),
        row(
            call, None, 1, 0.0, sub="Assignment", ttype="Receive Deliver", at="2026-03-20T21:00:00Z", fee=0.0
        ),
        row(
            "AAA",
            "Sell",
            100,
            50.0,
            sub="Sell to Close",
            ttype="Receive Deliver",
            at="2026-03-20T21:00:00Z",
            inst="Equity",
            fee=0.0,
        ),
    ]
    rows[2]["value"] = rows[2]["net_value"] = "0.0"
    rows[3]["action"] = None
    rows[3]["transaction_sub_type"] = "Sell to Close"
    b = build(rows)
    closed = [r for r in b["records"] if r["status"] == "closed"]
    assert len(closed) == 1 and closed[0]["gross"] == -4800 + 100 + 5000
    assert tr.check_sum(rows, b) == 0.0


def test_futures_land_in_their_bucket_and_nothing_is_dropped():
    fut = row("/ESH6", "Buy to Open", 1, 10.0, oid=9, inst=None)
    rows = credit_spread(1) + close_spread(2) + [fut]
    b = build(rows)
    assert b["buckets"]["futures"]["rows"] == 1 and len(b["records"]) == 1
    assert tr.check_sum(rows, b) == 0.0


def test_unreadable_fees_make_net_null():
    rows = credit_spread(1) + close_spread(2)
    rows[0]["net_value"] = None
    (rec,) = build(rows)["records"]
    assert rec["net"] is None and rec["return_on_risk"] is None


def test_open_trade_has_entry_facts_and_no_net():
    (rec,) = build(credit_spread(1))["records"]
    assert rec["status"] == "open" and rec["net"] is None and rec["risk"] == 350.0


def test_the_same_rows_give_byte_identical_records():
    rows = credit_spread(1) + close_spread(2)
    assert json.dumps(build(rows)) == json.dumps(build(rows))


def test_the_store_is_written_once():
    snap = {
        "history_account": "main-0001",
        "account_transactions": credit_spread(1),
        "live_ledger_positions": {},
        "positions": {"accounts": []},
    }
    store: dict = {}
    assert tr.record(store, tr.from_snapshot(snap))["added"] == 1
    first = json.dumps(store["records"])
    snap["account_transactions"] = credit_spread(1, credit=9.0) + close_spread(2)
    counts = tr.record(store, tr.from_snapshot(snap))
    assert counts["differs"] >= 1 and counts["closed"] == 1
    assert (
        json.loads(first)[next(iter(store["records"]))]["entry"]
        == next(iter(store["records"].values()))["entry"]
    )


def test_a_ledger_error_records_nothing():
    snap = {
        "history_account": "main-0001",
        "account_transactions": credit_spread(1),
        "live_ledger_positions": {"meic": {"positions": [], "error": "unreadable"}},
        "positions": {"accounts": []},
    }
    store: dict = {}
    assert tr.record(store, tr.from_snapshot(snap))["added"] == 0


def test_totals_pool_return_on_risk():
    rows = (
        credit_spread(1)
        + close_spread(2)
        + credit_spread(3, at="2026-04-01T15:00:00Z")
        + close_spread(4, at="2026-04-02T15:00:00Z", debit=3.0)
    )
    recs = build(rows)["records"]
    g = tr.totals(recs, year="2026")["by_shape"]["credit spread"]
    assert g["trades"] == 2 and g["risk_trades"] == 2
    assert g["return_on_risk"] == round(sum(r["net"] for r in recs) / sum(r["risk"] for r in recs), 4)
