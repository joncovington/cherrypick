"""cherrypick.core.execution — the shared live adapter and fill primitives.

The three adapter tests are the flies incident tests (2026-08-04, 2026-07-30) moved here with
the code they pin: a per-instance loop, a half-built adapter, and a swallowed orphan sweep each
silently broke live placement once, and the point of hoisting the adapter is that the next
module to go live inherits the fix AND the test.
"""

from __future__ import annotations

import asyncio

import pytest

from cherrypick.core import broker as _broker
from cherrypick.core import execution, livepositions


def _adapter(monkeypatch, *, account=None, gates=None, **kw):
    sentinel = account if account is not None else object()

    async def resolve_ok(session, number):
        return sentinel

    monkeypatch.setattr(_broker, "resolve_account", resolve_ok)
    return execution.Broker(
        get_session=lambda: object(),
        designated_account=lambda: "****0000",
        live_gates=gates,
        **kw,
    )


@pytest.fixture(autouse=True)
def _fresh_loop():
    execution.Broker._shared_loop = None
    yield
    if execution.Broker._shared_loop is not None:
        execution.Broker._shared_loop.close()
    execution.Broker._shared_loop = None


# --------------------------------------------------------------------------- result readers
def test_order_id_is_read_one_way():
    assert execution.order_id_of({"response": {"order": {"id": 123}}}) == "123"
    assert execution.order_id_of({"order_id": "abc", "response": {"order": {"id": 1}}}) == "abc"
    assert execution.order_id_of({"response": {"order": {}}}) is None
    assert execution.order_id_of({"response": "raw sdk object"}) is None
    assert execution.order_id_of(None) is None


def test_fill_state_reads_filled_working_and_terminal():
    assert execution.fill_state({"status": "Filled", "price": "-2.45"}) == ("filled", 2.45)
    assert execution.fill_state({"status": "filled", "price": None}, fallback_price=2.0) == ("filled", 2.0)
    assert execution.fill_state({"status": "Live", "price": None}) == ("working", None)
    assert execution.fill_state({"status": "Cancelled"}) == ("cancelled", None)
    assert execution.fill_state({"status": "REJECTED"}) == ("rejected", None)
    assert execution.fill_state({"status": None, "error": "boom"}) == ("working", None)
    assert execution.fill_state(None) == ("working", None)


def test_a_removed_order_is_dead_not_working():
    # The SDK's own statuses (2026-11-02). Read as working, a removed order was waited on forever.
    assert execution.fill_state({"status": "Removed"}) == ("removed", None)
    assert execution.fill_state({"status": "Partially Removed"}) == ("partially removed", None)
    assert execution.fill_state({"status": "Cancel Requested"}) == ("working", None)


# --------------------------------------------------------------------------- the call deadline
def test_a_broker_call_that_never_answers_is_abandoned_at_the_deadline(monkeypatch, tmp_path):
    monkeypatch.setattr(execution, "CALL_TIMEOUT_SECONDS", 0.2)

    async def hangs(account, session, order_id):
        await asyncio.sleep(3)

    monkeypatch.setattr(_broker, "order_status", hangs)
    adapter = _adapter(monkeypatch, health_path=tmp_path / "health.json")
    out = adapter.status("77")
    assert out["status"] is None and "did not finish within 0.2 s" in out["error"]
    health = execution.read_broker_health(tmp_path / "health.json")
    assert health["failures"] == 1 and "BrokerCallTimeout" in health["last_error"]


def test_a_submit_that_hangs_past_the_deadline_is_recovered_by_its_identifier(monkeypatch):
    """A submit the broker accepted but never answered: the deadline ends it, and the read-back
    finds the order rather than reporting a failure a caller would retry into a duplicate."""
    monkeypatch.setattr(execution, "CALL_TIMEOUT_SECONDS", 0.2)
    at_broker: list[dict] = []

    async def accepts_then_hangs(
        account, session, order, *, live, serialize, deploy_limit_pct, get_balances=None
    ):
        at_broker.append(
            {"order_id": 99, "status": "Live", "external_identifier": order["external_identifier"]}
        )
        await asyncio.sleep(3)

    async def today(account, session):
        return list(at_broker)

    monkeypatch.setattr(_broker, "place_order", accepts_then_hangs)
    monkeypatch.setattr(_broker, "orders_today", today)
    monkeypatch.setattr(_broker, "build_order", lambda spec: dict(spec))
    out = _adapter(monkeypatch).place({"legs": []}, live=True)
    assert out["ok"] is True and out["recovered"] is True and out["order_id"] == "99"
    assert "did not finish within 0.2 s" in out["error"]


