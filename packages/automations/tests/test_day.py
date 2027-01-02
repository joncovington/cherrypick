"""`day.read`: one session as it happened, over ledgers the real paper loop wrote. Invented numbers; no
network, no broker, no order."""

from __future__ import annotations

import json
from datetime import date

from test_paper_loop import DAY, NEXT, at, tick, world

from cherrypick.automations import day, db, engine, paper_loop

MONDAY = date.fromisoformat(DAY)
AFTER_CLOSE = 16 * 60 + 5
MIDDAY = 12 * 60


def read(w, session=DAY, *, today=MONDAY, now=AFTER_CLOSE):
    return day.read(w.arms, w.conn, session=session, today=today, now_minute=now)


def card(doc, name):
    return next(c for c in doc["cards"] if c["name"] == name)


def entered_world(tmp_path):
    w = world(tmp_path)
    assert tick(w, at(10, 0))["entries"] == {"iron-fly-1000": "entered"}
    tick(w, at(10, 30))  # a mark and another minute of the trail
    return w


def test_a_position_past_its_close_is_settling_with_the_engines_own_estimate(tmp_path):
    w = entered_world(tmp_path)
    before = db.position(w.conn, f"iron-fly-1000:{DAY}")
    doc = read(w)
    view = card(doc, "iron-fly-1000")["positions"][0]
    assert view["state"] == "settling" and card(doc, "iron-fly-1000")["state"] == "settling"
    est = view["settling"]
    minute, spot = day.last_spot(w.conn, "SPX", DAY)
    trade = engine.settle_position(paper_loop._position(before), spot, DAY)
    assert est["estimated"] is True and est["spot"] == spot and est["minute"] == minute
    assert est["net"] == trade["net"]["verdict"] and est["settlement"] == trade["settlement"]
    assert est["net"] == round(est["gross"] - est["fees"] - est["settlement"] - est["slippage"], 2)
    assert round(before["entry_value"] + est["exit_value"], 2) == est["gross"]
    # the read wrote nothing: the position is as the loop left it
    assert db.position(w.conn, before["position_id"]) == before
    assert (
        doc["book"]["settling"] == est["net"] and doc["book"]["realized"] == 0.0
    )  # nothing closed: a true zero


def test_before_the_close_a_same_day_position_is_entered_not_settling(tmp_path):
    w = entered_world(tmp_path)
    view = card(read(w, now=MIDDAY), "iron-fly-1000")["positions"][0]
    assert view["state"] == "entered" and view["settling"] is None


def test_once_settled_the_ledgers_figures_replace_the_estimate(tmp_path):
    w = entered_world(tmp_path)
    w.cache.summary("SPX", NEXT, prev_close=6003.0)
    paper_loop.run_settlements(w.config, w.conn, cache_path=w.cache_path, when=at(9, 31, NEXT))
    done = db.position(w.conn, f"iron-fly-1000:{DAY}")
    doc = read(w, today=date.fromisoformat(NEXT), now=MIDDAY)
    c = card(doc, "iron-fly-1000")
    view = c["positions"][0]
    assert view["state"] == "settled" and view["settling"] is None
    assert view["exit"]["net"] == done["net_pnl"] and view["exit"]["settle_price"] == 6003.0
    assert c["realized"] == done["net_pnl"] and doc["book"]["realized"] == done["net_pnl"]
    assert doc["book"]["settling"] is None


def test_a_gate_that_said_no_reads_in_the_builders_words(tmp_path):
    w = world(tmp_path, spot=6100.0)  # past the arm's +/-1.1 standard deviations
    tick(w, at(10, 0))
    tick(w, at(10, 5))  # the window closes: missed
    d = card(read(w), "iron-fly-1000")["decision"]
    assert d["state"] == "passed" and d["step"] == "gates"
    assert d["gate"]["gate"] == "sd_change" and d["gate"]["rule"].startswith("It enters only when")
    assert "gate:" not in d["words"] and d["gate"]["label"] in d["words"]
    assert d["window"] == "10:00–10:04" and d["checks"] == 1


