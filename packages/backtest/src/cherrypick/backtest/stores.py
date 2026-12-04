"""Every vendor store under the licensed directory, declared: what it holds, the code that builds it,
and what reads it (2026-10-25).

The data is licensed and must stay purgeable (CLAUDE.md), so the backup skips it and nothing copies it
elsewhere. What keeps a store usable later is that it can be REBUILT: each entry names its fetch code,
committed in this repo, so a store lost or purged with the licence comes back by running that code.

`inventory` reads the vendor directory against this list: every declared store with its tables, rows
and date span (counts only, never a price), a declared store that is missing, and any `.db` file nobody
declared -- the Data tab shows that last kind as a fault, so a new store is declared as it is added.
A test drives the same check off the directory, so an undeclared writer is caught where it lands.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from cherrypick.core import sources as src
from cherrypick.core.db import connect_ro

from . import fullset, fullsetadd, paths


def _dated(sym: str) -> str:
    """A middle store's dated claim, in its words (`core.sources.MID_EVERY_SINCE`); empty where none."""
    claim = src.MID_EVERY_SINCE.get(sym)
    if claim is None:
        return ""
    (first, last), since = claim
    return f" (and every expiry {first}-{last} days out from {since})"


#: One entry per store file in the vendor directory. `built_by`: the command or committed script that
#: builds it (a script path is checked to exist by a test). `used_by`: who reads it.
STORES: list[dict[str, str]] = [
    {
        "file": "SPX-60s.db",
        "holds": "SPX intraday: 0DTE quote samples, spot, GEX profiles, daily closes, at 60 s",
        "built_by": "python -m cherrypick.backtest fetch --cadence 60 (nightly backtest-fetch)",
        "used_by": "MEIC and flies replays; box_touch_history.py; gex_levels_history.py",
    },
    {
        "file": "SPX-60s-wide.db",
        "holds": "SPX-60s.db's sessions with 40 strikes each side of spot, not 20: wings to about 40 points",
        "built_by": "python -m cherrypick.backtest fetch --cadence 60 --store-tag wide (research queue)",
        "used_by": "items 42 and 44, wide-wing MEIC condors (research/edge-hypotheses-plan.md)",
    },
    {
        "file": "QQQ-60s-wide.db",
        "holds": "QQQ intraday: 0DTE quote samples, spot, GEX profiles, closes, 40 strikes each side, "
        "at 60 s",
        "built_by": "python -m cherrypick.backtest fetch --cadence 60 --store-tag wide --dataset QQQ "
        "(research queue)",
        "used_by": "item 68, MEIC's live rule on QQQ (packages/backtest/scripts/meic_symbols_item68.py)",
    },
    {
        "file": "NDX-60s-wide.db",
        "holds": "NDX intraday (NDXP 0DTE): quote samples, spot, GEX profiles, closes, 40 strikes each side, "
        "at 60 s",
        "built_by": "python -m cherrypick.backtest fetch --cadence 60 --store-tag wide --dataset NDX "
        "(research queue)",
        "used_by": "none: fetched for item 68, whose NDX arms were dropped (NDXP minute greeks start "
        "2026-05-08 on this subscription, so it holds sessions from then only)",
    },
    {
        "file": "XSP-60s-wide.db",
        "holds": "XSP intraday (a tenth of SPX, 0DTE): quote samples, spot, GEX profiles, closes, 40 strikes "
        "each side, at 60 s",
        "built_by": "python -m cherrypick.backtest fetch --cadence 60 --store-tag wide --dataset XSP "
        "(research queue)",
        "used_by": "MEIC's margin live account on XSP: the replay its kill criteria are derived from",
    },
    {
        "file": "SPX-15s.db",
        "holds": "SPX intraday at 15 s, a short span: the cadence comparison beside the 60 s store",
        "built_by": "python -m cherrypick.backtest fetch --cadence 15",
        "used_by": "nothing reads it",
    },
    {
        "file": "eod_chains.db",
        "holds": "end-of-day option chains per (name, session, expiry), and daily expiry paths",
        "built_by": "python -m cherrypick.backtest fetch-chains --requests FILE; fetch-chain-paths",
        "used_by": "credit-spread items 14-17 (credit_spread_plan, credit_spread_item17); "
        "item 37 (curve_item37); item 74 (super_bull_item74); income checks",
    },
    {
        "file": "intraday_chains.db",
        "holds": "single-name option chains at intraday bars (quote, delta, implied vol, underlying)",
        "built_by": "python -m cherrypick.backtest fetch-intraday-chains --requests FILE",
        "used_by": (
            "item 31, the earnings module's paper rule (packages/backtest/scripts/earnings_item31.py); "
            "item 37 morning sample (packages/backtest/scripts/curve_item37.py); "
            "item 38, the calendars module's rule (packages/backtest/scripts/calendars_item38.py); "
            "item 75, GLD call spreads and SPXW's day-before-expiry chains "
            "(packages/backtest/scripts/ensemble_item75.py)"
        ),
    },
    {
        "file": "flow.db",
        "holds": "large options orders per name and session",
        "built_by": "python -m cherrypick.backtest fetch-flow --plan FILE",
        "used_by": "the flow-signal study (research/flow-signal-plan.md)",
    },
    {
        "file": "open_interest.db",
        "holds": "open interest per contract per name and session, expiries within 100 days",
        "built_by": "python -m cherrypick.backtest fetch-oi --plan FILE",
        "used_by": "item 30, monthly-expiry GEX walls (packages/backtest/scripts/gex_walls_item30.py); "
        "item 75, the plan symbol SPXW-1D keeps the session's and the next session's SPXW expiries "
        "(packages/backtest/scripts/ensemble_item75.py)",
    },
    {
        "file": "addon_weeklies.db",
        "holds": "SPXW weekly put minute greeks over each bwb life, and 10:00 ATM calls",
        "built_by": "python -m cherrypick.backtest fetch-addon-weeklies --requests FILE "
        "(packages/backtest/scripts/fetch_addon_weeklies.py requests)",
        "used_by": "the bwb add-on standalone study (2026-10-23); item 35, the bwb module's whole rule "
        "(packages/backtest/scripts/bwb_item35.py)",
    },
    {
        "file": "SPY-monthly-1545.db",
        "holds": "SPY standard-monthly chains at 15:45 ET, each trading day 2017 on",
        "built_by": "packages/backtest/scripts/fetch_spy_monthly_1545.py",
        "used_by": "the strangle-management test (2026-10-20); items 53 and 55 "
        "(packages/backtest/scripts/time_exit_entry_dte_item53.py,"
        " packages/backtest/scripts/index_collar_item55.py)",
    },
    {
        "file": "SPX-time-warp.db",
        "holds": "SPXW next-expiry chains 15:45-15:55 ET, and that expiry's next session at 5 min",
        "built_by": "packages/backtest/scripts/fetch_spx_time_warp.py",
        "used_by": "item 19, the Time Warp test (research/edge-hypotheses-plan.md)",
    },
    {
        "file": "SPX-convex-stack.db",
        "holds": "SPXW ~5-DTE chains 15:40-15:50 ET Mon/Thu, then that expiry to expiry at 5 min",
        "built_by": "packages/backtest/scripts/fetch_spx_convex_stack.py",
        "used_by": "item 20, the Convex Stack test (research/edge-hypotheses-plan.md)",
    },
    # The full set (`fullset`): three stores per underlying, all built by the one script's chain.
    *(
        entry
        for sym in fullset.SYMBOLS
        for entry in (
            {
                "file": fullset.zero_store(sym),
                "holds": f"{sym} same-day expiries, every session from {fullset.START}: quotes, spot, "
                "GEX profiles, closes, 40 strikes each side, at 60 s",
                "built_by": "packages/backtest/scripts/fetch_full_set.py (its CHAIN, research queue)",
                "used_by": "the Builder's same-day backtests (core.sources) and any study of the set",
            },
            {
                "file": fullset.near_store(sym),
                "holds": f"{sym} expiries 1-{fullset.NEAR_DAYS} days out, each session open to close "
                f"at one minute, from {fullset.START}",
                "built_by": "packages/backtest/scripts/fetch_full_set.py (its CHAIN, research queue)",
                "used_by": "any study of the set (next-day and weekly structures)",
            },
            {
                "file": fullset.mid_store(sym),
                "holds": f"{sym} monthlies {fullset.MID_DAYS[0]}-{fullset.MID_DAYS[1]} days out and "
                f"weeklies to {fullset.MID_WEEKLY_DAYS}"
                + (f", every expiry to {fullset.mid_daily_days(sym)}" if fullset.mid_daily_days(sym) else "")
                + _dated(sym)
                + f", each session at five minutes, from {fullset.START}",
                "built_by": "packages/backtest/scripts/fetch_full_set.py (its CHAIN, research queue)",
                "used_by": "any study of the set (monthly premium, calendars)",
            },
        )
    ),
    # The full set's additions (`fullsetadd`): every underlying added on this machine shares these,
    # each row keyed by its symbol, so adding one declares no new file.
    {
        "file": fullset.ADDED_ZERO,
        "holds": "same-day expiries of each underlying added to the full set, from the session it was "
        "added from: quotes, spot, GEX profiles, closes, 40 strikes each side, at 60 s",
        "built_by": "packages/backtest/scripts/fetch_full_set.py (its ADD_CHAIN, research queue)",
        "used_by": "the Builder's backtests of an added underlying (core.sources)",
    },
    {
        "file": fullset.ADDED_NEAR,
        "holds": f"expiries 1-{fullset.NEAR_DAYS} days out of each added underlying, open to close "
        "at one minute",
        "built_by": "packages/backtest/scripts/fetch_full_set.py (its ADD_CHAIN, research queue)",
        "used_by": "the Builder's multi-day backtests of an added underlying",
    },
    {
        "file": fullset.ADDED_MID,
        "holds": f"monthlies {fullset.MID_DAYS[0]}-{fullset.MID_DAYS[1]} days out and weeklies to "
        f"{fullset.MID_WEEKLY_DAYS} of each added underlying, at five minutes",
        "built_by": "packages/backtest/scripts/fetch_full_set.py (its ADD_CHAIN, research queue)",
        "used_by": "the Builder's multi-day backtests of an added underlying",
    },
]

