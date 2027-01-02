"""What was done with each closing order on a hand trade (exitorders.py). Invented names, prices and ids."""

import ast
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_entryplan import DAY, KEY, TAKEN, put_spread, snap

from cherrypick.manage import __main__ as cli
from cherrypick.manage import evaluate as ev
from cherrypick.manage import exitorders, exitticket
from cherrypick.manage import rules as _rules

RULES = _rules.effective(None)[0]
ROWS, HELD = put_spread()
ENTRY = f"hand:{KEY}:11"
AT = f"{DAY}T17:01:00Z"  # a minute before the snapshot


def order(oid, *, status="Live", kind="Limit", price="-0.75", at=AT, **kw):
    """A good-til-cancelled order closing the 95/90 put spread."""
    left = 0 if status == "Filled" else 1
    return {
        "id": oid,
        "status": status,
        "underlying_symbol": "XYZ",
        "order_type": kind,
        "time_in_force": "GTC",
        "price": price,
        "stop_trigger": None,
        "size": "1",
        "received_at": at,
        "updated_at": at,
        "cancelled_at": None,
        "terminal_at": None,
        "replaces_order_id": None,
        "replacing_order_id": None,
        "complex_order_id": None,
        "complex_order_tag": None,
        "source": "phone",
        "external_identifier": None,
        "reject_reason": None,
        "legs": [
            {
                "symbol": x["symbol"],
                "action": "Buy to Close" if x["quantity"] < 0 else "Sell to Close",
                "quantity": 1,
                "remaining_quantity": left,
            }
            for x in HELD
        ],
        **kw,
    }


def done(oid, status, at, **kw):
    return order(oid, status=status, terminal_at=at, cancelled_at=at if status == "Cancelled" else None, **kw)


def pair(limit, stop):
    return [{**limit, "complex_order_id": 900}, {**stop, "complex_order_id": 900, "order_type": "Stop Limit"}]


def run(path, orders, **kw):
    snapshot = {**snap(ROWS, HELD, **kw), "order_history": orders, "order_history_error": None}
    result = ev.evaluate(snapshot, RULES, [])
    exitticket.attach(snapshot, result, RULES)
    return exitorders.record(snapshot, result, path)


def stored(path):
    return {k.split(":")[-1]: v for k, v in json.loads(path.read_text(encoding="utf-8"))["orders"].items()}


def names(rec):
    return [e["event"] for e in rec["events"]]


@pytest.fixture
def path(tmp_path):
    return tmp_path / "exit-orders.json"


def test_a_placed_order_is_recorded_with_its_trade_and_plan(path):
    out = run(path, [order(31, kind="Stop Limit", price="-3.10", stop_trigger="3.00")])
    assert out == {"orders": 1, "events": 1, "loops": 0, "errors": {}}
    rec = stored(path)["31"]
    assert rec["entry"] == ENTRY and rec["candidates"] == 1 and rec["trade_id"]
    assert rec["planned"]["stop"] == {"net_price": 3.0, "net_side": "db"}
    assert rec["placed_by"] == "outside" and rec["source"] == "phone" and rec["ended"] is None
    (event,) = rec["events"]
    assert (event["event"], event["at"], event["stop_trigger"]) == ("placed", AT, "3.00")
    # Sold at 1.50, 1.40 to buy back at the reading a minute later.
    assert event["trade"] == {
        "close_value": -140.0,
        "pnl_gross": pytest.approx(10.0),
        "read_at": TAKEN,
        "gap_seconds": 60.0,
    }


def test_reading_it_again_adds_nothing(path):
    run(path, [order(31)])
    before = path.read_bytes()
    assert run(path, [order(31)])["events"] == 0
    assert path.read_bytes() == before


def test_an_ended_order_read_again_ends_once(path):
    """Each reading goes back over the last few days, so an ended order comes back."""
    gone = done(31, "Cancelled", AT)
    run(path, [gone])
    before = path.read_bytes()
    assert run(path, [gone])["events"] == 0 and path.read_bytes() == before


def test_events_are_added_and_never_written_over(path):
    run(path, [order(31)])
    first = stored(path)["31"]["events"]
    run(path, [order(31, price="-0.60", updated_at=f"{DAY}T17:01:30Z")])
    run(path, [done(31, "Cancelled", f"{DAY}T17:01:40Z", price="-0.60")])
    rec = stored(path)["31"]
    assert names(rec) == ["placed", "changed", "cancelled outside"]
    assert rec["events"][:1] == first
    assert rec["events"][1]["moved_from"]["price"] == "-0.75" and rec["events"][1]["price"] == "-0.60"