def test_listening_for_alerts_is_bounded_past_its_own_window(monkeypatch):
    monkeypatch.setattr(execution, "CALL_TIMEOUT_SECONDS", 0.2)

    async def listens(session, account, order_ids, timeout_seconds):
        await asyncio.sleep(timeout_seconds)
        return [{"order_id": "1", "status": "Filled"}]

    monkeypatch.setattr(_broker, "wait_for_order_alerts", listens)
    assert _adapter(monkeypatch).wait_for_order_alerts([], 0.4) == [{"order_id": "1", "status": "Filled"}]


# --------------------------------------------------------------------------- the adapter
def test_every_adapter_in_a_process_shares_one_event_loop(monkeypatch):
    """One process-global cached session must mean exactly one loop, or the SDK's asyncio
    primitives raise the moment a second adapter drives the session the first one built."""
    a, b = _adapter(monkeypatch), _adapter(monkeypatch)

    async def noop():
        return "ran"

    assert a.run(noop()) == "ran"
    assert b.run(noop()) == "ran"
    assert a.run(noop()) == "ran"
    assert execution.Broker._shared_loop is not None


def test_ensure_leaves_nothing_behind_when_account_resolution_raises(monkeypatch):
    """The bug: `_ensure` set `self._session`, then raised resolving the account, leaving
    session-set/account-None -- and its guard then considered the adapter ready forever."""

    async def resolve_raises(session, number):
        raise RuntimeError("<asyncio.locks.Event ...> is bound to a different event loop")

    adapter = execution.Broker(get_session=lambda: object(), designated_account=lambda: "x")
    monkeypatch.setattr(_broker, "resolve_account", resolve_raises)
    with pytest.raises(RuntimeError):
        adapter._ensure()
    assert adapter._session is None and adapter._account is None

    sentinel = object()

    async def resolve_ok(session, number):
        return sentinel

    monkeypatch.setattr(_broker, "resolve_account", resolve_ok)
    adapter._ensure()
    assert adapter._account is sentinel


def test_ensure_rebuilds_a_half_built_adapter(monkeypatch):
    sentinel = object()
    adapter = _adapter(monkeypatch, account=sentinel)
    adapter._session, adapter._account = object(), None  # the poisoned shape
    adapter._ensure()
    assert adapter._account is sentinel


def test_working_orders_resets_the_session_and_stays_loud(monkeypatch):
    async def working_raises(account, session):
        raise RuntimeError("bound to a different event loop")

    monkeypatch.setattr(_broker, "working_orders", working_raises)
    adapter = _adapter(monkeypatch)
    adapter._session, adapter._account = object(), object()
    with pytest.raises(RuntimeError):
        adapter.working_orders()
    assert adapter._session is None and adapter._account is None


def test_place_rechecks_the_gates_on_every_live_submit_and_passes_the_serializer(monkeypatch):
    seen = {}

    async def fake_place(account, session, order, *, live, serialize, deploy_limit_pct, get_balances=None):
        seen.update(live=live, serialize=serialize, deploy=deploy_limit_pct)
        return {"ok": True, "dry_run": not live, "response": {"order": {"id": 77}}}

    monkeypatch.setattr(_broker, "place_order", fake_place)
    monkeypatch.setattr(_broker, "build_order", lambda spec: spec)
    gates: list[str] = []
    ser = lambda x: x  # noqa: E731
    adapter = _adapter(monkeypatch, gates=lambda: gates, serialize=ser, deploy_limit_pct=50)

    out = adapter.place({"legs": []}, live=True)
    assert out["ok"] and out["order_id"] == "77"
    assert seen == {"live": True, "serialize": ser, "deploy": 50}

    gates.append("halt flag present")  # a gate flipped mid-session bites on the NEXT order
    out = adapter.place({"legs": []}, live=True)
    assert out == {"ok": False, "error": "live submission gated", "unmet_gates": ["halt flag present"]}
    # ...but never a dry run
    assert adapter.place({"legs": []}, live=False)["ok"] is True


def test_place_surfaces_a_broker_exception_and_rebuilds_next_call(monkeypatch):
    async def boom(*a, **k):
        raise RuntimeError("session expired")

    monkeypatch.setattr(_broker, "place_order", boom)
    monkeypatch.setattr(_broker, "build_order", lambda spec: spec)
    adapter = _adapter(monkeypatch)
    out = adapter.place({}, live=False)
    assert out["ok"] is False and "session expired" in out["error"]
    assert adapter._session is None, "dropped so the next call rebuilds"


