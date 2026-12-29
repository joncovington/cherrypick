"""What every live broker adapter must do, whichever broker is behind it.

The live loops read an adapter's answers by key and by status string, and rely on its duplicate-order
protocol. These are those promises, run over each adapter in `broker_harness.HARNESSES`: a second
broker is one more harness, held to the same tests."""

from __future__ import annotations

import pytest
from broker_harness import HARNESSES, condor_spec

from cherrypick.core import execution


@pytest.fixture(autouse=True)
def _fresh_loop():
    execution.Broker._shared_loop = None
    yield
    if execution.Broker._shared_loop is not None:
        execution.Broker._shared_loop.close()
    execution.Broker._shared_loop = None


@pytest.fixture(params=sorted(HARNESSES))
def venue(request, monkeypatch):
    return HARNESSES[request.param](monkeypatch)


# --------------------------------------------------------------------------- placing
def test_a_live_place_answers_with_the_order_id_and_the_identity(venue):
    out = venue.adapter().place(condor_spec(external_identifier="meic-1"), live=True)
    assert out["ok"] is True and out["dry_run"] is False
    assert out["external_identifier"] == "meic-1"
    assert execution.order_id_of(out) == venue.submitted[0]


def test_an_identity_is_minted_when_the_caller_gives_none(venue):
    out = venue.adapter().place(condor_spec(), live=True)
    assert out["external_identifier"].startswith("cp-")


def test_a_dry_run_submits_nothing(venue):
    out = venue.adapter().place(condor_spec(external_identifier="meic-1"), live=False)
    assert out["ok"] is True and out["dry_run"] is True and out["external_identifier"] == "meic-1"
    assert venue.submitted == []


def test_an_unmet_gate_refuses_the_submit_and_names_itself(venue):
    out = venue.adapter(live_gates=lambda: ["halted"]).place(condor_spec(), live=True)
    assert out["ok"] is False and out["unmet_gates"] == ["halted"]
    assert venue.submitted == []


@pytest.mark.parametrize("designation", [None, ""])
def test_no_designated_account_refuses(venue, designation):
    out = venue.adapter(designated_account=lambda: designation).place(condor_spec(), live=True)
    assert out["ok"] is False and "designated" in out["error"]
    assert "uncertain" not in out and venue.submitted == []


# --------------------------------------------------------------------------- the uncertain submit
def test_a_submit_whose_answer_is_lost_is_found_by_its_identity(venue):
    venue.submit_raises = "after"
    out = venue.adapter().place(condor_spec(external_identifier="meic-2"), live=True)
    assert out["ok"] is True and out["recovered"] is True
    assert out["order_id"] == venue.submitted[0]


def test_a_submit_that_never_arrived_is_a_plain_failure(venue):
    venue.submit_raises = "before"
    adapter = venue.adapter()
    out = adapter.place(condor_spec(), live=True)
    assert out["ok"] is False and "uncertain" not in out
    venue.submit_raises = None
    assert adapter.place(condor_spec(), live=True)["ok"] is True


def test_an_unreadable_outcome_holds_the_next_process_too(venue, tmp_path):
    hold = tmp_path / "held.json"
    venue.submit_raises, venue.reads_fail = "after", True
    out = venue.adapter(hold_path=hold).place(condor_spec(external_identifier="meic-3"), live=True)
    assert out["ok"] is False and out["uncertain"] is True
    assert execution.read_hold(hold)["unresolved"] == ["meic-3"]
    venue.submit_raises = None
    again = venue.adapter(hold_path=hold).place(condor_spec(), live=True)
    assert again["ok"] is False and again["uncertain"] is True
    assert len(venue.submitted) == 1


def test_a_held_order_found_later_refuses_until_acknowledged(venue, tmp_path):
    hold = tmp_path / "held.json"
    venue.submit_raises, venue.reads_fail = "after", True
    venue.adapter(hold_path=hold).place(condor_spec(external_identifier="meic-4"), live=True)
    venue.submit_raises, venue.reads_fail = None, False
    adapter = venue.adapter(hold_path=hold)
    out = adapter.place(condor_spec(), live=True)
    assert out["ok"] is False and out["unrecorded"] == {"meic-4": venue.submitted[0]}
    assert adapter.held == {"unresolved": [], "unrecorded": {"meic-4": venue.submitted[0]}}
    assert adapter.acknowledge("meic-4") is True and not hold.exists()
    assert adapter.place(condor_spec(), live=True)["ok"] is True


