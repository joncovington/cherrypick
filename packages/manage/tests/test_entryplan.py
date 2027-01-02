"""The exit plan of each hand order, recorded once at entry (entryplan.py). Invented names, prices and ids."""

import ast
import copy
import json
from datetime import date
from types import SimpleNamespace

import pytest

from cherrypick.manage import __main__ as cli
from cherrypick.manage import entryplan, exitplan
from cherrypick.manage import evaluate as ev
from cherrypick.manage import rules as _rules

RULES = _rules.effective(None)[0]
DAY = "2027-03-01"
FILLED = f"{DAY}T17:00:00Z"
TAKEN = f"{DAY}T12:02:00-0500"  # two minutes after the fill
NEAR, FAR = "2027-04-16", "2027-05-21"
KEY = "acct-0001"


def occ(exp, right, strike, root="XYZ"):
    return f"{root:<6}{exp.replace('-', '')[2:]}{right}{int(strike * 1000):08d}"


def fill(oid, action, symbol, qty, price, at=FILLED, root="XYZ"):
    share = symbol == root
    value = (1 if action.startswith("Sell") else -1) * qty * price * (1 if share else 100)
    return {
        "id": f"{oid}-{symbol}-{action}",
        "order_id": oid,
        "executed_at": at,
        "transaction_type": "Trade",
        "transaction_sub_type": action,
        "action": action,
        "instrument_type": "Equity" if share else "Equity Option",
        "symbol": symbol,
        "underlying_symbol": root,
        "quantity": str(qty),
        "price": str(price),
        "value": str(value),
        "net_value": str(value - 1.0),
        "commission": "-1.0",
        "clearing_fees": "0.0",
        "regulatory_fees": "0.0",
        "proprietary_index_option_fees": "0.0",
    }


def held(symbol, qty, opened, mid, root="XYZ"):
    share = symbol == root
    per = 1 if share else 100
    return {
        "symbol": symbol,
        "underlying": root,
        "instrument_type": "Equity" if share else "Equity Option",
        "quantity": float(qty),
        "right": None if share else symbol[12],
        "strike": None if share else int(symbol[13:]) / 1000,
        "expiration": None if share else f"20{symbol[6:8]}-{symbol[8:10]}-{symbol[10:12]}",
        "open_price": opened,
        "bid": round(mid - 0.02, 2),
        "ask": round(mid + 0.02, 2),
        "mid": mid,
        "mark_source": "feed",
        "mark_age_seconds": 1.0,
        "priced": True,
        "value": qty * mid * per,
        "open_pl": qty * (mid - opened) * per,
    }


def snap(
    rows, legs, *, root="XYZ", taken=TAKEN, session=DAY, nlv=20000.0, orders=(), ledger=None, spot=100.0
):
    return {
        "session": session,
        "generated_at": taken,
        "positions": {
            "ok": True,
            "accounts": [
                {
                    "account": "****0001",
                    "account_key": KEY,
                    "designated": True,
                    "error": None,
                    "account_type": {"type_name": "Roth IRA"},
                    "balances": {"net_liquidating_value": nlv},
                    "underlyings": [{"underlying": root, "legs": legs}] if legs else [],
                }
            ],
        },
        "metrics": {root: {"last": spot}},
        "transactions": {root: rows},
        "history_account": KEY,
        "account_transactions": rows,
        "working_orders": list(orders),
        "live_ledger_positions": ledger if ledger is not None else {"meic": {"positions": [], "error": None}},
    }


def put_spread(oid=11, at=FILLED, root="XYZ", exp=NEAR):
    """A 95/90 put credit spread sold at 1.50, marked at 1.40."""
    short, long = occ(exp, "P", 95, root), occ(exp, "P", 90, root)
    return (
        [
            fill(oid, "Sell to Open", short, 1, 2.5, at, root),
            fill(oid, "Buy to Open", long, 1, 1.0, at, root),
        ],
        [held(short, -1, 2.5, 2.35, root), held(long, 1, 1.0, 0.95, root)],
    )


def call_spread(oid=12):
    a, b = occ(NEAR, "C", 100), occ(NEAR, "C", 105)
    return (
        [fill(oid, "Buy to Open", a, 1, 4.0), fill(oid, "Sell to Open", b, 1, 2.0)],
        [held(a, 1, 4.0, 4.1), held(b, -1, 2.0, 2.05)],
    )


