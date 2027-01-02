"""`openread.read`: everything held now, over ledgers the real paper loop wrote. Invented numbers; no network,
no broker, no order."""

from __future__ import annotations

import json
from datetime import date

import pytest
from test_paper_loop import DAY, NEXT, at, tick, world

from cherrypick.automations import day, db, openread

MONDAY, TUESDAY = date.fromisoformat(DAY), date.fromisoformat(NEXT)
FAR = "2026-12-04"
MIDDAY, AFTER_CLOSE = 12 * 60, 16 * 60 + 5
PID = f"iron-fly-1000:{DAY}"


def held(tmp_path, *, rules=None, expiration=FAR):
    w = world(tmp_path)
    assert tick(w, at(10, 0))["entries"] == {"iron-fly-1000": "entered"}
    tick(w, at(10, 30))
    w.conn.execute(
        "UPDATE automations_positions SET expiration = ?, exit_json = ?",
        (expiration, json.dumps(rules or {})),
    )
    # The loop stamps a mark with the wall clock; the ledger's order is the session's.
    w.conn.execute("UPDATE automations_marks SET ts = ?", (f"{DAY}T10:30:00-05:00",))
    w.conn.commit()
    return w


def copy(w, pid, **over):
    """Another position like the one held, with no marks of its own."""
    row = {**db.position(w.conn, PID), "position_id": pid, **over}
    row.pop("id")
    w.conn.execute(
        f"INSERT INTO automations_positions ({','.join(row)}) VALUES ({','.join('?' * len(row))})",
        list(row.values()),
    )
    w.conn.commit()


def mark(w, pid, session, clock, *, spot=6000.0, value=-100.0, usable=1):
    w.conn.execute(
        "INSERT INTO automations_marks (position_id, ts, session_date, usable, spot, mark_value) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (pid, f"{session}T{clock}:00-05:00", session, usable, spot, value),
    )
    w.conn.commit()


def read(w, *, today=MONDAY, now=MIDDAY):
    return openread.read(w.arms, w.conn, today=today, now_minute=now)


def test_the_net_is_what_the_day_read_has_less_the_entry_costs_and_the_rows_add_up(tmp_path):
    w = held(tmp_path)
    doc = read(w)
    t, tot = doc["trades"][0], doc["total"]
    row = db.position(w.conn, PID)
    of_day = day.read(w.arms, w.conn, session=DAY, today=MONDAY, now_minute=MIDDAY)
    assert t["since"] == tot["since"] == of_day["book"]["unrealized"]
    assert row["entry_fees"] > 0 and row["entry_slippage"] > 0
    assert t["net"] == round(t["since"] - row["entry_fees"] - row["entry_slippage"], 2) == tot["net"]
    assert round(tot["entry_value"] + tot["worth"], 2) == tot["since"]
    assert round(tot["since"] - tot["entry_fees"] - tot["entry_slippage"], 2) == tot["net"]
    assert t["max_loss"] == row["capital"] == tot["max_loss"]


def test_a_trade_with_no_price_is_counted_and_left_out_of_the_money_but_not_of_what_it_can_lose(tmp_path):
    w = held(tmp_path)
    alone = read(w)["total"]
    copy(w, "b")
    doc = read(w)
    tot = doc["total"]
    assert (tot["open"], tot["unpriced"]) == (2, 1)
    for k in ("entry_value", "worth", "since", "entry_fees", "entry_slippage", "net"):
        assert tot[k] == alone[k], k
    assert tot["max_loss"] == 2 * alone["max_loss"]
    b = next(t for t in doc["trades"] if t["position_id"] == "b")
    assert b["mark"] is None and b["net"] is None and b["best"] is None and b["worst"] is None
    assert b["near"] is not None  # the price is its symbol's, not its own mark


