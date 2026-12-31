"""The live entry guards read where the live path reads them, not only as functions.

`entry_blockers`, `daily_loss_tripped` and `tt._live_trading_enabled` each have tests of their own;
these pin that the tick and `tt`'s order doors still consult them. A tick with the halt flag present,
or the day's loss past the breaker, opens no IC; `execute_trade`, `adjust_order` and `close_position`
with `enable_live_trading` false in the config reach no account. A tick with neither runs alongside,
so a blocked tick is blocked by its guard and not by the setup. Offline; the broker is a fake.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_live_scaffold import DAY, FakeBroker, _config, _entry_snapshot, _unrecorded_close  # noqa: E402

from cherrypick.meic import live_loop, tt  # noqa: E402

NOW = datetime.fromisoformat(f"{DAY}T12:30:00").replace(tzinfo=ZoneInfo("America/New_York"))


def _ledger(tmp_path) -> str:
    """An empty live ledger, made in-process the way the tick makes its own."""
    db_path = str(tmp_path / "live.db")
    live_loop._ensure_live_schema(db_path)
    return db_path


def _tick(monkeypatch, tmp_path, db_path, cfg=None, broker=None) -> tuple[dict, FakeBroker]:
    """One live `_tick` on a full entry snapshot, with everything it reaches outside the ledger
    pointed at the test. Returns the tick's entry decision and the broker."""
    broker, logged = broker or FakeBroker(), []
    monkeypatch.setattr(live_loop, "_build_snapshot", lambda cfg, symbol: (_entry_snapshot(), None))
    monkeypatch.setattr(live_loop, "make_broker", lambda cfg, designated: broker)
    monkeypatch.setattr(live_loop._paths, "live_db_path", lambda: Path(db_path))
    monkeypatch.setattr(live_loop._stream_request, "register_live", lambda cfg: None)
    monkeypatch.setattr(live_loop, "halt_flag_path", lambda: str(tmp_path / "HALT"))
    monkeypatch.setattr(live_loop._pl, "_now_et", lambda: NOW)
    monkeypatch.setattr(live_loop, "_append_log", logged.append)
    monkeypatch.setattr(live_loop, "_record_attempt", lambda *a, **k: None)
    assert live_loop._tick(cfg or _config(), "****1234", [], True) == 0
    return json.loads(logged[-1])["entry"], broker


def _entered(broker) -> bool:
    return any(p["live"] is True for p in broker.placed)


def test_an_unblocked_tick_enters(tmp_path, monkeypatch):
    """The control: this setup opens an IC when nothing blocks it."""
    entry, broker = _tick(monkeypatch, tmp_path, _ledger(tmp_path))
    assert _entered(broker) and entry["entry"] == "placed"


def test_a_tick_with_the_halt_flag_present_opens_nothing(tmp_path, monkeypatch):
    (tmp_path / "HALT").write_text("halted by a test", encoding="utf-8")
    entry, broker = _tick(monkeypatch, tmp_path, _ledger(tmp_path))
    assert not broker.placed
    assert "halt_flag_present" in entry["blocked"]


def test_a_halt_raised_during_the_tick_stops_its_entry(tmp_path, monkeypatch):
    """The flag goes up after the tick read it, as the entry's order is being built."""
    real = live_loop.live_orders.entry_spec

    def build(*args, **kwargs):
        (tmp_path / "HALT").touch()
        return real(*args, **kwargs)

    monkeypatch.setattr(live_loop.live_orders, "entry_spec", build)
    db_path = _ledger(tmp_path)
    entry, broker = _tick(monkeypatch, tmp_path, db_path)
    assert not broker.placed
    assert entry["blocked"] == ["halt_flag_present"]
    assert live_loop._read_intents(db_path) == {}, "nothing was sent, so nothing is left to resolve"


def test_a_tick_past_the_daily_loss_breaker_opens_nothing(tmp_path, monkeypatch):
    """Today's book already lost $250 against a $200 breaker. The cap is lifted, so the breaker
    is the only thing between this tick and a second IC."""
    db_path = _ledger(tmp_path)
    _unrecorded_close(db_path, DAY, "LOST1", pnl=-250.0, fees=2.0)
    entry, broker = _tick(monkeypatch, tmp_path, db_path, _config(max_structures_per_day=None))
    assert not broker.placed
    assert "daily_loss_breaker" in entry["blocked"]


def test_the_master_switch_off_in_config_keeps_every_order_door_shut(monkeypatch):
    """Only the config is set: `_live_trading_enabled` itself is read, never stubbed."""
    monkeypatch.setattr(tt, "_load_config", lambda: {"enable_live_trading": False, "live": {}})
    reached = []

    async def _account(account_number=None):
        reached.append(True)
        raise RuntimeError("stop at the account: nothing is placed in a test")

    monkeypatch.setattr(tt, "_get_account", _account)
    leg = {"instrument_type": "Equity Option", "symbol": "XSP   260708P00583000", "action": "Sell to Open"}
    order = json.dumps({"price": 1.0, "price_effect": "credit", "legs": [{**leg, "quantity": 1}]})
    args = type("Args", (), {"dry_run": False, "order": order, "account_number": None, "order_id": "1"})()
    for command in (tt.cmd_execute_trade, tt.cmd_adjust_order, tt.cmd_close_position):
        out = asyncio.run(command(args))
        assert reached == [], command.__name__
        assert out["ok"] is False and "disabled" in out["error"], command.__name__


