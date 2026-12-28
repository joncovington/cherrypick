"""A paper pair: a `live_accounts` entry keyed by an Alpaca account name (`alpaca.paper`).

What must hold: only that name reaches the Alpaca adapter, every real account keeps tastytrade's; a name
that is not whole and defined refuses; one broker account is traded by one pair; and the paper pair is
nobody's second bet."""

from __future__ import annotations

import copy
import json

import pytest
from cherrypick.core import alpaca, execution
from test_live_account import BASE, mem_keyring, restore  # noqa: F401 -- fixtures

from cherrypick.meic import alert_daemon, fee_reconcile, live_account, live_loop, paths
from cherrypick.meic import credentials as _creds
from cherrypick.meic import session as _session

SUITE = {
    "broker": {
        "logins": [{"name": "margin"}],
        "accounts": {
            "tastytrade.ira": {"login": "main"},
            "tastytrade.margin": {"login": "margin"},
            "tastytrade.cash": {"login": "margin"},
            "alpaca.paper": {},
        },
    }
}
PAPER = {"enabled": True, "symbol": "SPX", "arm": "pm-200"}


@pytest.fixture
def home(restore, mem_keyring, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path))
    monkeypatch.setenv("MEIC_DATA_DIR", str(tmp_path / "data" / "meic"))
    (tmp_path / "config.json").write_text(json.dumps(SUITE), encoding="utf-8")
    return tmp_path


def _cfg(**accounts):
    cfg = copy.deepcopy(BASE)
    cfg["live_accounts"] = {k.replace("__", "."): v for k, v in accounts.items()}
    return cfg


def test_adapter_resolution(home):
    kinds = {}
    for key in (None, "main", "margin", "alpaca.paper"):
        live_account.activate(key)
        kinds[key] = type(live_loop.make_broker({"live": {}}, "ACCT0001"))
    real = execution.Broker
    assert kinds == {None: real, "main": real, "margin": real, "alpaca.paper": alpaca.AlpacaBroker}


def test_the_pair_s_files_are_its_own(home):
    live_account.activate("alpaca.paper")
    assert paths.live_key() == "meic.alpaca.paper"
    assert paths.live_db_path() == home / "data" / "meic" / "alpaca.paper" / "meic_trades.db"
    assert paths.live_log_name() == "meic_live.alpaca.paper.log"


def test_the_pair_s_designation_is_alpaca_s_and_its_prices_are_main_s(home, mem_keyring):  # noqa: F811
    mem_keyring[("cherrypick-broker", "production:account_number")] = "MAIN0001"
    session = _session.get_session
    live_account.activate("alpaca.paper")
    assert _creds.store.designated_account() is None  # never main's
    mem_keyring[("cherrypick-alpaca", "production:account_number")] = "PA0ACCT0001"
    assert _creds.store.designated_account() == "PA0ACCT0001"
    assert _session.get_session is session
    data = live_loop.make_broker({"live": {}}, "PA0ACCT0001")._market_data
    assert data._get_session is session and not hasattr(data, "place")


@pytest.mark.parametrize(
    ("name", "says"),
    [
        ("alpaca.Paper", "not an account name"),
        ("alpaca.", "not an account name"),
        ("alpaca.margin", "must be one"),
        ("alpaca.main", "`main` is a login"),
        ("tastytrade.paper", "must be one"),
        ("schwab.ira", "not an account name"),
        ("alpaca.paper-2", "not in the suite config's broker.accounts"),
        ("tastytrade.margin", "trades under its login's own key: live_accounts.margin"),
        ("tastytrade.ira", "trades under its login's own key: the `live` block"),
    ],
)
def test_a_bad_name_refuses(home, name, says):
    cfg = _cfg(margin={"symbol": "XSP"}, **{name: PAPER})
    for call in (live_account.activate, lambda n: live_account.config_view(cfg, n)):
        with pytest.raises(live_account.LiveAccountError, match=says.replace("(", r"\(")):
            call(name)
    assert list(live_account.entries(cfg)) == ["margin"]  # and no other account is disturbed by it
    assert paths.live_login() == "main"


def test_an_unreadable_suite_config_names_no_account(home):
    (home / "config.json").write_text("{", encoding="utf-8")
    with pytest.raises(live_account.LiveAccountError, match="broker.accounts"):
        live_account.activate("alpaca.paper")


def test_a_stage_on_a_real_account_refuses(home):
    with pytest.raises(live_account.LiveAccountError, match="this account is real"):
        live_account.config_view(_cfg(margin={"symbol": "XSP", "stage": "dry_run"}), "margin")
    assert live_account.config_view(_cfg(alpaca__paper={**PAPER, "stage": "dry_run"}), "alpaca.paper")


def _shared(cfg, key):
    live_account.activate(key)
    return live_account.shared_account_problem(live_account.config_view(cfg, key))


def test_one_account_one_pair(home, mem_keyring):  # noqa: F811
    main, margin = (
        ("meicagent", "production:account_number"),
        ("cherrypick-broker.margin", "meic:account_number"),
    )
    mem_keyring[main], mem_keyring[margin] = "SAME0001", "SAME0001"
    mem_keyring[("cherrypick-alpaca", "production:account_number")] = "PA0ACCT0001"
    cfg = _cfg(margin={"enabled": True, "symbol": "XSP"}, alpaca__paper=PAPER)
    assert "margin" in _shared(cfg, None) and "main" in _shared(cfg, "margin")
    assert _shared(cfg, "alpaca.paper") is None
    live_account.activate("margin")
    view = live_account.config_view(cfg, "margin")
    assert any("same broker account" in u for u in live_loop.readiness(view, designated="SAME0001"))
    mem_keyring[margin] = "OTHER002"
    assert [_shared(cfg, k) for k in (None, "margin", "alpaca.paper")] == [None] * 3
    mem_keyring[margin] = "SAME0001"
    cfg["live_accounts"]["margin"]["enabled"] = False
    assert _shared(cfg, None) is None and _shared(cfg, "margin") is None


def test_one_live_account_reads_no_further_keyring_entry(home, monkeypatch):
    def refuse(*_):
        raise AssertionError("a keyring read main never made before")

    monkeypatch.setattr(live_account, "_main_store", type("S", (), {"designated_account": refuse})())
    live_account.activate(None)
    assert live_account.shared_account_problem(_cfg(margin={"enabled": False})) is None


def test_a_paper_pair_is_not_a_second_bet(home, monkeypatch):
    cfg = _cfg(alpaca__paper=PAPER, margin={"enabled": True, "symbol": "XSP"})
    monkeypatch.setattr(live_loop.paper, "load_base_config", lambda: cfg)
    live_account.activate(None)
    assert live_loop.same_index_elsewhere(cfg) == ["margin:XSP"]
    live_account.activate("alpaca.paper")
    assert live_loop.same_index_elsewhere(live_account.config_view(cfg, "alpaca.paper")) == []


def test_an_undesignated_pair_is_told_its_own_command(home):
    live_account.activate("alpaca.paper")
    view = live_account.config_view(_cfg(alpaca__paper=PAPER), "alpaca.paper")
    unmet = live_loop.readiness(view, designated=None)
    assert any("cherrypick.core.alpaca designate" in u for u in unmet)


@pytest.mark.parametrize("command", [fee_reconcile.main, alert_daemon.main])
def test_what_only_tastytrade_can_answer_refuses(home, command, capsys):
    assert command(["--login", "alpaca.paper"]) == 1
    assert "paper account" in capsys.readouterr().out and paths.live_login() == "main"
