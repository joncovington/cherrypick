"""Unit tests for tt.py's pure helpers, stream-cache readers (against a tmp
sqlite file matching the shared cache's schema), and mocked async commands.

Nothing here touches a real tastytrade session, DXLink connection, or the
real data/stream_cache.db -- _CACHE_DB is monkeypatched per-test to a tmp_path
file, and Account/Session objects are hand-built fakes.
"""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
from cherrypick.meic import tt

_CACHE_DDL = """
CREATE TABLE IF NOT EXISTS stream_chain (
    streamer_symbol   TEXT PRIMARY KEY,
    expiration        TEXT NOT NULL,
    underlying_symbol TEXT,
    data_json         TEXT NOT NULL,
    updated_at        REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS stream_quotes (
    symbol TEXT PRIMARY KEY, bid REAL, ask REAL, mid REAL,
    bid_size REAL, ask_size REAL, updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS stream_greeks (
    symbol TEXT PRIMARY KEY, delta REAL, gamma REAL, theta REAL,
    vega REAL, rho REAL, iv REAL, price REAL, updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS stream_trades (
    symbol TEXT PRIMARY KEY, last REAL, change REAL, volume REAL, updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS stream_oi (
    symbol TEXT PRIMARY KEY, open_interest INTEGER, updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS stream_status (
    id INTEGER PRIMARY KEY CHECK (id = 1), pid INTEGER, connected_since TEXT,
    last_event_at TEXT, subscribed_symbols INTEGER DEFAULT 0, reconnect_count INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS orb_ranges (
    symbol TEXT NOT NULL, trade_date TEXT NOT NULL, orb_high REAL, orb_low REAL,
    captured_at REAL, PRIMARY KEY (symbol, trade_date)
);
CREATE TABLE IF NOT EXISTS stream_summary (
    symbol TEXT NOT NULL, trade_date TEXT NOT NULL, day_open REAL, day_high REAL,
    day_low REAL, day_close REAL, prev_day_close REAL, updated_at REAL NOT NULL,
    PRIMARY KEY (symbol, trade_date)
);
"""


@pytest.fixture
def cache_db(tmp_path, monkeypatch):
    db_path = tmp_path / "stream_cache.db"
    conn = sqlite3.connect(str(db_path))
    conn.executescript(_CACHE_DDL)
    conn.commit()
    conn.close()
    monkeypatch.setattr(tt, "_CACHE_DB", db_path)
    return db_path


def _insert(db_path, table, **cols):
    conn = sqlite3.connect(str(db_path))
    keys = ", ".join(cols)
    placeholders = ", ".join("?" * len(cols))
    conn.execute(f"INSERT INTO {table} ({keys}) VALUES ({placeholders})", list(cols.values()))
    conn.commit()
    conn.close()


# --- _num / _serialize / _error ---------------------------------------------


def test_num_converts_valid_values():
    assert tt._num("1.5") == 1.5
    assert tt._num(3) == 3.0


def test_num_none_and_invalid_return_none():
    assert tt._num(None) is None
    assert tt._num("not-a-number") is None


def test_serialize_primitives_passthrough():
    assert tt._serialize(None) is None
    assert tt._serialize("x") == "x"
    assert tt._serialize(5) == 5


def test_serialize_list_and_dict_recurse():
    assert tt._serialize([1, "a", None]) == [1, "a", None]
    assert tt._serialize({"k": [1, 2]}) == {"k": [1, 2]}


def test_serialize_model_dump_object():
    class _Model:
        def model_dump(self, mode="json"):
            return {"a": 1}

    assert tt._serialize(_Model()) == {"a": 1}


def test_serialize_falls_back_to_str():
    class _Plain:
        def __str__(self):
            return "plain-repr"

    assert tt._serialize(_Plain()) == "plain-repr"


def test_error_flags_retryable_for_5xx():
    result = tt._error(RuntimeError("upstream returned 503 "))
    assert result["ok"] is False
    assert result.get("retryable") is True


def test_error_not_retryable_for_generic_exception():
    result = tt._error(ValueError("bad input"))
    assert "retryable" not in result


# --- _strike / _atm_window / _nearest_expiration ----------------------------


def test_strike_converts_and_handles_bad_values():
    class _Opt:
        strike_price = "150.5"

    assert tt._strike(_Opt()) == 150.5

    class _BadOpt:
        strike_price = None

    assert tt._strike(_BadOpt()) is None


def test_atm_window_centers_on_around_price():
    class _Opt:
        def __init__(self, strike):
            self.strike_price = strike

    options = [_Opt(s) for s in (90, 95, 100, 105, 110)]
    result = tt._atm_window(options, strike_count=1, around_price=100)
    strikes = sorted(o.strike_price for o in result)
    assert strikes == [95, 100, 105]


def test_atm_window_empty_options_returns_input():
    assert tt._atm_window([], strike_count=5, around_price=100) == []


