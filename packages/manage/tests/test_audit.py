"""Saved exit plans held against what was done (audit.py). Invented names, prices and ids."""

import ast
import json
from pathlib import Path

import pytest
from test_entryplan import DAY, FAR, KEY, NEAR, RULES, fill, held, judge, occ, put_spread, snap

from cherrypick.manage import __main__ as cli
from cherrypick.manage import audit, entryplan, traderecord

LATER = "2027-03-10"
SHORT, LONG = occ(NEAR, "P", 95), occ(NEAR, "P", 90)


def close(oid, prices, day, size=1):
    """Close the 95/90 put spread: (paid for the short, got for the long)."""
    at = f"{day}T18:00:00Z"
    return [
        fill(oid, "Buy to Close", SHORT, size, prices[0], at),
        fill(oid, "Sell to Close", LONG, size, prices[1], at),
    ]


def saved(tmp_path, rows, legs, **kw):
    """The store as the evaluation of the opening day writes it."""
    path = tmp_path / "entry-plans.json"
    snapshot = snap(rows, legs, **kw)
    entryplan.record(snapshot, judge(snapshot), RULES, path)
    return entryplan.load(path)


def run(store, rows, legs=(), *, session=LATER, ids=None, evaluations=None, year=None, **kw):
    snapshot = snap(rows, list(legs), session=session, **kw)
    built = traderecord.from_snapshot(snapshot, own_legs=True)
    return audit.audit(store, snapshot, built, {"ids": ids or {}}, evaluations or {}, year=year)


def one(*args, **kw):
    (order,) = run(*args, **kw)["orders"]
    return order


def marked(session, short, long):
    """The stored evaluation of a session, the spread at these mids."""
    rows, _ = put_spread()
    legs = [held(SHORT, -1, 2.5, short), held(LONG, 1, 1.0, long)]
    return judge(snap(rows, legs, session=session))


@pytest.fixture
def spread(tmp_path):
    rows, legs = put_spread()  # sold at 1.50: the stop allows a loss of 150
    return saved(tmp_path, rows, legs), rows, legs


@pytest.mark.parametrize(
    ("prices", "result", "over"),
    [((2.0, 0.8), "not reached", None), ((3.0, 0.0), "not reached", None), ((3.01, 0.0), "past", 1.0)],
)
def test_the_stop_is_judged_on_broker_cash_with_no_tolerance(spread, prices, result, over):
    store, rows, _ = spread
    stop = one(store, rows + close(90, prices, "2027-03-09"))["stop"]
    assert (stop["planned_pnl_gross"], stop["at_close"], stop["past_by"]) == (-150.0, result, over)


def test_an_open_trade_is_open_and_has_no_money(spread):
    store, rows, legs = spread
    order = one(store, rows, legs)
    assert order["stop"]["at_close"] == "open" and order["money"] is None and order["status"] == "open"


def test_past_the_stop_at_a_days_last_mark_is_listed_and_intraday_is_not_claimed(spread):
    """It came back before it was closed, so its cash alone says nothing of the days past the stop."""
    store, rows, _ = spread
    evaluations = {
        "2027-03-02": marked("2027-03-02", 2.5, 1.0),
        "2027-03-03": marked("2027-03-03", 4.5, 1.0),
        "2027-03-04": {"accounts": []},
        "2027-03-06": marked("2027-03-06", 4.5, 1.0),  # a Saturday repeats Friday's marks
    }
    stop = one(store, rows + close(90, (2.0, 0.8), "2027-03-09"), evaluations=evaluations)["stop"]
    assert stop["at_close"] == "not reached"
    assert stop["past_sessions"] == [{"session": "2027-03-03", "pnl_gross": -200.0}]
    assert (stop["sessions_read"], stop["sessions_unread"]) == (2, 4)  # the days with no evaluation too
    assert stop["intraday"] == "not recorded"


def test_an_evaluation_from_before_the_account_key_is_read_by_its_mask(spread):
    store, rows, legs = spread
    early = marked("2027-03-03", 4.5, 1.0)
    early["accounts"][0].pop("account_key")
    assert len(one(store, rows, legs, evaluations={"2027-03-03": early})["stop"]["past_sessions"]) == 1


def test_legs_partly_gone_are_not_priced(spread):
    """After a roll or a partial close the order's own legs are no longer all there."""
    store, rows, legs = spread
    found = judge(snap(rows, [legs[0]], session="2027-03-03"))
    stop = one(store, rows, legs, evaluations={"2027-03-03": found})["stop"]
    assert (stop["sessions_read"], stop["sessions_unread"]) == (0, 8)


def test_each_order_that_stands_alone_keeps_its_own_stop(tmp_path):
    """Two diagonals on one short, one trade to the evaluation: 2.00 and 1.50 a share are their stops, 3.50
    the trade's. The first is closed 2.50 down, the second level."""
    near, a, b = occ(NEAR, "C", 103), occ(FAR, "C", 98), occ(FAR, "C", 100)
    rows, legs = [], [held(near, -2, 2.0, 2.0)]
    for oid, long, price in ((21, a, 6.0), (22, b, 5.0)):
        rows += [fill(oid, "Buy to Open", long, 1, price), fill(oid, "Sell to Open", near, 1, 2.0)]
        legs.append(held(long, 1, price, price))
    store = saved(tmp_path, rows, legs)
    at = "2027-03-09T18:00:00Z"
    for oid, long, price in ((31, a, 3.5), (32, b, 5.0)):
        rows += [fill(oid, "Sell to Close", long, 1, price, at), fill(oid, "Buy to Close", near, 1, 2.0, at)]
    found = {o["order_id"]: o for o in run(store, rows)["orders"]}
    assert {k: (o["stop"]["basis"], o["stop"]["at_close"]) for k, o in found.items()} == {
        "21": ("its own plan", "past"),
        "22": ("its own plan", "not reached"),
    }
    assert found["21"]["trade_id"] == found["22"]["trade_id"]


def joined(tmp_path):
    """A long 98 call, then a near 103 sold against it in its own order: the short cannot stand alone."""
    near, far = occ(NEAR, "C", 103), occ(FAR, "C", 98)
    rows = [
        fill(21, "Buy to Open", far, 1, 6.0, f"{DAY}T16:58:00Z"),
        fill(22, "Sell to Open", near, 1, 2.0),
    ]
    store = saved(tmp_path, rows, [held(far, 1, 6.0, 6.0), held(near, -1, 2.0, 2.0)])
    short = store["records"][f"hand:{KEY}:22"]
    short["risk"] |= {"risk": None, "risk_reason": "naked short call"}
    short["trade"] = {
        "trade_id": "XYZ-270301-1",
        "orders": 2,
        "exit_levels": {"stop": {"close_value": 200.0}, "time_exit": {"date": "2027-03-08"}},
    }
    return store, rows, near, far


