"""Where the P&L came from: positions against 0DTE, tied to the change in net liq (pnlsource.py)."""

import json
from datetime import date

from cherrypick.manage import pnlsource
from cherrypick.manage import rules as _rules

SESSION = date(2026, 12, 24)  # a Thursday; its week starts 12-21
NOW = "2026-12-24T17:00:00+00:00"
PUT = "AAA   270115P00045000"
ZERO = "XSP   261222P00600000"


def row(at, action, symbol, und, value, fee=1.0, kind="Trade", sub=None, inst="Equity Option"):
    return {
        "executed_at": at,
        "transaction_type": kind,
        "transaction_sub_type": sub or action,
        "action": action,
        "symbol": symbol,
        "underlying_symbol": und,
        "instrument_type": inst,
        "quantity": "1",
        "value": str(value),
        "net_value": str(value - fee),
    }


def anchor(session, at, net_liq, legs=()):
    return {"session": session, "at": at, "net_liq": net_liq, "legs": list(legs)}


def held(symbol, und, value, right="P"):
    return {"symbol": symbol, "underlying": und, "right": right, "value": value}


ANCHORS = [
    anchor("2026-11-30", "2026-11-30T21:00:00+00:00", 10_000.0),
    anchor("2026-12-18", "2026-12-18T21:00:00+00:00", 10_019.0, [held(PUT, "AAA", -130.0)]),
]
ROWS = [
    # Newest first, as the broker lists them.
    row("2026-12-23T12:00:00Z", None, ZERO, "XSP", -50.0, 5.0, "Receive Deliver", "Cash Settled Assignment"),
    row("2026-12-22T15:00:00Z", "Sell to Open", ZERO, "XSP", 80.0, 2.0),
    row("2026-12-10T15:00:00Z", "Sell to Open", PUT, "AAA", 150.0, 1.0),
    row("2026-11-20T15:00:00Z", "Deposit", None, None, 500.0, 0.0, "Money Movement", "Deposit", None),
]
# The put marks at 100 now: +150 taken in, -1 fee, -100 owed; the 0DTE made 30 less 2 less 5.
NET_LIQ = 10_000.0 + 49.0 + 23.0


def read(rows=ROWS, anchors=ANCHORS, net_liq=NET_LIQ, legs=None, error=None):
    legs = [held(PUT, "AAA", -100.0)] if legs is None else legs
    return pnlsource.reading(rows, error, anchors, NOW, net_liq, legs, SESSION, _rules.DEFAULT_RULES)


def period(out, pid):
    return next(p for p in out["periods"] if p["id"] == pid)


def test_the_month_splits_into_positions_and_zero_dte_and_ties_to_net_liq():
    m = period(read(), "month")
    assert m["positions"] == {"gross": 50.0, "fees": 1.0, "settlement": 0.0, "net": 49.0}
    assert m["zero_dte"] == {"gross": 30.0, "fees": 2.0, "settlement": 5.0, "net": 23.0}
    assert m["net_liq_change"] == 72.0 and m["unexplained"] == 0.0 and m["from"] == "2026-11-30"


def test_each_side_is_listed_by_what_made_it_and_the_list_adds_up():
    m = period(read(), "month")
    assert m["by_name"] == [{"underlying": "AAA", **m["positions"]}]
    assert m["by_day"] == [{"day": "2026-12-22", "underlying": "XSP", **m["zero_dte"]}]


def test_the_week_takes_a_held_trade_from_its_mark_when_the_week_began():
    w = period(read(), "week")
    assert w["from"] == "2026-12-18"
    assert w["positions"]["net"] == 30.0  # marked -130, now -100; its credit was an earlier week's
    assert w["zero_dte"]["net"] == 23.0 and w["net_liq_change"] == 53.0 and w["unexplained"] == 0.0


def test_a_deposit_is_not_profit_and_a_dividend_is_its_own_figure():
    rows = [
        row("2026-12-15T15:00:00Z", None, None, None, 500.0, 0.0, "Money Movement", "Deposit", None),
        row("2026-12-15T15:00:00Z", None, "AAA", "AAA", 12.0, 0.0, "Money Movement", "Dividend", "Equity"),
        *ROWS,
    ]
    m = period(read(rows, net_liq=NET_LIQ + 512.0), "month")
    assert m["deposits"] == 500.0 and m["income"] == 12.0
    assert m["net_liq_change"] == 84.0 and m["unexplained"] == 0.0


def test_what_the_marks_do_not_explain_is_stated_never_folded_in():
    m = period(read(net_liq=NET_LIQ - 40.0), "month")
    assert m["unexplained"] == -40.0 and m["positions"]["net"] == 49.0


def test_a_period_older_than_the_record_says_where_it_starts():
    q = period(read(), "quarter")
    assert q["from"] == "2026-11-30" and q["partial"] is True and period(read(), "month")["partial"] is False