def calendar(oid=13):
    far, near = occ(FAR, "C", 100), occ(NEAR, "C", 100)
    return (
        [fill(oid, "Buy to Open", far, 1, 5.0), fill(oid, "Sell to Open", near, 1, 3.5)],
        [held(far, 1, 5.0, 5.05), held(near, -1, 3.5, 3.5)],
    )


def judge(snapshot, rules=RULES):
    return ev.evaluate(snapshot, rules, [])


def run(snapshot, path, rules=RULES):
    return entryplan.record(snapshot, judge(snapshot, rules), rules, path)


def stored(path):
    return json.loads(path.read_text(encoding="utf-8"))


def records(path):
    return {k.rsplit(":", 1)[-1]: v for k, v in stored(path)["records"].items()}


@pytest.fixture
def path(tmp_path):
    return tmp_path / "entry-plans.json"


def test_a_hand_order_is_recorded_once_and_a_loops_is_not(path):
    rows, legs = put_spread()
    more, other = call_spread()
    ledger = {
        "meic": {
            "error": None,
            "positions": [{"key": "12", "arm": None, "orders": [{"order_id": "12", "role": "entry"}]}],
        }
    }
    s = snap(rows + more, legs + other, ledger=ledger)
    assert len(run(s, path)["added"]) == 1
    (rec,) = records(path).values()
    assert rec["order"]["order_id"] == "11" and rec["timing"] == "at_entry" and rec["gap_seconds"] == 120.0
    plan = rec["plan"]
    assert plan["stop"]["pnl_gross"] == -150.0 and plan["stop"]["basis"] == "credit"
    assert plan["take_profit"]["pnl_gross"] == 75.0
    # 21 days before expiry is Good Friday, so the next trading day.
    assert plan["time_exit"]["date"] == "2027-03-29" and plan["time_exit"]["rule"] == "credit.time_exit"
    assert run(s, path)["added"] == []


def test_the_store_is_written_once(path):
    rows, legs = put_spread()
    run(snap(rows, legs), path)
    first = records(path)["11"]
    moved = copy.deepcopy(rows)
    moved[0]["price"], moved[0]["value"] = "2.6", "260.0"
    for _ in range(2):  # named once, however often it is read again
        run(snap(moved, legs), path)
    assert records(path)["11"] == first
    assert stored(path)["differs"] == [f"hand:{KEY}:11"]


@pytest.mark.parametrize("text", ["{not json", "[]", '{"records": {}}', '{"since": null}'])
def test_a_damaged_store_is_left_alone(path, text):
    path.write_text(text, encoding="utf-8")
    out = run(snap(*put_spread()), path)
    assert "cannot be read" in out["errors"]["store"] and out["added"] == []
    assert path.read_text(encoding="utf-8") == text


@pytest.mark.parametrize(
    "taken, session, timing, why",
    [
        (f"{DAY}T12:10:00-0500", DAY, "at_entry", None),
        (f"{DAY}T12:10:01-0500", DAY, "late", "more than 600 seconds"),
        (f"{DAY}T11:59:00-0500", DAY, "late", "stamped after"),
        ("2027-03-02T12:02:00-0500", "2027-03-02", "late", "earlier session"),
        (f"{DAY}T12:02:00", DAY, "late", "no readable time"),
    ],
)
def test_a_plan_made_after_the_fact_says_late(path, taken, session, timing, why):
    path.write_text(json.dumps({"since": DAY, "rules": {}, "records": {}, "differs": []}), encoding="utf-8")
    run(snap(*put_spread(), taken=taken, session=session), path)
    (rec,) = records(path).values()
    assert rec["timing"] == timing
    assert rec["late_reason"] is None if why is None else why in rec["late_reason"]
    # The dates count from the fill, whenever the plan was made.
    assert rec["plan"]["time_exit"]["date"] == "2027-03-29"
    # The account's size is known only from a snapshot of the order's own session.
    assert (rec["risk"]["net_liq"] is None) == (session != DAY)


def test_the_gap_runs_from_the_last_fill(path):
    rows, legs = put_spread()
    rows[1]["executed_at"] = f"{DAY}T17:01:30Z"
    run(snap(rows, legs), path)
    assert records(path)["11"]["gap_seconds"] == 30.0