def test_an_order_that_cannot_stand_alone_is_judged_by_its_trade(tmp_path):
    store, rows, near, far = joined(tmp_path)
    at = "2027-03-09T18:00:00Z"
    ids = {"XYZ-270301-1": {"orders": ["21", "22"]}}
    shut = [fill(31, "Buy to Close", near, 1, 2.0, at)]
    sold = [fill(32, "Sell to Close", far, 1, 3.5, at)]
    both = {o["order_id"]: o for o in run(store, rows + shut + sold, ids=ids)["orders"]}["22"]
    # 400 paid for the two and 200 the level: a loss of 200 allowed, 250 taken.
    assert both["stop"]["basis"] == both["time"]["basis"] == "the trade it joined"
    assert (both["stop"]["planned_pnl_gross"], both["stop"]["at_close"]) == (-200.0, "past")
    assert both["stop"]["past_by"] == 50.0
    assert (both["time"]["result"], both["time"]["days_past"]) == ("past", 1)
    # An order added since is no part of the trade the level was saved for.
    more = [fill(23, "Buy to Open", occ(FAR, "C", 97), 1, 5.0, "2027-03-08T18:00:00Z")]
    grown = {"XYZ-270301-1": {"orders": ["21", "22", "23"]}}
    added = {o["order_id"]: o for o in run(store, rows + more + shut + sold, ids=grown)["orders"]}["22"]
    assert added["stop"]["planned_pnl_gross"] == -200.0
    half = {o["order_id"]: o for o in run(store, rows + shut, ids=ids)["orders"]}["22"]
    assert half["stop"]["at_close"] == "open"  # its long is still held


def test_an_order_with_no_level_to_judge_by_is_unknown(tmp_path):
    store, rows, near, far = joined(tmp_path)
    store["records"][f"hand:{KEY}:22"]["trade"]["exit_levels"] = None
    legs = [held(far, 1, 6.0, 6.0), held(near, -1, 2.0, 2.0)]
    found = {o["order_id"]: o for o in run(store, rows, legs)["orders"]}["22"]
    assert found["stop"]["at_close"] == "unknown" and found["stop"]["why"]
    assert found["fixed_max_loss"] == {"result": "not met", "risk": None, "why": "naked short call"}


@pytest.mark.parametrize(("share", "result"), [(0.035, "within"), (0.0351, "over"), (None, "unknown")])
def test_size_is_the_share_saved_at_entry_against_the_cap_saved_with_it(spread, share, result):
    store, rows, legs = spread
    (rec,) = store["records"].values()
    assert rec["risk"]["cap"] == 0.035
    rec["risk"]["share"] = share
    assert one(store, rows, legs)["size"]["result"] == result


@pytest.mark.parametrize(
    ("closed", "session", "result", "days"),
    [
        ("2027-03-30", "2027-04-02", "on time", None),
        ("2027-04-01", "2027-04-02", "past", 2),
        (None, "2027-03-30", "not due", None),
        (None, "2027-04-02", "overdue", 3),
    ],
)
def test_the_last_day_is_the_plans(spread, closed, session, result, days):
    store, rows, legs = spread
    (rec,) = store["records"].values()
    rec["plan"]["time_exit"]["date"] = "2027-03-30"
    shut = close(90, (2.0, 0.8), closed) if closed else []
    time = one(store, rows + shut, [] if closed else legs, session=session)["time"]
    assert (time["planned"], time["result"], time["days_past"]) == ("2027-03-30", result, days)


@pytest.mark.parametrize(
    ("paid", "pnl", "result"), [(3.5, -100.0, "rolled a loser"), (1.5, 100.0, "not a loser")]
)
def test_a_roll_says_whether_it_closed_a_loser(tmp_path, paid, pnl, result):
    rows = [fill(11, "Sell to Open", SHORT, 2, 2.5)]
    store = saved(tmp_path, rows, [held(SHORT, -2, 2.5, 2.5)])
    new = occ(FAR, "P", 95)
    at = "2027-03-09T18:00:00Z"
    # One of the two is rolled: the other's premium is no part of it.
    rows += [fill(12, "Buy to Close", SHORT, 1, paid, at), fill(12, "Sell to Open", new, 1, 4.0, at)]
    order = one(store, rows, [held(SHORT, -1, 2.5, 2.5), held(new, -1, 4.0, 4.0)])
    assert order["rolls"] == [
        {"order_id": "12", "day": "2027-03-09", "closed_pnl_gross": pnl, "result": result}
    ]


def test_a_second_roll_is_judged_on_what_the_first_one_sold_it_for():
    a, b, c = (occ(exp, "P", 95) for exp in (NEAR, FAR, "2027-06-18"))
    rows = [fill(11, "Sell to Open", a, 1, 2.0, "2027-03-01T17:00:00Z")]
    for oid, old, new, paid, got in ((12, a, b, 3.0, 4.0), (13, b, c, 3.5, 5.0)):
        at = f"2027-03-{oid}T17:00:00Z"
        rows += [fill(oid, "Buy to Close", old, 1, paid, at), fill(oid, "Sell to Open", new, 1, got, at)]
    rolls = traderecord.build(rows, None, account=KEY, ira=True)["rolls"]
    assert [(r["trade"], r["closed_pnl_gross"]) for r in rolls] == [
        (f"hand:{KEY}:11", -100.0),
        (f"hand:{KEY}:11", 50.0),
    ]


def test_a_roll_of_lots_older_than_the_history_has_no_result():
    """Two bought back: with both sales on record it is judged, with one sold earlier it is not."""
    at = "2027-03-12T17:00:00Z"
    rows = [
        fill(11, "Sell to Open", SHORT, 1, 2.0, "2027-03-01T17:00:00Z"),
        fill(12, "Buy to Close", SHORT, 2, 3.0, at),
        fill(12, "Sell to Open", occ(FAR, "P", 95), 2, 4.0, at),
    ]
    (roll,) = traderecord.build(rows, None, account=KEY, ira=True)["rolls"]
    assert roll["closed_pnl_gross"] is None
    rows[0] = fill(11, "Sell to Open", SHORT, 2, 2.0, "2027-03-01T17:00:00Z")
    (roll,) = traderecord.build(rows, None, account=KEY, ira=True)["rolls"]
    assert roll["closed_pnl_gross"] == -200.0


def test_a_partial_close_and_an_add_are_no_roll(tmp_path):
    rows = [fill(11, "Sell to Open", SHORT, 2, 2.5)]
    store = saved(tmp_path, rows, [held(SHORT, -2, 2.5, 2.5)])
    at = "2027-03-09T18:00:00Z"
    rows += [fill(12, "Buy to Close", SHORT, 1, 3.5, at), fill(13, "Sell to Open", SHORT, 1, 3.0, at)]
    assert one(store, rows, [held(SHORT, -2, 2.5, 2.5)])["rolls"] == []


SAME = {"root": "XSP", "spot": 600.0}


def same_day():
    short, long = occ(DAY, "P", 595, "XSP"), occ(DAY, "P", 590, "XSP")
    rows = [
        fill(11, "Sell to Open", short, 1, 2.0, root="XSP"),
        fill(11, "Buy to Open", long, 1, 1.0, root="XSP"),
    ]
    return rows, [held(short, -1, 2.0, 2.0, "XSP"), held(long, 1, 1.0, 1.0, "XSP")], short, long


