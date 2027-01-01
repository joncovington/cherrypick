"""The ladder's second real account, on another broker login (`live_accounts.<login>`): its name, its
block, its files, its credentials, its status and what it may not do yet. No keyring is ever read."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from cherrypick.core import alpaca, execution
from cherrypick.core import auth as _auth
from cherrypick.core import home as _home
from cherrypick.core import live as _live
from test_live_pairs import OWN, _files
from test_live_tick import ACCOUNT, at, live_config

from cherrypick.ladder import cli, credentials, live_account, live_db, live_gates, live_loop, live_tick
from cherrypick.ladder import pair_compare as _pair_compare

LOGIN = "margin"
THEIRS = "98765430000"
PAIR = "alpaca.paper"
ENTRY = {
    **{k: v for k, v in OWN.items() if k != "stage"},
    "dry_run": True,
    "arm_persists": False,
    "symbols": ["SOXL"],
    "max_open_lots": 2,
    "max_open_lots_total": 2,
    "max_open_dollars": 600,
}


@pytest.fixture(autouse=True)
def main_again():
    yield
    live_account.activate(None)


@pytest.fixture(autouse=True)
def suite(managed_home):
    managed_home.mkdir(parents=True, exist_ok=True)
    doc = {
        "broker": {
            "logins": [{"name": LOGIN}, {"name": "ira2"}],
            "accounts": {PAIR: {}, "tastytrade.margin": {"login": LOGIN}},
        },
        "modules": {"ladder": {"enabled": True}},
    }
    (managed_home / "config.json").write_text(json.dumps(doc), encoding="utf-8")


@pytest.fixture(autouse=True)
def keyring(monkeypatch):
    """What each keyring service's designation entry holds: main's, and each login's for the ladder."""
    held = {("cherrypick-broker.margin", "ladder"): THEIRS}

    class Store:
        def __init__(self, service_name, legacy_service_names=(), prefix="production"):
            self.service_name, self.legacy, self.prefix = service_name, tuple(legacy_service_names), prefix

        def designated_account(self):
            return held.get((self.service_name, self.prefix))

    monkeypatch.setattr(credentials, "CredentialStore", Store)
    monkeypatch.setattr(credentials, "designated_account", lambda: ACCOUNT)
    return held


def login_config(name=LOGIN, drop=(), **over) -> dict:
    cfg = live_config()
    cfg["names"]["SOXL"] = {}
    entry = {k: v for k, v in {**ENTRY, **over}.items() if k not in drop}
    return {**cfg, "live_accounts": {name: entry}}


def write_config(tmp_path, cfg) -> str:
    path = tmp_path / "ladder.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    return str(path)


def view(cfg=None) -> dict:
    return live_account.config_view(cfg or login_config(), LOGIN)


# --------------------------------------------------------------------------- the name and the block
@pytest.mark.parametrize(
    ("name", "why"),
    [
        ("tastytrade.margin", "live_accounts.margin"),
        ("ira3", "not in the suite config's broker.logins"),
        ("main", "`live` block"),
        ("Margin", "not a login name"),
    ],
)
def test_a_name_that_is_not_another_login_is_refused(name, why):
    with pytest.raises(live_account.LiveAccountError, match=why):
        live_account.activate(name)
    assert live_account.name() is None
    assert any(why in p for p in live_account.problems(login_config(name)))


def test_a_stage_on_a_real_account_is_refused():
    with pytest.raises(live_account.LiveAccountError, match="paper pair's key"):
        view(login_config(stage="trial"))


def test_a_login_with_no_entry_has_nothing_to_trade():
    with pytest.raises(live_account.LiveAccountError, match="no live_accounts.margin"):
        view(live_config())


