"""Tastytrade CLI tool for MEICAgent. All commands print JSON to stdout.

Usage:
  python src/tt.py get_connection_status
  python src/tt.py get_account_info [--account_number X]
  python src/tt.py get_positions [--account_number X]
  python src/tt.py list_accounts
  python src/tt.py get_market_overview --symbols XSP [XSP ...]
  python src/tt.py get_quote --symbol XSP
  python src/tt.py get_official_close --symbol SPX   # today's official closing print, read-only
  python src/tt.py get_option_chain --symbol XSP [--expiration YYYY-MM-DD]
      [--include_greeks] [--include_quotes] [--strike_count N] [--around_price F]
  python src/tt.py get_strategies --symbol XSP [--target_dte N] [--wing_width N]
      [--short_delta F] [--around_price F]
  python src/tt.py get_working_orders [--account_number X]
  python src/tt.py execute_trade --order '<JSON>' [--account_number X] [--live | --deploy_limit_pct P]
  python src/tt.py adjust_order --order_id N --order '<JSON>' [--account_number X] [--live]
  python src/tt.py close_position --order_id N [--account_number X]
  python src/tt.py stream_status
  python src/tt.py stream_subscribe --symbols XSP .XSP260630C745 ...
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sqlite3
import sys
import time
import uuid
from datetime import UTC, date, datetime
from typing import Any

# Allow running as `python src/tt.py` from any working directory.
sys.path.insert(0, os.path.dirname(__file__))

from cherrypick.core import broker as _broker
from cherrypick.core import calendar as _cal
from cherrypick.core import dxfeed as _dx
from cherrypick.core import execution as _execution
from cherrypick.core import home as _home
from cherrypick.core import killcriteria as _kill
from cherrypick.core import live as _live
from cherrypick.core.broker import cli as _broker_cli

# One ET for the suite — see cherrypick.core.clock.
from cherrypick.core.clock import ET as _ET
from cherrypick.core.dxfeed import num as _dxfeed_num
from cherrypick.core.redact import mask_account, redact_accounts

from cherrypick.meic import credentials as _creds
from cherrypick.meic import gex_math
from cherrypick.meic import paths as _paths
from cherrypick.meic.live_orders import order_symbol as _order_symbol
from cherrypick.meic.session import get_session

# ---------------------------------------------------------------------------
# Logging — each invocation is a short-lived subprocess whose only normal
# output channel is the JSON printed to stdout, so a degraded call would
# otherwise be invisible across iterations. Append warnings to a file so
# degraded-mode calls are auditable.
# ---------------------------------------------------------------------------
_LOG_FILE = _paths.log_path("tt.log")
_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
logger = logging.getLogger(__name__)
if not logger.handlers:
    logger.setLevel(logging.WARNING)
    # Rotate so the log can't grow without bound (10 MB x 5 backups).
    from logging.handlers import RotatingFileHandler

    _fh = RotatingFileHandler(_LOG_FILE, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8")
    _fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(_fh)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


def _load_config() -> dict:
    path = _paths.config_path()  # home-first (~/.cherrypick/config/meic.json), in-repo fallback
    if path.exists():
        with open(path) as f:
            return json.load(f)
    return {}


def _live_trading_enabled() -> bool:
    """Live is armed by the config key and nothing else (2026-09-17). Until then an absent key fell
    back to an ENABLE_LIVE_TRADING environment variable -- a live-arming path outside the guarded
    config surface (orchestrator `configedit.GUARDED`, which refuses to write this key in either
    direction) and outside any attestation. An absent key is off."""
    return bool(_load_config().get("enable_live_trading", False))


# ---------------------------------------------------------------------------
# Stream cache helpers
# ---------------------------------------------------------------------------

_CACHE_DB = _paths.stream_cache_path()
_CACHE_MAX_AGE = 10.0  # seconds; older data falls back to live DXLink call
# Greeks update far less often than Quotes/Trades on the DXLink feed (server recalculates
# on a slower cadence, not tick-by-tick) — a 10s window means every strike is "stale" by
# the time a request arrives, forcing a crude non-delta fallback for strike selection.
_GREEKS_CACHE_MAX_AGE = 2700.0  # DXLink pushes Greeks in batches roughly every ~20-35+ min for this
# feed, not continuously — measured empirically. 45 min sits just above that observed cadence:
# tighter than a full hour for fresher rescans, while still comfortably covering a normal batch
# gap. Strike selection tolerates this because the actual delta is re-verified as a separate hard
# stop right before entry; this filter mainly guards against stale prior-session rows.


def _cache_conn() -> sqlite3.Connection | None:
    if not _CACHE_DB.exists():
        return None
    try:
        conn = sqlite3.connect(str(_CACHE_DB), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn
    except Exception:
        return None


def _cache_get_trade(symbol: str) -> float | None:
    """Return cached last trade price if fresh, else None."""
    conn = _cache_conn()
    if conn is None:
        return None
    try:
        row = conn.execute(
            "SELECT last, updated_at FROM stream_trades WHERE symbol = ?", (symbol,)
        ).fetchone()
        if row and row["last"] is not None and (time.time() - row["updated_at"]) < _CACHE_MAX_AGE:
            return float(row["last"])
    except Exception:
        pass
    finally:
        conn.close()
    return None


def _cache_get_quotes(symbols: list[str]) -> dict[str, dict]:
    """Return {symbol: {bid, ask, mid}} for symbols with fresh cache entries."""
    conn = _cache_conn()
    if conn is None:
        return {}
    out: dict[str, dict] = {}
    now = time.time()
    try:
        placeholders = ",".join(["?" for _ in symbols])
        rows = conn.execute(
            f"SELECT symbol, bid, ask, mid, updated_at FROM stream_quotes WHERE symbol IN ({placeholders})",
            symbols,
        ).fetchall()
        for row in rows:
            if (now - row["updated_at"]) < _CACHE_MAX_AGE:
                out[row["symbol"]] = {"bid": row["bid"], "ask": row["ask"], "mid": row["mid"]}
    except Exception:
        pass
    finally:
        conn.close()
    return out


_NOMINAL_WING_PRICE = 0.01  # fallback price for a long wing leg with no quote at all


def _cache_get_quotes_any_age(symbols: list[str]) -> dict[str, dict]:
    """Like _cache_get_quotes but ignores staleness — for deep-OTM long wing legs that
    trade so rarely their last quote can be minutes old even though it's still the best
    information available (a leg nobody is trading isn't repricing meaningfully anyway).
    """
    conn = _cache_conn()
    if conn is None:
        return {}
    out: dict[str, dict] = {}
    try:
        placeholders = ",".join(["?" for _ in symbols])
        rows = conn.execute(
            f"SELECT symbol, bid, ask, mid FROM stream_quotes WHERE symbol IN ({placeholders})",
            symbols,
        ).fetchall()
        for row in rows:
            out[row["symbol"]] = {"bid": row["bid"], "ask": row["ask"], "mid": row["mid"]}
    except Exception:
        pass
    finally:
        conn.close()
    return out


def _cache_get_chain(expiration: str, symbol: str | None = None) -> list | None:
    """Return cached option chain for a specific expiration date, or None if stale/missing.

    Chain structure is stable during a trading day so we use a 4-hour TTL.
    Returns a list of _CachedOption objects matching the SDK Option interface.
    `symbol` filters to one underlying — XSP and SPX share the same 0DTE
    expiration date, so an expiration-only lookup would mix both chains.
    """
    conn = _cache_conn()
    if conn is None:
        return None
    try:
        if symbol:
            rows = conn.execute(
                "SELECT data_json, updated_at FROM stream_chain WHERE expiration = ? AND underlying_symbol = ?",
                (expiration, symbol.upper()),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT data_json, updated_at FROM stream_chain WHERE expiration = ?",
                (expiration,),
            ).fetchall()
        if not rows:
            return None
        age = time.time() - min(r["updated_at"] for r in rows)
        if age > 4 * 3600:  # 4-hour TTL
            return None
        return [_CachedOption(json.loads(r["data_json"])) for r in rows]
    except Exception:
        return None
    finally:
        conn.close()


class _CachedOption:
    """Lightweight wrapper around a cached option JSON dict.

    Provides attribute access matching the tastytrade SDK Option model so
    downstream code (strike selection, serialization, greeks merging) works
    identically whether the option came from REST or the cache.
    """

    __slots__ = ("_data",)

    def __init__(self, data: dict) -> None:
        object.__setattr__(self, "_data", data)

    def __getattr__(self, name: str):
        try:
            return object.__getattribute__(self, "_data")[name]
        except KeyError:
            raise AttributeError(name) from None

    def model_dump(self, mode: str = "json") -> dict:
        return object.__getattribute__(self, "_data")


def _cache_get_volume(symbols: list[str]) -> dict[str, int]:
    """Return {symbol: day volume} for symbols present in stream_trades (no age filter -- volume is a
    running day total). Feeds the vol-GEX ("flow") series: OI updates overnight, so on a 0DTE chain
    the OI series misses intraday-opened positioning; per-option volume is the flow proxy."""
    conn = _cache_conn()
    if conn is None:
        return {}
    out: dict[str, int] = {}
    try:
        placeholders = ",".join(["?" for _ in symbols])
        rows = conn.execute(
            f"SELECT symbol, volume FROM stream_trades WHERE symbol IN ({placeholders})",
            symbols,
        ).fetchall()
        for row in rows:
            if row["volume"] is not None:
                out[row["symbol"]] = int(row["volume"])
    except sqlite3.Error:
        return {}
    return out


def _cache_get_oi(symbols: list[str]) -> dict[str, int]:
    """Return {symbol: open_interest} for symbols present in stream_oi (no age filter — OI is daily)."""
    conn = _cache_conn()
    if conn is None:
        return {}
    out: dict[str, int] = {}
    try:
        placeholders = ",".join(["?" for _ in symbols])
        rows = conn.execute(
            f"SELECT symbol, open_interest FROM stream_oi WHERE symbol IN ({placeholders})",
            symbols,
        ).fetchall()
        for row in rows:
            if row["open_interest"] is not None:
                out[row["symbol"]] = int(row["open_interest"])
    except Exception:
        pass
    finally:
        conn.close()
    return out


def _cache_get_greeks(symbols: list[str]) -> dict[str, dict]:
    """Return {symbol: {delta, gamma, theta, iv}} for symbols with fresh cache entries."""
    conn = _cache_conn()
    if conn is None:
        return {}
    out: dict[str, dict] = {}
    now = time.time()
    try:
        placeholders = ",".join(["?" for _ in symbols])
        rows = conn.execute(
            f"SELECT symbol, delta, gamma, theta, vega, rho, iv, price, updated_at "
            f"FROM stream_greeks WHERE symbol IN ({placeholders})",
            symbols,
        ).fetchall()
        for row in rows:
            if (now - row["updated_at"]) < _GREEKS_CACHE_MAX_AGE:
                out[row["symbol"]] = {
                    "delta": row["delta"],
                    "gamma": row["gamma"],
                    "theta": row["theta"],
                    "vega": row["vega"],
                    "rho": row["rho"],
                    "iv": row["iv"],
                    "price": row["price"],
                }
    except Exception:
        pass
    finally:
        conn.close()
    return out


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


# The verbs whose output carries FULL account numbers on purpose: the orchestrator's designation
# flow (`list_accounts`, `get_account_info`) and its reconcile read (`get_positions`) match on them.
# Every other verb's output is masked to `****1234` (2026-10-27): an order verb's result carried the
# full number to stdout, which an agent session reads and a terminal scrollback keeps.
FULL_ACCOUNT_VERBS = frozenset({"list_accounts", "get_account_info", "get_positions"})


def _out(data: Any, *, command: str | None = None) -> None:
    text = json.dumps(data, default=str)
    print(text if command in FULL_ACCOUNT_VERBS else redact_accounts(text))


_error = _broker_cli.error_result


_serialize = _broker.serialize  # the suite's one SDK-object flattener (core.broker default)


_num = _dxfeed_num


async def _get_account(account_number: str | None = None):
    # Delegates to cherrypick.core.broker. The stored account number is passed in as the
    # default so the core stays decoupled from this module's credentials shim.
    return await _broker.resolve_account(
        get_session(),
        account_number,
        default_number=_creds.get_secret(_creds.ACCOUNT_NUMBER),
    )


async def _read_account(args):
    """The account a READ verb acts on: `--account_suffix` (a last 4, matched against the login's own
    account list, exactly one or an error) or `--account_number`, else `_get_account`'s fallback. The
    suffix exists because the orchestrator's snapshot holds only masked numbers; it never reaches an
    order verb, which resolves through `_trading_account` alone."""
    suffix = getattr(args, "account_suffix", None)
    if not suffix:
        return await _get_account(getattr(args, "account_number", None))
    listed = await _broker.list_accounts(get_session())
    matches = [
        a["account_number"] for a in listed if str(a.get("account_number") or "").endswith(str(suffix))
    ]
    if len(matches) != 1:
        raise RuntimeError(f"--account_suffix {suffix}: {len(matches)} accounts match on this login")
    return await _get_account(matches[0])


def _designated_account() -> str | None:
    """This module's designated live account (`cherrypick account --module meic --set <last4>`), or
    None when it is unset or the keyring cannot be read. A seam, so tests never read a real keyring."""
    return _creds.store.designated_account()


async def _trading_account(account_number: str | None = None):
    """The account an order-placing or account-mutating command acts on: the DESIGNATED one, or a
    refusal (2026-10-12).

    `_get_account` resolves through `core.broker.resolve_account`, whose last resort is the first
    account on the login -- right for a read, wrong for an order: with the designation unset or the
    keyring unreadable, `execute_trade`, `adjust_order` and `close_position` would have acted on
    whichever account the broker happened to list first. They now refuse, as the live loop's adapter
    does (`core.execution.AccountNotDesignated`). An explicit `--account_number` must BE the designated
    one; otherwise typing a number would walk around the refusal. Read-only commands keep the fallback."""
    designated = _designated_account()
    if not designated:
        raise _execution.AccountNotDesignated(
            "no designated account (unset or unreadable) -- run `cherrypick account --module meic "
            "--set <last4>`; refusing rather than default to the login's first account"
        )
    if account_number and account_number.strip() != designated:
        raise _execution.AccountNotDesignated(
            f"--account_number {mask_account(account_number)} is not the designated account "
            f"{mask_account(designated)}"
        )
    return await _get_account(designated)


async def _fetch_chain(symbol: str, expiration: str | None = None) -> dict:
    """Fetch option chain, checking the stream cache before making a REST call.

    When `expiration` is provided and matches a cached expiration, the REST call
    is skipped entirely and the cached chain is returned (sub-millisecond).
    When `expiration` is None, the nearest cached expiration is tried first;
    if the cache is empty or stale the full chain is fetched via REST.
    """
    from tastytrade.instruments import get_option_chain

    if not symbol.startswith("/"):
        # Try cache first
        target_exp = expiration
        if target_exp is None:
            # Discover what expiration is cached (nearest to today) for this underlying
            conn = _cache_conn()
            if conn is not None:
                try:
                    row = conn.execute(
                        "SELECT expiration FROM stream_chain WHERE underlying_symbol = ? "
                        "ORDER BY ABS(JULIANDAY(expiration) - JULIANDAY('now')) LIMIT 1",
                        (symbol.upper(),),
                    ).fetchone()
                    if row:
                        target_exp = row["expiration"]
                finally:
                    conn.close()

        if target_exp:
            cached = _cache_get_chain(target_exp, symbol=symbol)
            if cached:
                exp_date = date.fromisoformat(target_exp)
                return {exp_date: cached}

    # Cache miss or futures symbol — fall back to REST
    session = get_session()
    if symbol.startswith("/"):
        from tastytrade.instruments import get_future_option_chain

        return await get_future_option_chain(session, symbol)
    return await get_option_chain(session, symbol)


# Thin re-exports of the shared option-chain helpers now implemented in cherrypick.core.broker.
_strike = _broker.strike_of
_nearest_expiration = _broker.nearest_expiration
_atm_window = _broker.atm_window


# On-demand DXLink collectors — thin shims over cherrypick.core.dxfeed. The broker session is
# passed in explicitly, so a missing-credentials CredentialError surfaces to the caller here instead of
# being swallowed inside the collector's broad except (the shared implementation never fetches it).
async def _collect_events(
    event_cls, symbols: list[str], timeout: float, extract=None, label: str = "events"
) -> dict:
    return await _dx.collect_events(get_session(), event_cls, symbols, timeout, extract=extract)


async def _collect_greeks(symbols: list[str], timeout: float) -> dict:
    return await _dx.collect_greeks(get_session(), symbols, timeout)


async def _collect_last_prices(symbols: list[str], timeout: float) -> dict:
    return await _dx.collect_last_prices(get_session(), symbols, timeout)


async def _collect_quotes(symbols: list[str], timeout: float) -> dict:
    return await _dx.collect_quotes(get_session(), symbols, timeout)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


async def cmd_get_connection_status(_args) -> dict:
    return await _broker_cli.connection_check(
        lambda: get_session(),
        credentials_present=_creds.secrets_present(),
        live_trading_enabled=_live_trading_enabled(),
        hint="Run `python src/tt.py secrets_set` to store credentials.",
    )


async def cmd_get_account_info(args) -> dict:
    return await _broker_cli.account_info(
        lambda n: _get_account(n), lambda: get_session(), getattr(args, "account_number", None), _serialize
    )


async def cmd_get_positions(args) -> dict:
    try:
        account = await _get_account(getattr(args, "account_number", None))
        session = get_session()
        positions = await account.get_positions(session)
        return {
            "ok": True,
            "account_number": account.account_number,
            "positions": _serialize(positions),
        }
    except Exception as exc:
        return _error(exc)


TRANSACTION_FIELDS = (
    "id",
    "order_id",
    "executed_at",
    "transaction_type",
    "transaction_sub_type",
    "action",
    "symbol",
    "underlying_symbol",
    "instrument_type",
    "quantity",
    "price",
    "value",
    "net_value",
    "commission",
    "clearing_fees",
    "regulatory_fees",
    "proprietary_index_option_fees",
)


async def cmd_get_transactions(args) -> dict:
    """Trade history per underlying since a date -- GET only (`core.broker.transaction_history`).

    The read the position evaluation needs to see an order chain: the orders that opened, rolled and
    adjusted a position, which the positions endpoint flattens into one average open price per leg.
    `--account_wide` reads the whole account in one list instead (`"account"`), closed names
    included: the premium pace counts what was collected and kept on trades no longer held.
    Rows carry only the fields that read uses; no account number is returned.
    """
    try:
        if not args.account_wide and not args.underlyings:
            return {"ok": False, "error": "get_transactions needs --underlyings or --account_wide"}
        account = await _read_account(args)
        session = get_session()
        since = date.fromisoformat(args.since)
        if args.account_wide:
            rows = await _broker.transaction_history(
                account, session, start_date=since, end_date=date.today()
            )
            return {
                "ok": True,
                "since": args.since,
                "account": [{k: r.get(k) for k in TRANSACTION_FIELDS} for r in rows],
            }
        out: dict[str, list] = {}
        for sym in args.underlyings:
            rows = await _broker.transaction_history(
                account, session, start_date=since, end_date=date.today(), underlying_symbol=sym.upper()
            )
            out[sym.upper()] = [{k: r.get(k) for k in TRANSACTION_FIELDS} for r in rows]
        return {"ok": True, "since": args.since, "transactions": out}
    except Exception as exc:
        return _error(exc)


async def cmd_list_accounts(_args) -> dict:
    return await _broker_cli.account_list(lambda: get_session())


async def cmd_get_market_overview(args) -> dict:
    try:
        from tastytrade.metrics import get_market_metrics

        session = get_session()
        upper = [s.upper() for s in args.symbols]
        futures = [s for s in upper if s.startswith("/")]
        if futures:
            return {
                "ok": False,
                "error": f"get_market_overview does not support futures: {', '.join(futures)}",
            }
        timeout = getattr(args, "quotes_timeout", 4.0)
        metrics, trades = await asyncio.gather(
            get_market_metrics(session, upper),
            _collect_last_prices(upper, timeout),
        )
        serialized = _serialize(metrics)
        for entry in serialized:
            if not isinstance(entry, dict):
                continue
            sym = entry.get("symbol", "")
            last = trades.get(sym)
            if last is not None:
                entry["last"] = last
        return {"ok": True, "metrics": serialized}
    except Exception as exc:
        return _error(exc)


async def cmd_get_vix1d(args) -> dict:
    """Live VIX1D (CBOE S&P 500 1-Day Volatility Index) via a one-off DXLink
    Trade subscription -- not part of the streamer daemon's persistent
    subscription window (it's a regime-gate input, not a traded/managed
    symbol), so this always goes through this project's own live fetch
    rather than the streamer HTTP cache-only path. Verified live 2026-07-06:
    VIX1D streams real Trade events (confirmed price ~8.73 that day) even
    though it has no live Quote/bid-ask (expected -- it's a calculated index
    with no order book, only a Trade tick).

    Intended as a more precise intraday-regime signal for 0DTE-specific
    decisions than the standard 30-day VIX (which measures a much longer
    volatility window than a same-day option actually spans) -- not yet
    wired into any entry gate; docs/agent-loop.md's regime detection still uses
    standard VIX only. See docs/agent-loop.md for how this might be incorporated.
    """
    try:
        timeout = getattr(args, "timeout", 6.0)
        trades = await _collect_last_prices(["VIX1D"], timeout)
        last = trades.get("VIX1D")
        result: dict = {"ok": True, "symbol": "VIX1D", "last": last}
        if last is None:
            result["note"] = "DXLink trade feed did not respond within the timeout."
        return result
    except Exception as exc:
        return _error(exc)


async def cmd_get_official_close(args) -> dict:
    """Today's official closing print for an index, read-only: `core.settlement.official_index_close`,
    the source flies and bwb settle on (tastytrade's posted `close`, then Yahoo, then Barchart).

    `official` says whether `source` is one of `core.settlement.OFFICIAL_SOURCES`; a provisional
    intraday tick comes back `official: false` and the caller must not settle on it. Distinct from
    `get_market_overview`, whose metrics carry no close after hours (2026-10-13). A session that
    cannot be opened still tries the public sources: no credential is needed to read a close."""
    from cherrypick.core import settlement as _settlement

    symbol = args.symbol.strip().upper()
    try:
        session = get_session()
    except Exception:  # noqa: BLE001 -- the public sources still answer without one
        session = None
    try:
        price, source = await _settlement.official_index_close(session, symbol)
    except Exception as exc:
        return _error(exc)
    return {
        "ok": True,
        "symbol": symbol,
        "price": price,
        "source": source,
        "official": price is not None and _settlement.is_official_source(source),
    }


async def cmd_get_quote(args) -> dict:
    try:
        sym = args.symbol.strip().upper()
        timeout = getattr(args, "timeout", 6.0)

        # Fast path: stream cache (sub-millisecond)
        cached = _cache_get_trade(sym)
        if cached is not None:
            return {"ok": True, "symbol": sym, "last": cached, "source": "stream_cache"}

        session = get_session()
        active_contract = None
        streamer_symbol = sym

        if sym.startswith("/"):
            from tastytrade.instruments import Future, get_future_option_chain

            chain = await get_future_option_chain(session, sym)
            if not chain:
                return {"ok": False, "error": f"No futures option chain for {sym}."}
            first_opts = next(iter(chain.values()), [])
            active_contract = getattr(first_opts[0], "underlying_symbol", None) if first_opts else None
            if not active_contract:
                return {"ok": False, "error": f"Cannot determine active contract for {sym}."}
            future = await Future.get(session, active_contract)
            streamer_symbol = future.streamer_symbol

        trades = await _collect_last_prices([streamer_symbol], timeout)
        last = trades.get(streamer_symbol)
        result: dict = {"ok": True, "symbol": sym, "last": last}
        if active_contract:
            result["active_contract"] = active_contract
            result["streamer_symbol"] = streamer_symbol
        if last is None:
            result["note"] = "DXLink trade feed did not respond within the timeout."
        return result
    except Exception as exc:
        return _error(exc)


async def cmd_get_option_chain(args) -> dict:
    try:
        expiration_filter = getattr(args, "expiration", None)
        chain = await _fetch_chain(args.symbol.upper(), expiration=expiration_filter)
        if not chain:
            return {"ok": False, "error": f"No option chain for {args.symbol}."}

        expirations = sorted(chain.keys())
        include_greeks = getattr(args, "include_greeks", False)
        include_quotes = getattr(args, "include_quotes", False)
        strike_count = getattr(args, "strike_count", 15)
        around_price = getattr(args, "around_price", None)
        greeks_timeout = getattr(args, "greeks_timeout", 6.0)
        quotes_timeout = getattr(args, "quotes_timeout", 6.0)

        if expiration_filter:
            want = date.fromisoformat(expiration_filter)
            if want not in chain:
                return {
                    "ok": False,
                    "error": f"No {expiration_filter} expiration for {args.symbol}.",
                    "available_expirations": [str(e) for e in expirations],
                }
            selected = [want]
        elif include_greeks or include_quotes:
            selected = [_nearest_expiration(expirations)]
        else:
            selected = expirations

        options_by_exp = {exp: list(chain[exp]) for exp in selected}
        if strike_count is not None:
            options_by_exp = {
                exp: _atm_window(opts, strike_count, around_price) for exp, opts in options_by_exp.items()
            }

        serialized = {str(exp): [_serialize(o) for o in opts] for exp, opts in options_by_exp.items()}

        result: dict = {"ok": True, "symbol": args.symbol.upper(), "chain": serialized}

        streamer_symbols = [
            o.streamer_symbol
            for opts in options_by_exp.values()
            for o in opts
            if getattr(o, "streamer_symbol", None)
        ]

        # Prefer stream cache; fall back to live DXLink for missing symbols
        cached_quotes = _cache_get_quotes(streamer_symbols) if include_quotes else {}
        cached_greeks = _cache_get_greeks(streamer_symbols) if include_greeks else {}

        missing_quote_syms = [s for s in streamer_symbols if s not in cached_quotes] if include_quotes else []
        missing_greek_syms = [s for s in streamer_symbols if s not in cached_greeks] if include_greeks else []

        greeks: dict = dict(cached_greeks)
        quotes: dict = dict(cached_quotes)

        if missing_quote_syms and missing_greek_syms:
            live_q, live_g = await asyncio.gather(
                _collect_quotes(missing_quote_syms, quotes_timeout),
                _collect_greeks(missing_greek_syms, greeks_timeout),
            )
            quotes.update(live_q)
            greeks.update(live_g)
        elif missing_quote_syms:
            quotes.update(await _collect_quotes(missing_quote_syms, quotes_timeout))
        elif missing_greek_syms:
            greeks.update(await _collect_greeks(missing_greek_syms, greeks_timeout))

        if include_greeks:
            received = 0
            for entries in serialized.values():
                for entry in entries:
                    g = greeks.get(entry.get("streamer_symbol"))
                    if g is not None:
                        # g is a dict (from cache) or a Greeks event object (from live DXLink)
                        if isinstance(g, dict):
                            entry["delta"] = _num(g.get("delta"))
                            entry["gamma"] = _num(g.get("gamma"))
                            entry["theta"] = _num(g.get("theta"))
                            entry["iv"] = _num(g.get("iv"))
                        else:
                            entry["delta"] = _num(g.delta)
                            entry["gamma"] = _num(g.gamma)
                            entry["theta"] = _num(g.theta)
                            entry["iv"] = _num(g.volatility)
                        received += 1
            result["greeks_included"] = True
            result["greeks_complete"] = received == len(streamer_symbols)
            result["greeks_received"] = received

        if include_quotes:
            received = 0
            for entries in serialized.values():
                for entry in entries:
                    q = quotes.get(entry.get("streamer_symbol"))
                    if q is not None:
                        # q is a dict (from cache) or a Quote event object (from live DXLink)
                        if isinstance(q, dict):
                            bid = _num(q.get("bid"))
                            ask = _num(q.get("ask"))
                        else:
                            bid = _num(q.bid_price)
                            ask = _num(q.ask_price)
                        entry["bid"] = bid
                        entry["ask"] = ask
                        entry["mid"] = (
                            round((bid + ask) / 2, 4) if bid is not None and ask is not None else None
                        )
                        received += 1
            result["quotes_included"] = True
            result["quotes_complete"] = received == len(streamer_symbols)
            result["quotes_received"] = received

        return result
    except Exception as exc:
        return _error(exc)


async def cmd_get_strategies(args) -> dict:
    try:
        symbol = args.symbol.upper()
        target_dte = getattr(args, "target_dte", 0)
        wing_width = getattr(args, "wing_width", 5)
        short_delta = getattr(args, "short_delta", 0.15)
        around_price = getattr(args, "around_price", None)
        greeks_timeout = getattr(args, "greeks_timeout", 6.0)
        quotes_timeout = getattr(args, "quotes_timeout", 6.0)

        # For 0DTE (target_dte=0) hint the cache with today's date so REST is skipped
        exp_hint = date.today().isoformat() if target_dte == 0 else None
        chain = await _fetch_chain(symbol, expiration=exp_hint)
        if not chain:
            return {"ok": False, "error": f"No option chain for {symbol}."}

        expirations = sorted(chain.keys())
        expiration = _nearest_expiration(expirations, target_dte)
        options = _still_trading(list(chain[expiration]))

        calls = sorted((o for o in options if _is_call(o)), key=lambda o: float(o.strike_price))
        puts = sorted((o for o in options if _is_put(o)), key=lambda o: float(o.strike_price))
        if not calls or not puts:
            return {"ok": False, "error": f"Incomplete chain for {symbol} {expiration}."}

        window = _atm_window(options, strike_count=40, around_price=around_price)
        window_symbols = [sym for o in window if (sym := getattr(o, "streamer_symbol", None))]

        # Prefer stream cache for greeks; live DXLink for missing symbols
        cached_g = _cache_get_greeks(window_symbols)
        missing_g = [s for s in window_symbols if s not in cached_g]
        live_g = await _collect_greeks(missing_g, greeks_timeout) if missing_g else {}
        # Normalize live Greeks events to dicts matching cache format
        greeks = {
            **{
                s: {
                    "delta": _num(v.delta),
                    "gamma": _num(v.gamma),
                    "theta": _num(v.theta),
                    "iv": _num(v.volatility),
                }
                for s, v in live_g.items()
            },
            **cached_g,
        }

        short_call, long_call = _select_call_spread(calls, wing_width, short_delta, greeks)
        short_put, long_put = _select_put_spread(puts, wing_width, short_delta, greeks)
        greeks_used = bool(greeks)

        estimated_pop = round(max(0.0, 1.0 - 2.0 * short_delta), 3)

        legs = [short_put, long_put, short_call, long_call]
        streamer_symbols = [getattr(leg, "streamer_symbol", None) for leg in legs]

        # Prefer stream cache for quotes
        cached_q = _cache_get_quotes([s for s in streamer_symbols if s])
        missing_q = [s for s in streamer_symbols if s and s not in cached_q]
        live_q = await _collect_quotes(missing_q, quotes_timeout) if missing_q else {}
        # Normalize live Quote events to dicts
        quotes = {
            **{
                s: {
                    "bid": _num(v.bid_price),
                    "ask": _num(v.ask_price),
                    "mid": round((_num(v.bid_price) + _num(v.ask_price)) / 2, 4)
                    if _num(v.bid_price) is not None and _num(v.ask_price) is not None
                    else None,
                }
                for s, v in live_q.items()
            },
            **cached_q,
        }

        def _mid(leg):
            sym = getattr(leg, "streamer_symbol", None)
            q = quotes.get(sym) if sym else None
            if q is None:
                return None
            if isinstance(q, dict):
                bid, ask = _num(q.get("bid")), _num(q.get("ask"))
            else:
                bid, ask = _num(q.bid_price), _num(q.ask_price)
            return round((bid + ask) / 2, 4) if bid is not None and ask is not None else None

        short_put_mid = _mid(short_put)
        long_put_mid = _mid(long_put)
        short_call_mid = _mid(short_call)
        long_call_mid = _mid(long_call)

        # Long wing legs (bought for protection, not sold for credit) trade so rarely
        # that a fresh quote often never arrives — their last-known price (even minutes
        # stale) or a nominal $0.01 is a fine stand-in, since a contract nobody trades
        # isn't repricing meaningfully anyway. Short legs keep the strict fresh-quote
        # requirement below since real fill/premium accuracy matters there.
        long_wing_fallback_used = False
        if long_put_mid is None or long_call_mid is None:
            stale_syms = [
                s
                for leg, mid in ((long_put, long_put_mid), (long_call, long_call_mid))
                if mid is None and (s := getattr(leg, "streamer_symbol", None))
            ]
            stale_q = _cache_get_quotes_any_age(stale_syms) if stale_syms else {}
            if long_put_mid is None:
                sym = getattr(long_put, "streamer_symbol", None)
                q = stale_q.get(sym) if sym else None
                bid, ask = (_num(q.get("bid")), _num(q.get("ask"))) if q else (None, None)
                long_put_mid = (
                    round((bid + ask) / 2, 4) if bid is not None and ask is not None else _NOMINAL_WING_PRICE
                )
                long_wing_fallback_used = True
            if long_call_mid is None:
                sym = getattr(long_call, "streamer_symbol", None)
                q = stale_q.get(sym) if sym else None
                bid, ask = (_num(q.get("bid")), _num(q.get("ask"))) if q else (None, None)
                long_call_mid = (
                    round((bid + ask) / 2, 4) if bid is not None and ask is not None else _NOMINAL_WING_PRICE
                )
                long_wing_fallback_used = True

        mids = [short_put_mid, long_put_mid, short_call_mid, long_call_mid]
        net_credit = None
        multiplier = float(
            getattr(short_put, "shares_per_contract", None) or getattr(short_put, "multiplier", None) or 100
        )
        if all(m is not None for m in mids):
            net_credit = round((short_put_mid + short_call_mid) - (long_put_mid + long_call_mid), 4)

        def _leg(option, mid):
            data = _serialize(option)
            base = data if isinstance(data, dict) else {"symbol": str(data)}
            return {**base, "mid": mid}

        return {
            "ok": True,
            "symbol": symbol,
            "strategy": "iron_condor",
            "expiration": str(expiration),
            "dte": (expiration - date.today()).days,
            "estimated_pop": estimated_pop,
            "net_credit": net_credit,
            "contract_multiplier": multiplier,
            "net_credit_per_contract": round(net_credit * multiplier, 2) if net_credit is not None else None,
            "quotes_complete": short_put_mid is not None and short_call_mid is not None,
            "long_wing_fallback_used": long_wing_fallback_used,
            "greeks_used_for_strike_selection": greeks_used,
            "legs": {
                "short_put": _leg(short_put, short_put_mid),
                "long_put": _leg(long_put, long_put_mid),
                "short_call": _leg(short_call, short_call_mid),
                "long_call": _leg(long_call, long_call_mid),
            },
        }
    except Exception as exc:
        return _error(exc)


def _still_trading(options: list, now: datetime | None = None) -> list:
    """The options whose series has not stopped trading. One expiry can hold two series: SPX's
    AM-settled SPXO, which stops at the prior close, beside the PM SPXW trading that day (#2124). An
    option with no stop time is kept."""
    now = now or datetime.now(UTC)
    out = []
    for o in options:
        stop = getattr(o, "stops_trading_at", None)
        if isinstance(stop, str):
            try:
                stop = datetime.fromisoformat(stop.replace("Z", "+00:00"))
            except ValueError:
                stop = None
        if isinstance(stop, datetime) and stop.tzinfo is not None and stop <= now:
            continue
        out.append(o)
    return out


def _is_call(option) -> bool:
    ot = str(getattr(option, "option_type", "")).lower()
    return "c" in ot and "p" not in ot


def _is_put(option) -> bool:
    ot = str(getattr(option, "option_type", "")).lower()
    return "p" in ot


def _closest_by_delta(options, target_delta: float, greeks: dict):
    best = None
    best_diff = float("inf")
    for o in options:
        sym = getattr(o, "streamer_symbol", None)
        g = greeks.get(sym) if sym else None
        if g is None:
            continue
        delta = _num(g.get("delta") if isinstance(g, dict) else getattr(g, "delta", None))
        if delta is None:
            continue
        diff = abs(delta - target_delta)
        if diff < best_diff:
            best_diff = diff
            best = o
    return best


def _nearest_by_strike(options, target_strike: float, exclude_idx: int | None = None):
    """Find the option whose strike is closest to target_strike (a dollar/point level,
    not an index offset). Excludes exclude_idx so the long leg can't collapse onto the
    short leg's own strike when the chain doesn't extend far enough.
    """
    best = None
    best_diff = float("inf")
    for i, o in enumerate(options):
        if i == exclude_idx:
            continue
        s = _strike(o)
        if s is None:
            continue
        diff = abs(s - target_strike)
        if diff < best_diff:
            best_diff = diff
            best = o
    return best


def _select_call_spread(calls, wing_width, short_delta, greeks):
    if greeks:
        best = _closest_by_delta(calls, short_delta, greeks)
        if best is not None:
            idx = calls.index(best)
            target = _strike(best) + wing_width
            long_call = _nearest_by_strike(calls, target, exclude_idx=idx) or calls[-1]
            return best, long_call
    idx = max(0, int(len(calls) * 0.66) - 1)
    target = _strike(calls[idx]) + wing_width
    long_call = _nearest_by_strike(calls, target, exclude_idx=idx) or calls[-1]
    return calls[idx], long_call


def _select_put_spread(puts, wing_width, short_delta, greeks):
    if greeks:
        best = _closest_by_delta(puts, -short_delta, greeks)
        if best is not None:
            idx = puts.index(best)
            target = _strike(best) - wing_width
            long_put = _nearest_by_strike(puts, target, exclude_idx=idx) or puts[0]
            return best, long_put
    idx = min(len(puts) - 1, int(len(puts) * 0.33))
    target = _strike(puts[idx]) - wing_width
    long_put = _nearest_by_strike(puts, target, exclude_idx=idx) or puts[0]
    return puts[idx], long_put


async def cmd_get_working_orders(args) -> dict:
    try:
        account = await _read_account(args)
        session = get_session()
        orders = await account.get_live_orders(session)
        return {
            "ok": True,
            "account_number": account.account_number,
            "orders": _serialize(orders),
        }
    except Exception as exc:
        return _error(exc)


# ---------------------------------------------------------------------------
# Order tools (gated behind live trading)
# ---------------------------------------------------------------------------


def _build_order(spec: dict):
    # Delegates to cherrypick.core.broker: pure order construction (dict spec -> NewOrder),
    # no submission. Handles the optional stop_trigger. cmd_execute_trade below still owns the
    # dry-run/live place_order call.
    return _broker.build_order(spec)


def _quarter_end_today() -> bool:
    """Is today (ET) the last trading day of a quarter? A seam, so the test suite's live-submit
    tests are not refused on a real quarter end (tests/conftest.py)."""
    return _cal.is_quarterly_expiry(datetime.now(_ET).date())


def _opens_position(spec: dict) -> bool:
    """Whether an order spec opens anything: any leg whose action is "... to open"
    (`core.broker.build_order`'s human action strings)."""
    return any("to open" in str(leg.get("action", "")).lower() for leg in spec.get("legs") or [])


def _halt_refusal() -> str | None:
    """Why an order that opens a position is refused under the halt flag, or None."""
    if _home.halt_flag_path().exists():
        return "halt flag present -- no new live position while the suite is halted (closes are unaffected)"
    return None


def _manual_open_refusal(config: dict, spec: dict) -> str | None:
    """Why a hand-placed live OPENING order is refused, or None (2026-10-27). The loop's entry rules,
    applied to the manual door: the suite halt flag, today's arm record (`/live-meic-start`, read
    exactly as the tick reads it) and the written kill criteria over the live ledger -- a BLOCKED
    verdict refuses, any other caps each leg at what the loop would size to. Until this date the
    only gates here were `enable_live_trading` and the quarter end, so a halted, unarmed or killed
    arm could still be opened by hand. Closing orders never reach this."""
    from cherrypick.meic import live_loop  # lazy: live_loop's imports are heavy and reach tt's helpers

    halted = _halt_refusal()
    if halted:
        return halted
    now = datetime.now(_ET)
    reason = live_loop.should_disarm(config, now.hour * 60 + now.minute, now.date().isoformat())
    if reason:
        return f"not armed for this session: {reason} (arm with /live-meic-start)"
    verdict = live_loop.kill_verdict(config, str(_paths.live_db_path()))
    if verdict["state"] == _kill.BLOCKED:
        return "kill criteria: " + "; ".join(verdict["reasons"])
    # The size the loop would enter at (`kill.sized`, applied in every state but BLOCKED: halved when
    # REDUCED, one under a hand-written limit). The manual door cannot resize an order, so it refuses
    # one wider than that.
    widest = max((int(leg.get("quantity") or 1) for leg in spec.get("legs") or []), default=1)
    allowed = _kill.sized(widest, verdict, (config.get("live") or {}).get("kill"))
    if allowed < widest:
        why = "; ".join(verdict.get("reasons") or []) or "a hand-written limit"
        return f"kill criteria allow a live meic order of {allowed} contract(s) a leg ({why})"
    return None


def _occ_legs(spec: dict) -> dict:
    """`spec` with every leg named by its OCC symbol (2026-10-12) -- the agent path's half of #231.

    The agent builds this order from `get_strategies` legs or a ledger row, and the stream cache keys
    options by DXLink streamer symbol (`.XSP261012P580`); tastytrade orders take OCC
    (`XSP   261012P00580000`). This command passed whatever it was handed. A streamer symbol is
    converted, an OCC symbol passes through, and a leg with no OCC form raises ValueError -- the same
    `live_orders.order_symbol` the live loop's builders use, so the two doors cannot disagree."""
    legs = [{**leg, "symbol": _order_symbol(leg.get("symbol"))} for leg in spec.get("legs") or []]
    return {**spec, "legs": legs} if "legs" in spec else spec


def _leg_refusal(exc: ValueError) -> dict:
    return {"ok": False, "reason": "leg_symbol_not_orderable", "error": f"{exc}; nothing was sent"}


def _deploy_limit_refusal(args) -> dict | None:
    """Why `--deploy_limit_pct` may not be used here, or None.

    The flag lets the dry-run smoke exercise the deploy governor without a config edit. On a live
    submit it could loosen the configured cap, so `--live` with it refuses before anything else."""
    pct = getattr(args, "deploy_limit_pct", None)
    if pct is None:
        return None
    if not getattr(args, "dry_run", True):
        return {
            "ok": False,
            "reason": "deploy_limit_override_live",
            "error": "--deploy_limit_pct is for a dry run only; a live submit uses the configured "
            "account_deploy_limit_pct. Nothing was sent.",
        }
    if not 0 < pct <= 100:
        return {
            "ok": False,
            "reason": "deploy_limit_out_of_range",
            "error": f"--deploy_limit_pct must be above 0 and at most 100, not {pct}; nothing was sent",
        }
    return None


async def cmd_execute_trade(args) -> dict:
    refusal = _deploy_limit_refusal(args)
    if refusal:
        return refusal
    override_pct = getattr(args, "deploy_limit_pct", None)
    if not _live_trading_enabled() and not getattr(args, "dry_run", True):
        return {
            "ok": False,
            "error": "Live trading is disabled. Set enable_live_trading=true in config.json.",
        }
    spec = json.loads(args.order)
    try:
        spec = _occ_legs(spec)
    except ValueError as exc:
        return _leg_refusal(exc)
    # The submission's own identity (2026-09-17): tastytrade does not deduplicate retries, and a
    # human re-runs this command on an error. Sent as the order's external identifier and reported
    # back; a timeout after the broker accepted is recovered below by reading today's orders for
    # it, never re-placed. (The live loop goes through core.execution.Broker, which does the same.)
    ext = str(spec.get("external_identifier") or f"meic-{uuid.uuid4().hex}")
    spec["external_identifier"] = ext
    dry_run = getattr(args, "dry_run", True) or not _live_trading_enabled()
    # No new live position on the last trading day of a quarter (2026-09-30). This is the agent
    # path's one door to the broker, and it also flattens positions, so only an OPENING order is
    # refused -- a close must always get through. The dry-run preflight still runs: it places nothing.
    if not dry_run and _opens_position(spec) and _quarter_end_today():
        return {
            "ok": False,
            "reason": _live.QUARTER_END_REASON,
            "error": "Quarter-end session: no new live entries today. Closing orders are unaffected.",
        }
    if not dry_run and _opens_position(spec):
        refusal = _manual_open_refusal(_load_config(), spec)
        if refusal:
            return {"ok": False, "reason": "manual_open_refused", "error": refusal}
    account = None
    try:
        account = await _trading_account(getattr(args, "account_number", None))
        order = _build_order(spec)
        # cherrypick.core.broker owns the preflight-then-optionally-live submission core; it
        # places a live order only when live=True, the dry-run preflight had no errors, and (when
        # configured) the account deploy-limit governor allows it. account_deploy_limit_pct defaults
        # to 0/off; a positive value caps deployed buying power at that % of account capacity. A dry
        # run's --deploy_limit_pct stands in for it (the override never reaches a live submit).
        configured = _load_config().get("account_deploy_limit_pct") or None
        result = await _broker.place_order(
            account,
            get_session(),
            order,
            live=not dry_run,
            serialize=_serialize,
            deploy_limit_pct=override_pct if dry_run and override_pct is not None else configured,
        )
        result["external_identifier"] = ext
        return result
    except Exception as exc:
        if not dry_run and account is not None:
            try:
                for o in await _broker.orders_today(account, get_session()):
                    if o.get("external_identifier") == ext and o.get("order_id") is not None:
                        return {
                            "ok": True,
                            "dry_run": False,
                            "recovered": True,
                            "order_id": str(o["order_id"]),
                            "external_identifier": ext,
                            "response": o,
                            "error": f"submit raised {type(exc).__name__}: {exc}; order found at the broker by its identifier",
                        }
            except Exception:  # noqa: BLE001 -- a failed recovery reports the original error
                pass
        out = _error(exc)
        out["external_identifier"] = ext
        return out


async def cmd_adjust_order(args) -> dict:
    if not _live_trading_enabled():
        return {
            "ok": False,
            "error": "Live trading is disabled. Set enable_live_trading=true in config.json.",
        }
    try:
        spec = json.loads(args.order)
        try:
            spec = _occ_legs(spec)  # a replacement names its legs to the broker too
        except ValueError as exc:
            return _leg_refusal(exc)
        dry_run = getattr(args, "dry_run", True)
        # Under a halt a replacement that opens is refused, and the order it would have replaced stays as
        # it is. The broker keeps the old order's legs whatever these say, so one that names none is not
        # known to be a close and is refused too. One that names closing legs always gets through.
        if not dry_run and (_opens_position(spec) or not spec.get("legs")):
            refusal = _halt_refusal()
            if refusal:
                if not spec.get("legs"):
                    refusal += "; to replace a closing order, name its legs"
                return {"ok": False, "reason": "manual_open_refused", "error": refusal}
        account = await _trading_account(getattr(args, "account_number", None))
        session = get_session()
        order = _build_order(spec)
        # Through the shared seam since 2026-09-17: the same preflight-then-submit path and the
        # same deploy governor as execute_trade. This used to call the SDK's replace directly.
        return await _broker.replace_order(
            account,
            session,
            args.order_id,
            order,
            live=not dry_run,
            serialize=_serialize,
            deploy_limit_pct=_load_config().get("account_deploy_limit_pct") or None,
        )
    except Exception as exc:
        return _error(exc)


async def cmd_close_position(args) -> dict:
    if not _live_trading_enabled():
        return {
            "ok": False,
            "error": "Live trading is disabled. Set enable_live_trading=true in config.json.",
        }
    try:
        account = await _trading_account(getattr(args, "account_number", None))
        session = get_session()
        await account.delete_order(session, args.order_id)
        return {"ok": True, "cancelled_order_id": args.order_id}
    except Exception as exc:
        return _error(exc)


# ---------------------------------------------------------------------------
# Stream commands (sync — no async needed)
# ---------------------------------------------------------------------------


def cmd_get_calendar(args) -> dict:
    """Shared market calendar for a year (single source of truth from cherrypick.core.calendar):
    NYSE holidays, FOMC days, quarterly + triple-witching expiries. Pure computation, no broker."""
    import datetime as _dt

    from cherrypick.core import calendar as _cal

    year = args.year or _dt.date.today().year

    def iso(ds):
        return [d.isoformat() for d in ds]

    return {
        "ok": True,
        "year": year,
        "nyse_holidays": iso(sorted(_cal.nyse_holidays(year))),
        "fomc_dates": iso(_cal.fomc_dates(year)),
        "fomc_year_known": _cal.fomc_year_known(year),
        "quarterly_expiry_dates": iso(_cal.quarterly_expiry_dates(year)),
        "triple_witching_dates": iso(_cal.triple_witching_dates(year)),
    }


def cmd_secrets_status(_args) -> dict:
    from cherrypick.meic.credentials import secrets_status

    status = secrets_status()
    return {
        "ok": True,
        "secrets": {k: ("set" if v else "missing") for k, v in status.items()},
        "ready": all(status[k] for k in ("client_secret", "refresh_token")),
    }


def cmd_secrets_set(args) -> dict:
    """Interactively prompt for and store credentials in the OS keyring."""
    import getpass

    from cherrypick.meic.credentials import ALL_SECRETS, REQUIRED_SECRETS, get_secret, set_secret

    label = {
        "client_secret": "Client Secret",
        "refresh_token": "Refresh Token",
        "account_number": "Account Number (optional — press Enter to skip)",
    }
    updated = []
    skipped = []

    keys_to_set = args.keys if hasattr(args, "keys") and args.keys else list(ALL_SECRETS)

    for key in keys_to_set:
        current = get_secret(key)
        hint = " [already set — press Enter to keep]" if current else ""
        prompt = f"  {label.get(key, key)}{hint}: "
        value = getpass.getpass(prompt)
        if not value:
            if current:
                skipped.append(key)
            elif key not in REQUIRED_SECRETS:
                skipped.append(key)
            else:
                print(f"  ✗ {key} is required and was not provided.")
                return {"ok": False, "error": f"{key} is required"}
        else:
            set_secret(key, value)
            updated.append(key)

    return {"ok": True, "updated": updated, "skipped": skipped}


def _compute_gex(chain_entries: list[dict], greeks: dict, oi: dict, spot: float) -> dict:
    """Compute GEX profile from chain entries, greeks cache, and OI cache — delegates to the shared
    cherrypick.core.gex.compute_gex (via the gex_math shim). Output shape is unchanged."""
    return gex_math.compute_gex(chain_entries, greeks, oi, spot)


async def cmd_get_gex(args) -> dict:
    """Compute GEX profile for the trading symbol from streamer cache (greeks + OI)."""
    try:
        symbol = args.symbol.strip().upper()
        strike_count = getattr(args, "strike_count", 20)
        around_price = getattr(args, "around_price", None)

        # Get current underlying price for centering and GEX formula
        spot: float | None = None
        cached_trade = _cache_get_trade(symbol)
        if cached_trade is not None:
            spot = cached_trade
        else:
            trades = await _collect_last_prices([symbol], 5.0)
            spot = trades.get(symbol)
        if spot is None:
            return {"ok": False, "error": f"Cannot determine spot price for {symbol}"}

        center = around_price if around_price is not None else spot

        # Fetch chain structure
        chain = await _fetch_chain(symbol)
        if not chain:
            return {"ok": False, "error": f"No option chain for {symbol}"}
        expiration = _nearest_expiration(sorted(chain.keys()))
        options = list(chain[expiration])
        options = _atm_window(options, strike_count, center)

        streamer_symbols = [o.streamer_symbol for o in options if getattr(o, "streamer_symbol", None)]
        if not streamer_symbols:
            return {"ok": False, "error": "No streamer symbols in chain window"}

        # Load greeks and OI from cache
        greeks = _cache_get_greeks(streamer_symbols)
        oi = _cache_get_oi(streamer_symbols)

        # Fall back to live DXLink for missing greeks (OI only comes from Summary — no live fallback)
        missing_g = [s for s in streamer_symbols if s not in greeks]
        if missing_g:
            live_g = await _collect_greeks(missing_g, 6.0)
            greeks.update(
                {
                    s: {
                        "delta": _num(v.delta),
                        "gamma": _num(v.gamma),
                        "theta": _num(v.theta),
                        "iv": _num(v.volatility),
                    }
                    for s, v in live_g.items()
                }
            )

        chain_entries = [_serialize(o) for o in options]
        result = _compute_gex(chain_entries, greeks, oi, spot)
        if result.get("ok"):
            result["symbol"] = symbol
            result["expiration"] = str(expiration)
            result["spot"] = spot
            result["oi_symbols_found"] = len(oi)
            result["greeks_symbols_found"] = len(greeks)
            # Net vol-GEX ("flow") beside the OI series ("positioning"): same math, volume as the
            # weight. The GATE keys on the OI series unchanged -- this field exists so the width
            # study (and any later gate comparison) can measure what flow-weighted GEX would have
            # said, since 0DTE positioning largely builds intraday where OI is blind.
            volume = _cache_get_volume(streamer_symbols)
            vol_result = _compute_gex(chain_entries, greeks, volume, spot)
            result["net_gex_vol"] = vol_result.get("net_gex") if vol_result.get("ok") else None
            result["vol_symbols_found"] = len(volume)
        return result
    except Exception as exc:
        return _error(exc)


def cmd_get_orb_range(args) -> dict:
    """Read the day's ORB (Opening Range Breakout) high/low, captured by the streamer
    from live Trade events during 9:30-9:35 ET (the standalone streamer's orb.py) rather than
    by the AI loop's own iterations, which aren't guaranteed to land inside that window."""
    symbol = args.symbol.strip().upper()
    et_today = datetime.now(_ET).strftime("%Y-%m-%d")
    conn = _cache_conn()
    if conn is None:
        return {"ok": False, "error": "stream cache not found — is the streamer running?"}
    try:
        row = conn.execute(
            "SELECT orb_high, orb_low, captured_at FROM orb_ranges WHERE symbol = ? AND trade_date = ?",
            (symbol, et_today),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return {
            "ok": False,
            "error": "not yet captured — before 9:35 ET, or the streamer wasn't running through the 9:30-9:35 window today",
        }
    return {
        "ok": True,
        "symbol": symbol,
        "orb_high": row["orb_high"],
        "orb_low": row["orb_low"],
        "captured_at": row["captured_at"],
    }


def _et_today() -> str:
    return datetime.now(_ET).strftime("%Y-%m-%d")


def _true_ranges(rows) -> list[float]:
    """True range per completed stream_summary day-row: max(high-low, |high-prev_close|,
    |low-prev_close|). Rows missing high/low are skipped; a missing prev_close degrades
    to the plain high-low range (a gap day is then understated, not fabricated)."""
    out = []
    for r in rows:
        high, low, prev = r["day_high"], r["day_low"], r["prev_day_close"]
        if high is None or low is None:
            continue
        tr = high - low
        if prev is not None:
            tr = max(tr, abs(high - prev), abs(low - prev))
        out.append(tr)
    return out


def cmd_get_atr(args) -> dict:
    """N-day true-range ATR from the streamer's accumulated per-day stream_summary rows
    (exchange-official session OHLC off the underlying's Summary event). Excludes today's
    partial row. Returns ok=False until the cache holds N COMPLETED sessions — during that
    warmup the ATR gate stays inactive (same behavior as the years this feed didn't exist),
    rather than feeding the gate a thin average."""
    symbol = args.symbol.strip().upper()
    days = int(args.days)
    conn = _cache_conn()
    if conn is None:
        return {"ok": False, "error": "stream cache not found — is the streamer running?"}
    try:
        rows = conn.execute(
            "SELECT day_high, day_low, prev_day_close FROM stream_summary "
            "WHERE symbol = ? AND trade_date < ? ORDER BY trade_date DESC LIMIT ?",
            (symbol, _et_today(), days),
        ).fetchall()
    finally:
        conn.close()
    trs = _true_ranges(rows)
    if len(trs) < days:
        return {
            "ok": False,
            "error": f"insufficient history: {len(trs)}/{days} completed sessions in cache",
            "days_available": len(trs),
        }
    return {"ok": True, "symbol": symbol, "atr": round(sum(trs) / len(trs), 4), "days": days}


def cmd_get_intraday_range(args) -> dict:
    """Today's session range so far (exchange-official day high/low from the underlying's
    Summary events), in points and as a fraction of the current price — the input the FOMC
    post-blackout and quarterly-expiry range gates consume."""
    symbol = args.symbol.strip().upper()
    conn = _cache_conn()
    if conn is None:
        return {"ok": False, "error": "stream cache not found — is the streamer running?"}
    try:
        row = conn.execute(
            "SELECT day_open, day_high, day_low, day_close FROM stream_summary "
            "WHERE symbol = ? AND trade_date = ?",
            (symbol, _et_today()),
        ).fetchone()
        last = None
        trade = conn.execute("SELECT last FROM stream_trades WHERE symbol = ?", (symbol,)).fetchone()
        if trade is not None and trade["last"] is not None:
            last = float(trade["last"])
    finally:
        conn.close()
    if row is None or row["day_high"] is None or row["day_low"] is None:
        return {
            "ok": False,
            "error": "no summary row for today — streamer not running, or no Summary event yet",
        }
    rng = float(row["day_high"]) - float(row["day_low"])
    basis = last or (float(row["day_close"]) if row["day_close"] is not None else None)
    return {
        "ok": True,
        "symbol": symbol,
        # day_open rides along on the same Summary row this command already reads, so the
        # regime trend dimension (spot vs. today's open) costs no extra streamer round trip —
        # see paper_loop._fetch_session_open, which reads this field off the same response
        # cmd_get_intraday_range's caller already fetches for range_pct.
        "day_open": row["day_open"],
        "day_high": row["day_high"],
        "day_low": row["day_low"],
        "range_points": round(rng, 4),
        "range_pct": round(rng / basis, 6) if basis else None,
    }


def _producer_pid() -> int | None:
    """The standalone producer's pid (packages/streamer, the shared cache's only writer), from the PID
    file it keeps beside that cache (`cherrypick.streamer.config.pid_path`), or None when it is not
    running. A reader: a stale file is left for the producer to clear."""
    from cherrypick.core.looplock import pid_alive

    try:
        pid = int((_CACHE_DB.parent / "streamer.pid").read_text().strip())
    except (OSError, ValueError):
        return None
    return pid if pid_alive(pid) else None


def cmd_stream_status(_args) -> dict:
    # MEIC's own rollback streamer was removed on 2026-10-18; the standalone producer is the only one,
    # and the cache freshness numbers below say whether it is really producing.
    pid = _producer_pid()
    producer = "standalone" if pid is not None else None
    running = pid is not None

    result: dict = {"ok": True, "running": running, "pid": pid, "producer": producer}

    conn = _cache_conn()
    if conn is None:
        result["cache"] = "no cache db"
        return result
    try:
        now = time.time()
        status_row = conn.execute("SELECT * FROM stream_status WHERE id = 1").fetchone()
        if status_row:
            result.update(dict(status_row))
            # status_row has its own stale "pid" column (written at daemon
            # startup) that would otherwise clobber the freshly-computed,
            # authoritative running/pid values checked above.
            result["running"] = running
            result["pid"] = pid

        ages = []
        for table, label in (
            ("stream_trades", "trades"),
            ("stream_quotes", "quotes"),
            ("stream_greeks", "greeks"),
        ):
            try:
                row = conn.execute(f"SELECT COUNT(*) AS n, MAX(updated_at) AS last FROM {table}").fetchone()
                age = round(now - row["last"], 1) if row["last"] else None
                result[f"{label}_symbols"] = row["n"]
                result[f"{label}_oldest_age_s"] = age
                if age is not None:
                    ages.append(age)
            except Exception:
                pass

        # Stale-cache guardrail: if the daemon reports running but hasn't
        # written any event in a long time, the persistent connection may be
        # silently dead (e.g. the session/event-loop deadlock seen 2026-07-01,
        # which persisted 34+ hours across restarts before manual diagnosis).
        # Uses the numeric per-table ages above rather than the TEXT
        # last_event_at column (which is an ISO string, not an epoch float).
        # Each entry in `ages` is already `now - MAX(updated_at)` for its own
        # table (computed above, per table) -- taking min() here correctly
        # picks the freshest feed's age. (Not the same shape as the bug fixed
        # earlier in MEIC's old streamer --status output, which took min/max of
        # raw *timestamps* before converting to age -- this code was already
        # doing it the right way round.)
        stale_age_s = min(ages) if ages else None
        stale = running and (stale_age_s is None or stale_age_s > 600)
        result["stale_warning"] = stale
        result["stale_age_s"] = stale_age_s
        if stale:
            result["stale_reason"] = (
                "No stream event written in over 10 minutes despite streamer reporting running"
                if stale_age_s is not None
                else "Streamer reports running but has never recorded a stream event"
            )
    except Exception as exc:
        result["cache_error"] = str(exc)
    finally:
        conn.close()
    return result


async def cmd_stream_subscribe(args) -> dict:
    """Subscribe the stream daemon to additional symbols immediately via direct DXLink call.

    This is a one-shot command that fetches the current values for the given symbols
    and writes them to the cache — useful for warming up the cache after a new IC entry
    before the daemon's 30-second poll fires.
    """
    symbols = args.symbols
    timeout = getattr(args, "timeout", 6.0)
    if not symbols:
        return {"ok": False, "error": "No symbols provided"}

    conn = _cache_conn()
    if conn is None:
        return {"ok": False, "error": "Stream cache DB not found — start the streamer first"}

    try:
        greeks, quotes = await asyncio.gather(
            _collect_greeks(symbols, timeout),
            _collect_quotes(symbols, timeout),
        )
        now = time.time()
        written_q = written_g = 0
        for sym, q in quotes.items():
            bid = _num(q.bid_price)
            ask = _num(q.ask_price)
            mid = round((bid + ask) / 2, 4) if bid is not None and ask is not None else None
            conn.execute(
                "INSERT INTO stream_quotes (symbol, bid, ask, mid, bid_size, ask_size, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(symbol) DO UPDATE SET "
                "bid=excluded.bid, ask=excluded.ask, mid=excluded.mid, "
                "bid_size=excluded.bid_size, ask_size=excluded.ask_size, updated_at=excluded.updated_at",
                (sym, bid, ask, mid, _num(q.bid_size), _num(q.ask_size), now),
            )
            written_q += 1
        for sym, g in greeks.items():
            conn.execute(
                "INSERT INTO stream_greeks (symbol, delta, gamma, theta, vega, rho, iv, price, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(symbol) DO UPDATE SET "
                "delta=excluded.delta, gamma=excluded.gamma, theta=excluded.theta, "
                "vega=excluded.vega, rho=excluded.rho, iv=excluded.iv, price=excluded.price, "
                "updated_at=excluded.updated_at",
                (
                    sym,
                    _num(g.delta),
                    _num(g.gamma),
                    _num(g.theta),
                    _num(g.vega),
                    _num(g.rho),
                    _num(g.volatility),
                    _num(g.price),
                    now,
                ),
            )
            written_g += 1
        conn.commit()
        return {"ok": True, "symbols": symbols, "quotes_written": written_q, "greeks_written": written_g}
    except Exception as exc:
        return _error(exc)
    finally:
        conn.close()


async def cmd_get_quotes(args) -> dict:
    """Live bid/ask/mid for a list of streamer symbols. Reads the feed; writes NOTHING.

    The read-only sibling of `stream_subscribe`. That command exists to *warm* the shared cache, so it
    upserts what it fetches — correct for a module priming its own declared symbols, wrong for a caller
    that just wants marks for symbols no module declared (a discretionary position, say). The shared
    cache has a single producer by design, and quietly seeding it with undeclared symbols would leave
    rows nothing refreshes, going stale with no owner to notice. So this one hands the quotes back and
    leaves the cache alone.

    Symbols are DXLink streamer symbols (".APO260918C120"), as `stream_subscribe` takes. A symbol the
    feed does not answer for within the timeout is listed in `missing` rather than guessed at.
    """
    symbols = list(dict.fromkeys(args.symbols or []))
    if not symbols:
        return {"ok": False, "error": "No symbols provided"}
    timeout = getattr(args, "timeout", 8.0)
    try:
        quotes = await _collect_quotes(symbols, timeout)
    except Exception as exc:
        return _error(exc)
    out: dict[str, dict] = {}
    for sym, q in quotes.items():
        bid = _num(q.bid_price)
        ask = _num(q.ask_price)
        out[sym] = {
            "bid": bid,
            "ask": ask,
            "mid": round((bid + ask) / 2, 4) if bid is not None and ask is not None else None,
        }
    return {"ok": True, "quotes": out, "missing": [s for s in symbols if s not in out]}


async def cmd_get_greeks(args) -> dict:
    """The broker's own greeks for a list of streamer symbols. Reads the feed; writes NOTHING.

    `get_quotes`'s sibling, under the same rule: the shared cache has one producer, so these come back
    to the caller and the cache is left alone. Per share, as the feed states them (theta per day).
    The manage snapshot sets them beside its own Black-Scholes greeks, so a beta-weighted delta can be
    checked against the broker's model and not only against itself.
    """
    symbols = list(dict.fromkeys(args.symbols or []))
    if not symbols:
        return {"ok": False, "error": "No symbols provided"}
    timeout = getattr(args, "timeout", 8.0)
    try:
        greeks = await _collect_greeks(symbols, timeout)
    except Exception as exc:
        return _error(exc)
    out = {
        sym: {
            "delta": _num(g.delta),
            "gamma": _num(g.gamma),
            "theta": _num(g.theta),
            "vega": _num(g.vega),
            "iv": _num(g.volatility),
        }
        for sym, g in greeks.items()
    }
    return {"ok": True, "greeks": out, "missing": [s for s in symbols if s not in out]}


# ---------------------------------------------------------------------------
# CLI dispatch
# ---------------------------------------------------------------------------


# The verbs `--login NAME` may run on an extra broker login (`cherrypick.core.auth.logins`): the
# account reads the orchestrator's reconcile, positions and manage snapshot make. Everything else
# refuses before any broker call -- orders above all (no module trades an extra login), and market
# data, which stays on the main login.
LOGIN_READ_VERBS = frozenset(
    {
        "get_connection_status",
        "list_accounts",
        "get_account_info",
        "get_positions",
        "get_transactions",
        "get_working_orders",
    }
)


def _use_login(name: str) -> None:
    """Point this process's credentials and session at an extra login's own store (no fallback to
    the module's service or the shared one). It has no designated account: `_designated_account`
    reads None, so an order verb would refuse even if it got this far."""
    global _creds, get_session
    from types import SimpleNamespace

    from cherrypick.core.auth import ACCOUNT_NUMBER, SessionManager
    from cherrypick.core.auth import logins as _logins

    store = _logins.login_store(name)
    _creds = SimpleNamespace(
        ACCOUNT_NUMBER=ACCOUNT_NUMBER,
        # No stored default account: a read without --account_number takes the login's first.
        get_secret=lambda key: None if key == ACCOUNT_NUMBER else store.get_secret(key),
        secrets_present=store.secrets_present,
        store=SimpleNamespace(designated_account=lambda: None),
    )
    get_session = SessionManager(store, thread_local=True).get_session


def _login_refusal(login: str | None, command: str | None) -> dict | None:
    """None when `command` may run on `login`; else the refusal to print. `main` (or no flag) is
    always today's behaviour."""
    from cherrypick.core.auth import logins as _logins

    try:
        name = _logins.check_login_name(login)
    except _logins.LoginNameError as exc:
        return {"ok": False, "error": str(exc)}
    if _logins.is_default(name) or command in LOGIN_READ_VERBS:
        return None
    return {
        "ok": False,
        "error": f"{command} does not run on login {name!r}: only account reads do "
        f"({', '.join(sorted(LOGIN_READ_VERBS))})",
        "reason": "login_read_only",
    }


def main():
    parser = argparse.ArgumentParser(description="MEICAgent tastytrade CLI")
    parser.add_argument(
        "--login",
        default=None,
        help="an extra broker login to read (account reads only); absent = the main login",
    )
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("get_connection_status")
    sub.add_parser("list_accounts")

    p_ai = sub.add_parser("get_account_info")
    p_ai.add_argument("--account_number", default=None)

    p_pos = sub.add_parser("get_positions")
    p_pos.add_argument("--account_number", default=None)

    p_tx = sub.add_parser("get_transactions")
    p_tx.add_argument("--underlyings", nargs="*", default=[])
    p_tx.add_argument("--account_wide", action="store_true")
    p_tx.add_argument("--since", required=True, help="YYYY-MM-DD")
    p_tx.add_argument("--account_number", default=None)
    p_tx.add_argument("--account_suffix", default=None, help="the account by its last 4 (read-only)")

    p_mo = sub.add_parser("get_market_overview")
    p_mo.add_argument("--symbols", nargs="+", required=True)
    p_mo.add_argument("--quotes_timeout", type=float, default=4.0)

    p_gq = sub.add_parser("get_quote")
    p_gq.add_argument("--symbol", required=True)
    p_gq.add_argument("--timeout", type=float, default=6.0)

    p_oc = sub.add_parser("get_option_chain")
    p_oc.add_argument("--symbol", required=True)
    p_oc.add_argument("--expiration", default=None)
    p_oc.add_argument("--include_greeks", action="store_true")
    p_oc.add_argument("--include_quotes", action="store_true")
    p_oc.add_argument("--strike_count", type=int, default=15)
    p_oc.add_argument("--around_price", type=float, default=None)
    p_oc.add_argument("--greeks_timeout", type=float, default=6.0)
    p_oc.add_argument("--quotes_timeout", type=float, default=6.0)

    p_gs = sub.add_parser("get_strategies")
    p_gs.add_argument("--symbol", required=True)
    p_gs.add_argument("--target_dte", type=int, default=0)
    p_gs.add_argument("--wing_width", type=int, default=5)
    p_gs.add_argument("--short_delta", type=float, default=0.15)
    p_gs.add_argument("--around_price", type=float, default=None)
    p_gs.add_argument("--greeks_timeout", type=float, default=6.0)
    p_gs.add_argument("--quotes_timeout", type=float, default=6.0)

    p_wo = sub.add_parser("get_working_orders")
    p_wo.add_argument("--account_number", default=None)
    p_wo.add_argument("--account_suffix", default=None, help="the account by its last 4 (read-only)")

    p_et = sub.add_parser("execute_trade")
    p_et.add_argument("--order", required=True, help="JSON order spec")
    p_et.add_argument("--account_number", default=None)
    p_et.add_argument("--live", dest="dry_run", action="store_false", help="Submit live (default is dry run)")
    p_et.add_argument(
        "--deploy_limit_pct",
        type=float,
        default=None,
        help="Dry run only: the deploy governor's limit for this preflight, in place of config's",
    )

    p_ao = sub.add_parser("adjust_order")
    p_ao.add_argument("--order_id", required=True, type=int)
    p_ao.add_argument("--order", required=True, help="JSON order spec")
    p_ao.add_argument("--account_number", default=None)
    p_ao.add_argument("--live", dest="dry_run", action="store_false")

    p_cp = sub.add_parser("close_position")
    p_cp.add_argument("--order_id", required=True, type=int)
    p_cp.add_argument("--account_number", default=None)

    sub.add_parser("secrets_status")

    p_cal = sub.add_parser("get_calendar")
    p_cal.add_argument("--year", type=int, default=None, help="Calendar year (default: current year)")

    p_sec = sub.add_parser("secrets_set")
    p_sec.add_argument(
        "--keys",
        nargs="+",
        default=None,
        metavar="KEY",
        help="Specific keys to set (default: all). Choices: client_secret refresh_token account_number",
    )

    p_gex = sub.add_parser("get_gex")
    p_gex.add_argument("--symbol", required=True, help="Trading symbol (e.g. XSP)")
    p_gex.add_argument(
        "--strike_count", type=int, default=20, help="Strikes each side of ATM to include in GEX window"
    )
    p_gex.add_argument(
        "--around_price",
        type=float,
        default=None,
        help="Center the window around this price (default: current spot)",
    )

    sub.add_parser("stream_status")

    p_vix1d = sub.add_parser("get_vix1d")
    p_vix1d.add_argument("--timeout", type=float, default=6.0)

    p_orb = sub.add_parser("get_orb_range")
    p_orb.add_argument("--symbol", required=True, help="Trading symbol (e.g. XSP)")

    p_atr = sub.add_parser("get_atr")
    p_atr.add_argument("--symbol", required=True, help="Trading symbol (e.g. SPX)")
    p_atr.add_argument("--days", type=int, default=5, help="Completed sessions in the true-range average")

    p_ir = sub.add_parser("get_intraday_range")
    p_ir.add_argument("--symbol", required=True, help="Trading symbol (e.g. SPX)")

    p_oc_close = sub.add_parser("get_official_close")
    p_oc_close.add_argument("--symbol", required=True, help="Index symbol (e.g. SPX)")

    p_gqs = sub.add_parser("get_quotes")
    p_gqs.add_argument(
        "--symbols", nargs="+", required=True, help="Streamer symbols to quote (no cache write)"
    )
    p_gqs.add_argument("--timeout", type=float, default=8.0)

    p_ggr = sub.add_parser("get_greeks")
    p_ggr.add_argument(
        "--symbols", nargs="+", required=True, help="Streamer symbols to read greeks for (no cache write)"
    )
    p_ggr.add_argument("--timeout", type=float, default=8.0)

    p_ss = sub.add_parser("stream_subscribe")
    p_ss.add_argument("--symbols", nargs="+", required=True, help="Streamer symbols to warm up in cache")
    p_ss.add_argument("--timeout", type=float, default=6.0)

    args = parser.parse_args()

    refusal = _login_refusal(args.login, args.command)
    if refusal is not None:
        _out(refusal, command=args.command)
        sys.exit(1)
    if args.login not in (None, "", "main"):
        _use_login(args.login)

    # Sync commands (no asyncio needed)
    sync_dispatch = {
        "secrets_status": cmd_secrets_status,
        "secrets_set": cmd_secrets_set,
        "stream_status": cmd_stream_status,
        "get_orb_range": cmd_get_orb_range,
        "get_atr": cmd_get_atr,
        "get_intraday_range": cmd_get_intraday_range,
        "get_calendar": cmd_get_calendar,
    }
    if args.command in sync_dispatch:
        _out(sync_dispatch[args.command](args), command=args.command)
        return

    dispatch = {
        "get_connection_status": cmd_get_connection_status,
        "list_accounts": cmd_list_accounts,
        "get_account_info": cmd_get_account_info,
        "get_positions": cmd_get_positions,
        "get_transactions": cmd_get_transactions,
        "get_quotes": cmd_get_quotes,
        "get_greeks": cmd_get_greeks,
        "get_market_overview": cmd_get_market_overview,
        "get_quote": cmd_get_quote,
        "get_vix1d": cmd_get_vix1d,
        "get_official_close": cmd_get_official_close,
        "get_option_chain": cmd_get_option_chain,
        "get_strategies": cmd_get_strategies,
        "get_gex": cmd_get_gex,
        "get_working_orders": cmd_get_working_orders,
        "execute_trade": cmd_execute_trade,
        "adjust_order": cmd_adjust_order,
        "close_position": cmd_close_position,
        "stream_subscribe": cmd_stream_subscribe,
    }

    fn = dispatch.get(args.command)
    if fn is None:
        parser.print_help()
        sys.exit(1)

    _out(asyncio.run(fn(args)), command=args.command)


if __name__ == "__main__":
    main()