#: The additions' stores: nothing writes them until an underlying is added to the full set, so while
#: none is, an absent one is `empty` in the inventory, not missing.
UNTIL_ADDED = frozenset({fullset.ADDED_ZERO, fullset.ADDED_NEAR, fullset.ADDED_MID})


def _nothing_added(additions: dict | None) -> bool:
    """True only when the additions are known to name no underlying. A record that cannot be read is
    not known to be empty, so its stores stay missing (and the inventory still reads)."""
    if additions is not None:
        return not additions
    try:
        return not fullsetadd.load()
    except (OSError, ValueError):
        return False


DATE_COLUMNS = ("trade_date", "session", "day", "date", "expiration")


#: Where a builder script may sit, repo-relative: this package's own `scripts/` (where its studies and
#: store fetchers live, 2026-11-08) or the repo root's. The research queue's `SCRIPT_DIRS` lists the
#: same two (the packages do not import each other).
SCRIPT_DIRS = ("scripts/", "packages/backtest/scripts/")


def script_of(entry: dict[str, str]) -> str | None:
    """The committed script an entry is built by, or None when it is a package verb."""
    first = entry["built_by"].split()[0]
    return first if first.startswith(SCRIPT_DIRS) and first.endswith(".py") else None


#: A request ledger (a table with these columns) says which symbol-sessions a store holds: the ones
#: whose request finished `complete`. Read for per-symbol spans, so the source registry can confirm a
#: symbol in a store that holds many (the chain stores, the full set's shared `added` stores), not only
#: the store's overall span. A same-day store's `vendor_sessions` names its session `trade_date`.
REQUEST_COLUMNS = ("symbol", "session", "status")
LEDGER_DATES = ("session", "trade_date")
COMPLETE = "complete"