def test_replace_goes_through_the_same_gated_path(monkeypatch):
    calls = []

    async def fake_replace(
        account, session, order_id, order, *, live, serialize, deploy_limit_pct, get_balances=None
    ):
        calls.append((order_id, live))
        return {"ok": True, "dry_run": not live, "order_id": order_id}

    monkeypatch.setattr(_broker, "replace_order", fake_replace)
    monkeypatch.setattr(_broker, "build_order", lambda spec: spec)
    adapter = _adapter(monkeypatch, gates=lambda: ["live.enabled is false"])
    assert adapter.replace("OID", {}, live=True)["error"] == "live submission gated"
    assert adapter.replace("OID", {}, live=False)["ok"] is True
    assert calls == [("OID", False)]


# ------------------------------------------------------- no designated account refuses (2026-10-12)
def _undesignated(monkeypatch, designated):
    """An adapter whose designation is `designated()`, over a broker that records every account
    lookup and every submit -- and whose resolve_account, like the real one, falls back to the
    login's FIRST account when handed None."""
    seen = {"resolved": [], "placed": [], "read": 0}

    async def resolve(session, number):
        seen["resolved"].append(number)
        return f"acct:{number or 'FIRST-ON-LOGIN'}"

    async def place(account, session, order, *, live, serialize, deploy_limit_pct, get_balances=None):
        seen["placed"].append(account)
        return {"ok": True, "dry_run": not live, "response": {"order": {"id": 1}}}

    async def today(account, session):
        seen["read"] += 1
        return []

    monkeypatch.setattr(_broker, "resolve_account", resolve)
    monkeypatch.setattr(_broker, "place_order", place)
    monkeypatch.setattr(_broker, "orders_today", today)
    monkeypatch.setattr(_broker, "build_order", lambda spec: spec)
    adapter = execution.Broker(get_session=lambda: object(), designated_account=designated)
    return adapter, seen


@pytest.mark.parametrize("designation", [None, ""])
def test_no_designated_account_refuses_instead_of_trading_the_first_one(monkeypatch, designation):
    """Shown to fail: before, `_ensure` passed None to resolve_account and the order went to
    `acct:FIRST-ON-LOGIN`."""
    adapter, seen = _undesignated(monkeypatch, lambda: designation)
    for live in (True, False):
        out = adapter.place({"legs": []}, live=live)
        assert out["ok"] is False and "no designated account" in out["error"]
    out = adapter.replace("OID", {}, live=True)
    assert out["ok"] is False and out["order_id"] == "OID"
    assert adapter.status("OID")["status"] is None
    with pytest.raises(execution.AccountNotDesignated):
        adapter.working_orders()
    with pytest.raises(execution.AccountNotDesignated):
        _ = adapter.account
    assert seen == {"resolved": [], "placed": [], "read": 0}
    # a refusal is not a failed submit: nothing is held
    assert adapter.held == {"unresolved": [], "unrecorded": {}}


def test_an_unreadable_designation_refuses(monkeypatch):
    def unreadable():
        raise OSError("keyring locked")

    adapter, seen = _undesignated(monkeypatch, unreadable)
    out = adapter.place({"legs": []}, live=True)
    assert out["ok"] is False and "unreadable" in out["error"]
    with pytest.raises(execution.AccountNotDesignated):
        adapter.orders_today()
    assert seen["placed"] == [] and seen["resolved"] == []


def test_a_designation_cleared_or_changed_mid_session_is_read_on_the_next_call(monkeypatch):
    current = ["11111111"]
    adapter, seen = _undesignated(monkeypatch, lambda: current[0])
    assert adapter.place({"legs": []}, live=True)["ok"] is True
    assert seen["placed"] == ["acct:11111111"]

    current[0] = "22222222"  # re-designated: rebuilt against the new account, never the cached one
    assert adapter.place({"legs": []}, live=True)["ok"] is True
    assert seen["placed"][-1] == "acct:22222222"

    current[0] = None  # cleared: the cached session and account are dropped, nothing is sent
    assert adapter.place({"legs": []}, live=True)["ok"] is False
    with pytest.raises(execution.AccountNotDesignated):
        _ = adapter.account
    assert adapter._account is None
    assert seen["placed"] == ["acct:11111111", "acct:22222222"]


# --------------------------------------------------------------------------- sweeps and watches
class _FakeBroker:
    def __init__(self, working=(), statuses=None):
        self._working = list(working)
        self._statuses = dict(statuses or {})
        self.polled: list[str] = []

    def working_orders(self):
        return list(self._working)

    def status(self, oid):
        self.polled.append(oid)
        return self._statuses.get(oid, {"order_id": oid, "status": "Live"})