def test_a_missing_input_is_no_data_not_a_rule(tmp_path):
    w = world(tmp_path)
    tick(w, at(10, 5))  # the loop never ran in the 10:00 window
    d = card(read(w), "iron-fly-1000")["decision"]
    assert d["state"] == "no_data" and d["step"] == "data"
    doc = read(w)
    assert doc["counts"]["no_data"] == 1 and doc["counts"]["passed"] == 0


def test_due_with_no_row_is_pending_before_its_window_and_no_data_after(tmp_path):
    w = world(tmp_path)  # the loop never ticked: no register row
    assert card(read(w, now=9 * 60 + 40), "iron-fly-1000")["decision"]["state"] == "pending"
    late = card(read(w, now=MIDDAY), "iron-fly-1000")["decision"]
    assert late["state"] == "no_data" and late["step"] == "data"


def test_a_held_position_with_no_mark_the_session_before_has_no_change_today(tmp_path):
    w = entered_world(tmp_path)
    pid = f"iron-fly-1000:{DAY}"
    w.conn.execute("UPDATE automations_positions SET expiration = '2026-11-20' WHERE position_id = ?", (pid,))
    w.conn.execute("DELETE FROM automations_marks WHERE position_id = ?", (pid,))
    w.conn.execute(
        "INSERT INTO automations_marks (position_id, ts, session_date, usable, spot, mark_value) "
        "VALUES (?, ?, ?, 1, 6000.0, -100.0)",
        (pid, f"{NEXT}T12:00:00-05:00", NEXT),
    )
    w.conn.commit()
    view = card(read(w, session=NEXT, today=date.fromisoformat(NEXT), now=MIDDAY), "iron-fly-1000")[
        "positions"
    ][0]
    assert view["state"] == "held" and view["unrealized"] is not None and view["change_today"] is None


def test_an_early_close_next_session_lists_no_entries(tmp_path):
    w = world(tmp_path)
    wednesday = date(2026, 11, 25)  # the next session is the half day after Thanksgiving
    nxt = read(w, session=wednesday.isoformat(), today=wednesday)["ahead"]
    assert nxt["session"] == "2026-11-27"
    assert [i["kind"] for i in nxt["items"]] == ["half_day"]


def test_a_late_trail_is_a_stretch_with_no_prices(tmp_path):
    w = world(tmp_path)
    tick(w, at(11, 52))
    path = read(w)["paths"]["SPX"]
    assert path["gap"]["from"] == "09:30" and path["gap"]["to"] == "11:52"


def test_the_book_is_the_sum_of_its_automations(tmp_path):
    w = entered_world(tmp_path)
    doc = read(w, now=MIDDAY)
    for key in ("realized", "settling", "change", "unrealized", "realized_priced"):
        vals = [c[key] for c in doc["cards"] if c[key] is not None]
        assert doc["book"][key] == (round(sum(vals), 2) if vals else None)  # midday: a close may still come
    for key in ("realized_floor", "settling_floor"):
        assert doc["book"][key] == sum(c[key] for c in doc["cards"])


def test_the_books_realized_net_is_zero_once_the_session_is_over(tmp_path):
    w = entered_world(tmp_path)
    assert read(w, now=MIDDAY)["book"]["realized"] is None
    done = read(w)  # after the close
    vals = [c["realized"] for c in done["cards"] if c["realized"] is not None]
    assert done["book"]["realized"] == (round(sum(vals), 2) if vals else 0.0)


def test_the_day_lists_its_neighbours_and_the_next_session(tmp_path):
    w = entered_world(tmp_path)
    doc = read(w)
    assert doc["sessions"] == [DAY] and doc["previous"] is None and doc["next"] is None
    nxt = doc["ahead"]
    assert nxt["session"] == NEXT
    assert any(i["kind"] == "settles" and i["name"] == "iron-fly-1000" for i in nxt["items"])


def test_an_off_automation_is_counted_not_listed(tmp_path):
    w = world(tmp_path)
    doc = read(w)
    names = {c["name"] for c in doc["cards"]} | {n["name"] for n in doc["not_due"]}
    off = [n for n, a in w.arms.items() if not a.get("enabled", True) and not a.get("retired")]
    assert off and not names & set(off) and doc["off"] == len(off)


