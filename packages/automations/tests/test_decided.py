"""`decided`: what each automation decided and why, over ledgers and minute records the real paper loop wrote.
Invented numbers; no network, no broker, no order."""

from __future__ import annotations

import argparse
import json
from datetime import date

import pytest
from test_paper_loop import DAY, NEXT, at, tick, world

from cherrypick.automations import cli, daywords, db, decided, entries, gates, paper_loop
from cherrypick.automations import day as day_mod

ARM = "iron-fly-1000"
NOW = {"today": date.fromisoformat(NEXT), "now_minute": 9 * 60}


def every(w, **kw):
    return decided.read(w.arms, w.conn, directory=w.replay, **{**NOW, **kw})


def one(w, name=ARM, session=DAY, **kw):
    return decided.one(w.arms, w.conn, name, session, directory=w.replay, **{**NOW, **kw})


def rule(w, session=DAY, **kw):
    return decided.rule(w.conn, ARM, session, directory=w.replay, **{**NOW, **kw})


def refused(tmp_path):
    """Past the automation's +/-1.1 standard deviations, tried twice."""
    w = world(tmp_path, spot=6100.0)
    tick(w, at(10, 0))
    tick(w, at(10, 1))
    return w


def add(w, session, *, value, passed, enter=False, outcome="missed", bound=1.1, file=True):
    """A session written by hand beside the loop's own: its register row and, with `file`, one try."""
    reason = "enter" if enter else "gate:sd_change"
    detail = json.dumps({"check": reason, "value": value})
    row = {"arm": ARM, "symbol": "SPX", "entry_session": session, "outcome": outcome, "detail": detail}
    db.save_entry(w.conn, {**row, "refusal": None if enter else reason})
    if not file:
        return
    line = json.loads((w.replay / f"{DAY}.jsonl").read_text(encoding="utf-8").splitlines()[0])
    arm = line["arms"][ARM]
    arm["gates"] = [{**g, "max": bound} if g["gate"] == "sd_change" else g for g in arm["gates"]]
    got = [["weekday", True, 0], ["entry_due", True, 600], ["limits", True, None]]
    line["decisions"] = [
        {"arm": ARM, "enter": enter, "reason": reason, "checks": [*got, ["gate:sd_change", passed, value]]}
    ]
    (w.replay / f"{session}.jsonl").write_text(json.dumps({**line, "session": session}) + "\n", "utf-8")


# --------------------------------------------------------------------------- every decision
def test_one_decision_a_session_however_many_times_it_tried(tmp_path):
    w = refused(tmp_path)
    (d,) = every(w)["decisions"]
    assert (d["name"], d["session"], d["kind"], d["out"]) == (ARM, DAY, "rule", "Day's move too high")
    assert d["tries"] == 2 and d["minute"] == 600
    assert every(w)["unrecorded"] == []


def test_a_decision_reads_as_the_days_own_card(tmp_path):
    w = refused(tmp_path)
    (d,) = every(w)["decisions"]
    doc = day_mod.read(w.arms, w.conn, session=DAY, **NOW)
    card = next(c for c in doc["cards"] if c["name"] == ARM)["decision"]
    o = one(w)
    assert (
        d["kind"] == card["kind"] == o["kind"] and d["brief"] == card["brief"] and o["words"] == card["words"]
    )


def test_it_counts_what_the_entries_funnel_counts(tmp_path):
    w = refused(tmp_path)
    add(w, "2026-07-02", value=0.2, passed=True, enter=True, outcome="entered")
    got = every(w)["decisions"]
    (row,) = entries.view({}, decided.register(w.conn, **{"today": NOW["today"], "now_minute": 540}))
    assert (len(got), sum(d["kind"] == "entered" for d in got)) == (
        row["funnel"]["due"],
        row["funnel"]["entered"],
    )


def test_a_window_still_open_is_pending_today_and_decided_once_the_session_is_over(tmp_path):
    w = refused(tmp_path)
    running = {"today": date.fromisoformat(DAY), "now_minute": 601}
    (d,) = every(w, **running)["decisions"]
    assert (d["kind"], d["out"]) == ("pending", None) and every(w, **running)["unrecorded"] == []
    # Nor is today named before its first try is written.
    (w.replay / f"{DAY}.jsonl").rename(w.replay / "away")
    assert every(w, **running)["unrecorded"] == []
    (w.replay / "away").rename(w.replay / f"{DAY}.jsonl")
    assert every(w)["decisions"][0]["kind"] == "rule"