def test_nearest_expiration_picks_closest_to_target_days():
    today = date.today()
    expirations = [today + timedelta(days=d) for d in (1, 5, 30)]
    assert tt._nearest_expiration(expirations, target_days=0) == expirations[0]


# --- _live_trading_enabled ----------------------------------------------------


def test_live_trading_enabled_reads_config(monkeypatch):
    monkeypatch.setattr(tt, "_load_config", lambda: {"enable_live_trading": True})
    assert tt._live_trading_enabled() is True
    monkeypatch.setattr(tt, "_load_config", lambda: {"enable_live_trading": False})
    assert tt._live_trading_enabled() is False


def test_live_trading_is_never_armed_from_the_environment(monkeypatch):
    """Shown to fail on the pre-2026-09-17 code, where an absent config key deferred to
    ENABLE_LIVE_TRADING: the environment is not a guarded surface and carries no attestation."""
    monkeypatch.setenv("ENABLE_LIVE_TRADING", "true")
    monkeypatch.setattr(tt, "_load_config", lambda: {})
    assert tt._live_trading_enabled() is False
    monkeypatch.setattr(tt, "_load_config", lambda: {"enable_live_trading": False})
    assert tt._live_trading_enabled() is False


# --- cache readers -------------------------------------------------------------


def test_cache_get_trade_fresh(cache_db):
    _insert(
        cache_db, "stream_trades", symbol="XSP", last=601.5, change=1.0, volume=100, updated_at=time.time()
    )
    assert tt._cache_get_trade("XSP") == 601.5


def test_cache_get_trade_stale_returns_none(cache_db):
    _insert(
        cache_db,
        "stream_trades",
        symbol="XSP",
        last=601.5,
        change=1.0,
        volume=100,
        updated_at=time.time() - 3600,
    )
    assert tt._cache_get_trade("XSP") is None


def test_cache_get_trade_missing_symbol_returns_none(cache_db):
    assert tt._cache_get_trade("NOPE") is None


def test_cache_get_trade_no_db_returns_none(tmp_path, monkeypatch):
    monkeypatch.setattr(tt, "_CACHE_DB", tmp_path / "does_not_exist.db")
    assert tt._cache_get_trade("XSP") is None


def test_cache_get_quotes_filters_stale(cache_db):
    _insert(
        cache_db,
        "stream_quotes",
        symbol="XSP",
        bid=1.0,
        ask=1.2,
        mid=1.1,
        bid_size=1,
        ask_size=1,
        updated_at=time.time(),
    )
    _insert(
        cache_db,
        "stream_quotes",
        symbol="SPX",
        bid=2.0,
        ask=2.2,
        mid=2.1,
        bid_size=1,
        ask_size=1,
        updated_at=time.time() - 3600,
    )
    result = tt._cache_get_quotes(["XSP", "SPX"])
    assert list(result.keys()) == ["XSP"]
    assert result["XSP"] == {"bid": 1.0, "ask": 1.2, "mid": 1.1}


def test_cache_get_quotes_any_age_ignores_staleness(cache_db):
    _insert(
        cache_db,
        "stream_quotes",
        symbol="SPX",
        bid=2.0,
        ask=2.2,
        mid=2.1,
        bid_size=1,
        ask_size=1,
        updated_at=time.time() - 999999,
    )
    result = tt._cache_get_quotes_any_age(["SPX"])
    assert result["SPX"]["mid"] == 2.1


def test_cache_get_oi_no_age_filter(cache_db):
    _insert(cache_db, "stream_oi", symbol="XSP", open_interest=500, updated_at=time.time() - 999999)
    assert tt._cache_get_oi(["XSP"]) == {"XSP": 500}


def test_cache_get_greeks_filters_by_greeks_cache_age(cache_db):
    _insert(
        cache_db,
        "stream_greeks",
        symbol="XSP",
        delta=0.3,
        gamma=0.01,
        theta=-0.02,
        vega=0.1,
        rho=0.0,
        iv=0.2,
        price=1.5,
        updated_at=time.time(),
    )
    result = tt._cache_get_greeks(["XSP"])
    assert result["XSP"]["delta"] == 0.3


def test_cache_get_chain_filters_by_underlying_symbol(cache_db):
    payload = json.dumps({"strike_price": "600", "option_type": "C", "streamer_symbol": ".XSP1"})
    _insert(
        cache_db,
        "stream_chain",
        streamer_symbol=".XSP1",
        expiration="2026-07-08",
        underlying_symbol="XSP",
        data_json=payload,
        updated_at=time.time(),
    )
    result = tt._cache_get_chain("2026-07-08", symbol="XSP")
    assert len(result) == 1
    assert result[0].strike_price == "600"


