"""The live reads of a further real account (`cli <read> --live --login <login>`): its own ledger, funds,
limits and arm record, beside its own arm on paper and never the main account's follower."""

from __future__ import annotations

import json

import pytest
from cherrypick.core import live as _live
from test_live_login_tick import DAY, KEY, config, held_lot, margin  # noqa: F401 -- `margin` is a fixture
from test_live_logins import (  # noqa: F401 -- `main_again`, `suite` and `keyring` are fixtures
    LOGIN,
    keyring,
    main_again,
    suite,
    view,
    write_config,
)

from cherrypick.ladder import cli, db, live_account, paper_loop

READS = ["summary", "day", "held", "arms", "performance", "costs", "changes", "decisions", "sold"]


def followed() -> dict:
    cfg = config()
    cfg["arms"]["live-shadow"] = {"follows_live": True}
    return cfg


@pytest.fixture
def read(margin, tmp_path, capsys):  # noqa: F811
    """A lot held by the margin account, and paper's own ledger; `read(command, ...)` is the answer."""
    held_lot(margin)
    margin.conn.close()
    live_account.activate(None)
    paper = str(tmp_path / "paper_trades.db")
    db.connect(paper).close()
    path = write_config(tmp_path, followed())

    def run(command, *more) -> dict:
        capsys.readouterr()
        cli.main(["--config", path, "--db", paper, command, *more])
        return json.loads(capsys.readouterr().out)

    return run


@pytest.mark.parametrize("command", READS)
def test_every_live_read_answers_for_the_login(read, command):
    answer = read(command, "--live", "--login", LOGIN)
    assert answer["ok"] is True, answer
    assert live_account.name() is None  # the process is main's again


def test_it_reads_its_own_ledger_funds_and_limits(read):
    held = read("held", "--live", "--login", LOGIN)
    assert held["arm"] == "session" and [f["symbol"] for f in held["funds"]] == ["SOXL"]
    assert held["loss"]["limit"] == 300.0  # half of its own $600, never main's
    day = read("day", "--live", "--login", LOGIN, "--date", DAY)
    assert day["funds"] == ["SOXL"] and day["paper_twin"]["arm"] == "session"


def test_it_shows_its_own_arming(read):
    _live.record_event("ladder", "arm", armed_for=DAY, actor="main")
    assert read("day", "--live", "--login", LOGIN, "--date", DAY)["armed"]["armed_by"] is None
    _live.record_event(KEY, "arm", armed_for=DAY, actor="margin")
    assert read("day", "--live", "--login", LOGIN, "--date", DAY)["armed"]["armed_by"] == "margin"


def test_the_follower_stays_main_s():
    assert paper_loop.twin_arm(followed()) == "live-shadow"
    assert paper_loop.twin_arm(view(followed())) is None


@pytest.mark.parametrize(
    ("more", "why"),
    [
        (["--login", LOGIN], "add --live"),
        (["--live", "--login", "ira2"], "live_accounts"),
        (["--live", "--login", "nobody"], "broker.logins"),
    ],
)
def test_a_login_it_cannot_read_is_refused(read, more, why):
    answer = read("held", *more)
    assert answer["ok"] is False and why in answer["error"]


def test_without_a_login_the_reads_are_main_s(read):
    assert "no live ledger" in read("held", "--live")["error"]
