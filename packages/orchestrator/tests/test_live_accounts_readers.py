"""A paper pair (`live_accounts."alpaca.paper"` in MEIC's config) is no live account to the suite.

Its ledger holds simulated trades, so no surface that settles, reports, announces, guards or watches real
money may read it. Each test runs one of those surfaces with the pair enabled and holding a trade, beside
a real further account that the same surface must still see."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from cherrypick.orchestrator import (
    accounts,
    brokerstatus,
    configedit,
    execution,
    jobspec,
    livearm,
    livefills,
    livepositions,
    livesettle,
    managesnap,
    secretsops,
    supervisor,
    watchdog,
)
from cherrypick.orchestrator import config as cfgmod

pytestmark = pytest.mark.unit

PAIR = "alpaca.paper"
NOW = datetime(2026, 11, 11, 15, 0, tzinfo=timezone.utc)


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path))
    monkeypatch.setattr(cfgmod, "STATE_DIR", tmp_path / "state")
    suite = {
        "broker": {
            "logins": [{"name": "margin"}],
            "accounts": {"tastytrade.margin": {"login": "margin"}, PAIR: {}},
        },
        "modules": {
            "meic": {
                "enabled": True,
                "path": ".",
                "live": {"task_name": "t", "status_argv": ["-m", "x", "--status"]},
                "paper": {"fee_reconcile_at": "17:15", "fee_reconcile_argv": ["-m", "fees"]},
            }
        },
    }
    meic = {
        "live": {"symbol": "SPX", "arm": "main-arm"},
        "live_accounts": {
            "margin": {"enabled": True, "symbol": "XSP", "arm": "margin-arm"},
            PAIR: {"enabled": True, "symbol": "SPX", "arm": "paper-arm"},
        },
    }
    (tmp_path / "config").mkdir()
    (tmp_path / "config.json").write_text(json.dumps(suite), encoding="utf-8")
    (tmp_path / "config" / "meic.json").write_text(json.dumps(meic), encoding="utf-8")
    (tmp_path / "state").mkdir()
    for key in ("margin", PAIR):
        folder = tmp_path / "data" / "meic" / key
        folder.mkdir(parents=True)
        conn = sqlite3.connect(folder / "meic_trades.db")
        conn.execute("CREATE TABLE ic_trades (id INTEGER PRIMARY KEY)")
        conn.execute("INSERT INTO ic_trades DEFAULT VALUES")
        conn.commit()
        conn.close()
        record = tmp_path / "state" / f"meic.{key}-live-arm.json"
        record.write_text(json.dumps({"date": "2026-11-11"}), encoding="utf-8")
    return suite


class _Answer:
    stdout, stderr, returncode = '{"ok": true, "legs": [], "settled": []}', "", 0


@pytest.fixture
def runs(monkeypatch):
    """Every module command a surface runs, as argv."""
    seen = []
    monkeypatch.setattr(
        "cherrypick.orchestrator.doctor._run", lambda root, argv, **_: seen.append(argv) or _Answer
    )
    return seen


def test_a_paper_pair_is_not_a_live_account(cfg):
    assert cfgmod.live_accounts(cfg, "meic") == ["margin"]


def test_live_positions(cfg, runs):
    assert set(livepositions._expected(cfg)) == {"meic", "meic.margin"}
    assert "margin" in str(runs) and PAIR not in str(runs)


def test_settle_overdue(cfg, runs):
    class Quiet:
        def __getattr__(self, _name):
            return lambda *a, **k: None

    assert set(livesettle.run(cfg, notifier=Quiet())["modules"]) == {"meic", "meic.margin"}
    assert PAIR not in str(runs)


def test_the_live_and_fee_jobs(cfg):
    jobs, _ = jobspec.derive_jobs(
        cfg, pythonw="py", launcher="run.py", now=NOW, arm_records={}, pipelines=False
    )
    ids = {j.id for j in jobs}
    assert {"meic-live", "meic-live.margin", "meic-fee-reconcile.margin"} <= ids
    assert not [j for j in jobs if PAIR in j.id and "live" in j.tags]
    assert f"meic-fee-reconcile.{PAIR}" not in ids and f"account-alerts.{PAIR}" not in ids


def test_the_arm_records(cfg):
    assert set(supervisor.read_arm_records(cfg)) == {"meic.margin"}


def test_the_watchdog_s_kill_latches(cfg, tmp_path):
    (tmp_path / "state" / "kill").mkdir()
    for key in ("margin", PAIR):
        latch = {"arm": "x", "reasons": ["net below"], "at": "2026-11-11"}
        (tmp_path / "state" / "kill" / f"meic.{key}.json").write_text(json.dumps(latch), encoding="utf-8")
    assert [f.key for f in watchdog._check_kill_latches()] == ["kill.meic.margin"]


def test_every_reader_of_the_config_key_is_known():
    """A surface that reads `live_accounts` raw would see the pair: each that does is here on purpose
    (the resolver, the designation's refusal, the arm guard, and one that loops over the resolver)."""
    source = Path(cfgmod.__file__).parent
    raw = re.compile(r"""\.get\(["']live_accounts["']\)|\[["']live_accounts["']\]""")
    readers = {f.name for f in source.rglob("*.py") if raw.search(f.read_text(encoding="utf-8"))}
    assert readers == {"config.py", "accounts.py", "configedit.py", "execution.py"}


def test_switching_the_module_off(cfg):
    asked = []
    livearm.module_off_refusal(cfg, lambda _cfg, login: asked.append(login) or {"ok": True})
    assert "margin" in asked and PAIR not in asked


def test_execution_quality(cfg, monkeypatch):
    monkeypatch.setattr(execution, "_one", lambda *a, **k: a[1])
    monkeypatch.setattr(execution, "meic_twins", dict)
    read = execution.run(cfg)
    assert "meic.margin" in str(read) and PAIR not in str(read)


def test_the_manage_snapshot(cfg, tmp_path):
    keys = {key for key, _, _ in managesnap._live_ledgers(lambda module: tmp_path / "data" / module)}
    assert {"meic", "meic.margin"} <= keys and f"meic.{PAIR}" not in keys


def test_the_one_ledger_the_notifier_and_the_live_report_read(cfg):
    assert PAIR not in str(cfgmod.live_db_path(cfg["modules"]["meic"], "meic"))


def test_the_logins_the_fill_alerts_and_reconcile_loop_over(cfg):
    assert cfgmod.broker_login_names(cfg) == ["main", "margin"]


def test_an_account_change_cannot_name_it(cfg):
    out = accounts.set_login_account(cfg, "meic", PAIR, "0001")
    assert out["ok"] is False and "not a login name" in out["error"]


def test_the_login_status(cfg, monkeypatch):
    class Store:
        def __init__(self, *a, **k):
            pass

        def get_secret(self, _key):
            return None

    assert PAIR not in str(secretsops.login_status(cfg, Store))


def test_the_pair_s_arm_is_guarded_like_any_live_arm(cfg):
    assert configedit._live_arm_names() == ["main-arm", "margin-arm", "paper-arm"]


@pytest.mark.parametrize("module", ["meic", "ladder"])
def test_a_pair_s_failing_broker_and_order_ids_reach_no_real_alert(cfg, tmp_path, module):
    failing = {"failing_since": NOW.isoformat(), "last_error_at": NOW.isoformat()}
    published = tmp_path / "state" / "live_known_orders"
    published.mkdir()
    for key in ("margin", PAIR):
        folder = tmp_path / "data" / module / key
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "live_broker_health.json").write_text(json.dumps(failing), encoding="utf-8")
        ids = {"at": NOW.isoformat(), "order_ids": ["1"]}
        (published / f"{module}.{key}.json").write_text(json.dumps(ids), encoding="utf-8")
    assert set(brokerstatus.health_records()) == {f"{module}.margin"}
    known, error = managesnap.real_known_orders()
    assert set(known) == {f"{module}.margin"} and error is None