def test_a_session_with_no_minute_record_is_named(tmp_path):
    w = refused(tmp_path)
    add(w, "2026-07-02", value=2.0, passed=False, file=False)
    assert every(w)["unrecorded"] == ["2026-07-02"]
    o = one(w, session="2026-07-02")
    assert (o["recorded"], o["tries"], o["rules"], o["out"]) == (False, [], [], "Day's move too high")
    assert one(w)["recorded"] is True


def test_a_settled_trade_ends_the_day_it_was_booked_with_no_minute(tmp_path):
    w = world(tmp_path)
    tick(w, at(10, 0))
    assert every(w)["ended"] == []
    w.cache.summary("SPX", NEXT, prev_close=6003.0)
    paper_loop.run_settlements(w.config, w.conn, cache_path=w.cache_path, when=at(9, 31, NEXT))
    w.conn.execute("UPDATE automations_positions SET exit_time = ?", (f"{NEXT}T09:31:00-04:00",))
    (e,) = every(w)["ended"]
    row = db.position(w.conn, f"{ARM}:{DAY}")
    assert (e["session"], e["minute"], e["reason"], e["opened"]) == (NEXT, None, "settlement", DAY)
    assert e["net"] == row["net_pnl"]


def test_a_roll_is_not_an_entry(tmp_path):
    w = world(tmp_path)
    tick(w, at(10, 0))
    row = {**db.position(w.conn, f"{ARM}:{DAY}"), "position_id": "next", "rolled_from": f"{ARM}:{DAY}"}
    row = {**row, "entry_session": NEXT}
    row.pop("id")
    w.conn.execute(
        f"INSERT INTO automations_positions ({','.join(row)}) VALUES ({','.join('?' * len(row))})",
        list(row.values()),
    )
    got = every(w)
    assert [r["session"] for r in got["rolled"]] == [NEXT] and len(got["decisions"]) == 1
    o = one(w, session=NEXT)
    assert (o["kind"], o["opened"], o["rules"]) == ("not_due", None, [])


# --------------------------------------------------------------------------- one decision
def test_each_try_has_its_reading_and_the_rules_stop_at_the_one_that_said_no(tmp_path):
    w = refused(tmp_path)
    o = one(w)
    assert [(t["minute"], t["word"], t["entered"]) for t in o["tries"]] == [(600, "too high", False)] + [
        (601, "too high", False)
    ]
    states = [r["state"] for r in o["rules"]]
    assert o["rules"][0]["label"] == "Due, with room" and states.count("bad") == 1
    bad = o["rules"][states.index("bad")]
    assert (
        bad["check"] == "gate:sd_change" and bad["read"] == o["tries"][-1]["read"] == o["turned_on"]["read"]
    )
    assert set(states[states.index("bad") + 1 :]) <= {"rest"}
    assert o["window"] == [600, 604] and o["opened"] is None and o["times"] == {ARM: 600}


def test_one_that_entered_shows_what_it_opened_and_every_rule_passed(tmp_path):
    w = world(tmp_path)
    tick(w, at(10, 0))
    o = one(w)
    row = db.position(w.conn, f"{ARM}:{DAY}")
    assert o["kind"] == "entered" and {r["state"] for r in o["rules"]} == {"ok"}
    assert o["opened"]["price"] == row["entry_mid"] and o["opened"]["cash"] == row["entry_value"]
    assert len(o["opened"]["legs"]) == 4 and o["opened"]["net"] is None
    assert o["tries"][-1]["word"] == "entered" and o["turned_on"]["passed"] is True


def test_the_rules_are_the_ones_it_was_decided_by_not_todays(tmp_path):
    w = refused(tmp_path)
    w.arms = {ARM: {**w.arms[ARM], "gates": []}}
    o = one(w)
    assert o["turned_on"]["needs"] and o["out"] == "Day's move too high"


def test_a_reason_is_worded_by_the_rule_it_met_when_that_has_changed_since(tmp_path):
    w = refused(tmp_path)
    # A later line decides another automation and only mentions this one, among what had entered by then.
    path = w.replay / f"{DAY}.jsonl"
    line = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    other = {**line, "minute": 700, "arms": {"other": line["arms"][ARM]}, "decisions": []}
    for seen in ({ARM: [DAY]}, {ARM: {"session": DAY}}):
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({**other, "entries": seen}) + "\n")
    for arms in ({ARM: {**w.arms[ARM], "gates": [{"gate": "sd_change", "min": -99, "max": 99}]}}, {}):
        w.arms = arms
        assert every(w)["decisions"][0]["out"] == one(w)["out"] == "Day's move too high"