@pytest.mark.parametrize("make", [put_spread, call_spread, calendar])
def test_a_lone_orders_plan_is_the_evaluations_own(path, make):
    rows, legs = make()
    s = snap(rows, legs)
    (trade,) = judge(s)["accounts"][0]["trades"]
    run(s, path)
    (rec,) = records(path).values()
    assert rec["trade"]["whole"]
    levels, plan = trade["exit_levels"], rec["plan"]
    for name in ("stop", "take_profit"):
        assert plan[name]["close_value"] == levels[name]["close_value"]
    assert plan["time_exit"]["date"] == levels["time_exit"]["date"]
    assert ("price_stop" in levels) == (make is calendar)
    if make is calendar:
        assert (plan["price_stop"]["low"], plan["price_stop"]["high"]) == (
            levels["price_stop"]["low"],
            levels["price_stop"]["high"],
        )


@pytest.mark.parametrize("make", [put_spread, call_spread, calendar])
def test_an_order_judged_by_itself_gets_the_same_plan(path, tmp_path, make):
    """The path an order that joined a trade takes, on one that did not: the two must agree."""
    s = snap(*make())
    result = judge(s)
    run(s, path)
    alone = copy.deepcopy(result)
    alone["accounts"][0]["trades"] = []
    other = tmp_path / "alone.json"
    entryplan.record(s, alone, RULES, other)
    (a,), (b,) = records(path).values(), records(other).values()
    assert b["trade"] is None and a["plan"] == b["plan"]


def test_the_record_freezes_its_inputs(path):
    rows, legs = put_spread()
    run(snap(rows, legs), path)
    first = records(path)["11"]
    assert first["order"]["cash"] == 150.0 and first["order"]["fees"] == 2.0
    risk = first["risk"]
    assert (risk["risk"], risk["net_liq"], risk["share"], risk["cap"]) == (350.0, 20000.0, 0.0175, 0.035)
    assert risk["cap_key"] == "portfolio.candidates.per_trade_risk_pct"
    assert first["quotes"]["spot"] == 100.0 and first["quotes"]["legs"][0]["mark_source"] == "feed"
    assert stored(path)["rules"][first["rules"]]["rules"] == RULES

    changed = _rules.effective({"credit": {"stop": {"loss_multiple_of_credit": 2.0}}})[0]
    more, other = call_spread()
    run(snap(rows + more, legs + other, nlv=10000.0), path, changed)
    assert records(path)["11"] == first
    assert records(path)["12"]["risk"]["net_liq"] == 10000.0
    assert len(stored(path)["rules"]) == 2


def test_an_unread_fee_is_null_not_zero(path):
    rows, legs = put_spread()
    rows[0]["net_value"] = None
    run(snap(rows, legs), path)
    assert records(path)["11"]["order"]["fees"] is None


def closed(rows, at=f"{DAY}T17:01:00Z"):
    out = []
    for r in rows:
        action = "Buy to Close" if r["action"] == "Sell to Open" else "Sell to Close"
        out.append(fill(99, action, r["symbol"], int(r["quantity"]), float(r["price"]) + 0.1, at))
    return out


def test_an_order_closed_before_it_was_seen_has_no_modelled_line(path):
    far, near = occ(FAR, "C", 98), occ(NEAR, "C", 100)
    rows = [fill(13, "Buy to Open", far, 1, 5.0), fill(13, "Sell to Open", near, 1, 3.5)]
    run(snap(rows + closed(rows), []), path)
    (rec,) = records(path).values()
    plan = rec["plan"]
    assert plan["priced_from"] == "fills" and rec["quotes"] is None
    assert plan["stop"]["pnl_gross"] == -75.0 and plan["time_exit"]["date"] == "2027-03-31"
    assert plan["take_profit"] is None and plan["price_stop"] is None
    assert "needs a quote" in plan["missing"]["take_profit"]
    assert "needs a quote" in plan["missing"]["price_stop"]


@pytest.mark.parametrize("make", [put_spread, call_spread])
def test_a_single_expiry_needs_no_quote(path, tmp_path, make):
    rows, legs = make()
    run(snap(rows, legs), path)
    gone = tmp_path / "gone.json"
    run(snap(rows + closed(rows), []), gone)
    (a,), (b,) = records(path).values(), records(gone).values()
    assert b["plan"]["priced_from"] == "fills"
    assert {k: v for k, v in a["plan"].items() if k != "priced_from"} == {
        k: v for k, v in b["plan"].items() if k != "priced_from"
    }