def test_a_pending_row_after_the_session_is_its_final_decision_not_still_to_decide(tmp_path):
    """The loop's last tick is 15:59, so a window that ends on it left its row `pending` for good: the
    page read 'still to decide' with the gate already said no. Read it as the session's decision."""
    w = world(tmp_path)
    db.save_entry(
        w.conn,
        {
            "arm": "iron-fly-1000",
            "symbol": "SPX",
            "entry_session": DAY,
            "outcome": "pending",
            "refusal": "max_open",
            "detail": '{"check": "max_open", "value": 1}',
        },
    )
    over = read(w)
    assert over["counts"]["pending"] == 0 and over["counts"]["passed"] == 1
    d = card(over, "iron-fly-1000")["decision"]
    assert d["state"] == "passed" and d["words"] == "It already holds the most positions it may (1)."
    assert card(read(w, now=MIDDAY), "iron-fly-1000")["decision"]["state"] == "pending"  # before the close
    assert (
        card(read(w, today=date.fromisoformat(NEXT), now=MIDDAY), "iron-fly-1000")["decision"]["state"]
        == "passed"
    )


def settled_world(tmp_path, *, floor, marks=()):
    """A world whose one position settled the next morning; `floor` marks the ledger row floor-settled,
    as the loop writes it when a far leg is held to the near expiry (#1686), and each of `marks` sets
    that modeled-kind column too (`estimated`, `bounded`)."""
    w = entered_world(tmp_path)
    w.cache.summary("SPX", NEXT, prev_close=6003.0)
    paper_loop.run_settlements(w.config, w.conn, cache_path=w.cache_path, when=at(9, 31, NEXT))
    for column in (["floor_settled"] if floor else []) + list(marks):
        w.conn.execute(
            f"UPDATE automations_positions SET {column} = 1 WHERE position_id = ?",
            (f"iron-fly-1000:{DAY}",),
        )
    w.conn.commit()
    return w, read(w, today=date.fromisoformat(NEXT), now=MIDDAY)


def test_a_close_at_a_floor_says_so_and_the_realized_net_counts_it(tmp_path):
    w, doc = settled_world(tmp_path, floor=True)
    c = card(doc, "iron-fly-1000")
    assert c["positions"][0]["exit"]["floor_settled"] is True
    # The headline stays the whole net; beside it the count, and no measured close is left.
    assert c["realized"] is not None and c["realized_floor"] == 1 and c["realized_priced"] is None
    assert doc["book"]["realized_floor"] == 1 and doc["book"]["realized_priced"] is None
    assert doc["book"]["realized"] == c["realized"]


def test_a_close_names_its_modeled_kinds_and_the_day_counts_each_and_moves_no_figure(tmp_path):
    """A close on a stand-in quote and beyond the band names both kinds; the card and the book count
    each, and every figure, the floor's included, is the measured close's."""
    _, plain = settled_world(tmp_path, floor=False)
    (tmp_path / "b").mkdir()
    _, doc = settled_world(tmp_path / "b", floor=False, marks=("estimated", "bounded"))
    c, p = card(doc, "iron-fly-1000"), card(plain, "iron-fly-1000")
    assert c["positions"][0]["exit"]["modeled"] == ["estimated", "bounded"]
    assert p["positions"][0]["exit"]["modeled"] == []
    assert c["realized_modeled"] == {"estimated": 1, "bounded": 1} == doc["book"]["realized_modeled"]
    assert p["realized_modeled"] == {} == plain["book"]["realized_modeled"]
    keys = ("realized", "realized_floor", "realized_priced", "settling", "settling_floor")
    assert {k: c[k] for k in keys} == {k: p[k] for k in keys}