def settle(symbol, sub, quantity, value):
    row = fill(None, "Buy to Close", symbol, quantity or 0, 0.0, f"{DAY}T21:00:00Z", "XSP")
    return {
        **row,
        "id": f"{symbol}-{sub}",
        "transaction_type": "Receive Deliver",
        "transaction_sub_type": sub,
        "action": "Buy to Close" if quantity and symbol.endswith("595000") else "Sell to Close",
        "quantity": str(quantity) if quantity else None,
        "value": str(value),
        "net_value": str(value),
    }


def test_a_same_day_trade_is_judged_on_cash(tmp_path):
    """Sold at 1.00, so 100 is the loss allowed. It settles 3.00 in the money: 200 lost."""
    rows, legs, short, long = same_day()
    store = saved(tmp_path, rows, legs, **SAME)
    marks = {DAY: judge(snap(rows, legs, **SAME))}
    assert one(store, rows, legs, session=DAY, evaluations=marks, **SAME)["stop"]["at_close"] == (
        "pending settlement"
    )
    gone = [settle(short, "Assignment", 1, 0.0), settle(long, "Expiration", 1, 0.0)]
    half = one(store, rows + gone, session=DAY, **SAME)  # its legs are gone and its cash is not booked yet
    assert half["stop"]["at_close"] == half["time"]["result"] == "pending settlement"
    assert half["money"] is None
    paid = [settle(short, "Cash Settled Assignment", None, -300.0)]
    stop = one(store, rows + gone + paid, session=DAY, evaluations=marks, **SAME)["stop"]
    assert (stop["planned_pnl_gross"], stop["at_close"], stop["past_by"]) == (-100.0, "past", 100.0)
    assert stop["sessions_read"] == stop["sessions_unread"] == 0  # the review never marks these legs


def test_late_and_backfilled_records_are_totalled_apart(tmp_path, spread):
    store, rows, _ = spread
    (rec,) = store["records"].values()
    more = []
    for oid, timing in ((12, "late"), (13, "backfill")):
        opened, _ = put_spread(oid, exp=FAR)
        more += opened
        store["records"][f"hand:{KEY}:{oid}"] = {
            **rec,
            "id": f"hand:{KEY}:{oid}",
            "timing": timing,
            "order": {**rec["order"], "order_id": str(oid)},
        }
    found = run(store, rows + more + close(90, (3.5, 0.0), "2027-03-09"))
    assert {k: v["orders"] for k, v in found["totals"].items()} == {"at_entry": 1, "late": 1, "backfill": 1}
    assert found["totals"]["at_entry"]["stop"] == {"past": 1}
    assert found["totals"]["at_entry"]["past_stop_by"] == 50.0
    assert found["totals"]["late"]["stop"] == {"open": 1}


def test_a_claimed_order_is_left_out_and_counted(spread):
    store, rows, legs = spread
    (rec,) = store["records"].values()
    rec["claimed"] = {"loop": "meic", "session": DAY}
    found = run(store, rows, legs)
    assert found["orders"] == [] and found["left_out"]["claimed"] == 1


def test_a_year_keeps_what_closed_in_it_and_what_is_open(spread):
    store, rows, legs = spread
    shut = rows + close(90, (2.0, 0.8), "2027-03-09")
    assert len(run(store, shut, year="2027")["orders"]) == 1
    other = run(store, shut, year="2026")
    assert other["orders"] == [] and other["left_out"]["other_year"] == 1
    assert len(run(store, rows, legs, year="2026")["orders"]) == 1


def test_money_adds_up_and_an_unread_fee_gives_no_sum(spread):
    store, rows, _ = spread
    shut = close(90, (2.0, 0.8), "2027-03-09")
    found = run(store, rows + shut)
    money, total = found["orders"][0]["money"], found["totals"]["at_entry"]
    assert money == {"gross": 30.0, "fees": 4.0, "settlement": 0.0, "net": 26.0}
    assert {k: total[k] for k in money} == money and total["fees_unread"] == 0
    total = run(store, rows + [shut[0], {**shut[1], "net_value": None}])["totals"]["at_entry"]
    assert (total["gross"], total["fees"], total["net"], total["fees_unread"]) == (30.0, None, None, 1)


def test_an_unread_history_passes_nothing(spread):
    store, rows, legs = spread
    found = run(store, rows, legs, ledger={"meic": {"error": "locked", "positions": []}})
    (order,) = found["orders"]
    assert found["errors"] and order["status"] == "not in the history read"
    assert order["stop"]["at_close"] == order["time"]["result"] == "unknown"
    assert order["rolls"] is None and found["totals"]["at_entry"]["rolls_unread"] == 1


def test_an_order_opened_after_the_snapshot_is_left_out(spread):
    store, _, _ = spread
    found = run(store, [], session="2027-02-26")
    assert found["orders"] == [] and found["left_out"]["after_snapshot"] == 1


def command(tmp_path, monkeypatch, capsys, *argv):
    monkeypatch.setenv("MANAGE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("sys.argv", ["manage", "audit", *argv])
    with pytest.raises(SystemExit) as done:
        cli.main()
    return done.value.code, capsys.readouterr().out


def test_the_audit_writes_nothing(tmp_path, spread, monkeypatch, capsys):
    store, rows, legs = spread
    (tmp_path / f"snapshot-{LATER}.json").write_text(json.dumps(snap(rows, legs, session=LATER)))
    (tmp_path / "eval-2027-03-03.json").write_text(json.dumps(marked("2027-03-03", 4.5, 1.0), default=str))
    (tmp_path / "eval-2027-03-04.json").write_text("{not json")
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    code, text = command(tmp_path, monkeypatch, capsys)
    out = json.loads(text)
    assert code == 0 and len(out["orders"][0]["stop"]["past_sessions"]) == 1
    assert out["evaluations_unreadable"] == ["2027-03-04"]
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_accounts_are_masked(tmp_path, spread, monkeypatch, capsys):
    store, rows, legs = spread
    (tmp_path / f"snapshot-{LATER}.json").write_text(json.dumps(snap(rows, legs, session=LATER)))
    _, text = command(tmp_path, monkeypatch, capsys)
    assert KEY not in text and f"****{KEY[-4:]}" in text


def test_it_says_what_is_missing(tmp_path, monkeypatch, capsys):
    assert command(tmp_path, monkeypatch, capsys)[0] == 1  # no snapshot
    (tmp_path / f"snapshot-{LATER}.json").write_text(json.dumps(snap([], [], session=LATER)))
    code, text = command(tmp_path, monkeypatch, capsys)
    assert code == 0 and json.loads(text)["orders"] == []
    (tmp_path / "entry-plans.json").write_text("{not json")
    assert command(tmp_path, monkeypatch, capsys)[0] == 1


def test_it_reaches_no_broker_network_or_order():
    tree = ast.parse(Path(audit.__file__).read_text(encoding="utf-8"))
    names = {
        name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import | ast.ImportFrom)
        for name in (
            [node.module or ""] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names]
        )
    }
    assert {n for n in names if n.startswith("cherrypick.core")} == {"cherrypick.core.calendar"}
    assert not {n for n in names if "broker" in n or "order" in n or "http" in n}


NEAR_CALL, FAR_A, FAR_B = occ(NEAR, "C", 103), occ(FAR, "C", 98), occ(FAR, "C", 100)