def test_before_the_open_the_last_sessions_prices_stand_with_their_session_named(tmp_path):
    w = held(tmp_path)
    doc = read(w, today=TUESDAY, now=8 * 60)
    assert doc["trades"][0]["net"] is not None
    assert doc["priced"]["session"] == DAY and doc["today"] == NEXT and doc["priced"]["older"] == 0
    copy(w, "b")
    mark(w, "b", NEXT, "10:00", spot=6010.0)
    doc = read(w, today=TUESDAY)
    assert doc["priced"] == {"session": NEXT, "time": "10:00", "older": 1}
    # one price a symbol, the newest
    assert doc["prices"]["SPX"]["spot"] == 6010.0


def test_a_mark_well_behind_the_newest_one_says_it_is_older(tmp_path):
    w = held(tmp_path)  # marked at 10:30
    copy(w, "b")
    mark(w, "b", DAY, "11:15")
    older = lambda doc: {t["position_id"]: t["mark"]["older"] for t in doc["trades"]}  # noqa: E731
    assert older(read(w)) == {PID: False, "b": False}  # 45 minutes: three marks, not a stretch yet
    mark(w, "b", DAY, "11:16")
    doc = read(w)
    assert older(doc) == {PID: True, "b": False} and doc["priced"]["older"] == 1
    # A loop that marks less often is not behind for it, and its graphs take the same gap.
    doc = openread.read(w.arms, w.conn, today=MONDAY, now_minute=MIDDAY, mark_minutes=60)
    assert older(doc) == {PID: False, "b": False}
    assert doc["trades"][0]["path"]["gap_minutes"] == 180


def test_one_past_its_expirys_close_is_waiting_and_counted_in_nothing(tmp_path):
    w = held(tmp_path, expiration=DAY)
    assert len(read(w)["trades"]) == 1 and read(w)["expired"] == []
    doc = read(w, now=AFTER_CLOSE)
    assert doc["trades"] == [] and doc["total"]["open"] == 0 and doc["total"]["net"] is None
    assert doc["expired"] == [{"automation": "iron-fly-1000", "symbol": "SPX", "expiration": DAY}]
    assert doc["by_day"] == [] and doc["week"]["open"] == 0


def test_the_path_starts_at_the_entry_ends_at_the_net_and_leaves_a_refused_mark_empty(tmp_path):
    w = held(tmp_path)
    mark(w, PID, DAY, "11:00", usable=0, value=None, spot=None)
    mark(w, PID, "2026-11-18", "10:00")
    t = read(w, today=date(2026, 11, 18))["trades"][0]
    pts = t["path"]["points"]
    row = db.position(w.conn, PID)
    assert pts[0] == [
        0,
        row["entry_minute"],
        row["entry_spot"],
        round(-row["entry_fees"] - row["entry_slippage"], 2),
    ]
    assert pts[-1][0] == 2 and pts[-1][3] == t["net"]  # Tuesday kept its place with no mark in it
    assert [s["session"] for s in t["path"]["sessions"]] == [DAY, NEXT, "2026-11-18"]
    assert [p[3] for p in pts].count(None) == 1
    nets = [p[3] for p in pts if p[3] is not None]
    assert (t["best"], t["worst"]) == (max(nets), min(nets))


@pytest.mark.parametrize(
    "spot, right, pct, past",
    [(100.0, "P", 2.0, False), (110.0, "C", 0.0, False), (112.0, "C", -1.79, True), (95.0, "P", -3.16, True)],
)
def test_the_nearest_sold_strike_is_measured_to_passing_it(spot, right, pct, past):
    legs = [
        {"side": -1, "right": "P", "strike": 98.0},
        {"side": 1, "right": "P", "strike": 99.9},
        {"side": -1, "right": "C", "strike": 110.0},
    ]
    near = openread.nearest_sold(legs, spot)
    assert (near["right"], near["pct"], near["past"]) == (right, pct, past)
    assert openread.nearest_sold(legs[1:2], spot) is None and openread.nearest_sold(legs, None) is None


