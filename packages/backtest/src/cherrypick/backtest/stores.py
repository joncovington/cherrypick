"""Every vendor store under the licensed directory, declared: what it holds, the code that builds it,
and what reads it (2026-10-25).

The data is licensed and must stay purgeable (CLAUDE.md), so the backup skips it and nothing copies it
elsewhere. What keeps a store usable later is that it can be REBUILT: each entry names its fetch code,
committed in this repo, so a store lost or purged with the licence comes back by running that code.

`inventory` reads the vendor directory against this list: every declared store with its tables, rows
and date span (counts only, never a price), a declared store that is missing, and any `.db` file nobody
declared -- the Data tab shows that last kind as a fault, so a new store is declared as it is added.
A test drives the same check off the directory, so an undeclared writer is caught where it lands.

**Refreshed stores** (`REFRESHED`, #1769): the ones a new study reads and that are kept current, the
nightly store and everything the full set writes (its stores, its additions', its end-of-day chains and
open interest, and the stock minutes of the stocks it keeps, `fullset.STOCK_SYMBOLS`). `freshness` says
how far each has been answered against the latest closed session (`latest_closed`): each symbol's last
complete session in its request ledger, a same-day store's days with no same-day expiry counting as
answered, a shared store judged on the full set's symbols and its additions only, the stock store on the
stocks the set keeps. Two or more sessions behind is `behind`; anything it cannot tell (missing,
unreadable, no ledger, a symbol not fetched yet, a count overtaken by a write) is `unknown`, never
fresh. It is computed when read, from the cached counts and the calendar. Every other store stays for
reproducing a finished result and takes no new reader: `unrefreshed_reads` names one in a script's
source, and a test holds new studies' scripts to it.
"""

from __future__ import annotations

import ast
import json
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any

from cherrypick.core import calendar as cal
from cherrypick.core import sources as src
from cherrypick.core.clock import ET
from cherrypick.core.db import connect_ro
from cherrypick.core.intradaychains import MONTHS, months_dir, moved_months
from cherrypick.core.jsonio import write_text_atomic

from . import fullset, fullsetadd, paths


def _dated(sym: str) -> str:
    """A middle store's dated claim, in its words (`core.sources.MID_EVERY_SINCE`); empty where none."""
    claim = src.MID_EVERY_SINCE.get(sym)
    if claim is None:
        return ""
    (first, last), since = claim
    return f" (and every expiry {first}-{last} days out from {since})"


