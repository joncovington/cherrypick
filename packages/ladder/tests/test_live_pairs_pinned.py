"""The ladder's one real live account, pinned before an Alpaca paper pair is added beside it.

Every expected value is written out, not computed: its files, its adapter, the broker calls of an armed,
an unarmed and a `disarm_at` tick, the orders it sends and the status shape. A change that adds a pair
must leave this file passing as it stands."""

from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path

import pytest
from cherrypick.core import broker as core_broker
from cherrypick.core import execution
from cherrypick.core import home as _home
from cherrypick.core import live as _live

sys.path.insert(0, str(Path(__file__).parent))
from test_live_tick import (  # noqa: E402, F401 -- `seams` and `world` are fixtures
    ACCOUNT,
    BUY1,
    FakeBroker,
    at,
    disarm,
    live_config,
    seams,
    tick,
    world,
)

from cherrypick.ladder import live_db, live_loop, live_tick, orders  # noqa: E402

SELL1 = "ldr.s.session-TQQQ-2026-11-23-1.10x9672"


def test_the_files():
    home = _home.home() / "data" / "ladder"
    assert {
        "ledger": Path(live_db.live_db_path()),
        "hold": Path(live_tick.hold_path()),
        "orphans": Path(live_tick.orphans_path()),
        "lock": Path(live_tick.once_lock_path()),
        "checks": Path(live_tick.checks_path()),
    } == {
        "ledger": home / "live_trades.db",
        "hold": home / "live_held.json",
        "orphans": home / "live_orphans.json",
        "lock": home / "live_once.lock",
        "checks": home / "live_checks.json",
    }
    assert Path(live_loop.arm_record_path()) == _home.state_dir() / "ladder-live-arm.json"
    assert live_loop.log_file() == live_tick.log_file() == _home.logs_dir("ladder") / "ladder_live.log"


def test_the_adapter_and_what_it_is_built_with(monkeypatch, world):  # noqa: F811
    seen = {}
    original = execution.Broker.__init__

    def spy(self, **kw):
        seen.update(kw)
        original(self, **kw)

    monkeypatch.setattr(execution.Broker, "__init__", spy)
    adapter = live_tick.BrokerAdapter(live_config(dry_run=True))
    assert isinstance(adapter, execution.Broker) and adapter._seam is core_broker
    assert set(seen) == {"get_session", "designated_account", "live_gates", "hold_path"}
    assert seen["designated_account"]() == ACCOUNT
    assert seen["hold_path"] == live_tick.hold_path()
    assert any("live.dry_run: true" in line for line in seen["live_gates"]())


class CallLog(FakeBroker):
    """`FakeBroker`, noting the name of each call the tick makes, in order, and each order's spec."""

    def __init__(self):
        super().__init__()
        self.names: list[str] = []
        self.specs: list[dict] = []

    def __getattribute__(self, name):
        value = super().__getattribute__(name)
        caller = sys._getframe(1).f_globals.get("__name__", "")
        if not name.startswith("_") and inspect.ismethod(value) and caller.startswith("cherrypick."):
            super().__getattribute__("names").append(name)
        return value

    def place(self, spec, live):
        self.specs.append(spec)
        return super().place(spec, live)


READS = ["working_orders", "orders_today", "working_orders"]
CHECKS = ["positions", "cash_funds"]


def _names(w, cfg, hhmm) -> list[str]:
    w.broker.names.clear()
    tick(w, cfg, hhmm)
    return list(w.broker.names)


def test_the_broker_calls_over_a_day(world):  # noqa: F811
    world.broker = CallLog()
    cfg = live_config(max_open_lots=2, max_open_lots_per_group=2)
    assert _names(world, cfg, "09:00") == [*READS, *CHECKS, "place", "place"]
    world.broker.fill(world.broker.order_id_of(BUY1), 93.0)
    assert _names(world, cfg, "09:01") == [*READS, "status", "status", "history", *CHECKS, "place"]
    assert _names(world, cfg, "20:00") == [
        *READS, "status", "status", "history", *CHECKS, "cancel",
        "orders_today", "working_orders", "status", "status", "history", *CHECKS,
    ]  # fmt: skip
    assert live_loop.arm_stamp_date() is None  # a per-day arm ends itself


def _with_a_second_account(cfg: dict) -> dict:
    """A further real account, and a total across accounts left from when one was read, beside `live`."""
    entry = {**cfg["live"], "dry_run": False, "symbols": ["SOXL"], "max_open_lots": 2}
    total = {"max_open_dollars": 1, "max_open_lots_per_group": 1, "correlated_groups": {}}
    return {**cfg, "live_accounts": {"margin": entry}, "live_total": total}