def _symbol_spans(conn: sqlite3.Connection, table: str, day: str = "session") -> dict[str, dict[str, Any]]:
    """{symbol: {"first", "last", "sessions"}} over a request ledger's complete rows. Counts only."""
    rows = conn.execute(
        f'SELECT symbol, MIN("{day}"), MAX("{day}"), COUNT(DISTINCT "{day}") FROM "{table}" '
        "WHERE status = ? GROUP BY symbol",
        (COMPLETE,),
    ).fetchall()
    return {
        str(sym): {"first": str(lo)[:10], "last": str(hi)[:10], "sessions": int(n)}
        for sym, lo, hi, n in rows
        if sym is not None and lo is not None
    }


def _shape(path: Path) -> dict[str, Any]:
    """Tables with rows and the span of their first date-like column, and for a request ledger each
    symbol's span (`symbols`). Counts only."""
    out: dict[str, Any] = {"tables": {}}
    conn = connect_ro(path, row_factory=None)
    try:
        for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"):
            cols = [r[1] for r in conn.execute(f'PRAGMA table_info("{t}")')]
            n = conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            col = next((c for c in DATE_COLUMNS if c in cols), None)
            span = (
                conn.execute(f'SELECT MIN("{col}"), MAX("{col}") FROM "{t}"').fetchone()
                if col and n
                else None
            )
            out["tables"][t] = {"rows": n, "span": list(span) if span and span[0] is not None else None}
            day = next((c for c in LEDGER_DATES if c in cols), None)
            if n and day and "symbol" in cols and "status" in cols:
                out["tables"][t]["symbols"] = _symbol_spans(conn, t, day)
    except sqlite3.Error as exc:
        out["error"] = str(exc)
    finally:
        conn.close()
    return out