def test_a_target_and_a_stop_are_the_first_it_reaches_in_dollars_before_costs(tmp_path):
    w = held(tmp_path, rules={"profit_debit_pct": 15, "stop_debit_pct": 25, "stop_dollars": 1000})
    w.conn.execute("UPDATE automations_positions SET entry_value = -2000.0")
    target, stop = read(w)["trades"][0]["ends"]
    assert target == {"kind": "target", "at": 300.0, "basis": "15% of the debit"}
    assert stop == {"kind": "stop", "at": -500.0, "basis": "25% of the debit"}
    # A debit rule never fires on a credit trade, so it is not a target of one.
    w.conn.execute("UPDATE automations_positions SET entry_value = 2000.0")
    target, stop = read(w)["trades"][0]["ends"]
    assert target["at"] is None and stop["at"] == -1000.0


def test_every_other_rule_it_carries_is_named(tmp_path):
    rules = {
        "touch": {"pct": -2},
        "delta_limit": 0.3,
        "max_spread": 2.5,
        "trailing_stop": {"dollars": 50, "activate_dollars": 100},
        "avoid_events": {"labels": ["fomc"]},
    }
    w = held(tmp_path, rules=rules)
    said = {e["label"]: e["said"] for e in read(w)["trades"][0]["ends"] if e["kind"] == "other"}
    assert len(said) == len(rules)
    assert said["Price touches a level"] == "SPX at 5,880.00 or lower"
    assert said["Trailing stop"] == "gives back $50.00 once up $100.00"


def test_a_dated_rule_well_past_its_time_says_it_is_late(tmp_path):
    w = held(tmp_path, rules={"hold_sessions": 1})
    due = read(w)["trades"][0]["next_exit"]
    assert due["session"] == NEXT and due["how"] == "close" and due["overdue"] is False
    assert read(w, today=date(2026, 11, 18))["trades"][0]["next_exit"]["overdue"] is True


def test_the_cuts_by_automation_and_by_day_add_up_to_the_whole(tmp_path):
    w = held(tmp_path)
    copy(w, "b", arm="gone", rolled_from="a", expiration="2026-11-20")
    mark(w, "b", DAY, "11:00")
    doc = read(w)
    for cut in (doc["by_automation"], doc["by_day"]):
        assert len(cut) == 2
        for k in ("open", "max_loss", "net"):
            assert round(sum(c[k] for c in cut), 2) == doc["total"][k]
    assert doc["total"]["rolled"] == 1
    assert next(c for c in doc["by_automation"] if c["name"] == "gone")["max_open"] is None
    assert [c["session"] for c in doc["by_day"]] == ["2026-11-20", FAR]
    assert [t["position_id"] for t in doc["trades"]] == ["b", PID]


def test_the_week_is_the_one_that_trades_next(tmp_path):
    w = held(tmp_path, expiration="2026-11-20")
    week = read(w)["week"]
    assert (week["next"], week["open"]) == (False, 1)
    w.conn.execute("UPDATE automations_positions SET expiration = ?", (FAR,))
    assert read(w)["week"]["open"] == 0
    w.conn.execute("UPDATE automations_positions SET expiration = '2026-11-25'")
    friday = read(w, today=date(2026, 11, 20), now=AFTER_CLOSE)["week"]
    assert (friday["next"], friday["open"]) == (True, 1)


@pytest.mark.parametrize("text", ["{not json", '{"defaults": {"mark_interval_minutes": "often"}}'])
def test_a_config_it_cannot_read_is_an_answer_and_not_a_crash(tmp_path, capsys, text):
    from cherrypick.automations import cli

    path = tmp_path / "automations.json"
    path.write_text(text, encoding="utf-8")
    cli.main(["--config", str(path), "--db", str(tmp_path / "none.db"), "open"])
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] is False and doc["error"].startswith("arms: ")