def test_a_moved_stop_reads_as_moved_not_cancelled(path):
    """The broker's apps move an order by cancelling it and placing another."""
    old = done(31, "Cancelled", AT, stop_trigger="3.00", replacing_order_id=32)
    run(path, [old, order(32, stop_trigger="5.00", replaces_order_id=31, at=f"{DAY}T17:01:01Z")])
    recs = stored(path)
    assert recs["31"]["ended"] == "replaced"
    moved = recs["32"]["events"][0]
    assert moved["replaces"] == "31"
    assert (moved["moved_from"]["stop_trigger"], moved["stop_trigger"]) == ("3.00", "5.00")


def test_the_side_cancelled_by_the_others_fill_is_not_a_persons_cancel(path):
    filled, cancelled = f"{DAY}T17:01:10Z", f"{DAY}T17:01:11Z"
    run(path, pair(done(31, "Filled", filled), done(32, "Cancelled", cancelled)))
    recs = stored(path)
    assert (recs["31"]["ended"], recs["32"]["ended"]) == ("filled", "other side filled")


def test_a_stop_cancelled_well_before_the_other_side_filled_is_a_persons(path):
    run(path, pair(done(31, "Filled", f"{DAY}T17:01:10Z"), done(32, "Cancelled", f"{DAY}T15:00:00Z")))
    assert stored(path)["32"]["ended"] == "cancelled outside"


def test_an_unlinked_fill_explains_no_cancel(path):
    run(path, [done(31, "Filled", AT), done(32, "Cancelled", AT)])
    assert stored(path)["32"]["ended"] == "cancelled outside"


def test_a_day_order_entered_after_the_close_and_cancelled_next_morning_was_cancelled(path):
    """The broker says `Expired` of a day order that ran out, so no clock is asked about a cancel."""
    at, gone = "2027-02-26T22:00:00Z", f"{DAY}T14:20:00Z"
    run(path, [done(31, "Cancelled", gone, received_at=at, time_in_force="Day")])
    assert stored(path)["31"]["ended"] == "cancelled outside"


def test_a_cancel_the_broker_gives_no_time_for_is_unknown(path):
    run(path, [order(31, status="Removed", terminal_at=AT)])
    assert stored(path)["31"]["ended"] == "unknown"


def test_an_event_after_the_positions_were_read_has_no_state(path):
    """The order history is read a minute or more after them, so its newest orders are not in them."""
    snapshot = {
        **snap(ROWS, HELD),
        "started_at": f"{DAY}T17:00:30Z",
        "order_history": [order(31), order(32, at=f"{DAY}T17:00:00Z")],
        "order_history_error": None,
    }
    result = ev.evaluate(snapshot, RULES, [])
    exitticket.attach(snapshot, result, RULES)
    exitorders.record(snapshot, result, path)
    late, early = (stored(path)[x]["events"][0]["trade"] for x in ("31", "32"))
    assert late == {"why_none": "the positions were read before it"}
    assert early["gap_seconds"] == 30.0 and early["read_at"] == snapshot["started_at"]


def test_an_account_left_out_of_a_reading_keeps_its_own_place(path):
    """A login that cannot be read is not in the snapshot at all: its orders are caught up later."""
    run(path, [order(31)])
    store = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(
        json.dumps({**store, "read_through": {KEY: "x", "other": "2027-02-20"}}), encoding="utf-8"
    )
    run(path, [order(31)])
    assert json.loads(path.read_text(encoding="utf-8"))["read_through"] == {KEY: DAY, "other": "2027-02-20"}


@pytest.mark.parametrize(
    ("status", "ended"), [("Expired", "expired"), ("Rejected", "rejected"), ("Odd", "unknown")]
)
def test_the_other_ends(path, status, ended):
    run(path, [done(31, status, AT)])
    assert stored(path)["31"]["ended"] == ended


def test_a_cancel_still_being_asked_for_has_not_ended(path):
    run(path, [order(31, status="Cancel Requested")])
    assert stored(path)["31"]["ended"] is None


def test_a_part_fill_is_an_event(path):
    part = order(31)
    part["legs"][0]["remaining_quantity"] = 0
    run(path, [part])
    assert names(stored(path)["31"]) == ["placed", "part filled"]