def test_orphans_are_working_orders_the_ledger_never_heard_of():
    b = _FakeBroker(working=[{"order_id": "1"}, {"order_id": 2}, {"order_id": "3"}])
    assert execution.orphans(b, ["1", 3, None]) == [{"order_id": 2}]
    assert execution.orphans(b, []) == b._working


def test_orphans_never_invents_a_clean_sweep():
    class Loud(_FakeBroker):
        def working_orders(self):
            raise RuntimeError("bound to a different event loop")

    with pytest.raises(RuntimeError):
        execution.orphans(Loud(), [])


def test_watch_polls_on_touch_or_alert_or_heartbeat_and_stops_when_resolved():
    """Shown to fail without each rule: an untouched, unalerted order is NOT polled before its
    heartbeat; a touch polls it now; an alert polls it now; a resolved order leaves `pending`."""
    t = {"now": 0.0}
    b = _FakeBroker(statuses={"A": {"status": "Live"}, "B": {"status": "Filled", "price": "1.2"}})
    pending = {"A": "posA", "B": "posB"}
    touched_now = {"A": False, "B": False}
    alerts_now: set[str] = set()
    resolved_ids: list[str] = []

    def on_status(oid, handle, status):
        state, _ = execution.fill_state(status)
        if state != "working":
            resolved_ids.append(oid)
            return True
        return False

    def tick(seconds):
        t["now"] += seconds

    # First pass: nothing touched, nothing alerted, heartbeat not due -> no polls at all.
    n = execution.watch(
        b,
        dict(pending),
        deadline=1.0,
        poll_seconds=1.0,
        heartbeat_seconds=100.0,
        clock=lambda: t["now"],
        sleep=tick,
        touched=lambda oid, h: touched_now[oid],
        alerts=lambda ids, wait: [{"order_id": a} for a in alerts_now],
        on_status=on_status,
    )
    assert n == 0 and b.polled == []

    # A touch on A polls A only; A is still working, so it stays pending.
    t["now"] = 0.0
    touched_now["A"] = True
    execution.watch(
        b,
        dict(pending),
        deadline=0.5,
        poll_seconds=1.0,
        heartbeat_seconds=100.0,
        clock=lambda: t["now"],
        sleep=tick,
        touched=lambda oid, h: touched_now[oid],
        alerts=lambda ids, wait: [],
        on_status=on_status,
    )
    assert b.polled == ["A"] and resolved_ids == []

    # An alert naming B polls B, which is filled -> resolved, and the loop ends with nothing pending.
    b.polled.clear()
    t["now"] = 0.0
    touched_now["A"] = False
    alerts_now.add("B")
    live = {"B": "posB"}
    n = execution.watch(
        b,
        live,
        deadline=5.0,
        poll_seconds=1.0,
        heartbeat_seconds=100.0,
        clock=lambda: t["now"],
        sleep=tick,
        touched=lambda oid, h: False,
        alerts=lambda ids, wait: [{"order_id": a} for a in alerts_now],
        on_status=on_status,
    )
    assert n == 1 and b.polled == ["B"] and live == {} and resolved_ids == ["B"]

    # The heartbeat alone polls an untouched order once it is due.
    b.polled.clear()
    t["now"] = 0.0
    execution.watch(
        b,
        {"A": "posA"},
        deadline=3.0,
        poll_seconds=1.0,
        heartbeat_seconds=2.0,
        clock=lambda: t["now"],
        sleep=tick,
        touched=lambda oid, h: False,
        alerts=None,
        on_status=on_status,
    )
    assert b.polled == ["A"]


def test_watch_treats_a_failing_alert_source_as_an_accelerator_not_a_dependency():
    b = _FakeBroker(statuses={"A": {"status": "Filled", "price": "1"}})
    t = {"now": 0.0}

    def bad_alerts(ids, wait):
        raise RuntimeError("websocket down")

    n = execution.watch(
        b,
        {"A": "p"},
        deadline=1.0,
        poll_seconds=1.0,
        heartbeat_seconds=0.0,
        clock=lambda: t["now"],
        sleep=lambda s: t.__setitem__("now", t["now"] + s),
        touched=None,
        alerts=bad_alerts,
        on_status=lambda oid, h, s: execution.fill_state(s)[0] != "working",
    )
    assert n == 1