def test_a_stop_after_the_last_recorded_try_is_the_registers_alone(tmp_path):
    w = refused(tmp_path)
    w.conn.execute("UPDATE automations_entries SET refusal = 'no_spot', detail = NULL")
    o = one(w)
    assert (o["kind"], o["later"], o["turned_on"], o["rules"]) == ("no_data", True, None, [])
    assert len(o["tries"]) == 2 and rule(w)["found"] is False


def test_a_try_that_opened_nothing_is_not_an_entry(tmp_path):
    w = world(tmp_path)
    tick(w, at(10, 0))
    w.conn.execute(
        "UPDATE automations_entries SET outcome = 'missed', refusal = 'unpriced', position_id = NULL"
    )
    o = one(w)
    assert [(t["entered"], t["word"]) for t in o["tries"]] == [(False, "not opened")] and o["later"] is True


def test_a_record_from_before_a_limit_was_written_reads_as_it_ran(tmp_path):
    w = refused(tmp_path)
    path = w.replay / f"{DAY}.jsonl"
    lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    for x in lines:
        x["arms"][ARM]["limits"] = {}
    path.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    assert one(w)["max_open"] == 1


def test_a_line_the_loop_is_still_writing_is_left_out(tmp_path):
    w = refused(tmp_path)
    with (w.replay / f"{DAY}.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(f'{{"ts":"x","arms":{{"{ARM}"')
    assert len(one(w)["tries"]) == 2


def _t(reason, *checks, gates_=({"gate": "rsi", "min": 50}, {"gate": "stoch", "min": 50}), minute=600):
    checks = [[c, True, v] for c, v in checks]
    if reason != "enter":
        checks[-1][1] = False
    arm = {"gates": list(gates_), "limits": {"max_open": 1}, "weekdays": [0]}
    return {"minute": minute, "arm": arm, "enter": reason == "enter", "reason": reason, "checks": checks}


def test_the_rule_a_session_turned_on():
    low = _t("gate:rsi", ("gate:rsi", 40))
    went = _t("enter", ("gate:rsi", 60), ("gate:stoch", 70))
    full = _t("max_open", ("max_open", 1))
    assert decided.decider([low])["gate"] == "rsi"
    assert decided.decider([low, went])["gate"] == "rsi"  # held it back before
    assert decided.decider([went])["gate"] == "stoch"  # the last it passed
    assert decided.decider([low, full]) is None and decided.decider([]) is None
    yes = _t("gate:above_ma", ("gate:above_ma", False), gates_=[{"gate": "above_ma", "n": 20}])
    assert decided.decider([yes]) is None


def test_two_rules_of_one_name_keep_their_own_ranges():
    two = ({"gate": "gex_ratio", "strikes": 5, "min": 1}, {"gate": "gex_ratio", "strikes": 9, "min": 3})
    g = decided.decider([_t("gate:gex_ratio", ("gate:gex_ratio", 2), ("gate:gex_ratio", 2), gates_=two)])
    assert (g["nth"], g["spec"]["min"]) == (1, 3)
    went = _t("enter", ("gate:gex_ratio", 2), ("gate:gex_ratio", 4), gates_=two)
    assert decided._find(went, g)["value"] == 4


# --------------------------------------------------------------------------- the rule on every session
def test_the_rule_on_each_session_passes_as_the_loop_passed_it(tmp_path):
    w = refused(tmp_path)
    add(w, "2026-06-30", value=1.2, passed=False)
    add(w, "2026-07-01", value=0.5, passed=True, enter=True, outcome="entered")
    add(w, "2026-07-02", value=1.6, passed=True, bound=2.0)
    r = rule(w)
    assert [(p["session"], p["value"], p["passed"], p["entered"]) for p in r["points"][:3]] == [
        ("2026-06-30", 1.2, False, False),
        ("2026-07-01", 0.5, True, True),
        ("2026-07-02", 1.6, True, False),
    ]
    assert (r["due"], r["reached"], r["passed"], r["changed"]) == (4, 4, 2, True)
    assert r["closest"] == {"session": "2026-06-30", "read": "1.2"}
    assert [(b["side"], b["value"]) for b in r["bounds"]] == [("min", -1.1), ("max", 1.1)]
    assert rule(w, last="2026-07-01")["changed"] is False


def test_a_session_with_no_reading_keeps_its_place(tmp_path):
    w = refused(tmp_path)
    add(w, "2026-07-02", value=2.0, passed=False, file=False)
    p = rule(w)["points"][0]
    assert (p["session"], p["value"], p["passed"], p["recorded"]) == ("2026-07-02", None, None, False)


def test_only_so_many_sessions_are_read_and_the_one_asked_about_is_among_them(tmp_path, monkeypatch):
    w = refused(tmp_path)
    days = ["2026-06-29", "2026-06-30", "2026-07-01", "2026-07-02"]
    for d in days:
        add(w, d, value=1.5, passed=False)
    monkeypatch.setattr(decided, "SESSIONS", 2)
    assert [p["session"] for p in rule(w)["points"]] == ["2026-07-02", DAY]
    old = rule(w, days[1])
    assert [p["session"] for p in old["points"]] == days[:2] and old["left_out"] == 3
    assert [p["session"] for p in rule(w, days[3])["points"]] == ["2026-07-02", DAY]


def test_a_session_that_turned_on_no_number_has_no_rule_to_follow(tmp_path):
    w = refused(tmp_path)
    assert rule(w, "2026-07-02") == {"ok": True, "found": False, "name": ARM, "session": "2026-07-02"}


# --------------------------------------------------------------------------- the words
def test_every_reason_the_engine_gives_has_its_words():
    known = entries.DATA | entries.TRIGGER | entries.LIMITS | entries.STRUCTURE | entries.SIZE
    assert known - set(daywords.KEPT_OUT) - {"symbol"} == set()


@pytest.mark.parametrize("gate", sorted(gates.REGISTRY))
def test_every_gate_says_how_it_was_missed(gate):
    arm = {"gates": [{"gate": gate, "min": 10, "max": 20}]}
    d = {"state": "passed", "gate": daywords.gate_reading(arm, gate, 5)}
    low = daywords.kept_out(f"gate:{gate}", d)
    d["gate"] = daywords.gate_reading(arm, gate, 25)
    high = daywords.kept_out(f"gate:{gate}", d)
    if gate in ("above_ma", "no_position_today"):
        assert low == high
    else:
        assert low.endswith("too low") and high.endswith(("too high", "too wide"))


def test_a_reading_the_rule_lets_through_today_is_not_called_low_or_high():
    """The bound was moved since: today's rule cannot say which side it fell."""
    arm = {"gates": [{"gate": "rsi", "min": 10}]}
    d = {"state": "passed", "gate": daywords.gate_reading(arm, "rsi", 30)}
    assert daywords.kept_out("gate:rsi", d) == "RSI outside its range"


def test_events_not_in_the_way_are_one_row_and_the_one_that_was_is_its_own():
    arm = {"weekdays": [0], "limits": {"max_open": 1}, "skip_events": {"labels": ["CPI", "FOMC", "OPEX"]}}
    read = [["event:CPI", True, False], ["event:FOMC", False, True]]
    rows = daywords.checked(arm, read)
    assert [(r["check"], r["state"]) for r in rows] == [
        ("events", "ok"),
        ("event:FOMC", "bad"),
        ("events", "rest"),
    ]


# --------------------------------------------------------------------------- the commands
def _cli(capsys, fn, **kw):
    fn(argparse.Namespace(config=None, **kw))
    return json.loads(capsys.readouterr().out)


def test_the_commands_read_the_ledger_and_its_record(tmp_path, monkeypatch, capsys):
    from cherrypick.automations import record

    w = refused(tmp_path)
    monkeypatch.setattr(record, "replay_dir", lambda: w.replay)
    monkeypatch.setattr(cli.config_mod, "load_config", lambda *_: w.config)
    w.conn.commit()
    path = str(tmp_path / "paper.db")
    assert _cli(capsys, cli.cmd_decided, db=path)["decisions"][0]["name"] == ARM
    assert len(_cli(capsys, cli.cmd_decided_one, db=path, name=ARM, date=DAY)["tries"]) == 2
    got = _cli(capsys, cli.cmd_decided_rule, db=path, name=ARM, date=DAY, first=None, last=None)
    assert got["found"] is True
    bad = _cli(capsys, cli.cmd_decided_one, db=path, name=ARM, date="today")
    assert bad["ok"] is False
    assert _cli(capsys, cli.cmd_decided, db=str(tmp_path / "none.db")) == {"ok": True, "absent": True}
