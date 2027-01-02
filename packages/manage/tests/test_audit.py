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
    built = traderecord.from_snapshot(snapshot)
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
    assert (stop["sessions_read"], stop["sessions_unread"]) == (2, 1)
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
    assert (stop["sessions_read"], stop["sessions_unread"]) == (0, 1)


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
    half = one(store, rows + gone, session=DAY, **SAME)["stop"]
    assert half["at_close"] == "pending settlement"  # its legs are gone and its cash is not booked yet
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