# --------------------------------------------------------------------------- idempotent submits (2026-09-17)
def test_every_live_submit_carries_an_external_identifier_and_returns_it(monkeypatch):
    seen = {}

    async def fake_place(account, session, order, *, live, serialize, deploy_limit_pct, get_balances=None):
        seen["order"] = order
        return {"ok": True, "dry_run": not live, "response": {"order": {"id": 1}}}

    monkeypatch.setattr(_broker, "place_order", fake_place)
    monkeypatch.setattr(_broker, "build_order", lambda spec: dict(spec))
    adapter = _adapter(monkeypatch)
    out = adapter.place({"legs": []}, live=True)
    assert (
        out["external_identifier"].startswith("cp-")
        and seen["order"]["external_identifier"] == out["external_identifier"]
    )
    # a module's own identity is kept verbatim
    out = adapter.place({"legs": [], "external_identifier": "flies-live-7500-1"}, live=True)
    assert out["external_identifier"] == "flies-live-7500-1" == seen["order"]["external_identifier"]
    # two placements never share one
    a = adapter.place({"legs": []}, live=True)["external_identifier"]
    b = adapter.place({"legs": []}, live=True)["external_identifier"]
    assert a != b


def test_an_uncertain_submit_is_recovered_by_its_identifier_instead_of_reported_failed(monkeypatch):
    """Shown to fail without recovery: the submit raises AFTER the broker accepted (a timeout),
    the order is at the broker -- already filled, so `working_orders` would not list it -- and
    the seam must hand back that order rather than a failure a caller would retry into a
    duplicate."""
    at_broker: list[dict] = []

    async def timeout_after_accept(
        account, session, order, *, live, serialize, deploy_limit_pct, get_balances=None
    ):
        at_broker.append(
            {
                "order_id": 4242,
                "status": "Filled",
                "external_identifier": order["external_identifier"],
                "terminal": True,
            }
        )
        raise TimeoutError("read timed out")

    async def today(account, session):
        return list(at_broker)

    monkeypatch.setattr(_broker, "place_order", timeout_after_accept)
    monkeypatch.setattr(_broker, "orders_today", today)
    monkeypatch.setattr(_broker, "build_order", lambda spec: dict(spec))
    adapter = _adapter(monkeypatch)
    out = adapter.place({"legs": []}, live=True)
    assert out["ok"] is True and out["recovered"] is True and out["order_id"] == "4242"
    assert out["external_identifier"] == at_broker[0]["external_identifier"]
    assert "timed out" in out["error"]


def test_a_failed_submit_with_nothing_at_the_broker_is_still_a_failure(monkeypatch):
    async def boom(*a, **k):
        raise RuntimeError("connection refused")

    async def today(account, session):
        return [{"order_id": 1, "status": "Live", "external_identifier": "someone-elses", "terminal": False}]

    monkeypatch.setattr(_broker, "place_order", boom)
    monkeypatch.setattr(_broker, "orders_today", today)
    monkeypatch.setattr(_broker, "build_order", lambda spec: dict(spec))
    adapter = _adapter(monkeypatch)
    out = adapter.place({"legs": []}, live=True)
    assert (
        out["ok"] is False
        and "connection refused" in out["error"]
        and out["external_identifier"].startswith("cp-")
    )


def test_a_dry_run_never_recovers(monkeypatch):
    async def boom(*a, **k):
        raise RuntimeError("preflight failed")

    calls = []

    async def today(account, session):
        calls.append(1)
        return []

    monkeypatch.setattr(_broker, "place_order", boom)
    monkeypatch.setattr(_broker, "orders_today", today)
    monkeypatch.setattr(_broker, "build_order", lambda spec: dict(spec))
    out = _adapter(monkeypatch).place({"legs": []}, live=False)
    assert out["ok"] is False and calls == []


# ---------------------------------------------------------------- unreadable outcome holds (2026-09-17)
async def _ok_place(account, session, order, *, live, serialize, deploy_limit_pct, get_balances=None):
    return {"ok": True, "dry_run": not live, "response": {"order": {"id": 7}}}


def _held_adapter(monkeypatch, at_broker: list[dict], read_ok: list[bool]):
    """A broker whose submit always raises after (maybe) accepting, and whose orders read
    succeeds or fails per `read_ok` (consumed left to right, last value repeats)."""
    placed = []

    async def submit(account, session, order, *, live, serialize, deploy_limit_pct, get_balances=None):
        placed.append(order)
        raise TimeoutError("read timed out")

    async def today(account, session):
        ok = read_ok.pop(0) if len(read_ok) > 1 else read_ok[0]
        if not ok:
            raise ConnectionError("broker unreachable")
        return list(at_broker)

    monkeypatch.setattr(_broker, "place_order", submit)
    monkeypatch.setattr(_broker, "orders_today", today)
    monkeypatch.setattr(_broker, "build_order", lambda spec: dict(spec))
    return _adapter(monkeypatch), placed