def test_only_the_clock_the_splits_and_the_halt_rule_come_from_live():
    cfg = login_config()
    cfg["live"].update(session_start="09:00", disarm_at="19:00", splits=[{"fund": "TQQQ"}])
    live = view(cfg)["live"]
    assert set(live) - set(ENTRY) == {"session_start", "disarm_at", "splits", "on_halt"}
    assert {k: live[k] for k in ENTRY} == ENTRY
    assert (live["session_start"], live["disarm_at"]) == ("09:00", "19:00")
    assert cfg["live"]["dry_run"] is False  # the main block is untouched


@pytest.mark.parametrize(
    "limit",
    [
        "lot_dollars",
        "max_open_lots",
        "max_open_lots_total",
        "correlated_groups",
        "max_open_lots_per_group",
        "max_open_dollars",
        "drawdown_breaker_frac",
        "hospital_alert_days",
    ],
)
def test_a_limit_the_login_leaves_out_is_refused_not_filled_in(limit):
    assert any(limit in p for p in live_gates.limit_problems(view(login_config(drop=(limit,)))["live"]))


@pytest.mark.parametrize("switch", ["enabled", "gate0_confirmed", "arm", "symbols"])
def test_a_permission_the_login_leaves_out_is_not_main_s(switch):
    assert switch not in view(login_config(drop=(switch,)))["live"]


# --------------------------------------------------------------------------- not a paper pair
def test_a_login_is_real_money_to_every_question():
    live_account.activate(LOGIN)
    assert live_account.login() == LOGIN and live_account.name() == LOGIN
    assert not live_account.on_paper() and not live_account.arm_exempt() and live_account.stage() is None
    assert live_account.id_tag() == ""
    live_account.activate(PAIR)
    assert live_account.on_paper() and live_account.login() is None
    live_account.activate(None)
    assert live_account.login() is None


def test_a_login_gets_tastytrade_s_adapter_on_its_own_session_and_account(monkeypatch):
    built, stores = {}, []
    monkeypatch.setattr(_auth, "SessionManager", lambda store: stores.append(store) or _Sessions())
    original = execution.Broker.__init__
    monkeypatch.setattr(
        execution.Broker, "__init__", lambda self, **kw: (built.update(kw), original(self, **kw))[1]
    )
    live_account.activate(LOGIN)
    adapter = live_tick.make_broker(view())
    assert isinstance(adapter, execution.Broker) and not isinstance(adapter, alpaca.AlpacaBroker)
    # Its own service and nothing behind it: a fallback would trade main's account under this name.
    assert [(s.service_name, s.legacy) for s in stores] == [("cherrypick-broker.margin", ())]
    assert built["designated_account"]() == THEIRS
    live_account.activate(None)
    live_tick.make_broker(live_config())
    assert stores[1] is credentials.store


class _Sessions:
    def get_session(self):
        raise AssertionError("no test opens a session")


@pytest.mark.parametrize(("own", "dry"), [(True, True), (False, False), (None, True), ("false", True)])
def test_a_login_reads_dry_run_from_its_own_block(own, dry):
    live_account.activate(LOGIN)
    cfg = login_config(dry_run=own)
    cfg["live"]["dry_run"] = not dry
    assert live_tick.dry_run(view(cfg)) is dry


# --------------------------------------------------------------------------- files
def test_a_login_s_files_and_keys_are_its_own():
    main, main_record = _files(), live_loop.arm_record_path()
    live_account.activate(PAIR)
    live_account.use_stage("on")
    pair = _files()
    live_account.activate(LOGIN)
    folder = _home.home() / "data" / "ladder" / LOGIN
    assert _files() == {
        "ledger": folder / "live_trades.db",
        "orphans": folder / "live_orphans.json",
        "checks": folder / "live_checks.json",
        "hold": folder / "live_held.json",
        "lock": folder / "live_once.lock",
        "log": _home.logs_dir("ladder") / "ladder_live.margin.log",
    }
    assert not set(_files().values()) & (set(main.values()) | set(pair.values()))
    assert live_account.live_key() == "ladder.margin"
    assert Path(live_loop.arm_record_path()) == _home.state_dir() / "ladder.margin-live-arm.json"
    assert live_loop.arm_record_path() != main_record
    live_account.activate(None)
    assert _files() == main and live_loop.arm_record_path() == main_record