def diagonals(tmp_path):
    """Two on one short: 21 may lose 200 and 22 may lose 150."""
    rows, legs = [], [held(NEAR_CALL, -2, 2.0, 2.0)]
    for oid, long, price in ((21, FAR_A, 6.0), (22, FAR_B, 5.0)):
        rows += [fill(oid, "Buy to Open", long, 1, price), fill(oid, "Sell to Open", NEAR_CALL, 1, 2.0)]
        legs.append(held(long, 1, price, price))
    return saved(tmp_path, rows, legs), rows, legs


def sell(oid, long, got, paid, day):
    at = f"{day}T18:00:00Z"
    return [
        fill(oid, "Buy to Close", NEAR_CALL, 1, paid, at),
        fill(oid, "Sell to Close", long, 1, got, at),
    ]


def test_closing_the_newer_of_two_on_one_short_first_is_judged_as_closed(tmp_path):
    """Oldest first would hand each the other's short, and swap their verdicts."""
    store, rows, _ = diagonals(tmp_path)
    shut = sell(31, FAR_B, 5.0, 0.5, "2027-03-04") + sell(32, FAR_A, 3.5, 4.0, "2027-03-09")
    found = {o["order_id"]: o for o in run(store, rows + shut)["orders"]}
    assert {k: (o["stop"]["at_close"], o["closed"], o["money"]["gross"]) for k, o in found.items()} == {
        "21": ("past", "2027-03-09", -450.0),
        "22": ("not reached", "2027-03-04", 150.0),
    }


def test_a_shared_contract_closed_on_its_own_gives_no_verdict(tmp_path):
    """One short of two bought back by itself: nothing says whose it was."""
    store, rows, _ = diagonals(tmp_path)
    shut = sell(31, FAR_B, 5.0, 0.5, "2027-03-04")
    shut[1]["order_id"] = 30
    found = run(store, rows + shut + sell(32, FAR_A, 3.5, 4.0, "2027-03-09"))["orders"]
    assert [(o["stop"]["at_close"], o["time"]["result"]) for o in found] == [("unknown", "unknown")] * 2
    assert all("two trades" in o["stop"]["why"] for o in found)


def test_both_closed_in_one_order_are_each_judged(tmp_path):
    store, rows, _ = diagonals(tmp_path)
    at = "2027-03-09T18:00:00Z"
    shut = [
        fill(31, "Buy to Close", NEAR_CALL, 2, 3.0, at),
        fill(31, "Sell to Close", FAR_A, 1, 4.0, at),
        fill(31, "Sell to Close", FAR_B, 1, 5.0, at),
    ]
    found = {o["order_id"]: o for o in run(store, rows + shut)["orders"]}
    assert {k: o["money"]["gross"] for k, o in found.items()} == {"21": -300.0, "22": -100.0}


def test_the_stored_records_keep_closing_the_oldest_first(tmp_path):
    _, rows, _ = diagonals(tmp_path)
    shut = rows + sell(31, FAR_B, 5.0, 0.5, "2027-03-04") + sell(32, FAR_A, 3.5, 4.0, "2027-03-09")
    stored = traderecord.from_snapshot(snap(shut, [], session=LATER))["accounts"][KEY]["records"]
    assert {r["id"][-2:]: r["gross"] for r in stored} == {"21": -100.0, "22": -200.0}


def test_one_order_rolling_two_trades_judges_each_ones_lots_and_closes_neither(tmp_path):
    rows = [
        fill(11, "Sell to Open", SHORT, 1, 2.5, f"{DAY}T16:58:00Z"),
        fill(13, "Sell to Open", SHORT, 1, 1.0),
    ]
    store = saved(tmp_path, rows, [held(SHORT, -2, 1.75, 1.75)])
    new, at = occ(FAR, "P", 95), "2027-03-09T18:00:00Z"
    rows += [fill(20, "Buy to Close", SHORT, 2, 2.0, at), fill(20, "Sell to Open", new, 2, 3.0, at)]
    found = {o["order_id"]: o for o in run(store, rows, [held(new, -2, 3.0, 3.0)])["orders"]}
    assert {k: o["rolls"][0]["closed_pnl_gross"] for k, o in found.items()} == {"11": 50.0, "13": -100.0}
    assert {o["stop"]["at_close"] for o in found.values()} == {"unknown"}
    assert {o["time"]["result"] for o in found.values()} == {"unknown"}


def assigned(quantity, shares):
    at = "2027-03-09T21:00:00Z"
    option = {
        **fill(None, "Buy to Close", SHORT, quantity, 0.0, at),
        "id": "a-1",
        "transaction_type": "Receive Deliver",
        "transaction_sub_type": "Assignment",
    }
    stock = {
        **fill(None, "Buy to Open", "XYZ", shares, 95.0, at),
        "id": "a-2",
        "transaction_type": "Receive Deliver",
        "transaction_sub_type": "Buy to Open",
    }
    return [option, stock]


def test_one_assignment_for_two_trades_gives_neither_a_verdict(tmp_path):
    rows = [
        fill(11, "Sell to Open", SHORT, 1, 2.5, f"{DAY}T16:58:00Z"),
        fill(13, "Sell to Open", SHORT, 1, 1.0),
    ]
    store = saved(tmp_path, rows, [held(SHORT, -2, 1.75, 1.75)])
    found = run(store, rows + assigned(2, 200), [held("XYZ", 200, 95.0, 95.0)])["orders"]
    assert [o["stop"]["at_close"] for o in found] == ["unknown", "unknown"]


@pytest.mark.parametrize(
    ("planned", "sold", "result", "days"),
    [
        ("2027-03-30", None, "on time", None),  # the put was gone on 03-09, whatever the shares do
        ("2027-03-30", "2027-05-03", "on time", None),
        ("2027-03-04", None, "past", 5),
        ("2027-03-04", "2027-05-03", "past", 5),
    ],
)
def test_an_assigned_put_is_dated_by_the_day_it_was_gone(tmp_path, planned, sold, result, days):
    rows = [fill(11, "Sell to Open", SHORT, 1, 2.5)]
    store = saved(tmp_path, rows, [held(SHORT, -1, 2.5, 2.5)])
    (rec,) = store["records"].values()
    rec["plan"]["time_exit"]["date"] = planned
    rows += assigned(1, 100)
    rows += [fill(50, "Sell to Close", "XYZ", 100, 96.0, f"{sold}T18:00:00Z")] if sold else []
    legs = [] if sold else [held("XYZ", 100, 95.0, 95.0)]
    order = one(store, rows, legs, session="2027-06-01")
    assert order["status"] == ("closed" if sold else "open")
    assert (order["time"]["result"], order["time"]["days_past"]) == (result, days)


def test_a_wheel_puts_day_is_a_review(spread):
    store, rows, legs = spread
    (rec,) = store["records"].values()
    rec["plan"]["wheel_put"] = True
    assert one(store, rows, legs, session="2027-04-12")["time"]["result"] == "review only"