# --------------------------------------------------------------------------- the ladder's pair
@pytest.fixture
def ladder(cfg, tmp_path):
    """The same suite with a ladder pair enabled beside MEIC's, holding a lot in its `on` ledger."""
    cfg["modules"]["ladder"] = {
        "enabled": True,
        "path": ".",
        "live": {"task_name": "t", "disarm_time": "20:00"},
    }
    (tmp_path / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    doc = {"live": {"arm": "session"}, "live_accounts": {PAIR: {"enabled": True, "arm": "session"}}}
    (tmp_path / "config" / "ladder.json").write_text(json.dumps(doc), encoding="utf-8")
    ladder_ledger(tmp_path / "data" / "ladder" / PAIR, lot="open")
    return cfg


def ladder_ledger(folder, *, lot=None, order_final=None):
    folder.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(folder / "live_trades.db")
    conn.execute("CREATE TABLE IF NOT EXISTS ladder_positions (id INTEGER PRIMARY KEY, status TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS ladder_orders (id INTEGER PRIMARY KEY, final INTEGER)")
    conn.execute("DELETE FROM ladder_positions")
    conn.execute("DELETE FROM ladder_orders")
    if lot:
        conn.execute("INSERT INTO ladder_positions (status) VALUES (?)", (lot,))
    if order_final is not None:
        conn.execute("INSERT INTO ladder_orders (final) VALUES (?)", (order_final,))
    conn.commit()
    conn.close()


def _jobs(cfg):
    jobs, _ = jobspec.derive_jobs(
        cfg, pythonw="py", launcher="run.py", now=NOW, arm_records={}, pipelines=False
    )
    return {j.id: j for j in jobs}


def test_the_ladder_pair_s_job(ladder):
    jobs = _jobs(ladder)
    job = jobs[f"ladder-live.{PAIR}"]
    assert job.argv[-2:] == ("--login", PAIR) and "cherrypick.ladder.live_loop" in job.argv
    assert job.enabled and "live" not in job.tags and job.trading_days_only and job.interval_seconds == 60
    assert (job.window_start, job.window_end) == ("08:00", "20:30")
    assert jobs[f"meic-live.{PAIR}"].window_start == "09:30"
    assert not [j for j in jobs if j.startswith(("account-alerts.", "ladder-fee")) and PAIR in j]


@pytest.mark.parametrize("stage", ["", "trial"])
def test_a_ladder_pair_switched_off_runs_while_it_holds(ladder, tmp_path, stage):
    doc = {"live_accounts": {PAIR: {"enabled": False}}}
    (tmp_path / "config" / "ladder.json").write_text(json.dumps(doc), encoding="utf-8")
    base = tmp_path / "data" / "ladder" / PAIR
    ladder_ledger(base)
    assert cfgmod.paper_pairs(ladder, "ladder") == []
    for held in ({"lot": "open"}, {"order_final": 0}):
        ladder_ledger(base / stage, **held)
        assert cfgmod.paper_pairs(ladder, "ladder") == [PAIR]
    ladder_ledger(base / stage, lot="closed", order_final=1)
    assert cfgmod.paper_pairs(ladder, "ladder") == [] and f"ladder-live.{PAIR}" not in _jobs(ladder)


def test_no_reader_of_real_money_sees_the_ladder_pair(ladder, tmp_path, runs, monkeypatch):
    class Quiet:
        def __getattr__(self, _name):
            return lambda *a, **k: None

    assert cfgmod.live_accounts(ladder, "ladder") == []
    key = f"ladder.{PAIR}"
    assert key not in livepositions._expected(ladder)
    assert key not in livesettle.run(ladder, notifier=Quiet())["modules"] and PAIR not in str(runs)
    assert key not in {k for k, _, _ in managesnap._live_ledgers(lambda m: tmp_path / "data" / m)}
    assert PAIR not in str(cfgmod.live_db_path(ladder["modules"]["ladder"], "ladder"))
    record = tmp_path / "state" / f"{key}-live-arm.json"
    record.write_text(json.dumps({"date": "2026-11-11"}), encoding="utf-8")
    assert key not in supervisor.read_arm_records(ladder)
    asked = []
    livearm.module_off_refusal(ladder, lambda _cfg, login: asked.append(login) or {"ok": True})
    assert PAIR not in asked
    monkeypatch.setattr(execution, "_one", lambda *a, **k: a[1])
    monkeypatch.setattr(execution, "meic_twins", dict)
    assert PAIR not in str(execution.run(ladder))


# --------------------------------------------------------------------------- the ladder's further account
@pytest.fixture
def ladder_login(ladder, tmp_path):
    """The ladder on the `margin` login too, beside its pair."""
    entry = {"enabled": True, "arm": "session"}
    doc = {"live": {"arm": "session"}, "live_accounts": {PAIR: entry, "margin": entry}}
    (tmp_path / "config" / "ladder.json").write_text(json.dumps(doc), encoding="utf-8")
    return ladder


def test_an_order_just_placed_on_the_login_is_the_ladder_s_and_wakes_its_loop(ladder_login, monkeypatch):
    event = {
        "order_id": "77", "external_identifier": "ldr.x", "status": "filled", "underlying_symbol": "TQQQ",
        "price": "93.00", "received_at": "2026-11-11T10:00:00", "seq": 1,
    }  # fmt: skip
    monkeypatch.setattr(livefills._account, "inbox_path", lambda login=None: login or "main")
    monkeypatch.setattr(
        livefills._account, "events_after", lambda path, after: [event] if path == "margin" else []
    )
    woken, sent = [], []
    monkeypatch.setattr(livefills._supervisor, "request_run", lambda job, by: woken.append(job))
    notifier = type("N", (), {"notify": lambda self, *a: sent.append(a)})()
    livefills.run(ladder_login, notifier=notifier, today="2026-11-11")
    assert woken == ["ladder-live.margin"] and sent[0][2] == "LIVE fill: ladder.margin"


def _lots_db(path, account, symbol):
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("DROP TABLE IF EXISTS ladder_positions")
    conn.execute("DROP TABLE IF EXISTS ladder_orders")
    conn.execute(
        "CREATE TABLE ladder_positions (id INTEGER PRIMARY KEY, position_id TEXT, arm TEXT, symbol TEXT,"
        " quantity INTEGER, buy_price REAL, buy_time TEXT, target_price REAL, status TEXT, account TEXT,"
        " buy_session TEXT, buy_order_id TEXT, sell_order_id TEXT)"
    )
    conn.execute(
        "CREATE TABLE ladder_orders (id INTEGER PRIMARY KEY, order_id TEXT, side TEXT, lot_id TEXT,"
        " limit_price REAL, state TEXT, final INTEGER, placed_session TEXT)"
    )
    conn.execute(
        "INSERT INTO ladder_positions (position_id, arm, symbol, quantity, buy_price, buy_time, target_price,"
        " status, account, buy_session, buy_order_id) VALUES"
        " (?, 'session', ?, 3, 90, '2026-11-11T10:00:00-05:00', 93.6, 'open', ?, '2026-11-11', '5')",
        (f"session:{symbol}:1", symbol, account),
    )
    conn.commit()
    conn.close()


def test_the_manage_snapshot_carries_each_ladder_account_s_lots(ladder_login, tmp_path):
    base = tmp_path / "data" / "ladder"
    _lots_db(base / "live_trades.db", "****1111", "SOXL")
    _lots_db(base / "margin" / "live_trades.db", "****2222", "TQQQ")
    _lots_db(base / PAIR / "live_trades.db", "****3333", "SOXL")
    lots, error = managesnap.all_ladder_lots()
    assert error is None
    assert [(x["login"], x["account"], x["symbol"]) for x in lots] == [
        ("main", "****1111", "SOXL"),
        ("margin", "****2222", "TQQQ"),
    ]
    positions, _ = managesnap.live_ledger_positions()
    assert positions["ladder.margin"]["positions"][0]["orders"] == [{"order_id": "5", "role": "entry"}]
    assert len(positions["ladder"]["positions"]) == 1 and f"ladder.{PAIR}" not in positions
    # One unreadable ledger is named and leaves the other account's lots.
    (base / "margin" / "live_trades.db").write_text("not a database")
    lots, error = managesnap.all_ladder_lots()
    assert [x["login"] for x in lots] == ["main"] and "margin" in error