def test_cache_get_chain_none_when_stale(cache_db):
    payload = json.dumps({"strike_price": "600"})
    _insert(
        cache_db,
        "stream_chain",
        streamer_symbol=".XSP1",
        expiration="2026-07-08",
        underlying_symbol="XSP",
        data_json=payload,
        updated_at=time.time() - 5 * 3600,
    )
    assert tt._cache_get_chain("2026-07-08", symbol="XSP") is None


def test_cache_get_chain_none_when_missing(cache_db):
    assert tt._cache_get_chain("2026-07-08", symbol="XSP") is None


# --- _is_call / _is_put / _closest_by_delta / _nearest_by_strike ------------


class _Opt:
    def __init__(self, option_type, strike_price, streamer_symbol=None):
        self.option_type = option_type
        self.strike_price = strike_price
        self.streamer_symbol = streamer_symbol


def test_is_call_and_is_put():
    assert tt._is_call(_Opt("C", "100")) is True
    assert tt._is_put(_Opt("C", "100")) is False
    assert tt._is_put(_Opt("P", "100")) is True
    assert tt._is_call(_Opt("P", "100")) is False


def test_closest_by_delta_picks_nearest_match():
    options = [_Opt("C", "100", "S1"), _Opt("C", "105", "S2")]
    greeks = {"S1": {"delta": 0.50}, "S2": {"delta": 0.20}}
    result = tt._closest_by_delta(options, target_delta=0.25, greeks=greeks)
    assert result.streamer_symbol == "S2"


def test_closest_by_delta_skips_missing_greeks():
    options = [_Opt("C", "100", "S1"), _Opt("C", "105", "S2")]
    greeks = {"S2": {"delta": 0.20}}
    result = tt._closest_by_delta(options, target_delta=0.25, greeks=greeks)
    assert result.streamer_symbol == "S2"


def test_closest_by_delta_none_when_no_greeks_at_all():
    options = [_Opt("C", "100", "S1")]
    assert tt._closest_by_delta(options, target_delta=0.25, greeks={}) is None


def test_nearest_by_strike_excludes_index():
    options = [_Opt("C", "100"), _Opt("C", "105"), _Opt("C", "110")]
    result = tt._nearest_by_strike(options, target_strike=104, exclude_idx=1)
    assert result.strike_price == "100"


def test_select_call_spread_uses_delta_when_greeks_present():
    calls = [_Opt("C", "100", "S1"), _Opt("C", "105", "S2"), _Opt("C", "110", "S3")]
    greeks = {"S1": {"delta": 0.30}, "S2": {"delta": 0.15}, "S3": {"delta": 0.05}}
    short, long_ = tt._select_call_spread(calls, wing_width=10, short_delta=0.15, greeks=greeks)
    assert short.streamer_symbol == "S2"
    assert long_.strike_price == "110"  # closest to 105+10=115 among remaining


def test_select_call_spread_falls_back_without_greeks():
    calls = [_Opt("C", str(100 + i * 5)) for i in range(6)]
    short, long_ = tt._select_call_spread(calls, wing_width=10, short_delta=0.15, greeks={})
    assert short is not None
    assert long_ is not None


def test_select_put_spread_uses_delta_when_greeks_present():
    puts = [_Opt("P", "90", "S1"), _Opt("P", "95", "S2"), _Opt("P", "100", "S3")]
    greeks = {"S1": {"delta": -0.05}, "S2": {"delta": -0.15}, "S3": {"delta": -0.30}}
    short, long_ = tt._select_put_spread(puts, wing_width=10, short_delta=0.15, greeks=greeks)
    assert short.streamer_symbol == "S2"


# --- _build_order --------------------------------------------------------------


def test_build_order_credit_price_is_positive():
    """tastytrade's own NewOrder.price docstring: "negative = debit, positive = credit" — verified
    against the installed SDK's source. core.broker.build_order (which _build_order delegates to)
    had this backwards until 2026-07-30, when a live flies entry meant as a credit was routed as a
    debit and rejected by the exchange as outside the acceptable price range."""
    spec = {
        "order_type": "Limit",
        "time_in_force": "Day",
        "price": 2.5,
        "price_effect": "Credit",
        "legs": [
            {
                "symbol": "XSP   261012C00600000",
                "instrument_type": "Equity Option",
                "action": "Sell to Open",
                "quantity": 1,
            }
        ],
    }
    order = tt._build_order(spec)
    assert order.price > 0


def test_build_order_debit_price_is_negative():
    spec = {
        "price": 2.5,
        "price_effect": "Debit",
        "legs": [
            {
                "symbol": "XSP   261012C00600000",
                "instrument_type": "Equity Option",
                "action": "Buy to Open",
                "quantity": 1,
            }
        ],
    }
    order = tt._build_order(spec)
    assert order.price < 0


