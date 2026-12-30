"""The live accounts that trade real money, pinned before other brokers are added beside them.

Every expected value here is written out, not computed: the main account's and a further tastytrade
login's files, credentials, adapter, broker calls and status shape. A change that adds a broker must
leave this file passing as it stands."""

from __future__ import annotations

import inspect
import sys
from pathlib import Path

import keyring
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from cherrypick.core import execution  # noqa: E402
from test_live_scaffold import FakeBroker, _config, _entry_snapshot, _init_db  # noqa: E402

from cherrypick.meic import credentials as _creds  # noqa: E402
from cherrypick.meic import db as _db  # noqa: E402
from cherrypick.meic import live_account, live_loop, paths, stream_request  # noqa: E402
from cherrypick.meic import session as _session  # noqa: E402


@pytest.fixture(autouse=True)
def _restore():
    names = ("_manager", "get_session", "reset_session")
    saved = {n: getattr(_session, n) for n in names}
    login, store, db_path = paths._live_login, _creds.store, _db._DB_PATH
    yield
    paths._live_login, _creds.store, _db._DB_PATH = login, store, db_path
    for name, value in saved.items():
        setattr(_session, name, value)


@pytest.fixture
def reads(monkeypatch):
    """Every keyring entry asked for, in order; none is stored."""
    asked: list[tuple[str, str]] = []
    monkeypatch.setattr(keyring, "get_password", lambda s, e: asked.append((s, e)))
    return asked


FILES = {
    None: {
        "key": "meic",
        "folder": "",
        "log": "meic_live.log",
        "argv": [],
        "request": "meic-live",
    },
    "margin": {
        "key": "meic.margin",
        "folder": "margin",
        "log": "meic_live.margin.log",
        "argv": ["--login", "margin"],
        "request": "meic-live.margin",
    },
}


@pytest.mark.parametrize("login", [None, "margin"])
def test_the_files_and_argv(login, reads):
    want = FILES[login]
    live_account.activate(login)
    home = paths.data_dir() / want["folder"] if want["folder"] else paths.data_dir()
    assert paths.live_key() == want["key"]
    assert paths.live_data_dir() == home
    assert paths.live_db_path() == home / "meic_trades.db"
    assert paths.live_log_name() == want["log"]
    assert live_loop.login_argv() == want["argv"]
    assert stream_request.live_request_name() == want["request"]
    assert {
        "criticals": live_loop._criticals_path(),
        "lock": live_loop._once_lock_path(),
        "orphans": live_loop._orphans_path(),
        "hold": live_loop._hold_path(),
        "intents": live_loop._intents_path(str(paths.live_db_path())),
    } == {
        "criticals": str(home / "live_criticals.jsonl"),
        "lock": str(home / "live_once.lock"),
        "orphans": str(home / "live_orphans.json"),
        "hold": str(home / "live_held.json"),
        "intents": str(home / "entry_intents.json"),
    }


def test_the_further_login_reads_its_own_keyring_entries(reads):
    live_account.activate("margin")
    assert _creds.store.designated_account() is None
    _creds.store.get_secret("client_secret")
    assert reads == [
        ("cherrypick-broker.margin", "meic:account_number"),
        ("cherrypick-broker.margin", "production:client_secret"),
    ]


def test_the_main_login_reads_the_module_s_entry_then_the_shared_one(reads):
    live_account.activate(None)
    assert _creds.store.designated_account() is None
    assert reads == [
        ("meicagent", "production:account_number"),
        ("tastytrade-mcp", "production:account_number"),
        ("cherrypick-broker", "production:account_number"),
    ]


@pytest.mark.parametrize("login", [None, "margin"])
def test_the_adapter_and_what_it_is_built_with(login, reads, monkeypatch):
    live_account.activate(login)
    seen = {}

    class Spy(execution.Broker):
        def __init__(self, **kw):
            seen.update(kw)
            super().__init__(**kw)

    monkeypatch.setattr(execution, "Broker", Spy)
    monkeypatch.setattr(live_loop._execution, "Broker", Spy)
    cfg = {"account_deploy_limit_pct": 50, "live": {}}
    broker = live_loop.make_broker(cfg, "ACCT0001")
    assert type(broker) is Spy
    assert set(seen) == {
        "get_session",
        "designated_account",
        "live_gates",
        "serialize",
        "deploy_limit_pct",
        "hold_path",
    }
    assert seen["get_session"] is _session.get_session
    assert seen["designated_account"]() == "ACCT0001"
    assert seen["live_gates"]() == live_loop.readiness(cfg, designated="ACCT0001") != []
    assert seen["deploy_limit_pct"] == 50
    assert seen["hold_path"] == live_loop._hold_path()


class CallLog(FakeBroker):
    """`FakeBroker`, noting the name of each broker call in order."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.calls: list[str] = []

    def __getattribute__(self, name):
        value = super().__getattribute__(name)
        if not name.startswith("_") and inspect.ismethod(value):
            super().__getattribute__("calls").append(name)
        return value

    def trading_status(self):
        return {"margin_or_cash": "Cash", "day_trade_count": 0}


def _calls(tmp_path, monkeypatch, *, further: bool) -> list[list[str]]:
    monkeypatch.setattr(live_loop, "halt_flag_path", lambda: str(tmp_path / "none"))
    db_path = _init_db(tmp_path)
    cfg = _config()
    if further:
        cfg["_live_account"] = {"login": "margin", "enabled": True}
    broker = CallLog(statuses={"ORD1": {"status": "Filled", "price": "1.05", "filled": True}})
    out = []
    for _ in range(3):
        broker.calls.clear()
        live_loop.run_once(cfg, _entry_snapshot(), db_path, broker, live=True, log=lambda *_: None)
        out.append(list(broker.calls))
    return out


def test_the_main_account_s_broker_calls_over_three_ticks(tmp_path, monkeypatch):
    """Enter, confirm the fill, hold."""
    assert _calls(tmp_path, monkeypatch, further=False) == [
        ["working_orders", "place"],
        ["working_orders", "status"],
        ["working_orders"],
    ]


def test_a_further_login_also_reads_its_trading_status(tmp_path, monkeypatch):
    assert _calls(tmp_path, monkeypatch, further=True) == [
        ["working_orders", "trading_status", "place"],
        ["working_orders", "status", "trading_status"],
        ["working_orders", "trading_status"],
    ]


STATUS_KEYS = [
    "arm",
    "arm_ready",
    "armed_for",
    "breaker_tripped",
    "broker_health",
    "broker_held",
    "criticals_today",
    "daily_loss_halt_dollars",
    "date",
    "disarm_time",
    "dry_run",
    "enable_live_trading",
    "entries_today",
    "entry_intents",
    "entry_window",
    "halt_flag",
    "kill",
    "ledger_unreadable",
    "live_account",
    "live_db",
    "login",
    "max_open_bp_dollars",
    "max_structures_per_day",
    "ok",
    "on_halt",
    "open_ics",
    "open_positions",
    "orphaned_orders",
    "overdue_settlement",
    "pending_orders",
    "per_side_stop_management",
    "quantity",
    "same_index_elsewhere",
    "session_settled",
    "stop_trigger_ratio",
    "supervisor_fresh",
    "symbol",
    "unmet_gates",
]


@pytest.mark.parametrize("login", [None, "margin"])
def test_the_status_keys(login, reads):
    live_account.activate(login)
    status = live_loop.run_status(_config(), designated="ACCT0001")
    assert sorted(status) == STATUS_KEYS
    assert status["live_account"] == FILES[login]["key"] and status["login"] == (login or "main")