def test_two_orders_in_one_chain_keep_a_plan_each(path):
    """Two diagonals opened three days apart that sold the same near call: one trade, two plans."""
    a, b, near = occ(FAR, "C", 100), occ(FAR, "C", 98), occ(NEAR, "C", 105)
    first = [fill(21, "Buy to Open", a, 1, 3.0), fill(21, "Sell to Open", near, 1, 1.0)]
    run(snap(first, [held(a, 1, 3.0, 3.0), held(near, -1, 1.0, 1.0)]), path)
    later = "2027-03-04"
    second = [
        fill(22, "Buy to Open", b, 1, 4.0, f"{later}T17:00:00Z"),
        fill(22, "Sell to Open", near, 1, 1.2, f"{later}T17:00:00Z"),
    ]
    legs = [held(a, 1, 3.0, 3.1), held(b, 1, 4.0, 4.0), held(near, -2, 1.1, 1.2)]
    s = snap(first + second, legs, taken=f"{later}T12:02:00-0500", session=later)
    (trade,) = judge(s)["accounts"][0]["trades"]
    run(s, path)
    one, two = records(path)["21"], records(path)["22"]
    assert (one["plan"]["stop"]["pnl_gross"], two["plan"]["stop"]["pnl_gross"]) == (-100.0, -140.0)
    assert one["plan"]["time_exit"]["date"] == "2027-03-31"
    assert two["plan"]["time_exit"]["date"] == "2027-04-05"  # day 30 is a Saturday
    assert one["trade"]["whole"] and not two["trade"]["whole"]
    assert two["trade"]["orders"] == 2 and two["trade"]["trade_id"] == trade["trade_id"]
    assert two["trade"]["exit_levels"] == trade["exit_levels"]
    assert two["trade"]["exit_levels"]["stop"]["close_value"] == 240.0


def test_a_roll_and_a_partial_close_leave_the_record_alone(path):
    short, long = occ(NEAR, "P", 95), occ(NEAR, "P", 90)
    rows = [fill(11, "Sell to Open", short, 2, 2.5), fill(11, "Buy to Open", long, 2, 1.0)]
    run(snap(rows, [held(short, -2, 2.5, 2.4), held(long, 2, 1.0, 1.0)]), path)
    first = records(path)
    later = "2027-03-03"
    at = f"{later}T17:00:00Z"
    new_short, new_long = occ(FAR, "P", 95), occ(FAR, "P", 90)
    rows += [
        fill(31, "Buy to Close", short, 1, 2.0, at),
        fill(31, "Sell to Close", long, 1, 0.8, at),
        fill(32, "Buy to Close", short, 1, 2.0, at),
        fill(32, "Sell to Close", long, 1, 0.8, at),
        fill(32, "Sell to Open", new_short, 1, 3.0, at),
        fill(32, "Buy to Open", new_long, 1, 1.5, at),
    ]
    legs = [held(new_short, -1, 3.0, 3.0), held(new_long, 1, 1.5, 1.5)]
    out = run(snap(rows, legs, taken=f"{later}T12:02:00-0500", session=later), path)
    assert out["added"] == [] and records(path) == first and stored(path)["differs"] == []


def test_a_roll_of_lots_older_than_the_history_is_no_opening(path):
    """Nothing in the history says what it closed, so its own rows have to."""
    rows, legs = put_spread()
    rows.append(fill(11, "Buy to Close", occ("2027-03-19", "P", 95), 1, 2.0))
    assert run(snap(rows, legs), path)["added"] == []


def test_a_loop_claiming_an_order_later_is_noted_not_rewritten(path):
    rows, legs = put_spread()
    run(snap(rows, legs), path)
    first = records(path)["11"]
    ledger = {
        "meic": {"error": None, "positions": [{"key": "7", "orders": [{"order_id": "11", "role": "entry"}]}]}
    }
    assert run(snap(rows, legs, ledger=ledger), path)["claimed"] == 1
    assert run(snap(rows, legs, ledger=ledger), path)["claimed"] == 0
    assert records(path)["11"] == {**first, "claimed": {"loop": "meic", "session": DAY}}


def test_an_account_not_in_the_snapshot_is_not_claimed_in(path):
    """Only an account read this time can say whose its orders are."""
    run(snap(*put_spread()), path)
    store = stored(path)
    (rec,) = store["records"].values()
    rec["order"]["account"] = "gone-0001"  # the same last four as the one read
    path.write_text(json.dumps(store), encoding="utf-8")
    ledger = {
        "meic": {"error": None, "positions": [{"key": "7", "orders": [{"order_id": "11", "role": "entry"}]}]}
    }
    run(snap(*put_spread(), ledger=ledger), path)
    assert records(path)["11"]["claimed"] is None