def test_the_months_add_up_to_the_three_month_figure():
    out = read()
    q = period(out, "quarter")
    for side in ("positions", "zero_dte"):
        assert round(sum(m[side]["net"] for m in out["months"]), 2) == q[side]["net"]


def test_an_unmarked_leg_or_a_short_history_is_no_figure_not_a_wrong_one():
    out = read(legs=[held(PUT, "AAA", None)])
    assert period(out, "week")["positions"] is None and "AAA" in period(out, "week")["error"]
    short = read(rows=ROWS[:2])
    assert period(short, "month")["positions"] is None and "history" in period(short, "month")["error"]


def test_with_nothing_to_measure_from_it_says_so():
    assert read(anchors=None)["periods"] == [] and read(anchors=None)["error"]
    assert read(rows=None)["error"]


def test_the_anchors_are_the_last_reading_before_each_start(tmp_path):
    def snap(session, ok=True):
        doc = {
            "session": session,
            "generated_at": f"{session}T21:00:00+00:00",
            "positions": {
                "ok": ok,
                "accounts": [
                    {
                        "account_key": "main-1234",
                        "balances": {"net_liquidating_value": "100"} if ok else {},
                        "underlyings": [
                            {"underlying": "AAA", "legs": [{"symbol": PUT, "right": "P", "value": -1.0}]}
                        ],
                    }
                ],
            },
        }
        (tmp_path / f"snapshot-{session}.json").write_text(json.dumps(doc), encoding="utf-8")

    for s in ("2026-11-10", "2026-11-28", "2026-12-17", "2026-12-23"):
        snap(s)
    snap("2026-12-18", ok=False)  # a day the broker could not be read is passed over
    got = pnlsource.anchors("2026-12-24", tmp_path, {"main-1234"})["main-1234"]
    # Before the week, before December and before November (nothing that old: the first there is).
    assert [a["session"] for a in got] == ["2026-11-10", "2026-11-28", "2026-12-17"]
    assert got[0]["net_liq"] == 100.0 and got[0]["legs"] == [held(PUT, "AAA", -1.0)]


def test_an_account_that_failed_in_a_snapshot_is_looked_for_further_back(tmp_path):
    def snap(session, keys):
        doc = {
            "session": session,
            "started_at": f"{session}T20:50:00+00:00",
            "generated_at": f"{session}T21:00:00+00:00",
            "positions": {
                "ok": True,
                "accounts": [
                    {"account_key": k, "balances": {"net_liquidating_value": "100"}, "underlyings": []}
                    for k in keys
                ],
            },
        }
        (tmp_path / f"snapshot-{session}.json").write_text(json.dumps(doc), encoding="utf-8")

    snap("2026-12-10", ["a", "b"])
    snap("2026-12-17", ["a", "b"])
    snap("2026-12-18", ["a"])
    got = pnlsource.anchors("2026-12-24", tmp_path, {"a", "b"})
    assert got["a"][-1]["session"] == "2026-12-18" and got["b"][-1]["session"] == "2026-12-17"
    # The positions were read when the snapshot started, not when it was stamped.
    assert got["a"][-1]["at"] == "2026-12-18T20:50:00+00:00"


def test_an_assignment_the_reading_still_holds_the_put_for_counts_after_it():
    """Stamped 17:00 ET, moved overnight: the 17:35 reading has the put and neither cash nor shares."""
    at = "2026-12-18T22:00:00Z"
    assigned = [
        row(at, None, PUT, "AAA", 0.0, 0.0, "Receive Deliver", "Assignment"),
        row(at, "Buy to Open", "AAA", "AAA", -4500.0, 5.0, "Receive Deliver", "Assignment", "Equity"),
    ]
    shares = [held("AAA", "AAA", 4400.0, None)]
    start = [anchor("2026-12-18", "2026-12-18T22:35:00+00:00", 10_000.0, [held(PUT, "AAA", -100.0)])]
    older = row("2026-12-01T15:00:00Z", "Sell to Open", PUT, "AAA", 150.0, 1.0)
    w = period(read([*assigned, older], start, 9_995.0, shares), "week")
    # Owed 100 at the start; paid 4,500 and 5 to take shares now worth 4,400: only the 5 is lost.
    assert w["positions"] == {"gross": 0.0, "fees": 0.0, "settlement": 5.0, "net": -5.0}
    assert w["unexplained"] == 0.0
    # Once the reading has the shares, the same rows are behind it.
    done = [anchor("2026-12-18", "2026-12-18T22:35:00+00:00", 9_995.0, shares)]
    w = period(read([*assigned, older], done, 9_995.0, shares), "week")
    assert w["positions"]["net"] == 0.0 and w["unexplained"] == 0.0
