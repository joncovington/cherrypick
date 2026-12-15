"""An invented SPX one-minute store for item 90's script, in the store's own schema (`RECORDER_DDL`):
four 2024 sessions whose spot holds a one-hour range, breaks above it and climbs, then chops until the
trend fades, so the opening-range arm and the ADX arm each trade; the fourth session's quotes carry no
delta. Black-Scholes quotes from the automations tests' invented market. No figure is a real one."""

from __future__ import annotations

import importlib.util
import math
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from cherrypick.core.clock import ET

from cherrypick.backtest.store import RECORDER_DDL

_MARKET = Path(__file__).resolve().parents[2] / "automations" / "tests" / "market.py"
if "market" not in sys.modules:
    _spec = importlib.util.spec_from_file_location("market", _MARKET)
    _mod = importlib.util.module_from_spec(_spec)
    sys.modules["market"] = _mod
    _spec.loader.exec_module(_mod)
market = sys.modules["market"]

DAYS = ["2024-03-04", "2024-03-05", "2024-03-06", "2024-03-07"]
PRIOR = ["2024-02-26", "2024-02-27", "2024-02-28", "2024-02-29", "2024-03-01"]
NO_DELTA = "2024-03-07"
VIX = {d: 16.0 for d in PRIOR + DAYS}


def spot(i: int, minute: int) -> float:
    base = 5000.0 + 10 * i
    if minute <= 630:  # the opening hour: a narrow range
        return base + 2 * math.sin(minute / 3)
    if minute <= 670:  # out of the range and climbing: a breakout and a strong trend
        return base + 2 + (minute - 630) * 0.6
    return base + 26 + 6 * math.sin(minute / 7)  # chop: the trend's strength fades


def _ts(day: str, minute: int) -> float:
    return datetime.fromisoformat(day).replace(hour=minute // 60, minute=minute % 60, tzinfo=ET).timestamp()


def build(path: Path, *, minutes=range(570, 961), width: float = 60.0, decoys: int = 0) -> Path:
    """The store at `path`. `decoys` adds that many samples of another symbol, quotes and all, so a
    read that scans instead of seeking by key costs far more than one that seeks."""
    conn = sqlite3.connect(path)
    for stmt in RECORDER_DDL:
        conn.execute(stmt)
    for d in PRIOR:
        conn.execute("INSERT INTO daily_closes VALUES ('SPX', ?, 5000.0, 0, 'test')", (d,))
    for i, d in enumerate(DAYS):
        for mi in minutes:
            _minute(conn, "SPX", d, mi, spot(i, mi), width, no_delta=d == NO_DELTA)
        conn.execute("INSERT INTO daily_closes VALUES ('SPX', ?, ?, 0, 'test')", (d, spot(i, 960)))
    for k in range(decoys):
        _minute(conn, "NDX", DAYS[k % len(DAYS)], 570 + (k // len(DAYS)) % 390, 18000.0 + k, width)
    conn.commit()
    conn.close()
    return path


def _minute(conn, symbol, day, minute, s, width, *, no_delta=False):
    ts = _ts(day, minute)
    years = max((960 - minute) / 60 / 24 / 365, 1 / 365 / 24 / 60)
    cur = conn.execute(
        "INSERT INTO gex_quote_samples (symbol, trade_date, ts, expiration) VALUES (?, ?, ?, ?)",
        (symbol, day, ts, day),
    )
    sid = cur.lastrowid
    for r in market.rows(s, years, 0.2, width=width):
        conn.execute(
            "INSERT INTO gex_quotes (sample_id, side, strike, bid, ask, mid, delta) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (sid, 1 if r["right"] == "C" else 0, r["strike"], r["bid"], r["ask"], (r["bid"] + r["ask"]) / 2,
             None if no_delta else r["delta"]),
        )  # fmt: skip
    conn.execute("INSERT INTO gex_spot_history VALUES (?, ?, ?, ?)", (symbol, day, ts, s))
    if symbol == "SPX":
        conn.execute(
            "INSERT INTO market_regime_history VALUES (?, ?, 'vix', 'VIX', 16.0, ?, 1, NULL)", (day, ts, ts)
        )