def test_a_ledger_error_records_nothing(path):
    s = snap(*put_spread(), ledger={"meic": {"error": "locked", "positions": []}})
    out = run(s, path)
    assert out["added"] == [] and out["errors"] == {"****0001": "meic: locked"}
    s = snap(*put_spread())
    del s["live_ledger_positions"]  # with no copy every loop order would read as the hand's
    assert run(s, path)["added"] == [] and records(path) == {}


def test_an_order_still_filling_waits(path):
    rows, legs = put_spread()
    out = run(snap(rows, legs, orders=[{"id": 11, "status": "Live"}]), path)
    assert out["waiting"] == 1 and records(path) == {}
    assert len(run(snap(rows, legs, orders=[{"id": 11, "status": "Filled"}]), path)["added"]) == 1


def test_the_store_never_reaches_back_past_its_first_session(path):
    out = run(snap(*put_spread(at="2027-02-26T17:00:00Z")), path)
    assert out["added"] == [] and stored(path)["since"] == DAY


def test_shares_are_recorded_with_no_levels(path):
    run(snap([fill(41, "Buy to Open", "XYZ", 100, 100.0)], [held("XYZ", 100, 100.0, 100.0)]), path)
    plan = records(path)["41"]["plan"]
    assert all(plan[name] is None for name in entryplan.LINES)
    assert set(plan["missing"].values()) == {"no rule sets one for shares"}


def test_turned_off_it_writes_nothing(path):
    assert run(snap(*put_spread()), path, _rules.effective({"entry_plan": {"enabled": False}})[0]) is None
    assert not path.exists()


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MANAGE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cli._stream_request, "register", lambda result: None)
    rules = tmp_path / "rules.json"
    rules.write_text("{}", encoding="utf-8")
    return tmp_path


def evaluate_file(home, snapshot):
    source = home / "incoming.json"
    source.write_text(json.dumps(snapshot), encoding="utf-8")
    return cli.cmd_evaluate(SimpleNamespace(snapshot=str(source), rules=str(home / "rules.json")))


def test_a_rerun_or_a_remark_mints_nothing(home):
    out = evaluate_file(home, snap(*put_spread()))
    assert out["entry_plans"]["added"] == 1
    kept = json.loads((home / f"snapshot-{DAY}.json").read_text(encoding="utf-8"))
    assert kept["entry_plans"] == [f"hand:{KEY}:11"]
    store = home / "entry-plans.json"
    store.unlink()
    args = SimpleNamespace(session=DAY, rules=str(home / "rules.json"))
    assert cli.cmd_reevaluate(args)["entry_plans"] is None
    assert cli._run(snap(*put_spread()), args.rules, store=False)["entry_plans"] is None
    assert evaluate_file(home, kept)["entry_plans"] is None
    assert not store.exists()


def test_a_failure_never_costs_the_evaluation(home, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("no")

    monkeypatch.setattr(cli._entryplan, "record", broken)
    out = evaluate_file(home, snap(*put_spread()))
    assert out["ok"] and out["entry_plans"]["error"] == "RuntimeError: no"
    assert (home / f"eval-{DAY}.json").exists()


def test_the_cap_names_the_key_it_was_read_from():
    cands = copy.deepcopy(RULES["portfolio"]["candidates"])
    cands[_rules.RISK_BY_SHAPE] = {"jade lizard": 0.05}
    assert _rules.per_trade_risk_pct(cands, "jade lizard (put wing)") == 0.05
    assert _rules.per_trade_risk_key(cands, "jade lizard (put wing)").endswith("by_shape.jade lizard")


def test_the_lines_are_the_ones_the_screeners_show():
    s = snap(*put_spread())
    (trade,) = judge(s)["accounts"][0]["trades"]
    found = exitplan.lines(trade, date.fromisoformat(DAY), RULES)
    assert found["stop"]["rule"] == "credit.stop" and found["stop"]["close_value"] == -300.0


def test_the_record_reaches_no_broker_network_or_order():
    tree = ast.parse(open(entryplan.__file__, encoding="utf-8").read())
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom):
            names |= {f"{n.module}.{a.name}" for a in n.names}
    banned = (
        "broker",
        "tastytrade",
        "alpaca",
        "requests",
        "httpx",
        "socket",
        "urllib",
        "order",
        "orchestrator",
    )
    assert not [name for name in names if any(word in name.lower() for word in banned)]