def test_an_order_added_since_is_no_part_of_the_trade_it_is_judged_by(tmp_path):
    store, rows, near, far = joined(tmp_path)
    at, other = "2027-03-09T18:00:00Z", occ(FAR, "C", 97)
    rows += [
        fill(23, "Buy to Open", other, 1, 5.0, "2027-03-08T18:00:00Z"),
        fill(31, "Buy to Close", near, 1, 2.0, at),
        fill(32, "Sell to Close", far, 1, 3.5, at),
        fill(33, "Sell to Close", other, 1, 5.6, at),
    ]
    ids = {"XYZ-270301-1": {"orders": ["21", "22", "23"]}}
    stop = {o["order_id"]: o for o in run(store, rows, ids=ids)["orders"]}["22"]["stop"]
    assert (stop["at_close"], stop["past_by"]) == ("past", 50.0)
    ids["XYZ-270301-1"]["orders"].append("99")  # an order the history does not hold
    stop = {o["order_id"]: o for o in run(store, rows, ids=ids)["orders"]}["22"]["stop"]
    assert stop["at_close"] == "unknown"


def test_a_joined_trade_is_marked_only_while_it_is_the_one_saved(tmp_path):
    store, rows, near, far = joined(tmp_path)
    ids = {"XYZ-270301-1": {"orders": ["21", "22"]}}
    legs = [held(far, 1, 6.0, 3.0), held(near, -1, 2.0, 2.0)]
    other = occ(FAR, "C", 97)
    added = [*rows, fill(23, "Buy to Open", other, 1, 5.0, "2027-03-03T18:00:00Z")]
    evaluations = {
        "2027-03-02": judge(snap(rows, legs, session="2027-03-02")),
        "2027-03-03": judge(snap(added, [*legs, held(other, 1, 5.0, 5.0)], session="2027-03-03")),
    }
    for trade in evaluations["2027-03-02"]["accounts"][0]["trades"]:
        trade["trade_ident"]["orders"] = ["21", "22"]
        trade["pnl_gross"] = -300.0
    for trade in evaluations["2027-03-03"]["accounts"][0]["trades"]:
        trade["trade_ident"]["orders"] = ["21", "22", "23"]
        trade["pnl_gross"] = -300.0
    found = {o["order_id"]: o for o in run(store, rows, legs, ids=ids, evaluations=evaluations)["orders"]}
    assert [x["session"] for x in found["22"]["stop"]["past_sessions"]] == ["2027-03-02"]


def test_one_loss_is_summed_once(tmp_path):
    """The long is past its own stop, and the short is past the level of the trade that holds both."""
    store, rows, near, far = joined(tmp_path)
    at = "2027-03-09T18:00:00Z"
    rows += [fill(31, "Buy to Close", near, 1, 2.0, at), fill(32, "Sell to Close", far, 1, 2.0, at)]
    found = run(store, rows, ids={"XYZ-270301-1": {"orders": ["21", "22"]}})
    assert [(o["order_id"], o["stop"]["past_by"]) for o in found["orders"]] == [("21", 100.0), ("22", 200.0)]
    total = found["totals"]["at_entry"]
    assert (total["past_stop_by"], total["past_on_joined_trade"]) == (100.0, 1)


def test_a_contract_sold_again_by_another_order_does_not_stand_in_for_one_closed(tmp_path):
    rows = [fill(11, "Sell to Open", SHORT, 2, 2.5)]
    store = saved(tmp_path, rows, [held(SHORT, -2, 2.5, 2.5)])
    rows += [
        fill(12, "Buy to Close", SHORT, 1, 2.0, "2027-03-03T18:00:00Z"),
        fill(13, "Sell to Open", SHORT, 1, 3.0, "2027-03-03T19:00:00Z"),
    ]
    legs = [held(SHORT, -2, 2.75, 6.0)]
    marks = {d: judge(snap(rows, legs, session=d)) for d in ("2027-03-02", "2027-03-04")}
    stop = one(store, rows, legs, evaluations=marks)["stop"]
    assert [x["session"] for x in stop["past_sessions"]] == ["2027-03-02"] and stop["sessions_read"] == 1


def test_a_trade_whose_last_day_was_its_first_is_same_day_only_if_it_expires_then(spread):
    store, rows, legs = spread
    (rec,) = store["records"].values()
    rec["plan"]["time_exit"] = {"date": DAY, "rule": "expiry"}
    order = one(store, rows, legs)
    assert order["stop"]["at_close"] == "open" and order["time"]["result"] == "overdue"


def test_an_order_with_no_level_of_its_trade_has_no_day_either(tmp_path):
    store, rows, near, far = joined(tmp_path)
    store["records"][f"hand:{KEY}:22"]["trade"]["exit_levels"] = None
    legs = [held(far, 1, 6.0, 6.0), held(near, -1, 2.0, 2.0)]
    time = {o["order_id"]: o for o in run(store, rows, legs)["orders"]}["22"]["time"]
    assert time["result"] == "unknown" and time["why"]


def test_an_add_before_the_plan_was_saved_is_in_the_level_it_is_judged_by(tmp_path):
    """The level was read with three orders in the trade, so the cash held against it is all three's."""
    store, rows, near, far = joined(tmp_path)
    other, at = occ(FAR, "C", 97), "2027-03-09T18:00:00Z"
    rows.append(fill(23, "Buy to Open", other, 1, 5.0, f"{DAY}T17:01:00Z"))
    trade = store["records"][f"hand:{KEY}:22"]["trade"]
    trade |= {"orders": 3, "exit_levels": {"stop": {"close_value": 450.0}}}
    rows += [
        fill(31, "Buy to Close", near, 1, 2.0, at),
        fill(32, "Sell to Close", far, 1, 6.0, at),
        fill(33, "Sell to Close", other, 1, 5.0, at),
    ]
    ids = {"XYZ-270301-1": {"orders": ["21", "22", "23"]}}
    stop = {o["order_id"]: o for o in run(store, rows, ids=ids)["orders"]}["22"]["stop"]
    assert (stop["planned_pnl_gross"], stop["at_close"]) == (-450.0, "not reached")
    trade["orders"] = 2  # the evaluation had not seen the third
    stop = {o["order_id"]: o for o in run(store, rows, ids=ids)["orders"]}["22"]["stop"]
    assert stop["at_close"] == "unknown"


def test_the_last_day_of_a_joined_trade_is_when_all_of_it_is_closed(tmp_path):
    store, rows, near, far = joined(tmp_path)
    rows.append(fill(31, "Buy to Close", near, 1, 2.0, "2027-03-04T18:00:00Z"))
    ids = {"XYZ-270301-1": {"orders": ["21", "22"]}}
    found = {o["order_id"]: o for o in run(store, rows, [held(far, 1, 6.0, 6.0)], ids=ids)["orders"]}["22"]
    assert (found["stop"]["at_close"], found["time"]["result"]) == ("open", "overdue")