def test_an_outcome_that_cannot_be_read_back_is_uncertain_and_holds_every_later_live_submit(monkeypatch):
    """Shown to fail: without the hold the second call submits a NEW order while the first one's
    fate is unknown -- the exact blind resubmission tastytrade's retry protocol forbids."""
    adapter, placed = _held_adapter(monkeypatch, at_broker=[], read_ok=[False, False, False])
    first = adapter.place({"legs": [], "external_identifier": "ext-1"}, live=True)
    assert first["ok"] is False and first["uncertain"] is True and "ext-1" in first["error"]
    second = adapter.place({"legs": [], "external_identifier": "ext-2"}, live=True)
    assert second["ok"] is False and second["uncertain"] is True and second["unresolved"] == ["ext-1"]
    assert len(placed) == 1  # ext-2 was never sent
    assert adapter.held == {"unresolved": ["ext-1"], "unrecorded": {}}
    # a dry run is never held -- it places nothing
    monkeypatch.setattr(_broker, "place_order", _ok_place)
    assert adapter.place({"legs": []}, live=False)["ok"] is True


def test_a_read_that_shows_the_identity_absent_lifts_the_hold_and_the_new_submit_proceeds(monkeypatch):
    adapter, placed = _held_adapter(monkeypatch, at_broker=[], read_ok=[False, True])
    adapter.place({"legs": [], "external_identifier": "ext-1"}, live=True)
    monkeypatch.setattr(_broker, "place_order", _ok_place)
    out = adapter.place({"legs": [], "external_identifier": "ext-2"}, live=True)
    assert out["ok"] is True and out["order_id"] == "7" and out["external_identifier"] == "ext-2"
    assert adapter.held == {"unresolved": [], "unrecorded": {}}


def test_a_read_that_finds_the_prior_order_refuses_until_acknowledged(monkeypatch):
    at_broker = [{"order_id": 99, "status": "Live", "external_identifier": "ext-1", "terminal": False}]
    adapter, placed = _held_adapter(monkeypatch, at_broker=at_broker, read_ok=[False, True])
    adapter.place({"legs": [], "external_identifier": "ext-1"}, live=True)
    monkeypatch.setattr(_broker, "place_order", _ok_place)
    out = adapter.place({"legs": [], "external_identifier": "ext-2"}, live=True)
    assert out["ok"] is False and out["unrecorded"] == {"ext-1": "99"} and "order 99" in out["error"]
    again = adapter.place({"legs": [], "external_identifier": "ext-3"}, live=True)
    assert again["ok"] is False and again["unrecorded"] == {"ext-1": "99"}
    assert len(placed) == 1
    assert adapter.acknowledge("ext-1") is True and adapter.acknowledge("ext-1") is False
    out = adapter.place({"legs": [], "external_identifier": "ext-4"}, live=True)
    assert out["ok"] is True and out["order_id"] == "7"


# --- the hold outlives the process (2026-10-08) --------------------------------------------------
# Each live tick is its own `--once` process. A hold kept only in memory lifted itself when the tick
# ended, so the NEXT tick could submit the duplicate the hold exists to prevent.


def test_an_unresolved_hold_survives_into_the_next_process(monkeypatch, tmp_path):
    hold = tmp_path / "live_held.json"
    _, placed = _held_adapter(monkeypatch, at_broker=[], read_ok=[False])
    first_tick = _adapter(monkeypatch, hold_path=hold)
    assert first_tick.place({"legs": [], "external_identifier": "ext-1"}, live=True)["uncertain"] is True
    assert hold.exists()
    next_tick = _adapter(monkeypatch, hold_path=hold)  # a new process: nothing carried in memory
    out = next_tick.place({"legs": [], "external_identifier": "ext-2"}, live=True)
    assert out["ok"] is False and out["unresolved"] == ["ext-1"]
    assert len(placed) == 1  # ext-2 was never sent


def test_a_later_process_that_reads_the_identity_absent_clears_the_file(monkeypatch, tmp_path):
    hold = tmp_path / "live_held.json"
    _held_adapter(monkeypatch, at_broker=[], read_ok=[False, True])
    _adapter(monkeypatch, hold_path=hold).place({"legs": [], "external_identifier": "ext-1"}, live=True)
    monkeypatch.setattr(_broker, "place_order", _ok_place)
    out = _adapter(monkeypatch, hold_path=hold).place({"legs": [], "external_identifier": "ext-2"}, live=True)
    assert out["ok"] is True and not hold.exists()