def test_build_order_includes_stop_trigger_when_given():
    spec = {
        "stop_trigger": 5.0,
        "legs": [
            {
                "symbol": "XSP   261012C00600000",
                "instrument_type": "Equity Option",
                "action": "Sell to Open",
                "quantity": 1,
            }
        ],
    }
    order = tt._build_order(spec)
    assert order.stop_trigger is not None


def test_build_order_maps_all_actions():
    for action in ("buy to open", "sell to open", "buy to close", "sell to close"):
        spec = {
            "legs": [{"symbol": "X", "instrument_type": "Equity Option", "action": action, "quantity": 1}]
        }
        order = tt._build_order(spec)
        assert len(order.legs) == 1


# --- cmd_execute_trade (mocked account/session) -------------------------------


def test_cmd_execute_trade_blocks_live_when_disabled(monkeypatch):
    monkeypatch.setattr(tt, "_live_trading_enabled", lambda: False)
    args = type("Args", (), {"dry_run": False, "order": "{}", "account_number": None})()
    result = asyncio.run(tt.cmd_execute_trade(args))
    assert result == {
        "ok": False,
        "error": "Live trading is disabled. Set enable_live_trading=true in config.json.",
    }


def _quarter_end_order(action):
    return json.dumps(
        {
            "legs": [
                {
                    "symbol": "XSP   261012C00600000",
                    "instrument_type": "Equity Option",
                    "action": action,
                    "quantity": 1,
                }
            ]
        }
    )