def test_a_shared_contract_rolled_on_its_own_says_nothing_of_either(tmp_path):
    store, rows, _ = diagonals(tmp_path)
    new, at = occ(NEAR, "C", 105), "2027-03-04T18:00:00Z"
    rows += [fill(30, "Buy to Close", NEAR_CALL, 1, 2.5, at), fill(30, "Sell to Open", new, 1, 3.0, at)]
    legs = [held(FAR_A, 1, 6.0, 1.0), held(FAR_B, 1, 5.0, 1.0)]
    legs += [held(NEAR_CALL, -1, 2.0, 2.0), held(new, -1, 3.0, 3.0)]
    marks = {d: judge(snap(rows, legs, session=d)) for d in ("2027-03-05",)}
    found = run(store, rows, legs, evaluations=marks)["orders"]
    assert [[x["result"] for x in o["rolls"]] for o in found] == [["unknown"], ["unknown"]]
    assert all(o["stop"]["past_sessions"] == [] for o in found)


def test_a_doubtful_close_gives_no_money(tmp_path):
    store, rows, _ = diagonals(tmp_path)
    shut = sell(31, FAR_B, 5.0, 0.5, "2027-03-04")
    shut[1]["order_id"] = 30
    found = run(store, rows + shut + sell(32, FAR_A, 3.5, 4.0, "2027-03-09"))
    assert all(o["money"] is None and o["status"] == "closed" for o in found["orders"])
    # A sum leaving them out would read as the whole of it.
    total = found["totals"]["at_entry"]
    assert (total["closed"], total["money_unread"]) == (2, 2)
    assert all(total[k] is None for k in ("gross", "fees", "settlement", "net"))


def test_a_shared_contract_filled_in_two_parts_is_one_close(tmp_path):
    store, rows, _ = diagonals(tmp_path)
    at = "2027-03-09T18:00:00Z"
    shut = [
        fill(31, "Buy to Close", NEAR_CALL, 1, 3.0, at),
        {**fill(31, "Buy to Close", NEAR_CALL, 1, 3.0, at), "id": "31-b"},
        fill(31, "Sell to Close", FAR_A, 1, 4.0, at),
        fill(31, "Sell to Close", FAR_B, 1, 5.0, at),
    ]
    for order in (shut, shut[::-1]):
        found = run(store, rows + [{**x, "id": f"z{i}"} for i, x in enumerate(order)])["orders"]
        assert {o["stop"]["at_close"] for o in found} == {"past", "not reached"}


def test_trades_alike_in_every_contract_are_closed_one_at_a_time():
    """21's short was rolled into the one 23 was opened with: closing one pair takes both of 21's."""
    other = occ(NEAR, "C", 105)
    at = "2027-03-0{}T17:00:00Z".format
    rows = [
        fill(21, "Buy to Open", FAR_A, 1, 6.0, at(1)),
        fill(21, "Sell to Open", NEAR_CALL, 1, 2.0, at(1)),
        fill(23, "Buy to Open", FAR_A, 1, 7.0, at(2)),
        fill(23, "Sell to Open", other, 1, 1.0, at(2)),
        fill(24, "Buy to Close", NEAR_CALL, 1, 2.0, at(3)),
        fill(24, "Sell to Open", other, 1, 1.5, at(3)),
        fill(31, "Sell to Close", FAR_A, 1, 6.5, at(4)),
        fill(31, "Buy to Close", other, 1, 1.0, at(4)),
    ]
    built = traderecord.build(rows, None, account=KEY, ira=True, own_legs=True)
    assert {r["id"][-2:]: r["status"] for r in built["records"]} == {"21": "closed", "23": "open"}


def test_an_order_closed_in_part_is_still_held_past_its_last_day(tmp_path):
    rows = [fill(11, "Sell to Open", SHORT, 2, 2.5)]
    store = saved(tmp_path, rows, [held(SHORT, -2, 2.5, 2.5)])
    (rec,) = store["records"].values()
    rec["plan"]["time_exit"]["date"] = "2027-03-04"
    rows.append(fill(31, "Buy to Close", SHORT, 1, 1.0, "2027-03-03T18:00:00Z"))
    order = one(store, rows, [held(SHORT, -1, 2.5, 1.0)], session="2027-03-09")
    assert (order["time"]["result"], order["time"]["days_past"]) == ("overdue", 5)


CALL = occ(NEAR, "C", 100)


def called_away(quantity, shares):
    """One assignment of the 100 call: the option's row sorts before the shares'."""
    option, stock = assigned(quantity, shares)
    return [
        {**option, "symbol": CALL},
        {
            **stock,
            **{"action": "Sell to Close", "transaction_sub_type": "Sell to Close", "price": "100.0"},
            "value": str(shares * 100.0),
        },
    ]


def buy_write(oid, price, at=f"{DAY}T17:00:00Z"):
    return [fill(oid, "Buy to Open", "XYZ", 100, price, at), fill(oid, "Sell to Open", CALL, 1, 2.0, at)]


def built_from(rows):
    return traderecord.build(rows, None, account=KEY, ira=True, own_legs=True)


@pytest.mark.parametrize("with_put", [False, True])
def test_an_assignment_takes_the_shares_of_the_trade_it_was_in(with_put):
    """Older shares are held too, alone or beside a put: the call's own trade gives up its shares."""
    rows = [fill(10, "Buy to Open", "XYZ", 100, 95.0, f"{DAY}T16:00:00Z")]
    rows += [fill(10, "Sell to Open", SHORT, 1, 1.0, f"{DAY}T16:00:00Z")] if with_put else []
    built = built_from(rows + buy_write(20, 96.0) + called_away(1, 100))
    found = {r["id"][-2:]: (r["status"], r["gross"]) for r in built["records"]}
    assert found["20"] == ("closed", 600.0) and found["10"][0] == "open"
    assert built["unclear"] == {}


def test_one_assignment_of_two_buy_writes_gives_neither_a_verdict():
    built = built_from(buy_write(20, 96.0, f"{DAY}T16:00:00Z") + buy_write(21, 90.0) + called_away(2, 200))
    (record,) = built["records"]
    assert record["id"] in built["unclear"]


@pytest.mark.parametrize("mark", ["XYZ", "trade", "long", None])
@pytest.mark.parametrize(
    ("bought", "result", "days"),
    [("2027-03-04", "on time", None), ("2027-03-30", "past", 1), (None, "overdue", 7)],
)
def test_the_last_day_of_a_marked_pmcc_is_its_shorts(tmp_path, mark, bought, result, days):
    """The long is meant to outlive the short, so its being held says nothing of the plan."""
    store, rows, near, far = marked_pmcc(tmp_path, mark)
    rows += [fill(31, "Buy to Close", near, 1, 2.0, f"{bought}T18:00:00Z")] if bought else []
    legs = [held(far, 1, 6.0, 6.0)] + ([] if bought else [held(near, -1, 2.0, 2.0)])
    ids = {"XYZ-270301-1": {"orders": ["21", "22"]}}
    time = {o["order_id"]: o for o in run(store, rows, legs, ids=ids, session="2027-04-05")["orders"]}["22"][
        "time"
    ]
    assert (time["result"], time["days_past"]) == ((result, days) if mark else ("overdue", 7))