def test_a_second_real_account_in_the_config_changes_nothing_here(world):  # noqa: F811
    """The same day with and without one: the calls, orders, files and status keys. The total is set too
    low for any lot, so a main tick that read it would place nothing."""
    world.broker = CallLog()
    cfg = _with_a_second_account(live_config(max_open_lots=2, max_open_lots_per_group=2))
    test_the_files()
    assert _names(world, cfg, "09:00") == [*READS, *CHECKS, "place", "place"]
    world.broker.fill(world.broker.order_id_of(BUY1), 93.0)
    assert _names(world, cfg, "09:01") == [*READS, "status", "status", "history", *CHECKS, "place"]
    assert [s["external_identifier"] for s in world.broker.specs][::2] == [BUY1, SELL1]
    folder = _home.state_dir() / "live_known_orders"
    assert [p.name for p in folder.glob("*.json")] == ["ladder.json"]
    assert not (_home.home() / "data" / "ladder" / "margin").exists()
    assert set(live_loop.status(cfg, when=at("09:02"))) == set(
        live_loop.status(live_config(), when=at("09:02"))
    )


def test_an_unarmed_tick_reads_and_sends_nothing(world):  # noqa: F811
    world.broker = CallLog()
    disarm()
    assert _names(world, live_config(), "09:00") == READS


def test_the_orders_it_sends(world):  # noqa: F811
    world.broker = CallLog()
    tick(world, live_config(), "09:00")
    world.broker.fill(world.broker.order_id_of(BUY1), 93.0)
    tick(world, live_config(), "09:01")
    leg = {"instrument_type": "Equity", "symbol": "TQQQ", "quantity": 10}
    assert world.broker.specs == [
        {
            "time_in_force": "Ext",
            "order_type": "Limit",
            "legs": [{**leg, "action": "buy to open"}],
            "price": 93.0,
            "price_effect": "debit",
            "external_identifier": BUY1,
        },
        {
            "time_in_force": "GTC Ext",
            "order_type": "Limit",
            "legs": [{**leg, "action": "sell to close"}],
            "price": 96.72,
            "price_effect": "credit",
            "external_identifier": SELL1,
        },
    ]


def test_it_publishes_its_orders_under_the_module_s_name(world):  # noqa: F811
    tick(world, live_config(), "09:00")
    tick(world, live_config(), "09:01")
    folder = _home.state_dir() / "live_known_orders"
    assert [p.name for p in folder.glob("*.json")] == ["ladder.json"]
    assert json.loads((folder / "ladder.json").read_text(encoding="utf-8"))["order_ids"] == ["1000"]


def test_the_status_keys(world):  # noqa: F811
    assert sorted(live_loop.status(live_config(), when=at("09:00"))) == [
        "account",
        "arm_persists",
        "arm_symbols",
        "armed_for",
        "armed_since",
        "armed_today",
        "checks",
        "disarming",
        "dry_run",
        "gates",
        "halt_flag",
        "held",
        "mode",
        "module",
        "new_buys_allowed",
        "note",
        "ok",
        "on_halt",
        "open_lots",
        "order_path",
        "orphaned_orders",
        "overlap",
        "ready",
        "standing",
        "standing_reason",
        "today",
        "unmet_gates",
        "working_orders",
    ]


@pytest.mark.parametrize("ended", [None, SELL1])
def test_a_used_id_is_planned_as_it_always_was(ended):
    """tastytrade takes an id twice, so the real account's planner reuses one: only a sell the broker
    ended today moves to the next `.rN`."""
    live = live_config()["live"]
    plan = orders.plan(
        live,
        orders.arm_rule(live_config()),
        when=at("09:00"),
        armed=True,
        ref_close={"TQQQ": 100.0},
        lots=[{"id": "session:TQQQ:2026-11-23:1", "symbol": "TQQQ", "shares": 10, "cost": 93.0,
               "buy_date": "2026-11-23"}],
        working=[],
        marks={"TQQQ": 95.0},
        ended_ids=[ended] if ended else [],
    )  # fmt: skip
    assert [a.external_identifier for a in plan.places] == [SELL1 if ended is None else SELL1 + ".r1"]


def test_the_arm_record_is_the_module_s():
    assert _live.arm_record_path("ladder").name == "ladder-live-arm.json"
