"""The ladder's shares are one trade read from its own lots, never grouped from trade history."""

import pytest

from cherrypick.manage import evaluate as ev
from cherrypick.manage import rules as _rules

LOTS = [
    {
        "position_id": "session:SOXL:2026-12-07:1",
        "symbol": "SOXL",
        "quantity": 7,
        "buy_price": 34.18,
        "buy_time": "2026-12-07T08:15:13-05:00",
        "target_price": 35.55,
        "account": "****2375",
        "sell": {"limit_price": 35.55, "state": "received"},
    },
    {
        "position_id": "session:SOXL:2026-12-07:2",
        "symbol": "SOXL",
        "quantity": 7,
        "buy_price": 33.03,
        "buy_time": "2026-12-07T10:46:59-05:00",
        "target_price": 34.36,
        "account": "****2375",
        "sell": None,
    },
]

# What a trade-history grouping would make of these shares: one buy of 7 at 13:15, another at 15:46 and a
# sale of 7 on 12-08. Ladder-held shares must never be read from it.
HISTORY = [
    {
        "id": i,
        "order_id": i,
        "executed_at": when,
        "transaction_type": "Trade",
        "action": action,
        "symbol": "SOXL",
        "quantity": "7",
        "price": str(px),
        "value": str(v),
    }
    for i, when, action, px, v in [
        (1, "2026-12-07T13:15:00Z", "Buy to Open", 34.18, -239.26),
        (2, "2026-12-07T15:46:00Z", "Buy to Open", 33.03, -231.21),
    ]
]


def snap(shares, lots=LOTS, bid=33.90, closing=None):
    leg = {
        "symbol": "SOXL",
        "underlying": "SOXL",
        "instrument_type": "Equity",
        "quantity": float(shares),
        "expiration": None,
        "open_price": 31.17,
        "multiplier": 1.0,
        "priced": True,
        "bid": bid,
        "ask": bid + 0.02,
        "mid": bid + 0.01,
        "value": shares * (bid + 0.01),
        "open_pl": 0.0,
    }
    return {
        "session": "2026-12-07",
        "positions": {
            "ok": True,
            "accounts": [
                {
                    "account": "****2375",
                    "login": "main",
                    "balances": {"net_liquidating_value": 13000},
                    "underlyings": [{"underlying": "SOXL", "legs": [leg]}],
                }
            ],
        },
        "metrics": {"SOXL": {"last": bid + 0.01}},
        "transactions": {"SOXL": HISTORY},
        "transactions_error": None,
        "ladder_lots": lots,
        "ladder_lots_error": None,
        "ladder_closing_bids": closing or {},
    }


def trades(s):
    return ev.evaluate(s, _rules.effective(None)[0])["accounts"][0]["trades"]


def test_the_ladder_shares_are_one_trade_lot_by_lot_marked_at_the_bid():
    (t,) = trades(snap(14))
    lad = t["ladder"]
    assert t["trade_id"] == "SOXL-ladder" and t["basis"] == "ladder"
    assert [lot["shares"] for lot in lad["lots"]] == [7, 7]
    assert [lot["pnl"] for lot in lad["lots"]] == pytest.approx([-1.96, 6.09])
    assert lad["pnl"] == pytest.approx(sum(lot["pnl"] for lot in lad["lots"]))
    assert t["pnl_gross"] == pytest.approx(4.13) and t["pnl_net"] is None
    assert t["cost"] == pytest.approx(470.47)
    to_target = [round(lot["to_target"], 4) for lot in lad["lots"]]
    assert to_target == [round(1.65 / 33.90, 4), round(0.46 / 33.90, 4)]
    assert lad["next_target"] == pytest.approx(34.36)
    assert lad["lots"][0]["sell"] == {"limit_price": 35.55, "state": "received"}
    assert lad["lots"][1]["sell"] is None
    assert lad["broker_shares"] == 14 and lad["shares"] == 14 and lad["mismatch"] is None


def test_no_rule_judges_a_ladder_trade():
    (t,) = trades(snap(14, bid=20.0))  # deep under water: a share rule would otherwise speak
    assert t["recommendation"]["action"] == "LADDER" and t["fired"] == []


def test_shares_beyond_the_ladder_are_their_own_trade_and_both_say_so():
    ladder, other = sorted(trades(snap(17)), key=lambda t: t["trade_id"] != "SOXL-ladder")
    assert ladder["ladder"]["mismatch"] == "broker 17 ≠ ladder 14"
    assert other["legs"][0]["quantity"] == 3 and other["ladder_mismatch"] == "broker 17 ≠ ladder 14"
    assert other["recommendation"]["action"] != "LADDER"


def test_a_ladder_holding_more_than_the_broker_is_flagged_and_lists_every_lot():
    (t,) = trades(snap(7))
    assert t["ladder"]["mismatch"] == "broker 7 ≠ ladder 14" and len(t["ladder"]["lots"]) == 2


def test_another_accounts_lots_are_not_this_accounts():
    other = [{**lot, "account": "****9999"} for lot in LOTS]
    (t,) = trades(snap(14, lots=other))
    assert "ladder" not in t or not t["ladder"]
    assert t["recommendation"]["action"] != "LADDER"


def test_with_no_bid_the_lots_are_marked_at_the_closing_bid_and_say_so():
    s = snap(14, closing={"SOXL": {"bid": 33.90, "at": "2026-12-11T15:59:21-05:00"}})
    leg = s["positions"]["accounts"][0]["underlyings"][0]["legs"][0]
    leg.update({"bid": None, "ask": None, "mid": None, "priced": False})
    (t,) = trades(s)
    lad = t["ladder"]
    assert lad["mark"] == pytest.approx(33.90)
    assert lad["mark_source"] == "closing bid" and lad["mark_at"] == "2026-12-11T15:59:21-05:00"
    assert lad["pnl"] == pytest.approx(4.13) and t["pnl_gross"] == pytest.approx(4.13)


def test_a_live_bid_beats_the_closing_bid():
    (t,) = trades(snap(14, bid=34.00, closing={"SOXL": {"bid": 33.90, "at": "2026-12-11T15:59:21-05:00"}}))
    assert t["ladder"]["mark"] == pytest.approx(34.00) and t["ladder"]["mark_source"] == "bid"
    assert t["ladder"]["mark_at"] is None


def test_a_further_account_s_lots_are_matched_on_its_own_login():
    """Two real ladder accounts: a lot belongs to the account whose login AND mask it carries."""
    margin = [{**lot, "login": "margin"} for lot in LOTS]
    main = [{**lot, "login": "main"} for lot in LOTS]
    s = snap(14, lots=margin)
    s["positions"]["accounts"][0]["login"] = "margin"
    assert trades(s)[0]["trade_id"] == "SOXL-ladder"
    s["ladder_lots"] = main
    assert trades(s)[0].get("ladder") is None
    assert trades(snap(14, lots=margin))[0].get("ladder") is None
    assert trades(snap(14, lots=main))[0]["trade_id"] == "SOXL-ladder"