# --------------------------------------------------------------------------- --status
def test_status_answers_for_the_login_over_its_own_files(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(live_tick, "make_broker", lambda _config: pytest.fail("--status reached a broker"))
    _live.write_arm_record("ladder", date="2026-11-23", at="t", armed_by="test")
    live_account.activate(LOGIN)
    conn = live_db.connect()
    order = {"client_id": "ldr.b.x", "side": "buy", "symbol": "SOXL", "shares": 8, "limit_price": 33.0}
    live_db.save_order(conn, order)
    conn.commit()
    conn.close()
    main_keys = _status_keys_of_main()
    cfg = write_config(tmp_path, login_config())
    assert live_loop.main(["--config", cfg, "--login", LOGIN, "--status"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert set(out) == main_keys
    assert (out["open_lots"], out["working_orders"]) == (0, 1)
    assert out["account"] == "****0000" and out["dry_run"] is True
    assert out["armed_since"] is None and out["armed_today"] is False  # main's arm is not this one's


def _status_keys_of_main() -> set[str]:
    before = live_account.name()
    live_account.activate(None)
    keys = set(live_loop.status(live_config(), when=at("09:00")))
    live_account.activate(before)
    return keys


def test_status_names_its_own_setup():
    live_account.activate(LOGIN)
    out = live_loop.status(view(), designated="", when=at("09:00"))
    [gate] = [g for g in out["gates"] if g["name"] == "account.designated"]
    assert "--module ladder --login margin" in gate["reason"]


def test_two_real_accounts_on_one_broker_account_block_everything(keyring):
    live_account.activate(LOGIN)

    def own():
        [gate] = [g for g in live_loop.gates_now(view(), when=at("09:00")) if g.name == "account.own"]
        return gate

    assert own().ok
    keyring[("cherrypick-broker.margin", "ladder")] = ACCOUNT  # main's
    assert not own().ok and own().blocks == "all" and "main" in own().reason
    cfg = login_config()
    cfg["live_accounts"]["ira2"] = {**ENTRY}
    keyring[("cherrypick-broker.margin", "ladder")] = THEIRS
    keyring[("cherrypick-broker.ira2", "ladder")] = THEIRS
    [gate] = [g for g in live_loop.gates_now(view(cfg), when=at("09:00")) if g.name == "account.own"]
    assert not gate.ok and "ira2" in gate.reason


def test_main_has_not_a_login_s_gate():
    names = {g.name for g in live_loop.gates_now(live_config(), when=at("09:00"))}
    assert "account.own" not in names


def test_a_session_check_is_a_paper_pair_s(capsys):
    assert live_loop.main(["--login", LOGIN, "--check"]) == 1
    assert "paper pair" in json.loads(capsys.readouterr().out)["error"]


def test_the_pair_report_takes_no_real_account():
    with pytest.raises(live_account.LiveAccountError):
        _pair_compare.compare(login_config(), LOGIN)
    assert live_account.name() is None


# --------------------------------------------------------------------------- cli check
def _check(tmp_path, capsys, cfg) -> list[str]:
    cli.main(["--config", write_config(tmp_path, cfg), "check"])
    answer = json.loads(capsys.readouterr().out)
    assert answer["ok"] is True  # a bad live account stops only itself, never the paper loop
    return answer.get("live_accounts", [])


def test_check_passes_a_good_second_account(tmp_path, capsys):
    assert _check(tmp_path, capsys, login_config()) == []


def test_check_names_what_is_wrong_with_a_real_entry(tmp_path, capsys):
    [line] = _check(tmp_path, capsys, login_config(lot_dollars=0))
    assert line.startswith("live_accounts.margin: lot_dollars")
    [line] = _check(tmp_path, capsys, login_config(stage="on"))
    assert "stage" in line


def _notes(tmp_path, capsys, cfg) -> list[str]:
    cli.main(["--config", write_config(tmp_path, cfg), "check"])
    answer = json.loads(capsys.readouterr().out)
    assert answer["ok"] is True and "live_accounts" not in answer
    return answer.get("notes", [])


def _hold(name, symbol, shares, price):
    folder = _home.home() / "data" / "ladder"
    path = folder / "live_trades.db" if name == "main" else folder / name / "live_trades.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = live_db.connect(str(path))
    row = {
        "position_id": f"session:{symbol}:2026-11-20:1", "arm": "session", "symbol": symbol,
        "entry_rule": "session", "target_rule": "fixed", "quantity": shares, "buy_price": price,
        "buy_level": price, "buy_session": "2026-11-20", "buy_time": "2026-11-20T10:00:00-05:00",
        "status": "open", "entry_value": -shares * price,
    }  # fmt: skip
    live_db.save_position(conn, row)
    conn.commit()
    conn.close()


def test_check_says_nothing_of_accounts_that_share_nothing(tmp_path, capsys):
    cfg = login_config()
    cfg["live"]["correlated_groups"] = cfg["live_accounts"][LOGIN]["correlated_groups"] = {}
    assert _notes(tmp_path, capsys, cfg) == []


def test_a_symbol_two_accounts_trade_is_named_with_what_it_holds_and_blocks_nothing(tmp_path, capsys):
    cfg = login_config(symbols=["SOXL", "tqqq"], correlated_groups={})
    cfg["live"]["correlated_groups"] = {}
    _hold("main", "TQQQ", 3, 90.0)
    _hold(LOGIN, "TQQQ", 2, 80.0)
    [line] = _notes(tmp_path, capsys, cfg)
    assert "TQQQ trades in main and margin" in line and "$430.00" in line and "SOXL" not in line
    live_account.activate(LOGIN)
    status = live_loop.status(view(cfg), when=at("09:00"))
    [row] = status["overlap"]
    assert row["symbols"] == ["TQQQ"] and row["open_dollars"] == 430.0 and row["can_sell_at_a_loss"] == []
    assert status["unmet_gates"] == ["arm.record"]


def test_a_correlated_group_two_accounts_trade_is_named(tmp_path, capsys):
    cfg = login_config(correlated_groups={"semis": ["TQQQ", "SOXL"]})
    cfg["live"]["correlated_groups"] = {}
    [line] = _notes(tmp_path, capsys, cfg)
    assert line.startswith("semis (SOXL, TQQQ) trades in main and margin")


def test_an_unreadable_ledger_makes_the_dollars_unknown(tmp_path, capsys):
    path = _home.home() / "data" / "ladder" / "live_trades.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("not a database", encoding="utf-8")
    lines = _notes(tmp_path, capsys, login_config(symbols=["TQQQ"]))
    assert "unknown together" in lines[0]


@pytest.mark.parametrize("arm", ["session", "decay"])
def test_a_wash_sale_is_named_only_for_a_rule_that_can_sell_at_a_loss(tmp_path, capsys, arm):
    cfg = login_config(symbols=["TQQQ"], arm=arm)
    lines = [line for line in _notes(tmp_path, capsys, cfg) if "wash sale" in line]
    assert len(lines) == (arm == "decay") and all("margin can sell at a loss" in line for line in lines)


def test_an_account_switched_off_counts_only_for_what_it_still_holds(tmp_path, capsys):
    cfg = login_config(symbols=["TQQQ"], enabled=False, correlated_groups={})
    cfg["live"]["correlated_groups"] = {}
    assert _notes(tmp_path, capsys, cfg) == []
    _hold(LOGIN, "TQQQ", 2, 80.0)
    assert len(_notes(tmp_path, capsys, cfg)) == 1


def test_a_leftover_total_is_said_to_be_unread_once(tmp_path, capsys):
    cfg = {**login_config(), "live_total": {"max_open_dollars": 1}}
    lines = _notes(tmp_path, capsys, cfg)
    assert len([line for line in lines if "live_total is no longer read" in line]) == 1