def test_an_unrecorded_order_stays_held_across_processes_until_acknowledged(monkeypatch, tmp_path):
    hold = tmp_path / "live_held.json"
    at_broker = [{"order_id": 99, "status": "Live", "external_identifier": "ext-1", "terminal": False}]
    _held_adapter(monkeypatch, at_broker=at_broker, read_ok=[False, True])
    _adapter(monkeypatch, hold_path=hold).place({"legs": [], "external_identifier": "ext-1"}, live=True)
    monkeypatch.setattr(_broker, "place_order", _ok_place)
    assert _adapter(monkeypatch, hold_path=hold).place({"legs": []}, live=True)["unrecorded"] == {
        "ext-1": "99"
    }
    later = _adapter(monkeypatch, hold_path=hold)
    assert later.held["unrecorded"] == {"ext-1": "99"}
    assert later.acknowledge("ext-1") is True and not hold.exists()


def test_an_unreadable_hold_file_holds(monkeypatch, tmp_path):
    """It cannot show nothing is held, so it holds."""
    hold = tmp_path / "live_held.json"
    hold.write_text("{not json", encoding="utf-8")
    _held_adapter(monkeypatch, at_broker=[], read_ok=[False])
    out = _adapter(monkeypatch, hold_path=hold).place({"legs": []}, live=True)
    assert out["ok"] is False and out.get("uncertain") is True


# --------------------------------------------------------------------------- broker contact (2026-10-08)
# Every failure is swallowed into data here, so a tick against a dead broker exited 0 and looked
# healthy. The health file is the trace an outage leaves, carried across ticks.


def test_a_failing_broker_starts_a_streak_that_the_next_tick_continues(monkeypatch, tmp_path):
    async def down(account, session):
        raise ConnectionError("Temporary failure in name resolution")

    monkeypatch.setattr(_broker, "working_orders", down)
    hold = tmp_path / "live_held.json"
    first = _adapter(monkeypatch, hold_path=hold)
    with pytest.raises(ConnectionError):
        first.working_orders()
    h1 = execution.read_broker_health(tmp_path / execution.HEALTH_FILENAME)
    assert h1["failing_since"] and h1["failures"] >= 1 and "name resolution" in h1["last_error"]

    second = _adapter(monkeypatch, hold_path=hold)  # the next tick: a new process, a new adapter
    with pytest.raises(ConnectionError):
        second.working_orders()
    h2 = execution.read_broker_health(tmp_path / execution.HEALTH_FILENAME)
    assert h2["failing_since"] == h1["failing_since"] and h2["failures"] > h1["failures"]


def test_a_login_that_cannot_be_built_is_recorded(monkeypatch, tmp_path):
    def expired():
        raise RuntimeError("invalid_grant: refresh token expired")

    adapter = execution.Broker(
        get_session=expired, designated_account=lambda: "x", hold_path=tmp_path / "h.json"
    )
    with pytest.raises(RuntimeError):
        _ = adapter.session
    assert "invalid_grant" in execution.read_broker_health(tmp_path / execution.HEALTH_FILENAME)["last_error"]


def test_one_success_ends_the_streak(monkeypatch, tmp_path):
    state = {"up": False}

    async def flaky(account, session):
        if not state["up"]:
            raise TimeoutError("read timed out")
        return []

    monkeypatch.setattr(_broker, "working_orders", flaky)
    adapter = _adapter(monkeypatch, hold_path=tmp_path / "live_held.json")
    with pytest.raises(TimeoutError):
        adapter.working_orders()
    state["up"] = True
    assert adapter.working_orders() == []
    h = execution.read_broker_health(tmp_path / execution.HEALTH_FILENAME)
    assert h["failing_since"] is None and h["failures"] == 0 and h["last_ok_at"]


def test_no_hold_path_writes_nothing_and_an_unreadable_file_reads_empty(monkeypatch, tmp_path):
    async def down(account, session):
        raise ConnectionError("x")

    monkeypatch.setattr(_broker, "working_orders", down)
    with pytest.raises(ConnectionError):
        _adapter(monkeypatch).working_orders()
    assert list(tmp_path.iterdir()) == []
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert execution.read_broker_health(bad) == {}


def test_the_sweep_scopes_to_the_symbol_but_keeps_an_order_of_unknown_underlying(tmp_path):
    """Another underlying is somebody else's order; an unnamed one could be ours, and counting it
    blocks this loop's entries until a person looks -- the safe direction for a live gate."""
    b = _FakeBroker(
        working=[
            {"order_id": "known", "underlying_symbol": "SPX"},
            {"order_id": "ghost", "underlying_symbol": "SPX"},
            {"order_id": "manual", "underlying_symbol": "AAPL"},
            {"order_id": "unnamed", "underlying_symbol": None},
        ]
    )
    logs: list[str] = []
    path = tmp_path / "data" / "live_orphans.json"
    n = execution.sweep_orphans(b, ["known"], symbol="SPX", path=path, now_iso="t", log=logs.append)
    assert n == 2
    assert [o["order_id"] for o in execution.read_orphans(path)] == ["ghost", "unnamed"]
    assert any("ORPHANED" in m for m in logs)