def _clock_on(monkeypatch, day: date) -> None:
    """`tt`'s clock reads `day` (10:00 ET). The quarter-end check itself runs, against the real
    calendar: nothing here stubs `_quarter_end_today`, so a break in the calendar or in the check's
    wiring shows (the guard mutant on `is_quarterly_expiry` is not masked)."""
    from datetime import datetime

    class _Day(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(day.year, day.month, day.day, 10, 0, tzinfo=tz)

    monkeypatch.setattr(tt, "datetime", _Day)


QUARTER_END = date(2026, 3, 31)  # the first 2026 quarterly expiry (cherrypick.core.calendar)
ORDINARY_DAY = date(2026, 7, 8)  # a Wednesday that is none of quarter end, FOMC or witching


@pytest.fixture
def account_reached(monkeypatch, real_quarter_end):
    """Live enabled, and an account lookup that records arrival and stops there."""
    reached = []

    async def _account(account_number=None):
        reached.append(True)
        raise RuntimeError("stop here -- the account was reached")

    monkeypatch.setattr(tt, "_live_trading_enabled", lambda: True)
    monkeypatch.setattr(tt, "_get_account", _account)
    return reached


def _live_order_args(action):
    return type("Args", (), {"dry_run": False, "order": _quarter_end_order(action), "account_number": None})()


def test_cmd_execute_trade_refuses_a_live_open_on_a_quarter_end_session(monkeypatch, account_reached):
    """The agent path's one door to the broker: an opening order is refused before any account is
    read, and says why. Shown to fail by dropping `and _quarter_end_today()` from `cmd_execute_trade`
    and by the guard mutant on the calendar."""
    _clock_on(monkeypatch, QUARTER_END)
    result = asyncio.run(tt.cmd_execute_trade(_live_order_args("Sell to Open")))
    assert account_reached == [], "a refused open must never reach the account"
    assert result["ok"] is False and result.get("reason") == "quarter_end_no_new_entries"


def test_cmd_execute_trade_lets_a_live_close_through_on_a_quarter_end_session(monkeypatch, account_reached):
    """A close must always get through: flattening is not a new entry."""
    _clock_on(monkeypatch, QUARTER_END)
    asyncio.run(tt.cmd_execute_trade(_live_order_args("Buy to Close")))
    assert account_reached, "a closing order must proceed to the broker on a quarter-end session"


def test_cmd_execute_trade_lets_a_live_open_through_on_an_ordinary_session(monkeypatch, account_reached):
    """The control: the same open, one ordinary day, reaches the account, so the refusal above is the
    quarter-end check and not the setup."""
    _clock_on(monkeypatch, ORDINARY_DAY)
    asyncio.run(tt.cmd_execute_trade(_live_order_args("Sell to Open")))
    assert account_reached, "an open on an ordinary session must proceed to the broker"


def test_cmd_execute_trade_dry_run_returns_without_submitting(monkeypatch):
    order_spec = {
        "price": 1.0,
        "price_effect": "Credit",
        "legs": [
            {
                "symbol": "XSP   261012C00600000",
                "instrument_type": "Equity Option",
                "action": "Sell to Open",
                "quantity": 1,
            }
        ],
    }

    class _Preflight:
        errors = []
        warnings = []
        buying_power_effect = None

    class _FakeAccount:
        account_number = "ACC1"

        async def place_order(self, session_obj, order, dry_run):
            assert dry_run is True
            return _Preflight()

    async def _fake_get_account(account_number=None):
        return _FakeAccount()

    monkeypatch.setattr(tt, "_get_account", _fake_get_account)
    monkeypatch.setattr(tt, "get_session", lambda: object())
    monkeypatch.setattr(tt, "_live_trading_enabled", lambda: False)

    args = type("Args", (), {"dry_run": True, "order": json.dumps(order_spec), "account_number": None})()
    result = asyncio.run(tt.cmd_execute_trade(args))
    assert result["ok"] is True
    assert result["dry_run"] is True
    assert result["account_number"] == "ACC1"


def test_cmd_execute_trade_preflight_errors_block_submission(monkeypatch):
    order_spec = {
        "legs": [
            {
                "symbol": "XSP   261012C00600000",
                "instrument_type": "Equity Option",
                "action": "Sell to Open",
                "quantity": 1,
            }
        ]
    }

    class _Preflight:
        errors = ["insufficient buying power"]
        warnings = []
        buying_power_effect = None

    class _FakeAccount:
        account_number = "ACC1"

        async def place_order(self, session_obj, order, dry_run):
            return _Preflight()

    async def _fake_get_account(account_number=None):
        return _FakeAccount()

    monkeypatch.setattr(tt, "_get_account", _fake_get_account)
    monkeypatch.setattr(tt, "get_session", lambda: object())
    monkeypatch.setattr(tt, "_live_trading_enabled", lambda: False)

    args = type("Args", (), {"dry_run": True, "order": json.dumps(order_spec), "account_number": None})()
    result = asyncio.run(tt.cmd_execute_trade(args))
    assert result["ok"] is False
    assert result["problems"] == ["insufficient buying power"]


def test_cmd_execute_trade_live_submits_order(monkeypatch):
    order_spec = {
        "legs": [
            {
                "symbol": "XSP   261012C00600000",
                "instrument_type": "Equity Option",
                "action": "Sell to Open",
                "quantity": 1,
            }
        ]
    }

    class _Preflight:
        errors = []
        warnings = []
        buying_power_effect = None

    class _Response:
        pass

    calls = []

    class _FakeAccount:
        account_number = "ACC1"

        async def place_order(self, session_obj, order, dry_run):
            calls.append(dry_run)
            return _Preflight() if dry_run else _Response()

    async def _fake_get_account(account_number=None):
        return _FakeAccount()

    monkeypatch.setattr(tt, "_get_account", _fake_get_account)
    monkeypatch.setattr(tt, "get_session", lambda: object())
    monkeypatch.setattr(tt, "_live_trading_enabled", lambda: True)
    # Pin the governor OFF: this test exercises the submit path. With the machine config now setting
    # account_deploy_limit_pct (the live-smoke prep), an unpinned read would run the fail-closed
    # governor against a fake account that reports no balances. The governor's own behavior is the
    # next test's job.
    monkeypatch.setattr(tt, "_load_config", lambda: {})

    args = type("Args", (), {"dry_run": False, "order": json.dumps(order_spec), "account_number": None})()
    result = asyncio.run(tt.cmd_execute_trade(args))
    assert result["ok"] is True
    assert result["dry_run"] is False
    assert calls == [True, False]


def test_cmd_execute_trade_deploy_governor_blocks_live_over_cap(monkeypatch):
    # account_deploy_limit_pct wired from config -> cherrypick.core.broker deploy governor blocks a live
    # order that would push deployed BP over the cap, before any live submit.
    order_spec = {
        "legs": [
            {
                "symbol": "XSP   261012C00600000",
                "instrument_type": "Equity Option",
                "action": "Sell to Open",
                "quantity": 1,
            }
        ]
    }

    class _BPE:
        change_in_buying_power = "-5300"  # consumes 5300 BP

    class _Preflight:
        errors = []
        warnings = []
        buying_power_effect = _BPE()

    class _Balances:
        used_derivative_buying_power = "0"
        derivative_buying_power = "10000"  # capacity 10000, 50% cap = 5000 < 5300

    calls = []

    class _FakeAccount:
        account_number = "ACC1"

        async def place_order(self, session_obj, order, dry_run):
            calls.append(dry_run)
            return _Preflight()

        async def get_balances(self, session_obj):
            return _Balances()

    async def _fake_get_account(account_number=None):
        return _FakeAccount()

    monkeypatch.setattr(tt, "_get_account", _fake_get_account)
    monkeypatch.setattr(tt, "get_session", lambda: object())
    monkeypatch.setattr(tt, "_live_trading_enabled", lambda: True)
    monkeypatch.setattr(tt, "_load_config", lambda: {"account_deploy_limit_pct": 50})

    args = type("Args", (), {"dry_run": False, "order": json.dumps(order_spec), "account_number": None})()
    result = asyncio.run(tt.cmd_execute_trade(args))
    assert result["ok"] is False
    assert result["error"] == "account deploy limit exceeded"
    assert result["governor"]["deploy_governor"] == "enforced"
    assert calls == [True]  # blocked before the live submit


# --- cmd_secrets_status -------------------------------------------------------


def test_cmd_secrets_status_reports_ready_when_required_set(monkeypatch):
    monkeypatch.setattr(
        "cherrypick.meic.credentials.secrets_status",
        lambda: {"client_secret": True, "refresh_token": True, "account_number": False},
    )
    result = tt.cmd_secrets_status(None)
    assert result["ok"] is True
    assert result["ready"] is True
    assert result["secrets"]["account_number"] == "missing"


def test_cmd_secrets_status_not_ready_when_required_missing(monkeypatch):
    monkeypatch.setattr(
        "cherrypick.meic.credentials.secrets_status",
        lambda: {"client_secret": True, "refresh_token": False, "account_number": False},
    )
    result = tt.cmd_secrets_status(None)
    assert result["ready"] is False


# --- _compute_gex --------------------------------------------------------------


def _gex_entry(strike, opt_type, sym):
    return {"strike_price": str(strike), "option_type": opt_type, "streamer_symbol": sym}


def test_compute_gex_insufficient_data_when_no_matches():
    result = tt._compute_gex([], greeks={}, oi={}, spot=600.0)
    assert result["ok"] is False


def test_compute_gex_computes_net_and_walls():
    entries = [
        _gex_entry(595, "P", "P1"),
        _gex_entry(600, "C", "C1"),
        _gex_entry(605, "C", "C2"),
    ]
    greeks = {"P1": {"gamma": 0.02}, "C1": {"gamma": 0.05}, "C2": {"gamma": 0.01}}
    oi = {"P1": 1000, "C1": 2000, "C2": 500}
    result = tt._compute_gex(entries, greeks, oi, spot=600.0)
    assert result["ok"] is True
    assert result["call_wall"] == 600
    assert result["put_wall"] == 595
    assert result["strikes_with_data"] == 3


def test_compute_gex_skips_entries_missing_oi_or_greeks():
    entries = [_gex_entry(600, "C", "C1"), _gex_entry(605, "C", "C2")]
    greeks = {"C1": {"gamma": 0.05}}  # C2 has no greeks
    oi = {"C1": 1000, "C2": 500}
    result = tt._compute_gex(entries, greeks, oi, spot=600.0)
    assert result["ok"] is True
    assert result["strikes_with_data"] == 1


# --- cmd_get_orb_range ---------------------------------------------------------


def test_cmd_get_orb_range_not_captured_yet(cache_db, monkeypatch):
    args = type("Args", (), {"symbol": "xsp"})()
    result = tt.cmd_get_orb_range(args)
    assert result["ok"] is False


def test_cmd_get_orb_range_returns_captured_values(cache_db):
    import pytz

    et_today = __import__("datetime").datetime.now(pytz.timezone("America/New_York")).strftime("%Y-%m-%d")
    _insert(
        cache_db,
        "orb_ranges",
        symbol="XSP",
        trade_date=et_today,
        orb_high=605.0,
        orb_low=598.0,
        captured_at=time.time(),
    )
    args = type("Args", (), {"symbol": "xsp"})()
    result = tt.cmd_get_orb_range(args)
    assert result["ok"] is True
    assert result["orb_high"] == 605.0
    assert result["orb_low"] == 598.0


def test_cmd_get_orb_range_no_cache_db(tmp_path, monkeypatch):
    monkeypatch.setattr(tt, "_CACHE_DB", tmp_path / "missing.db")
    args = type("Args", (), {"symbol": "XSP"})()
    result = tt.cmd_get_orb_range(args)
    assert result["ok"] is False
    assert "streamer running" in result["error"]


# --- cmd_stream_status (tt._producer_pid mocked) -------------------------------


def test_producer_pid_reads_the_pid_file_beside_the_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(tt, "_CACHE_DB", tmp_path / "stream_cache.db")
    assert tt._producer_pid() is None  # no file
    (tmp_path / "streamer.pid").write_text(str(os.getpid()))
    assert tt._producer_pid() == os.getpid()
    (tmp_path / "streamer.pid").write_text("999999999")  # a pid astronomically unlikely to be alive
    assert tt._producer_pid() is None
    (tmp_path / "streamer.pid").write_text("not a pid")
    assert tt._producer_pid() is None


def test_cmd_stream_status_not_running_no_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(tt, "_producer_pid", lambda: None)
    monkeypatch.setattr(tt, "_CACHE_DB", tmp_path / "missing.db")
    result = tt.cmd_stream_status(None)
    assert result["running"] is False
    assert result["producer"] is None
    assert result["cache"] == "no cache db"


def test_cmd_stream_status_running_with_fresh_data(cache_db, monkeypatch):
    monkeypatch.setattr(tt, "_producer_pid", lambda: 4242)
    _insert(cache_db, "stream_trades", symbol="XSP", last=600.0, change=0, volume=10, updated_at=time.time())
    result = tt.cmd_stream_status(None)
    assert result["running"] is True
    assert result["pid"] == 4242
    assert result["producer"] == "standalone"
    assert result["trades_symbols"] == 1
    assert result["stale_warning"] is False


def test_cmd_stream_status_reports_standalone_producer_when_it_is_the_one_running(cache_db, monkeypatch):
    """stream_status reports running=true off the standalone producer's pid -- once it checked only
    MEIC's own streamer, which made a healthy standalone producer look down."""
    monkeypatch.setattr(tt, "_producer_pid", lambda: 9001)
    _insert(cache_db, "stream_trades", symbol="XSP", last=600.0, change=0, volume=10, updated_at=time.time())
    result = tt.cmd_stream_status(None)
    assert result["running"] is True
    assert result["pid"] == 9001
    assert result["producer"] == "standalone"


def test_cmd_stream_status_stale_when_running_but_old_data(cache_db, monkeypatch):
    monkeypatch.setattr(tt, "_producer_pid", lambda: 4242)
    _insert(
        cache_db,
        "stream_trades",
        symbol="XSP",
        last=600.0,
        change=0,
        volume=10,
        updated_at=time.time() - 3000,
    )
    result = tt.cmd_stream_status(None)
    assert result["stale_warning"] is True


# --- get_atr / get_intraday_range (stream_summary readers) --------------------


class _Args:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def _summary_row(db_path, symbol, trade_date, high, low, prev, close=None, opn=None):
    _insert(
        db_path,
        "stream_summary",
        symbol=symbol,
        trade_date=trade_date,
        day_open=opn,
        day_high=high,
        day_low=low,
        day_close=close,
        prev_day_close=prev,
        updated_at=time.time(),
    )


def test_true_ranges_uses_gap_versus_prev_close():
    rows = [
        {"day_high": 105.0, "day_low": 100.0, "prev_day_close": 95.0},  # gap up: |105-95|=10 > 5
        {"day_high": 105.0, "day_low": 100.0, "prev_day_close": 103.0},  # inside: 5
        {"day_high": 105.0, "day_low": 100.0, "prev_day_close": None},  # no prev: degrade to 5
        {"day_high": None, "day_low": 100.0, "prev_day_close": 99.0},  # unusable: skipped
    ]
    assert tt._true_ranges(rows) == [10.0, 5.0, 5.0]


def test_get_atr_averages_completed_days_and_excludes_today(cache_db):
    today = tt._et_today()
    # 5 completed sessions, each with true range 5.0 except one 10.0 gap day.
    days = ["2026-07-20", "2026-07-21", "2026-07-22", "2026-07-23", "2026-07-24"]
    for i, d in enumerate(days):
        prev = 95.0 if i == 0 else 103.0
        _summary_row(cache_db, "SPX", d, 105.0, 100.0, prev)
    # Today's partial row is huge — it must not contaminate the average.
    _summary_row(cache_db, "SPX", today, 200.0, 100.0, 103.0)
    out = tt.cmd_get_atr(_Args(symbol="SPX", days=5))
    assert out["ok"] is True
    assert out["atr"] == (10.0 + 5.0 * 4) / 5


def test_get_atr_refuses_thin_history(cache_db):
    _summary_row(cache_db, "SPX", "2026-07-23", 105.0, 100.0, 103.0)
    _summary_row(cache_db, "SPX", "2026-07-24", 105.0, 100.0, 103.0)
    out = tt.cmd_get_atr(_Args(symbol="SPX", days=5))
    assert out["ok"] is False
    assert out["days_available"] == 2


def test_get_atr_without_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(tt, "_CACHE_DB", tmp_path / "missing.db")
    assert tt.cmd_get_atr(_Args(symbol="SPX", days=5))["ok"] is False


def test_get_intraday_range_reads_todays_row(cache_db):
    today = tt._et_today()
    _summary_row(cache_db, "SPX", today, 6050.0, 5990.0, 5995.0, opn=6010.0)
    _insert(
        cache_db,
        "stream_trades",
        symbol="SPX",
        last=6000.0,
        change=5.0,
        volume=1000.0,
        updated_at=time.time(),
    )
    out = tt.cmd_get_intraday_range(_Args(symbol="SPX"))
    assert out["ok"] is True
    assert out["range_points"] == 60.0
    assert out["range_pct"] == round(60.0 / 6000.0, 6)
    # day_open rides along on the same row so the regime trend dimension (spot vs. today's
    # open) costs the caller no extra streamer round trip.
    assert out["day_open"] == 6010.0


def test_get_intraday_range_day_open_none_when_not_yet_captured(cache_db):
    today = tt._et_today()
    _summary_row(cache_db, "SPX", today, 6050.0, 5990.0, 5995.0)  # opn defaults to None
    out = tt.cmd_get_intraday_range(_Args(symbol="SPX"))
    assert out["ok"] is True
    assert out["day_open"] is None


def test_get_intraday_range_without_summary_row(cache_db):
    out = tt.cmd_get_intraday_range(_Args(symbol="SPX"))
    assert out["ok"] is False


def _printed(monkeypatch, capsys, verb, result, extra=()):
    async def handler(args):
        return result

    monkeypatch.setattr(tt, f"cmd_{verb}", handler)
    monkeypatch.setattr(sys, "argv", ["tt", verb, *extra])
    tt.main()
    return capsys.readouterr().out


def test_an_order_verbs_output_masks_the_account(monkeypatch, capsys):
    """The order result carried the full account number to stdout, which an agent session reads."""
    placed = {"ok": True, "account_number": "5WT01234", "response": {"order": {"account-number": "5WT01234"}}}
    out = _printed(monkeypatch, capsys, "execute_trade", placed, ["--order", "{}"])
    assert "5WT01234" not in out and out.count("****1234") == 2


def test_the_designation_and_reconcile_reads_keep_the_full_number(monkeypatch, capsys):
    """The orchestrator matches these on the full number; masking them would break designation."""
    accounts = {"ok": True, "accounts": [{"account_number": "5WT01234"}]}
    assert "5WT01234" in _printed(monkeypatch, capsys, "list_accounts", accounts)
    assert tt.FULL_ACCOUNT_VERBS == {"list_accounts", "get_account_info", "get_positions"}


def test_a_command_goes_straight_to_its_own_path_with_no_sidecar(monkeypatch, capsys):
    # The 127.0.0.1:7699 sidecar was removed (2026-10-18): nothing to try first, no fallback note.
    async def quote(args):
        return {"ok": True, "symbol": args.symbol, "via": "direct"}

    monkeypatch.setattr(tt, "cmd_get_quote", quote)
    monkeypatch.setattr(sys, "argv", ["tt", "get_quote", "--symbol", "XSP"])
    tt.main()
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert out == {"ok": True, "symbol": "XSP", "via": "direct"}
    assert not hasattr(tt, "_try_streamer_http")


def test_a_series_that_has_stopped_trading_is_left_out_of_the_scan():
    """#2124: on 2026-12-16 the SPX chain held the AM-settled SPXO series, which stopped trading at
    the 12-15 close, beside the PM SPXW series trading that day. The scan keeps only the latter."""
    from datetime import UTC, datetime

    now = datetime(2026, 12, 16, 14, 45, tzinfo=UTC)
    spxo = tt._CachedOption({"root_symbol": "SPXO", "stops_trading_at": "2026-12-15T21:00:00Z"})
    spxw = tt._CachedOption({"root_symbol": "SPXW", "stops_trading_at": "2026-12-16T21:00:00Z"})
    sdk = type("Opt", (), {"stops_trading_at": datetime(2026, 12, 16, 21, tzinfo=UTC)})()
    unknown = tt._CachedOption({"root_symbol": "XSP"})
    assert tt._still_trading([spxo, spxw, sdk, unknown], now) == [spxw, sdk, unknown]


# -- an entry is never priced off a stale cache quote (#2186 item 11) ---------------------------------
# MEIC's gate is the cache's own age bound: a quote _CACHE_MAX_AGE or older is dropped and read from
# the broker instead. Pinned here; seen to fail with the bound raised by hand.


def test_the_chain_read_asks_the_broker_for_exactly_the_stale_quotes(cache_db, monkeypatch):
    import asyncio
    from datetime import date
    from types import SimpleNamespace

    now = time.time()
    for sym, age in (("FRESH", 1.0), ("STALE", tt._CACHE_MAX_AGE + 1)):
        _insert(cache_db, "stream_quotes", symbol=sym, bid=1.0, ask=1.2, mid=1.1, bid_size=1, ask_size=1,
                updated_at=now - age)  # fmt: skip
    opts = [SimpleNamespace(streamer_symbol="FRESH"), SimpleNamespace(streamer_symbol="STALE")]

    async def fetch_chain(symbol, expiration=None):
        return {date(2026, 12, 23): opts}

    asked = []

    async def collect_quotes(symbols, timeout):
        asked.extend(symbols)
        return {s: {"bid": 2.0, "ask": 2.2, "mid": 2.1} for s in symbols}

    monkeypatch.setattr(tt, "_fetch_chain", fetch_chain)
    monkeypatch.setattr(tt, "_collect_quotes", collect_quotes)
    monkeypatch.setattr(tt, "_serialize", lambda o: {"streamer_symbol": o.streamer_symbol})
    args = SimpleNamespace(symbol="SPX", include_quotes=True, include_greeks=False, strike_count=None)
    out = asyncio.run(tt.cmd_get_option_chain(args))
    assert out["ok"], out
    assert asked == ["STALE"]