# --------------------------------------------------------------------------- live.on_halt
def _halted_tick(monkeypatch, tmp_path, broker=None, status=None, **live):
    """One entry sent, then a halted tick. Returns the ledger, the broker and the entry's row."""
    db_path = _ledger(tmp_path)
    broker = broker or FakeBroker()
    _tick(monkeypatch, tmp_path, db_path, _config(**live), broker)
    assert len(broker.placed) == 1
    if status:
        broker._statuses = {"ORD1": status}
    (tmp_path / "HALT").touch()
    _tick(monkeypatch, tmp_path, db_path, _config(**live), broker)
    return db_path, broker, live_loop._trade_row("LIVE-XSP-ORD1", db_path)


@pytest.mark.parametrize("live", [{}, {"on_halt": {}}, {"on_halt": {"resting_entries": "keep"}}])
def test_a_halt_leaves_meics_resting_entry_working(tmp_path, monkeypatch, live):
    """Today's rule, and what a config without the key means."""
    _, broker, row = _halted_tick(monkeypatch, tmp_path, **live)
    assert broker.cancelled == [] and row["status"] == "pending"


CANCEL = {"on_halt": {"resting_entries": "cancel"}}


def test_a_halt_told_to_cancel_pulls_the_entry_and_the_broker_ends_it(tmp_path, monkeypatch):
    db_path, broker, row = _halted_tick(monkeypatch, tmp_path, **CANCEL)
    assert broker.cancelled == ["ORD1"] and row["status"] == "pending"  # not ended until the broker says so
    broker._statuses = {"ORD1": {"status": "Cancelled"}}
    _tick(monkeypatch, tmp_path, db_path, _config(**CANCEL), broker)
    row = live_loop._trade_row("LIVE-XSP-ORD1", db_path)
    assert row["status"] == "cancelled" and broker.cancelled == ["ORD1"] and len(broker.placed) == 1


def test_a_fill_that_races_the_cancel_is_booked(tmp_path, monkeypatch):
    db_path, broker, _ = _halted_tick(monkeypatch, tmp_path, **CANCEL)
    broker._statuses = {"ORD1": {"status": "Filled", "price": "-1.37", "filled": True}}
    _tick(monkeypatch, tmp_path, db_path, _config(**CANCEL), broker)
    assert live_loop._trade_row("LIVE-XSP-ORD1", db_path)["status"] == "open"


def test_a_refused_cancel_is_tried_again(tmp_path, monkeypatch):
    class Refuses(FakeBroker):
        def cancel(self, order_id):
            super().cancel(order_id)
            return {"ok": False, "error": "busy"}

    db_path, broker, row = _halted_tick(monkeypatch, tmp_path, Refuses(), **CANCEL)
    _tick(monkeypatch, tmp_path, db_path, _config(**CANCEL), broker)
    assert broker.cancelled == ["ORD1", "ORD1"] and row["status"] == "pending"


def test_an_order_already_being_cancelled_is_not_cancelled_again(tmp_path, monkeypatch):
    asked = {"status": "Cancel Requested", "cancellable": False}
    _, broker, row = _halted_tick(monkeypatch, tmp_path, status=asked, **CANCEL)
    assert broker.cancelled == [] and row["status"] == "pending"


def test_no_halt_no_cancel(tmp_path, monkeypatch):
    db_path, broker = _ledger(tmp_path), FakeBroker()
    for _ in range(2):
        _tick(monkeypatch, tmp_path, db_path, _config(**CANCEL), broker)
    assert broker.cancelled == []


def test_a_halt_setting_that_does_not_read_opens_nothing(tmp_path, monkeypatch):
    bad = _config(on_halt={"resting_entries": "kep"})
    entry, broker = _tick(monkeypatch, tmp_path, _ledger(tmp_path), bad)
    assert not broker.placed and any("on_halt_invalid" in b for b in entry["blocked"])


def test_a_live_account_takes_the_halt_rule_from_live_unless_it_has_its_own():
    cfg = {"live": {"on_halt": {"resting_entries": "cancel"}}, "live_accounts": {"margin": {"symbol": "XSP"}}}
    view = live_loop._live_account.config_view(cfg, "margin")
    assert view["live"]["on_halt"] == {"resting_entries": "cancel"}
    cfg["live_accounts"]["margin"]["on_halt"] = {"resting_entries": "keep"}
    assert live_loop._live_account.config_view(cfg, "margin")["live"]["on_halt"] == {
        "resting_entries": "keep"
    }
