"""`closedread.read`: one closed trade as it went, over ledgers the real paper loop wrote. Invented numbers;
no network, no broker, no order."""

from __future__ import annotations

import argparse
import json

import pytest
from test_openread import PID, copy, held, mark
from test_paper_loop import DAY, NEXT

from cherrypick.automations import cli, closedread, db

CLOSED = {
    "status": "closed",
    "exit_reason": "time",
    "exit_session": NEXT,
    "exit_minute": 15 * 60 + 30,
    "exit_time": f"{NEXT}T15:30:00-05:00",
    "exit_spot": 6010.0,
    "exit_mid": -0.5,
    "net_pnl": 41.25,
}


def close(w, pid=PID, **over):
    db.close_position(w.conn, pid, {**CLOSED, **over})


def test_the_net_follows_the_marks_after_entry_costs_and_ends_at_the_booked_net(tmp_path):
    w = held(tmp_path)
    mark(w, PID, NEXT, "10:00", value=-50.0)
    mark(w, PID, NEXT, "10:15", value=None, usable=0)
    close(w)
    row = db.position(w.conn, PID)
    costs = row["entry_fees"] + row["entry_slippage"]
    t = closedread.read(w.conn, PID)
    points = t["path"]["points"]
    assert points[0] == [0, row["entry_minute"], row["entry_spot"], round(-costs, 2)]
    assert points[-3] == [1, 600, 6000.0, round(row["entry_value"] - 50.0 - costs, 2)]
    assert points[-2][3] is None
    assert points[-1] == [1, 930, 6010.0, 41.25]
    nets = [p[3] for p in points if p[3] is not None]
    assert (t["best"], t["worst"]) == (max(nets), min(nets)) and t["worst"] <= 41.25 <= t["best"]
    assert t["sessions_held"] == 2 and t["priced"] is True
    assert (t["entry_price"], t["exit_price"]) == (row["entry_mid"], -0.5)
    assert len(t["legs"]) == 4


def test_how_it_ended_is_the_best_when_no_mark_was_better(tmp_path):
    w = held(tmp_path)
    close(w, net_pnl=9999.0)
    assert closedread.read(w.conn, PID)["best"] == 9999.0
    close(w, net_pnl=-9999.0)
    assert closedread.read(w.conn, PID)["worst"] == -9999.0


def test_a_settled_trade_ends_at_its_expirys_close_on_the_price_it_settled_at(tmp_path):
    w = held(tmp_path)
    close(w, exit_reason="settlement", exit_minute=None, exit_spot=None, settle_price=5990.0)
    assert closedread.read(w.conn, PID)["path"]["points"][-1] == [1, 16 * 60, 5990.0, 41.25]


def test_a_trade_with_no_price_while_it_was_open_still_has_its_two_ends(tmp_path):
    w = held(tmp_path)
    w.conn.execute("DELETE FROM automations_marks")
    close(w)
    t = closedread.read(w.conn, PID)
    assert t["priced"] is False and len(t["path"]["points"]) == 2
    assert [s["session"] for s in t["path"]["sessions"]] == [DAY, NEXT]


@pytest.mark.parametrize(
    ("reason", "booked", "day"),
    [
        ("settlement", "2026-11-04T00:00:30-05:00", "2026-11-04"),
        ("settlement", None, "2026-11-03"),
        # Booked past midnight, but it ended in its session.
        ("time", "2026-11-04T00:00:30-05:00", "2026-11-03"),
    ],
)
def test_only_a_settlement_counts_on_the_day_it_was_booked(reason, booked, day):
    pos = {"exit_reason": reason, "exit_session": "2026-11-03", "exit_time": booked}
    assert closedread.closed_on(pos) == day


def test_a_rolled_long_is_the_same_from_any_of_its_cycles_and_the_open_one_is_in_no_sum(tmp_path):
    w = held(tmp_path)
    close(w, exit_reason="roll", net_pnl=10.0)
    copy(w, "b", rolled_from=PID, net_pnl=-4.5)
    copy(w, "c", rolled_from="b", status="open", net_pnl=None, entry_session=NEXT)
    for pid in (PID, "b"):
        t = closedread.read(w.conn, pid)
        assert [c["position_id"] for c in t["chain"]] == [PID, "b", "c"]
        assert [c["net"] for c in t["chain"]] == [10.0, -4.5, None]
        assert t["chain"][-1]["closed_on"] is None and t["chain"][-1]["from"] == NEXT
        assert t["together"] == 5.5
    assert closedread.read(w.conn, "b")["rolled"] is True
    # A ledger that points at itself ends the walk.
    w.conn.execute("UPDATE automations_positions SET rolled_from = 'c' WHERE position_id = ?", (PID,))
    assert len(closedread.read(w.conn, "b")["chain"]) == 3


def test_one_that_never_rolled_is_its_own_chain(tmp_path):
    w = held(tmp_path)
    close(w)
    copy(w, "b")
    t = closedread.read(w.conn, PID)
    assert [c["position_id"] for c in t["chain"]] == [PID] and t["rolled"] is False


def test_a_ledger_from_before_rolls_still_answers(tmp_path):
    w = held(tmp_path)
    close(w)
    w.conn.execute("ALTER TABLE automations_positions DROP COLUMN rolled_from")
    t = closedread.read(w.conn, PID)
    assert len(t["chain"]) == 1 and t["together"] == 41.25 and t["rolled"] is False


def test_an_open_or_an_unknown_trade_is_not_found(tmp_path):
    w = held(tmp_path)
    assert closedread.read(w.conn, PID) == {"ok": True, "found": False}
    assert closedread.read(w.conn, "nobody:2026-01-01") == {"ok": True, "found": False}


def test_the_command_answers_for_no_ledger_and_for_a_config_it_cannot_read(tmp_path, capsys):
    good, bad = tmp_path / "good.json", tmp_path / "bad.json"
    good.write_text("{}", encoding="utf-8")
    bad.write_text("{nope", encoding="utf-8")

    def said(config):
        cli.cmd_trade(argparse.Namespace(config=str(config), db=str(tmp_path / "none.db"), id="x"))
        return json.loads(capsys.readouterr().out)

    assert said(good) == {"ok": True, "found": False}
    assert said(bad)["ok"] is False
