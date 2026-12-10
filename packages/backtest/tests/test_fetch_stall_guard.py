"""No fetch verb goes quiet over a big store: what each one reads of its own file, between two of its
progress reports, is bounded by the item it is on and not by the store's size (`stall_guard.py`).

Each case builds the verb's real store, fills its large tables with decoy rows under a symbol the run
never asks for (many rows, few sessions: a scan reads them all, a key seek none), then runs the verb
through a fake vendor, once fresh and once resumed (the resume reads what the first run recorded).
The vendor's own wait is not SQLite and is not counted: this holds what the fetch does to its file.

A second test puts a scan of the decoys into each case, between two reports, and the guard must name
it: that shows each case's guard is live (its reports reach the guard, its decoys are large enough),
not merely quiet."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
from cherrypick.core import progress
from stall_guard import STEP, StallGuard
from test_addonfetch import EXP as ADDON_EXP
from test_addonfetch import FakeClient as AddonClient
from test_chainfetch import PATHS, REQS, FakeChains, FakeDays
from test_fetch import DAY as SESSION_DAY
from test_fetch import FakeClient as SessionClient
from test_fetch import _rows as session_rows
from test_flowfetch import DAY as FLOW_DAY
from test_flowfetch import NEXT as FLOW_NEXT
from test_flowfetch import FakeClient as FlowClient
from test_intradayfetch import FakeWindows, _key
from test_oifetch import DAY as OI_DAY
from test_oifetch import FakeClient as OiClient
from test_stockfetch import DAY as STOCK_DAY
from test_stockfetch import NEXT as STOCK_NEXT
from test_stockfetch import FakeClient as StockClient
from test_vixfetch import _recorder as recorder

from cherrypick.backtest import (
    addonfetch,
    chainfetch,
    fetch,
    flowfetch,
    intradayfetch,
    oifetch,
    settings,
    stockfetch,
    store,
    vixfetch,
)

#: Decoy rows in each large table. A scan of one costs several VM instructions a row, so far more
#: than `LIMIT`; a key seek or a read of a small table costs a few hundred.
DECOYS = 5_000
LIMIT = 5 * STEP
#: A verb that writes a whole session in one call (`fetch`) does real work per item: its limit is that
#: item's, with decoys far past it.
WIDE_DECOYS = 30_000
WIDE_LIMIT = 350 * STEP

#: Columns that name which session or symbol a row is under: held to a few values for every decoy.
SESSIONS = ("session", "trade_date", "day")


def quiet(_msg) -> None:
    return None


def _settings(tmp_path: Path) -> dict:
    return settings.resolve(
        {
            "enabled": True,
            "store": {"dir": str(tmp_path / "vendor")},
            "datasets": [{"symbol": "SPX", "root": "SPXW", "dte": 0, "from": "2022-05-16"}],
        }
    )


def fill(db: Path, *tables: str, rows: int = DECOYS) -> None:
    """`rows` decoy rows in each of `tables`, by the table's own columns: symbol ZZZ, five decoy
    sessions, every other column a value unique to the row (so no key repeats)."""
    conn = sqlite3.connect(db)
    for table in tables:
        cols = conn.execute(f"PRAGMA table_info({table})").fetchall()
        names = [c[1] for c in cols]

        def value(col, n):
            name, kind = col[1], (col[2] or "").upper()
            if name == "symbol":
                return "ZZZ"
            if name in SESSIONS:
                return f"decoy-{n % 5}"
            if name == "reading":
                return "decoy"
            if name == "expiration":
                return "decoy-exp"
            if "INT" in kind:
                return n + 1
            return float(n) if kind in ("REAL", "FLOAT") else f"x{n}"

        conn.executemany(
            f"INSERT INTO {table} ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})",
            [[value(c, n) for c in cols] for n in range(rows)],
        )
    conn.commit()
    conn.close()


@dataclass
class Case:
    db: Path
    tables: tuple[str, ...]  # the large tables a scan must not touch
    run: Callable[[], None]  # the verb, fresh then resumed
    limit: int = LIMIT
    rows: int = DECOYS  # decoy rows per big table: far past `limit` when scanned


def _intraday(tmp_path: Path) -> Case:
    s = _settings(tmp_path)
    intradayfetch.connect(s).close()
    keys = [_key("AAPL", f"2024-02-0{d}") for d in (1, 2, 5, 6)]

    def run():
        intradayfetch.fetch_windows(s, FakeWindows(), keys[:2], log=quiet)
        intradayfetch.fetch_windows(s, FakeWindows(), keys, log=quiet)

    return Case(intradayfetch.db_path(s), ("intraday_chain_quotes",), run)


def _chains(tmp_path: Path) -> Case:
    s = _settings(tmp_path)
    chainfetch.connect(s).close()

    def run():
        chainfetch.fetch_chains(s, FakeChains(), REQS[:2], log=quiet)
        chainfetch.fetch_chains(s, FakeChains(), REQS, log=quiet)

    return Case(chainfetch.db_path(s), ("eod_chain_quotes",), run)


def _chain_paths(tmp_path: Path) -> Case:
    s = _settings(tmp_path)
    chainfetch.connect(s).close()

    def run():
        chainfetch.fetch_paths(s, FakeDays(), PATHS[:1], log=quiet)
        chainfetch.fetch_paths(s, FakeDays(), PATHS, log=quiet)

    return Case(chainfetch.db_path(s), ("eod_chain_quotes",), run)


def _oi(tmp_path: Path) -> Case:
    s = _settings(tmp_path)
    oifetch.connect(s).close()

    def run():
        oifetch.fetch_plan(s, OiClient(), [(OI_DAY, "AAPL")], log=quiet)
        oifetch.fetch_plan(s, OiClient(), [(OI_DAY, "AAPL"), (OI_DAY, "MSFT")], log=quiet)

    return Case(oifetch.db_path(s), ("oi_contracts",), run)


def _stock(tmp_path: Path) -> Case:
    s = _settings(tmp_path)
    stockfetch.connect(s).close()

    def run():
        stockfetch.fetch_plan(s, StockClient(), [(STOCK_DAY, "TQQQ")], log=quiet)
        stockfetch.fetch_plan(
            s, StockClient(), stockfetch.plan(["TQQQ", "SOXL"], STOCK_DAY, STOCK_NEXT), log=quiet
        )

    return Case(stockfetch.db_path(s), ("stock_quotes",), run)


def _flow(tmp_path: Path) -> Case:
    s = _settings(tmp_path)
    flowfetch.connect(s).close()

    def run():
        flowfetch.fetch(s, FlowClient(), ["AAPL"], FLOW_DAY, FLOW_NEXT, log=quiet)
        flowfetch.fetch(s, FlowClient(), ["AAPL", "MSFT"], FLOW_DAY, FLOW_NEXT, log=quiet)

    return Case(flowfetch.db_path(s), ("flow_orders",), run)


def _addon(tmp_path: Path) -> Case:
    s = _settings(tmp_path)
    addonfetch.connect(s).close()
    spans = [(ADDON_EXP, "2025-04-11", ADDON_EXP), ("2025-04-24", "2025-04-18", "2025-04-24")]

    def run():
        addonfetch.fetch_spans(s, AddonClient(), spans[:1], log=quiet)
        addonfetch.fetch_spans(s, AddonClient(), spans, log=quiet)

    return Case(addonfetch.db_path(s), ("q",), run)


def _sessions(tmp_path: Path) -> Case:
    """`fetch` and the VIX pass after it, as the verb runs them (one report, two steps)."""
    s = _settings(tmp_path)
    store.connect(s, "SPX").close()
    sessions = {SESSION_DAY: session_rows(SESSION_DAY, cadence=900)}

    def run():
        fetch.fetch_with_vix(s, SessionClient(sessions), "SPX", SESSION_DAY, SESSION_DAY, log=quiet)
        fetch.fetch_with_vix(s, SessionClient(sessions), "SPX", SESSION_DAY, SESSION_DAY, log=quiet)

    return Case(
        store.db_path(s, "SPX"),
        ("gex_spot_history", "gex_profile_history", "market_regime_history", "gex_quote_samples"),
        run,
        limit=WIDE_LIMIT,
        rows=WIDE_DECOYS,
    )


def _recorded_vix(tmp_path: Path) -> Case:
    """`fetch-vix --recorded-only`: the store's sessions, the VIX rows read from the recorder's file
    (the big file here) by session, never by a scan of it."""
    s = _settings(tmp_path)
    sessions = {SESSION_DAY: session_rows(SESSION_DAY, cadence=900)}
    fetch.fetch(s, SessionClient(sessions), "SPX", SESSION_DAY, SESSION_DAY, log=quiet)
    rec = recorder(days=(SESSION_DAY,))

    def run():
        for _ in range(2):  # fresh, then resumed (the session then holds VIX)
            vixfetch.fetch_vix(s, None, "SPX", SESSION_DAY, SESSION_DAY, recorded_only=True, log=quiet)

    # One step writes a whole session's rows (about 22k instructions for 390): that item's own limit,
    # with decoys whose scan is far past it.
    return Case(rec, ("market_regime_history",), run, limit=40 * STEP, rows=WIDE_DECOYS)


CASES = {
    "intraday chains": _intraday,
    "chains": _chains,
    "chain paths": _chain_paths,
    "open interest": _oi,
    "stock minutes": _stock,
    "flow": _flow,
    "addon weeklies": _addon,
    "sessions and vix": _sessions,
    "recorded vix": _recorded_vix,
}
#: The CLI verbs each case runs (the session case runs `fetch` and then the VIX pass `fetch-vix` is).
VERBS = {
    "intraday chains": ("fetch-intraday-chains",),
    "chains": ("fetch-chains",),
    "chain paths": ("fetch-chain-paths",),
    "open interest": ("fetch-oi",),
    "stock minutes": ("fetch-stock-minutes",),
    "flow": ("fetch-flow",),
    "addon weeklies": ("fetch-addon-weeklies",),
    "sessions and vix": ("fetch", "fetch-vix"),
    "recorded vix": ("fetch-vix",),
}
MAIN = Path(__file__).resolve().parents[1] / "src" / "cherrypick" / "backtest" / "__main__.py"


def _case(name: str, tmp_path: Path) -> Case:
    case = CASES[name](tmp_path)
    fill(case.db, *case.tables, rows=case.rows)
    return case


def test_every_fetch_verb_of_the_cli_has_a_case():
    """A new `fetch*` verb is not done until it has a case here (packages/backtest/CLAUDE.md)."""
    declared = set(re.findall(r'add_parser\(\s*"(fetch[\w-]*)"', MAIN.read_text(encoding="utf-8")))
    covered = {v for verbs in VERBS.values() for v in verbs}
    assert declared == covered, (
        f"fetch verbs without a case: {sorted(declared - covered)}; stale: {sorted(covered - declared)}"
    )
    assert set(VERBS) == set(CASES)


@pytest.mark.parametrize("name", CASES)
def test_a_fetch_verb_reads_its_own_store_by_key_between_reports(name, tmp_path):
    case = _case(name, tmp_path)
    with StallGuard(case.limit) as guard:
        case.run()
    guard.assert_quiet()


@pytest.mark.parametrize("name", CASES)
def test_the_guard_names_a_scan_of_the_stores_big_tables_in_each_verb(name, tmp_path, monkeypatch):
    """A scan of every decoy, run as the verb counts an item: the guard must fail (shown to fail)."""
    case = _case(name, tmp_path)
    advance = progress.Reporter.advance
    scanned = []

    def scanning(rep, *args, **kwargs):
        if not scanned:  # once is enough: it only has to land between two reports
            scanned.append(True)
            conn = sqlite3.connect(case.db)
            try:
                for table in case.tables:
                    conn.execute(f"SELECT SUM(LENGTH(CAST(rowid AS TEXT))) FROM {table}").fetchone()
            finally:
                conn.close()
        return advance(rep, *args, **kwargs)

    monkeypatch.setattr(progress.Reporter, "advance", scanning)
    with StallGuard(case.limit) as guard:
        case.run()
    with pytest.raises(AssertionError, match="no progress report after"):
        guard.assert_quiet()