def _cached_shape(p: Path, cache: dict, recount: bool, on_miss=None) -> dict[str, Any]:
    """`_shape`, kept while the file's size and mtime are unchanged. A changed file is counted again
    only with `recount`; without it, the last count comes back marked `pending` (no tables when
    there was none). `on_miss` runs after a recount, so a caller can persist the cache store by store."""
    st = p.stat()
    key = f"{st.st_size}:{int(st.st_mtime)}"
    hit = cache.get(p.name)
    if hit and hit.get("key") == key:
        return hit["shape"]
    if not recount:
        return {**(hit["shape"] if hit else {"tables": {}}), "pending": True}
    shape = _shape(p)
    cache[p.name] = {"key": key, "shape": shape}
    if on_miss is not None:
        on_miss(p.name)
    return shape


def inventory(
    settings: dict,
    *,
    vendor_dir: Path | None = None,
    cache_path: Path | None = None,
    recount: bool = True,
    additions: dict | None = None,
) -> dict[str, Any]:
    """The vendor directory against `STORES`: declared stores present or missing, and undeclared files.
    An absent `UNTIL_ADDED` store is marked `empty` while `additions` (default: the full set's recorded
    additions, `fullsetadd.load`) names no underlying, since nothing was ever meant to write it.
    Shapes are cached (`cache_path`, default the results dir's `store_inventory.json`; counts only).

    Only the `inventory` verb recounts (2026-10-30). The console's overview reads with
    `recount=False`: a cold count of the largest stores takes a minute or more, the console's bridge
    gives a read 30 s, and a read cut off before it banked a count started the same count again next
    time, so the Backtest page stayed "unavailable" while a queue fetch kept a store changing. The
    supervisor's `backtest-inventory` job counts with no such limit; until it has, a changed store
    shows its last count marked `pending`. The cache is still written after every recount, so a
    count cut off by anything else keeps the stores it finished.
    """
    d = vendor_dir or paths.vendor_dir(settings)
    cache_file = cache_path or (paths.results_dir() / "store_inventory.json")
    try:
        cache = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    on_disk = {p.name: p for p in sorted(d.glob("*.db"))} if d.exists() else {}
    declared = {e["file"] for e in STORES}
    recounted: list[str] = []
    nothing_added = _nothing_added(additions)

    def save(name: str | None = None) -> None:
        if name is not None:
            recounted.append(name)
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            # Written whole then swapped in, so a read never sees half a file.
            tmp = cache_file.with_suffix(".tmp")
            tmp.write_text(json.dumps({k: v for k, v in cache.items() if k in on_disk}), encoding="utf-8")
            tmp.replace(cache_file)
        except OSError:
            pass

    rows = []
    for e in STORES:
        p = on_disk.get(e["file"])
        row = {**e, "present": p is not None, "script": script_of(e)}
        if p is None and e["file"] in UNTIL_ADDED and nothing_added:
            row["empty"] = True
        if p is not None:
            row["bytes"] = p.stat().st_size
            row.update(_cached_shape(p, cache, recount, save))
        rows.append(row)
    undeclared = [
        {"file": name, "bytes": p.stat().st_size, **_cached_shape(p, cache, recount, save)}
        for name, p in on_disk.items()
        if name not in declared
    ]
    if recount:
        save()
    return {"dir": str(d), "stores": rows, "undeclared": undeclared, "recounted": recounted}
