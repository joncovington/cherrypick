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
TOTAL = {"max_open_dollars": 1800, "max_open_lots_per_group": 6, "correlated_groups": {}}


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
    return {**cfg, "live_accounts": {name: entry}, "live_total": dict(TOTAL)}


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


def test_status_says_the_login_cannot_trade_yet_and_names_its_own_setup():
    live_account.activate(LOGIN)
    out = live_loop.status(view(), when=at("09:00"))
    assert out["ready"] is False and "live.tick" in out["unmet_gates"]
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


def test_main_has_neither_of_a_login_s_gates():
    names = {g.name for g in live_loop.gates_now(live_config(), when=at("09:00"))}
    assert not names & {"account.own", "live.tick"}


# --------------------------------------------------------------------------- nothing arms or trades yet
@pytest.mark.parametrize(
    "command",
    [["--once"], ["--arm", "--confirm", "YES"], ["--install-task"], ["--disarm"], ["--check"]],
)
def test_a_login_cannot_arm_tick_or_disarm_yet(command, capsys, monkeypatch):
    monkeypatch.setattr(cli, "load_config", lambda *_a: pytest.fail("the ladder's config was read"))
    monkeypatch.setattr(live_tick, "make_broker", lambda _config: pytest.fail("a broker was built"))
    _live.write_arm_record("ladder", date="2026-11-23", at="t", armed_by="test")
    path = _live.arm_record_path("ladder")
    before = path.read_bytes()
    assert live_loop.main(["--login", LOGIN, *command]) == 1
    answer = json.loads(capsys.readouterr().out)
    assert answer["ok"] is False and "margin" in answer["error"]
    assert path.read_bytes() == before
    assert [p.name for p in _home.state_dir().glob("*-live-arm.json")] == ["ladder-live-arm.json"]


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


def test_check_names_a_fund_two_real_accounts_trade(tmp_path, capsys):
    [line] = _check(tmp_path, capsys, login_config(symbols=["SOXL", "tqqq"]))
    assert "TQQQ" in line and "`live`" in line and "SOXL" not in line
    cfg = login_config()
    cfg["live_accounts"]["ira2"] = {**ENTRY}
    lines = _check(tmp_path, capsys, cfg)
    assert len(lines) == 1 and "SOXL" in lines[0] and "ira2" in lines[0] and "margin" in lines[0]


@pytest.mark.parametrize(
    ("total", "why"),
    [
        (None, "live_total"),
        ({**TOTAL, "max_open_dollars": 0}, "live_total.max_open_dollars"),
        ({**TOTAL, "max_open_lots_per_group": 1.5}, "live_total.max_open_lots_per_group"),
        ({**TOTAL, "correlated_groups": {"semis": []}}, "live_total.correlated_groups.semis"),
        ({**TOTAL, "correlated_groups": None}, "live_total.correlated_groups"),
    ],
)
def test_check_names_a_missing_or_bad_total(tmp_path, capsys, total, why):
    cfg = login_config()
    cfg.pop("live_total")
    if total is not None:
        cfg["live_total"] = total
    [line] = _check(tmp_path, capsys, cfg)
    assert why in line


def test_a_pair_needs_no_total():
    cfg = {**live_config(), "live_accounts": {PAIR: {**OWN}}}
    cfg.pop("live_total", None)
    assert live_account.problems(cfg) == []