#: One entry per store file in the vendor directory. `built_by`: the command or committed script that
#: builds it (a script path is checked to exist by a test). `used_by`: who reads it. `refreshed`: a new
#: study reads it and it is kept current (`REFRESHED`).
STORES: list[dict[str, Any]] = [
    {
        "file": "SPX-60s.db",
        "refreshed": True,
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
        "refreshed": True,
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
        "refreshed": True,
        "holds": "open interest per contract per name and session, expiries within 100 days",
        "built_by": "python -m cherrypick.backtest fetch-oi --plan FILE",
        "used_by": "item 30, monthly-expiry GEX walls (packages/backtest/scripts/gex_walls_item30.py); "
        "item 75, the plan symbol SPXW-1D keeps the session's and the next session's SPXW expiries "
        "(packages/backtest/scripts/ensemble_item75.py)",
    },
    {
        "file": "stock_minutes.db",
        "refreshed": True,
        "holds": "stock quotes each minute, 04:00 to 20:00 ET, and each session's end-of-day close, as "
        "served (not split-adjusted), from 2021-01-04",
        "built_by": "python -m cherrypick.backtest fetch-stock-minutes --symbols A,B --from D --to D "
        "(the full set's stock-minutes step, nightly for fullset.STOCK_SYMBOLS)",
        "used_by": "item 129, the ladder's paper rules at real stock quotes "
        "(packages/backtest/scripts/share_ladder_quotes_item129.py)",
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
                "refreshed": True,
                "holds": f"{sym} same-day expiries, every session from {fullset.START}: quotes, spot, "
                "GEX profiles, closes, 40 strikes each side, at 60 s",
                "built_by": "packages/backtest/scripts/fetch_full_set.py (its CHAIN, research queue)",
                "used_by": "the Builder's same-day backtests (core.sources) and any study of the set",
            },
            {
                "file": fullset.near_store(sym),
                "refreshed": True,
                "holds": f"{sym} expiries 1-{fullset.NEAR_DAYS} days out, each session open to close "
                f"at one minute, from {fullset.START}",
                "built_by": "packages/backtest/scripts/fetch_full_set.py (its CHAIN, research queue)",
                "used_by": "any study of the set (next-day and weekly structures)",
            },
            {
                "file": fullset.mid_store(sym),
                "refreshed": True,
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
    # The full set's long part: one store per underlying whose spec names it.
    *(
        {
            "file": fullset.long_store(sym),
            "refreshed": True,
            "holds": f"{sym} standard monthlies {fullset.LONG_DAYS[0]}-{fullset.LONG_DAYS[1]} days out, "
            f"every strike, each session at five minutes, from {fullset.START}",
            "built_by": "packages/backtest/scripts/fetch_full_set.py (its CHAIN, research queue)",
            "used_by": "any study of the set holding a far wing (long-dated flies, ratio spreads)",
        }
        for sym in fullset.LONG_SYMBOLS
    ),
    # The full set's additions (`fullsetadd`): every underlying added on this machine shares these,
    # each row keyed by its symbol, so adding one declares no new file.
    {
        "file": fullset.ADDED_ZERO,
        "refreshed": True,
        "holds": "same-day expiries of each underlying added to the full set, from the session it was "
        "added from: quotes, spot, GEX profiles, closes, 40 strikes each side, at 60 s",
        "built_by": "packages/backtest/scripts/fetch_full_set.py (its ADD_CHAIN, research queue)",
        "used_by": "the Builder's backtests of an added underlying (core.sources)",
    },
    {
        "file": fullset.ADDED_NEAR,
        "refreshed": True,
        "holds": f"expiries 1-{fullset.NEAR_DAYS} days out of each added underlying, open to close "
        "at one minute",
        "built_by": "packages/backtest/scripts/fetch_full_set.py (its ADD_CHAIN, research queue)",
        "used_by": "the Builder's multi-day backtests of an added underlying",
    },
    {
        "file": fullset.ADDED_MID,
        "refreshed": True,
        "holds": f"monthlies {fullset.MID_DAYS[0]}-{fullset.MID_DAYS[1]} days out and weeklies to "
        f"{fullset.MID_WEEKLY_DAYS} of each added underlying, at five minutes",
        "built_by": "packages/backtest/scripts/fetch_full_set.py (its ADD_CHAIN, research queue)",
        "used_by": "the Builder's multi-day backtests of an added underlying",
    },
]

#: The stores a new study reads, kept current: the nightly store and everything the full set writes.
REFRESHED = frozenset(e["file"] for e in STORES if e.get("refreshed"))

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


#: A same-day store's days with no same-day expiry (no status: each row is a day the vendor answered).
UNLISTED = "vendor_unlisted_days"
#: Part of each cached shape's key: a shape counted by an older `_shape` is counted again. 2 added a
#: ledger symbol's sessions per year.
SHAPE_VERSION = 2


def _symbol_spans(
    conn: sqlite3.Connection, table: str, day: str = "session", complete: bool = True
) -> dict[str, dict[str, Any]]:
    """{symbol: {"first", "last", "sessions", "years"}} over a request ledger's complete rows (every
    row of one without a status, `complete=False`); `years` is the sessions in each calendar year, so a
    store thin in its early years is not read as thin in a recent window. Counts only."""
    where, args = ("WHERE status = ? ", (COMPLETE,)) if complete else ("", ())
    rows = conn.execute(
        f'SELECT symbol, SUBSTR("{day}", 1, 4), MIN("{day}"), MAX("{day}"), COUNT(DISTINCT "{day}") '
        f'FROM "{table}" {where}GROUP BY symbol, SUBSTR("{day}", 1, 4)',
        args,
    ).fetchall()
    out: dict[str, dict[str, Any]] = {}
    for sym, year, lo, hi, n in rows:
        if sym is None or lo is None:
            continue
        span = out.setdefault(
            str(sym), {"first": str(lo)[:10], "last": str(hi)[:10], "sessions": 0, "years": {}}
        )
        span["first"], span["last"] = min(span["first"], str(lo)[:10]), max(span["last"], str(hi)[:10])
        span["sessions"] += int(n)
        span["years"][str(year)] = int(n)
    return out


def _count_moved(tables: dict[str, Any], months) -> None:
    """Add the months a store keeps as Parquet to its quotes' rows and span. Without them the store would
    read as holding its newest months only, and a backtest over its history be refused as not covered."""
    quotes = tables.get("intraday_chain_quotes")
    days = [d for m in months for d in m.held]
    if quotes is None or not days:
        return
    span = [*(quotes["span"] or ()), min(days), max(days)]
    quotes["rows"] += sum(m.rows for m in months)
    quotes["span"] = [min(span), max(span)]


def _shape(path: Path) -> dict[str, Any]:
    """Tables with rows and the span of their first date-like column, and for a request ledger each
    symbol's span (`symbols`). Counts only."""
    out: dict[str, Any] = {"tables": {}}
    conn = connect_ro(path, row_factory=None)
    try:
        for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"):
            cols = [r[1] for r in conn.execute(f'PRAGMA table_info("{t}")')]
            if t == MONTHS:
                continue  # counted with the quotes below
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
            elif n and t == UNLISTED and {"symbol", "trade_date"} <= set(cols):
                out["tables"][t]["symbols"] = _symbol_spans(conn, t, "trade_date", complete=False)
        _count_moved(out["tables"], moved_months(conn).values())
    except sqlite3.Error as exc:
        out["error"] = str(exc)
    finally:
        conn.close()
    return out


def _bytes(p: Path) -> int:
    """A store's size on disk, its moved months included."""
    return p.stat().st_size + sum(f.stat().st_size for f in months_dir(p).glob("*.parquet"))


def _cached_shape(p: Path, cache: dict, recount: bool, on_miss=None) -> dict[str, Any]:
    """`_shape`, kept while the file's size and mtime are unchanged. A changed file is counted again
    only with `recount`; without it, the last count comes back marked `pending` (no tables when
    there was none). `on_miss` runs after a recount, so a caller can persist the cache store by store."""
    st = p.stat()
    key = f"{SHAPE_VERSION}:{st.st_size}:{int(st.st_mtime)}"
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
            # Written whole then swapped in, so a read never sees half a file.
            write_text_atomic(cache_file, json.dumps({k: v for k, v in cache.items() if k in on_disk}))
        except OSError:
            pass

    rows = []
    for e in STORES:
        p = on_disk.get(e["file"])
        row = {**e, "present": p is not None, "script": script_of(e)}
        if p is None and e["file"] in UNTIL_ADDED and nothing_added:
            row["empty"] = True
        if p is not None:
            row["bytes"] = _bytes(p)
            row.update(_cached_shape(p, cache, recount, save))
        rows.append(row)
    undeclared = [
        {"file": name, "bytes": _bytes(p), **_cached_shape(p, cache, recount, save)}
        for name, p in on_disk.items()
        if name not in declared
    ]
    if recount:
        save()
    return {"dir": str(d), "stores": rows, "undeclared": undeclared, "recounted": recounted}


# --- freshness (#1769) ---------------------------------------------------------------------------------

#: The tables that say which sessions a store has been answered for, per symbol.
ANSWERED = ("vendor_sessions", UNLISTED, "intraday_chain_requests", "eod_chain_days", "oi_days", "stock_days")
#: Sessions behind the latest closed one that are still fresh: the full set's refresh plans through
#: the day before the night it runs (`fetch_full_set.last_session`), never a session the vendor may not
#: have published, so a store it keeps is one session behind until the next night.
FRESH_BEHIND = 1


def latest_closed(now: datetime) -> str:
    """The latest session whose close has passed at `now` (ET), by the day's own close."""
    now = now.astimezone(ET)
    d = now.date()
    if cal.is_trading_day(d) and now.strftime("%H:%M") >= cal.session_close_hhmm(d):
        return d.isoformat()
    return cal.previous_trading_day(d).isoformat()


def _behind(last: str, through: str) -> int:
    """Sessions after `last` up to and including `through`."""
    return cal.trading_days_between(date.fromisoformat(last), date.fromisoformat(through))


#: The symbol each store of one underlying is judged on, as its ledger spells it: the same-day stores by
#: the underlying, the intraday ones by its vendor root (SPX's are SPXW).
OWN: dict[str, tuple[str, ...]] = {
    "SPX-60s.db": ("SPX",),
    **{fullset.zero_store(s): (s,) for s in fullset.SYMBOLS},
    **{
        f(s): (fullset.SPEC[s]["root"],)
        for s in fullset.SYMBOLS
        for f in (fullset.near_store, fullset.mid_store)
    },
    **{fullset.long_store(s): (fullset.SPEC[s]["long_root"],) for s in fullset.LONG_SYMBOLS},
    "stock_minutes.db": fullset.STOCK_SYMBOLS,
}


def watched(file: str, additions: dict) -> tuple[str, ...]:
    """The symbols a refreshed store is judged on, as its ledger spells them: its own underlying's, or
    for a shared store the full set's and the additions'. A symbol no longer fetched never counts."""
    added = tuple(sorted(additions))
    if file == "eod_chains.db":
        return tuple(r for s in (*fullset.SYMBOLS, *added) for r in fullset.spec_for(s)["eod"])
    if file == "open_interest.db":
        return tuple(fullset.spec_for(s)["root"] for s in (*fullset.SYMBOLS, *added))
    if file == fullset.ADDED_ZERO:
        return added
    if file in UNTIL_ADDED:
        return tuple(fullset.spec_for(s)["root"] for s in added)
    return OWN.get(file, ())


def _answered(row: dict) -> dict[str, str]:
    """Each symbol's last answered session, from the store's ledger tables."""
    out: dict[str, str] = {}
    for t in ANSWERED:
        for sym, span in ((row.get("tables") or {}).get(t, {}).get("symbols") or {}).items():
            out[sym] = max(out.get(sym, ""), span["last"])
    return out


def _judge(row: dict, through: str, additions: dict) -> dict:
    judged: dict[str, Any] = {
        "file": row["file"],
        "state": "unknown",
        "last": None,
        "behind": None,
        "symbols": {},
    }
    if not row.get("present") or row.get("error"):
        return judged
    tables = row.get("tables") or {}
    if any(tables.get(t, {}).get("rows") and "symbols" not in tables[t] for t in ANSWERED):
        return judged  # counted before this table was read per symbol: recounted when the file changes
    answered = _answered(row)
    for sym in watched(row["file"], additions):
        last = answered.get(sym)
        judged["symbols"][sym] = {"last": last, "behind": _behind(last, through) if last else None}
    symbols = judged["symbols"].values()
    if not symbols or any(v["last"] is None for v in symbols):
        return judged
    judged["last"] = min(v["last"] for v in symbols)
    judged["behind"] = max(v["behind"] for v in symbols)
    if judged["behind"] <= FRESH_BEHIND:
        judged["state"] = "fresh"
    elif not row.get("pending"):  # a count overtaken by a write says only how far it had got
        judged["state"] = "behind"
    return judged


def freshness(rows: list[dict], *, through: str, additions: dict) -> list[dict]:
    """Each refreshed store of an inventory's `rows`: its `state` (fresh, behind or unknown), the last
    session every symbol it is judged on has been answered through (`last`), how many sessions that
    is behind `through` (`behind`), and the same per symbol. An additions store while nothing is
    added is left out; so is every store not refreshed."""
    return [_judge(r, through, additions) for r in rows if r.get("refreshed") and not r.get("empty")]


#: A store tag a new study may read (`store.tagged`): the full set's own.
REFRESHED_TAGS = ("full", "added")


def _tags(source: str) -> list[str]:
    """Each store tag the source passes: the last argument (or `tag=`) of a `tagged(...)` call and a
    `"store_tag"` key's value, `not a literal` where the code computes it. Unparsable source is read
    as text by the caller's file check alone."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    out = []
    for n in ast.walk(tree):
        value = None
        if (
            isinstance(n, ast.Call)
            and (getattr(n.func, "attr", None) or getattr(n.func, "id", None)) == "tagged"
        ):
            kw = next((k.value for k in n.keywords if k.arg == "tag"), None)
            value = kw if kw is not None else (n.args[-1] if len(n.args) > 1 else None)
        elif isinstance(n, ast.Dict):
            value = next(
                (v for k, v in zip(n.keys, n.values, strict=True)
                 if isinstance(k, ast.Constant) and k.value == "store_tag"),
                None,
            )  # fmt: skip
        if value is None:
            continue
        out.append(
            value.value
            if isinstance(value, ast.Constant) and isinstance(value.value, str)
            else "not a literal"
        )
    return out


def unrefreshed_reads(source: str) -> list[str]:
    """The stores a script's source names that nothing keeps current: a declared store's file that is
    not refreshed, or a store tag other than the full set's. Empty for a script a new study may be."""
    files = [e["file"] for e in STORES if not e.get("refreshed") and e["file"] in source]
    tags = [f"store tag {t}" for t in dict.fromkeys(_tags(source)) if t not in REFRESHED_TAGS]
    return files + tags
