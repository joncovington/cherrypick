"""A paper position closed by hand: `cli close` records the request, the loop's next priced tick in the
session closes it whole as `manual` (#1991)."""

from __future__ import annotations

import json
import sqlite3

import pytest
from test_paper_loop import DAY, NEXT, at, tick, world

from cherrypick.automations import cli, db, paper_loop

PID = f"iron-fly-1000:{DAY}"


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    """The CLI reads today in ET; the tests' sessions are in the past, so pin it to theirs."""
    monkeypatch.setattr(cli, "_now_et", lambda: at(10, 0))


def close(w, *ids, cancel=False, capsys=None):
    argv = ["--db", str(w.conn_path), "close", *ids] + (["--cancel"] if cancel else [])
    code = cli.main(argv)
    out = json.loads(capsys.readouterr().out) if capsys else None
    return code, out


def entered(tmp_path, overrides=None):
    w = world(tmp_path, overrides=overrides)
    w.conn_path = tmp_path / "paper.db"
    assert tick(w, at(10, 0))["entries"] == {"iron-fly-1000": "entered"}
    return w


def test_a_request_closes_on_the_next_priced_tick_as_manual(tmp_path, capsys):
    w = entered(tmp_path)
    code, out = close(w, PID, capsys=capsys)
    assert code == 0 and out == {"ok": True, "requested": [PID]}
    assert db.position(w.conn, PID)["close_requested_at"]
    assert tick(w, at(10, 5))["managed"]["closed"] == 1
    done = db.position(w.conn, PID)
    assert done["status"] == "closed" and done["exit_reason"] == "manual"
    assert done["settle_source"] == "quotes" and done["close_requested_at"]
    assert {g["status"] for g in db.legs(w.conn, PID)} == {"closed"}
    row = w.conn.execute(
        "SELECT * FROM automations_decisions WHERE mode = 'exit' AND arm = ?", ("iron-fly-1000",)
    ).fetchone()
    assert row["reason"] == "manual"


def test_a_manual_close_is_priced_like_any_exit(tmp_path, capsys):
    w = entered(tmp_path)
    close(w, PID, capsys=capsys)
    tick(w, at(10, 5))
    done = db.position(w.conn, PID)
    assert round(done["entry_value"] + done["exit_value"], 2) == done["gross_pnl"]
    assert done["net_pnl"] == round(
        done["gross_pnl"] - done["fees"] - done["settlement"] - done["slippage"], 2
    )
    assert done["fees"] > done["entry_fees"] and done["slippage"] > done["entry_slippage"]


def test_a_request_with_stale_quotes_waits_and_then_closes(tmp_path, capsys):
    w = entered(tmp_path)
    close(w, PID, capsys=capsys)
    w.cache.conn.execute("UPDATE stream_quotes SET updated_at = updated_at - 3600")
    w.cache.conn.commit()
    out = tick(w, at(10, 20))
    assert out["managed"]["pending_close"] == 1 and out["managed"]["closed"] == 0
    pos = db.position(w.conn, PID)
    assert pos["status"] == "open" and pos["close_requested_at"]
    w.cache.conn.execute("UPDATE stream_quotes SET updated_at = updated_at + 3600")
    w.cache.conn.commit()
    assert tick(w, at(10, 21))["managed"]["closed"] == 1
    assert db.position(w.conn, PID)["exit_reason"] == "manual"


def test_a_request_outside_the_session_waits_for_it(tmp_path, capsys):
    w = entered(tmp_path)
    close(w, PID, capsys=capsys)
    tick(w, at(8, 0))
    assert db.position(w.conn, PID)["status"] == "open"
    tick(w, at(10, 5))
    assert db.position(w.conn, PID)["exit_reason"] == "manual"


