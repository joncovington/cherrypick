"""A ladder pair on Alpaca paper: its name, its config, its files, its adapter, and what is refused."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from cherrypick.core import alpaca, execution
from cherrypick.core import home as _home
from cherrypick.core import live as _live
from test_live_tick import live_config

from cherrypick.ladder import cli, live_account, live_db, live_gates, live_loop, live_tick

PAIR = "alpaca.paper"
OWN = {
    "enabled": True,
    "stage": "trial",
    "gate0_confirmed": "owner 2026-12-28",
    "arm": "session",
    "symbols": ["TQQQ"],
    "lot_dollars": 300,
    "max_open_lots": 4,
    "max_open_lots_total": 4,
    "correlated_groups": {},
    "max_open_lots_per_group": 4,
    "max_open_dollars": 1200,
    "drawdown_breaker_frac": 0.5,
    "hospital_alert_days": 18,
}


@pytest.fixture(autouse=True)
def main_again():
    yield
    live_account.activate(None)


@pytest.fixture(autouse=True)
def suite(managed_home):
    managed_home.mkdir(parents=True, exist_ok=True)
    accounts = {
        PAIR: {},
        "alpaca.paper-two": {},
        "tastytrade.ira": {"login": "main"},
        "tastytrade.margin": {"login": "margin"},
    }
    (managed_home / "config.json").write_text(
        json.dumps({"broker": {"accounts": accounts}, "modules": {"ladder": {"enabled": True}}}),
        encoding="utf-8",
    )


def pair_config(name=PAIR, drop=(), **over) -> dict:
    entry = {k: v for k, v in {**OWN, **over}.items() if k not in drop}
    return {**live_config(), "live_accounts": {name: entry}}


# --------------------------------------------------------------------------- the name and the block
@pytest.mark.parametrize(
    ("name", "why"),
    [
        ("tastytrade.margin", "not built"),
        ("tastytrade.ira", "not built"),
        ("margin", "not an account name"),
        ("alpaca.margin", "must be one"),
        ("Alpaca.paper", "not an account name"),
        ("alpaca.paper-three", "not in the suite config"),
    ],
)
def test_a_name_that_is_not_a_paper_account_is_refused(name, why):
    with pytest.raises(live_account.LiveAccountError, match=why):
        live_account.activate(name)
    assert not live_account.on_paper()
    assert any(why in p for p in live_account.problems(pair_config(name)))


@pytest.mark.parametrize(
    ("over", "why"),
    [
        ({"dry_run": False}, "dry_run"),
        ({"arm_persists": True}, "arm_persists"),
        ({"stage": "live"}, "stage"),
        ({"stage": None}, "stage"),
    ],
)
def test_a_block_that_says_twice_whether_it_sends_is_refused(over, why):
    with pytest.raises(live_account.LiveAccountError, match=why):
        live_account.config_view(pair_config(**over), PAIR)
    assert any(why in p for p in live_account.problems(pair_config(**over)))


def test_a_pair_with_no_entry_has_nothing_to_trade():
    with pytest.raises(live_account.LiveAccountError, match="no live_accounts"):
        live_account.config_view(live_config(), PAIR)


def test_a_missing_stage_is_dry_run():
    live = live_account.config_view(pair_config(drop=("stage",)), PAIR)["live"]
    assert live["stage"] == "dry_run" and live["dry_run"] is True


@pytest.mark.parametrize("stage", ["trial", "on"])
def test_the_other_stages_send(stage):
    assert live_account.config_view(pair_config(stage=stage), PAIR)["live"]["dry_run"] is False


def test_two_pairs_on_the_one_stored_account_both_refuse():
    cfg = pair_config()
    assert live_account.shared_account_problem(cfg, PAIR) is None
    cfg["live_accounts"]["alpaca.paper-two"] = {**OWN}
    assert "alpaca.paper-two" in live_account.shared_account_problem(cfg, PAIR)
    assert PAIR in live_account.shared_account_problem(cfg, "alpaca.paper-two")
    cfg["live_accounts"]["alpaca.paper-two"]["enabled"] = False
    assert live_account.shared_account_problem(cfg, PAIR) is None


# --------------------------------------------------------------------------- nothing carried over
def test_only_the_clock_and_the_splits_come_from_live():
    cfg = pair_config()
    cfg["live"].update(session_start="09:00", disarm_at="19:00", splits=[{"fund": "TQQQ"}])
    view = live_account.config_view(cfg, PAIR)["live"]
    assert set(view) - set(OWN) == {"session_start", "disarm_at", "splits", "dry_run"}
    assert (view["session_start"], view["disarm_at"]) == ("09:00", "19:00")
    own = live_account.config_view(pair_config(session_start="10:00", splits=[]), PAIR)["live"]
    assert own["session_start"] == "10:00" and own["splits"] == []
    assert cfg["live"]["dry_run"] is False and "stage" not in cfg["live"]  # the real block is untouched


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
def test_a_limit_the_pair_leaves_out_is_refused_not_filled_in(limit):
    view = live_account.config_view(pair_config(drop=(limit,)), PAIR)
    assert any(limit in p for p in live_gates.limit_problems(view["live"]))


# --------------------------------------------------------------------------- files
def _files() -> dict[str, Path]:
    return {
        "ledger": Path(live_db.live_db_path()),
        "orphans": Path(live_tick.orphans_path()),
        "checks": Path(live_tick.checks_path()),
        "hold": Path(live_tick.hold_path()),
        "lock": Path(live_tick.once_lock_path()),
        "log": Path(live_tick.log_file()),
    }


def test_a_pair_s_files_are_its_own():
    real = _files()
    live_account.activate(PAIR)
    home = _home.home() / "data" / "ladder" / PAIR
    assert live_account.live_key() == "ladder.alpaca.paper"
    seen = set(real.values())
    for stage, folder in (("dry_run", home / "dry_run"), ("trial", home / "trial"), ("on", home)):
        live_account.use_stage(stage)
        files = _files()
        assert files == {
            "ledger": folder / "live_trades.db",
            "orphans": folder / "live_orphans.json",
            "checks": folder / "live_checks.json",
            "hold": home / "live_held.json",
            "lock": home / "live_once.lock",
            "log": _home.logs_dir("ladder") / "ladder_live.alpaca.paper.log",
        }
        assert not seen & {files[k] for k in ("ledger", "orphans", "checks")}
        seen |= {files[k] for k in ("ledger", "orphans", "checks")}
        assert not set(real.values()) & set(files.values())
    live_account.activate(None)
    assert _files() == real


# --------------------------------------------------------------------------- the adapter
def test_adapter_resolution():
    """The real account gets tastytrade's adapter whatever `live_accounts` holds; a pair gets Alpaca's."""
    cfg = pair_config()
    real = live_tick.make_broker(cfg)
    assert isinstance(real, execution.Broker) and not isinstance(real, alpaca.AlpacaBroker)
    live_account.activate(PAIR)
    live_account.use_stage("trial")
    pair = live_tick.make_broker(live_account.config_view(cfg, PAIR))
    assert isinstance(pair, alpaca.AlpacaBroker)


# --------------------------------------------------------------------------- commands
@pytest.mark.parametrize("verb", [["--once"], ["--status"], ["--install-task"], ["--disarm"]])
def test_no_command_runs_for_a_pair_yet(verb, capsys, tmp_path):
    """The supervisor's paper-pair job reads the config, so it could start one before its tick exists: the
    real ladder's tick, run in its place, would take the real arm record away."""
    path = tmp_path / "ladder.json"
    path.write_text(json.dumps(pair_config()), encoding="utf-8")
    _live.write_arm_record("ladder", date="2026-11-20", at="t", armed_by="test")
    before = _live.arm_record_path("ladder").read_bytes()
    code = live_loop.main(["--config", str(path), "--login", PAIR, *verb])
    answer = json.loads(capsys.readouterr().out)
    assert _live.arm_record_path("ladder").read_bytes() == before
    assert code == 1 and "not built" in answer["error"]
    assert not (_home.home() / "data" / "ladder").exists()


def test_a_bad_name_is_an_answer_not_a_traceback(capsys):
    assert live_loop.main(["--login", "tastytrade.margin", "--once"]) == 1
    assert "not built" in json.loads(capsys.readouterr().out)["error"]


def test_check_names_a_bad_pair_without_calling_paper_broken(capsys, tmp_path):
    path = tmp_path / "ladder.json"
    path.write_text(json.dumps(pair_config(dry_run=True)), encoding="utf-8")
    cli.main(["--config", str(path), "check"])
    answer = json.loads(capsys.readouterr().out)
    assert answer["ok"] is True and "dry_run" in answer["live_accounts"][0]
    path.write_text(json.dumps(pair_config()), encoding="utf-8")
    cli.main(["--config", str(path), "check"])
    assert "live_accounts" not in json.loads(capsys.readouterr().out)
