"""`pair-compare`: a paper pair's lots beside the real ladder's and paper's twin, over fixture ledgers."""

from __future__ import annotations

import json
from datetime import datetime

import pytest
from cherrypick.core import home as _home
from test_live_pairs import PAIR, main_again, pair_config, suite  # noqa: F401 -- fixtures

from cherrypick.ladder import cli, db, live_db

DAY, EARLIER, LATER = "2026-11-24", "2026-11-23", "2026-11-25"


def _at(day, clock):
    return f"{day}T{clock}:00-05:00"


def _lot(conn, arm, day, n, *, clock="10:00", level=93.0, shares=3, sold=None, fees=0.02, **over):
    row = {
        "position_id": f"{arm}:TQQQ:{day}:{n}", "arm": arm, "symbol": "TQQQ", "entry_rule": "session",
        "target_rule": "fixed", "quantity": shares, "buy_level": level, "buy_price": level,
        "buy_session": day, "buy_time": _at(day, clock), "status": "open",
        "entry_value": round(-shares * level, 2),
    }  # fmt: skip
    if sold:
        gross = round(shares * (sold - level), 2)
        row.update(
            status="closed", sell_price=sold, sell_session=day, exit_value=round(shares * sold, 2),
            gross_pnl=gross, fees=fees, settlement=0.0, slippage=0.0, net_pnl=round(gross - fees, 2),
        )  # fmt: skip
    live_db.save_position(conn, {**row, **over})


def _ran(conn, day, clock="10:00"):
    at = datetime.fromisoformat(_at(day, clock)).timestamp()
    live_db.record_iteration(conn, ran_at=at, session_date=day, phase="live", status="ok")


def _said(conn, day, reason, *, mode="blocked", arm="session", clock="10:00"):
    live_db.record_decision(
        conn, trade_date=day, arm=arm, symbol="TQQQ", mode=mode, reason=reason, accepted=False
    )
    conn.execute(
        "UPDATE ladder_decisions SET first_ts = ?, last_ts = ? WHERE reason = ?",
        (_at(day, clock), _at(day, clock), reason),
    )
    conn.commit()


@pytest.fixture
def books():
    base = _home.home() / "data" / "ladder"
    for folder in (base / PAIR / "trial", base / PAIR / "dry_run"):
        folder.mkdir(parents=True)
    out = {
        "pair": live_db.connect(str(base / PAIR / "live_trades.db")),
        "trial": live_db.connect(str(base / PAIR / "trial" / "live_trades.db")),
        "live": live_db.connect(str(base / "live_trades.db")),
        "paper": db.connect(str(base / "paper_trades.db")),
    }
    for name in ("pair", "live", "paper"):
        _ran(out[name], DAY)
    yield out
    for conn in out.values():
        conn.close()


@pytest.fixture
def ask(books, tmp_path, capsys):
    def run(*argv, **over):
        cfg = pair_config(**{"stage": "on", "start_date": DAY, **over})
        cfg["arms"]["live-shadow"] = {"enabled": True, "follows_live": True}
        path = tmp_path / "ladder.json"
        path.write_text(json.dumps(cfg), encoding="utf-8")
        capsys.readouterr()
        code = cli.main(["--config", str(path), "pair-compare", "--login", PAIR, *argv])
        return code, json.loads(capsys.readouterr().out)

    return run


def test_one_row_per_level_with_each_side_s_own_money(books, ask):
    _lot(books["pair"], "session", DAY, 1, sold=96.72, fees=0.03, fees_source="modeled_alpaca")
    _lot(books["live"], "session", DAY, 1, sold=96.80, fees=0.01)
    _lot(books["paper"], "live-shadow", DAY, 1, sold=96.72)
    _lot(books["paper"], "session", DAY, 1, sold=99.0)  # another paper arm: not the twin
    code, said = ask()
    assert code == 0 and said["shadow_arm"] == "live-shadow"
    [row] = said["rows"]
    assert (row["session"], row["symbol"], row["step"], row["verdict"]) == (DAY, "TQQQ", 1, "same")
    assert row["missing"] == {}
    assert row["pair"]["net_pnl"] == 11.13 and row["pair"]["fees_source"] == "modeled_alpaca"
    totals = said["totals"]
    assert (totals["sessions"], totals["live_sessions"]) == (1, 1)
    assert [totals[s]["net_pnl"] for s in ("pair", "live", "paper")] == [11.13, 11.39, 11.14]
    assert set(totals) == {"sessions", "live_sessions", "pair", "live", "paper"}  # never one over all


@pytest.mark.parametrize(
    ("reason", "word"),
    [
        ("name_cap_full", "cap"),
        ("dollar_ceiling", "cap"),
        ("settled_cash_short (needs 279.00, settled 0.00)", "settled_cash"),
        ("halted", "halted"),
        ("no_fresh_quote", "no_fresh_quote"),
        (None, None),
    ],
)
def test_a_level_a_side_did_not_buy_says_why(books, ask, reason, word):
    _lot(books["pair"], "session", DAY, 1)
    _lot(books["paper"], "live-shadow", DAY, 1)
    if reason:
        _said(books["live"], DAY, reason)
    [row] = ask()[1]["rows"]
    assert row["verdict"] == "only_pair_and_paper" and row["missing"] == {"live": word}