def marked_pmcc(tmp_path, mark):
    store, rows, near, far = joined(tmp_path)
    (kept,) = store["rules"].values()
    if mark == "XYZ":
        kept["rules"]["positions"] = {"XYZ": {"intent": "pmcc"}}
    elif mark:
        key = "XYZ-270301-1" if mark == "trade" else far
        kept["rules"]["trades"] = {key: {"intent": "pmcc"}}
    levels = store["records"][f"hand:{KEY}:22"]["trade"]["exit_levels"]
    levels["time_exit"] = {"date": "2027-03-29"}  # 21 days before the short expires is Good Friday
    return store, rows, near, far


@pytest.mark.parametrize("day", ["2027-04-05", "2027-04-16", "2027-04-30"])
def test_a_marked_pmccs_day_that_is_not_its_shorts_is_the_longs(tmp_path, day):
    """Before, on and after the day the short expires (04-16): only 03-29 is the short's own."""
    store, rows, near, far = marked_pmcc(tmp_path, "XYZ")
    levels = store["records"][f"hand:{KEY}:22"]["trade"]["exit_levels"]
    levels["time_exit"] = {"date": day}
    rows.append(fill(31, "Buy to Close", near, 1, 2.0, "2027-03-04T18:00:00Z"))
    ids = {"XYZ-270301-1": {"orders": ["21", "22"]}}
    found = run(store, rows, [held(far, 1, 6.0, 6.0)], ids=ids, session="2027-05-03")
    assert {o["order_id"]: o for o in found["orders"]}["22"]["time"]["result"] == "overdue"


@pytest.mark.parametrize("ids", [("a-1", "a-2"), ("a-2", "a-1")])
def test_the_row_order_of_an_assignment_does_not_choose_the_shares(ids):
    rows = [fill(10, "Buy to Open", "XYZ", 100, 95.0, f"{DAY}T16:00:00Z")] + buy_write(20, 96.0)
    rows += [{**r, "id": i} for r, i in zip(called_away(1, 100), ids, strict=True)]
    found = {r["id"][-2:]: (r["status"], r["gross"]) for r in built_from(rows)["records"]}
    assert found["20"] == ("closed", 600.0) and found["10"][0] == "open"


def test_an_order_the_history_does_not_hold_leaves_no_sum(spread):
    store, rows, _ = spread
    total = run(store, [], [])["totals"]["at_entry"]
    assert (total["closed"], total["not_in_history"]) == (0, 1)
    assert total["gross"] is None and total["net"] is None


def test_a_put_whose_shares_were_called_away_is_carried_not_missing(tmp_path):
    rows = [fill(11, "Sell to Open", SHORT, 1, 2.5)]
    store = saved(tmp_path, rows, [held(SHORT, -1, 2.5, 2.5)])
    sold = fill(30, "Sell to Open", CALL, 1, 1.0, "2027-03-15T17:00:00Z")
    away = [
        {**r, "id": f"b-{i}", "executed_at": "2027-04-16T21:00:00Z"}
        for i, r in enumerate(called_away(1, 100))
    ]
    found = run(store, rows + assigned(1, 100) + [sold] + away, session="2027-04-20")
    (order,) = found["orders"]
    assert order["status"] == audit.CARRIED and audit.CARRIED in order["stop"]["why"]
    assert found["totals"]["at_entry"]["not_in_history"] == 0


def test_shares_bought_with_the_order_are_part_of_its_last_day(tmp_path):
    rows = buy_write(20, 96.0)
    store = saved(tmp_path, rows, [held("XYZ", 100, 96.0, 96.0), held(CALL, -1, 2.0, 2.0)])
    (rec,) = store["records"].values()
    assert rec["risk"]["risk"] is not None
    rec["plan"]["time_exit"] = {"date": "2027-03-26", "rule": "credit.time_exit"}
    rows.append(fill(31, "Buy to Close", CALL, 1, 1.0, "2027-03-20T18:00:00Z"))
    time = one(store, rows, [held("XYZ", 100, 96.0, 96.0)], session="2027-04-02")["time"]
    assert (time["result"], time["days_past"]) == ("overdue", 7)
    rows.append(fill(32, "Sell to Close", "XYZ", 100, 97.0, "2027-03-29T18:00:00Z"))
    time = one(store, rows, session="2027-04-02")["time"]
    assert (time["result"], time["days_past"]) == ("past", 3)


def test_a_marked_pmccs_short_is_gone_when_every_contract_is_and_its_wing_is_no_part_of_it(tmp_path):
    """Two shorts sold with a wing that expires with them: one is bought back, then the other."""
    store, rows, near, far = marked_pmcc(tmp_path, "XYZ")
    wing = occ(NEAR, "C", 110)
    (short,) = [r for r in rows if r["symbol"] == near]
    short |= {"quantity": "2", "value": "400.0"}
    rows += [
        fill(22, "Buy to Open", wing, 2, 0.5),
        fill(31, "Buy to Close", near, 1, 2.0, "2027-03-03T18:00:00Z"),
    ]
    ids = {"XYZ-270301-1": {"orders": ["21", "22"]}}

    def time(legs):
        return {o["order_id"]: o for o in run(store, rows, legs, ids=ids, session="2027-04-05")["orders"]}[
            "22"
        ]["time"]["result"]

    longs = [held(far, 1, 6.0, 6.0), held(wing, 2, 0.5, 0.5)]
    assert time([*longs, held(near, -1, 2.0, 2.0)]) == "overdue"
    rows.append(fill(32, "Buy to Close", near, 1, 2.0, "2027-03-05T18:00:00Z"))
    assert time(longs) == "on time"


@pytest.mark.parametrize(
    ("first", "bought", "result", "days"),
    [
        ("2027-03-19", "2027-03-20", "on time", None),
        ("2027-04-09", None, "overdue", 7),
        ("2027-04-09", "2027-03-30", "past", 1),
    ],
)
@pytest.mark.parametrize("ended", ["bought back", "expired", "rolled"])
def test_a_pmccs_second_short_is_judged_by_its_own_dates(tmp_path, first, bought, result, days, ended):
    """An earlier short of the same long is over, however it ended, and says nothing of this one."""
    store, rows, near, far = marked_pmcc(tmp_path, "XYZ")
    store["records"][f"hand:{KEY}:22"]["trade"]["orders"] = 3
    (rows[0]["executed_at"],) = ("2027-02-01T17:00:00Z",)
    old, orders, at = occ(first, "C", 104), ["20", "21", "22"], "2027-02-26T17:00:00Z"
    if ended == "rolled":  # the contract was opened by a roll, so its trade is the order rolled from
        before = occ("2027-02-19", "C", 104)
        rows.append(fill(19, "Sell to Open", before, 1, 1.0, "2027-02-02T17:00:00Z"))
        rows.append(fill(20, "Buy to Close", before, 1, 1.0, "2027-02-10T17:00:00Z"))
        orders.insert(0, "19")
        store["records"][f"hand:{KEY}:22"]["trade"]["orders"] = 4
    rows.append(fill(20, "Sell to Open", old, 1, 1.0, "2027-02-10T17:00:00Z"))
    gone = fill(23, "Buy to Close", old, 1, 0.5, at)
    if ended == "expired":
        gone |= {
            "order_id": None,
            "transaction_type": "Receive Deliver",
            "transaction_sub_type": "Expiration",
            "value": "0.0",
        }
    else:
        orders.append("23")
        store["records"][f"hand:{KEY}:22"]["trade"]["orders"] += 1
    rows.append(gone)
    rows += [fill(31, "Buy to Close", near, 1, 2.0, f"{bought}T18:00:00Z")] if bought else []
    legs = [held(far, 1, 6.0, 6.0)] + ([] if bought else [held(near, -1, 2.0, 2.0)])
    found = run(store, rows, legs, ids={"XYZ-270301-1": {"orders": orders}}, session="2027-04-05")
    time = {o["order_id"]: o for o in found["orders"]}["22"]["time"]
    assert (time["result"], time["days_past"]) == (result, days)