def test_a_settling_estimate_names_no_kind_but_its_floor(tmp_path):
    """The settling dict's own `estimated: True` says it is an estimate, not a close on a stand-in quote:
    the day never counts it as that kind."""
    w = entered_world(tmp_path)
    doc = read(w)  # after the close: the position is settling
    c = card(doc, "iron-fly-1000")
    assert c["positions"][0]["settling"]["estimated"] is True
    assert c["realized_modeled"] == {} and doc["book"]["realized_modeled"] == {}
    assert "modeled" not in c["positions"][0]["settling"]


def test_a_measured_close_reads_no_floor_and_its_net_is_the_net_without_them(tmp_path):
    w, doc = settled_world(tmp_path, floor=False)
    c = card(doc, "iron-fly-1000")
    assert c["positions"][0]["exit"]["floor_settled"] is False
    assert c["realized_floor"] == 0 and c["realized_priced"] == c["realized"]
    assert doc["book"]["realized_floor"] == 0 and doc["book"]["realized_priced"] == doc["book"]["realized"]


def test_nothing_closed_counts_nothing(tmp_path):
    w = entered_world(tmp_path)
    doc = read(w, now=MIDDAY)
    c = card(doc, "iron-fly-1000")
    assert c["realized_floor"] == 0 and c["realized_priced"] is None and c["settling_floor"] == 0


def test_the_helper_is_the_only_place_the_day_read_decides(tmp_path, monkeypatch):
    """`floortotals.is_floor` decides every floor flag and count the day read gives: the exit's, the
    realized count and the settling count (the estimate goes through the engine's own trade)."""
    from cherrypick.core import floortotals

    w = entered_world(tmp_path)
    monkeypatch.setattr(floortotals, "is_floor", lambda row: True)
    settling = read(w)  # after the close: the position is settling
    assert card(settling, "iron-fly-1000")["settling_floor"] == 1 and settling["book"]["settling_floor"] == 1
    assert card(settling, "iron-fly-1000")["positions"][0]["settling"]["floor_settled"] is True
    (tmp_path / "b").mkdir()
    _, doc = settled_world(tmp_path / "b", floor=False)
    c = card(doc, "iron-fly-1000")
    assert c["positions"][0]["exit"]["floor_settled"] is True and c["realized_floor"] == 1


def held_world(tmp_path, *, expiration, rules):
    """The world's one entry moved to a later expiry under `rules`, as a multi-day trade is held."""
    w = entered_world(tmp_path)
    w.conn.execute(
        "UPDATE automations_positions SET expiration = ?, exit_json = ?", (expiration, json.dumps(rules))
    )
    w.conn.commit()
    return w


def exit_of(w, **kw):
    return card(read(w, **kw), "iron-fly-1000")["positions"][0]["next_exit"]


def test_the_first_dated_rule_is_when_it_ends(tmp_path):
    friday = "2026-11-27"  # a half day, closing at 13:00
    w = held_world(tmp_path, expiration=friday, rules={"close_before_expiry_min": 30})
    assert exit_of(w) == {"session": friday, "time": "12:30", "how": "close"}
    (tmp_path / "b").mkdir()
    w = held_world(tmp_path / "b", expiration=friday, rules={})
    assert exit_of(w) == {"session": friday, "time": "13:00", "how": "settle"}


def test_a_days_left_rule_comes_before_the_expiry_and_a_roll_is_not_a_close(tmp_path):
    rules = {"close_at_dte": 3, "close_before_expiry_min": 30, "roll": {"on": ["dte"], "far_min_dte": 60}}
    w = held_world(tmp_path, expiration="2026-11-20", rules=rules)
    assert exit_of(w) == {"session": "2026-11-17", "time": "09:30", "how": "roll"}
    # The next session's list says so too: it read the expiry's session alone before, and missed it.
    (item,) = [i for i in read(w)["ahead"]["items"] if i["kind"] == "closes"]
    assert (item["time"], item["how"]) == ("09:30", "roll") and item["words"].startswith("Rolls the short")


def test_a_trade_is_read_by_the_rules_it_was_entered_under(tmp_path):
    w = held_world(tmp_path, expiration="2026-11-20", rules={})
    w.arms["iron-fly-1000"]["exit"] = {"close_at_dte": 3}
    assert exit_of(w)["how"] == "settle"