# --------------------------------------------------------------------------- an order's life
def test_status_reads_working_filled_and_dead(venue):
    adapter = venue.adapter()
    a, b = (execution.order_id_of(adapter.place(condor_spec(), live=True)) for _ in range(2))
    row = adapter.status(a)
    assert {
        "order_id",
        "status",
        "cancellable",
        "price",
        "filled",
        "external_identifier",
        "underlying_symbol",
        "fills",
    } <= set(row)
    assert execution.fill_state(row) == ("working", None) and row["filled"] is False
    venue.fill(a)
    row = adapter.status(a)
    assert execution.fill_state(row) == ("filled", 1.05) and row["filled"] is True
    assert len(row["fills"]) == 4
    for fill in row["fills"]:
        assert set(fill) == {"symbol", "action", "quantity", "fill_price", "filled_at"}
        float(fill["quantity"]), float(fill["fill_price"])
    venue.kill(b)
    assert execution.fill_state(adapter.status(b)) == ("cancelled", None)


def test_a_status_that_cannot_be_read_is_working_with_an_error(venue):
    adapter = venue.adapter()
    oid = execution.order_id_of(adapter.place(condor_spec(), live=True))
    venue.reads_fail = True
    row = adapter.status(oid)
    assert row["order_id"] == oid and row["status"] is None and row["error"]
    assert execution.fill_state(row) == ("working", None)


def test_a_cancel_says_whether_it_took(venue):
    adapter = venue.adapter()
    oid = execution.order_id_of(adapter.place(condor_spec(), live=True))
    assert adapter.cancel(oid)["ok"] is True and venue.cancelled == [oid]
    late = adapter.cancel(oid)
    assert late["ok"] is False and late["order_id"] == oid and late["error"]


# --------------------------------------------------------------------------- the account reads
def test_orders_today_keeps_final_orders_and_working_orders_drops_them(venue):
    adapter = venue.adapter()
    a, b = (
        execution.order_id_of(adapter.place(condor_spec(external_identifier=x), live=True))
        for x in ("meic-a", "meic-b")
    )
    venue.kill(a)
    today = {str(o["order_id"]): o for o in adapter.orders_today()}
    assert set(today) == {a, b}
    assert today[a]["external_identifier"] == "meic-a"
    assert today[a]["terminal"] is True and today[b]["terminal"] is False
    working = adapter.working_orders()
    assert [str(o["order_id"]) for o in working] == [b]
    assert {"order_id", "external_identifier", "status", "underlying_symbol"} <= set(working[0])


@pytest.mark.parametrize("read", ["orders_today", "working_orders", "trading_status"])
def test_a_read_a_gate_rests_on_raises_rather_than_answer_empty(venue, read):
    adapter = venue.adapter()
    venue.reads_fail = True
    with pytest.raises(Exception):  # noqa: B017, PT011 -- each broker raises its own
        getattr(adapter, read)()


def test_positions_are_signed_and_unreadable_is_none(venue):
    adapter = venue.adapter()
    assert adapter.positions() == []
    venue.hold_position("SPXW  260708P05830000", -1)
    venue.hold_position("SPXW  260708P05820000", 1)
    rows = {p["symbol"]: p for p in adapter.positions()}
    assert rows["SPXW  260708P05830000"]["quantity"] == -1
    assert rows["SPXW  260708P05820000"]["quantity"] == 1
    assert set(rows["SPXW  260708P05820000"]) == {
        "symbol",
        "instrument_type",
        "underlying_symbol",
        "quantity",
    }
    venue.reads_fail = True
    assert adapter.positions() is None


def test_history_fails_closed_with_its_reason(venue):
    adapter = venue.adapter()
    assert adapter.history("2026-07-08") == ([], None)
    venue.reads_fail = True
    rows, why = adapter.history("2026-07-08")
    assert rows is None and why


def test_trading_status_carries_every_restriction_the_loop_reads(venue):
    status = venue.adapter().trading_status()
    assert {
        "day_trade_count",
        "is_pattern_day_trader",
        "is_closing_only",
        "is_frozen",
        "is_risk_reducing_only",
        "is_in_margin_call",
        "is_in_day_trade_equity_maintenance_call",
        "margin_or_cash",
        "net_liquidating_value",
    } <= set(status)
    assert status["day_trade_count"] == 1 and status["net_liquidating_value"] == 100000.0


def test_contact_is_recorded_beside_the_hold(venue, tmp_path):
    adapter = venue.adapter(hold_path=tmp_path / "held.json")
    health = tmp_path / execution.HEALTH_FILENAME
    venue.reads_fail = True
    adapter.status("1001")
    first = execution.read_broker_health(health)
    assert first["failing_since"] and first["failures"] >= 1
    venue.reads_fail = False
    adapter.positions()
    assert execution.read_broker_health(health)["failing_since"] is None