def test_the_trades_state_is_given_only_when_it_was_read(path):
    run(path, [order(31, at="2027-02-26T17:00:00Z"), done(32, "Cancelled", AT)])
    assert stored(path)["31"]["events"][0]["trade"] == {"why_none": "no reading that session"}
    assert "close_value" in stored(path)["32"]["events"][1]["trade"]


LOOP = {"meic": {"error": None, "positions": [{"key": "7", "orders": [{"order_id": "31", "role": "stop"}]}]}}


def test_a_loops_orders_are_left_out(path):
    orders = [order(31), order(32, external_identifier="cp-abc"), order(33, external_identifier="ldr.s.x")]
    out = run(path, orders, ledger=LOOP)
    assert out["loops"] == 3 and stored(path) == {}


def test_who_placed_it(path):
    run(path, [order(31, external_identifier="exit.1"), order(32, external_identifier="meic-1"), order(33)])
    assert [r["placed_by"] for r in stored(path).values()] == ["ticket", "broker tool", "outside"]


def test_an_opening_order_a_roll_and_shares_are_left_out(path):
    opening, roll, shares = order(31), order(32), order(33)
    for leg in opening["legs"]:
        leg["action"] = leg["action"].replace("Close", "Open")
    roll["legs"][0]["action"] = "Sell to Open"
    shares["legs"] = [{"symbol": "XYZ", "action": "Sell to Close", "quantity": 9, "remaining_quantity": 9}]
    assert run(path, [opening, roll, shares])["orders"] == 0


def test_an_order_on_no_known_trade_is_kept_and_says_so(path):
    other = order(31)
    for leg in other["legs"]:
        leg["symbol"] = leg["symbol"].replace("XYZ", "QRS")
    run(path, [other])
    rec = stored(path)["31"]
    assert (rec["entry"], rec["trade_id"], rec["candidates"]) == (None, None, 0)


def test_an_unread_history_or_ledger_records_nothing_and_is_read_again(path):
    run(path, [order(31)])
    assert json.loads(path.read_text(encoding="utf-8"))["read_through"] == {KEY: DAY}
    later = {"session": "2027-03-02", "taken": "2027-03-02T12:02:00-0500"}
    snapshot = {**snap(ROWS, HELD, **later), "order_history": None, "order_history_error": "timed out"}
    out = exitorders.record(snapshot, ev.evaluate(snapshot, RULES, []), path)
    assert out["errors"] == {"****0001": "timed out"}
    assert json.loads(path.read_text(encoding="utf-8"))["read_through"] == {
        KEY: DAY
    }  # so that day is read again
    broken = {"meic": {"error": "locked", "positions": []}}
    assert run(path, [order(32)], ledger=broken)["errors"] and "32" not in stored(path)


def test_a_damaged_store_is_left_alone(path):
    path.write_text("{", encoding="utf-8")
    assert "cannot be read" in run(path, [order(31)])["errors"]["store"]
    assert path.read_text(encoding="utf-8") == "{"


def test_a_snapshot_with_no_history_records_nothing(path):
    snapshot = snap(ROWS, HELD)
    assert exitorders.record(snapshot, ev.evaluate(snapshot, RULES, []), path) is None
    assert not path.exists()


def test_only_a_full_snapshot_records(tmp_path, monkeypatch):
    monkeypatch.setenv("MANAGE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cli._stream_request, "register", lambda result: None)
    source = tmp_path / "in.json"
    snapshot = {**snap(ROWS, HELD), "order_history": [order(31)], "order_history_error": None}
    source.write_text(json.dumps(snapshot), encoding="utf-8")
    assert cli.cmd_evaluate(SimpleNamespace(snapshot=str(source), rules=None))["exit_orders"]["orders"] == 1
    (tmp_path / "exit-orders.json").unlink()
    assert cli.cmd_reevaluate(SimpleNamespace(session=DAY, rules=None))["exit_orders"] is None
    assert not (tmp_path / "exit-orders.json").exists()


def test_it_reaches_no_broker_network_or_order():
    tree = ast.parse(Path(exitorders.__file__).read_text(encoding="utf-8"))
    names = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not {m for m in names if "broker" in m or "execution" in m}
    assert {m for m in names if m.startswith("cherrypick.core")} == {"cherrypick.core.jsonio"}