def _far(w, far):
    """Give the held trade a long that expires on `far`."""
    (pid, entry) = w.conn.execute("SELECT position_id, entry_json FROM automations_positions").fetchone()
    e = json.loads(entry)
    e["legs"][0]["expiry"] = far
    w.conn.execute(
        "UPDATE automations_positions SET entry_json = ? WHERE position_id = ?", (json.dumps(e), pid)
    )
    w.conn.commit()


def test_a_roll_with_its_long_near_its_end_closes_the_whole_trade(tmp_path):
    rules = {"close_at_dte": 3, "roll": {"on": ["dte"], "far_min_dte": 7}}
    w = held_world(tmp_path, expiration="2026-11-20", rules=rules)
    _far(w, "2026-12-18")
    assert exit_of(w)["how"] == "roll"
    _far(w, "2026-11-24")
    assert exit_of(w) == {"session": "2026-11-17", "time": "09:30", "how": "close"}


def test_a_roll_waits_out_a_half_day(tmp_path):
    rules = {"close_at_dte": 4, "roll": {"on": ["dte"], "far_min_dte": 7}}
    w = held_world(tmp_path, expiration="2026-12-01", rules=rules)
    _far(w, "2026-12-31")
    # Four days out is the Friday after Thanksgiving, which closes early: it rolls on the Monday.
    assert exit_of(w) == {"session": "2026-11-30", "time": "09:30", "how": "roll"}


def test_a_roll_due_on_a_half_day_expiry_closes_in_its_last_minutes(tmp_path):
    friday = "2026-11-27"  # closes at 13:00
    for n, rules in enumerate(({"close_at_dte": 0}, {"close_before_expiry_min": 30})):
        (tmp_path / str(n)).mkdir()
        roll = {"on": ["dte", "time"], "far_min_dte": 7}
        w = held_world(tmp_path / str(n), expiration=friday, rules=rules | {"roll": roll})
        _far(w, "2026-12-31")
        assert exit_of(w) == {"session": friday, "time": "12:55", "how": "close"}


def test_the_days_left_rule_is_read_before_the_clock_as_the_engine_does(tmp_path):
    friday = "2026-11-27"  # closes at 13:00
    rules = {"close_at_dte": 0, "close_before_expiry_min": 30, "roll": {"on": ["dte"], "far_min_dte": 7}}
    w = held_world(tmp_path, expiration=friday, rules=rules)
    _far(w, "2026-12-31")
    assert exit_of(w) == {"session": friday, "time": "12:55", "how": "close"}


def test_a_close_already_due_still_holds_its_place_until_it_fills(tmp_path):
    w = held_world(tmp_path, expiration="2026-11-20", rules={"close_at_dte": 3})
    w.arms["iron-fly-1000"]["weekdays"] = [0, 1, 2, 3, 4]
    later = read(w, session=NEXT, today=date.fromisoformat(NEXT), now=9 * 60 + 45)["later"]["items"]
    assert [(i["kind"], i["time"]) for i in later] == [("closes", "09:30"), ("due", "10:00")]
    assert (later[1]["holds"], later[1]["full"]) == (1, True)


def due_next(w, **kw):
    return [i for i in read(w, **kw)["ahead"]["items"] if i["kind"] == "due" and i["name"] == "iron-fly-1000"]


def test_a_trade_that_expired_today_leaves_its_place_free_for_the_next_session(tmp_path):
    w = entered_world(tmp_path)
    w.arms["iron-fly-1000"]["weekdays"] = [0, 1, 2, 3, 4]
    (item,) = due_next(w)
    assert (item["holds"], item["max_open"], item["full"]) == (0, 1, False)
    # One that expires that day stops counting at its open, before it has ended.
    w.conn.execute("UPDATE automations_positions SET expiration = ?", (NEXT,))
    w.conn.commit()
    (item,) = due_next(w)
    assert (item["holds"], item["full"]) == (0, False)
    w.conn.execute("UPDATE automations_positions SET expiration = '2026-11-20'")
    w.conn.commit()
    (item,) = due_next(w)
    assert (item["holds"], item["full"]) == (1, True)


