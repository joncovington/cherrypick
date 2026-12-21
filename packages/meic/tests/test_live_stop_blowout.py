"""The live loop holds its own stop on a blown-out quote for one tick, as paper does (#2170).

Offline; the broker is a fake. Each tick runs `live_loop.run_once` under `paper.pinned_clock`.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).parent))
from test_live_scaffold import (  # noqa: E402
    DAY,
    LC,
    LP,
    SC,
    SP,
    FakeBroker,
    _config,
    _entry_snapshot,
    _init_db,
    _open_trade_row,
)

from cherrypick.meic import live_loop, paper  # noqa: E402

T0 = datetime.fromisoformat(f"{DAY}T11:00:00").replace(tzinfo=ZoneInfo("America/New_York"))
NORMAL = {
    SP: {"bid": 0.50, "ask": 0.55},
    LP: {"bid": 0.10, "ask": 0.12},
    SC: {"bid": 0.45, "ask": 0.50},
    LC: {"bid": 0.05, "ask": 0.07},
}
# The put side's quotes blow out: its cost to close is far past any stop on a 1.07 credit.
WIDE = {**NORMAL, SP: {"bid": 3.00, "ask": 6.00}, LP: {"bid": 0.01, "ask": 0.30}}


def _snap(quotes: dict, minute: int) -> dict:
    snap = _entry_snapshot(symbol="QQQ", now_et=f"11:{minute:02d}", candidates=[])
    snap["leg_quotes"] = dict(quotes)
    return snap


def _tick(db_path, broker, quotes: dict, minute: int) -> dict:
    with paper.pinned_clock(T0 + timedelta(minutes=minute)):
        return live_loop.run_once(
            _config(symbol="QQQ"), _snap(quotes, minute), db_path, broker, live=True, log=lambda *_: None
        )


def _closes(broker) -> list:
    return [p for p in broker.placed if p["live"] is True]


def test_live_sends_no_close_on_a_blown_out_minute(tmp_path):
    db_path = _init_db(tmp_path)
    paper._save_trade(_open_trade_row("QQQ"), db_path)
    broker = FakeBroker()
    _tick(db_path, broker, NORMAL, 0)
    summary = _tick(db_path, broker, WIDE, 1)
    assert _closes(broker) == [] and summary["closing"] == 0
    assert live_loop._trade_row("OPEN1", db_path)["stop_skips"] == 1


def test_live_closes_on_the_tick_after_a_skip(tmp_path):
    db_path = _init_db(tmp_path)
    paper._save_trade(_open_trade_row("QQQ"), db_path)
    broker = FakeBroker()
    _tick(db_path, broker, NORMAL, 0)
    _tick(db_path, broker, WIDE, 1)
    summary = _tick(db_path, broker, WIDE, 2)
    assert summary["closing"] == 1 and len(_closes(broker)) == 1