def test_a_sweep_that_cannot_look_is_unknown_and_keeps_the_last_record(tmp_path):
    path = tmp_path / "live_orphans.json"
    execution.sweep_orphans(
        _FakeBroker(working=[{"order_id": "ghost", "underlying_symbol": "SPX"}]),
        [],
        symbol="SPX",
        path=path,
        now_iso="t",
        log=lambda m: None,
    )

    class Loud(_FakeBroker):
        def working_orders(self):
            raise RuntimeError("broker unreachable")

    class Blind:  # no working_orders at all: it cannot say nothing is orphaned either
        pass

    logs: list[str] = []
    for broker in (Loud(), Blind()):
        assert (
            execution.sweep_orphans(broker, [], symbol="SPX", path=path, now_iso="t", log=logs.append) is None
        )
    assert sum("orphan sweep failed" in m for m in logs) == 2
    assert [o["order_id"] for o in execution.read_orphans(path)] == ["ghost"]
    assert execution.read_orphans(tmp_path / "absent.json") == []


def test_loops_sharing_an_underlying_do_not_flag_each_others_orders(tmp_path, monkeypatch):
    """flies, bwb and MEIC all trade SPX in one account (2026-10-14): each loop's resting order was
    every other loop's orphan, and an orphan blocks entries. Shown to fail by dropping `module=`
    from the second sweep: flies' order is counted."""
    monkeypatch.setattr(execution, "_known_orders_dir", lambda: tmp_path / "known")
    working = [
        {"order_id": "FLY-1", "underlying_symbol": "SPX"},
        {"order_id": "IC-1", "underlying_symbol": "SPX"},
    ]
    quiet = {"symbol": "SPX", "now_iso": "t", "log": lambda m: None}
    # flies sweeps first and publishes its own ids; MEIC's IC-1 is an orphan to it until MEIC publishes
    assert (
        execution.sweep_orphans(
            _FakeBroker(working=working), ["FLY-1"], path=tmp_path / "f.json", module="flies", **quiet
        )
        == 1
    )
    assert (
        execution.sweep_orphans(
            _FakeBroker(working=working), ["IC-1"], path=tmp_path / "m.json", module="meic", **quiet
        )
        == 0
    )
    assert (
        execution.sweep_orphans(
            _FakeBroker(working=working), ["FLY-1"], path=tmp_path / "f.json", module="flies", **quiet
        )
        == 0
    )
    # without a module name the sweep is the ledger's alone, exactly as before
    assert (
        execution.sweep_orphans(_FakeBroker(working=working), ["IC-1"], path=tmp_path / "x.json", **quiet)
        == 1
    )
    # a loop never counts its own published file as another's
    assert execution.other_modules_known_orders("meic") == {"FLY-1"}


def test_read_known_orders_lists_every_loop_and_names_an_unreadable_one(tmp_path, monkeypatch):
    """manage's 0DTE view tells a loop's order from a hand-placed one by these files (2026-11-03)."""
    monkeypatch.setattr(execution, "_known_orders_dir", lambda: tmp_path / "known")
    assert execution.read_known_orders() == ({}, None)
    execution.publish_known_orders("meic", [5, "7", None], now_iso="2026-11-03T14:00:00-05:00")
    (tmp_path / "known" / "bwb.json").write_text("{not json", encoding="utf-8")
    known, error = execution.read_known_orders()
    assert error is None
    assert known["meic"] == {"at": "2026-11-03T14:00:00-05:00", "order_ids": ["5", "7"]}
    assert known["bwb"]["order_ids"] == [] and "error" in known["bwb"]


def test_a_paper_pair_shares_the_sweep(tmp_path, monkeypatch):
    """A pair's published ids are its own to main's sweep: known, so never an orphan, and never main's."""
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path))
    execution.publish_known_orders("meic.alpaca.paper", ["6a165692-eef7"], now_iso="t")
    execution.publish_known_orders("meic", ["1001"], now_iso="t")
    assert execution.other_modules_known_orders("meic") == {"6a165692-eef7"}
    assert execution.other_modules_known_orders("meic.alpaca.paper") == {"1001"}
    assert livepositions.account_of("meic.alpaca.paper") == "alpaca.paper"
    assert livepositions.account_of("meic") == "main"