@pytest.mark.parametrize("closed", [False, True])
def test_a_day_that_may_be_a_nearer_shorts_says_nothing_of_this_one(tmp_path, closed):
    """Held beside it when the plan was saved, whether or not it has been closed since."""
    store, rows, near, far = marked_pmcc(tmp_path, "XYZ")
    store["records"][f"hand:{KEY}:22"]["trade"]["orders"] = 3
    nearer = occ("2027-04-09", "C", 104)
    rows.append(fill(20, "Sell to Open", nearer, 1, 1.0, f"{DAY}T16:59:00Z"))
    rows += [fill(40, "Buy to Close", nearer, 1, 1.0, "2027-03-05T18:00:00Z")] if closed else []
    legs = [held(far, 1, 6.0, 6.0), held(near, -1, 2.0, 2.0)]
    legs += [] if closed else [held(nearer, -1, 1.0, 1.0)]
    found = run(store, rows, legs, ids={"XYZ-270301-1": {"orders": ["20", "21", "22"]}})
    time = {o["order_id"]: o for o in found["orders"]}["22"]["time"]
    assert time["result"] == "unknown" and "nearer" in time["why"]


def wheeled(tmp_path):
    """A put assigned on 03-09, and a call sold on its shares that took them away on 04-16."""
    rows = [fill(11, "Sell to Open", SHORT, 1, 2.5)]
    store = saved(tmp_path, rows, [held(SHORT, -1, 2.5, 2.5)])
    sold = fill(30, "Sell to Open", CALL, 1, 1.0, "2027-03-15T17:00:00Z")
    away = [
        {**r, "id": f"b-{i}", "executed_at": "2027-04-16T21:00:00Z"}
        for i, r in enumerate(called_away(1, 100))
    ]
    return store, rows + assigned(1, 100) + [sold] + away


def test_a_carried_put_has_no_verdict_and_closes_in_its_carriers_year(tmp_path):
    """Its rolls and later closes are filed under the trade that took its shares."""
    store, rows = wheeled(tmp_path)
    order = one(store, rows, session="2028-01-10", year="2027")
    assert order["time"]["result"] == order["stop"]["at_close"] == "unknown"
    later = run(store, rows, session="2028-01-10", year="2028")
    assert later["orders"] == [] and later["left_out"]["other_year"] == 1


@pytest.mark.parametrize("timing", ["at_entry", "late", None])
def test_money_carried_between_two_timings_leaves_neither_a_sum(tmp_path, timing):
    store, rows = wheeled(tmp_path)
    (put,) = store["records"].values()
    if timing:
        call = json.loads(json.dumps(put))
        call |= {"id": f"hand:{KEY}:30", "timing": timing}
        call["order"] |= {"order_id": "30", "opened": "2027-03-15"}
        store["records"][call["id"]] = call
    totals = run(store, rows, session="2027-04-20")["totals"]
    if timing == "at_entry":
        assert totals["at_entry"]["gross"] is not None
    else:
        assert all(
            t["gross"] is None and t["net"] is None and t["carried_across"] == 1 for t in totals.values()
        )


def test_a_pmcc_with_two_shorts_in_one_order_is_judged_by_the_nearer(tmp_path):
    near, later, far = occ(NEAR, "C", 103), occ("2027-04-30", "C", 104), occ(FAR, "C", 98)
    rows = [
        fill(21, "Buy to Open", far, 2, 6.0),
        fill(21, "Sell to Open", near, 1, 2.0),
        fill(21, "Sell to Open", later, 1, 2.5),
    ]
    store = saved(
        tmp_path, rows, [held(far, 2, 6.0, 6.0), held(near, -1, 2.0, 2.0), held(later, -1, 2.5, 2.5)]
    )
    (kept,) = store["rules"].values()
    kept["rules"]["positions"] = {"XYZ": {"intent": "pmcc"}}
    (rec,) = store["records"].values()
    rec["plan"]["time_exit"] = {"date": "2027-03-29", "rule": "debit.time_exit"}
    rows.append(fill(31, "Buy to Close", near, 1, 1.0, "2027-03-20T18:00:00Z"))
    legs = [held(far, 2, 6.0, 6.0), held(later, -1, 2.5, 2.5)]
    assert one(store, rows, legs, session="2027-04-05")["time"]["result"] == "on time"


@pytest.mark.parametrize(
    ("long_sold", "result"), [(None, "unknown"), ("2027-03-12", "unknown"), ("2027-03-08", "on time")]
)
@pytest.mark.parametrize("own", [True, False])
def test_an_earnings_diagonal_held_on_may_have_been_kept_by_the_rules(tmp_path, own, long_sold, result):
    """The day after the report closes a winner whole and keeps a loser's long: which it was is not saved."""
    day = {"date": "2027-03-08", "rule": "earnings_trade"}
    if own:
        near, far = occ(NEAR, "C", 103), occ(FAR, "C", 98)
        rows = [fill(22, "Buy to Open", far, 1, 6.0), fill(22, "Sell to Open", near, 1, 2.0)]
        store = saved(tmp_path, rows, [held(far, 1, 6.0, 6.0), held(near, -1, 2.0, 2.0)])
        store["records"][f"hand:{KEY}:22"]["plan"]["time_exit"] = day
    else:
        store, rows, near, far = joined(tmp_path)
        store["records"][f"hand:{KEY}:22"]["trade"]["exit_levels"]["time_exit"] = day
    rows.append(fill(31, "Buy to Close", near, 1, 2.0, "2027-03-08T18:00:00Z"))
    rows += [fill(32, "Sell to Close", far, 1, 5.0, f"{long_sold}T18:00:00Z")] if long_sold else []
    legs = [] if long_sold else [held(far, 1, 6.0, 5.0)]
    found = run(store, rows, legs, ids={"XYZ-270301-1": {"orders": ["21", "22"]}}, session="2027-03-15")
    assert {o["order_id"]: o for o in found["orders"]}["22"]["time"]["result"] == result


def test_an_earnings_trade_with_no_later_long_is_held_to_its_day(spread):
    store, rows, legs = spread
    (rec,) = store["records"].values()
    rec["plan"]["time_exit"] = {"date": "2027-03-08", "rule": "earnings_trade"}
    assert one(store, rows, legs)["time"]["result"] == "overdue"


def test_a_carried_wheel_put_is_still_a_review(tmp_path):
    store, rows = wheeled(tmp_path)
    (rec,) = store["records"].values()
    rec["plan"]["wheel_put"] = True
    assert one(store, rows, session="2027-04-20")["time"]["result"] == "review only"