def test_a_trade_closed_before_the_window_leaves_its_place_free(tmp_path):
    w = held_world(tmp_path, expiration="2026-11-20", rules={"close_at_dte": 3})
    w.arms["iron-fly-1000"]["weekdays"] = [0, 1, 2, 3, 4]
    (item,) = due_next(w)  # the rule closes it at the open, before the 10:00 window
    assert (item["holds"], item["full"]) == (0, False)
    (tmp_path / "b").mkdir()
    w = held_world(
        tmp_path / "b", expiration="2026-11-17", rules={"close_before_expiry_min": 30, "roll": {"on": []}}
    )
    w.arms["iron-fly-1000"]["weekdays"] = [0, 1, 2, 3, 4]
    (item,) = due_next(w)  # closed at 15:30, after the window, and its rules carry a roll: it holds its place
    assert (item["holds"], item["full"]) == (1, True)


def test_a_close_still_waiting_for_prices_stays_on_todays_list(tmp_path):
    w = held_world(tmp_path, expiration=DAY, rules={"close_before_expiry_min": 30})
    (item,) = [i for i in read(w, now=15 * 60 + 45)["later"]["items"] if i["kind"] == "closes"]
    assert (item["time"], item["how"]) == ("15:30", "close")


def test_a_trade_past_its_expiry_is_settling_the_next_morning_too(tmp_path):
    w = entered_world(tmp_path)
    c = card(read(w, session=NEXT, today=date.fromisoformat(NEXT), now=9 * 60), "iron-fly-1000")
    assert c["positions"][0]["state"] == "settling" and c["open"] == 0


def test_a_holding_period_ends_on_its_session(tmp_path):
    w = held_world(tmp_path, expiration="2026-12-18", rules={"hold_sessions": 2})
    assert exit_of(w) == {"session": "2026-11-18", "time": "15:55", "how": "close"}


def test_a_full_automation_is_apart_from_one_whose_rule_said_no(tmp_path):
    w = world(tmp_path)
    base = {"symbol": "SPX", "entry_session": DAY, "outcome": "missed"}
    db.save_entry(w.conn, {**base, "arm": "iron-fly-1000", "refusal": "max_open", "detail": '{"value": 1}'})
    db.save_entry(w.conn, {**base, "arm": "other", "refusal": "gate:vix_level", "detail": '{"value": 30.0}'})
    db.save_entry(w.conn, {**base, "arm": "third", "refusal": "no_expiry", "detail": "null"})
    doc = read(w)
    kinds = {c["name"]: c["decision"]["kind"] for c in doc["cards"]}
    assert kinds == {"iron-fly-1000": "full", "other": "rule", "third": "unplaced"}
    c = doc["counts"]
    assert (c["full"], c["rule"], c["unplaced"]) == (1, 1, 1) and c["passed"] == 3


def test_the_rest_of_today_is_listed_until_the_close(tmp_path):
    w = world(tmp_path)
    early = read(w, now=9 * 60 + 40)["later"]
    assert early["session"] == DAY
    assert [(i["name"], i["kind"], i["time"]) for i in early["items"]] == [("iron-fly-1000", "due", "10:00")]
    assert read(w, now=MIDDAY)["later"]["items"] == []  # its window has passed
    assert read(w)["later"] is None
    assert read(w, today=date.fromisoformat(NEXT), now=MIDDAY)["later"] is None


def test_an_open_trade_with_no_change_today_is_counted_as_unmarked(tmp_path):
    w = entered_world(tmp_path)
    assert read(w, now=MIDDAY)["book"]["unmarked"] == 0
    w.conn.execute("DELETE FROM automations_marks")
    w.conn.commit()
    doc = read(w, now=MIDDAY)
    assert doc["book"]["unmarked"] == 1 and doc["book"]["change"] is None


def test_the_latest_session_is_the_one_read_with_no_date(tmp_path):
    w = entered_world(tmp_path)
    sunday = date(2026, 11, 22)
    assert read(w, today=sunday)["latest"] == DAY
    assert read(w, session=None, today=sunday)["session"] == DAY