def test_a_block_from_another_hour_is_no_reason_and_a_stopped_loop_is(books, ask):
    _lot(books["pair"], "session", DAY, 1, clock="15:00")
    _said(books["live"], DAY, "halted", clock="10:00")
    _said(books["paper"], DAY, "total_cap_full", mode="entry", arm="live-shadow", clock="15:01")
    [row] = ask()[1]["rows"]
    assert row["missing"] == {"live": "not_running", "paper": "cap"}


def test_an_order_that_rested_and_never_filled(books, ask):
    _lot(books["paper"], "live-shadow", DAY, 1)
    order = {"client_id": "a", "side": "buy", "symbol": "TQQQ", "shares": 3, "limit_price": 93.0,
             "placed_session": DAY, "final": 1, "state": "cancelled"}  # fmt: skip
    live_db.save_order(books["pair"], order)
    [row] = ask()[1]["rows"]
    assert row["missing"] == {"pair": "not_filled", "live": None}


def test_open_lots_are_marked_in_their_own_column(books, ask):
    _lot(books["pair"], "session", DAY, 1)
    _lot(books["pair"], "session", DAY, 2, level=86.49, sold=90.0)
    said = ask()[1]
    assert said["totals"]["pair"]["open_mark"] is None  # paper recorded no bid
    db.record_snapshot(
        books["paper"],
        ts=_at(DAY, "15:59"),
        trade_date=DAY,
        symbol="TQQQ",
        kind="tick",
        status="ok",
        bid=95.0,
    )
    said = ask()[1]
    assert said["rows"][0]["pair"]["open_mark"] == 6.0 and said["marks"]["TQQQ"]["bid"] == 95.0
    total = said["totals"]["pair"]
    assert (total["lots"], total["closed"], total["open"], total["open_mark"]) == (2, 1, 1, 6.0)
    assert total["net_pnl"] == 10.51


def test_totals_add_up_and_a_missing_fee_leaves_no_net(books, ask):
    _lot(books["pair"], "session", DAY, 1, sold=96.72)
    _lot(books["pair"], "session", DAY, 2, level=86.49, sold=90.0)
    total = ask()[1]["totals"]["pair"]
    assert total["gross_pnl"] == round(total["entry_value"] + total["exit_value"], 2) == 21.69
    assert total["net_pnl"] == round(total["gross_pnl"] - total["fees"], 2) == 21.65
    _lot(books["pair"], "session", DAY, 3, level=80.0, sold=84.0, fees=0, net_pnl=None)
    books["pair"].execute("UPDATE ladder_positions SET fees = NULL WHERE net_pnl IS NULL")
    books["pair"].commit()
    total = ask()[1]["totals"]["pair"]
    assert total["closed"] == 3 and total["gross_pnl"] == 33.69
    assert total["fees"] is None and total["net_pnl"] is None


def test_which_sessions_count(books, ask):
    for day in (EARLIER, LATER):
        _ran(books["pair"], day)
        _lot(books["pair"], "session", day, 1, sold=96.72)
        _lot(books["paper"], "live-shadow", day, 1, sold=96.72)
    _ran(books["paper"], EARLIER)
    _lot(books["trial"], "session", DAY, 1, sold=96.72)
    said = ask()[1]
    assert [r["session"] for r in said["rows"]] == [LATER]  # not before start_date, never a trial lot
    assert said["totals"]["sessions"] == 1 and said["totals"]["pair"]["lots"] == 0  # paper did not run LATER
    assert ask("--since", LATER)[1]["since"] == LATER
    assert ask("--since", EARLIER)[1]["since"] == DAY


def test_the_settings_that_differ_and_the_days_cash_mattered(books, ask):
    _said(books["live"], DAY, "settled_cash_short (needs 279.00, settled 0.00)")
    said = ask(lot_dollars=700)[1]
    assert said["block_differs"]["lot_dollars"] == {"pair": 700, "live": 1000}
    assert "symbols" not in said["block_differs"] and "stage" not in said["block_differs"]
    assert not [k for k in said["block_differs"] if k.startswith("_")]
    assert said["settled_cash_days"] == [DAY]
    assert list(said).index("block_differs") < list(said).index("rows")


def test_it_writes_nothing_and_refuses_a_real_account(books, ask, tmp_path, capsys):
    root = _home.home() / "data"
    before = {f: f.read_bytes() for f in root.rglob("*.db")}
    names = {f for f in root.rglob("*")}
    ask()
    assert {f: f.read_bytes() for f in root.rglob("*.db")} == before
    assert {f for f in root.rglob("*") if not f.name.endswith(("-shm", "-wal"))} <= names
    assert cli.main(["pair-compare", "--login", "tastytrade.margin"]) == 1
    assert "its login's own key" in json.loads(capsys.readouterr().out)["error"]


def test_a_pair_that_never_ran_compares_nothing(books, ask):
    books["pair"].execute("DELETE FROM ladder_loop_iterations")
    books["pair"].commit()
    _lot(books["paper"], "live-shadow", DAY, 1)
    said = ask()[1]
    assert said["rows"] == [] and said["totals"]["sessions"] == 0