def test_a_manual_close_wins_over_the_arms_own_exit(tmp_path, capsys):
    w = entered(tmp_path, overrides={"iron-fly-1000": {"exit": {"touch": {"pct": -0.5}}}})
    w.cache.last("SPX", 5960.0)  # the touch exit is due
    close(w, PID, capsys=capsys)
    tick(w, at(10, 20))
    assert db.position(w.conn, PID)["exit_reason"] == "manual"


def test_a_request_is_refused_for_an_unknown_closed_or_expired_position(tmp_path, capsys, monkeypatch):
    w = entered(tmp_path)
    code, out = close(w, "nope", capsys=capsys)
    assert code == 1 and out["refused"] == [{"position_id": "nope", "reason": "unknown"}]
    monkeypatch.setattr(cli, "_now_et", lambda: at(10, 0, NEXT))
    code, out = close(w, PID, capsys=capsys)
    assert code == 1 and [r["reason"] for r in out["refused"]] == ["expired"]
    assert "--settle" in out["refused"][0]["message"]
    assert db.position(w.conn, PID)["close_requested_at"] is None
    monkeypatch.setattr(cli, "_now_et", lambda: at(10, 0))
    close(w, PID, capsys=capsys)
    tick(w, at(10, 5))
    code, out = close(w, PID, capsys=capsys)
    assert code == 1 and out["refused"] == [{"position_id": PID, "reason": "not_open"}]


def test_one_refused_id_refuses_the_whole_request(tmp_path, capsys):
    w = entered(tmp_path)
    code, out = close(w, PID, "nope", capsys=capsys)
    assert code == 1 and [r["position_id"] for r in out["refused"]] == ["nope"]
    assert db.position(w.conn, PID)["close_requested_at"] is None


def test_a_repeat_request_keeps_the_first_time(tmp_path, capsys, monkeypatch):
    w = entered(tmp_path)
    close(w, PID, capsys=capsys)
    first = db.position(w.conn, PID)["close_requested_at"]
    monkeypatch.setattr(cli, "_now_et", lambda: at(10, 3))
    assert close(w, PID, capsys=capsys)[0] == 0
    assert db.position(w.conn, PID)["close_requested_at"] == first


def test_a_cancelled_request_leaves_the_position_to_its_own_exits(tmp_path, capsys):
    w = entered(tmp_path)
    code, out = close(w, PID, cancel=True, capsys=capsys)
    assert code == 1 and out["refused"] == [{"position_id": PID, "reason": "no_request"}]
    close(w, PID, capsys=capsys)
    code, out = close(w, PID, cancel=True, capsys=capsys)
    assert code == 0 and out == {"ok": True, "cancelled": [PID]}
    assert db.position(w.conn, PID)["close_requested_at"] is None
    tick(w, at(10, 5))
    assert db.position(w.conn, PID)["status"] == "open"


def test_a_request_never_priced_settles_at_the_posted_close(tmp_path, capsys):
    w = entered(tmp_path)
    close(w, PID, capsys=capsys)
    w.cache.conn.execute("UPDATE stream_quotes SET updated_at = updated_at - 86400")
    w.cache.conn.commit()
    tick(w, at(15, 30))
    assert db.position(w.conn, PID)["status"] == "open"
    w.cache.summary("SPX", NEXT, prev_close=6003.0)
    paper_loop.run_settlements(w.config, w.conn, cache_path=w.cache_path, when=at(9, 31, NEXT))
    done = db.position(w.conn, PID)
    assert done["status"] == "closed" and done["exit_reason"] == "settlement"


def test_an_older_ledger_gains_the_request_column(tmp_path):
    path = tmp_path / "old.db"
    db.connect(str(path)).close()
    raw = sqlite3.connect(path)
    raw.execute("ALTER TABLE automations_positions DROP COLUMN close_requested_at")
    raw.commit()
    raw.close()
    conn = db.connect(str(path))
    cols = {r[1] for r in conn.execute("PRAGMA table_info(automations_positions)")}
    assert "close_requested_at" in cols and db.stale_writer_columns(conn) == []
